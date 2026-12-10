"""The direct guard (the 2026-12-10 route review, calm 1 and gentle 2): a plan's first route
held against the most direct legal one.

The router's own route at a slider position had no limit against the direct route (Sarasota
Bayfront to Siesta Key: 14.5 mi at Default against 6.9 mi), and Novice and Nervous's 1.4 times
was measured from the router's own stress-100 route. Now a first route past 1.5 times the
direct one (and a mile) is weighed against the routes at busier slider positions: below the
top each longer one must be worth its miles; Novice and Nervous is capped there.

The router is the fake of tests/test_route_api.py.
"""

from __future__ import annotations

import dataclasses

import pytest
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

db = pytest.mark.django_db

MILE = 1609.344


class TestTheCeiling:
    def test_it_is_one_and_a_half_times_the_direct_route_and_at_least_a_mile(self) -> None:
        assert presets.direct_ceiling_m(10_000.0) == pytest.approx(15_000.0)
        assert presets.direct_ceiling_m(1_000.0) == pytest.approx(1_000.0 + MILE)

    def test_only_a_ride_with_a_short_ceiling_of_its_own_is_capped(self) -> None:
        assert presets.held_to_direct(presets.NOVICE)
        for name in ("default", "trailmaxxing", "cargo", "tandem"):
            assert not presets.held_to_direct(name), name


def trip(name: str, km: float) -> dict:
    return {"legs": [{"shape": name, "summary": {"length": km}}], "summary": {"length": km}}


class TestTheGuard:
    """`routing._direct_guard`: the distance a first route is held against, or None."""

    POINTS = [[-77.05, 38.9], [-77.0, 38.9]]  # 4.3 km of straight line

    def run(self, monkeypatch, first_km: float, direct_km: float | None, time_left=100.0):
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
        ctx.ceiling_m = 6000.0
        assert refine.too_long(7000.0, ctx)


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


class TestWorthItsMiles:
    """`routing._worth_first`: below the top, the longest first route worth its miles."""

    def pick(self, monkeypatch, own, others, ctx=None, capped=False):
        ctx = ctx or context()
        reads = {id(t): read for t, read in [own, *others]}
        monkeypatch.setattr(refine, "analyse", lambda t, _ctx, _deadline: reads[id(t)])
        own_option = (own[0], {}, {}, {}, None)
        options = [(t, {}, {}, {}, 40 - i) for i, (t, _read) in enumerate(others)]
        got = routing._worth_first(own_option, options[0], [own_option, *options[1:]], ctx, capped)
        return got[4]

    def test_a_capped_ride_keeps_a_calmer_route_just_past_its_cap(self, monkeypatch) -> None:
        """Novice, Tenleytown to Georgetown (the residual review, R1): the route within the
        cap, at slider position 35, had 337 m of LTS 3; the router's own, 1.5 km longer and
        past the cap, 13 m."""
        own = (trip("own", 8.9), analysis("o", "1" * 89))
        within = (trip("w", 7.4), analysis("w", "4" * 10 + "1" * 64))
        assert self.pick(monkeypatch, own, [within], context(maxcalm=True), capped=True) is None

    def test_a_capped_ride_weighs_the_miles_as_default_does(self, monkeypatch) -> None:
        """Sarasota to Siesta Key on Novice: 12.3 km more for 2.9 km of LTS 3 is worth it at
        the top's five metres a metre saved, and not at Default's one."""
        own = (trip("own", 23.3), analysis("o", "3" * 9 + "1" * 224))
        within = (trip("w", 11.0), analysis("w", "3" * 38 + "1" * 72))
        top = context(maxcalm=True)
        assert self.pick(monkeypatch, own, [within], top, capped=True) == 40
        assert self.pick(monkeypatch, own, [within], top) is None, "the top's own ratio keeps it"

    def test_a_capped_ride_with_no_route_within_its_cap_keeps_the_one_worth_it(
        self, monkeypatch
    ) -> None:
        own = (trip("own", 23.3), analysis("o", "3" * 9 + "1" * 224))
        shorter = (trip("s", 18.0), analysis("s", "3" * 12 + "1" * 168))
        own_option = (own[0], {}, {}, {}, None)
        reads = {id(t): read for t, read in (own, shorter)}
        monkeypatch.setattr(refine, "analyse", lambda t, _ctx, _deadline: reads[id(t)])
        got = routing._worth_first(
            own_option, None, [own_option, (shorter[0], {}, {}, {}, 0)], context(maxcalm=True), True
        )
        assert got[4] == 0

    def test_on_a_plan_for_ice_a_ride_that_avoids_hills_adds_no_very_steep_descent(
        self, monkeypatch
    ) -> None:
        """The all-types panel of 2026-12-10 (B2): the guard's shorter route may not add an
        8% descent over the router's own on a plan for ice, on a ride that avoids hills; with
        no such route found the router's own stays. Any other plan is weighed as before."""
        own = (trip("own", 23.3), analysis("o", "3" * 9 + "1" * 224))
        steep = dataclasses.replace(analysis("d", "3" * 38 + "1" * 72), very_steep_m=150.0)
        direct = (trip("d", 11.0), steep)
        held = context()
        held.ice, held.ice_hold_steep = 1.0, True
        assert self.pick(monkeypatch, own, [direct], held) is None
        priced = context()
        priced.ice = 1.0
        assert self.pick(monkeypatch, own, [direct], priced) == 40
        dry = context()
        dry.ice_hold_steep = True
        assert self.pick(monkeypatch, own, [direct], dry) == 40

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

    def test_a_red_crossing_avoided_counts_for_the_longer_route(self, monkeypatch) -> None:
        own = (trip("own", 13.0), analysis("o", "1" * 130, events=[]))
        direct = (trip("d", 11.0), analysis("d", "1" * 110, events=[event(1500.0, 4500.0)]))
        assert self.pick(monkeypatch, own, [direct]) is None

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


