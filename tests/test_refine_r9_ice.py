"""Round 9, group R (the r8 panel of 2026-12-11: ice, snow and descents). What round 8's
prices left unpriced:

- Novice, Tenleytown to Georgetown at "likely", rode 1.19 mi more for 3,354 m more snowed
  trail and a descent at 8% on it: the trail's snow was waived against an LTS 2 street that a
  ride reading every road a level up calls "busier", and at the top of the slider the ice a
  longer route adds was sold as miles at a fifth of its price.
- Road Bike, Kensington to Chevy Chase Circle at "expected": once a snow round had moved the
  plan off the trail, any way round its descents was "busier" than the trail route.
- Fast and Road Bike: the snow trail round's one way round came back on the arterial, or on
  the rest of the snowed trail, and nothing else was asked."""

from __future__ import annotations

import dataclasses

import pytest
from test_refine import World, analysis, context, event, trip_of

from core import presets, refine, routing
from routemaker import ice_spots


def as_read_by(read: refine.Analysis, real: str, shift: int = 1) -> refine.Analysis:
    """`read` (its tiers as the ride reads them) on a ride that reads every road `shift`
    levels up: `real` is each 100 m piece's rated level."""
    return dataclasses.replace(read, real_classes=[(tier, "none") for tier in real], shift=shift)


def novice(maxcalm: bool = True) -> refine.Context:
    ctx = context(maxcalm=maxcalm)
    ctx.exposure = presets.EXPOSURE_NOVICE
    ctx.ice = 1.0
    return ctx


class TestSnowIsNotWaivedAgainstAStreetOnlyTheShiftCallsBusier:
    """Novice 1: Woodley Road is LTS 2, which Novice reads as LTS 3, so the trail's snow was
    waived against it (`snow_waived_m`) and the snow price could never move a Novice onto, or
    keep one on, a quiet street."""

    def trail(self) -> refine.Analysis:
        # 4 km of trail under snow (rated LTS 1, read as LTS 2).
        read = dataclasses.replace(
            analysis("t", "2" * 40, events=[]), ice_m=1600.0, snow_m=1600.0, snow_path_m=4000.0
        )
        return as_read_by(read, "1" * 40)

    def test_an_lts2_street_waives_none_of_the_trails_snow(self) -> None:
        # Half of it on streets rated LTS 2, which the ride reads as LTS 3.
        street = as_read_by(analysis("s", "2" * 20 + "3" * 20, events=[]), "1" * 20 + "2" * 20)
        ctx = novice()
        assert refine.busier_than(street, self.trail(), ctx)
        assert refine.real_stress_m(street) == refine.real_stress_m(self.trail()) == 0.0
        assert refine.snow_waived_m(self.trail(), street, ctx) == 0.0

    def test_a_street_really_busier_still_waives_it(self) -> None:
        # The round-3 retest's case: the way off the trail rides rated LTS 3.
        street = as_read_by(analysis("s", "2" * 20 + "4" * 20, events=[]), "1" * 20 + "3" * 20)
        ctx = novice()
        assert refine.real_stress_m(street) == 2000.0
        assert refine.snow_waived_m(self.trail(), street, ctx) == 1600.0
        # A little really busier waives a little: 100 m of rated LTS 3 at the worth ratio.
        little = as_read_by(analysis("s", "2" * 39 + "4", events=[]), "1" * 39 + "3")
        assert refine.snow_waived_m(self.trail(), little, ctx) == pytest.approx(
            100.0 * refine.WORTH_DEFAULT
        )

    def test_a_ride_with_no_shift_is_as_it_was(self) -> None:
        street = analysis("s", "1" * 20 + "3" * 20, events=[])
        trail = dataclasses.replace(
            analysis("t", events=[]), ice_m=1600.0, snow_m=1600.0, snow_path_m=4000.0
        )
        ctx = context()
        ctx.ice = 1.0
        assert refine.snow_waived_m(trail, street, ctx) == 1600.0

    def test_the_real_stress_counts_half_steps_and_junctions_as_the_map_draws_them(self) -> None:
        read = analysis("r", "1345", events=[event(100.0, 3300.0), event(200.0, 1600.0)])
        feet = refine.model.FEET_PER_METRE
        assert refine.real_stress_m(read) == pytest.approx(
            100.0 * (1 + 2 + 3) + 2 * 3300.0 / feet + 1600.0 / feet
        )


