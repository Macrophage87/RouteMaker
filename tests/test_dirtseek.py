"""The dirt seek (`core.dirtseek`): Gravel looking for gravel and Mountain Bike for trail
(the route-fitness review of 2026-12-10, 04-1 and 04-5). Which runs near the line are worth
asking the router for, which are already ridden, Gravel's choice, and the table's query.

The geometry is pure: the ways are made here, and the router is a stand-in (`ask`). The
plan's own use of it is in tests/test_route_dials.py (`TestDirtSeek`).
"""

from __future__ import annotations

import math

import pytest

from core import dirtseek as ds
from core import hillseek, segment_info

START = (-77.0, 38.9)
# 0.1 degrees east: about 8.7 km.
END = (-76.9, 38.9)
KX = 111_320.0 * math.cos(math.radians(38.9))
KY = 110_540.0
SPAN = 0.1 * KX


def way(from_m: float, to_m: float, north_m: float = 0.0, step_m: float = 100.0) -> list:
    """A straight way along the parallel `north_m` north of the line, from `from_m` to `to_m`
    east of START, a vertex every `step_m`."""
    n = max(1, round(abs(to_m - from_m) / step_m))
    lat = START[1] + north_m / KY
    return [(START[0] + (from_m + (to_m - from_m) * i / n) / KX, lat) for i in range(n + 1)]


def east_m(point) -> float:
    return (point[0] - START[0]) * KX


