"""Give the routers the levels the live map has now, without a build (`manage.py
spot_fix_routers`; docs/OPERATIONS.md, "Give the routers a spot fix").

A copy of every graph is made with the changed roads' levels in it (`pipeline.graph_patch`) and
served in the graphs' place (`promotion.swap_graphs`). The copy is always made from the graphs
as they were built, with every level changed since, so running it again after another fix, or
after one is undone, gives the routers the map as it then stands.
"""

from __future__ import annotations

import bisect
import fcntl
import functools
import logging
import shutil
import tempfile
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.db import connection

from pipeline import graph_patch, promotion, retention, run, tiles
from pipeline.graph_patch import Refused
from pipeline.variants import Variant
from routemaker import sidewalks
from routemaker.stress import BESIDE_BUSY_ROAD_RULE

from . import audit, segment_info, spot_fix, stress_edits
from .models import AuditLogEntry, LiveEditGeneration, StressEdit

logger = logging.getLogger(__name__)

FACTS = ("facility", "car_free_when", "hazard", "pavement_pci")
# A small graph builds in seconds. Our default, unmeasured.
MODEL_TIMEOUT_S = 600
# The levels where a road starts to change what the build does with a sidewalk or side path
# beside it (`run.sidewalk_beats_road`, `run.BUSY_ROAD_TIER`).
SIDEWALK_STEPS = (3, 4, 4.5)
BESIDE_SHOWN = 20


@dataclass
class Report:
    """What a run changed in the graphs, or would."""

    serving: str
    base: str  # the graphs as they were built
    build: str | None = None  # what the routers are to load; None where nothing changes
    levels: dict[int, float] = field(default_factory=dict)
    changed: set[int] = field(default_factory=set)
    left: dict[int, str] = field(default_factory=dict)
    # Sidewalks and side paths beside a road whose change might have changed them in a build.
    beside: list[int] = field(default_factory=list)


def _served() -> str:
    """The build every graph serves; Refused where a swap runs or was cut short, or they
    differ."""
    from .runs import jobs_in_flight

    if jobs := jobs_in_flight("weekly_rebuild"):
        raise Refused(f"a rebuild is {jobs[0].status} (job {jobs[0].id}): let it finish or stop it")
    if journal := promotion.interrupted_swap(settings.TILES_DIR):
        raise Refused(promotion.describe_interrupted_swap(journal))
    served = {v.value: tiles.promoted_build_id(settings.TILES_DIR, v) for v in Variant}
    if len(set(served.values())) != 1 or None in served.values():
        raise Refused(f"the graphs are not all on one build: {served}")
    if problems := tiles.unwritable_link_dirs(settings.TILES_DIR):
        raise Refused(
            "the tiles cannot be written here (" + "; ".join(problems) + "): run it at home, in "
            "the rebuild service. The beta gets its graphs with the next data update"
        )
    return next(iter(served.values()))


def _graph(build: str, variant: Variant = Variant.STANDARD) -> Path:
    return tiles.build_dir(settings.TILES_DIR, variant, build)


def _source(base: str) -> Path:
    """The extract the graphs were built from."""
    cloud = Path(settings.REBUILD_WORK_DIR) / "cloud-extracts" / base / "source.osm.pbf"
    if cloud.is_file():
        return cloud
    home = Path(settings.REBUILD_SOURCE_PBF)
    built = _graph(base) / "build-config.json"
    if not home.is_file() or not built.is_file() or home.stat().st_mtime > built.stat().st_mtime:
        raise Refused(f"the OSM extract that build {base} was made from is not here any more")
    return home


def _edits(oid: int) -> list[StressEdit]:
    """The changes of level since the live table's build read the overrides, in order."""
    known = LiveEditGeneration.objects.filter(table_oid=oid).first()
    edits = StressEdit.objects.order_by("id")
    if known and known.overrides_read_at:
        edits = edits.filter(at__gt=known.overrides_read_at)
    return list(edits)


