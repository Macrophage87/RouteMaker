"""LTS 4.5's price: more than LTS 4 by the metre and no entry charge, which is Avoid's alone (the
owner, 2026-12-31: "some intermediate, like 20 or so, with the penalty only on avoid. Right now,
if there's a 4 and a 4.5 road, it will just pick the shorter one."). Priced at plan time on whole
routes, and the router is asked for a way round, since it does not know the price.

The router is replaced as in tests/test_refine.py; the letters are test_novice_avoid's.
"""

from __future__ import annotations

import dataclasses

import pytest
from test_novice_avoid import HALF, ctx_for, onto, read
from test_refine import BASE, QUIET_COST, World, trip_of

from core import dedodge, offline_network, presets, refine, routing
from routemaker import calm

DEFAULT = presets.EXPOSURE_STANDARD
EXTRA = presets.LTS45_EXTRA_QUIET_M


def everyday(**changes):
    ctx = ctx_for(DEFAULT, maxcalm=False, rate=0.0)
    return dataclasses.replace(ctx, **changes)


def _measured_from(tiers: str):
    ctx = everyday()
    refine.hold_lts45(ctx, route(tiers))
    return ctx


def route(tiers: str, **kwargs) -> refine.Analysis:
    return read(tiers, kwargs.pop("exposure", DEFAULT), **kwargs)


def prices(stress: int, exposure: presets.Exposure = DEFAULT) -> tuple[float, float, float]:
    """What a metre of LTS 4, 4.5 and Avoid costs at a slider position, quiet metres."""
    pricing = calm.Pricing(
        use_roads=presets.use_roads_for(stress),
        rate=presets.calm_rate_for(stress),
        weights=(exposure.lts3, exposure.lts4, exposure.avoid),
        maxcalm=presets.maxcalm_for(stress),
    )
    return (
        calm.multiplier(4, None, pricing),
        calm.multiplier(4, None, pricing, True),
        calm.multiplier(5, None, pricing),
    )


class TestThePrice:
    @pytest.mark.parametrize(
        ("stress", "lts4", "lts45", "avoid"),
        [(10, 2.22, 7.88, 7.88), (40, 5.82, 11.48, 11.48), (70, 14.34, 20.0, 20.0),
         (100, 11.0, 15.3, 16.0)],
    )  # fmt: skip
    def test_a_metre_of_each_level(self, stress, lts4, lts45, avoid) -> None:
        assert prices(stress) == pytest.approx((lts4, lts45, avoid), abs=0.02)

    @pytest.mark.parametrize("exposure", [DEFAULT, presets.EXPOSURE_NOT_IN_CONTROL])
    def test_the_order_holds_and_nothing_falls_as_the_slider_rises(self, exposure) -> None:
        """Up to the top, where the strict stress order takes the place of a price a metre."""
        before = (0.0, 0.0, 0.0)
        for stress in range(presets.STRESS_MAX + 1):
            now = prices(stress, exposure)
            assert now[0] < now[1] <= now[2] + 1e-9
            if stress < presets.STRESS_MAX:
                assert all(a <= b + 1e-9 for a, b in zip(before, now, strict=True))
            before = now

    def test_the_chart_and_the_ranking_use_the_same_figures(self) -> None:
        assert calm.LTS45_EXTRA_M == presets.LTS45_EXTRA_QUIET_M
        assert calm.LTS45_WORTH_WEIGHT == presets.LTS45_WORTH_WEIGHT


class TestTheScore:
    @pytest.mark.parametrize("rate", [0.0, 2.0])
    @pytest.mark.parametrize(
        "exposure", [DEFAULT, presets.EXPOSURE_NOT_IN_CONTROL, presets.EXPOSURE_TANDEM]
    )
    def test_lts_4_5_and_avoid_cost_the_extra_a_metre(self, exposure, rate) -> None:
        ctx = everyday(exposure=exposure, rate=rate)
        four = route("111441111", exposure=exposure)
        for tier, weight in ((HALF, (exposure.lts4 + exposure.avoid) / 2), ("5", exposure.avoid)):
            worse = route("111" + tier * 2 + "1111", exposure=exposure)
            calmness = rate * (weight - exposure.lts4)
            assert worse.score(ctx) - four.score(ctx) == pytest.approx(
                QUIET_COST * 200 * (EXTRA + calmness)
            )

    def test_there_is_no_charge_for_entering_it(self) -> None:
        ctx = everyday()
        one, two = route("111" + HALF * 2 + "11111"), route("111" + HALF + "11" + HALF + "111")
        assert one.score(ctx) == pytest.approx(two.score(ctx))

    @pytest.mark.parametrize("maxcalm", [False, True])
    def test_novice_is_priced_as_before(self, maxcalm) -> None:
        busy = read("111" + HALF * 2 + "15" + "111")
        novice = ctx_for(maxcalm=maxcalm, rate=0.0)
        assert refine.busy_extra_m(busy, novice) == 0
        assert busy.top_m == busy.lts4_m
        # A real 3.5 reads as its 4.5: not LTS 4.5's price either.
        assert read("11" + "3" * 4 + "11").top_extra_m == 0


