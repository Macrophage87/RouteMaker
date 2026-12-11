"""Round 10, group W (the r9 panel of 2026-12-11: snow and ice on the narrow-tire rides).

Group Ride, Rockville to Poolesville at "likely", was back on 2,083 m of unbroken LTS 4. On a
narrow-tire ride the snowed trail and side path a calmer route rides count as exposure, and
that exposure came off all the stress the route saves before its snow was waived
(`refine.snow_waived_m`), the real LTS 4 it stays off included. It now comes off the LTS 3
part of the saving only."""

from __future__ import annotations

import dataclasses

import pytest
from test_refine import analysis, context, event

from core import presets, refine


def road_tires(ride: str = "group-ride") -> refine.Context:
    ctx = context()
    ctx.ice = 1.0
    ctx.snow_scale = presets.snow_scale(ride)
    ctx.snow_path_exposure = presets.snow_path_exposure(ride)
    return ctx


def trail() -> refine.Analysis:
    # 4 km of trail under snow, priced at 1,600 m of flat riding.
    return dataclasses.replace(
        analysis("t", events=[]), ice_m=1600.0, snow_m=1600.0, snow_path_m=4000.0
    )


def street(tiers: str, **more) -> refine.Analysis:
    return dataclasses.replace(analysis("s", tiers, events=[]), ice_m=0.0, snow_m=0.0, **more)


class TestTheSnowedPathComesOffTheLts3SavingOnly:
    def test_real_lts4_saved_still_waives_the_snow(self) -> None:
        # 2 km of LTS 3 and 1.5 km of LTS 4: 5,000 m of stress, 3,000 of it LTS 4. Before
        # round 10 the trail's 4,000 m of snowed path came off all of it: 1,000 m waived.
        busy = street("3" * 20 + "4" * 15 + "1" * 5)
        ctx = road_tires()
        assert refine.busier_than(busy, trail(), ctx)
        assert refine.stress_saved_m(busy, trail(), ctx) == 5000.0
        assert refine.real_top_saved_m(busy, trail()) == 3000.0
        assert refine.snow_waived_m(trail(), busy, ctx) == 1600.0
        # So the arterial is no way round the trail's snow, and the snow is not miles the
        # trail route must pay to stay off it.
        assert not refine.ice_way_ok(busy, trail(), ctx)
        assert refine.ice_added_m(busy, trail(), ctx) == 0.0

    def test_the_lts4_part_waives_no_more_than_it_is(self) -> None:
        # 4 km of LTS 3 and 300 m of LTS 4: 600 m of real saving, and 4,000 m of LTS 3 that
        # the trail's 4,000 m of snowed path cancels.
        busy = street("3" * 40 + "4" * 3)
        ctx = road_tires()
        assert refine.busier_than(busy, trail(), ctx)
        assert refine.snow_waived_m(trail(), busy, ctx) == pytest.approx(600.0)

    def test_an_lts3_street_is_as_it_was(self) -> None:
        # The review of PR #1655, unchanged: a street 100 m busier than the snowed trail
        # waives 100 m of its snow, and a plowed LTS 3 street as long as the trail none.
        ctx = road_tires()
        assert refine.snow_waived_m(trail(), street("3" * 41), ctx) == pytest.approx(100.0)
        assert refine.snow_waived_m(trail(), street("3" * 40), ctx) == 0.0

    def test_a_red_junction_is_real_and_a_half_step_is_not(self) -> None:
        ctx = road_tires()
        # Snow priced at 4,000 m, so the bound is the saving and not the snow.
        deep = dataclasses.replace(trail(), ice_m=4000.0, snow_m=4000.0)
        # A red junction counts in the top figure at its cost, as LTS 4 does.
        red = dataclasses.replace(
            analysis("s", "3" * 45, events=[event(500.0, 3300.0)]), ice_m=0.0, snow_m=0.0
        )
        cost_m = refine.real_top_saved_m(red, deep)
        assert cost_m > 0.0
        assert refine.snow_waived_m(deep, red, ctx) == pytest.approx(cost_m + 500.0)
        # LTS 3.5 metres sit in the top figure at half; they are not real LTS 4
        # (`stress_saved_m`), so the snowed path still comes off them.
        halves = street("3" * 45, lts4_m=1000.0, half35_m=1000.0)
        assert refine.real_top_saved_m(halves, deep) == 0.0
        assert refine.snow_waived_m(deep, halves, ctx) == pytest.approx(
            refine.stress_saved_m(halves, deep, ctx) - 4000.0
        )

    def test_a_calm_type_and_a_dry_plan_are_as_they_were(self) -> None:
        busy = street("3" * 20 + "4" * 15 + "1" * 5)
        calm = context()
        calm.ice = 1.0
        assert refine.snow_waived_m(trail(), busy, calm) == 1600.0
        dry = road_tires()
        dry.ice = 0.0
        assert refine.snow_path_exposure_m(trail(), dry) == 0.0

    def test_the_worth_rule_charges_the_trail_route_no_snow_against_the_arterial(self) -> None:
        # The guard's question: is the longer, calmer route worth its miles over the busy
        # one? 500 m longer and its snow priced at 1,600 m; it saves 5,000 m of stress, 3,000
        # of it LTS 4. With the snow waived only by what is left of the saving after the
        # snowed path (1,000 m), the charge was 500 + 600 m: still worth it here, so the
        # test is on the figure the rule reads.
        busy = street("3" * 20 + "4" * 15)
        longer = dataclasses.replace(trail(), length_m=4000.0)
        ctx = road_tires()
        assert refine.charged_m(longer, ctx) - refine.charged_m(busy, ctx) == pytest.approx(
            500.0 + 1600.0
        )
        assert refine.ice_added_m(busy, longer, ctx) == 0.0
        assert refine.worth_it(busy, longer, ctx)


