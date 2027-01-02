"""Make it a loop (OWNER-DECISIONS 266): the way back by a different way.

`refine.make_loop` with the router and the readings of its routes replaced, as in
test_refine; and the plan's own rules (`routing.loop_wanted`, `loop_points`,
`loop_stats`).
"""

from __future__ import annotations

import dataclasses
import threading
import time
from concurrent.futures import Future, wait

import pytest
from test_refine import BASE, context

from core import presets, refine, route_cache, routing

# --- Readings of a loop ---------------------------------------------------------------


def piece_at(i: int, way: int) -> routing.Piece:
    return routing.Piece(way, BASE[0] + i * 1e-3, BASE[1], 100.0)


def pieces_of(ways: list[int]) -> list[routing.Piece]:
    """100 m a way, each way one stretch: a way ridden again is ridden on the same place
    (its first), as a trace rides one edge's shape (M4-2 matches stretches, not way ids)."""
    first: dict[int, int] = {}
    return [piece_at(first.setdefault(w, i), w) for i, w in enumerate(ways)]


def loop_read(
    out: list[int], back: list[int], tiers: str | None = None, events=()
) -> refine.Analysis:
    """A loop's reading: the way out over these ways and the way back over those, 100 m
    a piece, the leg boundary between them."""
    ways = [*out, *back]
    pieces = pieces_of(ways)
    tiers = tiers or "1" * len(ways)
    return refine.Analysis(
        length_m=100.0 * len(ways),
        cost_s=1.0,
        exposure_m=0.0,
        climb_m=0.0,
        pieces=pieces,
        classes=[(t, "none") for t in tiers],
        events=list(events),
        via_m=[100.0 * len(out)],
        lts4_m=100.0 * sum(t in "45" for t in tiers),
        lts3_m=100.0 * tiers.count("3"),
    )


OUT = list(range(1, 41))  # a way out of 40 pieces, 4 km


class TestTheOverlap:
    def test_it_is_the_way_back_on_ways_the_way_out_rides(self) -> None:
        read = loop_read(OUT, [1, 2, 3, 4, 91, 92, 93, 94, 95, 96])
        assert refine.return_overlap(read) == (400.0, 1000.0)
        assert refine.overlap_share(read) == pytest.approx(0.4)

    def test_a_way_back_over_other_ways_shares_nothing(self) -> None:
        assert refine.overlap_share(loop_read(OUT, list(range(101, 141)))) == 0.0

    def test_the_same_way_back_shares_all_of_it(self) -> None:
        assert refine.overlap_share(loop_read(OUT, list(reversed(OUT)))) == 1.0

    def test_another_part_of_one_long_way_is_not_shared(self) -> None:
        # Routing hunt 4, M4-2: a perimeter trail mapped as one way (100), reached by a
        # spur (7). Out: the spur and 3 pieces of the trail; back: 10 other pieces of the
        # same trail, then the spur again. Only the spur is ridden twice.
        out = [piece_at(0, 7), *(piece_at(i, 100) for i in range(1, 4))]
        back = [*(piece_at(i, 100) for i in range(4, 14)), piece_at(0, 7)]
        read = loop_read([], [])
        read.pieces = [*out, *back]
        read.length_m = 100.0 * len(read.pieces)
        read.classes = [("1", "none")] * len(read.pieces)
        read.via_m = [100.0 * len(out)]
        assert refine.return_overlap(read) == (100.0, 1100.0)
        ctx = context(rate=10.0)
        ctx.loop_overlap = 0.0
        assert not refine.loop_refused(read, ctx), "a loop, not one that shares too much"
        stats = routing.loop_stats(read.pieces, [(0, len(out)), (len(out), len(read.pieces))])
        assert stats == {"shared_m": 100.0, "return_m": 1100.0, "overlap_pct": 9.1}

    def test_a_plan_with_one_leg_has_no_overlap(self) -> None:
        read = loop_read(OUT, [])
        read.via_m = []
        assert refine.return_overlap(read) == (0.0, 0.0) and refine.overlap_share(read) == 0.0

    def test_with_several_stops_the_way_out_is_every_leg_before_the_last(self) -> None:
        read = loop_read(OUT, [1, 20, 30, 91])
        read.via_m = [1500.0, 4000.0]  # three legs: out to 1,500 m, on to 4,000 m, then back
        assert refine.return_overlap(read) == (300.0, 400.0)

    def test_a_loop_may_not_share_more_than_it_has_or_the_ok_share(self) -> None:
        ctx = context(rate=10.0)
        assert not refine.loop_refused(loop_read(OUT, OUT[:30]), ctx), "not a loop: no rule"
        ctx.loop_overlap = 0.10
        # The limit is the larger of the loop's own and LOOP_OVERLAP_OK.
        assert not refine.loop_refused(loop_read(OUT, OUT[:3] + list(range(100, 107))), ctx)
        assert refine.loop_refused(loop_read(OUT, OUT[:4] + list(range(100, 106))), ctx)
        ctx.loop_overlap = 0.50
        assert not refine.loop_refused(loop_read(OUT, OUT[:5] + list(range(100, 105))), ctx)
        assert refine.loop_refused(loop_read(OUT, OUT[:6] + list(range(100, 104))), ctx)

    def test_the_numbers_are_the_documented_ones(self) -> None:
        assert refine.LOOP_OVERLAP_OK == 0.30
        assert refine.LOOP_OUT_AND_BACK == 0.90
        assert refine.LOOP_THINNING == (1, 2, 4, 8)


# --- Making one -----------------------------------------------------------------------


class LoopWorld:
    """The router for a loop: `backs` are what each ask for the way back gets (a route's
    name and length in km, or an exception), in order; `readings` what each trip's
    shapes read as."""

    def __init__(self, monkeypatch, readings: dict, backs: list) -> None:
        self.readings = readings
        self.backs = list(backs)
        self.requests: list[dict] = []
        monkeypatch.setattr(refine, "analyse", self.analyse)
        monkeypatch.setattr(routing, "_call", self.call)

    def analyse(self, trip, ctx, deadline, with_events=True):
        key = tuple(leg["shape"] for leg in trip["legs"])
        if key not in self.readings and len(key) == 1:
            # A way back read on its own (`_through`): only that it was read matters.
            return loop_read([], [1])
        return self.readings[key]

    def call(self, variant, endpoint, payload, deadline):
        assert endpoint == "route"
        self.requests.append(payload)
        if not self.backs:
            raise routing.RouterRefused(400, 442, "no path")
        answer = self.backs.pop(0)
        if isinstance(answer, Exception):
            raise answer
        name, km = answer
        summary = {"length": km, "time": 100.0 * km, "cost": 100.0 * km}
        return {"trip": {"legs": [{"shape": name, "summary": summary}], "summary": summary}}

    def excluded(self, number: int) -> list[tuple[float, float]]:
        return [(p["lon"], p["lat"]) for p in self.requests[number].get("exclude_locations", [])]


def late_reading(world: LoopWorld, late: tuple, failure=routing.DeadlineExceeded):
    """`refine.analyse` of `world`, its reading of the trip `late` cut short."""

    def analyse(trip, ctx, deadline, with_events=True):
        if tuple(leg["shape"] for leg in trip["legs"]) == late:
            raise failure("the junctions' reading was cut short")
        return world.analyse(trip, ctx, deadline, with_events)

    return analyse


