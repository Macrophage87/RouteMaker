# ruff: noqa: F811 (the route tests' fixtures, imported by name)
"""v0.7.0, "Faster routing, mainly for Go": the Server-Timing header and its log line
(step 1), the first good route (`quick`, step 2), the router calls run together on a
bounded pool (step 3) and the short-term answer cache with what invalidates it (step 5).

The router is the fake of tests/test_route_api.py; where time matters it sleeps for
real, on the real clock, so the pool's overlap is measured, not assumed."""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_route_api import (  # noqa: F401 (fixtures)
    VERTICES,
    FakeRouter,
    encode_polyline6,
    good_body,
    post,
    route_answer,
    router,
    segments,
    standard_router,
    trace_answer,
)

from core import parallel, route_cache, routing, stress_tiles, timing, workzones
from core.models import BikeshareFeedCache, LiveEditGeneration
from routemaker import workzones as wz

pytestmark = pytest.mark.usefixtures("weekday_clock")

db = pytest.mark.django_db(transaction=True)
REPO = Path(__file__).resolve().parents[1]


def timing_parts(response) -> dict[str, str]:
    """The Server-Timing header, by metric name."""
    header = response["Server-Timing"]
    return {part.split(";")[0].strip(): part.strip() for part in header.split(",")}


# --- Step 1: where the time goes ---------------------------------------------------------


@db
class TestServerTiming:
    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_a_route_says_each_phase_its_router_calls_and_its_total(
        self, client, segments, router
    ) -> None:
        router(standard_router())
        response = post(client, good_body())
        assert response.status_code == 200
        parts = timing_parts(response)
        for name in ("wait", "cache", "route", "choose", "search", "answer", "total"):
            assert name in parts and ";dur=" in parts[name], name
        # One /route and one trace: the router's own time and how many calls.
        assert parts["router"].startswith('router;desc="2 calls";dur=')
        # The answer cache is off in the suite (conftest); said as such.
        assert parts["cache"].startswith('cache;desc="off"')

    def test_a_plan_names_its_steps_inside_the_phases(self, client, segments, router) -> None:
        """Residual review 2026-12-10, items 8 and 9: planning time rose a fifth and the
        phases could not say which round took it. Each step of the long phases is named
        beside them, never added to them."""
        router(standard_router())
        parts = timing_parts(post(client, good_body()))
        for name in ("direct_fit", "calm", "fit_round", "red", "dodge", "read", "walk_in"):
            assert f"s-{name}" in parts and ";dur=" in parts[f"s-{name}"], name

        def ms(name: str) -> float:
            return float(parts[name].split("dur=")[1])

        steps = sum(ms(name) for name in parts if name.startswith("s-"))
        phases = sum(
            ms(name)
            for name in ("route", "zones", "choose", "search", "answer", "more")
            if name in parts
        )
        assert steps <= phases + 1.0

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_a_request_that_asks_gets_its_timing_in_the_answer(
        self, client, segments, router
    ) -> None:
        router(standard_router())
        assert post(client, good_body()).json()["timing"] is None
        said = post(client, {**good_body(), "debug_timing": True}).json()["timing"]
        assert set(said["phases_ms"]) >= {"wait", "cache", "route", "choose", "search", "answer"}
        assert "calm" in said["steps_ms"] and said["router_calls"] == 2
        assert said["total_ms"] >= sum(said["steps_ms"].values()) - 1

    def test_a_step_is_the_time_since_the_last_step_or_mark(self) -> None:
        timings = timing.Timings(started=timing.now() - 3.0)
        timings.mark("route")
        timings.step("calm")
        timings.step("red")
        assert timings.phases["route"] == pytest.approx(3.0, abs=0.2)
        assert timings.steps["calm"] < 0.2 and timings.steps["red"] < 0.2
        assert "s-calm;dur=" in timings.header()

    def test_a_caller_without_the_endpoint_records_a_plan_with_recording(self) -> None:
        """Round 4 (2026-12-10): the route-check harness calls `api._route_answer` itself,
        which has no recorder, so its stored answers had no timing. `timing.recording` is the
        endpoint's recorder for such a caller."""
        assert timing.current() is None
        with timing.recording() as timings:
            assert timing.current() is timings
            timing.mark("route")
            timing.step("calm")
            timing.record_call(0.25)
            timing.note("fast", "p0=12ms")
        assert timing.current() is None
        said = timings.report()
        assert set(said["phases_ms"]) == {"route"} and set(said["steps_ms"]) == {"calm"}
        assert said["router_calls"] == 1 and said["router_ms"] == 250
        assert said["notes"] == {"fast": "p0=12ms"}

    def test_route_answer_called_without_the_endpoint_records_its_own_timing(
        self, rf, segments, router
    ) -> None:
        """Round 10 (2026-12-11): the route-check harness calls `api._route_answer` itself and
        sends `debug_timing`, which only the endpoint honored, so rounds 4 to 9 stored no time
        marks. The answer function records for itself when no recorder is running."""
        from django.http import HttpResponse

        from core import api

        router(standard_router())
        request = rf.post("/api/route")

        def answer(**asked):
            body = api.RouteIn(**good_body(), **asked)
            return api._route_answer(request, body, HttpResponse())

        assert timing.current() is None
        plain = answer()
        assert plain.status_code == 200 and plain.value.get("timing") is None
        said = answer(debug_timing=True).value["timing"]
        assert timing.current() is None
        assert {"route", "choose", "search", "answer"} <= set(said["phases_ms"])
        assert "calm" in said["steps_ms"] and said["router_calls"] >= 1

    def test_a_refusal_has_its_timing_too(self, client, segments, router) -> None:
        router(FakeRouter({"route": routing.RouterRefused(400, 442, "no path")}))
        response = post(client, good_body())
        assert response.status_code == 422
        parts = timing_parts(response)
        assert "total" in parts and parts["router"].startswith('router;desc="1 calls"')

    def test_the_log_line_has_steps_and_a_band_and_no_place(
        self, client, segments, router, caplog
    ) -> None:
        router(standard_router())
        with caplog.at_level(logging.INFO, logger="core.timing"):
            post(client, good_body())
        (line,) = [r.getMessage() for r in caplog.records if r.name == "core.timing"]
        assert "preset=default" in line and "band=0-2mi" in line and "status=200" in line
        assert "route=" in line and "answer=" in line and "total=" in line
        # No coordinate of the request, in any precision.
        for lon, lat in VERTICES:
            assert str(lat)[:5] not in line and str(lon)[:6] not in line

    def test_the_bands(self) -> None:
        mile = timing.METRES_PER_MILE
        assert [timing.band(m * mile) for m in (0.5, 3, 9.9, 10, 30, 80)] == [
            "0-2mi",
            "2-5mi",
            "5-10mi",
            "10-25mi",
            "25-50mi",
            "50mi+",
        ]


