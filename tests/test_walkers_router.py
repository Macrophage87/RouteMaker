"""The search asks the router for a way off a shared path's walkers (`refine._walkers_router`).

The owner, 2026-12-13, "walker speed, not LTS": a rater's walker load caps a ride's speed on a
shared path (`walk_shared.WALKER_CAP_KMH`), but Valhalla 3.9.1 times a bicycle at its own speed
on every edge, so the search only re-ranked routes that rode the promenade at full speed. After
its rounds the router is asked once more with the kept route's loaded runs made dearer by the
ride's flat speed over their caps, and the answer is kept only where the ranking's real,
capped cost says it is better. The router and the readings are stubbed."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest
from test_refine import BASE, analysis, context

from core import dedodge, ice_router, refine, routing
from routemaker import walk_shared
from routemaker.geo import Point, haversine

STEADY_KMH = walk_shared.WALKER_CAP_KMH["steady"]
CROWDED_KMH = walk_shared.WALKER_CAP_KMH["crowded"]
# The route's shape: a vertex every 100 m north of BASE, one for each of `analysis`'s pieces.
_DEG_M = haversine(Point(BASE[0], BASE[1]), Point(BASE[0], BASE[1] + 1.0))
LINE = [(BASE[0], BASE[1] + i * 100.0 / _DEG_M) for i in range(41)]


def _trip(shape=LINE, cost: float = 4000.0) -> dict:
    return {
        "legs": [{"shape": dedodge.encode_polyline6(shape)}],
        "summary": {"length": 4.0, "time": 800.0, "cost": cost},
    }


def _ctx(kmh: float):
    ctx = context(rate=1.0)
    ctx.costing = {"bicycle": {"cycling_speed": kmh}}
    ctx.first_lts4 = refine.top_by_leg(analysis("o"))
    return ctx


def _promenade(loads: dict) -> refine.Analysis:
    return dataclasses.replace(analysis("o", cost_s=4000.0, events=[]), walkers=loads)


@pytest.fixture
def world(monkeypatch):
    """The router's asks and answers, and what each answer reads as."""
    state = SimpleNamespace(asks=[], answers=[], read=None, seen=[])

    def call(variant, endpoint, payload, deadline):
        state.asks.append(payload)
        answer = state.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return {"trip": answer}

    monkeypatch.setattr(routing, "_call", call)

    def read(trip, ctx, deadline):
        state.seen.append(trip)
        return state.read

    monkeypatch.setattr(refine, "analyse", read)
    return state


def _run(best, ctx, trip=None):
    info: dict = {}
    got_best, got_trip = refine._walkers_router(
        trip or _trip(), best, best.rated_exposure_m, routing.clock() + 30, ctx, info
    )
    return got_best, got_trip, info.get("walkers_router")


def test_each_loaded_run_is_a_line_priced_at_the_rides_speed_over_its_cap() -> None:
    read = _promenade({2: "steady", 3: "steady", 10: "crowded", 20: "few"})
    lines = refine.walker_lines(_trip(), read, 24.0)
    # The longest first; `few` sets no cap.
    (steady, s_factor), (crowded, c_factor) = lines
    assert s_factor == pytest.approx(24.0 / STEADY_KMH)
    assert c_factor == pytest.approx(24.0 / CROWDED_KMH)
    assert steady[0] == pytest.approx(LINE[2], abs=1e-6)
    assert steady[-1] == pytest.approx(LINE[4], abs=1e-6)
    assert crowded[0] == pytest.approx(LINE[10], abs=1e-6)
    assert crowded[-1] == pytest.approx(LINE[11], abs=1e-6)


def test_a_ride_no_faster_than_the_cap_is_not_asked_again(world) -> None:
    # A 9 mph novice on a steady (10 mph) path loses nothing there.
    best = _promenade({2: "steady", 3: "steady"})
    kept, trip, said = _run(best, _ctx(9 * 1.609344))
    assert world.asks == [] and kept is best and said is None
    # The same ride on a crowded (6 mph) path is.
    assert refine.walker_lines(_trip(), _promenade({2: "crowded"}), 9 * 1.609344)


