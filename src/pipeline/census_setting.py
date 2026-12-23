"""The Census setting file made inside the rebuild, from the ways it built.

People, homes and jobs within half a mile of each road (`routemaker.setting`), for the road
panel's Setting line. `scripts/install_reference_data.py --census-blocks` counts them against
an extract given by hand; on the cloud box that was the extract the PC had sent, which covered
the home box only, so a road in Virginia, western Maryland and Pittsburgh, Southwest Florida or
any later area had no count (Triumph Rd in Greene County PA, 2026-12-22). Here they are counted
against `context.ways`, the ways the rebuild read from its own fresh extract of every area it
builds, right before LOAD_REFERENCE_DATA, from the Census files in `REBUILD_CENSUS_DIR`
(box-rebuild.sh --census downloads them there): each state of the build's areas
(`pipeline.source.AREA_STATES`), its TIGER/Line blocks and its LODES jobs file, by the names
`routemaker.setting` gives them.

Warning-only, like the reference file it stands in for: a missing file or any error leaves the
installed `setting.json` (or none), and the Setting line says urban or rural alone.

Until 2026-12-22 the box counted the extract the PC sent, which held the home box alone, and
roads beyond it had no Setting.

Memory: one state's files at a time (the jobs dict is dropped once its blocks have their jobs),
the blocks kept as arrays (five numbers each), then one one-degree latitude band's ways and
nearby blocks indexed at a time, each band projected about its own latitude
(`setting.count_by_band`). The answer is one entry a road (about 250 bytes), about the size of
the `setting.json` the rebuild already loaded whole. Measured on synthetic data only: 1.5
million blocks and 1 million roads took about 0.5 GB more and 1 minute. The box's ~2.5 million
roads are not measured; a rough guess is 1 to 1.5 GB more at peak and a few minutes. The first
box run will show it: the `census setting:` line's seconds, and the LOAD_REFERENCE_DATA stage
line's memory (`pipeline.stage_timing`).
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from routemaker import setting

from .chunks import STATE_FIPS

logger = logging.getLogger(__name__)

# Under the rebuild's reports/: written when --census asked for the counts and none were made,
# one line saying why, for the box to turn into a FAIL line (the build itself goes on).
FAILED_NAME = "census-failed.txt"


def state_files(directory: Path, states: Sequence[str]) -> tuple[list, list[str]]:
    """[(state, blocks file, jobs file), ...] for the states, and the files missing."""
    found, missing = [], []
    for state in states:
        blocks = directory / setting.blocks_file_name(STATE_FIPS[state])
        jobs = directory / setting.wac_file_name(state)
        for path in (blocks, jobs):
            if not path.is_file():
                missing.append(path.name)
        found.append((state, blocks, jobs))
    return found, missing


def roads(ways: Iterable) -> list[tuple[int, list[tuple[float, float]]]]:
    """The ways with a Setting line (`setting.NOT_ROADS` left out), as (id, coordinates)."""
    return [
        (way.osm_id, way.coordinates)
        for way in ways
        if way.tags.get("highway") not in setting.NOT_ROADS and len(way.coordinates) >= 2
    ]


def read_blocks(files: Sequence, bounds: tuple[float, float, float, float]):
    """The blocks of every state with their jobs, inside `bounds` (west, south, east, north),
    as three arrays: longitudes, latitudes and (people, homes, jobs) rows. One state at a time."""
    import numpy as np

    west, south, east, north = bounds
    lons, lats, values = [], [], []
    for state, blocks, wac in files:
        jobs = setting.wac_jobs(wac)
        kept = 0
        for geoid, lon, lat, people, homes in setting.block_rows(blocks):
            if west <= lon <= east and south <= lat <= north:
                job_count = jobs.get(geoid, 0)
                if people or homes or job_count:
                    lons.append(lon)
                    lats.append(lat)
                    values.append((people, homes, job_count))
                    kept += 1
        del jobs
        logger.info(
            "census setting: %s: %d blocks with people, homes or jobs near the map", state, kept
        )
    return (
        np.array(lons, dtype=float),
        np.array(lats, dtype=float),
        np.array(values, dtype=np.int64).reshape(-1, 3),
    )


def area_shapes(
    home: Sequence[float],
    joined: Mapping[str, Mapping],
    others: Mapping[str, Sequence[float]],
    home_name: str = "dc-baltimore",
) -> list[tuple[str, object]]:
    """Each built area as (name, shapely geometry), in the order a way is placed: the home box,
    the joined areas' outlines (their boxes where an outline is missing), the later areas' boxes."""
    import shapely
    from shapely.geometry import box, shape

    from routemaker import coverage

    found = [(home_name, box(*home))]
    for name, area in joined.items():
        outline = area.get("outline")
        if outline and Path(outline).is_file():
            geometry = shape(coverage.outline_geometry(outline))
        else:
            geometry = shapely.union_all([box(*b) for b in area["boxes"]])
        found.append((name, geometry))
    found += [(name, box(*b)) for name, b in others.items() if name != home_name]
    return found


def area_report(
    road_list: Sequence[tuple[int, list]], counts: Mapping[int, list], areas: Sequence
) -> dict[str, tuple[int, int, int]]:
    """{area: (roads, counted, with anyone or any job near)}, each road in one area only (the
    first that holds its middle point; "outside the areas" for the clip's edge), logged, with a
    warning for a built area where none was counted or every count was zero."""
    import numpy as np
    import shapely

    if not road_list:
        return {}
    middle = [line[len(line) // 2] for _, line in road_list]
    xs = np.array([lon for lon, _ in middle], dtype=float)
    ys = np.array([lat for _, lat in middle], dtype=float)
    placed = np.full(len(road_list), -1, dtype=np.int64)
    for at, (_, geometry) in enumerate(areas):
        shapely.prepare(geometry)
        free = placed < 0
        inside = np.zeros(len(road_list), dtype=bool)
        inside[free] = shapely.contains_xy(geometry, xs[free], ys[free])
        placed[inside] = at
    names = [name for name, _ in areas] + ["outside the areas"]
    tally = {name: [0, 0, 0] for name in names}
    for (way_id, _), at in zip(road_list, placed, strict=True):
        row = tally[names[at]]
        row[0] += 1
        found = counts.get(way_id)
        if found is not None:
            row[1] += 1
            if found[0] or found[1] or found[2]:
                row[2] += 1
    for name in names:
        total, counted, someone = tally[name]
        if name == names[-1] and not total:
            continue
        logger.info(
            "census setting: %s: %d of %d roads counted, %d with people, homes or jobs near",
            name,
            counted,
            total,
            someone,
        )
        if name != names[-1] and (not counted or not someone):
            logger.warning(
                "census setting: %s got %s: its roads' Setting line says urban or rural alone "
                "or reads as remote; are its states' Census files the right ones?",
                name,
                "no road counted" if not counted else "no one and no job near any road",
            )
    return {name: tuple(row) for name, row in tally.items()}


def make(
    ways: Sequence,
    directory: Path,
    states: Sequence[str],
    out: Path,
    areas: Sequence = (),
) -> dict[int, list] | None:
    """People, homes and jobs around each road of `ways`, from the Census files in `directory`
    for `states`, written to `out` as `setting.json` is; None (with a warning) when a file is
    missing. One missing state file means nothing is counted, on purpose: that state's roads
    would read zero, which the Setting line shows as remote, not as unknown. Errors in the
    count are the caller's to turn into a warning; the per-area report only warns."""
    started = time.monotonic()
    files, missing = state_files(directory, states)
    if missing:
        logger.warning(
            "census setting: not made, %s missing from %s; the Setting line says urban or rural "
            "alone where setting.json has no count",
            ", ".join(missing),
            directory,
        )
        return None
    road_list = roads(ways)
    if not road_list:
        logger.warning("census setting: not made, the rebuild read no roads")
        return None
    margin = 0.05
    bounds = (
        min(lon for _, line in road_list for lon, _ in line) - margin,
        min(lat for _, line in road_list for _, lat in line) - margin,
        max(lon for _, line in road_list for lon, _ in line) + margin,
        max(lat for _, line in road_list for _, lat in line) + margin,
    )
    lons, lats, values = read_blocks(files, bounds)
    counts = setting.count_by_band(road_list, lons, lats, values)
    del lons, lats, values
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    with part.open("w") as handle:
        json.dump({str(way_id): row for way_id, row in counts.items()}, handle)
    os.replace(part, out)
    logger.info(
        "census setting: people, homes and jobs around %d of %d roads (%s), %.0f s, in %s",
        len(counts),
        len(road_list),
        ", ".join(states),
        time.monotonic() - started,
        out,
    )
    if areas:
        # A diagnostic: an error here is a warning, and the counts written above are kept.
        try:
            area_report(road_list, counts, areas)
        except Exception:  # noqa: BLE001 - never a reason to lose the counts
            logger.warning("census setting: no per-area report, it failed", exc_info=True)
    return counts