class TestRuns:
    def test_a_run_goes_from_the_point_nearest_the_start_to_the_one_nearest_the_end(self):
        # A towpath in two pieces that join, 500 m north of the line.
        (run,) = ds.runs([way(4000, 6000, 500), way(2000, 4000, 500)], START, END, 1.25 * SPAN)
        assert run.length_m == pytest.approx(4000, rel=0.01)
        assert east_m(run.foot) == pytest.approx(2000, abs=5)
        assert east_m(run.summit) == pytest.approx(6000, abs=5)

    def test_the_longest_run_is_first_and_a_scrap_is_left_out(self):
        long = way(1000, 5000, 300)
        short = way(6000, 7000, -300)
        scrap = way(7500, 7500 + ds.MIN_RUN_M - 50, 300)
        runs = ds.runs([short, scrap, long], START, END, 1.25 * SPAN)
        assert [round(r.length_m, -2) for r in runs] == [4000, 1000]

    def test_a_run_too_far_off_the_line_for_the_budget_is_left_out(self):
        far = way(3000, 6000, 4000)
        assert ds.runs([far], START, END, 1.25 * SPAN) == []
        assert len(ds.runs([far], START, END, 2.0 * SPAN)) == 1

    # A trail system both points are inside (residual C-3): a direct trail from A (1 km east)
    # to B (2 km east), and a loop trail round by the north between the same two junctions.
    def system(self, north_m: float = 600.0) -> list:
        up = [way(1000, 1000, 0)[0], way(1000, 1000, north_m)[0]]
        down = [way(2000, 2000, north_m)[0], way(2000, 2000, 0)[0]]
        return [way(1000, 2000, 0), up, way(1000, 2000, north_m), down]

    def test_a_trail_system_also_gives_the_long_way_round_inside_the_budget(self):
        a, b = way(1000, 1000)[0], way(2000, 2000)[0]
        long, short = ds.runs(self.system(), a, b, 3000)
        assert short.length_m == pytest.approx(1000, rel=0.01)
        assert long.length_m == pytest.approx(2200, rel=0.01)
        assert long.foot == short.foot and long.summit == short.summit
        north = [(p[1] - START[1]) * KY for p in long.line]
        assert max(north) == pytest.approx(600, abs=5)
        # Not past the budget: a bigger loop than it allows is not proposed.
        assert [r.id.endswith(":long") for r in ds.runs(self.system(), a, b, 2000)] == [False]

    def test_a_spur_ridden_out_and_back_is_no_long_way(self):
        a, b = way(1000, 1000)[0], way(2000, 2000)[0]
        spur = [way(1500, 1500, 0)[0], way(1500, 1500, 300)[0], way(1500, 1500, 600)[0]]
        (only,) = ds.runs([way(1000, 2000, 0), spur], a, b, 5000)
        assert only.length_m == pytest.approx(1000, rel=0.01)

    def test_the_long_way_is_asked_for_where_the_router_rides_the_short_one(self):
        a, b = way(1000, 1000)[0], way(2000, 2000)[0]
        calls: list = []

        def ask(vias):
            calls.append(vias)
            return {"legs": [{}]}

        out = ds.seek(self.system(), a, b, 3000, [way(1000, 2000, 0)], ask, lambda: 60.0)
        assert out.info() == {
            "near": 2, "asked": 1, "found": 1, "limited": None, "dropped": {"ridden": 1},
        }  # fmt: skip
        # Through the loop round by the north, not the direct trail.
        assert min((p[1] - START[1]) * KY for p in calls[0]) > 300
        # Not ridden by the router, both are asked for.
        calls.clear()
        out = ds.seek(self.system(), a, b, 3000, [], ask, lambda: 60.0)
        assert out.info()["asked"] == 2 and len(calls) == 2

    def test_mountain_bike_does_not_ask_for_the_long_way_its_ranking_cannot_keep(self):
        """Round 4 (all-types retest of 2026-12-10): 1,200 m more trail for 1,200 m more
        route. Gravel's choice keeps a metre of gravel for a metre (above); Mountain Bike's
        counts a trail metre for 0.6 of one at the most, so the call would buy nothing. The
        trail it adds is what the loop is longer than the direct trail the router rides."""
        a, b = way(1000, 1000)[0], way(2000, 2000)[0]
        calls: list = []
        out = ds.seek(
            self.system(), a, b, 3000, [way(1000, 2000, 0)], calls.append, lambda: 60.0,
            kind=ds.TRAIL,
        )  # fmt: skip
        assert calls == []
        assert out.info()["dropped"] == {"ridden": 1, "not_worth": 1}

    # Round 3 review 2026-12-10, C 1: 27 router calls, 3 routes kept.
    def test_the_long_way_leaves_room_in_the_budget(self):
        """Not the longest ride the budget allows: the estimate is straight lines, and a
        run sized to all of it came back over the budget."""
        a, b = way(1000, 1000)[0], way(2000, 2000)[0]
        # The loop round by the north is 2,200 m; the short way 1,000 m. A budget of 2,300 m
        # allows it, with 100 m to spare: too little room, so only the short way is given.
        assert [r.id.endswith(":long") for r in ds.runs(self.system(), a, b, 2300)] == [False]
        room = 1000 + (2200 - 1000) / ds.LONG_WAY_SHARE
        assert len(ds.runs(self.system(), a, b, room + 1)) == 2

    def test_a_run_is_sized_at_the_plans_own_circuity(self):
        """The ways to and from a run at 1.2 times their straight lines, where the plan's
        own route runs 1.9 times its own: a run that fits the first is over the budget."""
        towpath = [way(2000, 6000, 800)]
        budget = 1.25 * 1.9 * SPAN
        assert len(ds.runs(towpath, START, END, budget)) == 1
        assert len(ds.runs(towpath, START, END, budget, circuity=1.9)) == 1
        # On a tighter budget the grid's figure still lets it through, the plan's does not.
        tight = 1.25 * 1.2 * SPAN
        assert len(ds.runs(towpath, START, END, tight)) == 1
        assert ds.runs(towpath, START, END, tight, circuity=1.9) == []

    def test_the_plans_circuity_is_its_route_over_the_straight_line_never_under_the_grids(self):
        assert ds.plan_circuity(1.9 * SPAN, SPAN) == pytest.approx(1.9)
        assert ds.plan_circuity(1.05 * SPAN, SPAN) == hillseek.CIRCUITY
        assert ds.plan_circuity(5000.0, 0.0) == hillseek.CIRCUITY

    def test_ways_out_and_on_that_share_a_stretch_are_no_long_way(self):
        net = ds.Network([way(0, 300, 0, 100.0)], ds.Plane(START, END))
        nodes = sorted(net.adj, key=lambda n: net.xy[n][0])
        assert ds._shared_m(net, nodes, nodes[::-1]) == pytest.approx(300, rel=0.01)
        assert ds._shared_m(net, nodes[:2], nodes[2:]) == 0.0

    def test_the_corridor_is_wider_for_a_bigger_budget_and_held_to_its_limits(self):
        assert ds.width_m(SPAN, 1.0 * SPAN) == ds.MIN_WIDTH_M
        assert ds.MIN_WIDTH_M < ds.width_m(SPAN, 1.5 * SPAN) < ds.width_m(SPAN, 1.9 * SPAN)
        assert ds.width_m(40_000, 80_000) == ds.MAX_WIDTH_M


