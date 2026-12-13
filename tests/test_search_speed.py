"""The calm search made quicker without other routes (the routing speed panel of
2026-12-13, batch 2): the rounds' early stop (`refine.CALM_EARLY_STOP`, in shadow by
default) and a long plan's legs searched two at a time where set
(`refine.LONG_PARALLEL_LEGS`, 1 by default), with the router and the readings replaced
(`test_refine.World`, `test_longcalm.LongWorld`)."""

from __future__ import annotations

import dataclasses
import random
import threading

import pytest
from test_longcalm import legs_world, long_context, whole_trip
from test_refine import World, analysis, context, trip_of

from core import refine, routing

# A route with 800 m of LTS 3 that the calm rounds exclude, moved along by `shift` pieces
# so that each candidate has a stretch of its own to exclude next.
BUSY = "1" * 5 + "3" * 8 + "1" * 27


def busy(name: str, cost_s: float, shift: int = 0, **fields) -> refine.Analysis:
    read = analysis(name, BUSY, cost_s=cost_s, shift=shift)
    return dataclasses.replace(read, **fields) if fields else read


def calm(name: str, cost_s: float, shift: int = 0) -> refine.Analysis:
    return analysis(name, "1" * 40, cost_s=cost_s, shift=shift)


def plan(monkeypatch, readings: dict, order: list[str], ctx=None):
    """The search over `readings` (the first is the router's own route), the rounds' routes
    `order`, one per round: (kept trip, info, requests asked)."""
    world = World(monkeypatch, readings, [trip_of(n, 4.0) for n in order])
    names = list(readings)
    kept, info = refine.refine(trip_of(names[0], 4.0), ctx or context(rate=1.0))
    return kept["legs"][0]["shape"], info, len(world.requests)


class TestTheEarlyStopInShadow:
    """Off (the default), the bound is only recorded: the rounds, the requests and the route
    kept are what they were, even where the bound is wrong."""

    def test_it_is_off_by_default(self) -> None:
        assert refine.CALM_EARLY_STOP is False and refine.early_stop_on() is False

    @pytest.mark.parametrize("bound", [False, True])
    def test_the_route_kept_is_the_same_whatever_the_bound_says(self, monkeypatch, bound) -> None:
        # Round 1 is worse, round 2 wins, rounds 3 and 4 are worse (the patience ends it).
        readings = {
            "o": busy("o", 5000.0),
            "w1": busy("w1", 9000.0, 100),
            "b": busy("b", 4100.0, 200),
            "w2": busy("w2", 9000.0, 300),
            "w3": busy("w3", 9000.0, 400),
        }
        order = ["w1", "b", "w2", "w3"]
        monkeypatch.setattr(refine, "_early_stop_bound", lambda *a: False)
        never = plan(monkeypatch, readings, order)
        # A bound that says "stop" after every round, wrong after round 1: the shadow still
        # runs every round, keeps the round that won, and says that one did.
        monkeypatch.setattr(refine, "_early_stop_bound", lambda *a: bound)
        got = plan(monkeypatch, readings, order)
        assert got[0] == never[0] == "b"
        assert got[2] == never[2] == 4
        assert got[1]["rounds"] == never[1]["rounds"] == 4
        assert got[1]["limited"] is never[1]["limited"] is None
        early = got[1]["early_stop"]
        assert early["on"] is False and early["skipped"] is None
        if bound:
            assert early["at_round"] == 1 and early["rounds_after"] == 3
            assert early["later_won"] is True
        else:
            assert early == {**never[1]["early_stop"], "at_round": None}

    def test_the_bound_is_recorded_where_no_later_round_can_win(self, monkeypatch) -> None:
        # The best scores 5000 + 0.5 x 800 = 5400; round 1's route costs the router 9000,
        # past it by more than the margin (0.5 x 100 m): every later round costs at least that.
        readings = {"o": busy("o", 5000.0), "w1": busy("w1", 9000.0, 100)}
        readings["w2"] = busy("w2", 9100.0, 200)
        kept, info, asked = plan(monkeypatch, readings, ["w1", "w2"])
        assert kept == "o" and asked == 2
        assert info["early_stop"]["at_round"] == 1
        assert info["early_stop"]["rounds_after"] == 1
        assert info["early_stop"]["later_won"] is False