def test_a_route_with_no_walkers_is_not_asked_again(world) -> None:
    kept, _trip_kept, said = _run(_promenade(None), _ctx(24.0))
    assert world.asks == [] and said is None


def test_the_way_beside_the_promenade_is_taken_by_its_real_cost(world) -> None:
    best = _promenade({i: "crowded" for i in range(5, 25)})
    ctx = _ctx(24.0)
    beside = _trip(shape=[(x + 0.002, y) for x, y in LINE], cost=4500.0)
    world.answers = [beside]
    # The way beside, read with no walkers: cheaper than the promenade at 6 mph.
    world.read = dataclasses.replace(analysis("b", cost_s=3000.0, events=[]), walkers={})
    kept, trip, said = _run(best, ctx)
    assert said == "taken" and kept is world.read and trip["legs"] == beside["legs"]
    (asked,) = world.asks
    assert "alternates" not in asked
    (line,) = asked["linear_cost_factors"]
    assert line["factor"] == pytest.approx(24.0 / CROWDED_KMH)
    # Off the lines, so nothing the factor added is taken back out.
    assert trip["summary"]["cost"] == 4500.0


def test_a_way_round_no_better_by_the_real_cost_is_left(world) -> None:
    best = _promenade({i: "steady" for i in range(5, 10)})
    world.answers = [_trip(cost=9000.0)]
    world.read = analysis("b", cost_s=6000.0, events=[])
    kept, trip, said = _run(best, _ctx(24.0))
    assert said == "kept" and kept is best and trip == _trip()


def test_the_answer_comes_back_less_what_the_lines_added(world) -> None:
    best = _promenade({i: "crowded" for i in range(5, 10)})
    world.answers = [_trip(cost=7000.0)]
    world.read = analysis("b", cost_s=6000.0, events=[])
    _run(best, _ctx(24.0))
    # The same route back, riding the whole line: it is read with the line's price taken out,
    # so the walkers are timed once (`walk_shared.shared_s` in its reading's cost).
    line = routing.decode_polyline6(world.asks[0]["linear_cost_factors"][0]["shape"])
    factor = 24.0 / CROWDED_KMH
    expected = ice_router.without_factors(_trip(cost=7000.0), [line], factor, 1.0)
    (seen,) = world.seen
    assert seen["summary"]["cost"] == pytest.approx(expected["summary"]["cost"])
    assert seen["summary"]["cost"] < 7000.0


def test_a_busier_way_round_is_left(world) -> None:
    best = _promenade({i: "crowded" for i in range(5, 25)})
    world.answers = [_trip(cost=3000.0)]
    world.read = analysis("b", "1" * 10 + "4" * 30, cost_s=1000.0, events=[])
    kept, _trip_kept, said = _run(best, _ctx(24.0))
    assert said == "kept" and kept is best


def test_a_refusal_is_asked_once_more_with_half_the_lines_then_left(world) -> None:
    best = _promenade({2: "steady", 4: "crowded", 9: "steady"})
    refused = routing.RouterRefused(400, ice_router.EDGE_WALK_ERROR, "Failed to edge walk")
    world.answers = [refused, refused]
    kept, _trip_kept, said = _run(best, _ctx(24.0))
    assert said == "refused" and kept is best
    assert [len(a["linear_cost_factors"]) for a in world.asks] == [3, 1]


def test_the_search_asks_after_its_rounds(monkeypatch) -> None:
    calls = []
    best = _promenade({2: "crowded"})
    monkeypatch.setattr(refine, "analyse", lambda trip, ctx, deadline: best)
    for name in ("_router_alternates", "_search", "_ice_rounds"):
        monkeypatch.setattr(refine, name, lambda trip, b, *_a, **_k: (b, trip))
    monkeypatch.setattr(refine, "_ice_pool", lambda trip, b, *_a: (b, trip))

    def record(trip, b, *_a):
        calls.append(b)
        return b, trip

    monkeypatch.setattr(refine, "_walkers_router", record)
    refine.refine(_trip(), _ctx(24.0))
    assert calls == [best]
