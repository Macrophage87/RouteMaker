# ruff: noqa: F811 (the route tests' fixtures, imported by name)
"""Which step a plan is on (`core.plan_progress`): kept as it passes them, for its own client."""

from __future__ import annotations

import pytest

# The route tests' fixtures, by name.
from test_route_api import good_body, post, router, segments, standard_router  # noqa: F401

from config.settings import BytesOnlySerde
from core import plan_progress, route_cache, routing, timing

PLAN = "0123456789abcdef0123456789abcdef"
pytestmark = pytest.mark.usefixtures("weekday_clock")


class Shared:
    """A memcached of the test's own, bytes only as the real one is (`BytesOnlySerde`);
    `said`: every step kept, in order."""

    def __init__(self) -> None:
        self.kept: dict = {}
        self.said: list = []

    def set(self, name, value, ttl) -> None:
        assert 0 < ttl <= 120, "a rider's plan is kept two minutes at most"
        self.kept[name] = BytesOnlySerde().serialize(name, value)
        self.said.append(value.decode())

    def get(self, name):
        value, flags = self.kept.get(name, (None, 0))
        return BytesOnlySerde().deserialize(name, value, flags)


@pytest.fixture
def shared(monkeypatch):
    store = Shared()
    monkeypatch.setattr(route_cache, "_shared", lambda: store)
    monkeypatch.setattr(route_cache, "get", lambda *_a, **_k: None)
    monkeypatch.setattr(route_cache, "put", lambda *_a, **_k: None)
    return store


def step_of(client, plan=PLAN, **headers):
    answered = client.get(f"/api/route/progress/{plan}", **headers)
    assert answered.status_code == 200
    return answered.json()["step"]


@pytest.mark.django_db
def test_a_plan_passes_its_steps_in_order(client, segments, router, shared) -> None:
    router(standard_router())
    assert step_of(client) is None
    assert post(client, good_body(), HTTP_X_PLAN_ID=PLAN).status_code == 200
    assert shared.said[0] == "route"
    assert shared.said[-1] == "answer"
    order = [plan_progress.STEPS.index(step) for step in shared.said]
    assert order == sorted(set(order))
    assert step_of(client) == "answer"
    # No place, no address and no plan id in what is kept.
    assert all(PLAN not in name and "127.0.0.1" not in name for name in shared.kept)


@pytest.mark.django_db
def test_another_client_reads_nothing(client, segments, router, shared) -> None:
    router(standard_router())
    post(client, good_body(), HTTP_X_PLAN_ID=PLAN)
    assert step_of(client, REMOTE_ADDR="203.0.113.9") is None
    assert step_of(client, plan="nope") is None


def test_it_never_goes_back(shared) -> None:
    progress = plan_progress.Progress(shared, "n")
    for mark in ("route", "direct_fit", "route", "search", "steep"):
        progress.passed(mark)
    assert shared.said == ["route", "compare", "calm", "answer"]


def test_a_cache_that_fails_stops_no_plan(monkeypatch) -> None:
    class Down:
        def set(self, *_a) -> None:
            raise OSError("down")

    progress = plan_progress.Progress(Down(), "n")
    timings = timing.Timings()
    timings.passed = progress.passed
    timings.mark("route")


def test_it_outlives_the_longest_plan() -> None:
    assert plan_progress.KEEP_S > routing.LONGEST_PLAN_BUDGET_S
