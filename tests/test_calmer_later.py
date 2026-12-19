"""The calmer-route search's later look (core.calmer_later; the owner, 2026-12-19: "Keep
looking after showing route")."""

from __future__ import annotations

import contextvars
import json
from types import SimpleNamespace

import pytest
from django.test import override_settings
from test_route_api import (  # noqa: F401 - fixtures
    good_body,
    hold_slots,
    router,
    segments,
    standard_router,
)

from core import calmer_later, ratelimit, refine, routing

db = pytest.mark.django_db
TIMED_OUT = {"rate": 1.0, "rounds": 1, "excluded": 0, "limited": "time"}


class Clock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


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


@pytest.mark.parametrize("limited", [None, "ceiling", "untraceable", "span"])
def test_no_look_where_the_search_did_not_run_out_of_time(limited, held_threads) -> None:
    original = calmer_later.Original()
    original.final("standard", {"legs": []}, None, None)
    answered = {"variant": "standard", "calm_search": {**TIMED_OUT, "limited": limited}}
    assert calmer_later.offer(answered, original, None, routing.clock()) is answered
    assert held_threads == []


def test_a_look_where_the_search_ran_out_of_time(held_threads) -> None:
    original = calmer_later.Original()
    original.final("standard", {"legs": []}, None, None)
    answered = {"variant": "standard", "calm_search": dict(TIMED_OUT)}
    offered = calmer_later.offer(answered, original, None, routing.clock())
    token = offered["calm_search"]["later"]
    assert token and len(held_threads) == 1
    assert calmer_later.read(token) == {"state": "looking"}
    assert "later" not in answered["calm_search"], "the answer itself is not changed"


def test_the_switch_turns_it_off(monkeypatch, held_threads) -> None:
    monkeypatch.setattr(calmer_later, "ENABLED", False)
    original = calmer_later.Original()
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
    calmer_later.keep("t1", {"state": "found", "route": {"points": "x"}}, arrived + 120)
    clock.now = arrived + 119
    assert calmer_later.read("t1")["state"] == "found"
    clock.now = arrived + 120
    assert calmer_later.read("t1") == {"state": "none"}
    assert "t1" not in calmer_later._kept


def test_no_look_starts_without_time_for_it_inside_the_two_minutes(
    monkeypatch, held_threads
) -> None:
    clock = Clock()
    monkeypatch.setattr(routing, "clock", clock)
    original = calmer_later.Original()
    original.final("standard", {"legs": []}, None, None)
    answered = {"variant": "standard", "calm_search": dict(TIMED_OUT)}
    # The plan arrived 70 s ago: 120 - 10 - 70 - 10 leaves 30 s, less than the ordinary plan's.
    assert calmer_later.offer(answered, original, None, clock.now - 70) is answered
    assert held_threads == []


def test_a_look_stops_before_the_two_minutes_and_keeps_nothing_past_them(
    monkeypatch, held_threads
) -> None:
    clock = Clock()
    monkeypatch.setattr(routing, "clock", clock)
    monkeypatch.setattr(calmer_later, "_slot", lambda until: [])
    monkeypatch.setattr(calmer_later, "_pool_full", lambda: False)
    budgets: list = []
    against = {"standard": {"legs": []}}

    def plan(started):
        look = routing._follow_up.get()
        budgets.append((look.budget_s, routing.plan_budget_s(False, False), routing.search_scale()))
        return {"variant": "standard"}

    contextvars.copy_context().run(calmer_later._run, "t2", against, plan, clock.now + 100)
    # The look's whole budget ends FINISH_S before the two minutes are up.
    assert budgets == [(90.0, 90.0, 90.0 / routing.PLAN_BUDGET_S)]
    assert against == {}, "the original route is dropped"
    assert calmer_later.read("t2") == {"state": "none"}
    clock.now += 100
    assert calmer_later.read("t2") == {"state": "none"}

    # The watcher stops a look at FINISH_S before the end, whatever it is doing.
    stop = routing._StopWatch(None)
    done = SimpleNamespace(wait=lambda s: setattr(clock, "now", clock.now + s) or False)
    clock.now = 0.0
    calmer_later._watch(stop, done, 30.0)
    assert stop.cancelled and clock.now == pytest.approx(30.0 - calmer_later.FINISH_S)


def test_the_budget_is_the_ordinary_one_outside_a_look() -> None:
    assert routing.plan_budget_s(False, False) == routing.PLAN_BUDGET_S
    assert routing.search_scale() == 1.0
    with routing.following_up(calmer_later.Original()):
        assert routing.plan_budget_s(False, False) == routing.PLAN_BUDGET_S
        assert routing.search_scale() == 1.0
    with routing.following_up(calmer_later.Look(80.0, {})):
        # Never a long ride's: a look follows ordinary plans only.
        assert routing.plan_budget_s(True, False) == routing.LONG_PLAN_BUDGET_S


# --- Gives way to plans --------------------------------------------------------------------


def test_a_look_that_gets_no_slot_plans_nothing(monkeypatch) -> None:
    monkeypatch.setattr(calmer_later, "_slot", lambda until: None)
    monkeypatch.setattr(calmer_later.connections, "close_all", lambda: None)
    planned: list = []
    contextvars.copy_context().run(
        calmer_later._run, "t3", {}, lambda started: planned.append(1), routing.clock() + 110
    )
    assert planned == [] and calmer_later.read("t3") == {"state": "none"}


def test_a_look_gives_way_once_the_pool_is_full(monkeypatch) -> None:
    monkeypatch.setattr(calmer_later, "_pool_full", lambda: True)
    monkeypatch.setattr(calmer_later.connections, "close_all", lambda: None)
    stop = routing._StopWatch(None)
    done = SimpleNamespace(wait=lambda s: False)
    calmer_later._watch(stop, done, routing.clock() + 110)
    assert stop.cancelled
    with pytest.raises(routing.PlanCancelled):
        stop.check()


@db
class TestSlots:
    @override_settings(ROUTING_CONCURRENCY=2)
    def test_no_slot_while_a_plan_runs_on_betas_pool_of_two(self) -> None:
        other = hold_slots([(ratelimit.ROUTING_IN_FLIGHT.total_class, 0)])
        try:
            limit = ratelimit.CALMER_LATER_IN_FLIGHT
            assert ratelimit.take_background(limit, ratelimit.SITE_WIDE) is None
        finally:
            other.close()

    @override_settings(ROUTING_CONCURRENCY=2)
    def test_a_slot_while_idle_and_the_pool_full_beside_it(self) -> None:
        limit = ratelimit.CALMER_LATER_IN_FLIGHT
        held = ratelimit.take_background(limit, ratelimit.SITE_WIDE)
        assert held
        try:
            assert ratelimit.deployment_free(limit) == 1
            other = hold_slots([(ratelimit.ROUTING_IN_FLIGHT.total_class, 1)])
            try:
                assert calmer_later._pool_full()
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