class TestSeek:
    def asked(self, segments, already=(), budget=1.25 * SPAN):
        calls: list = []

        def ask(vias):
            calls.append(vias)
            return {"legs": [{}]}

        out = ds.seek(segments, START, END, budget, already, ask, lambda: 60.0)
        return out, calls

    def test_a_run_near_the_line_is_asked_for_through_its_points_in_riding_order(self):
        out, calls = self.asked([way(2000, 6000, 400)])
        assert out.info() == {"near": 1, "asked": 1, "found": 1, "limited": None}
        (vias,) = calls
        easts = [east_m(p) for p in vias]
        assert easts == sorted(easts) and 2000 < easts[0] and easts[-1] < 6000

    def test_the_through_points_are_inside_the_run_not_at_its_ends(self):
        """Round 4: a run's ends are the trail's points nearest the plan's, not where a road
        meets it; a point 25 m from an end that is no way in made the route double back. The
        4 km run in three parts, a point in the middle of each."""
        (run,) = ds.runs([way(2000, 6000, 400)], START, END, 1.25 * SPAN)
        easts = [east_m(p) for p in ds.via_points(run)]
        assert easts == pytest.approx([2667, 4000, 5333], abs=5)
        # A short run: two points, a quarter of it in from each end.
        (short,) = ds.runs([way(3000, 3600, 400, 50.0)], START, END, 1.25 * SPAN)
        assert [east_m(p) for p in ds.via_points(short)] == pytest.approx([3150, 3450], abs=5)
        # A long one: never more than the router is asked for a climb.
        (long,) = ds.runs([way(0, 8600, 100)], START, END, 1.25 * SPAN)
        assert len(ds.via_points(long)) == hillseek.MAX_VIAS

    def test_the_runs_are_asked_for_by_what_the_choice_counts_them_for_not_by_length(self):
        """Round 4: the longest runs first were the ones nearest the budget, and came back
        over it (16 asked for on eight Mountain Bike trips, 8 over the budget). A 1.5 km
        trail beside the line is asked for before a 3 km one 3 km off it, which adds more
        metres of route than its trail is counted for."""
        beside = way(1000, 2500, 200)
        far = way(4000, 7000, 3000)
        budget = 1.5 * hillseek.CIRCUITY * SPAN
        assert [round(r.length_m, -2) for r in ds.runs([beside, far], START, END, budget)] == [
            3000,
            1500,
        ]
        calls: list = []

        def ask(vias):
            calls.append(vias)
            return {"legs": [{}]}

        out = ds.seek([beside, far], START, END, budget, [], ask, lambda: 60.0, kind=ds.TRAIL)
        assert out.info() == {
            "near": 2, "asked": 1, "found": 1, "limited": None, "dropped": {"not_worth": 1},
        }  # fmt: skip
        assert all(1000 < east_m(p) < 2500 for p in calls[0])

    def test_two_runs_are_asked_for_together_where_that_is_worth_more_than_the_best_alone(self):
        first, second = way(1000, 3000, 200), way(5000, 7000, -200)
        fresh = [(run, run.length_m) for run in ds.runs([first, second], START, END, 2 * SPAN)]
        proposals, not_worth = ds.propose(fresh, START, END, 2 * SPAN, ds.CREDIT[ds.TRAIL])
        assert not_worth == 0
        assert [len(p) for p in proposals] == [2, 1, 1]
        # In riding order, and the best run alone before the pair's partner.
        assert east_m(proposals[0][0].foot) < east_m(proposals[0][1].foot)
        assert proposals[2][0] in proposals[0] and proposals[1][0] is not proposals[2][0]

    def test_a_run_is_worth_the_dirt_it_adds_less_the_metres_it_adds(self):
        (run,) = ds.runs([way(3000, 5000, 2500)], START, END, 2 * SPAN)
        # 2 km of trail 2.5 km off the line: about a mile further at the grid's circuity.
        longer = hillseek.estimate_m(START, END, (run,)) - hillseek.estimate_m(START, END, ())
        assert longer == pytest.approx(1600, abs=50)
        assert ds.gain_m((run,), [2000.0], START, END, 0.6) == pytest.approx(1200 - longer)
        # A run on the line makes the route no longer, and gains nothing for being shorter.
        (on,) = ds.runs([way(3000, 5000, 0)], START, END, 2 * SPAN)
        assert ds.gain_m((on,), [2000.0], START, END, 1.0) == pytest.approx(2000)

    def test_each_kinds_credit_is_its_own_choices(self):
        from routemaker import mtbmode

        assert ds.CREDIT[ds.GRAVEL] == 1.0 / ds.WORTH
        # A trail at the preferred level, the most a trail metre is discounted.
        assert ds.CREDIT[ds.TRAIL] == pytest.approx(1.0 - mtbmode.trail_weight(2, 2))

    def test_a_run_the_routers_own_route_rides_is_not_asked_for(self):
        out, calls = self.asked([way(2000, 6000, 10)], already=[way(0, SPAN)])
        assert out.info()["near"] == 1 and calls == []

    def test_a_run_beside_the_routers_own_route_is_not_ridden(self):
        """r7 panel 2026-12-11, Mountain Bike 2.1: within 50 m counted as ridden, so singletrack
        beside a path the router's own route rides was never asked for (Wakefield: 22 m of
        singletrack dry, 1,906 m on the ice plan of the same loop). Ridden is on the run."""
        assert ds.ON_RUN_M == 15.0
        beside = ds.runs([way(2000, 6000, 20)], START, END, 1.25 * SPAN)[0]
        assert ds.ridden_share(beside, [way(0, SPAN)]) == 0.0
        out, calls = self.asked([way(2000, 6000, 20)], already=[way(0, SPAN)])
        assert len(calls) == 1 and "ridden" not in out.info().get("dropped", {})

    def test_the_ridden_share_is_by_metres_not_by_vertices(self):
        # A run of two vertices 4 km apart, the route on its first kilometre only.
        (run,) = ds.runs([way(2000, 6000, 300, step_m=4000.0)], START, END, 1.25 * SPAN)
        route = way(0, 2000) + way(2000, 3000, 300) + way(3000, SPAN)
        assert ds.ridden_share(run, [route]) == pytest.approx(0.25, abs=0.02)
        assert ds.rides_m([run], [route]) == pytest.approx(1000, abs=80)

    def test_a_run_that_adds_little_dirt_to_the_routers_own_is_not_asked_for(self):
        """Round 3 review, C 1: no call where the most it could add is under what a route is
        kept for. Half of this 600 m run is on the router's own route."""
        own = [way(0, 2300, 400), way(2300, SPAN, 0)]
        half = [way(2000, 2600, 400, 50.0)]
        line = [p for part in own for p in part]
        out, calls = self.asked(half, already=[line])
        # `short`, apart from `ridden` (r7 panel 2026-12-11, Mountain Bike 2.4).
        assert calls == [] and out.info()["dropped"] == {"short": 1}
        # The same run with the route nowhere near it is worth the call.
        out, calls = self.asked(half)
        assert len(calls) == 1

    def test_a_route_the_router_has_none_for_is_counted(self):
        out = ds.seek(
            [way(2000, 6000, 400)], START, END, 1.25 * SPAN, [], lambda vias: None, lambda: 60.0
        )
        assert out.info() == {
            "near": 1, "asked": 1, "found": 0, "limited": None, "dropped": {"refused": 1},
        }  # fmt: skip

    def test_nothing_near_asks_nothing(self):
        out, calls = self.asked([])
        assert out.info() == {"near": 0, "asked": 0, "found": 0, "limited": None}
        assert calls == []

    def test_a_router_out_of_time_ends_the_seek(self):
        def ask(vias):
            raise hillseek.OutOfTime("slow")

        out = ds.seek([way(2000, 6000, 400)], START, END, 1.25 * SPAN, [], ask, lambda: 60.0)
        assert out.info()["limited"] == "time" and out.trips == []