# --- Step 2: the first good route -------------------------------------------------------


@db
class TestQuick:
    def test_the_first_route_is_the_routers_own_marked_provisional(
        self, client, segments, router
    ) -> None:
        """At 90 the full plan runs the calm search, asks for alternatives and checks the
        detour; the first route asks the router once and traces it, and says it is
        provisional."""
        fake = router(standard_router())
        body = post(client, {**good_body(), "stress": 90, "quick": True}).json()
        assert body["provisional"] is True
        assert body["calm_search"] is None and body["candidates"] is None
        assert body["detour"] is None and body["dodges"] is None
        assert fake.endpoints() == ["route", "trace_attributes"]
        assert body["stress_m"]["3"] == pytest.approx(900.0)
        full_fake = router(standard_router())
        full = post(client, {**good_body(), "stress": 90}).json()
        assert full["provisional"] is False and full["calm_search"] is not None
        assert len(full_fake.calls) > len(fake.calls)
        # The same route, the same stress: the first route is a true one, only unsearched.
        assert full["geometry"] == body["geometry"] and full["stress_m"] == body["stress_m"]

    def test_the_hills_slider_asks_no_alternatives_on_a_first_route(
        self, client, segments, router
    ) -> None:
        fake = router(standard_router())
        body = post(client, {**good_body("cargo"), "hills": -60, "quick": True}).json()
        assert body["provisional"] is True
        assert all("alternates" not in p for _u, p in fake.calls)
        assert body["hills_avoid"]["candidates"] == 1 and body["hills_avoid"]["chosen"] == 0

    @pytest.mark.parametrize(
        "extra",
        [
            {"loop": True},
            {"preset": "mountain-bike"},
        ],
    )
    def test_where_a_first_route_cannot_stand_alone_the_full_plan_is_answered(
        self, client, segments, router, extra
    ) -> None:
        router(standard_router())
        body = {**good_body(), **extra, "quick": True}
        response = post(client, body)
        assert response.status_code == 200, response.content
        assert response.json()["provisional"] is False

    def test_novice_offers_wait_for_the_full_plan(self, client, segments, router) -> None:
        """The first route of a Novice and Nervous ride carries no offer (it would come and
        go as the better route arrives); the full plan carries it as before."""
        router(standard_router())
        quick = post(client, {**good_body("novice"), "quick": True}).json()
        assert quick["provisional"] is True and quick["novice"] is None
        full = post(client, good_body("novice")).json()
        assert full["novice"] is not None and full["novice"]["transit"] is True

    def test_quick_applies(self) -> None:
        assert routing.quick_applies("default", False, False, False)
        assert not routing.quick_applies("default", True, False, False)
        assert not routing.quick_applies("default", False, True, False)
        assert not routing.quick_applies("default", False, False, True)
        assert not routing.quick_applies("mountain-bike", False, False, False)


def _closure_row(zone: wz.Zone) -> None:
    BikeshareFeedCache.objects.update_or_create(
        key=workzones.KEY,
        defaults={
            "payload": {
                "feeds": {
                    "md": {"read_at": datetime.now(UTC).isoformat(), "zones": [zone.to_json()]}
                }
            },
            "fetched_at": datetime.now(UTC),
        },
    )
    workzones.forget()


@db
@pytest.mark.usefixtures("segments")
def test_a_first_route_still_goes_round_a_closure_and_says_so(client, monkeypatch) -> None:
    """Closures stay correct on the first route: the zone closed to bicycles is left out of
    its /route, and the answer carries the closures as the full plan does."""
    side = ((-77.045, 38.905), (-77.045, 38.910))
    until = datetime.now(UTC) + timedelta(days=30)
    _closure_row(wz.Zone("md-c", "md", wz.CLOSED, 0, side, "Side Road", None, None, until))
    fake = standard_router()
    monkeypatch.setattr(routing, "_transport", fake)
    try:
        body = post(client, {**good_body(), "quick": True}).json()
        full = post(client, good_body()).json()
    finally:
        workzones.forget()
    routes = [p for url, p in fake.calls if url.endswith("/route")]
    assert len(routes[0]["exclude_polygons"]) == 1
    assert body["provisional"] is True
    assert body["work_zones"]["routed_round"] == 1
    # What the first route says of the closures is what the full plan says (ride_at is
    # "now" for each request, so milliseconds apart).
    said = {k: v for k, v in body["work_zones"].items() if k != "ride_at"}
    assert said == {k: v for k, v in full["work_zones"].items() if k != "ride_at"}


# --- Step 3: independent calls together, on a bounded pool --------------------------------