def by_use_roads(own_km: float, direct_km: float):
    """A router whose route is `own_km` at the calm end (`use_roads` up to 0.1) and shortens
    to `direct_km` at the direct end; every route rides the same roads."""

    def answer(payload: dict) -> dict:
        # A walk past a busy stretch (Novice) is asked on foot: the direct end's route.
        use_roads = (payload["costing_options"].get("bicycle") or {}).get("use_roads", 1.0)
        km = own_km if use_roads <= 0.1 else direct_km + (1.0 - use_roads)
        return route_answer([(VERTICES, round(km, 3), [10.0, 20.0, 15.0, 30.0])])

    return FakeRouter({"route": answer, "trace_attributes": trace_answer(VERTICES, STANDARD_EDGES)})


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

    def test_novice_is_capped_at_the_direct_ceiling(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        router(by_use_roads(9.0, 3.0))
        body = post(client, good_body(presets.NOVICE)).json()
        search = body["calm_search"]
        cap = presets.direct_ceiling_m(3000.0)
        assert body["distance_m"] <= cap
        assert search["fitted_at"] is not None
        assert search["ceiling_m"] <= cap + 0.1

    def test_the_search_is_held_to_the_guard_too(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        monkeypatch,
    ) -> None:
        """The residual review, R3 and R5: a first route within the cap, and a search that
        then added miles past it. Never on Trailmaxxing (163, 164)."""
        seen = []
        search = refine.refine

        def spy(found, ctx):
            seen.append(ctx.over_direct)
            return search(found, ctx)

        monkeypatch.setattr(refine, "refine", spy)
        router(by_use_roads(4.4, 3.0))
        cap = presets.direct_ceiling_m(3000.0)
        for name in ("default", presets.NOVICE):
            post(client, good_body(name))
            over = seen.pop()
            assert over(cap + 1.0) and not over(cap - 1.0), name
        post(client, good_body("trailmaxxing"))
        assert seen == [None]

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