def two_leg_trip(back: str = "same", km: float = 8.0) -> dict:
    return {
        "legs": [
            {"shape": "out", "summary": {"length": 4.0}},
            {"shape": back, "summary": {"length": 4.0}},
        ],
        "summary": {"length": km, "time": 100.0, "cost": 100.0},
    }


def loop_context(ceiling_m=None, preset="trailmaxxing") -> refine.Context:
    ctx = context(rate=10.0, maxcalm=True, ceiling_m=ceiling_m)
    ctx.points = [[BASE[0], BASE[1]], [BASE[0] + 0.04, BASE[1]], [BASE[0], BASE[1]]]
    ctx.request = {
        "locations": [
            {"lon": BASE[0], "lat": BASE[1], "type": "break"},
            {"lon": BASE[0] + 0.04, "lat": BASE[1], "type": "break"},
            {"lon": BASE[0], "lat": BASE[1], "type": "break"},
        ],
        "costing": "bicycle",
    }
    return ctx


def readings(**backs) -> dict:
    """The readings for a plan whose way back is each named route: `same` is the way
    out reversed; the others are given as {name: back ways}."""
    out = {
        ("out", "same"): loop_read(OUT, list(reversed(OUT))),
        ("out",): loop_read(OUT, []),
    }
    for name, ways in backs.items():
        out[("out", name)] = loop_read(OUT, ways)
    return out


