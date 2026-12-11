# ruff: noqa: F811 (the route tests' fixtures, imported by name)
"""Fast, "as direct as possible" (the owner, 2026-11-20: "Make fast faster", with "some
reduction for LTS 4+"): a Fast ride at its own traffic position is planned at the most direct
end of the slider too, and that route taken where the time it saves door to door is worth the
LTS 4 it adds: a minute, and for each unbroken busy run four minutes for its first mile, six
for its second and eight for each mile past, a quarter mile's worth free; LTS 4.5 and Avoid
count for more, and a sidewalk rated LTS 4 in a run longer than a connector counts as Avoid.
The position halfway is weighed the same way where the direct route loses or pays for busy
road, and of two that win the larger margin is taken."""

from __future__ import annotations

import threading
import time
import unittest.mock

import pytest
from test_route_api import (  # noqa: F401 (fixtures)
    STANDARD_EDGES,
    VERTICES,
    good_body,
    post,
    route_answer,
    router,
    segments,
    standard_router,
    trace_answer,
)

from core import parallel, presets, refine, routing, timing
from routemaker import ice_spots

MILE = 1609.344


def body(minutes: float, lts4_m: float = 0.0, avoid_m: float = 0.0, stress: int = 10) -> dict:
    return {
        "duration_s": minutes * 60.0,
        "stress_m": {"1": 5000.0, "4": lts4_m, "5": avoid_m},
        "dials": {"stress": stress, "hills": 40},
    }


def spanned(minutes: float, *runs: tuple[float, int, bool]) -> dict:
    """A plan's answer with `runs` of (miles, level, LTS x.5) each after a calm block."""
    spans, at = [], 0.0
    for miles, tier, half in runs:
        for length, level, halved in ((200.0, 1, False), (miles * MILE, tier, half)):
            spans.append({"from_m": at, "to_m": at + length, "tier": level})
            if halved:
                spans[-1]["half"] = True
            at += length
    return {**body(minutes), "stress_spans": spans}


class TestTheRuleOnIce:
    """The residual panel of 2026-12-11 (r5, Fast 3): Tenleytown to Georgetown with ice took
    the dry route back by the direct rule, 271 m of LTS 4 and an 8% descent the ice plan had
    left. On a plan for ice the direct route's extra ice comes off what it saves, and one
    with more very steep descent than the ride's own does not win."""

    def iced(self, minutes: float, spots: list, snow_m: dict | None = None) -> dict:
        return {
            **body(minutes),
            "ice": {"level": "likely", "applied": True, "snow_m": snow_m, "spots": spots},
        }

    def test_the_ice_price_comes_off_the_time_saved(self) -> None:
        own = self.iced(35.0, [], {"unpaved": 0, "trail": 3664, "side": 0})
        # Four minutes quicker, with 690 m of 6% descent and less trail snow.
        steep = [{"kind": "descent", "from_m": 100, "to_m": 790, "grade_pct": 6}]
        direct = self.iced(31.0, steep, {"unpaved": 0, "trail": 2083, "side": 0})
        added, steep_m = routing._ice_against(direct, own)
        descent = 690 * ice_spots.descent_s_per_m(0.06)
        # Trail snow at Fast's own price: twice the 0.1 s a metre, by tire
        # (`presets.snow_scale`; the round-7 panel of 2026-12-11, C).
        assert presets.snow_scale(presets.FAST) == 2.0
        assert added == pytest.approx(descent - 2.0 * 0.1 * (3664 - 2083))
        assert steep_m == 0.0
        read = presets.fast_direct_reading(direct, own, added, steep_m)
        assert read["saved_s"] == pytest.approx(240.0 - added, abs=0.1)
        assert read["wins"] == (240.0 - added >= presets.FAST_DIRECT_SAVES_S)

    def test_more_very_steep_descent_is_priced_not_refused(self) -> None:
        """Round 8 (the r7 panel of 2026-12-11, Fast 5): Tenleytown to Georgetown saved 13 of
        34 minutes and was refused "steep" for 150 m at 8%. The descent is in the ice price,
        by its grade and the plan's level, and that price decides."""
        own = self.iced(34.5, [{"kind": "descent", "from_m": 0, "to_m": 540, "grade_pct": 6}])
        eight = [{"kind": "descent", "from_m": 0, "to_m": 150, "grade_pct": 8}]
        direct = self.iced(21.0, eight)
        added, steep_m = routing._ice_against(direct, own)
        assert steep_m == 150.0
        assert added == pytest.approx(
            150 * ice_spots.descent_s_per_m(0.08) - 540 * ice_spots.descent_s_per_m(0.06)
        )
        read = presets.fast_direct_reading(direct, own, added, steep_m)
        assert read["wins"] and read["refused"] is None
        # What the price was charged for is on the reading.
        assert read["steep_added_m"] == 150.0 and read["steeper_on_ice"] is True
        # A long very steep descent still loses, to its price: 700 m at 11% for two minutes.
        long = [{"kind": "descent", "from_m": 0, "to_m": 700, "grade_pct": 11}]
        slow = self.iced(32.5, long)
        added, steep_m = routing._ice_against(slow, own)
        read = presets.fast_direct_reading(slow, own, added, steep_m)
        assert steep_m == 700.0 and not read["wins"] and read["refused"] in ("ice", "time")
        # And the level doubles it: the same pair at "expected" pays twice.
        for answer in (own, direct):
            answer["ice"]["level"] = "expected"
        assert routing._ice_against(direct, own)[0] == pytest.approx(
            2 * (150 * ice_spots.descent_s_per_m(0.08) - 540 * ice_spots.descent_s_per_m(0.06))
        )

    def test_the_reading_says_when_ice_refused_it(self) -> None:
        # Ten minutes saved dry; the ice price takes all but one off, so ice refused it, not
        # time; a descent past 8% refuses nothing by itself (round 8); a candidate slow even
        # dry is time's.
        direct, own = body(25.0), body(35.0)
        assert presets.fast_direct_reading(direct, own, 560.0)["refused"] == "ice"
        assert presets.fast_direct_reading(direct, own, 0.0, 200.0)["refused"] is None
        assert presets.fast_direct_reading(body(34.5), own, 60.0)["refused"] == "time"
        assert routing._ice_against(body(25.0), body(35.0)) == (0.0, 0.0)

    def test_snow_counts_only_where_both_answers_priced_it(self) -> None:
        own = self.iced(35.0, [], None)
        direct = self.iced(31.0, [], {"unpaved": 5000, "trail": 0, "side": 0})
        assert routing._ice_against(direct, own) == (0.0, 0.0)


