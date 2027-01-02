"""Side paths and protected lanes beside busy roads (the owner, 2026-11-12: protected lanes
along roads like Old Georgetown Road "are fine for experienced cyclists, they might not be
LTS 1"): an unnamed trail-class way beside a named street takes a level from that street,
1.5 beside LTS 3 or 3.5 and 2 beside LTS 4 or above (our defaults, not measured)."""

from __future__ import annotations

import pytest

from core import segment_info
from pipeline.run import apply_beside_busy_road
from routemaker import facility
from routemaker.stress import (
    BESIDE_BUSY_ROAD_RULE,
    Stress,
    StressAdjustment,
    StressResult,
    beside_busy_road_step,
    level_of,
)

PATH = StressResult(Stress.LTS1, "trail-class way (cycleway, open to bicycles)")
_LON_M = 1 / 86_700.0
ROAD = [(-77.1100, 39.0000), (-77.1100, 39.0040)]


def _east(points, metres):
    return [(lon + metres * _LON_M, lat) for lon, lat in points]


@pytest.mark.parametrize(
    ("road", "tier", "half"),
    [
        (3.0, Stress.LTS1, True),
        (3.5, Stress.LTS1, True),
        (4.0, Stress.LTS2, False),
        (4.5, Stress.LTS2, False),
        (5.0, Stress.LTS2, False),
    ],
)
def test_a_path_beside_a_busy_road_takes_a_level_from_it(road, tier, half):
    stepped = beside_busy_road_step(PATH, road)
    assert (stepped.tier, stepped.half) == (tier, half)
    words = "road rated Avoid" if road == 5.0 else f"road at LTS {road:g}"
    assert stepped.rule.startswith(f"{BESIDE_BUSY_ROAD_RULE} ({words})")


@pytest.mark.parametrize("road", [None, 1.0, 2.0, 2.5])
def test_a_path_beside_a_calm_street_or_none_stays_at_1(road):
    assert beside_busy_road_step(PATH, road) is PATH


def test_a_path_already_above_1_is_left_alone():
    gravel = StressResult(Stress.LTS2, "trail-class way (path, open to bicycles)")
    assert beside_busy_road_step(gravel, 4.0) is gravel
    half = StressResult(Stress.LTS1, "trail-class way (path)", half=True)
    assert beside_busy_road_step(half, 4.0) is half


def test_an_owner_row_on_the_path_stands():
    row = StressAdjustment(
        tier=Stress.LTS1,
        adjustment_id="test-row",
        computed_tier=Stress.LTS1,
        category="other",
        visibility="public",
        annotation_status="approved",
    )
    rated = StressResult(Stress.LTS1, "override: stress adjustment test-row", adjustment=row)
    assert beside_busy_road_step(rated, 4.0) is rated


def test_level_of_reads_an_owner_rows_half_step():
    row = StressAdjustment(
        tier=Stress.LTS3,
        adjustment_id="test-row",
        computed_tier=Stress.LTS4,
        category="other",
        visibility="public",
        annotation_status="approved",
        half=True,
    )
    assert level_of(StressResult(Stress.LTS3, "override", adjustment=row)) == 3.5
    assert level_of(StressResult(Stress.LTS3, "agency", half=True)) == 3.5
    assert level_of(StressResult(Stress.LTS4, "mixed traffic")) == 4.0


def test_the_rebuild_rates_an_unnamed_path_from_the_road_beside_it():
    ways = [
        (1, {"highway": "primary", "name": "Old Georgetown Road"}, ROAD),
        (2, {"highway": "cycleway"}, _east(ROAD, 10)),
        (3, {"highway": "cycleway", "name": "Bethesda Trolley Trail"}, _east(ROAD, -10)),
    ]
    beside = facility.side_streets(ways)
    assert set(beside) == {2}
    assert beside[2].name == "Old Georgetown Road bike lane"
    stress = {
        1: StressResult(Stress.LTS4, "mixed traffic, 40 mph"),
        2: PATH,
        3: PATH,
    }
    assert apply_beside_busy_road(stress, beside) == 1
    assert (stress[2].tier, stress[2].half) == (Stress.LTS2, False)
    # A named trail is its own route, never asked.
    assert stress[3] is PATH


def test_a_few_metres_along_a_busier_way_do_not_set_the_level():
    found = facility.SideStreet("Old Georgetown Road bike lane", {1: 950.0, 4: 50.0})
    stress = {
        1: StressResult(Stress.LTS3, "mixed traffic, 30 mph"),
        4: StressResult(Stress.LTS4, "mixed traffic, 40 mph"),
        2: PATH,
    }
    apply_beside_busy_road(stress, {2: found})
    assert (stress[2].tier, stress[2].half) == (Stress.LTS1, True)


