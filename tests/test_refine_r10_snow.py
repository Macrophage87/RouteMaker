"""Round 10, group W (the r9 panel of 2026-12-11: snow and ice on the narrow-tire rides).

A snow round's way round, or a ranked alternative, refused "score" now says which part of the
ranking refused it (`refine.score_figures`). Reporting only: no route changes."""

from __future__ import annotations

import dataclasses

from test_refine import analysis, context

from core import presets, refine


def road_tires(ride: str = "group-ride") -> refine.Context:
    ctx = context()
    ctx.ice = 1.0
    ctx.snow_scale = presets.snow_scale(ride)
    ctx.snow_path_exposure = presets.snow_path_exposure(ride)
    return ctx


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

    def test_a_first_way_round_refused_on_score_keeps_its_figures_under_first(
        self, monkeypatch
    ) -> None:
        # The first way round rides 2 km of other snowed trail and is slow: refused "score".
        # The second ask, without that run too, is taken: the score figures were the first
        # way round's, so they go with its refusal under `first`, not on the taken route.
        from test_refine import World, trip_of

        from routemaker import ice_spots

        run = ice_spots.Spot(ice_spots.TRAIL, 500.0, 3500.0)
        on_trail = dataclasses.replace(
            analysis("o", events=[]), ice_found=[run], ice_m=1400.0, snow_m=1400.0,
            snow_path_m=3000.0,
        )  # fmt: skip
        hop = dataclasses.replace(
            analysis("a", "1" * 42, cost_s=9000.0, events=[], shift=100),
            ice_found=[ice_spots.Spot(ice_spots.TRAIL, 1000.0, 3000.0)], ice_m=500.0,
            snow_m=500.0, snow_path_m=2000.0,
        )  # fmt: skip
        street = dataclasses.replace(
            analysis("s", "1" * 12 + "3" * 30, cost_s=1000.0, events=[]), ice_m=0.0
        )
        World(
            monkeypatch,
            {"o": on_trail, "a": hop, "s": street},
            [trip_of("a", 4.2), trip_of("s", 4.2)],
        )
        ctx = road_tires(presets.ROAD_BIKE)
        info: dict = {}
        _best, trip = refine._ice_rounds(
            trip_of("o", 4.0), on_trail, on_trail.rated_exposure_m, refine.routing.clock() + 30,
            ctx, info, rounds=0,
        )  # fmt: skip
        said = info["snow_trail_round"]
        assert trip["legs"][0]["shape"] == "s" and said["taken"]
        assert said["first"]["refused"] == "score" and "score" not in said
        assert said["first"]["score"]["candidate_s"] > said["first"]["score"]["kept_s"]