class TestTheRule:
    def test_a_minute_quicker_and_no_busier_wins(self) -> None:
        assert presets.fast_direct_wins(body(29.0), body(30.0))
        assert not presets.fast_direct_wins(body(29.5), body(30.0))
        assert not presets.fast_direct_wins(body(31.0), body(30.0))

    def test_a_quarter_mile_of_added_lts_4_is_free(self) -> None:
        own = body(30.0, lts4_m=100.0)
        assert presets.fast_direct_wins(body(29.0, lts4_m=500.0), own)
        # Avoid counts half again as much, so the same metres of it are not free.
        assert not presets.fast_direct_wins(body(29.0, lts4_m=100.0, avoid_m=400.0), own)

    def test_a_busy_mile_asks_more_the_longer_its_unbroken_run(self) -> None:
        own = spanned(60.0)
        # Each asks a minute, less the free minute, plus: 4; 4 + 6; 4 + 6 + 8 minutes.
        for miles, needed_min in ((1.0, 4.0), (2.0, 10.0), (3.0, 18.0)):
            read = presets.fast_direct_reading(spanned(40.0, (miles, 4, False)), own)
            assert read["needed_s"] == pytest.approx(needed_min * 60.0)
            assert read["added_busy_m"] == pytest.approx(miles * MILE, abs=0.1)
        # Three separate miles ask 12 minutes where three in a row ask 18.
        apart = spanned(40.0, (1.0, 4, False), (1.0, 4, False), (1.0, 4, False))
        assert presets.fast_direct_reading(apart, own)["needed_s"] == pytest.approx(12 * 60.0)
        assert presets.fast_direct_wins(spanned(47.0, *[(1.0, 4, False)] * 3), own)
        assert not presets.fast_direct_wins(spanned(47.0, (3.0, 4, False)), own)

    def test_lts_4_5_and_avoid_count_for_more_than_lts_4(self) -> None:
        own = spanned(60.0)
        half = presets.fast_direct_reading(spanned(40.0, (0.8, 4, True)), own)
        assert half["added_busy_m"] == pytest.approx(1.25 * 0.8 * MILE, abs=0.1)
        assert half["needed_s"] == pytest.approx(240.0)
        avoid = presets.fast_direct_reading(spanned(40.0, (0.2, 5, False)), own)
        assert avoid["added_busy_m"] == pytest.approx(1.5 * 0.2 * MILE, abs=0.1)
        assert avoid["wins"]

    def test_never_more_than_a_quarter_mile_of_added_avoid(self) -> None:
        # Half a mile of Avoid asks three minutes; twenty saved do not buy it.
        read = presets.fast_direct_reading(spanned(40.0, (0.5, 5, False)), spanned(60.0))
        assert read["saved_s"] > read["needed_s"]
        assert not read["wins"]

    def test_the_rides_own_busy_runs_are_taken_off(self) -> None:
        own = spanned(60.0, (1.0, 4, False))
        read = presets.fast_direct_reading(spanned(58.0, (1.0, 4, False)), own)
        assert read == {
            "saved_s": 120.0,
            "crossings_s": 0.0,
            "added_busy_m": 0.0,
            "needed_s": 60.0,
            "wins": True,
            "avoid_added_m": 0.0,
            "sidewalk_avoid_added_m": 0.0,
            "road_avoid_added_m": 0.0,
            "avoid_cap_m": 402.3,
            "refused": None,
            "ice_added_s": 0.0,
            "steeper_on_ice": False,
            "steep_added_m": 0.0,
        }

    def test_a_long_sidewalk_rated_lts_4_counts_as_avoid(self) -> None:
        # Fast's own ranking counts a sidewalk longer than a connector as Avoid
        # (EXPOSURE_OFF_SIDEWALKS): so does the trade, in its weight. Not in the flat Avoid
        # cap, which reads Avoid road only (the R7 panel, Fast finding 1): the run price has
        # charged it, and asks more for it than for the road beside it.
        own = spanned(60.0)
        road = spanned(40.0, (0.3, 4, False))
        walk = spanned(40.0, (0.3, 4, False))
        walk["stress_spans"][1]["sidewalk"] = True
        on_road = presets.fast_direct_reading(road, own)
        assert on_road["wins"]
        read = presets.fast_direct_reading(walk, own)
        assert read["added_busy_m"] == pytest.approx(1.5 * 0.3 * MILE, abs=0.1)
        assert read["needed_s"] > on_road["needed_s"]
        assert read["wins"] and read["road_avoid_added_m"] == 0.0
        assert read["sidewalk_avoid_added_m"] == pytest.approx(0.3 * MILE, abs=0.1)
        # The ride's own sidewalk is taken off: no more of it, no refusal.
        assert presets.fast_direct_wins(walk, {**walk, "duration_s": 60.0 * 60})

    def test_a_sidewalk_run_is_measured_whole_and_a_connector_stays_lts_4(self) -> None:
        own = spanned(60.0)

        def walked(*pieces: tuple[float, int]) -> dict:
            spans, at = [{"from_m": 0.0, "to_m": 200.0, "tier": 1}], 200.0
            for length, tier in pieces:
                spans.append({"from_m": at, "to_m": at + length, "tier": tier, "sidewalk": True})
                at += length
            return {**body(40.0), "stress_spans": spans}

        # 90 m is a connector (`sidewalks.CONNECTOR_M`, 100 m): LTS 4 at its own weight.
        assert presets.fast_direct_reading(walked((90.0, 4)), own)["added_busy_m"] == 90.0
        # 60 m at LTS 4 in a 460 m run of sidewalk is no connector; the rest of the run,
        # rated a side path, is not busy.
        read = presets.fast_direct_reading(walked((60.0, 4), (400.0, 2)), own)
        assert read["added_busy_m"] == 90.0
        # Three stretches in a row, 450 m together: all of it at the Avoid weight.
        read = presets.fast_direct_reading(walked((150.0, 4), (150.0, 4), (150.0, 4)), own)
        assert read["added_busy_m"] == 675.0 and read["sidewalk_avoid_added_m"] == 450.0

    def test_a_mostly_arterial_direct_route_loses_to_a_calm_one_15_minutes_longer(self) -> None:
        # The residual review's Wheaton to Rockville (2026-12-10, lens A finding 1), from its
        # answers: 900 s saved for one run of 2.37 mi of LTS 4 and 1.36 mi of LTS 4.5 with no
        # break, and 0.9 mi more in blocks. The flat four minutes a mile took it by 20 s.
        own = spanned(61.1, (0.06, 4, False), (0.1, 4, False))
        direct = spanned(
            46.1,
            (0.15, 4, False),
            (1.47, 4, False),
            (0.1, 4, False),
            (0.39, 4, False),
            (0.2, 4, False),
            (0.16, 4, False),
        )
        direct["stress_spans"][3:4] = [
            {"from_m": 0.0, "to_m": 2.37 * MILE, "tier": 4},
            {"from_m": 0.0, "to_m": 1.36 * MILE, "tier": 4, "half": True},
        ]
        read = presets.fast_direct_reading(direct, own)
        assert read["saved_s"] == 900.0
        assert read["needed_s"] > 1200.0
        assert not read["wins"]

    def test_a_city_direct_route_with_a_few_busy_blocks_still_wins(self) -> None:
        # Anacostia to Dupont in the same retest: 295 s saved for 0.3 mi more LTS 4.
        own = spanned(50.9, (0.06, 4, False), (0.03, 4, False), (0.03, 4, False))
        direct = spanned(46.0, (0.4, 4, False), (0.02, 4, False), (0.04, 4, False))
        assert presets.fast_direct_wins(direct, own)


def own_first(asked: list) -> list:
    """The plans asked for, the ride's own before the most direct candidate: the two are
    planned side by side on the pool (round 4, speed), so either may be asked for first."""
    return (
        sorted(asked[:2], key=lambda one: (one[1] if isinstance(one, tuple) else one) == 0)
        + (asked[2:])
    )