class TestASnowRoundRefusedOnTheScoreSaysWhichPart:
    """Road Bike, Georgetown to Great Falls on snow: two ways round 17.8 km of snowed trail
    were refused "score" and the answer could not say whether the ranking's own score or the
    worth rule behind it had refused them (`refine.score_figures`). Through the snow trail
    round itself (`refine._ice_rounds`), the router faked."""

    def plan(self, monkeypatch, street: refine.Analysis, km: float):
        from test_refine import World, trip_of

        from core import routing
        from routemaker import ice_spots

        run = ice_spots.Spot(ice_spots.TRAIL, 500.0, 3500.0)
        on_trail = dataclasses.replace(
            analysis("o", events=[]), ice_found=[run], ice_m=1400.0, snow_m=1400.0,
            snow_path_m=3000.0,
        )  # fmt: skip
        World(monkeypatch, {"o": on_trail, "s": street}, [trip_of("s", km)])
        ctx = road_tires(presets.ROAD_BIKE)
        info: dict = {}
        _best, trip = refine._ice_rounds(
            trip_of("o", 4.0), on_trail, on_trail.rated_exposure_m, routing.clock() + 30, ctx,
            info, rounds=0,
        )  # fmt: skip
        return trip, info["snow_trail_round"], on_trail, ctx

    def test_the_rankings_own_score(self, monkeypatch) -> None:
        # 200 m longer, 3 km of LTS 3, and a router cost far over the trail's.
        slow = dataclasses.replace(
            analysis("s", "1" * 12 + "3" * 30, cost_s=9000.0, events=[]), ice_m=0.0
        )
        trip, said, on_trail, ctx = self.plan(monkeypatch, slow, 4.2)
        assert trip["legs"][0]["shape"] == "o" and said["refused"] == "score"
        score = said["score"]
        assert score["kept_s"] == round(on_trail.score(ctx), 1)
        assert score["candidate_s"] == round(slow.score(ctx), 1) > score["kept_s"]
        assert score["worth"] is None and score["snow_waived_s"] == 0.0

    def test_the_worth_rule_behind_it(self, monkeypatch) -> None:
        # Ahead on the score, but 3 km longer for a snow price of 1,400 m: more LTS 3 too,
        # so it saves no stress and its added distance is not worth it.
        far = dataclasses.replace(
            analysis("s", "1" * 40 + "3" * 30, cost_s=1000.0, events=[]), ice_m=0.0
        )
        trip, said, on_trail, ctx = self.plan(monkeypatch, far, 7.0)
        assert trip["legs"][0]["shape"] == "o" and said["refused"] == "score"
        score = said["score"]
        assert score["candidate_s"] < score["kept_s"]
        assert score["worth"] == "not_worth"
        assert score["saved_m"] == -3000.0 and score["added_m"] == 3000.0 - 1400.0
        assert score["ratio"] == 1.0

    def test_longer_with_more_of_both_stress_figures(self, monkeypatch) -> None:
        both = dataclasses.replace(
            analysis("s", "1" * 30 + "3" * 10 + "4" * 5, cost_s=500.0, events=[]), ice_m=0.0
        )
        trip, said, _on_trail, _ctx = self.plan(monkeypatch, both, 4.5)
        assert trip["legs"][0]["shape"] == "o" and said["refused"] == "score"
        assert said["score"]["worth"] == "busier_both"

    def test_a_way_round_taken_carries_no_score_block(self, monkeypatch) -> None:
        street = dataclasses.replace(
            analysis("s", "1" * 12 + "3" * 30, cost_s=1000.0, events=[]), ice_m=0.0
        )
        trip, said, _on_trail, _ctx = self.plan(monkeypatch, street, 4.2)
        assert trip["legs"][0]["shape"] == "s" and said["taken"] and "score" not in said
