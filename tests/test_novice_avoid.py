"""Novice and Nervous prices real LTS 4, 4.5 and Avoid as Avoid (Stephen, 2026-12-11, on the
worth rule's limit: "Only for LTS3, treat LTS4+ like Avoid for Novice"; and earlier, "No cap.
Unlike Trailmaxxing, this is intended for people who can't accept busier stretches. If there's
no other way, it should be clearly flagged.").

Avoid on every ride is a price, never a closure: the router charges each entry onto an Avoid
way (`presets.AVOID_ENTRY_PENALTY_S`). Novice's real LTS 4 now pays the same charge at plan
time, and a way round that takes real LTS 4 and up off a route is always worth its miles
(`refine.avoid_removed`), in the calm search, the direct guard and the fit round. Real LTS 3
keeps the worth rule's trade (`refine.WORTH_DEFAULT`). No other ride type changes.

The router is replaced as in tests/test_refine.py.
"""

from __future__ import annotations

import dataclasses

import pytest
from test_refine import BASE, QUIET_COST, World, context, trip_of

from core import fit_round, presets, refine, routing
from routemaker import intersections as model
from routemaker.intersections import Control, Event, Movement

HALF = "h"  # a letter for a 100 m piece of real LTS 4.5


def real_class(letter: str) -> routing.PieceClass:
    if letter == HALF:
        return routing.PieceClass("4", "none", half=True)
    return routing.PieceClass(letter, "none")


def read(
    tiers: str,
    exposure: presets.Exposure = presets.EXPOSURE_NOVICE,
    events: list | None = None,
    cost_s: float = 4000.0,
    use: str = "",
) -> refine.Analysis:
    """A route read as `refine.analyse` reads it for a ride: `tiers` one letter (the real level)
    a 100 m piece, the search's classes read `exposure.shift` levels up."""
    pieces = [
        routing.Piece(i + 1, BASE[0] + i * 1e-3, BASE[1], 100.0, names=("Main St",), use=use)
        for i in range(len(tiers))
    ]
    real = [real_class(t) for t in tiers]
    classes = refine.shift_classes(real, exposure.shift)
    stress, halves = refine.rated_metres(pieces, classes)
    return refine.Analysis(
        length_m=100.0 * len(tiers),
        cost_s=cost_s,
        exposure_m=refine.flat_exposure_m(pieces, classes, exposure.weights),
        climb_m=0.0,
        pieces=pieces,
        classes=classes,
        events=[] if events is None else events,
        via_m=[],
        lts2_weight=exposure.lts2,
        real_classes=real if exposure.shift else None,
        shift=exposure.shift,
        **refine.stress_totals(stress, halves),
    )


def ctx_for(exposure: presets.Exposure = presets.EXPOSURE_NOVICE, maxcalm: bool = True, rate=None):
    ctx = context(
        rate=presets.CALM_RATE_MAX if rate is None and maxcalm else (rate or 0.0),
        maxcalm=maxcalm,
    )
    ctx.exposure = exposure
    return ctx


# A short route with 200 m of busy road in it, and a calm way three times as long.
SHORT_LTS4 = "1" * 9 + "44" + "1" * 9  # 2 km, 200 m of real LTS 4
SHORT_LTS3 = "1" * 9 + "33" + "1" * 9  # 2 km, 200 m of real LTS 3
CALM = "1" * 60  # 6 km