class TestThePlan:
    """Every test runs twice: with the most direct candidate planned on the router pool
    beside the ride's own (`routing._fast_ahead`), and with the pool off, where it is planned
    after it as before. The same plans are made and the same route answered either way."""

    POINTS = [[-77.0, 38.9], [-77.04, 38.9]]

    @pytest.fixture(autouse=True, params=["beside", "in_turn"])
    def pool(self, request, settings):
        settings.ROUTER_PARALLEL_CALLS = 3 if request.param == "beside" else 1
        return request.param

    def plans(self, monkeypatch, own: dict, direct: dict | Exception) -> list:
        asked: list = []

        def planned(points, preset_name, long_ride, started, dials, quick, candidates):
            asked.append((preset_name, dials.stress, quick))
            if dials.stress == presets.STRESS_MIN:
                if isinstance(direct, Exception):
                    raise direct
                return direct
            return own

        monkeypatch.setattr(routing, "_plan_graphs", planned)
        return asked

    def test_the_direct_route_answers_where_it_wins_at_the_riders_own_position(
        self, monkeypatch
    ) -> None:
        asked = self.plans(monkeypatch, body(30.0), body(27.0, stress=0))
        answer = routing.plan(self.POINTS, "fast")
        assert own_first(asked) == [("fast", None, False), ("fast", 0, False)]
        assert answer["duration_s"] == 27.0 * 60
        # The slider the rider sees stays where Fast starts.
        assert answer["dials"]["stress"] == 10

    def test_a_taken_candidate_says_what_the_rides_own_route_was(self, monkeypatch) -> None:
        # The r8 panel of 2026-12-11, Fast new 1: with the arterial answered, nothing said
        # what it was weighed against, nor whether the own plan's snow trail round had asked
        # for a street route.
        round_said = {"asked": True, "taken": False, "refused": "ice", "points": 12}
        own = {**body(30.0), "distance_m": 8700.0, "calm_search": {"snow_trail_round": round_said}}
        self.plans(monkeypatch, own, body(27.0, stress=0))
        info = routing.plan(self.POINTS, "fast")["fast_direct"]
        assert info["taken"] == 0
        assert info["own"] == {
            "distance_m": 8700.0, "duration_s": 1800.0, "snow_trail_round": round_said
        }  # fmt: skip

    def test_the_rides_own_route_answered_says_itself(self, monkeypatch) -> None:
        self.plans(monkeypatch, body(30.0), body(29.5, stress=0))
        info = routing.plan(self.POINTS, "fast")["fast_direct"]
        assert info["taken"] is None and "own" not in info

    def test_the_rides_own_answers_where_the_direct_route_is_no_quicker_or_busier(
        self, monkeypatch
    ) -> None:
        own = body(30.0)
        self.plans(monkeypatch, own, body(29.8, stress=0))
        assert routing.plan(self.POINTS, "fast") is own
        self.plans(monkeypatch, own, body(27.0, lts4_m=2000.0, stress=0))
        assert routing.plan(self.POINTS, "fast") is own

    def test_a_direct_plan_that_fails_leaves_the_rides_own(self, monkeypatch) -> None:
        own = body(30.0)
        self.plans(monkeypatch, own, routing.NoRoute("none"))
        assert routing.plan(self.POINTS, "fast") is own

    @pytest.mark.parametrize(
        ("name", "dials", "quick"),
        [
            ("default", routing.Dials(), False),
            ("road-bike", routing.Dials(), False),
            ("fast", routing.Dials(stress=20), False),
            ("fast", routing.Dials(stress=0), False),
            ("fast", routing.Dials(follow=((-77.0, 38.9), (-77.04, 38.9))), False),
            # A plan with a drawn leg is planned once (a drawn leg is the same at 0; the routed
            # legs beside it keep the ride's own traffic position).
            ("fast", routing.Dials(straight=(0,)), False),
        ],
    )
    def test_only_a_full_fast_plan_at_its_own_position_is_planned_twice(
        self, name, dials, quick, monkeypatch
    ) -> None:
        asked = self.plans(monkeypatch, body(30.0), body(20.0, stress=0))
        routing.plan(self.POINTS, name, dials=dials, quick=quick)
        assert len(asked) == 1

    def test_a_provisional_answer_is_planned_once_and_a_quick_ask_answered_in_full_twice(
        self, monkeypatch
    ) -> None:
        # Go asks every plan quick; a loop or a long ride is answered in full all the same.
        asked = self.plans(monkeypatch, {**body(30.0), "provisional": True}, body(20.0, stress=0))
        routing.plan(self.POINTS, "fast", quick=True)
        assert len(asked) == 1
        asked = self.plans(monkeypatch, {**body(30.0), "provisional": False}, body(20.0, stress=0))
        assert routing.plan(self.POINTS, "fast", quick=True)["duration_s"] == 20.0 * 60
        assert asked == [("fast", None, True), ("fast", 0, True)]

    def test_no_candidate_without_the_time_for_one_and_the_answer_says_so(
        self, monkeypatch
    ) -> None:
        asked = self.plans(monkeypatch, body(30.0), body(20.0, stress=0))
        budget_s = routing.PLAN_BUDGET_S - routing.ANSWER_RESERVE_S
        started = routing.clock() - (budget_s - routing.FAST_CANDIDATE_MIN_S + 1.0)
        answer = routing.plan(self.POINTS, "fast", started=started)
        assert answer["duration_s"] == 30.0 * 60
        assert len(asked) == 1
        assert answer["fast_direct"] == {
            "taken": None, "limited": "time", "candidates": [],
            # And no middle route was asked for, for want of the same time (round 10).
            "middle": {"asked": False, "taken": False, "why": "time"},
        }  # fmt: skip
        # Not kept in the answer cache: a quicker minute would weigh the direct route.
        from core import route_cache

        kept = {**answer, "variant": "standard"}
        assert route_cache.keepable({**kept, "fast_direct": None}, "standard", 0)
        assert not route_cache.keepable(kept, "standard", 0)

    def test_a_slow_own_plan_past_half_its_time_still_weighs_the_direct_route(
        self, monkeypatch
    ) -> None:
        # The residual review, lens A finding 2: Fast's directness hung on the minute's speed.
        asked = self.plans(monkeypatch, body(30.0), body(20.0, stress=0))
        started = routing.clock() - routing.PLAN_BUDGET_S / 2
        assert routing.plan(self.POINTS, "fast", started=started)["duration_s"] == 20.0 * 60
        assert len(asked) == 2

    def candidates(self, monkeypatch, own: dict, by_position: dict, failed=()) -> list:
        asked: list = []

        def planned(points, preset_name, long_ride, started, dials, quick, candidates):
            asked.append(dials.stress)
            if dials.stress is None:
                return own
            if dials.stress in failed:
                routing.timing.record_call(1.0, failed=True)
            if isinstance(by_position[dials.stress], Exception):
                raise by_position[dials.stress]
            return by_position[dials.stress]

        monkeypatch.setattr(routing, "_plan_graphs", planned)
        return asked

    def test_a_direct_plan_cut_short_is_weighed_and_the_answer_not_kept(self, monkeypatch) -> None:
        asked = self.candidates(monkeypatch, body(30.0), {0: body(20.0, stress=0)}, failed={0})
        answer = routing.plan(self.POINTS, "fast")
        assert own_first(asked) == [None, 0]
        assert answer["duration_s"] == 20.0 * 60
        assert answer["fast_direct"]["taken"] == 0
        assert answer["fast_direct"]["limited"] == "time"

    def test_a_direct_plan_with_stretches_it_could_not_rate_is_never_weighed(
        self, monkeypatch
    ) -> None:
        own = body(30.0)
        unrated = {**body(20.0, stress=0), "unrated_m": 120.0}
        self.candidates(monkeypatch, own, {0: unrated, 5: body(29.8, stress=5)})
        answer = routing.plan(self.POINTS, "fast")
        assert answer is own
        assert answer["fast_direct"]["candidates"][0] == {"position": 0, "skipped": "unrated"}

    def test_a_direct_plan_whose_levels_are_all_unknown_is_never_weighed(self, monkeypatch) -> None:
        # Every metre unread (the segment table's read cut short), none of it "unrated": it
        # would weigh as no LTS 4 at all.
        own = body(30.0)
        unread = {**body(20.0, stress=0), "unrated_m": 0.0}
        unread["stress_m"] = {"unknown": 5000.0}
        self.candidates(monkeypatch, own, {0: unread, 5: body(29.8, stress=5)})
        answer = routing.plan(self.POINTS, "fast")
        assert answer is own
        assert answer["fast_direct"]["candidates"][0] == {"position": 0, "skipped": "unrated"}
        assert answer["fast_direct"]["limited"] == "time"

    def test_a_direct_plan_with_no_more_unknown_metres_than_the_rides_own_is_weighed(
        self, monkeypatch
    ) -> None:
        own = body(30.0)
        own["stress_m"]["unknown"] = 300.0
        direct = body(20.0, stress=0)
        direct["stress_m"]["unknown"] = 300.0
        self.candidates(monkeypatch, own, {0: direct})
        assert routing.plan(self.POINTS, "fast")["fast_direct"]["taken"] == 0

    def test_a_ride_re_route_is_planned_once(self, monkeypatch) -> None:
        for dials in (routing.Dials(heading=90.0), routing.Dials(fix_heading=90.0)):
            asked = self.plans(monkeypatch, body(30.0), body(20.0, stress=0))
            routing.plan(self.POINTS, "fast", dials=dials)
            assert len(asked) == 1

    def test_time_held_for_a_plan_that_follows_is_not_spent_on_a_candidate(
        self, monkeypatch
    ) -> None:
        asked = self.plans(monkeypatch, body(30.0), body(20.0, stress=0))
        budget_s = routing.PLAN_BUDGET_S - routing.ANSWER_RESERVE_S
        started = routing.clock() - (budget_s - routing.FAST_CANDIDATE_MIN_S - 2.0)
        held = routing._deadline_held_s.set(5.0)
        try:
            answer = routing.plan(self.POINTS, "fast", started=started)
        finally:
            routing._deadline_held_s.reset(held)
        assert len(asked) == 1 and answer["fast_direct"]["limited"] == "time"

    def test_the_middle_position_is_weighed_where_the_direct_route_loses(self, monkeypatch) -> None:
        own = spanned(60.0)
        direct = spanned(46.0, (3.0, 4, False))
        middle = spanned(52.0, (1.0, 4, False))
        asked = self.candidates(monkeypatch, own, {0: direct, 5: middle})
        answer = routing.plan(self.POINTS, "fast")
        assert own_first(asked) == [None, 0, 5]
        assert answer["duration_s"] == 52.0 * 60
        assert answer["dials"]["stress"] == 10
        info = answer["fast_direct"]
        assert info["taken"] == 5 and info["limited"] is None
        assert [(c["position"], c["wins"]) for c in info["candidates"]] == [(0, False), (5, True)]
        assert info["candidates"][0]["saved_s"] == 840.0
        assert info["candidates"][0]["needed_s"] == pytest.approx(18 * 60.0)

    def test_the_middle_position_is_not_planned_where_the_direct_route_wins_and_asks_nothing(
        self, monkeypatch
    ) -> None:
        asked = self.candidates(monkeypatch, body(30.0), {0: body(27.0, stress=0)})
        answer = routing.plan(self.POINTS, "fast")
        assert own_first(asked) == [None, 0]
        assert answer["fast_direct"]["taken"] == 0

    def test_both_are_weighed_where_the_direct_route_pays_for_busy_road_and_the_larger_margin_kept(
        self, monkeypatch
    ) -> None:
        # The all-types review, lens A finding 1 (Bethesda to Poolesville): the most direct
        # route won on 51 minutes saved with 2.94 unbroken miles of LTS 4, and the middle was
        # never planned. Margins here: 30 - 18 = 12 minutes against 26 - 4 = 22.
        own = spanned(190.0)
        direct = spanned(160.0, (3.0, 4, False))
        middle = spanned(164.0, (1.0, 4, False))
        asked = self.candidates(monkeypatch, own, {0: direct, 5: middle})
        answer = routing.plan(self.POINTS, "fast")
        assert own_first(asked) == [None, 0, 5]
        assert answer["duration_s"] == 164.0 * 60
        assert answer["dials"]["stress"] == 10
        info = answer["fast_direct"]
        assert info["taken"] == 5 and info["limited"] is None
        assert [(c["position"], c["wins"]) for c in info["candidates"]] == [(0, True), (5, True)]
        # The most direct route keeps its win where the middle's margin is the smaller, or
        # the middle loses or cannot be planned; its slider stays the rider's.
        for other in (spanned(175.0, (1.0, 4, False)), spanned(189.5), routing.NoRoute("none")):
            direct = spanned(160.0, (3.0, 4, False))
            asked = self.candidates(monkeypatch, own, {0: direct, 5: other})
            answer = routing.plan(self.POINTS, "fast")
            assert own_first(asked) == [None, 0, 5]
            assert answer["duration_s"] == 160.0 * 60
            assert answer["fast_direct"]["taken"] == 0
            assert answer["dials"]["stress"] == 10
            assert direct["dials"]["stress"] == 10

    def test_no_time_for_the_middle_keeps_the_direct_route_that_won_and_says_so(
        self, monkeypatch, settings
    ) -> None:
        # In turn, so that the direct plan is what takes the time (beside the ride's own, a
        # candidate that outlasts it is the same case: `TestBesideTheRidesOwn`).
        settings.ROUTER_PARALLEL_CALLS = 1
        own = spanned(190.0)
        direct = spanned(160.0, (3.0, 4, False))
        budget_s = routing.PLAN_BUDGET_S - routing.ANSWER_RESERVE_S
        started = routing.clock() - (budget_s - routing.FAST_CANDIDATE_MIN_S - 1.0)

        def planned(points, preset_name, long_ride, started, dials, quick, candidates):
            if dials.stress is None:
                return own
            # The direct plan takes the time that was left.
            monkeypatch.setattr(routing, "clock", lambda: started + budget_s)
            return direct

        monkeypatch.setattr(routing, "_plan_graphs", planned)
        answer = routing.plan(self.POINTS, "fast", started=started)
        assert answer["duration_s"] == 160.0 * 60
        assert answer["fast_direct"]["taken"] == 0
        assert answer["fast_direct"]["limited"] == "time"
        assert [c["position"] for c in answer["fast_direct"]["candidates"]] == [0]

    def test_nor_where_the_direct_route_does_not_save_the_minute(self, monkeypatch) -> None:
        # Most city trips: the most direct route is the ride's own, so no third plan.
        own = body(30.0)
        asked = self.candidates(monkeypatch, own, {0: body(29.8, stress=0)})
        assert routing.plan(self.POINTS, "fast") is own
        assert own_first(asked) == [None, 0]
        assert own["fast_direct"]["taken"] is None

    def test_the_rides_own_answers_with_both_readings_where_neither_wins(self, monkeypatch) -> None:
        own = spanned(60.0)
        self.candidates(
            monkeypatch,
            own,
            {0: spanned(46.0, (3.0, 4, False)), 5: routing.NoRoute("none")},
        )
        answer = routing.plan(self.POINTS, "fast")
        assert answer is own
        info = answer["fast_direct"]
        assert info["taken"] is None and info["limited"] is None
        assert info["candidates"][1] == {"position": 5, "skipped": "failed"}

    def test_the_slider_set_to_fasts_own_start_counts_as_its_own_position(
        self, monkeypatch
    ) -> None:
        asked = self.plans(monkeypatch, body(30.0), body(20.0, stress=0))
        routing.plan(self.POINTS, "fast", dials=routing.Dials(stress=10))
        assert len(asked) == 2