class TestMakingALoop:
    @pytest.fixture(autouse=True)
    def in_turn(self, settings) -> None:
        # LoopWorld answers its asks in the order they come: with the ways back asked together
        # on the pool (audit round 2, S24) that order is the threads', so these tests ask them
        # in turn. `TestWaysBackTogether` has the pool on.
        settings.ROUTER_PARALLEL_CALLS = 1

    def test_a_way_back_that_shares_little_is_taken_and_the_overlap_reported(
        self, monkeypatch
    ) -> None:
        world = LoopWorld(
            monkeypatch,
            readings(R1=[1, 2] + list(range(101, 139))),
            [("R1", 4.2)],
        )
        trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "R1"]
        assert info["fallback"] is None and info["tried"] == len(refine.LOOP_THINNING)
        assert (
            info["overlap_pct"] == 5.0 and info["shared_m"] == 200.0 and info["return_m"] == 4000.0
        )
        assert info["excluded"] == len(world.excluded(0)) > 10

    @pytest.mark.parametrize("failure", [routing.DeadlineExceeded, routing.RouterUnavailable])
    def test_a_way_back_whose_reading_is_cut_short_keeps_the_best_so_far(
        self, monkeypatch, failure
    ) -> None:
        world = LoopWorld(
            monkeypatch,
            readings(R1=[1, 2, *range(101, 139)], R2=list(range(201, 241))),
            [("R1", 4.2), ("R2", 4.1)],
        )
        monkeypatch.setattr(refine, "analyse", late_reading(world, ("out", "R2"), failure))
        trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "R1"]
        assert info["tried"] == 2

    def test_no_way_back_read_in_time_answers_the_routers_own(self, monkeypatch) -> None:
        world = LoopWorld(monkeypatch, readings(R1=list(range(101, 141))), [("R1", 4.2)])
        monkeypatch.setattr(refine, "analyse", late_reading(world, ("out", "R1")))
        trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert trip == two_leg_trip() and info["fallback"] == "time"

    def test_the_way_out_is_excluded_along_it_but_not_near_the_ends(self, monkeypatch) -> None:
        world = LoopWorld(monkeypatch, readings(R1=list(range(101, 141))), [("R1", 4.2)])
        refine.make_loop(two_leg_trip(), loop_context())
        lons = [lon for lon, _lat in world.excluded(0)]
        along = [(lon - BASE[0]) / 1e-3 * 100.0 for lon in lons]
        assert min(along) >= refine.ENDPOINT_CLEARANCE_M - 100.0
        assert max(along) <= 4000.0 - refine.ENDPOINT_CLEARANCE_M + 100.0
        gaps = [b - a for a, b in zip(sorted(lons), sorted(lons)[1:], strict=False)]
        assert min(gaps) * 1e3 * 100.0 / 1e-3 / 1e3 >= 0 and len(lons) <= refine.MAX_EXCLUDES

    def test_the_request_is_the_way_back_alone(self, monkeypatch) -> None:
        world = LoopWorld(monkeypatch, readings(R1=list(range(101, 141))), [("R1", 4.2)])
        refine.make_loop(two_leg_trip(), loop_context())
        locations = world.requests[0]["locations"]
        assert len(locations) == 2
        assert locations[0]["lon"] == pytest.approx(BASE[0] + 0.04)
        assert locations[1]["lon"] == pytest.approx(BASE[0])
        assert "alternates" not in world.requests[0]

    def test_the_overlap_is_preferred_away_not_forced(self, monkeypatch) -> None:
        """One bridge: every way back shares a third of the way, which is past the share
        a loop likes, and is what there is: the one that shares least is kept and the
        share is said."""
        world = LoopWorld(
            monkeypatch,
            readings(
                B1=list(range(11, 27)) + list(range(201, 225)),  # 40% shared
                B2=list(range(11, 25)) + list(range(301, 327)),  # 35%
                B3=list(range(11, 24)) + list(range(401, 428)),  # 32.5%
            ),
            [routing.RouterRefused(400, 442, "no path"), ("B1", 4.1), ("B2", 4.2), ("B3", 4.3)],
        )
        trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert info["fallback"] is None
        assert info["overlap_pct"] == 32.5 and info["shared_m"] == 1300.0
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "B3"]
        assert info["tried"] == 4 and len(world.requests) == 4
        # Each ask excluded fewer points than the one before.
        sizes = [len(world.excluded(i)) for i in range(4)]
        assert sizes == sorted(sizes, reverse=True) and len(set(sizes)) == 4

    def test_every_thinning_is_asked_even_when_the_first_is_within_the_ok_share(
        self, monkeypatch
    ) -> None:
        world = LoopWorld(monkeypatch, readings(R1=[1] + list(range(101, 140))), [("R1", 4.0)])
        _trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert info["tried"] == 4 and len(world.requests) == 4

    def test_among_those_within_the_ok_share_the_least_stressful_is_taken(
        self, monkeypatch
    ) -> None:
        ways = list(range(101, 141))
        busy = loop_read(OUT, [1] * 4 + ways[4:], "1" * 60 + "3" * 20)
        calm = loop_read(OUT, [1] * 8 + ways[8:])
        LoopWorld(
            monkeypatch,
            {
                ("out", "same"): loop_read(OUT, list(reversed(OUT))),
                ("out",): loop_read(OUT, []),
                ("out", "A"): busy,
                ("out", "B"): calm,
            },
            [("A", 4.0), ("B", 4.0)],
        )
        # Both share under 30% (A 10%, B 20%); A has more LTS 3, so the more shared B is taken.
        trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "B"]
        assert info["overlap_pct"] == 20.0

    def test_the_order_the_ways_back_come_in_does_not_decide(self, monkeypatch) -> None:
        ways = list(range(101, 141))
        calm = loop_read(OUT, [1] * 8 + ways[8:])
        busy = loop_read(OUT, [1] * 4 + ways[4:], "1" * 60 + "3" * 20)
        LoopWorld(
            monkeypatch,
            {
                ("out", "same"): loop_read(OUT, list(reversed(OUT))),
                ("out",): loop_read(OUT, []),
                ("out", "A"): calm,
                ("out", "B"): busy,
            },
            [("A", 4.0), ("B", 4.0)],
        )
        trip, _info = refine.make_loop(two_leg_trip(), loop_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "A"]

    def test_an_unavoidable_there_and_back_keeps_the_routers_route_and_says_so(
        self, monkeypatch
    ) -> None:
        LoopWorld(monkeypatch, readings(), [("same", 4.0)] * 4)
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context())
        assert trip is trip0
        assert info["fallback"] == "out_and_back" and info["overlap_pct"] == 100.0

    def test_a_router_with_no_way_back_at_all_is_an_out_and_back(self, monkeypatch) -> None:
        LoopWorld(monkeypatch, readings(), [routing.RouterRefused(400, 442, "no path")] * 4)
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context())
        assert trip is trip0 and info["fallback"] == "out_and_back"

    def ways_back(self, monkeypatch, calm_pieces: int, maxcalm: bool = True):
        """A busier way back (200 m of LTS 3, 8 km loop) and a calm longer one."""
        ways = list(range(101, 141))
        busy = loop_read(OUT, [1] * 4 + ways[4:], "1" * 60 + "3" * 2 + "1" * 18)
        busy.exposure_m = 200.0
        calm = loop_read(OUT, [1] * 4 + list(range(201, 201 + calm_pieces - 4)))
        LoopWorld(
            monkeypatch,
            {
                ("out", "same"): loop_read(OUT, list(reversed(OUT))),
                ("out",): loop_read(OUT, []),
                ("out", "A"): busy,
                ("out", "B"): calm,
            },
            [("A", 4.0), ("B", 4.0)],
        )
        ctx = loop_context()
        ctx.maxcalm = maxcalm
        trip, _info = refine.make_loop(two_leg_trip(), ctx)
        return [leg["shape"] for leg in trip["legs"]][1]

    def test_a_calmer_way_back_must_be_worth_its_miles(self, monkeypatch) -> None:
        """OWNER-DECISIONS 268, 271: the whole loop's extra distance has diminishing
        returns: 200 m of LTS 3 buys 1 km more, not 2."""
        assert self.ways_back(monkeypatch, 50) == "B"
        assert self.ways_back(monkeypatch, 60) == "A"

    def test_below_the_top_the_least_stress_decides(self, monkeypatch) -> None:
        assert self.ways_back(monkeypatch, 60, maxcalm=False) == "B"

    def test_below_the_top_the_least_stress_beats_the_least_shared(self, monkeypatch) -> None:
        """Both under 30%: the busier one shares less (10%), the calmer more (20%)."""
        ways = list(range(101, 141))
        LoopWorld(
            monkeypatch,
            {
                ("out", "same"): loop_read(OUT, list(reversed(OUT))),
                ("out",): loop_read(OUT, []),
                ("out", "A"): loop_read(OUT, [1] * 4 + ways[4:], "1" * 60 + "3" * 20),
                ("out", "B"): loop_read(OUT, [1] * 8 + ways[8:]),
            },
            [("A", 4.0), ("B", 4.0)],
        )
        ctx = loop_context()
        ctx.maxcalm = False
        trip, _info = refine.make_loop(two_leg_trip(), ctx)
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "B"]

    def test_the_whole_loop_is_within_the_ceiling_not_each_half(self, monkeypatch) -> None:
        # 4 km out and 4 km first back: the whole is 8 km. A way back of 5 km makes 9.
        LoopWorld(
            monkeypatch,
            readings(LONG=list(range(101, 141)), FITS=list(range(201, 241))),
            [("LONG", 5.0), ("FITS", 4.4)],
        )
        trip, info = refine.make_loop(two_leg_trip(), loop_context(ceiling_m=8_600.0))
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "FITS"]
        assert trip["summary"]["length"] * 1000.0 <= 8_600.0 and info["tried"] == 4

    def test_a_way_back_past_the_limit_every_time_is_the_out_and_back(self, monkeypatch) -> None:
        LoopWorld(monkeypatch, readings(LONG=list(range(101, 141))), [("LONG", 5.0)] * 4)
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context(ceiling_m=8_200.0))
        assert trip is trip0 and info["fallback"] == "out_and_back"

    def test_the_answer_says_why_each_way_back_was_dropped(self, monkeypatch) -> None:
        """r7 panel 2026-12-11, Gravel 2.2: Poolesville to Sugarloaf and back came out a 100%
        out-and-back, `tried: 6`, and nothing said which test dropped all six."""
        # Every way back the way out again: read, and shared.
        LoopWorld(monkeypatch, readings(), [("same", 4.0)] * 4)
        _trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert info["fallback"] == "out_and_back"
        # The four asked with points excluded, then the two triangles the router had none for.
        assert info["refused"] == {"shared": 4, "no_route": 2} and info["tried"] == 6
        # The router has none.
        LoopWorld(monkeypatch, readings(), [routing.RouterRefused(400, 442, "no path")] * 4)
        _trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert info["refused"] == {"no_route": info["tried"]}
        # Past the ceiling.
        LoopWorld(monkeypatch, readings(LONG=list(range(101, 141))), [("LONG", 5.0)] * 4)
        _trip, info = refine.make_loop(two_leg_trip(), loop_context(ceiling_m=8_200.0))
        assert info["refused"]["too_long"] == 4
        # One taken: the others still say why they were not.
        LoopWorld(
            monkeypatch,
            readings(LONG=list(range(101, 141)), FITS=list(range(201, 241))),
            [("LONG", 5.0), ("FITS", 4.4)],
        )
        trip, info = refine.make_loop(two_leg_trip(), loop_context(ceiling_m=8_600.0))
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "FITS"]
        assert info["refused"] == {"too_long": 1, "no_route": 2}

    def test_a_way_back_by_a_private_drive_is_counted_as_through(self, monkeypatch) -> None:
        """One that rides a private drive the router's own does not is never kept: counted
        `through`, and one without the drive kept."""
        LoopWorld(
            monkeypatch,
            {**readings(F=list(range(201, 241))), ("out", "D"): drive_back([(20, 24)])},
            [("D", 4.0), ("F", 4.0)],
        )
        trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "F"]
        assert info["refused"]["through"] == 1 and info["drive_ask"] is None

    def test_a_route_with_one_leg_is_not_a_loop(self, monkeypatch) -> None:
        LoopWorld(monkeypatch, readings(), [])
        trip0 = {"legs": [{"shape": "out"}], "summary": {"length": 4.0}}
        trip, info = refine.make_loop(trip0, loop_context())
        assert trip is trip0 and info["fallback"] == "points"

    def test_out_of_time_leaves_the_route(self, monkeypatch) -> None:
        LoopWorld(
            monkeypatch, readings(R1=list(range(101, 141))), [routing.DeadlineExceeded("late")]
        )
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context())
        assert trip is trip0 and info["fallback"] in ("time", "out_and_back")

    def test_a_loop_with_no_time_for_its_ways_back_says_time_not_out_and_back(
        self, monkeypatch
    ) -> None:
        """Hunt 2, P2-3: LOOP_BUDGET_S starts with too little left (a hill seek or the
        target fitting before it). Before, the router's own route was labelled
        `out_and_back` and nothing stopped it being cached; now it says `time` and counts as
        a check skipped for the budget."""
        world = LoopWorld(monkeypatch, readings(R1=list(range(101, 141))), [("R1", 4.2)] * 4)
        monkeypatch.setattr(refine, "LOOP_BUDGET_S", 0.0)
        skipped: list = []
        monkeypatch.setattr(routing, "_skipped_for_time", lambda: skipped.append(1))
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context())
        assert trip is trip0 and world.requests == [] and info["tried"] == 0
        assert info["fallback"] == "time" and skipped == [1]

    def test_a_routers_own_way_back_kept_for_want_of_time_says_time(self, monkeypatch) -> None:
        """Review of hunt 2 (P2-3 with P2-4): best starts as the router's own way back, so one
        sharing 50% (between LOOP_OVERLAP_OK and LOOP_OUT_AND_BACK) with no time to ask any
        other was answered with `fallback` None, no skip counted, and kept for the day."""
        world = LoopWorld(monkeypatch, readings(R1=list(range(101, 141))), [("R1", 4.2)] * 4)
        world.readings[("out", "same")] = loop_read(OUT, OUT[:20] + list(range(101, 121)))
        monkeypatch.setattr(refine, "LOOP_BUDGET_S", 0.0)
        skipped: list = []
        monkeypatch.setattr(routing, "_skipped_for_time", lambda: skipped.append(1))
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context())
        assert trip is trip0 and world.requests == [] and info["tried"] == 0
        assert info["overlap_pct"] == 50.0
        assert info["fallback"] == "time" and skipped == [1]
        assert not route_cache.keepable(
            {"variant": "own", "loop": info}, own_variant="own", failures=0
        )

    def test_the_routers_own_calm_way_back_is_ranked_with_the_asked_ones(self, monkeypatch) -> None:
        """Hunt 2, P2-4: the router's own way back shares 20% (under LOOP_OVERLAP_OK) and is
        calm; the asked one shares 10% but rides 2 km of LTS 3. Both share little enough, so
        the least stress decides: before, the asked one was taken only for sharing less."""
        ways = list(range(101, 141))
        own = loop_read(OUT, [1] * 8 + ways[8:])
        busy = loop_read(OUT, [1] * 4 + ways[4:], "1" * 60 + "3" * 20)
        busy.exposure_m = 2000.0
        LoopWorld(
            monkeypatch,
            {
                ("out", "same"): own,
                ("out",): loop_read(OUT, []),
                ("out", "A"): busy,
            },
            [("A", 4.0)] * 4,
        )
        for maxcalm in (True, False):
            ctx = loop_context()
            ctx.maxcalm = maxcalm
            trip0 = two_leg_trip()
            trip, info = refine.make_loop(trip0, ctx)
            assert trip is trip0, maxcalm
            assert info["fallback"] is None and info["overlap_pct"] == 20.0

    def test_a_way_back_that_shares_more_than_the_routers_own_is_not_taken(
        self, monkeypatch
    ) -> None:
        """The router's own way back already shares 20%; a way that shares 60% is no better."""
        own = loop_read(OUT, OUT[:8] + list(range(101, 133)))
        world = LoopWorld(
            monkeypatch, readings(R1=OUT[:24] + list(range(101, 117))), [("R1", 4.0)] * 4
        )
        world.readings[("out", "same")] = own
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context())
        assert trip is trip0 and info["overlap_pct"] == 20.0


