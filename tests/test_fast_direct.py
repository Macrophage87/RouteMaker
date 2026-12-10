"""Fast, "as direct as possible" (the owner, 2026-11-20: "Make fast faster", with "some
reduction for LTS 4+"): a Fast ride at its own traffic position is planned at the most direct
end of the slider too, and that route taken where the time it saves door to door is worth the
LTS 4 it adds: a minute, and for each unbroken busy run four minutes for its first mile, six
for its second and eight for each mile past, a quarter mile's worth free; LTS 4.5 and Avoid
count for more, and a sidewalk rated LTS 4 in a run longer than a connector counts as Avoid.
The position halfway is weighed the same way where the direct route loses or pays for busy
road, and of two that win the larger margin is taken."""

from __future__ import annotations

import pytest

from core import presets, routing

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
        assert read == {"saved_s": 120.0, "added_busy_m": 0.0, "needed_s": 60.0, "wins": True}

    def test_a_long_sidewalk_rated_lts_4_counts_as_avoid(self) -> None:
        # Fast's own ranking counts a sidewalk longer than a connector as Avoid
        # (EXPOSURE_OFF_SIDEWALKS): so does the trade, in its weight and in the Avoid cap.
        own = spanned(60.0)
        road = spanned(40.0, (0.3, 4, False))
        walk = spanned(40.0, (0.3, 4, False))
        walk["stress_spans"][1]["sidewalk"] = True
        assert presets.fast_direct_reading(road, own)["wins"]
        read = presets.fast_direct_reading(walk, own)
        assert read["added_busy_m"] == pytest.approx(1.5 * 0.3 * MILE, abs=0.1)
        assert read["saved_s"] > read["needed_s"]
        assert not read["wins"]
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
        # Three stretches in a row, 450 m together: all of it Avoid, past the quarter mile.
        read = presets.fast_direct_reading(walked((150.0, 4), (150.0, 4), (150.0, 4)), own)
        assert read["added_busy_m"] == 675.0 and not read["wins"]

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


class TestThePlan:
    POINTS = [[-77.0, 38.9], [-77.04, 38.9]]

    def plans(self, monkeypatch, own: dict, direct: dict | Exception) -> list:
        asked: list = []

        def planned(points, preset_name, long_ride, started, dials, quick, candidates):
            asked.append((preset_name, dials.stress, quick))
            if dials.stress == presets.STRESS_MIN and asked[0] != asked[-1]:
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
        assert asked == [("fast", None, False), ("fast", 0, False)]
        assert answer["duration_s"] == 27.0 * 60
        # The slider the rider sees stays where Fast starts.
        assert answer["dials"]["stress"] == 10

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
        assert answer["fast_direct"] == {"taken": None, "limited": "time", "candidates": []}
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
        assert asked == [None, 0]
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
        assert asked == [None, 0, 5]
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
        assert asked == [None, 0]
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
        assert asked == [None, 0, 5]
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
            assert asked == [None, 0, 5]
            assert answer["duration_s"] == 160.0 * 60
            assert answer["fast_direct"]["taken"] == 0
            assert answer["dials"]["stress"] == 10
            assert direct["dials"]["stress"] == 10

    def test_no_time_for_the_middle_keeps_the_direct_route_that_won_and_says_so(
        self, monkeypatch
    ) -> None:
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
        assert asked == [None, 0]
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
