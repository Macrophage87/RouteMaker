"""What an assistant needs to optimize a route (mcp/routemaker_mcp.py; the owner, 2026-11-02:
"We'd want to make sure that an llm would be able to revise a call and would have access to
routing data for optimization", for long trips and rides done often, such as a commute): the
rider's pace, roads to avoid, whether a revision helped, alternatives, the route stretch by
stretch, its legs, light and weather at the ride's time, and the rider's own saved routes."""

from __future__ import annotations

import importlib.util
import re
import sys
from datetime import UTC, date, datetime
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

MI = mcp.METRES_PER_MILE
# Along a parallel through DC: a degree of longitude is about 53.9 mi here.
LON_MI = 1 / 53.9
START = (-77.05, 38.90)


def east(miles: float) -> list[float]:
    return [round(START[0] + miles * LON_MI, 6), START[1]]


def stretch(street, a, b, tier, facility=None, surface=None, oneway=None):
    return {
        "kind": "stretch",
        "street": street,
        "from_mi": a,
        "to_mi": b,
        "from_m": round(a * MI),
        "to_m": round(b * MI),
        "tier": tier,
        "facility": facility,
        "surface": surface,
        "oneway": oneway,
    }


ENTRIES = [
    stretch("Rock Creek Trail", 0.0, 2.0, 1, "path"),
    stretch("Rock Creek Trail", 2.0, 2.5, 1, "path", "unpaved"),
    stretch("Connecticut Avenue", 2.5, 3.0, 4),
    stretch("Connecticut Avenue", 3.0, 3.1, 4),  # the same again: one segment
    stretch("Porter Street", 3.1, 4.0, 2, "lane", oneway=True),
]


def answer_for(body: dict, entries=ENTRIES, **extra) -> dict:
    """A planner's answer for the body: a straight line east, as long as the entries, the
    points reached at their place on it."""
    miles = entries[-1]["to_mi"]
    points = body["points"]
    steps = 40
    line = [east(miles * i / steps) for i in range(steps + 1)]
    # Each point is reached where the line passes it.
    ends = [round((p[0] - START[0]) / LON_MI / miles * steps) for p in points[1:]]
    stress = {"1": 2.5 * MI, "2": 0.9 * MI, "3": 0.0, "4": 0.6 * MI, "5": 0.0}
    answer = {
        "geometry": {"type": "LineString", "coordinates": line},
        "leg_ends": ends,
        "distance_m": miles * MI,
        "duration_s": 24 * 60,
        "climb_m": 30.0,
        "descent_m": 10.0,
        "junction_delay_s": 90.0,
        "time_marks": [[0.0, 0.0], [0.5, 600.0], [1.0, 1440.0]],
        "stress_m": stress,
        "facility_m": {"path": 2.5 * MI, "lane": 0.9 * MI, "none": 0.6 * MI},
        "stress_spans": [{"from_m": 0, "to_m": round(miles * MI)}],
        "description": entries,
        "intersections": [
            {
                "m": round(2.55 * MI),
                "lon": -77.0,
                "lat": 38.9,
                "severity": "red",
                "reason": "6 lanes",
            },
            {
                "m": round(3.6 * MI),
                "lon": -77.0,
                "lat": 38.9,
                "severity": "orange",
                "reason": "35 mph",
            },
        ],
        # Flat to mile 3, then 2% up to the end.
        "profile": {
            "interval_m": 30,
            "m": [0, round(3.0 * MI), round(4.0 * MI)],
            "elevation_m": [10.0, 10.0, 10.0 + 0.02 * MI],
            "grade_pct": [0.0, 0.0, 2.0],
            "climbs": [],
        },
        "steep_grades": [
            {
                "from_m": round(3.5 * MI),
                "to_m": round(3.6 * MI),
                "direction": "up",
                "level": "steep",
                "grade_pct": 9,
                "text": "x",
            }
        ],
        "road_hazards": [
            {
                "from_m": round(3.2 * MI),
                "to_m": round(3.3 * MI),
                "kinds": ["rails"],
                "road": "Porter Street",
                "text": "x",
            }
        ],
        "dials": {"stress": body.get("stress", 70), "hills": 0},
        "attribution": [],
    }
    answer.update(extra)
    return answer


class FakeApi:
    """The site, answering in this process: plans, links and the rider's own My routes."""

    base = "https://routes.example"

    def __init__(self):
        self.routes: list[dict] = []
        self.weather: list[list] = []
        self.saved: dict[int, dict] = {}
        self.candidates: list[dict] = []

    def route(self, body: dict) -> dict:
        self.routes.append(body)
        out = answer_for(body)
        if body.get("candidates"):
            out["candidates"] = self.candidates
        return out

    def share(self, body: dict) -> str:
        return body["id"]

    def geocode(self, query, near=None):
        return [{"name": query, "label": query, "lon": START[0], "lat": START[1]}]

    def closures_map(self, box, permits):
        return []

    def weather_check(self, points):
        self.weather.append(points)
        return {
            "alerts": [
                {
                    "id": "a",
                    "event": "Wind Advisory",
                    "severity": "Moderate",
                    "url": "https://forecast.weather.gov/x",
                }
            ],
            "rain": {
                "index": 1,
                "offset_s": 600,
                "starts_in_s": 900,
                "inches": 0.02,
                "heavy": False,
            },
            "unchecked": [],
        }

    def saved_routes(self):
        return [
            {k: v for k, v in r.items() if k not in ("inputs", "answer")}
            for r in self.saved.values()
        ]

    def saved_route(self, route_id):
        return self.saved[route_id]


@pytest.fixture
def api():
    return FakeApi()