SHORT = list(range(1, 7))  # a way out of 6 pieces, 600 m: a trailhead loop


def drive_back(runs: list[tuple[int, int]], tiers: str | None = None) -> refine.Analysis:
    """A loop whose way back (40 pieces of 100 m on ways of its own) rides a driveway over
    the back pieces of each (first, last) run in `runs`: a through run (`fit_round.
    through_runs`, LONG_M and clear of the plan's points) where it is 4 pieces or more."""
    read = loop_read(OUT, list(range(101, 141)), tiers)
    for first, last in runs:
        for i in range(len(OUT) + first, len(OUT) + last + 1):
            read.pieces[i] = dataclasses.replace(read.pieces[i], use="driveway")
    return read


class TestAWayBackByAPrivateDrive:
    """The fresh-trip judge of 2026-12-11, group pattern 1: every way back that rode a
    private drive the router's own did not was refused with no second ask, so a loop was its
    out-and-back (Leesburg 79% retraced, Westminster 54%, FGCU 51%). Now the way back is
    asked for once more without those drives. A way back by a drive is still never kept: the
    router's own way back is a way without it, out-and-back or not (the owner's rule: private
    or unclear access is closed, and a drive is never ridden where a way without one exists).
    Through the real `fit_round.adds_through`: the drive is a driveway 500 m long, 2 km into
    the way back."""

    @pytest.fixture(autouse=True)
    def in_turn(self, settings) -> None:
        settings.ROUTER_PARALLEL_CALLS = 1

    def refused(self) -> routing.RouterRefused:
        return routing.RouterRefused(400, 442, "no path")

    def test_it_is_asked_once_more_without_the_drive_and_the_way_without_kept(
        self, monkeypatch
    ) -> None:
        world = LoopWorld(
            monkeypatch,
            {**readings(C=list(range(201, 241))), ("out", "D"): drive_back([(20, 24)])},
            [("D", 4.0), *[self.refused()] * 5, ("C", 4.2)],
        )
        trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "C"]
        assert info["drive_ask"]["result"] == "taken" and info["drive_ask"]["through_m"] == 0.0
        # Four asks with the way out excluded, the two triangles (the drive's loop is not kept,
        # so the way back is still the way out), then the seventh without the drive.
        assert info["tried"] == 7 and info["refused"]["through"] == 1
        # The seventh ask leaves out the drive: points on it, as `fit_round` asks round one.
        drive_lons = {round(BASE[0] + (len(OUT) + i) * 1e-3, 6) for i in range(20, 25)}
        asked = {round(lon, 6) for lon, _lat in world.excluded(6)}
        assert asked & drive_lons and info["drive_ask"]["excluded"] >= 1
        # With the way out's own exclusions, the ask that found the drive's.
        assert len(asked) > info["drive_ask"]["excluded"]

    def test_with_no_way_without_it_the_out_and_back_stays(self, monkeypatch) -> None:
        """A loop by the drive sharing nothing of the way out does not beat the router's own
        out-and-back, which rides no drive."""
        LoopWorld(
            monkeypatch,
            {**readings(), ("out", "D"): drive_back([(20, 24)])},
            [("D", 4.0), *[self.refused()] * 6],
        )
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context())
        assert trip is trip0 and info["fallback"] == "out_and_back"
        assert info["overlap_pct"] == 100.0 and info["refused"]["through"] == 1
        assert info["drive_ask"]["result"] == "no_route"

    def test_a_second_answer_that_still_rides_a_drive_is_not_kept(self, monkeypatch) -> None:
        LoopWorld(
            monkeypatch,
            {
                **readings(),
                ("out", "D"): drive_back([(20, 24)]),
                ("out", "D2"): drive_back([(5, 9)]),
            },
            [("D", 4.0), *[self.refused()] * 5, ("D2", 4.0)],
        )
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context())
        assert trip is trip0 and info["fallback"] == "out_and_back"
        assert info["drive_ask"]["result"] == "through" and info["drive_ask"]["through_m"] == 500.0
        assert info["refused"]["through"] == 2 and info["tried"] == 7

    def test_a_way_back_that_shares_more_does_not_buy_a_drive(self, monkeypatch) -> None:
        """Where the drive would only retrace less, the way back without it stays: both share
        more than LOOP_OVERLAP_OK, and the drive is not ridden for less retrace."""
        own = loop_read(OUT, OUT[:20] + list(range(301, 321)))  # 50%, the router's own
        drive = drive_back([(30, 34)])
        drive.pieces[len(OUT) : len(OUT) + 16] = own.pieces[len(OUT) : len(OUT) + 16]  # 40%
        LoopWorld(
            monkeypatch,
            {("out", "same"): own, ("out",): loop_read(OUT, []), ("out", "D"): drive},
            [("D", 4.0), *[self.refused()] * 4],
        )
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context())
        assert trip is trip0 and info["overlap_pct"] == 50.0
        assert info["refused"]["through"] == 1 and info["drive_ask"]["result"] == "no_route"

    def test_the_second_ask_is_held_to_the_late_deadline(self, monkeypatch) -> None:
        world = LoopWorld(
            monkeypatch,
            {**readings(C=list(range(201, 241))), ("out", "D"): drive_back([(20, 24)])},
            [("D", 4.0), *[self.refused()] * 5, ("C", 4.2)],
        )
        monkeypatch.setattr(
            refine, "late_deadline", lambda ctx: routing.Deadline(routing.clock() + 1.0, 1.0)
        )
        skipped: list = []
        monkeypatch.setattr(routing, "_skipped_for_time", lambda: skipped.append(1))
        trip0 = two_leg_trip()
        trip, info = refine.make_loop(trip0, loop_context())
        assert len(world.requests) == 6 and info["drive_ask"]["result"] == "time"
        # The drive is not kept for want of time: the router's own way back stays.
        assert trip is trip0 and skipped == [1]


