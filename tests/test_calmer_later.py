"""The calmer-route search's later look (core.calmer_later; the owner, 2026-12-19: "Keep
looking after showing route")."""

from __future__ import annotations

import contextlib
import contextvars
import json
import os
import threading
from types import SimpleNamespace

import pytest
from django.test import override_settings
from test_route_api import (  # noqa: F401 - fixtures
    good_body,
    hold_slots,
    other_connection,
    router,
    segments,
    spanning,
    standard_router,
)

from core import (
    api,
    calmer_later,
    parallel,
    presets,
    ratelimit,
    refine,
    route_cache,
    router_memo,
    routing,
)

db = pytest.mark.django_db
TIMED_OUT = {"rate": 1.0, "rounds": 1, "excluded": 0, "limited": "time"}


class Clock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class Shared:
    """A memcached of the test's own: what it keeps expires by the routing clock."""

    def __init__(self) -> None:
        self.kept: dict = {}

    def set(self, name, value, ttl) -> None:
        self.kept[name] = (value, routing.clock() + ttl)

    def get(self, name):
        value, until = self.kept.get(name, (None, 0.0))
        return value if until > routing.clock() else None

    def delete(self, name) -> None:
        self.kept.pop(name, None)


@pytest.fixture(autouse=True)
def shared(monkeypatch):
    """The deployment's shared route cache, as compose's memcached gives it."""
    store = Shared()
    monkeypatch.setattr(calmer_later, "_store", lambda: store)
    return store


@pytest.fixture
def held_threads(monkeypatch):
    """The threads a look would start, kept, not started: the test runs one itself."""
    made: list = []

    def keep(name, target, *args) -> None:
        made.append(SimpleNamespace(name=name, target=target, args=args))

    monkeypatch.setattr(calmer_later, "_start", keep)
    # The look runs on the test's own connection here, which the test needs after it.
    monkeypatch.setattr(calmer_later.connections, "close_all", lambda: None)
    return made


@pytest.fixture
def timed_out(monkeypatch):
    """Every plan's calm search ran out of time."""
    real = routing.plan_onward

    def plan(*args, **kwargs):
        answered = real(*args, **kwargs)
        answered["calm_search"] = {**(answered.get("calm_search") or TIMED_OUT), "limited": "time"}
        return answered

    monkeypatch.setattr(routing, "plan_onward", plan)


def plan_asking(client, body=None, **headers):
    return client.post(
        "/api/route",
        data=json.dumps(body or good_body()),
        content_type="application/json",
        **headers,
    )


def run_look(threads) -> None:
    look = next(t for t in threads if t.name == "calmer-later")
    look.target(*look.args)


# --- Only where the search ran out of time ------------------------------------------------


@pytest.mark.parametrize("limited", [None, "ceiling", "untraceable"])
def test_no_look_where_the_search_did_not_run_out_of_time(limited, held_threads) -> None:
    original = calmer_later.FollowUp()
    original.final("standard", {"legs": []}, None, None)
    answered = {"variant": "standard", "calm_search": {**TIMED_OUT, "limited": limited}}
    assert calmer_later.offer(answered, original, None, routing.clock()) is answered
    assert held_threads == []


def test_a_look_where_the_search_ran_out_of_time(held_threads) -> None:
    original = calmer_later.FollowUp()
    original.final("standard", {"legs": []}, None, None)
    answered = {"variant": "standard", "calm_search": dict(TIMED_OUT)}
    offered = calmer_later.offer(answered, original, None, routing.clock())
    token = offered["calm_search"]["later"]
    assert token and len(held_threads) == 1
    assert calmer_later.read(token) == {"state": "looking"}
    assert "later" not in answered["calm_search"], "the answer itself is not changed"


def test_the_switch_turns_it_off(monkeypatch, held_threads) -> None:
    monkeypatch.setattr(calmer_later, "ENABLED", False)
    original = calmer_later.FollowUp()
    original.final("standard", {"legs": []}, None, None)
    answered = {"variant": "standard", "calm_search": dict(TIMED_OUT)}
    assert calmer_later.offer(answered, original, None, routing.clock()) is answered
    assert held_threads == []


@db
class TestThePlan:
    def test_only_a_plan_that_asks_gets_a_look(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        timed_out,
        held_threads,
    ) -> None:
        router(standard_router())
        assert plan_asking(client).json()["calm_search"]["later"] is None
        assert held_threads == []
        later = plan_asking(client, HTTP_X_CALMER_LATER="1").json()["calm_search"]["later"]
        assert later and len(held_threads) == 1

    def test_the_same_route_again_is_not_offered(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        timed_out,
        held_threads,
    ) -> None:
        router(standard_router())
        token = plan_asking(client, HTTP_X_CALMER_LATER="1").json()["calm_search"]["later"]
        run_look(held_threads)
        assert client.get(f"/api/route/calmer/{token}").json() == {"state": "none", "route": None}

    def test_the_same_trip_asked_again_keeps_the_look_under_way(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        held_threads,
        monkeypatch,
        settings,
    ) -> None:
        """A long trip's answer is kept two minutes: a reload is given it with the look still
        running for it, which the reload does not stop."""
        settings.ROUTE_CACHE_TTL_S = route_cache.TTL_S
        route_cache.clear()
        router(standard_router())
        real = routing.plan_onward
        made: list = []

        def plan(*args, **kwargs):
            made.append(1)
            answered = real(*args, **kwargs)
            return {**answered, "calm_search": {**TIMED_OUT, "limited": "span"}}

        monkeypatch.setattr(routing, "plan_onward", plan)
        first = plan_asking(client, HTTP_X_CALMER_LATER="1").json()["calm_search"]["later"]
        assert first
        running = routing._StopWatch(None)
        monkeypatch.setattr(calmer_later, "_running", {running})
        again = plan_asking(client, HTTP_X_CALMER_LATER="1").json()["calm_search"]["later"]
        assert len(made) == 1, "the second is the kept answer"
        assert again == first and len(held_threads) == 1
        assert running.cancelled is False
        # Not for a caller that did not ask, nor once the look has found nothing.
        assert plan_asking(client).json()["calm_search"]["later"] is None
        calmer_later.keep(first, {"state": "none"}, routing.clock() + 60)
        last = plan_asking(client, HTTP_X_CALMER_LATER="1").json()["calm_search"]["later"]
        assert last is None and len(made) == 1
        # A plan really made still stops a look on its worker.
        route_cache.clear()
        plan_asking(client)
        assert running.cancelled is True
        route_cache.clear()

    def test_a_far_trip_with_no_calm_search_is_answered_with_its_look(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        held_threads,
        monkeypatch,
        settings,
    ) -> None:
        """Richmond to Williamsburg on beta (0.52): `calm_search` null, so the answer
        named the look alone, failed its own schema and was a 500; the kept answer too."""
        settings.ROUTE_CACHE_TTL_S = route_cache.TTL_S
        route_cache.clear()
        router(standard_router())
        monkeypatch.setattr(refine, "LONG_CALM_SPAN_M", 1.0)
        monkeypatch.setattr(ratelimit, "memory_tight", lambda: False)
        monkeypatch.setattr(calmer_later, "calmer", lambda new, old, ctx: True)
        real = routing.plan_onward
        monkeypatch.setattr(
            routing, "plan_onward", lambda *a, **k: {**real(*a, **k), "calm_search": None}
        )
        assert plan_asking(client).json()["calm_search"] is None
        route_cache.clear()
        answers = [plan_asking(client, HTTP_X_CALMER_LATER="1") for _ in range(2)]
        assert [a.status_code for a in answers] == [200, 200]
        first, again = (a.json()["calm_search"] for a in answers)
        assert first["later"] and again["later"] == first["later"]
        assert first["limited"] is None and first["rounds"] == 0
        run_look(held_threads)
        found = client.get(f"/api/route/calmer/{first['later']}")
        assert found.status_code == 200 and found.json()["state"] == "found"
        assert found.json()["route"]["calm_search"]["later"] is None
        route_cache.clear()

    def test_a_calmer_route_found_is_offered_whole(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        timed_out,
        held_threads,
        monkeypatch,  # noqa: F811
    ) -> None:
        router(standard_router())
        monkeypatch.setattr(calmer_later, "calmer", lambda new, old, ctx: True)
        token = plan_asking(client, HTTP_X_CALMER_LATER="1").json()["calm_search"]["later"]
        run_look(held_threads)
        found = client.get(f"/api/route/calmer/{token}").json()
        assert found["state"] == "found"
        assert found["route"]["geometry"]["type"] == "LineString"

    def test_no_look_for_fast_whose_answer_may_be_another_candidate(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        timed_out,
        held_threads,
    ) -> None:
        router(standard_router())
        answered = plan_asking(client, good_body("fast"), HTTP_X_CALMER_LATER="1").json()
        assert answered["calm_search"]["later"] is None
        assert held_threads == []

    def test_no_look_without_the_shared_cache_the_workers_all_read(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        timed_out,
        held_threads,
        monkeypatch,
    ) -> None:
        router(standard_router())
        monkeypatch.setattr(calmer_later, "_store", lambda: None)
        answered = plan_asking(client, HTTP_X_CALMER_LATER="1").json()
        assert answered["calm_search"]["later"] is None
        assert held_threads == []

    def test_no_look_round_roads_the_rider_marked_closed(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        timed_out,
        held_threads,
    ) -> None:
        # Its answer may be another plan's, set off the other way (`routing.plan_onward`).
        router(standard_router())
        body = {**good_body(), "blocked_lines": [[[-77.0, 38.9], [-77.001, 38.901]]]}
        answered = plan_asking(client, body, HTTP_X_CALMER_LATER="1").json()
        assert answered["calm_search"]["later"] is None
        assert held_threads == []

    def test_an_ill_formed_token_is_answered_none(self, client) -> None:
        assert client.get("/api/route/calmer/short").json() == {"state": "none", "route": None}


