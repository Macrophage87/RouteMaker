"""routemaker.gap_wait: the wait for a gap at a crossing with no signal (Furth et al. 2026)."""

import importlib.util
from pathlib import Path

import pytest

from routemaker import gap_wait as gw

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "analysis" / "junction_rerate_input.py"
_SPEC = importlib.util.spec_from_file_location("junction_rerate_input_gap", _PATH)
jri = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(jri)


@pytest.mark.parametrize(("count", "lanes", "wait"), [(10_000, 2, 8.2), (20_000, 4, 93.7)])
def test_the_trial_values(count, lanes, wait):
    assert gw.gap_wait_s(count, lanes) - gw.STOP_START_S == pytest.approx(wait, abs=0.1)


def test_a_quiet_road_costs_about_the_stop_and_start():
    assert gw.gap_wait_s(100, 2) == pytest.approx(gw.STOP_START_S, abs=0.1)


def test_no_count_is_none_and_a_flood_is_capped():
    assert gw.gap_wait_s(None, 2) is None and gw.gap_wait_s(0, 2) is None
    assert gw.gap_wait_s(60_000, 6) == gw.gap_wait_s(1_000_000, 8) == gw.CAP_S


def test_a_width_beats_the_lane_count():
    assert gw.gap_wait_s(20_000, 4, width_ft=22) == gw.gap_wait_s(20_000, 2)


def arm(way, name, lanes=None, aadt=None, oneway=False, direction="both", **more):
    return {
        "osm_way": way,
        "name": name,
        "lanes": lanes,
        "aadt": aadt,
        "oneway": oneway,
        "direction": direction,
        **more,
    }


def junction(*legs, signal=False):
    return {
        "id": "j1",
        "control": {"traffic_signals": signal, "node_tags": None},
        "legs": [{"leg": name.lower(), "arms": arms} for name, arms in legs],
    }


TWO_WAY = junction(
    ("Big Rd", [arm(1, "Big Rd", 2, 20_000)]),
    ("Big Rd", [arm(1, "Big Rd", 2, 20_000)]),
    ("Elm St", [arm(2, "Elm St", 1, 900)]),
)


def test_a_two_way_roads_lanes_count_both_ways():
    """`lanes` is a two-way road's lanes each way (its busier side): 2 is four to cross."""
    assert gw.item_gap_wait_s(TWO_WAY) == round(gw.gap_wait_s(20_000, 4))


def test_a_divided_roads_carriageways_add_up_and_a_one_way_is_its_own():
    halves = [
        arm(3, "Pike", 3, 30_000, True, "in"),
        arm(4, "Pike", 3, 30_000, True, "out"),
        arm(3, "Pike", 3, 30_000, True, "in"),
    ]
    divided = junction(("Pike", halves), ("Pike", halves), ("Elm St", [arm(2, "Elm St")]))
    assert gw.item_gap_wait_s(divided) == round(gw.gap_wait_s(30_000, 6))
    one_way = junction(
        ("Oak St", [arm(5, "Oak St", 3, 12_000, True, "in")]), ("Elm St", [arm(2, "Elm St")])
    )
    assert gw.item_gap_wait_s(one_way) == round(gw.gap_wait_s(12_000, 3))


def test_none_at_a_signal_or_all_way_stop_or_with_no_count():
    assert gw.item_gap_wait_s(TWO_WAY | {"control": {"traffic_signals": True}}) is None
    tagged = arm(2, "Elm St", approach_tags={"highway": "traffic_signals"})
    assert (
        gw.item_gap_wait_s(junction(("Big Rd", [arm(1, "Big Rd", 2, 9000)]), ("Elm St", [tagged])))
        is None
    )
    all_way = TWO_WAY | {"control": {"node_tags": {"7": {"highway": "stop", "stop": "all"}}}}
    assert gw.item_gap_wait_s(all_way) is None
    assert (
        gw.item_gap_wait_s(
            junction(("Big Rd", [arm(1, "Big Rd", 2)]), ("Elm St", [arm(2, "Elm St")]))
        )
        is None
    )


def test_the_florida_runs_names_are_read():
    fl = {
        "control": {"traffic_signals": False},
        "legs": [
            {
                "osm_way": 1,
                "name": "Tamiami Trl",
                "through_lanes_each_way": 3,
                "oneway": False,
                "count_per_day": {"min": 30_000, "max": 40_000},
            },
            {"osm_way": 2, "name": "Elm St", "through_lanes_each_way": 1, "oneway": False},
        ],
    }
    assert gw.item_gap_wait_s(fl) == round(gw.gap_wait_s(35_000, 6))


def test_the_keys_match_the_rated_facts():
    from core import junction_rated_facts as jrf

    assert gw.LANE_KEYS == jrf.ARM_KEYS["lanes_each_way"]
    assert gw.COUNT_KEYS == jrf.ARM_KEYS["count"]


def test_the_rerate_input_adds_it():
    item = dict(TWO_WAY, osm_nodes=[10])
    ways = {1: {"tags": {}, "nodes": [10]}, 2: {"tags": {}, "nodes": [10]}}
    nodes = {10: {"lon": -77.0, "lat": 38.9, "tags": {}}}
    (out,) = jri.items_of(item, ways, nodes, {})
    assert out["gap_wait_s"] == gw.item_gap_wait_s(TWO_WAY) > 0


def test_the_rerate_items_add_it_with_todays_count():
    from core.management.commands.junction_rerate_items import refresh

    item = junction(("Big Rd", [arm(1, "Big Rd", 2, 20_000)]), ("Elm St", [arm(2, "Elm St", 1)]))
    now = {"level": 3.0, "lanes_each_way": 1, "speed_mph": 30, "count": 10_000, "facility": None}
    refresh(item, {1: [now]})
    assert item["gap_wait_s"] == round(gw.gap_wait_s(10_000, 2))