@pytest.fixture
def tools(api):
    return mcp.Server(lambda: api, stations=[], out_dir=None)


def plan(tools, **extra):
    return tools.call("plan_route", {"points": [east(0), east(4)], "trim_spurs": False, **extra})


# --- Revising: pace, roads to avoid, whether it helped ----------------------------------------


def test_the_rider_s_pace_times_the_route_and_can_be_set_back(tools, api) -> None:
    first = plan(tools, pace_mph=12)
    assert api.routes[-1]["cycling_speed_kmh"] == pytest.approx(19.3)
    tools.call("revise_route", {"draft_id": first["draft_id"], "stress": 80})
    assert api.routes[-1]["cycling_speed_kmh"] == pytest.approx(19.3)  # kept as revised
    tools.call("revise_route", {"draft_id": first["draft_id"], "clear_settings": ["pace_mph"]})
    assert "cycling_speed_kmh" not in api.routes[-1]
    with pytest.raises(mcp.ToolError, match="pace_mph is 5 to 31"):
        plan(tools, pace_mph=60)


def test_a_road_the_draft_rides_is_avoided_by_name_and_stays_avoided(tools, api) -> None:
    first = plan(tools)
    out = tools.call(
        "revise_route", {"draft_id": first["draft_id"], "avoid": [{"road": "connecticut avenue"}]}
    )
    lines = api.routes[-1]["blocked_lines"]
    assert len(lines) == 1
    # Miles 2.5 to 3.1, cut back at each end so the junctions joining it stay open.
    assert lines[0][0][0] == pytest.approx(east(2.52)[0], abs=1e-4)
    assert lines[0][-1][0] == pytest.approx(east(3.08)[0], abs=1e-4)
    assert len(lines[0]) <= mcp.AVOID_LINE_POINTS
    # The asked name, and the stretches it matched (hunt 4 L4-3).
    assert any(
        "connecticut avenue miles 2.5 to 3.1 (matched: Connecticut Avenue)" in n
        for n in out["notes"]
    )
    # Revised again, the road is still left out; forgotten only when asked.
    again = tools.call("revise_route", {"draft_id": out["draft_id"], "stress": 90})
    assert api.routes[-1]["blocked_lines"] == lines
    tools.call("revise_route", {"draft_id": again["draft_id"], "clear_settings": ["avoid"]})
    assert "blocked_lines" not in api.routes[-1]


def _glenmont_plan() -> mcp.Plan:
    """Hunt 4 L4-3, Glenmont to Wheaton: the draft rides the path beside Georgia Avenue and a
    cycletrack named for it, and a little of the road itself with its painted lane."""
    entries = [
        stretch("Georgia Avenue", 0.0, 0.06, 4),
        stretch("path beside Georgia Avenue", 0.06, 0.21, 1, "path"),
        stretch("Georgia Avenue bike lane", 0.21, 0.26, 1, "path"),
        stretch("path beside Georgia Avenue", 0.26, 0.55, 1, "path"),
        stretch("service road beside Georgia Avenue", 0.55, 0.6, 2),
        stretch("Georgia Avenue", 0.6, 0.7, 3, "lane"),
        stretch("Reedie Drive", 0.7, 1.9, 2),
    ]
    return mcp.Plan(
        [tuple(east(0)), tuple(east(1.9))],
        [],
        "default",
        answer_for({"points": [east(0), east(1.9)]}, entries),
        None,
        {},
    )


def test_avoiding_a_road_by_name_keeps_the_separate_ways_beside_it() -> None:
    """Hunt 4 L4-3: avoid {road: 'Georgia Avenue'} blocked 'path beside Georgia Avenue'. The
    owner, 2026-11-09, of matching only the road and its own painted lane: "We can keep that
    approach." The road and its lane go; the side path, the service road beside it and the
    cycletrack named for it stay, and the note names what was matched."""
    p = _glenmont_plan()
    lines, said = mcp.avoid_lines(p, [{"road": "Georgia Avenue"}])
    assert len(lines) == 2
    assert said == [
        "Georgia Avenue miles 0.02 to 0.04 (matched: Georgia Avenue)",
        "Georgia Avenue miles 0.6 to 0.7 (matched: Georgia Avenue)",
    ]
    # Every blocked line lies on the road's own stretches, none on the side path.
    for line in lines:
        for lon, _ in line:
            mi = (lon - START[0]) / LON_MI
            assert mi <= 0.06 + 1e-3 or 0.6 - 1e-3 <= mi <= 0.7 + 1e-3, mi
    # Named in full, the side path goes.
    lines, said = mcp.avoid_lines(p, [{"road": "path beside Georgia Avenue"}])
    assert said == [
        "path beside Georgia Avenue miles 0.1 to 0.2 (matched: path beside Georgia Avenue)",
        "path beside Georgia Avenue miles 0.3 to 0.5 (matched: path beside Georgia Avenue)",
    ]


def test_a_stretch_too_short_for_a_tenth_reads_in_hundredths_or_feet() -> None:
    """L4-3's note read "miles 0.0 to 0.0" for a short stretch: a hundredth then, and its
    length where even that rounds to one number."""
    assert mcp._mile_range(0.6, 0.7) == "miles 0.6 to 0.7"
    assert mcp._mile_range(0.02, 0.04) == "miles 0.02 to 0.04"
    assert mcp._mile_range(1.001, 1.004) == "at mile 1.00 (16 ft)"