def test_the_plan_reads_each_approval_once() -> None:
    assert api._planned.__wrapped__.__name__ == "_planned"
    assert not hasattr(api._later_asked, "__wrapped__")


def test_no_look_for_a_cancelled_plan(held_threads) -> None:
    original = calmer_later.FollowUp()
    original.final("standard", {"legs": []}, None, None)
    answered = {"variant": "standard", "calm_search": dict(TIMED_OUT)}

    def offered():
        routing.watch_cancel(SimpleNamespace(cancelled=True))
        return calmer_later.offer(answered, original, None, routing.clock())

    assert contextvars.copy_context().run(offered) is answered
    assert held_threads == []


# --- Running a look ------------------------------------------------------------------------


@pytest.fixture
def free_slot(monkeypatch, held_threads):
    """A look that gets its slot at once, with no other plan running."""
    order: list = []
    monkeypatch.setattr(calmer_later, "_slot", lambda until, min_s: ["slot"])
    monkeypatch.setattr(calmer_later, "_others_routing", lambda: False)
    monkeypatch.setattr(ratelimit, "release", lambda held: order.append(("release", held)))
    real_settle = parallel.settle
    monkeypatch.setattr(
        parallel, "settle", lambda timeout: order.append(("settle", timeout)) or real_settle(0)
    )
    return order


def run(token, plan, busy_before=500.0, watch=None, avoids=0, reds=0) -> dict:
    def go():
        if watch is not None:
            routing.watch_cancel(watch)
        before = (busy_before, avoids, reds)
        calmer_later._run(token, {"standard": {}}, before, plan, routing.clock() + 110)

    contextvars.copy_context().run(go)
    return calmer_later.read(token)


def found_plan(busy_m: float):
    def plan(started):
        routing._follow_up.get().calmer["standard"] = True
        return {
            "variant": "standard",
            "stress_m": {"1": 1000.0, "3": busy_m},
            "calm_search": dict(TIMED_OUT),
        }

    return plan


def test_a_calmer_route_found_no_longer_says_the_search_ran_out(free_slot) -> None:
    found = run("found-token-0001", found_plan(400.0))
    assert found["state"] == "found"
    assert found["route"]["calm_search"]["limited"] is None
    # Its calls on the router pool end before its slot is given back.
    assert free_slot == [("settle", routing.LONG_ROUTER_TIMEOUT_S), ("release", ["slot"])]
    assert calmer_later._running == set()


def test_an_answer_busier_than_the_one_shown_is_never_offered(free_slot) -> None:
    # Ranked calmer on its graph, but more metres at stress 3, 4 or Avoid than the answer shown.
    assert run("busier-token-0001", found_plan(501.0))["state"] == "none"
    avoid = found_plan(0.0)

    def with_avoid(started):
        answered = avoid(started)
        answered["stress_m"]["5"] = 501.0
        return answered

    assert run("busier-token-0002", with_avoid)["state"] == "none"


def test_an_answer_through_more_avoid_or_red_junctions_is_never_offered(free_slot) -> None:
    # Ranked calmer on its graph and fewer busy metres, but one more Avoid junction, or one more
    # red junction, than the answer shown.
    calm = found_plan(0.0)

    def through(**extra):
        return lambda started: {**calm(started), **extra}

    avoid = through(avoid_junctions=[{"id": 1}])
    assert run("avoid-token-00001", avoid)["state"] == "none"
    assert run("avoid-token-00002", avoid, avoids=1)["state"] == "found"
    red = through(
        red_crossings={"reds": 1, "decision": "kept", "limited": None, "reds_after": None}
    )
    assert run("red-token-0000001", red)["state"] == "none"
    assert run("red-token-0000002", red, reds=1)["state"] == "found"
    # Where the red-crossing pass took the way round, its count is the way round's.
    round_ = through(
        red_crossings={"reds": 2, "decision": "avoided", "limited": None, "reds_after": 0}
    )
    assert run("red-token-0000003", round_)["state"] == "found"


def test_what_the_guard_compares_of_the_answer_shown() -> None:
    answered = {
        "stress_m": {"1": 900.0, "3": 100.0, "4": 20.0, "5": 5.0},
        "avoid_junctions": [{"id": 1}, {"id": 2}],
        "red_crossings": {"reds": 3, "decision": "kept"},
    }
    assert calmer_later.exposure_of(answered) == (125.0, 2, 3)
    assert calmer_later.exposure_of({}) == (0.0, 0, 0)


def test_a_rider_plan_on_the_worker_stops_a_look_at_once(free_slot) -> None:
    def plan(started):
        calmer_later.give_way()
        routing.check_cancel()
        return found_plan(0.0)(started)

    assert run("give-way-token-01", plan)["state"] == "none"


def test_a_replanned_route_stops_the_look_through_its_plans_cancel(free_slot) -> None:
    from core import plan_cancel

    watch = plan_cancel.Watch("k")
    watch.cancelled = True  # Go's cancelRoute of the answered plan's id, as the look sees it.

    def plan(started):
        routing.check_cancel()
        return found_plan(0.0)(started)

    assert run("cancelled-token-01", plan, watch=watch)["state"] == "none"


# --- Never a busier route ----------------------------------------------------------------


def reading(rated: float, avoid: float = 0.0, red: float = 0.0):
    return SimpleNamespace(rated_exposure_m=rated, avoid_junction_m=avoid, red_m=red)


def test_a_busier_route_is_never_offered_whatever_its_ranking(monkeypatch) -> None:
    monkeypatch.setattr(refine, "better", lambda new, old, ctx: True)
    assert not calmer_later.calmer(reading(501.0), reading(500.0), None)
    # A red junction counts as busy road, as in the Traffic-wins guard.
    assert not calmer_later.calmer(reading(400.0, red=200.0), reading(500.0), None)
    assert calmer_later.calmer(reading(450.0), reading(500.0), None)


def test_a_route_no_busier_but_not_better_by_the_search_is_not_offered(monkeypatch) -> None:
    monkeypatch.setattr(refine, "better", lambda new, old, ctx: False)
    assert not calmer_later.calmer(reading(100.0), reading(500.0), None)
    assert not calmer_later.calmer(None, reading(500.0), None)


# --- Gone within two minutes ---------------------------------------------------------------


def test_what_a_look_found_is_gone_two_minutes_after_the_plan_arrived(monkeypatch) -> None:
    clock = Clock()
    monkeypatch.setattr(routing, "clock", clock)
    arrived = clock.now
    calmer_later.keep(
        "token-for-test-01", {"state": "found", "route": {"points": "x"}}, arrived + 120
    )
    clock.now = arrived + 119
    assert calmer_later.read("token-for-test-01")["state"] == "found"
    clock.now = arrived + 120
    assert calmer_later.read("token-for-test-01") == {"state": "none"}


def test_no_look_starts_without_time_for_it_inside_the_two_minutes(
    monkeypatch, held_threads
) -> None:
    clock = Clock()
    monkeypatch.setattr(routing, "clock", clock)
    original = calmer_later.FollowUp()
    original.final("standard", {"legs": []}, None, None)
    answered = {"variant": "standard", "calm_search": dict(TIMED_OUT)}
    # The plan arrived 70 s ago: 120 - 10 - 70 leaves 40 s, less than the ordinary plan's.
    assert calmer_later.offer(answered, original, None, clock.now - 70) is answered
    assert held_threads == []


def test_a_look_stops_before_the_two_minutes_and_keeps_nothing_past_them(
    monkeypatch, held_threads
) -> None:
    clock = Clock()
    monkeypatch.setattr(routing, "clock", clock)
    monkeypatch.setattr(calmer_later, "_slot", lambda until, min_s: [])
    monkeypatch.setattr(calmer_later, "_others_routing", lambda: False)
    budgets: list = []
    against = {"standard": {"legs": []}}

    def plan(started):
        look = routing._follow_up.get()
        budgets.append((look.budget_s, routing.plan_budget_s(False, False), routing.search_scale()))
        return {"variant": "standard"}

    contextvars.copy_context().run(
        calmer_later._run, "token-for-test-02", against, 0.0, plan, clock.now + 100
    )
    # The look's whole budget ends FINISH_S before the two minutes are up.
    assert budgets == [(90.0, 90.0, 90.0 / routing.PLAN_BUDGET_S)]
    assert against == {}, "the original route is dropped"
    assert calmer_later.read("token-for-test-02") == {"state": "none"}
    clock.now += 100
    assert calmer_later.read("token-for-test-02") == {"state": "none"}

    # The watcher stops a look at FINISH_S before the end, whatever it is doing.
    stop = routing._StopWatch(None)
    done = SimpleNamespace(wait=lambda s: setattr(clock, "now", clock.now + s) or False)
    clock.now = 0.0
    calmer_later._watch(stop, done, 30.0)
    assert stop.cancelled and clock.now == pytest.approx(30.0 - calmer_later.FINISH_S)


def test_the_budget_is_the_ordinary_one_outside_a_look() -> None:
    assert routing.plan_budget_s(False, False) == routing.PLAN_BUDGET_S
    assert routing.search_scale() == 1.0
    with routing.following_up(calmer_later.FollowUp()):
        assert routing.plan_budget_s(False, False) == routing.PLAN_BUDGET_S
        assert routing.search_scale() == 1.0
    with routing.following_up(calmer_later.FollowUp(80.0, {})):
        # A long ride's look has its own budget too.
        assert routing.plan_budget_s(True, True) == 80.0


