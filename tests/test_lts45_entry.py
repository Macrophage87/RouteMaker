"""LTS 4.5's entry charge: half of Avoid's, each time a route enters a stretch of it that it
rides (the owner, 2026-12-31, "Half steps cost halfway"). Charged at plan time on whole routes,
and the router is asked for a way round, since it does not know the charge.

The router is replaced as in tests/test_refine.py; the letters are test_novice_avoid's.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest
from test_novice_avoid import HALF, ctx_for, onto, read
from test_refine import BASE, QUIET_COST, World, trip_of

from core import presets, refine, routing
from routemaker import calm

DEFAULT = presets.EXPOSURE_STANDARD
CHARGE_M = presets.LTS45_ENTRY_PENALTY_S / QUIET_COST  # 1,800 m of quiet riding here


def everyday(**changes):
    ctx = ctx_for(DEFAULT, maxcalm=False, rate=0.0)
    return dataclasses.replace(ctx, **changes)


def route(tiers: str, **kwargs) -> refine.Analysis:
    return read(tiers, kwargs.pop("exposure", DEFAULT), **kwargs)


def with_metres(found: refine.Analysis, at: int, metres: float, **piece) -> refine.Analysis:
    found.pieces[at] = dataclasses.replace(found.pieces[at], metres=metres, **piece)
    return found


def entries(found: refine.Analysis) -> int:
    return len(found.lts45_stretches)


class TestWhatIsAnEntry:
    def test_the_charge_is_half_of_avoids(self) -> None:
        assert presets.LTS45_ENTRY_PENALTY_S * 2 == presets.AVOID_ENTRY_PENALTY_S
        assert calm.LTS45_ENTRY_S == presets.LTS45_ENTRY_PENALTY_S == 900

    def test_each_stretch_ridden_is_one_entry_whatever_its_length(self) -> None:
        assert entries(route("111" + HALF + "111")) == 1
        assert entries(route("111" + HALF * 9 + "111")) == 1
        assert entries(route("111" + HALF + "111" + HALF + "111")) == 2
        # From plain LTS 4 it is entered too, as Avoid is.
        assert entries(route("44" + HALF * 2 + "44")) == 1

    def test_lts_4_and_avoid_have_none(self) -> None:
        assert entries(route("111" + "44" + "111")) == 0
        assert entries(route("111" + "55" + "111")) == 0

    def test_a_stretch_joined_to_avoid_pays_only_the_routers_charge(self) -> None:
        assert entries(route("111" + HALF + "5" + "111")) == 0
        assert entries(route("111" + "5" + HALF + "111")) == 0

    def test_one_at_the_start_is_not_entered(self) -> None:
        assert entries(route(HALF * 2 + "111")) == 0

    def test_a_crossing_is_not_an_entry(self) -> None:
        tiers = "111" + HALF + "111"
        assert entries(with_metres(route(tiers), 3, 50.0)) == 0
        # 50 m along the road's own carriageway is ridden.
        assert entries(with_metres(route(tiers, use="road"), 3, 50.0)) == 1

    def test_a_break_shorter_than_a_crossing_does_not_enter_it_again(self) -> None:
        tiers = "111" + HALF + "3" + HALF + "111"
        assert entries(with_metres(route(tiers), 4, 30.0)) == 1
        assert entries(route(tiers)) == 2


class TestTheScore:
    def test_every_ride_but_novice_pays_it_for_each_entry(self) -> None:
        tiers = "111" + HALF + "111" + HALF + "111"
        for exposure in (DEFAULT, presets.EXPOSURE_NOT_IN_CONTROL, presets.EXPOSURE_TANDEM):
            ctx = everyday(exposure=exposure)
            assert refine.lts45_entry_s(route(tiers, exposure=exposure), ctx) == 1800

    def test_the_score_rises_by_it(self) -> None:
        ctx = everyday()
        one, two = route("111" + HALF * 2 + "11111"), route("111" + HALF + "11" + HALF + "111")
        assert two.score(ctx) - one.score(ctx) == pytest.approx(900)

    def test_novice_pays_avoids_whole_charge_and_not_this_one(self) -> None:
        busy = read("111" + HALF * 2 + "111")
        novice = ctx_for(maxcalm=False, rate=0.0)
        free = dataclasses.replace(
            novice, exposure=dataclasses.replace(presets.EXPOSURE_NOVICE, lts4_as_avoid=False)
        )
        assert refine.lts45_entry_s(busy, novice) == 0
        # The whole charge in place of the half.
        assert busy.score(novice) - busy.score(free) == pytest.approx(1800 - 900)


class TestTheChoice:
    def test_an_entry_saved_buys_its_price_in_riding(self) -> None:
        """200 m of LTS 4.5 buys 500 m by its miles alone; its entry 1,800 m more."""
        ctx = everyday()
        busy = route("1" * 10 + HALF * 2 + "1" * 10)
        assert refine.worth_it(busy, route("1" * (22 + 23)), ctx)
        assert not refine.worth_it(busy, route("1" * (22 + 24)), ctx)
        # Plain LTS 4 has no charge: 400 m.
        plain = route("1" * 10 + "44" + "1" * 10)
        assert refine.worth_it(plain, route("1" * (22 + 4)), ctx)
        assert not refine.worth_it(plain, route("1" * (22 + 5)), ctx)

    def test_the_traffic_guard_counts_the_entry_on_both_sides(self) -> None:
        """A way round LTS 4.5 may ride some LTS 3 in its place, up to the charge."""
        busy = route("1" * 10 + HALF * 2 + "1" * 10)
        some, much = route("1" * 10 + "3" * 20), route("1" * 10 + "3" * 30)
        ctx = everyday(first_lts45_m=CHARGE_M)
        assert refine.lts45_entry_m(busy, ctx) == pytest.approx(CHARGE_M)
        assert not refine._busier(some, busy.rated_exposure_m, ctx)
        assert refine._busier(much, busy.rated_exposure_m, ctx)
        # And one that adds an entry answers for it.
        assert refine._busier(busy, busy.rated_exposure_m, everyday())

    def test_at_the_top_of_the_slider_the_stress_order_comes_first(self) -> None:
        """Less LTS 4 and up wins whatever the entries; the charge only weighs extra miles."""
        ctx = ctx_for(DEFAULT)
        two_short = route("1" * 9 + HALF + "11" + HALF + "1" * 9)
        one_long = route("1" * 9 + HALF * 3 + "1" * 10)
        assert refine.better(two_short, one_long, ctx)
        assert not refine.better(one_long, two_short, ctx)
        # 100 m of LTS 4.5 saves 250 m of LTS 3, which buys 1,250 m; its entry 1,800 m more.
        busy = route("1" * 10 + HALF + "1" * 10)
        assert refine.better(route("1" * (21 + 30)), busy, ctx)
        assert not refine.better(route("1" * (21 + 31)), busy, ctx)


BUSY = "1" * 10 + HALF * 2 + "1" * 10
AROUND = "1" * 40


class TestTheAsk:
    def test_the_router_is_asked_once_round_it_and_the_way_round_is_taken(self, monkeypatch):
        world = World(
            monkeypatch, {"o": route(BUSY), "c": route(AROUND, cost_s=4500.0)}, [trip_of("c", 4.0)]
        )
        kept, info = refine.refine(trip_of("o", 2.2), everyday())
        assert kept["legs"][0]["shape"] == "c"
        assert info["off_lts45"] == {"entries": 1, "asked": 1, "taken": True}
        lts45 = {round(BASE[0] + i * 1e-3, 6) for i in (10, 11)}
        assert {round(lon, 6) for lon, _lat in world.excluded(0)} == lts45
        assert len(world.requests) == 1

    def test_a_way_round_that_costs_more_than_the_charge_is_not_taken(self, monkeypatch):
        World(
            monkeypatch, {"o": route(BUSY), "c": route(AROUND, cost_s=4950.0)}, [trip_of("c", 4.0)]
        )
        kept, info = refine.refine(trip_of("o", 2.2), everyday())
        assert kept["legs"][0]["shape"] == "o"
        assert info["off_lts45"]["taken"] is False

    @pytest.mark.parametrize("tiers", ["1" * 10 + "44" + "1" * 10, "1" * 10 + "55" + "1" * 10])
    def test_a_route_with_no_entry_asks_nothing(self, monkeypatch, tiers) -> None:
        world = World(monkeypatch, {"o": route(tiers)}, [])
        kept, info = refine.refine(trip_of("o", 2.2), everyday())
        assert kept["legs"][0]["shape"] == "o"
        assert world.requests == [] and "off_lts45" not in info

    def test_novice_and_the_calm_rounds_ask_nothing_more(self, monkeypatch) -> None:
        World(monkeypatch, {"o": read(BUSY), "c": read(AROUND)}, [trip_of("c", 4.0)] * 5)
        assert "off_lts45" not in refine.refine(trip_of("o", 2.2), ctx_for())[1]
        World(monkeypatch, {"o": route(BUSY), "c": route(AROUND)}, [trip_of("c", 4.0)] * 5)
        assert "off_lts45" not in refine.refine(trip_of("o", 2.2), ctx_for(DEFAULT))[1]

    def test_of_several_each_alone_where_not_all_can_be_left_out(self, monkeypatch) -> None:
        two = "1" * 10 + HALF * 2 + "1" * 8 + HALF * 2 + "1" * 10
        world = World(
            monkeypatch,
            {"o": route(two), "c": route("1" * 28 + HALF * 2 + "1" * 12, cost_s=4100.0)},
            [routing.RouterRefused(400, 442, "no path"), trip_of("c", 4.2)]
            + [routing.RouterRefused(400, 442, "no path")] * 5,
        )
        kept, info = refine.refine(trip_of("o", 3.2), everyday())
        assert kept["legs"][0]["shape"] == "c"
        assert len(world.excluded(0)) == 4 and len(world.excluded(1)) == 2
        assert info["off_lts45"]["asked"] <= refine.LTS45_ASKS

    def test_a_red_junction_the_way_round_adds_still_counts(self, monkeypatch) -> None:
        red = [onto(500.0, 4, "crossing", 4000.0)]
        World(
            monkeypatch,
            {"o": route(BUSY), "c": route(AROUND, events=red)},
            [trip_of("c", 4.0)] * 5,
        )
        ctx = everyday(red_detour_s=1000.0)
        assert refine.refine(trip_of("o", 2.2), ctx)[0]["legs"][0]["shape"] == "o"


class TestTheChart:
    def test_the_chart_counts_each_entry_at_half_of_avoids(self) -> None:
        spans = [
            {"from_m": 0, "to_m": 1000, "tier": 1, "facility": "none"},
            {"from_m": 1000, "to_m": 1500, "tier": 4, "half": True, "facility": "none"},
            {"from_m": 1500, "to_m": 3000, "tier": 1, "facility": "none"},
        ]
        plain = calm.Pricing(use_roads=0.1)
        charged = dataclasses.replace(plain, lts45_entries=(1000.0,))
        before = calm.score(spans, [], plain, [1000.0])
        after = calm.score(spans, [], charged, [1000.0])
        half = calm.avoid_entry_m(plain) / 2
        assert [(p["m"], p["kind"]) for p in after["points"]] == [(1000, "lts45_entry")]
        assert after["total_calm_m"] - before["total_calm_m"] == pytest.approx(half, abs=1)
        assert after["ratio"][0] > before["ratio"][0]

    def test_the_chart_marks_the_entries_the_ranking_charges(self) -> None:
        found = route("111" + HALF + "11" + HALF + "5" + "11" + HALF * 2 + "1")
        runs = [(0, 6), 250.0, (6, len(found.pieces))]  # an untraced leg between
        assert routing._lts45_entries(runs, found.pieces, found.classes) == (300.0, 1250.0)

    def test_the_answer_schema_takes_the_point(self) -> None:
        from core.api import ProfileCalmPointOut

        point = SimpleNamespace(m=1, calm_m=2, kind="lts45_entry", severity=None, rated_level=None)
        assert ProfileCalmPointOut.from_orm(point).kind == "lts45_entry"
