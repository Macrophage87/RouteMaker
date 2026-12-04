"""The corridor report (the advocacy toolkit, 2026-12-04): a street block by block, with the
contraflow lane and the protected lane mapped beside the road that a hand-made map missed."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

if "routemaker_mcp" in sys.modules:
    mcp = sys.modules["routemaker_mcp"]
else:
    _spec = importlib.util.spec_from_file_location(
        "routemaker_mcp", Path(__file__).resolve().parents[1] / "mcp" / "routemaker_mcp.py"
    )
    mcp = importlib.util.module_from_spec(_spec)
    sys.modules["routemaker_mcp"] = mcp
    _spec.loader.exec_module(mcp)

WEST, EAST = [-77.040, 38.910], [-77.000, 38.910]
MILE = mcp.METRES_PER_MILE


def stretch(a, b, street, tier, facility=None):
    return {"kind": "stretch", "street": street, "from_mi": a, "to_mi": b, "tier": tier,
            "facility": facility}  # fmt: skip


def signal(mile, crossed=3):
    return {"m": mile * MILE, "lon": -77.03, "lat": 38.91, "control": "signal",
            "movement": "straight", "crossed_tier": crossed, "severity": None}  # fmt: skip


class FakeApi:
    """A 2-mile street: a painted lane for a mile, then a block with only a contraflow lane,
    then a stretch with a protected lane mapped beside the road, then nothing at all."""

    base = "https://routes.example"

    def __init__(self):
        self.routes: list[dict] = []
        self.lines: list[list] = []

    def route(self, body):
        self.routes.append(body)
        return {
            "geometry": {
                "type": "LineString",
                "coordinates": [body["points"][0], body["points"][-1]],
            },
            "distance_m": 2 * MILE,
            "duration_s": 720,
            "stress_m": {"2": MILE, "4": MILE},
            "stress_spans": [{"to_m": 2 * MILE}],
            "intersections": [],
            "description": [
                stretch(0.0, 1.0, "R Street", 2, "lane"),
                stretch(1.0, 1.2, "R Street", 2, None),
                stretch(1.2, 1.6, "Rhode Island Avenue", 4, None),
                stretch(1.6, 2.0, "R Street", 3, None),
            ],
            "junctions_debug": [signal(0.3), signal(0.4), signal(0.9), signal(1.7, 4)],
            "dials": {"stress": 10, "hills": 40},
        }

    def corridor(self, line):
        self.lines.append(line)
        m = mcp.haversine_mi(tuple(line[0]), tuple(line[-1])) * MILE  # the line's own metres
        per = m / 2  # metres a route mile
        return {
            "ways": [
                {"role": "on", "from_m": 1.0 * per, "to_m": 1.2 * per, "with_line": False,
                 "facility": "none", "facility_shown": "lane", "road_oneway": True,
                 "stress_tier": 2, "stress_assumed": []},
                {"role": "beside", "from_m": 1.2 * per, "to_m": 1.6 * per, "facility": "path",
                 "stress_tier": 1, "sidepath_name": "Rhode Island Avenue protected bike lane"},
                {"role": "on", "from_m": 1.6 * per, "to_m": 2.0 * per, "with_line": True,
                 "facility": "none", "stress_tier": 3, "stress_assumed": ["speed"]},
            ]
        }  # fmt: skip


@pytest.fixture
def api():
    return FakeApi()


@pytest.fixture
def tools(api):
    return mcp.Server(lambda: api, stations=[], out_dir=None)


def test_blocks_see_the_contraflow_and_the_lane_beside_the_road(tools, api) -> None:
    out = tools.call("corridor_report", {"from": WEST, "to": EAST, "both_directions": False})
    (one,) = out["directions"]
    blocks = one["blocks"]
    assert [b["on_road"] for b in blocks] == ["lane", "lane", "none", "none"]
    assert blocks[1].get("contraflow") is True and "contraflow" not in blocks[0]
    assert blocks[2]["beside"]["name"] == "Rhode Island Avenue protected bike lane"
    assert blocks[3]["assumed"] == ["speed"]
    # Only the last stretch has nothing on or beside the road.
    (gap,) = one["gaps"]
    assert gap["from_mi"] == 1.6 and gap["miles"] == 0.4 and gap["lts"] == 3
    assert one["summary"]["miles_by_facility"] == {
        "path": 0.4,
        "protected": 0.0,
        "lane": 1.2,
        "none": 0.4,
    }
    assert api.routes[0]["preset"] == "fast" and api.routes[0]["debug_junctions"] is True


def test_signals_with_where_they_are_and_how_close(tools) -> None:
    out = tools.call("corridor_report", {"from": WEST, "to": EAST, "both_directions": False})
    (one,) = out["directions"]
    signals = [j for j in one["junctions"] if j["control"] == "signal"]
    assert [j["at_mi"] for j in signals] == [0.3, 0.4, 0.9, 1.7]
    assert signals[3]["crossed_lts"] == 4 and signals[0]["lon_lat"] == [-77.03, 38.91]
    assert one["summary"]["signals"] == 4 and one["summary"]["signals_per_mile"] == 2.0
    assert one["summary"]["signal_pairs_within_0_15_mi"] == 1


def test_both_directions_by_default_and_the_other_side(tools, api) -> None:
    out = tools.call("corridor_report", {"from": WEST, "to": EAST})
    assert [d["direction"] for d in out["directions"]] == ["from to to", "to to from"]
    assert api.routes[1]["points"][0] == EAST
    assert any("OpenStreetMap" in s for s in out["the_other_side"])
    assert any("assumed" in s for s in out["the_other_side"])
    assert all(len(line) <= mcp.CORRIDOR_LINE_POINTS for line in api.lines)


def test_against_a_one_way_the_rider_has_only_its_contraflow_lane() -> None:
    """The review, 2026-12-04: a one-way's own lane or a one-way track is not the rider's
    going the other way; a trail beside the road is a path whatever its facility."""
    against = {"road_oneway": True, "with_line": False, "facility": "protected"}
    assert mcp._rider_facility(against) == "none"
    assert mcp._rider_facility({**against, "facility_shown": "lane"}) == "lane"
    assert mcp._rider_facility({**against, "with_line": True}) == "protected"
    assert mcp._beside_facility(against) is None
    assert mcp._beside_facility({"facility": "none", "is_trail_class": True}) == "path"
