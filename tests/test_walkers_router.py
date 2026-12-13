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
    # Taken back at the line's own rate (its metres at the ride's flat pace), not the route's
    # average cost a metre.
    expected = ice_router.without_factors(_trip(cost=7000.0), [line], factor, 3.6 / 24.0)
    (seen,) = world.seen
    assert seen["summary"]["cost"] == pytest.approx(expected["summary"]["cost"])
    assert 7000.0 - seen["summary"]["cost"] == pytest.approx(
        (factor - 1.0) * 500.0 * 3.6 / 24.0, rel=0.02
    )


def test_the_same_route_back_is_not_taken_however_cheap_it_reads(world) -> None:
    # Valhalla answers with the kept route itself. Even where its reading comes out cheaper
    # (the estimate of what the lines added is only an estimate), it rides the same walkers,
    # so it is no way off them and is left.
    loads = {i: "crowded" for i in range(5, 25)}
    best = _promenade(loads)
    world.answers = [_trip(cost=9000.0)]
    world.read = dataclasses.replace(analysis("o", cost_s=3500.0, events=[]), walkers=loads)
    kept, trip, said = _run(best, _ctx(24.0))
    assert said == "kept" and kept is best and trip == _trip()
    # Nor one that rides more of them.
    world.answers = [_trip(cost=9000.0)]
    world.read = dataclasses.replace(
        analysis("o", cost_s=3500.0, events=[]), walkers={i: "crowded" for i in range(0, 30)}
    )
    kept, _trip_kept, said = _run(best, _ctx(24.0))
    assert said == "kept" and kept is best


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


# Time of day (the owner, 2026-12-13: "Pedestrian traffic tiers might also want to be adjusted
# by time of day", then "Typically on overnight hours, pedestrian traffic is never a concern"): a
# rater tags the daytime load; outside 09:00-21:00 on a weekday or 11:00-21:00 on a weekend
# walkers don't count, every load reads as few.
def _local(day: int, hour: int, minute: int = 0):
    from datetime import datetime

    from routemaker import ridetime

    # 2026-12-14 is a Monday; `day` counts from it (5 Saturday, 6 Sunday).
    return datetime(2026, 12, 14 + day, hour, minute, tzinfo=ridetime.ZONE)


@pytest.mark.parametrize(
    ("day", "hour", "minute", "daytime"),
    [
        (0, 8, 59, False),  # a weekday before 9 AM: the early morning rush
        (0, 9, 0, True),
        (2, 17, 30, True),  # the evening rush
        (4, 20, 59, True),
        (4, 21, 0, False),  # night
        (5, 10, 30, False),  # a Saturday before 11 AM
        (5, 11, 0, True),
        (6, 15, 0, True),
        (6, 22, 0, False),
        (1, 3, 0, False),
    ],
)
def test_the_daytime_is_9_to_9_on_weekdays_and_11_to_9_at_weekends(day, hour, minute, daytime):
    assert walk_shared.is_daytime(_local(day, hour, minute)) is daytime


def test_outside_the_daytime_every_load_reads_as_few() -> None:
    assert walk_shared.load_at("crowded", False) == "few"
    assert walk_shared.load_at("steady", False) == "few"
    assert walk_shared.load_at("few", False) == "few"
    assert walk_shared.load_at(None, False) is None
    assert walk_shared.load_at("crowded", True) == "crowded"
    loads = {2: "crowded", 3: "steady", 4: "few"}
    assert walk_shared.loads_at(loads, False) == {2: "few", 3: "few", 4: "few"}
    assert walk_shared.loads_at(loads, True) is loads
    assert walk_shared.loads_at(None, False) is None


def test_the_rides_own_start_then_now_then_the_dial_set_the_time() -> None:
    from routemaker import ridetime

    monday_noon = _local(0, 12)
    # A start time is read as given, whatever the dial says.
    assert walk_shared.daytime_for(ridetime.WEEKEND, _local(5, 9), monday_noon) is False
    assert walk_shared.daytime_for(None, _local(0, 7, 30), monday_noon) is False
    assert walk_shared.daytime_for(None, _local(0, 18), monday_noon) is True
    # No start, the dial on the moment's setting or none: now.
    assert walk_shared.daytime_for(ridetime.WEEKDAY_OFFPEAK, None, monday_noon) is True
    assert walk_shared.daytime_for(None, None, _local(0, 22)) is False
    assert walk_shared.daytime_for(ridetime.NIGHT, None, _local(0, 22)) is False
    # Early morning rush is the moment's rush setting, and before 9 AM.
    assert walk_shared.daytime_for(ridetime.WEEKDAY_RUSH, None, _local(0, 7, 30)) is False
    # A dial set ahead, with no start: night is outside, the others in.
    assert walk_shared.daytime_for(ridetime.NIGHT, None, monday_noon) is False
    assert walk_shared.daytime_for(ridetime.WEEKEND, None, monday_noon) is True
    assert walk_shared.daytime_for(ridetime.WEEKDAY_RUSH, None, _local(5, 12)) is True


def test_a_night_ride_is_not_slowed_or_rerouted_by_walkers() -> None:
    pieces = [routing.Piece(1, BASE[0], BASE[1], 1000.0, use="cycleway")]
    day = walk_shared.shared_s(pieces, walk_shared.loads_at({0: "crowded"}, True), 24.0)
    assert day > 0.0
    for load in ("crowded", "steady"):
        assert walk_shared.shared_s(pieces, walk_shared.loads_at({0: load}, False), 24.0) == 0.0
    # The router's ask after the rounds reads the same loads (`Analysis.walkers`, set by
    # `analyse` at the ride's time): at night no run is asked about at all.
    loads = {2: "crowded", 10: "steady"}
    assert refine.walker_lines(_trip(), _promenade(walk_shared.loads_at(loads, False)), 24.0) == []
    assert len(refine.walker_lines(_trip(), _promenade(loads), 24.0)) == 2


def test_the_search_reads_the_walkers_at_the_rides_time() -> None:
    # The context carries the plan's daytime (`routing._plan`: `walk_shared.daytime_for`).
    assert refine.Context.__dataclass_fields__["walkers_daytime"].default is True