class TestTheWorthRule:
    def test_novice_takes_the_calm_way_round_lts_4_however_long(self) -> None:
        """200 m of real LTS 4 read as Avoid saved 600 m of LTS 3 by the worth rule's weights,
        against 800 m charged for the 4 km added: the short route was kept. Now the calm way is
        worth its miles."""
        ctx = ctx_for()
        short, calm = read(SHORT_LTS4), read(CALM)
        assert refine.avoid_removed(short, calm, ctx)
        assert refine.worth_it(short, calm, ctx)
        assert refine.better(calm, short, ctx)
        assert not refine.better(short, calm, ctx)
        # And ten times as long.
        assert refine.better(read("1" * 200), short, ctx)

    def test_lts_4_5_and_avoid_are_priced_as_lts_4_is(self) -> None:
        ctx = ctx_for()
        calm = read(CALM)
        for busy in ("1" * 9 + HALF * 2 + "1" * 9, "1" * 9 + "55" + "1" * 9):
            assert refine.better(calm, read(busy), ctx), busy

    def test_novice_lts_3_keeps_the_worth_rules_trade(self) -> None:
        """200 m of real LTS 3 (read as LTS 4, 400 m of LTS 3 saved) does not buy 4 km; 1 km of
        it (2,000 m saved) does."""
        ctx = ctx_for()
        short, calm = read(SHORT_LTS3), read(CALM)
        assert not refine.avoid_removed(short, calm, ctx)
        assert not refine.worth_it(short, calm, ctx)
        assert not refine.better(calm, short, ctx)
        long_busy = read("1" * 5 + "3" * 10 + "1" * 5)
        assert refine.worth_it(long_busy, calm, ctx) and refine.better(calm, long_busy, ctx)

    def test_a_way_round_that_rides_more_lts_4_is_not_a_removal(self) -> None:
        ctx = ctx_for()
        assert not refine.avoid_removed(read(SHORT_LTS4), read("1" * 30 + "444" + "1" * 27), ctx)
        assert not refine.avoid_removed(read(SHORT_LTS4), read(SHORT_LTS4), ctx)

    @pytest.mark.parametrize(
        "exposure",
        [presets.EXPOSURE_NOT_IN_CONTROL, presets.EXPOSURE_STANDARD, presets.EXPOSURE_TANDEM],
    )
    def test_no_other_ride_type_changes(self, exposure) -> None:
        """Trailmaxxing, Default and Tandem keep the 200 m of LTS 4 (400 m saved at the worth
        rule's LTS 4 weight, against 800 m charged)."""
        ctx = ctx_for(exposure)
        short, calm = read(SHORT_LTS4, exposure), read(CALM, exposure)
        assert not refine.avoid_removed(short, calm, ctx)
        assert not refine.worth_it(short, calm, ctx)

    def test_only_novice_prices_lts_4_as_avoid(self) -> None:
        named = [n for n, p in presets.PRESETS.items() if p.exposure.lts4_as_avoid]
        assert named == [presets.NOVICE]
        assert presets.EXPOSURE_NOVICE.shift == 1


class TestTheSearch:
    def test_novice_search_takes_the_three_times_longer_calm_way(self, monkeypatch) -> None:
        ctx = ctx_for()
        World(monkeypatch, {"o": read(SHORT_LTS4), "c": read(CALM)}, [trip_of("c", 6.0)] * 5)
        kept, _info = refine.refine(trip_of("o", 2.0), ctx)
        assert kept["legs"][0]["shape"] == "c"

    def test_the_same_with_lts_3_only_keeps_the_short_route(self, monkeypatch) -> None:
        ctx = ctx_for()
        World(monkeypatch, {"o": read(SHORT_LTS3), "c": read(CALM)}, [trip_of("c", 6.0)] * 5)
        kept, _info = refine.refine(trip_of("o", 2.0), ctx)
        assert kept["legs"][0]["shape"] == "o"

    def test_trailmaxxing_keeps_the_short_route(self, monkeypatch) -> None:
        ctx = ctx_for(presets.EXPOSURE_NOT_IN_CONTROL)
        World(
            monkeypatch,
            {
                "o": read(SHORT_LTS4, presets.EXPOSURE_NOT_IN_CONTROL),
                "c": read(CALM, presets.EXPOSURE_NOT_IN_CONTROL),
            },
            [trip_of("c", 6.0)] * 5,
        )
        kept, _info = refine.refine(trip_of("o", 2.0), ctx)
        assert kept["legs"][0]["shape"] == "o"

    def test_where_no_route_leaves_out_all_lts_3_novice_asks_round_its_lts_4(
        self, monkeypatch
    ) -> None:
        """Novice's "worst" is all its real LTS 3 too (read a level up): where the router has
        no route without all of it, the round asks round the real LTS 4 alone."""
        ctx = ctx_for()
        busy = read("1" * 5 + "333" + "1" * 4 + "44" + "1" * 6)
        round_lts4 = read("1" * 5 + "333" + "1" * 20)
        refused = routing.RouterRefused(400, 442, "no path")
        world = World(
            monkeypatch,
            {"o": busy, "r": round_lts4},
            [refused, trip_of("r", 2.8)] + [trip_of("r", 2.8)] * 5,
        )
        kept, _info = refine.refine(trip_of("o", 2.0), ctx)
        assert kept["legs"][0]["shape"] == "r"
        first, second = world.requests[0], world.requests[1]
        assert len(second["exclude_locations"]) < len(first["exclude_locations"])
        lts4_x = {round(BASE[0] + i * 1e-3, 6) for i in (12, 13)}
        assert {round(p["lon"], 6) for p in second["exclude_locations"]} <= lts4_x


def onto(m: float, tier: int, kind: str = "right_onto", cost_ft: float = 1000.0) -> Event:
    return Event(
        m=m,
        lon=BASE[0],
        lat=BASE[1],
        kind=kind,
        movement=Movement.RIGHT if kind != "crossing" else Movement.STRAIGHT,
        control=Control.NONE,
        cost_ft=cost_ft,
        severity=model.severity_of(cost_ft),
        reason="",
        crossed_tier=tier,
        flagged=True,
    )