@pytest.mark.parametrize("tail", ["bike lanes", "bike path"])
def test_bike_lanes_and_bike_path_ways_are_separate(tail: str) -> None:
    """A way labelled "<road> bike lanes" or "<road> bike path" is a way of its own beside
    the road, as "<road> bike lane" is, and stays when the road is avoided by name."""
    entries = [
        stretch("Georgia Avenue", 0.0, 0.3, 4),
        stretch(f"Georgia Avenue {tail}", 0.3, 0.8, 1, "path"),
        stretch("Reedie Drive", 0.8, 1.5, 2),
    ]
    p = mcp.Plan(
        [tuple(east(0)), tuple(east(1.5))], [], "default",
        answer_for({"points": [east(0), east(1.5)]}, entries), None, {},
    )  # fmt: skip
    _, said = mcp.avoid_lines(p, [{"road": "Georgia Avenue"}])
    assert said == ["Georgia Avenue miles 0.0 to 0.3 (matched: Georgia Avenue)"]


def test_a_road_ridden_only_beside_says_so() -> None:
    entries = [
        stretch("path beside Georgia Avenue", 0.0, 0.5, 1, "path"),
        stretch("Reedie Drive", 0.5, 1.0, 2),
    ]
    p = mcp.Plan(
        [tuple(east(0)), tuple(east(1))], [], "default",
        answer_for({"points": [east(0), east(1)]}, entries), None, {},
    )  # fmt: skip
    with pytest.raises(mcp.ToolError, match="only 'path beside Georgia Avenue'"):
        mcp.avoid_lines(p, [{"road": "Georgia Avenue"}])


def test_a_mile_range_or_a_line_is_avoided_and_a_road_not_ridden_is_refused(tools, api) -> None:
    first = plan(tools)
    tools.call(
        "revise_route",
        {"draft_id": first["draft_id"], "avoid": [{"from_mi": 1.0, "to_mi": 2.0}]},
    )
    assert len(api.routes[-1]["blocked_lines"]) == 1
    # Never past the draft's end: a range beyond it is refused, one running off it is cut.
    with pytest.raises(mcp.ToolError, match="on the draft"):
        tools.call(
            "revise_route", {"draft_id": first["draft_id"], "avoid": [{"from_mi": 5, "to_mi": 50}]}
        )
    tools.call(
        "revise_route", {"draft_id": first["draft_id"], "avoid": [{"from_mi": 3.5, "to_mi": 50}]}
    )
    assert api.routes[-1]["blocked_lines"][0][-1][0] <= east(4)[0] + 1e-6
    with pytest.raises(mcp.ToolError, match="does not ride 'Elm Street'"):
        tools.call(
            "revise_route", {"draft_id": first["draft_id"], "avoid": [{"road": "Elm Street"}]}
        )
    # A new plan has no draft to read roads from: lines only.
    with pytest.raises(mcp.ToolError, match="plan first"):
        plan(tools, avoid=[{"road": "Connecticut Avenue"}])
    plan(tools, avoid=[{"line": [east(2.6), east(3.0)]}])
    assert api.routes[-1]["blocked_lines"] == [[east(2.6), east(3.0)]]


def test_at_most_ten_roads_are_avoided_the_latest_kept(tools, api) -> None:
    draft = plan(tools)
    for k in range(12):
        draft = tools.call(
            "revise_route",
            {
                "draft_id": draft["draft_id"],
                "avoid": [{"from_mi": 0.1 + 0.3 * k, "to_mi": 0.3 + 0.3 * k}],
            },
        )
    assert len(api.routes[-1]["blocked_lines"]) == mcp.MAX_AVOID
    assert any("earliest were let go" in n for n in draft["notes"])


def test_a_revision_says_each_figure_before_and_after(tools, api) -> None:
    first = plan(tools)
    out = tools.call("revise_route", {"draft_id": first["draft_id"], "stress": 90})
    change = out["changed_from_previous"]
    assert set(change) >= {
        "miles",
        "minutes",
        "climb_ft",
        "miles_lts_3_up",
        "unpaved_mi",
        "very_high_junctions",
        "junction_wait_minutes",
        "turns",
    }
    assert change["miles_lts_4_up"] == {"before": 0.6, "after": 0.6, "change": 0.0}


def test_a_line_the_rider_has_is_followed_until_points_reshape_it(tools, api) -> None:
    polyline = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"  # Google's example line, precision 5 read as 6
    line = mcp.decode_polyline(polyline)
    out = tools.call("plan_route", {"follow": {"polyline": polyline, "exact": True}})
    sent = api.routes[-1]
    assert sent["follow"] == polyline and sent["follow_exact"] is True
    assert sent["points"] == [line[0], line[-1]]
    with pytest.raises(mcp.ToolError, match="leave points"):
        tools.call("plan_route", {"follow": {"polyline": polyline}, "points": [east(0), east(1)]})
    # Another ride type rides the same line: the line is the rider's, not the ride type's.
    tools.call("revise_route", {"draft_id": out["draft_id"], "preset": "road-bike"})
    assert api.routes[-1]["follow"] == polyline
    moved = tools.call(
        "revise_route",
        {"draft_id": out["draft_id"], "add_points": [{"point": east(2), "after": 0}]},
    )
    assert "follow" not in api.routes[-1]
    assert any("no longer along the followed line" in n for n in moved["notes"])


# --- Routing data ---------------------------------------------------------------------------


