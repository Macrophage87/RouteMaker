"""The route-fitness review's Fast findings (2026-12-10): a crossing-only round is held to the
route it began from, a full stop costs more at speed, and a park walk opened by rule is timed
at a pace that fits the people on foot."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from core import presets, refine, routing
from routemaker import junction_delay as d
from routemaker import walk_shared
from tests.test_junction_delay import CROSS_STREET, junction


def reading(lts4_m: float = 0.0, time_s: float = 1800.0, waits_s: float = 0.0) -> refine.Analysis:
    pieces = [routing.Piece(1, -77.2, 39.1, 1000.0)]
    classes = [("1", "none")]
    if lts4_m:
        pieces.append(routing.Piece(2, -77.2, 39.1, lts4_m))
        classes.append(("4", "none"))
    return refine.Analysis(
        length_m=1000.0 + lts4_m,
        cost_s=1000.0,
        exposure_m=0.0,
        climb_m=0.0,
        pieces=pieces,
        classes=classes,
        events=[],
        time_s=time_s,
        junction_delay_s=waits_s,
    )


def ctx(rate: float = 0.0, time_first: bool = False, hold_lts4: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        rate=rate, time_first=time_first, exposure=SimpleNamespace(hold_lts4=hold_lts4)
    )


class TestCrossingRounds:
    def test_only_fast_is_time_first(self) -> None:
        assert presets.time_first("fast")
        assert not any(presets.time_first(n) for n in presets.PRESETS if n != "fast")

    @pytest.mark.parametrize("time_first", [False, True])
    def test_a_round_that_adds_lts_4_is_refused_without_the_lts_4_hold(self, time_first) -> None:
        first = reading(lts4_m=142.0)
        # Glenmont to Olney: 142 m became 444 m.
        assert refine.crossing_round_refused(reading(lts4_m=444.0), first, ctx(0.0, time_first))
        # A short block along the road to its signal is not a stretch of it.
        assert not refine.crossing_round_refused(reading(lts4_m=230.0), first, ctx(0.0, time_first))
        assert not refine.crossing_round_refused(reading(lts4_m=0.0), first, ctx(0.0, time_first))

    def test_a_ride_with_the_lts_4_hold_keeps_its_own_trade(self) -> None:
        # OWNER-DECISIONS 259: LTS 4 may be traded for a red junction's worth (`more_lts4`),
        # so the 100 m bar is not laid over it.
        averse = ctx(hold_lts4=True)
        assert not refine.crossing_round_refused(
            reading(lts4_m=444.0), reading(lts4_m=142.0), averse
        )

    def test_on_fast_a_round_may_add_a_minute_or_three_percent(self) -> None:
        first = reading(time_s=1500.0, waits_s=300.0)
        fast = ctx(time_first=True)
        assert not refine.crossing_round_refused(reading(time_s=1560.0, waits_s=300.0), first, fast)
        assert refine.crossing_round_refused(reading(time_s=1570.0, waits_s=300.0), first, fast)
        # The waits count: door to door.
        assert refine.crossing_round_refused(reading(time_s=1500.0, waits_s=370.0), first, fast)
        long_first = reading(time_s=6000.0)
        assert not refine.crossing_round_refused(reading(time_s=6170.0), long_first, fast)
        assert refine.crossing_round_refused(reading(time_s=6200.0), long_first, fast)

    def test_another_ride_type_may_take_the_longer_way_round(self) -> None:
        assert not refine.crossing_round_refused(reading(time_s=2400.0), reading(), ctx())

    def test_the_calm_search_keeps_its_own_bars(self) -> None:
        calm = ctx(rate=1.0, time_first=True)
        assert not refine.crossing_round_refused(
            reading(lts4_m=900.0, time_s=3000.0), reading(), calm
        )


class TestStopsBySpeed:
    STOPS = [junction(*CROSS_STREET, m=100.0 * i) for i in range(1, 4)]

    def test_defaults_pace_is_the_stop_as_it_was(self) -> None:
        assert d.stop_speed_extra_s(18.0) == 0.0
        assert d.stop_speed_extra_s(None) == 0.0
        assert [w.seconds for w in d.waits(self.STOPS, speed_kmh=18.0)] == [d.STOP_DELAY_S] * 3

    def test_a_faster_ride_loses_more_at_each_stop_and_a_slower_one_less(self) -> None:
        road, cargo = d.waits(self.STOPS, speed_kmh=25.0), d.waits(self.STOPS, speed_kmh=14.0)
        assert [w.seconds for w in road] == [pytest.approx(9.9)] * 3
        assert [w.ranked_s for w in road] == [pytest.approx(9.9)] * 3
        assert [w.seconds for w in cargo] == [pytest.approx(6.9)] * 3

    def test_a_give_way_holds_a_stop_too(self) -> None:
        busy = (("road", "tertiary"), ("road", "tertiary"))
        (wait,) = d.waits([junction(*busy)], speed_kmh=25.0)
        assert wait.seconds == pytest.approx(d.GIVE_WAY_DELAY_S[4] + 1.9)

    def test_a_rolled_stop_and_a_signal_are_unchanged(self) -> None:
        (rolled,) = d.waits(self.STOPS[:1], rolls=lambda lon, lat: True, speed_kmh=25.0)
        assert rolled.seconds == d.YIELD_DELAY_S
        busy = (("road", "primary"), ("road", "primary"))
        light = [junction(*busy, signal=True)]
        assert d.waits(light, speed_kmh=25.0) == d.waits(light)

    def test_the_planning_speed_is_the_costings(self) -> None:
        assert presets.planning_speed_kmh(presets.costing("fast")) == 18.0
        assert presets.planning_speed_kmh(presets.costing("road-bike")) == 25.0
        assert presets.planning_speed_kmh({"bicycle": {"cycling_speed": 30.0}}) == 30.0


# On the Capitol grounds' walks (west front), and well outside any grounds.
CAPITOL = (-77.0105, 38.8897)
ELSEWHERE = (-77.2, 39.1)


class TestWalkShared:
    def test_a_walk_in_the_grounds_is_an_opened_walk(self) -> None:
        assert walk_shared.on_opened_walk("footway", *CAPITOL)
        assert walk_shared.on_opened_walk("pedestrian", *CAPITOL)

    def test_a_cycleway_or_a_road_there_is_not(self) -> None:
        assert not walk_shared.on_opened_walk("cycleway", *CAPITOL)
        assert not walk_shared.on_opened_walk("road", *CAPITOL)

    def test_a_footway_elsewhere_is_not(self) -> None:
        # A signed sidepath or a trail's footway stretch keeps the ride's pace.
        assert not walk_shared.on_opened_walk("footway", *ELSEWHERE)
        assert not walk_shared.on_opened_walk("footway", None, None)

    def test_the_metres_and_the_seconds_they_add(self) -> None:
        pieces = [
            routing.Piece(1, *CAPITOL, 600.0, use="footway"),
            routing.Piece(2, *CAPITOL, 400.0, use="cycleway"),
            routing.Piece(3, *ELSEWHERE, 500.0, use="footway"),
        ]
        assert walk_shared.metres(pieces) == 600.0
        # 600 m at 13 km/h is 166 s; at Fast's 18 km/h, 120 s.
        assert walk_shared.extra_s(600.0, 18.0) == pytest.approx(46.2, abs=0.1)
        assert walk_shared.extra_s(600.0, 25.0) > walk_shared.extra_s(600.0, 18.0)

    def test_a_ride_no_faster_than_the_cap_is_unchanged(self) -> None:
        assert walk_shared.extra_s(600.0, 13.0) == 0.0
        assert walk_shared.extra_s(600.0, 10.0) == 0.0
        assert walk_shared.extra_s(0.0, 25.0) == 0.0

    def test_the_door_to_door_time_counts_them(self) -> None:
        read = replace(reading(time_s=1000.0, waits_s=100.0), walk_shared_s=46.0)
        assert refine.door_s(read) == 1146.0


class TestWalkerLoad:
    """A rater's walker load on a shared path (the owner, 2026-12-13, of the Jones Falls Trail
    downtown and the Inner Harbor promenade): a practical speed cap, never stress."""

    FAST = 25.0
    NOVICE = presets.NOVICE_PLANNING_SPEED_KMH

    def test_crowded_and_steady_cap_a_fast_ride_and_few_does_not(self) -> None:
        pieces = [routing.Piece(1, *ELSEWHERE, 1000.0, use="cycleway")]
        crowded = walk_shared.shared_s(pieces, {0: "crowded"}, self.FAST)
        steady = walk_shared.shared_s(pieces, {0: "steady"}, self.FAST)
        # 1 km at 6 mph is 373 s, at 10 mph 224 s, at 25 km/h 144 s.
        assert crowded == pytest.approx(1000 * 3.6 / (6 * 1.609344) - 144.0, abs=0.1)
        assert steady == pytest.approx(1000 * 3.6 / (10 * 1.609344) - 144.0, abs=0.1)
        assert walk_shared.shared_s(pieces, {0: "few"}, self.FAST) == 0.0
        assert walk_shared.shared_s(pieces, None, self.FAST) == 0.0

    def test_a_fast_ride_loses_more_than_a_novice(self) -> None:
        # The novice preset plans at 18 km/h, just over the steady cap (16.1 km/h).
        pieces = [routing.Piece(1, *ELSEWHERE, 1000.0, use="footway")]
        novice_steady = walk_shared.shared_s(pieces, {0: "steady"}, self.NOVICE)
        fast_steady = walk_shared.shared_s(pieces, {0: "steady"}, self.FAST)
        assert 0.0 < 3 * novice_steady < fast_steady
        novice = walk_shared.shared_s(pieces, {0: "crowded"}, self.NOVICE)
        assert 0.0 < novice < walk_shared.shared_s(pieces, {0: "crowded"}, self.FAST)

    def test_the_lower_cap_wins_on_a_park_walk(self) -> None:
        walk = [routing.Piece(1, *CAPITOL, 600.0, use="footway")]
        park = walk_shared.extra_s(600.0, self.FAST)
        assert walk_shared.shared_s(walk, None, self.FAST) == pytest.approx(park)
        assert walk_shared.shared_s(walk, {0: "steady"}, self.FAST) == pytest.approx(park)
        assert walk_shared.shared_s(walk, {0: "crowded"}, self.FAST) > park

    def test_a_sidewalk_keeps_its_own_time(self) -> None:
        pieces = [
            routing.Piece(1, *ELSEWHERE, 300.0, use="sidewalk"),
            routing.Piece(2, *ELSEWHERE, 20.0, use="pedestrian_crossing"),
        ]
        assert walk_shared.shared_s(pieces, {0: "crowded", 1: "crowded"}, self.FAST) == 0.0

    def test_only_the_pieces_with_a_load_are_slowed(self) -> None:
        pieces = [
            routing.Piece(1, *ELSEWHERE, 500.0, use="cycleway"),
            routing.Piece(2, *ELSEWHERE, 500.0, use="cycleway"),
        ]
        one = walk_shared.shared_s(pieces[:1], {0: "crowded"}, self.FAST)
        assert walk_shared.shared_s(pieces, {1: "crowded"}, self.FAST) == pytest.approx(one)

    def test_joined_parts_keep_each_pieces_load(self) -> None:
        a = replace(reading(), walkers={0: "steady"})
        b = replace(reading(lts4_m=200.0), walkers={1: "crowded"})
        assert refine._joined_walkers([a, b]) == {0: "steady", 2: "crowded"}
        assert refine._joined_walkers([reading(), reading()]) is None
        assert routing.walkers_read(routing.Classes([("1", "none")]), [None]) is None
        found = routing.Classes([("1", "none")])
        found.walkers = {0: "crowded"}
        assert routing.walkers_read(found, [None]) == {0: "crowded"}
        assert routing.walkers_read(found, [None, None]) is None


def test_a_grounds_file_missing_leaves_full_pace_and_plans_on(monkeypatch) -> None:
    """The release's first PC re-test failed every bike plan with FileNotFoundError: the api
    image did not copy fixtures/cbd. A missing outline now keeps that grounds' walks at the
    router's pace instead of failing the plan (the image copies the files, tests/test_images)."""
    from routemaker import capitolgrounds

    def missing():
        raise FileNotFoundError("/app/fixtures/cbd/architect-of-the-capitol.geojson")

    walk_shared._grounds.cache_clear()
    monkeypatch.setattr(capitolgrounds, "polygons", missing)
    try:
        assert not walk_shared.on_opened_walk("footway", *CAPITOL)
        assert walk_shared.metres([]) == 0.0
    finally:
        walk_shared._grounds.cache_clear()
