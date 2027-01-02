"""A street no rater has read gets the trained model's level, not the formula's.

The owner, 2026-12-31: "What about new data changes automatically get the latest machine learning
model analysis automatically, and then added to the queue?" A street new to the map has the
formula's level alone. On an area hidden from it the model came within half a level of our raters
on 97.8% of streets, the formula on 64.6% (docs/stress/rating-model.md). So the build puts the
model's level there, marked `ESTIMATED_RULE`, with how far from a rater's it is likely to be
(`StressResult.estimate_miss`), and the nightly agent reads the least sure first
(`core.rerate_agent.estimated_streets`).

Only a street the plain formula rated: never one with a row of ours, an agency's level, a named
corridor, or a rule of its own (an expressway, a road closed to cars). The owner's rural floor
stands over the model's level as over an agency's.

Where a new area was rated outside the build, `reference/first-pass-levels.csv.gz` holds the
model's levels from that pass. It saw local records the build cannot carry, so its level is used
while the way keeps its class.

A side path or protected lane drawn apart from its street has a model of its own (`side_paths`;
the owner, 2027-01-01: "validate and improve the model as we've done with streets and junctions then
incorporate into the code and nightly reratings").
"""

from __future__ import annotations

import csv
import gzip
import logging
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from routemaker import facility, setting, street_model
from routemaker.geo import haversine_lonlat
from routemaker.stress import (
    BESIDE_BUSY_ROAD_RULE,
    ESTIMATED_RULE,
    Stress,
    StressResult,
    inferred_unpaved,
    level_of,
    rural_floor,
)

from . import tree_batch

logger = logging.getLogger(__name__)

# The formula's own rules for a road with cars.
PLAIN = ("mixed traffic", "bike lane", "paved shoulder")
CURATED_LANE = "curated lane at"
METRES_PER_MILE = 1609.344
FIRST_PASS = "first-pass-levels.csv.gz"
RATED_PATHS = "rated-side-paths.jsonl"
# Our raters' rows (`core.rating_export.RATERS`), but not the November 2026 runs over DC, Maryland
# and Virginia: those put side paths about a quarter of a level higher than every run since.
RATERS = ("rate-", "rerate-")
OLDER_RATERS = ("rerate-ways-", "rerate-sidewalks-")


def load_first_pass(path: Path) -> dict[int, tuple[str, float]]:
    """Way id -> (highway, level), from a file of `osm_way,highway,level` lines; empty if absent."""
    if not path.exists():
        return {}
    found = {}
    shared: dict[tuple[str, float], tuple[str, float]] = {}  # one tuple a pair, not a way
    with gzip.open(path, "rt", newline="") as lines:
        for row in csv.DictReader(lines):
            level = float(row["level"])
            if level not in street_model.LEVELS:
                raise ValueError(f"{path.name}: way {row['osm_way']} has level {row['level']}")
            pair = (row["highway"], level)
            found[int(row["osm_way"])] = shared.setdefault(pair, pair)
    return found


def _group(way, tags: Mapping[str, str], rated: StressResult, urban: bool, census, traffic) -> dict:
    """The street as `core.rating_export` lists one for the model."""
    place = setting.panel_columns(census)
    speed_from = dict(rated.attr_sources).get("maxspeed")
    if speed_from in (None, "none", "default", "osm"):
        speed_from = "posted" if "maxspeed" in tags else "legal default"
    bikes = facility.facility(dict(tags)).value
    known = {
        "speed_mph": rated.speed_mph,
        "speed_source": speed_from if rated.speed_mph is not None else None,
        "default_speed_mph": rated.default_speed_mph,
        "lanes": rated.lanes,
        "oneway": rated.graph_oneway,
        "town": urban,
        "bike_facility": None if bikes == "none" else bikes,
        "unpaved": inferred_unpaved(tags),
        "count_year": rated.volume_year,
        "assumed": list(rated.assumed),
    }
    line = way.coordinates
    metres = sum(haversine_lonlat(a, b) for a, b in zip(line, line[1:], strict=False))
    group = {
        "group": str(way.osm_id),
        "lon": line[0][0],
        "lat": line[0][1],
        "ways": 1,
        "miles": metres / METRES_PER_MILE,
        "facts": {k: v for k, v in known.items() if v is not None},
        "tags": dict(tags),
    }
    if rated.volume_aadt is not None:
        group["count_per_day"] = {"median": rated.volume_aadt}
    elif traffic:
        group["count_estimate"] = traffic
    if place["setting_sq_mi"]:
        group["homes_per_sq_mi"] = place["setting_homes"] / place["setting_sq_mi"]
        group["jobs_per_sq_mi"] = place["setting_jobs"] / place["setting_sq_mi"]
    return group