class TestBesideTheRidesOwn:
    """Round 4 (speed, 2026-12-10): the most direct candidate is planned on the router pool
    beside the ride's own plan (`routing._fast_ahead`), not after it. The plans made and the
    route answered are the ones `TestThePlan` holds both ways; here, that the two overlap and
    what becomes of a candidate started for a plan that then has no use for it."""

    POINTS = TestThePlan.POINTS

    def slow(self, monkeypatch, own, direct, seconds: float = 0.3) -> list:
        ran: list = []

        def planned(points, preset_name, long_ride, started, dials, quick, candidates):
            began = time.monotonic()
            time.sleep(seconds)
            ran.append((dials.stress, parallel.inside(), began, time.monotonic()))
            found = direct if dials.stress == presets.STRESS_MIN else own
            if isinstance(found, Exception):
                raise found
            return found

        monkeypatch.setattr(routing, "_plan_graphs", planned)
        return ran

    def test_the_candidate_runs_on_the_pool_while_the_rides_own_is_planned(
        self, monkeypatch
    ) -> None:
        ran = self.slow(monkeypatch, body(30.0), body(27.0, stress=0))
        began = time.monotonic()
        answer = routing.plan(self.POINTS, "fast")
        took = time.monotonic() - began
        assert answer["duration_s"] == 27.0 * 60 and answer["fast_direct"]["taken"] == 0
        by_position = {position: (inside, a, b) for position, inside, a, b in ran}
        assert by_position[None][0] is False and by_position[0][0] is True
        # They overlap: each began before the other ended, and both took less than two would.
        assert by_position[0][1] < by_position[None][2] and by_position[None][1] < by_position[0][2]
        assert took < 0.55

    def test_with_the_pool_off_it_is_planned_after_as_before(self, monkeypatch, settings) -> None:
        settings.ROUTER_PARALLEL_CALLS = 1
        ran = self.slow(monkeypatch, body(30.0), body(27.0, stress=0), 0.05)
        assert routing.plan(self.POINTS, "fast")["fast_direct"]["taken"] == 0
        assert [(position, inside) for position, inside, _a, _b in ran] == [
            (None, False),
            (0, False),
        ]

    def test_a_candidate_is_not_started_for_a_quick_ask_or_another_ride(self, monkeypatch) -> None:
        for name, quick, dials in (
            ("fast", True, routing.Dials()),
            ("default", False, routing.Dials()),
            ("fast", False, routing.Dials(stress=40)),
            ("fast", False, routing.Dials(heading=90.0)),
        ):
            ran = self.slow(monkeypatch, {**body(30.0), "provisional": quick}, body(27.0), 0.01)
            routing.plan(self.POINTS, name, dials=dials, quick=quick)
            assert [position for position, *_rest in ran] == [dials.stress]

    def test_a_candidate_done_with_no_time_left_once_the_own_is_planned_is_not_weighed(
        self, monkeypatch
    ) -> None:
        # As before: a candidate is weighed only with FAST_CANDIDATE_MIN_S left once the
        # ride's own is planned. One already made beside it is let go, not answered.
        own = body(30.0)
        budget_s = routing.PLAN_BUDGET_S - routing.ANSWER_RESERVE_S
        began = routing.clock()

        def planned(points, preset_name, long_ride, started, dials, quick, candidates):
            if dials.stress == presets.STRESS_MIN:
                return body(20.0, stress=0)
            time.sleep(0.1)  # the candidate is done by now
            monkeypatch.setattr(routing, "clock", lambda: began + budget_s - 1.0)
            return own

        monkeypatch.setattr(routing, "_plan_graphs", planned)
        answer = routing.plan(self.POINTS, "fast", started=began)
        assert answer is own
        assert answer["fast_direct"] == {
            "taken": None, "limited": "time", "candidates": [],
            # And no middle route was asked for, for want of the same time (round 10).
            "middle": {"asked": False, "taken": False, "why": "time"},
        }  # fmt: skip

    def test_an_own_plan_that_fails_or_is_provisional_answers_as_before(self, monkeypatch) -> None:
        self.slow(monkeypatch, routing.NoRoute("none"), body(20.0, stress=0), 0.02)
        with pytest.raises(routing.NoRoute):
            routing.plan(self.POINTS, "fast")
        # A plan cut short before it was read (`unread_m`) is answered provisional, alone.
        own = {**body(30.0), "provisional": True}
        self.slow(monkeypatch, own, body(20.0, stress=0), 0.02)
        answer = routing.plan(self.POINTS, "fast")
        assert answer is own and "fast_direct" not in answer

    def test_a_candidate_that_fails_on_the_pool_leaves_the_rides_own(self, monkeypatch) -> None:
        own = body(30.0)
        self.slow(monkeypatch, own, routing.NoRoute("none"), 0.02)
        answer = routing.plan(self.POINTS, "fast")
        assert answer is own
        assert answer["fast_direct"]["candidates"][0] == {"position": 0, "skipped": "failed"}

    def test_a_cancel_seen_by_the_candidate_ends_the_plan(self, monkeypatch) -> None:
        self.slow(monkeypatch, body(30.0), routing.PlanCancelled("replaced"), 0.02)
        with pytest.raises(routing.PlanCancelled):
            routing.plan(self.POINTS, "fast")

    def candidate_calls(self, monkeypatch, own, own_s: float) -> tuple[list, list]:
        """The candidate asks the router until stopped (each ask 20 ms); the ride's own
        plan takes `own_s` and answers or raises `own`. The candidate's calls' times, and
        how it ended."""
        calls: list[float] = []
        ended: list = []

        def transport(url, payload, timeout):
            calls.append(time.monotonic())
            time.sleep(0.02)
            return {}

        def planned(points, preset_name, long_ride, started, dials, quick, candidates):
            if dials.stress == presets.STRESS_MIN:
                deadline = routing.Deadline(routing.clock() + 30, 35)
                try:
                    for _ in range(200):  # four seconds of calls, were it never stopped
                        routing._call("standard", "route", {}, deadline)
                except routing.PlanCancelled as error:
                    ended.append(error)
                    raise
                ended.append("ran out")
                return body(27.0, stress=0)
            time.sleep(own_s)
            if isinstance(own, Exception):
                raise own
            return own

        monkeypatch.setattr(routing, "_transport", transport)
        monkeypatch.setattr(routing, "_plan_graphs", planned)
        return calls, ended

    def test_a_candidate_the_plan_gives_up_makes_no_router_call_after(self, monkeypatch) -> None:
        """Review of #1632: a started candidate could not be stopped by `Future.cancel()`; it
        ran to its deadline after the answer, holding a pool thread, a database connection
        and a router slot. Under its own cancel watch it ends at its next call."""
        # The ride's own plan raises.
        calls, ended = self.candidate_calls(monkeypatch, routing.NoRoute("none"), 0.1)
        with pytest.raises(routing.NoRoute):
            routing.plan(self.POINTS, "fast")
        stopped = time.monotonic()
        time.sleep(0.2)
        assert ended and isinstance(ended[0], routing.PlanCancelled), ended
        assert calls and not [t for t in calls if t > stopped + 0.03], "one call may finish"
        # The ride's own plan is provisional: no candidate is weighed, and it is let go.
        calls, ended = self.candidate_calls(monkeypatch, {**body(30.0), "provisional": True}, 0.1)
        routing.plan(self.POINTS, "fast")
        stopped = time.monotonic()
        time.sleep(0.2)
        assert ended and isinstance(ended[0], routing.PlanCancelled), ended
        assert calls and not [t for t in calls if t > stopped + 0.03]

    def test_a_candidate_not_done_by_the_deadline_makes_no_router_call_after(
        self, monkeypatch
    ) -> None:
        """The ride's own plan is slow: the candidate is waited for to the plan's deadline's
        end, then given up, and ends at its next call."""
        calls, ended = self.candidate_calls(monkeypatch, body(30.0), 0.1)

        def out_of_time(future, timeout=None):
            # The wait to the plan's deadline's end runs out (`await_future`'s TimeoutError).
            time.sleep(0.05)
            raise TimeoutError

        monkeypatch.setattr(routing, "await_future", out_of_time)
        answer = routing.plan(self.POINTS, "fast")
        stopped = time.monotonic()
        time.sleep(0.2)
        assert answer["fast_direct"]["candidates"][0] == {"position": 0, "skipped": "failed"}
        assert ended and isinstance(ended[0], routing.PlanCancelled), ended
        assert calls and not [t for t in calls if t > stopped + 0.03]

    def test_the_candidates_time_is_a_phase_of_the_requests_own(self, monkeypatch) -> None:
        self.slow(monkeypatch, body(30.0), body(27.0, stress=0), 0.05)
        recorder = timing.Timings()
        token = timing.start(recorder)
        try:
            routing.plan(self.POINTS, "fast")
        finally:
            timing.stop(token)
        assert "fast" in recorder.phases
        # How long each candidate took, by position, on the header and in the report.
        said = recorder.report()["notes"]["fast"]
        assert said.startswith("p0=") and said.endswith("ms") and " " not in said
        assert f'fast;desc="{said}";dur=' in recorder.header()