class TestEntriesAndJunctions:
    def test_each_stretch_of_lts_4_ridden_is_one_entry(self) -> None:
        assert read(SHORT_LTS4).lts4_entries == 1
        assert read("1" * 5 + "44" + "1" * 5 + "4" + HALF + "1" * 5).lts4_entries == 2
        # A stretch at the start is not entered; one all of Avoid pays the router's own charge.
        assert read("44" + "1" * 10).lts4_entries == 0
        assert read("1" * 5 + "55" + "1" * 5).lts4_entries == 0

    def test_a_crossing_is_not_an_entry(self) -> None:
        """Under `novice_walks.MIN_M` (80 m) is a crossing, unless it rides the road's own
        carriageway for `novice_walks.ALONG_MIN_M`."""
        short = read("1" * 5 + "4" + "1" * 5)
        short.pieces[5] = dataclasses.replace(short.pieces[5], metres=50.0)
        assert short.lts4_entries == 0
        along = read("1" * 5 + "4" + "1" * 5, use="road")
        along.pieces[5] = dataclasses.replace(along.pieces[5], metres=50.0)
        assert along.lts4_entries == 1
        # A crossing that is mostly a crosswalk, with a little of the road's own carriageway in
        # it, is not riding along the road (`novice_walks.rides_along`: at least half of it).
        mixed = read("1" * 5 + "44" + "1" * 5)
        mixed.pieces[5] = dataclasses.replace(
            mixed.pieces[5], metres=30.0, use="road", names=("Main St",)
        )
        mixed.pieces[6] = dataclasses.replace(mixed.pieces[6], metres=45.0, use="crosswalk")
        assert mixed.lts4_entries == 0

    def test_novice_pays_avoids_entry_charge_in_the_score(self) -> None:
        busy = read(SHORT_LTS4)
        novice = ctx_for(maxcalm=False, rate=0.0)
        before = ctx_for(
            dataclasses.replace(presets.EXPOSURE_NOVICE, lts4_as_avoid=False),
            maxcalm=False,
            rate=0.0,
        )
        assert busy.score(novice) - busy.score(before) == pytest.approx(
            presets.AVOID_ENTRY_PENALTY_S
        )
        calm = read(CALM)
        assert calm.score(novice) == pytest.approx(calm.score(before))

    def test_a_movement_onto_or_along_lts_4_counts_as_avoid_a_crossing_does_not(self) -> None:
        ctx = ctx_for()
        calm = read(CALM)
        turn_onto = read(CALM, events=[onto(500.0, 4)])
        along = read(CALM, events=[onto(500.0, 4, "along")])
        crossing = read(CALM, events=[onto(500.0, 4, "crossing")])
        onto_lts3 = read(CALM, events=[onto(500.0, 3)])
        assert refine.avoid_removed(turn_onto, calm, ctx)
        assert refine.avoid_removed(along, calm, ctx)
        assert not refine.avoid_removed(crossing, calm, ctx)
        assert not refine.avoid_removed(onto_lts3, calm, ctx)


class TestTheGuardAndTheFitRound:
    def test_the_direct_guard_keeps_a_calm_way_round_lts_4_below_the_top(self) -> None:
        """Below the top of the slider (`worth_ratio` 1 at 80) the guard weighs as the search
        does: the 6 km way round 200 m of real LTS 4 is worth it on Novice, round real LTS 3
        it is not, and Tandem keeps its 200 m of LTS 4."""
        ctx = ctx_for(maxcalm=False, rate=0.0)
        assert routing._guard_worth(read(SHORT_LTS4), read(CALM), ctx)
        assert not routing._guard_worth(read(SHORT_LTS3), read(CALM), ctx)
        tandem = ctx_for(presets.EXPOSURE_TANDEM, maxcalm=False, rate=0.0)
        assert not routing._guard_worth(
            read(SHORT_LTS4, presets.EXPOSURE_TANDEM), read(CALM, presets.EXPOSURE_TANDEM), tandem
        )

    def test_the_fit_rounds_worth_rule_takes_a_way_round_lts_4(self) -> None:
        ctx = ctx_for()
        short, calm = read(SHORT_LTS4), read(CALM)
        assert fit_round.worth_round(
            calm, fit_round.Found(calm.pieces), short, fit_round.Found(short.pieces), ctx
        )
        short3 = read(SHORT_LTS3)
        assert not fit_round.worth_round(
            calm, fit_round.Found(calm.pieces), short3, fit_round.Found(short3.pieces), ctx
        )


def test_the_quiet_cost_the_entries_are_read_at() -> None:
    """The entry charge as Avoid metres is the ride's quiet cost of 1,800 s (the test
    context's 0.5 s a metre: 3,600 m)."""
    ctx = ctx_for()
    entry_m = presets.AVOID_ENTRY_PENALTY_S / QUIET_COST
    assert refine.avoid_figure_m(read(SHORT_LTS4), ctx) == pytest.approx(200.0 + entry_m)
