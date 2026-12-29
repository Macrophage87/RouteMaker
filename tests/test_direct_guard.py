"""The direct guard (the 2026-12-10 route review, calm 1 and gentle 2): a plan's first route
held against the most direct legal one.

The router's own route at a slider position had no limit against the direct route (Sarasota
Bayfront to Siesta Key: 14.5 mi at Default against 6.9 mi). Now a first route past 1.5 times
the direct one (and a mile) is weighed against the routes at busier slider positions: below
the top each longer one must be worth its miles. At the top no ride type is held: Novice and
Nervous was capped there until Stephen's "No cap" (2026-12-11).

The router is the fake of tests/test_route_api.py.
"""

from __future__ import annotations

import dataclasses
import gc
import random
import time
import weakref
from collections import Counter

import pytest
from django.db import connection
from test_refine import analysis, context, event
from test_route_api import (
    STANDARD_EDGES,
    VERTICES,
    FakeRouter,
    clock,  # noqa: F401 - a fixture, used by name
    good_body,
    post,
    route_answer,
    router,  # noqa: F401 - a fixture, used by name
    segments,  # noqa: F401 - a fixture, used by name
    trace_answer,
)

from core import presets, refine, routing
from routemaker import calm, ice_spots

db = pytest.mark.django_db

MILE = 1609.344


class TestTheCeiling:
    def test_it_is_one_and_a_half_times_the_direct_route_and_at_least_a_mile(self) -> None:
        assert presets.direct_ceiling_m(10_000.0) == pytest.approx(15_000.0)
        assert presets.direct_ceiling_m(1_000.0) == pytest.approx(1_000.0 + MILE)

    def test_novice_has_no_ceiling_of_its_own(self) -> None:
        """Stephen 2026-12-11: "No cap. Unlike Trailmaxxing, this is intended for people who
        can't accept busier stretches." Trailmaxxing and the rest keep theirs."""
        assert presets.default_ceiling_m(10_000.0, presets.NOVICE) is None
        for name in ("default", "trailmaxxing", "cargo", "tandem"):
            assert presets.default_ceiling_m(10_000.0, name) == pytest.approx(16_000.0), name


REAL_ANALYSE, REAL_GLANCE = refine.analyse, refine.glance


def without_junctions(read):
    return dataclasses.replace(read, events=None, sidepath_crossing_m=0.0)


@pytest.fixture(autouse=True)
def glances_of_the_stubbed_readings(monkeypatch):
    """Where a test stands in for `refine.analyse`, a glance (`refine.glance`) is the stub's
    reading with its junctions left out, as the real one is."""

    def glance(trip, ctx, deadline):
        if refine.analyse is REAL_ANALYSE:
            return REAL_GLANCE(trip, ctx, deadline)
        try:
            got = refine.analyse(trip, ctx, deadline)
        except (routing.DeadlineExceeded, routing.RouterUnavailable):
            return None
        if got is None or got.events is None:
            return None
        return without_junctions(got)

    monkeypatch.setattr(refine, "glance", glance)


def trip(name: str, km: float) -> dict:
    return {"legs": [{"shape": name, "summary": {"length": km}}], "summary": {"length": km}}


class TestTheGuard:
    """`routing._direct_guard`: the distance a first route is held against, or None."""

    POINTS = [[-77.05, 38.9], [-77.0, 38.9]]  # 4.3 km of straight line

    def run(
        self,
        monkeypatch,
        first_km: float,
        direct_km: float | None,
        time_left=100.0,
        from_floor: bool = False,
    ):
        calls = []

        def call(variant, endpoint, payload, deadline):
            calls.append(payload)
            if direct_km is None:
                raise routing.RouterUnavailable("down")
            return {"trip": trip("direct", direct_km)}

        monkeypatch.setattr(routing, "_call", call)
        got = routing._direct_guard(
            trip("own", first_km),
            self.POINTS,
            {"locations": [], "costing": "bicycle", "costing_options": {"bicycle": {}}},
            "standard",
            "default",
            (70, False, False, False, False),
            routing.Deadline(routing.clock() + time_left, 35),
            {},
            from_floor=from_floor,
        )
        return got, calls

    def test_a_route_near_the_straight_line_asks_for_nothing(self, monkeypatch) -> None:
        got, calls = self.run(monkeypatch, 6.4, 5.0)
        assert got is None and calls == []

    def test_a_route_within_one_and_a_half_times_the_direct_one_is_left(self, monkeypatch) -> None:
        got, calls = self.run(monkeypatch, 7.4, 5.0)
        assert got is None and len(calls) == 1
        # The direct route: the traffic slider at 0.
        assert calls[0]["costing_options"]["bicycle"]["use_roads"] == presets.use_roads_for(0)

    def test_below_the_top_a_route_a_mile_past_the_direct_one_is_weighed_too(
        self, monkeypatch
    ) -> None:
        """The r5 panel, E-bike 1: Tenleytown to Georgetown Waterfront, a first route of
        8,795 m, 7 m under 1.5 times the 5,868 m direct route, was never weighed. Below the
        top of the slider (`from_floor`) the guard weighs it from a mile past the direct
        route."""
        got, _calls = self.run(monkeypatch, 7.4, 5.0, from_floor=True)
        assert got == pytest.approx(5000.0 + MILE)
        got, _calls = self.run(monkeypatch, 6.5, 5.0, from_floor=True)
        assert got is None, "within a mile of the direct route"
        got, _calls = self.run(monkeypatch, 23.3, 11.0, from_floor=True)
        assert got == pytest.approx(16_500.0), "past 1.5 times, the distance is as it was"

    def test_a_route_past_it_is_held_against_it(self, monkeypatch) -> None:
        # Sarasota Bayfront to Siesta Key at Default: 23.3 km against 11.0 km.
        got, _calls = self.run(monkeypatch, 23.3, 11.0)
        assert got == pytest.approx(16_500.0)

    def test_without_the_direct_route_or_the_time_nothing_is_held(self, monkeypatch) -> None:
        got, _calls = self.run(monkeypatch, 23.3, None)
        assert got is None
        skipped: list = []
        monkeypatch.setattr(routing, "_skipped_for_time", lambda: skipped.append(1))
        got, calls = self.run(monkeypatch, 23.3, 11.0, time_left=routing.FIT_MIN_S - 1)
        assert got is None and calls == [] and skipped == [1]


class TestOffRoadRidesAreExemptByTheirDirt:
    """The all-types review of 2026-12-10, C3: Mountain Bike was exempt outright, and rode
    14.5 mi from Sarasota Bayfront to Siesta Key against 6.75 mi with no metre of trail."""

    POINTS = TestTheGuard.POINTS  # 4.3 km of straight line

    def cap(self, monkeypatch, first_km: float, direct_km: float, allow_m: float):
        monkeypatch.setattr(routing, "_call", lambda *_a: {"trip": trip("direct", direct_km)})
        return routing._direct_guard(
            trip("own", first_km),
            self.POINTS,
            {"locations": [], "costing": "bicycle", "costing_options": {"bicycle": {}}},
            "standard",
            presets.MOUNTAIN_BIKE,
            (80, False, False, False, False),
            routing.Deadline(routing.clock() + 100, 35),
            {},
            None,
            allow_m,
        )

    def test_with_no_dirt_it_is_held_as_default_is(self, monkeypatch) -> None:
        assert self.cap(monkeypatch, 23.3, 11.0, 0.0) == pytest.approx(16_500.0)

    def test_its_dirt_is_added_to_the_distance_one_for_one(self, monkeypatch) -> None:
        assert self.cap(monkeypatch, 23.3, 11.0, 5000.0) == pytest.approx(21_500.0)
        assert self.cap(monkeypatch, 23.3, 11.0, 7000.0) is None, "within its dirt: left"

    def allowance(
        self, monkeypatch, first_km: float, unpaved, trail_m: float | None = 0.0, preset=None
    ):
        from routemaker import mtbmode

        asked = []

        def unpaved_m(*args):
            asked.append(args[0])
            if unpaved is None:
                raise routing.DeadlineExceeded("late")
            return unpaved

        def reading_of(*args, **kwargs):
            if trail_m is None:
                return None
            return mtbmode.Reading(first_km * 1000, trail_m, trail_m, 0.0, 0.0, 0.0), [], []

        monkeypatch.setattr(routing, "unpaved_m", unpaved_m)
        monkeypatch.setattr(routing.mtb, "reading_of", reading_of)
        got = routing._dirt_allowance(
            trip("own", first_km), self.POINTS, "mtb", {}, "weekend",
            routing.Deadline(routing.clock() + 100, 35), {}, preset or routing.mtb.PRESET,
        )  # fmt: skip
        return got, asked

    def test_mountain_bikes_allowance_is_what_its_ranking_saves(self, monkeypatch) -> None:
        """r7 panel 2026-12-11, Mountain Bike 2.3: one for one, Darnestown to Riley's Lock was
        allowed about 23.7 km for a 6.84 km trip, a towpath metre counting as a singletrack
        one. An unpaved metre the trail rules do not read as trail counts as an unpaved
        path's (1 less `mtbmode.PATH_TRAIL_WEIGHT`)."""
        assert self.allowance(monkeypatch, 23.3, 4200.0)[0] == pytest.approx(0.25 * 4200.0)

    def test_trail_with_no_surface_tag_is_dirt_too(self, monkeypatch) -> None:
        """Round 4: singletrack with no `surface` tag is not `is_unpaved`, and is the trail
        a Mountain Bike ride is for: credited at its weight in the ranking (a half)."""
        assert self.allowance(monkeypatch, 23.3, 300.0, 5200.0)[0] == pytest.approx(0.5 * 5200.0)
        # Trail, and unpaved road beside it that is not trail.
        assert self.allowance(monkeypatch, 23.3, 4200.0, 900.0)[0] == pytest.approx(
            0.5 * 900.0 + 0.25 * 3300.0
        )
        # The trail rules cannot read it: the unpaved metres alone, as before.
        assert self.allowance(monkeypatch, 23.3, 4200.0, None)[0] == pytest.approx(4200.0)
        # Only on Mountain Bike: Gravel's allowance is its unpaved metres alone.
        assert self.allowance(monkeypatch, 23.3, 300.0, 5200.0, "gravel")[0] == pytest.approx(300.0)

    def test_a_route_near_the_straight_line_is_not_read(self, monkeypatch) -> None:
        assert self.allowance(monkeypatch, 6.4, 4200.0) == (0.0, [])

    def test_a_route_that_cannot_be_read_is_not_held(self, monkeypatch) -> None:
        assert self.allowance(monkeypatch, 23.3, None)[0] is None


class TestTheGuardAfterTheFirstRoute:
    """`routing._over_direct` (the residual review of 2026-12-10, R3 and R5): the search
    after the first route adds no miles past the guard's distance."""

    POINTS = TestTheGuard.POINTS  # 4.3 km of straight line: 6.5 km is free of any ask

    def guard(self, monkeypatch, first_km: float, direct_km: float | None, time_left=100.0):
        calls = []

        def call(variant, endpoint, payload, deadline):
            calls.append(payload)
            if direct_km is None:
                raise routing.RouterUnavailable("down")
            return {"trip": trip("direct", direct_km)}

        monkeypatch.setattr(routing, "_call", call)
        over = routing._over_direct(
            self.POINTS,
            first_km * 1000.0,
            {"locations": [], "costing": "bicycle", "costing_options": {"bicycle": {}}},
            "standard",
            "default",
            (80, False, False, False, False),
            routing.Deadline(routing.clock() + time_left, 35),
            {},
        )
        return over, calls

    def test_a_route_near_the_straight_line_asks_for_nothing(self, monkeypatch) -> None:
        over, calls = self.guard(monkeypatch, 5.0, 5.0)
        assert not over(6400.0) and calls == []

    def test_a_route_past_the_direct_ceiling_is_too_long(self, monkeypatch) -> None:
        # New Carrollton to Bowie at 80, scaled: the search took a 5.3 km route to 7.7 km
        # against a direct route of 5.0 km (1.54 times).
        over, calls = self.guard(monkeypatch, 5.3, 5.0)
        assert over(7700.0) and not over(7400.0)
        assert len(calls) == 1, "the direct route is asked for once"

    def test_a_first_route_kept_past_it_is_not_too_long_and_nothing_longer_is(
        self, monkeypatch
    ) -> None:
        over, _calls = self.guard(monkeypatch, 8.0, 5.0)
        assert not over(8000.0) and over(8100.0)

    def test_without_the_direct_route_or_the_time_nothing_is_held(self, monkeypatch) -> None:
        over, _calls = self.guard(monkeypatch, 5.3, None)
        assert not over(9000.0)
        skipped: list = []
        monkeypatch.setattr(routing, "_skipped_for_time", lambda: skipped.append(1))
        over, calls = self.guard(monkeypatch, 5.3, 5.0, time_left=routing.DETOUR_PROBE_MIN_S - 1)
        assert not over(9000.0) and calls == [] and skipped == [1]

    def test_the_search_reads_it_as_its_ceiling(self) -> None:
        ctx = context()
        assert not refine.too_long(9000.0, ctx)
        ctx.over_direct = lambda length_m: length_m > 7500.0
        assert refine.too_long(9000.0, ctx) and not refine.too_long(7000.0, ctx)
        assert refine.past_ceiling(9000.0, ctx) and not refine.past_ceiling(7000.0, ctx)
        ctx.ceiling_m = 6000.0
        assert refine.too_long(7000.0, ctx) and refine.past_ceiling(7000.0, ctx)


class TestALaterRouteIsWeighedAsTheFirst:
    """The all-types review of 2026-12-10, B1: past the guard's distance the first route had a
    worth test and every later one a wall. Novice, Wheaton to Rockville: direct 10,591 m, the
    wall 15,887 m, the first route 15,534 m with an unsignalled crossing of a 3-lane 35 mph
    road, and the way round it 15,957 m, 70 m past the wall, never read."""

    POINTS = TestTheGuard.POINTS

    def guard(self, monkeypatch, first, ctx, name=presets.NOVICE, direct_km=10.591):
        calls = []

        def call(variant, endpoint, payload, deadline):
            calls.append(payload)
            return {"trip": trip("direct", direct_km)}

        monkeypatch.setattr(routing, "_call", call)
        first_trip, first_read = first
        monkeypatch.setattr(refine, "analyse", lambda t, _ctx, _deadline: first_read)
        over = routing._over_direct(
            self.POINTS,
            first_read.length_m,
            {"locations": [], "costing": "bicycle", "costing_options": {"bicycle": {}}},
            "standard",
            name,
            (100, False, False, False, False),
            routing.Deadline(routing.clock() + 100, 35),
            {},
            weigh=routing._weigh_later(first_trip, ctx),
        )
        return over, calls

    def wheaton(self, monkeypatch):
        ctx = context(maxcalm=True)
        first = (trip("first", 15.5), analysis("f", "1" * 155, events=[event(1500.0, 4500.0)]))
        over, calls = self.guard(monkeypatch, first, ctx)
        ctx.over_direct = over
        return ctx, calls

    def test_the_way_round_a_red_crossing_just_past_the_distance_is_kept(self, monkeypatch) -> None:
        ctx, calls = self.wheaton(monkeypatch)
        round_it = analysis("r", "1" * 160, events=[])
        assert ctx.over_direct(16_000.0), "the wall it was, for a caller with no reading"
        assert not refine.too_long(round_it.length_m, ctx, round_it)
        assert not refine.past_ceiling(16_000.0, ctx), "so it is read"
        assert len(calls) == 1, "the direct route is asked for once"

    def test_a_finished_plan_is_freed_without_the_collector(self, monkeypatch) -> None:
        """The search's context holds the guard, which must not hold it back."""
        ctx, _calls = self.wheaton(monkeypatch)
        gone = weakref.ref(ctx)
        gc.collect()
        gc.disable()
        try:
            del ctx
            assert gone() is None
        finally:
            gc.enable()

    def test_a_route_past_it_that_is_no_calmer_is_too_long(self, monkeypatch) -> None:
        ctx, _calls = self.wheaton(monkeypatch)
        same = analysis("s", "1" * 160, events=[event(1500.0, 4500.0)])
        assert refine.too_long(same.length_m, ctx, same)

    def test_the_ride_types_own_ceiling_is_still_a_wall(self, monkeypatch) -> None:
        """Default's 1.6 times, of the guard's distance (15,887 m): 25.4 km, past which a
        calm route is too long unread."""
        ctx = context(maxcalm=True)
        first = (trip("first", 15.5), analysis("f", "1" * 155, events=[event(1500.0, 4500.0)]))
        ctx.over_direct, _calls = self.guard(monkeypatch, first, ctx, name="default")
        calm = analysis("c", "1" * 256, events=[])
        assert refine.too_long(calm.length_m, ctx, calm) and refine.past_ceiling(25_500.0, ctx)
        assert not refine.past_ceiling(25_300.0, ctx)

    def test_novice_has_no_wall_past_the_guard(self, monkeypatch) -> None:
        """Stephen 2026-12-11, "No cap": past the guard's distance a later Novice route is read
        and weighed however long, never refused unread (it was 1.4 times the guard's: 22.2 km)."""
        ctx, _calls = self.wheaton(monkeypatch)
        assert not refine.past_ceiling(22_500.0, ctx) and not refine.past_ceiling(60_000.0, ctx)
        calm = analysis("c", "1" * 225, events=[])
        assert not refine.too_long(calm.length_m, ctx, calm)

    def test_a_route_that_cannot_be_weighed_is_too_long(self, monkeypatch) -> None:
        ctx, _calls = self.wheaton(monkeypatch)
        unread = analysis("u", "1" * 160, events=None)
        assert refine.too_long(unread.length_m, ctx, unread)

    def test_without_a_weigher_the_distance_is_the_wall_it_was(self, monkeypatch) -> None:
        monkeypatch.setattr(routing, "_call", lambda *_a: {"trip": trip("direct", 5.0)})
        ctx = context()
        ctx.over_direct = routing._over_direct(
            self.POINTS, 5300.0,
            {"locations": [], "costing": "bicycle", "costing_options": {"bicycle": {}}},
            "standard", "default", (80, False, False, False, False),
            routing.Deadline(routing.clock() + 100, 35), {},
        )  # fmt: skip
        calm = analysis("c", "1" * 77, events=[])
        assert refine.too_long(calm.length_m, ctx, calm) and refine.past_ceiling(7700.0, ctx)