class TestTheChoice:
    def test_of_a_4_and_a_4_5_road_the_shorter_no_longer_wins(self) -> None:
        ctx = everyday()
        # The router's own cost of a metre at Default's position, each level alike.
        cost = 14.34 * QUIET_COST
        short = route(HALF * 10, cost_s=1000 * cost)
        assert refine.better(route("4" * 13, cost_s=1300 * cost), short, ctx)
        assert not refine.better(route("4" * 14 + "1", cost_s=1410 * cost), short, ctx)

    def test_a_metre_saved_buys_its_price_in_riding(self) -> None:
        """200 m of LTS 4.5: 500 m by the midpoint weight, and 1,132 m for the price."""
        ctx = everyday()
        busy = route("1" * 10 + HALF * 2 + "1" * 10)
        assert refine.worth_it(busy, route("1" * (22 + 16)), ctx)
        assert not refine.worth_it(busy, route("1" * (22 + 17)), ctx)
        # Plain LTS 4 buys what it did: 400 m.
        plain = route("1" * 10 + "44" + "1" * 10)
        assert refine.worth_it(plain, route("1" * (22 + 4)), ctx)
        assert not refine.worth_it(plain, route("1" * (22 + 5)), ctx)

    def test_the_traffic_guard_counts_the_price_on_both_sides(self) -> None:
        """A way round LTS 4.5 may ride some LTS 3 in its place, up to the price."""
        busy = route("1" * 10 + HALF * 2 + "1" * 10)
        some, much = route("1" * 10 + "3" * 14), route("1" * 10 + "3" * 26)
        ctx = everyday(first_busy_extra_m=EXTRA * 200)
        assert not refine._busier(some, busy.rated_exposure_m, ctx)
        assert refine._busier(much, busy.rated_exposure_m, ctx)
        # And one that adds LTS 4.5 answers for it.
        assert refine._busier(busy, busy.rated_exposure_m, everyday())


class TestTheTopOfTheSlider:
    def test_lts_4_5_ranks_as_1_4_of_lts_4(self) -> None:
        ctx = ctx_for(DEFAULT)
        half = route("1" * 9 + HALF * 10 + "1" * 9)
        assert refine.calmer(route("1" * 5 + "4" * 13 + "1" * 10), half, ctx)
        assert not refine.calmer(route("1" * 5 + "4" * 14 + "1" * 9), half, ctx)
        # Avoid ranks no better than it.
        assert not refine.calmer(route("1" * 9 + "5" * 10 + "1" * 9), half, ctx)

    def test_a_metre_saved_buys_14_3(self) -> None:
        ctx = ctx_for(DEFAULT)
        busy = route("1" * 10 + HALF + "1" * 10)
        assert refine.better(route("1" * (21 + 14)), busy, ctx)
        assert not refine.better(route("1" * (21 + 15)), busy, ctx)

    def test_the_real_metres_are_not_inflated(self) -> None:
        busy = route("11" + "4" + HALF * 2 + "5" + "11")
        assert busy.lts4_m == refine.rated_lts4_m(busy) == busy.real_lts4_m == 400
        assert busy.top_m == pytest.approx(100 + 1.4 * 300)
        assert dedodge.avoided_m(route("1" * 8), busy) == pytest.approx(400)

    def test_the_lts_4_hold_lets_4_stand_in_for_4_5(self) -> None:
        tandem = presets.EXPOSURE_TANDEM
        ctx = ctx_for(tandem)
        first = refine.top_by_leg(route("11" + HALF * 10 + "11", exposure=tandem))
        assert not refine.more_lts4(route("1" + "4" * 13, exposure=tandem), first, ctx)
        assert refine.more_lts4(route("4" * 15, exposure=tandem), first, ctx)
        # Not the other way, though the metres are the same.
        four = refine.top_by_leg(route("1" + "4" * 10, exposure=tandem))
        assert refine.more_lts4(route("1" + HALF * 10, exposure=tandem), four, ctx)

    def test_a_long_sidewalk_weighed_as_avoid_still_counts_once(self) -> None:
        walk = read("1" + "4" * 10 + "1", DEFAULT, use="sidewalk")
        weighed = routing._sidewalks_as_avoid(walk)
        assert weighed.avoid_m == 1200 and weighed.top_m == pytest.approx(1200)


