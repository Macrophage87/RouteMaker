# ruff: noqa: F811 (the route tests' fixtures, imported by name)
"""A ride's re-route turns round only where that saves half a mile (the owner, 2026-10-18:
"Penalize U turns. Basically you'd have to save about half a mile on that road for it to make
sense", "For rerouting").

The router is the fake of tests/test_route_api.py; its route sets off east (bearing 90)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test_route_api import (  # noqa: F401 (fixtures)
    good_body,
    post,
    router,
    segments,
    standard_router,
)

from core import routing

pytestmark = pytest.mark.usefixtures("weekday_clock")

db = pytest.mark.django_db


def routes(fake) -> list[dict]:
    return [call[1] for call in fake.calls if "locations" in call[1]]


@db
class TestThroughTheApi:
    def test_a_route_that_sets_off_ahead_is_planned_once(self, client, segments, router) -> None:
        fake = router(standard_router())
        response = post(client, {**good_body(), "heading": 85})
        assert response.status_code == 200, response.content
        assert all("heading" not in r["locations"][0] for r in routes(fake))

    def test_a_held_back_deadline_reaches_the_plan(self, segments, router) -> None:
        """Review 2026-12-02, R8: `_deadline_held_s` ends the plan's own deadline early: held
        back by the whole budget, the plan has no time for its first route."""
        router(standard_router())
        points = good_body()["points"]
        assert routing.plan(points, "default")["distance_m"] > 0
        held = routing._deadline_held_s.set(routing.PLAN_BUDGET_S)
        try:
            with pytest.raises(routing.DeadlineExceeded):
                routing.plan(points, "default")
        finally:
            routing._deadline_held_s.reset(held)

    def test_a_u_turn_start_is_planned_again_setting_off_ahead(
        self, client, segments, router
    ) -> None:
        fake = router(standard_router())
        response = post(client, {**good_body(), "heading": 270})
        assert response.status_code == 200, response.content
        ahead = [r for r in routes(fake) if "heading" in r["locations"][0]]
        assert ahead, "no route was asked to set off ahead"
        assert ahead[0]["locations"][0]["heading"] == 270
        assert ahead[0]["locations"][0]["heading_tolerance"] == routing.HEADING_TOLERANCE_DEG

    def test_ahead_only_reaches_the_plan(self, client, segments, router, monkeypatch) -> None:
        router(standard_router())
        seen: list[routing.Dials] = []
        real = routing.plan_onward

        def spy(points, preset_name, dials=None, **kw):
            seen.append(dials)
            return real(points, preset_name, dials=dials, **kw)

        monkeypatch.setattr(routing, "plan_onward", spy)
        response = post(client, {**good_body(), "heading": 270, "ahead_only": True})
        assert response.status_code == 200, response.content
        assert seen and seen[0].ahead_only is True

    @pytest.mark.parametrize("heading", [-1, 360, "north"])
    def test_a_heading_out_of_range_is_refused(self, client, router, heading) -> None:
        fake = router(standard_router())
        assert post(client, {**good_body(), "heading": heading}).status_code == 400
        assert fake.calls == []


def answer(coords: list[tuple[float, float]], distance_m: float) -> dict:
    return {"geometry": {"coordinates": [list(c) for c in coords]}, "distance_m": distance_m}


# East along a street, then the same street west: 0.001 deg of longitude is about 87 m here.
EAST = [(-77.050, 38.9), (-77.049, 38.9), (-77.040, 38.9)]
WEST = [(-77.050, 38.9), (-77.051, 38.9), (-77.060, 38.9)]


class TestPlanOnward:
    @pytest.fixture
    def planned(self, monkeypatch):
        """routing.plan answers the U-turn without a heading and `ahead` with one."""
        asked: list[routing.Dials] = []

        def install(ahead, tier=None):
            def fake_plan(points, preset_name, dials=None, **_):
                asked.append(dials)
                if dials.heading is None:
                    back = answer(WEST, 2000.0)
                    if tier is not None:
                        back["stress_spans"] = [{"from_m": 0, "to_m": 2000, "tier": tier}]
                    return back
                if isinstance(ahead, Exception):
                    raise ahead
                return ahead

            monkeypatch.setattr(routing, "plan", fake_plan)
            return asked

        return install

    def onward(self, heading=90.0):
        dials = routing.Dials(heading=heading)
        return routing.plan_onward([[-77.05, 38.9], [-77.06, 38.9]], "default", dials=dials)

    def test_the_way_ahead_wins_when_the_u_turn_saves_under_half_a_mile(self, planned) -> None:
        asked = planned(answer(EAST, 2000.0 + 800.0))
        assert self.onward()["geometry"]["coordinates"][1] == list(EAST[1])
        assert [d.heading for d in asked] == [None, 90.0]

    def test_the_u_turn_wins_when_it_saves_half_a_mile(self, planned) -> None:
        planned(answer(EAST, 2000.0 + routing.UTURN_SAVING_M))
        assert self.onward()["geometry"]["coordinates"][1] == list(WEST[1])

    def test_after_two_u_turns_the_way_ahead_wins_whatever_turning_saves(self, planned) -> None:
        # The owner, 2026-10-20: "on the third time assume that the user wants to stay on that path"
        planned(answer(EAST, 2000.0 + 10 * routing.UTURN_SAVING_M))
        dials = routing.Dials(heading=90.0, ahead_only=True)
        onward = routing.plan_onward([[-77.05, 38.9], [-77.06, 38.9]], "default", dials=dials)
        assert onward["geometry"]["coordinates"][1] == list(EAST[1])

    def test_ahead_only_with_no_way_ahead_still_turns_round(self, planned) -> None:
        planned(routing.NoRoute("no route"))
        dials = routing.Dials(heading=90.0, ahead_only=True)
        onward = routing.plan_onward([[-77.05, 38.9], [-77.06, 38.9]], "default", dials=dials)
        assert onward["geometry"]["coordinates"][1] == list(WEST[1])

    def ahead_only(self, **kw):
        dials = routing.Dials(heading=90.0, ahead_only=True, **kw)
        return routing.plan_onward(
            [[-77.05, 38.9], [-77.06, 38.9]], "default", dials=dials, started=123.0
        )

    def test_ahead_only_plans_the_way_ahead_first_and_once(self, planned) -> None:
        # Audit S5 (the owner approved planning ahead first, 2026-10-27): the plan that ignores
        # the heading would almost certainly turn round, and be thrown away.
        asked = planned(answer(EAST, 2000.0 + 10 * routing.UTURN_SAVING_M))
        assert self.ahead_only()["geometry"]["coordinates"][1] == list(EAST[1])
        assert [d.heading for d in asked] == [90.0]

    def test_ahead_only_whose_way_ahead_turns_round_keeps_it_in_one_plan(self, planned) -> None:
        # Audit round 2, R1 option (the owner, 2026-10-27 7:52 PM ET: "make the banked
        # changes"; this replaces the test that planned again without the heading): the route
        # ahead that still turns round is the answer, and no second plan is made.
        asked = planned(answer(WEST, 2100.0))
        assert self.ahead_only()["distance_m"] == 2100.0
        assert [d.heading for d in asked] == [90.0]

    @pytest.mark.parametrize(
        "error",
        [
            routing.NoRoute("no route"),
            routing.DeadlineExceeded(),
            routing.RouterUnavailable("down"),
            routing.TooLong("far"),
        ],
    )
    def test_ahead_only_falls_back_on_any_error(self, planned, error) -> None:
        asked = planned(error)
        assert self.ahead_only()["geometry"]["coordinates"][1] == list(WEST[1])
        assert [d.heading for d in asked] == [90.0, None]

    def test_ahead_only_with_both_plans_failing_raises(self, monkeypatch) -> None:
        def fake_plan(points, preset_name, dials=None, **_):
            raise routing.NoRoute("no route")

        monkeypatch.setattr(routing, "plan", fake_plan)
        with pytest.raises(routing.NoRoute):
            self.ahead_only()

    def test_a_cancel_on_the_second_ahead_only_plan_keeps_no_route(self, monkeypatch) -> None:
        # The second plan runs only after the first failed; a cancel there still stops it.
        def fake_plan(points, preset_name, dials=None, **_):
            if dials.heading is None:
                raise routing.PlanCancelled("replaced")
            raise routing.NoRoute("no route")

        monkeypatch.setattr(routing, "plan", fake_plan)
        with pytest.raises(routing.PlanCancelled):
            self.ahead_only()

    def test_a_cancel_on_the_way_ahead_starts_no_second_plan(self, planned) -> None:
        # A PlanCancelled is a DeadlineExceeded, but the rider has moved on (review of S7).
        asked = planned(routing.PlanCancelled("replaced"))
        with pytest.raises(routing.PlanCancelled):
            self.ahead_only()
        assert [d.heading for d in asked] == [90.0]

    def test_a_cancel_on_the_second_plan_keeps_no_u_turn(self, planned) -> None:
        planned(routing.PlanCancelled("replaced"))
        with pytest.raises(routing.PlanCancelled):
            self.onward()

    def test_ahead_only_keeps_the_plans_clock(self, monkeypatch) -> None:
        clocks: list = []

        def fake_plan(points, preset_name, dials=None, started=None, **_):
            clocks.append(started)
            if dials.heading is not None:
                raise routing.DeadlineExceeded()
            return answer(WEST, 2000.0)

        monkeypatch.setattr(routing, "plan", fake_plan)
        self.ahead_only()
        # Review 2026-12-02, R8: both on the plan's own clock (what is timed from it, Fast's
        # half-budget gate, the segment reads, the weekend twin, is unchanged); only the plan
        # ahead's deadline is held back (`_deadline_held_s`).
        assert clocks == [123.0, 123.0]

    def test_only_the_plan_aheads_deadline_is_held_back(self, monkeypatch) -> None:
        held: list = []

        def fake_plan(points, preset_name, dials=None, started=None, **_):
            held.append(routing._deadline_held_s.get())
            if dials.heading is not None:
                raise routing.DeadlineExceeded()
            return answer(WEST, 2000.0)

        monkeypatch.setattr(routing, "plan", fake_plan)
        self.ahead_only()
        assert held == [routing.AHEAD_FALLBACK_RESERVE_S, 0.0]
        assert routing._deadline_held_s.get() == 0.0

    def test_a_plan_ahead_that_runs_out_of_time_leaves_the_plain_plan_time(
        self, monkeypatch
    ) -> None:
        """Review 2026-12-02, R8: each fake plan runs until its own budget ends; the plain plan
        that follows a plan ahead that ran out must still have time to answer."""
        now = [1000.0]
        monkeypatch.setattr(routing, "clock", lambda: now[0])

        def fake_plan(points, preset_name, dials=None, started=None, **_):
            # As `_plan` sets its deadline.
            ends = (
                started
                + routing.PLAN_BUDGET_S
                - routing.ANSWER_RESERVE_S
                - routing._deadline_held_s.get()
            )
            if dials.heading is not None:
                now[0] = max(now[0], ends)  # the plan ahead used all its time
                raise routing.DeadlineExceeded()
            if now[0] >= ends:
                raise routing.DeadlineExceeded()
            return answer(WEST, 2000.0)

        monkeypatch.setattr(routing, "plan", fake_plan)
        dials = routing.Dials(heading=90.0, ahead_only=True)
        onward = routing.plan_onward(
            [[-77.05, 38.9], [-77.06, 38.9]], "default", dials=dials, started=1000.0
        )
        assert onward["geometry"]["coordinates"][1] == list(WEST[1])

    def test_ahead_only_on_a_loop_is_one_plan_without_the_heading(self, planned) -> None:
        asked = planned(answer(EAST, 1.0))
        self.ahead_only(loop=True)
        assert [d.heading for d in asked] == [None]

    def test_ahead_only_on_a_followed_line_is_one_plan_without_the_heading(self, planned) -> None:
        asked = planned(answer(EAST, 1.0))
        self.ahead_only(follow=((-77.05, 38.9), (-77.06, 38.9)))
        assert [d.heading for d in asked] == [None]

    def test_on_a_busy_road_the_way_ahead_wins_whatever_turning_saves(self, planned) -> None:
        """The owner, 2026-12-16: "U turns are also not really possible on busy roads"."""
        asked = planned(answer(EAST, 2000.0 + 5 * routing.UTURN_SAVING_M), tier=3)
        assert self.onward()["geometry"]["coordinates"][1] == list(EAST[1])
        assert [d.heading for d in asked] == [None, 90.0]

    @pytest.mark.parametrize("tier", [2, None])
    def test_on_a_calm_road_the_u_turn_still_wins(self, planned, tier) -> None:
        planned(answer(EAST, 2000.0 + routing.UTURN_SAVING_M), tier=tier)
        assert self.onward()["geometry"]["coordinates"][1] == list(WEST[1])

    def test_on_a_busy_road_with_no_way_ahead_the_u_turn_is_kept(self, planned) -> None:
        planned(routing.NoRoute("no route"), tier=4)
        assert self.onward()["geometry"]["coordinates"][1] == list(WEST[1])

    def test_on_a_busy_road_a_way_ahead_that_turns_round_keeps_the_u_turn(self, planned) -> None:
        planned(answer(WEST, 2100.0), tier=3)
        assert self.onward()["distance_m"] == 2000.0

    def test_no_way_ahead_keeps_the_u_turn(self, planned) -> None:
        planned(routing.NoRoute("no route"))
        assert self.onward()["geometry"]["coordinates"][1] == list(WEST[1])

    def test_no_time_left_keeps_the_u_turn(self, planned) -> None:
        planned(routing.DeadlineExceeded())
        assert self.onward()["geometry"]["coordinates"][1] == list(WEST[1])

    def test_a_router_that_still_turns_round_keeps_the_shorter_u_turn(self, planned) -> None:
        planned(answer(WEST, 2100.0))
        assert self.onward()["distance_m"] == 2000.0

    def test_without_a_heading_it_is_one_plan(self, planned) -> None:
        asked = planned(answer(EAST, 1.0))
        assert self.onward(heading=None)["geometry"]["coordinates"][1] == list(WEST[1])
        assert len(asked) == 1

    def test_a_loop_is_one_plan(self, planned) -> None:
        asked = planned(answer(EAST, 1.0))
        dials = routing.Dials(heading=90.0, loop=True)
        routing.plan_onward([[-77.05, 38.9], [-77.06, 38.9]], "default", dials=dials)
        assert len(asked) == 1

    def test_a_followed_line_is_one_plan(self, planned) -> None:
        asked = planned(answer(EAST, 1.0))
        dials = routing.Dials(heading=90.0, follow=((-77.05, 38.9), (-77.06, 38.9)))
        routing.plan_onward([[-77.05, 38.9], [-77.06, 38.9]], "default", dials=dials)
        assert len(asked) == 1


class TestTurnsRoundBusy:
    def test_reads_only_the_rider_s_own_road(self) -> None:
        line = answer(WEST, 2000.0)
        line["stress_spans"] = [
            {"from_m": 0, "to_m": 400, "tier": 2},
            {"from_m": 400, "to_m": 2000, "tier": 4},
        ]
        assert not routing.turns_round_busy(line)
        line["stress_spans"][0]["tier"] = 3
        assert routing.turns_round_busy(line)

    def test_avoid_is_busy_and_unknown_is_not(self) -> None:
        line = answer(WEST, 2000.0)
        line["stress_spans"] = [{"from_m": 0, "to_m": 2000, "tier": 5}]
        assert routing.turns_round_busy(line)
        line["stress_spans"] = [{"from_m": 0, "to_m": 2000, "tier": None}]
        assert not routing.turns_round_busy(line)
        assert not routing.turns_round_busy(answer(WEST, 2000.0))


class TestSetsOffBack:
    def test_reads_past_the_snap(self) -> None:
        # A metre east, then west: the snap's wiggle is not the way the route goes.
        line = [(-77.05, 38.9), (-77.04999, 38.9), (-77.051, 38.9)]
        assert routing.sets_off_back(answer(line, 100.0), 90.0)

    def test_a_turn_is_not_a_u_turn(self) -> None:
        north = [(-77.05, 38.9), (-77.05, 38.901)]
        assert not routing.sets_off_back(answer(north, 100.0), 90.0)
        assert routing.sets_off_back(answer(north, 100.0), 180.0)


# The signal ahead, about 300 m east; the route turned round there rides back past the start.
SIGNAL = (-77.0465, 38.9)
AT_SIGNAL = [(-77.050, 38.9), SIGNAL, (-77.050, 38.9), (-77.060, 38.9)]
SPEC = routing.UTURN_SAVING_M


class TestTurnAtSignal:
    """The owner, 2026-12-16: "If it's a busy road, then perhaps a turn around at a signal"."""

    @pytest.fixture
    def planned(self, monkeypatch):
        """routing.plan: the U-turn on a road of `tier`, the way ahead (`ahead_m`, its signal
        `signal`), and the route turned round at the signal (`turned`, an answer or an error)."""
        asked: list[tuple[routing.Dials, float | None]] = []

        def install(ahead_m, turned, signal=SIGNAL, tier=3):
            def fake_plan(points, preset_name, dials=None, started=None, **_):
                asked.append((dials, started))
                if dials.heading is None:
                    back = answer(WEST, 2000.0)
                    back["stress_spans"] = [{"from_m": 0, "to_m": 2000, "tier": tier}]
                    return back
                if dials.turn_at is None:
                    return {**answer(EAST, ahead_m), routing.SIGNAL_AHEAD_KEY: signal}
                if isinstance(turned, Exception):
                    raise turned
                return {**turned, routing.SIGNAL_AHEAD_KEY: None}

            monkeypatch.setattr(routing, "plan", fake_plan)
            return asked

        return install

    def onward(self):
        dials = routing.Dials(heading=90.0)
        return routing.plan_onward(
            [[-77.05, 38.9], [-77.06, 38.9]], "default", dials=dials, started=123.0
        )

    def test_a_busy_road_turns_round_at_the_signal_ahead(self, planned) -> None:
        asked = planned(5000.0, answer(AT_SIGNAL, 2600.0))
        onward = self.onward()
        assert onward["geometry"]["coordinates"][1] == list(SIGNAL)
        assert routing.SIGNAL_AHEAD_KEY not in onward
        assert [d.turn_at for d, _ in asked] == [None, None, SIGNAL]
        assert asked[2][0].heading == 90.0
        # On the re-route's own clock.
        assert asked[2][1] == 123.0
        # Marked where it turns round, about 300 m along: the front end counts it as a U-turn.
        assert onward[routing.TURNS_AT_KEY] == pytest.approx(303, abs=3)

    def test_it_must_still_save_half_a_mile_over_the_way_ahead(self, planned) -> None:
        planned(5000.0, answer(AT_SIGNAL, 5000.0 - SPEC + 1))
        onward = self.onward()
        assert onward["geometry"]["coordinates"][1] == list(EAST[1])
        assert routing.TURNS_AT_KEY not in onward

    def test_with_no_signal_ahead_the_way_ahead_is_kept(self, planned) -> None:
        asked = planned(5000.0, answer(AT_SIGNAL, 2600.0), signal=None)
        onward = self.onward()
        assert onward["geometry"]["coordinates"][1] == list(EAST[1])
        assert routing.SIGNAL_AHEAD_KEY not in onward
        assert len(asked) == 2

    @pytest.mark.parametrize(
        "error", [routing.NoRoute("no route"), routing.DeadlineExceeded(), routing.TooLong("far")]
    )
    def test_anything_that_stops_it_keeps_the_way_ahead(self, planned, error) -> None:
        planned(5000.0, error)
        assert self.onward()["geometry"]["coordinates"][1] == list(EAST[1])

    def test_a_cancel_keeps_no_route(self, planned) -> None:
        planned(5000.0, routing.PlanCancelled("replaced"))
        with pytest.raises(routing.PlanCancelled):
            self.onward()

    def test_a_route_that_still_turns_round_here_is_not_taken(self, planned) -> None:
        planned(5000.0, answer(WEST, 2000.0))
        assert self.onward()["geometry"]["coordinates"][1] == list(EAST[1])

    def test_not_tried_on_a_calm_road(self, planned) -> None:
        asked = planned(5000.0, answer(AT_SIGNAL, 2600.0), tier=2)
        onward = self.onward()
        assert onward["geometry"]["coordinates"][1] == list(WEST[1])
        assert routing.TURNS_AT_KEY not in onward
        assert len(asked) == 2

    def test_not_tried_where_turning_saves_too_little(self, planned) -> None:
        asked = planned(2000.0 + SPEC - 1, answer(AT_SIGNAL, 2600.0))
        assert self.onward()["geometry"]["coordinates"][1] == list(EAST[1])
        assert len(asked) == 2


def junction(m, signal=False, movement="straight"):
    return SimpleNamespace(
        m=m, lon=-77.0, lat=38.9 + m / 1e5, signal=signal,
        movement=routing.intersections.Movement(movement),
    )  # fmt: skip


class TestSignalAhead:
    def test_the_first_signal_straight_on(self) -> None:
        found = routing.signal_ahead([junction(100), junction(300, True), junction(500, True)])
        assert found == (-77.0, 38.9 + 300 / 1e5)

    def test_a_signal_where_the_route_turns_is_on_its_road(self) -> None:
        assert routing.signal_ahead([junction(300, True, "left")]) is not None

    def test_none_past_a_turn_or_too_far(self) -> None:
        assert routing.signal_ahead([junction(100, movement="right"), junction(300, True)]) is None
        assert routing.signal_ahead([junction(routing.SIGNAL_TURN_M + 1, True)]) is None
        assert routing.signal_ahead([]) is None

    def test_none_past_the_first_leg(self) -> None:
        # The via goes into the first leg alone: a signal past the first stop is not it.
        assert routing.signal_ahead([junction(300, True)], [200.0]) is None
        assert routing.signal_ahead([junction(300, True)], [400.0]) is not None


@db
def test_the_plan_rides_through_the_signal_as_a_via(segments, router) -> None:
    fake = router(standard_router())
    points = good_body()["points"]
    dials = routing.Dials(heading=90.0, turn_at=SIGNAL)
    routing.plan(points, "default", dials=dials)
    first = routes(fake)[0]
    assert first["locations"][1] == {"lon": SIGNAL[0], "lat": SIGNAL[1], "type": "via"}
    assert first["locations"][0]["heading"] == 90
    assert len(first["locations"]) == len(points) + 1
    assert "alternates" not in first


def test_turns_at_m_is_the_metres_to_the_point_nearest_the_signal() -> None:
    line = answer([(-77.050, 38.9), (-77.049, 38.9), (-77.048, 38.9), (-77.049, 38.9)], 0.0)
    one = routing.turns_at_m(line, (-77.049, 38.9))
    assert one == pytest.approx(86.6, abs=0.5)
    assert routing.turns_at_m(line, (-77.048, 38.9001)) == pytest.approx(2 * one, abs=0.2)


@db
def test_the_answer_carries_the_turn_point(client, segments, router, monkeypatch) -> None:
    """The mark reaches the rider's page; a route without one answers null."""
    router(standard_router())
    real = routing.plan_onward

    def marked(*args, **kw):
        return {**real(*args, **kw), routing.TURNS_AT_KEY: 303.4}

    response = post(client, {**good_body(), "heading": 90})
    assert response.status_code == 200, response.content
    assert response.json().get("turns_at_m") is None
    monkeypatch.setattr(routing, "plan_onward", marked)
    response = post(client, {**good_body(), "heading": 85})
    assert response.status_code == 200, response.content
    assert response.json()["turns_at_m"] == 303.4
