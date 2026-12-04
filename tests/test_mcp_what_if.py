"""What if this were built (the advocacy toolkit; the owner, 2026-12-04): a proposed change set
against today's calm routes, best case by design, with what the numbers do not show."""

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

HOME = [-77.040, 38.910]
WORK = [-77.000, 38.910]
FAR = [-77.040, 38.950]
CHANGE_FROM = [-77.030, 38.910]
CHANGE_TO = [-77.010, 38.910]


def answer(miles: float, busy_miles: float = 0.0, lts4_miles: float = 0.0) -> dict:
    metres = miles * mcp.METRES_PER_MILE
    busy = busy_miles * mcp.METRES_PER_MILE
    four = lts4_miles * mcp.METRES_PER_MILE
    return {
        "geometry": {"type": "LineString", "coordinates": [[-77.04, 38.91], [-77.0, 38.91]]},
        "distance_m": metres,
        "duration_s": miles / 10 * 3600,
        "stress_m": {"2": metres - busy, "3": busy - four, "4": four},
        "intersections": [],
        "description": [
            {"kind": "stretch", "street": "Q Street NW", "from_mi": 0.0, "to_mi": miles, "tier": 4}
        ]
        if lts4_miles
        else [],
        "dials": {"stress": 80, "hills": 0},
    }


class FakeApi:
    """Today: home to work is 3.0 mi with 0.8 busy; the change's ends sit on the straight line,
    so the trip through it is 2.2 mi and all calm. Far is nowhere near the change."""

    base = "https://routes.example"

    def __init__(self):
        self.routes: list[dict] = []

    def route(self, body):
        self.routes.append(body)
        a, b = body["points"][0], body["points"][-1]
        straight = mcp.haversine_mi(tuple(a), tuple(b))
        if body["preset"] == "fast":
            return answer(straight, straight, straight)  # the change's street today: LTS 4
        if {tuple(a), tuple(b)} == {tuple(HOME), tuple(WORK)}:
            return answer(3.0, 0.8)
        if tuple(b) == tuple(FAR) or tuple(a) == tuple(FAR):
            return answer(straight * 1.1)
        return answer(straight)  # a calm leg to or from the change

    def nearest(self, body):
        a, b = body["points"][0], body["points"][1]
        return {"by": "riding", "places": [{"time_s": mcp.haversine_mi(tuple(a), tuple(b)) * 360}]}

    def geocode(self, query, near=None):
        return [{"name": query, "label": query, "lon": HOME[0], "lat": HOME[1]}]

    def junction_at(self, point):
        self.junction_asked = point
        return {"lon": point[0], "lat": point[1], "level": 4, "cross": {"level": 4, "wait_s": 40}}


@pytest.fixture
def api():
    return FakeApi()


@pytest.fixture
def tools(api):
    return mcp.Server(lambda: api, stations=[], out_dir=None)


def ask(tools, trips, **change):
    return tools.call(
        "what_if",
        {"change": {"from": CHANGE_FROM, "to": CHANGE_TO, **change}, "trips": trips},
    )


def test_a_trip_through_the_change_gains_and_says_how_much(tools, api) -> None:
    out = ask(tools, [{"from": HOME, "to": WORK}], what="a protected lane")
    (trip,) = out["trips"]
    assert trip["today"]["miles"] == 3.0 and trip["today"]["busy_miles"] == 0.8
    after = trip["with_change"]
    assert after["busy_miles"] == 0.0
    assert after["miles"] == pytest.approx(mcp.haversine_mi(tuple(HOME), tuple(WORK)), abs=0.02)
    assert "shorter" in trip["gain"] and "fewer busy miles" in trip["gain"]
    assert trip["change_ridden"] == "from to to"
    assert trip["today_link"].startswith("https://routes.example/#p=-77.04000,38.91000;")
    assert "via=1,2" in trip["with_change_link"]
    # The change today: its own street on the direct way, at LTS 4.
    today = out["change"]["today"]
    assert today["lts_4_miles"] == today["miles"] > 0
    assert out["change"]["what"] == "a protected lane" and out["stress"] == 80


def test_a_trip_the_change_does_not_help_says_so(tools) -> None:
    out = ask(tools, [{"from": HOME, "to": FAR}])
    (trip,) = out["trips"]
    assert trip["gain"].startswith("no gain")
    assert trip["with_change"] == trip["today"]
    assert "with_change_link" not in trip
    assert any("None of these trips gains" in s for s in out["the_other_side"])


def test_the_other_side_always_names_the_best_case(tools) -> None:
    out = ask(tools, [{"from": HOME, "to": WORK}], new_level=2)
    assert out["the_other_side"][0].startswith("Best case: the change is taken as LTS 2")


