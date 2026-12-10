"""Fast, "as direct as possible" (the owner, 2026-11-20: "Make fast faster"): a Fast ride at its
own traffic position is planned at the most direct end of the slider too, and that route taken
where the time it saves door to door is worth the LTS 4 it adds: a minute, and four minutes
more for each busy mile past the first quarter mile."""

from __future__ import annotations

import pytest

from core import presets, routing


def body(minutes: float, lts4_m: float = 0.0, avoid_m: float = 0.0, stress: int = 10) -> dict:
    return {
        "duration_s": minutes * 60.0,
        "stress_m": {"1": 5000.0, "4": lts4_m, "5": avoid_m},
        "dials": {"stress": stress, "hills": 40},
    }


class TestTheRule:
    def test_a_minute_quicker_and_no_busier_wins(self) -> None:
        assert presets.fast_direct_wins(body(29.0), body(30.0))
        assert not presets.fast_direct_wins(body(29.5), body(30.0))
        assert not presets.fast_direct_wins(body(31.0), body(30.0))

    def test_a_quarter_mile_of_added_lts_4_or_avoid_is_free(self) -> None:
        own = body(30.0, lts4_m=100.0)
        assert presets.fast_direct_wins(body(29.0, lts4_m=500.0), own)
        assert presets.fast_direct_wins(body(29.0, lts4_m=100.0, avoid_m=400.0), own)

    def test_each_busy_mile_past_it_must_save_four_minutes(self) -> None:
        mile = 1609.344
        own = body(30.0, lts4_m=100.0)
        two_more = 100.0 + 402.336 + 2 * mile
        # Two charged miles ask 8 minutes on top of the first one.
        assert presets.fast_direct_wins(body(20.9, lts4_m=two_more), own)
        assert not presets.fast_direct_wins(body(21.5, lts4_m=two_more), own)
        # Avoid counts as LTS 4 does.
        assert not presets.fast_direct_wins(body(21.5, lts4_m=100.0, avoid_m=two_more - 100.0), own)

    @pytest.mark.parametrize(
        ("own_min", "direct_min", "own_mi", "direct_mi"),
        # The route-fitness review's suburban trips (2026-12-10, finding 1), which the flat
        # quarter mile refused: Glenmont to Olney, Wheaton to Rockville, Laurel to College Park.
        [(73, 51, 0.3, 2.3), (61, 46, 0.2, 3.8), (89, 76, 0.7, 2.8)],
    )
    def test_the_suburban_direct_road_wins_where_it_saves_enough(
        self, own_min, direct_min, own_mi, direct_mi
    ) -> None:
        mile = 1609.344
        assert presets.fast_direct_wins(
            body(direct_min, lts4_m=direct_mi * mile), body(own_min, lts4_m=own_mi * mile)
        )

    def test_a_few_minutes_for_miles_of_lts_4_loses(self) -> None:
        mile = 1609.344
        assert not presets.fast_direct_wins(body(56.0, lts4_m=3.0 * mile), body(60.0))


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

    def test_no_second_plan_once_half_the_time_is_gone(self, monkeypatch) -> None:
        asked = self.plans(monkeypatch, body(30.0), body(20.0, stress=0))
        started = routing.clock() - routing.PLAN_BUDGET_S / 2
        assert routing.plan(self.POINTS, "fast", started=started)["duration_s"] == 30.0 * 60
        assert len(asked) == 1

    def test_a_direct_plan_cut_short_never_wins(self, monkeypatch) -> None:
        own = body(30.0)
        asked: list = []

        def planned(points, preset_name, long_ride, started, dials, quick, candidates):
            asked.append(dials.stress)
            if len(asked) == 2:
                routing.timing.record_call(1.0, failed=True)
                return body(20.0, stress=0)
            return own

        monkeypatch.setattr(routing, "_plan_graphs", planned)
        assert routing.plan(self.POINTS, "fast") is own

    def test_the_slider_set_to_fasts_own_start_counts_as_its_own_position(
        self, monkeypatch
    ) -> None:
        asked = self.plans(monkeypatch, body(30.0), body(20.0, stress=0))
        routing.plan(self.POINTS, "fast", dials=routing.Dials(stress=10))
        assert len(asked) == 2