def on_sidewalk(read: refine.Analysis, first: int, count: int) -> refine.Analysis:
    """The reading with `count` of its 100 m pieces from `first` on a sidewalk."""
    pieces = list(read.pieces)
    for i in range(first, first + count):
        pieces[i] = dataclasses.replace(pieces[i], use="sidewalk")
    return dataclasses.replace(read, pieces=pieces)


class TestSidewalksCountAsAvoid:
    """The all-types review of 2026-12-10, B3 and A3: the guard's shorter routes are busier
    slider positions' routes, whose sidewalks beside arterials (rated LTS 4) counted as any
    LTS 4 road. In the guard's comparison a sidewalk longer than a connector counts as Avoid."""

    def test_a_long_sidewalk_counts_the_same_metres_whatever_it_was_rated(self) -> None:
        """Review of #1627: the surcharge was in weighted metres, so 400 m of LTS 4 sidewalk
        (800 m in the top figure) ranked calmer than 400 m of LTS 1 sidewalk (1,200 m). The
        metres move to Avoid: 400 m in the top figure either way."""
        rated4 = routing._sidewalks_as_avoid(on_sidewalk(analysis("s", "4" * 4 + "1" * 60), 0, 4))
        rated1 = routing._sidewalks_as_avoid(on_sidewalk(analysis("s", "1" * 64), 0, 4))
        rated3 = routing._sidewalks_as_avoid(on_sidewalk(analysis("s", "3" * 4 + "1" * 60), 0, 4))
        assert rated4.top_m == rated1.top_m == rated3.top_m == pytest.approx(400.0)
        assert rated4.avoid_m == rated1.avoid_m == rated3.avoid_m == pytest.approx(400.0)
        assert rated3.lts3_m == 0.0, "taken out of its own level"
        ctx = context()
        assert not refine.calmer(rated4, rated1, ctx) and not refine.calmer(rated1, rated4, ctx)

    def test_the_worth_figure_is_avoids_three_a_metre_as_it_was(self) -> None:
        ctx = context()
        for tiers in ("4" * 4 + "1" * 60, "3" * 4 + "1" * 60, "1" * 64):
            read = on_sidewalk(analysis("s", tiers), 0, 4)
            weighed = routing._sidewalks_as_avoid(read)
            assert refine.stress_weight_m(weighed, ctx) == pytest.approx(1200.0), tiers
            assert read.avoid_m == 0.0, "the reading the search keeps is as it was"

    def test_a_sidewalk_at_lts_3_5_leaves_the_half_step_figure_too(self) -> None:
        """Review of #1654: `refine.stress_saved_m` nets the half step's part of the top figure
        (`Analysis.half35_m`) against LTS 3 added. A sidewalk rated LTS 3.5 is all Avoid in
        the guard's reading, so none of it may stay in that part: left there, 400 of the
        1,200 this longer route saves was cancelled by the LTS 3 it rides instead."""
        read = on_sidewalk(analysis("s", "3" * 4 + "1" * 60), 0, 4)
        classes = list(read.classes)
        for i in range(4):
            classes[i] = routing.PieceClass(*classes[i], half=True)
        # As `refine.stress_totals` reads 400 m of LTS 3.5: half in each level.
        read = dataclasses.replace(
            read, classes=classes, lts3_m=200.0, lts4_m=200.0, half35_m=200.0
        )
        weighed = routing._sidewalks_as_avoid(read)
        assert weighed.top_m == weighed.avoid_m == pytest.approx(400.0)
        assert weighed.half35_m == 0.0 and read.half35_m == 200.0
        # A longer route off the sidewalk onto 600 m of LTS 3: all 1,200 of Avoid saved,
        # less nothing (the real saving pays on its own).
        ctx = context()
        off = analysis("o", "3" * 6 + "1" * 64)
        assert refine.stress_saved_m(weighed, off, ctx) == pytest.approx(1200.0)

    def test_avoid_and_road_metres_are_left_alone(self) -> None:
        read = on_sidewalk(analysis("s", "5" * 4 + "4" * 4 + "1" * 56), 0, 4)
        weighed = routing._sidewalks_as_avoid(read)
        assert weighed is read or weighed.top_m == read.top_m

    def test_a_connector_does_not(self) -> None:
        read = on_sidewalk(analysis("s", "4" + "1" * 63), 0, 1)
        assert routing._sidewalks_as_avoid(read) is read

    def test_a_longer_route_that_leaves_the_sidewalk_is_worth_more(self) -> None:
        """1 km more to leave 400 m of LTS 4: not worth it where that is road (800 m of
        LTS 3 saved), worth it where it is sidewalk (1,200 m)."""
        ctx = context()
        longer = analysis("l", "1" * 74)
        road = analysis("r", "4" * 4 + "1" * 60)
        assert not routing._guard_worth(road, longer, ctx)
        assert routing._guard_worth(on_sidewalk(road, 0, 4), longer, ctx)


class TestALongUnbrokenRun:
    """The r7 panel of 2026-12-11 (Default 1 and 4, Tandem 2.1): the guard counted busy road
    by the metre, so one unbroken run of 4.13 mi of LTS 3 (Penn Station to Linthicum at 80)
    weighed as the same metres in short pieces. A run past a mile of LTS 3 or worse, or a
    quarter mile of LTS 4 or worse, counts each metre past it once more."""

    def test_a_run_past_a_mile_counts_its_further_metres_again(self) -> None:
        ctx = context()
        one_run = analysis("r", "1" * 10 + "3" * 30 + "1" * 20)
        assert routing._run_weight_m(one_run, ctx) == pytest.approx(3000.0 - MILE)
        in_pieces = analysis("p", "3331" * 10 + "1" * 20)
        assert routing._run_weight_m(in_pieces, ctx) == 0.0
        assert routing._busy_runs(in_pieces)[0] == [300.0] * 10

    def test_a_run_of_lts4_counts_from_a_quarter_mile_at_its_weight(self) -> None:
        read = analysis("r", "1" * 10 + "4" * 8 + "1" * 20)
        over = 800.0 - MILE / 4
        assert routing._run_weight_m(read, context()) == pytest.approx(2 * over)
        tandem = context()
        tandem.exposure = presets.exposure_for(presets.TANDEM)
        assert routing._run_weight_m(read, tandem) == pytest.approx(8 * over)
        assert routing._run_weight_m(analysis("p", "4441" * 3 + "1" * 20), context()) == 0.0

    def test_a_side_streets_mouth_does_not_end_a_run_and_a_sidewalk_does(self) -> None:
        read = analysis("r", "3" * 30 + "1" * 20)
        pieces, classes = list(read.pieces), list(read.classes)
        pieces[15] = dataclasses.replace(pieces[15], metres=20.0)
        classes[15] = ("1", "none")
        mouth = dataclasses.replace(read, pieces=pieces, classes=classes)
        assert routing._busy_runs(mouth)[0] == [2900.0]
        assert routing._busy_runs(on_sidewalk(read, 15, 1))[0] == [1500.0, 1400.0]

    def test_a_snowed_trail_is_no_busy_run(self) -> None:
        """A narrow-tire ride reads a snowed trail as LTS 3 in the Traffic-wins guards
        (`refine.snow_path_exposure_m`, round 8 C). That is a figure beside the levels, never
        a busy road: no run of it, so "Busy road for X" is not said of a snowy trail."""
        ctx = context()
        ctx.ice, ctx.snow, ctx.snow_path_exposure = 1.0, True, 1.0
        trail = dataclasses.replace(analysis("t", "1" * 50), snow_path_m=5000.0)
        assert refine.snow_path_exposure_m(trail, ctx) == 5000.0
        assert routing._busy_runs(trail) == ([], [])
        assert routing._run_weight_m(trail, ctx) == 0.0

    def test_the_long_run_buys_miles_its_metres_in_pieces_do_not(self) -> None:
        """8.4 km with 6.7 km of LTS 3 in one run, against 13.7 km with 4.2 km of it in runs
        under a mile: 5.3 km more for 2.5 km less LTS 3 was not worth it by the metre; the
        5.1 km of the run past a mile make it so. The same metres a block at a time do not."""
        ctx = context()
        longer = analysis("l", ("3" * 14 + "1" * 20) * 3 + "1" * 35)
        one_run = analysis("s", "1" * 17 + "3" * 67)
        assert routing._guard_worth(one_run, longer, ctx)
        in_pieces = analysis("p", ("3" * 10 + "1") * 6 + "3" * 7 + "1" * 11)
        assert in_pieces.lts3_m == one_run.lts3_m and in_pieces.length_m == one_run.length_m
        assert not routing._guard_worth(in_pieces, longer, ctx)
        assert routing._guard_verdict(in_pieces, longer, ctx) == "not_worth"

    def test_a_longer_route_pays_for_the_longer_run_it_rides(self) -> None:
        ctx = context()
        shorter = analysis("s", ("3" * 10 + "1") * 4 + "1" * 20)
        longer = analysis("l", "3" * 38 + "1" * 30)
        scattered = analysis("l", ("3" * 2 + "1") * 19 + "1" * 11)
        assert scattered.length_m == longer.length_m and scattered.lts3_m == longer.lts3_m
        # 400 m more for 200 m less LTS 3 and a red crossing less: worth it by the metre.
        shorter.events = [event(300.0, 3300.0)]
        assert routing._guard_worth(shorter, scattered, ctx)
        assert not routing._guard_worth(shorter, longer, ctx)

    def test_unbroken_lts4_on_default_is_worth_more_than_its_metres(self, monkeypatch) -> None:
        """Columbia to Ellicott City on Default: 806 m of unbroken LTS 4 on Columbia Road."""
        ctx = context()
        longer = analysis("l", "44" + "1" * 50 + "44" + "1" * 86)
        unbroken = analysis("s", "1" * 20 + "4" * 12 + "1" * 80)
        broken = analysis("b", "1" * 20 + "441" * 6 + "1" * 74)
        assert broken.length_m == unbroken.length_m and broken.lts4_m == unbroken.lts4_m
        # 2.8 km more for 800 m less LTS 4: 1,600 m saved by the metre.
        assert not routing._guard_worth(broken, longer, ctx)
        assert routing._guard_worth(unbroken, longer, ctx)


class TestTheLongRunFollowsTheSlider:
    """Round 9 (the r8 panel of 2026-12-11, Road Bike 1, Group Ride new 1, E-bike 1): the long
    run's weight was the same at every slider position, so a Road Bike at 40 left 4 mi of
    unbroken LTS 3 country road for 3.8 mi more of side paths (Rockville to Poolesville). The
    LTS 3 part is nothing at Default's 70 and below and whole at 80; the LTS 4 part is whole
    everywhere."""

    def at(self, stress):
        ctx = context()
        ctx.stress = stress
        return ctx

    def test_the_lts3_part_by_position(self) -> None:
        run = analysis("r", "1" * 10 + "3" * 30 + "1" * 20)
        over = 3000.0 - MILE
        for stress, share in ((0, 0.0), (40, 0.0), (70, 0.0), (75, 0.5), (80, 1.0), (95, 1.0)):
            assert routing._run_lts3_share(self.at(stress)) == pytest.approx(share), stress
            assert routing._run_weight_m(run, self.at(stress)) == pytest.approx(share * over)
        # A context with no slider position reads the whole weight, as before.
        assert routing._run_weight_m(run, context()) == pytest.approx(over)

    def test_the_lts4_part_is_whole_at_every_position(self) -> None:
        run = analysis("r", "1" * 10 + "4" * 8 + "1" * 20)
        over = 800.0 - MILE / 4
        for stress in (0, 40, 70, 80):
            assert routing._run_parts_m(run, self.at(stress)) == (0.0, pytest.approx(2 * over))

    def test_a_club_ride_keeps_its_country_road(self) -> None:
        """Rockville to Poolesville's shape: 6.4 km of LTS 3 in one run, against a route
        7.1 km longer with 1 km of it. Not worth it by the metre (5.4 km saved); the 4.8 km
        of run weight made it so at every position. Now only toward "low stress"."""
        club = analysis("s", "1" * 30 + "3" * 64 + "1" * 30)
        round_it = analysis("l", ("3" * 5 + "1" * 40) * 2 + "1" * 105)
        assert round_it.length_m - club.length_m == pytest.approx(7100.0)
        for stress in (40, 70):
            assert routing._guard_verdict(club, round_it, self.at(stress)) == "not_worth", stress
        assert routing._guard_verdict(club, round_it, self.at(80)) is None

    def test_a_long_run_of_lts4_still_buys_its_miles_on_a_club_ride(self) -> None:
        ctx = self.at(40)
        longer = analysis("l", "44" + "1" * 50 + "44" + "1" * 86)
        unbroken = analysis("s", "1" * 20 + "4" * 12 + "1" * 80)
        broken = analysis("b", "1" * 20 + "441" * 6 + "1" * 74)
        assert routing._guard_worth(unbroken, longer, ctx)
        assert not routing._guard_worth(broken, longer, ctx)


class TestTheRunCreditIsStressSaved:
    """Round 9 (the r8 panel, Default 1): Penn Station to Linthicum at 80. The run's credit
    was spent only as a discount on the longer route's length, floored at the shorter one's,
    and the rest thrown away: a route that shed a 4.17 mi run for 1.4 km more was "not worth"
    the few metres of climbing it added on a weekday, and worth it at the weekend."""

    def at(self, stress):
        ctx = context()
        ctx.stress = stress
        return ctx

    def routes(self):
        one_run = analysis("s", "1" * 17 + "3" * 67)
        # 1.4 km longer, 100 m less LTS 3, none of it in a run past a mile, and a climb.
        side_streets = analysis("l", ("3" * 11 + "1" * 2) * 6 + "1" * 20)
        assert side_streets.length_m - one_run.length_m == pytest.approx(1400.0)
        assert one_run.lts3_m - side_streets.lts3_m == pytest.approx(100.0)
        return one_run, side_streets

    def test_what_is_left_of_the_credit_pays_for_the_climbing(self) -> None:
        ctx = self.at(80)
        one_run, side_streets = self.routes()
        assert routing._run_weight_m(one_run, ctx) == pytest.approx(6700.0 - MILE)
        assert routing._guard_verdict(one_run, side_streets, ctx) is None
        # 300 m of climbing more: charged 150 at the guard's ratio, past the 100 m of LTS 3
        # saved by the metre. The 5.1 km of run it leaves pays for it.
        hilly = dataclasses.replace(side_streets, hill_m=300.0)
        assert refine.charged_m(hilly, ctx) - refine.charged_m(one_run, ctx) == 1700.0
        assert routing._guard_verdict(one_run, hilly, ctx) is None

    def test_the_same_climb_is_not_free_without_the_run(self) -> None:
        ctx = self.at(80)
        _one_run, side_streets = self.routes()
        in_pieces = analysis("p", ("3" * 10 + "1") * 6 + "3" * 7 + "1" * 11)
        assert in_pieces.length_m == 8400.0 and in_pieces.lts3_m == 6700.0
        hilly = dataclasses.replace(side_streets, hill_m=300.0)
        assert routing._guard_verdict(in_pieces, hilly, ctx) == "not_worth"

    def test_a_longer_run_on_the_longer_route_still_costs_it(self) -> None:
        ctx = self.at(80)
        shorter = analysis("s", ("3" * 10 + "1") * 4 + "1" * 20)
        longer = analysis("l", "3" * 38 + "1" * 30)
        shorter.events = [event(300.0, 3300.0)]
        assert not routing._guard_worth(shorter, longer, ctx)