# --- Gives way to plans --------------------------------------------------------------------


def test_a_look_that_gets_no_slot_plans_nothing(monkeypatch) -> None:
    monkeypatch.setattr(calmer_later, "_slot", lambda until, min_s: None)
    monkeypatch.setattr(calmer_later.connections, "close_all", lambda: None)
    planned: list = []
    contextvars.copy_context().run(
        calmer_later._run,
        "token-for-test-03",
        {},
        0.0,
        lambda started: planned.append(1),
        routing.clock() + 110,
    )
    assert planned == [] and calmer_later.read("token-for-test-03") == {"state": "none"}


def test_a_look_gives_way_once_another_plan_takes_a_slot(monkeypatch) -> None:
    monkeypatch.setattr(calmer_later, "_others_routing", lambda: True)
    monkeypatch.setattr(calmer_later.connections, "close_all", lambda: None)
    stop = routing._StopWatch(None)
    done = SimpleNamespace(wait=lambda s: False)
    calmer_later._watch(stop, done, routing.clock() + 110)
    assert stop.cancelled
    with pytest.raises(routing.PlanCancelled):
        stop.check()


def _pool(monkeypatch, total: int, free: int, options: int) -> None:
    """Routing's pool as `_others_routing` reads it, with no database."""
    monkeypatch.setattr(
        ratelimit.CALMER_LATER_IN_FLIGHT.__class__, "total", property(lambda s: total)
    )
    monkeypatch.setattr(ratelimit, "deployment_free", lambda limit: free)
    monkeypatch.setattr(ratelimit, "running", lambda limit: options)


def test_route_options_beside_the_look_are_not_another_plan_but_a_full_pool_is(monkeypatch) -> None:
    """Go asks for its route options as the route shows: the look waits them out rather than
    give way to them, but where they leave no slot (beta's two) the next plan would be refused."""
    _pool(monkeypatch, total=6, free=4, options=1)
    assert not calmer_later._others_routing()
    _pool(monkeypatch, total=6, free=3, options=1)
    assert calmer_later._others_routing(), "a plan beside the look and the options"
    _pool(monkeypatch, total=2, free=0, options=1)
    assert calmer_later._others_routing(), "no slot left for a plan"


def _timed_slot(monkeypatch, answers: list, options: list) -> tuple[Clock, list]:
    """`_slot` on a clock of the test's: `answers` are take_background's in turn (None after),
    `options` whether route options run at each try (False after)."""
    clock = Clock()
    monkeypatch.setattr(routing, "clock", clock)
    monkeypatch.setattr(calmer_later.time, "sleep", lambda s: setattr(clock, "now", clock.now + s))
    tries: list = []

    def take(limit, client):
        tries.append(clock.now)
        return answers.pop(0) if answers else None

    monkeypatch.setattr(ratelimit, "take_background", take)
    monkeypatch.setattr(calmer_later, "_others_routing", lambda: False)
    monkeypatch.setattr(
        calmer_later, "_options_running", lambda: options.pop(0) if options else False
    )
    return clock, tries


def test_a_look_lets_the_route_options_start_and_waits_them_out(monkeypatch) -> None:
    # Options running for 30 s, three times SLOT_WAIT_S, then the slot is free.
    answers = [None] * 30 + [["slot"]]
    clock, tries = _timed_slot(monkeypatch, answers, [True] * 30)
    start = clock.now
    assert calmer_later._slot(start + 120, 20.0) == ["slot"]
    assert tries[0] == start + calmer_later.OPTIONS_GRACE_S, "the options start first"
    assert clock.now - start > calmer_later.SLOT_WAIT_S + calmer_later.OPTIONS_GRACE_S


def test_a_look_waits_for_route_options_only_while_it_still_fits(monkeypatch) -> None:
    clock, tries = _timed_slot(monkeypatch, [], [True] * 1000)
    start = clock.now
    until = start + 120
    assert calmer_later._slot(until, 20.0) is None
    assert tries[-1] <= until - calmer_later.FINISH_S - 20.0


def test_without_route_options_a_look_waits_only_slot_wait_s(monkeypatch) -> None:
    clock, tries = _timed_slot(monkeypatch, [], [])
    start = clock.now
    assert calmer_later._slot(start + 120, 20.0) is None
    assert tries[-1] - tries[0] <= calmer_later.SLOT_WAIT_S


@db
class TestSlots:
    # Each side holds its slots on a connection of its own, as on beta: an advisory lock is
    # re-entrant on one connection, so a second take there gets the slot the first holds.
    @override_settings(ROUTING_CONCURRENCY=2)
    def test_route_options_are_never_refused_for_the_look_on_betas_pool_of_two(self) -> None:
        assert ratelimit.NEIGHBOURS_IN_FLIGHT.outranks == ratelimit.CALMER_LATER_IN_FLIGHT.scope_id
        look_limit = ratelimit.CALMER_LATER_IN_FLIGHT
        look = hold_slots(
            [
                (look_limit.total_class, 0),
                (ratelimit._client_class(look_limit), ratelimit.SITE_WIDE),
            ]
        )
        try:
            options = ratelimit.take_background(ratelimit.NEIGHBOURS_IN_FLIGHT, 12345)
            assert options, "the options take the other slot"
            try:
                assert ratelimit.running(ratelimit.NEIGHBOURS_IN_FLIGHT) == 1
                assert calmer_later._others_routing(), "none left: the look gives way"
            finally:
                ratelimit.release(options)
        finally:
            look.close()

    @override_settings(ROUTING_CONCURRENCY=2)
    def test_the_look_takes_no_slot_while_route_options_run_on_betas_pool_of_two(self) -> None:
        options_limit = ratelimit.NEIGHBOURS_IN_FLIGHT
        options = hold_slots(
            [
                (options_limit.total_class, 1),
                (ratelimit._client_class(options_limit), 12345),
            ]
        )
        try:
            assert calmer_later._options_running()
            look = ratelimit.take_background(ratelimit.CALMER_LATER_IN_FLIGHT, ratelimit.SITE_WIDE)
            if look is not None:
                ratelimit.release(look)
            assert look is None
        finally:
            options.close()

    @override_settings(ROUTING_CONCURRENCY=6)
    def test_a_look_gives_way_to_any_one_plan_on_a_pool_of_six(self) -> None:
        limit = ratelimit.CALMER_LATER_IN_FLIGHT
        held = ratelimit.take_background(limit, ratelimit.SITE_WIDE)
        assert held
        try:
            assert not calmer_later._others_routing()
            other = hold_slots([(ratelimit.ROUTING_IN_FLIGHT.total_class, 5)])
            try:
                assert calmer_later._others_routing()
            finally:
                other.close()
        finally:
            ratelimit.release(held)

    @override_settings(ROUTING_CONCURRENCY=2)
    def test_no_slot_while_a_plan_runs_on_betas_pool_of_two(self) -> None:
        other = hold_slots([(ratelimit.ROUTING_IN_FLIGHT.total_class, 0)])
        try:
            limit = ratelimit.CALMER_LATER_IN_FLIGHT
            assert ratelimit.take_background(limit, ratelimit.SITE_WIDE) is None
        finally:
            other.close()

    @override_settings(ROUTING_CONCURRENCY=2)
    def test_a_slot_while_idle_and_any_other_plan_beside_it_is_seen(self) -> None:
        limit = ratelimit.CALMER_LATER_IN_FLIGHT
        held = ratelimit.take_background(limit, ratelimit.SITE_WIDE)
        assert held
        try:
            assert ratelimit.deployment_free(limit) == 1
            assert not calmer_later._others_routing()
            other = hold_slots([(ratelimit.ROUTING_IN_FLIGHT.total_class, 1)])
            try:
                assert calmer_later._others_routing()
            finally:
                other.close()
        finally:
            ratelimit.release(held)

    @override_settings(ROUTING_CONCURRENCY=6)
    def test_one_look_at_a_time_in_the_deployment(self) -> None:
        limit = ratelimit.CALMER_LATER_IN_FLIGHT
        site = (ratelimit._LOCK_CLASS_CLIENT + limit.scope_id * 64, ratelimit.SITE_WIDE)
        other = hold_slots([site])
        try:
            assert ratelimit.take_background(limit, ratelimit.SITE_WIDE) is None
        finally:
            other.close()


# --- Long rides (the owner, 2026-12-19: "But longer rides are where people want a calmer search")


def answered_as(limited: str) -> tuple[dict, calmer_later.FollowUp]:
    original = calmer_later.FollowUp()
    original.final("standard", {"legs": []}, None, None)
    return {"variant": "standard", "calm_search": {**TIMED_OUT, "limited": limited}}, original


@pytest.mark.parametrize("limited", ["span", "long_ride"])
def test_a_look_where_the_search_did_not_run_on_a_trip_this_long(limited, held_threads) -> None:
    answered, original = answered_as(limited)
    assert calmer_later.offer(answered, original, None, routing.clock())["calm_search"]["later"]
    look = held_threads[0].args
    assert look[-2] is True, "searched leg by leg"
    # Not a loop, whose search runs in one piece or not at all.
    assert calmer_later.offer(answered, original, None, routing.clock(), loop=True) is answered
    assert len(held_threads) == 1