class TestOverTheBudgetOrBack:
    """Residual panel 2026-12-11, Mountain Bike 1 and 2: across 12 dry plans the trail seek
    kept 3 routes and chose 0. A route over the budget was dropped, never asked again shorter;
    a loop's way back was never sought."""

    def test_a_run_cut_back_keeps_its_start_and_stops_short(self):
        (run,) = ds.runs([way(2000, 6000, 400)], START, END, 1.25 * SPAN)
        cut = ds.cut_back(run, 2500.0)
        assert cut.id == run.id + ds.CUT and cut.length_m == 2500.0
        assert cut.foot == run.foot
        assert east_m(cut.summit) == pytest.approx(east_m(run.foot) + 2500.0, abs=5)

    def test_a_cut_is_sized_from_what_came_back(self):
        """r7 panel 2026-12-11, Mountain Bike 2.2 (Schaeffer Farms: three answers over the
        budget, one of them the retry cut back by 1.5 times the overshoot)."""
        # Own route 12 km, budget 18 km; a 6 km run answered 24 km. The answer added 12 km
        # for a room of 6: half the run fits, and 0.8 of that is asked (1.5 times the 6 km
        # overshoot left nothing to ask).
        assert ds.keep_m(6000.0, 12_000.0, 18_000.0, 24_000.0) == pytest.approx(2400.0)
        # A little over: nearly all of it.
        assert ds.keep_m(5000.0, 12_000.0, 18_000.0, 18_300.0) == pytest.approx(
            0.8 * 5000.0 * 6000.0 / 6300.0
        )
        # No room at all: nothing.
        assert ds.keep_m(5000.0, 12_000.0, 12_000.0, 18_300.0) == 0.0
        assert ds.MAX_CUTS == 2

    def test_a_route_over_the_budget_is_asked_again_through_the_run_cut_back(self):
        (run,) = ds.runs([way(2000, 6000, 400)], START, END, 1.25 * SPAN)
        calls: list = []

        def ask(vias):
            calls.append(vias)
            return {"legs": [{}], "n": len(calls)}

        def usable(trip, proposal):
            # The first route is too long; the one through the cut run is not.
            return "over_budget" if trip["n"] == 1 else None

        def retry(proposal, trip, why):
            index, (asked,) = proposal
            return index, (ds.cut_back(asked, asked.length_m - 1500.0),)

        out = ds.seek(
            [way(2000, 6000, 400)], START, END, 1.25 * SPAN, [], ask, lambda: 60.0,
            usable=usable, retry=retry,
        )  # fmt: skip
        assert len(calls) == 2 and out.info()["dropped"] == {"over_budget": 1}
        assert [r.id for (r,) in out.asked_for] == [run.id + ds.CUT]
        assert max(east_m(p) for p in calls[1]) < max(east_m(p) for p in calls[0])

    def test_a_loop_seeks_its_way_back_too(self):
        out_way, back_way = way(1000, 4000, 400), way(5000, 8000, -400)
        asked: list = []

        def ask(by_leg):
            asked.append(sorted(by_leg))
            return {"legs": [{}, {}]}

        legs = [
            hillseek.Leg(0, START, END, 1.5 * SPAN),
            hillseek.Leg(1, END, START, 1.5 * SPAN),
        ]
        out = ds.seek_legs([out_way, back_way], legs, ask, lambda: 60.0, kind=ds.TRAIL)
        assert [0] in asked and [1] in asked
        assert {0, 1} <= {index for (index,) in out.legs}