class SlowRouter:
    """Answers by what is asked (never by order, so calls may come in any order), each
    call taking `seconds` of real time, and counts the calls in flight at once."""

    def __init__(self, legs: list[list[tuple[float, float]]], seconds: float) -> None:
        self.legs = legs
        self.seconds = seconds
        self.lock = threading.Lock()
        self.now = 0
        self.most = 0
        # Trace calls that started while another trace was in flight.
        self.overlapped = 0
        self.calls: list[str] = []
        self.traces_now = 0

    def __call__(self, url: str, payload: dict, timeout: float) -> dict:
        endpoint = url.rsplit("/", 1)[1]
        with self.lock:
            self.now += 1
            self.most = max(self.most, self.now)
            self.calls.append(endpoint)
            if endpoint == "trace_attributes":
                self.overlapped += self.traces_now > 0
                self.traces_now += 1
        try:
            time.sleep(self.seconds)
            if endpoint == "route":
                return route_answer([(leg, 0.5, [1.0] * len(leg)) for leg in self.legs])
            shape = payload["encoded_polyline"]
            (leg,) = [leg for leg in self.legs if encode_polyline6(leg) == shape]
            return trace_answer(leg, [(101, 0, len(leg) - 1, 0.5)])
        finally:
            with self.lock:
                self.now -= 1
                if endpoint == "trace_attributes":
                    self.traces_now -= 1


def four_legs() -> list[list[tuple[float, float]]]:
    return [list(VERTICES[i : i + 2]) for i in range(4)]


@db
class TestParallel:
    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_a_routes_legs_are_traced_together_within_the_bound(
        self, client, segments, monkeypatch, settings
    ) -> None:
        """Four legs, each trace held long enough to be seen: one after another, no trace
        ever starts while another is in flight; on a pool of two, traces overlap and never
        more than two run at once. Counted by overlapping calls, not by elapsed time (a
        busy test machine makes a wall clock flaky). The answer is the same either way."""
        legs = four_legs()
        points = [list(VERTICES[i]) for i in range(5)]
        answers = {}
        for size in (1, 2):
            settings.ROUTER_PARALLEL_CALLS = size
            slow = SlowRouter(legs, 0.2)
            monkeypatch.setattr(routing, "_transport", slow)
            response = post(client, {"points": points, "preset": "default"})
            assert response.status_code == 200, response.content
            answers[size] = (response.json(), slow)
        serial, pooled = answers[1][1], answers[2][1]
        assert serial.most == 1 and pooled.most == 2, "the pool's bound holds"
        assert serial.calls.count("trace_attributes") == 4
        assert pooled.calls.count("trace_attributes") == 4, "each leg traced once"
        assert serial.overlapped == 0
        assert pooled.overlapped >= 2, "the legs were traced together"
        for key in ("geometry", "stress_m", "leg_ends", "stress_spans", "description"):
            assert answers[2][0][key] == answers[1][0][key], key

    def test_a_trace_that_fails_on_the_pool_fails_where_it_is_read(self, settings) -> None:
        """A failure on the pool is raised to the reader that would have asked for it, once,
        and is not remembered (`routing._settled`)."""
        settings.ROUTER_PARALLEL_CALLS = 2
        traces: dict = {}
        key = routing._trace_key("standard", {}, "abc")
        traces[key] = parallel.done(error=routing.RouterUnavailable("down"))
        with pytest.raises(routing.RouterUnavailable):
            routing._settled(traces, key)
        assert key not in traces

    def test_a_trace_prefetched_to_a_shorter_deadline_is_asked_again_inline(
        self, settings, monkeypatch
    ) -> None:
        """A trace prefetched for a step held to a shorter deadline (the middle-of-the-hills
        check) that ran out is not this reader's running out: a reader with budget left asks
        again inline; one with none gets the DeadlineExceeded."""
        settings.ROUTER_PARALLEL_CALLS = 2
        asked = []

        def trace_leg(variant, costing, shape, deadline, length_m=None):
            asked.append(deadline)
            return {"edges": []}

        monkeypatch.setattr(routing, "trace_leg", trace_leg)
        key = routing._trace_key("standard", {}, "abc")
        later = routing.Deadline(routing.clock() + 30, 10)
        traces = {key: parallel.done(error=routing.DeadlineExceeded("step ran out"))}
        assert routing._trace("standard", {}, "abc", later, traces) == {"edges": []}
        assert asked == [later] and traces[key] == {"edges": []}

        spent = routing.Deadline(routing.clock() - 1, 10)
        traces = {key: parallel.done(error=routing.DeadlineExceeded("step ran out"))}
        with pytest.raises(routing.DeadlineExceeded):
            routing._trace("standard", {}, "abc", spent, traces)
        assert len(asked) == 1 and key not in traces

    def test_the_pool_is_bounded_and_carries_the_requests_context(self, settings) -> None:
        settings.ROUTER_PARALLEL_CALLS = 3
        lock = threading.Lock()
        state = {"now": 0, "most": 0}
        timings = timing.Timings()
        token = timing.start(timings)

        def work(_n: int) -> bool:
            with lock:
                state["now"] += 1
                state["most"] = max(state["most"], state["now"])
            time.sleep(0.05)
            timing.record_call(0.05)
            with lock:
                state["now"] -= 1
            return timing.current() is timings

        try:
            futures = [parallel.submit(work, n) for n in range(9)]
            assert all(f.result(timeout=5) for f in futures)
        finally:
            timing.stop(token)
        assert state["most"] == 3
        assert timings.calls == 9

    def test_a_pool_thread_never_waits_on_the_pool(self, settings) -> None:
        """A submit from inside the pool runs where it is (a full pool cannot deadlock)."""
        settings.ROUTER_PARALLEL_CALLS = 2

        def inner() -> str:
            return threading.current_thread().name

        def outer() -> tuple[str, str]:
            return threading.current_thread().name, parallel.submit(inner).result(timeout=1)

        futures = [parallel.submit(outer) for _ in range(4)]
        for future in futures:
            mine, theirs = future.result(timeout=5)
            assert mine == theirs

    def test_at_one_nothing_goes_to_the_pool(self, settings) -> None:
        settings.ROUTER_PARALLEL_CALLS = 1
        assert not parallel.enabled()
        future = parallel.submit(lambda: threading.current_thread().name)
        assert future.done() and future.result() == threading.current_thread().name

    def test_work_left_on_the_pool_is_settled_before_the_next_test(self, settings) -> None:
        """tests/conftest.py drains the pool between tests: what one test left running has
        finished and what it left queued never runs, so neither reaches the next test's stubs,
        and the next test starts on an empty pool of its own."""
        from conftest import drain_router_pool

        settings.ROUTER_PARALLEL_CALLS = 2
        release = threading.Event()
        ran: list[int] = []

        def call(n: int) -> int:
            release.wait(5)
            time.sleep(0.05)
            ran.append(n)
            return n

        futures = [parallel.submit(call, n) for n in range(4)]
        pool = parallel._pool
        threading.Timer(0.1, release.set).start()
        drain_router_pool()
        assert futures[0].done() and futures[1].done(), "the running two were waited for"
        assert sorted(ran) == [0, 1]
        assert futures[2].cancelled() and futures[3].cancelled(), "the queued two never go"
        assert parallel._pool is None
        assert parallel.submit(lambda: 7).result(timeout=5) == 7
        assert parallel._pool is not pool