def short_trip() -> dict:
    return {
        "legs": [
            {"shape": "out", "summary": {"length": 0.6}},
            {"shape": "same", "summary": {"length": 0.6}},
        ],
        "summary": {"length": 1.2, "time": 100.0, "cost": 100.0},
    }


def short_context() -> refine.Context:
    ctx = loop_context()
    end = BASE[0] + 0.006
    ctx.points = [[BASE[0], BASE[1]], [end, BASE[1]], [BASE[0], BASE[1]]]
    for location, lon in zip(ctx.request["locations"], (BASE[0], end, BASE[0]), strict=True):
        location["lon"] = lon
    return ctx


def short_readings(**backs) -> dict:
    out = {
        ("out", "same"): loop_read(SHORT, list(reversed(SHORT))),
        ("out",): loop_read(SHORT, []),
    }
    for name, ways in backs.items():
        out[("out", name)] = loop_read(SHORT, ways)
    return out


class TestAShortWayOut:
    """Route fitness review 2026-12-10 (04, finding 4): a way out under 1,000 m had nothing
    excluded (500 m kept clear at each end), so a trailhead loop was the out-and-back: Cosca
    Regional Park, 1.0 mi, 100% shared."""

    @pytest.fixture(autouse=True)
    def in_turn(self, settings, monkeypatch) -> None:
        settings.ROUTER_PARALLEL_CALLS = 1
        # The fakes' shapes are names, not lines.
        monkeypatch.setattr(refine, "_doubles_back", lambda trip: False)

    def test_the_middle_of_a_short_way_out_is_excluded(self, monkeypatch) -> None:
        world = LoopWorld(monkeypatch, short_readings(R1=list(range(101, 108))), [("R1", 0.7)])
        trip, info = refine.make_loop(short_trip(), short_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "R1"]
        assert info["fallback"] is None and info["overlap_pct"] == 0.0
        along = [(lon - BASE[0]) / 1e-3 * 100.0 for lon, _lat in world.excluded(0)]
        # A fifth of the way out is kept clear at each end, not 500 m.
        assert along and 100.0 <= min(along) and max(along) <= 500.0

    def test_a_long_way_out_keeps_the_clearance_it_had(self) -> None:
        assert min(refine.ENDPOINT_CLEARANCE_M, refine.LOOP_CLEARANCE_SHARE * 4000.0) == 500.0

    def test_where_excluding_finds_nothing_the_triangles_are_asked(self, monkeypatch) -> None:
        # Every exclusion ask comes back the way out; the first triangle's corner finds a loop.
        asks = len({frozenset(range(0, 4, step)) for step in refine.LOOP_THINNING})
        world = LoopWorld(
            monkeypatch,
            short_readings(T=list(range(101, 110))),
            [("same", 0.6)] * asks + [("T", 0.9)],
        )
        trip, info = refine.make_loop(short_trip(), short_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "T"]
        assert info["fallback"] is None and info["overlap_pct"] == 0.0
        # The triangle's ask: the way back through one point off the line, nothing excluded.
        through = [r for r in world.requests if len(r["locations"]) == 3]
        assert len(through) >= 1 and "exclude_locations" not in through[0]
        corner = through[0]["locations"][1]
        assert corner["type"] == "through" and abs(corner["lat"] - BASE[1]) > 0.003

    def test_a_way_out_read_as_nothing_is_not_a_loop_found(self, monkeypatch) -> None:
        # Residual C-2: the way out traced with no length, so the way back "shared 0%" of it
        # and the out-and-back was answered as a loop, nothing asked.
        unread = {
            ("out", "same"): loop_read([], list(reversed(SHORT))),
            ("out",): loop_read([], []),
        }
        world = LoopWorld(monkeypatch, unread, [])
        trip, info = refine.make_loop(short_trip(), short_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "same"]
        assert info["fallback"] == "untraceable" and world.requests == []

    def test_a_spur_to_the_corner_and_back_is_not_a_loop(self, monkeypatch) -> None:
        monkeypatch.setattr(refine, "_doubles_back", lambda trip: True)
        LoopWorld(
            monkeypatch,
            short_readings(T=list(range(101, 110))),
            [("same", 0.6)] * 8,
        )
        trip0 = short_trip()
        trip, info = refine.make_loop(trip0, short_context())
        assert trip is trip0 and info["fallback"] == "out_and_back"
        assert info["refused"].get("spur", 0) >= 1

    def test_the_corners_make_bike_loops_triangle_on_the_leg(self) -> None:
        a, b = {"lon": -76.9147, "lat": 38.7373}, {"lon": -76.9188, "lat": 38.7333}
        corners = refine._triangle_corners(a, b)
        assert len(corners) == 2 and corners[0] != corners[1]
        side = routing.haversine(
            routing.Point(a["lon"], a["lat"]), routing.Point(b["lon"], b["lat"])
        )
        for corner in corners:
            for end in (a, b):
                away = routing.haversine(
                    routing.Point(*corner), routing.Point(end["lon"], end["lat"])
                )
                assert away == pytest.approx(side, rel=0.01)
        assert refine._triangle_corners(a, a) == []