def _roads(
    asked, ways, stress_by_way, tags_of, urban_ways, setting_by_way, traffic
) -> street_model.Roads:
    """The stretches of every road that a street in `asked` is part of."""
    names = {tags_of.get(way.osm_id, way.tags).get("name") for way in asked}
    roads = street_model.Roads(names - {None})
    for way in ways:
        rated, tags = stress_by_way.get(way.osm_id), tags_of.get(way.osm_id, way.tags)
        if rated is None or tags.get("name") not in roads.names or len(way.coordinates) < 2:
            continue
        if roads.model.reads(tags.get("highway")):
            urban, census = way.osm_id in urban_ways, setting_by_way.get(way.osm_id)
            estimate = traffic.get(way.osm_id)
            roads.add(way.osm_id, _group(way, tags, rated, urban, census, estimate))
    return roads


def _all_chances(
    asked: Sequence, stress_by_way, tags_of, urban_ways, setting_by_way, traffic, roads
) -> Iterator[list[float]]:
    """How likely the model finds each level (`StreetModel.chances`) for each of `asked`, in order,
    read for many at once (`pipeline.tree_batch`). In this process: forked workers would copy
    the memory of every way they read, for little time."""
    features = roads.features

    def facts(way) -> list[float]:
        i = way.osm_id
        tags, census = tags_of.get(i, way.tags), setting_by_way.get(i)
        group = _group(way, tags, stress_by_way[i], i in urban_ways, census, traffic.get(i))
        unit = features.from_map(group)
        if others := roads.others(i, group):
            unit["other_stretches"] = features.what_they_say(others)
        return features.street(unit)

    return tree_batch.streets().chances(facts(way) for way in asked)


def apply(
    ways: Iterable,
    stress_by_way: dict[int, StressResult],
    tags_of: Mapping[int, Mapping[str, str]],
    urban_ways: Collection[int],
    setting_by_way: Mapping[int, list],
    pinned: Collection[int] = (),
    first_pass: Mapping[int, tuple[str, float]] | None = None,
) -> int:
    """Put the model's level on each street only the formula has rated; returns how many.
    `pinned`: the ways with a row of ours, a floor the formula already met among them.
    `first_pass`: `load_first_pass`."""
    ways = list(ways)

    def first(way) -> float | None:
        highway, level = (first_pass or {}).get(way.osm_id, (None, None))
        return level if highway == tags_of.get(way.osm_id, way.tags).get("highway") else None

    model = street_model.model()
    asked = []
    for way in ways:
        rated = stress_by_way.get(way.osm_id)
        if rated is None or rated.adjustment is not None or not rated.rule.startswith(PLAIN):
            continue
        # The owner's lane level (`bike_lanes`); and a way whose nodes have no place.
        if way.osm_id in pinned or CURATED_LANE in rated.rule or len(way.coordinates) < 2:
            continue
        if model.reads(tags_of.get(way.osm_id, way.tags).get("highway")):
            asked.append(way)
    roads = _roads(asked, ways, stress_by_way, tags_of, urban_ways, setting_by_way, {})
    found = _all_chances(asked, stress_by_way, tags_of, urban_ways, setting_by_way, {}, roads)
    for way, chances in zip(asked, found, strict=True):
        rated, tags = stress_by_way[way.osm_id], tags_of.get(way.osm_id, way.tags)
        level = first(way) or street_model.best_level(chances)
        # The formula's reasons ("a main road, so rated at least this") are not the model's.
        read_as = ", ".join(rated.rule.split(", ")[:2])
        estimated = replace(
            rated,
            tier=Stress(int(level)),
            half=level != int(level),
            unsmoothed_tier=None,
            rule=f"{read_as}, {ESTIMATED_RULE}",
            estimate_miss=round(street_model.expected_miss(chances, level), 3),
        )
        stress_by_way[way.osm_id] = rural_floor(estimated, tags, urban=way.osm_id in urban_ways)
    paths = 0
    for way in ways if first_pass else ():
        rated, tags = stress_by_way.get(way.osm_id), tags_of.get(way.osm_id, way.tags)
        if rated is None or rated.adjustment is not None or way.osm_id in pinned:
            continue
        level = None if model.reads(tags.get("highway")) else first(way)
        # A side path the formula has at a flat LTS 1; a rule that put it higher stands.
        if level is not None and rated.tier is Stress.LTS1 and not rated.half:
            stress_by_way[way.osm_id] = replace(
                rated,
                tier=Stress(int(level)),
                half=level != int(level),
                rule=f"{rated.rule}, {ESTIMATED_RULE}",
            )
            paths += 1
    logger.info(
        "ways no rater has read, given the trained model's level: %d streets, %d side paths",
        len(asked),
        paths,
    )
    return len(asked) + paths