class TestTheEarlyStopOn:
    @pytest.fixture(autouse=True)
    def on(self, settings) -> None:
        settings.CALM_EARLY_STOP = True

    def test_it_stops_where_no_later_round_can_win_and_says_no_limit(self, monkeypatch) -> None:
        readings = {"o": busy("o", 5000.0), "w1": busy("w1", 9000.0, 100)}
        readings["w2"] = busy("w2", 9100.0, 200)
        kept, info, asked = plan(monkeypatch, readings, ["w1", "w2"])
        assert kept == "o" and asked == 1 and info["rounds"] == 1
        assert info["limited"] is None
        assert info["early_stop"]["on"] is True and info["early_stop"]["at_round"] == 1
        assert info["early_stop"]["rounds_after"] == 0

    def test_it_does_not_stop_while_a_later_round_can_still_win(self, monkeypatch) -> None:
        # Round 1 (4100 + 400 = 4500) does not beat the best (5400 - 10) by its score, but
        # its router cost (4100, less the margin) is under it: round 2 may still win, and does.
        readings = {
            "o": busy("o", 5000.0),
            "w1": busy("w1", 4100.0, 100),
            "c": calm("c", 4150.0, 200),
        }
        readings["o"] = dataclasses.replace(readings["o"], cost_s=4100.0)
        kept, info, asked = plan(monkeypatch, readings, ["w1", "c"])
        assert kept == "c" and asked == 2
        assert info["early_stop"]["at_round"] is None

    def test_the_climbing_charge_is_kept_as_a_margin(self, monkeypatch) -> None:
        # 4600 is past the best's 4490 (4100 + 400, less 10) by 110 s: with no climbing the
        # bound holds; with 200 m of the router's climbing charge on a route read (0.5 x 2 x
        # 200 = 200 s of margin), a later route that climbs as much could score under it.
        flat = {"o": busy("o", 4100.0), "w1": busy("w1", 4600.0, 100)}
        flat["w2"] = busy("w2", 4700.0, 200)
        _kept, info, asked = plan(monkeypatch, flat, ["w1", "w2"])
        assert info["early_stop"]["at_round"] == 1 and asked == 1
        climbing = {**flat, "w1": busy("w1", 4600.0, 100, router_climb_m=200.0)}
        _kept, info, asked = plan(monkeypatch, climbing, ["w1", "w2"])
        assert info["early_stop"]["at_round"] is None and asked == 2

    def test_not_at_the_top_of_the_slider(self, monkeypatch) -> None:
        readings = {"o": busy("o", 5000.0), "w1": busy("w1", 9000.0, 100)}
        readings["w2"] = busy("w2", 9100.0, 200)
        ctx = context(rate=10.0, maxcalm=True)
        _kept, info, asked = plan(monkeypatch, readings, ["w1", "w2"], ctx)
        assert info["early_stop"]["skipped"] == "maxcalm"
        assert info["early_stop"]["at_round"] is None and asked == 2

    @pytest.mark.parametrize("seed", range(60))
    def test_it_never_changes_the_route_where_the_router_cost_only_rises(
        self, monkeypatch, settings, seed
    ) -> None:
        """The bound's own premise (each round's router cost at least the last's), on random
        searches: stopping keeps the route the whole search keeps, and the shadow never
        sees a later round win."""
        rng = random.Random(seed)
        rate = rng.choice([0.0, 0.5, 1.0, 3.0])
        cost = rng.uniform(3000.0, 5000.0)
        readings = {"o": busy("o", cost)}
        order = []
        for n in range(refine.REFINE_MAX_ROUNDS):
            cost += rng.choice([0.0, 20.0, 150.0, 600.0, 3000.0])
            name = f"r{n}"
            tiers = "".join(rng.choice("1113") for _ in range(40))
            if "3" not in tiers:
                tiers = "3" + tiers[1:]
            readings[name] = analysis(name, tiers, cost_s=cost, shift=100 * (n + 1))
            order.append(name)
        ctx = context(rate=rate)
        settings.CALM_EARLY_STOP = False
        shadow = plan(monkeypatch, readings, order, ctx)
        settings.CALM_EARLY_STOP = True
        stopped = plan(monkeypatch, readings, order, context(rate=rate))
        assert stopped[0] == shadow[0]
        assert shadow[1]["early_stop"]["later_won"] is False
        assert stopped[1]["limited"] == shadow[1]["limited"]
        fired = shadow[1]["early_stop"]["at_round"]
        if fired is not None:
            assert stopped[2] == fired
            assert stopped[2] + shadow[1]["early_stop"]["rounds_after"] == shadow[2]
        else:
            assert stopped[2] == shadow[2]