class TestAtTheTopAddedIceIsBoughtOneForOne:
    """Novice 1 again: at the top of the slider a longer route's ice price was divided by the
    worth ratio with its miles, so a metre of LTS 3 saved bought five flat metres' worth of
    icy descent. It buys one (`worth_it`'s `ice_at_par`, from `better`)."""

    def routes(self, ice_m: float, pieces: int = 50):
        # The route kept: 4 km, 1 km of it LTS 3. The candidate: none, and more ice.
        best = analysis("b", "1" * 30 + "3" * 10, events=[])
        read = dataclasses.replace(analysis("r", "1" * pieces, events=[]), ice_m=ice_m)
        return best, read

    def test_a_longer_calmer_route_must_save_the_ice_it_adds_metre_for_metre(self) -> None:
        ctx = context(maxcalm=True)
        ctx.ice = 1.0
        # 1,000 m of LTS 3 saved; 1,000 m longer (200 m at the ratio of 5) and 900 m of ice.
        best, read = self.routes(900.0)
        assert refine.calmer(read, best, ctx)
        assert refine.worth_it(best, read, ctx)  # as miles: (1,000 + 900) / 5 = 380
        assert not refine.worth_it(best, read, ctx, ice_at_par=True)  # 900 + 200 = 1,100
        assert not refine.better(read, best, ctx)
        # 700 m of ice is paid for: 700 + 200.
        best, read = self.routes(700.0)
        assert refine.better(read, best, ctx)

    def test_a_routers_alternative_refused_for_it_says_so(self) -> None:
        # `alternates.refused[].why` (#1661): `ice_price`, not the ranking's `score`.
        ctx = context(maxcalm=True)
        ctx.ice = 1.0
        best, read = self.routes(900.0)
        assert refine.ice_price_refused(read, best, ctx)
        assert refine.alternate_refusal(read, best, ctx) == "ice_price"
        # Paid for, it is not refused; no calmer, or below the top, it is the score's.
        best, paid = self.routes(700.0)
        assert not refine.ice_price_refused(paid, best, ctx)
        assert refine.alternate_refusal(best, read, ctx) == "score"
        below = context(rate=5.0)
        below.ice = 1.0
        assert refine.alternate_refusal(read, best, below) == "score"
        dry = context(maxcalm=True)
        assert not refine.ice_price_refused(read, best, dry)

    def test_ice_taken_off_and_a_dry_plan_are_as_they_were(self) -> None:
        ctx = context(maxcalm=True)
        ctx.ice = 1.0
        best, read = self.routes(0.0)
        icy = dataclasses.replace(best, ice_m=900.0)
        assert refine.ice_added_m(icy, read, ctx) == -900.0
        assert refine.worth_it(icy, read, ctx, ice_at_par=True) == refine.worth_it(icy, read, ctx)
        assert refine.better(read, icy, ctx)

    def test_a_shorter_calmer_route_keeps_its_miles_credit_at_the_ratio(self) -> None:
        ctx = context(maxcalm=True)
        ctx.ice, ctx.ice_hold_steep = 1.0, True
        # 500 m shorter (100 m at the ratio) with more very steep descent on ice.
        best, read = self.routes(1000.0, pieces=35)
        read = dataclasses.replace(read, very_steep_m=100.0)
        assert refine.ice_steeper(read, best, ctx)
        assert refine.better(read, best, ctx)  # 1,000 - 100 = 900 against 1,000 saved
        read = dataclasses.replace(read, ice_m=1200.0)
        assert not refine.better(read, best, ctx)  # 1,200 - 100 = 1,100

    def test_below_the_top_the_score_decides_as_before(self) -> None:
        ctx = context(rate=5.0)
        ctx.ice = 1.0
        best, read = self.routes(900.0)
        read = dataclasses.replace(read, cost_s=best.cost_s)
        # The score counts the ice once, at the quiet cost; the worth rule sells it as miles.
        assert refine.better(read, best, ctx)

    def test_the_waived_snow_is_not_charged(self) -> None:
        # Against a really busier street the trail's snow is not ice added (`snow_waived_m`).
        ctx = context(maxcalm=True)
        ctx.ice = 1.0
        street = analysis("s", "1" * 30 + "3" * 10, events=[])
        trail = dataclasses.replace(
            analysis("t", "1" * 50, events=[]), ice_m=900.0, snow_m=900.0, snow_path_m=5000.0
        )
        assert refine.ice_added_m(street, trail, ctx) == 0.0
        assert refine.better(trail, street, ctx)