def _ways(schema: str, edits: list[StressEdit], left: dict[int, str]) -> list[graph_patch.Way]:
    """Every way those changes touched, as it is now."""
    wanted = sorted({int(w) for edit in edits for w in edit.osm_way_ids})
    columns = [*stress_edits.edit_columns(schema), *FACTS]
    if missing := set(FACTS) - set(segment_info.live_columns(schema)):
        raise Refused(f"the live map was built without {', '.join(sorted(missing))}")
    pieces: dict[int, list[dict]] = {}
    for key, row in stress_edits.read_rows(schema, columns, wanted).items():
        pieces.setdefault(int(key.split(":")[0]), []).append(row)
    ways = []
    for way in wanted:
        rows = pieces.get(way)
        if not rows:
            continue  # gone from this map, so from its graphs
        steps = {stress_edits.current_step(row) for row in rows}
        if len(steps) != 1:
            left[way] = "its pieces have more than one level, and the routers hold one a way"
            continue
        ways.append(
            graph_patch.Way(
                way,
                steps.pop(),
                facility=rows[0]["facility"],
                car_free=frozenset(rows[0]["car_free_when"] or ()),
                hazard=bool(rows[0]["hazard"]),
                surveyed=rows[0]["pavement_pci"] is not None,
            )
        )
    return ways


def _beside(schema: str, edits: list[StressEdit], ways: dict[int, float]) -> list[int]:
    """Sidewalks and side paths within reach of a changed road that crossed a level at which
    the build decides on them: the graphs keep their old price."""

    def band(step: float) -> int:
        return bisect.bisect_right(SIDEWALK_STEPS, step)

    built: dict[int, float] = {}
    for edit in edits:
        for key, state in edit.before.items():
            built.setdefault(int(key.split(":")[0]), stress_edits.current_step(state))
    crossed = [way for way, step in ways.items() if band(built[way]) != band(step)]
    if not crossed:
        return []
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT DISTINCT p.osm_way_id FROM {schema}.segment r JOIN {schema}.segment p "
            "ON ST_DWithin(p.geometry, r.geometry, %s) "
            "AND ST_DWithin(p.geometry::geography, r.geometry::geography, %s) "
            "WHERE r.osm_way_id = ANY(%s) AND p.is_trail_class AND (p.sidepath_name IS NOT NULL "
            "OR p.map_class = 'hidden' OR p.stress_rule = ANY(%s) OR p.stress_rule LIKE %s) "
            "ORDER BY 1",
            [
                sidewalks.BESIDE_M / 80_000,  # degrees: no fewer metres than that up to 44 N
                sidewalks.BESIDE_M,
                crossed,
                list(spot_fix.SIDEWALK_RULES),
                BESIDE_BUSY_ROAD_RULE + "%",
            ],
        )
        return [int(row[0]) for row in cursor.fetchall()]


def _leftovers(serving: str) -> list[Path]:
    """Graphs earlier runs made that nothing serves or would roll back to."""
    found = []
    for variant in Variant:
        links = tiles.links(settings.TILES_DIR, variant)
        for path in (Path(settings.TILES_DIR) / variant.value).iterdir():
            if (
                retention.BUILD_ID.match(path.name)
                and not path.is_symlink()
                and path.name not in (links.current, links.previous, serving)
                and tiles.spot_fix_of(path)
            ):
                found.append(path)
    return found


def _room(base: str, leftovers: list[Path]) -> None:
    disk = shutil.disk_usage(settings.TILES_DIR)
    freed = sum(tiles.directory_bytes(path) for path in leftovers)
    needed = sum((_graph(base, v) / "tiles.tar").stat().st_size for v in Variant)
    try:
        tiles.disk_gate(
            total=disk.total,
            used=disk.used - freed,
            free=disk.free + freed,
            set_bytes=needed,
            source_bytes=0,
            minimum_free=0,
            fraction=settings.DISK_GATE_FRACTION,
        )
    except tiles.DiskGateRefused as error:
        raise Refused(str(error)) from error


def _serve(report: Report, action: str) -> None:
    if _served() != report.serving:
        raise Refused("the graphs were swapped while this ran: run it again")
    promotion.swap_graphs(settings.TILES_DIR, report.build, settings.VALHALLA_UPSTREAMS)
    audit.record(
        None,
        action,
        "valhallaupstream",
        "",
        AuditLogEntry.Outcome.ALLOWED,
        detail=f"{report.serving} -> {report.build}; ways {sorted(report.changed)}"[:1500],
    )