def two_searched_legs(monkeypatch):
    world = legs_world(
        monkeypatch, {1: [("L1c", 13.5, None)], 2: [("L2c", 13.4, None), ("L2d", 13.6, None)]}
    )
    world.readings["L2c"] = analysis("L2c", "1" * 30 + "3" * 5 + "1" * 99)
    world.readings["L2d"] = analysis("L2d", "1" * 136)
    return world


def without_timing(info: dict) -> dict:
    out = {k: v for k, v in info.items() if k != "search_s"}
    out["long"] = {k: v for k, v in info["long"].items() if k != "at_once"}
    return out


class TestOneLegAtATimeByDefault:
    """LONG_PARALLEL_LEGS is 1 unless set: the legs are searched in turn on the request's
    thread, as before, with the pool on or off (the long-leg tests in test_longcalm.py run
    on this default)."""

    def test_it_is_one_by_default(self, settings) -> None:
        settings.ROUTER_PARALLEL_CALLS = 3
        assert refine.LONG_PARALLEL_LEGS == 1 and refine.long_legs_at_once() == 1
        settings.LONG_PARALLEL_LEGS = 2
        assert refine.long_legs_at_once() == 2
        settings.ROUTER_PARALLEL_CALLS = 1
        assert refine.long_legs_at_once() == 1

    def test_the_legs_run_on_the_requests_thread_with_the_pool_on(
        self, monkeypatch, settings
    ) -> None:
        settings.ROUTER_PARALLEL_CALLS = 3
        two_searched_legs(monkeypatch)
        threads = []
        real = refine.refine

        def spy(trip, ctx):
            threads.append(threading.get_ident())
            return real(trip, ctx)

        monkeypatch.setattr(refine, "refine", spy)
        _trip, info = refine.refine_long(whole_trip(), long_context(ceiling_m=45_000.0))
        assert info["long"]["at_once"] == 1 and info["long"]["searched"] == 2
        assert threads == [threading.get_ident()] * 2

    def test_the_junction_roads_a_leg_read_are_the_plans_again(self) -> None:
        assert "junction_roads" in refine.LEG_MEMOS