def test_a_way_back_that_doubles_over_itself_is_a_spur() -> None:
    from core import dedodge

    there = [(BASE[0] + i * 1e-3, BASE[1]) for i in range(6)]
    spur = {"legs": [{"shape": dedodge.encode_polyline6(there + there[-2::-1])}]}
    through = {"legs": [{"shape": dedodge.encode_polyline6(there)}]}
    assert refine._doubles_back(spur) and not refine._doubles_back(through)


class SlowLoopWorld(LoopWorld):
    """LoopWorld whose every ask takes a moment, counting how many are in flight at once."""

    def __init__(self, monkeypatch, readings: dict, backs: list, delay: float = 0.05) -> None:
        super().__init__(monkeypatch, readings, backs)
        self.delay = delay
        self.lock = threading.Lock()
        self.flying = 0
        self.most = 0
        self.alone: list[bool] = []
        self.traced: list[str] = []
        monkeypatch.setattr(routing, "trace_leg", self.trace_leg)

    def trace_leg(self, variant, costing, shape, deadline, length_m=None):
        # A trace is a router call too: it takes its moment, within the reader's deadline.
        with self.lock:
            self.flying += 1
            self.most = max(self.most, self.flying)
            self.traced.append(shape)
        try:
            time.sleep(max(0.0, min(self.delay, deadline.at - routing.clock())))
            if routing.clock() >= deadline.at:
                raise routing.DeadlineExceeded
            return {"shape": shape}
        finally:
            with self.lock:
                self.flying -= 1

    def analyse(self, trip, ctx, deadline, with_events=True):
        key = tuple(leg["shape"] for leg in trip["legs"])
        if key not in self.readings and len(key) == 1:
            # The way back alone, as the real `analyse` reads it: no junctions without events.
            self.alone.append(with_events)
            read = loop_read([], [1])
            return read if with_events else dataclasses.replace(read, events=None)
        return self.readings[key]

    def call(self, variant, endpoint, payload, deadline):
        with self.lock:
            self.flying += 1
            self.most = max(self.most, self.flying)
        try:
            time.sleep(self.delay)
            with self.lock:
                return super().call(variant, endpoint, payload, deadline)
        finally:
            with self.lock:
                self.flying -= 1


class TestWaysBackTogether:
    """Audit round 2, S24: the four ways back are asked together on the pool, as `_wide`
    asks its routes, and each is read alone without its junctions."""

    def test_the_ways_back_are_asked_together_within_the_pools_bound(
        self, monkeypatch, settings
    ) -> None:
        settings.ROUTER_PARALLEL_CALLS = 3
        world = SlowLoopWorld(
            monkeypatch, readings(R1=[1, 2] + list(range(101, 139))), [("R1", 4.2)] * 4
        )
        trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["out", "R1"]
        assert info["tried"] == 4 and len(world.requests) == 4
        assert world.most == 3, "asked together, never past the pool's bound"

    def test_a_way_back_read_without_its_junctions_is_still_taken(
        self, monkeypatch, settings
    ) -> None:
        # The gate is that the way back could be read at all: with it still on its junctions
        # every way back would be passed over and the loop left an out-and-back.
        settings.ROUTER_PARALLEL_CALLS = 3
        world = SlowLoopWorld(
            monkeypatch, readings(R1=[1, 2] + list(range(101, 139))), [("R1", 4.2)] * 4
        )
        trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert world.alone == [False] * 4
        assert info["fallback"] is None and [leg["shape"] for leg in trip["legs"]] == ["out", "R1"]

    def test_in_turn_on_a_pool_of_one(self, monkeypatch, settings) -> None:
        settings.ROUTER_PARALLEL_CALLS = 1
        world = SlowLoopWorld(
            monkeypatch, readings(R1=[1, 2] + list(range(101, 139))), [("R1", 4.2)] * 4
        )
        _trip, info = refine.make_loop(two_leg_trip(), loop_context())
        assert info["tried"] == 4 and world.most == 1

    def test_asks_not_read_once_the_time_is_gone_are_cancelled(self, monkeypatch, settings) -> None:
        # Review of S24: no call is left without a reader, neither an ask nor its trace.
        settings.ROUTER_PARALLEL_CALLS = 3
        world = SlowLoopWorld(
            monkeypatch, readings(R1=[1, 2] + list(range(101, 139))), [("R1", 4.2)] * 4
        )
        asked: list = []
        real = refine._ask_ways_back

        def ask(*args):
            asking = real(*args)
            asked.extend(asking)
            # The time runs out after the asks, while three are running and one is queued:
            # none is read.
            ends = time.monotonic() + 5
            while world.flying < 3 and time.monotonic() < ends:
                time.sleep(0.001)
            monkeypatch.setattr(routing, "clock", lambda: 1e12)
            return asking

        monkeypatch.setattr(refine, "_ask_ways_back", ask)
        trip0 = two_leg_trip()
        ctx = loop_context()
        trip, info = refine.make_loop(trip0, ctx)
        # Hunt 2, P2-3: no way back was read, so the loop says `time`, not "out_and_back"
        # (it said "out_and_back" before, and was kept in the cache for the day).
        assert trip is trip0 and info["tried"] == 0 and info["fallback"] == "time"
        assert len(asked) == 4 and asked[3].cancelled(), "the one still queued is never sent"
        assert not any(isinstance(v, Future) for v in ctx.traces.values())
        wait(asked, timeout=5)
        assert world.traced == [], "an ask that answers once abandoned goes no further"
        assert len(world.requests) == 3 and all(f.done() for f in asked)
        assert not any(isinstance(v, Future) for v in ctx.traces.values())

    def test_a_slow_router_finds_the_loop_on_the_pool_as_in_turn(
        self, monkeypatch, settings
    ) -> None:
        # Review of S24: the answers read as each comes in, one already in hand not held to a
        # whole round. With every way back waited for and then each gated on a round, a slow
        # router left the pool's run the out-and-back where asking in turn found the loop.
        # Audit round 3, R5: the runs are compared by the loop each found, not by how many
        # ways back each read. The pool's answers all land at about the same moment, so
        # whether a second is read before the round gate falls on a few milliseconds: the
        # count was the machine's timing, not the product's.
        monkeypatch.setattr(refine, "LOOP_BUDGET_S", 1.4)
        monkeypatch.setattr(refine, "REFINE_ROUND_MIN_S", 0.5)
        found = {}
        for pool in (1, 3):
            settings.ROUTER_PARALLEL_CALLS = pool
            world = SlowLoopWorld(
                monkeypatch,
                readings(R1=[1, 2] + list(range(101, 139))),
                [("R1", 4.2)] * 4,
                delay=0.45,
            )
            trip, info = refine.make_loop(two_leg_trip(), loop_context())
            assert info["fallback"] is None, (pool, info)
            assert info["tried"] >= 1, (pool, info)
            assert world.most <= pool
            found[pool] = (
                [leg["shape"] for leg in trip["legs"]],
                {key: info[key] for key in ("excluded", "shared_m", "return_m", "overlap_pct")},
            )
        assert found[1][0] == ["out", "R1"]
        assert found[3] == found[1], "the pool finds the loop asking in turn finds"

    def test_each_way_back_is_read_with_the_trace_it_brought(self, monkeypatch, settings) -> None:
        settings.ROUTER_PARALLEL_CALLS = 3
        world = SlowLoopWorld(
            monkeypatch,
            readings(**{f"R{n}": [1, 2] + list(range(101, 139)) for n in (1, 2, 3, 4)}),
            [("R1", 4.2), ("R2", 4.2), ("R3", 4.2), ("R4", 4.2)],
        )
        ctx = loop_context()
        refine.make_loop(two_leg_trip(), ctx)
        assert sorted(world.traced) == ["R1", "R2", "R3", "R4"]
        kept = [v for v in ctx.traces.values() if isinstance(v, dict) and "shape" in v]
        assert sorted(v["shape"] for v in kept) == ["R1", "R2", "R3", "R4"]