class TestGravelsChoice:
    def test_the_route_with_the_larger_unpaved_share_is_kept(self):
        assert ds.choose([10_000, 11_000, 10_500], [0, 3_000, 800]) == 1

    def test_the_routers_own_stays_where_nothing_rides_more_gravel(self):
        assert ds.choose([10_000, 11_000], [2_000, 2_000 + ds.MIN_MORE_M - 1]) == 0

    def test_a_route_longer_than_the_gravel_it_finds_is_not_kept(self):
        # 2 km longer for 1.5 km more unpaved.
        assert ds.choose([10_000, 12_000], [0, 1_500]) == 0
        assert ds.choose([10_000, 12_000], [0, 2_500]) == 1


class TestTheQuery:
    COLUMNS = frozenset({"mtb_only", "mtb_level", "bike_access_reason"})

    def test_gravel_reads_calm_unpaved_ways_open_to_bikes_and_not_the_mountain_bike_class(self):
        sql, params = ds.query("live", START, END, 1000, ds.GRAVEL, 0, self.COLUMNS)
        assert "(is_unpaved IS TRUE AND stress_tier <= 2)" in sql
        assert "s.mtb_only IS NOT TRUE" in sql
        assert "override_open" in params[-2] and "bicycle_no" not in params[-2]
        assert set(params[-2]) == {
            reason for reason, (is_open, _w) in segment_info.ACCESS_WORDS.items() if is_open
        }

    def test_mountain_bike_reads_its_class_up_to_the_riders_level_unrated_as_level_2(self):
        sql, params = ds.query("live", START, END, 1000, ds.TRAIL, 3, self.COLUMNS)
        assert "s.mtb_only IS TRUE AND coalesce(s.mtb_level, %s) <= %s" in sql
        assert params[4:6] == [2, 3]

    def test_each_kind_carries_its_partial_indexs_predicate_word_for_word(self):
        # Residual C-1: read through the whole geometry index, the read timed out.
        from pipeline import schema

        columns = self.COLUMNS | {schema.CALM_RUN_COLUMN, schema.CAR_FREE_COLUMN}
        sql, _params = ds.query("live", START, END, 1000, ds.TRAIL, 3, columns)
        assert f"({schema.RIDE_INDEX_PREDICATE}) AND s.mtb_only IS TRUE" in sql
        sql, _params = ds.query("live", START, END, 1000, ds.GRAVEL, 0, columns)
        assert f"({schema.GRAVEL_INDEX_PREDICATE}) AND" in sql
        # A table from before the ride layer's columns: the class alone.
        sql, _params = ds.query("live", START, END, 1000, ds.TRAIL, 3, self.COLUMNS)
        assert schema.CALM_RUN_COLUMN not in sql

    def test_a_table_without_the_mountain_bike_class_has_no_trail_to_seek(self):
        assert ds.query("live", START, END, 1000, ds.TRAIL, 2, frozenset()) is None
        sql, _params = ds.query("live", START, END, 1000, ds.GRAVEL, 0, frozenset())
        assert "mtb_only" not in sql and "bike_access_reason" not in sql