BUSY = "1" * 10 + HALF * 2 + "1" * 10
AROUND = "1" * 36


class TestTheAsk:
    def test_the_router_is_asked_once_round_it_and_the_way_round_is_taken(self, monkeypatch):
        world = World(
            monkeypatch, {"o": route(BUSY), "c": route(AROUND, cost_s=4400.0)}, [trip_of("c", 3.6)]
        )
        kept, info = refine.refine(trip_of("o", 2.2), everyday())
        assert kept["legs"][0]["shape"] == "c"
        assert info["off_lts45"] == {"stretches": 1, "asked": 1, "taken": True}
        lts45 = {round(BASE[0] + i * 1e-3, 6) for i in (10, 11)}
        assert {round(lon, 6) for lon, _lat in world.excluded(0)} == lts45
        assert len(world.requests) == 1

    def test_a_way_round_that_costs_more_than_the_price_is_not_taken(self, monkeypatch):
        dearer = 4000.0 + QUIET_COST * EXTRA * 200 + 10
        World(
            monkeypatch, {"o": route(BUSY), "c": route(AROUND, cost_s=dearer)}, [trip_of("c", 3.6)]
        )
        kept, info = refine.refine(trip_of("o", 2.2), everyday())
        assert kept["legs"][0]["shape"] == "o"
        assert info["off_lts45"]["taken"] is False

    def test_a_longer_lts_4_road_may_stand_in_for_it(self, monkeypatch) -> None:
        """The owner's case: 1 km of 4.5 left for 1.3 km of LTS 4."""
        half, four = "1" * 5 + HALF * 10 + "1" * 5, "1" * 5 + "4" * 13 + "1" * 5
        World(monkeypatch, {"o": route(half), "c": route(four, cost_s=5000.0)}, [trip_of("c", 2.3)])
        kept, info = refine.refine(trip_of("o", 2.0), everyday())
        assert kept["legs"][0]["shape"] == "c" and info["off_lts45"]["taken"] is True

    @pytest.mark.parametrize(("way_km", "kept_shape"), [(24.9, "c"), (25.1, "o")])
    def test_a_way_round_is_at_most_a_quarter_longer(self, monkeypatch, way_km, kept_shape) -> None:
        busy, calm_way = route("1" * 100 + HALF * 50 + "1" * 50), route("1" * round(way_km * 10))
        World(monkeypatch, {"o": busy, "c": calm_way}, [trip_of("c", way_km)] * 5)
        kept, info = refine.refine(trip_of("o", 20.0), everyday())
        assert kept["legs"][0]["shape"] == kept_shape
        assert bool(info["off_lts45"].get("too_long")) == (kept_shape == "o")

    def test_past_the_limit_the_price_buys_no_miles_anywhere(self) -> None:
        # Weighed by any step, not only the way-round asks.
        busy, near, far = route("1" * 100 + HALF * 100), route("1" * 249), route("1" * 251)
        ctx = everyday()
        refine.hold_lts45(ctx, busy)
        assert far.score(ctx) - near.score(ctx) > QUIET_COST * EXTRA * 9990
        assert refine.better(near, busy, ctx) and not refine.better(busy, near, ctx)
        assert not refine.better(far, busy, ctx)
        # Nor on a plan with no route to measure from yet: the shorter of the two is it.
        assert refine.better(near, busy, everyday())
        assert not refine.better(far, busy, everyday())

    def test_steps_do_not_add_up_past_the_limit(self) -> None:
        """Each within a quarter of the one before, and the last over half as long again."""
        first = route("1" * 160 + HALF * 40)
        second, third = route("1" * 228 + HALF * 20), route("1" * 308)
        ctx = everyday()
        refine.hold_lts45(ctx, first)
        assert refine.better(second, first, ctx)
        assert not refine.better(third, second, ctx)

    def test_a_long_route_with_no_4_5_still_wins_where_it_did(self) -> None:
        """Virginia Beach to Norfolk: long and clear of 4.5, it is not charged for the first's."""
        first, some = route("1" * 140 + HALF * 60), route("1" * 160 + HALF * 50)
        clear = route("1" * 255, cost_s=some.cost_s - 2000.0)
        ctx = everyday()
        refine.hold_lts45(ctx, first)
        assert some.score(ctx) < clear.score(ctx)
        assert refine.better(clear, some, ctx)

    def test_the_first_route_stays_the_one_measured_from(self) -> None:
        ctx = everyday()
        refine.hold_lts45(ctx, route("1" * 100))
        refine.hold_lts45(ctx, route("1" * 120))
        assert ctx.lts45_first.ridden_m == pytest.approx(10000.0)

    def test_a_way_round_past_it_is_as_busy_as_before(self) -> None:
        busy, far = route("1" * 80 + HALF * 20), route("1" * 25 + "3" * 100)
        ctx = everyday()
        refine.hold_lts45(ctx, busy)
        ctx.first_busy_extra_m = refine.busy_extra_m(busy, ctx)
        plain = refine._busier(far, busy.rated_exposure_m, everyday())
        assert refine._busier(route("1" * 26 + "3" * 100), busy.rated_exposure_m, ctx) == plain

    def test_a_credited_length_does_not_move_the_limit(self) -> None:
        busy, far = route("1" * 150 + HALF * 50), route("1" * 290)
        far = dataclasses.replace(far, length_m=24500.0)
        ctx = everyday()
        refine.hold_lts45(ctx, busy)
        assert far.ridden_m == pytest.approx(29000.0)
        assert refine.stress_saved_m(busy, far, ctx) < refine.stress_saved_m(
            busy, route("1" * 245), ctx
        )

    def test_past_the_limit_4_5_has_no_price_left_to_save(self, monkeypatch) -> None:
        """The guard measured from a 20 km route, and the search starts past its limit."""
        start = route("1" * 240 + HALF * 20)
        for price, kept_shape in ((True, "o"), (False, "c")):
            ctx = everyday()
            refine.hold_lts45(ctx, route("1" * 195 + HALF * 5) if price else start)
            clean = route("1" * (380 if price else 320))
            World(monkeypatch, {"o": start, "c": clean}, [trip_of("c", clean.length_m / 1000)] * 5)
            kept, _info = refine.refine(trip_of("o", 26.0), ctx)
            assert kept["legs"][0]["shape"] == kept_shape
        assert not refine.better(route("1" * 380), start, _measured_from("1" * 195 + HALF * 5))

    def test_a_route_the_price_brought_in_lets_in_none_past_the_limit(self) -> None:
        first, second = route("1" * 160 + HALF * 40), route("1" * 207 + "4" * 42)
        third = route("1" * 330)
        ctx = everyday()
        refine.hold_lts45(ctx, first)
        assert refine.better(second, first, ctx)
        assert not refine.better(third, first, ctx)
        assert not refine.better(third, second, ctx)

    def test_one_past_the_limit_must_beat_the_first_route_too(self) -> None:
        """It beats the second, which only the price put in the first's place, but not the first:
        in the search (`refine.better`) and in the direct guard alike."""

        def ridden(quiet: int, busy: str = ""):
            cost = (quiet + 14.34 * len(busy)) * 100 * QUIET_COST
            return route("1" * quiet + busy, cost_s=cost)

        first, second, third = ridden(100, HALF * 20), ridden(126, "4" * 18), ridden(172)
        ctx = everyday()
        refine.hold_lts45(ctx, first)
        assert refine.past_lts45_limit(third, ctx) and not refine.past_lts45_limit(second, ctx)
        assert refine.better(second, first, ctx)
        assert not refine.better(third, first, ctx)
        assert not refine.better(third, second, ctx)
        first, second = route("1" * 100 + HALF * 20), route("1" * 100 + "4" * 30)
        third, ctx = route("1" * 208), _measured_from("1" * 100 + HALF * 20)
        assert routing._guard_verdict(first, third, ctx) == "not_worth"
        assert routing._guard_verdict(second, third, ctx) == "not_worth"

    def test_a_short_route_may_add_a_mile(self) -> None:
        assert refine.lts45_detour_limit_m(3000.0) == pytest.approx(3000.0 + 1609.344)
        assert refine.lts45_detour_limit_m(20000.0) == pytest.approx(25000.0)

    @pytest.mark.parametrize(("added_s", "kept_shape"), [(50.0, "c"), (70.0, "o")])
    def test_direct_keeps_its_time_limit(self, monkeypatch, added_s, kept_shape) -> None:
        slow, quick = route(BUSY), route(AROUND)
        slow.time_s, quick.time_s = 600.0, 600.0 + added_s
        World(monkeypatch, {"o": slow, "c": quick}, [trip_of("c", 3.6)])
        kept, _info = refine.refine(trip_of("o", 2.2), everyday(time_first=True))
        assert kept["legs"][0]["shape"] == kept_shape

    @pytest.mark.parametrize("busy", ["44", "55"])
    def test_a_route_that_rides_none_asks_nothing(self, monkeypatch, busy) -> None:
        world = World(monkeypatch, {"o": route("1" * 10 + busy + "1" * 10)}, [])
        kept, info = refine.refine(trip_of("o", 2.2), everyday())
        assert kept["legs"][0]["shape"] == "o"
        assert world.requests == [] and "off_lts45" not in info

    def test_a_crossing_of_it_asks_nothing(self, monkeypatch) -> None:
        crossed = route("1" * 10 + HALF + "1" * 10)
        crossed.pieces[10] = dataclasses.replace(crossed.pieces[10], metres=30.0)
        world = World(monkeypatch, {"o": crossed}, [])
        refine.refine(trip_of("o", 2.0), everyday())
        assert world.requests == []

    def test_novice_and_the_calm_rounds_ask_nothing_more(self, monkeypatch) -> None:
        World(monkeypatch, {"o": read(BUSY), "c": read(AROUND)}, [trip_of("c", 3.6)] * 5)
        assert "off_lts45" not in refine.refine(trip_of("o", 2.2), ctx_for())[1]
        World(monkeypatch, {"o": route(BUSY), "c": route(AROUND)}, [trip_of("c", 3.6)] * 5)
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
            [trip_of("c", 3.6)] * 5,
        )
        ctx = everyday(red_detour_s=1000.0)
        assert refine.refine(trip_of("o", 2.2), ctx)[0]["legs"][0]["shape"] == "o"