def test_alternatives_come_back_as_drafts_of_their_own(tools, api) -> None:
    # The site's candidates: other routes from the same search, at the same settings, with no
    # figures against the chosen one (core.routing: `_answer(found, None, True)` and a rank).
    other = answer_for({"points": [east(0), east(4)]}, distance_m=4.4 * MI, duration_s=27 * 60)
    other["geometry"]["coordinates"][20] = [east(2)[0], START[1] + 0.003]
    api.candidates = [{**other, "rank": 2}]
    out = plan(tools, alternatives=True)
    assert api.routes[0]["candidates"] is True
    alt = out["alternatives"]["routes"][0]
    assert alt["rank"] == 2 and alt["extra_miles"] == 0.4 and alt["extra_minutes"] == 3.0
    assert alt["figures"]["miles"] == 4.4 and alt["main_roads"][0] == "Rock Creek Trail"
    assert tools.call("route_segments", {"draft_id": alt["draft_id"]})["segments"]
    # Revised (a new pace), it follows its own line rather than becoming the chosen route.
    tools.call("revise_route", {"draft_id": alt["draft_id"], "pace_mph": 14})
    sent = api.routes[-1]
    assert sent["candidates"] is False and sent["cycling_speed_kmh"] == pytest.approx(22.5)
    assert mcp.decode_polyline(sent["follow"])[20] == other["geometry"]["coordinates"][20]
    # Its points changed, it is planned through them.
    tools.call(
        "revise_route",
        {"draft_id": alt["draft_id"], "move_points": [{"index": 1, "to": east(3.9)}]},
    )
    assert "follow" not in api.routes[-1]


def test_an_alternative_keeps_the_stops_names(tools, api) -> None:
    api.candidates = [{**answer_for({"points": [east(0), east(2), east(4)]}), "rank": 2}]
    points = ";".join(f"{lon:.5f},{lat:.5f}" for lon, lat in (east(0), east(2), east(4)))
    link = f"#p={points}&preset=default&v=2&stress=70&hills=0&sn=1:Cafe"
    opened = tools.call("open_link", {"link": link})
    out = tools.call("revise_route", {"draft_id": opened["draft_id"], "alternatives": True})
    alt = out["alternatives"]["routes"][0]["draft_id"]
    assert tools.drafts.get(alt).plan.names == {1: "Cafe"}


# A trip past the router's alternatives (30 km, 19 mi, start to end).
LONG = [east(0), east(25)]
LONG_ENTRIES = [stretch("Rock Creek Trail", 0.0, 25.0, 1, "path")]


def long_trip(api, corridors: list[dict]) -> None:
    """The site's answer on LONG: its other corridors where they are asked for."""

    def route(body: dict) -> dict:
        api.routes.append(body)
        out = answer_for(body, LONG_ENTRIES)
        if body.get("corridors"):
            out["candidates"] = corridors
        return out

    api.route = route


def test_a_long_trips_alternatives_are_its_other_corridors(tools, api) -> None:
    # Stephen, 2026-12-22: "Have the MCP server present options too". Both are asked, in one
    # plan; the site decides whether a trip is long enough for its other corridors.
    other = answer_for({"points": LONG}, LONG_ENTRIES, distance_m=27 * MI)
    long_trip(api, [{**other, "rank": 2, "corridor": {"name": "BWI Trail"}}])
    out = tools.call("plan_route", {"points": LONG, "trim_spurs": False, "alternatives": True})
    (sent,) = api.routes
    assert sent["corridors"] is True and sent["candidates"] is True
    (row,) = out["alternatives"]["routes"]
    assert row["corridor"] == "BWI Trail" and row["extra_miles"] == 2.0
    assert row["draft_id"] != out["draft_id"] and "note" not in out["alternatives"]
    assert "corridors" not in out["settings_used"]
    # Revised with alternatives, the same.
    tools.call("revise_route", {"draft_id": out["draft_id"], "pace_mph": 14, "alternatives": True})
    assert api.routes[-1]["corridors"] is True
    # A short trip asks the same; the site answers its own candidates there.
    plan(tools, alternatives=True)
    assert api.routes[-1]["candidates"] is True and api.routes[-1]["corridors"] is True


def test_a_long_trip_with_no_other_corridor_says_so_shortly(tools, api) -> None:
    long_trip(api, [])
    out = tools.call("plan_route", {"points": LONG, "trim_spurs": False, "alternatives": True})
    assert out["alternatives"] == {"routes": [], "note": "no other route found"}
    assert out["draft_id"]


def test_an_alternative_says_its_own_mountain_bike_trail_reading(tools, api) -> None:
    # Routing hunt 4, M4-1: each route offered says the trail above the rider's level.
    other = answer_for({"points": [east(0), east(4)]}, distance_m=4.4 * MI, duration_s=27 * 60)
    other["mtb"] = {"max_level": 1, "over_level_m": 0.3 * MI, "trail_m": 2.0 * MI}
    api.candidates = [{**other, "rank": 2}]
    alt = plan(tools, alternatives=True)["alternatives"]["routes"][0]
    assert alt["mtb"][0].startswith("This route uses 0.3 mi (0.5 km) of trail harder than")


def test_an_avoid_on_an_alternative_plans_through_its_points_round_it(tools, api) -> None:
    """The round 4 hunt, L4-1: an avoid on an alternative's draft kept following its line, which
    the site's map matching rides whatever is avoided, while the answer said the road was left
    out. Now it plans through its points with the road left out, and says so."""
    other = answer_for({"points": [east(0), east(4)]}, distance_m=4.4 * MI, duration_s=27 * 60)
    api.candidates = [{**other, "rank": 2}]
    alt = plan(tools, alternatives=True)["alternatives"]["routes"][0]
    tools.call("revise_route", {"draft_id": alt["draft_id"], "pace_mph": 14})
    assert api.routes[-1]["follow"] and "follow_alternative" not in api.routes[-1]
    out = tools.call(
        "revise_route", {"draft_id": alt["draft_id"], "avoid": [{"from_mi": 1.0, "to_mi": 1.5}]}
    )
    sent = api.routes[-1]
    assert "follow" not in sent and sent["blocked_lines"]
    assert any("no longer along the alternative's line" in n for n in out["notes"])


