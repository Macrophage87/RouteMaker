"""Every input the rebuild's later stages read, checked in its first minute (`manage.py
rebuild_preflight`; build hardening, 2026-12-23).

The rebuild reads its reference data at ~0:37, the fixtures from ~1:05 to ~4:50, the sentinel
streets at ~4:50 and the binaries at ~4:50; a missing or broken one failed it there, after
hours of box time. Each check here reads what its stage reads, the way it reads it, and changes
nothing. One line per check in the owner's format ("Test X of Y: what ... PASS" or
"... FAIL: reason"), the reason's traceback to the log only.
"""

from __future__ import annotations

import gzip
import json
import logging
import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path

logger = logging.getLogger(__name__)

# What BUILD_TILES and FETCH_EXTRACT run (`pipeline.tiles`, `pipeline.source`, `pipeline.run`).
BINARIES = (
    "osmium",
    "valhalla_build_tiles",
    "valhalla_build_admins",
    "valhalla_build_timezones",
    "valhalla_build_extract",
)
# The columns `routemaker.setting.wac_jobs` reads.
WAC_COLUMNS = ("w_geocode", "C000")


class Refused(Exception):
    """A check's one-line reason."""


def _settings():
    from django.conf import settings

    return settings


def check_areas() -> None:
    """Each joined area's outline is there and parses (the road clip reads it), and each area has
    the areas its outline is cut along: from Pennsylvania to Maine every one before it, from North
    Carolina to Florida those of `settings.JOINED_AREA_NEEDS`."""
    from routemaker import coverage

    joined = _settings().COVERAGE_JOINED
    order = list(_settings().KNOWN_JOINED_AREAS)
    needs = dict(_settings().JOINED_AREA_NEEDS)
    for n in range(order.index("pennsylvania-south-jersey"), order.index("upstate-new-york") + 1):
        needs[order[n]] = order[:n]
    for area, before in needs.items():
        missing = [name for name in before if name not in joined]
        if area in joined and missing:
            raise Refused(
                f"{area} goes on only after {', '.join(missing)}: without them there are "
                "gaps where the areas meet. Name them in RM_COVERAGE_AREAS too"
            )

    bad = []
    for name, area in joined.items():
        outline = Path(area["outline"])
        try:
            coverage.outline_geometry(outline)
        except Exception as error:  # noqa: BLE001 - named, then refused
            logger.exception("area %s: outline %s", name, outline)
            bad.append(f"{name} ({outline.name}: {type(error).__name__})")
    if bad:
        raise Refused("unreadable outline: " + ", ".join(bad))


def load_reference():
    """`ReferenceData.load` as the weekly task calls it, with no ways."""
    from pipeline.run import ReferenceData

    settings = _settings()
    return ReferenceData.load(
        Path(settings.REBUILD_REFERENCE_DIR),
        (),
        checked_in_crossings=settings.REBUILD_CROSSINGS_FIXTURE,
        require_agency_lts=not settings.REBUILD_ALLOW_NO_AGENCY_LTS,
        min_volume_rows=settings.REBUILD_VOLUME_MIN_ROWS,
        require_ncr_roads=not settings.REBUILD_ALLOW_NO_NCR,
    )


# How far, in degrees, an area may reach past the boxes the urban areas were cut to: rounding
# in an outline's corners, about 1 m.
BOX_SLACK_DEG = 1e-5


def uncovered_areas(urban_path: Path, areas) -> list[str]:
    """The built areas the installed urban areas do not cover: one no polygon reaches, or one
    not wholly inside the boxes the file was cut to. The installer clips the national file to
    the areas configured then, so an area added since has no urban area, or only a neighbor's
    edge (Philadelphia beside Delaware), and the rest of it would read as country; the check in
    CLASSIFY_STRESS is by state and misses that. A file with no boxes recorded is held to the
    first test alone, with a warning."""
    from shapely import STRtree, union_all
    from shapely.geometry import box

    from pipeline import urban_areas

    polygons = urban_areas.load(urban_path)
    if not polygons:
        return [name for name, _ in areas]
    tree = STRtree(polygons)
    boxes = urban_areas.installed_boxes(urban_path)
    if boxes is None:
        logger.warning(
            "urban areas: %s does not say which map areas it was cut to, so an area it only "
            "partly covers is not caught; reinstall it to record them",
            urban_path.name,
        )
        ground = None
    else:
        ground = union_all([box(*b) for b in boxes]).buffer(BOX_SLACK_DEG)
    return [
        name
        for name, shape in areas
        if not len(tree.query(shape, predicate="intersects"))
        or (ground is not None and not ground.covers(shape))
    ]