# --- The plan's rules -----------------------------------------------------------------

A = [-77.0, 38.9]
B = [-76.95, 38.92]
C = [-76.9, 38.9]


class TestThePlansRules:
    def test_a_ride_that_ends_where_it_starts_is_a_loop(self) -> None:
        assert routing.is_round_trip([A, B, A])
        assert routing.is_round_trip([A, B, C, [A[0] + 1e-4, A[1]]])
        assert not routing.is_round_trip([A, B, [A[0] + 1e-2, A[1]]])
        assert not routing.is_round_trip([A, A]), "a place between is needed"
        assert routing.loop_wanted([A, B, A], False, "trailmaxxing")

    def test_a_point_to_point_ride_is_not_a_loop_until_asked(self) -> None:
        assert not routing.loop_wanted([A, B], False, "trailmaxxing")
        assert routing.loop_wanted([A, B], True, "trailmaxxing")
        assert not routing.loop_wanted([A], True, "trailmaxxing")

    def test_a_mass_ride_is_never_made_one(self) -> None:
        assert not routing.loop_wanted([A, B], True, "mass-ride")
        assert not routing.loop_wanted([A, B, A], False, "mass-ride")

    def test_the_points_of_a_loop_end_at_the_start(self) -> None:
        assert routing.loop_points([A, B], True) == [A, B, A]
        assert routing.loop_points([A, B, C], True) == [A, B, C, A]
        assert routing.loop_points([A, B, A], True) == [A, B, A]
        assert routing.loop_points([A, B], False) == [A, B]

    def test_the_stats_come_from_the_traced_pieces(self) -> None:
        pieces = pieces_of([1, 2, 3, 4, 3, 9, 8, 1])
        stats = routing.loop_stats(pieces, [(0, 4), (4, 8)])
        assert stats == {"shared_m": 200.0, "return_m": 400.0, "overlap_pct": 50.0}

    def test_an_untraced_way_back_has_no_stats(self) -> None:
        assert routing.loop_stats([], [(0, 4), 1500.0]) is None
        assert routing.loop_stats([], [(0, 4)]) is None


def test_a_dials_loop_defaults_off() -> None:
    assert routing.Dials().loop is False
    # Appended, so earlier positional uses are unchanged; a re-route's heading came after it,
    # then its keep-going-ahead flag (v0.10.1), then Mass Ride's ride size (v0.15.0), with
    # the re-route's fixed heading (#1061) and the graph a plan routes on after them.
    # Plan's out and back (2026-11-13) after those, then the ice level (v0.36.0), then the
    # points Fast's candidate is asked off its long sidewalk by (#1639), then the stretch of the
    # planned line a ride's re-route left (2026-12-16), then the signal it may turn round at, then
    # "Avoid ferries" and whether its boats' seasons are checked (2027-01-02).
    assert [f.name for f in dataclasses.fields(routing.Dials)][-12:] == [
        "heading",
        "fix_heading",
        "ahead_only",
        "ride_size",
        "graph",
        "out_and_back",
        "ice",
        "exclude_points",
        "left",
        "turn_at",
        "avoid_ferries",
        "ferry_seasons",
    ]
    assert routing.Dials().out_and_back is False
    assert routing.Dials().exclude_points == ()


def test_the_overlap_threshold_is_below_the_search_alternates_overlap() -> None:
    # A loop's way back and a candidate's overlap are different things, both documented.
    assert refine.LOOP_OVERLAP_OK < refine.ALT_OVERLAP
    assert presets.PRESETS["mass-ride"].name == "mass-ride"


# --- Fewer repeats (the owner, 2026-10-18) --------------------------------------------


def legs_read(*legs: list[int], tiers: str | None = None) -> refine.Analysis:
    """A plan's reading over these legs, each a list of ways, 100 m a piece."""
    ways = [w for leg in legs for w in leg]
    read = loop_read(ways, [], tiers)
    edges, along = [], 0.0
    for leg in legs[:-1]:
        along += 100.0 * len(leg)
        edges.append(along)
    read.via_m = edges
    return read


A_LEG = list(range(1, 21))  # 2 km
B_LEG = list(range(21, 41))


class TestRepeats:
    def test_a_leg_on_an_earlier_leg_s_ways_repeats_them(self) -> None:
        read = legs_read(A_LEG, B_LEG, [50, *A_LEG[5:15], 51])
        assert refine.repeated_by_leg(read) == [0.0, 0.0, 1000.0]

    def test_another_part_of_an_earlier_leg_s_way_is_no_repeat(self) -> None:
        # M4-2: legs on different parts of one long trail way (100) repeat nothing.
        read = legs_read(A_LEG, B_LEG, list(range(60, 70)))
        read.pieces = [
            *(piece_at(i, 100) for i in range(20)),
            *(piece_at(i, 21 + i) for i in range(20, 40)),
            *(piece_at(i, 100) for i in range(40, 50)),
        ]
        assert refine.repeated_by_leg(read) == [0.0, 0.0, 0.0]

    def test_the_ends_of_a_leg_are_how_a_stop_is_reached(self) -> None:
        # Out along 20 and back along it: the stop's spur is not a repeat.
        read = legs_read(A_LEG, [20, *B_LEG])
        assert refine.repeated_by_leg(read) == [0.0, 0.0]

    def test_a_repeat_may_buy_half_its_length_of_equally_calm_riding(self) -> None:
        ctx = context(rate=10.0, maxcalm=True)
        repeats = legs_read(A_LEG, B_LEG, A_LEG)  # 2 km ridden twice
        assert sum(refine.repeated_by_leg(repeats)) == 1800.0
        fresh = legs_read(A_LEG, B_LEG, list(range(100, 128)))  # 2.8 km, nothing repeated
        assert refine.fewer_repeats_better(fresh, repeats, ctx)
        longer = legs_read(A_LEG, B_LEG, list(range(100, 130)))  # 3 km: 1 km more for 0.9
        assert not refine.fewer_repeats_better(longer, repeats, ctx)

    def test_a_repeat_never_buys_busier_riding(self) -> None:
        ctx = context(rate=10.0, maxcalm=True)
        repeats = legs_read(A_LEG, B_LEG, A_LEG)
        fresh = list(range(100, 120))
        assert refine.fewer_repeats_better(legs_read(A_LEG, B_LEG, fresh), repeats, ctx)
        lts4 = legs_read(A_LEG, B_LEG, fresh, tiers="1" * 40 + "4" + "1" * 19)
        assert not refine.fewer_repeats_better(lts4, repeats, ctx)
        lts3 = legs_read(A_LEG, B_LEG, fresh, tiers="1" * 40 + "3" + "1" * 19)
        assert not refine.fewer_repeats_better(lts3, repeats, ctx)

    def test_not_even_a_few_metres_of_lts4(self) -> None:
        ctx = context(rate=10.0, maxcalm=True)
        repeats = legs_read(A_LEG, B_LEG, A_LEG)
        fresh = legs_read(A_LEG, B_LEG, list(range(100, 120)))
        fresh.lts4_m = 10.0  # inside the ranking's 15 m tie step, past the hold's 1 m
        assert not refine.fewer_repeats_better(fresh, repeats, ctx)

    def test_the_numbers_are_the_documented_ones(self) -> None:
        assert refine.REPEAT_WEIGHT == 0.5
        assert refine.REPEAT_STOP_M == 100.0