def test_an_avoid_on_the_rider_s_own_line_is_refused(tools, api) -> None:
    """The round 4 hunt, L4-1: a followed line is ridden as it is, so an avoid on it is refused
    rather than answered as left out while the route still rides it."""
    polyline = mcp.encode_polyline([east(0), east(2), east(4)])
    line = [east(1), east(1.5)]
    with pytest.raises(mcp.ToolError, match="cannot avoid a road"):
        tools.call("plan_route", {"follow": {"polyline": polyline}, "avoid": [{"line": line}]})
    out = tools.call("plan_route", {"follow": {"polyline": polyline}})
    count = len(api.routes)
    with pytest.raises(mcp.ToolError, match="cannot be avoided"):
        tools.call(
            "revise_route", {"draft_id": out["draft_id"], "avoid": [{"from_mi": 1, "to_mi": 2}]}
        )
    assert len(api.routes) == count


def test_a_link_that_plans_again_without_the_followed_line_says_so(tools, api) -> None:
    """The round 4 hunt, L4-6: when the share failed, the plain link plans a new route without
    the followed line, yet the answer said the link opens this exact route."""

    def refused(body):
        raise mcp.ToolError("the exact route was not kept (429): Too many requests")

    api.share = refused
    polyline = mcp.encode_polyline([east(0), east(2), east(4)])
    out = tools.call("plan_route", {"follow": {"polyline": polyline}})
    assert not any("opens this exact route" in n for n in out["notes"])
    assert any(
        "plans a new route when opened, without the line followed" in n for n in out["notes"]
    )
    plain = plan(tools)
    assert any("can differ a little" in n for n in plain["notes"])


def test_the_summary_and_road_list_say_unpaved_miles_and_junction_waits(tools) -> None:
    out = plan(tools)
    assert out["summary"]["unpaved"].startswith("0.5 mi")
    assert out["summary"]["junction_waits"] == "2 min"
    trail = next(r for r in out["roads"] if r["road"] == "Rock Creek Trail")
    assert trail["unpaved_mi"] == 0.5
    assert out["steep_grades"][0]["grade_pct"] == 9
    assert out["road_hazards"][0]["kinds"] == ["rails"]


def test_turns_are_counted_as_the_app_counts_them() -> None:
    entries = [
        {**stretch("Rock Creek Trail", 0.0, 1.0, 1, "path"), "turn": {"movement": "depart"}},
        {**stretch("Porter Street", 1.0, 2.0, 2), "turn": {"movement": "left"}},
        {**stretch("Porter Street", 2.0, 2.5, 2), "turn": {"movement": "straight"}},
        {**stretch("Ross Drive", 2.5, 3.0, 2), "turn": {"movement": "bear_right"}},
        {"kind": "climb", "turn": {"movement": "left"}},
    ]
    answer = {"description": entries}
    assert mcp.turn_count(answer) == 2
    assert mcp.figures(answer)["turns"] == 2
    assert mcp.summary({**answer, "distance_m": 4800.0})["turns"] == 2
    # An answer with no directions: not said, never a guessed 0.
    assert mcp.turn_count({}) is None
    assert "turns" not in mcp.figures({})
    assert "turns" not in mcp.summary({"distance_m": 4800.0})


def test_a_climb_the_site_does_not_know_is_left_out() -> None:
    walk = {"distance_m": 900.0, "climb_m": 0.0, "descent_m": 0.0, "profile": None}
    assert "climb" not in mcp.summary(walk) and "climb_ft" not in mcp.figures(walk)
    level = {**walk, "profile": {"m": [0, 900], "elevation_m": [5, 5], "grade_pct": [0, 0]}}
    assert mcp.summary(level)["climb"].startswith("0 ft") and mcp.figures(level)["climb_ft"] == 0


