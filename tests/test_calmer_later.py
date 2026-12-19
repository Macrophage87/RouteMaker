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

from core import api, calmer_later, parallel, ratelimit, refine, routing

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


@pytest.mark.parametrize("limited", [None, "ceiling", "untraceable", "span"])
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
    monkeypatch.setattr(calmer_later, "_slot", lambda until: ["slot"])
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
    # The plan arrived 70 s ago: 120 - 10 - 70 - 10 leaves 30 s, less than the ordinary plan's.
    assert calmer_later.offer(answered, original, None, clock.now - 70) is answered
    assert held_threads == []


def test_a_look_stops_before_the_two_minutes_and_keeps_nothing_past_them(
    monkeypatch, held_threads
) -> None:
    clock = Clock()
    monkeypatch.setattr(routing, "clock", clock)
    monkeypatch.setattr(calmer_later, "_slot", lambda until: [])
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
        # Never a long ride's: a look follows ordinary plans only.
        assert routing.plan_budget_s(True, False) == routing.LONG_PLAN_BUDGET_S


# --- Gives way to plans --------------------------------------------------------------------


def test_a_look_that_gets_no_slot_plans_nothing(monkeypatch) -> None:
    monkeypatch.setattr(calmer_later, "_slot", lambda until: None)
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


@db
class TestSlots:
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