# --- Step 5: the short-term cache ----------------------------------------------------------


@pytest.fixture
def cache_on(settings):
    settings.ROUTE_CACHE_TTL_S = route_cache.TTL_S
    route_cache.clear()
    yield
    route_cache.clear()


def cache_said(response) -> str:
    return timing_parts(response)["cache"]


@db
@pytest.mark.usefixtures("cache_on")
class TestCache:
    def test_the_same_request_is_answered_from_the_cache(self, client, segments, router) -> None:
        fake = router(standard_router())
        first = post(client, good_body())
        asked = len(fake.calls)
        again = post(client, good_body())
        assert len(fake.calls) == asked, "no router call"
        assert again.json() == first.json()
        assert cache_said(first).startswith('cache;desc="miss"')
        assert cache_said(again).startswith('cache;desc="hit"')

    def test_points_within_about_a_metre_are_the_same_request(
        self, client, segments, router
    ) -> None:
        # About 1 m, not 10 m as before (hunt P5): a stop and a trail opt-in read the exact
        # point within 15 m, so a few metres is another request.
        fake = router(standard_router())
        post(client, good_body())
        asked = len(fake.calls)
        moved = good_body()
        moved["points"][0] = [moved["points"][0][0] + 0.000002, moved["points"][0][1] - 0.000002]
        assert cache_said(post(client, moved)).startswith('cache;desc="hit"')
        assert len(fake.calls) == asked
        # 2 to 3 m off, which hit before.
        moved["points"][0] = [moved["points"][0][0] + 0.00002, moved["points"][0][1] - 0.00002]
        assert cache_said(post(client, moved)).startswith('cache;desc="miss"')

    @pytest.mark.parametrize(
        "change",
        [
            {"stress": 40},
            {"hills": -40},
            {"when": "night"},
            {"avoid_gravel": True},
            {"trails_off": True},
            {"closure_bypass": ["md-c"]},
            {"preset": "novice"},
        ],
    )
    def test_every_dial_is_part_of_the_key(self, client, segments, router, change) -> None:
        router(standard_router())
        post(client, good_body())
        response = post(client, {**good_body(), **change})
        assert response.status_code == 200, response.content
        assert cache_said(response).startswith('cache;desc="miss"')

    def test_an_edit_makes_every_answer_before_it_stale(self, client, segments, router) -> None:
        """A road-panel edit or undo bumps the live table's edit generation
        (`stress_edits.bump_generation`): the same request is planned again."""
        router(standard_router())
        post(client, good_body())
        oid, _columns, generation = stress_tiles.live_state()
        LiveEditGeneration.objects.update_or_create(
            table_oid=oid, defaults={"generation": generation + 1}
        )
        assert cache_said(post(client, good_body())).startswith('cache;desc="miss"')
        assert cache_said(post(client, good_body())).startswith('cache;desc="hit"')

    def test_a_closure_change_makes_every_answer_before_it_stale(
        self, client, segments, router
    ) -> None:
        router(standard_router())
        until = datetime.now(UTC) + timedelta(days=30)
        side = ((-77.045, 38.905), (-77.045, 38.910))
        try:
            _closure_row(wz.Zone("md-c", "md", wz.CLOSED, 0, side, "Side", None, None, until))
            post(client, good_body())
            assert cache_said(post(client, good_body())).startswith('cache;desc="hit"')
            # The feed's next read ends the closure a day earlier: a new closure state.
            sooner = until - timedelta(days=1)
            _closure_row(wz.Zone("md-c", "md", wz.CLOSED, 0, side, "Side", None, None, sooner))
            assert cache_said(post(client, good_body())).startswith('cache;desc="miss"')
        finally:
            workzones.forget()

    def test_a_cancelled_plans_answer_is_not_kept(
        self, client, segments, router, monkeypatch
    ) -> None:
        """Review of S7: a plan found cancelled after its last router call still makes an
        answer, which is answered 409 and must not be given to the next request."""
        router(standard_router())
        real = routing.plan_onward

        def cancelled_at_the_end(*args, **kwargs):
            answered = real(*args, **kwargs)
            routing._cancel_watch.get().cancelled = True
            return answered

        monkeypatch.setattr(routing, "plan_onward", cancelled_at_the_end)
        plan = "0123456789abcdef0123456789abcdef"
        assert post(client, good_body(), HTTP_X_PLAN_ID=plan).status_code == 409
        monkeypatch.setattr(routing, "plan_onward", real)
        assert cache_said(post(client, good_body())).startswith('cache;desc="miss"')

    def test_the_ride_time_of_the_moment_is_part_of_the_key(
        self, client, segments, router, monkeypatch
    ) -> None:
        """No `when`: the setting of the moment. A plan made before the evening rush is
        not given once the rush has started."""
        from routemaker import ridetime

        router(standard_router())
        post(client, good_body())
        rush = datetime(2026, 9, 30, 17, 0, tzinfo=ridetime.ZONE)
        assert ridetime.when_at(rush) == ridetime.WEEKDAY_RUSH
        monkeypatch.setattr(routing.timezone, "now", lambda: rush)
        assert cache_said(post(client, good_body())).startswith('cache;desc="miss"')

    def test_the_moment_closures_are_matched_at_is_part_of_the_key(self, segments) -> None:
        """A dial set to the setting of the moment matches closures at now; the same dial
        once the moment has moved on matches them at its next representative instant
        (`workzones.ride_moment`). Same request, same `when`: a different key."""
        from routemaker import ridetime

        fields = good_body() | {"when": ridetime.WEEKDAY_RUSH}
        planning_at = "2026-10-06T17:00"
        in_rush = datetime(2026, 9, 30, 17, 50, tzinfo=ridetime.ZONE)
        after = datetime(2026, 9, 30, 19, 10, tzinfo=ridetime.ZONE)
        assert ridetime.when_at(in_rush) == ridetime.WEEKDAY_RUSH != ridetime.when_at(after)
        keys = [
            route_cache.key_for(fields, ridetime.WEEKDAY_RUSH, planning_at, "", now=moment)
            for moment in (in_rush, after)
        ]
        assert keys[0] is not None and keys[1] is not None
        assert keys[0].key != keys[1].key

    def test_a_full_plan_answers_a_first_route_request_not_the_other_way(
        self, client, segments, router
    ) -> None:
        router(standard_router())
        quick = post(client, {**good_body(), "stress": 90, "quick": True}).json()
        assert quick["provisional"] is True
        # A first route kept does not answer a request for the full plan.
        full = post(client, {**good_body(), "stress": 90})
        assert cache_said(full).startswith('cache;desc="miss"')
        assert full.json()["provisional"] is False
        # The full plan kept answers the next request for a first route, and the tap
        # that would have waited for the search does not.
        again = post(client, {**good_body(), "stress": 90, "quick": True})
        assert cache_said(again).startswith('cache;desc="hit"')
        assert again.json()["provisional"] is False

    def test_an_answer_the_budget_cut_short_is_not_kept(self, client, segments, router) -> None:
        router(
            FakeRouter(
                {
                    "route": route_answer([(VERTICES, 2.2, [1.0])]),
                    "trace_attributes": routing.DeadlineExceeded("no time left"),
                }
            )
        )
        first = post(client, good_body())
        assert first.status_code == 200 and first.json()["stress_m"]["unknown"] > 0
        assert route_cache.size() == 0
        assert cache_said(post(client, good_body())).startswith('cache;desc="miss"')

    def test_a_route_option_made_while_a_router_call_failed_is_not_kept(
        self, segments, router, monkeypatch
    ) -> None:
        from core import api

        router(standard_router())
        real = routing.plan_onward

        def one_check_failed(*args, **kwargs):
            answered = real(*args, **kwargs)
            routing._skipped_for_time()
            return answered

        monkeypatch.setattr(routing, "plan_onward", one_check_failed)
        body = api.RouteIn(**good_body())
        assert api._neighbour(body, routing.clock()) is not None
        assert route_cache.size() == 0
        monkeypatch.setattr(routing, "plan_onward", real)
        assert api._neighbour(body, routing.clock()) is not None
        assert route_cache.size() == 1

    @pytest.mark.parametrize(
        "preset", ["bikeshare", "rebalance", "bike-transit", "bikeshare-transit"]
    )
    def test_bikeshare_and_transit_are_never_kept(
        self, client, segments, router, monkeypatch, preset
    ) -> None:
        """They are planned by their own paths (`api._plan`), which never read or fill the
        cache: live docks and departures. The same request twice is planned twice, and
        nothing is kept, while a plain ride type's second ask is a hit."""
        from core import api

        answer = json.loads((REPO / "tests" / "data" / "route_answer.json").read_text())
        planned = []

        def own_path(body, _started):
            planned.append(body.preset)
            return {**answer, "preset": body.preset}

        monkeypatch.setattr(api, "_bikeshare_body", own_path)
        monkeypatch.setattr(api, "_transit_body", own_path)
        for _ in range(2):
            response = post(client, good_body(preset))
            assert response.status_code == 200, response.content
        assert planned == [preset, preset]
        assert route_cache.size() == 0

        router(standard_router())
        post(client, good_body())
        assert route_cache.size() == 1
        assert cache_said(post(client, good_body())).startswith('cache;desc="hit"')