def check_state_laws() -> None:
    """Every state of the map areas built has its speed law (`routemaker.state_law`): without
    one its unposted roads read the generic tables, which CLASSIFY_STRESS only logs. A neighbor
    state merely touched stays that log line."""
    from pipeline import states
    from routemaker import state_law

    lawless = [s for s in states.required_states() if state_law.law(s) is None]
    if lawless:
        raise Refused(
            f"no speed law for {', '.join(lawless)}: add each state's StateLaw entry to "
            "src/routemaker/state_law.py"
        )


def built_areas():
    from pipeline import census_setting

    settings = _settings()
    return census_setting.area_shapes(
        settings.COVERAGE_BBOX, settings.COVERAGE_JOINED, settings.COVERAGE_AREAS
    )


def check_urban() -> None:
    from pipeline import urban_areas

    path = Path(_settings().REBUILD_REFERENCE_DIR) / urban_areas.FILE_NAME
    if not path.is_file():
        if (path.parent / urban_areas.LEGACY_FILE_NAME).is_file():
            logger.warning("urban areas: only the old way-id list is installed; not checked")
            return
        raise Refused(f"{path} is absent")
    missing = uncovered_areas(path, built_areas())
    if missing:
        raise Refused(
            f"no urban areas for {', '.join(missing)}, or only part of it; reinstall "
            f"{path.name} with RM_COVERAGE_AREAS naming every area"
        )


def boxes_not_covered(covered, areas) -> list[str]:
    """The areas with a box not wholly inside the `covered` boxes taken together."""
    import shapely
    from shapely.geometry import box

    # Widened by about 0.1 m, so boxes that only share an edge leave no crack.
    whole = shapely.union_all([box(*b).buffer(1e-6) for b in covered])
    return [name for name, boxes in areas if not all(whole.covers(box(*b)) for b in boxes)]


def check_wilderness() -> None:
    """The committed wilderness file was built over every map area's boxes: one added since
    leaves its wilderness trails open to bikes with no other sign (`wilderness_closures`)."""
    from pipeline import restricted_areas

    settings = _settings()
    path = restricted_areas.WILDERNESS_FILE
    again = "run scripts/build_wilderness.py and commit both files"
    covered = json.loads(path.read_text(encoding="utf-8")).get("boxes")
    if not covered:
        raise Refused(f"{path.name} does not say which boxes it covers; {again}")
    areas = [
        ("dc-baltimore", [settings.COVERAGE_BBOX]),
        *((name, area["boxes"]) for name, area in settings.COVERAGE_JOINED.items()),
        *((name, [b]) for name, b in settings.COVERAGE_AREAS.items() if name != "dc-baltimore"),
    ]
    missing = boxes_not_covered(covered, areas)
    if missing:
        raise Refused(f"{path.name} does not cover {', '.join(missing)}; {again}")


def census_problems(directory: Path, states) -> list[str]:
    """What `census_setting.make` would trip on: a missing file, a blocks zip without
    exactly one .dbf, a jobs file without the columns it reads."""
    from pipeline import census_setting

    files, missing = census_setting.state_files(directory, states)
    problems = [f"{', '.join(missing)} missing from {directory}"] if missing else []
    for _state, blocks, jobs in files:
        try:
            if blocks.is_file():
                with zipfile.ZipFile(blocks) as archive:
                    dbfs = [n for n in archive.namelist() if n.lower().endswith(".dbf")]
                if len(dbfs) != 1:
                    problems.append(f"{blocks.name} holds {len(dbfs)} .dbf files, not one")
            if jobs.is_file():
                opener = gzip.open if jobs.suffix.lower() == ".gz" else open
                with opener(jobs, "rt", encoding="utf-8") as handle:
                    header = handle.readline().strip().split(",")
                lacking = [c for c in WAC_COLUMNS if c not in header]
                if lacking:
                    problems.append(f"{jobs.name} has no {', '.join(lacking)} column")
        except Exception as error:  # noqa: BLE001 - named, then refused
            logger.exception("census file %s", blocks)
            problems.append(f"{blocks.name} or {jobs.name}: {type(error).__name__}: {error}")
    return problems