class TestAtTheTopARedTakenOffStillBuysItsPriceInIce:
    """The review of PR #1666: with all the added ice at par, a red junction taken off bought
    25 minutes of miles at the top of the slider (Stephen, 2026-12-11) but only its junction
    cost in ice price, less than the same red buys at 80. The ice up to the red's price stays
    with the miles; only what is past it is one for one."""

    def routes(self, ice_m: float, added_m: float = 1000.0):
        best = analysis("b", events=[event(2000.0, 3300.0)])
        read = dataclasses.replace(analysis("r", events=[]), ice_m=ice_m)
        read.length_m = best.length_m + added_m
        return best, read

    def top(self, target_m=None) -> refine.Context:
        ctx = context(maxcalm=True, target_m=target_m)
        ctx.ice, ctx.red_detour_s = 1.0, refine.red_detour_s_for(presets.STRESS_MAX)
        return ctx

    def test_ice_under_the_reds_price_is_bought_with_the_miles(self) -> None:
        ctx = self.top()
        price_m = 1500.0 * refine.QUIET_COST_FACTOR / ctx.quiet_cost
        counted = 2 * 3300.0 / refine.model.FEET_PER_METRE
        # The case the change is for: more ice than the junction's own cost, under its price.
        best, read = self.routes(3000.0)
        assert counted < 3000.0 < price_m
        assert refine.red_price_m(best, read, ctx) == pytest.approx(price_m)
        assert refine.worth_it(best, read, ctx, ice_at_par=True)
        assert refine.better(read, best, ctx)
        # All of the price in ice and miles together, and no more than the red's saving.
        best, read = self.routes(price_m - 1000.0)
        assert refine.better(read, best, ctx)

    def test_ice_past_the_reds_price_is_one_for_one(self) -> None:
        ctx = self.top()
        price_m = 1500.0 * refine.QUIET_COST_FACTOR / ctx.quiet_cost
        counted = 2 * 3300.0 / refine.model.FEET_PER_METRE
        # The red's saving (its cost at the LTS 4 weight, more than a fifth of its price
        # here) less the price's ice and the miles at the ratio: what is left buys ice at par.
        left = counted - (price_m + 1000.0) / refine.WORTH_DEFAULT
        best, read = self.routes(price_m + left - 10.0)
        assert refine.better(read, best, ctx)
        best, read = self.routes(price_m + left + 10.0)
        assert not refine.better(read, best, ctx)

    def test_the_top_sells_a_red_no_less_ice_than_80_does(self) -> None:
        best, read = self.routes(3000.0)
        at_80 = context()
        at_80.ice = 1.0
        at_80.red_detour_s = refine.red_detour_s_for(presets.STRESS_TODAYS_TOP)
        assert refine.worth_it(best, read, at_80)
        assert refine.worth_it(best, read, self.top(), ice_at_par=True)

    def test_no_red_taken_off_and_no_price_on_the_plan_are_all_at_par(self) -> None:
        # No red on either route: Novice 1's case is as the PR left it.
        ctx = self.top()
        best = analysis("b", "1" * 30 + "3" * 10, events=[])
        read = dataclasses.replace(analysis("r", "1" * 50, events=[]), ice_m=900.0)
        assert refine.red_price_m(best, read, ctx) == 0.0
        assert not refine.better(read, best, ctx)
        # A context with no slider position has no red price to buy ice with.
        best, read = self.routes(3000.0)
        ctx.red_detour_s = None
        assert not refine.worth_it(best, read, ctx, ice_at_par=True)

    def test_with_a_target_the_ice_a_red_pays_for_is_still_charged(self) -> None:
        # Up to the target the miles are charged by length; the red's ice at the ratio.
        best, read = self.routes(3000.0, added_m=0.0)
        ctx = self.top(target_m=10_000.0)
        assert refine.worth_it(best, read, ctx, ice_at_par=True)  # 3,000 / 5 against 2,012
        price_m = 1500.0 * refine.QUIET_COST_FACTOR / ctx.quiet_cost
        best, read = self.routes(price_m + 1000.0, added_m=0.0)
        assert not refine.worth_it(best, read, ctx, ice_at_par=True)  # 1,000 + 1,320