class TestLegsAtOnce:
    """LONG_PARALLEL_LEGS set to 2: two legs at once on the pool."""

    @pytest.fixture(autouse=True)
    def two_at_once(self, settings):
        settings.LONG_PARALLEL_LEGS = 2

    def plan(self, monkeypatch, settings, calls: int):
        settings.ROUTER_PARALLEL_CALLS = calls
        world = two_searched_legs(monkeypatch)
        ctx = long_context(ceiling_m=45_000.0)
        trip, info = refine.refine_long(whole_trip(), ctx)
        return trip, info, ctx, world

    def test_the_same_answer_as_one_leg_at_a_time(self, monkeypatch, settings) -> None:
        one = self.plan(monkeypatch, settings, 1)
        two = self.plan(monkeypatch, settings, 3)
        assert one[1]["long"]["at_once"] == 1 and two[1]["long"]["at_once"] == 2
        assert [leg["shape"] for leg in two[0]["legs"]] == [leg["shape"] for leg in one[0]["legs"]]
        assert two[0]["legs"] != [{"shape": "whole"}]
        assert without_timing(two[1]) == without_timing(one[1])
        assert sorted(map(str, two[3].requests)) == sorted(map(str, one[3].requests))
        # What the legs remembered is the plan's again, for the whole route's reading.
        assert set(two[2].analyses) == set(one[2].analyses)

    def test_two_legs_are_searched_at_once_each_to_its_own_deadline(
        self, monkeypatch, settings
    ) -> None:
        settings.ROUTER_PARALLEL_CALLS = 3
        two_searched_legs(monkeypatch)
        both = threading.Barrier(2, timeout=5)
        stops = []
        threads = set()
        real = refine.refine

        def spy(trip, ctx):
            stops.append(ctx.stop_at)
            threads.add(threading.get_ident())
            # Both legs reach here before either goes on: they run at once.
            both.wait()
            return real(trip, ctx)

        monkeypatch.setattr(refine, "refine", spy)
        ctx = long_context(ceiling_m=45_000.0)
        search_stop = ctx.deadline.at - refine.LONG_FINAL_RESERVE_S - refine.LONG_RED_RESERVE_S
        _trip, info = refine.refine_long(whole_trip(), ctx)
        assert info["long"]["searched"] == 2 and len(threads) == 2
        assert threading.get_ident() not in threads
        assert all(stop <= search_stop for stop in stops)

    def test_a_leg_that_raises_is_raised(self, monkeypatch, settings) -> None:
        settings.ROUTER_PARALLEL_CALLS = 3
        two_searched_legs(monkeypatch)

        def fails(trip, ctx):
            raise routing.PlanCancelled()

        monkeypatch.setattr(refine, "refine", fails)
        with pytest.raises(routing.PlanCancelled):
            refine.refine_long(whole_trip(), long_context(ceiling_m=45_000.0))

    def test_a_leg_that_raises_stops_the_leg_beside_it(self, monkeypatch, settings) -> None:
        """The sibling still running when a leg raises is told to stop: its next round or
        router call (`routing.check_cancel`) raises, so it never calls the router after the
        plan has given its routing slot back."""
        settings.ROUTER_PARALLEL_CALLS = 3
        two_searched_legs(monkeypatch)
        started = threading.Barrier(2, timeout=5)
        raised = threading.Event()
        sibling_saw = []
        sibling_done = threading.Event()

        def legs(trip, ctx):
            started.wait()
            if trip["legs"][0]["shape"] == "L1":
                raise RuntimeError("leg 1 failed")
            # Leg 2: a round boundary after leg 1 has raised and been read back.
            raised.wait(5)
            try:
                routing.check_cancel(poll=False)
                sibling_saw.append("went on")
            except routing.PlanCancelled:
                sibling_saw.append("stopped")
            finally:
                sibling_done.set()
            return {"rounds": 0, "excluded": 0, "limited": None}

        monkeypatch.setattr(refine, "refine", lambda trip, ctx: (trip, legs(trip, ctx)))
        with pytest.raises(RuntimeError):
            refine.refine_long(whole_trip(), long_context(ceiling_m=45_000.0))
        raised.set()
        assert sibling_done.wait(5)
        assert sibling_saw == ["stopped"]

    def test_the_worst_leg_is_started_first(self, monkeypatch, settings) -> None:
        settings.ROUTER_PARALLEL_CALLS = 3
        two_searched_legs(monkeypatch)
        started = []
        real = refine.parallel.submit

        def submit(fn, *args):
            if fn is refine._leg_search:
                started.append(args[0]["legs"][0]["shape"])
            return real(fn, *args)

        monkeypatch.setattr(refine.parallel, "submit", submit)
        refine.refine_long(whole_trip(), long_context(ceiling_m=45_000.0))
        assert started == ["L1", "L2"]