class ByPosition:
    """A router that answers by what is asked, never by order (the pool asks in any order):
    /route by the request's `use_roads` (the slider position), /trace_attributes by shape."""

    def __init__(self, routes: dict) -> None:
        self.routes = routes
        self.lock = threading.Lock()
        self.calls: list[tuple[str, float | None]] = []
        self.threads: set[str] = set()

    def __call__(self, url: str, payload: dict, timeout: float) -> dict:
        endpoint = url.rsplit("/", 1)[1]
        use_roads = (payload.get("costing_options") or {}).get("bicycle", {}).get("use_roads")
        with self.lock:
            self.calls.append((endpoint, use_roads))
            self.threads.add(threading.current_thread().name.split("_")[0])
        time.sleep(0.01)
        if endpoint == "route":
            seconds, edges = self.routes[use_roads]
            answer = route_answer([(VERTICES, 2.2, [10.0, 20.0, 15.0, 30.0])])
            answer["trip"]["summary"]["time"] = answer["trip"]["legs"][0]["summary"]["time"] = (
                seconds
            )
            # The edges ride back with the trace of this position's costing.
            self.edges = {**getattr(self, "edges", {}), use_roads: edges or STANDARD_EDGES}
            return answer
        return trace_answer(VERTICES, self.edges[use_roads])


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("weekday_clock")
class TestTheSameAnswerBesideOrInTurn:
    """Round 4 (speed): whole plans through the API, the pool off and on. The same router
    calls are made (in another order), the same candidates are weighed and the same route
    answers, field for field."""

    def answers(self, client, monkeypatch, settings, routes: dict) -> dict:
        out = {}
        for size in (1, 3):
            settings.ROUTER_PARALLEL_CALLS = size
            fake = ByPosition(routes)
            monkeypatch.setattr(routing, "_transport", fake)
            response = post(client, good_body("fast"))
            assert response.status_code == 200, response.content
            out[size] = (response.json(), fake)
        return out

    def test_the_most_direct_route_wins_the_same_way(
        self, client, segments, monkeypatch, settings
    ) -> None:
        own, direct = presets.use_roads_for(10), presets.use_roads_for(0)
        got = self.answers(
            client, monkeypatch, settings, {own: (220.0, None), direct: (100.0, None)}
        )
        (in_turn, serial), (beside, pooled) = got[1], got[3]
        assert in_turn["fast_direct"]["taken"] == 0
        assert [c["position"] for c in in_turn["fast_direct"]["candidates"]] == [0]
        assert beside == in_turn
        assert sorted(pooled.calls) == sorted(serial.calls)
        assert serial.threads == {"MainThread"} and "router" in pooled.threads

    def test_the_halfway_route_wins_the_same_way_where_the_direct_one_cannot_be_weighed(
        self, client, segments, monkeypatch, settings
    ) -> None:
        own, middle, direct = (presets.use_roads_for(p) for p in (10, 5, 0))
        # The most direct route rides a way the table does not know: more unknown metres
        # than the ride's own, so it is not weighed, and the halfway position is planned.
        unknown = [(101, 0, 1, 0.9), (909, 1, 4, 1.3)]
        routes = {own: (220.0, None), middle: (120.0, None), direct: (90.0, unknown)}
        got = self.answers(client, monkeypatch, settings, routes)
        (in_turn, serial), (beside, pooled) = got[1], got[3]
        info = in_turn["fast_direct"]
        assert info["taken"] == 5
        assert [(c["position"], c["skipped"]) for c in info["candidates"]] == [
            (0, "unrated"),
            (5, None),
        ]
        assert beside == in_turn
        assert sorted(pooled.calls) == sorted(serial.calls)


