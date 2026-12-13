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
from test_route_api import (  # noqa: F401 - fixtures
    STANDARD_EDGES,
    VERTICES,
    FakeRouter,
    good_body,
    post,
    route_answer,
    segments,
    standard_router,
    trace_answer,
)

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
    a drawn or followed line keep their own choice, and a quick answer is Go's first route."""
    assert routing.SIDEWALK_ROUTER_LIMITS == {"long_ride", "span"}


def test_no_ask_without_time_for_the_ask_and_both_traces_after_a_slow_first_call(router):
    """The review of PR #1701: 11 s left after a slow long call left about 6 s to trace a
    170 km route. The ask needs `SIDEWALK_ROUTER_CALLS` times the first call's time past the
    answer's trace reserve."""
    router.uses = ["sidewalk"] * 10
    deadline = routing.Deadline(routing.clock() + 20.0, 10.0)
    request = {"locations": [], "costing": "bicycle"}
    trip, said = routing._sidewalks_router(
        _trip(), request, "standard", HYBRID, deadline, {}, first_route_s=6.0
    )
    assert (trip, said) == (_trip(), "time") and router.asks == []
    router.answers = [_trip(seconds=390.0)]
    _trip_kept, said = routing._sidewalks_router(
        _trip(), request, "standard", HYBRID, deadline, {}, first_route_s=1.0
    )
    assert said == "priced" and len(router.asks) == 1


def _read(exposure: float = 0.0, lts4: float = 0.0, overlap: float = 0.0):
    return SimpleNamespace(
        rated_exposure_m=exposure, avoid_junction_m=0.0, red_m=0.0, events=[], top_m=lts4,
        legs_top=[lts4], overlap=overlap,
    )  # fmt: skip


@pytest.mark.parametrize(
    ("answer_read", "ceiling_m", "loop_overlap", "kept", "said"),
    [
        (_read(exposure=100.0), None, None, True, "priced"),
        (_read(exposure=5_000.0), None, None, False, "busier"),
        (_read(exposure=100.0), 10.0, None, False, "ceiling"),
        (_read(exposure=100.0, overlap=0.9), None, 0.1, False, "loop"),
    ],
)
def test_the_answer_is_held_to_the_passes_guards(
    router, monkeypatch, answer_read, ceiling_m, loop_overlap, kept, said
):
    """The review of PR #1701: the answer replaced the route unconditionally. It is kept only
    where it is no busier, not past the ceiling and, on a loop, shares no more of its way back."""
    from core import refine

    router.uses = ["sidewalk"] * 10
    off = _trip(seconds=380.0, cost=1000.0)
    router.answers = [off]

    def analyse(trip, ctx, deadline, with_events=True):
        return answer_read if trip["summary"]["time"] == 380.0 else _read(exposure=100.0)

    monkeypatch.setattr(refine, "analyse", analyse)
    monkeypatch.setattr(refine, "top_by_leg", lambda read: read.legs_top)
    monkeypatch.setattr(refine, "overlap_share", lambda read: read.overlap)
    ctx = SimpleNamespace(
        ceiling_m=ceiling_m, over_direct=None, loop_overlap=loop_overlap,
        exposure=SimpleNamespace(hold_lts4=True),
    )  # fmt: skip
    deadline = routing.Deadline(routing.clock() + 30.0, 10.0)
    trip, got = routing._sidewalks_router(
        _trip(), {"locations": []}, "standard", HYBRID, deadline, {}, ctx=ctx
    )
    assert got == said
    assert (trip["summary"]["time"] == 380.0) is kept


# --- `_plan`'s wiring: which plans ask -------------------------------------------------------


@pytest.fixture
def sidewalk_pass(monkeypatch):
    """Every call `_plan` makes to the sidewalk pass, which keeps the route."""
    calls: list[dict] = []

    def record(trip, request, *args, **kwargs):
        calls.append(trip)
        return trip, None

    monkeypatch.setattr(routing, "_sidewalks_router", record)
    return calls


@pytest.fixture
def router_api(monkeypatch, settings):
    """test_route_api's `router` (this module has its own): the fake at `routing._transport`,
    asked in turn."""
    settings.ROUTER_PARALLEL_CALLS = 1

    def install(fake: FakeRouter) -> FakeRouter:
        monkeypatch.setattr(routing, "_transport", fake)
        return fake

    return install


def _span(monkeypatch):
    monkeypatch.setattr(routing, "_refine_limit", lambda *_a, **_k: "span")


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("weekday_clock", "segments")
class TestPlanWiring:
    def test_a_plan_past_the_span_asks_with_the_routers_own_route(
        self, client, router_api, sidewalk_pass, monkeypatch
    ):
        _span(monkeypatch)
        router_api(standard_router())
        assert post(client, good_body()).status_code == 200
        assert len(sidewalk_pass) == 1

    def test_a_loop_past_the_span_keeps_make_loops_way_back(
        self, client, router_api, sidewalk_pass, monkeypatch
    ):
        """The review of PR #1701: re-asking the plan's request undid `refine.make_loop`'s
        way back on a loop past 60 km, and `loop` described the old route."""
        from core import refine

        made = []

        def make_loop(trip, ctx):
            looped = {**trip, "summary": dict(trip.get("summary") or {})}
            made.append(looped)
            info = {"overlap_pct": None, "shared_m": None, "return_m": None, "excluded": 0}
            return looped, {**info, "tried": 0, "fallback": None}

        monkeypatch.setattr(refine, "make_loop", make_loop)
        _span(monkeypatch)
        back = list(reversed(VERTICES))
        router_api(
            FakeRouter(
                {
                    "route": route_answer(
                        [(VERTICES, 2.2, [10.0, 20.0, 15.0, 30.0]), (back, 2.2, [10.0] * 4)]
                    ),
                    "trace_attributes": trace_answer(VERTICES, STANDARD_EDGES),
                }
            )
        )
        body = {**good_body(), "loop": True}
        assert post(client, body).status_code == 200
        assert made, "the loop's way back was made"
        assert sidewalk_pass == [], "make_loop's route is not asked for again"

    @pytest.mark.parametrize("body", [good_body("mass-ride"), {**good_body(), "quick": True}])
    def test_a_mass_ride_or_a_quick_answer_never_asks(
        self, client, router_api, sidewalk_pass, monkeypatch, body
    ):
        _span(monkeypatch)
        router_api(standard_router())
        assert post(client, body).status_code == 200
        assert sidewalk_pass == []

    def test_a_plan_the_ice_pass_runs_on_does_not_ask(
        self, client, router_api, sidewalk_pass, monkeypatch
    ):
        """The ice pass asks the plan's request again with its own lines and would replace this
        pass's answer: where it runs, the sidewalk pass does not (the two are not merged)."""
        from core import refine

        ran = []
        monkeypatch.setattr(refine, "refine_ice", lambda trip, ctx: (ran.append(1), (trip, {}))[1])
        _span(monkeypatch)
        router_api(standard_router())
        assert post(client, {**good_body(), "ice": "likely"}).status_code == 200
        assert ran == [1] and sidewalk_pass == []