@contextmanager
def _alone():
    """One run at a time: a run removes what earlier ones left."""
    with open(Path(settings.TILES_DIR) / ".spot-fix.lock", "w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise Refused("another spot_fix_routers is running") from error
        yield


def fix(*, confirm: bool, runner: Callable | None = None) -> Report:
    """Make and serve graphs with the live map's levels, or say what that would change."""
    serving = _served()
    with _alone():
        return _fix(serving, confirm, runner)


def _fix(serving: str, confirm: bool, runner: Callable | None) -> Report:
    base = tiles.spot_fix_of(_graph(serving)).get("from", serving)
    report = Report(serving=serving, base=base)
    schema, oid, _columns = spot_fix._live()
    edits = _edits(oid)
    ways = _ways(schema, edits, report.left)
    current = stress_edits.router_levels()
    source = _source(base)
    if absent := [v.value for v in Variant if not (_graph(base, v) / "tiles.tar").is_file()]:
        raise Refused(f"build {base}'s graphs are gone for {', '.join(absent)}")
    if runner is None and shutil.which("valhalla_build_tiles") is None:
        raise Refused("valhalla_build_tiles is not here: run it in the rebuild service")
    runner = runner or functools.partial(run._run_command, timeout=MODEL_TIMEOUT_S)
    with tempfile.TemporaryDirectory(dir=settings.REBUILD_WORK_DIR) as work:
        plan = graph_patch.plan(
            {v: _graph(base, v) / "tiles.tar" for v in Variant},
            ways,
            source,
            Path(work),
            settings.VALHALLA_CONFIG_DIR,
            runner,
        )
    report.left |= plan.left
    report.changed = plan.changed
    report.levels = {w.way: w.step for w in ways if w.way not in report.left}
    if plan.changed:
        report.beside = _beside(schema, edits, {w: report.levels[w] for w in plan.changed})
        if current == report.levels:
            return report
    elif serving == base:
        return report
    else:
        # Every level is what the build gave, so its own graphs are the ones to serve.
        report.build = base
        if confirm:
            _serve(report, "spot_fix_routers")
        return report

    leftovers = _leftovers(serving)
    _room(base, leftovers)
    stem = datetime.strptime(base.split("-")[0], retention.BUILD_ID_FORMAT)
    report.build = retention.unique_build_id(stem, retention.taken_build_ids(settings.TILES_DIR))
    if not confirm:
        return report
    for path in leftovers:
        shutil.rmtree(path)
    record = {"from": base, "levels": {str(w): step for w, step in report.levels.items()}}
    made = []
    try:
        for variant in Variant:
            made.append(_graph(report.build, variant))
            graph_patch.write_graph(_graph(base, variant), made[-1], plan.writes[variant], record)
        if stress_edits.live_oid(schema) != oid:
            raise Refused("a new map was swapped in while this ran: run it again")
        _serve(report, "spot_fix_routers")
    except promotion.SwapUndoIncomplete:
        raise  # a link may still name the new graphs
    except BaseException:
        # Not once they are served (the audit row failed): the swap stands then.
        if tiles.promoted_build_id(settings.TILES_DIR, Variant.STANDARD) != report.build:
            for path in made:
                shutil.rmtree(path, ignore_errors=True)
        raise
    return report


def undo(*, confirm: bool) -> Report:
    """Serve the graphs as they were built again."""
    serving = _served()
    record = tiles.spot_fix_of(_graph(serving))
    if not record:
        raise Refused(f"the graphs are {serving}'s as it was built: no spot fix to undo")
    report = Report(serving=serving, base=record["from"], build=record["from"])
    report.changed = {int(way) for way in record["levels"]}
    if absent := [
        v.value for v in Variant if not (_graph(report.build, v) / "tiles.tar").is_file()
    ]:
        raise Refused(f"build {report.build}'s graphs are gone for {', '.join(absent)}")
    if confirm:
        with _alone():
            _serve(report, "spot_fix_routers_undo")
    return report