class TestDirtUnderSnowIsNotBoughtByARedAtItsRidingPrice:
    """Trailmaxxing, new 1, left as it is, and pinned so it is not changed by accident:
    Bethesda to Georgetown at "expected" keeps the red join onto Water Street NW because
    `snow_dirt_unpaid` counts that red at its junction cost (1,463 m) against the 860 m of
    towpath's snow (344 s, 1,720 m). Counted at #1660's riding price (1,500 s, 7,500 m, or
    1,095 s at Default) the red would buy the dirt back, on Trailmaxxing and on Default
    alike: the 860 m of snowed towpath by a flight of steps that round 8 took off both plans
    (the r7 panel, C, Default 2). One fix is not traded back for the other."""

    def test_the_towpath_stays_off_the_plan_at_the_calm_end(self) -> None:
        paved = analysis("p", events=[event(2000.0, 4800.0)])
        dirt = dataclasses.replace(
            analysis("d", "1" * 42, events=[]), unpaved_m=860.0, snow_m=1720.0,
            snow_unpaved_m=1720.0, ice_m=1720.0,
        )  # fmt: skip
        for stress in (presets.STRESS_MAX, presets.STRESS_DEFAULT_AT):
            ctx = context(maxcalm=stress == presets.STRESS_MAX)
            ctx.ice, ctx.red_detour_s = 2.0, refine.red_detour_s_for(stress)
            assert refine.red_count(paved) == 1 and paved.red_m < dirt.snow_unpaved_m
            assert refine.snow_dirt_unpaid(dirt, paved, ctx)
            assert not refine.better(dirt, paved, ctx)


class TestAWayRoundIsHeldToTheFirstRoutesSnow:
    """Road Bike, new 2: the snow trail round moved Kensington to Chevy Chase Circle off 2,341 m
    of Rock Creek Trail, and the ice round's way round the 10% and 8% descents on the streets
    was then refused as busier than the trail route, with no snow left on `best` to pay."""

    def road_tires(self) -> refine.Context:
        ctx = context()
        ctx.ice = 2.0
        ctx.snow_path_exposure = presets.snow_path_exposure(presets.ROAD_BIKE)
        return ctx

    def routes(self):
        trail = dataclasses.replace(
            analysis("t", events=[]), ice_m=1600.0, snow_m=1600.0, snow_path_m=4000.0
        )
        street = analysis("s", "3" * 30 + "1" * 10, events=[])
        round_the_descents = analysis("r", "1" * 10 + "3" * 32, events=[])
        return trail, street, round_the_descents

    def test_the_snow_the_first_route_had_still_pays_after_the_plan_left_it(self) -> None:
        trail, street, later = self.routes()
        ctx = self.road_tires()
        ctx.first_snow_m = refine.snow_exposure_m(trail, ctx)
        assert ctx.first_snow_m == 4000.0
        assert refine.snow_buys_busier(later, street, trail.rated_exposure_m, ctx)
        assert not refine.ice_busier(later, street, trail.rated_exposure_m, ctx)
        # Not past what that snow pays for, and LTS 4 is not bought metre for metre.
        arterial = analysis("a", "4" * 40, events=[])
        assert refine.ice_busier(arterial, street, trail.rated_exposure_m, ctx)

    def test_with_no_snow_on_the_first_route_it_is_the_plain_guard(self) -> None:
        trail, street, later = self.routes()
        ctx = self.road_tires()
        assert refine.ice_busier(later, street, trail.rated_exposure_m, ctx)
        # Nor on a dry plan, whatever the context still carries.
        ctx.first_snow_m, ctx.ice = 4000.0, 0.0
        assert refine.ice_busier(later, street, trail.rated_exposure_m, ctx)

    def test_the_search_and_the_ice_pass_remember_the_first_routes_snow(self, monkeypatch) -> None:
        trail, _street, _later = self.routes()
        trail = dataclasses.replace(trail, ice_found=[ice_spots.Spot(ice_spots.TRAIL, 0.0, 4000.0)])
        World(monkeypatch, {"t": trail}, [])
        for name in ("_router_alternates", "_search", "_ice_rounds", "_ice_router"):
            monkeypatch.setattr(refine, name, lambda trip, best, *_a, **_k: (best, trip))
        monkeypatch.setattr(refine, "_ice_pool", lambda trip, best, *_a: (best, trip))
        for plan in (refine.refine, refine.refine_ice):
            ctx = self.road_tires()
            plan(trip_of("t", 4.0), ctx)
            assert ctx.first_snow_m == 4000.0, plan.__name__