@pytest.mark.parametrize(
    ("limited", "own_s", "ago", "looks"),
    [
        # No search ran: a look as long as an ordinary plan's look fits (120 - 10 - 60 = 50).
        ("span", routing.PLAN_BUDGET_S, 60.0, True),
        ("long_ride", routing.LONG_PLAN_BUDGET_S, 61.0, False),
        # A long calm plan out of time: only a look longer than its own 50 s.
        ("time", routing.LONG_PLAN_BUDGET_S, 50.0, True),
        ("time", routing.LONG_PLAN_BUDGET_S, 51.0, False),
        # A long calm ride out of time after its 90 s: never inside the two minutes.
        ("time", routing.LONG_CALM_RIDE_BUDGET_S, 87.0, False),
    ],
)
def test_a_long_look_starts_only_with_time_for_it_inside_the_two_minutes(
    monkeypatch, held_threads, limited, own_s, ago, looks
) -> None:
    clock = Clock()
    monkeypatch.setattr(routing, "clock", clock)
    answered, original = answered_as(limited)
    offered = calmer_later.offer(answered, original, None, clock.now - ago, own_s)
    assert (offered is not answered) == looks
    if looks:
        until, min_s = held_threads[0].args[-4:-2]
        assert until == clock.now - ago + calmer_later.KEEP_S
        assert until - calmer_later.FINISH_S - clock.now >= min_s


def test_a_long_look_plans_leg_by_leg_in_what_the_two_minutes_leave(
    monkeypatch, held_threads
) -> None:
    clock = Clock()
    monkeypatch.setattr(routing, "clock", clock)
    monkeypatch.setattr(calmer_later, "_slot", lambda until, min_s: [])
    monkeypatch.setattr(calmer_later, "_others_routing", lambda: False)
    seen: list = []

    def plan(started):
        look = routing._follow_up.get()
        seen.append((look.long, routing.plan_budget_s(True, False)))
        return {"variant": "standard"}

    # The first plan took 45 s: the look has 120 - 45 - 10 = 65 s, not its whole 90.
    until = clock.now - 45 + calmer_later.KEEP_S
    contextvars.copy_context().run(
        calmer_later._run, "long-token-000001", {"standard": {}}, (0.0, 0, 0), plan, until,
        calmer_later.MIN_BUDGET_S, True,
    )  # fmt: skip
    assert seen == [(True, 65.0)]


def test_a_long_looks_route_busier_than_the_one_shown_is_never_offered(free_slot) -> None:
    def go(busy):
        def look():
            calmer_later._run(
                f"long-busier-{int(busy):05d}", {"standard": {}}, (500.0, 0, 0),
                found_plan(busy), routing.clock() + 110, calmer_later.MIN_BUDGET_S, True,
            )  # fmt: skip

        contextvars.copy_context().run(look)
        return calmer_later.read(f"long-busier-{int(busy):05d}")["state"]

    assert go(501.0) == "none"
    assert go(400.0) == "found"


@db
@pytest.mark.usefixtures("weekday_clock")
def test_a_long_rides_look_has_its_budget_and_the_long_router_timeout(monkeypatch) -> None:
    seen = []

    def first(variant, request, deadline):
        seen.append(deadline)
        raise routing.RouterUnavailable("stop")

    monkeypatch.setattr(routing, "_route", first)
    started = routing.clock()
    us, richmond = [-77.0063, 38.8973], [-77.4360, 37.5407]
    with routing.following_up(calmer_later.FollowUp(70.0, {}, long=True)):
        with pytest.raises(routing.RouterUnavailable):
            routing.plan(
                [us, richmond],
                "default",
                long_ride=True,
                started=started,
                dials=routing.Dials(stress=40, when="weekday_offpeak"),
            )
    assert seen[0].at == pytest.approx(started + 70.0 - routing.ANSWER_RESERVE_S, abs=0.5)
    assert seen[0].per_call_s == routing.LONG_ROUTER_TIMEOUT_S


@db
def test_a_span_looks_plan_searches_leg_by_leg(
    client,
    segments,  # noqa: F811
    router,  # noqa: F811
    held_threads,
    monkeypatch,
) -> None:
    router(standard_router())
    real = routing.plan_onward
    searched: list = []

    def plan(*args, **kwargs):
        answered = real(*args, **kwargs)
        if routing._follow_up.get().budget_s is None:
            answered["calm_search"] = {**TIMED_OUT, "limited": "span"}
        return answered

    real_long = refine.refine_long
    monkeypatch.setattr(routing, "plan_onward", plan)
    monkeypatch.setattr(
        refine, "refine_long", lambda trip, ctx: searched.append(1) or real_long(trip, ctx)
    )
    body = {**good_body("trailmaxxing"), "stress": 100}
    assert plan_asking(client, body, HTTP_X_CALMER_LATER="1").json()["calm_search"]["later"]
    assert searched == []
    look = next(t for t in held_threads if t.name == "calmer-later")
    monkeypatch.setattr(calmer_later, "_slot", lambda until, min_s: [])
    monkeypatch.setattr(calmer_later, "_others_routing", lambda: False)
    look.target(*look.args)
    assert searched, "the look searched the trip leg by leg"


@db
@pytest.mark.parametrize("tight", [False, True])
def test_an_everyday_trip_past_the_span_gets_a_look_that_searches(
    client,
    segments,  # noqa: F811
    router,  # noqa: F811
    held_threads,
    monkeypatch,
    tight,
) -> None:
    """At stress 80 or below the answer's `calm_search` is null past 60 km: its look ran
    the same plan and skipped the search again (found in the review of #2076)."""
    router(standard_router())
    monkeypatch.setattr(ratelimit, "memory_tight", lambda: tight)
    searched: list = []
    real_long = refine.refine_long
    monkeypatch.setattr(
        refine, "refine_long", lambda trip, ctx: searched.append(1) or real_long(trip, ctx)
    )
    body = {**good_body(), "points": spanning(70)}
    answered = plan_asking(client, body, HTTP_X_CALMER_LATER="1")
    assert answered.status_code == 200
    if tight:
        assert answered.json()["calm_search"] is None and held_threads == []
        return
    assert answered.json()["calm_search"]["later"]
    assert answered.json()["calm_search"]["limited"] is None, "the app says nothing new"
    assert searched == []
    monkeypatch.setattr(calmer_later, "_slot", lambda until, min_s: [])
    monkeypatch.setattr(calmer_later, "_others_routing", lambda: False)
    run_look(held_threads)
    assert searched, "the look searched the trip leg by leg"


@pytest.mark.parametrize(
    "why, long", [(None, False), ("span", True), ("long_ride", True), ("mass_ride", False)]
)
def test_a_far_look_is_long_only_where_the_search_was_skipped_for_length(
    why, long, held_threads, monkeypatch
) -> None:
    monkeypatch.setattr(ratelimit, "memory_tight", lambda: False)
    original = calmer_later.FollowUp()
    original.final("standard", {"legs": []}, None, None)
    original.unsearched["standard"] = why
    answered = {"variant": "standard", "calm_search": None}
    calmer_later.offer(answered, original, None, routing.clock(), far=True)
    assert held_threads[0].args[7] is long


@db
@pytest.mark.parametrize("km, why", [(40, None), (70, "span"), (160, "long_ride")])
def test_a_plan_keeps_why_its_search_did_not_run(
    segments,  # noqa: F811
    router,  # noqa: F811
    km,
    why,
) -> None:
    router(standard_router())
    kept = calmer_later.FollowUp()
    with routing.following_up(kept):
        routing.plan(spanning(km), "default", long_ride=km > 150, dials=routing.Dials(stress=70))
    assert set(kept.unsearched.values()) == {why}


def test_a_look_never_offers_a_route_too_long_for_its_guard(monkeypatch) -> None:
    # The look's route is weighed against the plan's ceiling and direct guard
    # (`refine.too_long`): one past them is never calmer, whatever its stress.
    look = calmer_later.FollowUp(60.0, {"standard": {"legs": []}}, long=True)
    ctx = SimpleNamespace(over_direct=lambda length_m, read=None: length_m > 20_000, ceiling_m=None)
    monkeypatch.setattr(refine, "analyse", lambda trip, ctx, deadline: SimpleNamespace())
    monkeypatch.setattr(calmer_later, "calmer", lambda new, old, ctx: True)
    look.final("standard", {"summary": {"length": 30.0}}, ctx, None)
    assert look.calmer["standard"] is False
    look.final("standard", {"summary": {"length": 15.0}}, ctx, None)
    assert look.calmer["standard"] is True


@db
def test_a_default_span_look_keeps_the_direct_guard_and_offers_no_over_long_route(
    client,
    segments,  # noqa: F811
    router,  # noqa: F811
    held_threads,
    monkeypatch,
) -> None:
    # The re-review of 2026-12-19 (blocking): a look long only because the first plan's search
    # did not run on a trip this long still has the direct guard below the top of the slider.
    router(standard_router())
    real = routing.plan_onward
    guards: list = []

    def plan(*args, **kwargs):
        answered = real(*args, **kwargs)
        if routing._follow_up.get().budget_s is None:
            answered["calm_search"] = {**TIMED_OUT, "limited": "span"}
        return answered

    def over_long(trip, ctx):
        # The leg-by-leg search answers a route ten times the router's own.
        guards.append(ctx.over_direct)
        summary = {**trip["summary"], "length": trip["summary"]["length"] * 10}
        return {**trip, "summary": summary}, {"rate": ctx.rate, "rounds": 1, "limited": None}

    monkeypatch.setattr(routing, "plan_onward", plan)
    monkeypatch.setattr(refine, "refine_long", over_long)
    # Ranked calmer on its graph, whatever its length.
    monkeypatch.setattr(calmer_later, "calmer", lambda new, old, ctx: True)
    monkeypatch.setattr(calmer_later, "answered_busier", lambda new, before: False)
    answered = plan_asking(client, good_body("default"), HTTP_X_CALMER_LATER="1").json()
    token = answered["calm_search"]["later"]
    assert token
    monkeypatch.setattr(calmer_later, "_slot", lambda until, min_s: [])
    monkeypatch.setattr(calmer_later, "_others_routing", lambda: False)
    run_look(held_threads)
    assert guards and guards[0] is not None, "the look's leg-by-leg search has the guard"
    assert calmer_later.read(token)["state"] == "none"