def test_a_one_way_change_is_ridden_its_own_way_only(tools, api) -> None:
    out = ask(tools, [{"from": WORK, "to": HOME}], two_way=False)
    (trip,) = out["trips"]
    # Westbound on an eastbound-only change: it must go out to its start and back.
    assert trip["change_ridden"] == "from to to" or trip["gain"].startswith("no gain")
    calm_legs = [r for r in api.routes if r["preset"] != "fast"]
    assert any(r["points"][-1] == CHANGE_FROM for r in calm_legs)


def test_a_new_link_is_drawn_not_planned(tools, api) -> None:
    out = ask(tools, [{"from": HOME, "to": WORK}], new_link=True, through=[-77.02, 38.92])
    assert out["change"]["today"] is None
    assert not [r for r in api.routes if r["preset"] == "fast"]
    (trip,) = out["trips"]
    assert "line=1" in trip["with_change_link"]


def test_what_if_refuses_what_it_cannot_judge(tools) -> None:
    with pytest.raises(mcp.ToolError):
        tools.call("what_if", {"change": {"from": HOME, "to": WORK}, "trips": []})
    with pytest.raises(mcp.ToolError):
        ask(tools, [{"from": HOME, "to": WORK}], new_level=3)
    with pytest.raises(mcp.ToolError):
        tools.call(
            "what_if",
            {
                "change": {"from": HOME, "to": WORK},
                "trips": [{"from": HOME, "to": WORK}],
                "preset": "walk",
            },
        )


def test_a_picture_of_the_change_on_the_site(api) -> None:
    drawn: list[dict] = []
    tools = mcp.Server(
        lambda: api, stations=[], out_dir=None, proposal_picture=lambda p: drawn.append(p) or b"PNG"
    )
    tools.call(
        "what_if",
        {
            "change": {"from": CHANGE_FROM, "to": CHANGE_TO, "what": "a protected lane"},
            "trips": [{"from": HOME, "to": WORK}, {"from": HOME, "to": FAR}],
            "picture": True,
        },
    )
    (proposal,) = drawn
    assert proposal["title"] == "What if: a protected lane"
    assert proposal["caveat"].startswith("Best case")
    helped, not_helped = proposal["trips"]
    assert helped["after_line"] and "shorter" in helped["words"]
    assert not not_helped["after_line"] and "does not help" in not_helped["words"]


def test_no_picture_off_the_site(tools) -> None:
    out = tools.call(
        "what_if",
        {
            "change": {"from": CHANGE_FROM, "to": CHANGE_TO},
            "trips": [{"from": HOME, "to": WORK}],
            "picture": True,
        },
    )
    assert any("site's connector only" in n for n in out["notes"])


def test_shorter_but_busier_is_no_gain() -> None:
    """Shorter through busier streets is not a calm gain (the review, 2026-12-04)."""
    today = {"miles": 3.0, "busy_miles": 0.1}
    after = {"miles": 2.5, "busy_miles": 1.2}
    verdict = mcp.what_if_verdict(today, after)
    assert verdict.startswith("no gain") and "1.1 busy miles more" in verdict
    assert mcp.what_if_verdict(today, {"miles": 2.5, "busy_miles": 0.1}) == "0.5 mi shorter"


def test_an_intersection_made_calm(tools, api) -> None:
    """Intersections are often the worse gap (the owner, 2026-12-04): `at` tests a junction
    made calm to cross, with the raters' reading of it today."""
    out = tools.call(
        "what_if",
        {"change": {"at": FAR, "what": "a signal"}, "trips": [{"from": HOME, "to": WORK}]},
    )
    assert out["change"]["kind"] == "intersection" and out["change"]["miles"] == 0
    assert out["change"]["junction_today"]["cross"] == {"level": 4, "wait_s": 40}
    assert api.junction_asked == tuple(FAR)
    assert "wait" in out["the_other_side"][0]
    assert not any("Minutes on the change" in line for line in out["the_other_side"])
    assert "fast" not in [r["preset"] for r in api.routes]
    with pytest.raises(mcp.ToolError):
        tools.call(
            "what_if", {"change": {"what": "nothing"}, "trips": [{"from": HOME, "to": WORK}]}
        )
    with pytest.raises(mcp.ToolError):
        tools.call(
            "what_if",
            {"change": {"at": FAR, "from": HOME}, "trips": [{"from": HOME, "to": WORK}]},
        )


def test_a_trip_that_already_crosses_there_gains_the_crossing(tools, api) -> None:
    """Its calm route crosses the junction today: same miles, but the crossing made calm, which
    miles and busy miles alone never show (the review, 2026-12-04)."""
    out = tools.call(
        "what_if", {"change": {"at": CHANGE_FROM}, "trips": [{"from": HOME, "to": WORK}]}
    )
    (trip,) = out["trips"]
    assert "its crossing here made calm (rated LTS 4 today)" in trip["gain"]
    assert not trip["gain"].startswith("no gain")