class TestCacheParts:
    def test_entries_expire_and_the_oldest_go_first(self, settings, monkeypatch) -> None:
        settings.ROUTE_CACHE_TTL_S = route_cache.TTL_S
        route_cache.clear()
        now = [1000.0]
        monkeypatch.setattr(route_cache, "_clock", lambda: now[0])
        route_cache.put("a", {"provisional": False}, 5)
        assert route_cache.get("a") is not None
        now[0] += 5
        assert route_cache.get("a") is None
        monkeypatch.setattr(route_cache, "MAX_ENTRIES", 2)
        for key in ("x", "y", "z"):
            route_cache.put(key, {"provisional": False})
        assert route_cache.get("x") is None and route_cache.get("z") is not None
        route_cache.clear()

    def test_never_kept_past_two_minutes(self, settings, monkeypatch) -> None:
        # A re-route or a "from my location" plan starts at the rider's live position.
        assert route_cache.TTL_S == 120
        settings.ROUTE_CACHE_TTL_S = 600  # a setting above the ceiling is held to it
        route_cache.clear()
        now = [0.0]
        monkeypatch.setattr(route_cache, "_clock", lambda: now[0])
        route_cache.put("a", {"provisional": False}, 10_000)
        now[0] += route_cache.TTL_S
        assert route_cache.get("a") is None

    def test_an_expired_answer_goes_at_the_next_put_unread(self, settings, monkeypatch) -> None:
        settings.ROUTE_CACHE_TTL_S = route_cache.TTL_S
        route_cache.clear()
        now = [0.0]
        monkeypatch.setattr(route_cache, "_clock", lambda: now[0])
        route_cache.put("a", {"provisional": False})
        now[0] += route_cache.TTL_S
        route_cache.put("b", {"provisional": False})
        assert route_cache.size() == 1
        route_cache.clear()

    def test_a_first_route_is_kept_apart_and_replaced_by_its_full_plan(self, settings) -> None:
        settings.ROUTE_CACHE_TTL_S = route_cache.TTL_S
        route_cache.clear()
        route_cache.put("k", {"provisional": True, "n": 1})
        assert route_cache.get("k") is None
        assert route_cache.get("k", quick=True) == {"provisional": True, "n": 1}
        route_cache.put("k", {"provisional": False, "n": 2})
        assert route_cache.get("k", quick=True) == {"provisional": False, "n": 2}
        assert route_cache.size() == 1
        route_cache.clear()

    @pytest.mark.django_db
    def test_kept_no_later_than_a_closure_starts_or_ends(self, settings, monkeypatch) -> None:
        settings.ROUTE_CACHE_TTL_S = route_cache.TTL_S
        soon = datetime.now(UTC) + timedelta(minutes=1)
        zone = wz.Zone("z", "md", wz.CLOSED, 0, ((0, 0), (0, 1)), None, None, soon, None)
        found = workzones.Snapshot((zone,), {"md": "current"}, {"md": None})
        monkeypatch.setattr(workzones, "snapshot", lambda now=None: found)
        monkeypatch.setattr(route_cache, "_edits_part", lambda: [1, [], 0])
        monkeypatch.setattr(route_cache, "_approved_part", lambda preset: [])
        key = route_cache.key_for({"points": [[0, 0]], "preset": "default"}, "night", "t", "")
        assert key is not None and 30 < key.valid_s <= 60

    @pytest.mark.django_db
    def test_kept_no_later_than_a_daily_closure_opens_or_closes(self, settings, monkeypatch):
        """Hunt 2, T8: a daily 9 am to 3 pm closure, asked about at 8:59:30. Before, only its
        start and end (weeks away) were moments, so the answer was kept the full time to live
        (2 min), through 9:00; now 30 s, and at 2:59:30 pm 30 s too."""
        from routemaker.ridetime import ZONE

        settings.ROUTE_CACHE_TTL_S = route_cache.TTL_S
        now = datetime(2026, 11, 10, 8, 59, 30, tzinfo=ZONE).astimezone(UTC)
        zone = wz.Zone(
            "z", "md", wz.CLOSED, 0, ((0, 0), (0, 1)), None, None,
            now - timedelta(days=1), now + timedelta(days=30), daily=(9, 0, 15, 0),
        )  # fmt: skip
        found = workzones.Snapshot((zone,), {"md": "current"}, {"md": None})
        monkeypatch.setattr(workzones, "snapshot", lambda now=None: found)
        monkeypatch.setattr(route_cache, "_edits_part", lambda: [1, [], 0])
        monkeypatch.setattr(route_cache, "_approved_part", lambda preset: [])
        fields = {"points": [[0, 0]], "preset": "default"}
        key = route_cache.key_for(fields, "night", "t", "", now=now)
        assert key is not None and key.valid_s == pytest.approx(30)
        later = now + timedelta(hours=6)
        key = route_cache.key_for(fields, "night", "t", "", now=later)
        assert key is not None and key.valid_s == pytest.approx(30)
        # Past the day's last edge, the time to live again.
        evening = now + timedelta(hours=8)
        key = route_cache.key_for(fields, "night", "t", "", now=evening)
        assert key is not None and key.valid_s == pytest.approx(route_cache.ttl_s())

    def test_the_request_part_leaves_quick_out_and_rounds_the_points(self) -> None:
        # Rounded to 1e-5 degrees (about 1 m): the same point sent again, give or take its
        # last float places, is the same key.
        a = route_cache.request_part({"points": [[-77.040001, 38.900001]], "quick": True})
        b = route_cache.request_part({"points": [[-77.040002, 38.900002]], "quick": False})
        assert a == b == {"points": [[-77.04, 38.9]]}
        assert json.dumps(a)

    def test_a_point_moved_a_few_metres_is_another_key(self) -> None:
        """Hunt P5: two points 11 m apart once rounded to one 1e-4 cell, though a stop snaps
        and a dirt trail opens within 15 m of the exact point: a marker dragged onto a trail
        got the route from before. They are two keys now."""
        from core import trail_touch

        a = route_cache.request_part({"points": [[-77.05004, 38.90004]]})
        b = route_cache.request_part({"points": [[-77.04996, 38.89996]]})
        assert a != b
        # Under the trail opt-in's and a stop's reach, so either may touch what the other
        # does not.
        apart = routing.haversine(
            routing.Point(-77.05004, 38.90004), routing.Point(-77.04996, 38.89996)
        )
        assert apart < min(trail_touch.TOUCH_M, routing.STOP_RADIUS_M)

    def test_off_at_zero(self, settings) -> None:
        settings.ROUTE_CACHE_TTL_S = 0
        assert route_cache.key_for({"points": [], "preset": "default"}, "night", "t", "") is None

    def test_a_request_reads_each_approval_once(self, monkeypatch) -> None:
        """The key and the plan it misses read the Avoid list, ratings, hazards, beacons and
        the raters' version once between them; each request reads them afresh."""
        from core import (
            avoid_junctions,
            flashing_signals,
            junction_raters,
            junction_suggestions,
            mass_hazards,
        )

        reads: list[str] = []

        def reader(name, value):
            def read():
                reads.append(name)
                return value

            return read

        monkeypatch.setattr(avoid_junctions, "approved", reader("avoid", ()))
        monkeypatch.setattr(junction_suggestions, "approved_ratings", reader("ratings", ()))
        monkeypatch.setattr(mass_hazards, "approved", reader("hazards", {}))
        monkeypatch.setattr(flashing_signals, "active", reader("beacons", ()))
        monkeypatch.setattr(junction_raters, "digest", reader("raters", ""))

        @route_cache.reads_approvals_once
        def request() -> None:
            route_cache._approved_part("mass-ride")
            route_cache.avoid_list()
            route_cache.junction_ratings()
            route_cache.mass_ride_hazards()
            route_cache.beacons()

        request()
        assert sorted(reads) == ["avoid", "beacons", "hazards", "raters", "ratings"]
        request()
        assert len(reads) == 10
        # Outside a request, read every time.
        route_cache.avoid_list()
        route_cache.avoid_list()
        assert reads[-2:] == ["avoid", "avoid"]

    def test_a_call_with_no_time_left_counts_as_failed(self, settings) -> None:
        """Skipped before it is sent, it is still a call the plan went without."""
        timings = timing.Timings()
        token = timing.start(timings)
        try:
            with pytest.raises(routing.DeadlineExceeded):
                routing._call(
                    next(iter(settings.VALHALLA_UPSTREAMS)),
                    "route",
                    {},
                    routing.Deadline(at=routing.clock() - 1.0, per_call_s=5.0),
                )
        finally:
            timing.stop(token)
        assert timings.failures == 1

    @pytest.mark.parametrize(
        "part",
        [
            {"calm_search": {"limited": None, "alternates": {"limited": "time"}}},
            {"dodges": {"limited": "time"}},
            {"hills_seek": {"limited": None, "climb_seek": {"limited": "time"}}},
            {"avoid_search": {"decision": "avoided", "alternate": "time"}},
            # Hunt S5: the trail seek's table read cut short, and the red pass.
            {"calm_search": {"limited": None, "seek": {"limited": "time"}}},
            {"calm_search": {"limited": None, "seek": {"limited": "table"}}},
            {"calm_search": {"limited": None, "seek": {"limited": "error"}}},
            {"calm_search": {"limited": None, "seek": {"limited": "unread"}}},
            {"red_crossings": {"decision": "kept", "limited": "time"}},
            {"red_crossings": {"decision": "kept", "limited": "unread"}},
            {"red_crossings": {"decision": "kept", "limited": "error"}},
            # Hunt 2, P2-3: a loop whose ways back ran out of time.
            {"loop": {"fallback": "time", "tried": 0}},
            # Residual review 2026-12-10, R2: a route the plan's time ran out on unread.
            {"unread_m": 6795.0},
        ],
    )
    def test_an_answer_a_pass_stopped_for_time_is_not_kept(self, part) -> None:
        body = {"variant": "standard", **part}
        assert not route_cache.keepable(body, "standard", 0)

    def test_an_answer_whose_passes_stopped_for_other_reasons_is_kept(self) -> None:
        body = {
            "variant": "standard",
            "calm_search": {"limited": None, "alternates": {"limited": None}},
            "dodges": {"limited": "checks"},
            "hills_seek": {"limited": None, "climb_seek": {"limited": "no_climbs"}},
            "avoid_search": {"decision": "avoided"},
            "loop": {"fallback": "out_and_back", "tried": 4},
        }
        assert route_cache.keepable(body, "standard", 0)

    @pytest.mark.parametrize("seek", ["span", "busier", "not_worth", "roadway_only", None])
    @pytest.mark.parametrize("red", ["no_route", None])
    def test_a_seek_or_red_pass_that_finished_is_kept(self, seek, red) -> None:
        """A trail seek that found nothing worth it, or a red with no way round, is the
        answer a retry would give again."""
        body = {
            "variant": "standard",
            "calm_search": {"limited": None, "seek": {"limited": seek}},
            "red_crossings": {"decision": "kept", "limited": red},
        }
        assert route_cache.keepable(body, "standard", 0)