def test_the_road_panel_says_why_in_words():
    words = segment_info.rule_words(
        f"{BESIDE_BUSY_ROAD_RULE} (road at LTS 4), trail-class way (cycleway, open to bicycles)"
    )
    assert words.startswith("Path beside a busy road (LTS 4)")


def test_what_a_short_lane_crosses_adds_nothing():
    """7th St SW, Maine Ave to I St (2026-12-31): two short lanes between two junctions. The
    junctions are rated on their own, so the lane is 1.5 beside its LTS 3 street, not 4.5."""
    from pipeline.run import rate_side_paths

    lane = [(lon, lat) for lon, lat in _east(ROAD, 10)]
    ways = [
        _Way(1, {"highway": "primary", "name": "7th Street Southwest"}, ROAD),
        _Way(2, {"highway": "cycleway", "oneway": "yes"}, lane, node_ids=(10, 11)),
        # Main roads across both of its ends, one of them by a slip lane.
        _Way(3, {"highway": "primary", "name": "Maine Avenue Southwest"}, [lane[0]], (10,)),
        _Way(4, {"highway": "primary_link"}, [lane[-1]], (11,)),
    ]
    level = StressResult(Stress.LTS3, "painted lane")
    stress = {1: level, 2: PATH, 3: level, 4: level}
    rate_side_paths(ways, stress)
    assert (stress[2].tier, stress[2].half) == (Stress.LTS1, True)


def test_the_road_panel_words_a_built_map_and_avoid_roads():
    # A map built before v0.56.0 holds the crossings in its rule until the next build.
    words = segment_info.rule_words(
        f"{BESIDE_BUSY_ROAD_RULE} (road at LTS 4; crossings score 45 a mile; crosses a slip lane),"
        " trail-class way"
    )
    assert "many or busy street and driveway crossings" in words
    assert "crosses a slip lane" in words
    avoid = segment_info.rule_words(beside_busy_road_step(PATH, 5.0).rule)
    assert avoid.startswith("Path beside a busy road (Avoid)")


def test_an_owner_row_on_the_street_sets_the_paths_level():
    row = StressAdjustment(
        tier=Stress.LTS3,
        adjustment_id="test-row",
        computed_tier=Stress.LTS4,
        category="other",
        visibility="public",
        annotation_status="approved",
        half=True,
    )
    stress = {
        1: StressResult(Stress.LTS3, "override: stress adjustment test-row", adjustment=row),
        2: PATH,
    }
    apply_beside_busy_road(stress, {2: facility.SideStreet("x bike lane", {1: 100.0})})
    assert (stress[2].tier, stress[2].half) == (Stress.LTS1, True)


# --- Order (v0.26.0 review): the step reads street levels only once they are final ----------


class _Way:
    def __init__(self, osm_id, tags, coordinates, node_ids=()):
        self.osm_id, self.tags, self.coordinates, self.node_ids = (
            osm_id,
            tags,
            coordinates,
            node_ids,
        )


def test_a_road_closed_to_cars_for_good_never_lifts_the_path_beside_it():
    from pipeline.run import car_free_tier_1, rate_side_paths

    road = _Way(1, {"highway": "residential", "name": "Beach Drive", "motor_vehicle": "no"}, ROAD)
    path = _Way(2, {"highway": "cycleway"}, _east(ROAD, 10))
    stress = {1: StressResult(Stress.LTS3, "mixed traffic, 30 mph"), 2: PATH}
    # In the rebuild's order: the car-free correction first, then the side paths.
    assert car_free_tier_1(road, stress)
    side_streets, moved = rate_side_paths([road, path], stress)
    assert set(side_streets) == {2}
    assert moved == 0
    assert stress[2] is PATH


def test_the_rebuild_rates_side_paths_after_the_car_free_and_sidewalk_corrections():
    import inspect

    from pipeline import run

    source = inspect.getsource(run)
    body = source[source.index("    def classify_facilities() -> None:") :]
    body = body[: body.index("\n    def ", 10)]
    step = body.index("rate_side_paths(context.ways, context.stress_by_way)")
    assert body.index("raise_ridden_sidewalks(") < step
    assert body.index("car_free_tier_1(way, context.stress_by_way, off_road)") < step
    overrides = source[source.index("    def apply_overrides() -> None:") :]
    overrides = overrides[: overrides.index("\n    def ", 10)]
    assert "rate_side_paths" not in overrides and "apply_beside_busy_road" not in overrides
