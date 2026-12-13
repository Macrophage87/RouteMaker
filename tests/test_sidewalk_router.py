"""The router prices a route's sidewalks at the owner's 6 mph (2026-12-10) on a plan the search
does not run on (`routing._sidewalks_router`).

The owner, 2026-12-13: "Make sure the router properly prices sidewalk travel." Valhalla 3.9.1
times a bicycle at the request's own speed on every edge, so the route is asked for once more
with each run of sidewalk it rides made dearer by the ride's flat speed over 6 mph
(`linear_cost_factors`), and its cost comes back with that price taken out, so the search's
own 6 mph price (`refine.sidewalk_time_s`) is the only one any later reading adds. The router
and the trace are stubbed."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from core import dedodge, ice_router, mtb, routing
from routemaker import sidewalks

# Valhalla's Hybrid default, 18 km/h, as `refine.flat_speed_ms` reads a bare bicycle costing.
HYBRID = {"bicycle": {"bicycle_type": "hybrid"}}
SIX_MPH_KMH = 6 * 1.609344
# A straight line north, 0.001 degree (about 111 m) a step.
LINE = [(-77.0, 38.9 + 0.001 * i) for i in range(11)]


def _step_m() -> float:
    from routemaker.geo import Point, haversine

    return haversine(Point(*LINE[0]), Point(*LINE[1]))


def _pieces(uses: list[str]) -> list[SimpleNamespace]:
    step = _step_m()
    return [
        SimpleNamespace(use=use, metres=step, way_id=i, lon=LINE[i][0], lat=LINE[i][1])
        for i, use in enumerate(uses)
    ]


def _trip(seconds: float = 400.0, cost: float = 900.0) -> dict:
    length_km = _step_m() * (len(LINE) - 1) / 1000.0
    return {
        "legs": [{"shape": dedodge.encode_polyline6(LINE), "summary": {"length": length_km}}],
        "summary": {"length": length_km, "time": seconds, "cost": cost},
    }


@pytest.fixture
def router(monkeypatch):
    """The plan's pieces (`uses`, one a step of LINE) and the router's asks and answers."""
    state = SimpleNamespace(uses=[""] * 10, asks=[], answers=[])

    monkeypatch.setattr(mtb, "_pieces", lambda *args: _pieces(state.uses))

    def call(variant, endpoint, payload, deadline):
        assert endpoint == "route"
        state.asks.append(payload)
        answer = state.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return {"trip": answer}

    monkeypatch.setattr(routing, "_call", call)
    return state


def _ask(costing=HYBRID, seconds_left: float = 30.0):
    deadline = routing.Deadline(routing.clock() + seconds_left, 10.0)
    request = {"locations": [{"lon": 0, "lat": 0}], "costing": "bicycle", "alternates": 2}
    return routing._sidewalks_router(_trip(), request, "standard", costing, deadline, {})


def test_the_factor_is_the_rides_speed_over_6_mph_never_below_1():
    assert sidewalks.router_factor(18.0) == pytest.approx(18.0 / SIX_MPH_KMH)
    assert sidewalks.router_factor(24.0) == pytest.approx(24.0 / SIX_MPH_KMH)
    assert sidewalks.router_factor(8.0) == 1.0, "a ride slower than 6 mph is timed slower already"


def test_each_run_is_spanned_in_metres_along_the_route_connectors_and_crosswalks_in_it():
    pieces = [
        SimpleNamespace(use="", metres=100.0),
        SimpleNamespace(use="sidewalk", metres=40.0),  # a connector: priced too, per edge
        SimpleNamespace(use="", metres=60.0),
        SimpleNamespace(use="sidewalk", metres=50.0),
        SimpleNamespace(use="pedestrian_crossing", metres=10.0),
        SimpleNamespace(use="sidewalk", metres=50.0),
        SimpleNamespace(use="pedestrian_crossing", metres=10.0),  # at the run's end: not in it
    ]
    assert sidewalks.run_spans_m(pieces) == [(100.0, 140.0), (200.0, 310.0)]


def test_the_routes_sidewalks_are_priced_at_6_mph_and_the_answer_kept(router):
    router.uses = ["", "", "sidewalk", "sidewalk", "pedestrian_crossing", "sidewalk"] + [""] * 4
    off = _trip(seconds=380.0, cost=1000.0)
    router.answers = [off]
    trip, said = _ask()
    assert said == "priced"
    (asked,) = router.asks
    assert "alternates" not in asked
    (line,) = asked["linear_cost_factors"]
    assert set(line) == {"shape", "factor"}, "never ignore_access_restrictions"
    assert line["factor"] == pytest.approx(18.0 / SIX_MPH_KMH)
    # Cut from the route's own shape over the run: steps 2 to 6 of the line.
    shape = routing.decode_polyline6(line["shape"])
    assert shape[0] == pytest.approx(LINE[2], abs=1e-6)
    assert shape[-1] == pytest.approx(LINE[6], abs=1e-6)
    # The router's time is kept as it is (the time shown slows its sidewalk metres once)...
    assert trip["summary"]["time"] == 380.0
    # ...and its cost less what the line added, so a later reading prices the sidewalk once.
    expected = ice_router.without_factors(off, [shape], line["factor"], 900.0 / (_step_m() * 10))
    assert trip["summary"]["cost"] == pytest.approx(expected["summary"]["cost"])
    assert trip["summary"]["cost"] < 1000.0


def test_a_route_with_no_sidewalk_is_not_asked_again(router):
    trip, said = _ask()
    assert said is None and router.asks == [] and trip == _trip()


def refused() -> routing.RouterRefused:
    return routing.RouterRefused(400, ice_router.EDGE_WALK_ERROR, "Failed to edge walk")


def test_a_refusal_is_asked_once_more_with_half_the_lines_then_left(router):
    router.uses = ["sidewalk", ""] * 5
    router.answers = [refused(), refused()]
    trip, said = _ask()
    assert said == "refused" and trip == _trip()
    assert [len(a["linear_cost_factors"]) for a in router.asks] == [5, 2]


def test_no_ask_on_foot_nor_without_time(router):
    router.uses = ["sidewalk"] * 10
    assert _ask(costing={"pedestrian": {}}) == (_trip(), None)
    assert _ask(seconds_left=1.0) == (_trip(), "time")
    # Nor where the ride is planned at 6 mph or slower: the factor would be 1.
    assert _ask(costing={"bicycle": {"cycling_speed": 9.0}}) == (_trip(), None)
    assert router.asks == []


def test_only_the_plans_the_search_does_not_run_on_ask():
    """The search prices sidewalks itself (`refine.sidewalk_time_s`); a Mass Ride, a seek and
    a drawn or followed line keep their own choice."""
    assert routing.SIDEWALK_ROUTER_LIMITS == {"long_ride", "span", "quick"}