class TestALongRunIsWeighedAgainstARedJunction:
    """Round 9 (the r8 panel, Default 2 and Tandem 1): Columbia to Ellicott City. The route
    with 806 m of unbroken LTS 4 and no red junction was "calmer" than the plan's own with
    205 m and one red, because the junction's cost is in the top figure and the run's weight
    was read only after that test. The run is now in that figure."""

    def routes(self):
        # 11.1 km with 800 m of LTS 4 in one run; 16.1 km with 200 m of it and a red
        # junction whose cost (4,500 ft, 1,372 m) is more than the 600 m of LTS 4 between.
        unbroken = analysis("s", "1" * 40 + "4" * 8 + "1" * 63)
        own = analysis("l", "44" + "1" * 159, events=[event(5000.0, 4500.0)])
        assert own.top_m > unbroken.top_m + 500.0
        return unbroken, own

    def tandem(self):
        ctx = context()
        ctx.stress = 80
        ctx.exposure = presets.exposure_for(presets.TANDEM)
        return ctx

    def test_on_a_ride_that_holds_lts4_the_run_outweighs_the_junction(self) -> None:
        unbroken, own = self.routes()
        ctx = self.tandem()
        assert not refine.calmer(own, unbroken, ctx), "by the top figure alone"
        runs = (routing._run_parts_m(own, ctx), routing._run_parts_m(unbroken, ctx))
        over = 800.0 - MILE / 4
        assert runs == ((0.0, 0.0), (0.0, pytest.approx(8 * over)))
        assert routing._guard_calmer(own, unbroken, runs, ctx)
        assert routing._guard_verdict(unbroken, own, ctx) is None

    def test_it_is_a_price_not_a_rule(self) -> None:
        """At the standard weight the 398 m past a quarter mile count once more, which is
        less than the junction: the own route is still not calmer on Default."""
        unbroken, own = self.routes()
        ctx = context()
        ctx.stress = 70
        assert routing._guard_verdict(unbroken, own, ctx) == "not_calmer"
        # And a run in pieces weighs nothing on the Tandem either.
        broken = analysis("b", "1" * 40 + "441" * 4 + "1" * 59)
        assert broken.lts4_m == unbroken.lts4_m and broken.length_m == unbroken.length_m
        assert routing._guard_verdict(broken, own, self.tandem()) == "not_calmer"

    def test_the_longer_route_with_the_longer_run_is_not_calmer_for_a_tie(self) -> None:
        """Two routes with the same LTS 4 metres: the one that rides them in one run past a
        quarter mile is not the calmer one."""
        ctx = context()
        ctx.stress = 70
        in_pieces = analysis("s", "1" * 20 + "441" * 4 + "3" * 5 + "1" * 60)
        one_run = analysis("l", "1" * 20 + "4" * 8 + "1" * 80)
        assert refine.calmer(one_run, in_pieces, ctx), "500 m less LTS 3, the same LTS 4"
        assert routing._guard_verdict(in_pieces, one_run, ctx) == "not_calmer"


class TestTheRunCreditIsNetOfWhatTheRouteLosesByTheMetre:
    """Review of #1662. With the runs in the calmer test, a longer route with more in its top
    figure by the metre (a red junction) can be the calmer one for the run it leaves. The
    worth rule then read the run's whole credit against the metres added and never the
    junction: where the credit covered the length, the charge was nothing and the stress
    lost by the metre was not looked at. The credit is now net of that loss."""

    def at(self, stress, tandem=False):
        ctx = context()
        ctx.stress = stress
        if tandem:
            ctx.exposure = presets.exposure_for(presets.TANDEM)
        return ctx

    def routes(self, longer_by):
        # 10 km with 1 km of LTS 4 in one run (598 m past a quarter mile: 1,195 m of run
        # weight); the longer route rides 400 m of LTS 4 in two pieces and crosses a red
        # junction of 3,300 ft (1,006 m): 406 m more in the top figure by the metre, 812 m
        # of LTS 3. So the run is worth 384 m of riding at Default, not 1,195.
        unbroken = analysis("s", "1" * 20 + "4" * 10 + "1" * 70)
        own = analysis("l", "44" + "1" * 50 + "44" + "1" * (46 + longer_by), events=[event(3000.0)])
        assert own.length_m - unbroken.length_m == pytest.approx(100.0 * longer_by)
        return unbroken, own

    def test_the_junction_is_paid_for_out_of_the_credit(self) -> None:
        ctx = self.at(70)
        unbroken, own = self.routes(10)
        runs = (routing._run_parts_m(own, ctx), routing._run_parts_m(unbroken, ctx))
        assert sum(runs[1]) - sum(runs[0]) == pytest.approx(2 * (1000.0 - MILE / 4))
        assert routing._guard_calmer(own, unbroken, runs, ctx)
        assert refine.stress_saved_m(unbroken, own, ctx) == pytest.approx(-2 * 405.84)
        # 1 km longer: inside the 1,195 m of credit, past the 384 m left of it.
        assert routing._guard_verdict(unbroken, own, ctx) == "not_worth"

    def test_what_is_left_of_the_credit_still_buys_its_metres(self) -> None:
        unbroken, own = self.routes(3)
        assert routing._guard_verdict(unbroken, own, self.at(70)) is None

    def test_a_junction_counts_once_where_the_guard_weighs_stress_twice(self) -> None:
        """At 80 the guard's ratio is 2 for metres of stress and a junction's cost counts
        once (`_guard_junction_m`): the 600 m of LTS 4 saved by the metre count 2,400 m, the
        junction 2,012, so the 2,391 m of credit and the 388 m between buy 2,779 m and no
        more (any length was bought, the junction's part taking it to the shorter route's)."""
        ctx = self.at(80)
        unbroken, own = self.routes(27)
        assert routing._guard_verdict(unbroken, own, ctx) is None
        unbroken, own = self.routes(29)
        assert routing._guard_verdict(unbroken, own, ctx) == "not_worth"

    def test_no_run_no_change(self) -> None:
        """A route with no run credit is weighed as before."""
        ctx = self.at(70)
        broken = analysis("b", "1" * 20 + "441" * 5 + "1" * 65)
        _unbroken, own = self.routes(3)
        assert routing._guard_verdict(broken, own, ctx) == "not_calmer"


class TestTheGuardSaysWhatDecided:
    """Round 9 (the r8 panel, Cargo new 1 and Tandem 2): the answer gave each route's verdict
    and not the figure that made it: the second figure, the charged distance, and what the
    longest LTS 4 run is ridden on."""

    def test_the_figures(self) -> None:
        ctx = context()
        ctx.stress = 80
        read = analysis("r", "1" * 10 + "4" * 8 + "3" * 4 + "1" * 20)
        pieces = list(read.pieces)
        for i in range(10, 18):
            pieces[i] = dataclasses.replace(
                pieces[i], use="road" if i < 15 else "cycleway", names=("Fifth Avenue South",)
            )
        read = dataclasses.replace(read, pieces=pieces)
        said = routing._guard_figures(({"summary": {"length": 4.2}}, {}, None, {}, 47), read, ctx)
        assert said["second_m"] == pytest.approx(read.second_m) == 400.0
        assert said["charged_m"] == pytest.approx(refine.charged_m(read, ctx))
        assert said["longest_lts4_run_m"] == 800.0
        assert said["longest_lts4_run_on"] == {
            "by_use_m": {"road": 500.0, "cycleway": 300.0},
            "street": "Fifth Avenue South",
        }

    def test_on_ice_the_figures_say_how_much_is_snow_and_how_much_descent(self) -> None:
        # Round 10 (the r9 panel, Group Ride new 1): a calmer rung refused for its ice
        # price could not say whether that price was snow or steep descent.
        option = ({"summary": {"length": 4.2}}, {}, None, {}, 47)
        read = dataclasses.replace(
            analysis("r", "1" * 40), ice_m=1900.0, snow_m=1600.0, snow_path_m=4000.0,
            very_steep_m=120.0,
        )  # fmt: skip
        dry = context()
        assert "ice_m" not in routing._guard_figures(option, read, dry)
        ctx = context()
        ctx.ice = 1.0
        said = routing._guard_figures(option, read, ctx)
        assert said["ice_m"] == round(refine.priced_ice_m(read, ctx), 1)
        assert (said["snow_m"], said["snow_path_m"], said["very_steep_m"]) == (
            1600.0,
            4000.0,
            120.0,
        )

    def test_a_sidewalk_is_never_in_the_run_and_no_run_is_none(self) -> None:
        read = on_sidewalk(analysis("r", "1" * 10 + "4" * 8 + "1" * 20), 13, 2)
        assert routing._longest_lts4_run_on(read)["by_use_m"] == {"unknown": 300.0}
        assert routing._longest_lts4_run_on(analysis("q", "1" * 20)) is None