def test_fewer_turns_and_all_paved_are_sent_kept_and_said_missing_from_the_link(tools, api) -> None:
    out = tools.call(
        "plan_route", {"points": [east(0), east(4)], "fewer_turns": True, "wait_weight": 4}
    )
    assert api.routes[-1]["fewer_turns"] is True
    assert api.routes[-1]["wait_weight"] == 4
    assert "paved" not in api.routes[-1]
    # Since Plan's Ride settings took them (2026-11-20), Fewer turns and the wait weight
    # ride in the link.
    assert "fewerturns=1" in out["link"] and "waits=4" in out["link"]
    assert not any("Fewer turns" in n or "waits" in n for n in out.get("notes") or [])
    turns = tools.call("plan_route", {"points": [east(0), east(4)], "turn_cost_s": 0})
    assert api.routes[-1]["turn_cost_s"] == 0
    assert "&turns=0" in turns["link"]
    tools.call("revise_route", {"draft_id": turns["draft_id"], "fewer_turns": True})
    assert api.routes[-1]["fewer_turns"] is True and "turn_cost_s" not in api.routes[-1]
    plain = re.sub(r"/s/\w+#", "/#", turns["link"]).split("&route=")[0]
    tools.call("open_link", {"link": plain})
    assert api.routes[-1]["turn_cost_s"] == 0
    bends = tools.call("plan_route", {"points": [east(0), east(4)], "bend_weight": 2.5})
    assert api.routes[-1]["bend_weight"] == 2.5 and "&bends=2.5" in bends["link"]
    tools.call("open_link", {"link": re.sub(r"/s/\w+#", "/#", bends["link"]).split("&route=")[0]})
    assert api.routes[-1]["bend_weight"] == 2.5
    # Half steps ride in the link as they are (the owner, 2026-11-20: "maybe put some
    # fractional levels too, like half"); a weight between them opens rounded, and the notes
    # say so.
    half = tools.call("plan_route", {"points": [east(0), east(4)], "wait_weight": 2.5})
    assert "waits=2.5" in half["link"]
    assert not any("exact wait weight" in n for n in half.get("notes") or [])
    odd = tools.call("plan_route", {"points": [east(0), east(4)], "wait_weight": 2.3})
    assert "waits=2.5" in odd["link"]
    assert any("exact wait weight" in n for n in odd["notes"])
    # Just above 1 rounds to the ride type's own 1x: no waits= in the link, and said.
    low = tools.call("plan_route", {"points": [east(0), east(4)], "wait_weight": 1.2})
    assert "waits=" not in low["link"]
    assert any("exact wait weight" in n for n in low["notes"])
    # Above 5 is planned at 5, as the link says: nothing lost.
    high = tools.call("plan_route", {"points": [east(0), east(4)], "wait_weight": 7})
    assert "waits=5" in high["link"]
    assert not any("exact wait weight" in n for n in high.get("notes") or [])
    paved = tools.call("plan_route", {"points": [east(0), east(4)], "paved": True})
    # Surface's Paved only rides in the link on a bike of the rider's own (#1386, #1388).
    assert "paved=1" in paved["link"]
    assert not any("All paved" in n for n in paved.get("notes") or [])
    # A revision keeps it, as Keep to roads; a new ride type too; clear_settings drops it.
    tools.call("revise_route", {"draft_id": out["draft_id"], "paved": True})
    assert api.routes[-1]["fewer_turns"] is True and api.routes[-1]["paved"] is True
    tools.call("revise_route", {"draft_id": out["draft_id"], "preset": "gravel"})
    assert api.routes[-1]["fewer_turns"] is True
    tools.call("revise_route", {"draft_id": out["draft_id"], "clear_settings": ["fewer_turns"]})
    assert "fewer_turns" not in api.routes[-1]


def test_the_route_is_read_stretch_by_stretch(tools) -> None:
    draft = plan(tools)
    out = tools.call("route_segments", {"draft_id": draft["draft_id"]})
    roads = [(s["road"], s["from_mi"], s["to_mi"]) for s in out["segments"]]
    assert roads == [
        ("Rock Creek Trail", 0.0, 2.0),
        ("Rock Creek Trail", 2.0, 2.5),
        ("Connecticut Avenue", 2.5, 3.1),
        ("Porter Street", 3.1, 4.0),
    ]
    trail, unpaved, avenue, porter = out["segments"]
    assert unpaved["surface"] == "unpaved" and "surface" not in trail
    assert avenue["lts"] == 4 and avenue["facility"] == "street"
    assert porter["facility"] == "lane" and porter["one_way"] is True
    assert porter["grade_pct"] == pytest.approx(2.0, abs=0.1)
    assert porter["climb_ft"] == pytest.approx(0.02 * 0.9 * MI * mcp.FEET_PER_METRE, abs=2)
    # The site's own clock: 10 min to mile 2, 14 more to mile 4.
    assert trail["minutes"] == pytest.approx(10.0, abs=0.1)
    assert [j["level"] for j in out["junctions"]] == ["very high", "higher"]
    assert out["junctions"][0]["road"] == "Connecticut Avenue"
    assert "next_from_mi" not in out


def test_a_long_route_is_read_in_pages(tools) -> None:
    draft = plan(tools)
    first = tools.call("route_segments", {"draft_id": draft["draft_id"], "max_rows": 5})
    assert len(first["segments"]) == 4 and "next_from_mi" not in first
    part = tools.call(
        "route_segments", {"draft_id": draft["draft_id"], "from_mi": 2.6, "to_mi": 3.4}
    )
    assert [s["road"] for s in part["segments"]] == ["Connecticut Avenue", "Porter Street"]
    assert part["segments"][0]["from_mi"] == 2.6 and part["segments"][-1]["to_mi"] == 3.4
    assert part["road_hazards"] and "steep_grades" not in part
    with pytest.raises(mcp.ToolError, match="to_mi is past from_mi"):
        tools.call("route_segments", {"draft_id": draft["draft_id"], "from_mi": 2, "to_mi": 1})


def test_rows_are_cut_into_pages_with_where_the_next_starts() -> None:
    entries = [stretch(f"Street {k}", k * 0.1, (k + 1) * 0.1, 2) for k in range(30)]
    p = mcp.Plan(
        [tuple(east(0)), tuple(east(3))],
        [],
        "default",
        answer_for({"points": [east(0), east(3)]}, entries),
        None,
        {},
    )
    out = mcp.route_segments(p, 0.0, None, 10)
    assert len(out["segments"]) == 10 and out["next_from_mi"] == pytest.approx(1.0)
    assert out["to_mi"] == pytest.approx(1.0)


def test_a_segment_says_its_miles_on_bridges() -> None:
    # The owner, 2026-11-27: a path over Rock Creek read as one down to the creek.
    over = {**stretch("path", 1.0, 1.2, 1, "path"), "bridge_m": round(0.1 * MI)}
    entries = [stretch("P Street", 0.0, 1.0, 2), over, stretch("N Street", 1.2, 2.0, 1)]
    p = mcp.Plan(
        [tuple(east(0)), tuple(east(2))],
        [],
        "default",
        answer_for({"points": [east(0), east(2)]}, entries),
        None,
        {},
    )
    segments = mcp.route_segments(p)["segments"]
    assert [s.get("bridge_mi") for s in segments] == [None, pytest.approx(0.1, abs=0.005), None]
    # Half the stretch read: half its bridge, shared out evenly.
    part = mcp.route_segments(p, 1.1)["segments"][0]
    assert part["bridge_mi"] == pytest.approx(0.05, abs=0.005)
    # A 12 m footbridge is under 0.01 mi and still said.
    short = {**over, "bridge_m": 12}
    p.answer["description"] = [entries[0], short, entries[2]]
    assert mcp.route_segments(p)["segments"][1]["bridge_mi"] == 0.01