class TestTheChart:
    ROAD = calm.Road(road_class="primary", lanes=calm.GRADED_LANES, density=20)

    @pytest.mark.parametrize("road", [None, ROAD])
    def test_a_metre_of_4_5_and_of_avoid_shows_the_extra(self, road) -> None:
        now = calm.Pricing(use_roads=0.1)
        novice = dataclasses.replace(now, lts45_extra=False)
        for tier, half, extra in ((4, False, 0.0), (4, True, EXTRA), (5, False, EXTRA)):
            got = calm.road_multiplier(tier, None, road, now, half)[0]
            assert got - calm.road_multiplier(tier, None, road, novice, half)[0] == (
                pytest.approx(extra)
            )

    def test_only_avoid_has_an_entry_mark(self) -> None:
        spans = [
            {"from_m": 0, "to_m": 1000, "tier": 1, "facility": "none"},
            {"from_m": 1000, "to_m": 1500, "tier": 4, "half": True, "facility": "none"},
            {"from_m": 1500, "to_m": 3000, "tier": 1, "facility": "none"},
        ]
        assert calm.score(spans, [], calm.Pricing(use_roads=0.1), [1000.0])["points"] == []

    def test_a_phones_way_back_prices_it_above_lts_4_but_for_novice_and_mass_ride(self) -> None:
        # The index is twice the level: 8 is LTS 4, 9 is 4.5.
        everyday_at = offline_network.level_factors("default", 70)
        assert everyday_at[9] - everyday_at[8] == pytest.approx(EXTRA, abs=0.01)
        novice = offline_network.level_factors("novice", 70)
        assert novice[9] == novice[8]
        mass = offline_network.level_factors("mass-ride")
        assert mass[9] < mass[8] + 0.1