class TestTheSliderScalesTheGuard:
    """The r7 panel, Default 1: at 80 ("low stress") the guard weighed a route as it does at
    20, a metre added per metre of LTS 3 saved. From Default's 70 to 80 the ratio now rises
    from 1 to 2 (our default, unmeasured)."""

    def at(self, stress, rate=0.0, maxcalm=False):
        ctx = context(rate=rate, maxcalm=maxcalm)
        ctx.stress = stress
        return ctx

    def test_the_ratio_by_position(self) -> None:
        assert routing._guard_ratio(self.at(None)) == 1.0
        assert routing._guard_ratio(self.at(20)) == 1.0
        assert routing._guard_ratio(self.at(70)) == 1.0
        assert routing._guard_ratio(self.at(75)) == pytest.approx(1.5)
        assert routing._guard_ratio(self.at(80)) == pytest.approx(2.0)
        # Above 80 the worth rule's own ratio where it is larger, never less than at 80.
        assert routing._guard_ratio(self.at(85, presets.calm_rate_for(85))) == pytest.approx(2.0)
        high = self.at(97, presets.calm_rate_for(97))
        assert routing._guard_ratio(high) == pytest.approx(refine.worth_ratio(high))
        assert refine.worth_ratio(high) > 2.0
        top = self.at(100, presets.CALM_RATE_MAX, maxcalm=True)
        assert routing._guard_ratio(top) == refine.WORTH_DEFAULT

    def test_low_stress_buys_two_metres_for_each_metre_of_lts3(self) -> None:
        """2 km more for 1.2 km less LTS 3, none of it in a long run."""
        shorter = analysis("s", ("3331") * 5 + "1" * 80)
        longer = analysis("l", "3" * 3 + "1" * 117)
        assert not routing._guard_worth(shorter, longer, self.at(70))
        assert routing._guard_worth(shorter, longer, self.at(80))
        # And not any distance: 3 km more is past twice the 1.2 km.
        much_longer = analysis("l", "3" * 3 + "1" * 127)
        assert not routing._guard_worth(shorter, much_longer, self.at(80))

    def test_a_red_junction_counts_at_its_own_price_once(self) -> None:
        """The ratio scales stress metres only: a red crossing avoided buys at 80 what it
        buys at 70, not twice that."""
        red = analysis("s", "1" * 100, events=[event(1500.0, 4500.0)])
        price_m = refine.WORTH_WEIGHTS.lts4 * red.red_m
        assert price_m > 300.0
        within = analysis("l", "1" * (100 + int(price_m // 100)))
        past = analysis("l", "1" * (101 + int(price_m // 100) + 1))
        for stress in (70, 80):
            assert routing._guard_worth(red, within, self.at(stress)), stress
            assert not routing._guard_worth(red, past, self.at(stress)), stress

    def test_a_red_junction_buys_the_plans_price_at_the_guards_ratio(self) -> None:
        """With the plan's red price set (`refine.red_detour_s_for`, round 8 H) a red taken
        off buys that price in riding under the guard too: at 80, where the guard's ratio is
        2 and the worth rule's 1, as much as at 70's ratio of 1, no more and no less."""
        red = analysis("s", "1" * 100, events=[event(1500.0, 4500.0)])
        for stress in (70, 80):
            ctx = self.at(stress)
            ctx.red_detour_s = refine.red_detour_s_for(80)
            price_m = ctx.red_detour_s * refine.QUIET_COST_FACTOR / ctx.quiet_cost
            assert price_m > refine.WORTH_WEIGHTS.lts4 * red.red_m + 200.0
            pieces = int(price_m // 100)
            assert routing._guard_worth(red, analysis("l", "1" * (100 + pieces)), ctx), stress
            assert not routing._guard_worth(red, analysis("l", "1" * (100 + pieces + 1)), ctx), (
                stress
            )

    def test_the_held_lts4_credit_is_in_the_same_ratio(self) -> None:
        tandem = self.at(80)
        tandem.exposure = presets.exposure_for(presets.TANDEM)
        shorter = analysis("s", "441" * 2 + "1" * 100)
        # 400 m of LTS 4 off: 800 at the worth weights and 2,400 held, each worth 2 m at 80.
        assert routing._guard_worth(shorter, analysis("l", "1" * 169), tandem)
        assert not routing._guard_worth(shorter, analysis("l", "1" * 172), tandem)


class TestATandemSidewalkIsNotWorseThanTheRoad:
    """The r7 panel, Tandem 2.2: Naples Pier to the Botanical Garden, 3.3 mi more to leave a
    kilometre of sidewalk. A sidewalk beside an LTS 4 road is rated LTS 4, so it was counted
    as Avoid (3) and credited again at the hold's 8 - 2: 9 a metre, more than the road (8).
    Tandem stays with the calm types (Stephen, 2026-12-11)."""

    def tandem(self):
        ctx = context()
        ctx.exposure = presets.exposure_for(presets.TANDEM)
        return ctx

    def test_the_hold_credits_no_sidewalk_metre(self) -> None:
        ctx = self.tandem()
        longer = analysis("l", "1" * 133)
        # In blocks, so no run is long (TestALongUnbrokenRun); the sidewalk is one run.
        road = analysis("r", "441" * 5 + "1" * 65)
        sidewalk = on_sidewalk(analysis("s", "4" * 10 + "1" * 70), 0, 10)
        assert routing._held_lts4_credit_m(road, longer, ctx) == pytest.approx(6000.0)
        assert routing._held_lts4_credit_m(sidewalk, longer, ctx) == 0.0
        # A connector's metres are not moved to Avoid, and keep the credit.
        short = on_sidewalk(analysis("s", "4" + "1" * 79), 0, 1)
        assert routing._held_lts4_credit_m(short, longer, ctx) == pytest.approx(600.0)

    def test_a_kilometre_of_sidewalk_does_not_buy_what_the_road_does(self) -> None:
        """5.3 km more to leave 1 km beside an LTS 4 road: worth it off the road (8,000 m
        saved), not off its sidewalk (3,000 m, as on every calm ride type)."""
        ctx = self.tandem()
        longer = analysis("l", "1" * 133)
        road = analysis("r", "441" * 5 + "1" * 65)
        sidewalk = on_sidewalk(analysis("s", "4" * 10 + "1" * 70), 0, 10)
        assert routing._guard_worth(road, longer, ctx)
        assert not routing._guard_worth(sidewalk, longer, ctx)
        default = context()
        assert routing._guard_worth(sidewalk, longer, default) == routing._guard_worth(
            sidewalk, longer, ctx
        ), "Tandem weighs a sidewalk as the calm types do"


def on_use(read: refine.Analysis, first: int, count: int, use: str) -> refine.Analysis:
    """The reading with `count` of its 100 m pieces from `first` on a way of Valhalla's `use`."""
    pieces = list(read.pieces)
    for i in range(first, first + count):
        pieces[i] = dataclasses.replace(pieces[i], use=use)
    return dataclasses.replace(read, pieces=pieces)


class TestAFootwayBesideARoadIsReadAsASidewalk:
    """Round 10 (the r9 panel of 2026-12-11, Tandem 2): Naples Pier to the Botanical Garden,
    1.75 times the direct route. The "696 m LTS 4 run" on the 5.21 mi route was 605 m of
    footway and 91 m of crosswalk: a plain `highway=footway` beside the arterial, which
    Valhalla calls "footway", not "sidewalk", so the guard weighed it as the road itself at
    Tandem's 8 a metre and as one long unbroken run."""

    # Footway beside the arterial, as the 5.21 mi route's (a crosswalk is still read as its
    # junction is rated: not changed here).
    def footway(self) -> refine.Analysis:
        read = analysis("f", "1" * 10 + "4" * 7 + "1" * 20)
        return on_use(read, 10, 7, "footway")

    def test_it_is_no_run_and_ends_one(self) -> None:
        road = analysis("r", "1" * 10 + "4" * 7 + "1" * 20)
        assert routing._busy_runs(road)[1] == [700.0]
        assert routing._busy_runs(self.footway()) == ([], [])
        assert routing._longest_lts4_run_on(self.footway()) is None
        ctx = context()
        ctx.exposure = presets.exposure_for(presets.TANDEM)
        assert routing._run_weight_m(road, ctx) > 0.0 == routing._run_weight_m(self.footway(), ctx)
        # 300 m of road, 100 m of footway, 300 m of road: two runs, not one of 700 m.
        split = on_use(road, 13, 1, "pedestrian")
        assert routing._busy_runs(split)[1] == [300.0, 300.0]

    def test_a_footway_away_from_traffic_is_a_path_as_before(self) -> None:
        calm = on_use(analysis("p", "1" * 10 + "2" * 7 + "1" * 20), 10, 7, "footway")
        assert routing._on_long_foot_way(calm) == set()
        assert not routing._foot_beside_road(calm.pieces[12], calm.rated_classes[12])

    def test_tandems_hold_credits_no_long_footway_metre(self) -> None:
        ctx = context()
        ctx.exposure = presets.exposure_for(presets.TANDEM)
        longer = analysis("l", "1" * 133)
        road = analysis("r", "441" * 5 + "1" * 65)
        footway = on_use(analysis("s", "4" * 10 + "1" * 70), 0, 10, "footway")
        assert routing._held_lts4_credit_m(road, longer, ctx) == pytest.approx(6000.0)
        assert routing._held_lts4_credit_m(footway, longer, ctx) == 0.0
        # A connector's length of it keeps the credit, as a short sidewalk does.
        short = on_use(analysis("s", "4" + "1" * 79), 0, 1, "footway")
        assert routing._held_lts4_credit_m(short, longer, ctx) == pytest.approx(600.0)
        # 5.3 km more to leave 1 km of footway: not worth it, as off a sidewalk; off the road
        # it still is.
        assert routing._guard_worth(road, longer, ctx)
        assert not routing._guard_worth(footway, longer, ctx)


class TestTheGuardSaysWhatItWeighed:
    """The r7 panel: nothing on the answer said why a rung was kept."""

    def test_each_route_its_figures_and_its_verdict(self, monkeypatch) -> None:
        own = (trip("own", 13.7), analysis("l", ("3" * 14 + "1" * 20) * 3 + "1" * 35))
        fit = (trip("f", 8.4), analysis("p", ("3" * 10 + "1") * 6 + "3" * 7 + "1" * 11))
        reads = {id(own[0]): own[1], id(fit[0]): fit[1]}
        monkeypatch.setattr(refine, "analyse", lambda t, _ctx, _deadline: reads[id(t)])
        own_option = (own[0], {}, {}, {}, None)
        fit_option = (fit[0], {}, {}, {}, 20)
        ctx = context()
        ctx.stress = 80
        said: dict = {}
        kept = routing._worth_first(own_option, fit_option, [own_option], ctx, said=said)
        assert kept is fit_option
        assert said["ratio"] == 2.0 and said["kept_at"] == 20
        shortest, longest = said["routes"]
        assert shortest["at"] == 20 and shortest["verdict"] == "shortest"
        assert shortest["length_m"] == 8400.0 and shortest["lts3_m"] == 6700.0
        assert shortest["longest_lts3_run_m"] == 1000.0 and shortest["run_weight_m"] == 0.0
        assert longest["at"] is None and longest["verdict"] == "not_worth"
        assert longest["longest_lts3_run_m"] == 1400.0 and longest["reds"] == 0

    def test_the_long_run_is_said_where_it_decides(self, monkeypatch) -> None:
        own = (trip("own", 13.7), analysis("l", ("3" * 14 + "1" * 20) * 3 + "1" * 35))
        fit = (trip("f", 8.4), analysis("s", "1" * 17 + "3" * 67))
        reads = {id(own[0]): own[1], id(fit[0]): fit[1]}
        monkeypatch.setattr(refine, "analyse", lambda t, _ctx, _deadline: reads[id(t)])
        own_option = (own[0], {}, {}, {}, None)
        fit_option = (fit[0], {}, {}, {}, 20)
        said: dict = {}
        kept = routing._worth_first(own_option, fit_option, [own_option], context(), said=said)
        assert kept is own_option and said["kept_at"] is None
        assert said["routes"][0]["run_weight_m"] == pytest.approx(6700.0 - MILE, abs=0.1)
        assert said["routes"][1]["verdict"] == "kept"


class TestOffRoadDirtIsCredited:
    """Review of #1627: once guarded, Gravel's dirt counted for nothing where two routes were
    weighed. The unpaved metres the longer route rides more come off its length, one for one
    (`dirtseek.WORTH`), on Gravel, Mountain Goat and Mountain Bike only."""

    def pair(self):
        shorter = analysis("s", "3" * 2 + "1" * 60)
        longer = dataclasses.replace(analysis("l", "1" * 72), unpaved_m=900.0)
        return shorter, longer

    def test_extra_dirt_buys_its_own_metres(self) -> None:
        """1 km more for 200 m of LTS 3: not worth it; with 900 m more dirt, 100 m more is."""
        ctx = context()
        shorter, longer = self.pair()
        assert not routing._guard_worth(shorter, longer, ctx)
        assert routing._guard_worth(shorter, longer, ctx, offroad=True)

    def test_dirt_the_shorter_route_rides_too_buys_nothing(self) -> None:
        ctx = context()
        shorter, longer = self.pair()
        shorter = dataclasses.replace(shorter, unpaved_m=900.0)
        assert not routing._guard_worth(shorter, longer, ctx, offroad=True)

    def test_a_busier_route_is_not_kept_for_its_dirt(self) -> None:
        ctx = context()
        shorter = analysis("s", "1" * 62)
        longer = dataclasses.replace(analysis("l", "3" * 4 + "1" * 68), unpaved_m=5000.0)
        assert not routing._guard_worth(shorter, longer, ctx, offroad=True)

    def test_the_first_route_and_later_ones_take_the_flag(self, monkeypatch) -> None:
        ctx = context()
        shorter, longer = self.pair()
        reads = {"s": shorter, "l": longer}
        monkeypatch.setattr(refine, "analyse", lambda t, *_a, **_k: reads[t["legs"][0]["shape"]])
        own = (trip("l", 7.2), None, None, None, None)
        short = (trip("s", 6.2), None, None, None, None)
        assert routing._worth_first(own, short, [own], ctx) is short
        assert routing._worth_first(own, short, [own], ctx, offroad=True) is own
        assert not routing._weigh_later(trip("s", 6.2), ctx)(longer)
        assert routing._weigh_later(trip("s", 6.2), ctx, offroad=True)(longer)


class TestTheLadderBelowTheSlider:
    def run(self, monkeypatch, below: int, target_m: float):
        calls = []

        def call(variant, endpoint, payload, deadline):
            use_roads = payload["costing_options"]["bicycle"]["use_roads"]
            calls.append(use_roads)
            return {"trip": trip("x", 60 - 20 * use_roads)}

        monkeypatch.setattr(routing, "_call", call)
        got = routing._fit_target(
            trip("own", 62.0), {"locations": []}, {"bicycle": {}}, {"bicycle": {}}, target_m,
            "default", 0, False, False, "standard",
            routing.Deadline(routing.clock() + 100, 35), (False, False), below,
        )  # fmt: skip
        return got, calls

    def test_only_the_rungs_busier_than_the_slider_are_asked(self, monkeypatch) -> None:
        (fit, past, _unfinished), calls = self.run(monkeypatch, 70, 30_000.0)
        assert calls == [presets.use_roads_for(40), presets.use_roads_for(0)]
        assert fit is None and [o[4] for o in past] == [None, 40, 0]

    def test_the_bisection_runs_up_to_the_slider_not_past_it(self, monkeypatch) -> None:
        # Every rung fits: the calmest found is just under Default's own position.
        (fit, _past, _unfinished), _calls = self.run(monkeypatch, 70, 61_000.0)
        assert 40 < fit[4] < 70

    def test_at_the_direct_end_there_is_no_rung(self, monkeypatch) -> None:
        (fit, past, unfinished), calls = self.run(monkeypatch, 0, 30_000.0)
        assert fit is None and calls == [] and len(past) == 1 and unfinished is False


class TestTheLadderAsksAhead:
    """Round 4 (speed, 2026-12-10): the direct guard's ladder starts the position it will
    ask next beside the one it is asking, on the router pool, and tells its caller each route
    that will be read so its trace can start (`routing._fit_target`'s `lookahead` and
    `found`). The positions read, their order, the route that fits and the routes past the
    distance are the ones the ladder found one call at a time."""

    POSITION = {presets.use_roads_for(p): p for p in range(101)}

    def run(self, monkeypatch, lengths, below, target_m, lookahead):
        """(fit's position, the positions past the distance, unfinished), the positions the
        router was asked, and the positions told to `found`. `lengths`: position -> km, or
        None where the router refuses the position."""
        asked, told = [], []

        def call(variant, endpoint, payload, deadline):
            position = self.POSITION[payload["costing_options"]["bicycle"]["use_roads"]]
            asked.append(position)
            km = lengths(position)
            if km is None:
                raise routing.RouterRefused(400, 442, "no path")
            return {"trip": trip(f"at {position}", km)}

        monkeypatch.setattr(routing, "_call", call)
        fit, past, unfinished = routing._fit_target(
            trip("own", 62.0), {"locations": []}, {"bicycle": {}}, {"bicycle": {}}, target_m,
            "default", 0, False, False, "standard",
            routing.Deadline(routing.clock() + 100, 35), (False, False), below,
            found=lambda option: told.append(option[4]), lookahead=lookahead,
        )  # fmt: skip
        got = (None if fit is None else fit[4], [o[4] for o in past], unfinished)
        return got, asked, told

    def cases(self):
        rng = random.Random(1210)
        for _ in range(60):
            below = rng.choice([None, 100, 80, 70, 55, 40, 20, 10])
            target_km = rng.uniform(20.0, 61.0)
            # Longer toward the calm end, with noise, and a refusal now and then.
            noise = {p: rng.uniform(-4.0, 4.0) for p in range(101)}
            refused = {p for p in range(101) if rng.random() < 0.08}
            yield (
                below,
                target_km * 1000.0,
                lambda p, noise=noise, refused=refused: (
                    None if p in refused else 22.0 + 0.4 * p + noise[p]
                ),
            )

    def test_the_same_routes_are_found_and_read_in_the_same_order(
        self, monkeypatch, settings
    ) -> None:
        settings.ROUTER_PARALLEL_CALLS = 3
        seen_ahead = 0
        for below, target_m, lengths in self.cases():
            plain, asked, told = self.run(monkeypatch, lengths, below, target_m, False)
            ahead, asked_ahead, told_ahead = self.run(monkeypatch, lengths, below, target_m, True)
            assert ahead == plain and told_ahead == told, (below, target_m)
            # Every position the plain ladder asked is asked; at most one more a step.
            assert not Counter(asked) - Counter(asked_ahead)
            assert len(asked_ahead) <= 2 * len(asked) + 1
            seen_ahead += len(asked_ahead) > len(asked)
        assert seen_ahead, "the cases never asked ahead"

    def test_with_the_pool_off_or_without_lookahead_nothing_more_is_asked(
        self, monkeypatch, settings
    ) -> None:
        for below, target_m, lengths in self.cases():
            settings.ROUTER_PARALLEL_CALLS = 3
            _plain, asked, _told = self.run(monkeypatch, lengths, below, target_m, False)
            settings.ROUTER_PARALLEL_CALLS = 1
            got = self.run(monkeypatch, lengths, below, target_m, True)
            assert got[1] == asked

    def test_the_caller_is_told_each_route_past_the_distance_and_the_one_that_fits(
        self, monkeypatch
    ) -> None:
        # Laurel to College Park at Default: 40 is past the distance, 0 fits, then 20 and 30
        # fit and 35 does not. The routes at 0 and 20, which fitted and were bettered, are
        # never told: nobody reads them.
        got, asked, told = self.run(
            monkeypatch, lambda p: 30.0 if p >= 35 else 20.0, 70, 25_000.0, False
        )
        assert asked == [40, 0, 20, 30, 35]
        assert got == (30, [None, 40, 35], False)
        assert told == [40, 35, 30]

    def test_a_failed_ask_ahead_counts_only_where_it_is_read(self, monkeypatch, settings) -> None:
        """Review of #1632: an ask ahead keeps its own recorder, joined to the request's where
        it is read, so one never read that failed does not keep the answer out of the cache
        (`timing.Timings.failures`, `route_cache.keepable`)."""
        from core import timing

        settings.ROUTER_PARALLEL_CALLS = 3

        def failures(down: set) -> int:
            def transport(url, payload, timeout):
                position = self.POSITION[payload["costing_options"]["bicycle"]["use_roads"]]
                time.sleep(0.02)
                if position in down:
                    raise routing.RouterUnavailable("down")
                return {"trip": trip(f"at {position}", 20.0)}

            monkeypatch.setattr(routing, "_transport", transport)
            recorder = timing.Timings()
            token = timing.start(recorder)
            try:
                fit, _past, _unfinished = routing._fit_target(
                    trip("own", 62.0), {"locations": []}, {"bicycle": {}}, {"bicycle": {}},
                    25_000.0, "default", 0, False, False, "standard",
                    routing.Deadline(routing.clock() + 100, 35), (False, False), 70,
                    lookahead=True,
                )  # fmt: skip
            finally:
                timing.stop(token)
            assert fit is not None
            return recorder.failures

        # 40 fits: 0, asked ahead in case it did not, is never read.
        assert failures({0}) == 0
        # 55, the first middle, is read: its failure counts.
        assert failures({55}) == 1

    def test_five_calls_wait_for_about_three(self, monkeypatch, settings) -> None:
        settings.ROUTER_PARALLEL_CALLS = 3
        began: dict[int, float] = {}
        ended: dict[int, float] = {}
        pooled: dict[int, bool] = {}

        def call(variant, endpoint, payload, deadline):
            position = self.POSITION[payload["costing_options"]["bicycle"]["use_roads"]]
            began[position] = time.monotonic()
            pooled[position] = routing.parallel.inside()
            time.sleep(0.1)
            ended[position] = time.monotonic()
            return {"trip": trip(f"at {position}", 30.0 if position >= 35 else 20.0)}

        monkeypatch.setattr(routing, "_call", call)
        fit, past, _unfinished = routing._fit_target(
            trip("own", 62.0), {"locations": []}, {"bicycle": {}}, {"bicycle": {}}, 25_000.0,
            "default", 0, False, False, "standard",
            routing.Deadline(routing.clock() + 100, 35), (False, False), 70, lookahead=True,
        )  # fmt: skip
        assert fit[4] == 30 and [o[4] for o in past] == [None, 40, 35]
        # 40 with 0 (and 55, in case 40 fitted); 20 with 30 (and 10); then 35 (and 25).
        assert set(began) == {40, 0, 55, 20, 30, 10, 35, 25}
        assert began[0] < ended[40] and began[30] < ended[20]
        # A position not already asked ahead is asked on the plan's own thread, never queued
        # on the pool behind the asks ahead (review of #1632): the first rung here; every
        # later one was started ahead.
        assert pooled == {p: p != 40 for p in began}, pooled
        assert began[20] >= ended[40] and began[35] >= ended[20]


class TestWorthItsMiles:
    """`routing._worth_first`: below the top, the longest first route worth its miles."""

    def pick(self, monkeypatch, own, others, ctx=None):
        ctx = ctx or context()
        reads = {id(t): read for t, read in [own, *others]}
        monkeypatch.setattr(refine, "analyse", lambda t, _ctx, _deadline: reads[id(t)])
        own_option = (own[0], {}, {}, {}, None)
        options = [(t, {}, {}, {}, 40 - i) for i, (t, _read) in enumerate(others)]
        got = routing._worth_first(own_option, options[0], [own_option, *options[1:]], ctx)
        return got[4]

    def test_the_own_route_is_weighed_once_and_is_the_one_kept(self, monkeypatch) -> None:
        """The ladder (`_fit_target`) hands the own route back in a tuple of its own: the plan
        still sees its own route kept, and keeps the router's alternatives asked with it."""
        own_trip, own_read = trip("own", 20.0), analysis("o", "1" * 200)
        busy_trip, busy_read = trip("d", 12.8), analysis("d", "4" * 60 + "1" * 68)
        reads = {id(own_trip): own_read, id(busy_trip): busy_read}
        monkeypatch.setattr(refine, "analyse", lambda t, _ctx, _deadline: reads[id(t)])
        own, copy = (own_trip, {}, {}, {}, None), (own_trip, {}, {}, {}, None)
        said: dict = {}
        fit = (busy_trip, {}, {}, {}, 40)
        assert routing._worth_first(own, fit, [copy], context(), False, said) is own
        assert [row["verdict"] for row in said["routes"]] == ["shortest", "kept"]

    def test_on_a_plan_for_ice_added_steep_descent_is_weighed_not_struck_out(
        self, monkeypatch
    ) -> None:
        """Round 8 (the r7 panel of 2026-12-11, B): Group Ride, Rockville to Poolesville with
        ice "likely". The router's own route is the snow-covered towpath; the club roads at
        the next rung have 270 m at 8%; the busiest rung is Darnestown Road, 2.7 km of LTS 4.
        Struck out for its descent, the club route left the guard the arterial. Weighed with
        its ice price, it is the one kept."""
        flat_ms = 6.5
        towpath = dataclasses.replace(analysis("o", "1" * 410), ice_m=20000.0)
        club_ice_m = 270.0 * ice_spots.descent_s_per_m(0.084) * flat_ms
        club = dataclasses.replace(
            analysis("c", "3" * 40 + "1" * 316), very_steep_m=270.0, ice_m=club_ice_m
        )
        arterial = analysis("d", "4" * 27 + "3" * 120 + "1" * 143)
        own = (trip("own", 41.0), towpath)
        others = [(trip("d", 29.0), arterial), (trip("c", 35.6), club)]
        ctx = context()
        ctx.ice, ctx.ice_hold_steep = 1.0, True
        assert refine.ice_steeper(club, towpath, ctx)
        assert self.pick(monkeypatch, own, others, ctx) == 39

    def test_between_routes_as_busy_the_ice_a_steeper_one_adds_ranks_them(
        self, monkeypatch
    ) -> None:
        """Where neither route is busier the charged distance ranks them (`refine.level3`),
        the ice in it: a shorter route that adds very steep descent stays out where that
        costs more than the metres it saves, and comes in where it does not."""
        own = (trip("own", 11.6), analysis("o", "3" * 9 + "1" * 107))
        dear = dataclasses.replace(
            analysis("d", "3" * 9 + "1" * 101), very_steep_m=400.0, ice_m=3000.0
        )
        cheap = dataclasses.replace(dear, very_steep_m=150.0, ice_m=300.0)
        ctx = context()
        ctx.ice, ctx.ice_hold_steep = 1.0, True
        assert self.pick(monkeypatch, own, [(trip("d", 11.0), dear)], ctx) is None
        assert self.pick(monkeypatch, own, [(trip("d", 11.0), cheap)], ctx) == 40

    def test_an_hour_more_for_a_little_lts3_is_not_kept(self, monkeypatch) -> None:
        """Sarasota to Siesta Key at Default: 12.3 km more to ride 0.9 km of LTS 3 in place
        of 3.8 km."""
        own = (trip("own", 23.3), analysis("o", "3" * 9 + "1" * 224))
        direct = (trip("d", 11.0), analysis("d", "3" * 38 + "1" * 72))
        assert self.pick(monkeypatch, own, [direct]) == 40

    def test_a_long_way_round_a_long_busy_road_is_kept(self, monkeypatch) -> None:
        """Glenmont to Olney at 80: 7.2 km more to leave miles of LTS 4 (Georgia Ave)."""
        own = (trip("own", 20.0), analysis("o", "1" * 200))
        direct = (trip("d", 12.8), analysis("d", "4" * 60 + "1" * 68))
        assert self.pick(monkeypatch, own, [direct]) is None

    def test_the_route_in_between_is_kept_where_only_it_is_worth_it(self, monkeypatch) -> None:
        own = (trip("own", 23.0), analysis("o", "1" * 230))
        middle = (trip("m", 12.0), analysis("m", "3" * 5 + "1" * 115))
        direct = (trip("d", 11.0), analysis("d", "3" * 30 + "1" * 80))
        assert self.pick(monkeypatch, own, [direct, middle]) == 39

    def test_a_ride_that_holds_lts4_weighs_it_at_its_own_weight(self, monkeypatch) -> None:
        """The r5 panel, Tandem 1: Columbia to Ellicott City at 80 traded 2.2 mi for 806 m of
        unbroken LTS 4 (Columbia Road), weighed as Default weighs it. On a ride that holds LTS 4
        each rated metre of it saved counts at the ride's own weight (8, item 250), so the
        router's own route, 3.5 km longer for 400 m less LTS 4 and 1 km less LTS 3, stays."""
        own = (trip("own", 16.0), analysis("o", "4" * 4 + "3" * 10 + "1" * 146))
        # In pieces a block apart, so no run is long enough to weigh above its metres
        # (`routing._run_weight_m`, TestALongUnbrokenRun).
        scattered = "441" * 4 + "333331" * 4 + "1" * 89
        fit = (trip("f", 12.5), analysis("f", scattered))
        assert self.pick(monkeypatch, own, [fit]) == 40, "Default: not worth 3.5 km"
        tandem = context()
        tandem.exposure = presets.exposure_for(presets.TANDEM)
        assert tandem.exposure.hold_lts4
        assert self.pick(monkeypatch, own, [fit], tandem) is None

    def test_lts4_traded_for_junction_cost_earns_no_held_credit(self, monkeypatch) -> None:
        """The hold ranks a red or Avoid-rated junction as LTS 4 (259): a longer route that
        rides 400 m less LTS 4 for 400 m of junction cost saves nothing at 8 a metre, so the
        3.5 km it adds are weighed at the worth rule's own weights and the shorter is kept."""
        own_read = analysis("o", "4" * 4 + "3" * 10 + "1" * 146)
        own_read.avoid_junction_m = 400.0
        own = (trip("own", 16.0), own_read)
        fit = (trip("f", 12.5), analysis("f", "441" * 4 + "333331" * 4 + "1" * 89))
        tandem = context()
        tandem.exposure = presets.exposure_for(presets.TANDEM)
        assert self.pick(monkeypatch, own, [fit], tandem) == 40

    def test_a_ride_read_a_level_up_counts_only_its_real_lts4(self, monkeypatch) -> None:
        """Novice reads LTS 3 as its held LTS 4 (`Exposure.shift`): below the top of the slider
        that is not credited at 8, or any long router's route came back (Sarasota to Siesta
        Key)."""
        own = (trip("own", 23.3), analysis("o", "3" * 9 + "1" * 224))
        within = (trip("w", 11.0), analysis("w", "3" * 38 + "1" * 72))
        novice = context()
        novice.exposure = presets.exposure_for(presets.NOVICE)
        for _t, read in (own, within):
            read.real_classes = list(read.classes)
            read.classes = refine.shift_classes(read.classes, 1)
        assert self.pick(monkeypatch, own, [within], novice) == 40

    def test_a_red_crossing_avoided_counts_for_the_longer_route(self, monkeypatch) -> None:
        own = (trip("own", 13.0), analysis("o", "1" * 130, events=[]))
        direct = (trip("d", 11.0), analysis("d", "1" * 110, events=[event(1500.0, 4500.0)]))
        assert self.pick(monkeypatch, own, [direct]) is None

    def test_on_ice_a_short_8_percent_descent_does_not_outweigh_miles(self, monkeypatch) -> None:
        """Fast, Tenleytown to Georgetown with ice "likely" (the all-types review, B2) had the
        dry route swapped in with the ice unpriced; the fix struck out every route with more
        8% descent. With the ice priced in the worth rule's distance, 150 m at 8% is weighed
        against the 12.3 km the router's own route adds, and no longer decides alone."""
        own = (trip("own", 23.3), analysis("o", "3" * 9 + "1" * 224))
        ice_m = 150.0 * ice_spots.descent_s_per_m(0.08) * 6.5
        steep = dataclasses.replace(
            analysis("d", "3" * 38 + "1" * 72), very_steep_m=150.0, ice_m=ice_m
        )
        ctx = context()
        ctx.ice, ctx.ice_hold_steep = 1.0, True
        assert self.pick(monkeypatch, own, [(trip("d", 11.0), steep)], ctx) == 40

    def test_on_a_dry_plan_a_ride_warned_of_descents_pays_for_them(self, monkeypatch) -> None:
        """Round 8 (the r7 panel of 2026-12-11, E-bike 1): Tenleytown to Georgetown rode
        0.94 mi more downhill than up, because the route by the same streets has two descents
        shown at 8% and the guard struck out any route with more. The descent is a price in
        the worth rule's distance (`refine.dry_descent_s`, `Analysis.descent_m`): nothing at
        the 8% line, 1.5 s a metre from 11%."""
        flat_ms = 6.7  # an E-bike's 15 mph
        at_line = [ice_spots.Spot(ice_spots.DESCENT, 0.0, 270.0, grade=0.084)]
        past_it = [ice_spots.Spot(ice_spots.DESCENT, 0.0, 210.0, grade=0.12)]
        assert refine.dry_descent_s(at_line) == pytest.approx(270.0 * 0.2)
        assert refine.dry_descent_s(past_it) == pytest.approx(210.0 * 1.5)
        # A descent the map marks orange (7.6% shown as 8%) or right at the line is free.
        assert (
            refine.dry_descent_s([ice_spots.Spot(ice_spots.DESCENT, 0.0, 300.0, grade=0.078)])
            == 0.0
        )
        assert (
            refine.dry_descent_s([ice_spots.Spot(ice_spots.DESCENT, 0.0, 300.0, grade=0.06)]) == 0.0
        )
        ctx = context()
        ctx.descent_hold = True
        # Tenleytown: 1.5 km more to save 300 m of LTS 3; the two 8% descents cost 360 m.
        own = (trip("own", 8.8), analysis("o", "1" * 88))
        same_streets = dataclasses.replace(
            analysis("d", "3" * 3 + "1" * 70),
            very_steep_m=270.0,
            descent_m=refine.dry_descent_s(at_line) * flat_ms,
        )
        assert self.pick(monkeypatch, own, [(trip("d", 7.3), same_streets)], ctx) == 40
        # Laurel (the r5 panel, E-bike 2): 210 m at 12% costs 2.1 km, more than the 1.5 km
        # the router's own route adds, so that stays; without the price it would not.
        own = (trip("own", 12.5), analysis("o", "3" * 9 + "1" * 116))
        gate = analysis("d", "3" * 20 + "1" * 90)
        priced = dataclasses.replace(
            gate, very_steep_m=210.0, descent_m=refine.dry_descent_s(past_it) * flat_ms
        )
        assert refine.charged_m(priced, ctx) - refine.charged_m(gate, ctx) == priced.descent_m
        assert self.pick(monkeypatch, own, [(trip("d", 11.0), priced)], ctx) is None
        assert self.pick(monkeypatch, own, [(trip("d", 11.0), gate)], ctx) == 40
        # Where neither is calmer, the route that costs more with its descent stays out.
        level = (trip("own", 11.5), analysis("o", "3" * 20 + "1" * 95))
        assert self.pick(monkeypatch, level, [(trip("d", 11.0), priced)], ctx) is None
        mild = dataclasses.replace(priced, very_steep_m=270.0, descent_m=360.0)
        assert self.pick(monkeypatch, level, [(trip("d", 11.0), mild)], ctx) == 40
        # Nor where the longer route on the map is a little busier (review of #1657): the
        # one with the dear descent is the longer of the two by charged distance, and must be
        # worth that. 500 m less LTS 3 does not buy 1.6 km; it does buy a descent of 360 m.
        busier = (trip("own", 11.5), analysis("o", "3" * 25 + "1" * 90))
        assert self.pick(monkeypatch, busier, [(trip("d", 11.0), priced)], ctx) is None
        assert self.pick(monkeypatch, busier, [(trip("d", 11.0), mild)], ctx) == 40

    def test_a_route_that_cannot_be_read_is_not_chosen(self, monkeypatch) -> None:
        own = (trip("own", 23.3), analysis("o", "3" * 9 + "1" * 224))
        unread = (trip("d", 11.0), None)
        assert self.pick(monkeypatch, own, [unread]) is None

    def test_the_routers_own_route_stays_where_it_cannot_be_read(self, monkeypatch) -> None:
        """Out of time before the router's own route is read: the busier, shorter route was
        kept unweighed against it (review of PR #1609)."""
        own = (trip("own", 13.0), None)
        direct = (trip("d", 11.0), analysis("d", "4" * 60 + "1" * 50))
        assert self.pick(monkeypatch, own, [direct]) is None


class TestOffTheSidewalkTheGuardBrought:
    """The all-types review of 2026-12-10, A3: Group Ride, Laurel to College Park. The guard
    kept the route at a busier slider position, 384 m of it on the sidewalk beside Ammendale
    Rd, where the road's bike lane has 111 m of LTS 4. A ride that skips sidewalks asks once
    for the kept route off them, and the guard's own weighing takes it or not."""

    def pick(self, monkeypatch, off_read, ctx=None, own_sidewalk=0, kept_sidewalk=4, own="1" * 270):
        ctx = ctx or dataclasses.replace(context(), exposure=presets.EXPOSURE_OFF_SIDEWALKS)
        self.ctx = ctx
        own = (trip("own", 27.0), on_sidewalk(analysis("o", own), 100, own_sidewalk))
        kept = (
            trip("kept", 23.0),
            on_sidewalk(analysis("k", "1" * 100 + "4" * 4 + "1" * 126), 100, kept_sidewalk),
        )
        off = trip("off", off_read.length_m / 1000.0) if off_read is not None else None
        reads = {id(own[0]): own[1], id(kept[0]): kept[1]}
        if off is not None:
            reads[id(off)] = off_read
        asks = []

        self.deadlines = []

        def call(variant, endpoint, payload, deadline):
            asks.append(payload)
            self.deadlines.append(deadline)
            return {"trip": off} if off is not None else {}

        monkeypatch.setattr(routing, "_call", call)
        monkeypatch.setattr(refine, "analyse", lambda t, _ctx, _deadline: reads[id(t)])
        own_option = (own[0], {}, {}, {}, None)
        kept_option = (kept[0], {"alternates": 2, "locations": []}, {}, {"bicycle": {}}, 30)
        got = routing._worth_first(own_option, kept_option, [own_option], ctx)
        return got, kept_option, off, asks

    def test_a_ride_that_skips_sidewalks_takes_the_road_beside(self, monkeypatch) -> None:
        """230 m more, 100 m of LTS 4 in the road in place of 400 m of sidewalk."""
        road = analysis("r", "1" * 100 + "4" + "1" * 131)
        got, kept, off, asks = self.pick(monkeypatch, road)
        assert got[0] is off and got[4] == 30, "the same slider position, off the sidewalk"
        assert len(asks) == 1 and "alternates" not in asks[0]
        excluded = asks[0]["exclude_locations"]
        assert 4 <= len(excluded) <= 11, "points along the 400 m of sidewalk, and no more"
        assert got[1] is asks[0], "the passes after it ask with the sidewalk left out"
        assert self.ctx.kept_excludes == [(e["lon"], e["lat"]) for e in excluded], "the ice too"
        # Asked inside the late deadline, as its reading is: the answer's reserve is kept.
        assert self.deadlines[0].at == refine.late_deadline(self.ctx).at

    def test_a_tandem_stays_with_the_calm_types(self, monkeypatch) -> None:
        """The r5 panel, Tandem 2: Naples Pier to the Botanical Garden, 1,041 m of sidewalk
        kept by the guard. The owner's call (Stephen 2026-12-11): Tandem stays with the calm
        types and does not weigh long sidewalks as Avoid, so it is not asked off them
        (`presets.TANDEM_SKIPS_SIDEWALKS`)."""
        tandem = dataclasses.replace(context(), exposure=presets.exposure_for(presets.TANDEM))
        road = analysis("r", "1" * 100 + "4" + "1" * 131)
        got, kept, _off, asks = self.pick(monkeypatch, road, tandem)
        assert asks == [] and got is kept

    def test_a_way_off_it_onto_more_busy_road_is_not_taken(self, monkeypatch) -> None:
        busier = analysis("b", "1" * 100 + "4" * 7 + "1" * 125)
        got, kept, _off, asks = self.pick(monkeypatch, busier)
        assert got is kept and len(asks) == 1 and self.ctx.kept_excludes == []

    def test_nor_one_not_worth_its_miles(self, monkeypatch) -> None:
        """1,200 m of LTS 3 saved (400 m of sidewalk at Avoid's 3) against 2 km added."""
        long_way = analysis("l", "1" * 250)
        got, kept, _off, _asks = self.pick(monkeypatch, long_way)
        assert got is kept

    def test_nor_one_longer_than_the_routers_own_route(self, monkeypatch) -> None:
        """Worth its 4.1 km at the top's five metres a metre saved, but the guard never
        answers with more miles than the router's own route had."""
        ctx = dataclasses.replace(
            context(rate=presets.CALM_RATE_MAX), exposure=presets.EXPOSURE_OFF_SIDEWALKS
        )
        busy_own = "4" * 4 + "1" * 266
        got, kept, _off, asks = self.pick(monkeypatch, analysis("p", "1" * 271), ctx, own=busy_own)
        assert got is kept and len(asks) == 1
        got, _kept, off, _asks = self.pick(monkeypatch, analysis("p", "1" * 269), ctx, own=busy_own)
        assert got[0] is off

    def test_a_calm_ride_is_not_asked_off_the_sidewalk(self, monkeypatch) -> None:
        got, kept, _off, asks = self.pick(monkeypatch, analysis("r", "1" * 232), context())
        assert got is kept and asks == []

    def test_nothing_is_asked_where_the_route_brought_no_more_sidewalk(self, monkeypatch) -> None:
        road = analysis("r", "1" * 232)
        got, kept, _off, asks = self.pick(monkeypatch, road, own_sidewalk=4)
        assert got is kept and asks == []
        got, kept, _off, asks = self.pick(monkeypatch, road, kept_sidewalk=1)
        assert got is kept and asks == [], "a connector"

    def test_no_route_off_it_leaves_the_kept_route(self, monkeypatch) -> None:
        got, kept, _off, asks = self.pick(monkeypatch, None)
        assert got is kept and len(asks) == 1

    def test_with_no_time_left_nothing_is_asked(self, monkeypatch) -> None:
        ctx = dataclasses.replace(context(), exposure=presets.EXPOSURE_OFF_SIDEWALKS)
        ctx.deadline = routing.Deadline(routing.clock() + routing.FIT_MIN_S - 1, 35)
        got, kept, _off, asks = self.pick(monkeypatch, analysis("r", "1" * 232), ctx)
        assert got is kept and asks == []
        # Nor where the time left is the answer's reserve (`refine.late_deadline`).
        ctx = dataclasses.replace(context(), exposure=presets.EXPOSURE_OFF_SIDEWALKS)
        left = routing.FIT_MIN_S + refine.REFINE_TRACE_RESERVE_S - 1
        ctx.deadline = routing.Deadline(routing.clock() + left, 35)
        got, kept, _off, asks = self.pick(monkeypatch, analysis("r", "1" * 232), ctx)
        assert got is kept and asks == []


def by_use_roads(own_km: float, direct_km: float, calm_upto: float = 0.1):
    """A router whose route is `own_km` at the calm end (`use_roads` up to `calm_upto`, 0.1)
    and shortens to `direct_km` at the direct end; every route rides the same roads."""

    def answer(payload: dict) -> dict:
        # A walk past a busy stretch (Novice) is asked on foot: the direct end's route.
        use_roads = (payload["costing_options"].get("bicycle") or {}).get("use_roads", 1.0)
        km = own_km if use_roads <= calm_upto else direct_km + (1.0 - use_roads)
        return route_answer([(VERTICES, round(km, 3), [10.0, 20.0, 15.0, 30.0])])

    return FakeRouter({"route": answer, "trace_attributes": trace_answer(VERTICES, STANDARD_EDGES)})


# Glenmont to Olney in small (`TestThePlan.test_novice_takes_the_long_calm_way_round_a_busy_road`):
# the busy route along VERTICES, 600 m of it on an LTS 3 road (way 901) between calm streets
# (way 903), and a calm way round to the north (way 902), 7.0 km.
NORTH = [
    VERTICES[0],
    (VERTICES[0][0], VERTICES[0][1] + 0.02),
    (VERTICES[-1][0], VERTICES[-1][1] + 0.02),
    VERTICES[-1],
]
GLENMONT_SEGMENTS = [
    (903, 0, 1, VERTICES[0:2]),
    (901, 0, 3, VERTICES[1:3]),
    (903, 1, 1, VERTICES[2:5]),
    (902, 0, 1, NORTH[0:2]),
    (902, 1, 1, NORTH[1:3]),
    (902, 2, 1, NORTH[2:4]),
]


def glenmont_router(north_km: float = 7.0) -> FakeRouter:
    """The calm way round at the calm end (`use_roads` up to 0.1), the busy road at every busier
    position and for a walk; each traced by its own shape."""

    def route(payload: dict) -> dict:
        use_roads = (payload["costing_options"].get("bicycle") or {}).get("use_roads", 1.0)
        if use_roads <= 0.1:
            return route_answer([(NORTH, north_km, [10.0, 20.0, 15.0])])
        return route_answer([(VERTICES, 3.0, [10.0, 20.0, 15.0, 30.0])])

    def trace(payload: dict) -> dict:
        shape = routing.decode_polyline6(payload["encoded_polyline"])
        if max(lat for _lon, lat in shape) > VERTICES[0][1] + 0.01:
            return trace_answer(NORTH, [(902, 0, 1, 2.2), (902, 1, 2, 2.6), (902, 2, 3, 2.2)])
        return trace_answer(VERTICES, [(903, 0, 1, 0.9), (901, 1, 2, 0.6), (903, 2, 4, 1.5)])

    return FakeRouter({"route": route, "trace_attributes": trace})


class TestTheNoviceMiddleRoute:
    """`routing._novice_middle_route` (round 9; the r8 panel of 2026-12-11, Novice 3): the calmest
    of the ride's routes at busier slider positions within a length, by the direct guard's
    ladder of positions, bounded in calls and in time."""

    @staticmethod
    def world(monkeypatch, fits_upto: int, tick: float = 0.0):
        """A router whose route is 4 km at positions up to `fits_upto` and 13 km above it;
        each call takes `tick` seconds of the plan's clock."""
        now = [100.0]
        asked: list[int] = []
        by_use_roads = {presets.use_roads_for(p): p for p in range(0, 101)}

        def call(variant, endpoint, payload, deadline):
            position = max(
                p
                for u, p in by_use_roads.items()
                if u == payload["costing_options"]["bicycle"]["use_roads"]
            )
            asked.append(position)
            now[0] += tick
            return {
                "trip": {
                    "legs": [{}],
                    "summary": {"length": 4.0 if position <= fits_upto else 13.0},
                }
            }

        monkeypatch.setattr(routing, "_call", call)
        monkeypatch.setattr(routing, "clock", lambda: now[0])
        # In turn here, so the order asked is the order written (the pool has its own test).
        monkeypatch.setattr(routing.parallel, "enabled", lambda: False)
        return asked, now

    @staticmethod
    def ask(late_at: float = 131.0, said: dict | None = None):
        request = {"locations": [{}, {}], "costing_options": {"bicycle": {}}, "alternates": 2}
        return routing._novice_middle_route(
            request, "standard", presets.NOVICE, (100, 0, False), (False, False), 4500.0,
            routing.Deadline(late_at, 30.0), said,
        )  # fmt: skip

    def test_the_calmest_position_that_fits_is_found_in_five_calls_at_most(
        self, monkeypatch
    ) -> None:
        asked, _now = self.world(monkeypatch, fits_upto=66)
        trip, at = self.ask()
        # Default's position is past the length, 40 fits, then three middles toward 70.
        assert asked == [70, 40, 55, 62, 66]
        assert at == 66 and trip["summary"]["length"] == 4.0
        # The direct route's own position is never asked again, and nothing fits: none.
        asked, _now = self.world(monkeypatch, fits_upto=0)
        assert self.ask() is None and asked == [70, 40]

    def test_the_ladder_says_what_it_asked_and_why_it_gave_no_route(self, monkeypatch) -> None:
        """Round 10: a reading that comes back with nothing says why on the answer."""
        self.world(monkeypatch, fits_upto=66)
        said: dict = {}
        assert self.ask(said=said) is not None
        assert said == {"asked": [70, 40, 55, 62, 66], "within_m": 4500, "why": None}
        self.world(monkeypatch, fits_upto=0)
        said = {}
        assert self.ask(said=said) is None
        assert said == {"asked": [70, 40], "within_m": 4500, "why": "none_fits"}
        said = {}
        assert self.ask(late_at=100.0, said=said) is None
        assert said == {"asked": [], "within_m": 4500, "why": "time"}
        monkeypatch.setattr(
            routing, "_call", lambda *a: (_ for _ in ()).throw(routing.RouterUnavailable("down"))
        )
        said = {}
        assert self.ask(said=said) is None and said["why"] == "no_answer"

    def test_the_ladders_rungs_are_asked_together(self, monkeypatch, settings) -> None:
        """Round 10 (the r9 panel, Novice 1: Bowie to Jug Bay 23.8 -> 27.6 s): the ladder's
        routes were all asked one after another. On the pool its rungs go together, and the
        same positions are asked and the same route found as one after another."""
        import threading
        import time

        settings.ROUTER_PARALLEL_CALLS = 3
        lock = threading.Lock()
        asked: list[int] = []
        running = [0, 0]
        by_use_roads = {presets.use_roads_for(p): p for p in range(0, 101)}

        def call(variant, endpoint, payload, deadline):
            position = max(
                p
                for u, p in by_use_roads.items()
                if u == payload["costing_options"]["bicycle"]["use_roads"]
            )
            with lock:
                asked.append(position)
                running[0] += 1
                running[1] = max(running[1], running[0])
            time.sleep(0.3)
            with lock:
                running[0] -= 1
            return {"trip": {"legs": [{}], "summary": {"length": 4.0 if position <= 66 else 13.0}}}

        monkeypatch.setattr(routing, "_call", call)
        request = {"locations": [{}, {}], "costing_options": {"bicycle": {}}, "alternates": 2}
        trip, at = routing._novice_middle_route(
            request, "standard", presets.NOVICE, (100, 0, False), (False, False), 4500.0,
            routing.Deadline(routing.clock() + 31.0, 30.0),
        )  # fmt: skip
        assert set(asked[:2]) == {40, 70} and asked[2:] == [55, 62, 66] and at == 66
        # The two rungs were in flight at once; the middles, each needing the one before, not.
        assert running[1] == 2

    def test_a_rung_past_the_one_that_fits_is_not_waited_for(self, monkeypatch, settings) -> None:
        """The first rung fits: the one asked ahead beside it is neither read nor waited for,
        and its failure does not count against the plan (`route_cache.keepable`)."""
        import threading

        from core import timing

        settings.ROUTER_PARALLEL_CALLS = 3
        release = threading.Event()
        by_use_roads = {presets.use_roads_for(p): p for p in range(0, 101)}

        def call(variant, endpoint, payload, deadline):
            position = max(
                p
                for u, p in by_use_roads.items()
                if u == payload["costing_options"]["bicycle"]["use_roads"]
            )
            if position == 40:
                release.wait(5.0)
                raise routing.RouterUnavailable("slow")
            return {"trip": {"legs": [{}], "summary": {"length": 4.0}}}

        monkeypatch.setattr(routing, "_call", call)
        request = {"locations": [{}, {}], "costing_options": {"bicycle": {}}, "alternates": 2}
        try:
            with timing.recording() as timings:
                trip, at = routing._novice_middle_route(
                    request, "standard", presets.NOVICE, (100, 0, False), (False, False),
                    4500.0, routing.Deadline(routing.clock() + 31.0, 30.0),
                )  # fmt: skip
            # 70 fits, then the middles toward 80 (all fit here); 40 never read.
            assert at == 78 and not release.is_set()
        finally:
            release.set()
        assert timings.failures == 0

    def test_no_position_is_asked_past_the_rounds_own_budget(self, monkeypatch) -> None:
        """A long trip: each route takes 2 s, so the ladder ends two calls in (3 s) with the
        calmest route found by then; cut short for time, the plan is not kept in the answer
        cache (`route_cache.keepable`), as a walk cut by the same budget is not."""
        from core import novice_walks, timing

        asked, _now = self.world(monkeypatch, fits_upto=66, tick=2.0)
        with timing.recording() as timings:
            trip, at = self.ask()
        assert asked == [70, 40] and at == 40
        assert len(asked) * 2.0 >= novice_walks.BUDGET_S
        assert timings.failures == 1
        # Cut before any route fits: none, and the plan's route stays.
        asked, _now = self.world(monkeypatch, fits_upto=66, tick=3.0)
        said: dict = {}
        with timing.recording() as timings:
            assert self.ask(said=said) is None and asked == [70]
        assert timings.failures == 1 and said["why"] == "time"

    def test_a_ride_at_or_below_the_busiest_rung_has_no_rung_to_ask(self, monkeypatch) -> None:
        asked, _now = self.world(monkeypatch, fits_upto=66)
        said: dict = {}
        request = {"locations": [{}, {}], "costing_options": {"bicycle": {}}}
        found = routing._novice_middle_route(
            request, "standard", presets.NOVICE, (40, 0, False), (False, False), 4500.0,
            routing.Deadline(131.0, 30.0), said,
        )  # fmt: skip
        assert found is None and asked == [] and said["why"] == "no_rung"

    def test_nothing_is_asked_with_too_little_left_before_the_late_deadline(
        self, monkeypatch
    ) -> None:
        from core import timing

        asked, _now = self.world(monkeypatch, fits_upto=66)
        with timing.recording() as timings:
            assert self.ask(late_at=100.0 + routing.DETOUR_PROBE_MIN_S - 0.1) is None
        assert asked == []
        # Left out for time: not kept in the answer cache, as any such check.
        assert timings.failures == 1


@db
@pytest.mark.usefixtures("weekday_clock")
class TestThePlan:
    def test_default_keeps_no_long_first_route_that_is_no_calmer(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        router(by_use_roads(9.0, 3.0))
        body = post(client, good_body()).json()
        search = body["calm_search"]
        assert search["fitted_at"] is not None and search["fitted_at"] < presets.DEFAULT_STRESS
        assert body["distance_m"] <= presets.direct_ceiling_m(3000.0)
        # What the guard weighed is on the answer (the r7 panel: testers could not see why).
        guard = search["direct_guard"]
        assert guard["kept_at"] == search["fitted_at"] and guard["ratio"] == 1.0
        assert [r["verdict"] for r in guard["routes"]][0] == "shortest"
        own = guard["routes"][-1]
        assert own["at"] is None and own["verdict"] in ("not_calmer", "not_worth")
        assert guard["busy_run_m"] is not None and guard["lts4_run_m"] is not None
        # And why no route between was weighed (round 10): a shorter route was kept.
        assert (guard["middle"], guard["middle_why"]) == ("none", "rung_kept")

    @pytest.mark.parametrize("name", ["default", presets.MOUNTAIN_BIKE, "road-bike", "group-ride"])
    def test_the_same_route_answers_with_the_pool_on_and_no_trace_is_asked_twice(
        self,
        name,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        settings,
    ) -> None:
        """Round 4 (speed): the ladder's lookahead and the traces started beside it change
        when the router is asked, never what is read. Every call the plan makes in turn it
        makes on the pool; the only calls more are /route at ladder positions not read.
        A ride that ranks the router's alternatives asks for the kept route's once either
        way: with the pool on, beside the readings that decide which route is kept."""
        own_use_roads = presets.use_roads_for(presets.stress_start(name))
        fake = router(by_use_roads(9.0, 3.0, max(0.1, own_use_roads)))

        def asked() -> Counter:
            said = Counter(
                (url.rsplit("/", 1)[1], str(sorted(payload.items()))) for url, payload in fake.calls
            )
            fake.calls.clear()
            return said

        in_turn = post(client, good_body(name)).json()
        serial = asked()
        settings.ROUTER_PARALLEL_CALLS = 3
        beside = post(client, good_body(name)).json()
        pooled = asked()
        assert in_turn["calm_search"]["fitted_at"] is not None
        assert beside == in_turn
        assert not serial - pooled
        more = pooled - serial
        assert {endpoint for endpoint, _payload in more} <= {"route"}
        assert sum(more.values()) <= sum(n for (e, _p), n in serial.items() if e == "route")
        assert not any("'alternates'" in payload for _endpoint, payload in more)
        if name in ("road-bike", "group-ride"):
            refits = [
                payload
                for (_endpoint, payload), n in pooled.items()
                for _ in range(n)
                if "'alternates'" in payload
                and f"'use_roads': {presets.use_roads_for(in_turn['calm_search']['fitted_at'])}"
                in payload
            ]
            assert len(refits) == 1, "the kept route's alternatives, asked once"

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_the_first_routes_trace_starts_beside_the_guards_ask_for_the_direct_route(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        settings,
        monkeypatch,
    ) -> None:
        """The router's own route is read whatever the guard finds, so its trace does not
        wait for the direct route to answer."""
        fake = by_use_roads(9.0, 3.0)
        spans: list[tuple[str, float, float, float]] = []

        def slow(url: str, payload: dict, timeout: float) -> dict:
            began = time.monotonic()
            time.sleep(0.05)
            answer = fake(url, payload, timeout)
            use_roads = (payload.get("costing_options") or {}).get("bicycle", {}).get("use_roads")
            spans.append((url.rsplit("/", 1)[1], use_roads, began, time.monotonic()))
            return answer

        router(fake)
        monkeypatch.setattr(routing, "_transport", slow)
        settings.ROUTER_PARALLEL_CALLS = 3
        body = post(client, good_body()).json()
        assert body["calm_search"]["fitted_at"] is not None
        own = presets.use_roads_for(presets.DEFAULT_STRESS)
        (direct,) = [s for s in spans if s[0] == "route" and s[1] == 1.0][:1]
        (trace,) = [s for s in spans if s[0] == "trace_attributes" and s[1] == own][:1]
        assert trace[2] < direct[3], "the trace began before the direct route answered"
        assert len([s for s in spans if s[0] == "trace_attributes" and s[1] == own]) == 1

    def test_where_another_route_is_kept_the_ask_made_ahead_is_never_read(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        settings,
        monkeypatch,
    ) -> None:
        """The alternatives of the route that fits are asked for beside the readings that
        decide which first route is kept. Where that is the router's own after all, the plan
        answers as it does in turn: with its own alternatives, the ask ahead let go."""
        monkeypatch.setattr(routing, "_worth_first", lambda own, *_args: own)
        name = "group-ride"
        fake = router(by_use_roads(9.0, 3.0, presets.use_roads_for(presets.stress_start(name))))
        in_turn = post(client, good_body(name)).json()
        serial = [p for _url, p in fake.calls if "alternates" in p]
        fake.calls.clear()
        settings.ROUTER_PARALLEL_CALLS = 3
        beside = post(client, good_body(name)).json()
        pooled = [p for _url, p in fake.calls if "alternates" in p]
        assert in_turn["calm_search"].get("fitted_at") is None
        assert beside == in_turn
        # At most the one ask ahead more, where it had started before it was let go.
        assert len(serial) <= len(pooled) <= len(serial) + 1

    def test_a_first_route_within_the_direct_ceiling_is_left(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        fake = router(by_use_roads(4.4, 3.0))
        body = post(client, good_body()).json()
        assert body["distance_m"] == pytest.approx(4400.0)
        assert body["calm_search"].get("fitted_at") is None
        asked = [
            p["costing_options"]["bicycle"]["use_roads"] for u, p in fake.calls if "route" in u
        ]
        assert presets.use_roads_for(40) not in asked, "no ladder"

    def test_below_the_top_a_first_route_under_the_direct_ceiling_is_weighed(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        """The r5 panel, E-bike 1: a first route just under 1.5 times the direct one kept
        whatever it cost. 7.4 km against a 5.0 km direct route, every route on the same roads:
        the long one is no calmer, so a busier position's shorter route is kept."""
        router(by_use_roads(7.4, 5.0))
        body = post(client, good_body()).json()
        assert body["calm_search"]["fitted_at"] is not None
        assert body["distance_m"] <= 5000.0 + MILE

    def test_novice_takes_the_long_calm_way_round_a_busy_road(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        """Stephen 2026-12-11, of Novice and Nervous: "No cap. Unlike Trailmaxxing, this is
        intended for people who can't accept busier stretches. If there's no other way, it
        should be clearly flagged." Glenmont to Olney in small: the direct route, 3.0 km, rides
        600 m of LTS 3 (Georgia Ave); the calm way round is 7.0 km, 2.3 times it. Capped at
        1.5 times the direct route, and weighed there as Default weighs (600 m of LTS 3 not
        worth 4 km), Novice rode the busy road; with no cap it rides the calm way, and the long
        way round is offered transit instead of a busy stretch flagged."""
        with connection.cursor() as cursor:
            for way, ordinal, tier, line in GLENMONT_SEGMENTS:
                wkt = "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in line) + ")"
                cursor.execute(
                    f"INSERT INTO {segments}.segment (osm_way_id, ordinal, geometry,"
                    " stress_tier, stress_rule) VALUES (%s, %s, ST_GeomFromText(%s, 4326), %s,"
                    " 'test')",
                    [way, ordinal, wkt, tier],
                )
        router(glenmont_router())
        body = post(client, good_body(presets.NOVICE)).json()
        assert body["distance_m"] == pytest.approx(7000.0)
        assert body["calm_search"].get("fitted_at") is None
        assert body["calm_search"].get("ceiling_m") is None
        novice = body["novice"]
        assert novice["busy_m"] <= routing.NOVICE_BUSY_SLACK_M
        assert novice["over_ceiling"] is False
        assert novice["transit"] is True and body["detour"]["level"] == "strong"
        # The direct route was read too (the r7 panel, Novice 2.3) and lost by the search's
        # own rule: its 600 m of LTS 3, read a level up, is worth the 4 km at the top's 5 to 1.
        direct = body["novice_round"]["direct"]
        assert direct["taken"] is False and direct["refused"] == "worth"
        assert direct["direct"]["length_m"] == 3000.0 and direct["direct"]["lts3_m"] == 600.0
        assert direct["saved_m"] >= direct["charge_m"] > 0

    def test_novice_is_not_sent_miles_round_what_does_not_pay_for_them(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        """The r7 panel of 2026-12-11, Novice 2.3 (Sarasota Bayfront to Siesta Key, 2.17 times
        the direct route to save about 220 m of LTS 3). The same streets with the calm way
        round 13 km against 3.0 km: 600 m of LTS 3 does not pay for 10 km, the direct route
        has no LTS 4 to ride, so it is answered, with its busy stretch flagged. No cap: at
        7 km the calm way stays (the test above)."""
        with connection.cursor() as cursor:
            for way, ordinal, tier, line in GLENMONT_SEGMENTS:
                wkt = "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in line) + ")"
                cursor.execute(
                    f"INSERT INTO {segments}.segment (osm_way_id, ordinal, geometry,"
                    " stress_tier, stress_rule) VALUES (%s, %s, ST_GeomFromText(%s, 4326), %s,"
                    " 'test')",
                    [way, ordinal, wkt, tier],
                )
        router(glenmont_router(north_km=13.0))
        body = post(client, good_body(presets.NOVICE)).json()
        assert body["distance_m"] == pytest.approx(3000.0)
        direct = body["novice_round"]["direct"]
        assert direct["taken"] is True and direct["refused"] is None
        assert direct["route"]["length_m"] == 13000.0
        assert direct["saved_m"] < direct["charge_m"]
        assert body["novice"]["busy_m"] == pytest.approx(600.0)
        assert body["detour"] is None

    def test_novice_reads_a_middle_route_where_the_direct_one_cannot_be_walked(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        """The r8 panel of 2026-12-11, Novice 3 (Sarasota Bayfront to Siesta Key, still 2.17
        times the direct route). The calm way round is 13 km; the direct route, 3.0 km, rides
        600 m of LTS 4 with no sidewalk (refused, rightly); the ride's own route at busier
        slider positions is a 4.0 km route to the south with 600 m of LTS 3 and no LTS 4. Only
        the direct route was read, so the 13 km stayed: now the route between the two is read
        by the same tests and answered, the 600 m of LTS 3 the long way saves not worth 9 km."""
        south = [
            VERTICES[0],
            (VERTICES[0][0], VERTICES[0][1] - 0.02),
            (VERTICES[-1][0], VERTICES[-1][1] - 0.02),
            VERTICES[-1],
        ]
        rows = [
            (way, ordinal, 4 if way == 901 else tier, line)
            for way, ordinal, tier, line in GLENMONT_SEGMENTS
        ]
        rows += [(904, 0, 1, south[0:2]), (904, 1, 3, south[1:3]), (904, 2, 1, south[2:4])]
        with connection.cursor() as cursor:
            for way, ordinal, tier, line in rows:
                wkt = "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in line) + ")"
                cursor.execute(
                    f"INSERT INTO {segments}.segment (osm_way_id, ordinal, geometry,"
                    " stress_tier, stress_rule) VALUES (%s, %s, ST_GeomFromText(%s, 4326), %s,"
                    " 'test')",
                    [way, ordinal, wkt, tier],
                )
        own = presets.use_roads_for(presets.stress_start(presets.NOVICE))

        def route(payload: dict) -> dict:
            # A walk is asked on foot: the direct end's route, far longer than the stretch.
            use_roads = (payload["costing_options"].get("bicycle") or {}).get("use_roads", 1.0)
            if use_roads <= own:
                return route_answer([(NORTH, 13.0, [10.0, 20.0, 15.0])])
            if use_roads < presets.use_roads_for(0):
                return route_answer([(south, 4.0, [10.0, 20.0, 15.0])])
            return route_answer([(VERTICES, 3.0, [10.0, 20.0, 15.0, 30.0])])

        def trace(payload: dict) -> dict:
            lats = [lat for _lon, lat in routing.decode_polyline6(payload["encoded_polyline"])]
            if max(lats) > VERTICES[0][1] + 0.01:
                return trace_answer(NORTH, [(902, 0, 1, 2.2), (902, 1, 2, 8.6), (902, 2, 3, 2.2)])
            if min(lats) < VERTICES[0][1] - 0.01:
                return trace_answer(south, [(904, 0, 1, 1.7), (904, 1, 2, 0.6), (904, 2, 3, 1.7)])
            return trace_answer(VERTICES, [(903, 0, 1, 0.9), (901, 1, 2, 0.6), (903, 2, 4, 1.5)])

        fake = router(FakeRouter({"route": route, "trace_attributes": trace}))
        body = post(client, good_body(presets.NOVICE)).json()
        assert body["distance_m"] == pytest.approx(4000.0)
        direct = body["novice_round"]["direct"]
        assert direct["refused"] == "unwalked" and direct["direct"]["unwalked_m"] == 600.0
        assert direct["taken"] is True and direct["taken_route"] == "middle"
        middle = direct["middle"]
        assert middle["refused"] is None and middle["length_m"] == 4000.0
        assert middle["unwalked_m"] == 0 and middle["lts3_m"] == 600.0
        assert middle["saved_m"] < middle["charge_m"]
        # Found by the direct guard's ladder, at a position busier than the ride's own.
        assert presets.STRESS_DEFAULT_AT <= middle["at"] < presets.stress_start(presets.NOVICE)
        # Bounded: the ladder's three positions and its three middles at most, and one more
        # asked ahead for each (`_fit_target`'s lookahead; none with the pool off).
        ladder = {
            p["costing_options"]["bicycle"]["use_roads"]
            for u, p in fake.calls
            if u.endswith("/route")
            and own
            < (p["costing_options"].get("bicycle") or {}).get("use_roads", 0.0)
            < presets.use_roads_for(0)
        }
        assert 1 <= len(ladder) <= len(routing.FIT_STRESS_LADDER) + routing.FIT_BISECT_STEPS

    def test_the_search_is_held_to_the_guard_too(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        monkeypatch,
    ) -> None:
        """The residual review, R3 and R5: a first route within the cap, and a search that
        then added miles past it. Never at the top: Trailmaxxing (163, 164), Novice ("No cap")."""
        seen = []
        search = refine.refine

        def spy(found, ctx):
            seen.append(ctx.over_direct)
            return search(found, ctx)

        monkeypatch.setattr(refine, "refine", spy)
        router(by_use_roads(4.4, 3.0))
        cap = presets.direct_ceiling_m(3000.0)
        for name in ("default", presets.MOUNTAIN_BIKE):
            post(client, good_body(name))
            over = seen.pop()
            assert over(cap + 1.0) and not over(cap - 1.0), name
            # Past the distance a route is read, then weighed, up to the ride type's ceiling.
            assert not over.past_ceiling(cap + 1.0), name
            assert over.past_ceiling(presets.default_ceiling_m(cap, name) + 1.0), name
        # Nor on Novice and Nervous, at the top with no cap (Stephen 2026-12-11).
        for name in ("trailmaxxing", presets.NOVICE):
            post(client, good_body(name))
            assert seen.pop() is None, name

    def test_mountain_bike_with_no_dirt_keeps_no_long_first_route(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        """The all-types review, C3: exempt outright, it rode 2.15 times the direct route with
        no metre of trail. The fixture's roads are paved."""
        router(by_use_roads(9.0, 3.0))
        body = post(client, good_body(presets.MOUNTAIN_BIKE)).json()
        assert body["calm_search"]["fitted_at"] is not None
        assert body["distance_m"] <= presets.direct_ceiling_m(3000.0)

    def test_every_plan_for_ice_but_mountain_bikes_holds_very_steep_descent(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        monkeypatch,
    ) -> None:
        """One rule (`refine.ice_steeper`) on every ride type, the hills slider anywhere; not
        on Mountain Bike (fat bikes), nor on a dry plan. A price since round 8, not a veto."""
        seen = []
        made = routing.HillPrice

        def price(**given):
            seen.append(given.get("ice_hold_steep"))
            return made(**given)

        monkeypatch.setattr(routing, "HillPrice", price)
        plans = (
            ({**good_body(), "ice": "likely"}, True),
            ({**good_body("fast"), "ice": "likely"}, True),
            ({**good_body(presets.NOVICE), "ice": "likely"}, True),
            ({**good_body(presets.MOUNTAIN_BIKE), "ice": "likely"}, False),
            (good_body(), False),
        )
        for body, held in plans:
            seen.clear()
            router(by_use_roads(3.2, 3.0))
            assert post(client, body).status_code == 200
            assert seen and all(got is held for got in seen), body

    def test_the_ride_types_warned_of_descents_hold_them_on_a_dry_plan(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        monkeypatch,
    ) -> None:
        """`refine.Context.descent_hold` on the ride types warned of steep descents
        (`steep_grades.warned_directions`: E-bike, Cargo, Tandem, Novice), not on Default or
        Mountain Bike (the r5 panel, E-bike 2)."""
        seen = []
        made = refine.Context

        def context_of(*args, **given):
            seen.append(given.get("descent_hold"))
            return made(*args, **given)

        monkeypatch.setattr(refine, "Context", context_of)
        for name, held in (
            ("ebike", True),
            ("cargo", True),
            (presets.NOVICE, True),
            ("default", False),
            (presets.MOUNTAIN_BIKE, False),
        ):
            seen.clear()
            router(by_use_roads(3.2, 3.0))
            assert post(client, good_body(name)).status_code == 200
            assert seen and all(got is held for got in seen), name

    def test_trailmaxxing_keeps_its_long_way(self, client, segments, router) -> None:  # noqa: F811
        """OWNER-DECISIONS 163 and 164: "just warn people"."""
        router(by_use_roads(9.0, 3.0))
        body = post(client, good_body("trailmaxxing")).json()
        assert body["distance_m"] == pytest.approx(9000.0)
        assert body["calm_search"].get("fitted_at") is None
        assert body["detour"]["level"] == "strong"


class TestNoviceTransitOffer:
    def test_a_long_way_round_offers_transit_though_little_of_it_is_busy(self) -> None:
        """Glenmont to Olney on Novice: 1.84 times the direct route, 88 minutes, no offer."""
        quiet = {"1": 23_000.0, "3": 60.0}
        assert routing.novice_note(quiet, {}, None)["transit"] is False
        for level, offered in (("warning", True), ("strong", True), ("note", False), (None, False)):
            note = routing.novice_note(quiet, {}, None, detour={"level": level})
            assert note["transit"] is offered, level


class TestTheMiddleRoute:
    """Round 9 (the r8 panel of 2026-12-11, E-bike 1 and 3): Tenleytown to Georgetown downhill
    on an E-bike. The ladder had the position-10 route (4.41 mi, 518 m of LTS 4) and the
    router's own (5.46 mi); every position between returned the own route, so the 4.52 mi
    street route the same plan rides uphill was never weighed (`routing._middle_route`)."""

    def routes(self):
        # The arterial; the own route, out to a trail and back; the street route between.
        short = (trip("short", 7.1), analysis("a", "1" * 30 + "4" * 10 + "1" * 31))
        own = (trip("own", 8.8), analysis("o", "1" * 88, shift=200))
        middle = (trip("middle", 7.3), analysis("m", "1" * 60 + "3" * 13, shift=400))
        return short, own, middle

    def weigh(self, monkeypatch, answer, ctx=None):
        short, own, middle = self.routes()
        reads = {id(t): read for t, read in (short, own, middle)}
        monkeypatch.setattr(refine, "analyse", lambda t, _ctx, _deadline: reads[id(t)])
        asked: list[dict] = []

        def call(variant, endpoint, payload, deadline):
            asked.append(payload)
            if isinstance(answer, Exception):
                raise answer
            return {"trip": {"middle": middle[0], "own": own[0], None: {}}[answer]}

        monkeypatch.setattr(routing, "_call", call)
        ctx = ctx or context()
        ctx.points = [[0.0, 0.0], [1.0, 1.0]]
        own_option = (own[0], {"locations": [], "alternates": 2}, {}, {}, None)
        short_option = (short[0], {}, {}, {}, 10)
        said: dict = {}
        kept = routing._worth_first(own_option, short_option, [own_option], ctx, said=said)
        return kept, own_option, short_option, asked, said, middle[0]

    def test_the_gap_is_asked_once_and_the_route_between_is_kept(self, monkeypatch) -> None:
        kept, own, _short, asked, said, middle = self.weigh(monkeypatch, "middle")
        assert kept[0] is middle and kept is not own
        (payload,) = asked
        # The plan's own request, with points along the own route's detour left out.
        assert "alternates" not in payload and payload["exclude_locations"]
        own_lons = [p.lon for p in self.routes()[1][1].pieces]
        assert all(min(own_lons) <= e["lon"] <= max(own_lons) for e in payload["exclude_locations"])
        assert said["middle"] == "kept" and said["kept_at"] is None
        verdicts = [(r["length_m"], r["verdict"], r.get("middle", False)) for r in said["routes"]]
        assert verdicts == [
            (7100.0, "shortest", False),
            (7300.0, "kept", True),
            (8800.0, "not_worth", False),
        ]

    def test_the_own_route_stays_where_the_router_has_no_other(self, monkeypatch) -> None:
        # And the answer says why no route between was weighed (round 10).
        for answer, why in (
            ("own", "not_shorter"),
            (None, "refused"),
            (routing.RouterRefused(400, 442, "no path"), "refused"),
            (routing.RouterUnavailable("down"), "router"),
        ):
            kept, own, _short, asked, said, _middle = self.weigh(monkeypatch, answer)
            assert kept is own and len(asked) == 1
            assert (said["middle"], said["middle_why"]) == ("none", why)
            assert said["middle_gap_m"] == 1700.0

    def test_a_rung_that_answers_the_own_route_again_does_not_stop_the_ask(
        self, monkeypatch
    ) -> None:
        """Round 10 (the r9 panel, E-bike 1): on all eight plans that qualified, a busier
        position had answered the own route again. Of two options with one route the first
        listed is kept, and the own is listed last, so the option kept was never "the own"
        and the route between was asked on none of 208 plans."""
        short, own, middle = self.routes()
        # The same route, answered again at positions 40 and 15: other trips, the same shape.
        twins = [trip("own", 8.8), trip("own", 8.8)]
        reads = {id(t): read for t, read in (short, own, middle)}
        reads.update({id(twin): own[1] for twin in twins})
        monkeypatch.setattr(refine, "analyse", lambda t, _ctx, _deadline: reads[id(t)])
        asked: list[dict] = []

        def call(variant, endpoint, payload, deadline):
            asked.append(payload)
            return {"trip": middle[0]}

        monkeypatch.setattr(routing, "_call", call)
        ctx = context()
        ctx.points = [[0.0, 0.0], [1.0, 1.0]]
        own_option = (own[0], {"locations": []}, {}, {}, None)
        past = [(twins[0], {}, {}, {}, 40), (twins[1], {}, {}, {}, 15), own_option]
        said: dict = {}
        kept = routing._worth_first(own_option, (short[0], {}, {}, {}, 10), past, ctx, said=said)
        assert len(asked) == 1, "the route between is asked for"
        assert kept[0] is middle[0] and said["middle"] == "kept" and "middle_why" not in said
        assert [r["verdict"] for r in said["routes"] if r.get("middle")] == ["kept"]

    def test_a_route_is_the_same_by_its_drawn_legs_only(self) -> None:
        assert routing._same_route(trip("own", 8.8), trip("own", 8.8))
        assert not routing._same_route(trip("own", 8.8), trip("other", 8.8))
        # Legs the router did not draw say nothing of which route they are.
        undrawn = {"legs": [{"summary": {"length": 8.8}}], "summary": {"length": 8.8}}
        assert not routing._same_route(undrawn, dict(undrawn))
        assert not routing._same_route({"legs": []}, {"legs": []})

    def test_the_answer_says_why_nothing_was_asked(self, monkeypatch) -> None:
        monkeypatch.setattr(routing, "_call", lambda *a: pytest.fail("not asked"))
        # A shorter route kept.
        own = (trip("own", 13.7), analysis("l", ("3" * 14 + "1" * 20) * 3 + "1" * 35))
        fit = (trip("f", 8.4), analysis("p", ("3" * 10 + "1") * 6 + "3" * 7 + "1" * 11))
        reads = {id(own[0]): own[1], id(fit[0]): fit[1]}
        monkeypatch.setattr(refine, "analyse", lambda t, _ctx, _deadline: reads[id(t)])
        ctx = context()
        ctx.stress = 80
        said: dict = {}
        own_option = (own[0], {}, {}, {}, None)
        routing._worth_first(own_option, (fit[0], {}, {}, {}, 20), [own_option], ctx, said=said)
        assert (said["middle"], said["middle_why"]) == ("none", "rung_kept")
        # The own route kept, 700 m past the nearest rung: the gap is said.
        short = (trip("short", 7.1), analysis("a", "1" * 30 + "4" * 10 + "1" * 31))
        near = (trip("own", 7.8), analysis("o", "1" * 78, shift=200))
        reads.update({id(short[0]): short[1], id(near[0]): near[1]})
        said = {}
        own_option = (near[0], {}, {}, {}, None)
        routing._worth_first(
            own_option, (short[0], {}, {}, {}, 10), [own_option], context(), said=said
        )
        assert (said["middle"], said["middle_why"], said["middle_gap_m"]) == (
            "none", "no_gap", 700.0,
        )  # fmt: skip
        # An off-road ride's own route is longer for its dirt: not asked, and said.
        said = {}
        routing._worth_first(
            own_option, (short[0], {}, {}, {}, 10), [own_option], context(), True, said
        )
        assert (said["middle"], said["middle_why"]) == ("none", "offroad")

    def test_nothing_is_asked_where_a_rung_is_kept_or_the_gap_is_short(self, monkeypatch) -> None:
        # A rung kept: the plan is already off its long route.
        own = (trip("own", 13.7), analysis("l", ("3" * 14 + "1" * 20) * 3 + "1" * 35))
        fit = (trip("f", 8.4), analysis("p", ("3" * 10 + "1") * 6 + "3" * 7 + "1" * 11))
        reads = {id(own[0]): own[1], id(fit[0]): fit[1]}
        monkeypatch.setattr(refine, "analyse", lambda t, _ctx, _deadline: reads[id(t)])
        monkeypatch.setattr(routing, "_call", lambda *a: pytest.fail("not asked"))
        own_option, fit_option = (own[0], {}, {}, {}, None), (fit[0], {}, {}, {}, 20)
        ctx = context()
        ctx.stress = 80
        assert routing._worth_first(own_option, fit_option, [own_option], ctx) is fit_option
        # The own route kept, less than half a mile past the nearest rung.
        short = (trip("short", 7.1), analysis("a", "1" * 30 + "4" * 10 + "1" * 31))
        near = (trip("own", 7.8), analysis("o", "1" * 78, shift=200))
        reads = {id(short[0]): short[1], id(near[0]): near[1]}
        own_option, short_option = (near[0], {}, {}, {}, None), (short[0], {}, {}, {}, 10)
        assert routing._worth_first(own_option, short_option, [own_option], context()) is own_option

    def test_no_time_left_asks_nothing(self, monkeypatch) -> None:
        ctx = context()
        ctx.deadline = routing.Deadline(routing.clock() + 1.0, 35)
        kept, own, _short, asked, said, _middle = self.weigh(monkeypatch, "middle", ctx)
        assert kept is own and asked == []
        assert (said["middle"], said["middle_why"]) == ("none", "time")


# Round 11 (the held-out fresh trips of 2026-12-11, off-road 2 and calm 1): the guard read a
# paved trail as any LTS 1-2 street, so between a trail route and a shorter street route the
# shorter won. Each ride's own costing already prices the trail below a street; the guard now
# credits it that (`routing._trail_credit_m`).
CYCLEWAY = calm.Road(use="cycleway", road_class="service_other")
QUIET_STREET = calm.Road(road_class="residential")


def on_trail(read: refine.Analysis, first: int, count: int, **cls) -> refine.Analysis:
    """The reading with `count` of its 100 m pieces from `first` on a paved off-road trail: a
    cycleway the segment table calls a path, its edge as the trace gives it; the rest quiet
    streets. `cls` overrides the trail pieces' class (`routing.PieceClass`)."""
    pieces, classes = list(read.pieces), list(read.classes)
    for i in range(len(pieces)):
        on = first <= i < first + count
        pieces[i] = dataclasses.replace(
            pieces[i], use="cycleway" if on else "road", road=CYCLEWAY if on else QUIET_STREET
        )
        if on:
            kind = {"unpaved": False, **cls}
            facility = kind.pop("facility", "path")
            classes[i] = routing.PieceClass(classes[i][0], facility, **kind)
    return dataclasses.replace(read, pieces=pieces, classes=classes)


def at_position(stress: int, variant: str = "standard") -> refine.Context:
    ctx = context()
    ctx.stress = stress
    ctx.variant = variant
    ctx.costing = {"bicycle": {"use_roads": presets.use_roads_for(stress)}}
    return ctx


def per_trail_metre(stress: int) -> float:
    """What a metre of cycleway saves over a quiet street in the router's own cost at this
    slider position: Valhalla's bicycle edge cost, as `calm` restates it."""
    u = presets.use_roads_for(stress)
    return max(0.0, 1.0 - calm.edge_factor(CYCLEWAY, 1, u) / calm.edge_factor(QUIET_STREET, 1, u))


class TestPavedTrailIsCreditedAtItsOwnCostingsPrice:
    def pick(self, monkeypatch, own, fit, ctx):
        reads = {id(own[0]): own[1], id(fit[0]): fit[1]}
        monkeypatch.setattr(refine, "analyse", lambda t, _ctx, _deadline: reads[id(t)])
        monkeypatch.setattr(routing, "_call", lambda *a: pytest.fail("no router call"))
        monkeypatch.setattr(routing, "_middle_route", lambda *a: None)
        own_option, fit_option = (own[0], {}, {}, {}, None), (fit[0], {}, {}, {}, 20)
        said: dict = {}
        kept = routing._worth_first(own_option, fit_option, [own_option], ctx, said=said)
        return kept is own_option, said

    def test_the_credit_is_the_rides_own_costing(self) -> None:
        """No new weight: a trail metre is credited what the router's own cost saves on it
        over a quiet street at the ride's `use_roads`. From the restated costing: 0.31 a
        metre at Default (70), 0.36 at 80, 0.12 at 40, and nothing at 0, where the router
        prices a path above a quiet street (`use_roads` 1)."""
        read = on_trail(analysis("t", "1" * 100), 0, 60)
        got = {s: routing._trail_credit_m(read, at_position(s)) for s in (0, 40, 70, 80)}
        for stress, credit_m in got.items():
            assert credit_m == pytest.approx(6000.0 * per_trail_metre(stress)), stress
        assert got[70] == pytest.approx(1861.0, abs=1.0)
        assert got[80] == pytest.approx(2160.0, abs=10.0)
        assert got[40] == pytest.approx(733.0, abs=1.0)
        assert got[0] == 0.0
        # A trace with no edge attributes: the costing's own path figure stands in.
        bare = dataclasses.replace(
            read, pieces=[dataclasses.replace(p, road=None) for p in read.pieces]
        )
        assert routing._trail_credit_m(bare, at_position(70)) == pytest.approx(
            6000.0 * (1.0 - calm.facility_factor("path", presets.use_roads_for(70)))
        )

    def test_only_a_paved_off_road_trail_is_credited(self) -> None:
        ctx = at_position(70)
        base = analysis("t", "1" * 20)
        assert routing._trail_credit_m(on_trail(base, 0, 10), ctx) > 0.0
        # Not a side path beside a road (the "protected" facility), nor an unpaved trail (an
        # off-road ride's dirt, credited on its own), nor a sidewalk, nor a path rated LTS 3.
        assert routing._trail_credit_m(on_trail(base, 0, 10, facility="protected"), ctx) == 0.0
        assert routing._trail_credit_m(on_trail(base, 0, 10, unpaved=True), ctx) == 0.0
        assert routing._trail_credit_m(on_sidewalk(on_trail(base, 0, 10), 0, 10), ctx) == 0.0
        busy = on_trail(analysis("b", "3" * 10 + "1" * 10), 0, 10)
        assert routing._trail_credit_m(busy, ctx) == 0.0
        # On the no-trail graph there is no trail to credit.
        assert routing._trail_credit_m(on_trail(base, 0, 10), at_position(70, "no-trail")) == 0.0

    def test_a_trail_route_as_calm_as_the_street_route_is_kept_for_its_trail(
        self, monkeypatch
    ) -> None:
        """The tie the fresh judges read in Gravel, Oscar Scherer to Nokomis Beach (pattern 1;
        the guard's own figures there were no tie, so that trip stays). Here 11 km with
        6 km of trail against 10 km of streets, all LTS 1-2: the two stress figures tie, so
        the distance decided and the street route won. Credited at Default's 0.31 a metre,
        the trail route is 1,861 m shorter as its own costing reads it, so 861 m shorter."""
        ctx = at_position(70)
        own = (trip("own", 11.0), on_trail(analysis("o", "1" * 110), 20, 60))
        fit = (trip("fit", 10.0), on_trail(analysis("f", "2" * 100), 0, 0))
        kept_own, said = self.pick(monkeypatch, own, fit, ctx)
        assert kept_own and said["kept_at"] is None
        street, trail = said["routes"]
        assert street["trail_credit_m"] == 0.0
        assert trail["trail_credit_m"] == pytest.approx(1861.0, abs=1.0)
        assert trail["verdict"] == "kept"

    def test_a_calmer_trail_route_buys_its_miles_with_its_trail_too(self, monkeypatch) -> None:
        """Tandem, Sandy Point to City Dock at 80 (calm pattern 1): the old 21.2 km route with
        9.2 km of the Broadneck and Bay Dale paths lost to a 15.5 km route at 58 with 4.4 km.
        Here 18 km with 6 km of trail against 15 km with 1 km of LTS 3 and none: at 80 the
        guard lets 2 m be added for each metre of LTS 3 saved, so 2 km for that 1 km, short of
        the 3 km added; the trail's 2,160 m (0.36 a metre at 80) pays for the rest."""
        ctx = at_position(80)
        own = (trip("own", 18.0), on_trail(analysis("o", "1" * 180), 60, 60))
        fit = (
            trip("fit", 15.0),
            on_trail(analysis("f", ("3" * 2 + "1" * 8) * 5 + "1" * 100), 0, 0),
        )
        kept_own, said = self.pick(monkeypatch, own, fit, ctx)
        assert kept_own, said["routes"]
        assert said["routes"][1]["trail_credit_m"] == pytest.approx(2160.0, abs=1.0)
        # The same miles on quiet streets are not worth them.
        streets = (trip("own", 18.0), on_trail(analysis("o", "1" * 180), 0, 0))
        kept_own, said = self.pick(monkeypatch, streets, fit, ctx)
        assert not kept_own and said["routes"][1]["verdict"] == "not_worth"

    def test_a_long_way_round_on_trail_is_still_held(self, monkeypatch) -> None:
        """The guard's purpose stands (Sarasota Bayfront to Siesta Key at Default: 14.5 mi
        against 6.9 mi): the credit is a part of a trail metre, never the metre, so 12 km more
        all on trail earns 7.1 km of it and the street route is kept."""
        ctx = at_position(70)
        own = (trip("own", 23.0), on_trail(analysis("o", "1" * 230), 0, 230))
        fit = (trip("fit", 11.0), on_trail(analysis("f", "2" * 110), 0, 0))
        kept_own, said = self.pick(monkeypatch, own, fit, ctx)
        assert not kept_own and said["routes"][1]["verdict"] == "not_calmer"
        assert said["routes"][1]["trail_credit_m"] == pytest.approx(
            23000.0 * per_trail_metre(70), abs=1.0
        )

    def test_road_bike_is_credited_no_trail(self, monkeypatch) -> None:
        """Road Bike's own trail price is not the hybrid's (winding trails at LTS 3 on its
        graphs, its turn price; review of #1677): on its graphs, weekday and weekend, the
        guard credits no trail, so the as-calm street route is kept as before round 11
        (Leesburg to Manassas at 70 stays at 26.2 mi)."""
        read = on_trail(analysis("t", "1" * 100), 0, 60)
        for graph in ("paved", "paved-weekend"):
            assert routing._trail_credit_m(read, at_position(70, graph)) == 0.0
        own = (trip("own", 11.0), on_trail(analysis("o", "1" * 110), 20, 60))
        fit = (trip("fit", 10.0), on_trail(analysis("f", "2" * 100), 0, 0))
        kept_own, said = self.pick(monkeypatch, own, fit, at_position(70, "paved"))
        assert not kept_own and said["kept_at"] == 20
        assert said["routes"][1]["trail_credit_m"] == 0.0

    def test_a_busier_trail_route_is_not_kept_for_its_trail(self) -> None:
        """Traffic wins: the credit is in the distance, never in the stress figures, so a trail
        route with more LTS 3 is no calmer however much trail it rides (OWNER-DECISIONS 257: a
        quiet street counts the same as a trail there)."""
        ctx = at_position(80)
        shorter = on_trail(analysis("s", "1" * 100), 0, 0)
        longer = on_trail(analysis("l", "3" * 2 + "1" * 100), 2, 100)
        assert routing._guard_verdict(shorter, longer, ctx) == "not_calmer"

    def test_dirt_and_trail_are_never_the_same_metre(self) -> None:
        """An off-road ride's extra unpaved metres are credited one for one; an unpaved trail
        piece is that dirt, never the paved trail's credit as well."""
        ctx = at_position(70)
        shorter = on_trail(analysis("s", "3" * 2 + "1" * 60), 0, 0)
        dirt = dataclasses.replace(
            on_trail(analysis("l", "1" * 72), 0, 9, unpaved=True), unpaved_m=900.0
        )
        assert routing._trail_credit_m(dirt, ctx) == 0.0
        assert routing._guard_worth(shorter, dirt, ctx, offroad=True)
        assert not routing._guard_worth(shorter, dirt, ctx)


class TestReadingsLeftOut:
    """The guard reads a route's junctions only where they can change the route kept."""

    def options(self, rng) -> list[tuple[dict, refine.Analysis]]:
        made, shorter = [], rng.randint(60, 90)
        for n in range(rng.randint(2, 6)):
            shorter += rng.randint(1, 12)
            tiers = ""
            while len(tiers) < shorter:
                tiers += rng.choice("1112234") * rng.randint(1, 14)
            junctions = [
                event(rng.random() * 100 * shorter, rng.choice([600.0, 1500.0, 3300.0, 4500.0]))
                for _ in range(rng.randint(0, 4))
            ]
            read = analysis(f"r{n}", tiers[:shorter], events=junctions)
            read = dataclasses.replace(
                read,
                hill_m=rng.choice([0.0, 0.0, 700.0]),
                sidepath_crossing_m=rng.choice([0.0, 200.0]),
            )
            made.append((trip(f"r{n}", shorter / 10), read))
        return made

    def test_the_route_kept_is_the_one_kept_with_every_reading(self, monkeypatch) -> None:
        rng = random.Random(29)
        monkeypatch.setattr(routing, "GUARD_MIDDLE_GAP_M", 0)
        read_whole = {True: 0, False: 0}
        for _ in range(400):
            made = self.options(rng)
            reads = {id(t): r for t, r in made}
            asked: set[int] = set()

            def analyse(t, _ctx, _deadline, reads=reads, asked=asked):
                asked.add(id(t))
                return reads[id(t)]

            ctx = context()
            ctx.stress = rng.choice([50, 70, 80])
            ctx.red_detour_s = refine.red_detour_s_for(ctx.stress)
            ctx.exposure = presets.exposure_for(rng.choice(["default", presets.TANDEM, "novice"]))
            *shorter, own = [(t, {}, {}, {}, n) for n, (t, _r) in enumerate(made)]
            kept = {}
            for glancing in (False, True):
                asked.clear()
                monkeypatch.setattr(refine, "analyse", analyse)
                monkeypatch.setattr(
                    refine,
                    "glance",
                    (lambda t, _c, _d, reads=reads: without_junctions(reads[id(t)]))
                    if glancing
                    else (lambda *_a: None),
                )
                kept[glancing] = routing._worth_first(own, shorter[0], [own, *shorter[1:]], ctx)
                read_whole[glancing] += len(asked)
                assert id(kept[glancing][0]) in asked, "the route kept is read in full"
            assert kept[True] is kept[False]
        assert read_whole[True] < 0.9 * read_whole[False], read_whole

    def test_the_answer_says_which_junctions_were_not_read(self, monkeypatch) -> None:
        """The calm route is worth its miles over the busy one with no junction counted
        against the busy one: the busy one's are not asked for."""
        own = (trip("own", 9.0), analysis("o", "1" * 90))
        busy = (trip("b", 7.0), analysis("b", "3" * 70, events=[event(500.0)]))
        reads, asked = {id(own[0]): own[1], id(busy[0]): busy[1]}, []

        def analyse(t, _ctx, _deadline):
            asked.append(t)
            return reads[id(t)]

        monkeypatch.setattr(refine, "analyse", analyse)
        monkeypatch.setattr(refine, "glance", lambda t, _c, _d: without_junctions(reads[id(t)]))
        said: dict = {}
        own_option = (own[0], {}, {}, {}, None)
        kept = routing._worth_first(
            own_option, (busy[0], {}, {}, {}, 20), [own_option], context(), said=said
        )
        assert kept is own_option and busy[0] not in asked
        shortest, longest = said["routes"]
        assert shortest["verdict"] == "shortest" and shortest["junctions_read"] is False
        assert shortest["reds"] is None and shortest["lts3_m"] == 7000.0
        assert longest["verdict"] == "kept" and longest["reds"] == 0
