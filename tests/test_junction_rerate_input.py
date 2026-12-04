"""junction_rerate_input.turn_lanes: the lanes of the approach, never of the way leaving."""

import importlib.util
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "analysis" / "junction_rerate_input.py"
_SPEC = importlib.util.spec_from_file_location("junction_rerate_input", _PATH)
jri = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(jri)


def way(nodes, **tags):
    return {"nodes": nodes, "tags": tags}


def test_a_one_way_has_its_lanes_where_it_ends():
    one = way([1, 2, 3], oneway="yes", **{"turn:lanes": "left|through"})
    assert jri.turn_lanes(one, {3}) == "left|through"
    assert jri.turn_lanes(one, {1}) is None


def test_a_one_way_drawn_against_the_traffic_has_its_lanes_at_its_first_node():
    back = way([1, 2, 3], oneway="-1", **{"turn:lanes": "left|through"})
    assert jri.turn_lanes(back, {1}) == "left|through"
    assert jri.turn_lanes(back, {3}) is None


def test_a_two_way_road_has_forward_lanes_at_its_end_and_backward_at_its_start():
    both = way(
        [1, 2, 3], **{"turn:lanes:forward": "left|through", "turn:lanes:backward": "through|right"}
    )
    assert jri.turn_lanes(both, {3}) == "left|through"
    assert jri.turn_lanes(both, {1}) == "through|right"
    assert jri.turn_lanes(both, {2}) is None