class TestOneSetOfLocateAnswers:
    """Round 4 (speed): Fast's own plan and its candidates keep one set of `/locate` answers
    (`routing._located_shared`), keyed by what was asked, so a junction one plan located is
    not asked about again by the next. Every other plan keeps its own, as before."""

    def kept(self, monkeypatch, name: str, **kwargs) -> list:
        seen: list = []

        def round_(points, preset_name, long_ride, started, dials, quick, candidates, **kw):
            seen.append((dials.stress, kw["located"]))
            return {**body(30.0 if dials.stress is None else 29.9), "provisional": quick}

        monkeypatch.setattr(routing, "_plan_round", round_)
        routing.plan(TestThePlan.POINTS, name, **kwargs)
        return seen

    def test_fasts_plans_share_them(self, monkeypatch) -> None:
        seen = self.kept(monkeypatch, "fast")
        assert sorted(str(position) for position, _located in seen) == ["0", "None"]
        assert seen[0][1] is seen[1][1]

    def test_another_ride_and_a_quick_ask_keep_their_own(self, monkeypatch) -> None:
        first = self.kept(monkeypatch, "default")
        second = self.kept(monkeypatch, "default")
        assert len(first) == len(second) == 1 and first[0][1] is not second[0][1]
        assert routing._located_shared.get() is None
        quick = self.kept(monkeypatch, "fast", quick=True)
        again = self.kept(monkeypatch, "fast", quick=True)
        assert quick[0][1] is not again[0][1]

    def test_a_later_plan_on_the_same_thread_reads_no_shared_answers(self, monkeypatch) -> None:
        """Fast's set ends with its plan: a later plan on the same thread and context (another
        rider's, after a map reload) never reads it. `plan.__wrapped__`, so the plan's own
        reset is what is checked, not the copy of the context `plan` runs in."""
        seen: list = []

        def round_(points, preset_name, long_ride, started, dials, quick, candidates, **kw):
            seen.append((preset_name, dict(kw["located"]), routing._located_shared.get()))
            # An answer Fast's plans located, before the map was reloaded.
            kw["located"][("standard", "bicycle", -77.0, 38.9, 5)] = {"stale": True}
            return {**body(30.0 if dials.stress is None else 29.9), "provisional": quick}

        monkeypatch.setattr(routing, "_plan_round", round_)
        in_this_context = routing.plan.__wrapped__
        in_this_context(TestThePlan.POINTS, "fast")
        assert routing._located_shared.get() is None
        in_this_context(TestThePlan.POINTS, "default")
        assert [name for name, _located, _shared in seen][-1] == "default"
        _name, located, shared = seen[-1]
        assert shared is None and located == {}

    def test_an_answer_is_keyed_by_what_was_asked_never_by_the_plans_position(self) -> None:
        asked: list = []

        def call(variant, endpoint, payload, deadline):
            asked.append([(p["lon"], p["lat"]) for p in payload["locations"]])
            return [{"edges": [], "nodes": []} for _ in payload["locations"]]

        located: dict = {}
        deadline = routing.Deadline(routing.clock() + 30, 10)
        payload = {
            "costing": "bicycle",
            "locations": [{"lon": -77.0, "lat": 38.9, "radius": 5}],
        }
        more = {
            **payload,
            "locations": [*payload["locations"], {"lon": -77.1, "lat": 38.9, "radius": 5}],
        }
        with unittest.mock.patch.object(routing, "_call", call):
            first = refine.locator("standard", deadline, located)(payload)
            second = refine.locator("standard", deadline, located)(more)
            as_a_car = refine.locator("standard", deadline, located)({**payload, "costing": "auto"})
            other_graph = refine.locator("weekend", deadline, located)(payload)
        # The second plan asks only for the junction the first did not; a car's answer and
        # another graph's are other questions.
        assert asked == [[(-77.0, 38.9)], [(-77.1, 38.9)], [(-77.0, 38.9)], [(-77.0, 38.9)]]
        assert second[0] is first[0] and len(as_a_car) == len(other_graph) == 1


# ---- The R5 residual panel, Fast finding 1 (2026-12-11): the cap and the sidewalk --------------

# A line due west from the plan's start, about 3.46 km, a vertex every 0.0002 degrees (17 m).
LINE = [[round(-77.0 - 0.0002 * i, 6), 38.9] for i in range(201)]


def walked(minutes: float, busy: tuple[float, float], tier: int = 4, sidewalk: bool = True) -> dict:
    """A plan's answer on LINE, calm but for `busy` (from_m, to_m) at `tier`, a sidewalk or not."""
    start, end = busy
    spans = [
        {"from_m": 0.0, "to_m": start, "tier": 1},
        {"from_m": start, "to_m": end, "tier": tier, **({"sidewalk": True} if sidewalk else {})},
        {"from_m": end, "to_m": 3400.0, "tier": 1},
    ]
    return {**body(minutes), "stress_spans": spans, "geometry": {"coordinates": LINE}}


class TestTheReadingSaysWhichTestRefused:
    def test_time_and_the_avoid_cap_are_told_apart(self) -> None:
        own = spanned(60.0)
        slow = presets.fast_direct_reading(spanned(59.5), own)
        assert slow["refused"] == "time" and not slow["wins"]
        capped = presets.fast_direct_reading(spanned(40.0, (0.5, 5, False)), own)
        assert capped["refused"] == "avoid_cap" and not capped["wins"]
        assert capped["avoid_added_m"] == pytest.approx(0.5 * MILE, abs=0.1)
        assert capped["sidewalk_avoid_added_m"] == 0.0
        assert presets.fast_direct_reading(spanned(40.0), own)["refused"] is None

    def test_the_cap_reads_avoid_road_only_sidewalk_stays_in_the_run_price(self) -> None:
        """The R7 panel, Fast finding 1 (Bethesda to Poolesville: 64 minutes refused over 666 m
        of sidewalk): sidewalk rated LTS 4 is charged by the run price at the Avoid weight and
        is not in the flat quarter-mile cap; road rated Avoid still is."""
        own = spanned(60.0)
        on_sidewalk = presets.fast_direct_reading(walked(40.0, (1000.0, 1600.0)), own)
        assert on_sidewalk["refused"] is None and on_sidewalk["wins"]
        assert on_sidewalk["sidewalk_avoid_added_m"] == 600.0
        assert on_sidewalk["road_avoid_added_m"] == 0.0
        assert on_sidewalk["avoid_cap_m"] == pytest.approx(presets.FAST_DIRECT_LTS4_M, abs=0.1)
        # Charged at the Avoid weight all the same: more asked than the road beside it.
        beside = presets.fast_direct_reading(walked(40.0, (1000.0, 1600.0), 4, False), own)
        assert on_sidewalk["needed_s"] > beside["needed_s"]
        assert on_sidewalk["added_busy_m"] == pytest.approx(
            presets.FAST_DIRECT_AVOID_WEIGHT * 600.0, abs=0.1
        )
        # Taken with more than the quarter mile of it: worth one ask off it.
        assert presets.fast_direct_off_sidewalk_worth(on_sidewalk)
        short = presets.fast_direct_reading(walked(40.0, (1000.0, 1300.0)), own)
        assert short["wins"] and not presets.fast_direct_off_sidewalk_worth(short)
        # True Avoid road: the cap holds, nothing to ask.
        on_avoid = presets.fast_direct_reading(walked(40.0, (1000.0, 1600.0), 5, False), own)
        assert on_avoid["refused"] == "avoid_cap"
        assert on_avoid["road_avoid_added_m"] == 600.0
        assert not presets.fast_direct_off_sidewalk_worth(on_avoid)
        # Refused on time: no ask either.
        slow = presets.fast_direct_reading(walked(59.9, (1000.0, 1600.0)), own)
        assert slow["refused"] == "time"
        assert not presets.fast_direct_off_sidewalk_worth(slow)

    def test_the_points_left_out_are_on_that_sidewalk_and_clear_of_the_plans_own(self) -> None:
        found = routing._fast_sidewalk_points(walked(40.0, (1000.0, 1600.0)), TestThePlan.POINTS)
        assert 12 <= len(found) <= 16
        from routemaker.geo import Point, haversine

        start = Point(*LINE[0])
        along = [haversine(start, Point(*p)) for p in found]
        assert all(990.0 <= m <= 1610.0 for m in along)
        assert all(b - a >= 35.0 for a, b in zip(along, along[1:], strict=False))
        # Within 300 m of a point of the plan's: none.
        near = walked(40.0, (100.0, 600.0))
        assert all(
            haversine(start, Point(*p)) >= 300.0
            for p in routing._fast_sidewalk_points(near, TestThePlan.POINTS)
        )