@pytest.mark.django_db(transaction=True)
class TestTheIndexes:
    """Residual C-1: each kind's read is one a partial index serves, on the table as the
    rebuild makes it."""

    def plan(self, schema: str, kind: str) -> str:
        """The read's plan, with a sequential scan and the table's indexes that are not on its
        geometry out of the running: on the fixture's few rows a b-tree on a column the read
        filters by (segment_stress_idx) costs as little as any, and the question is which
        geometry index serves the read. Dropped inside a transaction that is rolled back."""
        from django.db import connection, transaction

        sql, params = ds.query(schema, START, END, 1000, kind, 3, segment_info.live_columns(schema))
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "SELECT i.relname FROM pg_index x JOIN pg_class i ON i.oid = x.indexrelid "
                "JOIN pg_class t ON t.oid = x.indrelid JOIN pg_am a ON a.oid = i.relam "
                "JOIN pg_namespace n ON n.oid = t.relnamespace "
                "WHERE n.nspname = %s AND t.relname = 'segment' AND a.amname <> 'gist' "
                "AND NOT x.indisprimary AND NOT x.indisunique",
                [schema],
            )
            for (name,) in cursor.fetchall():
                cursor.execute(f'DROP INDEX "{schema}"."{name}"')
            cursor.execute("SET LOCAL enable_seqscan = off")
            cursor.execute("EXPLAIN " + sql, params)
            plan = "\n".join(row[0] for row in cursor.fetchall())
            transaction.set_rollback(True)
        return plan

    def test_gravel_is_read_through_the_gravel_index(self, segment_schemas) -> None:
        assert "segment_gravel_geom_idx" in self.plan(segment_schemas[0], ds.GRAVEL)

    def test_trail_is_read_through_the_ride_layers_index(self, segment_schemas) -> None:
        assert "segment_ride_geom_idx" in self.plan(segment_schemas[0], ds.TRAIL)

    # Round 3 review 2026-12-10, C 2: without the index the read ran 2 to 2.5 s for nothing.
    def test_each_kinds_index_is_ready_on_the_table_the_rebuild_makes(self, segment_schemas):
        assert ds.index_ready(segment_schemas[0], ds.GRAVEL)
        assert ds.index_ready(segment_schemas[0], ds.TRAIL)

    def test_a_table_without_the_index_is_not_ready_and_the_answer_is_kept(
        self, segment_schemas, django_assert_num_queries
    ) -> None:
        from django.db import connection

        schema = segment_schemas[0]
        with connection.cursor() as cursor:
            cursor.execute(f"DROP INDEX {schema}.segment_gravel_geom_idx")
        assert not ds.index_ready(schema, ds.GRAVEL)
        assert ds.index_ready(schema, ds.TRAIL)
        # Asked of the catalog once a table: the next plans pay nothing for the answer.
        with django_assert_num_queries(0):
            assert not ds.index_ready(schema, ds.GRAVEL)
        # Built in place (docs/OPERATIONS.md, "The gravel index"), it is found at the next
        # read of the catalog.
        with connection.cursor() as cursor:
            cursor.execute(
                f"CREATE INDEX segment_gravel_geom_idx ON {schema}.segment USING gist (geometry) "
                "WHERE is_unpaved IS TRUE AND stress_tier <= 2"
            )
        assert not ds.index_ready(schema, ds.GRAVEL)
        ds.forget_indexes()
        assert ds.index_ready(schema, ds.GRAVEL)

    def test_an_index_of_that_name_on_another_table_does_not_count(self, segment_schemas):
        from django.db import connection

        schema = segment_schemas[0]
        with connection.cursor() as cursor:
            cursor.execute(f"DROP INDEX {schema}.segment_gravel_geom_idx")
            cursor.execute(f"CREATE TABLE {schema}.other (geometry geometry)")
            cursor.execute(
                f"CREATE INDEX segment_gravel_geom_idx ON {schema}.other USING gist (geometry)"
            )
        assert not ds.index_ready(schema, ds.GRAVEL)