def test_no_look_for_a_plan_seeking_climbs_or_dirt(held_threads) -> None:
    answered, original = answered_as("long_ride")
    original.seeking.add("standard")
    assert calmer_later.offer(answered, original, None, routing.clock()) is answered
    assert held_threads == []


# --- Typed places (the owner, 2026-12-19: "Longer for typed places") -----------------------


@db
class TestTypedOrLocation:
    @pytest.mark.parametrize(
        ("headers", "keep_s", "most_s"),
        [
            # Go's full plan from picked places only: kept five minutes, but an ordinary trip's
            # look searches no longer than a location's, so it does not hold the one look.
            ({"HTTP_X_CALMER_LATER": "typed"}, 300.0, 90.0),
            # The connector's `think` from place names: a trip that can wait, 240 s.
            ({"HTTP_X_CALMER_LATER": "typed", "HTTP_X_CALMER_THINK": "1"}, 300.0, 240.0),
            # `think` from coordinates: the location's two minutes.
            ({"HTTP_X_CALMER_LATER": "1", "HTTP_X_CALMER_THINK": "1"}, 120.0, 90.0),
            # Any point from the rider's location, or an ask that does not say: two minutes.
            ({"HTTP_X_CALMER_LATER": "1"}, 120.0, 90.0),
        ],
    )
    def test_the_look_keeps_five_minutes_for_typed_places_and_two_otherwise(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        timed_out,
        held_threads,
        monkeypatch,
        headers,
        keep_s,
        most_s,
    ) -> None:
        clock = Clock()
        monkeypatch.setattr(routing, "clock", clock)
        router(standard_router())
        assert plan_asking(client, **headers).json()["calm_search"]["later"]
        until, _min_s, _long, most = held_threads[0].args[-4:]
        assert until == pytest.approx(clock.now + keep_s)
        assert most == most_s

    def test_an_ask_it_does_not_know_starts_no_look(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        timed_out,
        held_threads,
    ) -> None:
        router(standard_router())
        answered = plan_asking(client, HTTP_X_CALMER_LATER="yes").json()
        assert answered["calm_search"]["later"] is None
        assert held_threads == []


@db
@pytest.mark.parametrize(
    ("headers", "extra", "longer"),
    [
        ({"HTTP_X_CALMER_LATER": "typed"}, {}, True),
        ({"HTTP_X_CALMER_LATER": "1"}, {}, False),
        ({}, {}, False),
        ({"HTTP_X_CALMER_LATER": "typed"}, {"ride_replan": True}, False),
        ({"HTTP_X_CALMER_LATER": "typed", "HTTP_X_CALMER_THINK": "1"}, {}, False),
    ],
)
def test_the_router_s_answers_are_kept_longer_for_picked_places_alone(
    client,
    segments,  # noqa: F811
    router,  # noqa: F811
    monkeypatch,
    headers,
    extra,
    longer,
) -> None:
    """`core.router_memo.keeping`, as the plan itself runs: no location's answers among them."""
    router(standard_router())
    seen = []
    real, here = routing.plan_onward, api._planned_here

    def plan(*args, **kwargs):
        seen.append(router_memo._typed.get())
        return real(*args, **kwargs)

    def planned(body, dials, started, *args, **kwargs):
        # Counted from when the request came, not from now.
        assert started is not None and router_memo._arrived.get() == started
        return here(body, dials, started, *args, **kwargs)

    monkeypatch.setattr(routing, "plan_onward", plan)
    monkeypatch.setattr(api, "_planned_here", planned)
    assert plan_asking(client, {**good_body(), **extra}, **headers).status_code == 200
    assert seen and set(seen) == {longer}
    assert not router_memo._typed.get() and router_memo._arrived.get() is None


@pytest.mark.django_db
@pytest.mark.parametrize(("said", "left"), [("1", 85), ("typed", 120)])
def test_a_live_plan_s_answer_goes_two_minutes_after_its_request(
    client,
    segments,  # noqa: F811
    router,  # noqa: F811
    monkeypatch,
    settings,
    said,
    left,
) -> None:
    """A plan that took 35 s is kept 85 s more; one of picked places, its whole two minutes."""
    settings.ROUTE_CACHE_TTL_S = 120
    router(standard_router())
    kept, late = [], [0.0]
    clock, real = routing.clock, routing.plan_onward

    def plan(*args, **kwargs):
        answer = real(*args, **kwargs)
        late[0] = 35.0
        return answer

    monkeypatch.setattr(routing, "clock", lambda: clock() + late[0])
    monkeypatch.setattr(routing, "plan_onward", plan)
    monkeypatch.setattr(routing, "plan_budget_s", lambda *args: 1000.0)
    monkeypatch.setattr(api.route_cache, "keepable", lambda *args: True)
    monkeypatch.setattr(api.route_cache, "put", lambda key, body, valid_s: kept.append(valid_s))
    assert plan_asking(client, good_body(), HTTP_X_CALMER_LATER=said).status_code == 200
    assert len(kept) == 1 and left - 5 < kept[0] <= left


def test_a_file_s_line_is_not_picked_places(monkeypatch) -> None:
    monkeypatch.setattr(api, "_follow_line", lambda body: body.line)
    asks = [SimpleNamespace(ride_replan=False, line=line) for line in (None, ((-77.0, 38.9),))]
    assert [api._places_typed(ask, True) for ask in asks] == [True, False]


def test_an_ask_that_does_not_say_typed_is_the_rider_s_location() -> None:
    def ask(**meta):
        return SimpleNamespace(META=meta)

    assert calmer_later.typed(ask(HTTP_X_CALMER_LATER="typed"))
    for meta in ({}, {"HTTP_X_CALMER_LATER": "1"}, {"HTTP_X_CALMER_LATER": "Typed"}):
        assert not calmer_later.typed(ask(**meta))
    assert calmer_later.keep_s(False) == calmer_later.KEEP_S == 120.0
    assert calmer_later.keep_s(True) == calmer_later.KEEP_TYPED_S == 300.0
    assert calmer_later.think(ask(HTTP_X_CALMER_THINK="1"))
    assert not calmer_later.think(ask())


@pytest.mark.parametrize(
    ("limited", "typed", "looks"),
    [
        # A 150 km+ Trailmaxxing plan that used its whole 90 s: a look from typed places only.
        ("time", True, True),
        ("time", False, False),
        ("span", True, True),
        ("long_ride", True, True),
    ],
)
def test_a_long_calm_ride_that_used_its_90_s_gets_a_look_from_typed_places(
    monkeypatch, held_threads, limited, typed, looks
) -> None:
    clock = Clock()
    monkeypatch.setattr(routing, "clock", clock)
    answered, original = answered_as(limited)
    own_s = routing.LONG_CALM_RIDE_BUDGET_S
    arrived = clock.now - own_s - 2
    offered = calmer_later.offer(
        answered, original, None, arrived, own_s, typed=typed, long_trip=True
    )
    assert (offered is not answered) == looks
    if looks:
        until, min_s, _long, most_s = held_threads[0].args[-4:]
        assert until == arrived + calmer_later.KEEP_TYPED_S
        assert most_s == calmer_later.TYPED_BUDGET_S
        assert until - calmer_later.FINISH_S - clock.now >= min_s


@pytest.mark.parametrize(
    ("limited", "long_trip", "think", "most_s"),
    [
        ("time", False, False, calmer_later.BUDGET_S),
        ("time", True, False, calmer_later.TYPED_BUDGET_S),
        ("time", False, True, calmer_later.TYPED_BUDGET_S),
        ("span", False, False, calmer_later.TYPED_BUDGET_S),
    ],
)
def test_a_typed_look_searches_240_s_only_on_a_long_trip_or_for_think(
    held_threads, limited, long_trip, think, most_s
) -> None:
    answered, original = answered_as(limited)
    calmer_later.offer(
        answered, original, None, routing.clock(), typed=True, long_trip=long_trip, think=think
    )
    assert held_threads[0].args[-1] == most_s


def test_a_typed_look_has_up_to_240_s_and_stops_before_the_five_minutes(
    monkeypatch, held_threads
) -> None:
    clock = Clock()
    monkeypatch.setattr(routing, "clock", clock)
    monkeypatch.setattr(calmer_later, "_slot", lambda until, min_s: [])
    monkeypatch.setattr(calmer_later, "_others_routing", lambda: False)
    budgets: list = []

    def plan(started):
        budgets.append(routing._follow_up.get().budget_s)
        return {"variant": "standard"}

    def look(token, ago):
        until = clock.now - ago + calmer_later.KEEP_TYPED_S
        contextvars.copy_context().run(
            calmer_later._run, token, {"standard": {}}, (0.0, 0, 0), plan, until,
            calmer_later.MIN_BUDGET_S, False, calmer_later.TYPED_BUDGET_S,
        )  # fmt: skip

    # Soon after the plan: its whole 240 s. A 150 km+ ride's 92 s plan: 300 - 10 - 92 = 198 s.
    look("typed-token-00001", 5.0)
    look("typed-token-00002", 92.0)
    assert budgets == [240.0, 198.0]