LOCMEM = "django.core.cache.backends.locmem.LocMemCache"


class TestSharedCache:
    """The answer cache the api's workers share (audit S14; the owner signed off a ~16 MB
    memcached on beta, 2026-10-27). Django's own in-memory cache stands in for memcached."""

    @pytest.fixture
    def shared(self, settings):
        settings.ROUTE_CACHE_TTL_S = route_cache.TTL_S
        settings.CACHES = {
            "default": {"BACKEND": LOCMEM},
            route_cache.SHARED: {"BACKEND": LOCMEM, "LOCATION": "shared-routes"},
        }
        from django.core.cache import caches

        route_cache.clear()
        yield caches[route_cache.SHARED]
        route_cache.clear()

    def test_an_answer_kept_by_one_worker_is_given_by_another(self, shared) -> None:
        body = {"provisional": False, "route": [[-77.0, 38.9]], "rank": 1}
        route_cache.put("k", body)
        # Kept in the shared cache, not this process's memory, so every worker reads it.
        assert route_cache.size() == 0
        assert shared.get(route_cache._shared_name("k", route_cache.FULL)) is not None
        given = route_cache.get("k")
        assert given == body and given is not body

    def test_a_first_route_is_replaced_by_its_full_plan(self, shared) -> None:
        route_cache.put("k", {"provisional": True, "n": 1})
        assert route_cache.get("k") is None
        assert route_cache.get("k", quick=True) == {"provisional": True, "n": 1}
        route_cache.put("k", {"provisional": False, "n": 2})
        assert route_cache.get("k", quick=True) == {"provisional": False, "n": 2}
        assert shared.get(route_cache._shared_name("k", route_cache.QUICK)) is None

    def test_kept_in_whole_seconds_and_never_past_the_answers_life(
        self, shared, monkeypatch
    ) -> None:
        kept: list = []
        monkeypatch.setattr(shared, "set", lambda name, value, timeout: kept.append(timeout))
        route_cache.put("a", {"provisional": False}, 79.9)
        route_cache.put("b", {"provisional": False}, 0.5)
        route_cache.put("c", {"provisional": False}, 10_000)
        assert kept == [79, route_cache.TTL_S]

    def test_an_answer_too_large_for_memcached_is_not_sent(self, shared, monkeypatch) -> None:
        monkeypatch.setattr(route_cache, "MAX_SHARED_BYTES", 64)
        sent: list = []
        monkeypatch.setattr(shared, "set", lambda *args: sent.append(args))
        route_cache.put("big", {"provisional": False, "route": list(range(1000))})
        assert sent == []
        assert route_cache.get("big") is None

    def test_a_cache_that_fails_is_passed_over(self, shared, monkeypatch) -> None:
        class Broken:
            def __getattr__(self, name):
                def fail(*_args, **_kw):
                    raise ConnectionError("memcached is down")

                return fail

        monkeypatch.setattr(route_cache, "_shared", lambda: Broken())
        route_cache.put("k", {"provisional": False})
        assert route_cache.get("k") is None
        assert route_cache.get("k", quick=True) is None
        route_cache.clear()

    def test_a_cache_that_cannot_be_made_leaves_each_worker_its_own(
        self, settings, monkeypatch
    ) -> None:
        # An api image without pymemcache, say: planning goes on, as before the shared cache.
        settings.ROUTE_CACHE_TTL_S = route_cache.TTL_S
        settings.CACHES = {
            "default": {"BACKEND": LOCMEM},
            route_cache.SHARED: {"BACKEND": "no.such.module.MemcacheCache"},
        }
        monkeypatch.setattr(route_cache, "_unusable", [])
        route_cache.put("k", {"provisional": False})
        assert route_cache.get("k") == {"provisional": False}
        assert route_cache.size() == 1
        route_cache.clear()

    def test_an_answer_from_other_code_is_not_given(self, shared, monkeypatch) -> None:
        monkeypatch.setattr(route_cache, "_code_memo", ["release-a"])
        route_cache.put("k", {"provisional": False})
        assert route_cache.get("k") is not None
        monkeypatch.setattr(route_cache, "_code_memo", ["release-b"])
        assert route_cache.get("k") is None

    def test_the_code_fingerprint_is_made_once_from_the_source(self, monkeypatch) -> None:
        monkeypatch.setattr(route_cache, "_code_memo", [])
        first = route_cache._code()
        assert len(first) == 16 and route_cache._code() == first

    def test_a_memcached_that_is_down_costs_a_miss(self, settings) -> None:
        pytest.importorskip("pymemcache")
        from config.settings import caches_for

        settings.ROUTE_CACHE_TTL_S = route_cache.TTL_S
        # Nothing listens on port 1.
        settings.CACHES = caches_for("127.0.0.1:1")
        began = time.monotonic()
        route_cache.put("k", {"provisional": False, "n": 1})
        assert route_cache.get("k") is None
        assert route_cache.get("k", quick=True) is None
        route_cache.clear()
        assert time.monotonic() - began < 2.0