class TestTheSnowTrailRoundAsksOnceMore:
    """Fast, new 1, and Road Bike 1: the one way round a snowed trail came back on the arterial
    (Tenleytown to Georgetown: Wisconsin Avenue, 3,799 m of LTS 4) or on the rest of the trail
    (Georgetown to Great Falls: 11,194 m of 19,114 m). Where that way round is refused, the
    round asks once more without its own snowed runs and LTS 4 runs (`_ice_trail_again`)."""

    def plan(self, monkeypatch, first, second, routes=None, late_after_first=False):
        run = ice_spots.Spot(ice_spots.TRAIL, 500.0, 3500.0)
        trail = dataclasses.replace(
            analysis("o", events=[]), ice_found=[run], ice_m=1400.0, snow_m=1400.0,
            snow_path_m=3000.0,
        )  # fmt: skip
        world = World(
            monkeypatch,
            {"o": trail, "a": first, "s": second},
            routes if routes is not None else [trip_of("a", 4.0), trip_of("s", 4.2)],
        )
        ctx = context()
        ctx.ice = 1.0
        ctx.snow_path_exposure = presets.snow_path_exposure(presets.FAST)
        ctx.first_snow_m = refine.snow_exposure_m(trail, ctx)
        info: dict = {}
        if late_after_first:
            # Once the router has answered, under a round's least time is left of the 30 s.
            start = routing.clock()
            late = 30.0 - refine.REFINE_ROUND_MIN_S + 1.0
            monkeypatch.setattr(routing, "clock", lambda: start + (late if world.requests else 0))
        _best, trip = refine._ice_rounds(
            trip_of("o", 4.0), trail, trail.rated_exposure_m, routing.clock() + 30, ctx, info,
            rounds=0,
        )  # fmt: skip
        return world, ctx, trip, info["snow_trail_round"]

    def arterial(self) -> refine.Analysis:
        # 3 km of LTS 4: 6 km of exposure against the snowed trail's 3 km.
        # On other streets than the trail's line (`shift`), as a way round is.
        return dataclasses.replace(
            analysis("a", "1" * 5 + "4" * 30 + "1" * 5, events=[], shift=100), ice_m=0.0
        )

    def street(self, cost_s: float = 1000.0) -> refine.Analysis:
        return dataclasses.replace(
            analysis("s", "1" * 12 + "3" * 30, cost_s=cost_s, events=[]), ice_m=0.0
        )

    def test_off_the_arterial_the_first_ask_came_back_on(self, monkeypatch) -> None:
        arterial = self.arterial()
        world, ctx, trip, said = self.plan(monkeypatch, arterial, self.street())
        assert trip["legs"][0]["shape"] == "s" and len(world.requests) == 2
        first, both = world.excluded(0), world.excluded(1)
        more = both[len(first) :]
        # The second ask keeps the trail out and leaves out the arterial's LTS 4 run too.
        assert both[: len(first)] == first and len(more) > 20
        assert more == refine.busy_run_points(arterial)
        on_lts4 = {(m[1], m[2]) for m in refine._marks(arterial) if 500.0 <= m[0] <= 3500.0}
        assert set(more) <= on_lts4
        assert ctx.kept_excludes == both
        assert (said["taken"], said["refused"]) == (True, None)
        assert said["candidate"]["exposure_m"] == 3000 and said["points"] == len(first)
        # The trail's snow is waived against a route that much busier: no lower ice price.
        assert said["first"]["refused"] == "ice"
        assert said["first"]["candidate"]["exposure_m"] == 6000
        again = said["again"]
        assert (again["asked"], again["taken"], again["points"]) == (True, True, len(more))

    def test_off_the_snowed_trail_the_first_way_round_still_rode(self, monkeypatch) -> None:
        # The first way round is longer and rides another 2 km of snowed trail: no lower
        # ice price. The second ask leaves that run out as well.
        run = ice_spots.Spot(ice_spots.TRAIL, 1000.0, 3000.0)
        hop = dataclasses.replace(
            analysis("a", "1" * 45, events=[], shift=100), ice_found=[run], ice_m=1500.0,
            snow_m=1500.0,
            snow_path_m=2000.0,
        )  # fmt: skip
        world, _ctx, trip, said = self.plan(monkeypatch, hop, self.street())
        assert trip["legs"][0]["shape"] == "s" and said["first"]["refused"] == "ice"
        more = world.excluded(1)[len(world.excluded(0)) :]
        on_run = {(m[1], m[2]) for m in refine._marks(hop) if 1000.0 <= m[0] <= 3000.0}
        assert more and set(more) <= on_run

    def test_a_second_way_round_that_is_no_better_keeps_the_trail_and_says_both(
        self, monkeypatch
    ) -> None:
        world, ctx, trip, said = self.plan(monkeypatch, self.arterial(), self.street(9000.0))
        assert trip["legs"][0]["shape"] == "o" and ctx.kept_excludes == []
        assert (said["taken"], said["refused"]) == (False, "ice")
        assert said["again"]["refused"] == "score" and "first" not in said
        assert said["again"]["candidate"]["exposure_m"] == 3000
        assert len(world.requests) == 2

    def test_a_short_stretch_of_lts4_is_a_link_not_a_run_to_leave_out(self) -> None:
        # 300 m of LTS 4 (under the quarter mile) and a 400 m run: only the run's points,
        # clear of the route's ends.
        read = analysis("a", "1" * 8 + "444" + "1" * 9 + "4444" + "1" * 16, events=[])
        points = refine.busy_run_points(read)
        on_run = [(p.lon, p.lat) for p in read.pieces[20:24]]
        assert points == on_run
        at_an_end = analysis("e", "4" * 10 + "1" * 30, events=[])
        assert refine.busy_run_points(at_an_end) == [(p.lon, p.lat) for p in at_an_end.pieces[5:10]]
        assert refine.busy_run_points(analysis("c", events=[])) == []

    def test_nothing_more_is_asked_where_the_first_way_round_has_nothing_to_leave(
        self, monkeypatch
    ) -> None:
        # A street route that only scores worse: no snowed run and no LTS 4 on it.
        world, _ctx, trip, said = self.plan(
            monkeypatch, self.street(9000.0), self.street(), [trip_of("a", 4.2)]
        )
        assert trip["legs"][0]["shape"] == "o" and len(world.requests) == 1
        assert said["refused"] == "score" and "again" not in said

    def test_a_router_with_no_second_route_keeps_the_trail(self, monkeypatch) -> None:
        world, _ctx, trip, said = self.plan(
            monkeypatch, self.arterial(), self.street(),
            [trip_of("a", 4.0), routing.RouterRefused(400, 442, "no route")],
        )  # fmt: skip
        assert trip["legs"][0]["shape"] == "o" and len(world.requests) == 2
        assert said["again"]["refused"] == "no_route" and said["refused"] == "ice"

    def test_out_of_time_after_the_first_ask_nothing_more_is_asked(self, monkeypatch) -> None:
        world, _ctx, trip, said = self.plan(
            monkeypatch, self.arterial(), self.street(), late_after_first=True
        )
        assert trip["legs"][0]["shape"] == "o" and len(world.requests) == 1
        assert said["refused"] == "ice" and "again" not in said
