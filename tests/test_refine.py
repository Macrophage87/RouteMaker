"""The search over the router's own routes (`core.refine`): the calm detour at
the top of the stress slider (OWNER-DECISIONS 163, 164) and the avoidance of the
worst crossings (165-169), with the router and the route's reading replaced.

Valhalla's `exclude_locations` is what steers it; the tests hold what is asked of
it, what is kept, and why the search stops.
"""

from __future__ import annotations

import dataclasses
import tempfile
from concurrent.futures import Future

import pytest

from core import dedodge, parallel, presets, refine, routing, timing, trailseek
from routemaker import calm, trace_junctions
from routemaker import intersections as model
from routemaker.intersections import Control, Event, Movement

QUIET_COST = 0.5
BASE = (-77.0, 38.9)


def piece(along: float, tier: str) -> tuple:
    """A traced piece 100 m long at `along` metres: (piece, (tier, facility))."""
    point = (BASE[0] + along * 1e-5, BASE[1])
    return routing.Piece(1, point[0], point[1], 100.0), (tier, "none")


# A reading whose junctions were read and found to have nothing to say.
NO_EVENTS = ()


def analysis(
    name: str,
    tiers: str = "1" * 40,
    cost_s: float = 4000.0,
    events: list | tuple | None = NO_EVENTS,
    climb_m: float = 0.0,
    shift: int = 0,
) -> refine.Analysis:
    """A candidate read: `tiers` is one letter a 100 m piece, and `shift` moves it
    along (in pieces) so that two candidates can have busy stretches in different places."""
    pieces, classes = zip(
        *[piece((i + shift) * 100.0, tier) for i, tier in enumerate(tiers)], strict=True
    )
    stress = {"3": 1, "4": 2, "5": 3}
    return refine.Analysis(
        lts4_m=100.0 * sum(tier in "45" for tier in tiers),
        lts3_m=100.0 * tiers.count("3"),
        length_m=100.0 * len(tiers),
        cost_s=cost_s,
        exposure_m=sum(100.0 * stress.get(tier, 0) for tier in tiers),
        climb_m=climb_m,
        pieces=list(pieces),
        classes=list(classes),
        events=None if events is None else list(events),
        via_m=[],
    )


def event(m: float, cost_ft: float = 3300.0, approach=None) -> Event:
    return Event(
        m=m,
        lon=BASE[0] + m * 1e-5,
        lat=BASE[1],
        kind="crossing",
        movement=Movement.STRAIGHT,
        control=Control.NONE,
        cost_ft=cost_ft,
        severity=model.severity_of(cost_ft),
        reason="Crossing a road (LTS 4), no signal",
        crossed_tier=4,
        flagged=True,
        approach=approach if approach is not None else (BASE[0] + m * 1e-5, BASE[1] + 1e-5),
    )


def trip_of(name: str, km: float, cost: float = 0.0) -> dict:
    return {"legs": [{"shape": name}], "summary": {"length": km, "time": 100.0 * km, "cost": cost}}


def context(
    rate=0.0,
    weight=1.0,
    group=False,
    maxcalm=False,
    ceiling_m=None,
    target_m=None,
    wait_weight=1.0,
) -> refine.Context:
    return refine.Context(
        variant="standard",
        request={
            "locations": [{"lon": BASE[0], "lat": BASE[1]}],
            "costing": "bicycle",
            "alternates": 3,
            "elevation_interval": 30,
        },
        costing={"bicycle": {}},
        when="weekend",
        deadline=routing.Deadline(routing.clock() + 40, 35),
        traces={},
        points=[[BASE[0], BASE[1]], [BASE[0] + 0.04, BASE[1]]],
        roadway_only=False,
        with_facility=False,
        group=group,
        rate=rate,
        weight=weight,
        quiet_cost=QUIET_COST,
        maxcalm=maxcalm,
        ceiling_m=ceiling_m,
        target_m=target_m,
        wait_weight=wait_weight,
    )


class World:
    """The router and the reading of its routes, in one place: `routes` is what
    each request gets (a trip, or an exception), in order; `analyses` is what
    each trip's shape reads as."""

    def __init__(self, monkeypatch, analyses: dict, routes: list) -> None:
        self.analyses = analyses
        self.routes = list(routes)
        self.requests: list[dict] = []
        monkeypatch.setattr(
            refine, "analyse", lambda trip, ctx, deadline: self.analyses[trip["legs"][0]["shape"]]
        )
        monkeypatch.setattr(routing, "_call", self.call)

    def call(self, variant, endpoint, payload, deadline):
        assert endpoint == "route"
        self.requests.append(payload)
        answer = self.routes.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return {"trip": answer}

    def excluded(self, number: int) -> list[tuple[float, float]]:
        return [(p["lon"], p["lat"]) for p in self.requests[number]["exclude_locations"]]


class TestScore:
    def test_the_routers_cost_plus_the_extra_price_in_its_own_units(self) -> None:
        a = analysis("a", "1133", cost_s=1000.0, events=[event(0, 1000.0)])
        a = dataclasses.replace(a, hill_m=300.0, router_climb_m=120.0)
        ctx = context(rate=2.0, weight=0.5)
        penalty_m = 1000.0 / model.FEET_PER_METRE
        # The router's own climbing charge is swapped for the rider's (`hill_m`, 2026-10-23).
        extra = 2.0 * a.exposure_m + 0.5 * penalty_m + 300.0 - 120.0
        assert a.score(ctx) == pytest.approx(1000.0 + QUIET_COST * extra)

    def test_a_route_with_no_events_costs_no_penalty(self) -> None:
        assert analysis("a", events=None).score(context(weight=1.0)) == 4000.0
        assert analysis("a", events=[]).score(context(weight=1.0)) == 4000.0

    def test_the_quiet_cost_is_2_2_times_the_time_per_metre_at_the_requests_speed(self) -> None:
        hybrid = refine.quiet_cost_per_m({"bicycle": {"bicycle_type": "Hybrid"}})
        assert hybrid == pytest.approx(2.2 * 3.6 / 18.0)
        cargo = refine.quiet_cost_per_m({"bicycle": {"cycling_speed": 14.0}})
        assert cargo > hybrid
        assert refine.quiet_cost_per_m({"bicycle": {"bicycle_type": "Road"}}) < hybrid

    def test_intersection_costs_stay_active_at_every_position(self) -> None:
        """The literature review: "keep turn and intersection costs active at every
        slider position"."""
        weights = [refine.intersection_weight(s) for s in range(0, 101, 5)]
        assert weights == sorted(weights)
        assert weights[0] == refine.INTERSECTION_WEIGHT_AT_ZERO > 0
        assert refine.intersection_weight(presets.STRESS_DEFAULT_AT) == 1.0
        assert refine.intersection_weight(100) == 1.0


class TestJunctionDelay:
    """The time a route's junctions cost the rider (`routemaker.junction_delay`) counts in
    route choice below the top of the slider and at it (the owner, 2026-10-20: "Both")."""

    def test_the_score_prices_the_delay_as_quiet_riding(self) -> None:
        slow = analysis("a")
        slow.junction_delay_s = 60.0
        assert slow.score(context()) == pytest.approx(4000.0 + refine.QUIET_COST_FACTOR * 60.0)

    def test_at_the_top_the_route_with_fewer_stops_ranks_first(self) -> None:
        ctx = context(maxcalm=True)
        smooth, stops = analysis("a"), analysis("b")
        stops.junction_delay_s = 120.0
        assert smooth.key(ctx)[:2] == stops.key(ctx)[:2]
        assert smooth.key(ctx) < stops.key(ctx)
        extra_m = stops.key(ctx)[2] - smooth.key(ctx)[2]
        assert extra_m == pytest.approx(refine.QUIET_COST_FACTOR * 120.0 / QUIET_COST)

    def test_road_bike_weighs_waiting_three_times_in_the_ranking(self) -> None:
        # The owner, 2026-11-02: "For the road cycling version, make non-cycling time, such as
        # waiting at lights carry an additional penalty (3x)".
        assert presets.wait_weight_for(presets.ROAD_BIKE) == 3.0
        assert presets.wait_weight_for("default") == presets.wait_weight_for("ebike") == 1.0
        slow = analysis("a")
        slow.junction_delay_s = 60.0
        road = context(wait_weight=presets.wait_weight_for(presets.ROAD_BIKE))
        assert slow.score(road) == pytest.approx(4000.0 + refine.QUIET_COST_FACTOR * 3 * 60.0)
        top = context(maxcalm=True, wait_weight=3.0)
        smooth, stops = analysis("a"), analysis("b")
        stops.junction_delay_s = 120.0
        extra_m = stops.key(top)[2] - smooth.key(top)[2]
        assert extra_m == pytest.approx(refine.QUIET_COST_FACTOR * 3 * 120.0 / QUIET_COST)

    def test_pleasure_and_training_rides_weigh_waiting_twice(self) -> None:
        # The owner, 2026-11-20: "Especially for pleasure and training rides, being able to
        # spend that time riding and not waiting at a light is what matters".
        for name in ("trailmaxxing", "gravel", "mountain-goat", "mountain-bike"):
            assert presets.wait_weight_for(name) == presets.PLEASURE_WAIT_WEIGHT == 2.0
        assert presets.wait_weight_for(presets.ROAD_BIKE) == 3.0
        # Group Ride (a light splits the group) and Cargo Bike (a heavy restart), 2026-11-20.
        assert presets.wait_weight_for("group-ride") == presets.wait_weight_for("cargo") == 2.0
        # Fast is "get there as soon as possible" (the owner, 2026-11-20): real time, 1x.
        assert presets.wait_weight_for("fast") == 1.0

    def test_a_caller_can_raise_the_wait_weight_but_never_lower_it(self) -> None:
        # The owner, 2026-11-20: "let the MCP server increase those penalties more".
        assert presets.wait_weight_for("default", 4.0) == 4.0
        assert presets.wait_weight_for("trailmaxxing", 1.0) == 2.0
        assert presets.wait_weight_for(presets.ROAD_BIKE, 2.0) == 3.0
        assert presets.wait_weight_for("default", 9.0) == presets.MAX_WAIT_WEIGHT == 5.0
        assert presets.wait_weight_for("default", None) == 1.0

    def test_at_three_times_a_route_with_fewer_stops_wins_where_at_once_it_does_not(self) -> None:
        # Two routes of the same length and calm: the stoppier one rides 100 s quicker. At 1x
        # the quicker wins; at Road Bike's 3x the one with 30 s fewer waits does.
        stoppy, smooth = analysis("a"), analysis("b")
        stoppy.cost_s, smooth.cost_s = 3900.0, 4000.0
        stoppy.junction_delay_s, smooth.junction_delay_s = 60.0, 30.0
        assert not refine.better(smooth, stoppy, context())
        assert refine.better(smooth, stoppy, context(wait_weight=3.0))

    def test_a_routes_legs_add_their_delays(self) -> None:
        one, two = analysis("a"), analysis("b")
        one.junction_delay_s, two.junction_delay_s = 30.0, 45.0
        assert refine.combine([one, two]).junction_delay_s == 75.0

    def test_a_suburban_signals_wait_ranks_at_twice_the_time_shown(self) -> None:
        # The owner, 2026-11-08: "a 2x penalty but keep those numbers". Before: the score read
        # the waits shown (45 s); after: the ranked waits (90 s), the time shown unchanged.
        crossing = analysis("a")
        crossing.junction_delay_s = 45.0
        assert crossing.score(context()) == pytest.approx(4000.0 + refine.QUIET_COST_FACTOR * 45.0)
        crossing.junction_ranked_s = 90.0
        assert crossing.junction_delay_s == 45.0
        assert crossing.score(context()) == pytest.approx(4000.0 + refine.QUIET_COST_FACTOR * 90.0)
        top = context(maxcalm=True)
        assert refine.delay_m(crossing, top) == pytest.approx(
            refine.QUIET_COST_FACTOR * 90.0 / QUIET_COST
        )

    def test_legs_add_their_ranked_waits_a_leg_without_them_at_its_waits_shown(self) -> None:
        one, two = analysis("a"), analysis("b")
        one.junction_delay_s, one.junction_ranked_s = 45.0, 90.0
        two.junction_delay_s = 15.0
        both = refine.combine([one, two])
        assert both.junction_delay_s == 60.0
        assert both.junction_ranked_s == 105.0

    def test_a_foot_of_junction_cost_is_worth_its_ranking_seconds_of_waiting(self) -> None:
        # The junction model's feet count at quiet_cost x weight a metre, a second of waiting
        # at QUIET_COST_FACTOR x wait_weight: a button crossing is held below a stop sign in
        # these units (`junction_delay.signal_wait`).
        ctx = context(weight=0.5, wait_weight=3.0)
        per_ft = refine.stop_wait_s_per_ft(ctx)
        assert per_ft == pytest.approx(
            QUIET_COST * 0.5 / model.FEET_PER_METRE / (refine.QUIET_COST_FACTOR * 3.0)
        )


class TestTurns:
    """The owner, 2026-11-10: "Trailmaxxing seems to cause a lot of fiddly turns when there's
    an easy road nearby". The top of the slider ranks a turn at `TURN_RANK_S` of quiet riding."""

    def test_the_turns_in_a_trips_directions_are_counted_every_leg(self) -> None:
        trip = {
            "legs": [
                {"maneuvers": [{"type": 1}, {"type": 10}, {"type": 8}, {"type": 16}]},
                {"maneuvers": [{"type": 15}, {"type": 9}, {"type": 4}]},
            ]
        }
        assert refine.turns_of(trip) == 4
        assert refine.turns_of({"legs": [{}]}) == 0

    def test_between_equally_calm_routes_the_one_with_fewer_turns_ranks_first(self) -> None:
        # Before: two routes the same length and calm tie on every figure of the key. After:
        # the one with 12 more turns ranks 12 x TURN_RANK_S of quiet riding behind.
        top = context(maxcalm=True)
        plain, fiddly = analysis("a"), analysis("b")
        assert plain.key(top) == fiddly.key(top)
        fiddly.turns = 12
        extra_m = fiddly.key(top)[2] - plain.key(top)[2]
        assert extra_m == pytest.approx(
            refine.QUIET_COST_FACTOR * refine.TURN_RANK_S * 12 / QUIET_COST
        )
        assert plain.key(top) < fiddly.key(top)

    def test_turns_never_outrank_the_stress_figures(self) -> None:
        # A calmer route with many turns still ranks before a busier one with none.
        top = context(maxcalm=True)
        calm, busy = analysis("a"), analysis("b", tiers="1" * 39 + "3")
        calm.turns = 40
        assert calm.key(top) < busy.key(top)

    def test_at_or_below_the_old_top_turns_change_nothing(self, monkeypatch) -> None:
        # Review of #1139: level3 also prices repeats, dodges and loop way-backs below the
        # top, so turns count only where the calm search runs (rate > 0 or the top). That
        # rule, with the every-setting charge off.
        monkeypatch.setattr(presets, "TURN_CHARGE_EVERY_SETTING", False)
        below, calm = context(), context(rate=presets.calm_rate_for(90))
        plain, fiddly = analysis("a"), analysis("b")
        fiddly.turns = 12
        assert refine.level3(fiddly, below) == refine.level3(plain, below)
        assert refine.level3(fiddly, calm) > refine.level3(plain, calm)

    def test_with_the_every_setting_charge_turns_count_below_the_top_too(self, monkeypatch) -> None:
        # Owner decision 254, "every preset" (2026-11-12). Before: at Default a route with 12
        # more turns ranked level with one without them; after: 12 turns' worth behind.
        monkeypatch.setattr(presets, "TURN_CHARGE_EVERY_SETTING", True)
        below = context()
        plain, fiddly = analysis("a"), analysis("b")
        fiddly.turns = 12
        assert refine.level3(fiddly, below) - refine.level3(plain, below) == pytest.approx(
            refine.QUIET_COST_FACTOR * refine.TURN_RANK_S * 12 / QUIET_COST
        )

    def test_legs_add_their_turns(self) -> None:
        one, two = analysis("a"), analysis("b")
        one.turns, two.turns = 3, 5
        two.turn_load = 7.0
        both = refine.combine([one, two])
        assert both.turns == 8
        assert both.ranked_turns == 10.0


def turn(kind: int, after_m: float) -> dict:
    """A maneuver of Valhalla type `kind` followed by `after_m` metres (kilometres in the trip)."""
    return {"type": kind, "length": after_m / 1000.0}


class TestRepeatedSharpTurns:
    """The owner, 2026-11-20: "see if you can find ways to further penalize repeated sharp
    turns". A sharp turn and a turn within JOG_M of the last each count one turn more in the
    ranking, a U-turn two more; the turns shown stay a plain count."""

    def test_spread_out_plain_turns_weigh_one_each(self) -> None:
        trip = {"legs": [{"maneuvers": [turn(1, 400), turn(10, 400), turn(15, 400), turn(4, 0)]}]}
        assert refine.turns_of(trip) == 2
        assert refine.turn_load(trip) == 2.0

    def test_a_sharp_turn_counts_one_more_and_a_u_turn_two_more(self) -> None:
        trip = {"legs": [{"maneuvers": [turn(1, 400), turn(11, 400), turn(13, 400), turn(4, 0)]}]}
        assert refine.turns_of(trip) == 2
        assert refine.turn_load(trip) == 2.0 + refine.SHARP_TURN_EXTRA + refine.U_TURN_EXTRA

    def test_a_turn_within_a_jog_of_the_last_counts_one_more(self) -> None:
        # Left then right 60 m on (a jog), then a turn 400 m on: one extra, for the second.
        trip = {
            "legs": [
                {"maneuvers": [turn(1, 400), turn(15, 60), turn(10, 400), turn(16, 50), turn(4, 0)]}
            ]
        }
        assert refine.turn_load(trip) == 3.0 + refine.JOG_TURN_EXTRA
        # The gap counts the way between, whatever maneuvers it holds.
        between = {"legs": [{"maneuvers": [turn(15, 60), turn(8, 60), turn(10, 400), turn(4, 0)]}]}
        assert refine.turn_load(between) == 2.0

    def test_repeated_sharp_turns_stack(self) -> None:
        # Two sharp turns 40 m apart: 2 turns, 2 sharp extras, 1 jog extra.
        trip = {"legs": [{"maneuvers": [turn(1, 300), turn(14, 40), turn(11, 300), turn(4, 0)]}]}
        assert refine.turn_load(trip) == 5.0

    def test_a_new_leg_starts_its_own_gap(self) -> None:
        trip = {
            "legs": [
                {"maneuvers": [turn(10, 30), turn(4, 0)]},
                {"maneuvers": [turn(15, 300), turn(4, 0)]},
            ]
        }
        assert refine.turn_load(trip) == 2.0

    def test_a_trip_in_miles_reads_its_gaps_in_miles(self) -> None:
        trip = {
            "units": "miles",
            "legs": [{"maneuvers": [{"type": 15, "length": 0.05}, turn(10, 0)]}],
        }
        # 0.05 mi is 80 m: a jog.
        assert refine.turn_load(trip) == 2.0 + refine.JOG_TURN_EXTRA

    def test_the_reading_weighs_the_trips_turns(self, monkeypatch) -> None:
        # `analyse` fills `turn_load` from the directions, beside the plain count.
        pieces = [routing.Piece(1, BASE[0] + i * 1e-4, BASE[1], 100.0) for i in range(2)]
        monkeypatch.setattr(routing, "_trace", lambda *a, **k: {"shape": "x"})
        monkeypatch.setattr(routing, "pieces_of_trace", lambda trace, shape=None: pieces)
        monkeypatch.setattr(
            routing, "decode_polyline6", lambda s: [BASE, (BASE[0] + 0.01, BASE[1])]
        )
        monkeypatch.setattr(
            routing, "classify", lambda p, when, roadway_only=False: [("1", "none")] * len(p)
        )
        monkeypatch.setattr(refine.trace_junctions, "junctions_of_trace", lambda *a: [])
        monkeypatch.setattr(refine.trace_junctions, "edge_midpoints", lambda *a: [])
        monkeypatch.setattr(refine, "events_of_raws", lambda raws, ctx, deadline: [])
        maneuvers = [turn(1, 100), turn(14, 40), turn(11, 60), turn(4, 0)]
        trip = {
            "legs": [{"shape": "x", "maneuvers": maneuvers}],
            "summary": {"length": 0.2, "time": 50.0, "cost": 1.0},
        }
        ctx = context()
        read = refine.analyse(trip, ctx, ctx.deadline)
        assert read.turns == 2
        assert read.turn_load == 3.0
        assert read.turn_sharp == 2.0
        assert read.turn_lost_s == 0.0

    def test_the_ranking_prices_the_weighed_turns(self, monkeypatch) -> None:
        # Before: two routes with 6 turns each ranked level; after: the one whose turns come
        # sharp and close ranks behind by its extra turns' worth.
        monkeypatch.setattr(presets, "TURN_CHARGE_EVERY_SETTING", True)
        below = context()
        spread, fiddly = analysis("a"), analysis("b")
        spread.turns = fiddly.turns = 6
        fiddly.turn_load = 10.0
        gap = refine.level3(fiddly, below) - refine.level3(spread, below)
        assert gap == pytest.approx(refine.QUIET_COST_FACTOR * refine.TURN_RANK_S * 4 / QUIET_COST)


def timed(kind: int, after_m: float, mph: float) -> dict:
    """A maneuver of Valhalla type `kind` followed by `after_m` metres ridden at `mph`."""
    return {"type": kind, "length": after_m / 1000.0, "time": after_m / (mph / 2.23694)}


class TestTurnsBySpeed:
    """The owner, 2026-11-20: "Turns should be penalised by turning speed/estimated time.
    Road bikes that go at 20 miles an hour really don't like them. However switchbacks on
    climbs are less of an issue, due to the lower speed, at least uphill"."""

    def test_the_tighter_the_turn_the_slower_it_is_ridden(self) -> None:
        speeds = [refine.corner_speed_ms(kind) for kind in (9, 10, 11, 12)]
        assert speeds == sorted(speeds, reverse=True)
        assert refine.corner_speed_ms(10) == refine.corner_speed_ms(15)

    def test_a_turn_loses_time_only_above_its_cornering_speed_and_more_the_faster(self) -> None:
        corner = refine.corner_speed_ms(11)
        assert refine.turn_lost_s(11, corner, corner) == 0.0
        assert refine.turn_lost_s(11, None, None) == 0.0
        lost = [refine.turn_lost_s(11, mph / 2.23694, mph / 2.23694) for mph in (11, 14, 20)]
        assert 0.0 < lost[0] < lost[1] < lost[2]
        # Braking is quicker than speeding up again: the way out costs more than the way in.
        assert refine.turn_lost_s(11, 9.0, None) < refine.turn_lost_s(11, None, 9.0)

    def test_a_road_bikes_sharp_turn_at_20_mph_costs_seconds_a_cruisers_at_11_hardly(self) -> None:
        fast = {"legs": [{"maneuvers": [timed(1, 400, 20), timed(11, 400, 20), timed(4, 0, 20)]}]}
        easy = {"legs": [{"maneuvers": [timed(1, 400, 11), timed(11, 400, 11), timed(4, 0, 11)]}]}
        assert refine.weigh_turns(fast).lost_s > 3.0
        assert refine.weigh_turns(easy).lost_s < 0.5
        assert refine.weigh_turns(fast).load == refine.weigh_turns(easy).load == 1.0
        assert refine.weigh_turns(fast).sharp == refine.weigh_turns(easy).sharp == 1.0

    def test_switchbacks_on_a_climb_count_as_plain_turns(self) -> None:
        # Two sharp turns 120 m apart. Uphill at 6 mph, slower than a sharp turn is ridden: a
        # plain turn each, nothing lost. Downhill at 25 mph: the sharp extras, and seconds
        # lost braking.
        up = [timed(1, 300, 6), timed(14, 120, 6), timed(11, 300, 6), timed(4, 0, 6)]
        down = [timed(1, 300, 25), timed(14, 120, 25), timed(11, 300, 25), timed(4, 0, 25)]
        climb = refine.weigh_turns({"legs": [{"maneuvers": up}]})
        descent = refine.weigh_turns({"legs": [{"maneuvers": down}]})
        assert climb == refine.TurnReading(load=2.0, lost_s=0.0)
        assert (descent.load, descent.sharp) == (2.0, 2.0)
        assert descent.lost_s > 5.0

    def test_a_short_stretchs_speed_is_not_read(self) -> None:
        # A maneuver's time holds the router's own seconds for its turn, so 40 m reads slow:
        # its speed is not read, and the jog after it keeps its extras.
        jog = [timed(1, 300, 6), timed(14, 40, 6), timed(11, 300, 6), timed(4, 0, 6)]
        read = refine.weigh_turns({"legs": [{"maneuvers": jog}]})
        assert read.load == 2.0 + refine.JOG_TURN_EXTRA
        assert read.sharp == refine.SHARP_TURN_EXTRA

    def test_a_turn_at_a_junctions_wait_loses_nothing_more(self) -> None:
        # The wait (a stop, a signal) already prices the slowing.
        maneuvers = [timed(1, 400, 20), timed(11, 400, 20), timed(4, 0, 20)]
        maneuvers[1]["begin_shape_index"] = 1
        shape = [(-77.0, 38.9), (-77.0, 38.9036), (-77.0, 38.9072)]
        leg = {"maneuvers": maneuvers, "shape": dedodge.encode_polyline6(shape)}
        free = refine.weigh_turns({"legs": [leg]})
        stop = refine.weigh_turns({"legs": [leg]}, waits=[(-77.0, 38.9037)])
        far = refine.weigh_turns({"legs": [leg]}, waits=[(-77.0, 38.9072)])
        assert free.lost_s > 3.0
        assert stop.lost_s == 0.0
        assert far.lost_s == free.lost_s
        assert stop.load == free.load

    def test_the_lost_seconds_and_sharp_extras_are_ranked_at_the_sharp_turn_weight(
        self, monkeypatch
    ) -> None:
        # The owner, 2026-11-20: "I find sharp turns pretty fun, but I hate standing at
        # lights": the sharp-turn weight, not the wait weight, scales them. At 0 a sharp turn
        # costs only its plain price.
        monkeypatch.setattr(presets, "TURN_CHARGE_EVERY_SETTING", True)
        plain, fast = analysis("a"), analysis("b")
        plain.turns = fast.turns = 4
        fast.turn_lost_s, fast.turn_sharp = 10.0, 2.0
        for weight in (0.0, 1.0, 3.0):
            ctx = dataclasses.replace(context(wait_weight=5.0), sharp_weight=weight)
            gap = refine.level3(fast, ctx) - refine.level3(plain, ctx)
            seconds = weight * (10.0 + refine.TURN_RANK_S * 2.0)
            assert gap == pytest.approx(refine.QUIET_COST_FACTOR * seconds / QUIET_COST)

    def test_fewer_turns_adds_the_lost_seconds_too(self) -> None:
        ctx = dataclasses.replace(context(), fewer_turns=True)
        plain, fast = analysis("a"), analysis("b")
        plain.turns = fast.turns = 4
        fast.turn_lost_s = 10.0
        gap = refine.turn_m(fast, ctx) - refine.turn_m(plain, ctx)
        assert gap == pytest.approx(refine.QUIET_COST_FACTOR * 10.0 / QUIET_COST)

    def test_the_riders_turns_price_every_part_of_a_turn(self) -> None:
        read = analysis("a")
        read.turns, read.turn_sharp, read.turn_lost_s = 4, 1.0, 10.0
        ctx = dataclasses.replace(context(), turn_cost_s=45.0, turn_scale=3.0, fewer_turns=True)
        seconds = 4 * 45 + 3 * (refine.TURN_RANK_S + 10.0)
        assert refine.turn_m(read, ctx) == pytest.approx(
            refine.QUIET_COST_FACTOR * seconds / QUIET_COST
        )
        free = dataclasses.replace(ctx, turn_cost_s=0.0, turn_scale=0.0)
        assert refine.turn_m(read, free) == 0

    def test_a_ride_type_that_charges_more_a_turn_ranks_turns_at_its_own_charge(self) -> None:
        # Group Ride's and Road Bike's router charges 30 s a turn; the ranking does too, so
        # the search and the ranking agree (as `dedodge.turn_lts3_m`).
        base = context()
        dear = dataclasses.replace(
            base, costing={"bicycle": {**base.costing["bicycle"], "maneuver_penalty": 30}}
        )
        few, many = analysis("a"), analysis("b")
        few.turns, many.turns = 2, 6
        gap = refine.turn_m(many, dear) - refine.turn_m(few, dear)
        assert gap == pytest.approx(refine.QUIET_COST_FACTOR * 30 * 4 / dear.quiet_cost)
        # A sharp turn's extra keeps the usual price: the ride type's sharp-turn weight
        # already scales it.
        sharp = analysis("c")
        sharp.turns, sharp.turn_sharp = 2, 1.0
        extra = refine.turn_m(sharp, dear) - refine.turn_m(few, dear)
        rank = refine.QUIET_COST_FACTOR * refine.TURN_RANK_S
        assert extra == pytest.approx(rank / dear.quiet_cost)
        usual = refine.turn_m(many, base) - refine.turn_m(few, base)
        assert usual == pytest.approx(rank * 4 / base.quiet_cost)

    def test_legs_add_their_lost_seconds(self) -> None:
        one, two = analysis("a"), analysis("b")
        one.turn_lost_s, two.turn_lost_s = 1.5, 2.0
        one.turn_sharp, two.turn_sharp = 1.0, 2.0
        both = refine.combine([one, two])
        assert both.turn_lost_s == 3.5
        assert both.turn_sharp == 3.0

    def test_the_sharp_turn_weight_by_ride_type_and_the_riders_own(self) -> None:
        assert presets.sharp_turn_weight_for("default") == 1.0
        assert presets.sharp_turn_weight_for("trailmaxxing") == 1.0
        assert presets.sharp_turn_weight_for(presets.ROAD_BIKE) == 3.0
        assert presets.sharp_turn_weight_for(presets.TANDEM) == 2.0
        # Cargo Bike as Tandem (2026-11-20): heavy, wide at a corner, slow back to speed.
        assert presets.sharp_turn_weight_for("cargo") == 2.0
        # The rider's own, below the ride type's too, held to 0 to 5.
        assert presets.sharp_turn_weight_for(presets.ROAD_BIKE, 0.0) == 0.0
        assert presets.sharp_turn_weight_for("default", 4.0) == 4.0
        assert presets.sharp_turn_weight_for("default", 9.0) == presets.MAX_SHARP_TURN_WEIGHT


class TestCappedTrailCrossings:
    """The 2026-11-08 hunt, J1: an unsignalised trail crossing of an arterial is drawn orange
    (item 185, "cap at orange ... 'signal not mapped'"), but "The cost still counts in full
    where a route is chosen": every pass that keys on red reads it at its cost."""

    @staticmethod
    def capped(m: float = 1500.0, cost_ft: float = 5280.0) -> Event:
        return dataclasses.replace(
            event(m, cost_ft), severity=model.ORANGE, max_severity=model.ORANGE
        )

    def test_a_capped_crossing_that_costs_a_red_counts_as_one(self) -> None:
        # Before: red_count 0, red_m 0, its cost in the second figure with LTS 3.
        read = analysis("t", events=[self.capped()])
        assert refine.red_count(read) == 1
        assert read.red_m == pytest.approx(5280.0 / model.FEET_PER_METRE)
        assert read.orange_m == 0.0
        assert read.top_m == pytest.approx(read.lts4_m + 5280.0 / model.FEET_PER_METRE)
        assert refine.top_by_leg(read) == pytest.approx([5280.0 / model.FEET_PER_METRE])
        # The colour the rider is shown is the map's.
        assert read.events[0].severity == model.ORANGE

    def test_an_orange_that_costs_an_orange_stays_orange(self) -> None:
        cheap = self.capped(cost_ft=1500.0)
        plain_orange = dataclasses.replace(event(1500.0, 3300.0), severity=model.ORANGE)
        assert refine.avoidance_severity(cheap) == model.ORANGE
        # Orange for another reason than the cap (a rider's rating): not the cap's to undo.
        assert refine.avoidance_severity(plain_orange) == model.ORANGE
        assert refine.red_count(analysis("t", events=[cheap, plain_orange])) == 0

    def test_the_score_prices_it_as_a_red(self) -> None:
        ctx = context()
        capped = analysis("t", events=[self.capped()])
        red = analysis("t", events=[event(1500.0, 5280.0)])
        assert capped.score(ctx) == pytest.approx(red.score(ctx))


class TestCrossingAvoidance:
    def test_the_worst_crossings_approaches_are_excluded_and_a_better_route_kept(
        self, monkeypatch
    ) -> None:
        original = analysis(
            "o", events=[event(1500.0, 3300.0), event(2500.0, 3150.0), event(3000.0, 1300.0)]
        )
        better = analysis("b", cost_s=4050.0, events=[])
        world = World(monkeypatch, {"o": original, "b": better}, [trip_of("b", 4.2)])
        kept, info = refine.refine(trip_of("o", 4.0), context())
        assert kept["legs"][0]["shape"] == "b"
        assert info["rounds"] == 1 and info["limited"] is None
        # The two red events (3,100 ft and up since 2026-10-10; 2,900 from 468, 2,000
        # before); an orange one is not worth a second route.
        # Each red junction's approach and the junction itself (every edge within 3 m:
        # 15 m took out the sidepath beside the arterial and a bridge by the node, J6).
        assert len(world.requests[0]["exclude_locations"]) == 4
        assert world.excluded(0)[0] == pytest.approx((BASE[0] + 1500.0 * 1e-5, BASE[1] + 1e-5))
        assert world.excluded(0)[1] == pytest.approx((BASE[0] + 1500.0 * 1e-5, BASE[1]))
        assert world.requests[0]["exclude_locations"][1]["radius"] == 3
        assert "alternates" not in world.requests[0], "one route, not alternatives"
        assert world.requests[0]["elevation_interval"] == 30
        assert info["extra_distance_m"] == 0.0 or info["extra_distance_m"] == pytest.approx(0.0)

    def test_a_longer_route_that_saves_less_than_it_costs_is_not_taken(self, monkeypatch) -> None:
        original = analysis("o", events=[event(1500.0, 2200.0)])
        # +20 minutes of cost to save 2,200 ft of crossing.
        longer = analysis("l", cost_s=5200.0, events=[])
        World(monkeypatch, {"o": original, "l": longer}, [trip_of("l", 9.0)] * 2)
        kept, _info = refine.refine(trip_of("o", 4.0), context())
        assert kept["legs"][0]["shape"] == "o"

    def test_the_intersection_weight_scales_what_a_crossing_is_worth(self, monkeypatch) -> None:
        original = analysis("o", events=[event(1500.0, 3300.0)])
        mid = analysis("m", cost_s=4300.0, events=[])
        for weight, taken in ((1.0, "m"), (0.05, "o")):
            World(monkeypatch, {"o": original, "m": mid}, [trip_of("m", 4.5)] * 2)
            kept, _ = refine.refine(trip_of("o", 4.0), context(weight=weight))
            assert kept["legs"][0]["shape"] == taken, weight

    def test_nothing_to_avoid_asks_the_router_nothing(self, monkeypatch) -> None:
        world = World(monkeypatch, {"o": analysis("o", events=[event(1500.0, 3000.0)])}, [])
        kept, info = refine.refine(trip_of("o", 4.0), context())
        assert kept == trip_of("o", 4.0) and world.requests == []
        assert info["rounds"] == 0 and info["limited"] is None

    def test_crossing_avoidance_alone_goes_on_past_the_next_red_crossing(self, monkeypatch) -> None:
        """PR #409's check (2026-10-23, rush hour): the way round one unsignalised
        crossing of a busy road was the next one along; a second round, excluding both,
        reaches the signal."""
        original = analysis("o", events=[event(1500.0, 3300.0)])
        next_one = analysis("a", cost_s=4100.0, events=[event(1700.0, 3300.0)])
        signal = analysis("s", cost_s=4300.0, events=[])
        world = World(
            monkeypatch,
            {"o": original, "a": next_one, "s": signal},
            [trip_of("a", 4.1), trip_of("s", 4.3)],
        )
        kept, info = refine.refine(trip_of("o", 4.0), context())
        assert kept["legs"][0]["shape"] == "s"
        assert len(world.requests) == info["rounds"] == 2
        assert len(world.excluded(1)) == 4 and set(world.excluded(0)) < set(world.excluded(1))
        # The answer says the reds the longer route was bought by (the r5 panel, Default 3:
        # New Carrollton to Bowie, 1.51 times the direct route, said nothing of them).
        assert (info["reds_before"], info["reds_after"]) == (1, 0)

    def test_two_next_red_crossings_in_a_row_still_reach_the_signal(self, monkeypatch) -> None:
        """Rounds that only found the next red crossing along are not better, but the
        search's patience does not stop the crossing rounds (review of PR #421)."""
        shapes = {
            "o": analysis("o", events=[event(1500.0, 3300.0)]),
            "a1": analysis("a1", cost_s=4100.0, events=[event(1700.0, 3300.0)]),
            "a2": analysis("a2", cost_s=4200.0, events=[event(1900.0, 3300.0)]),
            "s": analysis("s", cost_s=4300.0, events=[]),
        }
        routes = [trip_of(n, 4.1) for n in ("a1", "a2", "s")]
        world = World(monkeypatch, shapes, routes)
        kept, info = refine.refine(trip_of("o", 4.0), context())
        assert kept["legs"][0]["shape"] == "s"
        assert len(world.requests) == info["rounds"] == 3

    def test_a_later_crossing_round_that_fails_says_nothing(self, monkeypatch) -> None:
        """The first round's route is the answer, as it was with one round, and is cached:
        a second round the router does not answer leaves `limited` unset (review of PR
        #421). With no red left on it: the first round's route here has an orange crossing
        (2,000 ft) where it had a red. A red still on it is said whatever stopped the round
        (hunt S, low note, 2026-11-08), as the time branch already said it (the PC's check,
        2026-10-23): `TestRedJunctions`, and the red case below."""
        shapes = {
            "o": analysis("o", events=[event(1500.0, 3300.0), event(2500.0, 3300.0)]),
            "a1": analysis("a1", cost_s=3900.0, events=[event(2700.0, 2000.0)]),
        }
        World(monkeypatch, shapes, [trip_of("a1", 4.1), routing.RouterUnavailable("gone")])
        kept, info = refine.refine(trip_of("o", 4.0), context())
        assert kept["legs"][0]["shape"] == "a1"
        assert info["limited"] is None and info["rounds"] == 1

    def test_a_later_crossing_round_that_fails_with_a_red_left_is_said(self, monkeypatch) -> None:
        """Before 2026-11-08 this was the case above: `limited` unset with a red still on the
        route, so the plan counted as searched whole and the red pass was skipped."""
        shapes = {
            "o": analysis("o", events=[event(1500.0, 3300.0), event(2500.0, 3300.0)]),
            "a1": analysis("a1", cost_s=3900.0, events=[event(2700.0, 3300.0)]),
        }
        World(monkeypatch, shapes, [trip_of("a1", 4.1), routing.RouterUnavailable("gone")])
        kept, info = refine.refine(trip_of("o", 4.0), context())
        assert kept["legs"][0]["shape"] == "a1"
        assert info["limited"] == "time" and info["rounds"] == 1

    def test_crossing_avoidance_alone_is_at_most_five_rounds(self, monkeypatch) -> None:
        shapes = {"o": analysis("o", events=[event(1500.0, 3300.0)])}
        for n in range(1, 8):
            shapes[f"a{n}"] = analysis(
                f"a{n}", cost_s=4000.0 + 100 * n, events=[event(1500.0 + 200 * n, 3300.0)]
            )
        world = World(monkeypatch, shapes, [trip_of(f"a{n}", 4.1) for n in range(1, 8)])
        refine.refine(trip_of("o", 4.0), context())
        assert len(world.requests) == refine.CROSSING_ONLY_ROUNDS == 5

    def test_the_same_junction_by_another_street_is_excluded_too(self, monkeypatch) -> None:
        """The junction itself is excluded with its approach: a route back through it by
        another street is not what the next round has to clear (review of PR #421)."""
        original = analysis("o", events=[event(1500.0, 3300.0)])
        world = World(monkeypatch, {"o": original}, [])
        ctx = context()
        targets = refine.crossing_targets(original, ctx)
        # Every edge at the node (3 m), not the sidepath or a bridge 8-14 m off it (J6).
        assert refine.CROSSING_EXCLUDE_RADIUS_M == 3
        assert [t.radius for t in targets] == [None, refine.CROSSING_EXCLUDE_RADIUS_M]
        assert targets[1].point == pytest.approx((BASE[0] + 1500.0 * 1e-5, BASE[1]))
        assert world.requests == []

    def test_only_red_junctions_are_worth_a_second_route(self) -> None:
        assert refine.REFINE_MIN_EVENT_FT == model.RED_MIN_FT

    def test_a_mass_ride_has_none(self, monkeypatch) -> None:
        """Items 133 to 136 and 171: a group's crossings are priced for the group."""
        world = World(monkeypatch, {"o": analysis("o", events=[event(1500.0, 3300.0)])}, [])
        refine.refine(trip_of("o", 4.0), context(group=True))
        assert world.requests == []

    def test_a_crossing_near_either_end_is_asked_round(self, monkeypatch) -> None:
        """Routing hunt 4, J4-1: a red within ENDPOINT_CLEARANCE_M of the start or the end
        (often the arterial crossing nearest the rider's home) was never excluded, even
        where the way round cost nothing. Each is now a target as any other."""
        near = analysis("o", events=[event(100.0, 3300.0), event(3900.0, 3300.0)])
        shapes = {"o": near, "a": analysis("a", cost_s=4050.0)}
        world = World(monkeypatch, shapes, [trip_of("a", 4.1)])
        kept, info = refine.refine(trip_of("o", 4.0), context())
        nodes = {(BASE[0] + m * 1e-5, BASE[1]) for m in (100.0, 3900.0)}
        assert nodes <= set(world.excluded(0))
        assert kept["legs"][0]["shape"] == "a" and info["limited"] is None
        # The busy stretches keep their clearance.
        assert refine.ENDPOINT_CLEARANCE_M >= 500

    def test_a_red_at_a_cul_de_sacs_only_exit_is_left(self, monkeypatch) -> None:
        """J4-1: a red near the start with no way round (the router finds no route with it
        excluded) is left, as before, and the search is not said cut short."""
        shapes = {"o": analysis("o", events=[event(100.0, 3300.0)])}
        world = World(monkeypatch, shapes, [routing.RouterRefused(400, 442, "no path")])
        kept, info = refine.refine(trip_of("o", 4.0), context())
        assert kept["legs"][0]["shape"] == "o"
        assert len(world.requests) == 1 and info["limited"] is None

    def test_a_round_is_asked_again_without_a_red_near_an_end(self, monkeypatch) -> None:
        """J4-1: where the round's set with a red near the start finds no route (the
        cul-de-sac's only exit), it is asked again without that red, so the red further on
        is still ridden round; and the red near the start is not asked again."""
        start, middle = event(100.0, 3300.0), event(2000.0, 3300.0)
        shapes = {
            "o": analysis("o", events=[start, middle]),
            "a": analysis("a", cost_s=4050.0, events=[start]),
        }
        world = World(
            monkeypatch, shapes, [routing.RouterRefused(400, 442, "no path"), trip_of("a", 4.1)]
        )
        kept, info = refine.refine(trip_of("o", 4.0), context())
        assert kept["legs"][0]["shape"] == "a"
        assert (start.lon, start.lat) in world.excluded(0)
        assert (start.lon, start.lat) not in world.excluded(1)
        assert (middle.lon, middle.lat) in world.excluded(1)
        assert len(world.requests) == 2 and info["limited"] is None


class TestCalmDetour:
    def stretch(self) -> str:
        # 40 pieces: LTS 4 for four, LTS 3 for eight, quiet between.
        return "1" * 5 + "4" * 4 + "1" * 5 + "3" * 8 + "1" * 18

    def test_nothing_is_excluded_below_the_old_top_of_the_slider(self, monkeypatch) -> None:
        world = World(monkeypatch, {"o": analysis("o", self.stretch())}, [])
        refine.refine(trip_of("o", 4.0), context(rate=presets.calm_rate_for(80)))
        assert world.requests == []

    def test_the_worst_stretches_go_first_then_everything_busy(self, monkeypatch) -> None:
        r1 = analysis("r1", "1" * 5 + "1" * 4 + "1" * 5 + "3" * 8 + "1" * 18, cost_s=4300.0)
        r2 = analysis("r2", "1" * 40, cost_s=5200.0)
        world = World(
            monkeypatch,
            {"o": analysis("o", self.stretch()), "r1": r1, "r2": r2},
            [trip_of("r1", 4.5), trip_of("r2", 5.5)],
        )
        refine.refine(trip_of("o", 4.0), context(rate=10.0))
        first = world.excluded(0)
        assert len(first) == 4 and all(499.9 <= (x - BASE[0]) / 1e-5 <= 1000 for x, _ in first)
        # Round two keeps round one's and adds the LTS 3 stretch of the candidate.
        second = world.excluded(1)
        assert set(first) <= set(second)
        assert len(second) == 4 + 8

    def test_the_rate_picks_among_the_nested_candidates(self, monkeypatch) -> None:
        """Each round's route is calmer and longer: a higher rate takes a later
        one, a lower rate an earlier."""
        orig = analysis("o", self.stretch(), cost_s=4000.0)
        r1 = analysis("r1", "1" * 14 + "3" * 8 + "1" * 18, cost_s=4200.0)
        r2 = analysis("r2", "1" * 40, cost_s=4900.0)
        chosen = {}
        for rate in (0.2, 2.0, 10.0):
            World(
                monkeypatch,
                {"o": orig, "r1": r1, "r2": r2},
                [trip_of("r1", 4.4), trip_of("r2", 5.0), trip_of("r2", 5.0)],
            )
            kept, _ = refine.refine(trip_of("o", 4.0), context(rate=rate))
            chosen[rate] = kept["legs"][0]["shape"]
        assert chosen[0.2] == "o"
        assert chosen[10.0] == "r2"
        order = ["o", "r1", "r2"]
        assert [order.index(chosen[r]) for r in (0.2, 2.0, 10.0)] == sorted(
            order.index(chosen[r]) for r in (0.2, 2.0, 10.0)
        )

    def test_there_is_no_cap_on_the_detour(self, monkeypatch) -> None:
        """ "the upper end could be much greater than straight line distance" (item
        164): a calm route eight times as long is taken if it is calm enough."""
        orig = analysis("o", "1" * 5 + "4" * 30 + "1" * 5, cost_s=4000.0)
        calm = analysis("c", "1" * 320, cost_s=20000.0)
        World(monkeypatch, {"o": orig, "c": calm}, [trip_of("c", 32.0)] * 3)
        kept, info = refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert kept["legs"][0]["shape"] == "c"
        assert info["extra_distance_m"] == pytest.approx(28_000.0)

    def test_the_search_says_what_it_did(self, monkeypatch) -> None:
        orig = analysis("o", self.stretch())
        calm = analysis("c", "1" * 40, cost_s=4300.0)
        World(monkeypatch, {"o": orig, "c": calm}, [trip_of("c", 4.0)] * 5)
        _, info = refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert info["rate"] == 10.0
        assert info["exposure_before_m"] > info["exposure_after_m"] == 0
        assert info["original_m"] == 4000.0 and info["excluded"] > 0

    def test_a_calm_route_with_a_climb_is_not_free(self, monkeypatch) -> None:
        """A calm detour that climbs pays the climb's cost (`Analysis.hill_m`), so a big
        enough climb keeps the original."""
        orig = analysis("o", self.stretch(), cost_s=4000.0)
        for hill_m, shape in ((0.0, "h"), (4000.0, "o")):
            hilly = dataclasses.replace(
                analysis("h", "1" * 40, cost_s=4200.0, climb_m=600.0), hill_m=hill_m
            )
            World(monkeypatch, {"o": orig, "h": hilly}, [trip_of("h", 4.0)] * 5)
            kept, _ = refine.refine(trip_of("o", 4.0), context(rate=1.0))
            assert kept["legs"][0]["shape"] == shape, hill_m


class TestNoRoute:
    refused = routing.RouterRefused(400, 442, "no path")

    def test_a_round_the_router_has_no_route_for_ends_the_search_and_keeps_the_route(
        self, monkeypatch
    ) -> None:
        """Every way out excluded: nothing calmer exists to be found, and the
        route the router gave is still the answer."""
        orig = analysis("o", TestCalmDetour().stretch())
        world = World(monkeypatch, {"o": orig}, [self.refused])
        kept, info = refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert info["limited"] == "no_route" and kept["legs"][0]["shape"] == "o"
        assert len(world.requests) == 1, "only LTS 4 was asked: there is nothing less to ask"

    def test_an_ask_for_everything_is_asked_again_with_only_the_lts4_stretches(
        self, monkeypatch
    ) -> None:
        """Round two excludes the LTS 3 of the candidate too; where that leaves
        no route the worst alone is asked (here round one's route has LTS 4 left)."""
        both = "1" * 5 + "4" * 4 + "1" * 5 + "3" * 8 + "1" * 18
        orig = analysis("o", "1" * 40)
        step = analysis("s", both, cost_s=4300.0)
        # Make round one's choice LTS 3 only so that round two has both to ask.
        orig = analysis("o", "1" * 5 + "3" * 8 + "1" * 27)
        world = World(monkeypatch, {"o": orig, "s": step}, [self.refused, trip_of("s", 4.3)])
        kept, info = refine.refine(trip_of("o", 4.0), context(rate=10.0))
        # Round one asked for the LTS 3 stretch (the route has no LTS 4), was refused
        # and had nothing less to ask.
        assert info["limited"] == "no_route" and len(world.requests) == 1
        assert kept["legs"][0]["shape"] == "o"

    def test_the_reduced_ask_succeeds_where_the_full_one_is_refused(self, monkeypatch) -> None:
        mixed = analysis("o", "1" * 5 + "4" * 4 + "1" * 5 + "3" * 8 + "1" * 18)
        # Round one is only LTS 4; round two (on its route, which has LTS 4 left and LTS 3) is
        # refused for everything and then given the LTS 4 alone.
        first = analysis("a", "1" * 7 + "3" * 8 + "1" * 3 + "4" * 2 + "1" * 20, cost_s=4300.0)
        second = analysis("b", "1" * 40, cost_s=4600.0)
        world = World(
            monkeypatch,
            {"o": mixed, "a": first, "b": second},
            [trip_of("a", 4.3), self.refused, trip_of("b", 4.6)],
        )
        kept, info = refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert len(world.requests) >= 3
        assert world.requests[2]["exclude_locations"] != world.requests[1]["exclude_locations"]
        assert len(world.requests[2]["exclude_locations"]) < len(
            world.requests[1]["exclude_locations"]
        )
        assert info["rounds"] >= 2 and kept["legs"][0]["shape"] in {"a", "b"}


class TestTrafficWins:
    """The owner's "Traffic wins" (OWNER-DECISIONS 61, of hill avoidance), carried
    to this search: it never makes a route busier, however much it saves."""

    def routes(self, monkeypatch, candidate: refine.Analysis, rate: float = 0.0) -> str:
        original = analysis(
            "o", "1" * 10 + "3" * 5 + "1" * 25, cost_s=4000.0, events=[event(1500.0, 4500.0)]
        )
        World(monkeypatch, {"o": original, "c": candidate}, [trip_of("c", 4.0)] * 4)
        kept, _ = refine.refine(trip_of("o", 4.0), context(rate=rate))
        return kept["legs"][0]["shape"]

    def test_fewer_crossings_do_not_buy_more_busy_road(self, monkeypatch) -> None:
        # 1 km of LTS 4 is 2,000 m of exposure, past 500 m and the 4,500 ft (1,372 m)
        # crossing's cost, which the guard counts one for one.
        busier = analysis("c", "1" * 10 + "4" * 10 + "1" * 20, cost_s=4000.0, events=[])
        assert busier.score(context()) < analysis(
            "o", "1" * 10 + "3" * 5 + "1" * 25, cost_s=4000.0, events=[event(1500.0, 4500.0)]
        ).score(context()), "it would win on score alone"
        assert self.routes(monkeypatch, busier) == "o"

    def test_a_way_round_a_red_crossing_may_ride_more_lts3(self, monkeypatch) -> None:
        """The red crossing's cost counts as exposure on both sides (2026-10-23, an
        unsignalised Connecticut Ave crossing at rush hour: "essentially impassable"): 300 m
        more LTS 3 in place of a 4,500 ft crossing is not busier."""
        round_it = analysis("c", "1" * 10 + "3" * 8 + "1" * 22, cost_s=4000.0, events=[])
        assert round_it.exposure_m > refine._allowance(500.0), "busier on its roads alone"
        assert self.routes(monkeypatch, round_it) == "c"

    def test_the_same_exposure_is_fine(self, monkeypatch) -> None:
        same = analysis("c", "1" * 20 + "3" * 5 + "1" * 15, cost_s=4000.0, events=[])
        assert self.routes(monkeypatch, same) == "c"

    def test_a_little_more_is_within_the_tolerance(self, monkeypatch) -> None:
        # 5 pieces of LTS 3 is 500 weighted metres; a sixth piece is 20 per cent more. The
        # original's red crossing (4,500 ft) counts too, one for one, untolerated.
        red_m = 4500.0 / model.FEET_PER_METRE
        a_bit = 500.0 * (1 + refine.EXPOSURE_TOLERANCE) + refine.EXPOSURE_SLACK_M + red_m
        assert a_bit > 500.0
        within = analysis("c", "1" * 20 + "3" * 5 + "1" * 15, cost_s=4000.0, events=[])
        within.exposure_m = a_bit
        assert self.routes(monkeypatch, within) == "c"
        over = analysis("c", "1" * 20 + "3" * 5 + "1" * 15, cost_s=4000.0, events=[])
        over.exposure_m = a_bit + 1
        assert self.routes(monkeypatch, over) == "o"

    def test_the_calm_search_does_not_trade_lts3_for_lts4_either(self, monkeypatch) -> None:
        swap = analysis("c", "1" * 10 + "4" * 6 + "1" * 24, cost_s=3000.0, events=[])
        assert self.routes(monkeypatch, swap, rate=10.0) == "o"

    def test_a_calmer_route_is_taken_as_before(self, monkeypatch) -> None:
        calm = analysis("c", "1" * 40, cost_s=4100.0, events=[])
        assert self.routes(monkeypatch, calm) == "c"


class TestMargins:
    """A candidate has to beat the best by a margin: a few seconds of cost are not
    a reason to send a rider a different way."""

    def original_score(self) -> float:
        return analysis("o", TestCalmDetour().stretch()).score(context(rate=0.0001))

    def run(self, monkeypatch, candidate_cost: float) -> str:
        orig = analysis("o", TestCalmDetour().stretch(), cost_s=4000.0)
        cand = analysis("c", "1" * 40, cost_s=candidate_cost)
        World(monkeypatch, {"o": orig, "c": cand}, [trip_of("c", 4.0)] * 5)
        kept, _ = refine.refine(trip_of("o", 4.0), context(rate=0.0001))
        return kept["legs"][0]["shape"]

    def test_better_by_more_than_the_margin_is_taken(self, monkeypatch) -> None:
        assert self.run(monkeypatch, self.original_score() - refine.IMPROVEMENT_EPS_S - 1) == "c"

    def test_better_by_less_is_not(self, monkeypatch) -> None:
        assert self.run(monkeypatch, self.original_score() - refine.IMPROVEMENT_EPS_S / 2) == "o"

    def test_slightly_worse_is_not_taken_either(self, monkeypatch) -> None:
        assert self.run(monkeypatch, self.original_score() + refine.IMPROVEMENT_EPS_S / 2) == "o"


class TestStopping:
    def test_two_rounds_without_improvement_end_the_search(self, monkeypatch) -> None:
        orig = analysis("o", TestCalmDetour().stretch(), cost_s=4000.0)
        worse = analysis("w", "1" * 5 + "4" * 4 + "1" * 5 + "3" * 8 + "1" * 18, cost_s=9000.0)
        world = World(monkeypatch, {"o": orig, "w": worse}, [trip_of("w", 6.0)] * 6)
        kept, info = refine.refine(trip_of("o", 4.0), context(rate=0.001))
        assert kept["legs"][0]["shape"] == "o"
        assert info["rounds"] == refine.REFINE_PATIENCE == 2
        assert len(world.requests) == 2

    def test_the_patience_counts_rounds_not_targets(self, monkeypatch) -> None:
        """Each candidate has a new busy stretch, so there is always something to
        exclude: only the patience ends the search, after exactly two rounds that
        do not beat the best."""
        orig = analysis("o", "1" * 5 + "3" * 8 + "1" * 27, cost_s=4000.0)
        worse = {
            name: analysis(name, "1" * 5 + "3" * 8 + "1" * 27, cost_s=9000.0, shift=shift)
            for name, shift in (("w1", 100), ("w2", 200), ("w3", 300), ("w4", 400))
        }
        world = World(monkeypatch, {"o": orig, **worse}, [trip_of(n, 4.0) for n in worse])
        kept, info = refine.refine(trip_of("o", 4.0), context(rate=0.001))
        assert kept["legs"][0]["shape"] == "o"
        assert info["rounds"] == 2 and len(world.requests) == 2

    def test_a_better_candidate_resets_the_patience(self, monkeypatch) -> None:
        orig = analysis("o", "1" * 5 + "3" * 8 + "1" * 27, cost_s=5000.0)
        steps = {
            "w1": analysis("w1", "1" * 5 + "3" * 8 + "1" * 27, cost_s=9000.0, shift=100),
            "b": analysis("b", "1" * 5 + "3" * 8 + "1" * 27, cost_s=4100.0, shift=200),
            "w2": analysis("w2", "1" * 5 + "3" * 8 + "1" * 27, cost_s=9000.0, shift=300),
            "w3": analysis("w3", "1" * 5 + "3" * 8 + "1" * 27, cost_s=9000.0, shift=400),
            "w4": analysis("w4", "1" * 5 + "3" * 8 + "1" * 27, cost_s=9000.0, shift=500),
        }
        world = World(monkeypatch, {"o": orig, **steps}, [trip_of(n, 4.0) for n in steps])
        refine.refine(trip_of("o", 4.0), context(rate=1.0))
        # w1 is worse (1 stale), b is better (reset), w2 and w3 are worse (2 stale): four rounds.
        assert len(world.requests) == 4

    def test_the_exclusions_sent_are_capped_at_what_the_router_takes(self, monkeypatch) -> None:
        shapes = {
            "o": analysis("o", "3" * 200, cost_s=4000.0),
            "c1": analysis("c1", "3" * 200, cost_s=3900.0, shift=300),
            "c2": analysis("c2", "3" * 200, cost_s=3800.0, shift=600),
            "c3": analysis("c3", "3" * 200, cost_s=3700.0, shift=900),
        }
        routes = [trip_of(n, 4.0) for n in ("c1", "c2", "c3", "c3", "c3")]
        world = World(monkeypatch, shapes, routes)
        refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert len(world.requests) >= 3
        sent = [len(r["exclude_locations"]) for r in world.requests]
        assert sent[0] == refine.CALM_POINTS_PER_ROUND
        assert sent[2] == refine.MAX_EXCLUDES < 3 * refine.CALM_POINTS_PER_ROUND

    def test_later_rounds_exclude_the_crossings_too(self, monkeypatch) -> None:
        """Every round takes the red crossings of the route before it, past the first
        too (the PC's check, 2026-10-23: above Default, crossings in the first round only
        kept a 16th St stop sign)."""
        later = (BASE[0] + 0.0009, BASE[1] + 1e-5)
        orig = analysis("o", "1" * 5 + "4" * 4 + "1" * 31, cost_s=4000.0, events=[event(1500.0)])
        step = analysis(
            "s",
            "1" * 15 + "3" * 8 + "1" * 17,
            cost_s=4300.0,
            events=[event(2500.0, 3300.0, approach=later)],
        )
        world = World(monkeypatch, {"o": orig, "s": step}, [trip_of("s", 4.3)] * 3)
        refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert len(world.requests) >= 2
        assert later in set(world.excluded(1)) - set(world.excluded(0))

    def test_a_round_is_not_started_without_the_time_for_it(self, monkeypatch) -> None:
        orig = analysis("o", TestCalmDetour().stretch())
        world = World(monkeypatch, {"o": orig}, [])
        ctx = context(rate=10.0)
        ctx.deadline = routing.Deadline(routing.clock() + refine.REFINE_TRACE_RESERVE_S + 1, 35)
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert (
            info["limited"] == "time" and world.requests == [] and kept["legs"][0]["shape"] == "o"
        )

    def test_a_router_that_stops_answering_keeps_the_best_route_so_far(self, monkeypatch) -> None:
        orig = analysis("o", TestCalmDetour().stretch())
        calm = analysis("c", "1" * 14 + "3" * 8 + "1" * 18, cost_s=4300.0)
        world = World(
            monkeypatch,
            {"o": orig, "c": calm},
            [trip_of("c", 4.4), routing.RouterUnavailable("gone")],
        )
        kept, info = refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert kept["legs"][0]["shape"] == "c" and info["limited"] == "time"
        assert len(world.requests) == 2

    def test_a_route_that_cannot_be_read_is_kept_as_it_is(self, monkeypatch) -> None:
        monkeypatch.setattr(refine, "analyse", lambda trip, ctx, deadline: None)
        kept, info = refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert kept == trip_of("o", 4.0) and info["limited"] == "untraceable"

    def test_a_budget_gone_before_the_first_reading_keeps_the_route(self, monkeypatch) -> None:
        def out_of_time(trip, ctx, deadline):
            raise routing.DeadlineExceeded("no time")

        monkeypatch.setattr(refine, "analyse", out_of_time)
        kept, info = refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert kept == trip_of("o", 4.0) and info["limited"] == "time"

    def test_the_most_exclusions_are_under_the_routers_limit(self) -> None:
        assert refine.MAX_EXCLUDES <= 200
        assert refine.CALM_POINTS_PER_ROUND <= refine.MAX_EXCLUDES

    def test_a_full_list_ends_the_search_rather_than_asking_again(self, monkeypatch) -> None:
        """Review r1, SHOULD_FIX 3: once the list is at the router's limit, a
        new round would only send it again."""
        shapes = {
            "o": analysis("o", "3" * 200, cost_s=4000.0),
            "c1": analysis("c1", "3" * 200, cost_s=3900.0, shift=300),
            "c2": analysis("c2", "3" * 200, cost_s=3800.0, shift=600),
            "c3": analysis("c3", "3" * 200, cost_s=3700.0, shift=900),
        }
        routes = [trip_of(n, 4.0) for n in ("c1", "c2", "c3", "c3", "c3")]
        world = World(monkeypatch, shapes, routes)
        _kept, info = refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert len(world.requests) == 3
        assert info["limited"] == "excludes"
        sent = [tuple(world.excluded(n)) for n in range(len(world.requests))]
        assert len(set(sent)) == len(sent), "no exclusion list is sent twice"

    def test_the_same_set_is_never_sent_twice_in_another_order(self, monkeypatch) -> None:
        """Round 1's full ask is refused and its LTS 4 ask taken; round 2's ask,
        the same points in another order, is not sent again."""
        orig = analysis("o", "1" * 5 + "44" + "33" + "1" * 31, cost_s=9000.0)
        c1 = analysis("c1", "1" * 7 + "33" + "44" + "1" * 29, cost_s=8000.0)
        c2 = analysis("c2", "1" * 7 + "33" + "1" * 31, cost_s=7000.0)
        world = World(
            monkeypatch,
            {"o": orig, "c1": c1, "c2": c2},
            [
                trip_of("c1", 4.0),
                routing.RouterRefused(400, 442, "no path"),
                trip_of("c2", 4.0),
                routing.RouterRefused(400, 442, "no path"),
            ],
        )
        refine.refine(trip_of("o", 4.0), context(rate=10.0))
        sent = [frozenset(world.excluded(n)) for n in range(len(world.requests))]
        assert len(sent) == 3
        assert len(set(sent)) == 3

    def test_the_same_list_is_never_sent_twice(self, monkeypatch) -> None:
        """A reduced ask that equals one already sent is not asked again."""
        orig = analysis("o", "1" * 5 + "4" * 4 + "3" * 4 + "1" * 27)
        world = World(
            monkeypatch,
            {"o": orig},
            [
                routing.RouterRefused(400, 442, "no path"),
                routing.RouterRefused(400, 442, "no path"),
            ],
        )
        refine.refine(trip_of("o", 4.0), context(rate=10.0))
        sent = [tuple(world.excluded(n)) for n in range(len(world.requests))]
        assert len(set(sent)) == len(sent)


class TestUnreadJunctions:
    def test_a_candidate_whose_junctions_could_not_be_read_is_not_taken(self, monkeypatch) -> None:
        """Review r1, SHOULD_FIX 4: it would score as having no crossings at all."""
        orig = analysis("o", "1" * 5 + "4" * 4 + "1" * 31, events=[event(1500.0)])
        unread = analysis("u", "1" * 40, cost_s=3000.0, events=None)
        World(monkeypatch, {"o": orig, "u": unread}, [trip_of("u", 4.0)] * 3)
        kept, info = refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert kept["legs"][0]["shape"] == "o"
        assert info["rounds"] >= 1

    def test_the_same_candidate_read_is_taken(self, monkeypatch) -> None:
        orig = analysis("o", "1" * 5 + "4" * 4 + "1" * 31, events=[event(1500.0)])
        read = analysis("r", "1" * 40, cost_s=3000.0, events=[])
        World(monkeypatch, {"o": orig, "r": read}, [trip_of("r", 4.0)] * 3)
        kept, _info = refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert kept["legs"][0]["shape"] == "r"


class TestNoLimitOfItsOwn:
    """Review r2, SHOULD_FIX 3: the search runs inside an API routing request,
    which holds one of the deployment's `ROUTING_CONCURRENCY` advisory-lock
    slots, so it has no slot of its own; round 1's lock files were dropped."""

    def test_the_search_takes_no_slot_and_writes_no_file(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
        orig = analysis("o", "1" * 5 + "4" * 4 + "1" * 31, events=[event(1500.0)])
        calm = analysis("c", "1" * 50, cost_s=3000.0, events=[])
        world = World(monkeypatch, {"o": orig, "c": calm}, [trip_of("c", 5.0)] * 3)
        kept, info = refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert world.requests and kept["legs"][0]["shape"] == "c"
        assert info["limited"] != "busy"
        assert list(tmp_path.iterdir()) == []
        for name in ("search_slot", "CALM_SLOT_DIR", "CALM_SEARCHES_PER_HOST"):
            assert not hasattr(refine, name)

    def test_a_long_ride_never_runs_it(self) -> None:
        """Long rides have a pool of their own (`LONG_ROUTING_IN_FLIGHT`); they
        do not search, so every search is inside a `ROUTING_CONCURRENCY` slot."""
        deadline = routing.Deadline(routing.clock() + 60, 30)
        points = [[-77.0, 38.9], [-77.01, 38.91]]
        assert routing._refine_limit("default", points, True, False, deadline) == "long_ride"
        assert routing._refine_limit("default", points, False, False, deadline) is None


class TestTargets:
    def test_one_point_per_edge_along_a_busy_stretch(self) -> None:
        a = analysis("a", "1" * 10 + "3" * 20 + "1" * 10)
        ctx = context(rate=10.0)
        targets = refine.calm_targets(a, ctx)
        assert targets and all(t.tier == 3 for t in targets)
        # 100 m pieces sampled at least CALM_SAMPLE_M apart: every piece here.
        assert len(targets) == 20

    def test_a_long_stretch_is_thinned_to_the_round_limit(self) -> None:
        a = analysis("a", "1" * 10 + "4" * 200 + "1" * 10)
        assert len(refine.calm_targets(a, context(rate=10.0))) == refine.CALM_POINTS_PER_ROUND

    def test_min_tier_leaves_the_lts3_for_later(self) -> None:
        a = analysis("a", "1" * 10 + "3" * 5 + "4" * 5 + "5" * 5 + "1" * 15)
        assert {t.tier for t in refine.calm_targets(a, context(), min_tier=4)} == {4, 5}
        assert {t.tier for t in refine.calm_targets(a, context(), min_tier=3)} == {3, 4, 5}

    def test_the_ends_and_the_vias_are_protected(self) -> None:
        a = analysis("a", "3" * 40)
        a.via_m = [2000.0]
        targets = refine.calm_targets(a, context())
        positions = sorted((t.point[0] - BASE[0]) / 1e-5 + 100 for t in targets)
        slack = 1e-3
        assert positions
        assert all(
            refine.ENDPOINT_CLEARANCE_M - slack <= p <= 4000 - refine.ENDPOINT_CLEARANCE_M + slack
            for p in positions
        )
        assert all(abs(p - 2000.0) >= refine.ENDPOINT_CLEARANCE_M - slack for p in positions)

    def test_quiet_roads_are_never_targets(self) -> None:
        assert refine.calm_targets(analysis("a", "12" * 20), context(rate=10.0)) == []

    def test_the_points_are_the_edges_interpolated_middles(self) -> None:
        """Review r1, SHOULD_FIX 1: never a vertex at a node."""
        a = analysis("a", "1" * 10 + "3" * 20 + "1" * 10)
        middle = (BASE[0] + 0.0155, BASE[1] + 2e-6)
        a.marks = [(1550.0, *middle, 300.0)]
        assert refine.calm_targets(a, context(rate=10.0)) == [refine.Target(middle, 3)]

    def test_a_short_edges_middle_is_too_near_its_nodes(self) -> None:
        a = analysis("a", "1" * 10 + "3" * 20 + "1" * 10)
        a.marks = [(1550.0, BASE[0] + 0.0155, BASE[1], refine.CALM_MIN_EDGE_M - 1)]
        assert refine.calm_targets(a, context(rate=10.0)) == []

    def test_the_tier_is_the_one_under_the_middle(self) -> None:
        a = analysis("a", "1" * 10 + "3" * 10 + "4" * 10 + "1" * 10)
        a.marks = [(1550.0, 0.1, 0.1, 100.0), (2550.0, 0.2, 0.2, 100.0), (3550.0, 0.3, 0.3, 100.0)]
        assert [t.tier for t in refine.calm_targets(a, context(rate=10.0))] == [3, 4]

    def test_no_pieces_no_targets(self) -> None:
        a = analysis("a", "1")
        a.pieces, a.classes = [], []
        assert refine.calm_targets(a, context(rate=10.0)) == []


class TestWideSearch:
    """OWNER-DECISIONS 187, an exploration: candidates through points off the
    straight line, which the nested exclusion rounds cannot reach."""

    def wide_context(self, rate=10.0) -> refine.Context:
        ctx = context(rate=rate)
        ctx.request["locations"] = [
            {"lon": BASE[0], "lat": BASE[1]},
            {"lon": BASE[0] + 0.1, "lat": BASE[1]},
        ]
        ctx.points = [[BASE[0], BASE[1]], [BASE[0] + 0.1, BASE[1]]]
        ctx.wide = True
        return ctx

    def test_off_unless_the_owner_turns_it_on(self, monkeypatch) -> None:
        assert refine.WIDE_SEARCH_FROM_RATE is None
        assert not refine.wide_search_for(1e9)
        monkeypatch.setattr(refine, "WIDE_SEARCH_FROM_RATE", 10.0)
        assert refine.wide_search_for(10.0) and not refine.wide_search_for(9.9)

    def test_the_points_are_either_side_of_the_middle(self) -> None:
        span_lon = 0.1
        points = refine.wide_points([[BASE[0], BASE[1]], [BASE[0] + span_lon, BASE[1]]])
        assert len(points) == len(refine.WIDE_OFFSETS)
        for (lon, lat), offset in zip(points, refine.WIDE_OFFSETS, strict=True):
            assert lon == pytest.approx(BASE[0] + span_lon / 2, abs=1e-9)
            # Going east, left is north.
            assert (lat > BASE[1]) == (offset > 0)
        north = sorted(lat for _lon, lat in points)
        assert north[0] < north[1] < BASE[1] < north[2] < north[3]

    def test_a_short_span_has_no_room(self) -> None:
        assert refine.wide_points([[BASE[0], BASE[1]], [BASE[0] + 0.01, BASE[1]]]) == []

    def test_each_point_is_asked_as_a_through_location_and_the_best_kept(self, monkeypatch) -> None:
        orig = analysis("o", "1" * 10 + "3" * 10 + "1" * 20, cost_s=4000.0)
        # The exclusion rounds find nothing better ...
        worse = analysis("w", "1" * 10 + "3" * 10 + "1" * 20, cost_s=9000.0, shift=100)
        # ... and the second wide point is calm.
        wide_calm = analysis("c", "1" * 50, cost_s=4800.0, shift=300)
        wide_busy = analysis("b", "1" * 10 + "4" * 10 + "1" * 30, cost_s=4100.0, shift=600)
        routes = [trip_of("w", 4.0), trip_of("w", 4.0)] + [
            trip_of(n, 5.0) for n in ("b", "c", "b", "b")
        ]
        world = World(monkeypatch, {"o": orig, "w": worse, "c": wide_calm, "b": wide_busy}, routes)
        kept, info = refine.refine(trip_of("o", 4.0), self.wide_context())
        assert kept["legs"][0]["shape"] == "c"
        assert info["wide"] == {"asked": 4, "taken": True}
        wide_asks = [r for r in world.requests if len(r["locations"]) == 3]
        assert len(wide_asks) == 4
        assert all(r["locations"][1]["type"] == "through" for r in wide_asks)
        assert all("exclude_locations" not in r and "alternates" not in r for r in wide_asks)

    def test_a_busier_wide_route_is_never_taken(self, monkeypatch) -> None:
        orig = analysis("o", "1" * 10 + "3" * 10 + "1" * 20, cost_s=4000.0)
        busy = analysis("b", "1" * 10 + "4" * 10 + "1" * 20, cost_s=100.0, shift=100)
        routes = [refine_none for refine_none in [routing.RouterRefused(400, 442, "no path")] * 2]
        routes += [trip_of("b", 4.0)] * 4
        World(monkeypatch, {"o": orig, "b": busy}, routes)
        kept, info = refine.refine(trip_of("o", 4.0), self.wide_context(rate=0.0))
        assert kept["legs"][0]["shape"] == "o"
        assert info["wide"] == {"asked": 4, "taken": False}

    def wide_world(self, monkeypatch, wide_cost: float, events=NO_EVENTS):
        orig = analysis("o", "1" * 40, cost_s=4000.0)
        wide = analysis("w", "1" * 40, cost_s=wide_cost, shift=100, events=events)
        World(monkeypatch, {"o": orig, "w": wide}, [trip_of("w", 4.0)] * 4)
        kept, info = refine.refine(trip_of("o", 4.0), self.wide_context(rate=0.0))
        return kept["legs"][0]["shape"], info

    def test_a_wide_route_must_beat_the_best_by_the_margin(self, monkeypatch) -> None:
        shape, _info = self.wide_world(monkeypatch, 4000.0 - refine.IMPROVEMENT_EPS_S / 2)
        assert shape == "o"
        shape, info = self.wide_world(monkeypatch, 4000.0 - refine.IMPROVEMENT_EPS_S - 1)
        assert shape == "w" and info["wide"]["taken"]

    def test_a_wide_route_that_rides_out_and_back_is_not_taken(self, monkeypatch) -> None:
        orig = analysis("o", "1" * 40, cost_s=4000.0)
        spur = doubling_back("w", spur=8, cost_s=1000.0)
        World(monkeypatch, {"o": orig, "w": spur}, [trip_of("w", 4.8)] * 4)
        kept, info = refine.refine(trip_of("o", 4.0), self.wide_context(rate=0.0))
        assert kept["legs"][0]["shape"] == "o" and not info["wide"]["taken"]

    def test_each_wide_route_is_held_to_the_route_it_started_from(self, monkeypatch) -> None:
        # The first point is taken with 40 m of retrace; the second, with 80 m, is past
        # the starting route by more than the slack, though not past the first's.
        orig = analysis("o", "1" * 40, cost_s=4000.0)
        first = analysis("a", "1" * 40, cost_s=3000.0, shift=100)
        second = analysis("b", "1" * 40, cost_s=2000.0, shift=200)
        retraced = {id(first): 40.0, id(second): 80.0}
        monkeypatch.setattr(refine, "retrace_m", lambda read: retraced.get(id(read), 0.0))
        routes = [trip_of("a", 4.0)] + [trip_of("b", 4.0)] * 3
        World(monkeypatch, {"o": orig, "a": first, "b": second}, routes)
        kept, _info = refine.refine(trip_of("o", 4.0), self.wide_context(rate=0.0))
        assert kept["legs"][0]["shape"] == "a"

    def test_a_wide_route_that_retraces_no_more_than_its_start_is_taken(self, monkeypatch) -> None:
        orig = analysis("o", "1" * 40, cost_s=4000.0)
        wide = analysis("w", "1" * 40, cost_s=3000.0, shift=100)
        retraced = {id(orig): 300.0, id(wide): 300.0}
        monkeypatch.setattr(refine, "retrace_m", lambda read: retraced.get(id(read), 0.0))
        World(monkeypatch, {"o": orig, "w": wide}, [trip_of("w", 4.0)] * 4)
        kept, _info = refine.refine(trip_of("o", 4.0), self.wide_context(rate=0.0))
        assert kept["legs"][0]["shape"] == "w"

    def test_a_wide_route_whose_junctions_were_not_read_is_not_taken(self, monkeypatch) -> None:
        shape, info = self.wide_world(monkeypatch, 1000.0, events=None)
        assert shape == "o" and not info["wide"]["taken"]

    def test_not_asked_without_the_time(self, monkeypatch) -> None:
        orig = analysis("o", "1" * 40)
        world = World(monkeypatch, {"o": orig}, [])
        ctx = self.wide_context(rate=0.0)
        ctx.deadline = routing.Deadline(routing.clock() + refine.REFINE_TRACE_RESERVE_S + 1, 35)
        _kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert world.requests == [] and info["wide"] == {"asked": 0, "taken": False}


class AlternatesWorld(World):
    """A World whose router gives alternatives where they are asked for: `alternates`
    is what the ask with `alternates` gets after its first trip (trips, or an
    exception for the whole ask)."""

    def __init__(self, monkeypatch, analyses: dict, routes: list, alternates) -> None:
        super().__init__(monkeypatch, analyses, routes)
        self.alternates = alternates

    def call(self, variant, endpoint, payload, deadline):
        if "alternates" not in payload:
            return super().call(variant, endpoint, payload, deadline)
        self.requests.append(payload)
        if isinstance(self.alternates, Exception):
            raise self.alternates
        first, *others = self.alternates
        return {"trip": first, "alternates": [{"trip": t} for t in others]}


class TestRouterAlternates:
    """OWNER-DECISIONS 435: "Yes, rank alternatives by our own stress measures". The calm
    search also asks for the router's own alternatives and ranks them with its first
    route and the detours, by the same rule and the same guards."""

    BUSY = "1" * 10 + "3" * 20 + "1" * 10

    def ctx(self, rate=10.0, stops=0, **kwargs) -> refine.Context:
        ctx = context(rate=rate, **kwargs)
        ctx.request = {k: v for k, v in ctx.request.items() if k != "alternates"}
        ctx.request["locations"] = [
            {"lon": BASE[0], "lat": BASE[1]},
            *({"lon": BASE[0] + 0.01 * (i + 1), "lat": BASE[1]} for i in range(stops)),
            {"lon": BASE[0] + 0.04, "lat": BASE[1]},
        ]
        ctx.rank_alternates = True
        return ctx

    def asks(self, world) -> list[dict]:
        return [r for r in world.requests if "alternates" in r]

    def test_the_answers_own_first_route_is_ranked_where_it_differs(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY, cost_s=4000.0)
        alt = analysis("a", "1" * 40, cost_s=4100.0, shift=200)
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "a": alt},
            [routing.RouterRefused(400, 442, "")] * 2,
            [trip_of("a", 4.0)],
        )
        kept, info = refine.refine(trip_of("o", 4.0), self.ctx())
        assert kept["legs"][0]["shape"] == "a" and info["alternates"]["taken"]

    def test_a_reading_that_runs_out_ends_the_readings(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        late = analysis("b", "1" * 40, cost_s=100.0, shift=300)
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "b": late},
            [routing.RouterRefused(400, 442, "")] * 2,
            [trip_of("o", 4.0), trip_of("x", 4.0), trip_of("b", 4.0)],
        )
        stub = refine.analyse

        def analyse(trip, ctx, deadline):
            if trip["legs"][0]["shape"] == "x":
                raise routing.RouterUnavailable("down")
            return stub(trip, ctx, deadline)

        monkeypatch.setattr(refine, "analyse", analyse)
        kept, info = refine.refine(trip_of("o", 4.0), self.ctx())
        assert kept["legs"][0]["shape"] == "o"
        assert info["alternates"] == {"given": 1, "ranked": 0, "taken": False, "limited": "time"}

    def test_the_lts4_hold_refuses_one_the_exposure_allows(self, monkeypatch) -> None:
        """On a stress-averse ride (OWNER-DECISIONS 250): less weighted exposure, but LTS 4
        the router's first route did not have."""
        orig = analysis("o", self.BUSY, cost_s=4000.0)
        lts4 = analysis("f", "1" * 35 + "4" * 5, cost_s=4000.0, shift=200)
        assert lts4.exposure_m < orig.exposure_m
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "f": lts4},
            [routing.RouterRefused(400, 442, "")] * 4,
            [trip_of("o", 4.0), trip_of("f", 4.0)],
        )
        ctx = self.ctx()
        ctx.exposure = presets.EXPOSURE_STRESS_AVERSE
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "o" and info["alternates"]["ranked"] == 0

    # A much faster way on Everyday (Stephen, 2026-12-27): 4 km with 4 pieces of LTS 3 more.
    SLOW = "1" * 20 + "2" * 20
    FASTER = "1" * 36 + "3" * 4

    def faster(self, monkeypatch, tiers=FASTER, time_s=1000.0, on=True, events=()) -> str:
        """The route kept: "o", the router's own (30 min), or "a", its alternative."""
        orig = dataclasses.replace(analysis("o", self.SLOW), time_s=1200.0, junction_delay_s=600.0)
        alt = dataclasses.replace(
            analysis("a", tiers, cost_s=4100.0, events=list(events), shift=200), time_s=time_s
        )
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "a": alt},
            [routing.RouterRefused(400, 442, "")] * 4,
            [trip_of("o", 4.0), trip_of("a", 4.0)],
        )
        ctx = self.ctx(rate=0.0)
        ctx.faster_way = on
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        name = kept["legs"][0]["shape"]
        assert info["alternates"]["taken"] == (name == "a")
        return name

    def test_a_much_faster_way_may_add_a_little_lts3(self, monkeypatch) -> None:
        assert self.faster(monkeypatch) == "a"

    def test_traffic_wins_where_the_rule_is_off(self, monkeypatch) -> None:
        assert self.faster(monkeypatch, on=False) == "o"

    @pytest.mark.parametrize(
        ("change", "why"),
        [
            ({"time_s": 1600.0}, "saves under five minutes"),
            ({"tiers": "1" * 35 + "3" * 5}, "adds more than a quarter mile of LTS 3"),
            ({"tiers": "1" * 39 + "4"}, "adds LTS 4"),
            ({"tiers": "1" * 19 + "2" * 21}, "has less LTS 1"),
            ({"events": [event(2000.0, 5000.0)]}, "adds a red junction"),
        ],
    )
    def test_a_faster_way_out_of_its_bounds_is_not_taken(self, monkeypatch, change, why) -> None:
        assert self.faster(monkeypatch, **change) == "o", why

    def test_the_bounds_are_the_first_routes_not_the_last_taken(self, monkeypatch) -> None:
        def way(name, lts3, time_s, shift):
            tiers = "1" * (40 - lts3) + "3" * lts3
            return dataclasses.replace(
                analysis(name, tiers, cost_s=4100.0, shift=shift), time_s=time_s
            )

        orig = dataclasses.replace(analysis("o", self.SLOW), time_s=1200.0, junction_delay_s=600.0)
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "a": way("a", 3, 1300.0, 200), "b": way("b", 7, 900.0, 400)},
            [routing.RouterRefused(400, 442, "")] * 4,
            [trip_of("o", 4.0), trip_of("a", 4.0), trip_of("b", 4.0)],
        )
        ctx = self.ctx(rate=0.0)
        ctx.faster_way = True
        kept, _info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "a"

    def test_a_round_cannot_give_the_time_back(self, monkeypatch) -> None:
        first = []

        def back(trip, best, *args):
            orig = dataclasses.replace(analysis("o", self.SLOW), time_s=1200.0)
            first.append(trip["legs"][0]["shape"])
            return dataclasses.replace(orig, junction_delay_s=600.0), trip_of("o", 4.0)

        monkeypatch.setattr(refine, "_search", back)
        assert self.faster(monkeypatch) == "a"
        assert first == ["a"]

    def test_a_known_hazard_road_counts_as_lts4(self) -> None:
        orig = dataclasses.replace(analysis("o", self.SLOW), time_s=1200.0, junction_delay_s=600.0)
        alt = dataclasses.replace(analysis("a", self.FASTER), time_s=1000.0)
        assert refine.much_faster(alt, orig)
        priced = [routing.PieceClass("4", "none"), *alt.classes[1:]]
        assert not refine.much_faster(dataclasses.replace(alt, classes=priced), orig)

    def test_no_more_avoid_junction_and_a_tenth_of_the_trip_saved(self) -> None:
        orig = dataclasses.replace(analysis("o", self.SLOW), time_s=1200.0, junction_delay_s=600.0)
        alt = dataclasses.replace(analysis("a", self.FASTER), time_s=1000.0)
        assert refine.much_faster(alt, orig)
        avoid = dataclasses.replace(alt, avoid_junction_m=alt.avoid_junction_m + 100.0)
        assert not refine.much_faster(avoid, orig)
        # 400 s of 6,000 is under a tenth; 700 is over it.
        long = dataclasses.replace(orig, time_s=5400.0)
        assert not refine.much_faster(dataclasses.replace(alt, time_s=5600.0), long)
        assert refine.much_faster(dataclasses.replace(alt, time_s=5300.0), long)

    def test_unrated_way_does_not_pass_as_calm(self) -> None:
        orig = dataclasses.replace(analysis("o", self.SLOW), time_s=1200.0, junction_delay_s=600.0)
        alt = dataclasses.replace(analysis("a", self.FASTER), time_s=1000.0)
        unrated = [routing.PieceClass("unknown", "none") if c[0] == "3" else c for c in alt.classes]
        assert refine.much_faster(alt, orig)
        assert not refine.much_faster(dataclasses.replace(alt, classes=unrated), orig)

    def test_added_steepness_comes_off_the_time_saved(self) -> None:
        """Everyday starts left of the hills slider's middle: a steep way is no shortcut."""
        orig = dataclasses.replace(analysis("o", self.SLOW), time_s=1200.0, junction_delay_s=600.0)
        alt = dataclasses.replace(analysis("a", self.FASTER), time_s=1000.0)
        spare_s = refine.door_s(orig) - refine.door_s(alt) - 300.0
        steep = dataclasses.replace(alt, steep_s=spare_s + 1.0)
        assert refine.much_faster(dataclasses.replace(alt, steep_s=spare_s - 1.0), orig)
        assert not refine.much_faster(steep, orig)
        assert refine.much_faster(steep, dataclasses.replace(orig, steep_s=spare_s))

    def test_of_two_faster_ways_the_less_steep_wins(self, monkeypatch) -> None:
        orig = dataclasses.replace(analysis("o", self.SLOW), time_s=1200.0, junction_delay_s=600.0)
        flat, steep = (
            dataclasses.replace(
                analysis(name, self.FASTER, cost_s=4100.0, shift=shift),
                time_s=time_s,
                steep_s=price,
            )
            for name, shift, time_s, price in (("a", 200, 1010.0, 0.0), ("b", 400, 1000.0, 200.0))
        )
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "a": flat, "b": steep},
            [routing.RouterRefused(400, 442, "")] * 4,
            [trip_of("o", 4.0), trip_of("a", 4.0), trip_of("b", 4.0)],
        )
        ctx = self.ctx(rate=0.0)
        ctx.faster_way = True
        kept, _info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "a"

    def test_none_is_asked_where_junctions_cost_little(self, monkeypatch) -> None:
        orig = dataclasses.replace(analysis("o", self.SLOW), junction_delay_s=299.0)
        world = AlternatesWorld(monkeypatch, {"o": orig}, [routing.RouterRefused(400, 442, "")], [])
        ctx = self.ctx(rate=0.0)
        ctx.faster_way = True
        _kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert "alternates" not in info
        assert not any("alternates" in request for request in world.requests)

    def test_a_little_more_exposure_is_within_the_tolerance(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        near = dataclasses.replace(
            analysis("n", self.BUSY, shift=200), exposure_m=orig.exposure_m + 40.0
        )
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "n": near},
            [routing.RouterRefused(400, 442, "")] * 2,
            [trip_of("o", 4.0), trip_of("n", 4.0)],
        )
        _kept, info = refine.refine(trip_of("o", 4.0), self.ctx())
        assert info["alternates"]["ranked"] == 1

    def test_the_ask_and_the_readings_have_their_own_limits(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        alt = analysis("a", self.BUSY, shift=200)
        world = AlternatesWorld(
            monkeypatch,
            {"o": orig, "a": alt},
            [routing.RouterRefused(400, 442, "")] * 2,
            [trip_of("o", 4.0), trip_of("a", 4.0)],
        )
        asked, read = [], []
        call, stub = world.call, refine.analyse

        def spy_call(variant, endpoint, payload, deadline):
            if "alternates" in payload:
                asked.append(deadline.per_call_s)
            return call(variant, endpoint, payload, deadline)

        def spy_read(trip, ctx, deadline):
            read.append(deadline)
            return stub(trip, ctx, deadline)

        monkeypatch.setattr(routing, "_call", spy_call)
        monkeypatch.setattr(refine, "analyse", spy_read)
        ctx = self.ctx()
        started = routing.clock()
        refine.refine(trip_of("o", 4.0), ctx)
        assert asked == [routing.ALTERNATES_TIMEOUT_S] < [ctx.deadline.per_call_s]
        assert read[-1].per_call_s == ctx.deadline.per_call_s
        # The reading ends where the ask does, a round's reserve before the search's end.
        assert read[-1].at == pytest.approx(
            started + refine.REFINE_BUDGET_S - refine.ALTERNATES_ROUND_RESERVE_S, abs=0.5
        )

    def test_a_short_request_limit_holds_for_the_ask(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        world = AlternatesWorld(
            monkeypatch, {"o": orig}, [routing.RouterRefused(400, 442, "")] * 2, [trip_of("o", 4.0)]
        )
        asked = []
        call = world.call

        def spy_call(variant, endpoint, payload, deadline):
            if "alternates" in payload:
                asked.append(deadline.per_call_s)
            return call(variant, endpoint, payload, deadline)

        monkeypatch.setattr(routing, "_call", spy_call)
        ctx = self.ctx()
        ctx.deadline = routing.Deadline(ctx.deadline.at, 5)
        refine.refine(trip_of("o", 4.0), ctx)
        assert asked == [5]

    def test_off_unless_the_plan_asks(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        world = AlternatesWorld(monkeypatch, {"o": orig}, [routing.RouterRefused(400, 442, "")], [])
        ctx = self.ctx()
        ctx.rank_alternates = False
        _kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert self.asks(world) == [] and "alternates" not in info

    def test_asked_once_for_the_services_most_with_no_exclusions(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        world = AlternatesWorld(
            monkeypatch, {"o": orig}, [routing.RouterRefused(400, 442, "")] * 2, [trip_of("o", 4.0)]
        )
        ctx = self.ctx()
        ctx.request["exclude_locations"] = [{"lon": BASE[0], "lat": BASE[1]}]
        _kept, info = refine.refine(trip_of("o", 4.0), ctx)
        (ask,) = self.asks(world)
        assert ask["alternates"] == refine.ROUTER_ALTERNATES == 3
        assert "exclude_locations" not in ask
        assert world.requests[0] is ask, "before the exclusion rounds"
        # The router's first route again is not an alternative.
        assert info["alternates"] == {"given": 0, "ranked": 0, "taken": False, "limited": None}

    def test_a_calmer_alternative_is_taken_and_the_rounds_start_from_it(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY, cost_s=4000.0)
        # Calmer than the first route, with a little LTS 3 of its own elsewhere.
        alt = analysis("a", "1" * 30 + "3" * 5 + "1" * 5, cost_s=4100.0, shift=200)
        world = AlternatesWorld(
            monkeypatch,
            {"o": orig, "a": alt},
            [routing.RouterRefused(400, 442, "")] * 2,
            [trip_of("o", 4.0), trip_of("a", 4.0)],
        )
        kept, info = refine.refine(trip_of("o", 4.0), self.ctx())
        assert kept["legs"][0]["shape"] == "a"
        assert info["alternates"] == {"given": 1, "ranked": 1, "taken": True, "limited": None}
        # The first round excludes the alternative's busy stretch, not the first route's.
        lons = [lon for lon, _lat in world.excluded(1)]
        assert lons and all(lon >= BASE[0] + 200 * 100 * 1e-5 - 1e-9 for lon in lons)
        assert info["exposure_before_m"] == orig.exposure_m
        assert info["exposure_after_m"] == alt.exposure_m

    def test_the_slider_sets_the_trade_against_distance(self, monkeypatch) -> None:
        """The same rule as every candidate's (`better`): below the top of the slider the
        rate prices the LTS 3 an alternative avoids against what it adds."""
        orig = analysis("o", self.BUSY, cost_s=4000.0)
        # 2,000 m of LTS 3 avoided for 2,000 s more of the router's cost.
        alt = analysis("a", "1" * 60, cost_s=6000.0, shift=200)

        def kept_at(rate):
            AlternatesWorld(
                monkeypatch,
                {"o": orig, "a": alt},
                [routing.RouterRefused(400, 442, "")] * 2,
                [trip_of("o", 4.0), trip_of("a", 6.0)],
            )
            return refine.refine(trip_of("o", 4.0), self.ctx(rate=rate))[0]["legs"][0]["shape"]

        # 2,000 m x QUIET_COST (0.5) x rate against 2,000 s: taken above a rate of 2.
        assert kept_at(1.5) == "o"
        assert kept_at(2.5) == "a"

    def test_a_busier_alternative_is_never_taken(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY, cost_s=4000.0)
        # Cheaper for the router, but LTS 4 in place of LTS 3: Traffic wins.
        busy = analysis("b", "1" * 10 + "4" * 20 + "1" * 10, cost_s=100.0, shift=200)
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "b": busy},
            [routing.RouterRefused(400, 442, "")] * 2,
            [trip_of("o", 4.0), trip_of("b", 4.0)],
        )
        kept, info = refine.refine(trip_of("o", 4.0), self.ctx(rate=0.585))
        assert kept["legs"][0]["shape"] == "o"
        assert info["alternates"] == {"given": 1, "ranked": 0, "taken": False, "limited": None}

    def test_one_whose_junctions_were_not_read_is_not_taken(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        unread = analysis("u", "1" * 40, cost_s=100.0, shift=200, events=None)
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "u": unread},
            [routing.RouterRefused(400, 442, "")] * 2,
            [trip_of("o", 4.0), trip_of("u", 4.0)],
        )
        kept, info = refine.refine(trip_of("o", 4.0), self.ctx())
        assert kept["legs"][0]["shape"] == "o" and info["alternates"]["ranked"] == 0

    def test_one_past_the_ceiling_is_not_even_read(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        world = AlternatesWorld(
            monkeypatch,
            {"o": orig},
            [routing.RouterRefused(400, 442, "")] * 10,
            [trip_of("o", 4.0), trip_of("far", 9.0)],
        )
        _kept, info = refine.refine(trip_of("o", 4.0), self.ctx(maxcalm=True, ceiling_m=6000.0))
        assert info["alternates"] == {"given": 1, "ranked": 0, "taken": False, "limited": None}
        assert self.asks(world)

    def test_at_the_top_they_join_the_routes_offered(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        alt = analysis("a", self.BUSY, cost_s=4100.0, shift=200)
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "a": alt},
            [routing.RouterRefused(400, 442, "")] * 10,
            [trip_of("o", 4.0), trip_of("a", 4.0)],
        )
        ctx = self.ctx(maxcalm=True, ceiling_m=8000.0)
        ctx.options = []
        refine.refine(trip_of("o", 4.0), ctx)
        assert [t["legs"][0]["shape"] for t, _r in ctx.options] == ["o", "a"]

    def test_not_asked_on_a_plan_with_stops(self, monkeypatch) -> None:
        """Valhalla gives alternatives between two locations only."""
        orig = analysis("o", self.BUSY)
        world = AlternatesWorld(monkeypatch, {"o": orig}, [routing.RouterRefused(400, 442, "")], [])
        _kept, info = refine.refine(trip_of("o", 4.0), self.ctx(stops=1))
        assert self.asks(world) == [] and "alternates" not in info

    def test_not_asked_without_the_time(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        world = AlternatesWorld(monkeypatch, {"o": orig}, [], [])
        ctx = self.ctx()
        ctx.deadline = routing.Deadline(routing.clock() + refine.REFINE_TRACE_RESERVE_S + 1, 35)
        _kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert world.requests == [] and "alternates" not in info

    def test_a_refusal_leaves_the_search_to_its_rounds(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY, cost_s=4000.0)
        calm = analysis("c", "1" * 50, cost_s=4100.0, shift=200)
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "c": calm},
            [trip_of("c", 5.0)] * 3,
            routing.RouterRefused(400, 442, "no path"),
        )
        kept, info = refine.refine(trip_of("o", 4.0), self.ctx())
        assert kept["legs"][0]["shape"] == "c" and info["rounds"] >= 1
        assert info["alternates"] == {"given": 0, "ranked": 0, "taken": False, "limited": None}
        assert info["limited"] is None

    def test_an_ask_that_fails_says_so_and_the_rounds_still_run(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY, cost_s=4000.0)
        calm = analysis("c", "1" * 50, cost_s=4100.0, shift=200)
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "c": calm},
            [trip_of("c", 5.0)] * 3,
            routing.RouterUnavailable("down"),
        )
        kept, info = refine.refine(trip_of("o", 4.0), self.ctx())
        assert info["alternates"]["limited"] == "time"
        # The search itself was not cut short: its rounds ran and found the calm route.
        assert kept["legs"][0]["shape"] == "c" and info["limited"] is None

    def test_a_round_is_always_left_the_time_to_run(self, monkeypatch) -> None:
        """The ask and its readings end ALTERNATES_ROUND_RESERVE_S before the search's
        own end (operations and correctness reviews: an 18 s ask could take the whole
        14 s budget, leaving no round)."""
        orig = analysis("o", self.BUSY)
        world = AlternatesWorld(
            monkeypatch, {"o": orig}, [routing.RouterRefused(400, 442, "")] * 2, [trip_of("o", 4.0)]
        )
        deadlines = []
        call = world.call

        def spy(variant, endpoint, payload, deadline):
            deadlines.append(("alternates" in payload, deadline))
            return call(variant, endpoint, payload, deadline)

        monkeypatch.setattr(routing, "_call", spy)
        now = routing.clock()
        refine.refine(trip_of("o", 4.0), self.ctx())
        (ask,) = [d for alt, d in deadlines if alt]
        (first_round,) = [d for alt, d in deadlines if not alt][:1]
        assert refine.ALTERNATES_ROUND_RESERVE_S > refine.REFINE_ROUND_MIN_S
        assert first_round.at - ask.at == pytest.approx(refine.ALTERNATES_ROUND_RESERVE_S)
        assert ask.at <= now + refine.REFINE_BUDGET_S - refine.REFINE_ROUND_MIN_S + 0.5

    def test_an_ask_that_times_out_at_its_end_still_leaves_a_round(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY, cost_s=4000.0)
        calm = analysis("c", "1" * 50, cost_s=4100.0, shift=200)
        world = AlternatesWorld(monkeypatch, {"o": orig, "c": calm}, [trip_of("c", 5.0)] * 3, [])
        clock = routing.clock
        skew = [0.0]
        monkeypatch.setattr(routing, "clock", lambda: clock() + skew[0])
        call = world.call

        def spy(variant, endpoint, payload, deadline):
            if "alternates" in payload:
                # The router answers nothing until the ask's own deadline has passed.
                skew[0] = deadline.at - clock() + 0.05
                raise routing.DeadlineExceeded("timed out")
            return call(variant, endpoint, payload, deadline)

        monkeypatch.setattr(routing, "_call", spy)
        kept, info = refine.refine(trip_of("o", 4.0), self.ctx())
        assert info["alternates"]["limited"] == "time"
        assert info["rounds"] >= 1 and kept["legs"][0]["shape"] == "c"

    def test_not_asked_when_only_a_round_is_left(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        world = AlternatesWorld(monkeypatch, {"o": orig}, [routing.RouterRefused(400, 442, "")], [])
        assert refine.ALTERNATES_MIN_S == 1.0
        ctx = self.ctx()
        ctx.search_budget_s = refine.ALTERNATES_ROUND_RESERVE_S + 0.5
        timings = timing.Timings()
        token = timing.start(timings)
        try:
            _kept, info = refine.refine(trip_of("o", 4.0), ctx)
        finally:
            timing.stop(token)
        assert self.asks(world) == [] and "alternates" not in info
        # Skipped for want of time, so the answer is not kept (`route_cache.keepable`).
        assert timings.failures == 1

    def test_the_plans_own_are_ranked_however_little_time_is_left(self, monkeypatch) -> None:
        """No ask is needed for them, so the ask's least time does not apply."""
        orig = analysis("o", self.BUSY)
        alt = analysis("a", self.BUSY, shift=200)
        world = AlternatesWorld(
            monkeypatch, {"o": orig, "a": alt}, [routing.RouterRefused(400, 442, "")] * 2, []
        )
        ctx = self.ctx()
        ctx.search_budget_s = refine.ALTERNATES_ROUND_RESERVE_S + 0.5
        ctx.router_trips = [trip_of("o", 4.0), trip_of("a", 4.0)]
        _kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert self.asks(world) == [] and info["alternates"]["given"] == 1

    def test_every_alternative_given_is_read_and_an_empty_one_skipped(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        a = analysis("a", self.BUSY, shift=200)
        b = analysis("b", self.BUSY, shift=300)
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "a": a, "b": b},
            [routing.RouterRefused(400, 442, "")] * 2,
            [trip_of("o", 4.0), trip_of("a", 4.0), {}, {"legs": []}, trip_of("b", 4.0)],
        )
        _kept, info = refine.refine(trip_of("o", 4.0), self.ctx())
        assert info["alternates"]["given"] == 2 and info["alternates"]["ranked"] == 2

    def test_exposure_at_the_allowance_exactly_is_ranked(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        edge = dataclasses.replace(
            analysis("e", self.BUSY, shift=200), exposure_m=refine._allowance(orig.exposure_m)
        )
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "e": edge},
            [routing.RouterRefused(400, 442, "")] * 2,
            [trip_of("o", 4.0), trip_of("e", 4.0)],
        )
        _kept, info = refine.refine(trip_of("o", 4.0), self.ctx())
        assert info["alternates"]["ranked"] == 1

    def test_no_reading_is_started_past_the_reserve(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        alt = analysis("a", "1" * 40, cost_s=100.0, shift=200)
        AlternatesWorld(
            monkeypatch,
            {"o": orig, "a": alt},
            [routing.RouterRefused(400, 442, "")] * 2,
            [trip_of("o", 4.0), trip_of("a", 4.0)],
        )
        ctx = self.ctx()
        clock = routing.clock

        # The ask itself takes all the time the reserve leaves.
        def late():
            return clock() + (refine.REFINE_BUDGET_S if late.asked else 0.0)

        late.asked = False
        real = refine.routing._call

        def call(variant, endpoint, payload, deadline):
            if "alternates" in payload:
                late.asked = True
            return real(variant, endpoint, payload, deadline)

        monkeypatch.setattr(routing, "_call", call)
        monkeypatch.setattr(routing, "clock", late)
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "o"
        assert info["alternates"] == {"given": 1, "ranked": 0, "taken": False, "limited": "time"}

    def test_the_weekend_router_keeps_its_own_limit(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        world = AlternatesWorld(
            monkeypatch, {"o": orig}, [routing.RouterRefused(400, 442, "")] * 2, [trip_of("o", 4.0)]
        )
        seen = []
        call = world.call

        def spy(variant, endpoint, payload, deadline):
            if "alternates" in payload:
                seen.append(deadline.per_call_s)
            return call(variant, endpoint, payload, deadline)

        monkeypatch.setattr(routing, "_call", spy)
        ctx = self.ctx()
        ctx.variant = next(iter(routing.TWIN_VARIANTS))
        refine.refine(trip_of("o", 4.0), ctx)
        assert seen == [min(routing.WEEKEND_TIMEOUT_S, routing.ALTERNATES_TIMEOUT_S)]
        assert routing.WEEKEND_TIMEOUT_S < routing.ALTERNATES_TIMEOUT_S

    def test_the_plans_own_alternatives_are_ranked_not_asked_again(self, monkeypatch) -> None:
        """Where the plan already asked for them (the hills slider's avoid half), the
        search ranks those (operations review: the same search twice)."""
        orig = analysis("o", self.BUSY, cost_s=4000.0)
        alt = analysis("a", "1" * 40, cost_s=4100.0, shift=200)
        world = AlternatesWorld(
            monkeypatch, {"o": orig, "a": alt}, [routing.RouterRefused(400, 442, "")] * 2, []
        )
        ctx = self.ctx()
        ctx.router_trips = [trip_of("o", 4.0), trip_of("a", 4.0)]
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert self.asks(world) == []
        assert kept["legs"][0]["shape"] == "a"
        assert info["alternates"] == {"given": 1, "ranked": 1, "taken": True, "limited": None}

    def test_the_router_first_route_counts_where_the_plan_chose_another(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY, cost_s=4000.0)
        chosen = analysis("h", self.BUSY, cost_s=4000.0, shift=100)
        World(monkeypatch, {"o": orig, "h": chosen}, [routing.RouterRefused(400, 442, "")] * 2)
        ctx = self.ctx()
        ctx.router_trips = [trip_of("o", 4.0), trip_of("h", 4.0)]
        _kept, info = refine.refine(trip_of("h", 4.0), ctx)
        assert info["alternates"]["given"] == 1 and info["alternates"]["ranked"] == 1

    def test_none_is_asked_again_where_the_plans_ask_timed_out(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        world = AlternatesWorld(
            monkeypatch, {"o": orig}, [routing.RouterRefused(400, 442, "")] * 2, []
        )
        ctx = self.ctx()
        ctx.router_trips = []
        _kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert self.asks(world) == []
        assert info["alternates"] == {"given": 0, "ranked": 0, "taken": False, "limited": "time"}

    def early(self, ctx, trips) -> refine.EarlyAlternates:
        """The plan's early ask for this very request, already answered with `trips`."""
        first, *others = trips
        answer = {"trip": first, "alternates": [{"trip": t} for t in others]}
        request = refine._alternates_request(ctx.request)
        return refine.EarlyAlternates(ctx.variant, request, parallel.done(answer))

    def test_the_plans_early_ask_is_ranked_not_asked_again(self, monkeypatch) -> None:
        """The ask the plan started on the pool beside the first route's reading (routing
        audit S2) is the search's own: its answer is ranked as the search's would be."""
        orig = analysis("o", self.BUSY, cost_s=4000.0)
        alt = analysis("a", "1" * 40, cost_s=4100.0, shift=200)
        world = AlternatesWorld(
            monkeypatch, {"o": orig, "a": alt}, [routing.RouterRefused(400, 442, "")] * 2, []
        )
        ctx = self.ctx()
        ctx.early_alternates = self.early(ctx, [trip_of("o", 4.0), trip_of("a", 4.0)])
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert self.asks(world) == []
        assert kept["legs"][0]["shape"] == "a"
        assert info["alternates"] == {"given": 1, "ranked": 1, "taken": True, "limited": None}

    def test_an_early_ask_for_another_request_is_dropped_and_asked_again(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY, cost_s=4000.0)
        alt = analysis("a", "1" * 40, cost_s=4100.0, shift=200)
        world = AlternatesWorld(
            monkeypatch,
            {"o": orig, "a": alt},
            [routing.RouterRefused(400, 442, "")] * 2,
            [trip_of("o", 4.0), trip_of("a", 4.0)],
        )
        ctx = self.ctx()
        stale = refine.EarlyAlternates(
            ctx.variant, refine._alternates_request(ctx.request), Future()
        )
        # The request changed after the plan asked (the target fitting's costing).
        ctx.request = {**ctx.request, "costing_options": {"bicycle": {"use_roads": 0.1}}}
        ctx.early_alternates = stale
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert stale.future.cancelled()
        assert [r["costing_options"] for r in self.asks(world)] == [{"bicycle": {"use_roads": 0.1}}]
        assert kept["legs"][0]["shape"] == "a"
        assert info["alternates"]["taken"] is True

    def test_an_early_ask_unanswered_at_the_reserve_is_limited_by_time(self, monkeypatch) -> None:
        orig = analysis("o", self.BUSY)
        world = AlternatesWorld(
            monkeypatch, {"o": orig}, [routing.RouterRefused(400, 442, "")] * 2, []
        )
        ctx = self.ctx()
        ctx.search_budget_s = refine.ALTERNATES_ROUND_RESERVE_S + refine.ALTERNATES_MIN_S + 0.05
        ctx.early_alternates = self.early(ctx, [trip_of("o", 4.0)])
        ctx.early_alternates.future = Future()  # never answered
        _kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert self.asks(world) == []
        assert info["alternates"] == {"given": 0, "ranked": 0, "taken": False, "limited": "time"}

    def test_a_cancel_while_waiting_on_the_early_ask_ends_the_plan(self, monkeypatch) -> None:
        """Review of S7: the wait on the early ask sees a cancel of the plan (as
        `routing.await_future` does), and the PlanCancelled is not taken for a slow router."""

        class Cancelled:
            cancelled = True

            def check(self, poll=True):
                raise routing.PlanCancelled("the rider replaced this plan")

        orig = analysis("o", self.BUSY)
        AlternatesWorld(monkeypatch, {"o": orig}, [routing.RouterRefused(400, 442, "")] * 2, [])
        ctx = self.ctx()
        ctx.search_budget_s = refine.ALTERNATES_ROUND_RESERVE_S + refine.ALTERNATES_MIN_S + 5.0
        ctx.early_alternates = self.early(ctx, [trip_of("o", 4.0)])
        ctx.early_alternates.future = Future()  # never answered
        watching = routing.watch_cancel(Cancelled())
        began = routing.clock()
        try:
            with pytest.raises(routing.PlanCancelled):
                refine.refine(trip_of("o", 4.0), ctx)
        finally:
            routing.unwatch_cancel(watching)
        assert routing.clock() - began < 2.0
        assert ctx.early_alternates.future.cancelled()

    def test_the_early_ask_goes_to_the_pool_only_where_it_is_on(
        self, monkeypatch, settings
    ) -> None:
        request = {
            "locations": [
                {"lon": BASE[0], "lat": BASE[1]},
                {"lon": BASE[0] + 0.04, "lat": BASE[1]},
            ],
            "costing": "bicycle",
            "exclude_locations": [{"lon": BASE[0] + 0.02, "lat": BASE[1]}],
            "exclude_polygons": [[[0.0, 0.0], [1.0, 1.0]]],
        }
        deadline = routing.Deadline(routing.clock() + 40, 35)
        settings.ROUTER_PARALLEL_CALLS = 1
        assert refine.ask_alternates_early("standard", request, deadline) is None
        settings.ROUTER_PARALLEL_CALLS = 3
        seen = []

        def call(variant, endpoint, payload, deadline):
            seen.append((variant, endpoint, payload, deadline))
            return {"trip": trip_of("o", 4.0)}

        monkeypatch.setattr(routing, "_call", call)
        before = routing.clock()
        early = refine.ask_alternates_early("standard", request, deadline)
        after = routing.clock()
        assert early.future.result(timeout=5) == {"trip": trip_of("o", 4.0)}
        # The plan changing its request in place afterwards (the work zones) reaches
        # neither the ask nor what it is compared with.
        request["exclude_polygons"][0].append([2.0, 2.0])
        asked = {
            "locations": request["locations"],
            "costing": "bicycle",
            "exclude_polygons": [[[0.0, 0.0], [1.0, 1.0]]],
            "alternates": refine.ROUTER_ALTERNATES,
        }
        assert early.request == asked
        ((variant, endpoint, payload, ask),) = seen
        assert (variant, endpoint, payload) == ("standard", "route", asked)
        # On a long plan the ask runs no longer than the search, after the reading,
        # could wait for it, not up to the plan's own reserve.
        window = (
            refine.REFINE_BUDGET_S
            + refine.EARLY_ALTERNATES_READ_S
            - refine.ALTERNATES_ROUND_RESERVE_S
        )
        assert before + window <= ask.at <= after + window
        assert ask.per_call_s == min(35, routing.ALTERNATES_TIMEOUT_S)
        # On a short plan its own reserve ends the ask first.
        seen.clear()
        reserve = refine.REFINE_TRACE_RESERVE_S + refine.ALTERNATES_ROUND_RESERVE_S
        tight = routing.Deadline(routing.clock() + reserve + 3, 35)
        refine.ask_alternates_early("standard", request, tight).future.result(timeout=5)
        assert seen[0][3].at == pytest.approx(tight.at - reserve)
        # No time for the ask: none.
        short = routing.Deadline(routing.clock() + reserve + 0.5, 35)
        assert refine.ask_alternates_early("standard", request, short) is None
        # Started beside the first route (before it is asked): the latest deadline the ask
        # after the first route could have had, the plan's own reserve, so never earlier
        # than that ask's, however long the first route takes; one call's limit as before.
        seen.clear()
        refine.ask_alternates_early("standard", request, deadline, beside_first=True).future.result(
            timeout=5
        )
        assert seen[0][3].at == pytest.approx(deadline.at - reserve)
        assert seen[0][3].per_call_s == min(35, routing.ALTERNATES_TIMEOUT_S)
        assert seen[0][3].at >= routing.clock() + window

    @pytest.mark.parametrize(
        "error", [routing.RouterUnavailable("down"), routing.DeadlineExceeded(), RuntimeError()]
    )
    def test_an_early_ask_still_queued_when_the_plan_fails_is_never_sent(
        self, monkeypatch, error
    ) -> None:
        """Review of batch 1 (S2b): anything that raises between the ask and the search
        cancels one still queued on the pool, so no router slot answers an orphan."""
        queued: list[Future] = []

        def failing_plan(*_args, early=None, **_kw):
            queued.append(Future())
            early.append(queued[-1])
            raise error

        monkeypatch.setattr(routing, "_plan", failing_plan)
        with pytest.raises(type(error)):
            routing.plan([[-77.05, 38.9], [-77.02, 38.9]], "default")
        assert queued and queued[0].cancelled()

    def test_an_early_ask_is_cancelled_once_the_plan_is_answered_too(self, monkeypatch) -> None:
        queued: list[Future] = []
        answered: Future = Future()
        answered.set_result({"trip": {}})

        def plan(*_args, early=None, **_kw):
            queued.extend([Future(), answered])
            early.extend(queued)
            return {"answered": True}

        monkeypatch.setattr(routing, "_plan", plan)
        assert routing.plan([[-77.05, 38.9], [-77.02, 38.9]], "default") == {"answered": True}
        assert queued[0].cancelled()
        # One the search already had is left as it is.
        assert not answered.cancelled() and answered.result() == {"trip": {}}


class SeekWorld(World):
    """A World that also records each route request's deadline."""

    def __init__(self, monkeypatch, analyses: dict, routes: list) -> None:
        super().__init__(monkeypatch, analyses, routes)
        self.deadlines: list[float] = []

    def call(self, variant, endpoint, payload, deadline):
        if asks_through(payload):
            self.deadlines.append(deadline.at - routing.clock())
        return super().call(variant, endpoint, payload, deadline)


KY = 110_540.0


def asks_through(request: dict) -> bool:
    return any(p.get("type") == "through" for p in request["locations"])


def trail_segments(lon0=0.01, lon1=0.09, north_m=100.0, step=0.002) -> list:
    """A trail beside the straight line from BASE 0.1 degrees east, as the
    segment table's rows (two vertices each)."""
    n = round((lon1 - lon0) / step)
    lat = BASE[1] + north_m / KY
    pts = [(BASE[0] + lon0 + (lon1 - lon0) * i / n, lat) for i in range(n + 1)]
    return [[a, b] for a, b in zip(pts, pts[1:], strict=False)]


ALL_BUSY = analysis("o", "3" * 40, cost_s=4000.0)
BUSY = "1" * 5 + "4" * 4 + "1" * 5 + "3" * 8 + "1" * 18
NO_ROUTE = routing.RouterRefused(400, 442, "no path")


def doubling_back(name: str, spur: int = 8, cost_s: float = 3000.0, at: int = 10):
    """A calm candidate that rides `spur` pieces (100 m each) out along a way from
    piece `at` and back the same way before going on."""
    read = analysis(name, "1" * 40, cost_s=cost_s, shift=100)
    out = read.pieces[at : at + spur]
    read.pieces = read.pieces[: at + spur] + out[::-1] + read.pieces[at + spur :]
    read.classes = read.classes + read.classes[:spur]
    read.length_m += 100.0 * spur
    return read


class TestRetrace:
    """`refine.retrace_m`: the metres of a leg on an edge the same leg already rode."""

    def test_a_route_that_never_rides_a_way_twice_has_none(self) -> None:
        assert refine.retrace_m(analysis("a", "1" * 40)) == 0.0

    def test_the_way_back_of_an_out_and_back_is_counted(self) -> None:
        assert refine.retrace_m(doubling_back("a", spur=8)) == pytest.approx(800.0)

    def test_edges_are_matched_by_their_middles_either_way(self) -> None:
        read = analysis("a", "1" * 4)
        read.marks = [
            (50.0, -77.0, 38.9, 100.0),
            (150.0, -77.001, 38.9, 100.0),
            # The same edge back, its middle a metre off as the trace rounds it.
            (250.0, -77.001, 38.90001, 100.0),
            # Not the same edge: a short one beside it.
            (325.0, -77.001, 38.90001, 50.0),
        ]
        assert refine.retrace_m(read) == pytest.approx(100.0)

    def test_a_stop_down_a_dead_end_is_the_riders_own(self) -> None:
        # Out to a stop the rider placed and back is two legs, never counted.
        read = doubling_back("a", spur=8)
        read.via_m = [1800.0]
        assert refine.retrace_m(read) == 0.0

    def test_across_a_long_plans_cut_the_way_back_is_counted(self) -> None:
        """Hunt V4: leg 0 ends over the half-edge to a cut and leg 1 starts back over the
        same half-edge. Each leg alone rides nothing twice; put together, as the plan's one
        leg, they ride its 250 m twice."""
        to_cut = analysis("a", "1" * 4)
        to_cut.marks = [(100.0, -77.0, 38.9, 200.0), (325.0, -77.002, 38.9, 250.0)]
        from_cut = analysis("b", "1" * 4)
        from_cut.marks = [(125.0, -77.002, 38.90001, 250.0), (400.0, -77.0, 38.901, 300.0)]
        assert refine.retrace_m(to_cut) == refine.retrace_m(from_cut) == 0.0
        assert refine.joined_retrace_m([to_cut, from_cut], [0, 0]) == pytest.approx(250.0)
        # Where the cut is a point of the rider's own (a stop), it is theirs to turn at.
        assert refine.joined_retrace_m([to_cut, from_cut], [0, 1]) == 0.0

    def test_a_cut_ridden_through_is_no_retrace(self) -> None:
        # The other half of the cut's edge: the route goes on, not back.
        to_cut = analysis("a", "1" * 4)
        to_cut.marks = [(100.0, -77.0, 38.9, 200.0), (325.0, -77.002, 38.9, 250.0)]
        on = analysis("b", "1" * 4)
        on.marks = [(125.0, -77.0045, 38.9, 250.0), (400.0, -77.007, 38.9, 300.0)]
        assert refine.joined_retrace_m([to_cut, on], [0, 0]) == 0.0

    def test_tolerances_are_tight_from_both_sides(self) -> None:
        # Lengths 15% apart are different edges; a way 3 m off is another way.
        read = analysis("a", "1" * 4)
        read.marks = [(50.0, -77.0, 38.9, 100.0), (157.5, -77.0, 38.9, 115.0)]
        assert refine.retrace_m(read) == 0.0
        read.marks = [(50.0, -77.0, 38.9, 100.0), (150.0, -77.0, 38.9 + 3.0 / 110_540.0, 100.0)]
        assert refine.retrace_m(read) == 0.0

    def test_the_reading_keeps_each_marks_leg(self, monkeypatch) -> None:
        # Out to a stop and back, where a dropped trace edge makes the marks' metres run
        # past `via_m`: the reading's own legs keep the two apart.
        out = [(BASE[0] + 0.001, BASE[1]), (BASE[0] + 0.002, BASE[1])]

        # Each leg's edge middles as read at its start (audit S19: shifted by the reading):
        # out at 50 and 250 m (a dropped edge between them), back at 50 and 150 m on.
        legs = iter(
            [
                trace_junctions.EdgeReading(
                    (100.0, 100.0, 100.0), (), ((0, *out[0], 100.0), (2, *out[1], 100.0))
                ),
                trace_junctions.EdgeReading(
                    (100.0, 100.0), (), ((0, *out[1], 100.0), (1, *out[0], 100.0))
                ),
            ]
        )

        def midpoints(trace, shape, marks=False, own=None):
            return next(legs)

        pieces = [routing.Piece(1, BASE[0] + i * 1e-4, BASE[1], 100.0) for i in range(2)]
        monkeypatch.setattr(routing, "_trace", lambda *a, **k: {"shape": "x"})
        monkeypatch.setattr(routing, "pieces_of_trace", lambda trace, shape=None: pieces)
        monkeypatch.setattr(routing, "decode_polyline6", lambda s: [BASE, out[1]])
        monkeypatch.setattr(
            routing, "classify", lambda p, when, roadway_only=False: [("1", "none")] * len(p)
        )
        monkeypatch.setattr(refine.trace_junctions, "junctions_of_trace", lambda *a: [])
        monkeypatch.setattr(refine.trace_junctions, "read_edges", midpoints)
        monkeypatch.setattr(refine, "events_of_raws", lambda raws, ctx, deadline: [])
        leg = {"shape": "x"}
        trip = {"legs": [leg, dict(leg)], "summary": {"length": 0.4, "time": 100.0, "cost": 1.0}}
        ctx = context()
        read = refine.analyse(trip, ctx, ctx.deadline)
        assert read.via_m == [200.0]
        assert read.mark_legs == [0, 0, 1, 1]
        assert refine.retrace_m(read) == 0.0

    def test_doubling_back_is_measured_against_the_route_replaced(self) -> None:
        own = refine.retrace_m(doubling_back("o", spur=3))
        assert not refine.doubles_back(doubling_back("a", spur=3), own)
        assert refine.doubles_back(doubling_back("a", spur=4), own)

    def test_a_few_metres_past_the_route_replaced_are_not_doubling_back(self) -> None:
        # Within the slack: a junction's rounding, not a spur. 164 ft (50 m) exactly
        # is still within it; 60 m is past it.
        assert refine.RETRACE_SLACK_M == 50.0
        for edge_m, refused in ((30.0, False), (50.0, False), (60.0, True)):
            read = analysis("a", "1" * 2)
            read.marks = [(0.0, -77.0, 38.9, edge_m), (edge_m, -77.0, 38.9, edge_m)]
            assert refine.retrace_m(read) == pytest.approx(edge_m)
            assert refine.doubles_back(read, 0.0) is refused

    def test_short_edges_one_after_another_are_not_one_edge_twice(self) -> None:
        # 25 m edges of one length along a straight way: their middles are 25 m apart.
        read = analysis("a", "1" * 4)
        read.marks = [(12.5 + 25.0 * i, -77.0 + 25.0 * i / 86_700.0, 38.9, 25.0) for i in range(16)]
        assert refine.retrace_m(read) == 0.0

    def test_a_parallel_way_a_few_metres_off_is_another_way(self) -> None:
        # A sidepath 5 m beside the road, its edge as long: not the road ridden twice.
        read = analysis("a", "1" * 4)
        read.marks = [(50.0, -77.0, 38.9, 100.0), (150.0, -77.0, 38.9 + 5.0 / 110_540.0, 100.0)]
        assert refine.retrace_m(read) == 0.0

    def test_an_edge_traced_a_little_longer_the_way_back_is_the_same_edge(self) -> None:
        read = analysis("a", "1" * 4)
        read.marks = [(50.0, -77.0, 38.9, 100.0), (152.5, -77.0, 38.9, 105.0)]
        assert refine.retrace_m(read) == pytest.approx(105.0)

    def test_the_legs_the_reading_kept_say_where_a_stop_is(self) -> None:
        # The marks' metres count an edge `pieces_of_trace` dropped, so they run past
        # `via_m`: the way out to the stop is still leg 0 and the way back leg 1.
        read = doubling_back("a", spur=8)
        read.via_m = [1700.0]
        read.marks = [(along, lon, lat, metres) for along, lon, lat, metres in refine._marks(read)]
        read.mark_legs = [0] * 18 + [1] * (len(read.marks) - 18)
        assert refine.retrace_m(read) == 0.0
        read.mark_legs = [0] * len(read.marks)
        assert refine.retrace_m(read) == pytest.approx(800.0)


class TestTrailSeek:
    """OWNER-DECISIONS 194, FOLLOWUP-TRAIL-SEEK: after the exclusion rounds, the
    router's route through the entry and exit of the best corridors of trail near
    the line, each scored and guarded as every other candidate."""

    @pytest.fixture(autouse=True)
    def trails(self, monkeypatch, settings):
        # The worlds here answer the router's asks in the order they arrive, which on the
        # pool (the proposals asked together, routing speed 2026-12-13) is the threads'
        # order: asked one at a time, as the answers are read. The pooled path is checked
        # with a world that answers by request (tests/test_speed_group1.py).
        settings.ROUTER_PARALLEL_CALLS = 1
        self.asked: list[tuple] = []
        self.segments = trail_segments()

        def table(schema, guide, width_m, has_facility, when, avoid_unpaved=False, **kw):
            self.asked.append((schema, guide, width_m, has_facility, when, avoid_unpaved))
            self.table_kw = kw
            if isinstance(self.segments, Exception):
                raise self.segments
            return self.segments

        monkeypatch.setattr(trailseek, "corridor_segments", table)
        route = [(BASE[0] + i * 0.01, BASE[1]) for i in range(11)]
        monkeypatch.setattr(routing, "decode_polyline6", lambda shape: route)

    def seek_context(self, rate=10.0, deadline_s=40.0) -> refine.Context:
        ctx = context(rate=rate)
        ctx.request["locations"] = [
            {"lon": BASE[0], "lat": BASE[1]},
            {"lon": BASE[0] + 0.1, "lat": BASE[1]},
        ]
        ctx.points = [[BASE[0], BASE[1]], [BASE[0] + 0.1, BASE[1]]]
        ctx.deadline = routing.Deadline(routing.clock() + deadline_s, 35)
        ctx.seek = True
        ctx.schema = "live"
        ctx.with_facility = True
        ctx.when = "weekend"
        return ctx

    def orig(self, **kw) -> refine.Analysis:
        return analysis("o", "1" * 10 + "3" * 10 + "1" * 20, cost_s=4000.0, **kw)

    def run(self, monkeypatch, analyses, routes, ctx=None):
        # At this rate the exclusion search runs first; the router has no route
        # for its one round, so what follows is the seek's.
        world = SeekWorld(monkeypatch, {"o": self.orig(), **analyses}, [NO_ROUTE, *routes])
        kept, info = refine.refine(trip_of("o", 4.0), ctx or self.seek_context())
        world.searches = [r for r in world.requests if not asks_through(r)]
        world.requests = [r for r in world.requests if asks_through(r)]
        return world, kept["legs"][0]["shape"], info

    def test_off_unless_the_plan_asks(self, monkeypatch) -> None:
        ctx = self.seek_context()
        ctx.seek = False
        world, shape, info = self.run(monkeypatch, {}, [], ctx)
        assert shape == "o" and world.requests == [] and "seek" not in info and self.asked == []

    def test_the_route_is_asked_for_through_the_corridors_entry_and_exit(self, monkeypatch) -> None:
        calm = analysis("t", "1" * 45, cost_s=3000.0, shift=100)
        world, shape, info = self.run(monkeypatch, {"t": calm}, [trip_of("t", 4.5)])
        assert shape == "t"
        (request,) = world.requests
        start, entry, leave, end = request["locations"]
        assert (entry["type"], leave["type"]) == ("through", "through")
        assert "alternates" not in request
        # On the trail, a little inside its ends, in the order ridden.
        lat = BASE[1] + 100 / KY
        assert entry["lat"] == pytest.approx(lat) and leave["lat"] == pytest.approx(lat)
        # The route's busy stretch is 0.025 to 0.05 degrees along: the trail leaves
        # the route by its start and rejoins it past its end.
        assert BASE[0] + 0.01 < entry["lon"] <= BASE[0] + 0.0275
        assert BASE[0] + 0.0475 <= leave["lon"] < BASE[0] + 0.09
        assert start == {"lon": BASE[0], "lat": BASE[1]}
        assert end == {"lon": BASE[0] + 0.1, "lat": BASE[1]}
        seek = info["seek"]
        assert seek["corridors"] == 1 and seek["asked"] == 1 and seek["taken"] is True
        assert seek["limited"] is None
        (tried,) = seek["tried"]
        assert tried["outcome"] == "taken" and tried["corridors"] == 1
        assert tried["gain_m"] == pytest.approx(2165, abs=100) and tried["length_m"] == 4500
        # 1,000 s of cost and 1,000 m of exposure at the rate.
        assert tried["score_gain_s"] == pytest.approx(1000.0 + QUIET_COST * 10.0 * 1000.0, abs=1.0)

    def test_the_table_is_read_for_the_straight_line_and_the_route(self, monkeypatch) -> None:
        ctx = self.seek_context()
        ctx.avoid_gravel = True
        # On the weekend graph, which routes a weekend closure as a path (hunt X1: on the
        # standard graph this context had before, the table now reads no closure; below).
        ctx.variant = "weekend"
        self.run(monkeypatch, {}, [NO_ROUTE], ctx)
        ((schema, guide, width, has_facility, when, avoid_unpaved),) = self.asked
        assert (schema, has_facility, when, avoid_unpaved) == ("live", True, "weekend", True)
        # Road Bike (the only ride avoiding gravel) leaves winding trails out of the seek too.
        assert self.table_kw["avoid_winding"] is True
        straight, route = guide
        assert straight == [tuple(ctx.points[0]), tuple(ctx.points[1])]
        assert route[0] == (BASE[0], BASE[1]) and route[-1] == (BASE[0] + 0.1, BASE[1])
        span = 0.1 * 111_320.0 * 0.7782
        assert width == pytest.approx(trailseek.band_m(span), rel=0.01)

    def test_a_long_route_is_thinned_for_the_query(self, monkeypatch) -> None:
        long = [(BASE[0] + i * 1e-5, BASE[1]) for i in range(4000)]
        monkeypatch.setattr(routing, "decode_polyline6", lambda shape: long)
        self.run(monkeypatch, {}, [NO_ROUTE])
        route = self.asked[0][1][1]
        assert 350 <= len(route) <= 450 and route[-1] == long[-1]

    def test_the_best_of_the_candidates_is_kept(self, monkeypatch) -> None:
        # Two trails one after the other, and a third over the first: three asks.
        self.segments = (
            trail_segments(0.01, 0.04)
            + trail_segments(0.06, 0.09, north_m=-100.0)
            + trail_segments(0.012, 0.038, north_m=180.0)
        )
        better = analysis("a", "1" * 40, cost_s=3500.0, shift=100)
        best = analysis("b", "1" * 40, cost_s=3000.0, shift=200)
        worse = analysis("c", "1" * 40, cost_s=4500.0, shift=300)
        world, shape, info = self.run(
            monkeypatch,
            {"o": ALL_BUSY, "a": better, "b": best, "c": worse},
            [trip_of("a", 4.0), trip_of("b", 4.0), trip_of("c", 4.0)],
        )
        assert len(world.requests) == info["seek"]["asked"] == trailseek.SEEK_MAX_CANDIDATES
        assert shape == "b"
        assert [t["outcome"] for t in info["seek"]["tried"]] == ["taken", "taken", "not_better"]

    def test_two_corridors_are_asked_for_together_in_order(self, monkeypatch) -> None:
        self.segments = trail_segments(0.01, 0.04) + trail_segments(0.06, 0.09, north_m=-100.0)
        analyses = {"o": ALL_BUSY}
        world, _shape, info = self.run(monkeypatch, analyses, [trip_of("o", 4.0)] * 3)
        assert info["seek"]["corridors"] == 2
        first = world.requests[0]["locations"]
        types = [p.get("type") for p in first]
        assert types == [None, "through", "through", "through", "through", None]
        lons = [p["lon"] for p in first]
        assert lons == sorted(lons)
        # Then the best alone.
        assert len(world.requests[1]["locations"]) == 4

    def test_a_busier_route_is_never_taken(self, monkeypatch) -> None:
        busy = analysis("t", "1" * 10 + "4" * 10 + "1" * 20, cost_s=100.0, shift=100)
        _w, shape, info = self.run(monkeypatch, {"t": busy}, [trip_of("t", 4.0)])
        assert shape == "o"
        assert info["seek"]["tried"][0]["outcome"] == "busier"
        assert info["seek"]["taken"] is False

    def test_a_corridor_round_a_red_crossing_may_ride_more_lts3(self, monkeypatch) -> None:
        """Hunt 2, P2-5: the router's route crosses an arterial unsignalised (a 4,500 ft red);
        the trail corridor goes round it to a signal with 300 m more LTS 3 on the way in. The
        search's guard (`_busier`) counts the red on both sides and would take it; the seek's
        guard counted the exposure alone and called it "busier"."""
        red = [event(1500.0, 4500.0)]
        round_it = analysis("t", "1" * 10 + "3" * 13 + "1" * 22, cost_s=3500.0, shift=100)
        assert round_it.rated_exposure_m > refine._allowance(self.orig().rated_exposure_m)
        world = SeekWorld(monkeypatch, {"o": self.orig(events=red), "t": round_it}, [])

        def call(variant, endpoint, payload, deadline):
            # The exclusion search's rounds (the red's among them) find nothing; the seek's
            # ask through the corridor finds the way round.
            world.requests.append(payload)
            if not asks_through(payload):
                raise NO_ROUTE
            return {"trip": trip_of("t", 4.5)}

        monkeypatch.setattr(routing, "_call", call)
        kept, info = refine.refine(trip_of("o", 4.0), self.seek_context())
        tried = [t["outcome"] for t in info["seek"]["tried"]]
        assert tried == ["taken"] and kept["legs"][0]["shape"] == "t", tried

    def test_a_route_busier_by_less_than_the_tolerance_is_not_busier(self, monkeypatch) -> None:
        # The router's own route has 1,000 m of exposure; the allowance is 2% and 50 m.
        limit = 1000.0 * (1 + refine.EXPOSURE_TOLERANCE) + refine.EXPOSURE_SLACK_M
        assert limit == pytest.approx(1070.0)
        for extra, outcome in ((0, "taken"), (1, "busier")):
            candidate = analysis("t", "1" * 30 + "3" * 10, cost_s=100.0, shift=100)
            candidate.exposure_m = limit + extra
            _w, _shape, info = self.run(monkeypatch, {"t": candidate}, [trip_of("t", 4.0)])
            assert info["seek"]["tried"][0]["outcome"] == outcome

    def test_a_route_that_does_not_beat_the_best_by_the_margin_is_not_taken(
        self, monkeypatch
    ) -> None:
        eps = refine.IMPROVEMENT_EPS_S
        for gain, outcome in ((eps / 2, "not_better"), (eps + 1, "taken")):
            cand = analysis("t", "1" * 10 + "3" * 10 + "1" * 20, cost_s=4000.0 - gain, shift=100)
            _w, shape, info = self.run(monkeypatch, {"t": cand}, [trip_of("t", 4.0)])
            assert info["seek"]["tried"][0]["outcome"] == outcome
            assert shape == ("t" if outcome == "taken" else "o")

    def test_a_route_that_rides_out_and_back_to_a_through_point_is_not_taken(
        self, monkeypatch
    ) -> None:
        # Stephen, 2026-10-11 (Island Creek): calmer and quicker on paper, but it rides
        # 800 m down a way to the corridor's entry and straight back.
        spur = doubling_back("t", spur=8, cost_s=100.0)
        _w, shape, info = self.run(monkeypatch, {"t": spur}, [trip_of("t", 4.8)])
        assert shape == "o"
        assert info["seek"]["tried"][0]["outcome"] == "doubles_back"
        assert info["seek"]["taken"] is False

    def test_a_candidate_that_retraces_no_more_than_the_leg_is_taken(self, monkeypatch) -> None:
        own = self.orig()
        calm = analysis("t", "1" * 45, cost_s=3000.0, shift=100)
        retraced = {id(own): 300.0, id(calm): 300.0}
        monkeypatch.setattr(refine, "retrace_m", lambda read: retraced.get(id(read), 0.0))
        _w, shape, info = self.run(monkeypatch, {"o": own, "t": calm}, [trip_of("t", 4.5)])
        assert shape == "t" and info["seek"]["tried"][0]["outcome"] == "taken"

    def test_each_candidate_is_held_to_the_legs_own_route(self, monkeypatch) -> None:
        # The first is taken with 40 m of retrace; the second, with 80 m, is past the
        # leg's own route by more than the slack, though not past the first's.
        self.segments = trail_segments(0.01, 0.04) + trail_segments(0.06, 0.09, north_m=-100.0)
        first = analysis("a", "1" * 40, cost_s=3500.0, shift=100)
        second = analysis("b", "1" * 40, cost_s=3000.0, shift=200)
        retraced = {id(first): 40.0, id(second): 80.0}
        monkeypatch.setattr(refine, "retrace_m", lambda read: retraced.get(id(read), 0.0))
        _w, shape, info = self.run(
            monkeypatch,
            {"o": ALL_BUSY, "a": first, "b": second},
            [trip_of("a", 4.0), trip_of("b", 4.0), trip_of("b", 4.0)],
        )
        assert shape == "a"
        assert [t["outcome"] for t in info["seek"]["tried"]][:2] == ["taken", "doubles_back"]

    def test_a_route_whose_junctions_could_not_be_read_is_not_taken(self, monkeypatch) -> None:
        unread = analysis("t", "1" * 40, cost_s=100.0, shift=100, events=None)
        _w, shape, info = self.run(monkeypatch, {"t": unread}, [trip_of("t", 4.0)])
        assert shape == "o" and info["seek"]["tried"][0]["outcome"] == "unread"

    def test_junction_costs_still_count(self, monkeypatch) -> None:
        # Quieter on paper, but through a worse crossing.
        crossing = analysis(
            "t", "1" * 40, cost_s=3900.0, shift=100, events=[event(1500.0, 60_000.0)]
        )
        _w, shape, info = self.run(monkeypatch, {"t": crossing}, [trip_of("t", 4.0)])
        # Hunt 2, P2-5: the guard now counts a red junction at its cost as `_busier` does,
        # so the worse crossing is refused there ("busier"; "not_better" before).
        assert shape == "o" and info["seek"]["tried"][0]["outcome"] == "busier"

    def test_no_route_through_the_points_keeps_the_route(self, monkeypatch) -> None:
        _w, shape, info = self.run(monkeypatch, {}, [NO_ROUTE])
        assert shape == "o"
        assert info["seek"]["tried"][0]["outcome"] == "no_route"
        assert "length_m" not in info["seek"]["tried"][0]

    def test_a_route_with_no_legs_is_no_route(self, monkeypatch) -> None:
        _w, shape, info = self.run(monkeypatch, {}, [{"legs": []}])
        assert shape == "o" and info["seek"]["tried"][0]["outcome"] == "no_route"

    def test_the_search_keeps_the_ways_it_excluded_and_asks_with_them(self, monkeypatch) -> None:
        analyses = {
            "o": analysis("o", BUSY, cost_s=4000.0),
            "c": analysis("c", "1" * 20 + "3" * 8 + "1" * 12, cost_s=4300.0),
            "t": analysis("t", "1" * 40, cost_s=3000.0, shift=100),
        }
        routes = [trip_of("c", 4.0), NO_ROUTE, trip_of("t", 4.0)]
        world = SeekWorld(monkeypatch, analyses, routes)
        kept, info = refine.refine(trip_of("o", 4.0), self.seek_context(rate=10.0))
        assert kept["legs"][0]["shape"] == "t"
        searched = [r for r in world.requests if not asks_through(r)]
        seek = [r for r in world.requests if asks_through(r)]
        assert len(seek) == 1 and searched
        wanted = searched[0]["exclude_locations"]
        assert seek[0]["exclude_locations"] == wanted and len(wanted) > 0
        assert info["seek"]["tried"][0]["excluded"] == len(wanted)

    def test_with_no_route_under_the_exclusions_it_asks_again_without(self, monkeypatch) -> None:
        analyses = {
            "o": analysis("o", BUSY, cost_s=4000.0),
            "c": analysis("c", "1" * 20 + "3" * 8 + "1" * 12, cost_s=4300.0),
            "t": analysis("t", "1" * 40, cost_s=3000.0, shift=100),
        }
        routes = [trip_of("c", 4.0), NO_ROUTE, NO_ROUTE, trip_of("t", 4.0)]
        world = SeekWorld(monkeypatch, analyses, routes)
        kept, info = refine.refine(trip_of("o", 4.0), self.seek_context(rate=10.0))
        assert kept["legs"][0]["shape"] == "t"
        seek = [r for r in world.requests if asks_through(r)]
        assert len(seek) == 2
        assert "exclude_locations" in seek[0] and "exclude_locations" not in seek[1]
        assert info["seek"]["tried"][0]["excluded"] == 0

    def test_no_trail_no_ask(self, monkeypatch) -> None:
        self.segments = []
        world, shape, info = self.run(monkeypatch, {}, [])
        assert world.requests == [] and shape == "o"
        empty = {
            "corridors": 0,
            "asked": 0,
            "routes": 0,
            "taken": False,
            "limited": None,
            "whole_trip": None,
            "tried": [],
            "legs": 1,
        }
        assert info["seek"] == empty

    def test_a_table_that_cannot_be_read_keeps_the_route(self, monkeypatch) -> None:
        self.segments = RuntimeError("the database is down")
        world, shape, info = self.run(monkeypatch, {}, [])
        assert world.requests == [] and shape == "o" and info["seek"]["limited"] == "table"

    def test_only_a_start_and_an_end(self, monkeypatch) -> None:
        ctx = self.seek_context()
        ctx.points.append([BASE[0] + 0.2, BASE[1]])
        ctx.request["locations"].append({"lon": BASE[0] + 0.2, "lat": BASE[1]})
        world, _shape, info = self.run(monkeypatch, {}, [], ctx)
        assert info["seek"]["limited"] == "points" and self.asked == [] and world.requests == []

    def test_the_points_and_the_locations_must_both_be_two(self, monkeypatch) -> None:
        ctx = self.seek_context()
        ctx.points.append([BASE[0] + 0.2, BASE[1]])
        _w, _shape, info = self.run(monkeypatch, {}, [], ctx)
        assert info["seek"]["limited"] == "points"
        ctx = self.seek_context()
        ctx.request["locations"].append({"lon": BASE[0] + 0.2, "lat": BASE[1]})
        _w, _shape, info = self.run(monkeypatch, {}, [], ctx)
        assert info["seek"]["limited"] == "points"

    def test_a_short_span_has_no_room(self, monkeypatch) -> None:
        ctx = self.seek_context()
        ctx.points[1] = [BASE[0] + 0.01, BASE[1]]
        ctx.request["locations"][1] = {"lon": BASE[0] + 0.01, "lat": BASE[1]}
        _world, _shape, info = self.run(monkeypatch, {}, [], ctx)
        assert info["seek"]["limited"] == "span" and self.asked == []

    def test_its_own_budget_is_past_the_searchs(self, monkeypatch) -> None:
        calm = analysis("t", "1" * 40, cost_s=3000.0, shift=100)
        world, _shape, _info = self.run(monkeypatch, {"t": calm}, [trip_of("t", 4.0)])
        assert world.deadlines[0] == pytest.approx(trailseek.SEEK_BUDGET_S, abs=0.5)

    def test_the_budget_is_cut_to_what_the_request_has_left(self, monkeypatch) -> None:
        calm = analysis("t", "1" * 40, cost_s=3000.0, shift=100)
        ctx = self.seek_context(deadline_s=refine.REFINE_TRACE_RESERVE_S + 3.0)
        world, _shape, _info = self.run(monkeypatch, {"t": calm}, [trip_of("t", 4.0)], ctx)
        assert world.deadlines[0] == pytest.approx(3.0, abs=0.5)

    def test_not_asked_without_the_time(self, monkeypatch) -> None:
        ctx = self.seek_context(deadline_s=refine.REFINE_TRACE_RESERVE_S + 1.0)
        world, _shape, info = self.run(monkeypatch, {}, [], ctx)
        assert world.requests == [] and info["seek"]["limited"] == "time"
        assert self.asked == []

    def test_the_time_running_out_mid_search_ends_it(self, monkeypatch) -> None:
        self.segments = trail_segments(0.01, 0.04) + trail_segments(0.06, 0.09, north_m=500.0)
        ran_out = routing.DeadlineExceeded("out of time")
        world, shape, info = self.run(monkeypatch, {}, [ran_out])
        assert shape == "o" and info["seek"]["limited"] == "time"
        assert len(world.requests) == 1 and info["seek"]["tried"] == []

    def test_a_router_that_stops_answering_keeps_the_route(self, monkeypatch) -> None:
        down = routing.RouterUnavailable("down")
        _w, shape, info = self.run(monkeypatch, {}, [down])
        assert shape == "o" and info["seek"]["limited"] == "time"

    def test_a_candidate_is_not_started_with_less_than_the_least(self, monkeypatch) -> None:
        # Two candidates; the clock jumps after the first one's route is asked.
        self.segments = trail_segments(0.01, 0.04) + trail_segments(0.06, 0.09, north_m=-100.0)
        now = [routing.clock()]
        monkeypatch.setattr(routing, "clock", lambda: now[0])
        ctx = self.seek_context()
        routes = [NO_ROUTE] + [trip_of("o", 4.0)] * 3
        world = SeekWorld(monkeypatch, {"o": ALL_BUSY}, routes)
        real_call = world.call

        def call(variant, endpoint, payload, deadline):
            answer = real_call(variant, endpoint, payload, deadline)
            if asks_through(payload):
                now[0] += trailseek.SEEK_BUDGET_S - trailseek.SEEK_ROUND_MIN_S + 0.5
            return answer

        monkeypatch.setattr(routing, "_call", call)
        _kept, info = refine.refine(trip_of("o", 4.0), ctx)
        asks = [r for r in world.requests if asks_through(r)]
        assert info["seek"]["limited"] == "time" and len(asks) == 1

    def test_lts2_never_starts_a_seek_on_the_rides_that_weigh_it(self, monkeypatch) -> None:
        """FOLLOWUP-LTS2-WEIGHT review: the seek replaces LTS 3 and worse only. A route
        whose only stress is LTS 2 gets no corridor and no router call, though LTS 2
        counts in the plan's exposure."""
        spans: list = []
        real = trailseek.find_corridors

        def spy(*args, **kw):
            spans.append(list(args[4]))
            return real(*args, **kw)

        monkeypatch.setattr(trailseek, "find_corridors", spy)
        ctx = self.seek_context()
        ctx.exposure = presets.EXPOSURE_NOT_IN_CONTROL
        quiet = analysis("o", "1" * 10 + "2" * 20 + "1" * 10, cost_s=4000.0)
        calm = analysis("t", "1" * 45, cost_s=3000.0, shift=100)
        world, shape, _info = self.run(
            monkeypatch, {"o": quiet, "t": calm}, [trip_of("t", 4.5)], ctx
        )
        assert world.requests == [] and shape == "o"
        assert all(not found for found in spans), spans
        assert refine.seek_weights(ctx.exposure) == {"3": 1.0, "4": 8.0, "5": 16.0}

    # --- review r1 -------------------------------------------------------------

    def test_a_ride_on_the_roadway_only_graph_does_not_seek(self, monkeypatch) -> None:
        # Group Ride with trails off at 100: the no-trail graph has no trails, and
        # through points would snap to the roads beside them.
        ctx = self.seek_context()
        ctx.roadway_only = True
        world, shape, info = self.run(monkeypatch, {}, [], ctx)
        assert info["seek"]["limited"] == "roadway_only"
        assert self.asked == [] and world.requests == [] and shape == "o"

    def test_the_table_read_has_the_legs_time_as_its_timeout(self, monkeypatch) -> None:
        self.run(monkeypatch, {}, [NO_ROUTE])
        assert self.table_kw["timeout_s"] == pytest.approx(trailseek.TABLE_TIMEOUT_S)
        ctx = self.seek_context(deadline_s=refine.REFINE_TRACE_RESERVE_S + 2.2)
        self.run(monkeypatch, {}, [NO_ROUTE], ctx)
        assert self.table_kw["timeout_s"] == pytest.approx(2.2, abs=0.1)

    @pytest.mark.parametrize(
        "variant,when,read",
        [("standard", "weekend", ""), ("weekend", "weekend", "weekend"), ("weekend", "night", "")],
    )
    def test_the_table_reads_a_closure_only_where_the_graph_opens_it(
        self, monkeypatch, variant, when, read
    ) -> None:
        # Hunt X1 review: the seek read the table's roads closed to cars in the ride's time
        # on every graph (before: the ride's time, "weekend", here on the standard graph too),
        # so it offered a corridor the standard graph prices as the road with cars. It reads
        # them as `routing.classify` does now (`routing.car_free_reading`).
        ctx = self.seek_context()
        ctx.variant, ctx.when = variant, when
        self.run(monkeypatch, {}, [NO_ROUTE], ctx)
        assert [asked[4] for asked in self.asked] == [read]

    def test_a_table_read_past_its_timeout_ends_the_seek_for_time(self, monkeypatch) -> None:
        self.segments = trailseek.SeekOutOfTime("slow")
        world, shape, info = self.run(monkeypatch, {}, [])
        assert info["seek"]["limited"] == "time" and world.requests == [] and shape == "o"

    def test_a_corridor_search_that_fails_is_reported_and_the_route_kept(self, monkeypatch) -> None:
        def broken(*args, **kw):
            raise trailseek.SeekError("a step of no cost")

        monkeypatch.setattr(trailseek, "find_corridors", broken)
        world, shape, info = self.run(monkeypatch, {}, [])
        assert info["seek"]["limited"] == "error" and world.requests == [] and shape == "o"

    def test_a_corridor_search_past_its_time_ends_the_seek(self, monkeypatch) -> None:
        def slow(*args, **kw):
            raise trailseek.SeekOutOfTime("slow")

        monkeypatch.setattr(trailseek, "find_corridors", slow)
        world, _shape, info = self.run(monkeypatch, {}, [])
        assert info["seek"]["limited"] == "time" and world.requests == []

    def test_the_corridor_search_is_held_to_the_time_a_candidate_needs(self, monkeypatch) -> None:
        seen: list = []
        real = trailseek.find_corridors

        def spy(*args, **kw):
            seen.append((routing.clock(), kw))
            return real(*args, **kw)

        monkeypatch.setattr(trailseek, "find_corridors", spy)
        world, _shape, _info = self.run(monkeypatch, {}, [NO_ROUTE])
        ((now, kw),) = seen
        assert kw["clock"] is routing.clock
        # The leg's stop (6 s on) less a candidate's least.
        assert kw["stop_at"] - now == pytest.approx(
            trailseek.SEEK_BUDGET_S - trailseek.SEEK_ROUND_MIN_S, abs=0.3
        )

    def test_no_corridor_search_once_a_slow_table_read_has_used_the_time(self, monkeypatch) -> None:
        now = [routing.clock()]
        monkeypatch.setattr(routing, "clock", lambda: now[0])
        segments = trail_segments()

        def slow_table(*args, **kw):
            now[0] += trailseek.SEEK_BUDGET_S - trailseek.SEEK_ROUND_MIN_S + 0.1
            return segments

        monkeypatch.setattr(trailseek, "corridor_segments", slow_table)
        searched: list = []
        monkeypatch.setattr(trailseek, "find_corridors", lambda *a, **k: searched.append(1) or [])
        world, _shape, info = self.run(monkeypatch, {}, [])
        assert info["seek"]["limited"] == "time" and searched == [] and world.requests == []

    def test_only_the_kept_exclusions_in_the_legs_band_are_sent(self, monkeypatch) -> None:
        near = (BASE[0] + 0.03, BASE[1] + 200 / KY)
        far = (BASE[0] + 0.03, BASE[1] + 9000 / KY)
        ctx = self.seek_context()
        ctx.kept_excludes = [near, far]
        calm = analysis("t", "1" * 45, cost_s=3000.0, shift=100)
        world, shape, info = self.run(monkeypatch, {"t": calm}, [trip_of("t", 4.5)], ctx)
        (request,) = world.requests
        assert [(p["lon"], p["lat"]) for p in request["exclude_locations"]] == [near]
        assert info["seek"]["tried"][0]["excluded"] == 1 and shape == "t"

    def test_a_much_longer_answer_under_the_exclusions_is_asked_again_without(
        self, monkeypatch
    ) -> None:
        ctx = self.seek_context()
        ctx.kept_excludes = [(BASE[0] + 0.03, BASE[1] + 200 / KY)]
        # 20 km for a 4 km route and a corridor of a few hundred metres' detour.
        long = analysis("long", "1" * 200, cost_s=9000.0, shift=100)
        calm = analysis("t", "1" * 45, cost_s=3000.0, shift=100)
        world, shape, info = self.run(
            monkeypatch,
            {"long": long, "t": calm},
            [trip_of("long", 20.0), trip_of("t", 4.5)],
            ctx,
        )
        first, second = world.requests
        assert "exclude_locations" in first and "exclude_locations" not in second
        assert first["locations"][1:3] == second["locations"][1:3]
        assert [(t["excluded"], t["outcome"], t.get("retry")) for t in info["seek"]["tried"]] == [
            (1, "not_better", None),
            (0, "taken", "longer"),
        ]
        assert shape == "t" and info["seek"]["asked"] == 1
        # One proposal, two routes (review r2).
        assert info["seek"]["routes"] == 2

    def test_a_retry_without_the_exclusions_is_a_route_of_its_own(self, monkeypatch) -> None:
        """F2: a proposal the router has no route for under the search's
        exclusions is asked again without them: one proposal, two routes."""
        ctx = self.seek_context()
        ctx.kept_excludes = [(BASE[0] + 0.03, BASE[1] + 200 / KY)]
        calm = analysis("t", "1" * 45, cost_s=3000.0, shift=100)
        world, shape, info = self.run(monkeypatch, {"t": calm}, [NO_ROUTE, trip_of("t", 4.5)], ctx)
        first, second = world.requests[-2:]
        assert "exclude_locations" in first and "exclude_locations" not in second
        assert info["seek"]["asked"] == 1 and info["seek"]["routes"] == 2
        assert shape == "t"

    def test_an_answer_not_much_longer_is_not_asked_again(self, monkeypatch) -> None:
        ctx = self.seek_context()
        ctx.kept_excludes = [(BASE[0] + 0.03, BASE[1] + 200 / KY)]
        # 5 km: under 1.15 x (4 km and the corridor's detour) and 500 m.
        longer = analysis("t", "1" * 50, cost_s=3000.0, shift=100)
        world, shape, info = self.run(monkeypatch, {"t": longer}, [trip_of("t", 5.0)], ctx)
        assert len(world.requests) == 1 and shape == "t"
        assert refine.SEEK_RETRY_OVER == 0.15 and refine.SEEK_RETRY_SLACK_M == 500.0

    def test_the_length_expected_includes_the_corridors_detour(self, monkeypatch) -> None:
        # Review r2, mutant V19: a corridor said to add 2 km is expected at up to
        # 1.15 x (4 km + 2 km) + 500 m = 7.4 km, so a 6 km answer is not asked
        # again (without the detour it would be past 5.1 km).
        incumbent = self.orig()
        long_way = trailseek.Proposal(
            (
                trailseek.Corridor(
                    entry=BASE,
                    exit=BASE,
                    trail_m=1000.0,
                    gain_m=1000.0,
                    detour_m=2000.0,
                    score=0.0,
                    t_in=0.0,
                    t_out=1000.0,
                ),
            )
        )
        assert refine._expected_m(incumbent, long_way) == pytest.approx(
            (4000.0 + 2000.0) * 1.15 + 500.0
        )
        real = trailseek.propose

        def detoured(corridors, *args, **kw):
            return [
                trailseek.Proposal(
                    tuple(dataclasses.replace(c, detour_m=2000.0) for c in p.corridors)
                )
                for p in real(corridors, *args, **kw)
            ]

        monkeypatch.setattr(trailseek, "propose", detoured)
        ctx = self.seek_context()
        ctx.kept_excludes = [(BASE[0] + 0.03, BASE[1] + 200 / KY)]
        six_km = analysis("t", "1" * 60, cost_s=3000.0, shift=100)
        world, shape, info = self.run(monkeypatch, {"t": six_km}, [trip_of("t", 6.0)], ctx)
        assert len(world.requests) == 1 and shape == "t"
        assert info["seek"]["routes"] == 1 and info["seek"]["tried"][0]["detour_m"] == 2000

    def test_the_retry_is_not_started_without_the_time(self, monkeypatch) -> None:
        now = [routing.clock()]
        monkeypatch.setattr(routing, "clock", lambda: now[0])
        ctx = self.seek_context()
        ctx.kept_excludes = [(BASE[0] + 0.03, BASE[1] + 200 / KY)]
        long = analysis("long", "1" * 200, cost_s=9000.0, shift=100)
        world = SeekWorld(
            monkeypatch, {"o": self.orig(), "long": long}, [NO_ROUTE, trip_of("long", 20.0)]
        )
        real_call = world.call

        def call(variant, endpoint, payload, deadline):
            answer = real_call(variant, endpoint, payload, deadline)
            if asks_through(payload):
                now[0] += trailseek.SEEK_BUDGET_S - trailseek.SEEK_ROUND_MIN_S + 0.5
            return answer

        monkeypatch.setattr(routing, "_call", call)
        _kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert [r for r in world.requests if asks_through(r)][1:] == []
        assert [t["outcome"] for t in info["seek"]["tried"]] == ["not_better"]


class TestExposureSpans:
    def test_each_busy_piece_is_a_span_weighted_by_its_tier(self) -> None:
        a = analysis("a", "1334155")
        spans, traced = refine.exposure_spans(a)
        assert traced == 700.0
        assert spans == [
            (100.0, 200.0, 1.0),
            (200.0, 300.0, 1.0),
            (300.0, 400.0, 2.0),
            (500.0, 600.0, 3.0),
            (600.0, 700.0, 3.0),
        ]

    def test_a_route_with_no_pieces_has_no_length(self) -> None:
        a = analysis("a", "1")
        a.pieces, a.classes = [], []
        assert refine.exposure_spans(a) == ([], None)


class TestSeekRuns:
    def test_the_plan_runs_it_from_the_top_of_the_old_slider(self) -> None:
        assert trailseek.seek_for(presets.calm_rate_for(100))
        assert not trailseek.seek_for(presets.calm_rate_for(99))
        assert not trailseek.seek_for(presets.calm_rate_for(80))


def leg_of(name: str, km: float = 8.7, cost: float = 4000.0) -> dict:
    return {"shape": name, "summary": {"length": km, "time": 100.0 * km, "cost": cost}}


def one_leg(name: str, km: float = 8.7, cost: float = 4000.0) -> dict:
    """A route of one leg: what the router answers a leg asked for alone."""
    return {
        "legs": [leg_of(name, km, cost)],
        "summary": {"length": km, "time": 100 * km, "cost": cost},
    }


def multi_trip(names: list[str], km: float = 8.7, cost: float = 4000.0) -> dict:
    return {
        "legs": [leg_of(name, km, cost) for name in names],
        "summary": {
            "length": km * len(names),
            "time": 100.0 * km * len(names),
            "cost": cost * len(names),
            "min_lat": 38.0,
        },
    }


def leg_number(shape: str) -> int:
    """Which leg a shape name belongs to: "o1", "t1" are the first leg's."""
    return int(shape[-1]) - 1


class LegWorld(SeekWorld):
    """A SeekWorld whose readings are by the legs' shapes, joined with "+"."""

    def __init__(self, monkeypatch, analyses: dict, routes: list) -> None:
        super().__init__(monkeypatch, analyses, routes)
        self.read: list[str] = []

        def read(trip, ctx, deadline):
            key = "+".join(leg["shape"] for leg in trip["legs"])
            self.read.append(key)
            return self.analyses[key]

        monkeypatch.setattr(refine, "analyse", read)

    def asked(self) -> list[dict]:
        return [r for r in self.requests if asks_through(r)]


def leg_orig(number: int, **kw) -> refine.Analysis:
    """A leg as the router gave it: 1,000 m of LTS 3 in 4,000."""
    return analysis(f"o{number}", "1" * 10 + "3" * 10 + "1" * 20, cost_s=4000.0, **kw)


def whole_of(*legs: refine.Analysis, **kw) -> refine.Analysis:
    """The whole route's reading, from its legs'."""
    tiers = "".join("1" * 10 + "3" * 10 + "1" * 20 for _ in legs)
    whole = analysis(
        "+".join(a_name(i) for i in range(len(legs))), tiers, cost_s=4000.0 * len(legs)
    )
    whole.via_m = [4000.0 * (i + 1) for i in range(len(legs) - 1)]
    for key, value in kw.items():
        setattr(whole, key, value)
    return whole


def a_name(i: int) -> str:
    return f"o{i + 1}"


class TestSeekLegByLeg:
    """OWNER-DECISIONS 203, "Now, before rebuild": the seek runs leg by leg on
    plans with stops: each stretch between consecutive locations is asked for
    alone, its own corridors, its own guard, its share of the budget."""

    @pytest.fixture(autouse=True)
    def trails(self, monkeypatch):
        self.tables: list[int] = []
        self.none_for: set[int] = set()

        def table(schema, guide, width_m, has_facility, when, avoid_unpaved=False, **kw):
            number = round((guide[0][0][0] - BASE[0]) / 0.1)
            self.tables.append(number)
            if number in self.none_for:
                return []
            return trail_segments(0.01 + 0.1 * number, 0.09 + 0.1 * number)

        monkeypatch.setattr(trailseek, "corridor_segments", table)

        def line_of(shape):
            number = leg_number(shape) if shape[-1].isdigit() else 0
            return [(BASE[0] + 0.1 * number + i * 0.01, BASE[1]) for i in range(11)]

        monkeypatch.setattr(routing, "decode_polyline6", line_of)

    def leg_context(self, legs=2, step=0.1, deadline_s=40.0) -> refine.Context:
        ctx = context(rate=10.0)
        ctx.points = [[BASE[0] + step * i, BASE[1]] for i in range(legs + 1)]
        ctx.request["locations"] = [{"lon": lon, "lat": lat} for lon, lat in ctx.points]
        ctx.deadline = routing.Deadline(routing.clock() + deadline_s, 35)
        ctx.seek = True
        ctx.schema = "live"
        ctx.with_facility = True
        ctx.when = "weekend"
        return ctx

    def plan(self, monkeypatch, analyses, routes, legs=2, ctx=None):
        """The plan's refine on `legs` legs: the exclusion round has no route, so
        what follows is the seek's."""
        names = [f"o{i + 1}" for i in range(legs)]
        base = {name: leg_orig(i + 1) for i, name in enumerate(names)}
        base["+".join(names)] = whole_of(*base.values())
        world = LegWorld(monkeypatch, {**base, **analyses}, [NO_ROUTE, *routes])
        kept, info = refine.refine(multi_trip(names), ctx or self.leg_context(legs))
        return world, kept, info

    def calm(self, number: int, **kw) -> refine.Analysis:
        return analysis(f"t{number}", "1" * 40, cost_s=3000.0, **kw)

    def test_each_leg_is_asked_for_alone_between_its_own_locations(self, monkeypatch) -> None:
        analyses = {
            "t1": self.calm(1),
            "t2": self.calm(2),
            "t1+o2": whole_of(leg_orig(1), leg_orig(2)),
            "t1+t2": whole_of(leg_orig(1), leg_orig(2)),
        }
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 3000.0)]
        world, kept, info = self.plan(monkeypatch, analyses, routes)
        first, second = world.asked()
        ctx = self.leg_context()
        assert [len(r["locations"]) for r in (first, second)] == [4, 4]
        assert (first["locations"][0], first["locations"][-1]) == (
            ctx.request["locations"][0],
            ctx.request["locations"][1],
        )
        assert (second["locations"][0], second["locations"][-1]) == (
            ctx.request["locations"][1],
            ctx.request["locations"][2],
        )
        assert [p["type"] for p in first["locations"][1:3]] == ["through", "through"]
        lons = [p["lon"] for p in second["locations"][1:3]]
        assert all(BASE[0] + 0.1 < lon < BASE[0] + 0.2 for lon in lons)
        assert self.tables == [0, 1]
        seek = info["seek"]
        assert (seek["legs"], seek["corridors"], seek["asked"], seek["taken"]) == (2, 2, 2, True)
        assert [(t["leg"], t["outcome"]) for t in seek["tried"]] == [(0, "taken"), (1, "taken")]
        assert seek["limited"] is None

    def test_a_leg_taken_is_spliced_into_the_trip_and_its_summary(self, monkeypatch) -> None:
        analyses = {
            "t1": self.calm(1),
            "t2": self.calm(2),
            "t1+o2": whole_of(leg_orig(1), leg_orig(2)),
            "t1+t2": whole_of(leg_orig(1), leg_orig(2)),
        }
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.5, 3500.0)]
        world, kept, _info = self.plan(monkeypatch, analyses, routes)
        assert [leg["shape"] for leg in kept["legs"]] == ["t1", "t2"]
        summary = kept["summary"]
        assert summary["length"] == pytest.approx(8.7 * 2 - 8.7 + 9.0 - 8.7 + 9.5)
        assert summary["time"] == pytest.approx(100.0 * (9.0 + 9.5))
        assert summary["cost"] == pytest.approx(3000.0 + 3500.0)
        assert summary["min_lat"] == 38.0
        # One reading of the whole trip, last, for the answer to reuse.
        assert world.read[-1] == "t1+t2"

    def test_a_leg_with_nothing_to_find_is_left_as_it_was(self, monkeypatch) -> None:
        self.none_for = {0}
        analyses = {
            "t2": self.calm(2),
            "o1+t2": whole_of(leg_orig(1), leg_orig(2)),
        }
        world, kept, info = self.plan(monkeypatch, analyses, [one_leg("t2", 9.0, 3000.0)])
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "t2"]
        assert len(world.asked()) == 1 and info["seek"]["tried"][0]["leg"] == 1
        assert info["seek"]["corridors"] == 1

    def test_a_leg_kept_as_it_was_leaves_the_trip_untouched(self, monkeypatch) -> None:
        worse = analysis("t1", "1" * 40, cost_s=9000.0)
        world, kept, info = self.plan(monkeypatch, {"t1": worse, "t2": worse}, [one_leg("t1")] * 2)
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "o2"]
        assert info["seek"]["taken"] is False
        assert {t["outcome"] for t in info["seek"]["tried"]} == {"not_better"}
        # No whole reading but the first: nothing was spliced.
        assert world.read.count("o1+o2") == 1 and "t1+o2" not in world.read

    def test_the_guard_is_against_each_legs_own_exposure(self, monkeypatch) -> None:
        # 75 m over the leg's 1,000 m is past its allowance (2% and 50 m), though
        # 75 m over the whole trip's 2,000 m is well inside it.
        busier = self.calm(1)
        busier.exposure_m = 1075.0
        analyses = {
            "t1": busier,
            "t2": self.calm(2),
            "o1+t2": whole_of(leg_orig(1), leg_orig(2)),
        }
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 3000.0)]
        _w, kept, info = self.plan(monkeypatch, analyses, routes)
        assert [(t["leg"], t["outcome"]) for t in info["seek"]["tried"]] == [
            (0, "busier"),
            (1, "taken"),
        ]
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "t2"]

    def test_a_leg_may_not_trade_exposure_with_another(self, monkeypatch) -> None:
        # The first leg was cleaned up by the search; the second may not take what
        # the first saved.
        analyses = {"t1": self.calm(1), "t2": self.calm(2)}
        busier = self.calm(2)
        busier.exposure_m = 1500.0
        analyses["t2"] = busier
        analyses["t1+o2"] = whole_of(leg_orig(1), leg_orig(2))
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 100.0)]
        _w, kept, info = self.plan(monkeypatch, analyses, routes)
        assert [t["outcome"] for t in info["seek"]["tried"]] == ["taken", "busier"]
        assert [leg["shape"] for leg in kept["legs"]] == ["t1", "o2"]

    def test_the_budget_is_shared_by_span_with_at_least_a_candidates_worth(
        self, monkeypatch
    ) -> None:
        # Four legs at 6 s: a quarter is 1.5 s and a third of what is left 2 s, each
        # under the least a leg is given; then a half, and the last takes the rest
        # (no time passes here).
        analyses = {f"t{i}": analysis(f"t{i}", "1" * 40, cost_s=9000.0) for i in range(1, 5)}
        routes = [one_leg(f"t{i}") for i in range(1, 5)]
        world, _kept, info = self.plan(
            monkeypatch, analyses, routes, legs=4, ctx=self.leg_context(4)
        )
        least = trailseek.SEEK_LEG_MIN_S
        assert world.deadlines == pytest.approx([least, least, 3.0, 6.0], abs=0.4)
        assert info["seek"]["asked"] == 4 and info["seek"]["limited"] is None

    def test_a_longer_leg_gets_a_bigger_share(self, monkeypatch) -> None:
        # Legs of 8.7 and 17.4 km: a third of 6 s is 2 s (the floor gives 2.5 s), not
        # the half that sharing by count would give.
        ctx = self.leg_context(2)
        ctx.points[2] = [BASE[0] + 0.3, BASE[1]]
        ctx.request["locations"][2] = {"lon": BASE[0] + 0.3, "lat": BASE[1]}
        worse = {f"t{i}": analysis(f"t{i}", "1" * 40, cost_s=9000.0) for i in (1, 2)}
        world, _kept, _info = self.plan(monkeypatch, worse, [one_leg("t1"), one_leg("t2")], ctx=ctx)
        assert world.deadlines[0] == pytest.approx(trailseek.SEEK_LEG_MIN_S, abs=0.2)
        assert world.deadlines[1] == pytest.approx(trailseek.SEEK_BUDGET_S, abs=0.5)

    def test_a_leg_with_no_room_is_skipped_and_the_rest_share_the_budget(self, monkeypatch) -> None:
        # The second leg is 0.87 km: too short for a corridor, and not counted.
        ctx = self.leg_context(2)
        ctx.points[2] = [BASE[0] + 0.11, BASE[1]]
        ctx.request["locations"][2] = {"lon": BASE[0] + 0.11, "lat": BASE[1]}
        analyses = {"t1": self.calm(1), "t1+o2": whole_of(leg_orig(1), leg_orig(2))}
        world, _kept, info = self.plan(monkeypatch, analyses, [one_leg("t1", 9.0, 3000.0)], ctx=ctx)
        assert self.tables == [0]
        assert world.deadlines[0] == pytest.approx(trailseek.SEEK_BUDGET_S, abs=0.5)
        assert info["seek"]["legs"] == 2 and info["seek"]["asked"] == 1

    def test_no_leg_with_room_is_a_span_limit(self, monkeypatch) -> None:
        ctx = self.leg_context(2, step=0.01)
        world, _kept, info = self.plan(monkeypatch, {}, [], ctx=ctx)
        assert info["seek"]["limited"] == "span" and world.asked() == [] and self.tables == []

    def test_a_leg_out_of_time_leaves_the_rest_of_the_budget_to_the_next(self, monkeypatch) -> None:
        """Combined correctness review, SF1: one leg's "time" ended the loop, so a
        later leg with budget left was never tried. The first leg's candidate runs
        past its deadline; the second leg is still sought, and taken."""
        ran_out = routing.DeadlineExceeded("out of time")
        analyses = {"t2": self.calm(2), "o1+t2": whole_of(leg_orig(1), leg_orig(2))}
        world, kept, info = self.plan(monkeypatch, analyses, [ran_out, one_leg("t2", 9.0, 3000.0)])
        assert info["seek"]["limited"] == "time" and len(world.asked()) == 2
        assert self.tables == [0, 1]
        assert [(t["leg"], t["outcome"]) for t in info["seek"]["tried"]] == [(1, "taken")]
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "t2"]

    def test_the_seek_ends_when_its_budget_is_gone(self, monkeypatch) -> None:
        """What does end it: the budget, not one leg's share. The first leg's
        candidate takes all of it."""
        now = [routing.clock()]
        monkeypatch.setattr(routing, "clock", lambda: now[0])
        ctx = self.leg_context(2)
        base = {"o1": leg_orig(1), "o2": leg_orig(2), "o1+o2": whole_of(leg_orig(1), leg_orig(2))}

        class Slow(LegWorld):
            def call(self, variant, endpoint, payload, deadline):
                if asks_through(payload):
                    now[0] += trailseek.SEEK_BUDGET_S
                    raise routing.DeadlineExceeded("out of time")
                return super().call(variant, endpoint, payload, deadline)

        world = Slow(monkeypatch, base, [NO_ROUTE])
        kept, info = refine.refine(multi_trip(["o1", "o2"]), ctx)
        assert info["seek"]["limited"] == "time" and self.tables == [0]
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "o2"]
        assert world.read.count("o2") == 0

    def test_a_table_that_cannot_be_read_ends_the_seek_for_every_leg(self, monkeypatch) -> None:
        def broken(*args, **kw):
            raise RuntimeError("the database is down")

        monkeypatch.setattr(trailseek, "corridor_segments", broken)
        world, kept, info = self.plan(monkeypatch, {}, [])
        assert info["seek"]["limited"] == "table" and world.asked() == []
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "o2"]

    def test_a_whole_route_that_cannot_be_read_after_the_splice_is_not_taken(
        self, monkeypatch
    ) -> None:
        unread = whole_of(leg_orig(1), leg_orig(2), events=None)
        analyses = {"t1": self.calm(1), "t1+t2": unread, "t2": self.calm(2)}
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 3000.0)]
        world, kept, info = self.plan(monkeypatch, analyses, routes)
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "o2"]
        assert info["seek"]["taken"] is False and info["seek"]["limited"] == "unread"
        assert kept["summary"]["length"] == pytest.approx(17.4)

    def test_a_whole_route_the_router_cannot_be_asked_for_is_not_taken(self, monkeypatch) -> None:
        analyses = {"t1": self.calm(1), "t2": self.calm(2)}
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 3000.0)]
        world = LegWorld(
            monkeypatch,
            {
                "o1": leg_orig(1),
                "o2": leg_orig(2),
                "o1+o2": whole_of(leg_orig(1), leg_orig(2)),
                **analyses,
            },
            [NO_ROUTE, *routes],
        )
        real = refine.analyse

        def failing(trip, ctx, deadline):
            if [leg["shape"] for leg in trip["legs"]][:1] == ["t1"] and len(trip["legs"]) == 2:
                raise routing.RouterUnavailable("down")
            return real(trip, ctx, deadline)

        monkeypatch.setattr(refine, "analyse", failing)
        kept, info = refine.refine(multi_trip(["o1", "o2"]), self.leg_context())
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "o2"]
        assert info["seek"]["taken"] is False and world.asked()

    def test_each_leg_is_scored_against_the_leg_the_trip_has(self, monkeypatch) -> None:
        # The first leg's candidate is better than the original and taken; the
        # second is compared with the second leg's own reading, not the first's.
        cheaper = analysis("t2", "1" * 40, cost_s=3990.0)
        analyses = {
            "t1": self.calm(1),
            "t2": cheaper,
            "t1+o2": whole_of(leg_orig(1), leg_orig(2)),
            "t1+t2": whole_of(leg_orig(1), leg_orig(2)),
        }
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 3990.0)]
        _w, kept, info = self.plan(monkeypatch, analyses, routes)
        # 10 s is the least gain: this second candidate is quieter but gains the
        # 1,000 m of exposure at the rate, which is far more.
        assert [t["outcome"] for t in info["seek"]["tried"]] == ["taken", "taken"]
        assert info["seek"]["tried"][1]["score_gain_s"] == pytest.approx(
            10.0 + QUIET_COST * 10.0 * 1000.0, abs=1.0
        )
        assert [leg["shape"] for leg in kept["legs"]] == ["t1", "t2"]

    def test_the_trip_must_have_a_leg_for_each_stretch(self, monkeypatch) -> None:
        ctx = self.leg_context(3)
        world = LegWorld(monkeypatch, {"o1+o2": whole_of(leg_orig(1), leg_orig(2))}, [NO_ROUTE])
        _kept, info = refine.refine(multi_trip(["o1", "o2"]), ctx)
        assert info["seek"]["limited"] == "points" and world.asked() == []

    def test_a_first_reading_without_its_legs_falls_back_to_the_legs_own(self, monkeypatch) -> None:
        # Where the trip's first reading does not say where its legs run, the guard
        # reference is the leg's own exposure when the seek started.
        busier = self.calm(1)
        busier.exposure_m = 1075.0
        whole = whole_of(leg_orig(1), leg_orig(2))
        whole.via_m = []
        analyses = {"t1": busier, "t2": self.calm(2), "o1+o2": whole, "o1+t2": whole}
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 3000.0)]
        _w, _kept, info = self.plan(monkeypatch, analyses, routes)
        assert [t["outcome"] for t in info["seek"]["tried"]] == ["busier", "taken"]

    def test_the_guard_is_against_what_the_router_first_gave_not_what_the_search_left(
        self, monkeypatch
    ) -> None:
        # The router first gave each leg 2,000 m of exposure; by the time the seek
        # runs the leg reads 1,000. A candidate of 1,500 is inside the first's
        # allowance (2% and 50 m over 2,000) and is taken.
        first = analysis("o1+o2", ("1" * 10 + "3" * 20 + "1" * 10) * 2, cost_s=8000.0)
        first.via_m = [4000.0]
        candidate = analysis("t1", "1" * 40, cost_s=100.0)
        candidate.exposure_m = 1500.0
        self.none_for = {1}
        analyses = {
            "o1+o2": first,
            "t1": candidate,
            "t1+o2": whole_of(leg_orig(1), leg_orig(2)),
        }
        _w, kept, info = self.plan(monkeypatch, analyses, [one_leg("t1", 9.0, 3000.0)])
        assert [t["outcome"] for t in info["seek"]["tried"]] == ["taken"]
        assert [leg["shape"] for leg in kept["legs"]] == ["t1", "o2"]

    # --- review r1 -------------------------------------------------------------

    def test_each_leg_is_guarded_against_its_own_first_exposure_not_its_neighbours(
        self, monkeypatch
    ) -> None:
        # Asymmetric legs (mutant R25): the router first gave leg 1 2,000 m of
        # exposure and leg 2 500. A candidate of 1,500 on each is inside leg 1's
        # allowance and far past leg 2's.
        first = analysis("o1+o2", "3" * 20 + "1" * 20 + "3" * 5 + "1" * 35, cost_s=8000.0)
        first.via_m = [4000.0]
        t1, t2 = self.calm(1), self.calm(2)
        t1.exposure_m = t2.exposure_m = 1500.0
        t1.cost_s = t2.cost_s = 100.0
        analyses = {
            "o1+o2": first,
            "t1": t1,
            "t2": t2,
            "t1+o2": whole_of(leg_orig(1), leg_orig(2)),
        }
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 3000.0)]
        _w, kept, info = self.plan(monkeypatch, analyses, routes)
        assert [(t["leg"], t["outcome"]) for t in info["seek"]["tried"]] == [
            (0, "taken"),
            (1, "busier"),
        ]
        assert [leg["shape"] for leg in kept["legs"]] == ["t1", "o2"]

    def slow_legs(
        self, monkeypatch, read_s: float, table_s: float = 0.0, deadline_s=40.0, second_km=None
    ):
        """The plan on a clock that each leg's own reading moves on by `read_s`,
        and each table read by `table_s`: (world, kept, info, the readings'
        deadlines, as seconds from their start)."""
        now = [routing.clock()]
        monkeypatch.setattr(routing, "clock", lambda: now[0])
        ctx = self.leg_context(2, deadline_s=deadline_s)
        if second_km:
            # A second leg longer than the first, so the first's share is the least.
            ctx.points[2] = [BASE[0] + 0.1 + second_km / 87.0, BASE[1]]
            ctx.request["locations"][2] = {"lon": ctx.points[2][0], "lat": BASE[1]}
        worse = {f"t{i}": analysis(f"t{i}", "1" * 40, cost_s=9000.0) for i in (1, 2)}
        base = {
            "o1": leg_orig(1),
            "o2": leg_orig(2),
            "o1+o2": whole_of(leg_orig(1), leg_orig(2)),
            **worse,
        }
        world = LegWorld(monkeypatch, base, [NO_ROUTE, one_leg("t1"), one_leg("t2")])
        read = refine.analyse
        allowances: list[float] = []

        def slow(trip, ctx, deadline):
            got = read(trip, ctx, deadline)
            shape = trip["legs"][0]["shape"]
            if len(trip["legs"]) == 1 and shape.startswith("o"):
                allowances.append(deadline.at - now[0])
                now[0] += read_s.get(shape, 0.0) if isinstance(read_s, dict) else read_s
                if now[0] > deadline.at:
                    raise routing.DeadlineExceeded("the leg's reading ran out")
            return got

        monkeypatch.setattr(refine, "analyse", slow)
        table = trailseek.corridor_segments

        def slow_table(*args, **kw):
            now[0] += table_s
            return table(*args, **kw)

        monkeypatch.setattr(trailseek, "corridor_segments", slow_table)
        kept, info = refine.refine(multi_trip(["o1", "o2"]), ctx)
        return world, kept, info, allowances

    def test_a_leg_s_own_reading_has_its_own_allowance(self, monkeypatch) -> None:
        """Combined correctness review, SF1: on Bethesda - Silver Spring - College
        Park at Trailmaxxing 100 the seek never ran. Leg 0's share was the least a
        leg is given (2.5 s); reading its route took 0.45 to 0.6 s and its table
        0.13 s, which left it under SEEK_ROUND_MIN_S, every time, and the loop
        stopped there. The reading has an allowance of its own now: both legs are
        sought."""
        world, _kept, info, allowances = self.slow_legs(
            monkeypatch, read_s=0.6, table_s=0.13, second_km=17.4
        )
        assert self.tables == [0, 1]
        assert len(world.asked()) == 2
        assert [t["leg"] for t in info["seek"]["tried"]] == [0, 1]
        assert info["seek"]["limited"] is None
        assert allowances == pytest.approx([refine.SEEK_LEG_READ_S] * 2)

    def test_a_reading_that_uses_its_whole_allowance_still_leaves_the_leg_its_share(
        self, monkeypatch
    ) -> None:
        world, _kept, info, _a = self.slow_legs(monkeypatch, read_s=refine.SEEK_LEG_READ_S)
        assert self.tables == [0, 1] and len(world.asked()) == 2

    def test_a_reading_past_its_allowance_skips_that_leg_only(self, monkeypatch) -> None:
        world, _kept, info, _a = self.slow_legs(monkeypatch, read_s=refine.SEEK_LEG_READ_S + 0.1)
        assert self.tables == [] and world.asked() == [] and info["seek"]["limited"] == "time"
        # Only the first leg's reading runs past its allowance: the second is sought.
        self.tables.clear()
        world, _kept, info, _a = self.slow_legs(
            monkeypatch, read_s={"o1": refine.SEEK_LEG_READ_S + 0.1}
        )
        assert self.tables == [1] and len(world.asked()) == 1
        assert [t["leg"] for t in info["seek"]["tried"]] == [1]
        assert info["seek"]["limited"] == "time"

    def test_the_readings_never_run_into_the_time_kept_for_the_answer(self, monkeypatch) -> None:
        # 3 s left past the reserve: the first leg's reading may have them, not
        # its full allowance on top of a budget that has none.
        world, _kept, info, allowances = self.slow_legs(
            monkeypatch, read_s=1.5, deadline_s=refine.REFINE_TRACE_RESERVE_S + 3.0
        )
        assert allowances[0] == pytest.approx(min(refine.SEEK_LEG_READ_S, 3.0))
        assert info["seek"]["limited"] == "time"
        assert len(world.asked()) <= 1

    def test_a_late_leg_is_held_to_the_seeks_stop(self, monkeypatch) -> None:
        # 2.3 s left (mutant R8): the leg's least (2.5 s) may not run past the stop
        # and into the time kept back for the answer's traces.
        # On a clock that stands still: on the wall clock the 2.3 s are only 0.3 s above the
        # seek's least round, and a garbage collection or a busy machine's scheduler landing
        # inside them ate those 0.3 s often enough that the leg was sometimes never asked.
        now = [routing.clock()]
        monkeypatch.setattr(routing, "clock", lambda: now[0])
        ctx = self.leg_context(2, deadline_s=refine.REFINE_TRACE_RESERVE_S + 2.3)
        worse = {f"t{i}": analysis(f"t{i}", "1" * 40, cost_s=9000.0) for i in (1, 2)}
        world, _kept, _info = self.plan(monkeypatch, worse, [one_leg("t1"), one_leg("t2")], ctx=ctx)
        assert world.deadlines[0] == pytest.approx(2.3)
        assert max(world.deadlines) <= 2.3 + 1e-9

    def test_a_table_that_cannot_be_read_is_not_read_again_for_the_next_leg(
        self, monkeypatch
    ) -> None:
        # Mutant R22: the failure ends the later legs; it is not met again.
        calls: list = []

        def broken(*args, **kw):
            calls.append(args)
            raise RuntimeError("the database is down")

        monkeypatch.setattr(trailseek, "corridor_segments", broken)
        world, _kept, info = self.plan(monkeypatch, {}, [])
        assert len(calls) == 1 and info["seek"]["limited"] == "table" and world.asked() == []

    def test_the_whole_trip_is_guarded_as_well_as_each_leg(self, monkeypatch) -> None:
        # Each leg 60 m over its 1,000 m is inside its own allowance (1,070 m);
        # the whole trip 120 m over its 2,000 is past the trip's (2,090 m).
        t1, t2 = self.calm(1), self.calm(2)
        t1.exposure_m = t2.exposure_m = 1060.0
        for whole_m, taken in ((2120.0, False), (2080.0, True)):
            analyses = {
                "t1": t1,
                "t2": t2,
                "t1+o2": whole_of(leg_orig(1), leg_orig(2)),
                "t1+t2": whole_of(leg_orig(1), leg_orig(2), exposure_m=whole_m),
            }
            routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 3000.0)]
            _w, kept, info = self.plan(monkeypatch, analyses, routes)
            assert [t["outcome"] for t in info["seek"]["tried"]] == ["taken", "taken"]
            assert info["seek"]["taken"] is taken
            if taken:
                assert [leg["shape"] for leg in kept["legs"]] == ["t1", "t2"]
            else:
                assert [leg["shape"] for leg in kept["legs"]] == ["o1", "o2"]
                assert info["seek"]["limited"] == "busier"
                assert info["exposure_after_m"] == info["exposure_before_m"]
            assert info["seek"]["whole_trip"] == ("taken" if taken else "busier")

    # --- review r2 -------------------------------------------------------------

    def test_the_whole_trip_is_guarded_against_the_first_exposure_not_the_searchs_best(
        self, monkeypatch
    ) -> None:
        # Mutant V18: the exclusion search found a calmer whole route (1,500 m of
        # exposure) than the router's first (2,000 m). A spliced trip of 1,800 m is
        # inside the first's allowance (2,090 m), though past the best's (1,580 m),
        # and is taken: Traffic wins is against what the router first gave.
        searched = analysis("s", "1" * 80, cost_s=7000.0)
        searched.exposure_m = 1500.0
        searched.via_m = [4000.0]
        t1, t2 = self.calm(1), self.calm(2)
        t1.exposure_m = t2.exposure_m = 1060.0
        analyses = {
            "o1": leg_orig(1),
            "o2": leg_orig(2),
            "o1+o2": whole_of(leg_orig(1), leg_orig(2)),
            "s1+s2": searched,
            "s1": leg_orig(1),
            "s2": leg_orig(2),
            "t1": t1,
            "t2": t2,
            "t1+s2": whole_of(leg_orig(1), leg_orig(2)),
            "t1+t2": whole_of(leg_orig(1), leg_orig(2), exposure_m=1800.0),
        }
        routes = [
            multi_trip(["s1", "s2"]),
            one_leg("t1", 9.0, 3000.0),
            one_leg("t2", 9.0, 3000.0),
        ]
        world = LegWorld(monkeypatch, analyses, routes)
        kept, info = refine.refine(multi_trip(["o1", "o2"]), self.leg_context())
        assert info["rounds"] == 1 and len(world.asked()) == 2
        assert [t["outcome"] for t in info["seek"]["tried"]] == ["taken", "taken"]
        assert info["seek"]["taken"] is True and info["seek"]["whole_trip"] == "taken"
        assert [leg["shape"] for leg in kept["legs"]] == ["t1", "t2"]
        assert info["exposure_after_m"] == 1800.0

    def test_a_busier_whole_trip_is_shown_after_a_leg_ran_out_of_time(self, monkeypatch) -> None:
        # The first leg is taken, the second runs out of time; the spliced trip is
        # past the whole trip's allowance. `limited` keeps the first stop ("time")
        # and `whole_trip` says why the splice was not taken.
        t1 = self.calm(1)
        t1.exposure_m = 1060.0
        analyses = {
            "t1": t1,
            "t1+o2": whole_of(leg_orig(1), leg_orig(2), exposure_m=2120.0),
        }
        routes = [one_leg("t1", 9.0, 3000.0), routing.DeadlineExceeded("out of time")]
        _w, kept, info = self.plan(monkeypatch, analyses, routes)
        seek = info["seek"]
        assert [t["outcome"] for t in seek["tried"]] == ["taken"]
        assert seek["limited"] == "time" and seek["whole_trip"] == "busier"
        assert seek["taken"] is False and seek["asked"] == seek["routes"] == 2
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "o2"]


class TestRouteSpansAndLegs:
    def test_busy_road_is_spans_in_traced_metres(self) -> None:
        a = analysis("a", "1331")
        busy, traced = refine.route_spans(a)
        assert busy == [(100.0, 200.0, 1.0), (200.0, 300.0, 1.0)]
        assert traced == 400.0

    def test_a_stretch_of_the_route_is_cut_out_and_measured_from_its_start(self) -> None:
        a = analysis("a", "1334155")
        busy, traced = refine.route_spans(a, 200.0, 600.0)
        assert busy == [(0.0, 100.0, 1.0), (100.0, 200.0, 2.0), (300.0, 400.0, 3.0)]
        assert traced == 400.0
        busy, traced = refine.route_spans(a, 600.0, None)
        assert busy == [(0.0, 100.0, 3.0)] and traced == 100.0

    def test_a_piece_across_the_cut_is_clipped(self) -> None:
        a = analysis("a", "333")
        busy, traced = refine.route_spans(a, 50.0, 250.0)
        assert busy == [(0.0, 50.0, 1.0), (50.0, 150.0, 1.0), (150.0, 200.0, 1.0)]
        assert traced == 200.0
        assert refine.route_spans(a, 0.0, 1e9)[1] == 300.0

    def test_the_legs_run_between_the_via_points(self) -> None:
        a = analysis("a", "1" * 10)
        a.via_m = [300.0, 700.0]
        assert refine.leg_bounds(a) == [(0.0, 300.0), (300.0, 700.0), (700.0, 1000.0)]
        a.via_m = []
        assert refine.leg_bounds(a) == [(0.0, 1000.0)]

    def test_a_leg_is_a_trip_of_its_own(self) -> None:
        trip = multi_trip(["a", "b"])
        assert refine._leg_trip(trip, 1) == {
            "legs": [trip["legs"][1]],
            "summary": trip["legs"][1]["summary"],
        }

    def test_splicing_replaces_a_leg_and_adjusts_what_the_summary_adds_up(self) -> None:
        trip = multi_trip(["a", "b", "c"])
        spliced = refine._splice(trip, 1, one_leg("x", 10.0, 3000.0))
        assert [leg["shape"] for leg in spliced["legs"]] == ["a", "x", "c"]
        assert spliced["summary"]["length"] == pytest.approx(8.7 * 3 - 8.7 + 10.0)
        assert spliced["summary"]["cost"] == pytest.approx(12_000.0 - 4000.0 + 3000.0)
        assert spliced["summary"]["min_lat"] == 38.0
        # The trip it came from is not changed.
        assert [leg["shape"] for leg in trip["legs"]] == ["a", "b", "c"]
        assert trip["summary"]["length"] == pytest.approx(26.1)

    def test_a_summary_without_a_field_is_left_without_it(self) -> None:
        trip = multi_trip(["a", "b"])
        del trip["summary"]["cost"]
        spliced = refine._splice(trip, 0, one_leg("x", 10.0, 3000.0))
        assert "cost" not in spliced["summary"]
        assert spliced["summary"]["length"] == pytest.approx(8.7 + 10.0)


class TestSeekWiring:
    """Mutation review F11, F12, F2: the order of the wide search and the seek,
    an unread junction reading, and the seek's own count of routes."""

    def test_the_wide_search_runs_before_the_seek_and_hands_it_its_best(self, monkeypatch) -> None:
        order = []
        wide_best = analysis("w", "1" * 40, cost_s=100.0)

        def wide(best, best_trip, first_exposure, stop_at, ctx, info):
            order.append("wide")
            return wide_best, trip_of("w", 4.0)

        def seek(best, best_trip, first_exposure, ctx, info, original=None):
            order.append(("seek", best is wide_best, best_trip["legs"][0]["shape"]))
            return best, best_trip

        monkeypatch.setattr(refine, "_wide", wide)
        monkeypatch.setattr(refine, "_seek", seek)
        World(monkeypatch, {"o": analysis("o", "1" * 40)}, [NO_ROUTE])
        ctx = context(rate=10.0)
        ctx.wide = True
        ctx.seek = True
        kept, _info = refine.refine(trip_of("o", 4.0), ctx)
        assert order == ["wide", ("seek", True, "w")]
        assert kept["legs"][0]["shape"] == "w"

    def test_a_junction_already_located_in_the_plan_is_not_asked_again(self, monkeypatch) -> None:
        # Review speed-1: the candidates share most of their junctions.
        asked = []

        def at(lon, lat, radius) -> dict:
            # An answer that says where it was asked (a node there, its id the radius).
            return {"nodes": [{"lon": lon, "lat": lat, "node_id": radius}]}

        def call(variant, endpoint, payload, deadline):
            asked.append([(p["lon"], p["lat"], p["radius"]) for p in payload["locations"]])
            return [at(p["lon"], p["lat"], p["radius"]) for p in payload["locations"]]

        monkeypatch.setattr(routing, "_call", call)
        ctx = context()
        deadline = routing.Deadline(routing.clock() + 30, 30)
        locate = refine.locator(ctx.variant, deadline, ctx.located)

        def payload(*points, radius=1):
            return {"locations": [{"lon": x, "lat": y, "radius": radius} for x, y in points]}

        first = locate(payload((-77.0, 38.9), (-77.1, 38.9)))
        assert first == [at(-77.0, 38.9, 1), at(-77.1, 38.9, 1)]
        again = locate(payload((-77.1, 38.9), (-77.2, 38.9), (-77.0, 38.9)))
        assert again == [at(-77.1, 38.9, 1), at(-77.2, 38.9, 1), first[0]]
        assert asked[1] == [(-77.2, 38.9, 1)]
        # Only what was asked: another radius is another answer, and nothing new, no call.
        locate(payload((-77.0, 38.9), radius=60))
        assert asked[2] == [(-77.0, 38.9, 60)]
        assert locate(payload((-77.0, 38.9))) == [first[0]] and len(asked) == 3

    def test_two_candidates_sharing_a_junction_ask_it_once_in_the_plan(self, monkeypatch) -> None:
        # Review speed-1, through the plan's own reading (`events_of_raws`): the second
        # candidate's reading asks only its own junction.
        from types import SimpleNamespace

        from core import junctions

        asked = []

        def call(variant, endpoint, payload, deadline):
            if payload["costing"] == "bicycle":
                asked.extend((p["lon"], p["lat"]) for p in payload["locations"])
            return [{} for _ in payload["locations"]]

        def events_of(
            raws,
            when,
            with_facility,
            locate,
            group,
            cut_short=(),
            ratings=None,
            beacons=(),
            closure_when=None,
            raters=(),
            long_bike=False,
            memo=None,
        ):
            junctions._ask(raws, range(len(raws)), junctions.LOCATE_RADIUS_M, locate, cut_short)
            return []

        monkeypatch.setattr(routing, "_call", call)
        monkeypatch.setattr(junctions, "events_of", events_of)
        shared, mine, theirs = (SimpleNamespace(lon=-77.0 + i * 1e-3, lat=38.9) for i in range(3))
        ctx = context()
        deadline = routing.Deadline(routing.clock() + 30, 30)
        assert refine.events_of_raws([shared, mine], ctx, deadline) == []
        assert refine.events_of_raws([theirs, shared], ctx, deadline) == []
        assert asked == [(shared.lon, shared.lat), (mine.lon, mine.lat), (theirs.lon, theirs.lat)]

    def test_a_place_asked_as_a_bicycle_and_as_a_car_keeps_both_answers(self, monkeypatch) -> None:
        """PR #1026 review: the plan's cache keyed a place by radius alone, so the car's
        answer could stand in for the bicycle's (the rider's own trail edge lost) or the
        bicycle's for the car's (the George Washington Parkway lost again)."""
        asked = []
        ids = {"bicycle": 1, "auto": 2}

        def at(costing) -> dict:
            # An answer that says which costing it was asked as (a node, its id the costing's).
            return {"nodes": [{"lon": -77.0, "lat": 38.9, "node_id": ids[costing]}]}

        def call(variant, endpoint, payload, deadline):
            asked.append(payload["costing"])
            return [at(payload["costing"]) for _ in payload["locations"]]

        monkeypatch.setattr(routing, "_call", call)
        ctx = context()
        locate = refine.locator(
            ctx.variant, routing.Deadline(routing.clock() + 30, 30), ctx.located
        )
        place = [{"lon": -77.0, "lat": 38.9, "radius": 1}]
        for _ in range(2):
            assert locate({"locations": place, "costing": "bicycle"}) == [at("bicycle")]
            assert locate({"locations": place, "costing": "auto"}) == [at("auto")]
        assert asked == ["bicycle", "auto"]

    def test_a_short_locate_answer_ends_where_the_router_ended_it(self, monkeypatch) -> None:
        monkeypatch.setattr(routing, "_call", lambda variant, endpoint, payload, deadline: [{}])
        ctx = context()
        locate = refine.locator(
            ctx.variant, routing.Deadline(routing.clock() + 30, 30), ctx.located
        )
        points = [
            {"lon": -77.0, "lat": 38.9, "radius": 1},
            {"lon": -77.1, "lat": 38.9, "radius": 1},
        ]
        assert locate({"locations": points}) == [{}]

    def test_junctions_that_cannot_be_read_are_unread_not_none_found(self, monkeypatch) -> None:
        from core import junctions

        def broken(*args, **kwargs):
            raise RuntimeError("the router's /locate is down")

        monkeypatch.setattr(junctions, "events_of", broken)
        ctx = context()
        deadline = routing.Deadline(routing.clock() + 30, 30)
        assert refine.events_of_raws([object()], ctx, deadline) is None
        # And an unread candidate scores no better for having no junctions read.
        unread = analysis("u", "1" * 40, events=None)
        assert unread.events is None


# --- OWNER-DECISIONS 250: LTS 4 on the stress-averse rides ---------------------------
#
# The owner, 2026-10-03: "For trail maxxing, weight LTS4 roads as a much higher
# penalty. It's putting me on dangerous roads just for a little more trails."

AVERSE = presets.EXPOSURE_STRESS_AVERSE


def averse_context(**kw) -> refine.Context:
    ctx = context(**kw)
    ctx.exposure = AVERSE
    return ctx


def weighed(a: refine.Analysis, exposure: presets.Exposure = AVERSE) -> refine.Analysis:
    """The reading's exposure at these weights, as `analyse` would have read it."""
    w = exposure.weights
    a.exposure_m = sum(
        p.metres * w.get(tier, 0.0) for p, (tier, _k) in zip(a.pieces, a.classes, strict=True)
    )
    return a


class TestStressAverseWeights:
    def test_trailmaxxing_and_cargo_with_passengers_weigh_lts4_at_8_and_avoid_at_16(self) -> None:
        for name, carrying in (
            ("trailmaxxing", None),
            ("cargo", presets.CARRYING_PEOPLE),
            ("bikeshare", None),
            # Bikeshare + 🚶🚆🚌 rides a bikeshare bike, calm as Bikeshare is.
            ("bikeshare-transit", None),
            # Rebalance Ride rides a share bike, calm as Bikeshare is.
            ("rebalance", None),
            ("novice", None),
            # Mountain Bike (slice 6): connecting roads up to LTS 2, LTS 4 only with no other way.
            ("mountain-bike", None),
            # Walk and Walk + 🚆🚌 (#888) take Bikeshare + 🚶🚆🚌's dials: on foot, a busy
            # road is weighed as the calm rides weigh it.
            ("walk", None),
            ("walk-transit", None),
            # Run (#901) takes Walk's preset, never used to ride.
            ("run", None),
            # Tandem (#1070): the stoker is not in control (items 221, 241).
            ("tandem", None),
        ):
            exposure = presets.exposure_for(name, carrying)
            assert {k: exposure.weights[k] for k in "345"} == {"3": 1.0, "4": 8.0, "5": 16.0}, name
            assert exposure.hold_lts4, name

    def test_every_other_ride_keeps_1_2_3_and_no_hold(self) -> None:
        for name in presets.PRESETS:
            # Bikeshare is calm by default too (OWNER-DECISIONS 304(3): casual riders).
            if name in (
                "trailmaxxing",
                "bikeshare",
                "bikeshare-transit",
                "rebalance",
                "novice",
                "mountain-bike",
                # Walk, Walk + 🚆🚌 (#888) and Run (#901): pinned at 8 and 16 above.
                *presets.ON_FOOT_PRESETS,
                presets.RUN,
                presets.TANDEM,
            ):
                continue
            exposure = presets.exposure_for(name, presets.CARRYING_CARGO)
            assert exposure.weights == {"2": presets.LTS2_TIEBREAK, "3": 1.0, "4": 2.0, "5": 3.0}, (
                name
            )
            assert not exposure.hold_lts4, name
        # Cargo Bike's default choice is carrying cargo.
        assert presets.exposure_for("cargo") == presets.EXPOSURE_STANDARD
        assert refine.EXPOSURE_WEIGHTS == {"2": presets.LTS2_TIEBREAK, "3": 1.0, "4": 2.0, "5": 3.0}

    def test_it_is_a_preset_field_not_a_global(self) -> None:
        assert presets.PRESETS["trailmaxxing"].exposure is presets.EXPOSURE_NOT_IN_CONTROL
        assert presets.PRESETS["bikeshare"].exposure is AVERSE
        assert presets.PRESETS["cargo"].exposure is presets.EXPOSURE_STANDARD
        assert (
            presets.PRESETS["cargo"].carrying_exposure[presets.CARRYING_PEOPLE]
            is presets.EXPOSURE_NOT_IN_CONTROL
        )
        assert presets.PRESETS["default"].carrying_exposure is None

    def test_the_reading_weighs_by_the_plans_exposure(self, monkeypatch) -> None:
        classes = [("3", "none"), ("4", "none"), ("5", "none"), ("1", "none")]
        pieces = [routing.Piece(1, BASE[0] + i * 1e-4, BASE[1], 100.0) for i in range(4)]
        monkeypatch.setattr(routing, "_trace", lambda *a, **k: {"shape": "x"})
        monkeypatch.setattr(routing, "pieces_of_trace", lambda trace, shape=None: pieces)
        monkeypatch.setattr(
            routing, "decode_polyline6", lambda s: [BASE, (BASE[0] + 0.01, BASE[1])]
        )
        monkeypatch.setattr(routing, "classify", lambda p, when, roadway_only=False: classes)
        monkeypatch.setattr(refine.trace_junctions, "junctions_of_trace", lambda *a: [])
        monkeypatch.setattr(refine.trace_junctions, "edge_midpoints", lambda *a: [])
        monkeypatch.setattr(refine, "events_of_raws", lambda raws, ctx, deadline: [])
        trip = {"legs": [{"shape": "x"}], "summary": {"length": 0.4, "time": 100.0, "cost": 1.0}}
        standard = context()
        assert refine.analyse(trip, standard, standard.deadline).exposure_m == 600.0
        averse = averse_context()
        assert refine.analyse(trip, averse, averse.deadline).exposure_m == 2500.0

    def test_a_fast_ride_weighs_a_long_sidewalk_run_once_flat_and_skips_a_connector(
        self, monkeypatch
    ) -> None:
        # The owner, 2026-12-10: fast rides keep off sidewalks, "Make sure not to skip
        # connectors". A run longer than a connector (two 100 m blocks and the crosswalk between
        # them) counts each meter at the Avoid weight, or its own where higher, never both; an
        # 80 m connector is not counted; and it is rated exposure, not hill exposure.
        classes = [("3", "none"), ("2", "none"), ("4", "none"), ("2", "none"), ("2", "none")]
        uses = ["sidewalk", "pedestrian_crossing", "sidewalk", "road", "sidewalk"]
        lengths = [100.0, 20.0, 100.0, 100.0, 80.0]
        pieces = [
            routing.Piece(1, BASE[0] + i * 1e-4, BASE[1], m, use=u)
            for i, (u, m) in enumerate(zip(uses, lengths, strict=True))
        ]
        monkeypatch.setattr(routing, "_trace", lambda *a, **k: {"shape": "x"})
        monkeypatch.setattr(routing, "pieces_of_trace", lambda trace, shape=None: pieces)
        monkeypatch.setattr(
            routing, "decode_polyline6", lambda s: [BASE, (BASE[0] + 0.01, BASE[1])]
        )
        monkeypatch.setattr(routing, "classify", lambda p, when, roadway_only=False: classes)
        monkeypatch.setattr(refine.trace_junctions, "junctions_of_trace", lambda *a: [])
        monkeypatch.setattr(refine.trace_junctions, "edge_midpoints", lambda *a: [])
        monkeypatch.setattr(refine, "events_of_raws", lambda raws, ctx, deadline: [])
        trip = {"legs": [{"shape": "x"}], "summary": {"length": 0.4, "time": 100.0, "cost": 1.0}}
        plain = context()
        base = refine.analyse(trip, plain, plain.deadline)
        fast = context()
        fast.exposure = presets.EXPOSURE_OFF_SIDEWALKS
        read = refine.analyse(trip, fast, fast.deadline)
        w = fast.exposure.weights
        # 100 m at LTS 3, 20 m at LTS 2, 100 m at LTS 4: each topped up to Avoid's weight.
        extra = (w["5"] - w["3"]) * 100 + (w["5"] - w["2"]) * 20 + (w["5"] - w["4"]) * 100
        assert abs(read.exposure_m - (base.exposure_m + extra)) < 1e-6
        assert abs(read.rated_exposure_m - (base.rated_exposure_m + extra)) < 1e-6
        assert abs(read.hill_exposure_m - base.hill_exposure_m) < 1e-6

    def test_the_reading_prices_the_hazards_the_stress_query_read(self, monkeypatch) -> None:
        # Audit S16: the kinds come with the classes; no second query for them.
        classes = routing.Classes([("1", "none"), ("2", "none")])
        classes.hazards = [(), ("rails",)]
        pieces = [routing.Piece(1, BASE[0] + i * 1e-4, BASE[1], 100.0) for i in range(2)]
        monkeypatch.setattr(routing, "_trace", lambda *a, **k: {"shape": "x"})
        monkeypatch.setattr(routing, "pieces_of_trace", lambda trace, shape=None: pieces)
        monkeypatch.setattr(
            routing, "decode_polyline6", lambda s: [BASE, (BASE[0] + 0.01, BASE[1])]
        )
        monkeypatch.setattr(routing, "classify", lambda p, when, roadway_only=False: classes)

        def no_query(pieces):
            raise AssertionError("the hazards were read again")

        monkeypatch.setattr(refine.route_hazards, "kinds_of", no_query)
        monkeypatch.setattr(refine.trace_junctions, "junctions_of_trace", lambda *a: [])
        monkeypatch.setattr(refine.trace_junctions, "edge_midpoints", lambda *a: [])
        monkeypatch.setattr(refine, "events_of_raws", lambda raws, ctx, deadline: [])
        trip = {"legs": [{"shape": "x"}], "summary": {"length": 0.2, "time": 50.0, "cost": 1.0}}
        ctx = context()
        read = refine.analyse(trip, ctx, ctx.deadline)
        assert read.hazard_kinds == [(), ("rails",)]
        assert [c[0] for c in read.classes] == ["1", "4"]
        assert [c[0] for c in read.rated_classes] == ["1", "2"]

    def test_the_seek_weighs_the_busy_road_it_replaces_by_them(self) -> None:
        a = analysis("a", "1345")
        busy, _traced = refine.route_spans(a, weights=AVERSE.weights)
        assert [w for _a, _b, w in busy] == [1.0, 8.0, 16.0]
        assert [w for _a, _b, w in refine.route_spans(a)[0]] == [1.0, 2.0, 3.0]


# --- FOLLOWUP-LTS2-WEIGHT (OWNER-DECISIONS 240 (A), 241) ------------------------------
#
# "A small LTS 2 weight in the calm-search score, about a quarter of LTS 3, on
# Cargo-carrying-people and at the top of the slider (Trailmaxxing). Planner only; no
# rebuild."

NOT_IN_CONTROL = presets.EXPOSURE_NOT_IN_CONTROL


def lts2_reading(name: str, tiers: str, weight: float) -> refine.Analysis:
    """`analysis` with its LTS 2 metres and the ride's LTS 2 weight, as `analyse` reads them."""
    a = analysis(name, tiers)
    a.lts2_m = 100.0 * tiers.count("2")
    a.lts2_weight = weight
    return a


class TestLts2Weight:
    def test_a_quarter_of_lts3_on_trailmaxxing_and_cargo_with_passengers(self) -> None:
        for name, carrying in (
            ("trailmaxxing", None),
            ("cargo", presets.CARRYING_PEOPLE),
            ("tandem", None),
        ):
            exposure = presets.exposure_for(name, carrying)
            assert exposure.lts2 == pytest.approx(exposure.lts3 / 4), name
            assert exposure.weights["2"] == 0.25, name
            # Item 250 stands on them: LTS 4 at 8, Avoid at 16, the hold.
            assert (exposure.lts4, exposure.avoid, exposure.hold_lts4) == (8.0, 16.0, True)

    def test_only_the_tiebreak_on_any_other_ride(self) -> None:
        """Stephen, 2026-11-14: LTS 1, 1.5 and 2 as modest tiebreakers on every other ride."""
        weighed_rides = {
            ("trailmaxxing", None),
            ("cargo", presets.CARRYING_PEOPLE),
            ("novice", None),
            # Tandem (#1070): the stoker, as Cargo with passengers.
            ("tandem", None),
        }
        for name in presets.PRESETS:
            for carrying in presets.PRESETS[name].carrying or (None,):
                if (name, carrying) not in weighed_rides:
                    assert presets.exposure_for(name, carrying).lts2 == presets.LTS2_TIEBREAK, (
                        name,
                        carrying,
                    )
        assert presets.EXPOSURE_STANDARD.lts2 == presets.LTS2_TIEBREAK
        assert presets.EXPOSURE_STRESS_AVERSE.lts2 == presets.LTS2_TIEBREAK
        # Modest: a small share of LTS 3, far under the quarter the weighing rides give it.
        assert 0 < presets.LTS2_TIEBREAK <= presets.LTS2_WEIGHT / 5

    def test_the_reading_counts_lts2_in_the_score_by_the_rides_weight(self, monkeypatch) -> None:
        classes = [("2", "none"), ("2", "none"), ("3", "none"), ("1", "none")]
        pieces = [routing.Piece(1, BASE[0] + i * 1e-4, BASE[1], 100.0) for i in range(4)]
        monkeypatch.setattr(routing, "_trace", lambda *a, **k: {"shape": "x"})
        monkeypatch.setattr(routing, "pieces_of_trace", lambda trace, shape=None: pieces)
        monkeypatch.setattr(
            routing, "decode_polyline6", lambda s: [BASE, (BASE[0] + 0.01, BASE[1])]
        )
        monkeypatch.setattr(routing, "classify", lambda p, when, roadway_only=False: classes)
        monkeypatch.setattr(refine.trace_junctions, "junctions_of_trace", lambda *a: [])
        monkeypatch.setattr(refine.trace_junctions, "edge_midpoints", lambda *a: [])
        monkeypatch.setattr(refine, "events_of_raws", lambda raws, ctx, deadline: [])
        trip = {"legs": [{"shape": "x"}], "summary": {"length": 0.4, "time": 100.0, "cost": 1.0}}
        standard = context()
        plain = refine.analyse(trip, standard, standard.deadline)
        assert plain.exposure_m == pytest.approx(100.0 + presets.LTS2_TIEBREAK * 200.0)
        assert plain.second_m == pytest.approx(100.0 + presets.LTS2_TIEBREAK * 200.0)
        ctx = context()
        ctx.exposure = NOT_IN_CONTROL
        read = refine.analyse(trip, ctx, ctx.deadline)
        assert read.lts2_m == 200.0
        assert read.exposure_m == 100.0 + 0.25 * 200.0
        # At the top of the slider: the second figure of the ranking.
        assert read.second_m == 150.0
        # Not the top figure: LTS 4 still comes first whatever the LTS 2.
        assert read.top_m == 0.0

    def test_below_the_top_the_score_prices_lts2_at_the_calm_rate(self) -> None:
        """Its share of the calm rate and of what LTS 3 adds to the router's cost, as LTS 3
        pays both."""
        ctx = context(rate=4.0)
        calm = weighed(lts2_reading("c", "1" * 10, 0.25), NOT_IN_CONTROL)
        busy = weighed(lts2_reading("b", "2" * 10, 0.25), NOT_IN_CONTROL)
        assert busy.score(ctx) - calm.score(ctx) == pytest.approx(
            QUIET_COST * (4.0 + refine.lts3_added_m(ctx)) * 0.25 * 1000.0
        )

    @staticmethod
    def at_80(name: str, carrying: str | None = None) -> refine.Context:
        """A plan's context at 80 on the slider, where the calm rate is 0, with the
        preset's own costing and exposure, as `routing.plan` builds it."""
        ctx = context(rate=presets.calm_rate_for(80))
        ctx.costing = presets.costing(name, 80)
        ctx.quiet_cost = refine.quiet_cost_per_m(ctx.costing)
        ctx.exposure = presets.exposure_for(name, carrying)
        return ctx

    def routes_at_80(self, ctx: refine.Context) -> tuple[refine.Analysis, refine.Analysis]:
        """Two routes of the same length: one all quiet, one with 2 km of LTS 2 that
        the router prices 100 s cheaper."""
        w = ctx.exposure.lts2
        quiet = lts2_reading("q", "1" * 40, w)
        lts2 = lts2_reading("l", "2" * 20 + "1" * 20, w)
        lts2.cost_s = quiet.cost_s - 100.0
        return quiet, lts2

    def test_at_80_cargo_with_passengers_prefers_the_route_with_less_lts2(self) -> None:
        """FOLLOWUP-LTS2-WEIGHT review (blocking): Cargo with passengers starts at 80, where
        the calm rate is 0, so the weight never priced a route. The score now charges a
        metre of LTS 2 a quarter of what a metre of LTS 3 adds to the router's cost there,
        about 4 quiet metres, so about 1."""
        ctx = self.at_80("cargo", presets.CARRYING_PEOPLE)
        assert ctx.rate == 0.0
        assert ctx.costing["bicycle"]["use_roads"] == 0.0
        added = refine.lts3_added_m(ctx)
        assert added == pytest.approx(calm.ADDED[0][1] / refine.QUIET_COST_FACTOR)
        assert 3.5 < added < 4.5
        quiet, lts2 = self.routes_at_80(ctx)
        assert lts2.score(ctx) - quiet.score(ctx) == pytest.approx(
            ctx.quiet_cost * 0.25 * added * 2000.0 - 100.0
        )
        assert refine.better(quiet, lts2, ctx)
        assert not refine.better(lts2, quiet, ctx)

    def test_at_80_lts2_only_breaks_ties_on_default_bikeshare_and_cargo_with_cargo(self) -> None:
        """Stephen, 2026-11-14: "make sure that the levels are modest ... those low levels
        might be useful for tiebreakers". Where the router prices two routes the same, the
        one with less LTS 2 wins; 2 km of LTS 2 costs under three minutes of router cost, so a
        route the router prices four minutes cheaper still wins with it."""
        for name, carrying in (
            ("default", None),
            ("bikeshare", None),
            ("cargo", presets.CARRYING_CARGO),
        ):
            ctx = self.at_80(name, carrying)
            quiet, lts2 = self.routes_at_80(ctx)
            charge = ctx.quiet_cost * presets.LTS2_TIEBREAK * refine.lts3_added_m(ctx) * 2000.0
            assert 0 < charge < 180.0, name
            assert lts2.score(ctx) == pytest.approx(lts2.cost_s + charge), name
            assert quiet.score(ctx) == quiet.cost_s, name
            lts2.cost_s = quiet.cost_s
            assert refine.better(quiet, lts2, ctx), name
            lts2.cost_s = quiet.cost_s - 240.0
            assert refine.better(lts2, quiet, ctx), name

    def test_above_80_the_term_stays_and_the_calm_rate_adds_to_it(self) -> None:
        """Above 80 the LTS 2 metres are in the exposure at the calm rate, and the share of
        LTS 3's added cost stays on top, so the weight does not drop away just past 80."""
        ctx = self.at_80("cargo", presets.CARRYING_PEOPLE)
        ctx.rate = presets.calm_rate_for(90)
        quiet, lts2 = self.routes_at_80(ctx)
        quiet, lts2 = weighed(quiet, ctx.exposure), weighed(lts2, ctx.exposure)
        assert lts2.score(ctx) - quiet.score(ctx) == pytest.approx(
            ctx.quiet_cost * (ctx.rate + refine.lts3_added_m(ctx)) * 0.25 * 2000.0 - 100.0
        )

    def test_at_the_top_a_route_with_less_lts2_ranks_calmer_on_these_rides_alone(self) -> None:
        ctx = context(maxcalm=True)
        # The same length and LTS 3; 400 m more LTS 2 is 100 m at the quarter weight,
        # past the second level's 50 m step.
        quiet = lts2_reading("q", "3" + "1" * 9, 0.25)
        lts2 = lts2_reading("l", "3" + "2" * 4 + "1" * 5, 0.25)
        assert refine.calmer(quiet, lts2, ctx)
        assert not refine.calmer(lts2, quiet, ctx)
        assert refine.better(quiet, lts2, ctx)
        # Elsewhere LTS 2 counts nothing: neither ranks first.
        quiet.lts2_weight = lts2.lts2_weight = 0.0
        assert not refine.calmer(quiet, lts2, ctx)
        assert not refine.calmer(lts2, quiet, ctx)

    def test_lts3_still_outranks_lts2(self) -> None:
        """A metre of LTS 3 is four of LTS 2: 200 m of LTS 3 is not worth 400 m of LTS 2."""
        ctx = context(maxcalm=True)
        lts3 = lts2_reading("t", "33" + "1" * 8, 0.25)
        lts2 = lts2_reading("l", "2222" + "1" * 6, 0.25)
        assert refine.calmer(lts2, lts3, ctx)

    def test_the_worth_rule_counts_lts2_at_a_quarter(self) -> None:
        ctx = context(maxcalm=True)
        read = lts2_reading("r", "3" + "2" * 8 + "1", 0.25)
        assert refine.stress_weight_m(read, ctx) == pytest.approx(100.0 + 0.25 * 800.0)
        shorter = lts2_reading("s", "2" * 8 + "1" * 2, 0.25)
        longer = lts2_reading("l", "1" * 10 + "1" * 4, 0.25)
        # 800 m of LTS 2 saved is 200 m of LTS 3: it buys 5 x 200 = 1,000 m, not 400 m more.
        assert refine.stress_saved_m(shorter, longer, ctx) == pytest.approx(200.0)
        assert refine.worth_it(shorter, longer, ctx)
        longest = lts2_reading("x", "1" * 22, 0.25)
        assert not refine.worth_it(shorter, longest, ctx)
        read.lts2_weight = 0.0
        assert refine.stress_weight_m(read, ctx) == pytest.approx(100.0)

    def test_novice_reads_every_road_one_level_up(self, monkeypatch) -> None:
        """Novice and Nervous (v0.7.0): the search reads each road a level up, so real LTS 2
        is priced as LTS 3, real LTS 3 as LTS 4 (and held), and real LTS 4 as Avoid; the
        answer's own classes stay the real ones."""
        classes = [("2", "none"), ("3", "none"), ("4", "none"), ("1", "none")]
        pieces = [routing.Piece(1, BASE[0] + i * 1e-4, BASE[1], 100.0) for i in range(4)]
        monkeypatch.setattr(routing, "_trace", lambda *a, **k: {"shape": "x"})
        monkeypatch.setattr(routing, "pieces_of_trace", lambda trace, shape=None: pieces)
        monkeypatch.setattr(
            routing, "decode_polyline6", lambda s: [BASE, (BASE[0] + 0.01, BASE[1])]
        )
        monkeypatch.setattr(routing, "classify", lambda p, when, roadway_only=False: classes)
        monkeypatch.setattr(refine.trace_junctions, "junctions_of_trace", lambda *a: [])
        monkeypatch.setattr(refine.trace_junctions, "edge_midpoints", lambda *a: [])
        monkeypatch.setattr(refine, "events_of_raws", lambda raws, ctx, deadline: [])
        trip = {"legs": [{"shape": "x"}], "summary": {"length": 0.4, "time": 100.0, "cost": 1.0}}
        ctx = context(maxcalm=True)
        ctx.exposure = presets.exposure_for("novice")
        read = refine.analyse(trip, ctx, ctx.deadline)
        # Real 2 as 3 (1), real 3 as 4 (8), real 4 as Avoid (16), real 1 as 2 (a quarter).
        assert read.exposure_m == 100.0 * (1.0 + 8.0 + 16.0 + 0.25)
        # The top figure holds real LTS 3 and 4; the second is real LTS 2 and a quarter of LTS 1.
        assert read.top_m == 200.0
        assert read.lts3_m == 100.0
        assert read.second_m == 100.0 + 0.25 * 100.0
        assert [c[0] for c in read.classes] == ["3", "4", "5", "2"]
        assert [c[0] for c in read.rated_classes] == ["2", "3", "4", "1"]
        # Trailmaxxing, unshifted, holds only the real LTS 4.
        ctx.exposure = presets.EXPOSURE_NOT_IN_CONTROL
        ctx.analyses.clear()
        plain = refine.analyse(trip, ctx, ctx.deadline)
        assert plain.top_m == 100.0
        assert plain.rated_classes is plain.classes

    def test_a_steep_profile_is_priced_and_a_flat_one_is_not(self, monkeypatch) -> None:
        monkeypatch.setattr(routing, "_trace", lambda *a, **k: {"shape": "x"})
        pieces = [routing.Piece(1, BASE[0] + i * 1e-4, BASE[1], 100.0) for i in range(4)]
        monkeypatch.setattr(routing, "pieces_of_trace", lambda trace, shape=None: pieces)
        monkeypatch.setattr(routing, "decode_polyline6", lambda s: [BASE, (-76.9996, 38.9)])
        monkeypatch.setattr(
            routing, "classify", lambda p, when, roadway_only=False: [("1", "none")] * len(p)
        )
        monkeypatch.setattr(refine.trace_junctions, "junctions_of_trace", lambda *a: [])
        monkeypatch.setattr(refine.trace_junctions, "edge_midpoints", lambda *a: [])
        monkeypatch.setattr(refine, "events_of_raws", lambda raws, ctx, deadline: [])
        steep_s = []
        for rise in (0.0, 3.0):
            # A sample every 30 m: level, then a steady 10% climb.
            leg = {
                "shape": "x",
                "summary": {"length": 0.39},
                "elevation": [rise * i for i in range(14)],
            }
            trip = {"legs": [leg], "summary": {"length": 0.39, "time": 100.0, "cost": 1.0}}
            ctx = dataclasses.replace(context(), hills=0.8)
            steep_s.append(refine.analyse(trip, ctx, ctx.deadline).steep_s)
        assert steep_s[0] == 0.0
        assert steep_s[1] > 0.0

    def test_novice_counts_an_orange_junction_as_red(self) -> None:
        orange = dataclasses.replace(event(150.0, 1500.0), severity="orange")
        read = analysis("o", "1111", events=[orange])
        assert read.red_m == 0.0
        assert read.orange_m == pytest.approx(1500.0 / model.FEET_PER_METRE)
        read.shift = 1
        assert read.red_m == pytest.approx(1500.0 / model.FEET_PER_METRE)
        assert read.orange_m == 0.0
        assert refine.top_by_leg(read) == [pytest.approx(1500.0 / model.FEET_PER_METRE)]

    def test_lts2_is_never_a_search_target(self) -> None:
        a = lts2_reading("a", "1" * 10 + "2" * 40 + "1" * 10, 0.25)
        ctx = context(rate=4.0)
        ctx.exposure = NOT_IN_CONTROL
        assert refine.calm_targets(a, ctx) == []

    def test_a_long_plans_legs_keep_it_when_combined(self) -> None:
        one = lts2_reading("a", "22" + "1" * 8, 0.25)
        two = lts2_reading("b", "2" + "1" * 9, 0.25)
        whole = refine.combine([one, two])
        assert whole.lts2_m == 300.0
        assert whole.second_m == pytest.approx(75.0)


class TestLts4Metres:
    def test_each_legs_lts4_and_avoid_metres(self) -> None:
        a = analysis("a", "1445" + "3333" + "5114")
        a.via_m = [400.0, 800.0]
        assert refine.lts4_by_leg(a) == [300.0, 0.0, 200.0]
        a.via_m = [450.0]
        assert refine.lts4_by_leg(a) == [300.0, 200.0]
        a.via_m = []
        assert refine.lts4_by_leg(a) == [500.0]

    def test_a_piece_across_a_stop_counts_on_each_side(self) -> None:
        a = analysis("a", "141")
        a.via_m = [150.0]
        assert refine.lts4_by_leg(a) == [50.0, 50.0]

    def test_the_hold_is_the_stress_averse_rides_alone(self) -> None:
        more = analysis("m", "1" * 9 + "4")
        assert refine.more_lts4(more, [0.0], averse_context())
        assert not refine.more_lts4(more, [0.0], context())

    def test_as_much_lts4_is_fine_more_is_not(self) -> None:
        ctx = averse_context()
        same = analysis("s", "1" * 9 + "4")
        assert not refine.more_lts4(same, [100.0], ctx)
        assert not refine.more_lts4(same, [100.0 - refine.LTS4_SLACK_M], ctx)
        assert refine.more_lts4(same, [100.0 - refine.LTS4_SLACK_M - 0.01], ctx)
        assert not refine.more_lts4(analysis("q", "1" * 10), [0.0], ctx)

    def test_each_leg_as_well_as_the_whole_trip(self) -> None:
        """Moving LTS 4 from one leg into another is more on that leg, though the
        trip's total is the same."""
        ctx = averse_context()
        moved = analysis("m", "1111" + "4441")
        moved.via_m = [400.0]
        assert refine.more_lts4(moved, [300.0, 0.0], ctx)
        assert not refine.more_lts4(moved, [0.0, 300.0], ctx)
        # Legs that do not match the reference's: the whole trip alone.
        assert not refine.more_lts4(moved, [300.0], ctx)
        assert refine.more_lts4(moved, [299.0 - refine.LTS4_SLACK_M], ctx)

    def test_no_reference_holds_nothing(self) -> None:
        assert not refine.more_lts4(analysis("m", "4444"), [], averse_context())


# The router's own route: 1,000 m of LTS 3 and no LTS 4.
ORIG = "1" * 10 + "3" * 10 + "1" * 20
# A candidate with one stretch of LTS 4 for less LTS 3: inside the exposure
# allowance even at 8 (800 + 200 against 1,000), and cheaper.
TRADE = "1" * 10 + "4" + "3" * 2 + "1" * 27


class TestTheHoldInTheSearch:
    def run(self, monkeypatch, ctx, candidate_tiers=TRADE, cost_s=3000.0, **kw):
        orig = weighed(analysis("o", ORIG, cost_s=4000.0), ctx.exposure)
        cand = weighed(analysis("c", candidate_tiers, cost_s=cost_s, **kw), ctx.exposure)
        World(monkeypatch, {"o": orig, "c": cand}, [trip_of("c", 4.0)] * 4)
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        return kept["legs"][0]["shape"], info, cand

    def test_a_route_with_more_lts4_is_never_taken_on_trailmaxxing(self, monkeypatch) -> None:
        shape, info, cand = self.run(monkeypatch, averse_context(rate=10.0))
        assert cand.exposure_m <= refine._allowance(1000.0), "inside the exposure guard"
        assert shape == "o"
        assert (info["lts4_before_m"], info["lts4_after_m"]) == (0.0, 0.0)

    def test_the_same_route_is_taken_on_a_ride_that_does_not_hold_it(self, monkeypatch) -> None:
        shape, info, _cand = self.run(monkeypatch, context(rate=10.0))
        assert shape == "c"
        assert "lts4_before_m" not in info and "lts4_after_m" not in info

    def test_a_better_score_cannot_buy_it(self, monkeypatch) -> None:
        """A cheaper route for 100 m of LTS 4: the score is far better, the hold
        refuses it all the same."""
        ctx = averse_context(rate=10.0)
        shape, _info, cand = self.run(monkeypatch, ctx)
        orig = weighed(analysis("o", ORIG, cost_s=4000.0))
        assert cand.score(ctx) < orig.score(ctx) - refine.IMPROVEMENT_EPS_S
        assert shape == "o"

    def test_a_calmer_route_with_no_more_lts4_is_still_taken(self, monkeypatch) -> None:
        shape, info, _cand = self.run(monkeypatch, averse_context(rate=10.0), "1" * 40)
        assert shape == "c"

    def test_less_lts4_is_taken_and_said(self, monkeypatch) -> None:
        ctx = averse_context(rate=10.0)
        orig = weighed(analysis("o", "1" * 10 + "4" * 3 + "1" * 27, cost_s=4000.0))
        cand = weighed(analysis("c", "1" * 10 + "4" + "3" * 2 + "1" * 27, cost_s=4000.0))
        World(monkeypatch, {"o": orig, "c": cand}, [trip_of("c", 4.0)] * 4)
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "c"
        assert (info["lts4_before_m"], info["lts4_after_m"]) == (300.0, 100.0)

    def test_the_wide_search_holds_it_too(self, monkeypatch) -> None:
        ctx = averse_context(rate=0.0)
        ctx.request["locations"] = [
            {"lon": BASE[0], "lat": BASE[1]},
            {"lon": BASE[0] + 0.1, "lat": BASE[1]},
        ]
        ctx.points = [[BASE[0], BASE[1]], [BASE[0] + 0.1, BASE[1]]]
        ctx.wide = True
        orig = weighed(analysis("o", ORIG, cost_s=4000.0))
        wide = weighed(analysis("w", TRADE, cost_s=1000.0, shift=100))
        World(monkeypatch, {"o": orig, "w": wide}, [trip_of("w", 4.0)] * 5)
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "o" and info["wide"]["taken"] is False
        # And takes it where the ride does not hold LTS 4.
        ctx.exposure = presets.EXPOSURE_STANDARD
        ctx.analyses.clear()
        World(monkeypatch, {"o": orig, "w": wide}, [trip_of("w", 4.0)] * 5)
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "w"


class TestTheHoldInTheSeek(TestTrailSeek):
    """The seek's candidates, one leg and whole trip (TestTrailSeek's world)."""

    def run(self, monkeypatch, analyses, routes, ctx=None):
        ctx = ctx or self.seek_context()
        ctx.exposure = AVERSE
        world = SeekWorld(monkeypatch, {"o": weighed(self.orig()), **analyses}, [NO_ROUTE, *routes])
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        world.requests = [r for r in world.requests if asks_through(r)]
        return world, kept["legs"][0]["shape"], info

    def test_a_candidate_with_more_lts4_is_refused(self, monkeypatch) -> None:
        cand = weighed(analysis("t", TRADE, cost_s=100.0, shift=100))
        _w, shape, info = self.run(monkeypatch, {"t": cand}, [trip_of("t", 4.0)])
        assert shape == "o"
        assert info["seek"]["tried"][0]["outcome"] == "more_lts4"
        assert info["seek"]["taken"] is False

    def test_the_corridor_search_weighs_the_busy_road_by_the_rides_weights(
        self, monkeypatch
    ) -> None:
        """The seek's corridors are scored against the route's busy road at the
        ride's weights: on Trailmaxxing a metre of LTS 4 is 8 (mutation pass)."""
        seen = []

        def corridors(segments, start, end, shape, busy, *args, **kwargs):
            seen.append(busy)
            return []

        monkeypatch.setattr(trailseek, "find_corridors", corridors)
        orig = weighed(analysis("o", "1" * 10 + "4" * 2 + "3" * 2 + "1" * 26, cost_s=4000.0))
        world = SeekWorld(monkeypatch, {"o": orig}, [NO_ROUTE])
        ctx = self.seek_context()
        ctx.exposure = AVERSE
        refine.refine(trip_of("o", 4.0), ctx)
        assert world is not None
        (busy,) = seen
        assert sorted({w for _a, _b, w in busy}) == [1.0, 8.0]

    def test_one_with_none_is_taken(self, monkeypatch) -> None:
        cand = weighed(analysis("t", "1" * 40, cost_s=3000.0, shift=100))
        _w, shape, info = self.run(monkeypatch, {"t": cand}, [trip_of("t", 4.0)])
        assert shape == "t" and info["seek"]["tried"][0]["outcome"] == "taken"


class TestTheWorthBelowTheTop(TestSeekLegByLeg):
    """OWNER-DECISIONS 435, "One rule": below the top a plan with stops' spliced trip
    must be worth its extra miles too, at the slider's ratio (3 at rate 5)."""

    def run(self, monkeypatch, length_m: float):
        ctx = self.leg_context()
        ctx.rate = 5.0
        spliced = analysis("t1+t2", "1" * 80, cost_s=6000.0)
        spliced.via_m = [4000.0]
        spliced.length_m = length_m
        analyses = {"t1": self.calm(1), "t2": self.calm(2), "t1+t2": spliced}
        analyses["t1+o2"] = whole_of(leg_orig(1), leg_orig(2))
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 3000.0)]
        return self.plan(monkeypatch, analyses, routes, ctx=ctx)

    def test_a_spliced_trip_not_worth_its_miles_is_refused(self, monkeypatch) -> None:
        # 2,000 m of LTS 3 saved buys up to 6 km more at ratio 3: 8 km plus 7 is too far.
        _w, kept, info = self.run(monkeypatch, 15_000.0)
        assert info["seek"]["whole_trip"] == "not_worth" and info["seek"]["taken"] is False
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "o2"]

    def test_one_that_is_worth_them_is_taken(self, monkeypatch) -> None:
        _w, kept, info = self.run(monkeypatch, 13_000.0)
        assert info["seek"]["whole_trip"] == "taken"
        assert [leg["shape"] for leg in kept["legs"]] == ["t1", "t2"]


class TestTheHoldLegByLeg(TestSeekLegByLeg):
    def plan(self, monkeypatch, analyses, routes, legs=2, ctx=None):
        ctx = ctx or self.leg_context(legs)
        ctx.exposure = AVERSE
        return super().plan(monkeypatch, analyses, routes, legs, ctx)

    def test_a_leg_with_more_lts4_than_its_own_first_is_refused(self, monkeypatch) -> None:
        t1 = analysis("t1", "1" * 39 + "4", cost_s=100.0)
        analyses = {"t1": t1, "t2": self.calm(2), "o1+t2": whole_of(leg_orig(1), leg_orig(2))}
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 3000.0)]
        _w, kept, info = self.plan(monkeypatch, analyses, routes)
        assert [t["outcome"] for t in info["seek"]["tried"]] == ["more_lts4", "taken"]
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "t2"]

    def test_each_leg_is_held_to_its_own_first_lts4(self, monkeypatch) -> None:
        """The router first gave leg 1 300 m of LTS 4 and leg 2 none: 100 m of LTS 4
        on leg 2 is more than its own, though less than the trip's (mutation pass)."""
        first = analysis("o1+o2", "1" * 10 + "4" * 3 + "1" * 27 + "1" * 40, cost_s=8000.0)
        first.via_m = [4000.0]
        first.exposure_m = 2000.0
        t2 = analysis("t2", "1" * 39 + "4", cost_s=100.0)
        # Inside the exposure allowance, so that the hold is what decides.
        t2.exposure_m = 40.0
        self.none_for = {0}
        analyses = {"o1+o2": first, "t2": t2, "o1+t2": whole_of(leg_orig(1), leg_orig(2))}
        _w, kept, info = self.plan(monkeypatch, analyses, [one_leg("t2", 9.0, 3000.0)])
        assert [t["outcome"] for t in info["seek"]["tried"]] == ["more_lts4"]
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "o2"]

    def test_the_whole_trip_with_more_lts4_is_refused(self, monkeypatch) -> None:
        """Each leg within its own, the spliced trip read with more (a trace
        reading the joins differently): not taken."""
        whole = whole_of(leg_orig(1), leg_orig(2))
        spliced = analysis("t1+t2", "1" * 79 + "4", cost_s=6000.0)
        spliced.via_m = [4000.0]
        spliced.exposure_m = whole.exposure_m
        analyses = {"t1": self.calm(1), "t2": self.calm(2), "t1+t2": spliced}
        analyses["t1+o2"] = whole
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 3000.0)]
        _w, kept, info = self.plan(monkeypatch, analyses, routes)
        assert info["seek"]["whole_trip"] == "more_lts4"
        assert info["seek"]["taken"] is False
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "o2"]


class TestTheWorthLegByLeg(TestSeekLegByLeg):
    """OWNER-DECISIONS 268, 271: at the top of the slider a plan with stops' spliced
    trip must be worth its extra miles for the whole trip, as each leg was."""

    def plan(self, monkeypatch, analyses, routes, legs=2, ctx=None):
        ctx = ctx or self.leg_context(legs)
        ctx.maxcalm = True
        return super().plan(monkeypatch, analyses, routes, legs, ctx)

    def spliced(self, length_m: float) -> refine.Analysis:
        spliced = analysis("t1+t2", "1" * 80, cost_s=6000.0)
        spliced.via_m = [4000.0]
        spliced.length_m = length_m
        return spliced

    def run(self, monkeypatch, length_m: float, ctx=None):
        analyses = {"t1": self.calm(1), "t2": self.calm(2), "t1+t2": self.spliced(length_m)}
        analyses["t1+o2"] = whole_of(leg_orig(1), leg_orig(2))
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 3000.0)]
        return self.plan(monkeypatch, analyses, routes, ctx=ctx)

    def test_a_spliced_trip_not_worth_its_miles_is_refused(self, monkeypatch) -> None:
        # 2,000 m of LTS 3 saved buys up to 10 km more: 8 km plus 11 km is too far.
        _w, kept, info = self.run(monkeypatch, 19_000.0)
        assert info["seek"]["whole_trip"] == "not_worth" and info["seek"]["taken"] is False
        assert info["seek"]["limited"] == "not_worth"
        assert [leg["shape"] for leg in kept["legs"]] == ["o1", "o2"]

    def test_one_that_is_worth_them_is_taken(self, monkeypatch) -> None:
        _w, kept, info = self.run(monkeypatch, 18_000.0)
        assert info["seek"]["whole_trip"] == "taken"
        assert [leg["shape"] for leg in kept["legs"]] == ["t1", "t2"]

    def test_under_the_target_the_miles_cost_a_tenth(self, monkeypatch) -> None:
        ctx = self.leg_context()
        ctx.target_m = 30_000.0
        _w, kept, info = self.run(monkeypatch, 25_000.0, ctx)
        assert info["seek"]["whole_trip"] == "taken"

    def test_a_leg_is_priced_at_the_whole_trips_length(self, monkeypatch) -> None:
        """Each leg's candidate is charged with the rest of the trip added: under a
        target the whole of which it would pass, it is not taken."""
        ctx = self.leg_context()
        ctx.target_m = 8_100.0
        far = analysis("t1", "1" * 40, cost_s=3000.0)
        far.length_m = 9_000.0  # with the other leg 5 km over: 2,000 m needed, 1,000 saved
        analyses = {"t1": far, "t2": self.calm(2), "t1+t2": self.spliced(8_000.0)}
        analyses["o1+t2"] = whole_of(leg_orig(1), leg_orig(2))
        routes = [one_leg("t1", 9.0, 3000.0), one_leg("t2", 9.0, 3000.0)]
        _w, _kept, info = self.plan(monkeypatch, analyses, routes, ctx=ctx)
        assert [t["outcome"] for t in info["seek"]["tried"]][0] == "not_better"


# These borrow the seek tests' worlds (their fixtures and helpers), not their tests.
for _cls in (TestTheHoldInTheSeek, TestTheHoldLegByLeg, TestTheWorthLegByLeg):
    for _name in dir(_cls):
        if _name.startswith("test_") and _name not in vars(_cls):
            setattr(_cls, _name, None)


class TestRedJunctions:
    """Below the top of the slider each red junction counts for `RED_DETOUR_S` of quiet
    riding in the score, on top of its junction cost (the owner, 2026-10-23, of the
    unsignalised Kensington crossings: "essentially impassable"; a rider would rather ride
    10 minutes more)."""

    def two_reds(self) -> refine.Analysis:
        return analysis("o", events=[event(1500.0, 3300.0), event(2500.0, 3300.0)])

    def test_each_red_is_ten_minutes_of_quiet_riding_at_the_weight(self) -> None:
        none = analysis("n", events=[])
        for weight in (1.0, 0.25):
            ctx = context(weight=weight)
            red_cost = ctx.quiet_cost * weight * model.penalty_m([event(1500.0, 3300.0)])
            one = analysis("c", events=[event(1500.0, 3300.0)])
            extra = refine.QUIET_COST_FACTOR * refine.RED_DETOUR_S * weight
            assert one.score(ctx) - none.score(ctx) == pytest.approx(red_cost + extra)

    def test_one_red_fewer_wins_though_it_has_more_delay_and_oranges(self) -> None:
        # The PC's check, 8 AM: one red in place of two, 606 s worse on everything else.
        one = analysis("c", events=[event(1500.0, 3300.0)])
        one.cost_s += 606.0
        ctx = context()
        assert refine.better(one, self.two_reds(), ctx)
        assert not refine.better(self.two_reds(), one, ctx)

    def test_a_red_is_not_worth_more_than_ten_minutes(self) -> None:
        # 1,400 cost seconds more than the 1,320 a red adds, besides its own cost.
        ctx = context()
        own = ctx.quiet_cost * model.penalty_m([event(1500.0, 3300.0)])
        one = analysis("c", events=[event(1500.0, 3300.0)])
        one.cost_s += own + refine.QUIET_COST_FACTOR * refine.RED_DETOUR_S + 80.0
        assert not refine.better(one, self.two_reds(), ctx)

    def test_the_price_eases_from_25_minutes_at_the_calm_end(self) -> None:
        """Stephen, 2026-12-11: "probably around the 20-30 min mark when you want to go calm.
        Most feedback on this app has been that bad junctions are underpriced." 25 minutes
        (our pick in his range) at the calm end, easing in a straight line to the price it
        had at the traffic tolerant end, never under the earlier price anywhere."""
        assert refine.RED_DETOUR_CALM_S == 1500.0
        assert refine.red_detour_s_for(presets.STRESS_MAX) == pytest.approx(1500.0)
        assert refine.red_detour_s_for(0) == pytest.approx(
            refine.RED_DETOUR_S * refine.INTERSECTION_WEIGHT_AT_ZERO
        )
        assert refine.red_detour_s_for(presets.STRESS_DEFAULT_AT) == pytest.approx(1095.0)
        assert refine.red_detour_s_for(presets.STRESS_TODAYS_TOP) == pytest.approx(1230.0)
        prices = [refine.red_detour_s_for(s) for s in range(0, 101, 5)]
        assert prices == sorted(prices)
        for stress in range(0, 101, 5):
            earlier = refine.RED_DETOUR_S * refine.intersection_weight(stress)
            assert refine.red_detour_s_for(stress) >= earlier, stress

    def test_the_score_charges_the_plans_own_price(self) -> None:
        none = analysis("n", events=[])
        one = analysis("c", events=[event(1500.0, 3300.0)])
        ctx = context()
        red_cost = ctx.quiet_cost * model.penalty_m([event(1500.0, 3300.0)])
        ctx.red_detour_s = refine.red_detour_s_for(presets.STRESS_TODAYS_TOP)
        assert refine.red_price_s(ctx) == pytest.approx(1230.0)
        extra = refine.QUIET_COST_FACTOR * 1230.0
        assert one.score(ctx) - none.score(ctx) == pytest.approx(red_cost + extra)
        # A context made with no slider position keeps the earlier price.
        assert refine.red_price_s(context(weight=0.25)) == pytest.approx(150.0)

    def test_a_red_taken_off_buys_its_price_in_riding(self) -> None:
        """At 80 the worth rule let a red junction buy twice its own cost (2 x 3,300 ft,
        about 2 km) and no more; at the plan's price (20.5 min there) it buys up to that
        much riding, and not a metre past it."""
        ctx = context()
        ctx.red_detour_s = refine.red_detour_s_for(presets.STRESS_TODAYS_TOP)
        price_m = ctx.red_detour_s * refine.QUIET_COST_FACTOR / ctx.quiet_cost
        with_red = analysis("o", events=[event(1500.0, 3300.0)])
        counted = 2 * 3300.0 / model.FEET_PER_METRE
        assert price_m > counted + 1000.0

        def longer(added_m: float) -> refine.Analysis:
            read = analysis("c", events=[])
            read.length_m = with_red.length_m + added_m
            return read

        assert refine.red_price_saved_m(with_red, longer(0.0), ctx) == pytest.approx(
            price_m - counted
        )
        assert refine.worth_it(with_red, longer(price_m - 10.0), ctx)
        assert not refine.worth_it(with_red, longer(price_m + 10.0), ctx)
        # The earlier price (no slider position on the context): twice its cost, no more.
        earlier = context()
        assert refine.red_price_saved_m(with_red, longer(0.0), earlier) == 0.0
        assert refine.worth_it(with_red, longer(counted - 10.0), earlier)
        assert not refine.worth_it(with_red, longer(counted + 10.0), earlier)
        # No red taken off: nothing added.
        assert refine.red_price_saved_m(longer(0.0), with_red, ctx) == 0.0

    def test_orange_junctions_are_not_counted_even_with_a_shift(self) -> None:
        orange = analysis("c", events=[event(1500.0, 2000.0)], shift=0)
        orange.shift = 1
        assert refine.red_count(orange) == 0 and refine.red_count(self.two_reds()) == 2

    def test_unread_junctions_count_none(self) -> None:
        assert refine.red_count(analysis("c", events=None)) == 0

    def test_a_later_round_the_time_does_not_reach_is_said_while_a_red_is_left(
        self, monkeypatch
    ) -> None:
        """The PC's check, 2026-10-23: a cold first plan stopped after its rounds' time ran
        out with reds left and said nothing, so the answer was kept as the search's whole."""
        shapes = {"o": self.two_reds(), "a": analysis("a", events=[event(2700.0, 3300.0)])}
        world = World(monkeypatch, shapes, [trip_of("a", 4.1)])
        now = [routing.clock()]
        monkeypatch.setattr(routing, "clock", lambda: now[0])
        call = world.call

        def slow(*args):
            now[0] += 30.0
            return call(*args)

        monkeypatch.setattr(routing, "_call", slow)
        ctx = context()
        ctx.deadline = routing.Deadline(now[0] + 40, 35)
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "a" and info["rounds"] == 1
        assert info["limited"] == "time"

    def test_a_later_round_the_router_refuses_is_said_while_a_red_is_left(
        self, monkeypatch
    ) -> None:
        """Hunt S, low note: at rate 0 a later round that failed (every attempt refused)
        left `limited` unset with a red still on the best route, so the plan counted as
        searched whole and the red pass was skipped. Only the time branch said it."""
        shapes = {"o": self.two_reds(), "a": analysis("a", events=[event(2700.0, 3300.0)])}
        refused = routing.RouterRefused(400, 442, "no path")
        world = World(monkeypatch, shapes, [trip_of("a", 4.1)] + [refused] * 10)
        kept, info = refine.refine(trip_of("o", 4.0), context())
        assert kept["legs"][0]["shape"] == "a" and info["rounds"] == 1
        assert len(world.requests) > 1
        assert info["limited"] == "no_route"

    def test_a_later_round_refused_with_no_red_left_says_nothing(self, monkeypatch) -> None:
        shapes = {"o": self.two_reds(), "a": analysis("a", events=[])}
        refused = routing.RouterRefused(400, 442, "no path")
        World(monkeypatch, shapes, [trip_of("a", 4.1)] + [refused] * 10)
        kept, info = refine.refine(trip_of("o", 4.0), context())
        assert kept["legs"][0]["shape"] == "a" and info["limited"] is None

    def test_no_red_left_says_nothing_of_the_rounds_not_run(self, monkeypatch) -> None:
        shapes = {"o": self.two_reds(), "a": analysis("a", events=[])}
        world = World(monkeypatch, shapes, [trip_of("a", 4.1)])
        now = [routing.clock()]
        monkeypatch.setattr(routing, "clock", lambda: now[0])
        call = world.call

        def slow(*args):
            now[0] += 30.0
            return call(*args)

        monkeypatch.setattr(routing, "_call", slow)
        ctx = context()
        ctx.deadline = routing.Deadline(now[0] + 40, 35)
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "a" and info["limited"] is None

    def test_the_calm_rounds_go_on_while_a_red_is_left(self, monkeypatch) -> None:
        """At 90 the search gave up two rounds in with a stop sign left (the PC's check,
        2026-10-23): patience waits until the best route has no red."""
        shapes = {"o": analysis("o", "1" * 10 + "3" * 5 + "1" * 25, events=[event(1500.0)])}
        for n in range(1, 6):
            shapes[f"a{n}"] = analysis(
                f"a{n}",
                "1" * 10 + "3" * 6 + "1" * 24,
                cost_s=9000.0,
                events=[event(1500.0 + 200 * n)],
            )
        world = World(monkeypatch, shapes, [trip_of(f"a{n}", 4.1) for n in range(1, 6)] * 3)
        refine.refine(trip_of("o", 4.0), context(rate=10.0))
        assert len(world.requests) > refine.REFINE_PATIENCE


@pytest.mark.parametrize(
    "variant,when,read",
    [("standard", "weekend", ""), ("weekend", "weekend", "weekend"), ("weekend", "night", "")],
)
def test_the_junctions_read_a_closure_only_where_the_graph_opens_it(
    monkeypatch, variant, when, read
) -> None:
    # Hunt X1 review: a junction's roads were read car-free (tier 1, no traffic) in the
    # ride's time on every graph (before: "weekend" here on the standard graph too), so the
    # junction events and their costs counted on a car-free road the router priced as the
    # road with cars. They read it as `routing.classify` does now.
    from core import junctions

    seen: list = []
    monkeypatch.setattr(
        junctions,
        "events_of",
        lambda raws, when, *args, **kw: seen.append((when, kw["closure_when"])) or [],
    )
    ctx = context()
    ctx.variant, ctx.when = variant, when
    assert refine.events_of_raws([], ctx, ctx.deadline) == []
    # The ride time still prices the junctions (hunt 3 follow-up: it was the closure
    # reading's "" off the weekend graphs, so rush hour and night were lost).
    assert seen == [(when, read)]


class TestIceRounds:
    """The owner, 2026-12-06: "Why wouldn't we just put the penalties in with all formats?" The
    search looks for a way round each steep descent and bridge on a plan for ice, whatever the
    plan's shape, and the price says whether the way round is worth it."""

    def icy(self, name: str, spots: list, hill_m: float, cost_s: float = 4000.0, **more):
        """A reading whose ice costs `hill_m` metres of flat riding (`Analysis.ice_m`)."""
        from dataclasses import replace

        read = analysis(name, cost_s=cost_s, events=[])
        return replace(read, ice_found=spots, ice_m=hill_m, **more)

    def spot(self, kind: str, from_m: float, to_m: float):
        from routemaker import ice_spots

        return ice_spots.Spot(kind, from_m, to_m, None, False)

    def test_a_way_round_a_steep_descent_is_asked_for_and_kept_where_it_is_worth_it(
        self, monkeypatch
    ) -> None:
        original = self.icy("o", [self.spot("descent", 1900.0, 2100.0)], hill_m=900.0)
        round_it = self.icy("r", [], hill_m=0.0, cost_s=4100.0)
        world = World(monkeypatch, {"o": original, "r": round_it}, [trip_of("r", 4.2)])
        ctx = context()
        ctx.ice = 1.0
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "r"
        assert info["ice_rounds"] == 1 and info["limited"] is None
        # What the round traded is on the answer (r8 panel 2026-12-11, Gravel 2: Herndon to
        # Great Falls took 399 m more LTS 3 to leave snowed dirt and said only the count).
        assert info["ice_rounds_taken"] == [
            {"was": refine.snow_figures(original, ctx), "took": refine.snow_figures(round_it, ctx)}
        ]
        # The descent's middle, 2,000 m along: the nearest traced edge's middle.
        assert world.excluded(0)[0][0] == pytest.approx(BASE[0] + 2000.0 * 1e-5, abs=1e-3)

    def test_a_way_round_that_costs_more_than_the_ice_is_not_taken(self, monkeypatch) -> None:
        original = self.icy("o", [self.spot("bridge", 1900.0, 2100.0)], hill_m=50.0)
        far = self.icy("f", [], hill_m=0.0, cost_s=5200.0)
        World(monkeypatch, {"o": original, "f": far}, [trip_of("f", 9.0)] * 5)
        ctx = context()
        ctx.ice = 1.0
        kept, _info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "o"

    def test_a_bridge_with_no_way_round_says_nothing_of_the_search(self, monkeypatch) -> None:
        """The review of PR #1542: a refused ice round set `limited`, and the page then said
        no way round the busy crossings was found."""
        original = self.icy("o", [self.spot("bridge", 1900.0, 2100.0)], hill_m=50.0)
        world = World(
            monkeypatch, {"o": original}, [routing.RouterRefused(400, 442, "no path")] * 4
        )
        ctx = context()
        ctx.ice = 1.0
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "o"
        assert info["limited"] is None
        # Asked once: a point with no way round is not asked again in the next round.
        assert len(world.requests) == 1

    def test_the_ice_never_costs_a_calmer_route_the_search_found(self, monkeypatch) -> None:
        """The review of PR #1542: asked together, a bridge detour not worth its miles took
        the calm improvement down with it. The ice is asked after, on the route the search
        kept."""
        from dataclasses import replace

        busy = replace(
            analysis("o", tiers="1" * 10 + "4" * 5 + "1" * 25, events=[]),
            ice_found=[self.spot("bridge", 2900.0, 3100.0)],
            hill_m=50.0,
        )
        calm = self.icy("c", [self.spot("bridge", 2900.0, 3100.0)], hill_m=50.0, cost_s=4100.0)
        far = self.icy("f", [], hill_m=0.0, cost_s=9000.0)
        World(
            monkeypatch,
            {"o": busy, "c": calm, "f": far},
            [trip_of("c", 4.2)] + [trip_of("f", 9.0)] * 8,
        )
        ctx = context(rate=2.0)
        ctx.ice = 1.0
        kept, _info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "c"

    def test_a_spot_by_the_start_is_left_and_bridges_come_after_descents(self) -> None:
        read = self.icy(
            "o",
            [
                self.spot("bridge", 1900.0, 2100.0),
                self.spot("descent", 2900.0, 3100.0),
                self.spot("descent", 0.0, 60.0),
            ],
            hill_m=10.0,
        )
        ctx = context()
        ctx.ice = 1.0
        found = refine.ice_targets(read, ctx)
        assert [round((t.point[0] - BASE[0]) / 1e-5, -2) for t in found] == [2900.0, 1900.0]

    def test_a_riders_report_is_looked_round_before_a_descent_or_a_bridge(self) -> None:
        from routemaker import ice_spots

        read = self.icy(
            "o",
            [
                self.spot("descent", 900.0, 1100.0),
                ice_spots.Spot("report", 2950.0, 2950.0, seconds=600.0, level=3, days_ago=0),
            ],
            hill_m=10.0,
        )
        ctx = context()
        ctx.ice = 1.0
        found = refine.ice_targets(read, ctx)
        assert [round((t.point[0] - BASE[0]) / 1e-5, -2) for t in found] == [2900.0, 900.0]

    def test_a_spot_known_only_from_earlier_days_never_takes_a_descents_round(self) -> None:
        from routemaker import ice_spots

        past = [
            ice_spots.Spot("report", 500.0 + 300 * i, 500.0 + 300 * i, seconds=30.0)
            for i in range(8)
        ]
        read = self.icy("o", [*past, self.spot("descent", 3400.0, 3600.0)], hill_m=10.0)
        ctx = context()
        ctx.ice = 1.0
        found = refine.ice_targets(read, ctx)
        assert round((found[0].point[0] - BASE[0]) / 1e-5, -2) == 3400.0

    def test_a_way_round_with_more_ice_price_is_refused_however_well_it_scores(
        self, monkeypatch
    ) -> None:
        """The route review of 2026-12-10 (W1): a way round was taken on the score alone."""
        original = self.icy("o", [self.spot("descent", 1900.0, 2100.0)], hill_m=900.0)
        icier = self.icy("r", [self.spot("descent", 900.0, 1500.0)], hill_m=950.0, cost_s=3000.0)
        World(monkeypatch, {"o": original, "r": icier}, [trip_of("r", 4.0)] * 4)
        ctx = context()
        ctx.ice = 1.0
        assert refine.better(icier, original, ctx)
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "o" and not info.get("ice_rounds")

    def test_a_way_round_that_adds_very_steep_descent_pays_its_ice_price(self, monkeypatch) -> None:
        """Tenleytown to Georgetown, Novice (W1): the plan for ice answered with 240 m at 12%
        that the plan with no ice did not have. The descent's own ice price refuses it (each
        descent by its grade, `ice_spots.descent_s_per_m`), not a veto beside the price
        (round 8, as everywhere else: `refine.ice_way_ok`); a short one at the 8% line whose
        price is lower than the ice it leaves is a way round."""
        from routemaker import ice_spots

        original = self.icy("o", [self.spot("descent", 1900.0, 2100.0)], hill_m=900.0)
        price_m = 240.0 * ice_spots.descent_s_per_m(0.12) * 6.5
        assert price_m > 900.0
        steeper = self.icy("r", [], hill_m=price_m, very_steep_m=240.0)
        World(monkeypatch, {"o": original, "r": steeper}, [trip_of("r", 4.0)] * 4)
        ctx = context()
        ctx.ice = 1.0
        kept, _info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "o"
        short = self.icy("r", [], hill_m=500.0, very_steep_m=60.0)
        World(monkeypatch, {"o": original, "r": short}, [trip_of("r", 4.0)] * 4)
        kept, _info = refine.refine(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "r"

    def test_a_way_round_that_adds_unpaved_way_is_refused_but_not_on_mountain_bike(
        self, monkeypatch
    ) -> None:
        """Rosslyn to the Lincoln Memorial (W3): 188 m of deck saved for 619 m of dirt towpath."""
        original = self.icy("o", [self.spot("bridge", 1900.0, 2100.0)], hill_m=900.0)
        dirt = self.icy("r", [], hill_m=0.0, unpaved_m=619.0)
        for snow, shape in ((True, "o"), (False, "r")):
            World(monkeypatch, {"o": original, "r": dirt}, [trip_of("r", 4.0)] * 4)
            ctx = context()
            ctx.ice, ctx.snow = 1.0, snow
            kept, _info = refine.refine(trip_of("o", 4.0), ctx)
            assert kept["legs"][0]["shape"] == shape

    def test_an_alternative_ranked_only_for_the_ice_is_taken_only_as_a_way_round_it(
        self, monkeypatch
    ) -> None:
        """Residual R6, Default Rosslyn to the Lincoln Memorial at `expected`: the ice turned
        on the ranking of the router's alternatives where a dry plan ranks none, and the
        towpath alternative won on the dry score. Ranked for the ice alone, an alternative is
        taken only with the ice priced and as a way round it (`ice_way_ok`): never one that
        adds unpaved way under snow, still on Mountain Bike (`snow` off), and still where it
        has less ice and adds none."""
        refused = [routing.RouterRefused(400, 442, "no path")] * 12
        bridge = [self.spot("bridge", 1900.0, 2100.0)]
        cases = (
            # (snow priced, the alternative's unpaved metres, its ice price, the route kept)
            (True, 609.0, 0.0, "o"),
            (False, 609.0, 0.0, "a"),
            (True, 0.0, 0.0, "a"),
            # Quicker on the dry score, but no less ice: not a way round it.
            (True, 0.0, 900.0, "o"),
        )
        for snow, unpaved_m, ice_m, kept_shape in cases:
            original = self.icy("o", bridge, hill_m=900.0)
            other = self.icy(
                "a", bridge if ice_m else [], hill_m=ice_m, cost_s=3900.0, unpaved_m=unpaved_m
            )
            World(monkeypatch, {"o": original, "a": other}, list(refused))
            ctx = context()
            ctx.ice, ctx.snow = 1.0, snow
            ctx.rank_alternates = ctx.alternates_for_ice = True
            ctx.request["locations"] = ctx.request["locations"] * 2
            ctx.router_trips = [trip_of("o", 4.0), trip_of("a", 4.0)]
            kept, info = refine.refine(trip_of("o", 4.0), ctx)
            assert kept["legs"][0]["shape"] == kept_shape, (snow, unpaved_m, ice_m)
            assert info["alternates"]["ranked"] == 1 and not info["alternates"]["taken"]
            assert info.get("ice_pool", 0) == (1 if kept_shape == "a" else 0)

    def test_alternatives_a_dry_plan_ranks_too_are_ranked_with_the_ice_priced(
        self, monkeypatch
    ) -> None:
        """Where the dry plan ranks the alternatives (the calm search, Road Bike's waits), a
        plan for ice ranks them by the same rule with the ice in the score: the quicker one is
        taken, but not where its ice costs more than it saves (the all-types panel, B2)."""
        for ice_m, kept_shape in ((0.0, "a"), (900.0, "o")):
            original = self.icy("o", [], hill_m=0.0)
            quicker = self.icy("a", [], hill_m=ice_m, cost_s=3900.0)
            World(
                monkeypatch,
                {"o": original, "a": quicker},
                [routing.RouterRefused(400, 442, "no path")] * 12,
            )
            ctx = context()
            ctx.ice, ctx.rank_alternates = 1.0, True
            ctx.request["locations"] = ctx.request["locations"] * 2
            ctx.router_trips = [trip_of("o", 4.0), trip_of("a", 4.0)]
            kept, info = refine.refine(trip_of("o", 4.0), ctx)
            assert kept["legs"][0]["shape"] == kept_shape
            assert info["alternates"]["taken"] == (kept_shape == "a")

    def test_the_calm_search_prices_the_ice_as_every_other_step_does(self, monkeypatch) -> None:
        """The all-types panel of 2026-12-10 (B2): the calm search ran with the ice unpriced,
        so on a plan for ice it took the route a dry plan takes, whatever ice that rides. With
        no ice the calmer route is taken; on a plan for ice, not where its ice costs more than
        its calm saves."""
        from dataclasses import replace

        for ice in (0.0, 1.0):
            # What `analyse` reads: no ice price on a plan not for ice.
            busy = replace(
                analysis("o", tiers="1" * 10 + "4" * 5 + "1" * 25, events=[]),
                ice_found=[self.spot("descent", 2900.0, 3100.0)] if ice else [],
                ice_m=100.0 * ice,
            )
            calm = self.icy("c", busy.ice_found, hill_m=3000.0 * ice, cost_s=4100.0)
            ctx = context(rate=2.0)
            ctx.ice = ice
            if ice:
                # With the ice in the score the calm route loses to the router's own.
                assert calm.score(ctx) > busy.score(ctx)
            World(
                monkeypatch,
                {"o": busy, "c": calm},
                [trip_of("c", 4.2)] + [routing.RouterRefused(400, 442, "no path")] * 12,
            )
            kept, _info = refine.refine(trip_of("o", 4.0), ctx)
            assert kept["legs"][0]["shape"] == ("o" if ice else "c")
            assert ctx.ice_pool is None

    def test_the_route_the_search_started_from_is_in_the_ice_pool(self, monkeypatch) -> None:
        """B2: `_ice_pool` held only what the search read, so nothing could put back the
        route it started from."""
        seen = []
        original = self.icy("o", [self.spot("descent", 1900.0, 2100.0)], hill_m=50.0)
        World(monkeypatch, {"o": original}, [routing.RouterRefused(400, 442, "no path")] * 12)
        monkeypatch.setattr(
            refine,
            "_ice_pool",
            lambda trip, best, ctx, info: seen.extend(ctx.ice_pool) or (best, trip),
        )
        ctx = context()
        ctx.ice = 1.0
        refine.refine(trip_of("o", 4.0), ctx)
        assert [(t["legs"][0]["shape"], read, ex) for t, read, ex in seen] == [("o", original, [])]

    def test_a_route_that_adds_very_steep_descent_pays_the_ice_price_for_it(
        self, monkeypatch
    ) -> None:
        """B2, Novice, Tenleytown to Georgetown at "likely": the calm search took a shorter
        router alternative with two 8% descents, the ice unpriced. Since round 8 (the r7
        panel, B) a route with more very steep descent is not refused outright: it is taken
        or not on the score, its ice price in it (`priced_ice_m`), on every ride type."""
        cases = (
            # (ice, the hold, the steeper route's ice price in metres, the route kept)
            (1.0, True, 9000.0, "o"),
            (1.0, True, 500.0, "a"),
            (1.0, False, 9000.0, "o"),
            (0.0, True, 0.0, "a"),
        )
        for ice, hold, ice_m, kept_shape in cases:
            original = self.icy("o", [], hill_m=0.0)
            steeper = self.icy("a", [], hill_m=ice_m, cost_s=3000.0, very_steep_m=150.0 * ice)
            World(
                monkeypatch,
                {"o": original, "a": steeper},
                [routing.RouterRefused(400, 442, "no path")] * 12,
            )
            ctx = context()
            ctx.ice, ctx.ice_hold_steep, ctx.rank_alternates = ice, hold, True
            ctx.request["locations"] = ctx.request["locations"] * 2
            ctx.router_trips = [trip_of("o", 4.0), trip_of("a", 4.0)]
            assert refine.ice_steeper(steeper, original, ctx) == bool(ice and hold)
            # The other way is never a swap that adds any.
            assert not refine.ice_steeper(original, steeper, ctx)
            kept, _info = refine.refine(trip_of("o", 4.0), ctx)
            assert kept["legs"][0]["shape"] == kept_shape, (ice, hold, ice_m)

    def test_at_the_top_of_the_slider_added_very_steep_descent_must_be_worth_its_ice(self) -> None:
        """At the top the stress figures alone decide between two routes of a length
        (`calmer`), so the veto was the only thing that weighed an 8% descent there. In its
        place the calmer route that adds very steep descent must be worth the ice it adds
        (`worth_it`, whose charge counts the ice price)."""
        ctx = context(maxcalm=True)
        ctx.ice, ctx.ice_hold_steep = 1.0, True
        best = self.icy("o", [], hill_m=0.0)
        best = dataclasses.replace(best, lts3_m=300.0, exposure_m=300.0)
        assert refine.calmer(self.icy("a", [], hill_m=0.0), best, ctx)
        # 300 m of LTS 3 saved buys little: a long icy descent is not worth it, a short is.
        dear = self.icy("a", [], hill_m=9000.0, very_steep_m=700.0)
        cheap = self.icy("a", [], hill_m=200.0, very_steep_m=150.0)
        assert not refine.better(dear, best, ctx)
        assert refine.better(cheap, best, ctx)
        # Mountain Bike, and any calmer route that adds none, are taken as before.
        ctx.ice_hold_steep = False
        assert refine.better(dear, best, ctx)

    def test_a_route_the_search_read_and_passed_over_is_taken_for_its_ice(
        self, monkeypatch
    ) -> None:
        """A candidate the search read and did not take is the way round the ice: taken with
        no further router call."""
        original = self.icy("o", [self.spot("descent", 300.0, 400.0)], hill_m=900.0)
        flat = self.icy("r", [], hill_m=0.0, cost_s=4005.0)
        ctx = context()
        ctx.ice = 1.0
        ctx.ice_pool = [(trip_of("r", 4.0), flat, [])]
        best, trip = refine._ice_pool(trip_of("o", 4.0), original, ctx, info := {})
        assert best is flat and trip["legs"][0]["shape"] == "r" and info["ice_pool"] == 1

    def test_long_unpaved_and_trail_runs_are_looked_round_in_their_turn(self) -> None:
        read = self.icy(
            "o",
            [
                self.spot("trail", 500.0, 1300.0),
                self.spot("bridge", 1900.0, 2100.0),
                self.spot("unpaved", 2500.0, 3100.0),
                self.spot("descent", 3300.0, 3500.0),
            ],
            hill_m=10.0,
        )
        ctx = context()
        ctx.ice = 1.0
        found = refine.ice_targets(read, ctx)
        # Each spot's middle, at the nearest traced edge's middle: the descent, the unpaved
        # run, the bridge, the trail run.
        assert [round((t.point[0] - BASE[0]) / 1e-5, -2) for t in found] == [
            3300.0,
            2700.0,
            1900.0,
            800.0,
        ]

    def test_the_reading_prices_snow_by_who_clears_the_way_from_likely_up(
        self, monkeypatch
    ) -> None:
        """The route review of 2026-12-10 (W2): a route of trail was unchanged under a storm
        alert. The owner the same day: fat bikes ride snow, so Mountain Bike does not pay."""
        classes = routing.Classes(
            [
                routing.PieceClass("1", "none"),
                routing.PieceClass("1", "protected"),
                routing.PieceClass("1", "path"),
                routing.PieceClass("1", "path", True),
            ]
        )
        classes.hazards = [(), (), (), ()]
        pieces = [routing.Piece(1, BASE[0] + i * 5e-3, BASE[1], 500.0) for i in range(4)]
        monkeypatch.setattr(routing, "_trace", lambda *a, **k: {"shape": "x"})
        monkeypatch.setattr(routing, "pieces_of_trace", lambda trace, shape=None: pieces)
        monkeypatch.setattr(
            routing, "decode_polyline6", lambda s: [BASE, (BASE[0] + 0.02, BASE[1])]
        )
        monkeypatch.setattr(routing, "classify", lambda p, when, roadway_only=False: classes)
        monkeypatch.setattr(refine.trace_junctions, "junctions_of_trace", lambda *a: [])
        monkeypatch.setattr(refine.trace_junctions, "edge_midpoints", lambda *a: [])
        monkeypatch.setattr(refine, "events_of_raws", lambda raws, ctx, deadline: [])
        trip = {"legs": [{"shape": "x"}], "summary": {"length": 2.0, "time": 400.0, "cost": 1.0}}

        def read(ice: float, snow: bool = True):
            ctx = context()
            ctx.ice, ctx.snow = ice, snow
            return refine.analyse(trip, ctx, ctx.deadline), ctx

        none, _ctx = read(0.0)
        # Its unpaved metres are read on every plan (the direct guard credits an off-road
        # ride's dirt, `routing._guard_worth`); only a snow plan holds them (`ice_way_ok`).
        assert none.ice_m == 0.0 and none.unpaved_m == 500.0 and none.ice_found == []
        possible, _ctx = read(0.5)
        assert possible.ice_m == 0.0 and possible.unpaved_m == 500.0
        likely, ctx = read(1.0)
        # 500 m each of side path (0.05 s/m), trail (0.1) and unpaved (0.2), at the flat speed.
        assert likely.ice_m == pytest.approx(175.0 * refine.flat_speed_ms(ctx.costing))
        assert [(s.kind, s.from_m, s.to_m) for s in likely.ice_found] == [
            ("trail", 1000.0, 1500.0),
            ("unpaved", 1500.0, 2000.0),
        ]
        expected, ctx = read(2.0)
        assert expected.ice_m == pytest.approx(2 * likely.ice_m)
        # The price is in the score and the charged distance, at every step (`priced_ice_m`).
        assert refine.charged_m(expected, ctx) == pytest.approx(
            expected.length_m + expected.hill_m + expected.ice_m
        )
        fat_bike, _ctx = read(2.0, snow=False)
        assert fat_bike.ice_m == 0.0 and fat_bike.ice_found == []
        # By tire (the round-7 panel of 2026-12-11, C): a narrow-tire ride pays its own
        # multiple of the snow price, and its trail and side-path metres are kept apart.
        ctx = context()
        ctx.ice, ctx.snow_scale = 1.0, presets.snow_scale(presets.ROAD_BIKE)
        slicks = refine.analyse(trip, ctx, ctx.deadline)
        assert slicks.ice_m == pytest.approx(2 * likely.ice_m)
        assert slicks.snow_unpaved_m == pytest.approx(2 * likely.snow_unpaved_m)
        assert slicks.snow_path_m == likely.snow_path_m == 1000.0
        assert possible.snow_path_m == 0.0 and fat_bike.snow_path_m == 0.0

    def test_a_plan_not_for_ice_asks_nothing(self, monkeypatch) -> None:
        original = self.icy("o", [self.spot("descent", 1900.0, 2100.0)], hill_m=900.0)
        world = World(monkeypatch, {"o": original}, [])
        kept, _info = refine.refine(trip_of("o", 4.0), context())
        assert kept["legs"][0]["shape"] == "o" and world.requests == []


class TestSnowNeverBuysABusierRoute:
    """The round-3 retest of 2026-12-10: Novice, Tenleytown to Georgetown with ice "likely",
    left the trail route for one with 361 m of LTS 3 and 137 m of LTS 4, the trail's snow
    weighed as extra miles while the street's own snow costs nothing. The snow a route pays
    over another is left out where that other is the busier at the rider's own weights
    (`snow_waived_m`, the search's own guards); between routes about as calm it counts."""

    def routes(self):
        from dataclasses import replace

        # 4 km of trail under snow (700 m of flat riding: what the busier street's 500 m of
        # LTS 3 and 100 m of LTS 4 buy at the worth rule's 1 to 1, `snow_waived_m`'s bound);
        # a street as calm 300 m longer; a busier street as short.
        trail = replace(analysis("t"), ice_m=700.0, snow_m=700.0)
        quiet = replace(analysis("q", "1" * 43, cost_s=4300.0), ice_m=0.0, snow_m=0.0)
        busy = replace(analysis("b", "1" * 34 + "333334"), ice_m=0.0, snow_m=0.0)
        return trail, quiet, busy

    def test_the_snow_over_a_busier_route_is_left_out_and_over_a_calm_one_counted(self) -> None:
        trail, quiet, busy = self.routes()
        ctx = context()
        ctx.ice = 1.0
        assert refine.busier_than(busy, trail, ctx) and not refine.busier_than(quiet, trail, ctx)
        assert refine.snow_waived_m(trail, busy, ctx) == 700.0
        assert refine.snow_waived_m(trail, quiet, ctx) == 0.0
        # Never the other way, and nothing where the busier route has the snow.
        assert refine.snow_waived_m(busy, trail, ctx) == 0.0
        assert refine.snow_waived_m(quiet, trail, ctx) == 0.0

    def test_a_stress_averse_ride_holds_any_added_lts4(self) -> None:
        from dataclasses import replace

        trail, _quiet, _busy = self.routes()
        # 100 m of LTS 4 in place of 200 m of LTS 3: no more exposure at the standard weights.
        calm = replace(analysis("c", "1" * 38 + "33"), ice_m=2000.0, snow_m=2000.0)
        lts4 = replace(analysis("f", "1" * 39 + "4"), ice_m=0.0, snow_m=0.0)
        ctx = context()
        ctx.ice = 1.0
        assert refine.snow_waived_m(calm, lts4, ctx) == 0.0
        ctx.exposure = presets.EXPOSURE_STRESS_AVERSE
        calm_read = replace(calm, exposure_m=0.0)
        lts4_read = replace(lts4, exposure_m=0.0)
        # Waived up to what the saving buys (`snow_waived_m`'s bound): 100 m of LTS 4 for
        # 200 m of LTS 3 is 200 m of LTS 3 at the worth rule's weights, a metre a metre at 0.
        assert refine.snow_waived_m(calm_read, lts4_read, ctx) == 200.0

    def test_the_search_swaps_the_trail_for_a_calm_street_and_not_for_a_busier_one(self) -> None:
        trail, quiet, busy = self.routes()
        for maxcalm in (False, True):
            ctx = context(maxcalm=maxcalm)
            ctx.ice = 1.0
            # The snow buys the 300 m to a street as calm.
            assert refine.better(quiet, trail, ctx)
            # Not a busier street, though it scores 700 m better with the snow counted...
            assert not refine.better(busy, trail, ctx)
            # ...and the trail is taken back from it as on a dry plan.
            dry_trail, dry_busy = (
                dataclasses.replace(r, ice_m=0.0, snow_m=0.0) for r in (trail, busy)
            )
            assert refine.better(trail, busy, ctx) == refine.better(dry_trail, dry_busy, ctx)

    def test_the_worth_rule_charges_no_snow_against_a_busier_shorter_route(self) -> None:
        from dataclasses import replace

        # The direct guard's pair: a shorter busier route and the longer trail route.
        shorter = replace(analysis("s", "1" * 30 + "3333344444"), ice_m=0.0, snow_m=0.0)
        longer = replace(analysis("l", "1" * 45), ice_m=2000.0, snow_m=2000.0)
        ctx = context()
        ctx.ice = 1.0
        dry = replace(longer, ice_m=0.0, snow_m=0.0)
        assert refine.worth_it(shorter, dry, ctx)
        assert refine.worth_it(shorter, longer, ctx)
        # Its descents and bridges still count as miles (2,000 m of them here).
        assert not refine.worth_it(shorter, replace(longer, snow_m=0.0), ctx)

    def test_a_busier_way_round_the_snow_is_no_way_round(self) -> None:
        from dataclasses import replace

        trail, quiet, busy = self.routes()
        ctx = context()
        ctx.ice = 1.0
        assert refine.ice_way_ok(quiet, trail, ctx)
        assert not refine.ice_way_ok(busy, trail, ctx)
        # A busier way round a descent or a bridge is still for the guards and the score.
        spots = replace(trail, ice_m=1200.0)
        assert refine.ice_way_ok(busy, spots, ctx)


class TestTheSnowWaiverIsBounded:
    """The residual panel of 2026-12-11 (r5, cross-cutting 1): snowy dirt towpaths were kept on
    Default, Low stress, Trailmaxxing, Road Bike, Gravel and Group Ride (Bethesda to
    Georgetown: 860 m of unpaved towpath at "expected" to save 112 m of LTS 3), because
    `snow_waived_m` waived all the snow against any route a little busier. Now the unpaved
    share is never waived and the rest only up to what the stress saving buys."""

    def test_dirt_snow_is_never_waived_and_trail_snow_only_up_to_the_saving(self) -> None:
        from dataclasses import replace

        # 112 m less LTS 3 than the paved way, as Bethesda to Georgetown read.
        busier = replace(analysis("p", "1" * 39 + "3"), ice_m=0.0, snow_m=0.0)
        towpath = replace(
            analysis("t", "1" * 40), ice_m=1700.0, snow_m=1700.0, snow_unpaved_m=1700.0
        )
        trail = replace(towpath, snow_unpaved_m=0.0)
        ctx = context()
        ctx.ice = 2.0
        assert refine.busier_than(busier, towpath, ctx)
        assert refine.snow_waived_m(towpath, busier, ctx) == 0.0
        # Paved trail snow: waived up to the 100 m of LTS 3 saved, a metre a metre at 0...
        assert refine.snow_waived_m(trail, busier, ctx) == pytest.approx(100.0)
        # ...and five to one at the top of the slider (`worth_ratio`).
        assert refine.snow_waived_m(trail, busier, context(maxcalm=True)) == pytest.approx(500.0)
        # The search takes the paved way off the towpath now; it kept it while all was waived.
        assert refine.better(busier, towpath, ctx)

    def test_a_way_round_the_ice_counts_the_orange_junctions_it_adds(self) -> None:
        """Trailmaxxing 1: King St to Rosslyn with ice "likely" left the Mount Vernon Trail
        for a way round with 10 orange junctions where the trail route had 3, to save about
        1.7 km of trail snow."""
        from dataclasses import replace

        oranges = [
            dataclasses.replace(event(100.0 * i, 400.0), severity=model.ORANGE) for i in range(10)
        ]
        trail = replace(analysis("t", events=oranges[:3]), ice_m=170.0 * 4.0, snow_m=170.0 * 4.0)
        ramps = replace(analysis("r", events=oranges), ice_m=0.0, snow_m=0.0)
        ctx = context()
        ctx.ice = 1.0
        ctx.costing = {"bicycle": {"cycling_speed": 14.4}}
        assert refine.flat_speed_ms(ctx.costing) == pytest.approx(4.0)
        # Seven more orange junctions at ICE_JUNCTION_S each (210 s) outweigh 170 s of snow.
        assert not refine.ice_way_ok(ramps, trail, ctx)
        # Two more (60 s) do not.
        assert refine.ice_way_ok(replace(ramps, events=oranges[:5]), trail, ctx)


class TestThePavedAskForALongDirtRun:
    """The residual panel of 2026-12-11 (r5, Gravel 3, Group Ride 1 and 2): one exclusion
    point at the middle of a 16 km towpath run never moved it. A route with an unpaved snow
    run of ICE_PAVED_RUN_M or more asks once for the paved-leaning route (`_ice_paved`)."""

    def plan(self, monkeypatch, paved, snow=True):
        from dataclasses import replace

        from routemaker import ice_spots

        run = ice_spots.Spot(ice_spots.UNPAVED, 500.0, 3000.0)
        towpath = replace(
            analysis("o", events=[]), ice_found=[run], ice_m=2500.0, snow_m=2500.0,
            snow_unpaved_m=2500.0,
        )  # fmt: skip
        world = World(monkeypatch, {"o": towpath, "p": paved}, [trip_of("p", 4.4)])
        ctx = context()
        ctx.ice, ctx.snow = 1.0, snow
        ctx.request = {**ctx.request, "costing_options": {"bicycle": {"use_roads": 0.3}}}
        info: dict = {}
        best, trip = refine._ice_rounds(
            trip_of("o", 4.0), towpath, towpath.rated_exposure_m, routing.clock() + 30, ctx,
            info, rounds=0,
        )  # fmt: skip
        return world, best, trip, info

    def test_the_paved_route_is_asked_and_taken_where_its_snow_pays_for_it(
        self, monkeypatch
    ) -> None:
        from dataclasses import replace

        # 400 m longer, with 300 m of LTS 3: busier than the towpath, by less than its dirt.
        paved = replace(analysis("p", "1" * 41 + "333", cost_s=4400.0, events=[]), ice_m=0.0)
        world, best, trip, info = self.plan(monkeypatch, paved)
        assert trip["legs"][0]["shape"] == "p" and best is paved
        said = info["snow_round"]
        assert (said["asked"], said["taken"], said["refused"]) == (True, True, None)
        asked = world.requests[0]["costing_options"]["bicycle"]
        assert asked == {"use_roads": 0.3, "avoid_bad_surfaces": presets.PAVED_SURFACE_AVOIDANCE}

    def test_not_asked_on_mountain_bike_nor_for_a_short_run(self, monkeypatch) -> None:
        paved = analysis("p", events=[])
        world, _best, trip, info = self.plan(monkeypatch, paved, snow=False)
        assert trip["legs"][0]["shape"] == "o" and world.requests == [] and not info


class TestSnowByTire:
    """The round-7 panel of 2026-12-11, C: five of five Road Bike winter plans kept or added
    trail (Georgetown to Great Falls at "likely": 17.8 km of snowed trail, the dry line),
    because every guard called any LTS 3 way round "busier" than a snowed LTS 1 trail and
    the snow price was one price for every tire. Road Bike, Fast and Group Ride pay twice the
    price and read a snowed trail or side path as LTS 3 in the guards; the calm types and
    Mountain Bike are as they were."""

    def routes(self):
        from dataclasses import replace

        # 4 km of trail under snow; the plowed LTS 3 street beside it, as long.
        trail = replace(analysis("t", events=[]), ice_m=1600.0, snow_m=1600.0, snow_path_m=4000.0)
        street = replace(analysis("s", "3" * 40, events=[]), ice_m=0.0, snow_m=0.0)
        return trail, street

    def road_tires(self, ride=presets.ROAD_BIKE):
        ctx = context()
        ctx.ice = 1.0
        ctx.snow_scale = presets.snow_scale(ride)
        ctx.snow_path_exposure = presets.snow_path_exposure(ride)
        return ctx

    def test_the_scale_is_twice_on_narrow_tires_none_on_mountain_bike_and_one_elsewhere(
        self,
    ) -> None:
        for ride in (presets.ROAD_BIKE, presets.FAST, "group-ride"):
            assert presets.snow_scale(ride) == presets.SNOW_SCALE_ROAD_TIRES == 2.0
            assert presets.snow_path_exposure(ride) == presets.EXPOSURE_STANDARD.lts3
        assert presets.snow_scale(presets.MOUNTAIN_BIKE) == 0.0
        for ride in ("default", "trailmaxxing", "gravel", presets.NOVICE, presets.TANDEM):
            assert presets.snow_scale(ride) == 1.0 and presets.snow_path_exposure(ride) == 0.0
        assert set(presets.SNOW_ROAD_TIRES) <= set(presets.PRESETS)

    def test_a_plowed_lts3_street_is_no_busier_than_the_snowed_trail_on_road_tires(self) -> None:
        trail, street = self.routes()
        ctx = self.road_tires()
        assert not refine.busier_than(street, trail, ctx)
        # So the trail's snow is not waived against it, and its way round is a way round.
        assert refine.snow_waived_m(trail, street, ctx) == 0.0
        assert refine.ice_way_ok(street, trail, ctx)
        assert refine.snow_buys_busier(street, trail, trail.rated_exposure_m, ctx)
        assert not refine.ice_busier(street, trail, trail.rated_exposure_m, ctx)
        # LTS 4 is not bought metre for metre: 4 km of it is 8 km of exposure.
        arterial = dataclasses.replace(analysis("a", "4" * 40, events=[]), ice_m=0.0)
        assert refine.busier_than(arterial, trail, ctx)
        assert refine.ice_busier(arterial, trail, trail.rated_exposure_m, ctx)

    def test_a_street_a_little_busier_waives_a_little_of_the_trails_snow(self) -> None:
        # The review of PR #1655: 100 m more LTS 3 than the 4 km of snowed trail put the
        # street past the tolerance, and all 1,600 m of the trail's snow was waived.
        trail, _street = self.routes()
        longer = dataclasses.replace(analysis("s", "3" * 41, events=[]), ice_m=0.0, snow_m=0.0)
        ctx = self.road_tires()
        assert refine.busier_than(longer, trail, ctx)
        assert refine.snow_waived_m(trail, longer, ctx) == pytest.approx(100.0)
        assert refine.ice_way_ok(longer, trail, ctx)
        # A calm type reads no snowed trail as exposure: the whole of it is waived, as before.
        calm = context()
        calm.ice = 1.0
        assert refine.snow_waived_m(trail, longer, calm) == 1600.0

    def test_a_calm_type_still_reads_the_street_as_busier(self) -> None:
        trail, street = self.routes()
        ctx = context()
        ctx.ice = 1.0
        assert refine.busier_than(street, trail, ctx)
        assert refine.snow_waived_m(trail, street, ctx) == 1600.0
        assert refine.ice_busier(street, trail, trail.rated_exposure_m, ctx)
        # Nor on a dry plan or on Mountain Bike, whatever the ride's figure.
        for ice, snow in ((0.0, True), (1.0, False)):
            ctx = self.road_tires()
            ctx.ice, ctx.snow = ice, snow
            assert refine.snow_path_exposure_m(trail, ctx) == 0.0
            assert refine.snow_exposure_m(trail, ctx) == 0.0

    def test_an_ice_round_takes_the_street_round_a_snowed_trail_on_road_tires_only(
        self, monkeypatch
    ) -> None:
        from dataclasses import replace

        from routemaker import ice_spots

        run = ice_spots.Spot(ice_spots.TRAIL, 500.0, 1500.0)
        for ride, kept_shape in ((presets.ROAD_BIKE, "s"), ("default", "t")):
            trail, street = self.routes()
            trail = replace(trail, ice_found=[run])
            # The street scores better with the snow counted (1,600 m of it at the quiet cost).
            street = replace(street, cost_s=trail.score(context()) - 2500.0)
            World(monkeypatch, {"t": trail, "s": street}, [trip_of("s", 4.0)])
            ctx = self.road_tires(ride)
            _best, trip = refine._ice_rounds(
                trip_of("t", 4.0), trail, trail.rated_exposure_m, routing.clock() + 30, ctx, {},
                rounds=1,
            )  # fmt: skip
            assert trip["legs"][0]["shape"] == kept_shape, ride


class TestTheTrailTwinOfThePavedAsk:
    """Road Bike 1 of the same panel: one exclusion point at the middle of a 17.8 km trail run
    cannot move it. A narrow-tire ride with an off-street trail run under snow of
    ICE_PAVED_RUN_M or more asks once with points along the run excluded (`_ice_trail`)."""

    def plan(self, monkeypatch, street, ride=presets.ROAD_BIKE, run_m=3000.0):
        from dataclasses import replace

        from routemaker import ice_spots

        run = ice_spots.Spot(ice_spots.TRAIL, 500.0, 500.0 + run_m)
        trail = replace(
            analysis("o", events=[]), ice_found=[run], ice_m=1400.0, snow_m=1400.0,
            snow_path_m=run_m,
        )  # fmt: skip
        world = World(monkeypatch, {"o": trail, "s": street}, [trip_of("s", 4.2)])
        ctx = context()
        ctx.ice = 1.0
        ctx.snow_scale = presets.snow_scale(ride)
        ctx.snow_path_exposure = presets.snow_path_exposure(ride)
        info: dict = {}
        best, trip = refine._ice_rounds(
            trip_of("o", 4.0), trail, trail.rated_exposure_m, routing.clock() + 30, ctx, info,
            rounds=0,
        )  # fmt: skip
        return world, ctx, trail, trip, info

    def street(self, cost_s=1000.0):
        # 200 m longer, 3 km of it LTS 3.
        return dataclasses.replace(
            analysis("s", "1" * 12 + "3" * 30, cost_s=cost_s, events=[]), ice_m=0.0
        )

    def test_asked_once_along_the_run_and_taken_with_both_routes_figures(self, monkeypatch) -> None:
        world, ctx, trail, trip, info = self.plan(monkeypatch, self.street())
        assert trip["legs"][0]["shape"] == "s" and len(world.requests) == 1
        points = world.excluded(0)
        # Along the run only (500 to 3,500 m), clear of the ends, and kept for later rounds.
        on_run = [(m[1], m[2]) for m in refine._marks(trail) if 500.0 <= m[0] <= 3500.0]
        assert len(points) > 20 and set(points) <= set(on_run)
        assert ctx.kept_excludes == points
        said = info["snow_trail_round"]
        assert (said["asked"], said["taken"], said["refused"]) == (True, True, None)
        assert said["points"] == len(points)
        assert said["kept"]["snow_path_m"] == 3000 and said["candidate"]["snow_path_m"] == 0
        assert said["kept"]["exposure_m"] == 0 and said["candidate"]["exposure_m"] == 3000
        assert said["candidate"]["length_m"] == 4200 and "ice_s" in said["candidate"]

    def test_a_way_round_that_scores_worse_keeps_the_trail_and_says_so(self, monkeypatch) -> None:
        _world, ctx, _trail, trip, info = self.plan(monkeypatch, self.street(cost_s=9000.0))
        assert trip["legs"][0]["shape"] == "o" and ctx.kept_excludes == []
        said = info["snow_trail_round"]
        assert said["refused"] == "score" and said["candidate"]["exposure_m"] == 3000

    def test_not_asked_on_a_calm_type_nor_for_a_short_run(self, monkeypatch) -> None:
        for ride, run_m in (("default", 3000.0), (presets.ROAD_BIKE, 1500.0)):
            world, _ctx, _trail, trip, info = self.plan(monkeypatch, self.street(), ride, run_m)
            assert trip["legs"][0]["shape"] == "o" and world.requests == [] and not info

    def test_out_of_time_it_asks_nothing(self, monkeypatch) -> None:
        from dataclasses import replace

        from routemaker import ice_spots

        run = ice_spots.Spot(ice_spots.TRAIL, 500.0, 3500.0)
        trail = replace(analysis("o", events=[]), ice_found=[run], snow_path_m=3000.0)
        world = World(monkeypatch, {"o": trail}, [])
        ctx = context()
        ctx.ice, ctx.snow_path_exposure = 1.0, 1.0
        info: dict = {}
        refine._ice_trail(trip_of("o", 4.0), trail, 0.0, routing.clock() + 1, ctx, info)
        assert world.requests == [] and info["snow_trail_round"]["refused"] == "time"


class TestTheSnowRoundSaysItsFigures:
    """Gravel 2.4 of the same panel: three of four snow rounds were refused as "ice" with no
    figures, on 14.3 mi of snowed towpath. The round gives both routes' figures and says
    `same_route` where the paved-leaning ask answered with the plan's own line."""

    def plan(self, monkeypatch, answer, reads):
        from dataclasses import replace

        from routemaker import ice_spots

        run = ice_spots.Spot(ice_spots.UNPAVED, 500.0, 3000.0)
        towpath = replace(
            analysis("o", events=[]), ice_found=[run], ice_m=2500.0, snow_m=2500.0,
            snow_unpaved_m=2500.0, unpaved_m=2500.0,
        )  # fmt: skip
        world = World(monkeypatch, {"o": towpath, **reads}, [answer])
        read: list = []
        seen = refine.analyse
        monkeypatch.setattr(
            refine, "analyse", lambda trip, ctx, deadline: read.append(trip) or seen(trip, ctx, 0)
        )
        ctx = context()
        ctx.ice = 1.0
        info: dict = {}
        _best, trip = refine._ice_rounds(
            trip_of("o", 4.0), towpath, towpath.rated_exposure_m, routing.clock() + 30, ctx,
            info, rounds=0,
        )  # fmt: skip
        return world, trip, info["snow_round"], read

    def test_the_plans_own_line_again_is_same_route_and_is_not_read(self, monkeypatch) -> None:
        _world, trip, said, read = self.plan(monkeypatch, trip_of("o", 4.0), {})
        assert trip["legs"][0]["shape"] == "o" and read == []
        assert (said["asked"], said["taken"], said["refused"]) == (True, False, "same_route")
        assert said["kept"]["unpaved_m"] == 2500 and "candidate" not in said

    def test_a_refusal_for_the_ice_gives_both_routes_figures(self, monkeypatch) -> None:
        from dataclasses import replace

        # Another line with as much dirt and no lower ice price.
        other = replace(
            analysis("p", "1" * 42, events=[]), ice_m=2600.0, snow_m=2600.0,
            snow_unpaved_m=2600.0, unpaved_m=2600.0,
        )  # fmt: skip
        _world, trip, said, _read = self.plan(monkeypatch, trip_of("p", 4.2), {"p": other})
        assert trip["legs"][0]["shape"] == "o" and said["refused"] == "ice"
        assert said["kept"]["length_m"] == 4000 and said["candidate"]["length_m"] == 4200
        assert said["candidate"]["unpaved_m"] == 2600
        assert said["candidate"]["ice_s"] > said["kept"]["ice_s"] > 0


class TestSnowInTheLevelRoundsGuard:
    """Trailmaxxing 2 and Group Ride 1 of the same panel: the fit round's paved way round 899 m
    of snowed towpath, 355 m shorter, was refused "searched" for reading 214 m busier
    (exposure 905.3 against 691.3), by a guard with no snow term; Group Ride's keeps read a
    snowed path at LTS 1, so any road was busier."""

    def test_a_way_round_snowed_dirt_is_busier_only_past_what_its_snow_pays_for(self) -> None:
        from dataclasses import replace

        towpath = replace(
            analysis("t", "1" * 33 + "3" * 7), snow_m=1600.0, snow_unpaved_m=1600.0, ice_m=1600.0
        )
        paved = analysis("p", "1" * 31 + "3" * 9)
        ctx = context()
        assert refine.level_round_refusal(paved, towpath, ctx) == "busier"
        ctx.ice = 2.0
        assert refine.level_round_refusal(paved, towpath, ctx) is None
        assert refine.level_round_kept(paved, towpath, ctx)
        # A price, not a waiver: 2 km more LTS 3 than the dirt's 1,600 m of snow is busier.
        far = analysis("f", "1" * 13 + "3" * 27)
        assert refine.level_round_refusal(far, towpath, ctx) == "busier"
        # Mountain Bike pays no snow price, here either.
        ctx.snow = False
        assert refine.level_round_refusal(paved, towpath, ctx) == "busier"

    def test_group_rides_keeps_read_a_snowed_path_at_lts3_once(self) -> None:
        from dataclasses import replace

        path = replace(analysis("t"), snow_m=800.0, snow_path_m=4000.0, ice_m=800.0)
        road = analysis("r", "3" * 40)
        calm = context()
        calm.ice = 1.0
        assert refine.level_round_refusal(road, path, calm) == "busier"
        group = context()
        group.ice, group.snow_path_exposure = 1.0, presets.snow_path_exposure("group-ride")
        assert refine.level_round_refusal(road, path, group) is None
        # Where the round already reads the path at LTS 3 the larger reading counts, not
        # both: 4.2 km of road is busier than 4 km of path read once, with its tolerance.
        longer = analysis("l", "3" * 42)
        assert refine.level_round_refusal(longer, path, group, 0.0, 4000.0) == "busier"
        assert refine.level_round_refusal(road, path, group, 0.0, 4000.0) is None


class TestDirtAddedOnASnowPlanMustPayForItsSnow:
    """Default 2 of the same panel: Bethesda to Georgetown at "expected" left the paved trail
    for 860 m of dirt towpath by a flight of steps to skip one red junction. The calm search's
    own candidates had no test on added dirt; now its snow must be paid for by the exposure
    it removes, metre for metre (`snow_dirt_unpaid`)."""

    def routes(self, snow_m):
        from dataclasses import replace

        paved = analysis("p", "1" * 30 + "3" * 10)
        dirt = replace(
            analysis("d", "1" * 40), unpaved_m=860.0, snow_m=snow_m, snow_unpaved_m=snow_m,
            ice_m=snow_m,
        )  # fmt: skip
        return paved, dirt

    def test_dirt_whose_snow_costs_more_than_the_exposure_it_removes_is_not_taken(self) -> None:
        for maxcalm in (False, True):
            ctx = context(maxcalm=maxcalm)
            ctx.ice = 2.0
            # 1,000 m of LTS 3 removed: 1,690 m of dirt snow is not paid for, 845 m is.
            paved, dirt = self.routes(1690.0)
            assert refine.snow_dirt_unpaid(dirt, paved, ctx)
            assert not refine.better(dirt, paved, ctx)
            paved, dirt = self.routes(845.0)
            assert not refine.snow_dirt_unpaid(dirt, paved, ctx)

    def test_the_metres_a_short_cut_saves_count_with_the_exposure_it_removes(self) -> None:
        # The review of PR #1655: a price, so a short cut whose miles pay for its dirt's snow
        # is not held; one that saves less than the snow costs still is.
        ctx = context()
        ctx.ice = 2.0
        paved, dirt = self.routes(1690.0)
        assert refine.snow_dirt_unpaid(dirt, paved, ctx)
        short_cut = dataclasses.replace(dirt, length_m=paved.length_m - 700.0)
        assert not refine.snow_dirt_unpaid(short_cut, paved, ctx)
        assert refine.snow_dirt_unpaid(
            dataclasses.replace(dirt, length_m=paved.length_m - 600.0), paved, ctx
        )
        # A longer way to the dirt earns nothing for its length.
        assert refine.snow_dirt_unpaid(
            dataclasses.replace(dirt, length_m=paved.length_m + 700.0), paved, ctx
        )

    def test_an_alternative_held_for_its_snowed_dirt_says_so_with_both_routes_figures(
        self, monkeypatch
    ) -> None:
        """r8 panel 2026-12-11, Gravel 1: Georgetown to Great Falls on "likely" left the towpath
        for the router's own paved line; the towpath alternative was held for its snowed dirt
        and the answer said only `alternates.taken: false`."""
        paved, dirt = self.routes(1690.0)
        for snow in (True, False):
            World(
                monkeypatch,
                {"p": paved, "d": dirt},
                [routing.RouterRefused(400, 442, "no path")] * 12,
            )
            ctx = context()
            ctx.ice, ctx.snow, ctx.rank_alternates = 2.0, snow, True
            ctx.request["locations"] = ctx.request["locations"] * 2
            ctx.router_trips = [trip_of("p", 4.0), trip_of("d", 4.0)]
            kept, info = refine.refine(trip_of("p", 4.0), ctx)
            said = info["alternates"]
            if not snow:
                # Mountain Bike pays no snow price: nothing is held for it, nothing said.
                assert "refused" not in said
                continue
            assert kept["legs"][0]["shape"] == "p"
            assert (said["ranked"], said["taken"]) == (1, False)
            (refused,) = said["refused"]
            assert refused["why"] == "snow_dirt"
            assert refused["kept"] == refine.snow_figures(paved, ctx)
            assert refused["candidate"] == refine.snow_figures(dirt, ctx)
            assert (refused["kept"]["unpaved_m"], refused["candidate"]["unpaved_m"]) == (0, 860)

    def test_only_with_snow_priced_and_only_for_dirt_added(self) -> None:
        paved, dirt = self.routes(1690.0)
        ctx = context()
        assert not refine.snow_dirt_unpaid(dirt, paved, ctx)  # a dry plan
        ctx.ice, ctx.snow = 2.0, False
        assert not refine.snow_dirt_unpaid(dirt, paved, ctx)  # Mountain Bike
        ctx.snow = True
        # Leaving the dirt is never held, nor a trace's wobble of it.
        assert not refine.snow_dirt_unpaid(paved, dirt, ctx)
        wobble = dataclasses.replace(dirt, unpaved_m=refine.ICE_UNPAVED_SLACK_M)
        assert not refine.snow_dirt_unpaid(wobble, paved, ctx)


class TestASnowRunNearAnEndIsStillAskedAbout:
    """Trailmaxxing 2 of the same panel: a 600 m towpath run centred 470 m from the end was
    never a target (its middle inside ENDPOINT_CLEARANCE_M), though part of it lay clear."""

    def test_the_point_nearest_its_middle_that_is_clear_of_the_ends(self) -> None:
        from dataclasses import replace

        from routemaker import ice_spots

        ctx = context()
        ctx.ice = 2.0
        run = ice_spots.Spot(ice_spots.UNPAVED, 3230.0, 3830.0)
        read = replace(analysis("t"), ice_found=[run])
        found = refine.ice_targets(read, ctx)
        assert len(found) == 1
        along = next(m[0] for m in refine._marks(read) if (m[1], m[2]) == found[0].point)
        assert 3230.0 <= along <= 4000.0 - refine.ENDPOINT_CLEARANCE_M + 50.0
        # A run wholly inside the clearance is still left: the router must arrive.
        short = replace(read, ice_found=[ice_spots.Spot(ice_spots.UNPAVED, 3550.0, 3990.0)])
        assert refine.ice_targets(short, ctx) == []
        # A descent or a bridge near an end is not moved onto another stretch.
        bridge = replace(read, ice_found=[ice_spots.Spot(ice_spots.BRIDGE, 3300.0, 3900.0)])
        assert refine.ice_targets(bridge, ctx) == []


def timed_event(m: float, untimed_ft: float, factor: float, control=Control.SIGNAL) -> Event:
    """A junction whose cost is its hour-free cost times the ride time's `factor`."""
    return dataclasses.replace(
        event(m, untimed_ft * factor),
        control=control,
        untimed_ft=untimed_ft,
        time_factor=factor,
        time_band="weekday_rush",
    )


class TestTheWorthRuleAtEveryPosition:
    """The 2026-12-10 route review (calm 1 and 2, gentle 5): at 80 and below `worth_it`
    answered yes to any distance, so crossing avoidance took a longer route on its score
    alone. Now a metre added must save a metre of LTS 3 there (`worth_ratio` 1), a red
    junction's cost counting at the LTS 4 weight, and a longer route with more of both stress
    figures is never taken."""

    def test_at_80_and_below_a_metre_added_must_save_a_metre_of_lts3(self) -> None:
        ctx = context(rate=presets.calm_rate_for(80))
        assert ctx.rate == 0 and refine.worth_ratio(ctx) == 1.0
        busy = analysis("b", "3" * 5 + "1" * 35)
        # 500 m of LTS 3 saved buys 500 m, not 600 m.
        assert refine.worth_it(busy, analysis("c", "1" * 45), ctx)
        assert not refine.worth_it(busy, analysis("d", "1" * 46), ctx)

    def test_a_longer_route_that_scores_better_is_not_taken_for_nothing(self) -> None:
        """Clarendon to Long Bridge Park at 80: 1.19 mi more, with more LTS 3."""
        ctx = context()
        first = analysis("f", "3" + "1" * 39)
        longer = analysis("l", "33" + "1" * 57, cost_s=first.cost_s - 600.0)
        assert longer.score(ctx) < first.score(ctx) - refine.IMPROVEMENT_EPS_S
        assert not refine.better(longer, first, ctx)
        # A shorter route that scores better still is.
        shorter = analysis("s", "3" + "1" * 30, cost_s=first.cost_s - 600.0)
        assert refine.better(shorter, first, ctx)

    def test_a_red_crossing_still_buys_the_owners_ten_minutes_and_no_more(self) -> None:
        """2026-10-23: "a rider would rather ride 10 minutes more". A 4,500 ft red counts
        twice its 1,372 m: 2.7 km at Default, about nine minutes' riding."""
        ctx = context()
        red = analysis("r", events=[event(1500.0, 4500.0)])
        cost_m = 4500.0 / model.FEET_PER_METRE
        within = analysis("w", "1" * 66, events=[])
        past = analysis("p", "1" * 69, events=[])
        assert 2 * cost_m == pytest.approx(2743.2)
        assert refine.worth_it(red, within, ctx)
        assert not refine.worth_it(red, past, ctx)
        within.cost_s = past.cost_s = red.cost_s
        assert refine.better(within, red, ctx)
        assert not refine.better(past, red, ctx), "the score alone would take it"

    def test_more_of_both_stress_figures_is_never_worth_being_longer(self) -> None:
        for ctx in (context(), context(rate=3.0), context(maxcalm=True)):
            first = analysis("f", "4" + "3" + "1" * 38)
            both = analysis("b", "44" + "33" + "1" * 37)
            assert refine.busier_both(both, first)
            assert not refine.worth_it(first, both, ctx)
        # Less effort, so charged no distance: still refused (the hole the charge left).
        ctx = context()
        first.hill_m = 5000.0
        assert refine.charged_m(both, ctx) < refine.charged_m(first, ctx)
        assert not refine.worth_it(first, both, ctx)

    def test_more_lts3_for_a_red_crossing_fewer_is_not_more_of_both(self) -> None:
        """The Kensington way round: more LTS 3, no red junction."""
        first = analysis("f", "1" * 40, events=[event(1500.0, 4500.0)])
        round_it = analysis("r", "333" + "1" * 42, events=[])
        assert not refine.busier_both(round_it, first)
        assert refine.worth_it(first, round_it, context())

    def test_a_long_plans_legs_keep_the_rule_off(self) -> None:
        ctx = context()
        ctx.worth_rule = False
        assert refine.worth_it(analysis("a"), analysis("b", "1" * 400), ctx)


class TestRedForTheHourAlone:
    """The detour budget is keyed to the junction's own stress (calm 2 and 3, 2026-12-10):
    a junction red only for rush hour's x1.25 is read as orange by every avoidance pass, at
    the cost it has at that hour."""

    def rush_red(self) -> Event:
        # A signalised left rated LTS 3.5: 2,800 ft, 3,500 ft at rush hour.
        return timed_event(1500.0, 2800.0, 1.25)

    def test_it_is_read_as_orange_at_its_rush_hour_cost(self) -> None:
        red = self.rush_red()
        assert red.severity == model.RED
        assert refine.avoidance_severity(red) == model.ORANGE
        read = analysis("r", events=[red])
        assert refine.red_count(read) == 0 and read.red_m == 0.0
        assert read.orange_m == pytest.approx(3500.0 / model.FEET_PER_METRE)
        assert refine.top_by_leg(read) == [0.0]

    def test_it_is_not_worth_ten_minutes(self) -> None:
        ctx = context()
        none = analysis("n", events=[])
        read = analysis("r", events=[self.rush_red()])
        own = ctx.quiet_cost * model.penalty_m([self.rush_red()])
        assert read.score(ctx) - none.score(ctx) == pytest.approx(own)

    def test_it_buys_its_own_cost_in_distance_not_twice_it(self) -> None:
        """Deanwood to Stadium-Armory at 80, rush hour: 1,864 m more to skip it."""
        ctx = context()
        read = analysis("r", events=[self.rush_red()])
        assert refine.worth_it(read, analysis("a", "1" * 50, events=[]), ctx)
        assert not refine.worth_it(read, analysis("b", "1" * 58, events=[]), ctx)

    def test_the_lts4_hold_trades_no_lts4_for_it(self) -> None:
        """Trailmaxxing, same trip: 226 m of LTS 4 sidewalk taken to drop it."""
        ctx = averse_context(maxcalm=True)
        first = analysis("f", events=[self.rush_red()])
        sidewalk = analysis("s", "44" + "1" * 60, events=[])
        assert refine.more_lts4(sidewalk, refine.top_by_leg(first), ctx)
        # For a junction red at any hour the trade stands (OWNER-DECISIONS 259).
        hard = analysis("h", events=[timed_event(1500.0, 4000.0, 1.25)])
        assert not refine.more_lts4(sidewalk, refine.top_by_leg(hard), ctx)

    def test_a_gap_wait_at_rush_hour_stays_red(self) -> None:
        """The owner's "essentially impassable" (2026-10-23): x2 and the ten-minute floor."""
        gap = timed_event(1500.0, 2000.0, model.UNSIGNALISED_RUSH_FACTOR, Control.STOP)
        assert refine.avoidance_severity(gap) == model.RED
        assert refine.red_count(analysis("g", events=[gap])) == 1

    def test_a_capped_trail_crossing_red_at_any_hour_still_counts(self) -> None:
        capped = dataclasses.replace(
            timed_event(1500.0, 4000.0, 1.25), severity=model.ORANGE, max_severity=model.ORANGE
        )
        assert refine.avoidance_severity(capped) == model.RED


class TestRoadsideTrackTiming:
    """A roadside cycle track's junctions take the road beside's priority through `analyse`
    (the owner, 2026-12-12), read once a way, and with no `/locate` without events (the review
    of #1686)."""

    WAY = 77

    @pytest.fixture
    def track(self, monkeypatch):
        from core import beside_roads
        from routemaker.trace_junctions import RawJunction

        # A cycle track ridden east beside a primary road, a residential side street crossing
        # it at 100 m.
        pieces = [
            routing.Piece(
                self.WAY,
                BASE[0] + i * 1e-3,
                BASE[1],
                100.0,
                use="cycleway",
                heading_in=90.0,
                heading_out=90.0,
            )
            for i in range(3)
        ]
        crossing = RawJunction(
            m=100.0,
            lon=BASE[0] + 1e-3,
            lat=BASE[1],
            in_edge_id=None,
            in_way=self.WAY,
            out_way=self.WAY,
            movement=Movement.STRAIGHT,
            in_use="cycleway",
            out_use="cycleway",
            others=(("road", False), ("road", False)),
            other_classes=("residential", "residential"),
            in_heading=90.0,
            other_headings=(0.0, 180.0),
        )
        roadside = type("Roadside", (tuple,), {"roadside": True, "sidewalk": False})

        def reading(trace, shape, marks=False, own=None):
            return trace_junctions.EdgeReading((100.0, 100.0, 100.0), ((0, crossing),), ())

        monkeypatch.setattr(routing, "_trace", lambda *a, **k: {"shape": "x"})
        monkeypatch.setattr(routing, "pieces_of_trace", lambda trace, shape=None: pieces)
        monkeypatch.setattr(
            routing, "decode_polyline6", lambda s: [BASE, (BASE[0] + 3e-3, BASE[1])]
        )
        monkeypatch.setattr(
            routing,
            "classify",
            lambda p, when, roadway_only=False: [roadside(("1", "path"))] * len(p),
        )
        monkeypatch.setattr(refine.trace_junctions, "read_edges", reading)
        monkeypatch.setattr(refine, "events_of_raws", lambda raws, ctx, deadline: [])
        asked: list = []

        def locate(spots, timeout_s):
            asked.append(timeout_s)
            road = [(BASE[0] - 0.01, BASE[1] + 1e-4), (BASE[0] + 0.01, BASE[1] + 1e-4)]
            return [
                [
                    {
                        "correlated_lon": lon,
                        "correlated_lat": BASE[1] + 1e-4,
                        "distance": 11.0,
                        "edge": {"classification": {"classification": "primary"}},
                        "edge_info": {"way_id": 5, "shape": dedodge.encode_polyline6(road)},
                    }
                ]
                for lon, _lat in spots
            ]

        monkeypatch.setattr(beside_roads, "_locate", locate)
        return asked

    @staticmethod
    def trip(shape="x"):
        return {"legs": [{"shape": shape}], "summary": {"length": 0.3, "time": 60.0, "cost": 1.0}}

    def test_the_tracks_side_street_costs_what_it_costs_on_the_road(self, track) -> None:
        ctx = context()
        # Without events nothing is asked, and the track gives way as before.
        before = refine.analyse(self.trip(), ctx, ctx.deadline, with_events=False)
        assert track == []
        assert before.junction_delay_s > 0
        # With them, the road beside is read once, within the candidate's own deadline.
        read = refine.analyse(self.trip(), ctx, ctx.deadline)
        assert len(track) == 1 and track[0] <= ctx.deadline.per_call_s
        # Along a primary road a residential side street costs nothing.
        assert read.junction_delay_s == 0
        # Another candidate over the same way (another shape): not asked again, and now read
        # alike without events too.
        again = refine.analyse(self.trip("y"), ctx, ctx.deadline)
        quick = refine.analyse(self.trip("z"), ctx, ctx.deadline, with_events=False)
        assert again.junction_delay_s == quick.junction_delay_s == 0
        assert len(track) == 1


class TestCorridorFirst:
    """The later look on a long trip asks for it through a few calm corridors through its
    middle and searches the calmest (`refine.corridor_first`; Stephen, 2026-12-22), at the
    lowest priority: "longer trips get lower priority during busy times"."""

    VIAS = [(-76.8, 38.95), (-76.8, 38.85), (-76.8, 38.80)]

    def world(self, monkeypatch, reads: dict, corridors=None) -> list:
        asked: list = []
        monkeypatch.setattr(refine, "analyse", lambda trip, ctx, deadline, **kw: reads["o"])
        monkeypatch.setattr(routing, "decode_polyline6", lambda shape: [])
        monkeypatch.setattr(trailseek, "midline_segments", lambda *a, **kw: trailseek.MidLines([]))
        monkeypatch.setattr(refine.ratelimit, "memory_tight", lambda: False)
        found = [
            trailseek.MidCorridor(via, 0.0, 20_000.0 - i)
            for i, via in enumerate(corridors if corridors is not None else self.VIAS)
        ]
        monkeypatch.setattr(trailseek, "midline_corridors", lambda *a, **kw: found)

        def through(vias, stop_at, ctx, excludes, leg, with_events=True):
            name = f"c{self.VIAS.index(tuple(vias[0]))}"
            asked.append(name)
            answer = reads.get(name)
            if answer is None or answer == "time":
                return answer, None
            return answer, trip_of(name, answer.length_m / 1000)

        monkeypatch.setattr(refine, "_through", through)
        return asked

    def test_the_calmest_corridor_is_kept(self, monkeypatch) -> None:
        reads = {
            "o": analysis("o", "1" * 10 + "3" * 20 + "1" * 10),
            "c0": analysis("c0", "1" * 30 + "3" * 10 + "1" * 2),
            "c1": analysis("c1", "1" * 41),
            "c2": analysis("c2", "3" * 40),
        }
        asked = self.world(monkeypatch, reads)
        kept, info = refine.corridor_first(trip_of("o", 4.0), context(rate=10.0))
        assert asked == ["c0", "c1", "c2"]
        assert kept["legs"][0]["shape"] == "c1"
        assert info["asked"] == 3 and info["corridors"] == 3

    def test_none_calmer_keeps_the_routers_own(self, monkeypatch) -> None:
        reads = {"o": analysis("o", "1" * 40), "c0": analysis("c0", "1" * 30 + "3" * 10)}
        self.world(monkeypatch, reads, corridors=self.VIAS[:1])
        kept, info = refine.corridor_first(trip_of("o", 4.0), context(rate=10.0))
        assert kept["legs"][0]["shape"] == "o" and info["chosen"] is None

    def test_a_corridor_too_long_for_the_guard_is_never_kept(self, monkeypatch) -> None:
        reads = {
            "o": analysis("o", "3" * 40),
            "c0": analysis("c0", "1" * 80),
        }
        self.world(monkeypatch, reads, corridors=self.VIAS[:1])
        ctx = context(rate=10.0)
        ctx.over_direct = lambda length_m, read=None: length_m > 6_000
        kept, _info = refine.corridor_first(trip_of("o", 4.0), ctx)
        assert kept["legs"][0]["shape"] == "o"

    def test_another_plan_wanting_the_router_stops_the_asks_and_keeps_the_best_so_far(
        self, monkeypatch
    ) -> None:
        reads = {
            "o": analysis("o", "3" * 40),
            "c0": analysis("c0", "1" * 40),
            "c1": analysis("c1", "1" * 39),
        }
        asked = self.world(monkeypatch, reads)
        busy = iter([False, False, True])
        kept, info = refine.corridor_first(
            trip_of("o", 4.0), context(rate=10.0), busy=lambda: next(busy)
        )
        assert asked == ["c0"] and info["limited"] == "busy"
        assert kept["legs"][0]["shape"] == "c0"

    def test_tight_memory_or_another_corridor_read_in_the_worker_asks_for_none(
        self, monkeypatch
    ) -> None:
        asked = self.world(monkeypatch, {"o": analysis("o", "3" * 40)})
        monkeypatch.setattr(refine.ratelimit, "memory_tight", lambda: True)
        kept, info = refine.corridor_first(trip_of("o", 4.0), context(rate=10.0))
        assert asked == [] and info["limited"] == "memory" and kept["legs"][0]["shape"] == "o"
        monkeypatch.setattr(refine.ratelimit, "memory_tight", lambda: False)
        with refine._corridor_read:
            _kept, info = refine.corridor_first(trip_of("o", 4.0), context(rate=10.0))
        assert asked == [] and info["limited"] == "corridor_read"
        # Given back after a read that failed too.
        monkeypatch.setattr(trailseek, "midline_segments", lambda *a, **kw: 1 / 0)
        _kept, info = refine.corridor_first(trip_of("o", 4.0), context(rate=10.0))
        assert info["limited"] == "table" and not refine._corridor_read.locked()

    def test_how_many_each_rule_removed_is_logged(self, monkeypatch, caplog) -> None:
        self.world(monkeypatch, {"o": analysis("o", "3" * 40)}, corridors=[])
        monkeypatch.setattr(
            trailseek, "midline_corridors", lambda *a, stats=None, **kw: stats.update(short=4) or []
        )
        with caplog.at_level("INFO", logger="core.refine"):
            refine.corridor_first(trip_of("o", 4.0), context(rate=10.0))
        logged = [r.getMessage() for r in caplog.records if "corridor filters" in r.getMessage()]
        assert logged == ["corridor filters: {'ways': 0, 'capped': False, 'short': 4}"]

    def test_a_busy_router_asks_for_no_corridor_at_all(self, monkeypatch) -> None:
        asked = self.world(monkeypatch, {"o": analysis("o", "3" * 40)})
        kept, info = refine.corridor_first(trip_of("o", 4.0), context(rate=10.0), busy=lambda: True)
        assert asked == [] and kept["legs"][0]["shape"] == "o" and info["limited"] == "busy"

    def test_the_corridors_take_only_their_share_of_the_time(self, monkeypatch) -> None:
        reads = {"o": analysis("o", "3" * 40), "c0": "time"}
        asked = self.world(monkeypatch, reads)
        stops: list = []
        found = trailseek.midline_corridors()
        monkeypatch.setattr(
            trailseek,
            "midline_corridors",
            lambda *a, stop_at=None, **kw: stops.append(stop_at) or found,
        )
        ctx = context(rate=10.0)
        left = ctx.deadline.at - routing.clock()
        _kept, info = refine.corridor_first(trip_of("o", 4.0), ctx)
        assert stops[0] - routing.clock() == pytest.approx(left * refine.CORRIDOR_SHARE, abs=1.0)
        # A corridor the router ran out of time on ends the asks.
        assert asked == ["c0"] and info["limited"] == "time"

    def test_the_other_workable_corridors_are_kept_to_show_beside_the_route(
        self, monkeypatch
    ) -> None:
        # Stephen, 2026-12-22: "Possibly show the different corridors if they exist".
        reads = {
            "o": analysis("o", "1" * 10 + "3" * 20 + "1" * 10),
            "c0": analysis("c0", "1" * 30 + "3" * 10 + "1" * 2),
            "c1": analysis("c1", "1" * 41),
            "c2": analysis("c2", "3" * 40),
        }
        self.world(monkeypatch, reads)
        ctx = context(rate=10.0)
        kept, _info = refine.corridor_first(trip_of("o", 4.0), ctx)
        # c2 is busier than the router's own: never shown.
        assert [t["legs"][0]["shape"] for t, _c in ctx.corridors] == ["c0", "c1"]
        others = refine.other_corridors(kept, ctx)
        assert [(t["legs"][0]["shape"], name) for t, name in others] == [("c0", None)]

    def test_a_corridor_the_route_found_rides_through_the_middle_is_not_shown_again(
        self, monkeypatch
    ) -> None:
        ctx = context(rate=10.0)
        ctx.points = [[-77.0, 38.80], [-77.0, 39.40]]
        lanes = {"east": [(-76.9, 38.80), (-76.9, 39.40)], "west": [(-77.1, 38.80), (-77.1, 39.40)]}
        monkeypatch.setattr(routing, "decode_polyline6", lambda shape: lanes.get(shape, []))
        plane = trailseek.Plane(ctx.points[0], ctx.points[-1])
        east = plane.across(*plane.xy(-76.9, 39.1))
        west = plane.across(*plane.xy(-77.1, 39.1))
        ctx.corridors = [
            (trip_of("east", 70.0), trailseek.MidCorridor((-76.9, 39.1), east, 30_000.0)),
            (trip_of("west", 70.0), trailseek.MidCorridor((-77.1, 39.1), west, 30_000.0)),
        ]
        searched = trip_of("east", 69.0)  # the search's own route, through the east corridor
        assert [t["legs"][0]["shape"] for t, _n in refine.other_corridors(searched, ctx)] == [
            "west"
        ]

    def test_a_corridor_is_named_for_the_way_at_its_through_point(self, monkeypatch) -> None:
        line = [(-77.0, 38.8), (-77.0, 38.9), (-77.0, 39.0), (-77.0, 39.1)]
        monkeypatch.setattr(routing, "decode_polyline6", lambda shape: line)
        trip = {
            "legs": [
                {
                    "shape": "x",
                    "maneuvers": [
                        {"begin_shape_index": 0, "end_shape_index": 1, "street_names": ["K St"]},
                        {
                            "begin_shape_index": 1,
                            "end_shape_index": 3,
                            "street_names": ["Capital Crescent Trail"],
                        },
                    ],
                }
            ]
        }
        assert refine.corridor_name(trip, (-77.01, 39.0)) == "Capital Crescent Trail"
        trip["legs"][0]["maneuvers"][1]["street_names"] = []
        assert refine.corridor_name(trip, (-77.01, 39.0)) is None


class TestOtherTurns:
    """The bad turn alone closed, not its junction (`refine._other_turns`): Vineland to
    Millville, 2026-12-29, went 2.5 miles round a left it could have made at the next light."""

    LEAVE = (BASE[0] + 0.02, BASE[1] - 1e-4)

    def refined(self, monkeypatch, near_m: int):
        """The first route, 4 km with a bad left; the way round, 5 km; the next light."""
        left = dataclasses.replace(event(2000.0, 9000.0), leave=self.LEAVE)
        orange = dataclasses.replace(event(2500.0, 5000.0), approach=None)
        shapes = {
            "o": analysis("o", "1" * 40, cost_s=4000.0, events=[left]),
            "far": analysis("far", "1" * 50, cost_s=4000.0, events=[orange], shift=300),
            "near": analysis("near", "1" * (near_m // 100), cost_s=2000.0, events=[], shift=600),
        }
        world = World(monkeypatch, shapes, [trip_of("far", 5.0), trip_of("near", near_m / 1000)])
        ctx = context()
        kept, info = refine.refine(trip_of("o", 4.0), ctx)
        return world, ctx, kept["legs"][0]["shape"], info["other_turns"]

    def test_the_next_light_wins_over_the_way_round(self, monkeypatch) -> None:
        world, ctx, kept, said = self.refined(monkeypatch, 4100)
        assert kept == "near" and said == {"asked": 1, "taken": True}
        # Only the street it turns onto is closed: neither the junction nor the way there,
        # and the passes after it ask with the same (`Context.kept_excludes`).
        assert world.requests[1]["exclude_locations"] == [
            {"lon": self.LEAVE[0], "lat": self.LEAVE[1]}
        ]
        assert ctx.kept_excludes == [self.LEAVE]

    def test_it_never_adds_a_detour(self, monkeypatch) -> None:
        """Better by every other rule, but 500 m longer than the route already picked."""
        _, _, kept, said = self.refined(monkeypatch, 5500)
        assert kept == "far" and said == {"asked": 1, "taken": False}
        _, _, kept, _ = self.refined(monkeypatch, 5400)
        assert kept == "near"

    def test_it_gives_back_no_time_the_routers_alternative_saved(self, monkeypatch) -> None:
        """Held to the route the rounds began from, as a crossing round is."""
        held = []
        monkeypatch.setattr(
            refine, "crossing_round_refused", lambda read, began, ctx: held.append(began) or False
        )
        began = analysis("alt", "1" * 50, cost_s=5000.0, events=[], shift=900)
        left = dataclasses.replace(event(2000.0, 9000.0), leave=self.LEAVE)
        first = analysis("o", "1" * 40, cost_s=4000.0, events=[left])
        near = analysis("near", "1" * 41, cost_s=4100.0, events=[], shift=600)
        World(monkeypatch, {"near": near}, [trip_of("near", 4.1)])
        refine._other_turns(
            trip_of("alt", 5.0), began, first, began, 0.0, routing.clock() + 30, context(), {}
        )
        assert held == [began]

    def test_a_route_with_no_red_junction_asks_nothing(self, monkeypatch) -> None:
        world = World(monkeypatch, {"o": analysis("o", "1" * 40, events=[])}, [])
        _, info = refine.refine(trip_of("o", 4.0), context())
        assert info["other_turns"] == {"asked": 0, "taken": False}
        assert world.requests == []