class TestCachesSetting:
    def test_without_a_location_each_worker_keeps_its_own(self) -> None:
        from config.settings import caches_for

        assert caches_for("") == {"default": {"BACKEND": LOCMEM}}

    def test_with_one_the_routes_cache_is_a_memcached_that_never_raises(self) -> None:
        from config.settings import caches_for

        made = caches_for("memcached:11211")
        assert made["default"] == {"BACKEND": LOCMEM}
        routes = made[route_cache.SHARED]
        assert routes["BACKEND"] == "django.core.cache.backends.memcached.PyMemcacheCache"
        assert routes["LOCATION"] == "memcached:11211"
        assert routes["OPTIONS"]["ignore_exc"] is True and routes["OPTIONS"]["no_delay"] is True
        assert routes["OPTIONS"]["timeout"] <= 0.25

    def test_it_never_unpickles_what_the_server_hands_back(self) -> None:
        import pickle

        from config.settings import caches_for

        serde = caches_for("memcached:11211")[route_cache.SHARED]["OPTIONS"]["serde"]
        assert serde.serialize("k", b"answer") == (b"answer", 0)
        with pytest.raises(TypeError):
            serde.serialize("k", {"a": 1})
        # An item stored with pymemcache's pickle flag (1) by anything else is a miss.
        assert serde.deserialize("k", pickle.dumps({"a": 1}), 1) is None
        assert serde.deserialize("k", b"answer", 0) == b"answer"


def test_an_expired_answer_is_swept_even_when_nobody_asks_again(settings, monkeypatch) -> None:
    # A quiet worker keeps no route, and its start, past its 2 minutes (core.weather's sweep).
    settings.ROUTE_CACHE_TTL_S = route_cache.TTL_S
    monkeypatch.setattr(route_cache, "_shared", lambda: None)
    now = [1000.0]
    timers: list = []
    monkeypatch.setattr(route_cache, "_clock", lambda: now[0])
    monkeypatch.setattr(route_cache, "_later", lambda delay, run: timers.append((delay, run)))
    monkeypatch.setattr(route_cache, "_sweep_due", False)
    route_cache.clear()
    route_cache.put("a", {"provisional": False})
    route_cache.put("b", {"provisional": False}, 30)
    assert len(timers) == 1 and timers[0][0] == route_cache.TTL_S
    now[0] += route_cache.TTL_S
    timers.pop()[1]()
    assert route_cache.size() == 0 and not timers
