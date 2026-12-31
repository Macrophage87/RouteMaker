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
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Mapping
from dataclasses import replace

from routemaker import facility, setting, street_model
from routemaker.geo import haversine_lonlat
from routemaker.stress import (
    ESTIMATED_RULE,
    Stress,
    StressResult,
    inferred_unpaved,
    rural_floor,
)

logger = logging.getLogger(__name__)

# The formula's own rules for a road with cars.
PLAIN = ("mixed traffic", "bike lane", "paved shoulder")
CURATED_LANE = "curated lane at"
METRES_PER_MILE = 1609.344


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


def apply(
    ways: Iterable,
    stress_by_way: dict[int, StressResult],
    tags_of: Mapping[int, Mapping[str, str]],
    urban_ways: Collection[int],
    setting_by_way: Mapping[int, list],
    pinned: Collection[int] = (),
) -> int:
    """Put the model's level on each street only the formula has rated; returns how many.
    `pinned`: the ways with a row of ours, a floor the formula already met among them."""
    ways = list(ways)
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
    for way in asked:
        rated, tags = stress_by_way[way.osm_id], tags_of.get(way.osm_id, way.tags)
        urban, census = way.osm_id in urban_ways, setting_by_way.get(way.osm_id)
        group = _group(way, tags, rated, urban, census, None)
        chances = model.chances(group, roads.others(way.osm_id, group))
        level = street_model.best_level(chances)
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
        stress_by_way[way.osm_id] = rural_floor(estimated, tags, urban=urban)
    logger.info("streets no rater has read, given the trained model's level: %d", len(asked))
    return len(asked)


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
    model = street_model.model()
    asked = [
        way
        for way in ways
        if way.osm_id in traffic
        and getattr(stress_by_way.get(way.osm_id), "estimate_miss", None) is not None
    ]
    roads = _roads(asked, ways, stress_by_way, tags_of, urban_ways, setting_by_way, traffic)
    for way in asked:
        rated, tags = stress_by_way[way.osm_id], tags_of.get(way.osm_id, way.tags)
        census, urban = setting_by_way.get(way.osm_id), way.osm_id in urban_ways
        group = _group(way, tags, rated, urban, census, traffic[way.osm_id])
        level = int(rated.tier) + (0.5 if rated.half else 0.0)
        miss = street_model.expected_miss(
            model.chances(group, roads.others(way.osm_id, group)), level
        )
        stress_by_way[way.osm_id] = replace(rated, estimate_miss=round(miss, 3))