def with_traffic(
    ways: Iterable,
    stress_by_way: dict[int, StressResult],
    tags_of: Mapping[int, Mapping[str, str]],
    urban_ways: Collection[int],
    setting_by_way: Mapping[int, list],
    traffic: Mapping[int, dict],
) -> None:
    """How far off each estimate may be, again, now that the uncounted roads have their traffic
    estimates (made after every level is set, so none sets one). The level stays."""
    ways = list(ways)
    asked = [
        way
        for way in ways
        if way.osm_id in traffic
        and getattr(stress_by_way.get(way.osm_id), "estimate_miss", None) is not None
    ]
    roads = _roads(asked, ways, stress_by_way, tags_of, urban_ways, setting_by_way, traffic)

    found = _all_chances(asked, stress_by_way, tags_of, urban_ways, setting_by_way, traffic, roads)
    for way, chances in zip(asked, found, strict=True):
        rated = stress_by_way[way.osm_id]
        level = int(rated.tier) + (0.5 if rated.half else 0.0)
        miss = street_model.expected_miss(chances, level)
        stress_by_way[way.osm_id] = replace(rated, estimate_miss=round(miss, 3))


def _side_path(way, tags, found, tags_of, stress_by_way, urban: bool) -> dict:
    """The side path as `features.side_path` reads one. Its street's facts are those of the
    street's way it runs along the furthest."""
    beside = max(found.metres_by_way, key=found.metres_by_way.__getitem__)
    street = stress_by_way.get(beside)
    facts = {"highway": tags_of.get(beside, {}).get("highway")}
    if street is not None:
        facts |= {
            "speed_mph": street.speed_mph,
            "legal_default_mph": street.default_speed_mph,
            "through_lanes_each_way": street.lanes,
            "oneway": street.graph_oneway or None,
            "aadt": street.volume_aadt,
        }
    line = way.coordinates
    metres = sum(haversine_lonlat(a, b) for a, b in zip(line, line[1:], strict=False))
    lon, lat = line[0]
    return street_model.path_model().features.side_path_from_map(
        way.osm_id,
        dict(tags),
        f"{lat:.5f},{lon:.5f}",
        max(metres / METRES_PER_MILE, 0.001),
        urban,
        facts,
    )


def side_paths(
    ways: Iterable,
    stress_by_way: dict[int, StressResult],
    side_streets: Mapping[int, facility.SideStreet],
    tags_of: Mapping[int, Mapping[str, str]],
    urban_ways: Collection[int],
    pinned: Collection[int] = (),
) -> tuple[int, list[dict]]:
    """Put the path model's level on each side path only the formula has rated, over the step its
    street gave it (`stress.beside_busy_road_step`). One with a first-pass level keeps it. Returns
    how many were set or kept, and the ones our raters have rated, with their levels, for the model
    to learn from."""
    model = street_model.path_model()
    ways = list(ways)
    wanted = {street for found in side_streets.values() for street in found.metres_by_way}
    own_tags = {w.osm_id: tags_of.get(w.osm_id, w.tags) for w in ways if w.osm_id in wanted}
    asked, units, rated_ones = [], [], []
    for way in ways:
        found, rated = side_streets.get(way.osm_id), stress_by_way.get(way.osm_id)
        if found is None or rated is None or rated.tier is None:
            continue
        unit = _side_path(
            way, way.tags, found, own_tags, stress_by_way, urban=way.osm_id in urban_ways
        )
        if not model.features.is_side_path(unit):
            continue
        row = getattr(rated.adjustment, "adjustment_id", None) or ""
        if row.startswith(RATERS) and not row.startswith(OLDER_RATERS):
            rated_ones.append(unit | {"level": level_of(rated)})
        first = ESTIMATED_RULE in rated.rule
        flat = rated.tier is Stress.LTS1 and not rated.half
        # A rule of its own that put it higher stands, as does a row of ours.
        plain = first or flat or rated.rule.startswith(BESIDE_BUSY_ROAD_RULE)
        if rated.adjustment is not None or way.osm_id in pinned or not plain:
            continue
        asked.append(way)
        units.append(model.features.side_path(unit))
    # No street is a side path, so none that `_side_path` read is set here.
    for way, chances in zip(asked, tree_batch.paths().chances(units), strict=True):
        rated = stress_by_way[way.osm_id]
        first = ESTIMATED_RULE in rated.rule
        level = level_of(rated) if first else street_model.best_path_level(chances)
        stress_by_way[way.osm_id] = replace(
            rated,
            tier=Stress(int(level)),
            half=level != int(level),
            rule=rated.rule if first else f"{rated.rule}, {ESTIMATED_RULE}",
            estimate_miss=round(street_model.expected_miss(chances, level), 3),
        )
    return len(asked), rated_ones