class TestOffTheSidewalk:
    POINTS = TestThePlan.POINTS

    @pytest.fixture(autouse=True, params=["beside", "in_turn"])
    def pool(self, request, settings):
        settings.ROUTER_PARALLEL_CALLS = 3 if request.param == "beside" else 1
        return request.param

    def plans(self, monkeypatch, own: dict, by_position: dict, off: dict | None) -> list:
        asked: list = []

        def planned(points, preset_name, long_ride, started, dials, quick, candidates):
            asked.append((dials.stress, dials.exclude_points))
            if dials.stress is None:
                return own
            if dials.exclude_points:
                assert off is not None
                return off
            return by_position[dials.stress]

        monkeypatch.setattr(routing, "_plan_graphs", planned)
        return asked

    def test_a_candidate_taken_on_a_long_sidewalk_is_asked_once_more_off_it(
        self, monkeypatch
    ) -> None:
        # It saves the time its busy road asks with 600 m of LTS 4 sidewalk in it: taken, and
        # the same route on the road beside (a minute slower, LTS 4 not Avoid weight) wins by
        # more, so that is answered.
        own = spanned(60.0)
        direct = walked(40.0, (1000.0, 1600.0))
        beside = walked(40.2, (1000.0, 1600.0), 4, False)
        asked = self.plans(monkeypatch, own, {0: direct, 5: spanned(59.9)}, beside)
        answer = routing.plan(self.POINTS, "fast")
        assert answer["duration_s"] == 40.2 * 60
        info = answer["fast_direct"]
        assert info["taken"] == 0
        first, again = info["candidates"][:2]
        assert first["wins"] and first["refused"] is None
        assert first["avoid_added_m"] == 600.0 and first["sidewalk_avoid_added_m"] == 600.0
        assert first["road_avoid_added_m"] == 0.0
        assert again["off_sidewalk"] and again["position"] == 0 and again["wins"]
        assert again["saved_s"] - again["needed_s"] > first["saved_s"] - first["needed_s"]
        excluded = [points for _stress, points in asked if points]
        assert len(excluded) == 1
        assert excluded[0] == tuple(routing._fast_sidewalk_points(direct, self.POINTS))
        assert answer["dials"]["stress"] == 10

    def test_the_sidewalk_route_is_kept_where_the_road_beside_it_wins_by_less(
        self, monkeypatch
    ) -> None:
        own = spanned(60.0)
        direct = walked(40.0, (1000.0, 1600.0))
        beside = walked(45.0, (1000.0, 1600.0), 4, False)
        self.plans(monkeypatch, own, {0: direct, 5: spanned(59.9)}, beside)
        answer = routing.plan(self.POINTS, "fast")
        assert answer["duration_s"] == 40.0 * 60
        assert answer["fast_direct"]["taken"] == 0

    def test_one_capped_for_avoid_road_is_not_asked_again(self, monkeypatch) -> None:
        own = spanned(60.0)
        direct = walked(40.0, (1000.0, 1600.0), 5, False)
        asked = self.plans(monkeypatch, own, {0: direct, 5: spanned(59.9)}, None)
        answer = routing.plan(self.POINTS, "fast")
        assert answer is own
        assert not any(points for _stress, points in asked)
        first = answer["fast_direct"]["candidates"][0]
        assert first["refused"] == "avoid_cap" and first["road_avoid_added_m"] == 600.0

    def test_the_halfway_position_is_asked_off_its_sidewalk_where_it_leads(
        self, monkeypatch
    ) -> None:
        # The R7 panel: the ask was once a plan, so position 5 never had one. The most direct
        # route loses on time here; the halfway one is taken on its sidewalk, then asked off.
        own = spanned(60.0)
        halfway = walked(40.0, (1000.0, 1600.0))
        beside = walked(40.2, (1000.0, 1600.0), 4, False)
        asked = self.plans(
            monkeypatch, own, {0: spanned(58.5, (3.0, 4, False)), 5: halfway}, beside
        )
        answer = routing.plan(self.POINTS, "fast")
        info = answer["fast_direct"]
        assert info["taken"] == 5 and answer["duration_s"] == 40.2 * 60
        offs = [c for c in info["candidates"] if c.get("off_sidewalk")]
        assert [c["position"] for c in offs] == [5]
        assert len([points for _stress, points in asked if points]) == 1

    def test_one_that_does_not_lead_is_not_asked_off_its_sidewalk(self, monkeypatch) -> None:
        # No plan is spent on a route that would not be answered: position 5 wins by less
        # than position 0 does, so only position 0 is asked off its sidewalk.
        own = spanned(60.0)
        direct = walked(40.0, (1000.0, 1600.0))
        asked = self.plans(monkeypatch, own, {0: direct, 5: walked(45.0, (1000.0, 1600.0))}, direct)
        answer = routing.plan(self.POINTS, "fast")
        assert answer["fast_direct"]["taken"] == 0
        assert len([points for _stress, points in asked if points]) == 1

    def test_no_points_clear_of_the_plans_own_no_ask(self, monkeypatch) -> None:
        own = spanned(60.0)
        direct = walked(40.0, (1000.0, 1600.0))
        asked = self.plans(monkeypatch, own, {0: direct, 5: spanned(59.9)}, direct)
        monkeypatch.setattr(routing, "_fast_sidewalk_points", lambda body, points: [])
        routing.plan(self.POINTS, "fast")
        assert not any(points for _stress, points in asked)


@pytest.mark.django_db
def test_a_plans_points_left_out_reach_the_router(segments, router) -> None:
    fake = router(standard_router())
    left_out = ((-77.032, 38.9),)
    routing.plan(
        [list(VERTICES[0]), list(VERTICES[-1])], "default",
        dials=routing.Dials(exclude_points=left_out),
    )  # fmt: skip
    routes = [payload for url, payload in fake.calls if url.endswith("route")]
    assert routes and routes[0]["exclude_locations"] == [{"lon": -77.032, "lat": 38.9}]


# ---- Round 10 (the r9 panel of 2026-12-11, Fast 1): a real middle route ------------------------


def on_road(minutes: float, busy: tuple[float, float] | None, line=LINE) -> dict:
    """A plan's answer on `line`, calm but for `busy` (from_m, to_m) of LTS 4 road."""
    if busy is None:
        spans = [{"from_m": 0.0, "to_m": 3400.0, "tier": 1}]
    else:
        spans = [
            {"from_m": 0.0, "to_m": busy[0], "tier": 1},
            {"from_m": busy[0], "to_m": busy[1], "tier": 4},
            {"from_m": busy[1], "to_m": 3400.0, "tier": 1},
        ]
    return {**body(minutes), "stress_spans": spans, "geometry": {"coordinates": line}}


# The ride's own line and a third one, each apart from LINE.
OWN_LINE = [[x, 38.91] for x, _y in LINE]
BETWEEN_LINE = [[x, 38.905] for x, _y in LINE]