def test_legs_run_between_stops_not_via_points(tools) -> None:
    out = tools.call(
        "plan_route",
        {"points": [east(0), east(1), east(2), east(4)], "via_points": [1], "trim_spurs": False},
    )
    legs = out["legs"]
    assert [(leg["from_point"], leg["to_point"]) for leg in legs] == [(0, 2), (2, 3)]
    assert sum(leg["miles"] for leg in legs) == pytest.approx(4.0, abs=0.1)
    assert legs[1]["miles_lts_3_up"] == pytest.approx(0.6, abs=0.05)
    # No stops between the ends: no legs.
    assert "legs" not in plan(tools)


def test_a_loops_legs_end_back_at_the_start(tools, api, monkeypatch) -> None:
    # A loop's line has one leg more than its points' own, back to the start.
    def route(body: dict) -> dict:
        return answer_for(body, leg_ends=[10, 20, 40], loop={"overlap_pct": 4.0})

    monkeypatch.setattr(api, "route", route)
    out = tools.call("plan_route", {"points": [east(0), east(1), east(2)], "loop": True})
    legs = [(leg["from_point"], leg["to_point"], leg["miles"]) for leg in out["legs"]]
    assert legs == [(0, 1, 1.0), (1, 2, 1.0), (2, 0, 2.0)]


# --- Light and weather ----------------------------------------------------------------------


def test_dawn_and_dusk_in_dc_are_civil_twilight() -> None:
    dawn, dusk = mcp.twilight(date(2026, 11, 3), -77.04, 38.9)
    # Sunrise about 6:37 and sunset about 5:03 EST that day; civil twilight some 28 minutes
    # either side, to the equation's minute or two.
    assert mcp.eastern(dawn)[-5:] in {f"06:{m:02d}" for m in range(4, 15)}
    assert mcp.eastern(dusk)[-5:] in {f"17:{m:02d}" for m in range(26, 37)}


def test_a_time_with_no_zone_is_new_york_s() -> None:
    assert mcp.parse_depart("2026-11-03T05:30") == datetime(2026, 11, 3, 10, 30, tzinfo=UTC)
    assert mcp.parse_depart("2026-07-03T05:30") == datetime(2026, 7, 3, 9, 30, tzinfo=UTC)
    assert mcp.parse_depart("2026-11-03T05:30Z") == datetime(2026, 11, 3, 5, 30, tzinfo=UTC)
    # The mornings the clocks change: EST from 2 AM on 2026-11-01, EDT from 2 AM on 2026-03-08.
    assert mcp.parse_depart("2026-11-01T10:00") == datetime(2026, 11, 1, 15, 0, tzinfo=UTC)
    assert mcp.parse_depart("2026-03-08T09:00") == datetime(2026, 3, 8, 13, 0, tzinfo=UTC)
    with pytest.raises(mcp.ToolError, match="ISO 8601"):
        mcp.parse_depart("tomorrow")


def test_new_york_s_clock_without_tz_data_follows_the_us_rule(monkeypatch) -> None:
    import zoneinfo

    def missing(_name):
        raise zoneinfo.ZoneInfoNotFoundError("no data")

    monkeypatch.setattr(zoneinfo, "ZoneInfo", missing)
    assert mcp.eastern(datetime(2026, 11, 3, 10, 30, tzinfo=UTC)) == "2026-11-03 05:30"
    assert mcp.eastern(datetime(2026, 7, 3, 10, 30, tzinfo=UTC)) == "2026-07-03 06:30"


def test_a_dark_commute_says_so_and_checks_the_weather_along_it(tools, api) -> None:
    draft = plan(tools)
    soon = datetime.now(UTC).replace(microsecond=0)
    # An hour before dawn today, if that is still ahead; the check works either way.
    out = tools.call(
        "ride_conditions", {"draft_id": draft["draft_id"], "depart_at": soon.isoformat()}
    )
    assert out["start"]["light"] in ("light", "dark") and out["finish"]["dawn"]
    points = api.weather[-1]
    assert 2 <= len(points) <= mcp.WEATHER_POINTS
    assert [p[2] for p in points] == sorted(p[2] for p in points)
    assert points[-1][2] == pytest.approx(24 * 60, abs=5)
    weather = out["weather"]
    assert weather["checked"] and weather["alerts"][0]["event"] == "Wind Advisory"
    assert weather["first_rain"]["at_mi"] == pytest.approx(4.0 / (len(points) - 1), abs=0.1)


def test_a_forecast_storm_or_gale_is_said_with_its_mile(tools, api, monkeypatch) -> None:
    draft = plan(tools)
    found = {"index": 1, "offset_s": 600, "starts_in_s": 900}
    answer = {
        "alerts": [],
        "rain": None,
        "storm": {**found, "hail": True},
        "gale": {**found, "gust_mph": 48},
    }
    monkeypatch.setattr(api, "weather_check", lambda points: answer)
    weather = tools.call("ride_conditions", {"draft_id": draft["draft_id"]})["weather"]
    assert weather["first_rain"] is None
    storm, gale = weather["first_thunderstorm"], weather["first_gale"]
    assert storm["at_mi"] == gale["at_mi"] > 0 and storm["starts"] == gale["starts"]
    assert storm["hail"] is True and gale["gust_mph"] == 48