def check_census(directory: Path) -> None:
    from pipeline import states

    problems = census_problems(directory, states.required_states())
    if problems:
        raise Refused("; ".join(problems))


def check_fixtures() -> None:
    """The checked-in files CLASSIFY_STRESS, INJECT_TAGS, WRITE_SEGMENTS and VALIDATE_SEGMENTS
    read, each through its own loader (they refuse a broken file there, hours in)."""
    from pipeline import commuter_streets, known_roads, major_corridors
    from routemaker import bike_lanes, corridors, hazards, lane_overrides, speed_corrections

    loaders: dict[str, Callable] = {
        "speed corrections": speed_corrections.load,
        "bike lanes": bike_lanes.load,
        "corridors": corridors.load,
        "lane overrides": lane_overrides.load,
        "hazards": hazards.load,
        "major corridors": major_corridors.load,
        "commuter streets": commuter_streets.load,
        "known roads": lambda: known_roads.load(_settings().REBUILD_KNOWN_ROADS),
    }
    bad = []
    for name, load in loaders.items():
        try:
            load()
        except Exception as error:  # noqa: BLE001 - named, then refused
            logger.exception("fixture %s", name)
            bad.append(f"{name} ({type(error).__name__}: {error})")
    if bad:
        raise Refused("; ".join(bad))


def check_binaries(which: Callable[[str], str | None] = shutil.which) -> None:
    missing = [name for name in BINARIES if which(name) is None]
    if missing:
        raise Refused(f"not on PATH: {', '.join(missing)}")


def check_database() -> None:
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT postgis_version()")
        cursor.fetchone()


def checks(census_dir: Path | None) -> list[tuple[str, Callable[[], None]]]:
    """(what, check) in the order the rebuild meets them."""
    from pipeline.run import sentinel_street_problems

    loaded: dict = {}

    def reference() -> None:
        loaded["reference"] = load_reference()

    def sentinels() -> None:
        if "reference" not in loaded:
            raise Refused("the reference data did not load (test above)")
        problems = sentinel_street_problems(loaded["reference"])
        if problems:
            raise Refused("; ".join(problems))

    found = [
        ("database reachable, PostGIS installed", check_database),
        ("map areas' outlines", check_areas),
        ("a speed law for every state built", check_state_laws),
        (f"reference data in {_settings().REBUILD_REFERENCE_DIR}", reference),
        ("urban areas cover every map area", check_urban),
        ("wilderness areas cover every map area", check_wilderness),
        ("sentinel streets in the Roadway Block", sentinels),
        ("checked-in fixtures", check_fixtures),
        ("rebuild binaries on PATH", check_binaries),
    ]
    if census_dir is not None:
        found.append((f"Census files in {census_dir}", lambda: check_census(census_dir)))
    return found


def run(found, out: Callable[[str], None] = print) -> int:
    """Run every check, one line each; returns how many failed."""
    failed = 0
    total = len(found)
    for number, (what, check) in enumerate(found, 1):
        try:
            check()
        except Refused as refused:
            failed += 1
            out(f"Test {number} of {total}: {what} ... FAIL: {_one_line(refused)}")
            continue
        except Exception as error:  # noqa: BLE001 - every check runs and is reported
            logger.exception("preflight check %r", what)
            failed += 1
            out(f"Test {number} of {total}: {what} ... FAIL: {type(error).__name__}: "
                f"{_one_line(error)}")  # fmt: skip
            continue
        out(f"Test {number} of {total}: {what} ... PASS")
    if failed:
        out(f"REBUILD PREFLIGHT: {failed} OF {total} FAILED")
    else:
        out(f"REBUILD PREFLIGHT: ALL {total} PASSED")
    return failed


def _one_line(error: BaseException, limit: int = 300) -> str:
    text = " ".join(str(error).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."