class TestARealMiddleRoute:
    """Tenleytown to Georgetown waterfront with ice "likely": all of Wisconsin Avenue (3,799 m
    of LTS 4) won over the ride's own route, and the halfway position had answered with the
    ride's own route, so no route between the two was weighed. The most direct position is
    planned once more with its long busy runs left out, and weighed at the same prices."""

    POINTS = TestThePlan.POINTS

    @pytest.fixture(autouse=True, params=["beside", "in_turn"])
    def pool(self, request, settings):
        settings.ROUTER_PARALLEL_CALLS = 3 if request.param == "beside" else 1
        return request.param

    def plans(self, monkeypatch, own, direct, halfway, between) -> list:
        asked: list = []

        def planned(points, preset_name, long_ride, started, dials, quick, candidates):
            asked.append((dials.stress, dials.exclude_points))
            if dials.stress is None:
                return own
            if dials.exclude_points:
                if isinstance(between, Exception):
                    raise between
                return between
            found = direct if dials.stress == presets.STRESS_MIN else halfway
            if isinstance(found, Exception):
                raise found
            return found

        monkeypatch.setattr(routing, "_plan_graphs", planned)
        return asked

    def test_the_busy_spans_are_the_unbroken_runs_past_the_free_quarter_mile(self) -> None:
        assert presets.fast_busy_spans(on_road(40.0, (600.0, 3000.0))) == [(600.0, 3000.0)]
        # A quarter mile or less of it is the free part: nothing to leave out.
        assert presets.fast_busy_spans(on_road(40.0, (600.0, 1000.0))) == []
        # A run is unbroken across its spans, whatever their levels from LTS 4 up.
        joined = on_road(40.0, (600.0, 800.0))
        joined["stress_spans"].insert(2, {"from_m": 800.0, "to_m": 1100.0, "tier": 5})
        joined["stress_spans"][3]["from_m"] = 1100.0
        assert presets.fast_busy_spans(joined) == [(600.0, 1100.0)]
        assert presets.fast_busy_spans(body(40.0)) == []

    def test_the_points_cover_the_whole_run_however_long(self) -> None:
        from core import fit_round
        from routemaker.geo import Point, haversine

        found = routing._fast_busy_points(on_road(40.0, (400.0, 3100.0)), self.POINTS)
        start = Point(*LINE[0])
        along = [haversine(start, Point(*p)) for p in found]
        assert 0 < len(found) <= fit_round.POINTS_PER_ROUND
        # 2,700 m over 60 points: about 45 m apart, to the run's far end.
        assert along[0] < 500.0 and along[-1] > 3000.0
        assert all(
            b - a >= fit_round.SAMPLE_M - 5.0 for a, b in zip(along, along[1:], strict=False)
        )

    def test_a_middle_route_is_asked_where_halfway_is_the_rides_own_and_wins_by_more(
        self, monkeypatch
    ) -> None:
        # The most direct route saves 20 minutes on 2,400 m of LTS 4 (it wins: about 6
        # minutes asked). Halfway answers with the ride's own route. The route off that run
        # saves 16 minutes with no LTS 4: the larger margin, so it is answered.
        own = on_road(60.0, None, OWN_LINE)
        direct = on_road(40.0, (600.0, 3000.0))
        between = on_road(44.0, None, BETWEEN_LINE)
        asked = self.plans(monkeypatch, own, direct, own, between)
        answer = routing.plan(self.POINTS, "fast")
        info = answer["fast_direct"]
        first, half, middle = info["candidates"]
        assert first["wins"] and first["needed_s"] > presets.FAST_DIRECT_SAVES_S
        assert half["saved_s"] == 0.0 and not half["wins"]
        assert middle["off_busy"] and middle["position"] == presets.STRESS_MIN and middle["wins"]
        assert middle["saved_s"] - middle["needed_s"] > first["saved_s"] - first["needed_s"]
        assert answer["duration_s"] == 44.0 * 60 and info["taken"] == presets.STRESS_MIN
        left_out = routing._fast_busy_points(direct, self.POINTS)
        assert info["middle"] == {
            "asked": True, "taken": True, "why": None, "points": len(left_out),
        }  # fmt: skip
        excluded = [points for _stress, points in asked if points]
        assert left_out and excluded == [tuple(left_out)]
        # The rider's own position on the answer, and the route it replaced.
        assert answer["dials"]["stress"] == 10
        assert info["own"]["duration_s"] == 60.0 * 60

    def test_the_arterial_is_kept_where_the_middle_route_wins_by_less(self, monkeypatch) -> None:
        own = on_road(60.0, None, OWN_LINE)
        direct = on_road(40.0, (600.0, 3000.0))
        self.plans(monkeypatch, own, direct, own, on_road(52.0, None, BETWEEN_LINE))
        answer = routing.plan(self.POINTS, "fast")
        info = answer["fast_direct"]
        assert answer["duration_s"] == 40.0 * 60 and info["taken"] == presets.STRESS_MIN
        assert info["candidates"][-1]["off_busy"] and info["candidates"][-1]["wins"]
        assert info["middle"]["asked"] and not info["middle"]["taken"]
        assert info["middle"]["why"] == "margin"

    def test_a_middle_route_can_win_where_the_arterial_did_not(self, monkeypatch) -> None:
        # The r7 panel's "all of the arterial or none": the direct route saves 5 minutes on
        # 2,400 m of LTS 4 (refused: about 6 asked), halfway is the ride's own, and the
        # route off the run saves 3 minutes with none.
        own = on_road(60.0, None, OWN_LINE)
        direct = on_road(55.0, (600.0, 3000.0))
        self.plans(monkeypatch, own, direct, own, on_road(57.0, None, BETWEEN_LINE))
        answer = routing.plan(self.POINTS, "fast")
        info = answer["fast_direct"]
        assert info["candidates"][0]["refused"] == "time"
        assert answer["duration_s"] == 57.0 * 60 and info["middle"]["taken"]

    def test_no_ask_where_halfway_gave_a_route_of_its_own(self, monkeypatch) -> None:
        own = on_road(60.0, None, OWN_LINE)
        direct = on_road(40.0, (600.0, 3000.0))
        asked = self.plans(
            monkeypatch, own, direct, on_road(50.0, (600.0, 1500.0), BETWEEN_LINE), None
        )
        answer = routing.plan(self.POINTS, "fast")
        assert not any(points for _stress, points in asked)
        assert answer["fast_direct"]["middle"] == {
            "asked": False, "taken": False, "why": "halfway_route",
        }  # fmt: skip

    def test_every_other_way_out_says_why(self, monkeypatch) -> None:
        own = on_road(60.0, None, OWN_LINE)
        busy = on_road(40.0, (600.0, 3000.0))

        def why(direct, halfway, between=None):
            asked = self.plans(monkeypatch, own, direct, halfway, between)
            info = routing.plan(self.POINTS, "fast")["fast_direct"]
            return info["middle"]["why"], [points for _stress, points in asked if points]

        # The most direct route saves under a minute; or asks nothing for its busy road.
        assert why(on_road(59.5, (600.0, 3000.0)), own) == ("saves_little", [])
        assert why(on_road(40.0, (600.0, 900.0)), own) == ("no_busy_run", [])
        # It could not be planned.
        assert why(routing.RouterUnavailable("down"), own) == ("no_direct", [])
        # The router answers the ask with the arterial again, or the ride's own route.
        said, left_out = why(busy, own, busy)
        assert said == "same_route" and len(left_out) == 1
        assert why(busy, own, own)[0] == "same_route"
        # The plan with the runs left out fails: the route weighed before it stands.
        assert why(busy, own, routing.RouterUnavailable("down"))[0] == "failed"
        # No point of its busy runs is clear of the plan's own points: nothing to leave out.
        monkeypatch.setattr(routing, "_fast_busy_points", lambda body, points: [])
        assert why(busy, own) == ("no_points", [])

    def test_no_time_left_no_ask_and_the_answer_says_so(self, monkeypatch) -> None:
        own = on_road(60.0, None, OWN_LINE)
        direct = on_road(40.0, (600.0, 3000.0))
        asked = self.plans(monkeypatch, own, direct, own, on_road(44.0, None, BETWEEN_LINE))
        real = routing._fast_middle_why
        ends: list = []

        def then_late(weighed, own_, halfway):
            # The halfway position is read; then the plan's time for candidates is gone.
            monkeypatch.setattr(routing, "FAST_CANDIDATE_MIN_S", 1e9)
            ends.append(True)
            return real(weighed, own_, halfway)

        monkeypatch.setattr(routing, "_fast_middle_why", then_late)
        answer = routing.plan(self.POINTS, "fast")
        info = answer["fast_direct"]
        assert ends and not any(points for _stress, points in asked)
        assert info["middle"]["why"] == "time" and info["limited"] == "time"
        assert answer["duration_s"] == 40.0 * 60