def test_a_ride_in_the_dark_asks_for_lights(tools, api) -> None:
    draft = plan(tools)
    out = tools.call(
        "ride_conditions", {"draft_id": draft["draft_id"], "depart_at": "2030-01-15T05:00"}
    )
    assert out["start"]["light"] == "dark" and "lights" in out["lights_needed"]
    # Past the forecasts: no weather asked.
    assert out["weather"]["checked"] is False and not api.weather


# --- My routes ------------------------------------------------------------------------------


def saved(route_id: int, name: str, kept_answer=True) -> dict:
    ends = f"{east(0)[0]:.5f},{START[1]:.5f};{east(4)[0]:.5f},{START[1]:.5f}"
    fragment = f"#p={ends}&preset=default&v=2&stress=80&hills=0"
    return {
        "id": route_id,
        "name": name,
        "source": "plan",
        "distance_m": 4 * MI,
        "preset": "default",
        "updated_at": "2026-11-01T10:00:00+00:00",
        "closure_alerts": [],
        "inputs": {"hash": fragment},
        "answer": answer_for({"points": [east(0), east(4)]}) if kept_answer else None,
    }


def test_my_routes_lists_and_opens_one_by_name_without_planning_it(tools, api) -> None:
    api.saved = {7: saved(7, "Morning commute"), 8: saved(8, "Saturday loop")}
    listed = tools.call("my_routes", {})
    assert [r["name"] for r in listed["routes"]] == ["Morning commute", "Saturday loop"]
    assert listed["routes"][0]["miles"] == 4.0
    out = tools.call("my_routes", {"name": "commute"})
    assert out["opened_from"]["route_id"] == 7 and out["draft_id"]
    assert not api.routes  # its exact line, as kept
    tools.call("revise_route", {"draft_id": out["draft_id"], "stress": 90})
    assert api.routes[-1]["stress"] == 90


def test_my_routes_search_finds_a_route_by_its_streets(tools, api) -> None:
    api.saved = {1: saved(1, "Commute in"), 2: saved(2, "Commute home"), 3: saved(3, "Old")}
    api.saved[1]["figures"] = {"streets": ["Matthew Henson Trail", "Fern Street"]}
    api.saved[2]["figures"] = None
    out = tools.call("my_routes", {"search": "commute henson"})
    assert [r["route_id"] for r in out["routes"]] == [1]
    assert "Fern Street" not in str(out)  # found by them, never listed
    assert tools.call("my_routes", {"search": "beach drive"})["routes"] == []


def test_my_routes_asks_which_when_a_name_matches_several(tools, api) -> None:
    api.saved = {1: saved(1, "Commute in"), 2: saved(2, "Commute home")}
    out = tools.call("my_routes", {"name": "commute"})
    assert "draft_id" not in out and len(out["routes"]) == 2 and "ask the rider" in out["note"]
    assert tools.call("my_routes", {"route_id": 2})["opened_from"]["name"] == "Commute home"
    with pytest.raises(mcp.ToolError, match="no saved route by that name"):
        tools.call("my_routes", {"name": "Baltimore"})


def test_my_routes_is_refused_where_the_rider_never_allowed_it(api) -> None:
    api.saved = {1: saved(1, "Commute")}
    server = mcp.Server(lambda: api, stations=[], routes_read=False)
    with pytest.raises(mcp.ToolError, match="connects again"):
        server.call("my_routes", {})


def test_on_the_rider_s_computer_my_routes_points_to_the_site_s_connector(monkeypatch) -> None:
    site = mcp.Api("https://routes.example")
    monkeypatch.setattr(site, "_request", lambda *a, **k: (401, {"error": "sign in"}, {}))
    with pytest.raises(mcp.ToolError, match="RouteMaker's own connector"):
        site.saved_routes()


def test_the_new_tools_only_read() -> None:
    names = {"route_segments", "ride_conditions", "my_routes"}
    for tool in mcp.TOOLS:
        if tool["name"] in names:
            assert tool["annotations"]["readOnlyHint"] is True


def test_the_sharp_turn_weight_is_sent_kept_and_in_the_link(tools, api) -> None:
    # The owner, 2026-11-20: "I find sharp turns pretty fun, but I hate standing at lights".
    out = tools.call("plan_route", {"points": [east(0), east(4)], "sharp_turn_weight": 0})
    assert api.routes[-1]["sharp_turn_weight"] == 0
    # 0 is a weight, not "none": it rides in the link.
    assert "sharpturns=0" in out["link"]
    tools.call("revise_route", {"draft_id": out["draft_id"], "preset": "gravel"})
    assert api.routes[-1]["sharp_turn_weight"] == 0
    tools.call(
        "revise_route", {"draft_id": out["draft_id"], "clear_settings": ["sharp_turn_weight"]}
    )
    assert "sharp_turn_weight" not in api.routes[-1]
    fun = tools.call("plan_route", {"points": [east(0), east(4)], "sharp_turn_weight": 4})
    assert "sharpturns=4" in fun["link"]
    # A link with sharpturns=0 reads back as 0, and a weight between steps is said rounded.
    assert mcp.parse_fragment(out["link"].split("#", 1)[1])[3]["sharp_turn_weight"] == 0
    half = tools.call("plan_route", {"points": [east(0), east(4)], "sharp_turn_weight": 0.5})
    assert "sharpturns=0.5" in half["link"]
    assert mcp.parse_fragment(half["link"].split("#", 1)[1])[3]["sharp_turn_weight"] == 0.5
    odd = tools.call("plan_route", {"points": [east(0), east(4)], "sharp_turn_weight": 1.2})
    assert "sharpturns=1" in odd["link"]
    assert any("exact sharp-turn weight" in n for n in odd["notes"])
