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


def test_quiet_none_and_capped():
    assert gw.gap_wait_s(100, 2) == pytest.approx(gw.STOP_START_S, abs=0.1)
    assert gw.gap_wait_s(None, 2) is None and gw.gap_wait_s(0, 2) is None
    assert gw.gap_wait_s(60_000, 6) == gw.gap_wait_s(1_000_000, 8) == gw.CAP_S


def arm(way, lanes=None, aadt=None, direction="both", **more):
    oneway = direction != "both"
    return {"osm_way": way, "class": "secondary", "lanes": lanes, "aadt": aadt} | {
        "oneway": oneway,
        "direction": direction,
        **more,
    }


def junction(*legs):
    legs = [{"leg": name, "arms": list(arms)} for name, *arms in legs]
    return {"id": "j1", "control": {"traffic_signals": False, "node_tags": None}, "legs": legs}


ELM = ("elm", arm(2, 1, 900))
TWO_WAY = junction(("big", arm(1, 2, 20_000)), ("big", arm(1, 2)), ELM)


def test_a_two_way_roads_lanes_count_both_ways():
    """`lanes` is a two-way road's lanes each way (its busier side): 2 is four to cross."""
    assert gw.item_gap_wait_s(TWO_WAY) == round(gw.gap_wait_s(20_000, 4))


def test_a_divided_road_is_two_crossings_each_at_half_the_count():
    pike = ("pike", arm(3, 3, 30_000, "in"), arm(4, 3, 30_000, "out"))
    assert gw.item_gap_wait_s(junction(pike, pike, ELM)) == 57  # one stop and start
    assert gw.gap_wait_s(30_000, 6) == gw.CAP_S  # were it one crossing of six lanes
    one_way = junction(("oak", arm(5, 3, 12_000, "in")), ELM)
    assert gw.item_gap_wait_s(one_way) == round(gw.gap_wait_s(12_000, 3))


def test_none_where_traffic_stops_or_with_no_count():
    stop = {"approach_tags": {"highway": "stop"}}
    for item in (
        TWO_WAY | {"control": {"traffic_signals": True}},
        TWO_WAY | {"control": {"node_tags": {"7": {"highway": "stop", "stop": "all"}}}},
        junction(
            ("big", arm(1, 2, 9000)), ("elm", arm(2, approach_tags={"highway": "traffic_signals"}))
        ),
        junction(("big", arm(1, 2, 9000, **stop)), ("elm", arm(2, **stop))),
        junction(("big", arm(1, 2)), ("elm", arm(2))),
    ):
        assert gw.item_gap_wait_s(item) is None
    side_stop = junction(("big", arm(1, 2, 9000)), ("elm", arm(2, **stop)))
    assert gw.item_gap_wait_s(side_stop) == round(gw.gap_wait_s(9000, 4))


def test_the_florida_runs_names_are_read():
    from core import junction_rated_facts as jrf

    big = {"class": "trunk", "through_lanes_each_way": 1, "count_per_day": {"min": 3e4, "max": 4e4}}
    assert gw.item_gap_wait_s(junction(("tamiami", big), ELM)) == round(gw.gap_wait_s(35_000, 2))
    assert gw.LANES == jrf.ARM_KEYS["lanes_each_way"]
    assert gw.COUNT == jrf.ARM_KEYS["count"]


def test_the_first_key_an_arm_has_wins_even_if_null():
    """As junction_rated_facts: a null under the first name is "not read", not a cue to read on."""
    big = {"class": "trunk", "count_per_day": None, "aadt": 20_000, "lanes": 2}
    assert gw.item_gap_wait_s(junction(("big", big), ("elm", arm(2, 1)))) is None
    big = {"class": "trunk", "through_lanes_each_way": None, "lanes": 3, "aadt": 20_000}
    assert gw.item_gap_wait_s(junction(("big", big), ELM)) == round(gw.gap_wait_s(20_000, 2))


@pytest.mark.parametrize("count", ["12,000", "12000 (est)", " 12000 ", 12_000.0])
def test_counts_are_read_as_the_runs_write_them(count):
    big = {"class": "primary", "lanes": "2", "aadt": count}
    assert gw.item_gap_wait_s(junction(("big", big), ELM)) == round(gw.gap_wait_s(12_000, 4))


def test_a_bare_arm_leg_is_read_and_anything_else_skipped():
    """As junction_rerate_items.refresh: a leg with no `arms` is one arm; non-objects skipped."""
    item = junction(ELM)
    item["legs"] += [{"leg": "big"} | arm(1, 2, 20_000), "junk", {"leg": "x", "arms": [None, 7]}]
    assert gw.item_gap_wait_s(item) == round(gw.gap_wait_s(20_000, 4))


def test_the_rerate_input_adds_it():
    item = dict(TWO_WAY, osm_nodes=[10])
    ways = {1: {"tags": {}, "nodes": [10]}, 2: {"tags": {}, "nodes": [10]}}
    nodes = {10: {"lon": -77.0, "lat": 38.9, "tags": {}}}
    (out,) = jri.items_of(item, ways, nodes, {})
    assert out["gap_wait_s"] == gw.item_gap_wait_s(TWO_WAY) > 0


def test_the_rerate_items_add_it_with_todays_count():
    from core.management.commands.junction_rerate_items import refresh

    item = junction(("big", arm(1, 2, 20_000)), ("elm", arm(2, 1)))
    now = {"level": 3.0, "lanes_each_way": 1, "speed_mph": 30, "count": 10_000, "facility": None}
    refresh(item, {1: [now]})
    assert item["gap_wait_s"] == round(gw.gap_wait_s(10_000, 2))


def test_a_flashing_light_stops_no_one():
    lit = {"highway": "traffic_signals"}
    assert gw._is_signal(lit) and gw._is_signal({**lit, "traffic_signals": "signal"})
    assert not gw._is_signal({**lit, "traffic_signals": "blinker"})
    assert gw._is_signal({**lit, "traffic_signals": "blinker", "stop": "all"})