def test_what_a_typed_look_found_is_gone_five_minutes_after_the_plan_arrived(
    monkeypatch,
) -> None:
    clock = Clock()
    monkeypatch.setattr(routing, "clock", clock)
    arrived = clock.now
    until = arrived + calmer_later.keep_s(True)
    calmer_later.keep("token-for-test-03", {"state": "found", "route": {"points": "x"}}, until)
    clock.now = arrived + 299
    assert calmer_later.read("token-for-test-03")["state"] == "found"
    clock.now = arrived + 300
    assert calmer_later.read("token-for-test-03") == {"state": "none"}


# --- Corridor first on a long trip (Stephen, 2026-12-22) -----------------------------------

US, FREDERICK = [-77.0063, 38.8973], [-77.4105, 39.4143]  # about 67 km


def test_corridors_are_asked_for_only_in_a_look_at_a_long_trip() -> None:
    near = [US, [-77.05, 38.92]]
    assert not routing.corridor_first_wanted([US, FREDERICK], loop=False, fixed=False)
    with routing.following_up(calmer_later.FollowUp()):
        # The plan answered at once (the one followed up) asks for none.
        assert not routing.corridor_first_wanted([US, FREDERICK], loop=False, fixed=False)
    with routing.following_up(calmer_later.FollowUp(90.0, {}, long=True)):
        assert routing.corridor_first_wanted([US, FREDERICK], loop=False, fixed=False)
        assert not routing.corridor_first_wanted(near, loop=False, fixed=False)
        assert not routing.corridor_first_wanted([US, FREDERICK, US], loop=True, fixed=False)
        assert not routing.corridor_first_wanted([US, FREDERICK], loop=False, fixed=True)


def test_a_trip_just_at_the_long_span_is_not_asked_through_corridors(monkeypatch) -> None:
    span = routing.straight_span_m([US, FREDERICK])
    with routing.following_up(calmer_later.FollowUp(90.0, {}, long=True)):
        monkeypatch.setattr(refine, "LONG_CALM_SPAN_M", span)
        assert not routing.corridor_first_wanted([US, FREDERICK], loop=False, fixed=False)
        monkeypatch.setattr(refine, "LONG_CALM_SPAN_M", span - 1)
        assert routing.corridor_first_wanted([US, FREDERICK], loop=False, fixed=False)


def test_a_look_says_busy_once_another_plan_wants_the_router(monkeypatch) -> None:
    look = calmer_later.FollowUp(90.0, {}, long=True)
    # The look's own slot alone, or with route options beside it: not busy.
    _pool(monkeypatch, total=4, free=3, options=0)
    assert not look.busy()
    _pool(monkeypatch, total=4, free=2, options=1)
    assert not look.busy()
    _pool(monkeypatch, total=4, free=2, options=0)
    assert look.busy()
    # The plan answered at once is never held back by it.
    assert not calmer_later.FollowUp().busy()


def _corridor(name: str, busy: float) -> dict:
    return {"stress_m": {"1": 60_000.0, "3": busy}, "rank": 2, "corridor": {"name": name}}


def test_the_route_found_keeps_only_corridors_no_busier_than_the_route_answered() -> None:
    # Stephen, 2026-12-22: "Possibly show the different corridors if they exist".
    route = {
        "stress_m": {"1": 60_000.0, "3": 500.0},
        "candidates": [_corridor("W&OD Trail", 800.0), _corridor("US 50", 3_000.0)],
        "rank": 1,
    }
    before = (1_000.0, 0, 0)
    kept = calmer_later.with_corridors(route, before)
    assert [c["corridor"]["name"] for c in kept["candidates"]] == ["W&OD Trail"]
    # None no busier: the route found alone, as before.
    alone = calmer_later.with_corridors(route, (700.0, 0, 0))
    assert alone["candidates"] is None and alone["rank"] is None
    # A corridor's red junctions are its own `intersections` (it has no red-crossing pass), and
    # the routes kept are ranked again in order.
    red = {**_corridor("MacArthur Blvd", 0.0), "intersections": [{"severity": "red"}]}
    other = {"stress_m": {"1": 60_000.0}, "rank": 2}
    route = {**route, "candidates": [other, red, _corridor("C&O Canal", 0.0)]}
    kept = calmer_later.with_corridors(route, (1_000.0, 0, 0))
    assert [(c.get("corridor") or {}).get("name") for c in kept["candidates"]] == [
        None,
        "C&O Canal",
    ]
    assert [c["rank"] for c in kept["candidates"]] == [2, 3]
    assert calmer_later.with_corridors(route, (1_000.0, 0, 1))["candidates"][1]["corridor"] == {
        "name": "MacArthur Blvd"
    }


def test_corridors_are_kept_as_long_as_the_route_found_and_dropped_where_too_large(
    monkeypatch,
) -> None:
    clock = Clock()
    monkeypatch.setattr(routing, "clock", clock)
    until = clock.now + calmer_later.keep_s(False)
    route = {"points": "x", "candidates": [_corridor("W&OD Trail", 0.0)], "rank": 1}
    calmer_later.keep("token-for-test-04", {"state": "found", "route": route}, until)
    assert calmer_later.read("token-for-test-04")["route"]["candidates"][0]["corridor"] == {
        "name": "W&OD Trail"
    }
    clock.now = until
    assert calmer_later.read("token-for-test-04") == {"state": "none"}
    # Too large with them: the route found is kept without them, never lost for them.
    clock.now = until - calmer_later.keep_s(False)
    big = {**route, "candidates": [{**_corridor("Big", 0.0), "pad": os.urandom(1_200_000).hex()}]}
    calmer_later.keep("token-for-test-05", {"state": "found", "route": big}, until)
    said = calmer_later.read("token-for-test-05")
    assert said["state"] == "found" and said["route"]["candidates"] is None