def three_leg_trip(last: str = "again") -> dict:
    summary = {"length": 2.0, "time": 100.0, "cost": 100.0}
    return {
        "legs": [
            {"shape": "a", "summary": dict(summary)},
            {"shape": "b", "summary": dict(summary)},
            {"shape": last, "summary": dict(summary)},
        ],
        "summary": {"length": 6.0, "time": 300.0, "cost": 300.0},
    }


def three_leg_context(group: bool = False) -> refine.Context:
    ctx = context(rate=10.0, maxcalm=True, group=group)
    ctx.request = {
        "locations": [
            {"lon": BASE[0] + i * 0.02, "lat": BASE[1], "type": "break"} for i in range(4)
        ],
        "costing": "bicycle",
    }
    return ctx


def three_leg_readings(**lasts) -> dict:
    out = {("a", "b", "again"): legs_read(A_LEG, B_LEG, A_LEG)}
    for name, ways in lasts.items():
        out[("a", "b", name)] = legs_read(A_LEG, B_LEG, ways)
    return out


class TestFewerRepeats:
    def test_a_leg_that_repeats_is_asked_again_and_a_fresh_way_kept(self, monkeypatch) -> None:
        world = LoopWorld(monkeypatch, three_leg_readings(R1=list(range(100, 124))), [("R1", 2.4)])
        trip, info = refine.fewer_repeats(three_leg_trip(), three_leg_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["a", "b", "R1"]
        assert info["changed"] == 1 and info["was_m"] == 1800.0 and info["repeated_m"] == 0.0
        assert world.excluded(0), "the repeated stretch is excluded"
        locations = world.requests[0]["locations"]
        assert [loc["lon"] for loc in locations] == pytest.approx([BASE[0] + 0.04, BASE[0] + 0.06])

    def test_a_reading_that_runs_out_of_time_keeps_the_route_in_hand(self, monkeypatch) -> None:
        world = LoopWorld(monkeypatch, three_leg_readings(R1=list(range(100, 124))), [("R1", 2.4)])
        monkeypatch.setattr(refine, "analyse", late_reading(world, ("a", "b", "R1")))
        trip, info = refine.fewer_repeats(three_leg_trip(), three_leg_context())
        assert trip == three_leg_trip() and info["changed"] == 0
        assert info["repeated_m"] == info["was_m"] == 1800.0

    def test_a_busier_way_is_not_taken(self, monkeypatch) -> None:
        busy = legs_read(A_LEG, B_LEG, list(range(100, 120)), tiers="1" * 40 + "4" * 20)
        readings_ = three_leg_readings()
        readings_[("a", "b", "busy")] = busy
        LoopWorld(monkeypatch, readings_, [("busy", 2.0), ("busy", 2.0)])
        trip, info = refine.fewer_repeats(three_leg_trip(), three_leg_context())
        assert [leg["shape"] for leg in trip["legs"]] == ["a", "b", "again"]
        assert info["changed"] == 0 and info["tried"] == len(refine.REPEAT_THINNING)

    def test_a_mass_ride_keeps_its_route(self, monkeypatch) -> None:
        world = LoopWorld(monkeypatch, three_leg_readings(), [])
        trip, info = refine.fewer_repeats(three_leg_trip(), three_leg_context(group=True))
        assert trip == three_leg_trip() and info["tried"] == 0 and not world.requests

    def test_a_plan_without_repeats_asks_nothing(self, monkeypatch) -> None:
        readings_ = {("a", "b", "fresh"): legs_read(A_LEG, B_LEG, list(range(100, 120)))}
        world = LoopWorld(monkeypatch, readings_, [])
        _trip, info = refine.fewer_repeats(three_leg_trip("fresh"), three_leg_context())
        assert info["tried"] == 0 and not world.requests

    def test_a_loop_s_way_back_is_left_to_make_loop(self, monkeypatch) -> None:
        world = LoopWorld(monkeypatch, three_leg_readings(), [])
        ctx = three_leg_context()
        ctx.loop_overlap = 0.9
        _trip, info = refine.fewer_repeats(three_leg_trip(), ctx)
        assert info["tried"] == 0 and not world.requests


class TestATraceWithNoLength:
    """Residual C-2 (2026-12-10, Cosca Regional Park): the way out of a 1.1 mi (1.75 km)
    trailhead loop was traced with no length, so half the ride had no stress, no time at
    trail speed and no way out for the loop search to leave."""

    LINE = [(BASE[0] + i * 1e-3, BASE[1]) for i in range(4)]

    def trace(self, length_km: float) -> dict:
        from core import dedodge

        return {
            "shape": dedodge.encode_polyline6(self.LINE),
            "edges": [
                {"way_id": 7, "length": length_km, "begin_shape_index": 0, "end_shape_index": 3}
            ],
        }

    def test_an_edge_sent_without_a_length_takes_its_lines(self) -> None:
        trace = self.trace(0.0)
        ground = routing._shape_length_m(trace["shape"])
        assert routing._mend_trace(trace) == pytest.approx(ground)
        assert sum(p.metres for p in routing.pieces_of_trace(trace)) == pytest.approx(ground)
        # An edge with its length keeps it.
        assert routing._mend_trace(self.trace(0.25)) == pytest.approx(250.0)

    def test_a_match_with_no_length_is_passed_over_for_the_next(self, monkeypatch) -> None:
        asked: list[str] = []
        answers = [{"edges": []}, self.trace(0.25)]

        def call(variant, endpoint, payload, deadline):
            asked.append(payload["shape_match"])
            return answers.pop(0)

        monkeypatch.setattr(routing, "_call", call)
        deadline = routing.Deadline(routing.clock() + 5.0, 5.0)
        trace = routing.trace_leg("mtb", {}, "shape", deadline, 250.0)
        assert asked == ["edge_walk", "map_snap"] and trace["edges"][0]["length"] == 0.25

    def test_a_leg_no_match_gives_a_length_is_not_traced(self, monkeypatch) -> None:
        monkeypatch.setattr(routing, "_call", lambda *a: {"edges": []})
        deadline = routing.Deadline(routing.clock() + 5.0, 5.0)
        assert routing.trace_leg("mtb", {}, "shape", deadline, 250.0) is None
        # A leg of no length has a trace of none.
        assert routing.trace_leg("mtb", {}, "shape", deadline, 0.0) == {"edges": []}