@db
def test_a_looks_other_corridors_are_kept_with_the_route_found(
    client,
    segments,  # noqa: F811
    router,  # noqa: F811
    held_threads,
    monkeypatch,
) -> None:
    # Look -> its other corridors as routes to choose from -> kept with the route found, each
    # named for its way through the middle (Stephen, 2026-12-22).
    import copy

    from core import trailseek

    router(standard_router())
    real = routing.plan_onward

    def plan(*args, **kwargs):
        answered = real(*args, **kwargs)
        if routing._follow_up.get().budget_s is None:
            answered["calm_search"] = {**TIMED_OUT, "limited": "time"}
        return answered

    def corridor_first(trip, ctx, busy=None):
        # One other corridor that worked, far across the middle from the route kept.
        shape = routing.decode_polyline6(trip["legs"][0]["shape"])
        via = shape[len(shape) // 2][:2]
        ctx.corridors.append((copy.deepcopy(trip), trailseek.MidCorridor(via, 5_000.0, 20_000.0)))
        return trip, {"corridors": 1, "asked": 1, "chosen": None, "limited": None}

    monkeypatch.setattr(routing, "plan_onward", plan)
    monkeypatch.setattr(routing, "corridor_first_wanted", lambda points, loop, fixed: True)
    monkeypatch.setattr(refine, "corridor_first", corridor_first)
    monkeypatch.setattr(calmer_later, "calmer", lambda new, old, ctx: True)
    answered = plan_asking(
        client, {**good_body("trailmaxxing"), "stress": 100}, HTTP_X_CALMER_LATER="1"
    )
    token = answered.json()["calm_search"]["later"]
    assert token
    monkeypatch.setattr(calmer_later, "_slot", lambda until, min_s: [])
    monkeypatch.setattr(calmer_later, "_others_routing", lambda: False)
    run_look(held_threads)
    said = calmer_later.read(token)
    assert said["state"] == "found"
    corridors = [c for c in said["route"]["candidates"] if c.get("corridor")]
    assert len(corridors) == 1
    assert set(corridors[0]["corridor"]) == {"name"}
    assert said["route"]["rank"] == 1 and corridors[0]["rank"] >= 2


# --- The connector's corridor options on a long trip (Stephen, 2026-12-22) ------------------


def test_corridor_options_are_asked_once_on_a_long_trip_and_never_in_a_look() -> None:
    # "Have the MCP server present options too": past the router's alternatives only.
    long, near = [US, FREDERICK], [US, [-77.05, 38.92]]

    def wanted(points=long, loop=False, fixed=False, more_after=False) -> bool:
        return routing.corridor_options_wanted(points, loop, fixed, more_after)

    assert not wanted()
    with routing.corridor_options(True):
        assert wanted()
        assert not wanted(near)
        assert not wanted([US, FREDERICK, US], loop=True)
        assert not wanted(fixed=True)
        # A long-slot plan too, where it can give the slot back first (its own thread) and
        # nothing is planned after it (a weekend plan, Fast's candidates).
        with routing.long_slot_held(lambda: None):
            assert wanted() and not wanted(more_after=True)
            elsewhere: list = []
            thread = threading.Thread(
                target=contextvars.copy_context().run, args=(lambda: elsewhere.append(wanted()),)
            )
            thread.start()
            thread.join()
            assert elsewhere == [False]
        with routing.following_up(calmer_later.FollowUp()):
            # The plan answered at once, followed up: asked as any.
            assert wanted()
        with routing.following_up(calmer_later.FollowUp(90.0, {}, long=True)):
            # The look finds its own.
            assert not wanted()
        routing._corridor_options.get()["done"] = True
        assert not wanted()
    with routing.corridor_options(False):
        assert not wanted()


def _stage(
    monkeypatch, started: float, plan_ends: float, cap_s=None, info=None, raises=None, log=None
):
    """`_corridor_stage` at clock 1000 for a request that arrived at `started`, its plan's
    deadline at `plan_ends`, under the connector's cap `cap_s`: the deadline it reads by, what
    it found, the router calls it counted failed, and the asks' call. `log`: under a long slot,
    its release and the asks, in order."""
    from core import timing

    monkeypatch.setattr(routing, "clock", Clock(1000.0))
    asked: list = []

    def corridor_first(trip, ctx, busy=None, stop_at=None):
        asked.append({"busy": busy, "stop_at": stop_at})
        if log is not None:
            log.append("asked")
        if raises is not None:
            raise raises
        ctx.corridors.append(({"legs": []}, None))
        return trip, info or {"asked": 1, "limited": None}

    monkeypatch.setattr(refine, "corridor_first", corridor_first)
    monkeypatch.setattr(
        refine, "other_corridors", lambda trip, ctx: [(t, "BWI Trail") for t, _ in ctx.corridors]
    )

    def run():
        recorder = timing.Timings()
        token = timing.start(recorder)
        try:
            with routing.corridor_options(True):
                ctx = SimpleNamespace(corridors=[])
                deadline = routing.Deadline(plan_ends, 30.0)
                with contextlib.ExitStack() as stack:
                    if cap_s is not None:
                        stack.enter_context(routing.long_calm_capped(cap_s))
                    if log is not None:
                        stack.enter_context(routing.long_slot_held(lambda: log.append("released")))
                    stage, found = routing._corridor_stage({"legs": []}, ctx, started, deadline)
                return stage, found, recorder.failures
        finally:
            timing.stop(token)

    stage, found, failures = contextvars.copy_context().run(run)
    return stage, found, failures, asked


def test_corridor_options_have_a_budget_of_their_own_under_the_gateway(monkeypatch) -> None:
    # A plan that ended 30 s in: CORRIDOR_OPTIONS_S more, the asks in their share of it, each
    # giving way to other plans and Go's route options.
    stage, found, failures, asked = _stage(monkeypatch, started=970.0, plan_ends=1000.0)
    assert stage.at == 1000.0 + routing.CORRIDOR_OPTIONS_S
    (call,) = asked
    assert call["busy"] is routing._corridors_busy
    assert call["stop_at"] == 1000.0 + routing.CORRIDOR_OPTIONS_S * 0.6
    assert [name for _, name in found] == ["BWI Trail"] and failures == 0
    # A plan that ended late: never past CORRIDOR_OPTIONS_END_S from the request's arrival.
    stage, _found, _failures, asked = _stage(monkeypatch, started=930.0, plan_ends=990.0)
    assert stage.at == 930.0 + routing.CORRIDOR_OPTIONS_END_S
    assert asked[0]["stop_at"] < stage.at
    # A plan whose own deadline runs past that end: the stage still ends there.
    stage, _found, _failures, _asked = _stage(monkeypatch, started=930.0, plan_ends=1010.0)
    assert stage.at == 930.0 + routing.CORRIDOR_OPTIONS_END_S
    # Past it: nothing asked, and nothing cut short, so the answer may still be kept.
    stage, found, failures, asked = _stage(monkeypatch, started=920.0, plan_ends=990.0)
    assert found == [] and asked == [] and failures == 0 and stage.at == 990.0


def test_corridor_options_keep_the_connectors_call_budget(monkeypatch) -> None:
    # The connector caps a plan at its call's budget less what it does after the plan (spur
    # trimming, Metro fixes): the stage ends there too.
    from core import connector

    cap_s = connector.CALL_BUDGET_S - connector.AFTER_PLAN_S
    stage, found, _failures, asked = _stage(
        monkeypatch, started=970.0, plan_ends=1000.0, cap_s=cap_s
    )
    assert stage.at == 970.0 + cap_s and asked[0]["stop_at"] < stage.at and found
    stage, _found, _failures, _asked = _stage(
        monkeypatch, started=965.0, plan_ends=1010.0, cap_s=cap_s
    )
    assert stage.at == 965.0 + cap_s
    stage, found, _failures, asked = _stage(
        monkeypatch, started=955.0, plan_ends=990.0, cap_s=cap_s
    )
    assert found == [] and asked == []


def test_corridor_options_cut_short_are_not_kept(monkeypatch) -> None:
    # Each reason passes, so the next ask may find the corridors: not kept.
    for limited in ("busy", "time", "memory", "corridor_read"):
        info = {"asked": 0, "limited": limited}
        _, _found, failures, _asked = _stage(monkeypatch, 970.0, 1000.0, info=info)
        assert failures == 1, limited
    # One that would be the same next time is kept.
    info = {"asked": 0, "limited": "untraceable"}
    _, _found, failures, _asked = _stage(monkeypatch, 970.0, 1000.0, info=info)
    assert failures == 0
    _, found, failures, _asked = _stage(
        monkeypatch, 970.0, 1000.0, raises=routing.DeadlineExceeded("late")
    )
    assert found == [] and failures == 1


def test_a_long_slot_is_given_back_before_the_corridors_are_asked(monkeypatch) -> None:
    # "Why can't Trailmaxxing get them?": the main route done, the stage is ordinary low-priority
    # work, and another long plan may take the slot meanwhile.
    log: list = []
    _, found, _failures, _asked = _stage(monkeypatch, 970.0, 1000.0, log=log)
    assert log == ["released", "asked"] and found
    # Given back once on every path: no time left, cut short, or the plan cancelled.
    log = []
    _, found, _failures, asked = _stage(monkeypatch, 920.0, 990.0, log=log)
    assert log == ["released"] and found == [] and asked == []
    log = []
    _stage(monkeypatch, 970.0, 1000.0, raises=routing.DeadlineExceeded("late"), log=log)
    assert log == ["released", "asked"]
    log = []
    with pytest.raises(routing.PlanCancelled):
        _stage(monkeypatch, 970.0, 1000.0, raises=routing.PlanCancelled(), log=log)
    assert log == ["released", "asked"]


def test_the_long_slot_is_given_back_exactly_once() -> None:
    def run(body) -> list:
        released: list = []
        with contextlib.suppress(RuntimeError, routing.PlanCancelled):
            with routing.long_slot_held(lambda: released.append(1)):
                body()
        return released

    def give_back() -> None:
        routing._long_slot.get().give_back()

    def twice() -> None:
        give_back()
        give_back()

    def fails() -> None:
        give_back()
        raise RuntimeError("after")

    def cancelled() -> None:
        raise routing.PlanCancelled()

    for body in (lambda: None, twice, fails, cancelled):
        assert contextvars.copy_context().run(run, body) == [1]


def test_corridor_options_give_way_to_route_options(monkeypatch) -> None:
    monkeypatch.setattr(calmer_later, "_others_routing", lambda: False)
    monkeypatch.setattr(calmer_later, "_options_running", lambda: True)
    assert routing._corridors_busy()
    monkeypatch.setattr(calmer_later, "_options_running", lambda: False)
    assert not routing._corridors_busy()


def test_only_the_rides_own_plan_runs_the_corridor_stage(monkeypatch) -> None:
    # Its siblings on the pool share the request's context: they never claim it.
    seen: list = []

    def sibling(*args, **kwargs):
        seen.append(routing._corridor_options.get())
        return {"legs": []}

    monkeypatch.setattr(routing, "_plan_alone", sibling)
    monkeypatch.setattr(routing, "_plan_graphs", sibling)

    def run():
        with routing.corridor_options(True):
            routing._weekend_plan(None, "x", False, 0.0, routing.Dials(), False, False)
            routing._fast_candidate(1, None, "x", False, 0.0, routing.Dials(), False, False)
            return routing._corridor_options.get()

    asked = contextvars.copy_context().run(run)
    assert seen == [None, None] and asked == {"done": False}

    # Claimed once, however many plans of the request ask at once.
    claims: list = []

    def claim():
        claims.append(routing._claim_corridor_options())

    def race():
        with routing.corridor_options(True):
            threads = [
                threading.Thread(target=contextvars.copy_context().run, args=(claim,))
                for _ in range(8)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

    contextvars.copy_context().run(race)
    assert sorted(claims) == [False] * 7 + [True]


def test_corridor_options_stay_well_under_the_gateways_timeouts() -> None:
    from core import connector

    # gunicorn ends a request at 100 s (docker/api-entrypoint.sh), sized ten seconds past the
    # longest plan's budget; beta's nginx at 115 s.
    assert routing.CORRIDOR_OPTIONS_END_S <= routing.LONG_CALM_RIDE_BUDGET_S
    assert routing.CORRIDOR_OPTIONS_END_S <= routing.LONGEST_PLAN_BUDGET_S
    # Through the connector the stage ends inside its call's budget, with the time after the
    # plan left (`test_corridor_options_keep_the_connectors_call_budget`).
    assert connector.CALL_BUDGET_S - connector.AFTER_PLAN_S < routing.CORRIDOR_OPTIONS_END_S
    assert routing.CORRIDOR_OPTIONS_S < connector.CALL_BUDGET_S - connector.AFTER_PLAN_S


@db
def test_a_long_trips_corridor_options_come_as_named_candidates(
    client,
    segments,  # noqa: F811
    router,  # noqa: F811
    monkeypatch,
) -> None:
    import copy

    from core import trailseek

    router(standard_router())
    asked: list = []

    def corridor_first(trip, ctx, busy=None, stop_at=None):
        asked.append(stop_at)
        shape = routing.decode_polyline6(trip["legs"][0]["shape"])
        via = shape[len(shape) // 2][:2]
        ctx.corridors.append((copy.deepcopy(trip), trailseek.MidCorridor(via, 5_000.0, 20_000.0)))
        return trip, {"corridors": 1, "asked": 1, "chosen": None, "limited": None}

    # The test's trip stands for one past the router's alternatives.
    monkeypatch.setattr(routing, "alternates_span_ok", lambda points: False)
    monkeypatch.setattr(refine, "corridor_first", corridor_first)
    monkeypatch.setattr(calmer_later, "_others_routing", lambda: False)
    monkeypatch.setattr(calmer_later, "_options_running", lambda: False)
    plain = plan_asking(client, {**good_body(), "candidates": False})
    assert plain.status_code == 200 and not plain.json()["candidates"] and asked == []
    answered = plan_asking(client, {**good_body(), "candidates": False, "corridors": True})
    assert answered.status_code == 200
    (corridor,) = answered.json()["candidates"]
    assert set(corridor["corridor"]) == {"name"} and corridor["rank"] == 2
    assert len(asked) == 1 and asked[0] is not None


def _long_slot_free_elsewhere() -> bool:
    """Whether another worker's connection could take the long slot now (`hold_slots`'s)."""
    pair = [ratelimit.LONG_ROUTING_IN_FLIGHT.total_class, 0]
    other = other_connection()
    try:
        with other.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s, %s)", pair)
            taken = bool(cursor.fetchone()[0])
            if taken:
                cursor.execute("SELECT pg_advisory_unlock(%s, %s)", pair)
            return taken
    finally:
        other.close()


def _asking_corridors(monkeypatch) -> tuple[list, list]:
    """The stage's asks stubbed to find one corridor, each noting whether the long slot was
    free to another worker then; and the in-flight limits the request took."""
    import copy

    from core import trailseek

    free: list = []

    def corridor_first(trip, ctx, busy=None, stop_at=None):
        free.append(_long_slot_free_elsewhere())
        shape = routing.decode_polyline6(trip["legs"][0]["shape"])
        via = shape[len(shape) // 2][:2]
        ctx.corridors.append((copy.deepcopy(trip), trailseek.MidCorridor(via, 5_000.0, 20_000.0)))
        return trip, {"corridors": 1, "asked": 1, "chosen": None, "limited": None}

    monkeypatch.setattr(refine, "corridor_first", corridor_first)
    monkeypatch.setattr(calmer_later, "_others_routing", lambda: False)
    monkeypatch.setattr(calmer_later, "_options_running", lambda: False)
    taken: list = []
    real = ratelimit.acquire
    monkeypatch.setattr(
        ratelimit, "acquire", lambda r, limit, **k: (taken.append(limit), real(r, limit, **k))[1]
    )
    return free, taken


def _corridors_of(answered) -> list:
    return [c for c in answered.json()["candidates"] or [] if c.get("corridor")]


@db
def test_a_long_trailmaxxing_trip_gets_its_corridors_off_the_long_slot(
    client,
    segments,  # noqa: F811
    router,  # noqa: F811
    monkeypatch,
) -> None:
    # Stephen, 2026-12-22: "Why can't Trailmaxxing get them?"
    router(standard_router())
    free, taken = _asking_corridors(monkeypatch)
    body = {"points": spanning(60), "preset": "trailmaxxing", "stress": 100, "corridors": True}
    assert routing.long_calm_for(body["preset"], body["points"], 100, long_ride=False)
    answered = plan_asking(client, {**body, "candidates": False})
    assert answered.status_code == 200, answered.json()
    assert ratelimit.LONG_ROUTING_IN_FLIGHT in taken
    # The slot was given back as the stage began: another long plan could have taken it.
    assert free == [True]
    assert len(_corridors_of(answered)) == 1


@db
def test_a_long_rides_corridors_come_off_the_long_slot_too(
    client,
    segments,  # noqa: F811
    router,  # noqa: F811
    monkeypatch,
) -> None:
    # A long ride in straight lines (`api._route_answered` past CONFIRM_SPAN_M).
    router(standard_router())
    monkeypatch.setattr(api, "CONFIRM_SPAN_M", 50_000)
    free, taken = _asking_corridors(monkeypatch)
    body = {"points": spanning(60), "preset": "default", "corridors": True, "confirm_long": True}
    answered = plan_asking(client, {**body, "candidates": False})
    assert answered.status_code == 200, answered.json()
    assert ratelimit.LONG_ROUTING_IN_FLIGHT in taken
    assert free == [True]
    assert len(_corridors_of(answered)) == 1


@db
@pytest.mark.parametrize("sibling", ["weekend", "fast"])
def test_a_long_plan_keeps_its_slot_while_a_sibling_plan_follows(
    client,
    segments,  # noqa: F811
    router,  # noqa: F811
    monkeypatch,
    sibling,
) -> None:
    # A weekend plan to weigh against the ride's own (`_plan_twice`) or Fast's candidates
    # (`_fast_direct`) come after the own plan: the stage is skipped, the slot kept for them.
    router(standard_router())
    monkeypatch.setattr(api, "CONFIRM_SPAN_M", 50_000)
    free, _taken = _asking_corridors(monkeypatch)
    during: list = []
    preset = "default"
    if sibling == "weekend":
        monkeypatch.setattr(routing, "_weekend_too", lambda *a: False)
        monkeypatch.setattr(routing, "_weekend_ride", lambda *a: True)
        monkeypatch.setattr(routing, "_weekend_is_promoted", lambda: True)
        monkeypatch.setattr(routing, "_weekend_down", lambda: False)
        monkeypatch.setattr(routing, "weekend_closure_near", lambda *a, **k: True)

        def weekend_plan(*args):
            during.append(_long_slot_free_elsewhere())
            return routing._WeekendPlan()

        monkeypatch.setattr(routing, "_weekend_plan", weekend_plan)
    else:
        preset = presets.FAST
        monkeypatch.setattr(routing, "_fast_ahead", lambda *a: None)

        def fast_direct(own, *args, **kwargs):
            during.append(_long_slot_free_elsewhere())
            return own

        monkeypatch.setattr(routing, "_fast_direct", fast_direct)
    body = {"points": spanning(60), "preset": preset, "corridors": True, "confirm_long": True}
    answered = plan_asking(client, {**body, "candidates": False})
    assert answered.status_code == 200, answered.json()
    assert during == [False] and free == [] and not _corridors_of(answered)
    assert _long_slot_free_elsewhere()


# --- A far trip thinks longer while the server is idle (Stephen, 2026-12-22) -------------------


def test_a_far_trip_gets_a_look_though_its_search_ran_whole(held_threads) -> None:
    answered, original = answered_as(None)
    offered = calmer_later.offer(answered, original, None, routing.clock(), far=True, typed=True)
    token = offered["calm_search"]["later"]
    assert token and calmer_later.read(token) == {"state": "looking"}
    until = held_threads[0].args[-4]
    assert until == pytest.approx(routing.clock() + calmer_later.KEEP_TYPED_S, abs=1)


def test_a_far_trip_from_the_location_keeps_two_minutes(held_threads) -> None:
    answered, original = answered_as(None)
    calmer_later.offer(answered, original, None, routing.clock(), far=True)
    until = held_threads[0].args[-4]
    assert until == pytest.approx(routing.clock() + calmer_later.KEEP_S, abs=1)


def test_no_far_look_while_memory_is_tight(held_threads, monkeypatch, tmp_path) -> None:
    # Beta, 2026-12-23: a worker OOM-killed about every two minutes once every far trip looked.
    limit, stat = tmp_path / "memory.max", tmp_path / "memory.stat"
    limit.write_text("2147483648\n")
    stat.write_text(f"anon {int(0.95 * 2147483648)}\nfile 100\n")
    monkeypatch.setattr(ratelimit, "MEMORY_FILES", ((str(limit), str(stat), "anon"),))
    answered, original = answered_as(None)
    offered = calmer_later.offer(answered, original, None, routing.clock(), far=True)
    assert offered is answered and held_threads == []
    # A search that ran out of time is still looked at again.
    answered, original = answered_as("time")
    offered = calmer_later.offer(answered, original, None, routing.clock(), far=True)
    assert offered["calm_search"]["later"]
    # Room again (beta's usual 76%): the far look runs.
    stat.write_text(f"anon {int(0.76 * 2147483648)}\n")
    answered, original = answered_as(None)
    offered = calmer_later.offer(answered, original, None, routing.clock(), far=True)
    assert offered["calm_search"]["later"]


@pytest.mark.parametrize(("limited", "loop"), [(None, True), ("seeking", False)])
def test_no_far_look_for_a_loop_or_a_search_that_could_not_run(limited, loop, held_threads) -> None:
    answered, original = answered_as(limited)
    offered = calmer_later.offer(answered, original, None, routing.clock(), loop=loop, far=True)
    assert offered is answered and held_threads == []


@pytest.mark.django_db
@pytest.mark.parametrize(("points", "far"), [([US, FREDERICK], True), (None, False)])
def test_the_plan_says_whether_its_trip_is_far(client, monkeypatch, points, far) -> None:
    from django.http import JsonResponse

    planned: list = []

    def plan(request, body, response, long_ride, long_calm=False, far=False):
        planned.append(far)
        return JsonResponse({"error": "stop"}, status=422)

    monkeypatch.setattr(ratelimit, "routing_crowded", lambda request=None: False)
    monkeypatch.setattr(api, "_plan", plan)
    asked = {**good_body(), **({"points": points} if points else {})}
    client.post("/api/route", data=json.dumps(asked), content_type="application/json")
    assert planned == [far]
    offered: list = []
    monkeypatch.setattr(
        calmer_later, "offer", lambda answered, *a, **k: (offered.append(k["far"]), answered)[1]
    )
    monkeypatch.setattr(routing, "plan_onward", lambda *a, **k: {"variant": "standard"})
    body = api.RouteIn(**asked)
    api._planned(body, routing.Dials(), None, False, False, later=True, far=far)
    assert offered == [far]
