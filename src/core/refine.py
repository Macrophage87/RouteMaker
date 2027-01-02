"""A search over the router's own routes: the calm detour and crossing avoidance.

Why a search and not a cost. Valhalla's bicycle costing (3.5.1 to 3.9.1) prices a road by
`use_roads`, which runs 0 to 1 and no further, and at 0 an LTS 3 way is already
at its ceiling (about 5 to 13 times its time). It has no hook that knows which
road a rider crosses or how they turn (`routemaker.intersections`, "Why this is
not in the graph"). So the two things the owner asked for on 2026-10-01 -

- item 163, a top end where "I'm willing to add 10 or 20 miles to my trip just
  so it's more relaxing", with item 164's "the upper end could be much greater
  than straight line distance, just warn people", and
- item 165, "crossing a busy road should get some level of penalty, especially
  in rural areas where it's usually a stop sign against free-flowing traffic",

- are priced here, on whole routes, and the router is steered with its own
  `exclude_locations`: the busy ways (or the approach to a bad crossing) of the
  best route so far are excluded, the router is asked again, and the new route
  is kept if it scores better. Exclusions accumulate, so each round can clear
what the last one found. Before the rounds the router's own alternatives are
read and ranked with its first route the same way (OWNER-DECISIONS 435,
`_router_alternates`), and the rounds start from whichever ranks first.
The score is the router's own cost for the route
(its time with the stress, hill, turn and gate prices of the request) plus an
extra price, in the router's cost seconds, for what the router cannot see:

    router cost + QUIET COST x ( CALM RATE x (LTS 3 metres + 2 x LTS 4 + 3 x Avoid)
                               + INTERSECTION WEIGHT x (the junction events' cost in metres)
                               + HILL - ROUTER'S CLIMB CHARGE )
                 + 2.2 x RED PRICE x (red junctions)  (`red_price_s`: 150 s at the traffic
                   tolerant end to 1,500 s, 25 min, at the calm end; `red_detour_s_for`)

(The 1, 2 and 3 are the preset's `presets.Exposure`: Trailmaxxing and Cargo with
passengers weigh LTS 4 at 8 and Avoid at 16, and never take a route with more
LTS 4 and Avoid metres than the router's first, leg by leg or whole; OWNER-DECISIONS
250, `more_lts4`.)

On a ride that weighs LTS 2 (OWNER-DECISIONS 240), LTS 2 metres join the exposure
at that weight. Where the calm rate is 0 (80 on the slider and below, where Cargo
with passengers starts), the score adds instead LTS 2 metres x the ride's weight x
what a metre of LTS 3 adds in the router's own cost (`lts3_added_m`, about 4 quiet
metres at 80), so the weight still picks among the routes the router returns.

QUIET COST is what a metre of quiet-street riding costs the router at the
request's speed (`quiet_cost_per_m`: 2.2 times its time, measured on the live
router). The calm rate is `presets.calm_rate_for(stress)` (0 up to the old top
of the slider, then exponential): metres of quiet riding accepted per metre of
LTS 3 avoided, on top of the router's own price for it. The intersection weight
rises from 0.25 at the traffic tolerant end to 1 at Default (turn and
intersection costs stay active at every setting, as the literature review's
guardrail asks). HILL is what the route's climbing costs the rider in quiet metres
(`Analysis.hill_m`, `routemaker.hill_cost`; the owner, 2026-10-23, "always assume time
equivalent"): the extra time each climb takes, plus a steepness penalty on grades past the
rider's LT1 grade, which the hills slider sets (`Context.hills`: 1% at full avoid, 8% at the
detent, 15% at the far end). It takes the place of
the router's own climbing charge (`Analysis.router_climb_m`, at the request's `use_hills`),
as `routing.choose_by_hills` does.

Every metre in the stress figures (the exposure above, the LTS 4, LTS 3, LTS 2 and Avoid
metres the top of the slider and the worth rule read) is hill-weighted
(FOLLOWUP-GRADE-STRESS, OWNER-DECISIONS 409, `routemaker.grade_stress`; the owner,
2026-10-11: "Why not combine it all into a single stress metric? ... Multiply the two
together"): one figure, run x traffic weight x hill factor, the hill factor 1 + the hills
slider's coefficient (`Context.hill_coefficient`) x the window's extra effort on a climb of
3% or more, or on a descent past the ride type's brake grade, and 1 elsewhere. So uphill on
a busy road counts worse than downhill, the stress slider's rate still scales the traffic
part and the hills slider the hill part, and "fine with hills" multiplies everything by 1.
The hill's share of the exposure counts in the score at the calm rate where that is over
1 and one for one below it, so the hill counts at every slider position, Default's too;
a flat route scores as before. The LTS 4 hold compares the rated LTS 4 metres
(`lts4_by_leg`), so leaving out a hill never buys more LTS 4.
What the rider is shown (the LTS colours, the stress chart, the summary's LTS miles) is
the rated metres, unweighted.

Below the top of the slider there is no cap on the detour, but every longer candidate
must be worth its miles (`worth_it`, at every position since 2026-12-10: at 80 and below a
metre added must save a metre of LTS 3, a red junction counting twice its cost). The search stops
when a round finds nothing left to exclude, when two rounds in a row do not
improve the score, when the router has no route left (every way out is
excluded), or when the time runs out; `info["limited"]` says which, so the
answer can say a calm route was looked for and not found.

At the top of the slider (`presets.maxcalm_for`, OWNER-DECISIONS 256 and 257,
FOLLOWUP-LONG-CALM) the rate is gone. The search keeps every candidate within the
ceiling (`Context.ceiling_m`: 1.25 times the rider's target distance, OWNER-DECISIONS
271, or 1.6 times the router's own route where they set none, 268) and prefers the
one with the least stress, in this order: the "top" figure (metres of LTS 4 and Avoid
plus the cost of each very high stress junction, OWNER-DECISIONS 258 and 259), then
the "second" (metres of LTS 3 plus the cost of each higher stress junction, 260), then
the hills preference (262), then distance (`MAXCALM_STEPS`, `better`). Extra distance
has diminishing returns (268, `worth_it`): a longer candidate is taken only where the
stress it saves, in hill-weighted metres (so avoiding a busy climb counts), pays for the miles it
adds (`WORTH_DEFAULT`; past the rider's target
the stricter `WORTH_OVER_TARGET`, and up to the target `WORTH_UP_TO_TARGET`, half the
default's price, OWNER-DECISIONS 435; below the top the same rule holds at `worth_ratio`,
which rises with the slider). A candidate past the
ceiling is never taken, and the router's own price for the route, and any credit for
trail, do not come into it. A Trailmaxxing trip past `LONG_CALM_SPAN_M` is planned
leg by leg (`refine_long`); any other is searched in one piece up to `REFINE_MAX_SPAN_M`.
"""

from __future__ import annotations

import bisect
import copy
import dataclasses
import functools
import itertools
import logging
import math
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future
from concurrent.futures import wait as wait_futures
from dataclasses import dataclass, field

from routemaker import avoid_junctions as avoid_model
from routemaker import (
    bends,
    calm,
    climbs,
    effort,
    grade_stress,
    hill_cost,
    ice_spots,
    junction_delay,
    sidewalks,
    steep_grades,
    trace_junctions,
    walk_shared,
)
from routemaker import intersections as model
from routemaker import plowed as plowed_rules
from routemaker.geo import Point, haversine, haversine_lonlat

from . import (
    junctions,
    legsplit,
    novice_walks,
    parallel,
    presets,
    ratelimit,
    route_hazards,
    router_memo,
    routing,
    trailseek,
)

logger = logging.getLogger(__name__)

# The most rounds of exclusion and re-routing, crossing avoidance alone's too (it runs
# for most plans, where the calm search runs only past the old top of the slider). More
# than one, each excluding the red crossings the last round's
# route took on top of those already excluded: a way round one unsignalised crossing of
# a busy road is often the next unsignalised crossing of the same road, and only a
# second or third round reaches a signal (PR #409's check, 2026-10-23, rush hour:
# Connecticut Avenue in Chevy Chase and Georgia Avenue in Wheaton each swapped one red
# crossing for the next one along and stopped there). Every round takes the red crossings
# of the route before it, at every calm rate, and crossing avoidance alone has as many
# rounds as the calm search (the PC's check of a NoMa to Twinbrook commute at Default,
# 2026-10-23: the third round still swapped a red for the next one, which a fourth
# excluded; above Default, crossings only in the first round kept a 16th St stop sign).
REFINE_MAX_ROUNDS = 5
CROSSING_ONLY_ROUNDS = REFINE_MAX_ROUNDS
# Seconds, at most, the whole search may take; and the least a round may be
# started with (a /route, its trace, the joins and a /locate), and what is kept
# back from the request's budget for the answer's own traces.
REFINE_BUDGET_S = 14
REFINE_ROUND_MIN_S = 5
REFINE_TRACE_RESERVE_S = 6
# The most a plan with stops gives the trail seek's reading of one leg's own
# route (its trace and its junctions; measured 0.45 to 0.6 s warm), on top of
# the seek's budget rather than out of the leg's share (`_seek`; combined
# correctness review, SF1).
SEEK_LEG_READ_S = 2.0
# A route asked for through a corridor's entry and exit (or a wide point) can ride out
# along a way to one of them and back again the same way, where the router cannot pass
# the point in the order asked (Stephen, 2026-10-11: 0.5 mi down the trail by Island
# Creek and straight back). Such a candidate doubles back (`retrace_m`: the metres of a
# leg on an edge the same leg has already ridden, either way); one that does so by more
# than RETRACE_SLACK_M over the route it would replace is refused, and never offered.
RETRACE_SLACK_M = 50.0
# Two edges' middles within this many metres, of lengths within RETRACE_MATCH_M (or a
# tenth, the longer), are the one edge ridden twice.
RETRACE_MATCH_M = 2.0
# Rounds in a row that may not beat the best score before the search gives up.
REFINE_PATIENCE = 2
# The longest span (metres of straight line) the search runs on in one piece, as the
# avoid half of the hills slider has its own (`routing.AVOID_MAX_SPAN_M`). It was 30 km
# from September, when on the live router a cold 42-48 km request took 33 s without
# alternates. Re-measured on the PC's scorecard runs of 2026-11-12 (five runs each): at
# Default, Dupont Circle to Reston (27.8 km) planned with the search in 3.9 to 5.0 s and
# Silver Spring to Columbia (28.7 km) in 4.0 to 9.2 s; past the span, Old Town to Bowie
# (31.0 km) took 5.0 to 6.0 s and Union Station to the Inner Harbor (54.6 km) 10.9 to
# 19.9 s with no search at all. So 60 km (37 mi), which takes in DC to Baltimore, leaves a
# DC-to-Baltimore plan at least 20 s of the 40 s budget for its rounds, which stop at the
# deadline as on any plan (`_refine_limit`'s "time", `REFINE_ROUND_MIN_S`). Our default,
# not measured on beta (backlog 2026-11-12, "Long rides get the calm search").
REFINE_MAX_SPAN_M = 60_000
# Past this span a Trailmaxxing plan at the top of the slider is planned leg by leg
# (`refine_long`, `routing.long_calm_for`, OWNER-DECISIONS 256), as it has been since
# 2026-10-03; it was the search's working span then and is kept where it was.
LONG_CALM_SPAN_M = 30_000
# A junction is a target for avoidance from this cost (feet): the red ones. An
# orange crossing is worth about a block of detour, which is not worth the
# second route the search costs (2 to 3 s on the live host); it still counts in
# every candidate's score, so the calm rounds weigh it.
REFINE_MIN_EVENT_FT = model.RED_MIN_FT
# How many ways one round excludes, and the junctions it takes up; the router's
# own limit on `exclude_locations` is 200 (`valhalla/*.json`).
CALM_POINTS_PER_ROUND = 60
CROSSING_POINTS_PER_ROUND = 3
MAX_EXCLUDES = 150
# The radius (metres) round a red crossing's node within which the router excludes every
# edge (`crossing_targets`, `core.red_crossings`). A crossing's point is the route's own
# traced node, so every edge that meets there is within a metre of it (`junctions.
# LOCATE_RADIUS_M`); the 15 m of an Avoid-rated junction (`avoid_junctions.MATCH_RADIUS_M`,
# which an admin places by hand, near the node but not on it) also took out the sidepath
# along the arterial, 8 to 14 m from its centreline, and a trail bridge or underpass beside
# the junction: often the very way round the crossing (the 2026-11-08 hunt, J6). 3 m keeps
# a metre or two of slack for a node a divided road's merge moved and spares both.
CROSSING_EXCLUDE_RADIUS_M = 3
# Samples along a busy stretch this far apart (metres): every edge of a street is
# longer than half of it, so each gets one. Each is the middle of a traced edge,
# interpolated half way along it (`trace_junctions.edge_midpoints`), never a
# vertex: an exclusion on a node takes out every edge there, the cross street's
# too. An edge shorter than CALM_MIN_EDGE_M has its middle within a couple of
# metres of a node and is not sampled.
CALM_SAMPLE_M = 40.0
CALM_MIN_EDGE_M = 6.0
# Never exclude within this far along the route of its start or its end, nor of
# a via point: the router must be able to leave and arrive, and the way out of a
# trailhead or a cul-de-sac is often the one busy road. (Measured on the live
# router: a Bethesda start whose only exit was an LTS 4 road 150 m long made
# every calm round "no route" at the 120 m this was first.) Busy stretches and
# Avoid-rated junctions only: a red crossing is asked round wherever it is
# (`crossing_targets`, `core.red_crossings`; routing hunt 4, J4-1). Its exclusion takes
# out only the edges within CROSSING_EXCLUDE_RADIUS_M of one node, and one near an end
# with no way round (the only exit from a cul-de-sac) is dropped when its ask finds no
# route.
ENDPOINT_CLEARANCE_M = 500.0
# "Traffic wins" (OWNER-DECISIONS 61, on hill avoidance): the search never makes
# a route busier. A candidate whose LTS 3, 4 and Avoid exposure (the weighted
# metres) is more than this share, and `EXPOSURE_SLACK_M` metres, over the
# router's own route's is not taken, however many crossings it avoids: measured on
# the live router, Rockville to Silver Spring at the old top of the slider
# traded 1.6 mi more LTS 3-4 for fewer crossings.
EXPOSURE_TOLERANCE = 0.02
EXPOSURE_SLACK_M = 50.0
# A candidate must beat the best by this (cost seconds) to replace it.
IMPROVEMENT_EPS_S = 10.0
# The calm search's early stop (routing speed panel of 2026-12-13, batch 2 item 7;
# `_early_stop_bound`). Each round excludes everything the round before kept excluded and
# more, and the router only takes edges away, so no later round's route can cost the router
# less than this round's. Where that cost, less a margin for the score's only terms that can
# take cost off (the router's own climbing charge, swapped for the rider's), is already past
# what a round must score to win (`better`: the best's score less IMPROVEMENT_EPS_S), no later
# round can win. Off by default: the search then runs every round as before and only records,
# in `calm_search.early_stop`, the round it would have stopped after and whether a later round
# still won (shadow mode). Django's `settings.CALM_EARLY_STOP`, where set, takes its place.
# On, the rounds stop there; `limited` is left unset (the stop is no limit).
CALM_EARLY_STOP = False
# The climbing margin: the router's climbing charge over the rider's (`Analysis.router_climb_m`
# less `hill_m`, quiet metres) on any route this search has read, this many times over, and
# at least EARLY_STOP_FLOOR_M (quiet metres; also covers a router route a little off the
# cheapest). Our defaults, unmeasured: the shadow records are what show them safe.
EARLY_STOP_CLIMB_FACTOR = 2.0
EARLY_STOP_FLOOR_M = 100.0
# What a metre of quiet-street riding costs the router, as a multiple of its
# time: a residential street with no lane, measured on the live standard router
# at every `use_roads` (median 2.2, 1.8 to 2.9).
QUIET_COST_FACTOR = 2.2
# Valhalla's own `use_roads` where a request sets none.
VALHALLA_DEFAULT_USE_ROADS = 0.5
# PROPOSALS for the owner. The intersection weight at the traffic tolerant end.
INTERSECTION_WEIGHT_AT_ZERO = 0.25

# How many searches run at once. Each makes up to about 20 router calls (review
# r1: 5 rounds of a route, its trace and the /locates, and the detour probe), one
# after another, and four at once saturate a router's threads (`concurrency` 4
# in valhalla/*.json). There is no limit of the search's own: it runs only
# inside an API routing request, which holds one of the deployment's
# `ROUTING_CONCURRENCY` slots (`core.ratelimit.ROUTING_IN_FLIGHT`, PostgreSQL
# advisory locks, 3 on compose's 7 workers), and a long ride - the only
# request with a pool of its own - never runs it (`routing._refine_limit`);
# the weekday trail check (`check_weekday_trails`) plans one route at a time. So
# at most `ROUTING_CONCURRENCY` searches run at once across the deployment,
# below the router's threads (review r2: the per-process and per-container lock
# files round 1 added could never all be taken, and were dropped).
# The wider search (OWNER-DECISIONS 187, an exploration: "Make max calm even
# higher. Let's see what 150 would do."). The exclusion rounds' candidates are
# nested - each excludes what the last one rode - so above a rate of about 2 the
# same calm candidate wins and 90 and 100 plan the same route. The wider search
# adds candidates the nesting cannot reach: the router's route through a point
# off the straight line, either side of its middle, at these fractions of the
# straight-line span. Each is one route, its trace and its junctions (1 to 3 s
# on the live router), scored and guarded as every other candidate. Off unless
# the calm rate is at least WIDE_SEARCH_FROM_RATE (None: never), which is the
# owner's choice (docs/DEVELOPMENT.md, "The top of the slider: what 150 would
# do"); the measurements are there.
WIDE_SEARCH_FROM_RATE: float | None = None
WIDE_OFFSETS = (0.25, -0.25, 0.5, -0.5)
# Spans shorter than this have no room to go wide in.
WIDE_MIN_SPAN_M = 3000.0


def quiet_cost_per_m(costing: dict) -> float:
    """The router's cost, in seconds, of a metre of quiet-street riding at this
    request's speed."""
    options = costing.get("bicycle") or {}
    kmh = options.get("cycling_speed") or presets.VALHALLA_DEFAULT_SPEED_KMH.get(
        options.get("bicycle_type", "Hybrid"), 18.0
    )
    return QUIET_COST_FACTOR * 3.6 / kmh


def flat_speed_ms(costing: dict) -> float:
    """The request's flat riding speed, metres a second: its `cycling_speed`, else Valhalla's
    default for its bicycle type (`quiet_cost_per_m` reads the same)."""
    return QUIET_COST_FACTOR / quiet_cost_per_m(costing)


def use_hills_of(ctx: Context) -> float:
    """The request's `use_hills` (1.0, the detent's, where it sets none)."""
    return float((ctx.costing.get("bicycle") or {}).get("use_hills", 1.0))


def wide_search_for(rate: float) -> bool:
    """Whether a plan at this calm rate also asks for the wider candidates."""
    return WIDE_SEARCH_FROM_RATE is not None and rate >= WIDE_SEARCH_FROM_RATE


def wide_points(points: list[list[float]]) -> list[tuple[float, float]]:
    """The points off the straight line from the start to the end, either side
    of its middle (WIDE_OFFSETS of the span); none for a short span."""
    (lon_a, lat_a), (lon_b, lat_b) = points[0][:2], points[-1][:2]
    span = haversine(Point(lon_a, lat_a), Point(lon_b, lat_b))
    if span < WIDE_MIN_SPAN_M:
        return []
    mid_lon, mid_lat = (lon_a + lon_b) / 2, (lat_a + lat_b) / 2
    kx = 111_320.0 * math.cos(math.radians(mid_lat))
    ky = 110_540.0
    east, north = (lon_b - lon_a) * kx, (lat_b - lat_a) * ky
    length = math.hypot(east, north)
    # Left of the direction of travel.
    left_east, left_north = -north / length, east / length
    return [
        (mid_lon + left_east * span * f / kx, mid_lat + left_north * span * f / ky)
        for f in WIDE_OFFSETS
    ]


def intersection_weight(stress: int) -> float:
    """How much of the intersection cost counts at a slider position: a quarter
    at the traffic tolerant end, all of it from Default up."""
    return INTERSECTION_WEIGHT_AT_ZERO + (1 - INTERSECTION_WEIGHT_AT_ZERO) * min(
        1.0, stress / presets.STRESS_DEFAULT_AT
    )


@dataclass
class Context:
    """What the plan hands the search."""

    variant: str
    request: dict
    costing: dict
    when: str
    deadline: routing.Deadline
    traces: dict
    points: list[list[float]]
    roadway_only: bool
    with_facility: bool
    group: bool
    rate: float
    weight: float
    quiet_cost: float
    # The hills slider's seek half on Mountain Goat: how much of the effort a rider prefers
    # more of, the slider over 100 at the top of the stress slider (298(3)), else 0.
    hills_seek_weight: float = 0.0
    # The hills slider's position, which sets the rider's LT1 grade (`hill_cost.lt1_grade_for`:
    # 1% at full avoid, 8% at the detent, 15% at the far end): a climb costs its time at every
    # position and a steepness penalty past that grade (`Analysis.hill_m`; the owner,
    # 2026-10-23: "always assume time equivalent").
    hills: int = 0
    # The hill factor's coefficient (FOLLOWUP-GRADE-STRESS, OWNER-DECISIONS 409;
    # `grade_stress.coefficient_for` the hills slider: FACTOR at the detent, 0 at "fine with
    # hills"), and the ride type's brake grade, past which a descent counts in it
    # (`presets.BRAKE_GRADES`, OWNER-DECISIONS 56; None: none does). 0: every factor is 1.
    hill_coefficient: float = 0.0
    brake_grade: float | None = None
    # Whether bike lanes count as "none" in the breakdown (`routing.classify`): on
    # Mass Ride, which takes the roadway, not on every ride on the no-trail graph.
    lanes_as_roadway: bool = False
    # The rider's total system weight in kilograms (item 264), which the effort
    # reads (`routemaker.effort`).
    mass_kg: float = effort.MASS_KG
    # An electric assist's watts up a climb (`routing.HillPrice.assist_w`), which shorten the
    # climbing time the hills price charges (`hill_cost.hill_cost_m`); 0 without one.
    assist_w: float = 0.0
    # The rider's own request where the direct guard refitted the plan to a busier slider
    # position (`routing._worth_first`; `request` is then that position's): what Group Ride's
    # road route is asked with (`winding_round.settle`). None: `request` is the rider's own.
    own_request: dict | None = None
    analyses: dict = field(default_factory=dict)
    # The router's `/locate` answers already had in this plan, by (graph, lon, lat,
    # radius) (`locator`): the candidates are mostly detours of one route and share
    # most of its junctions, so each is asked once (review speed-1).
    located: dict = field(default_factory=dict)
    # The segment-table reads of the junctions' roads already had in this plan
    # (`junctions.busy_by_tier_kept`, `junctions.roads_by_way_kept`): each candidate reads
    # mostly the junctions of the route it is a detour of (routing speed 2026-12-13, item 4).
    junction_roads: dict = field(default_factory=dict)
    # Whether the wider search runs after the exclusion rounds (`wide_search_for`).
    wide: bool = False
    # Whether the trail seek runs after them (`trailseek.seek_for`), the segment
    # schema it reads, and whether the rider asked to avoid gravel.
    seek: bool = False
    schema: str = ""
    avoid_gravel: bool = False
    # The rider's "Fewer turns" (`routing.Dials.fewer_turns`): turns ranked at every position,
    # at `presets.FEWER_TURNS_PENALTY_S` each (`turn_m`).
    fewer_turns: bool = False
    # What a second of junction waiting costs against a second of riding when routes are
    # ranked (`presets.wait_weight_for`): 1; 2 on the pleasure ride types, Group Ride,
    # Cargo Bike and Tandem; 3 on Road Bike; or the request's higher `wait_weight`. The time
    # shown is unchanged.
    wait_weight: float = 1.0
    # What a sharp turn's or U-turn's extra and the seconds turns lose to braking count
    # (`presets.sharp_turn_weight_for`: 1; 3 on Road Bike, 2 on Tandem and Cargo Bike; the
    # rider's "Sharp turns", 0 to 5).
    sharp_weight: float = 1.0
    # The rider's "Turns" (`routing.Dials.turn_cost_s`): the seconds a plain turn counts as, or
    # None, and how many times the ride type's own that is (`presets.turn_scale`).
    turn_cost_s: float | None = None
    turn_scale: float = 1.0
    # The rider's "Sharp bends" (`routing.Dials.bend_weight`, 0 to 5): how many seconds of riding
    # each second lost slowing for a bend counts as (`weigh_bends`). 0: none are read.
    bend_weight: float = 0.0
    # A ride type that is "as close to real time as possible" (`presets.time_first`, Fast):
    # a crossing round may add only so much door-to-door time (`crossing_round_refused`).
    time_first: bool = False
    # Whether a beg button ranks at Road Bike's ten minutes (`presets.road_bike_buttons_for`:
    # Road Bike, Run and Tandem, named, not read from `wait_weight`). No effect while
    # `junction_delay.BUTTONS_PRICED` is off (the owner, 2026-11-10).
    road_bike_buttons: bool = False
    # The map's beg-button answers already had in this plan, by OSM way (tagged or not;
    # `routing.button_ways`): the candidates share most of their crossings.
    button_ways: dict = field(default_factory=dict)
    # The ways the exclusion search kept excluding for its best route, which the
    # seek keeps excluding (set by the search).
    kept_excludes: list = field(default_factory=list)
    # The top of the slider (`presets.maxcalm_for`): candidates are ranked by
    # `better`, not by the score, and none longer than `ceiling_m` metres is taken
    # (None: no limit, as below the top). `target_m` is the rider's target distance
    # (OWNER-DECISIONS 271; None: none set), up to which distance costs WORTH_UP_TO_TARGET
    # (435, "One rule") and past which it must buy stress at WORTH_OVER_TARGET; with
    # none, every extra metre must buy it at the slider's `worth_ratio` (268, 435:
    # WORTH_DEFAULT at the top). `worth_rule` off: no such price (a long
    # plan's legs, whose options are priced for the whole trip, `choose_options`).
    maxcalm: bool = False
    ceiling_m: float | None = None
    # The direct guard on the routes found after the first (`routing._over_direct`): whether
    # a length is past its distance and, given the route's reading, not worth its miles
    # over the first route (`too_long`). None: not held.
    over_direct: Callable[..., bool] | None = None
    target_m: float | None = None
    worth_rule: bool = True
    # What a red junction is worth at the plan's slider position, in seconds of quiet riding
    # (`red_detour_s_for`); None: RED_DETOUR_S at the intersection weight, the price before
    # 2026-12-11 (a context made without a slider position).
    red_detour_s: float | None = None
    # Whether the ride is in a shared path's daytime (`walk_shared.daytime_for`): outside it a
    # rater's walker load reads as few (`walk_shared.loads_at`). True: as tagged.
    walkers_daytime: bool = True
    # A long bike (`presets.long_bike`: Cargo Bike, Tandem): its junctions are read with no
    # median-refuge credit where no signal holds the cross traffic (`events_of_raws`).
    long_bike: bool = False
    # Where this search must end, whatever its budgets say (set for a leg of a
    # long plan: its share of the time), and how long the exclusion rounds and
    # the seek may take after the route is read.
    stop_at: float | None = None
    # The routes to offer the rider (OWNER-DECISIONS 265): (trip, reading), the
    # answer's own first, then up to ALT_MAX - 1 others (`pick_candidates`); set by
    # `refine` and `refine_long` where `options` is collected.
    candidates: list = field(default_factory=list)
    # The later look's workable corridors (`corridor_first`): (trip, MidCorridor) each no
    # busier than the router's own and not too long, for `other_corridors`.
    corridors: list = field(default_factory=list)
    # The hold's reference they were picked against (`pick_candidates`), for picking
    # them again where the answer changes after the search (`dedodge.settle`).
    candidate_reference: list = field(default_factory=list)
    # A loop (OWNER-DECISIONS 266): the plan's last leg returns to its start, and
    # `loop_overlap` is the most of the way back that may be the way out (set by
    # `make_loop`; None: not a loop). No search candidate may share more of it.
    loop_overlap: float | None = None
    # How many routes the rider is offered at most, this one included (0: one).
    alternates: int = 0
    # Whether the search also asks the router for its own alternative routes and
    # ranks them with the rest (OWNER-DECISIONS 435, `_router_alternates`): set by the
    # plan wherever the calm search runs (above the old top of the slider).
    rank_alternates: bool = False
    # The alternatives are ranked only because the plan is for ice (`routing._plan`: a dry
    # plan at this position does not rank them). They are then read for the ice pool alone
    # (`_ice_pool`), where one is taken only as a way round the ice (`ice_way_ok`), and never
    # on the score alone (residual review 2026-12-10, R6: a plan for snow took the router's
    # alternative along 609 m of unpaved towpath).
    alternates_for_ice: bool = False
    # Everyday below the calm search (`routing.faster_way_for`): the router's alternatives are
    # read only for a much faster one (`much_faster`), never taken on the score alone.
    faster_way: bool = False
    # The router's routes for this very request where the plan already asked for its
    # alternatives (the hills slider's avoid half), its first route first, which the
    # search ranks instead of asking again; an empty list where that ask timed out (so
    # none is asked again); None: none asked yet.
    router_trips: list | None = None
    # The search's own ask for them, where the plan started it on the pool beside the
    # reading of its first route (`ask_alternates_early`); used only while the request
    # is still the one it asked.
    early_alternates: EarlyAlternates | None = None
    # Where the search keeps every candidate it read that the hold and the guards
    # allow, as (trip, reading), for a long plan to choose among across its legs
    # (`refine_long`); None: not kept.
    options: list | None = None
    search_budget_s: float = REFINE_BUDGET_S
    seek_budget_s: float = trailseek.SEEK_BUDGET_S
    # The preset's exposure weights and LTS 4 hold (`presets.exposure_for`,
    # OWNER-DECISIONS 250).
    exposure: presets.Exposure = presets.EXPOSURE_STANDARD
    # Each leg's LTS 4 and Avoid metres on the router's first route (set by
    # `refine`), which no candidate may exceed where the exposure holds them.
    first_lts4: list = field(default_factory=list)
    # The approved Avoid-rated junctions (`core.avoid_junctions.approved`, 307-310):
    # each pass costs a candidate AVOID_JUNCTION_PENALTY_S (308), and the first rounds
    # exclude them (`crossing_targets`).
    avoid: tuple = ()
    # The router's first route's `Analysis.avoid_junction_m` (set by `refine`), which the
    # Traffic-wins guard counts with its exposure (`_busier`).
    first_avoid_m: float = 0.0
    # The router's first route's `Analysis.red_m` (set by `refine`), which the guard
    # counts the same way: a way round a red crossing is not "busier" for the LTS 3 it
    # rides in place of it.
    first_red_m: float = 0.0
    # The router's first route's extra price for LTS 4.5 and Avoid (`busy_extra_m`, set by
    # `refine` and `refine_ice`), which the guard counts the same way.
    first_busy_extra_m: float = 0.0
    # The route the detour limit round LTS 4.5 is measured from (`hold_lts45`).
    lts45_first: Analysis | None = None
    # The router's first route's snow as the Traffic-wins guards read it (`snow_exposure_m`,
    # set by `refine` and `refine_ice`): what a way round the ice may be busier by
    # (`snow_buys_busier`), whichever route the rounds have since moved to.
    first_snow_m: float = 0.0
    # The approved rider ratings of junctions (`core.junction_suggestions.approved_ratings`,
    # OWNER-DECISIONS 232), which set a rated junction's cost and marker.
    junction_ratings: tuple = ()
    # The known flashing beacons at junctions the map has a signal at
    # (`core.flashing_signals.active`), priced with no signal.
    beacons: tuple = ()
    # The raters' junction ratings near a route's nodes (`core.junction_raters.near`), None
    # where not read; and their median seconds by control and movement
    # (`core.junction_raters.medians`), which scale the waits (`junction_delay.rater_scaled`).
    raters: Callable[[Sequence[tuple[float, float]]], tuple] | None = None
    rater_medians: dict = field(default_factory=dict)
    # `raters_of`'s reads, by the junctions' points.
    rater_reads: dict = field(default_factory=dict)
    # A Mass Ride or a Novice and Nervous ride: steep grades either way are priced
    # (`routemaker.steep_grades`, the owner, 2026-10-26), in `Analysis.hill_m`.
    steep_grades: bool = False
    # A plan for possible ice or snow (`routemaker.ice_spots`, the owner, 2026-12-06): steep
    # descents and bridges are priced, in `Analysis.ice_m`, at the weight of how likely the
    # ice is (`ice_spots.scale`); 0: not planned for it.
    ice: float = 0.0
    # Whether snow on the ground is priced too at the higher levels (`ice_spots.snow_weight`):
    # trails, unpaved ways and side paths by who clears them. Off on Mountain Bike (the owner,
    # 2026-12-10: "there are people who ride fat bikes on snow").
    snow: bool = True
    # What the ride type's snow price is multiplied by, by tire (`presets.snow_scale`: twice on
    # Road Bike, Fast and Group Ride; our default, unmeasured), and what a metre of trail or
    # side path under snow counts as in the Traffic-wins guards, LTS 3 metres
    # (`presets.snow_path_exposure`, `snow_exposure_m`: 1 on those types, else 0).
    snow_scale: float = 1.0
    snow_path_exposure: float = 0.0
    # A plan for ice on every ride but Mountain Bike (fat bikes: a price only;
    # `routing._plan`): a route that adds very steep descent, 8% or more, over the one it
    # would replace (`ice_steeper`) is weighed with the plan's ice price wherever the stress
    # figures alone used to decide (`better` at the top of the slider). A price since round 8
    # (the r7 panel of 2026-12-11, B: it was a veto, and 270 m at 8% sent a Group Ride onto
    # 2.7 km of LTS 4); never a closure.
    ice_hold_steep: bool = False
    # A dry plan on a ride type warned of steep descents (`steep_grades.warned_directions`:
    # Cargo, Tandem, E-bike, Novice, Mass Ride): its very steep descent is read on every
    # route (`Analysis.very_steep_m`, as on a plan for ice) and priced in the charged
    # distance (`Analysis.descent_m`, `dry_descent_s`; the r5 panel of 2026-12-11, E-bike 2:
    # a 12% descent to a gate came in with the guard's swap). A price since round 8 (the r7
    # panel, B: as a veto, two descents shown at 8% cost an E-bike 0.94 mi); never a closure.
    descent_hold: bool = False
    # The route the search started from and the candidates it read whose guards passed, as
    # (trip, reading, the points excluded for it), for the ice to choose among after it; None:
    # not kept.
    ice_pool: list | None = None
    # The spots riders reported snow or ice at, priced for this plan
    # (`routemaker.winter_reports.Priced`, weighed by `routing._plan`): a route that passes one
    # pays its seconds in `Analysis.ice_m`, and the ice rounds look for a way round it.
    ice_reports: tuple = ()
    # DC's streets its plows have finished (`routemaker.plowed.Plowed`): a descent on
    # them is clear (the owner, 2026-12-09; a bridge keeps its price); None: none.
    plowed: object = None
    # What the passes after the search must keep out of any way round they ask for, as
    # `exclude_locations` entries: Mountain Bike's trails above the rider's hardest level
    # (`core.mtb.settle`'s rounds, set by the plan), and the red crossings the red pass
    # went round (`core.red_crossings`), so the Avoid-junction pass never brings one back
    # (the 2026-11-08 hunt, P1 and P2).
    level_excludes: list = field(default_factory=list)
    red_excludes: list = field(default_factory=list)
    # And the orange (stress 3) crossings the red pass went round where no search ran, which
    # the dodge pass keeps out of a main road's stretch as it does the reds (the Avoid-junction
    # pass need not: it asks round Avoid-rated junctions only).
    busy_excludes: list = field(default_factory=list)
    # The traffic slider's position (0 to 100) the plan was asked at, which the direct guard's
    # ratio reads between Default and the old top, where `rate` is 0 throughout
    # (`routing._guard_ratio`). None: not said (the worth rule's own ratio).
    stress: float | None = None
    # Novice and Nervous: the walks' two callables on a budget of their own (`novice_walks
    # .ridden`'s `walker`), for a pass after the novice round that swaps the route
    # (`red_crossings.takes`: no unwalked LTS 4 added). None: none are asked, and no walk is
    # assumed. And whether the plan kept the direct route in place of a long way round
    # (`novice_walks.direct_instead`), which the red pass then goes round by its own stretches
    # only, not by asking the whole plan again.
    novice_walker: Callable | None = None
    novice_direct: bool = False
    # The Hills slider seeks climbs (Mountain Goat's climb seek, `routing.choose_climb`): a
    # pass after it must not trade the climb it chose away (P1).
    seek_climb: bool = False
    # The fit round read the route for private drives (`fit_round.settle`, R12_D): a pass
    # after it that swaps the route never takes a way round riding more of one
    # (`fit_round.brings_drive`).
    drives_closed: bool = False


def shift_classes(classes: list, shift: int) -> list:
    """Each piece's class read `shift` levels up (`presets.Exposure.shift`, Novice and
    Nervous), for the search; the same list where there is no shift."""
    if shift <= 0:
        return classes
    out = []
    for cls in classes:
        tier, half = presets.shifted_tier(cls[0], getattr(cls, "half", False), shift)
        out.append(
            routing.PieceClass(
                tier,
                cls[1],
                getattr(cls, "unpaved", None),
                getattr(cls, "lanes", None),
                getattr(cls, "oneway", None),
                getattr(cls, "width_m", None),
                half,
            )
        )
    return out


def hazard_priced(classes: list, kinds: list) -> list:
    """Each piece on a known road hazard (`core.route_hazards`) read at LTS 4 at least, as
    the graph prices it (lua/routemaker_remap.lua `hazard_priced`; the owner, 2026-10-19:
    "Roads with hazards like this should get a major penalty"). A path is never priced, as
    the graph never prices a trail. The same list where no piece changes."""
    if not any(kinds):
        return classes
    out = []
    changed = False
    for cls, found in zip(classes, kinds, strict=False):
        if found and cls[1] != "path" and cls[0] in ("1", "2", "3"):
            changed = True
            cls = routing.PieceClass(
                "4",
                cls[1],
                getattr(cls, "unpaved", None),
                getattr(cls, "lanes", None),
                getattr(cls, "oneway", None),
                getattr(cls, "width_m", None),
                False,
            )
        out.append(cls)
    out.extend(classes[len(out) :])
    return out if changed else classes


@dataclass
class Analysis:
    """One candidate route, read."""

    length_m: float
    cost_s: float
    exposure_m: float
    climb_m: float
    pieces: list
    # The classes the search reads: on a ride that reads every road a level up
    # (`presets.Exposure.shift`, Novice and Nervous) the shifted ones, and the real ones in
    # `real_classes`, which the answer's summary and breakdown read (None: the same).
    classes: list
    events: list | None
    # Metres along the route at which each via point is reached.
    via_m: list = field(default_factory=list)
    # The middle of each traced edge: (metres along, lon, lat, edge metres).
    marks: list = field(default_factory=list)
    # The leg (stretch between the plan's own locations) each of `marks` is on, where
    # the reading kept it: a mark's metres along count every traced edge, `via_m` only
    # those `routing.pieces_of_trace` keeps, so the two can drift apart (`retrace_m`).
    mark_legs: list = field(default_factory=list)
    # Metres of LTS 4 and Avoid, and of LTS 3, as the classes say them, each times its
    # piece's hill factor (`hill`, OWNER-DECISIONS 409): so are `exposure_m` and the other
    # tier figures below. The rider is shown the rated metres (`routing.totals`), not these.
    lts4_m: float = 0.0
    lts3_m: float = 0.0
    # Of `lts4_m`, the metres of Avoid (the diminishing-returns weights tell them apart).
    avoid_m: float = 0.0
    # Of `lts4_m`, the metres of 4.5 (a half step above LTS 4, never Avoid: 441k), which the
    # worth rule counts at the midpoint of LTS 4's and Avoid's weights (461a), and at
    # `presets.LTS45_WORTH_WEIGHT` at the top of the slider.
    lts45_m: float = 0.0
    # Of `avoid_m`, the metres of long sidewalk the direct guard weighs as Avoid
    # (`routing._sidewalks_as_avoid`), which count once in the top figure (`top_m`).
    sidewalk_avoid_m: float = 0.0
    # Of `lts4_m`, the half step's part: half of each metre of LTS 3.5 (`stress_totals`). Not
    # real LTS 4: the worth rule nets it against LTS 3 (`stress_saved_m`).
    half35_m: float = 0.0
    # Metres of LTS 2, and what one counts in metres of LTS 3 on this plan's ride
    # (`presets.Exposure.lts2`, FOLLOWUP-LTS2-WEIGHT: a quarter on Trailmaxxing and
    # Cargo with passengers, a half on Riding with kids, nothing elsewhere).
    lts2_m: float = 0.0
    lts2_weight: float = 0.0
    # The route's effort-equivalent distance, metres (`routemaker.effort`,
    # OWNER-DECISIONS 262, 263): its length weighted by the grade it rides, which
    # the Hills slider blends with the actual distance.
    effort_m: float = 0.0
    # Its passes through Avoid-rated junctions (`routemaker.avoid_junctions`, 307), and
    # their penalty as metres of quiet riding at the ride's speed (308: 30 minutes each,
    # as `routemaker.calm.avoid_entry_m` counts an Avoid road's entry charge).
    avoid_passages: list = field(default_factory=list)
    avoid_junction_m: float = 0.0
    # What the router's cost charged for its climbing, in metres of quiet riding, at the
    # request's `use_hills` (`climbs.router_climb_m`), which `score` takes off, and what the
    # climbing costs the rider in its place, in the same metres: its extra time and the
    # slider's share of its steepness penalty (`hill_cost.hill_cost_m`, the owner,
    # 2026-10-23: "always assume time equivalent").
    router_climb_m: float = 0.0
    hill_m: float = 0.0
    # The steepness penalty alone, seconds: `hill_m` less the climbing time, which `time_s` has.
    steep_s: float = 0.0
    # Each piece's hill factor (`grade_stress.hill_factors`, FOLLOWUP-GRADE-STRESS,
    # OWNER-DECISIONS 409), in the order of `pieces`; empty: all 1.
    hill: list = field(default_factory=list)
    # `exposure_m` and `lts2_m` at a hill factor of 1 everywhere, the rated metres (set by
    # `analyse`; None: the same as the weighted figures, a reading made without hills).
    flat_exposure_m: float | None = None
    rated_lts2_m: float | None = None
    # See `classes`: the real classes where the search reads shifted ones, and the shift
    # (the junctions' colours are read as many levels up, `presets.shifted_severity`).
    real_classes: list | None = None
    shift: int = 0
    # The seconds its junctions cost the rider, which the router's own time leaves out
    # (`routemaker.junction_delay`, the owner, 2026-10-20: "Both", the time shown and the
    # route chosen): priced in `score` as that much quiet riding, at `junction_ranked_s`.
    junction_delay_s: float = 0.0
    # The same waits as the ranking counts them (`junction_delay.Wait.ranked_s`): a suburban
    # signal's twice, a crossing read as needing its beg button at two minutes below a stop
    # sign's price (the owner, 2026-11-08: "a 2x penalty but keep those numbers"; the button
    # price is switched off since 2026-11-10, `junction_delay.BUTTONS_PRICED`). None: the
    # waits shown (an analysis made without the reading).
    junction_ranked_s: float | None = None
    # The turns the router's directions give (`turns_of`), which the top of the slider ranks
    # at `TURN_RANK_S` each (`turn_m`), as the router's own cost already does below it.
    turns: int = 0
    # The same turns as the ranking weighs them, without the sharp extras: one each, and a turn
    # hard on the last one counts for more than one (`TurnReading.load`). None: `turns` (an
    # analysis made without the directions' turn types).
    turn_load: float | None = None
    # The seconds the turns lose to braking and speeding up again (`weigh_turns`), weighed by
    # the rider's sharp-turn weight (`turn_m`).
    turn_lost_s: float = 0.0
    # The sharp turns' and U-turns' extras, in turns (`TurnReading.sharp`), weighed by the
    # rider's sharp-turn weight (`turn_m`).
    turn_sharp: float = 0.0
    # The seconds its bends lose to slowing (`weigh_bends`), read where `Context.bend_weight` is
    # over 0. Not in `score`, where they would trade against traffic: `level3` counts them among
    # equally calm routes, and `core.bend_round` behind its traffic guard.
    bend_lost_s: float = 0.0
    bends: list[Bend] = field(default_factory=list)
    # The router's own time, seconds, and what its opened park walks and its paths with a
    # walker load add to it at their caps (`routemaker.walk_shared.shared_s`; also in `cost_s`,
    # as quiet riding).
    time_s: float = 0.0
    walk_shared_s: float = 0.0
    # What its sidewalk runs longer than a connector add to the router's time at
    # `sidewalks.SIDEWALK_SPEED_KMH`, seconds (`sidewalk_time_s`), and the same as metres of flat
    # riding at the ride's own speed: the owner, 2026-12-12, "Why doesn't default count that
    # time, that's the point of making it slower?". Counted, as the walk-shared seconds are, in
    # `cost_s` (so `score`) and in `door_s`, and the metres in the charged distance
    # (`charged_m`, so the top of the slider's `level3` and the worth rule) on every ride type.
    sidewalk_s: float = 0.0
    sidewalk_m: float = 0.0
    # The steep descents and bridges it rides (`routemaker.ice_spots.Spot`), read only on a
    # plan for possible ice or snow (`Context.ice`): priced in `ice_m`, and the search's
    # rounds look for a way round each (`ice_targets`). With snow priced, its long unpaved and
    # trail runs too (`ice_spots.snow_runs`).
    ice_found: list = field(default_factory=list)
    # What the ice and snow cost it, in metres of flat riding (`ice_spots`): descents, bridges,
    # riders' reports and, at the higher levels, snow by who clears the way (`read_ice`, the
    # one price every step of a plan for ice compares routes by). Counted in the score and
    # the charged distance (`priced_ice_m`); 0 on a plan not for ice.
    ice_m: float = 0.0
    # The snow's part of `ice_m`, metres of flat riding: not counted for a busier route
    # against this one (`snow_waived_m`).
    snow_m: float = 0.0
    # The unpaved ways' part of `snow_m`, never waived (`snow_waived_m`).
    snow_unpaved_m: float = 0.0
    # Its real metres of off-street trail and side path that paid the snow price (0 where snow
    # is not priced): what the guards read as exposure on a narrow-tire ride (`snow_exposure_m`).
    snow_path_m: float = 0.0
    # Its metres of very steep descent among `ice_found`, and of unpaved way: what a way round
    # the ice may not add (`ice_way_ok`). The unpaved metres are read on every plan: the
    # direct guard credits an off-road ride's (`routing._guard_worth`).
    very_steep_m: float = 0.0
    unpaved_m: float = 0.0
    # What its very steep descents cost a dry plan on a ride type warned of them and not
    # already priced for them (`Context.descent_hold`, `dry_descent_s`), metres of flat
    # riding: counted in the charged distance (`charged_m`), so the worth rule weighs a
    # descent against the miles a way round it adds. 0 on any other plan.
    descent_m: float = 0.0
    # Its crossings along a side path or a sidewalk that the junction model did not price
    # (`routemaker.sidepath_crossings`, the owner, 2026-12-11: "Fix those crossings"): how many,
    # their price in seconds of quiet riding, which `score` counts on every ride type, and the
    # same as metres of quiet riding at the ride's flat speed, which the second stress figure
    # counts (`second_m`), as it counts an orange junction's cost.
    sidepath_crossings: int = 0
    sidepath_crossing_s: float = 0.0
    sidepath_crossing_m: float = 0.0

    @property
    def ranked_turns(self) -> float:
        """The turns the ranking counts (`turn_load`)."""
        return float(self.turns) if self.turn_load is None else self.turn_load

    @property
    def ranked_delay_s(self) -> float:
        """The junction waits the ranking counts (`junction_ranked_s`)."""
        return self.junction_delay_s if self.junction_ranked_s is None else self.junction_ranked_s

    # Each piece's known hazard kinds, in the order of `pieces` (`route_hazards.kinds_of`), as
    # the reading priced them; the answer says them from here (audit S16). None: not read.
    hazard_kinds: list | None = None
    # Its scenic designations and stress adjustments as the stress query read them, only for
    # the pieces that have one ({index in `pieces`: ...}, `routing.Classes`), for the answer
    # (audit S17). None: not read.
    scenic: dict | None = None
    adjustments: dict | None = None
    # Its walker loads, the same way ({index in `pieces`: load}; `routing.walkers_read`), at the
    # ride's time (`walk_shared.loads_at`: all few outside the daytime).
    walkers: dict | None = None

    @property
    def rated_classes(self) -> list:
        """The classes as rated, never shifted: what the rider is shown."""
        return self.classes if self.real_classes is None else self.real_classes

    @property
    def rated_exposure_m(self) -> float:
        """`exposure_m` in rated metres, at a hill factor of 1: what the Traffic-wins guard
        compares (OWNER-DECISIONS 61, "Traffic wins" over hill avoidance; 409), so a route
        that leaves out a busy climb by riding more busy road is still busier."""
        return self.exposure_m if self.flat_exposure_m is None else self.flat_exposure_m

    @property
    def hill_exposure_m(self) -> float:
        """What the hill factor adds to `exposure_m` (409): the traffic weight x (hill
        factor - 1) x metres, at the ride's own exposure weights."""
        return 0.0 if self.flat_exposure_m is None else self.exposure_m - self.flat_exposure_m

    def score(self, ctx: Context) -> float:
        """The router's cost plus the extra price (see the module docstring), 30
        minutes for each pass through an Avoid-rated junction (308), a red junction's price
        of quiet riding for each one (`red_price_s`: RED_DETOUR_S easing up to
        RED_DETOUR_CALM_S at the calm end), with the router's own
        climbing charge swapped for the rider's (`hill_m`, 2026-10-23). The hill's
        share of the exposure (`hill_exposure_m`, 409) counts at the calm rate where it is
        over 1 and one for one below it, so it counts at every slider position, Default's
        too (the owner's Connecticut Avenue climb); a flat route scores as it did."""
        penalty = model.penalty_m(self.events) if self.events else 0.0
        hill = self.hill_exposure_m
        extra = (
            ctx.rate * (self.exposure_m - hill)
            + max(ctx.rate, 1.0) * hill
            + ctx.weight * penalty
            + self.hill_m
            + priced_ice_m(self, ctx)
            - self.router_climb_m
        )
        if self.lts2_weight > 0:
            # LTS 2's share of what a metre of LTS 3 adds in the router's own cost, at every
            # calm rate (the rate's own share is already in `exposure_m`), so the tiebreaker
            # does not drop away just above 80 on the slider, where the rate starts near 0.
            lts2 = self.lts2_m if self.rated_lts2_m is None else self.rated_lts2_m
            extra += self.lts2_weight * lts3_added_m(ctx) * lts2
        return (
            self.cost_s
            + ctx.quiet_cost * extra
            + avoid_model.penalty_s(self.avoid_passages)
            + QUIET_COST_FACTOR * ctx.wait_weight * self.ranked_delay_s
            + QUIET_COST_FACTOR * red_price_s(ctx) * red_count(self)
            # The crossings along a side path, at the same price on every ride type and slider
            # position: a hook does not depend on the traffic the rider tolerates.
            + QUIET_COST_FACTOR * self.sidepath_crossing_s
            # Each stretch of real LTS 4 ridden, entered at Avoid's entry charge, on a ride that
            # prices it as Avoid (Novice and Nervous; `presets.EXPOSURE_NOVICE`).
            + (presets.AVOID_ENTRY_PENALTY_S * self.lts4_entries if lts4_as_avoid(ctx) else 0.0)
            # Each metre of LTS 4.5 and Avoid over LTS 4's price, on every other ride.
            + ctx.quiet_cost * busy_extra_m(self, ctx)
        )

    @property
    def red_m(self) -> float:
        """The very high stress (red) junctions' summed cost, as metres of quiet
        riding (the junction model's own cost, 2,000 to 4,500 ft each); with a shift,
        the orange ones too (`presets.shifted_severity`)."""
        return junction_cost_m(self.events, "red", self.shift)

    @property
    def orange_m(self) -> float:
        """The higher stress (orange) junctions' summed cost, in the same unit."""
        return junction_cost_m(self.events, "orange", self.shift)

    @property
    def top_m(self) -> float:
        """The top figure of the ranking and of the LTS 4 hold: metres of LTS 4 and
        Avoid, plus the cost of the red junctions (OWNER-DECISIONS 259: "weight Very
        Stressful and LTS4 equally", in the junction's own cost), and the penalty of each
        Avoid-rated junction it passes (307: "kept in the stress order's top level ...
        above red"). A metre of LTS 4.5 or Avoid counts as LTS45_TOP_WEIGHT of LTS 4
        (`top_extra_m`), so this ranks routes and is not metres of road: `lts4_m` is."""
        return self.lts4_m + self.top_extra_m + self.red_m + self.avoid_junction_m

    @property
    def top_extra_m(self) -> float:
        """What the metres of LTS 4.5 and Avoid add to `top_m` over the same metres of LTS 4
        (`presets.LTS45_TOP_WEIGHT`). 0 on a ride that reads every road a level up (Novice and
        Nervous), whose "4.5" is a real 3.5 and whose LTS 4 and up are priced as Avoid."""
        if self.shift:
            return 0.0
        above = self.lts45_m + self.avoid_m - self.sidewalk_avoid_m
        return (presets.LTS45_TOP_WEIGHT - 1.0) * above

    @functools.cached_property
    def ridden_m(self) -> float:
        """The route's real metres: `length_m` is what the direct guard's credits change."""
        return sum(float(p.metres) for p in self.pieces)

    @property
    def second_m(self) -> float:
        """The second figure of the ranking (OWNER-DECISIONS 260: "Make LTS3 and
        orange crossing the same"): metres of LTS 3 plus the cost of the orange
        junctions, plus, on a ride that weighs LTS 2 (OWNER-DECISIONS 240 (A),
        FOLLOWUP-LTS2-WEIGHT), its metres of LTS 2 at that weight, and its crossings along a side
        path as metres of quiet riding (`sidepath_crossing_m`), as an orange junction counts."""
        crossings = self.sidepath_crossing_m
        return self.lts3_m + self.orange_m + self.lts2_weight * self.lts2_m + crossings

    def key(self, ctx: Context) -> tuple[float, float, float]:
        """What the top of the slider ranks by, least first (OWNER-DECISIONS
        258-263): the top figure, the second figure, and the distance as the Hills
        slider blends it (`level3`). The metres in the two figures are hill-weighted."""
        return (self.top_m, self.second_m, level3(self, ctx))

    @functools.cached_property
    def real_lts4_m(self) -> float:
        """Rated metres of real LTS 4, 4.5 and Avoid (`rated_classes`, never shifted, not
        hill-weighted): what a ride that prices them all as Avoid (`Exposure.lts4_as_avoid`)
        counts as its Avoid metres (`avoid_figure_m`)."""
        return sum(
            float(p.metres)
            for p, c in zip(self.pieces, self.rated_classes, strict=False)
            if c[0] in AVOID_TIERS
        )

    @functools.cached_property
    def lts4_entries(self) -> int:
        """How many times the route enters a stretch of real LTS 4 or 4.5 that it rides, not
        one it only crosses: each is charged AVOID_ENTRY_PENALTY_S on a ride that prices them
        as Avoid (`Exposure.lts4_as_avoid`), as the router charges each entry onto an Avoid
        way (`presets.AVOID_ENTRY_PENALTY_S`). A stretch all of Avoid already pays the router's
        own charge and is not counted again; one at the route's start is not entered. Ridden,
        as Novice's walks read it: `novice_walks.MIN_M` long, or `novice_walks.ALONG_MIN_M`
        along the road's own carriageway (`novice_walks.ALONG_USES`) and at least half of it
        (`novice_walks.rides_along`)."""
        count = 0
        run: list[tuple] = []
        entered = False

        def close() -> None:
            nonlocal count
            if not entered or not any(c[0] == "4" for _p, c in run):
                return
            metres = sum(float(p.metres) for p, _c in run)
            along = sum(
                float(p.metres)
                for p, _c in run
                if getattr(p, "use", "") in novice_walks.ALONG_USES and getattr(p, "names", ())
            )
            # Along the road as `novice_walks.rides_along` reads it: ALONG_MIN_M of the road's
            # own carriageway, and at least half the stretch.
            if metres >= novice_walks.MIN_M or (
                along >= novice_walks.ALONG_MIN_M and along * 2 >= metres
            ):
                count += 1

        for i, (p, c) in enumerate(zip(self.pieces, self.rated_classes, strict=False)):
            if c[0] in AVOID_TIERS:
                if not run:
                    entered = i > 0
                run.append((p, c))
                continue
            if run:
                close()
                run = []
        if run:
            close()
        return count

    @functools.cached_property
    def above_lts4_m(self) -> float:
        """Rated metres of real LTS 4.5 and Avoid (`rated_classes`), not hill-weighted."""
        return sum(
            float(p.metres)
            for p, c in zip(self.pieces, self.rated_classes, strict=False)
            if c[0] == "5" or _is_lts45(c)
        )


def _is_lts45(cls) -> bool:
    return cls[0] == "4" and bool(getattr(cls, "half", False))


def busy_extra_m(read: Analysis, ctx: Context) -> float:
    """What the route's LTS 4.5 and Avoid cost over LTS 4's price, metres of quiet riding:
    `presets.LTS45_EXTRA_QUIET_M` a metre, below the top of the slider. At the top the stress
    order and the worth rule's own weight carry it (`Analysis.top_extra_m`,
    `presets.LTS45_WORTH_WEIGHT`). Nothing on Novice and Nervous, which price LTS 4 and up as
    Avoid already (`presets.Exposure.lts4_as_avoid`).

    A route past `lts45_detour_limit_m` of the plan's first (`Context.lts45_first`) costs that
    route's extra whatever it rides, so leaving LTS 4.5 saves it nothing."""
    if ctx.maxcalm or read.shift or lts4_as_avoid(ctx):
        return 0.0
    measured = ctx.lts45_first if past_lts45_limit(read, ctx) else read
    return presets.LTS45_EXTRA_QUIET_M * measured.above_lts4_m


# How much longer a way round LTS 4.5 may make the route (the owner, 2026-12-31, "Keep 20, limit
# the detour": with none, Easton to Cambridge on Everyday went from 20.5 to 36 mi): a quarter
# of its length, or a mile where that is more, so a short trip may still leave a bad road. The
# figures are our defaults, unmeasured against riders.
LTS45_DETOUR_SHARE = 0.25
LTS45_DETOUR_FLOOR_M = 1609.344


def lts45_detour_limit_m(length_m: float) -> float:
    """The longest a way round LTS 4.5 may be, for a route of this length that rides it."""
    return length_m + max(LTS45_DETOUR_SHARE * length_m, LTS45_DETOUR_FLOOR_M)


def hold_lts45(ctx: Context, first: Analysis) -> None:
    """Measure the detour limit from `first`, unless the plan has a route to measure it from. One
    route for the whole plan: held pair by pair, each step could add another quarter."""
    if ctx.lts45_first is None:
        ctx.lts45_first = first


def past_lts45_limit(read: Analysis, ctx: Context) -> bool:
    """Whether the route is past the detour limit of the one it is measured from."""
    first = getattr(ctx, "lts45_first", None)
    return first is not None and read.ridden_m > lts45_detour_limit_m(first.ridden_m)


def lts45_extra_off_m(one: Analysis, other: Analysis, ctx: Context) -> tuple[float, float]:
    """What each route's `busy_extra_m` is left out by when the two are weighed: all of it where
    one of them is past the detour limit. That one may still win as it did before LTS 4.5 had a
    price (charged for LTS 4.5 it does not ride, it lost to a route that rides some: Virginia
    Beach to Norfolk on Everyday)."""
    if not (past_lts45_limit(one, ctx) or past_lts45_limit(other, ctx)):
        return 0.0, 0.0
    return busy_extra_m(one, ctx), busy_extra_m(other, ctx)


def lts45_answers_to(longer: Analysis, kept: Analysis, ctx: Context) -> Analysis | None:
    """The route `longer`, past the detour limit, must beat as well as `kept`: the one the limit
    is measured from, where the price put `kept`, within the limit, in its place. Else a route
    the price brought in lets in one past the limit. None where `kept` alone decides."""
    first = getattr(ctx, "lts45_first", None)
    if first is None or first is kept or not past_lts45_limit(longer, ctx):
        return None
    if past_lts45_limit(kept, ctx) or busy_extra_m(kept, ctx) >= busy_extra_m(first, ctx):
        return None
    return first


def lts45_held(ctx: Context, one: Analysis, other: Analysis) -> Context:
    """`ctx`, or where it has no route to measure the detour limit from (a long plan as a
    whole, a ladder of routes) one that measures it from the shorter of these two."""
    if getattr(ctx, "lts45_first", None) is not None or not (
        busy_extra_m(one, ctx) or busy_extra_m(other, ctx)
    ):
        return ctx
    held = dataclasses.replace(ctx)
    hold_lts45(held, min(one, other, key=lambda read: read.ridden_m))
    return held


def lts45_stretches(pieces: Sequence, classes: Sequence) -> list[tuple[int, int]]:
    """The stretches of real LTS 4.5 the route rides, each (first piece, past the last piece):
    what the router is asked for a way round (`_off_lts45`). Ridden, not crossed, as
    `Analysis.lts4_entries` reads it. A break shorter than a crossing (`novice_walks.MIN_M`)
    does not end a stretch."""
    found: list[tuple[int, int]] = []
    # The stretch being read: its first piece, past its last, its metres and those of them
    # along the road's own carriageway, and the break since.
    first = last = -1
    metres = along = gap = 0.0

    def close() -> None:
        if metres >= novice_walks.MIN_M or (
            along >= novice_walks.ALONG_MIN_M and along * 2 >= metres
        ):
            found.append((first, last))

    for i, (p, c) in enumerate(zip(pieces, classes, strict=False)):
        if not _is_lts45(c):
            gap += float(p.metres)
            continue
        if first < 0 or gap >= novice_walks.MIN_M:
            if first >= 0:
                close()
            first, metres, along = i, 0.0, 0.0
        last, gap = i + 1, 0.0
        metres += float(p.metres)
        if getattr(p, "use", "") in novice_walks.ALONG_USES and getattr(p, "names", ()):
            along += float(p.metres)
    if first >= 0:
        close()
    return found


# The real levels a ride that prices LTS 4 and up as Avoid (`presets.Exposure.lts4_as_avoid`,
# Novice and Nervous) counts as Avoid: LTS 4, 4.5 (a half step of "4") and Avoid.
AVOID_TIERS = frozenset({"4", "5"})
# The junction movements that put the rider onto or along the road an event is about
# (`routemaker.intersections.cost_of`): a turn or a join onto it, riding along it past its side
# streets, or turning off it. A crossing of it is not riding on it, and keeps the price the
# junction model and the ride's shift give it.
AVOID_MOVES = frozenset(
    {"left_onto", "right_onto", "straight_onto", "along", "left_from", "right_from"}
)


def lts4_as_avoid(ctx) -> bool:
    """Whether the plan's ride prices real LTS 4 and up as Avoid (`presets.Exposure.lts4_as_avoid`:
    Novice and Nervous); False for a context that carries no exposure."""
    exposure = getattr(ctx, "exposure", None)
    return bool(getattr(exposure, "lts4_as_avoid", False))


def avoid_figure_m(read: Analysis, ctx: Context) -> float:
    """On a ride that prices real LTS 4 and up as Avoid (`presets.Exposure.lts4_as_avoid`), the
    route's Avoid as one figure, in metres: its real LTS 4, 4.5 and Avoid metres
    (`Analysis.real_lts4_m`), the entry charge of each stretch of them ridden
    (`Analysis.lts4_entries`) and each Avoid-rated junction's penalty as quiet metres, and the
    junction cost of each movement onto or along a real LTS 4 or worse road (`AVOID_MOVES`)."""
    entries_m = (
        read.lts4_entries * presets.AVOID_ENTRY_PENALTY_S / ctx.quiet_cost
        if ctx.quiet_cost > 0
        else 0.0
    )
    moves_m = (
        sum(
            e.cost_ft
            for e in read.events or ()
            if e.kind in AVOID_MOVES and (e.crossed_tier or 0) >= 4
        )
        / model.FEET_PER_METRE
    )
    return read.real_lts4_m + entries_m + read.avoid_junction_m + moves_m


def avoid_removed(shorter: Analysis, longer: Analysis, ctx: Context) -> bool:
    """Whether `longer` takes real LTS 4 and up off `shorter` on a ride that prices them as
    Avoid (Novice and Nervous; Stephen, 2026-12-11: "Only for LTS3, treat LTS4+ like Avoid for
    Novice"): less Avoid by `avoid_figure_m` than the top figure's tie step (`MAXCALM_STEPS`),
    and no more of its metres than that step. Such a way round is always worth its miles
    (`worth_it`), however long: only the plan's time and its asks bound it. Never on another
    ride."""
    if not lts4_as_avoid(ctx):
        return False
    step = MAXCALM_STEPS[0]
    if longer.real_lts4_m > shorter.real_lts4_m + step:
        return False
    return avoid_figure_m(shorter, ctx) - avoid_figure_m(longer, ctx) > step


def lts3_added_m(ctx: Context) -> float:
    """What a metre of LTS 3 adds in the router's own cost at this request's `use_roads`,
    in metres of quiet street: the graded-stress model's added cost (`calm.added_cost`,
    the middle of the five road types) over a quiet metre's (`QUIET_COST_FACTOR`), about
    4 at 80 on the slider. The score's LTS 2 term (FOLLOWUP-LTS2-WEIGHT review: Cargo with
    passengers starts at 80, where the rate is 0, so the weight never priced a route there;
    at every calm rate since 2026-11-14) charges a metre of LTS 2 the ride's share of it: a
    quarter on the rides that weigh LTS 2 (OWNER-DECISIONS 240 (A)), about 1 quiet metre at
    80, and `presets.LTS2_TIEBREAK` (0.03) on every other ride, about 0.12. The router's
    requests are unchanged; only the choice among the routes it returns."""
    options = ctx.costing.get("bicycle") or {}
    lts3, _lts4 = calm.added_cost(options.get("use_roads", VALHALLA_DEFAULT_USE_ROADS))
    return lts3 / QUIET_COST_FACTOR


def level3(read: Analysis, ctx: Context) -> float:
    """The third level, least first: the distance with its climbing counted as the flat
    riding it is worth (`charged_m`; OWNER-DECISIONS 262's effort-equivalent distance, made
    the climb's time plus the slider's steepness penalty on 2026-10-23). On Mountain Goat
    more effort is better: `Context.hills_seek_weight` (the slider's position over 100 at
    the top of the stress slider, `routing.plan`) takes that share of the effort off, so
    between equally calm routes the one that climbs more ranks first; the stress levels
    above it and the target are unchanged (OWNER-DECISIONS 298(3), "Keep stress order +
    target (Recommended)"). The target distance is in actual metres, not these."""
    effort = read.effort_m or read.length_m
    return (
        charged_m(read, ctx)
        - ctx.hills_seek_weight * effort
        + delay_m(read, ctx)
        + turn_m(read, ctx)
        + (QUIET_COST_FACTOR * bend_s(read, ctx) / ctx.quiet_cost if ctx.quiet_cost > 0 else 0.0)
    )


# Valhalla's maneuver types that are turns: slight, plain and sharp right (9 to 11), the two
# U-turns (12, 13) and sharp, plain and slight left (14 to 16). A turn "to stay on" a trail is
# one of these too, which the router's `maneuver_penalty` (charged only where the name
# changes) does not price.
TURN_MANEUVERS = frozenset(range(9, 17))
# What one turn costs in the calm search's ranking (above `presets.STRESS_TODAYS_TOP`, where
# the router's own turn charge rises too), seconds of quiet riding:
# `presets.CALM_MANEUVER_PENALTY_S`, the charge the router makes there (our default, not
# measured). At or below the old top the ranking adds nothing for turns unless
# `presets.TURN_CHARGE_EVERY_SETTING` is on (owner decision 254, "every preset"). The owner,
# 2026-11-10: "Trailmaxxing seems to cause a lot of fiddly turns when there's an easy road
# nearby".
TURN_RANK_S = presets.CALM_MANEUVER_PENALTY_S


# Sharp turns and turns hard on the last one (the owner, 2026-11-20: "see if you can find ways
# to further penalize repeated sharp turns"). Each counts as one turn more in the ranking
# (jogs in `TurnReading.load`, sharp and U-turn extras in `TurnReading.sharp`, weighed by the
# rider's sharp-turn weight; `turn_load` is the two together); the turns shown stay a plain
# count. A sharp turn (Valhalla's sharp right and
# sharp left, 11 and 14) slows the rider almost to a stop and turns them across their own
# line; a U-turn (12, 13) counts two more. A turn within JOG_M of the turn before it is a jog:
# Ride says the two as one cue (frontend `navigate.ts`, cue cards' `JOG_M`), and the rider
# has the second to find before they are up to speed from the first. Our defaults, not
# measured.
SHARP_TURNS = frozenset({11, 14})
U_TURNS = frozenset({12, 13})
SHARP_TURN_EXTRA = 1.0
U_TURN_EXTRA = 2.0
JOG_M = 100.0
JOG_TURN_EXTRA = 1.0


# What a turn costs in speed (the owner, 2026-11-20: "Turns should be penalised by turning
# speed/estimated time. Road bikes that go at 20 miles an hour really don't like them. However
# switchbacks on climbs are less of an issue, due to the lower speed, at least uphill"). A
# rider takes a turn no faster than its cornering speed, sqrt(g x radius x tan(lean)), so one
# arriving faster brakes down to it and speeds up again after: the time that loses against
# riding straight on is (v_in - v_c)^2 / (2 b v_in) + (v_out - v_c)^2 / (2 a v_out). The
# speeds in and out are the router's own over the stretch before the turn and the one after
# it (`length` / `time`), so they hold the ride type's pace, the rider's own and the hills: a
# climb's switchback costs nothing, the same turn at the foot of a descent a lot. The ranking
# prices those seconds at the ride's sharp-turn weight (`Context.sharp_weight`: three times on
# Road Bike, the rider's "Sharp turns" from 0 to 5), and a turn the rider reaches no
# faster than its cornering speed counts as a plain turn, without the sharp, U-turn or jog
# extras. A turn at a junction that already has a wait (a stop, a signal, a give-way; within
# `junction_delay.MERGE_M`) loses nothing more: the wait prices the slowing. A speed is read
# only off a stretch of TURN_SPEED_MIN_M or more, since a maneuver's time holds the router's
# own seconds for the turn that starts it and a short one reads slow; a turn with no speed read
# keeps its extras and loses nothing on that side. Braking and pick-up are the junction
# model's (`junction_delay.YIELD_DELAY_S`); the path radius by Valhalla's turn type and the
# comfortable lean (`routemaker.bends`) are our defaults, not measured.
TURN_RADIUS_M = {9: 30.0, 16: 30.0, 10: 10.0, 15: 10.0, 11: 5.0, 14: 5.0, 12: 2.5, 13: 2.5}
TURN_SPEED_MIN_M = JOG_M


def corner_speed_ms(kind: int) -> float:
    """The speed a turn of Valhalla type `kind` is ridden at (`TURN_RADIUS_M`)."""
    return bends.corner_ms(TURN_RADIUS_M[kind])


def turn_lost_s(kind: int, in_ms: float | None, out_ms: float | None) -> float:
    """The seconds a turn loses against riding straight on: braking from `in_ms` to its
    cornering speed and speeding up again to `out_ms` (0 for a speed not known)."""
    return bends.slowing_s(corner_speed_ms(kind), in_ms, out_ms)


@dataclass(frozen=True)
class TurnReading:
    """A trip's turns as the ranking weighs them: `load` in turns (one each, and the jogs'
    extras), `sharp` the sharp turns' and U-turns' extras in turns, `lost_s` in seconds. The
    rider's sharp-turn weight (`Context.sharp_weight`) scales `sharp` and `lost_s`."""

    load: float = 0.0
    sharp: float = 0.0
    lost_s: float = 0.0


def _speed_ms(maneuver: dict, to_metres: float) -> float | None:
    seconds = float(maneuver.get("time") or 0.0)
    metres = float(maneuver.get("length") or 0.0) * to_metres
    if seconds <= 0 or metres < TURN_SPEED_MIN_M:
        return None
    return metres / seconds


def _at_a_wait(
    shape: list[tuple[float, float]], maneuver: dict, waits: Sequence[tuple[float, float]]
) -> bool:
    """Whether the turn `maneuver` starts within MERGE_M of a junction's wait."""
    index = maneuver.get("begin_shape_index")
    if not waits or index is None or not 0 <= index < len(shape):
        return False
    here = shape[index][:2]
    reach = junction_delay.MERGE_M
    # A wait further off than that in latitude alone (a degree is over 111 km) is not measured:
    # a long route has hundreds of waits for each of its hundreds of turns.
    lat, near = here[1], (reach + 1.0) / 111_000.0
    return any(abs(w[1] - lat) <= near and haversine_lonlat(here, w) <= reach for w in waits)


def weigh_turns(trip: dict, waits: Sequence[tuple[float, float]] = ()) -> TurnReading:
    """The trip's turns as the ranking weighs them: `load`, one each (`turns_of`) plus
    JOG_TURN_EXTRA for one; `sharp`, SHARP_TURN_EXTRA for a sharp one and U_TURN_EXTRA for a
    U-turn (weighed apart, at the sharp-turn weight); JOG_TURN_EXTRA applies to a turn
    within JOG_M of the turn before it on the same leg, except where the rider reaches the turn
    no faster than its cornering speed; and the seconds the turns lose (`turn_lost_s`), none
    at a junction with a wait (`waits`, lon and lat)."""
    to_metres = 1609.344 if trip.get("units") == "miles" else 1000.0
    load = sharp = lost = 0.0
    for leg in trip.get("legs") or []:
        maneuvers = leg.get("maneuvers") or []
        shape = routing.decode_polyline6(leg["shape"]) if waits and leg.get("shape") else []
        since_m: float | None = None
        for index, maneuver in enumerate(maneuvers):
            kind = maneuver.get("type")
            if kind in TURN_MANEUVERS:
                load += 1.0
                in_ms = _speed_ms(maneuvers[index - 1], to_metres) if index else None
                slow = in_ms is not None and in_ms <= corner_speed_ms(kind)
                if not slow:
                    if kind in SHARP_TURNS:
                        sharp += SHARP_TURN_EXTRA
                    elif kind in U_TURNS:
                        sharp += U_TURN_EXTRA
                    if since_m is not None and since_m < JOG_M:
                        load += JOG_TURN_EXTRA
                if not _at_a_wait(shape, maneuver, waits):
                    lost += turn_lost_s(kind, in_ms, _speed_ms(maneuver, to_metres))
                since_m = 0.0
            if since_m is not None:
                since_m += float(maneuver.get("length") or 0.0) * to_metres
    return TurnReading(load=load, sharp=sharp, lost_s=lost)


@dataclass(frozen=True)
class Bend:
    """A bend the ride slows for: where, and the seconds it loses taken by itself."""

    lon: float
    lat: float
    lost_s: float


def weigh_bends(
    trip: dict, flat_ms: float, waits: Sequence[tuple[float, float]] = ()
) -> tuple[float, list[Bend]]:
    """The seconds the trip loses slowing for bends (`routemaker.bends`), and the bends it
    slows for. Each stretch of the directions is read at the router's own speed over it
    (`_speed_ms`), so a climb's switchback costs little and the same bend on a descent a lot;
    `flat_ms` where a stretch gives none. A bend within `junction_delay.MERGE_M` of a turn or of
    a wait (`waits`, lon and lat) is left to them: the slowing there is priced already."""
    to_metres = 1609.344 if trip.get("units") == "miles" else 1000.0
    reach = junction_delay.MERGE_M
    total = 0.0
    found: list[Bend] = []
    for leg in trip.get("legs") or []:
        shape = [p[:2] for p in routing.decode_polyline6(leg["shape"])] if leg.get("shape") else []
        if len(shape) < 3:
            continue
        per_lon = 111_320.0 * math.cos(math.radians(shape[0][1]))
        plane = [(lon * per_lon, lat * 110_540.0) for lon, lat in shape]
        last = len(shape) - 1
        stretches: list[tuple[int, int, float]] = []
        # The turns and waits that price a bend beside them.
        priced = [(lon * per_lon, lat * 110_540.0) for lon, lat in waits]
        for maneuver in leg.get("maneuvers") or []:
            begin, end = maneuver.get("begin_shape_index"), maneuver.get("end_shape_index")
            if begin is None or end is None or not 0 <= begin <= end <= last:
                continue
            if maneuver.get("type") in TURN_MANEUVERS:
                priced.append(plane[begin])
            if end > begin:
                stretches.append((begin, end, _speed_ms(maneuver, to_metres) or flat_ms))
        stretches = stretches or [(0, last, flat_ms)]
        kept: list[int] = []
        for begin, end, _ms in stretches:
            kept += [i for i in bends.simplify(plane, begin, end) if not kept or i > kept[-1]]
        corners = bends.corners(plane, kept)
        fastest = max(ms for _b, _e, ms in stretches)
        for at, corner in list(corners.items()):
            x, y = plane[kept[at]]
            if corner >= fastest or any(
                abs(px - x) <= reach and math.hypot(px - x, py - y) <= reach for px, py in priced
            ):
                del corners[at]
        for begin, end, ms in stretches:
            low, high = bisect.bisect_left(kept, begin), bisect.bisect_right(kept, end)
            here = {at - low: v for at, v in corners.items() if low <= at < high and v < ms}
            if not here:
                continue
            total += bends.lost_s([plane[i] for i in kept[low:high]], here, ms)
            found += [
                Bend(*shape[kept[low + at]], bends.slowing_s(v, ms, ms))
                for at, v in here.items()
                # One where two stretches meet is the later's.
                if low + at < high - 1 or end == last
            ]
    return total, found


def bend_s(read: Analysis, ctx: Context) -> float:
    """The route's sharp bends as seconds of quiet riding, at the rider's weight."""
    return ctx.bend_weight * read.bend_lost_s


def turn_load(trip: dict) -> float:
    """The trip's turns in turns as the ranking weighs them at a sharp-turn weight of 1
    (`weigh_turns`)."""
    read = weigh_turns(trip)
    return read.load + read.sharp


def turns_of(trip: dict) -> int:
    """The turns in a trip's directions (`TURN_MANEUVERS`), every leg."""
    return sum(
        1
        for leg in trip.get("legs") or []
        for maneuver in leg.get("maneuvers") or []
        if maneuver.get("type") in TURN_MANEUVERS
    )


def turn_m(read: Analysis, ctx: Context) -> float:
    """The route's turns as metres of quiet riding, at `TURN_RANK_S` a turn and the rate
    `delay_m` prices a second at, so between routes equally calm the one with fewer turns
    ranks first. At every position with `presets.TURN_CHARGE_EVERY_SETTING` (owner decision
    254's "every preset"), so repeats, dodges and loop way-backs weigh turns too; with it off,
    only where the calm search runs (above `presets.STRESS_TODAYS_TOP`, the same positions the
    router's turn charge rises at), and 0 at or below it. The rider's "Fewer turns"
    (`Context.fewer_turns`) ranks them everywhere at `presets.FEWER_TURNS_PENALTY_S`, and a ride
    type whose router charges more a turn (Group Ride's and Road Bike's 30 s) at its own. The
    turns are counted as `turn_load` weighs them (`Analysis.ranked_turns`): a sharp turn, a
    U-turn or a jog counts for more than one; and the seconds they lose to braking and speeding
    up again (`Analysis.turn_lost_s`) are added. The sharp turns' extras and the lost seconds
    are weighed by the rider's sharp-turn weight (`Context.sharp_weight`). The rider's "Turns"
    (`Context.turn_cost_s`) is a plain turn's price, and scales the rest with it."""
    if ctx.quiet_cost <= 0:
        return 0.0
    turns = read.ranked_turns
    if ctx.turn_cost_s is not None:
        rest = TURN_RANK_S * read.turn_sharp + read.turn_lost_s
        seconds = ctx.turn_cost_s * turns + ctx.turn_scale * ctx.sharp_weight * rest
        return QUIET_COST_FACTOR * seconds / ctx.quiet_cost
    if ctx.fewer_turns:
        per_turn_s = presets.FEWER_TURNS_PENALTY_S
    elif not presets.TURN_CHARGE_EVERY_SETTING and not ctx.maxcalm and ctx.rate <= 0:
        return 0.0
    else:
        per_turn_s = TURN_RANK_S
    # A ride type whose router charges more (Group Ride's and Road Bike's 30 s) ranks each turn
    # at its own charge, as the dodge pass does (`dedodge.turn_lts3_m`). The sharp turns' extras
    # keep the price above, so the ride type's sharp-turn weight is not counted twice over.
    own_s = max(per_turn_s, float((ctx.costing.get("bicycle") or {}).get("maneuver_penalty") or 0))
    sharp = ctx.sharp_weight
    seconds = own_s * turns + per_turn_s * sharp * read.turn_sharp + sharp * read.turn_lost_s
    return QUIET_COST_FACTOR * seconds / ctx.quiet_cost


def delay_m(read: Analysis, ctx: Context) -> float:
    """The route's junction delay (`Analysis.junction_delay_s`) as metres of quiet riding,
    the rate `score` prices it at, so the top of the slider weighs it too: between equally
    calm routes, the one with fewer stops ranks first. Road Bike weighs it three times
    (`Context.wait_weight`)."""
    if ctx.quiet_cost <= 0:
        return 0.0
    return QUIET_COST_FACTOR * ctx.wait_weight * read.ranked_delay_s / ctx.quiet_cost


def stop_wait_s_per_ft(ctx: Context) -> float | None:
    """What a foot of the junction model's cost is worth in the ranking, as seconds of
    junction waiting (`score`: the model's feet at `ctx.weight` and `quiet_cost` a metre, a
    wait at QUIET_COST_FACTOR and `wait_weight` a second): a crossing read as needing its beg
    button is held below a stop sign across the same road in these units
    (`junction_delay.signal_wait`; the owner, 2026-11-08). None where neither prices."""
    per_wait_s = QUIET_COST_FACTOR * ctx.wait_weight
    if per_wait_s <= 0 or ctx.quiet_cost <= 0:
        return None
    return ctx.quiet_cost * ctx.weight / model.FEET_PER_METRE / per_wait_s


def charged_m(read: Analysis, ctx: Context) -> float:
    """The distance the 268 charge weighs (`distance_charge_m`'s `blended_m`): the actual
    distance plus what its climbing is worth in flat metres (`Analysis.hill_m`: the time it
    takes and the slider's share of its steepness penalty; the owner, 2026-10-23, "Below LT1
    you can basically downshift and chill, so it's essentially the same as a slightly longer
    flat piece"), as in `level3`, but without the seek half's credit for effort. Seeking
    climbs changes only the tiebreak, never how many miles a stress saving buys
    (OWNER-DECISIONS 298(3), "Seeking hills changes only the effort tiebreak"; the
    release re-check's S1: with the credit in, a longer, hillier route was charged
    nothing and any stress saving was worth it)."""
    return read.length_m + read.hill_m + priced_ice_m(read, ctx) + read.descent_m + read.sidewalk_m


def priced_ice_m(read: Analysis, ctx: Context) -> float:
    """The ice and snow price the score and the charged distance count (`Analysis.ice_m`,
    from `read_ice`): all of it, at every step that compares routes on a plan for ice. The
    calm search counted none of it until 2026-12-10 (the all-types panel, B2: Novice,
    Tenleytown to Georgetown at "likely", took a router alternative with 337 m of LTS 3 and
    two 8% descents on the dry score, and nothing after it priced the route it had left)."""
    return read.ice_m


@dataclass(frozen=True)
class IceRead:
    """What a route pays a plan for ice (`read_ice`): its steep descents and bridges, the
    riders' reports on it, its metres by snow price, its long snow runs, and the whole
    price in seconds of flat riding, already weighed by how likely the ice is."""

    icy: list
    reported: list
    snow_m: dict
    snow_runs: list
    seconds: float
    # The snow's part of `seconds` (`snow_waived_m`).
    snow_s: float = 0.0
    # The unpaved ways' part of `snow_s`, which is never waived (`snow_waived_m`).
    snow_unpaved_s: float = 0.0


def read_ice(
    profile,
    pieces,
    classes,
    line,
    ice: float,
    snow: bool,
    reports: tuple = (),
    plowed=None,
    snow_scale: float = 1.0,
) -> IceRead:
    """The one ice price of a plan (the all-types panel of 2026-12-10, B2: the first choice
    priced descents only, the direct guard's reading descents, bridges and snow, the calm
    search nothing). Every step that compares routes on a plan for ice reads it here: the
    choice among the router's routes (`routing.ice_reader`), the direct guard's and the
    search's readings (`analyse`). `profile`: the trip's grades (`routing.grade_profile`);
    `classes`: the pieces' rated classes, never shifted; `line`: the trip's points; `ice`:
    the plan's weight (`ice_spots.scale`); `snow`: off on Mountain Bike, which snow does not
    price (the owner, 2026-12-10: fat bikes ride snow); `snow_scale`: the ride type's own
    multiple of the snow price, by tire (`presets.snow_scale`; the round-7 panel of
    2026-12-11, C: one price for every tire left 25 mm slicks on 17.8 km of snowed trail)."""
    reported = ice_spots.reported(line, reports) if reports else []
    plowed_on = plowed_rules.on_pieces(pieces, plowed) if plowed else None
    icy = ice_spots.descents(profile, plowed_on) + ice_spots.bridges(pieces)
    # Snow on the ground, by who clears the way.
    snow_at = ice_spots.snow_weight(ice) * max(snow_scale, 0.0) if snow else 0.0
    snow_m = ice_spots.snow_metres(pieces, classes) if snow_at else {}
    snow_s = snow_at * ice_spots.snow_s(snow_m)
    unpaved = {ice_spots.UNPAVED: snow_m.get(ice_spots.UNPAVED, 0.0)}
    snow_unpaved_s = snow_at * ice_spots.snow_s(unpaved)
    seconds = (
        ice_spots.spots_s(icy, ice)
        + ice_spots.report_s(reported)
        + snow_s
        # In a DC storm, the ways not shown plowed (the owner, 2026-12-09: "most commute
        # traffic stops and travel is mostly done by locals"). Held for now: `unplowed_m`
        # is 0 while `plowed.UNPLOWED_PRICED` is off.
        + ice * plowed_rules.UNPLOWED_S_PER_M * plowed_rules.unplowed_m(pieces, plowed)
    )
    return IceRead(
        icy,
        reported,
        snow_m,
        ice_spots.snow_runs(pieces, classes) if snow_at else [],
        seconds,
        snow_s,
        snow_unpaved_s,
    )


def snow_waived_m(read: Analysis, against: Analysis, ctx: Context) -> float:
    """The metres of `read`'s ice price left out where it is weighed against `against`: the
    snow it pays over `against`, where `against` is the busier of the two at the rider's own
    stress weights (`busier_than`). The snow price moves a route off a trail or a side path
    onto streets about as calm, never onto busier ones: a street's own snow is not priced
    (`plowed.UNPLOWED_PRICED` is held), so against a busier street the trail's would be
    charged alone (the round-3 retest of 2026-12-10: Novice, Tenleytown to Georgetown at
    "likely", left the trail route for one with 361 m of LTS 3 and 137 m of LTS 4, the
    direct guard weighing the trail's snow as extra miles). Descents, bridges and riders'
    reports are counted between any two routes, as before. No new figure: the guard is the
    search's own.

    Bounded since the residual panel of 2026-12-11 (r5, cross-cutting 1: snowy dirt towpaths
    kept on Default, Low stress, Trailmaxxing, Road Bike, Gravel and Group Ride, Bethesda to
    Georgetown and Rockville to Poolesville among them, because all the snow was waived
    against any route a little busier):
    - never the unpaved share (`Analysis.snow_unpaved_m`): the waiver's reason, that a
      street's own snow is not priced, covers a trail against a street, not dirt against a
      paved way. Only the trail and side-path snow `read` pays over `against` is waived;
    - at most what the stress `read` saves over `against` buys by the worth rule
      (`stress_saved_m` x `worth_ratio`, the metres a route may add for that saving), so a
      route a little busier waives a little snow, not all of it. A price, never a closure.

    On a narrow-tire ride the stress `read` saves is less the snowed trail and side path it
    rides over `against`, which `busier_than` counts as exposure on its own side
    (`snow_path_exposure_m`; the review of PR #1655): a street 100 m busier than 4 km of
    snowed trail waives 100 m of the trail's snow, where the whole of it was waived as soon
    as the street was past the tolerance. Nothing changes on a calm type (0 there).

    On a ride that reads every road a level up (`Exposure.shift`: Novice and Nervous) the
    stress that buys the waiver is never more than the stress really saved, by the rated
    levels (`real_stress_m`): to such a ride an LTS 2 street reads as LTS 3 and so as
    "busier" than a trail, but it is a street about as calm, the very one the snow price is
    meant to move a route onto. The r8 panel of 2026-12-11 (Novice 1): Tenleytown to
    Georgetown at "likely" left Woodley Road (LTS 2) for 3,354 m more snowed trail, a descent
    at 8% on it, and 1.19 mi more, the trail's snow waived against the street; both routes
    have 13 m of rated LTS 3 and none of LTS 4. No new number."""
    more = read.snow_m - against.snow_m
    paved_more = (read.snow_m - read.snow_unpaved_m) - (against.snow_m - against.snow_unpaved_m)
    waivable = min(more, paved_more)
    if waivable <= 0 or not busier_than(against, read, ctx):
        return 0.0
    as_exposure = snow_path_exposure_m(read, ctx) - snow_path_exposure_m(against, ctx)
    saved = stress_saved_m(against, read, ctx) - max(as_exposure, 0.0)
    if read.shift or against.shift:
        # A ride that reads every road a level up: only the stress really saved waives snow.
        saved = min(saved, real_stress_m(against) - real_stress_m(read))
    return min(waivable, max(saved, 0.0) * worth_ratio(ctx))


def real_stress_m(read: Analysis) -> float:
    """A route's stress as rated, never shifted, in metres of LTS 3 at WORTH_WEIGHTS: its
    rated LTS 3, LTS 4 and Avoid metres (a half step halfway to the next weight; LTS 2.5 is
    not LTS 3), its red junctions' cost at the LTS 4 weight and its orange ones' at the LTS 3
    weight as the map draws them, and each Avoid-rated junction's penalty. Not hill-weighted.
    What `snow_waived_m` bounds the waiver by on a ride that reads every road a level up
    (Novice and Nervous)."""
    w = WORTH_WEIGHTS
    full = {"3": w.lts3, "4": w.lts4, "5": w.avoid}
    half = {"3": (w.lts3 + w.lts4) / 2, "4": (w.lts4 + w.avoid) / 2}
    metres = 0.0
    for piece, cls in zip(read.pieces, read.rated_classes, strict=False):
        weights = half if getattr(cls, "half", False) and cls[0] in half else full
        metres += weights.get(cls[0], 0.0) * float(piece.metres)
    return (
        metres
        + w.lts4 * junction_cost_m(read.events, "red")
        + w.lts3 * junction_cost_m(read.events, "orange")
        + read.avoid_junction_m
    )


def snow_path_exposure_m(read: Analysis, ctx: Context) -> float:
    """A route's snowed off-street trail and side path as the Traffic-wins guards read them on
    a narrow-tire ride, LTS 3 metres: its real metres under the snow price
    (`Analysis.snow_path_m`) at `Context.snow_path_exposure` (`presets.snow_path_exposure`: 1
    on Road Bike, Fast and Group Ride, our default, unmeasured; 0 on every other ride and on
    a plan with no snow priced)."""
    if not (ctx.snow and ctx.ice):
        return 0.0
    return ctx.snow_path_exposure * read.snow_path_m


def snow_exposure_m(read: Analysis, ctx: Context) -> float:
    """What a route's snow counts as in a Traffic-wins guard that weighs a way round it
    (`snow_buys_busier`, `level_round_refusal`), metres of LTS 3: its unpaved snow at its
    price in flat metres (`Analysis.snow_unpaved_m`, on every ride that pays for snow: dirt
    is never plowed), and on a narrow-tire ride its snowed trail and side path
    (`snow_path_exposure_m`). 0 on Mountain Bike and on a plan with no snow priced."""
    if not (ctx.snow and ctx.ice):
        return 0.0
    return read.snow_unpaved_m + snow_path_exposure_m(read, ctx)


def busier_than(read: Analysis, other: Analysis, ctx: Context) -> bool:
    """Whether `read` is busier than `other` as the search's guards say it of a candidate
    against the first route: more exposure at the ride's own weights than the Traffic-wins
    tolerance over `other`'s (`_busier`, Avoid-rated and red junctions counted on both), or,
    on a ride with the LTS 4 hold, a larger top figure (`more_lts4`, OWNER-DECISIONS 259).

    On a narrow-tire ride with snow priced, each route's snowed trail and side path count as
    exposure on its own side (`snow_path_exposure_m`; the round-7 panel of 2026-12-11, C), so
    a plowed LTS 3 street is not "busier" than the unplowed trail beside it and the trail's
    snow is not waived against it (`snow_waived_m`). 0 on every other ride: unchanged there."""
    mine = read.avoid_junction_m + read.red_m + snow_path_exposure_m(read, ctx)
    theirs = other.avoid_junction_m + other.red_m + snow_path_exposure_m(other, ctx)
    if read.rated_exposure_m + mine > _allowance(other.rated_exposure_m) + theirs:
        return True
    return ctx.exposure.hold_lts4 and sum(top_by_leg(read)) > sum(top_by_leg(other)) + LTS4_SLACK_M


def very_steep_of(icy: Sequence) -> float:
    """The metres of very steep descent among a route's ice spots: each descent the answer
    shows at 8% or more (`ice_spots.public` gives a descent's steepest grade as a whole
    percent; `steep_grades.VERY_STEEP`, our default). By the shown figure, so a route held
    off "8%" descents (`ice_way_ok`, `ice_steeper`) is never answered with one at 7.6%."""
    return sum(
        s.length_m
        for s in icy
        if s.kind == ice_spots.DESCENT
        and round(s.grade * 100) >= round(steep_grades.VERY_STEEP * 100)
    )


def dry_descent_s(icy: Sequence) -> float:
    """What a route's very steep descents (`very_steep_of`'s) cost a dry plan on a ride type
    warned of them but not priced for them (Cargo, Tandem, E-bike: `Context.descent_hold`),
    seconds of flat riding: for each, its metres at what the ice curve charges its grade
    past the very steep line (`ice_spots.descent_s_per_m` of the grade, less the same at
    `steep_grades.VERY_STEEP`). So a descent at 8% costs nothing (it is warned of, as
    v0.28.0 decided), one at 9.5% 0.75 s a metre, one at 11% or more 1.5 s a metre (the
    owner's 2026-10-26 prices of 1 and 4 s a metre, read along `ice_spots`' line; the
    share charged dry is our default, unmeasured). The r7 panel of 2026-12-11, B: as a veto
    at the shown 8%, 270 m of it kept an E-bike on a route 0.94 mi longer downhill than
    up; as this price those 270 m cost under 70 s, and 210 m at 12% cost 315 s, about
    1.3 mi (2.1 km) at an E-bike's pace."""
    line = ice_spots.descent_s_per_m(steep_grades.VERY_STEEP)
    return sum(
        s.length_m * max(0.0, ice_spots.descent_s_per_m(s.grade) - line)
        for s in icy
        if very_steep_of([s]) > 0
    )


def avoidance_severity(event) -> str | None:
    """The severity the planner's avoidance passes read an event at: the map's colour, but a
    trail crossing capped at orange because no signal is mapped (`max_severity`, item 185)
    whose own cost is red-level (`intersections.RED_MIN_FT`) read as the red it costs. The
    owner asked for the cap on the map only ("Trail crossings whose signal is not mapped cap
    at orange and are labelled 'signal not mapped'"), and the model promises "The cost still
    counts in full where a route is chosen" (`intersections.MARKED_CROSSING_MAX_SEVERITY`);
    keyed on the colour, every red-only pass (the score's `RED_DETOUR_S`, the top figure,
    `top_by_leg`, `core.red_crossings`) skipped an unsignalised trail crossing of a 45 mph
    arterial that costs 1 to 2 calm miles (the 2026-11-08 hunt, J1). The colour the rider is
    shown is unchanged."""
    severity = event.severity
    if (
        severity == model.ORANGE
        and getattr(event, "max_severity", None) == model.ORANGE
        and model.severity_of(event.cost_ft) == model.RED
    ):
        severity = model.RED
    if severity == model.RED and model.red_by_the_hour(event):
        # Red for rush hour's general factor alone (`intersections.red_by_the_hour`): read as
        # the orange its own stress is, at the cost it has at this hour. The 2026-12-10 route
        # review, calm 2 and 3: a signalised left rated LTS 3.5 was red at rush hour only, and
        # as a red it was worth ten minutes (`RED_DETOUR_S`), twice its cost in the worth rule
        # and, under the LTS 4 hold, 226 m of LTS 4 sidewalk (`more_lts4`): Deanwood to
        # Stadium-Armory went 4.3 mi, 5.4 mi and 6.1 mi round it. The owner's ten minutes
        # was said of gap-waits with no signal, which stay red (`UNSIGNALISED_RUSH_FACTOR`).
        return model.ORANGE
    return severity


def junction_cost_m(events: list | None, severity: str, shift: int = 0) -> float:
    """The summed cost of the events of one severity (read `shift` levels up), in metres;
    each at its `avoidance_severity`, so a capped trail crossing counts with the reds."""
    if not events:
        return 0.0
    return (
        sum(
            e.cost_ft
            for e in events
            if presets.shifted_severity(avoidance_severity(e), shift) == severity
        )
        / model.FEET_PER_METRE
    )


# How much better, at each level of `Analysis.key`, a candidate must be to count
# as better at that level, so that a trivial gain at a higher level does not force
# a large loss at a lower one; within the step at one level the next decides.
# The top figure: 15 m, about 50 ft (a trace's rounding and a driveway; a design
# choice under the strict order of OWNER-DECISIONS 258, not the owner's words). The
# second: 50 m, about a block, the dodge pass's tie step on every ride type (298(1)).
# The third: 50 m of distance, actual or effort-equivalent.
MAXCALM_STEPS = (15.0, 50.0, 50.0)


# Diminishing returns on extra distance (OWNER-DECISIONS 268, "Diminishing returns
# (Recommended)": "extra distance is taken only when it buys a meaningful stress cut.
# Roughly: at least 1 mi of LTS 3 saved per 5 mi added, LTS 4/Avoid and red junctions
# weighted higher"). A longer candidate replaces a shorter one only where the stress
# it saves (`stress_weight_m`: LTS 3-equivalent metres, LTS 4 and Avoid at the level
# weights of WORTH_WEIGHTS, a red junction's cost at the LTS 4 weight and an orange one's
# at the LTS 3 weight, 259 and 260) is at least the metres it adds divided by this:
# - WORTH_DEFAULT where the rider set no target: 5 metres added per metre saved;
# - WORTH_OVER_TARGET for the metres past the rider's target distance (271: "may
#   exceed it when that buys a meaningful stress cut"), a stricter bar: 2.5;
# - up to the rider's target, WORTH_UP_TO_TARGET, half the default's price (435, "One
#   rule"; free under 271 until then).
# Tunable; docs/DEVELOPMENT.md, "Long calm trips", has the measurements.
WORTH_DEFAULT = 5.0
WORTH_OVER_TARGET = 2.5
# One rule across the calm search (OWNER-DECISIONS 435, the owner's "One rule",
# 2026-10-10): every longer route must buy its miles with calm, below the top of the
# slider too, at a ratio that rises with the slider's calm rate from 1 just above the
# old top to WORTH_DEFAULT at the top (`worth_ratio`: about 1.2 at 85, 1.7 at 90, 2.8
# at 95); and under a target the miles up to it cost WORTH_UP_TO_TARGET metres per
# metre of LTS 3 saved, half the default's price, where 271 made them free.
WORTH_UP_TO_TARGET = 10.0
# The level weights the stress saved is counted at: the standard 1, 2 and 3 for LTS 3,
# LTS 4 and Avoid (`presets.EXPOSURE_STANDARD`), on every ride. Not the stress-averse
# rides' 1, 8 and 16 (item 250), which the ranking does not need (it puts LTS 4 first
# whatever the weight) and which here would let one red junction (8 x 3,000 ft, about
# 4.5 mi of LTS 3) buy 23 mi of extra riding: measured, Union Station to Penn kept its
# 73 mi default and went 12 mi past a 60 mi target with them (docs/DEVELOPMENT.md).
WORTH_WEIGHTS = presets.EXPOSURE_STANDARD


def stress_weight_m(read: Analysis, ctx: Context) -> float:
    """A route's stress as one figure for the diminishing-returns rule (268), in
    metres of LTS 3: its LTS 3, LTS 4 and Avoid metres at WORTH_WEIGHTS, plus its red
    junctions' cost at the LTS 4 weight and its orange junctions' cost at the LTS 3
    weight, on a ride that weighs LTS 2 (FOLLOWUP-LTS2-WEIGHT) its LTS 2 metres at
    that share of the LTS 3 weight: a quarter (a half on Riding with kids), so a mile
    of LTS 2 saved buys a quarter (a half) of what a mile of LTS 3 does, and each
    Avoid-rated junction's penalty in quiet metres, one for one (308: 30 minutes, as
    it is in the score). Its metres are hill-weighted (`Analysis.hill`, OWNER-DECISIONS 409;
    the owner's "Count it", 2026-10-11, on whether the hill counts when a longer route is
    worth its extra miles: "A longer route can win by avoiding a busy climb, so some plans
    get longer"), so a longer route can buy its miles by avoiding a busy climb."""
    return _top_weight_m(read, ctx) + _second_weight_m(read)


def _top_weight_m(read: Analysis, ctx: Context) -> float:
    """The top figure's part of `stress_weight_m`: LTS 4, Avoid, red junctions and
    Avoid-rated junctions. LTS 4.5 weighs the midpoint of LTS 4 and Avoid (461a) and, with
    Avoid, its extra price in quiet riding over the slider's `worth_ratio` (`busy_extra_m`),
    so a metre of it saved buys that price in riding, as a red junction's does
    (`red_price_saved_m`); at the top of the slider it weighs `presets.LTS45_WORTH_WEIGHT`."""
    w = WORTH_WEIGHTS
    half = (w.lts4 + w.avoid) / 2
    if ctx.maxcalm and not read.shift:
        half = presets.LTS45_WORTH_WEIGHT
    return (
        w.lts4 * (read.lts4_m - read.avoid_m)
        + w.avoid * read.avoid_m
        + (half - w.lts4) * read.lts45_m
        + busy_extra_m(read, ctx) / worth_ratio(ctx)
        + w.lts4 * read.red_m
        + read.avoid_junction_m
    )


def _second_weight_m(read: Analysis) -> float:
    """The second figure's part of `stress_weight_m`: LTS 3 and orange junctions, and
    LTS 2 at the ride's weight where it has one (`Analysis.second_m`)."""
    return WORTH_WEIGHTS.lts3 * read.second_m


def stress_saved_m(worse: Analysis, calmer_one: Analysis, ctx: Context) -> float:
    """The stress (metres of LTS 3, `stress_weight_m`) `calmer_one` saves over `worse`
    for the diminishing-returns rule, counted at the highest level of `Analysis.key`
    that improves (combined spec review, SF2; OWNER-DECISIONS 287(1): "LTS 4 still
    ranks first in the stress order; these weights only govern how many extra miles a
    stress saving buys"). Where the top figure improves by more than its tie step, its
    saving pays on its own and a loss at the second level does not subtract from it
    (a gain there still adds), so LTS 4 never loses to extra LTS 3. Otherwise the two
    levels are netted at the 1/2/3 weights, as within one level they always were. Both
    are in hill-weighted metres (409 and the owner's "Count it", 2026-10-11), so avoiding
    a busy LTS 4 climb is a top-level saving.

    It errs the safe way (the release re-check's NT1, kept as it is): `Analysis.top_m`
    counts Avoid metres at 1.4 of LTS 4's, but `_top_weight_m` weighs them 3 to 2, so a route
    that trades LTS 4 for Avoid can rank calmer on `top_m` and still have a negative
    saving here (1000 m of LTS 4 against 700 m all Avoid: -100). Such a route is never
    worth any extra distance, which is right, since Avoid is worse.

    A half step is not LTS 4 here (the r7 panel, 2026-12-11, E-bike 2: Laurel to College Park
    went from 14.65 to 16.81 mi with more LTS 4 shown; 3,144 m of LTS 3.5 with a painted lane,
    half of each counted in the top figure, were "saved" at the LTS 4 weight while the 1.9 km
    more of plain LTS 3 ridden for them was waived). The top figure's saving that pays on its
    own is its real part: rated LTS 4, 4.5, Avoid, red and Avoid-rated junctions. What the
    LTS 3.5 metres save (`Analysis.half35_m`, still at the LTS 4 weight, 461a's midpoint) is
    netted against a loss at the second level and never falls below nothing, so more LTS 3
    can cancel a half-step saving and cannot touch a real one. And the top level pays on its
    own only where its real part improves by more than the tie step. No new number."""
    worse_off, calmer_off = lts45_extra_off_m(worse, calmer_one, ctx)
    top = _top_weight_m(worse, ctx) - _top_weight_m(calmer_one, ctx)
    top -= (worse_off - calmer_off) / worth_ratio(ctx)
    second = _second_weight_m(worse) - _second_weight_m(calmer_one)
    half = WORTH_WEIGHTS.lts4 * (worse.half35_m - calmer_one.half35_m)
    real_gain = (worse.top_m - worse.half35_m) - (calmer_one.top_m - calmer_one.half35_m)
    if real_gain > MAXCALM_STEPS[0]:
        if half > 0.0:
            return top - half + max(half + second, 0.0)
        return top + max(second, 0.0)
    return top + second


def distance_charge_m(
    from_m: float, to_m: float, ctx: Context, blended_m: float | None = None
) -> float:
    """The stress (metres of LTS 3, `stress_weight_m`) a route must save to be
    `to_m` long rather than `from_m` (actual metres of the whole trip; 268, 271):
    - with a target, the actual metres up to it over WORTH_UP_TO_TARGET (435, "One
      rule") and those past it over WORTH_OVER_TARGET (the target is in actual
      miles, 262);
    - with none, the metres added over the slider's `worth_ratio`, as the Hills slider weighs
      them (`blended_m`, the difference in `level3`; `to_m - from_m` where it is
      not given), so a longer route that is less effort is not charged for it."""
    if ctx.target_m is None:
        added = to_m - from_m if blended_m is None else blended_m
        return max(added, 0.0) / worth_ratio(ctx)
    over = to_m - max(from_m, ctx.target_m)
    within = min(to_m, ctx.target_m) - from_m
    return max(over, 0.0) / WORTH_OVER_TARGET + max(within, 0.0) / WORTH_UP_TO_TARGET


def worth_ratio(ctx: Context) -> float:
    """Metres a route may add for each metre of LTS 3 (`stress_weight_m`) it saves, where
    the rider set no target (OWNER-DECISIONS 435, "One rule"): WORTH_DEFAULT at the top
    of the slider, and below it 1 + (WORTH_DEFAULT - 1) x the calm rate over its top."""
    return worth_ratio_at(ctx.rate, ctx.maxcalm)


def worth_ratio_at(rate: float, maxcalm: bool) -> float:
    """`worth_ratio` at a calm rate; a phone's own plan reads it too (`core.offline_network`)."""
    if maxcalm:
        return WORTH_DEFAULT
    return 1.0 + (WORTH_DEFAULT - 1.0) * max(rate, 0.0) / presets.CALM_RATE_MAX


def worth_it(
    shorter: Analysis,
    longer: Analysis,
    ctx: Context,
    rest_m: float = 0.0,
    ice_at_par: bool = False,
) -> bool:
    """Whether `longer` saves enough stress over `shorter` for the distance it adds
    (`distance_charge_m`). `rest_m` is the rest of the trip where the two are one leg
    of it (the target is the whole trip's). Always, where the rule is off.

    At every slider position (the 2026-12-10 route review, calm 1 and 2, gentle 5): at 80
    and below, where the calm rate is 0 and crossing avoidance runs alone, it used to answer
    yes to any distance, so one junction bought miles on the score alone (Clarendon to Long
    Bridge Park at 80: 1.19 mi more with more LTS 3 and more exposure). There a metre added
    must save a metre of LTS 3 (`worth_ratio` is 1 at a calm rate of 0), a red junction's cost
    counting at the LTS 4 weight (`stress_weight_m`): what the owner's "a rider would rather
    ride 10 minutes more" comes to for one such crossing, and no more than that for each.
    And a longer route with more of both stress figures (`busier_both`) is never worth it.

    On Novice and Nervous only real LTS 3 makes that trade (Stephen, 2026-12-11: "Only for
    LTS3, treat LTS4+ like Avoid for Novice"): a longer route that takes real LTS 4 and up off
    the shorter (`avoid_removed`) is always worth its miles.

    `ice_at_par` (`better`, at the top of the slider): the ice and snow price `longer` adds
    over `shorter`, the waived snow left out, is charged one for one, a flat metre of it for
    a metre of LTS 3 saved, not as extra miles over the calm rides' `worth_ratio`
    (`ice_added_m`). That ratio says how many miles a calm rider will ride to save a mile of
    LTS 3; read on the ice price it sold the riders least able to hold an icy descent the
    ice at a fifth of what a rider at 80 pays (the ratio is 1 there, our default,
    unmeasured, and no new number). The r8 panel of 2026-12-11 (Novice 1): Tenleytown to
    Georgetown at "likely", 1.19 mi longer for 3,354 m more snowed trail and 390 m at 8%
    where the route it left had 300 m, both with 13 m of rated LTS 3 and no LTS 4. Ice that
    `longer` takes off still counts with its miles, as before.

    A red junction `longer` takes off still buys its price in riding (`red_price_m`; Stephen,
    2026-12-11: "probably around the 20-30 min mark when you want to go calm"), and the ice
    price is riding too, seconds of flat riding: the added ice up to that price stays with
    the miles, and only what is past it is charged one for one. Charged all at par, a red
    bought 25 minutes of miles but only its junction cost in ice at the top, about 4 to 9
    minutes, where a rider at 80 to 99 was still sold 20 to 25 (the review of PR #1666)."""
    if not ctx.worth_rule:
        return True
    if longer.length_m > shorter.length_m and busier_both(longer, shorter):
        return False
    if avoid_removed(shorter, longer, ctx):
        return True
    blended = (
        charged_m(longer, ctx)
        - charged_m(shorter, ctx)
        # Snow is not extra miles against a busier route (`snow_waived_m`).
        - snow_waived_m(longer, shorter, ctx)
        + snow_waived_m(shorter, longer, ctx)
    )
    at_par = max(ice_added_m(shorter, longer, ctx), 0.0) if ice_at_par else 0.0
    # A red junction taken off still buys its price in riding, ice price and miles alike
    # (`red_price_m`): that much of the added ice stays with the miles.
    red_paid = min(at_par, red_price_m(shorter, longer, ctx))
    at_par -= red_paid
    charge = at_par + distance_charge_m(
        shorter.length_m + rest_m, longer.length_m + rest_m, ctx, blended - at_par
    )
    if ctx.target_m is not None:
        # With a target the miles are charged by length alone: the ice a red pays for is
        # charged here, at the ratio the red's price is counted at (`red_price_saved_m`).
        charge += red_paid / worth_ratio(ctx)
    elif at_par:
        # The miles and climbing `longer` saves still come off, at the ratio they are sold at.
        charge += min(blended - at_par, 0.0) / worth_ratio(ctx)
    if charge <= 0.0:
        return True
    # Each red junction taken off counts for its price at least (`red_price_saved_m`).
    saved = stress_saved_m(shorter, longer, ctx) + red_price_saved_m(shorter, longer, ctx)
    return saved >= charge


def ice_added_m(shorter: Analysis, longer: Analysis, ctx: Context) -> float:
    """The ice and snow price `longer` pays over `shorter` (`priced_ice_m`), metres of flat
    riding, with each route's snow left out where it is weighed against a busier one
    (`snow_waived_m`), as the worth rule's charged distance leaves it out. Negative where
    `longer` pays less. 0 on a plan not for ice."""
    return (
        priced_ice_m(longer, ctx)
        - priced_ice_m(shorter, ctx)
        - snow_waived_m(longer, shorter, ctx)
        + snow_waived_m(shorter, longer, ctx)
    )


def busier_both(read: Analysis, other: Analysis) -> bool:
    """Whether `read` has more of both stress figures than `other`: more LTS 4 and Avoid with
    its red junctions (`Analysis.top_m`) and more LTS 3 with its orange ones
    (`Analysis.second_m`), each by more than its tie step (`MAXCALM_STEPS`). The junctions
    count with the metres, as everywhere the two figures are read (259, 260), so a way round
    a red crossing that rides more LTS 3 for it is not "more of both". Such a route is never
    worth being longer for (`worth_it`), whatever the score says of its trail or its waits,
    nor where it is less effort and so charged no distance (gentle 5, 2026-12-10)."""
    return (
        read.top_m - other.top_m > MAXCALM_STEPS[0]
        and read.second_m - other.second_m > MAXCALM_STEPS[1]
    )


def calmer(read: Analysis, best: Analysis, ctx: Context) -> bool:
    """Whether `read` ranks before `best` by `MAXCALM_STEPS` down `Analysis.key`
    (OWNER-DECISIONS 258-262)."""
    for step, got, have in zip(MAXCALM_STEPS, read.key(ctx), best.key(ctx), strict=True):
        if have - got > step:
            return True
        if got - have > step:
            return False
    return False


# Seconds of quiet riding each red junction counts for in the score, below the top of the
# slider, on top of its junction cost (the owner, 2026-10-23, of the unsignalised crossings
# of University Blvd and Connecticut Ave in Kensington at rush hour: "essentially
# impassable", and a rider would rather ride 10 minutes more). The junction cost alone
# weighed a red as an equal sum of orange ones: on the PC's check of a NoMa to Twinbrook
# commute at Default, a detour with one red where the router's route had two scored 606 s
# worse for its oranges and delay, and a red-free one 40 s worse off peak. Scaled by the
# intersection weight (`intersection_weight`): all of it from Default up, a quarter at the
# traffic tolerant end. A price, not a rule ahead of the score, so the order stays total and
# Avoid-rated junctions, LTS 3 and the oranges still count (review of PR #426). A red now
# scores about as much as a pass through an Avoid-rated junction (1,800 cost seconds, 308);
# the approved Avoid list is empty as shipped.
# Bounded since 2026-12-10 (the route review, calm 2: "600 s, uncapped"; four reds were worth
# 40 minutes): the price only orders the candidates, and a longer one must also be worth its
# miles at every slider position (`worth_it`), where each red avoided buys at most twice its
# own cost in distance at 80 and below; and it is charged only for a junction red by its own
# stress, not one red for rush hour's general factor (`avoidance_severity`).
RED_DETOUR_S = 600.0
# The same at the calm end of the slider (`presets.STRESS_MAX`). Stephen, 2026-12-11, asked how
# much a red junction should buy on the calm rides: "probably around the 20-30 min mark when
# you want to go calm. Most feedback on this app has been that bad junctions are underpriced."
# Owner's range 20-30 min (2026-12-11), 25 our pick.
RED_DETOUR_CALM_S = 1500.0


def red_detour_s_for(stress: int) -> float:
    """Seconds of quiet riding a red junction is worth at a slider position: RED_DETOUR_CALM_S
    at the calm end, easing in a straight line to the price it had before 2026-12-11 at the
    traffic tolerant end (RED_DETOUR_S at `intersection_weight`: 150 s at 0), and never under
    that earlier price at any position (600 s from Default up). About 18 min at Default's 70
    and 20.5 min at 80. The line between the two ends is our default, unmeasured."""
    position = min(max(float(stress), 0.0), float(presets.STRESS_MAX)) / presets.STRESS_MAX
    low = RED_DETOUR_S * INTERSECTION_WEIGHT_AT_ZERO
    eased = low + (RED_DETOUR_CALM_S - low) * position
    return max(eased, RED_DETOUR_S * intersection_weight(stress))


def red_price_s(ctx: Context) -> float:
    """A red junction's price on this plan, seconds of quiet riding (`Context.red_detour_s`)."""
    price = getattr(ctx, "red_detour_s", None)
    return price if price is not None else RED_DETOUR_S * ctx.weight


def red_price_m(shorter: Analysis, longer: Analysis, ctx: Context) -> float:
    """The riding the red junctions `longer` takes off `shorter` are priced at (`red_price_s`
    each), metres at the plan's flat speed. 0 where it takes off none, and on a context with
    no slider position (`Context.red_detour_s` None)."""
    if ctx.red_detour_s is None or ctx.quiet_cost <= 0:
        return 0.0
    removed = red_count(shorter) - red_count(longer)
    return max(removed, 0) * ctx.red_detour_s * QUIET_COST_FACTOR / ctx.quiet_cost


def red_price_saved_m(shorter: Analysis, longer: Analysis, ctx: Context) -> float:
    """What the worth rule adds to the stress `longer` saves (`stress_saved_m`, metres of LTS
    3) so that each red junction it takes off `shorter` counts for its price at least
    (`red_price_s`): the riding that price is at the plan's flat speed, over the slider's
    `worth_ratio`, less what the junctions' own cost already counted at the LTS 4 weight. So
    one red avoided buys up to its price in riding (about 25 min at the calm end), where the
    cost alone bought twice 2,000 to 4,500 ft at 80 and below. 0 where it takes off none, and
    on a context with no slider position (`Context.red_detour_s` None)."""
    price_m = red_price_m(shorter, longer, ctx)
    if price_m <= 0.0:
        return 0.0
    counted = WORTH_WEIGHTS.lts4 * max(shorter.red_m - longer.red_m, 0.0)
    return max(price_m / worth_ratio(ctx) - counted, 0.0)


def red_count(read: Analysis) -> int:
    """The route's red junctions as the map draws them, never shifted: a ride that reads
    every road a level up does not make its oranges impassable. A trail crossing drawn
    orange only for want of a mapped signal, whose cost is red-level, counts
    (`avoidance_severity`)."""
    return sum(1 for e in read.events or () if avoidance_severity(e) == model.RED)


def better(read: Analysis, best: Analysis, ctx: Context, rest_m: float = 0.0) -> bool:
    """Whether `read` is to replace `best`: below the top of the slider, by the
    score (IMPROVEMENT_EPS_S), a longer route also worth its extra miles (`worth_it`,
    435 "One rule"); at the top, by `MAXCALM_STEPS` down `Analysis.key` (`calmer`), with
    diminishing returns on the distance (`worth_it`): a longer route must be calmer and
    worth its extra miles, and a shorter one replaces a calmer longer one whose extra miles
    were not worth it. `rest_m`: see `worth_it`. Never, with snow priced, a route that adds
    unpaved way its calm does not pay for (`snow_dirt_unpaid`).

    On a plan for ice (not on Mountain Bike) a route that adds very steep descent
    (`ice_steeper`) pays for it, and is no longer refused outright (round 8; the r7 panel of
    2026-12-11, B): below the top the score counts the ice price already (`priced_ice_m`);
    at the top, where the stress figures alone decide, such a route must also be worth the
    ice it adds (`worth_it`, whose charge counts `priced_ice_m`), though it is no longer.
    At the top that ice is charged one for one against the stress saved, not as miles over
    the worth ratio (`worth_it`'s `ice_at_par`; the r8 panel of 2026-12-11, Novice 1)."""
    if snow_dirt_unpaid(read, best, ctx):
        return False
    ctx = lts45_held(ctx, read, best)
    first = lts45_answers_to(read, best, ctx)
    if first is not None and not better(read, first, ctx, rest_m):
        return False
    if not ctx.maxcalm:
        # Below the top a longer route must also be worth its miles (OWNER-DECISIONS
        # 435, "One rule"; `worth_ratio`), wherever the calm search runs.
        # The score, each route's snow left out against a busier one (`snow_waived_m`).
        ahead = ctx.quiet_cost * (snow_waived_m(best, read, ctx) - snow_waived_m(read, best, ctx))
        # And their extra price for LTS 4.5, where one is past the detour limit.
        best_off, read_off = lts45_extra_off_m(best, read, ctx)
        ahead += ctx.quiet_cost * (best_off - read_off)
        if read.score(ctx) + ahead >= best.score(ctx) - IMPROVEMENT_EPS_S:
            return False
        return read.length_m <= best.length_m or worth_it(best, read, ctx, rest_m)
    if read.length_m > best.length_m:
        return calmer(read, best, ctx) and worth_it(best, read, ctx, rest_m, ice_at_par=True)
    if calmer(read, best, ctx):
        return not ice_steeper(read, best, ctx) or worth_it(
            best, read, ctx, rest_m, ice_at_par=True
        )
    return calmer(best, read, ctx) and not worth_it(read, best, ctx, rest_m, ice_at_par=True)


def ice_price_refused(read: Analysis, best: Analysis, ctx: Context, rest_m: float = 0.0) -> bool:
    """Whether `better` keeps `best` over `read` only for the ice and snow price `read`
    adds, charged one for one at the top of the slider (`worth_it`'s `ice_at_par`): `read`
    is the calmer route and worth its miles with that price counted as miles, and not with
    it at par. Never below the top, where the score counts the ice price itself, and never
    on a plan not for ice."""
    if not (ctx.maxcalm and ctx.ice) or snow_dirt_unpaid(read, best, ctx):
        return False
    if not (read.length_m > best.length_m or ice_steeper(read, best, ctx)):
        return False
    return (
        calmer(read, best, ctx)
        and worth_it(best, read, ctx, rest_m)
        and not worth_it(best, read, ctx, rest_m, ice_at_par=True)
    )


def score_figures(read: Analysis, best: Analysis, ctx: Context, rest_m: float = 0.0) -> dict:
    """What `better` weighed where it kept `best` over `read` and the answer says only
    `score` (a snow round's `refused`, a ranked alternative's `why`), so a retest can tell
    the ranking's own score from the worth rule behind it. Round 10 (the r9 panel of
    2026-12-11, Road Bike r7 1: Georgetown to Great Falls on snow, two ways round 17.8 km of
    snowed trail refused "score" with nothing to say which test it was; Group Ride new 1:
    three alternatives the same).

    - `kept_s`, `candidate_s`: each route's score, seconds of cost, the candidate's with the
      snow either pays over a busier one left out (`snow_waived_s`, what that came to);
      `candidate_s` at or over `kept_s` is the ranking's own refusal;
    - `calmer`: at the top of the slider, where the stress figures decide and not the
      score, whether the candidate ranks before the route kept;
    - `worth`: None where the worth rule was not what refused; `busier_both` (longer, with
      more of both stress figures: never worth it) or `not_worth`, with the stress it
      saves (`saved_m`, a red junction taken off at its price), what it adds in distance,
      climbing and ice with the waived snow left out (`added_m`, `charged_m`'s difference)
      and the metres the rule lets it add for each metre saved (`ratio`).

    Reads only what the two readings hold: no router call."""
    ctx = lts45_held(ctx, read, best)
    ahead = ctx.quiet_cost * (snow_waived_m(best, read, ctx) - snow_waived_m(read, best, ctx))
    best_off, read_off = lts45_extra_off_m(best, read, ctx)
    kept_s = best.score(ctx)
    candidate_s = read.score(ctx) + ahead + ctx.quiet_cost * (best_off - read_off)
    out: dict = {
        "kept_s": round(kept_s, 1),
        "candidate_s": round(candidate_s, 1),
        "snow_waived_s": round(ahead, 1),
        "worth": None,
    }
    if ctx.maxcalm:
        out["calmer"] = calmer(read, best, ctx)
        weighed = out["calmer"] and (read.length_m > best.length_m or ice_steeper(read, best, ctx))
        at_par = True
    else:
        # `better`'s own test, on the unrounded scores.
        weighed = candidate_s < kept_s - IMPROVEMENT_EPS_S and read.length_m > best.length_m
        at_par = False
    if weighed and not worth_it(best, read, ctx, rest_m, ice_at_par=at_par):
        longer_and_busier = read.length_m > best.length_m and busier_both(read, best)
        out["worth"] = "busier_both" if longer_and_busier else "not_worth"
        out["saved_m"] = round(
            stress_saved_m(best, read, ctx) + red_price_saved_m(best, read, ctx), 1
        )
        out["added_m"] = round(
            charged_m(read, ctx)
            - charged_m(best, ctx)
            - snow_waived_m(read, best, ctx)
            + snow_waived_m(best, read, ctx),
            1,
        )
        out["ratio"] = round(worth_ratio(ctx), 2)
    return out


def alternate_refusal(read: Analysis, best: Analysis, ctx: Context) -> str:
    """Why a router's alternative ranked on a snow plan was not taken over `best`
    (`_router_alternates`' `refused[].why`): `snow_dirt` (`snow_dirt_unpaid`), `ice_price`
    (`ice_price_refused`), else `score`, the ranking's own."""
    if snow_dirt_unpaid(read, best, ctx):
        return "snow_dirt"
    if ice_price_refused(read, best, ctx):
        return "ice_price"
    return "score"


def snow_dirt_unpaid(read: Analysis, best: Analysis, ctx: Context) -> bool:
    """Whether, on a plan with snow priced (not Mountain Bike), `read` adds unpaved way over
    `best` (past a trace's wobble, ICE_UNPAVED_SLACK_M) that the exposure it takes off does
    not pay for, metre for metre: `snow_buys_busier`'s rule the other way round, the dirt's
    snow at its price in flat metres (`Analysis.snow_unpaved_m`) against the rated exposure,
    Avoid-rated and red junctions it removes (as `_busier` counts them). The round-7 panel of
    2026-12-11 (C, Default 2): Bethesda to Georgetown at "expected" left the paved trail for
    860 m of dirt towpath by a flight of steps, to skip one red junction; `ice_way_ok` held
    added dirt on the ice rounds only, and the calm search's own candidates had no such
    test. A price on the swap, never a closure: the route the plan starts from keeps
    whatever it rides, and dirt that removes more exposure than its snow costs is taken.
    The metres a shorter `read` saves count with the exposure it removes (the review of
    PR #1655: both sides are flat metres, and a short cut whose miles pay for its dirt's
    snow was refused whatever it saved, a veto where the score had already priced it)."""
    if not (ctx.snow and ctx.ice):
        return False
    if read.unpaved_m <= best.unpaved_m + ICE_UNPAVED_SLACK_M:
        return False
    added = read.snow_unpaved_m - best.snow_unpaved_m
    if added <= 0:
        return False
    removed = (best.rated_exposure_m + best.avoid_junction_m + best.red_m) - (
        read.rated_exposure_m + read.avoid_junction_m + read.red_m
    )
    return removed + max(best.length_m - read.length_m, 0.0) < added


def late_deadline(ctx: Context) -> routing.Deadline:
    """The deadline of a reading made late in the plan, after or outside the search
    (`dedodge.settle`, `refine_long`'s final reading, `routing._past_target`): the
    plan's, less REFINE_TRACE_RESERVE_S kept back for the answer's own traces and
    junctions (combined correctness review, S3). A reading the clock cuts short there
    raises DeadlineExceeded (`events_of_raws`) and is not remembered."""
    return routing.Deadline(ctx.deadline.at - REFINE_TRACE_RESERVE_S, ctx.deadline.per_call_s)


def too_long(length_m: float, ctx: Context, read: Analysis | None = None) -> bool:
    """Whether a route of `length_m` is past the ceiling (`Context.ceiling_m`) or the direct
    guard's distance (`Context.over_direct`). With the route's reading (`read`), one past the
    guard's distance is too long only where it is not worth its miles over the plan's first
    route, as that route was weighed (`routing._over_direct`; the all-types review of
    2026-12-10, B1): the distance is a wall only for a caller that gives no reading."""
    if ctx.over_direct is not None and (
        ctx.over_direct(length_m) if read is None else ctx.over_direct(length_m, read)
    ):
        return True
    return ctx.ceiling_m is not None and length_m > ctx.ceiling_m


def past_ceiling(length_m: float, ctx: Context) -> bool:
    """`too_long` for a route not read yet, which is then weighed with its reading
    (`too_long` with `read`): past the ceiling, or past the ride type's own ceiling over the
    direct guard's distance (`routing._over_direct`'s `past_ceiling`), where no saving makes
    it worth reading. The guard's distance itself where the guard weighs nothing."""
    if ctx.ceiling_m is not None and length_m > ctx.ceiling_m:
        return True
    hard = getattr(ctx.over_direct, "past_ceiling", ctx.over_direct)
    return hard is not None and hard(length_m)


def locator(variant: str, deadline: routing.Deadline, located: dict | None = None):
    """`/locate` through the plan's own budgeted router call. With `located` (the
    plan's `Context.located`), a place and radius already answered is not asked again:
    only the others are sent, and the answers come back in the order asked. A short
    answer from the router ends the list where it ended, as the router's would. Each
    answer is cut to the fields the junctions read (`junctions.slim_locate`, audit S21) on
    the thread that asked, before it is kept."""

    def ask(payload: dict) -> list[dict]:
        # Each place's slimmed answer is kept between plans too (`core.router_memo`, routing
        # speed 2026-12-13, item 2), keyed by its own request: a /locate answer is the
        # place's alone whichever batch it is asked in. Only the places not kept are sent;
        # where none is kept the call is made as before.
        from django.conf import settings

        url = settings.VALHALLA_UPSTREAMS[variant]
        rest = {k: v for k, v in payload.items() if k != "locations"}
        names = [
            router_memo.key(variant, url, "locate", {**rest, "locations": [location]})
            for location in payload["locations"]
        ]
        kept = router_memo.get_many(names)
        if all(answer is not None for answer in kept):
            # The call's own checks, as if it were asked: no time left, or a cancelled plan.
            if deadline.at - routing.clock() <= 0:
                raise routing.DeadlineExceeded("no time left for locate")
            routing.check_cancel()
            return kept
        missing = [i for i, answer in enumerate(kept) if answer is None]
        asked = (
            payload
            if len(missing) == len(kept)
            else {**payload, "locations": [payload["locations"][i] for i in missing]}
        )
        answers = routing._call(variant, "locate", asked, deadline)
        if not isinstance(answers, list):
            return answers
        slim = [junctions.slim_locate(answer) for answer in answers]
        for i, answer in zip(missing, slim, strict=False):
            kept[i] = answer
        router_memo.put_many({names[i]: kept[i] for i in missing[: len(slim)]})
        if len(slim) < len(missing):
            # A short answer ends the list where the router's ended.
            return kept[: missing[len(slim)]]
        return kept

    def locate(payload: dict) -> list[dict]:
        if located is None:
            return ask(payload)
        keys = [
            # The costing too: a node is asked as a bicycle and as a car
            # (`junctions.LOCATE_COSTINGS`), and the two answers differ.
            (
                variant,
                payload.get("costing"),
                round(p["lon"], 6),
                round(p["lat"], 6),
                p.get("radius"),
            )
            for p in payload["locations"]
        ]
        unseen = [i for i, key in enumerate(keys) if key not in located]
        if unseen:
            asked = {**payload, "locations": [payload["locations"][i] for i in unseen]}
            answers = ask(asked)
            for i, answer in zip(unseen, answers, strict=False):
                located[keys[i]] = answer
        out = []
        for key in keys:
            if key not in located:
                break
            out.append(located[key])
        return out

    return locate


def raters_of(raws, ctx: Context) -> tuple:
    """The raters' junction ratings near the route's junctions (`Context.raters`), read
    once for a set of junctions and kept for the plan (the events and the waits ask alike)."""
    if ctx.raters is None or not raws:
        return ()
    points = tuple((raw.lon, raw.lat) for raw in raws)
    kept = ctx.rater_reads.get(points)
    if kept is None:
        # A plan's threads may read the same set at once: both read it, and either keeps it.
        kept = ctx.rater_reads[points] = tuple(ctx.raters(points))
    return kept


def events_of_raws(raws, ctx: Context, deadline: routing.Deadline) -> list | None:
    """The junction events of a route's raw junctions, or None where the roads
    or the router could not be asked. Where the clock cut the `/locate` batches off
    part way (`junctions.ReadingCutShort`) the reading is not made of the junctions
    read so far: DeadlineExceeded is raised, so it is neither used nor remembered
    (combined correctness review, S3)."""
    try:
        return junctions.events_of(
            raws,
            ctx.when,
            ctx.with_facility,
            locator(ctx.variant, deadline, ctx.located),
            ctx.group,
            cut_short=(routing.DeadlineExceeded,),
            ratings=ctx.junction_ratings,
            beacons=ctx.beacons,
            # A Mass Ride keeps its own reading (`intersections.assess`): no rated junction is
            # read for it.
            raters=() if ctx.group else raters_of(raws, ctx),
            # A road closed to cars at the ride's time is car-free here only on the graph
            # that routes it as a path, as `routing.classify` reads it (hunt X1). The ride
            # time itself still prices the junctions (rush hour, night).
            closure_when=routing.car_free_reading(ctx.when, ctx.variant),
            long_bike=ctx.long_bike,
            memo=ctx.junction_roads,
        )
    except junctions.ReadingCutShort as error:
        raise routing.DeadlineExceeded(str(error)) from error
    except routing.DeadlineExceeded:
        raise
    except Exception:  # noqa: BLE001 - a route is answered without its intersections
        logger.warning("the intersection events could not be read", exc_info=True)
        return None


def analyse(
    trip: dict, ctx: Context, deadline: routing.Deadline, with_events: bool = True
) -> Analysis | None:
    """A trip's length, exposure, climb and junction events; None where a leg
    cannot be traced. Remembered per plan, by the trip's shapes. Without
    `with_events` (a reading of the stress alone, which is not remembered: its
    traces are) the events are None and no /locate is asked."""
    legs = trip.get("legs") or []
    key = tuple(leg.get("shape", "") for leg in legs)
    if with_events and key in ctx.analyses:
        return ctx.analyses[key]
    # Every leg's trace at once (v0.7.0, "Faster routing" step 3), read in order below.
    routing.prefetch_traces(ctx.variant, ctx.costing, [trip], deadline, ctx.traces)
    pieces: list = []
    raws: list = []
    marks: list = []
    mark_legs: list = []
    offset = 0.0
    via_m: list[float] = []
    graded: list = []
    line: list = []
    for number, leg in enumerate(legs):
        trace = routing._trace(ctx.variant, ctx.costing, leg.get("shape", ""), deadline, ctx.traces)
        if trace is None:
            return None
        shape = routing.decode_polyline6(leg.get("shape", ""))
        line.extend(shape)
        # Each trace read once a plan, at its start, and shifted here (audit S19).
        made, read = routing.trace_reading(trace, shape, marks=True)
        pieces.extend(made)
        raws.extend(trace_junctions.junctions_along(read, offset))
        leg_marks = trace_junctions.marks_along(read, offset)
        marks.extend(leg_marks)
        mark_legs.extend([number] * len(leg_marks))
        graded.append((trace, shape))
        offset += sum(piece.metres for piece in made)
        if number < len(legs) - 1:
            via_m.append(offset)
    real_classes = routing.classify(pieces, ctx.when, ctx.lanes_as_roadway)
    # The plan's one ice price (`read_ice`), by the rated classes, never Novice's shifted ones.
    iced = (
        read_ice(
            routing.grade_profile(trip),
            pieces,
            real_classes,
            line,
            ctx.ice,
            ctx.snow,
            ctx.ice_reports,
            ctx.plowed,
            ctx.snow_scale,
        )  # fmt: skip
        if ctx.ice
        else IceRead([], [], {}, [], 0.0)
    )
    shift = ctx.exposure.shift
    classes = shift_classes(real_classes, shift)
    # A known hazard ridden is searched as the graph prices it, LTS 4 (v0.10.0); the rider
    # is still shown its own rating (`rated_classes`).
    # The kinds as the stress query read them (audit S16), else in a query of their own.
    kinds = routing.hazards_read(real_classes, pieces)
    if kinds is None:
        kinds = route_hazards.kinds_of(pieces)
    priced = hazard_priced(classes, kinds)
    hazard_read = priced is not classes
    classes = priced
    # Read from the traces, so a bridge over or a tunnel under a junction is no pass (J6).
    avoid_passages = []
    if ctx.avoid:
        from .avoid_junctions import graded_line

        graded_points, separated, nodes = graded_line(graded, raws)
        avoid_passages = avoid_model.passages(
            graded_points, ctx.avoid, separated=separated, nodes=nodes
        )
    # The stress figures in hill-weighted metres (409): each piece's metres times its factor.
    hill = hill_of(trip, pieces, ctx)
    hilled = [_Metres(piece.metres * f) for piece, f in zip(pieces, hill, strict=True)]
    stress, _facility = routing.totals(zip(hilled, classes, strict=True))
    halves = half_metres(hilled, classes)
    weights = ctx.exposure.weights
    events = events_of_raws(raws, ctx, deadline) if with_events else None
    # The junctions' waits, the junction model's signals, big roads and stop-sign prices
    # included (hunt J5; the owner, 2026-11-08), each read once for the time and the rank.
    # A path beside a road takes that road's priority (the owner, 2026-12-12), at its waits
    # and at its side-street crossings. Without events no /locate: only the roads beside
    # already read (by an earlier candidate of this plan, or an earlier plan), else as before.
    road_beside = routing.beside_ranks(raws, pieces, real_classes, deadline, ask=with_events)
    found_waits = routing.junction_waits(
        raws,
        ctx.beacons,
        events,
        stop_wait_s_per_ft(ctx),
        ctx.button_ways,
        ctx.when,
        raters=raters_of(raws, ctx),
        rater_medians=ctx.rater_medians,
        speed_kmh=presets.planning_speed_kmh(ctx.costing),
        beside=road_beside,
    )
    turns_read = weigh_turns(trip, [(w.lon, w.lat) for w in found_waits])
    bend_lost_s, slowed_for = 0.0, []
    if ctx.bend_weight > 0:
        bend_lost_s, slowed_for = weigh_bends(
            trip, flat_speed_ms(ctx.costing), [(w.lon, w.lat) for w in found_waits]
        )
    # The crossings along a side path the junction model did not price, by the rated classes.
    crossed = routing.sidepath_crossings_of(raws, pieces, real_classes, events, beside=road_beside)
    crossed_s = sum(c.price_s for c in crossed)
    # Park walks and paths a rater found walkers on, at their caps (`walk_shared.shared_s`),
    # every load few outside the daytime (`walk_shared.loads_at`).
    walkers = walk_shared.loads_at(routing.walkers_read(real_classes, pieces), ctx.walkers_daytime)
    walk_shared_s = walk_shared.shared_s(pieces, walkers, presets.planning_speed_kmh(ctx.costing))
    # Its sidewalk runs longer than a connector at 6 mph, as the time shown counts them
    # (`sidewalk_time_s`), on every ride type.
    sidewalk_s = sidewalk_time_s(trip, pieces, ctx)
    # A fast or group ride's sidewalk longer than a connector, at its own weight, flat and
    # never hill-weighted, so it is in `flat_exposure_m` too (`presets.sidewalk_weight`; the
    # owner, 2026-12-10).
    sidewalk_extra = sidewalks.sidewalk_extra_m(
        pieces,
        classes,
        weights,
        presets.sidewalk_weight(ctx.exposure, flat_speed_ms(ctx.costing) * 3.6),
    )
    # A dry plan's steep descents, where the ride is warned of them (`Context.descent_hold`).
    dry_icy = (
        ice_spots.descents(routing.grade_profile(trip)) if ctx.descent_hold and not ctx.ice else []
    )
    climbing_s, steep_s = hill_cost.profile_cost_s(
        routing.grade_profile(trip),
        ctx.mass_kg,
        flat_speed_ms(ctx.costing),
        ctx.hills,
        ctx.assist_w,
    )
    result = Analysis(
        length_m=float((trip.get("summary") or {}).get("length", 0.0)) * 1000.0,
        cost_s=routing._router_cost(trip) + QUIET_COST_FACTOR * (walk_shared_s + sidewalk_s),
        time_s=float((trip.get("summary") or {}).get("time", 0.0)),
        walk_shared_s=walk_shared_s,
        sidewalk_s=sidewalk_s,
        sidewalk_m=sidewalk_s * flat_speed_ms(ctx.costing),
        exposure_m=sum(weights[tier] * stress[tier] for tier in weights)
        + half_exposure_m(halves, weights)
        + sidewalk_extra,
        climb_m=routing._climb_of(trip),
        pieces=pieces,
        classes=classes,
        events=events,
        via_m=via_m,
        marks=marks,
        mark_legs=mark_legs,
        **stress_totals(stress, halves),
        lts2_weight=ctx.exposure.lts2,
        effort_m=effort.effort_equivalent_m(
            routing.grade_profile(trip),
            float((trip.get("summary") or {}).get("length", 0.0)) * 1000.0,
            ctx.mass_kg,
        )
        or float((trip.get("summary") or {}).get("length", 0.0)) * 1000.0,
        avoid_passages=avoid_passages,
        avoid_junction_m=(
            avoid_model.penalty_s(avoid_passages) / ctx.quiet_cost if ctx.quiet_cost > 0 else 0.0
        ),
        router_climb_m=climbs.router_climb_m(routing.grade_profile(trip), use_hills_of(ctx)),
        steep_s=steep_s,
        hill_m=(climbing_s + steep_s) * flat_speed_ms(ctx.costing)
        + (
            steep_grades.penalty_s(routing.grade_profile(trip)) * flat_speed_ms(ctx.costing)
            if ctx.steep_grades
            else 0.0
        ),
        ice_m=iced.seconds * flat_speed_ms(ctx.costing),
        snow_m=iced.snow_s * flat_speed_ms(ctx.costing),
        snow_unpaved_m=iced.snow_unpaved_s * flat_speed_ms(ctx.costing),
        snow_path_m=sum(iced.snow_m.get(kind, 0.0) for kind in (ice_spots.TRAIL, ice_spots.SIDE)),
        ice_found=iced.reported + iced.icy + iced.snow_runs,
        # On a dry plan that prices descents, read from the profile as the ice reads them.
        very_steep_m=very_steep_of(iced.icy if ctx.ice or not ctx.descent_hold else dry_icy),
        # Not where the ride's steep grades are priced already (`Context.steep_grades`:
        # Novice, Mass Ride, in `hill_m`).
        descent_m=(
            dry_descent_s(dry_icy) * flat_speed_ms(ctx.costing)
            if ctx.descent_hold and not ctx.ice and not ctx.steep_grades
            else 0.0
        ),
        # On every plan, from the classes already read (no call): the direct guard credits an
        # off-road ride's extra dirt (`routing._guard_worth`), and a snow plan holds it.
        unpaved_m=sum(p.metres for p, c in zip(pieces, real_classes, strict=False) if _unpaved(c)),
        hill=hill,
        flat_exposure_m=flat_exposure_m(pieces, classes, weights) + sidewalk_extra,
        rated_lts2_m=stress_totals(*rated_metres(pieces, classes))["lts2_m"],
        real_classes=real_classes if shift or hazard_read else None,
        shift=shift,
        hazard_kinds=kinds,
        scenic=getattr(real_classes, "scenic", None),
        adjustments=getattr(real_classes, "adjustments", None),
        walkers=walkers,
        turns=turns_of(trip),
        turn_load=turns_read.load,
        turn_lost_s=turns_read.lost_s,
        turn_sharp=turns_read.sharp,
        bend_lost_s=bend_lost_s,
        bends=slowed_for,
        sidepath_crossings=len(crossed),
        sidepath_crossing_s=crossed_s,
        sidepath_crossing_m=crossed_s * flat_speed_ms(ctx.costing),
        junction_delay_s=sum(w.seconds for w in found_waits),
        # At the ride type's wait weight, stacked at most 5x the wait shown (Road Bike;
        # `junction_delay.MAX_STACKED_WEIGHT`), given back per unit of that weight.
        junction_ranked_s=junction_delay.ranked_s(
            found_waits, ctx.wait_weight, road_bike_buttons=ctx.road_bike_buttons
        ),
    )
    if with_events:
        ctx.analyses[key] = result
    return result


def sidewalk_time_s(trip: dict, pieces: Sequence, ctx: Context) -> float:
    """What a route's sidewalk runs longer than a connector (`sidewalks.CONNECTOR_M`, crosswalks
    within a run included) add to the router's time when they are timed at
    `sidewalks.SIDEWALK_SPEED_KMH` (`sidewalks.duration_s`). The time shown
    (`routing._sidewalks_timed`) slows every sidewalk metre, connectors included; the ranking
    leaves connectors out, so a cut-through between cul-de-sacs never steers a route.
    The owner, 2026-12-12: "Why doesn't default count that time,
    that's the point of making it slower?": until then only Fast, Group Ride and a ride over
    15 mph counted a long sidewalk in the ranking (at the Avoid weight, kept), and the route
    chosen was timed at 6 mph only after it was chosen. A price in time, never a closure ("avoid
    hard and fast rules and focus on moderating based on penalties and reasonable numbers"); a
    connector is never priced. Only a bicycle's ride, as the time shown.

    Counted once: the router's time is never slowed on a sidewalk (Valhalla 3.9.1 times a
    bicycle at its own speed on every edge), and a route the router chose with its sidewalks
    priced at 6 mph (`routing._sidewalks_router`, on a plan this search does not run on) comes
    with that price taken back out of its cost, so this is the only sidewalk time any reading
    adds."""
    if "bicycle" not in ctx.costing:
        return 0.0
    long_m = sidewalks.longer_than_connectors_m(pieces)
    summary = trip.get("summary") or {}
    router_s = float(summary.get("time", 0.0))
    length_m = float(summary.get("length", 0.0)) * 1000.0
    return sidewalks.duration_s(router_s, length_m, long_m) - router_s


def _unpaved(cls) -> bool:
    """Whether a piece's class says its way is unpaved (`routing.PieceClass.unpaved`)."""
    return bool(getattr(cls, "unpaved", None))


@dataclass(frozen=True)
class _Metres:
    """A piece's metres as the stress figures count them (`analyse`)."""

    metres: float


def hill_of(trip: dict, pieces: list, ctx: Context) -> list[float]:
    """Each traced piece's hill factor (`grade_stress.hill_factors`, 409): the trip's
    elevation profile's counted windows (`routing.grade_profile`, climbs of GRADE_FROM and
    descents past the ride type's brake grade) against its pieces, in metres along the
    route, in the order ridden, at the hills slider's coefficient. All 1 at a coefficient of
    0 ("fine with hills")."""
    lengths = [piece.metres for piece in pieces]
    if ctx.hill_coefficient == 0:
        return [1.0] * len(lengths)
    windows = grade_stress.hill_windows(
        routing.grade_profile(trip), mass_kg=ctx.mass_kg, brake_grade=ctx.brake_grade
    )
    return grade_stress.hill_factors(windows, lengths, ctx.hill_coefficient)


def rated_metres(pieces, classes) -> tuple[dict, dict]:
    """The rated metres by tier, and of each half step (`half_metres`), unweighted."""
    stress, _facility = routing.totals(zip(pieces, classes, strict=True))
    return stress, half_metres(pieces, classes)


def flat_exposure_m(pieces, classes, weights: dict[str, float]) -> float:
    """`Analysis.exposure_m` at a hill factor of 1: the rated metres at the ride's weights."""
    stress, halves = rated_metres(pieces, classes)
    return sum(weights[tier] * stress[tier] for tier in weights) + half_exposure_m(halves, weights)


def stress_totals(stress: dict, halves: dict) -> dict[str, float]:
    """The LTS 2, LTS 3, LTS 4 and Avoid metres the worth rule and the LTS 4 hold read, half
    steps at the midpoints of the strict order's figures (461a; stress-number.md section 3):
    1.5 counts half a metre of LTS 2; 2.5 half of LTS 2 and half of LTS 3; 3.5 half of LTS 3
    and half of LTS 4; 4.5 a whole metre of LTS 4 (never Avoid, 441k), kept apart (`lts45_m`)
    for its midpoint weight. A half step's metres are in its lower level's `stress` figure."""
    return {
        "lts4_m": stress["4"] + stress["5"] + 0.5 * halves["3"],
        "lts3_m": stress["3"] + 0.5 * halves["2"] - 0.5 * halves["3"],
        "lts2_m": stress["2"] + 0.5 * halves["1"] - 0.5 * halves["2"],
        "avoid_m": stress["5"],
        "lts45_m": halves["4"],
        "half35_m": 0.5 * halves["3"],
    }


def half_metres(pieces, classes) -> dict[str, float]:
    """The metres of each half step, keyed by its lower level ("3" is 3.5)."""
    out = dict.fromkeys(("1", "2", "3", "4"), 0.0)
    for piece, cls in zip(pieces, classes, strict=False):
        if getattr(cls, "half", False) and cls[0] in out:
            out[cls[0]] += piece.metres
    return out


def half_weight(tier: str, weights: dict[str, float]) -> float:
    """A half step's weight: the midpoint of its two levels' (461a). LTS 1 weighs 0, so 1.5
    is half of LTS 2's weight (its tiebreak share on most rides)."""
    if tier not in ("1", "2", "3", "4"):
        return weights.get(tier, 0.0)
    return (weights.get(tier, 0.0) + weights.get(str(int(tier) + 1), 0.0)) / 2


def half_exposure_m(halves: dict[str, float], weights: dict[str, float]) -> float:
    """What the half steps add to `exposure_m` over their lower levels' weights."""
    return sum(m * (half_weight(t, weights) - weights.get(t, 0.0)) for t, m in halves.items())


def cautious_tier(cls) -> int | None:
    """A piece's level for an on/off rule (461a): a half step takes the cautious side, the
    level above, except that 4.5 is never Avoid (441k). None where it is not rated."""
    tier = cls[0]
    if tier not in ("1", "2", "3", "4", "5"):
        return None
    level = int(tier)
    if getattr(cls, "half", False) and level < 4:
        level += 1
    return level


def _clear_of_ends(
    along_m: float, total_m: float, vias: list[float], clearance_m: float = ENDPOINT_CLEARANCE_M
) -> bool:
    """Whether a point `along_m` metres along a route of `total_m` is far enough
    (`clearance_m`) from its ends (and from where each via point is reached)."""
    if along_m < clearance_m or total_m - along_m < clearance_m:
        return False
    return all(abs(along_m - via) >= clearance_m for via in vias)


@dataclass(frozen=True)
class Target:
    """A point to exclude, and how bad the road under it is (3-5; a crossing's
    approach counts as 4)."""

    point: tuple[float, float]
    tier: int
    # Metres round the point the router excludes every edge within (`exclude_locations`'
    # `radius`); None for the router's default (the nearest edge). An Avoid-rated
    # junction's is `MATCH_RADIUS_M`, as `core.avoid_junctions.exclusions` asks.
    radius: int | None = None
    # A red crossing's within ENDPOINT_CLEARANCE_M of the route's start, end or a stop
    # (`crossing_targets`): a round whose set with it finds no route is asked again
    # without it (`_search`), the cul-de-sac whose only exit it is.
    at_end: bool = False


def _marks(analysis: Analysis) -> list:
    """The edges' middles; where a reading has none (a route read before they
    were kept), each piece's own middle."""
    if analysis.marks:
        return analysis.marks
    marks, along = [], 0.0
    for piece in analysis.pieces:
        marks.append((along + piece.metres / 2, piece.lon, piece.lat, piece.metres))
        along += piece.metres
    return marks


def calm_targets(analysis: Analysis, ctx: Context, min_tier: int = 3) -> list[Target]:
    """Points along the route's stretches of LTS `min_tier` and worse, one to an
    edge: each the edge's interpolated middle, with the tier of the piece there."""
    kept: list[Target] = []
    total = analysis.length_m
    ends, along = [], 0.0
    for piece in analysis.pieces:
        along += piece.metres
        ends.append(along)
    if not ends:
        return []
    for at, lon, lat, metres in _marks(analysis):
        if metres < CALM_MIN_EDGE_M:
            continue
        level = cautious_tier(analysis.classes[min(bisect.bisect_left(ends, at), len(ends) - 1)])
        if level is None or level < 3 or level < min_tier:
            continue
        point = (lon, lat)
        if kept and haversine(Point(*kept[-1].point), Point(*point)) < CALM_SAMPLE_M:
            continue
        if _clear_of_ends(at, total, analysis.via_m):
            kept.append(Target(point, level))
    if len(kept) > CALM_POINTS_PER_ROUND:
        step = len(kept) / CALM_POINTS_PER_ROUND
        kept = [kept[int(i * step)] for i in range(CALM_POINTS_PER_ROUND)]
    return kept


def avoid_targets(analysis: Analysis, ctx: Context) -> list[Target]:
    """The Avoid-rated junctions the route passes (307), each its own point: an
    exclusion on a junction's node takes out every edge there, which is the way
    round. Not near the route's ends, where the router must leave and arrive."""
    return [
        Target((p.junction.lon, p.junction.lat), 5, int(avoid_model.MATCH_RADIUS_M))
        for p in analysis.avoid_passages
        if _clear_of_ends(p.m, analysis.length_m, analysis.via_m)
    ]


# The steep descents and bridges a round looks for a way round on a plan for ice, at most:
# the longest first; and the rounds of it. OUR DEFAULTS, unmeasured.
ICE_POINTS_PER_ROUND = 6
ICE_ROUNDS = 2
# The ice pass on a plan the search does not read (`refine_ice`): its whole time, seconds
# (our default, unmeasured).
ICE_BUDGET_S = 8.0


# The order a round looks round the spots in, after riders' current reports: descents, long
# unpaved runs, bridges, long trail runs; a spot known only from earlier days last.
_ICE_TARGET_ORDER = {
    ice_spots.DESCENT: 1,
    ice_spots.UNPAVED: 2,
    ice_spots.BRIDGE: 3,
    ice_spots.TRAIL: 4,
}
# What a way round the ice may add in unpaved metres and still be taken: a trace's own
# wobble, no more (our default, unmeasured).
ICE_UNPAVED_SLACK_M = 10.0
# What a route may add in very steep descent and still not count as adding any, metres: the
# elevation samples' rounding (our default, unmeasured).
ICE_STEEP_SLACK_M = 1.0


def ice_steeper(read: Analysis, than: Analysis, ctx: Context) -> bool:
    """Whether, on a plan for ice on any ride but Mountain Bike (`Context.ice_hold_steep`),
    `read` rides more very steep descent than `than`: 8% or more, the grade the ice spots
    call very steep (`steep_grades.VERY_STEEP`, our default), by more than
    ICE_STEEP_SLACK_M.

    Until round 8 such a route was never taken in the other's place (the all-types panel of
    2026-12-10, B2: Novice at "likely" was moved onto two 8% descents by the direct guard
    and the calm search, neither of which priced the ice then). Every step prices it now
    (`priced_ice_m`, each descent by its grade and the plan's level), and the veto on top
    cost more than it saved (the r7 panel of 2026-12-11, B: Group Ride, Rockville to
    Poolesville at "likely", rode 2,697 m of LTS 4 to miss 270 m at 8%). So this only says
    where that price must be weighed besides the score: `better` at the top of the slider,
    and the red pass's second ask (`red_crossings.held_steep`). The direct guard needs no
    word from it: its worth rule charges the ice price (`charged_m`), and between routes as
    busy as each other the charged distance ranks them (`calmer`'s third level)."""
    return (
        ctx.ice_hold_steep
        and ctx.ice > 0
        and read.very_steep_m > than.very_steep_m + ICE_STEEP_SLACK_M
    )


# What a way round ice or snow is charged for each higher or very high stress (orange or red)
# junction it rides, seconds of flat riding at "likely", scaled by the plan's level
# (`ice_spots.scale`): a junction is where a rider brakes, turns and waits for a gap, and on
# a day of ice drivers stop worst there. Our default, unmeasured: about a third of a
# kilometre of trail snow (`ice_spots.SNOW_S_PER_M`). The residual panel of 2026-12-11 (r5,
# Trailmaxxing 1): with ice "likely", King St to Rosslyn left the Mount Vernon Trail for a
# way round with 10 orange junctions where the trail route had 3, to save about 1.7 km of
# trail snow (170 s at this price), 9 minutes slower; the way round counted no junction.
ICE_JUNCTION_S = 30.0


def ice_junctions_m(read: Analysis, ctx: Context) -> float:
    """What a route's orange and red junctions, as the map draws them
    (`avoidance_severity`), are charged on a way round the ice (`ice_way_ok`), metres of
    flat riding. 0 on a plan not for ice, or where the junctions were not read."""
    if not ctx.ice or not read.events:
        return 0.0
    count = sum(1 for e in read.events if avoidance_severity(e) in (model.ORANGE, model.RED))
    return ctx.ice * ICE_JUNCTION_S * count * flat_speed_ms(ctx.costing)


def very_steep_points(read: Analysis) -> list[tuple[float, float]]:
    """The middles of `read`'s very steep descents (`very_steep_of`'s, 8% or more as the
    answer shows the grade), each as the edge there's (lon, lat), clear of the route's ends
    and stops: what a way round a red crossing that `ice_steeper` refused is asked again
    without (`red_crossings._round`)."""
    marks = _marks(read)
    if not marks:
        return []
    out: list[tuple[float, float]] = []
    for spot in read.ice_found or ():
        if spot.kind != ice_spots.DESCENT or very_steep_of([spot]) <= 0:
            continue
        middle = (spot.from_m + spot.to_m) / 2
        if not _clear_of_ends(middle, read.length_m, read.via_m):
            continue
        on = [m for m in marks if abs(m[0] - middle) <= m[3] / 2]
        _at, lon, lat, _metres = min(on or marks, key=lambda m: abs(m[0] - middle))
        if (lon, lat) not in out:
            out.append((lon, lat))
    return out


def ice_way_ok(read: Analysis, best: Analysis, ctx: Context) -> bool:
    """Whether `read` may replace `best` as a way round ice or snow (the route review of
    2026-12-10: a way round was taken on the score alone, and a Novice plan for ice answered
    with a 12% descent the plan with no ice did not have): only where its ice price is lower
    and it adds no unpaved way (not on Mountain Bike, which snow does not price). Very steep
    descent it adds is in that price, each descent by its grade and the plan's level, and is
    no longer refused on top of it (round 8, as `ice_steeper` says of every other step: the
    veto became a price); at the top of the slider `better` asks that it be worth the ice it
    adds. Its snow is no lower price where it comes from a busier route:
    against one, the snow `best` pays over it is waived (`snow_waived_m`). A guard beside
    `_busier` and `more_lts4`; whether the way round is worth its length is still
    `better`'s to say.

    The ice price it must lower counts the orange and red junctions each rides
    (`ice_junctions_m`, ICE_JUNCTION_S each; the residual panel of 2026-12-11): a way round a
    trail's snow by more unsignalled ramp crossings is no way round the ice."""
    # Less snow on a busier route is no lower price (`snow_waived_m`).
    junctions = ice_junctions_m(read, ctx) - ice_junctions_m(best, ctx)
    if read.ice_m + junctions >= best.ice_m - snow_waived_m(best, read, ctx) - 1.0:
        return False
    return not ctx.snow or read.unpaved_m <= best.unpaved_m + ICE_UNPAVED_SLACK_M


def _ice_pool(trip, best, ctx: Context, info: dict):
    """Before the ice rounds: the routes the calm search already read (`Context.ice_pool`:
    the route it started from, the router's alternatives and each round's candidate, its
    guards passed), each taken where it is a better route and a way round the ice
    (`ice_way_ok`). No router call. The search prices the ice too, so this is for the
    alternatives ranked for the ice alone (`Context.alternates_for_ice`), and for the route
    the search started from where a later round left it (the all-types panel, B2)."""
    for candidate, read, excludes in ctx.ice_pool or ():
        if read is best or not ice_way_ok(read, best, ctx) or not better(read, best, ctx):
            continue
        best, trip = read, candidate
        ctx.kept_excludes = list(excludes)
        info["ice_pool"] = info.get("ice_pool", 0) + 1
    return best, trip


def ice_targets(
    analysis: Analysis, ctx: Context, skip: frozenset | set = frozenset()
) -> list[Target]:
    """On a plan for possible ice or snow (`Context.ice`; the owner, 2026-12-06: "Decents,
    bridges, etc should carry a penalty", and of a plan with stops, a loop or a long ride,
    "Why wouldn't we just put the penalties in with all formats?"): the middle of each steep
    descent and bridge the route rides, the longest first, as points for a round to exclude,
    so the router is asked for a way round and the price (`Analysis.ice_m`) says whether
    it is worth its length. So every plan the search reads looks, whatever its shape, not
    only one the router gives alternatives for. Not near the route's ends or stops, where
    the router must leave and arrive. Bridges last: a river's other bridge is a bridge too.
    With snow priced (`Context.snow`, "likely" and up), a long unpaved run comes after the
    descents and a long trail run after the bridges (`ice_spots.snow_runs`).
    `skip`: points a round found no way round, not asked again."""
    if not ctx.ice or not analysis.ice_found:
        return []
    marks = _marks(analysis)
    if not marks:
        return []
    out: list[Target] = []
    spots = sorted(
        analysis.ice_found,
        # A rider's current report first, the worst first; then descents; bridges last. A
        # spot known only from earlier days comes after all of those, so history never takes
        # a round from a steep descent or a bridge (the review of PR #1543).
        key=lambda s: (
            (0 if s.level is not None else 5)
            if s.kind == ice_spots.REPORT
            else _ICE_TARGET_ORDER.get(s.kind, 1),
            -s.seconds,
            -(s.to_m - s.from_m),
        ),
    )
    for spot in spots:
        if len(out) >= ICE_POINTS_PER_ROUND:
            break
        middle = (spot.from_m + spot.to_m) / 2
        if spot.kind in (ice_spots.UNPAVED, ice_spots.TRAIL):
            # A snow run that reaches clear of the route's ends is asked about at its point
            # nearest its middle that is clear (the round-7 panel of 2026-12-11, C,
            # Trailmaxxing 2: a 600 m towpath run centred 470 m from the end was never asked
            # about, though 270 m of it lay past the clearance).
            clear_from = max(spot.from_m, ENDPOINT_CLEARANCE_M)
            clear_to = min(spot.to_m, analysis.length_m - ENDPOINT_CLEARANCE_M)
            if clear_from <= clear_to:
                middle = min(max(middle, clear_from), clear_to)
        if not _clear_of_ends(middle, analysis.length_m, analysis.via_m):
            continue
        # The edge the middle is on, else the nearest edge's middle.
        on = [m for m in marks if abs(m[0] - middle) <= m[3] / 2]
        _at, lon, lat, _metres = min(on or marks, key=lambda m: abs(m[0] - middle))
        if (lon, lat) not in skip and all(t.point != (lon, lat) for t in out):
            out.append(Target((lon, lat), 3))
    return out


# An unpaved snow run at least this long is past what a round's exclusion points can move
# (one point at its middle; the router leaves at one access and rejoins at the next), so the
# ice rounds ask once for the route on the same graph leaning to pavement (`_ice_paved`).
# Our default, unmeasured: about a mile and a quarter, past a short dirt link between trails.
ICE_PAVED_RUN_M = 2000.0


def snow_buys_busier(read: Analysis, best: Analysis, first_exposure: float, ctx: Context) -> bool:
    """Whether `read`, busier than the router's first route by the Traffic-wins guard
    (`_busier`), is busier by no more than the snow it leaves pays for, metre for metre (the
    worth rule's ratio at 80 and below): the bounded waiver's other side (`snow_waived_m`).
    The snow is `snow_exposure_m`'s: the unpaved snow on every ride, and on a narrow-tire
    ride the snowed trail and side path too, at LTS 3 (the round-7 panel of 2026-12-11, C:
    every ice round called any LTS 3 way round "busier" than a snowed LTS 1 trail, so no
    Road Bike winter plan lost a metre of trail). A price, never a closure; a route no
    busier passes; LTS 4 on a ride that holds it is `more_lts4`'s still.

    The snow it leaves is the first route's where that had more than `best`
    (`Context.first_snow_m`): the exposure it is held to is the first route's, so the snow
    is too. Read from `best` alone, a round that had moved the plan off a snowed trail left
    every later way round with no snow to leave and the first route's exposure to meet. The
    r8 panel of 2026-12-11 (Road Bike, new 2): Kensington to Chevy Chase Circle at
    "expected" left 2,341 m of Rock Creek Trail for streets, and the way round the 10% and
    8% descents on those streets was then "busier" than the trail route by any metre."""
    junctions_m = read.avoid_junction_m + read.red_m + busy_extra_m(read, ctx)
    over = (read.rated_exposure_m + junctions_m) - (
        _allowance(first_exposure) + ctx.first_avoid_m + ctx.first_red_m + ctx.first_busy_extra_m
    )
    left = max(snow_exposure_m(best, ctx), ctx.first_snow_m if ctx.snow and ctx.ice else 0.0)
    return over <= max(left - snow_exposure_m(read, ctx), 0.0)


def ice_busier(read: Analysis, best: Analysis, first_exposure: float, ctx: Context) -> bool:
    """The Traffic-wins guard as the ice rounds hold a way round to it (`_ice_rounds`,
    `_ice_router`, `_ice_paved`, `_ice_trail`): busier than the first route (`_busier`) by
    more than the snow it leaves pays for (`snow_buys_busier`)."""
    return _busier(read, first_exposure, ctx) and not snow_buys_busier(
        read, best, first_exposure, ctx
    )


def _ice_paved(trip, best, first_exposure, stop_at, ctx: Context, info: dict):
    """On a plan with snow priced (not Mountain Bike), where the route rides an unpaved snow
    run of ICE_PAVED_RUN_M or more: one ask for the plan's own request on the same graph with
    the router's `avoid_bad_surfaces` raised to the rider's "All paved"
    (`presets.PAVED_SURFACE_AVOIDANCE`), read and held to the ice rounds' own rule
    (`ice_way_ok`, `better`, the LTS 4 hold, a loop kept a loop), busier than the first route
    only by what the dirt's snow pays for (`snow_buys_busier`). The residual panel of
    2026-12-11 (r5, Gravel 3 and Group Ride 1-2): a 16 to 23 km C&O towpath run was never
    moved by one exclusion point. One router call, inside the rounds' own clock.
    `info["snow_round"]`: whether it was asked, taken, or why not (`refused`), and since the
    round-7 panel of 2026-12-11 (C, Gravel 2.4: three of four rounds said "ice" with no
    figures) both routes' deciding figures (`kept`, `candidate`: `snow_figures`) and
    `same_route` where the paved-leaning ask answered with the plan's own line, apart from
    "ice" (no lower ice price, or more unpaved way)."""
    if not ctx.snow or not ctx.ice or best is None:
        return best, trip
    runs = [
        s for s in best.ice_found
        if s.kind == ice_spots.UNPAVED and s.to_m - s.from_m >= ICE_PAVED_RUN_M
    ]  # fmt: skip
    if not runs:
        return best, trip
    said: dict = {"asked": False, "taken": False, "refused": None}
    info["snow_round"] = said
    if stop_at - routing.clock() < REFINE_ROUND_MIN_S:
        said["refused"] = "time"
        return best, trip
    request = {k: v for k, v in ctx.request.items() if k != "alternates"}
    options = {**(request.get("costing_options") or {})}
    bicycle = {**(options.get("bicycle") or {})}
    bicycle["avoid_bad_surfaces"] = max(
        float(bicycle.get("avoid_bad_surfaces") or 0.0), presets.PAVED_SURFACE_AVOIDANCE
    )
    options["bicycle"] = bicycle
    request["costing_options"] = options
    kept = [_exclusion(lon, lat, ctx) for lon, lat in ctx.kept_excludes]
    if kept:
        request["exclude_locations"] = kept
    deadline = routing.Deadline(stop_at, min(ctx.deadline.per_call_s, routing.ALTERNATES_TIMEOUT_S))
    said["asked"] = True
    try:
        candidate = routing._call(ctx.variant, "route", request, deadline).get("trip")
    except routing.RouterRefused:
        said["refused"] = "no_route"
        return best, trip
    if not (candidate or {}).get("legs") or past_ceiling(_trip_m(candidate), ctx):
        said["refused"] = "ceiling" if (candidate or {}).get("legs") else "no_route"
        return best, trip
    if _same_line(candidate, trip):
        said["refused"] = "same_route"
        said["kept"] = snow_figures(best, ctx)
        return best, trip
    read = analyse(candidate, ctx, routing.Deadline(stop_at, ctx.deadline.per_call_s))
    return _ice_weighed(read, candidate, best, trip, first_exposure, ctx, said)


def _same_line(candidate: dict, trip: dict) -> bool:
    """Whether two trips ride the same line: every leg's shape the same."""
    shapes = [leg.get("shape") for leg in candidate.get("legs") or []]
    return bool(shapes) and shapes == [leg.get("shape") for leg in trip.get("legs") or []]


def snow_figures(read: Analysis, ctx: Context) -> dict:
    """What a snow round weighed of a route, for the answer: its length, its unpaved metres,
    its real metres of trail and side path under snow, its ice and snow price in seconds of
    flat riding, its very steep descent, and its exposure as the Traffic-wins guard counts
    it (rated metres at the ride's weights with Avoid-rated and red junctions)."""
    speed = flat_speed_ms(ctx.costing)
    return {
        "length_m": round(read.length_m),
        "unpaved_m": round(read.unpaved_m),
        "snow_path_m": round(read.snow_path_m),
        "ice_s": round(read.ice_m / speed) if speed > 0 else None,
        "very_steep_m": round(read.very_steep_m),
        "exposure_m": round(read.rated_exposure_m + read.avoid_junction_m + read.red_m),
    }


def _ice_weighed(read, candidate, best, trip, first_exposure, ctx: Context, said: dict):
    """A snow round's candidate held to the ice rounds' rule (`ice_way_ok`, `better`, busier
    than the first route only by what the snow it leaves pays for, the LTS 4 hold, a loop
    kept a loop), `said` told which test refused it and both routes' figures."""
    if read is None or read.events is None:
        said["refused"] = "unread"
        return best, trip
    said["kept"] = snow_figures(best, ctx)
    said["candidate"] = snow_figures(read, ctx)
    if not ice_way_ok(read, best, ctx):
        said["refused"] = "ice"
    elif not better(read, best, ctx):
        said["refused"] = "score"
        # Which part of the ranking refused it (`score_figures`, round 10).
        said["score"] = score_figures(read, best, ctx)
    elif ice_busier(read, best, first_exposure, ctx):
        said["refused"] = "busier"
    elif more_lts4(read, ctx.first_lts4, ctx):
        said["refused"] = "lts4"
    elif loop_refused(read, ctx):
        said["refused"] = "loop"
    else:
        said["taken"] = True
        return read, candidate
    return best, trip


# The points the trail twin of the paved ask excludes along a narrow-tire ride's long snowed
# trail runs, at most, and how far apart at least, metres: the winding round's own figures
# (`winding_round.POINTS_PER_ROUND`, `SAMPLE_M`; our defaults, unmeasured), farther apart on
# a run longer than the points cover, so a 17 km trail is asked round along its whole length.
SNOW_TRAIL_POINTS = 60
SNOW_TRAIL_SAMPLE_M = 40.0


def snow_trail_points(best: Analysis, runs: list) -> list[tuple[float, float]]:
    """Points along `runs` (the route's long snowed trail runs, spots with `from_m` and
    `to_m`), the middles of the edges there, about SNOW_TRAIL_SAMPLE_M apart or farther
    (SNOW_TRAIL_POINTS at most over all of them), clear of the route's ends and stops."""
    total = sum(run.to_m - run.from_m for run in runs)
    step = max(SNOW_TRAIL_SAMPLE_M, total / SNOW_TRAIL_POINTS)
    out: list[tuple[float, float]] = []
    last = None
    for at, lon, lat, _metres in _marks(best):
        if not any(run.from_m <= at <= run.to_m for run in runs):
            continue
        if last is not None and at - last < step:
            continue
        if not _clear_of_ends(at, best.length_m, best.via_m):
            continue
        if (lon, lat) not in out:
            out.append((lon, lat))
            last = at
        if len(out) >= SNOW_TRAIL_POINTS:
            break
    return out


def _ice_trail(trip, best, first_exposure, stop_at, ctx: Context, info: dict):
    """`_ice_paved`'s twin for a narrow-tire ride (`Context.snow_path_exposure`: Road Bike,
    Fast, Group Ride): where the route rides an off-street trail run under snow of
    ICE_PAVED_RUN_M or more, one ask for the plan's own request with points along those runs
    excluded (`snow_trail_points`), read and held to the same rule (`_ice_weighed`). The
    round-7 panel of 2026-12-11 (C, Road Bike 1): Georgetown to Great Falls at "likely" rode
    17.8 km of snowed trail, the same line as dry, and one exclusion point at a run's middle
    cannot move a run that long. A price, never a closure: the trail stays where the way
    round is not the better route. One router call, inside the rounds' own clock, and one
    more where the first way round is read and refused (`_ice_trail_again`).
    `info["snow_trail_round"]`: as `snow_round`, with `points` (how many were excluded) and
    `again` (the second ask, in the same words)."""
    if not (ctx.snow and ctx.ice and ctx.snow_path_exposure > 0) or best is None:
        return best, trip
    runs = [
        s for s in best.ice_found
        if s.kind == ice_spots.TRAIL and s.to_m - s.from_m >= ICE_PAVED_RUN_M
    ]  # fmt: skip
    if not runs:
        return best, trip
    said: dict = {"asked": False, "taken": False, "refused": None}
    info["snow_trail_round"] = said
    if stop_at - routing.clock() < REFINE_ROUND_MIN_S:
        said["refused"] = "time"
        return best, trip
    kept = [_exclusion(lon, lat, ctx) for lon, lat in ctx.kept_excludes]
    points = snow_trail_points(best, runs)[: max(MAX_EXCLUDES - len(kept), 0)]
    if not points:
        said["refused"] = "no_points"
        return best, trip
    said["points"] = len(points)
    request = {k: v for k, v in ctx.request.items() if k != "alternates"}
    request["exclude_locations"] = kept + [_exclusion(lon, lat, ctx) for lon, lat in points]
    deadline = routing.Deadline(stop_at, min(ctx.deadline.per_call_s, routing.ALTERNATES_TIMEOUT_S))
    said["asked"] = True
    try:
        candidate = routing._call(ctx.variant, "route", request, deadline).get("trip")
    except routing.RouterRefused:
        said["refused"] = "no_route"
        return best, trip
    if not (candidate or {}).get("legs") or past_ceiling(_trip_m(candidate), ctx):
        said["refused"] = "ceiling" if (candidate or {}).get("legs") else "no_route"
        return best, trip
    read = analyse(candidate, ctx, routing.Deadline(stop_at, ctx.deadline.per_call_s))
    taken, taken_trip = _ice_weighed(read, candidate, best, trip, first_exposure, ctx, said)
    if said["taken"]:
        ctx.kept_excludes = list(ctx.kept_excludes) + points
        return taken, taken_trip
    return _ice_trail_again(read, points, request, trip, best, first_exposure, stop_at, ctx, said)


def busy_run_points(read: Analysis) -> list[tuple[float, float]]:
    """Points along the route's unbroken runs of rated LTS 4, 4.5 and Avoid (`AVOID_TIERS`,
    never shifted) of a quarter mile or more (`ice_spots.SNOW_RUN_MIN_M`, the least snow run
    looked round: shorter is a crossing or a link), the pieces' own middles, about
    SNOW_TRAIL_SAMPLE_M apart or farther (SNOW_TRAIL_POINTS at most), clear of the route's
    ends and stops: what a snow round's second ask leaves out with the trail
    (`_ice_trail_again`)."""
    # Each run: [from_m, to_m, [(middle_m, lon, lat) of each piece]].
    runs: list[list] = []
    at = 0.0
    for piece, cls in zip(read.pieces, read.rated_classes, strict=False):
        metres = float(piece.metres)
        if cls[0] in AVOID_TIERS and metres > 0:
            if not runs or at - runs[-1][1] > 1e-6:
                runs.append([at, at, []])
            runs[-1][1] = at + metres
            runs[-1][2].append((at + metres / 2, piece.lon, piece.lat))
        at += metres
    runs = [run for run in runs if run[1] - run[0] >= ice_spots.SNOW_RUN_MIN_M]
    step = max(SNOW_TRAIL_SAMPLE_M, sum(run[1] - run[0] for run in runs) / SNOW_TRAIL_POINTS)
    out: list[tuple[float, float]] = []
    last = None
    for _from, _to, middles in runs:
        for middle, lon, lat in middles:
            if last is not None and middle - last < step:
                continue
            if not _clear_of_ends(middle, read.length_m, read.via_m):
                continue
            if (lon, lat) not in out:
                out.append((lon, lat))
                last = middle
            if len(out) >= SNOW_TRAIL_POINTS:
                return out
    return out


def _ice_trail_again(
    read, points, request, trip, best, first_exposure, stop_at, ctx: Context, said: dict
):
    """`_ice_trail`'s second and last ask, where its first way round was read and refused:
    the same request with that way round's own snowed runs (`ice_spots.snow_runs`: unpaved
    or trail, a quarter mile and up) and its runs of rated LTS 4 and up as long
    (`busy_run_points`) left out too, so the router is asked for the route that rides
    neither the snowed trail nor the busy road the first ask fell back on. Held to the same
    rule (`_ice_weighed`); one router call, inside the rounds' own clock, and none where the
    first way round has no such run or the points have no room (`MAX_EXCLUDES`).

    The r8 panel of 2026-12-11: Fast, Tenleytown to Georgetown on ice, had only the snowed
    trail (5.41 mi) or all of Wisconsin Avenue (3.43 mi, 3,799 m of LTS 4) to choose from,
    where Road Bike's costing finds 4.96 mi of streets with no LTS 4 (Fast, new 1); and Road
    Bike, Georgetown to Great Falls at "likely", was offered a way round that still rode
    11,194 m of the 19,114 m of snowed path and was refused on its score (Road Bike 1).
    `said["again"]`: what came of it, as `said` itself (`points`: how many more it left out);
    where it is taken, `said` reads as taken with its figures and `said["first"]` keeps the
    first way round's refusal and figures."""
    if read is None or read.events is None:
        return best, trip
    if said.get("refused") == "loop" or stop_at - routing.clock() < REFINE_ROUND_MIN_S:
        return best, trip
    snowed = [s for s in read.ice_found if s.kind in (ice_spots.UNPAVED, ice_spots.TRAIL)]
    room = MAX_EXCLUDES - len(request["exclude_locations"])
    more = [
        point
        for point in snow_trail_points(read, snowed) + busy_run_points(read)
        if point not in points
    ][: max(room, 0)]
    if not more:
        return best, trip
    again: dict = {"asked": True, "taken": False, "refused": None, "points": len(more)}
    said["again"] = again
    asked = {
        **request,
        "exclude_locations": request["exclude_locations"]
        + [_exclusion(lon, lat, ctx) for lon, lat in more],
    }
    deadline = routing.Deadline(stop_at, min(ctx.deadline.per_call_s, routing.ALTERNATES_TIMEOUT_S))
    try:
        candidate = routing._call(ctx.variant, "route", asked, deadline).get("trip")
    except routing.RouterRefused:
        again["refused"] = "no_route"
        return best, trip
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        again["refused"] = "time"
        return best, trip
    if not (candidate or {}).get("legs") or past_ceiling(_trip_m(candidate), ctx):
        again["refused"] = "ceiling" if (candidate or {}).get("legs") else "no_route"
        return best, trip
    try:
        found = analyse(candidate, ctx, routing.Deadline(stop_at, ctx.deadline.per_call_s))
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        again["refused"] = "time"
        return best, trip
    taken, taken_trip = _ice_weighed(found, candidate, best, trip, first_exposure, ctx, again)
    if again["taken"]:
        # The round took a route: `refused` and `candidate` are the taken one's, as on a
        # round taken at its first ask, and the first way round's stay under `first`.
        said["first"] = {"refused": said["refused"], "candidate": said.get("candidate")}
        if "score" in said:
            # The first way round's score figures are its own, not the taken route's.
            said["first"]["score"] = said.pop("score")
        said["taken"], said["refused"], said["candidate"] = True, None, again.get("candidate")
        ctx.kept_excludes = list(ctx.kept_excludes) + points + more
    return taken, taken_trip


def _ice_rounds(
    trip, best, first_exposure, stop_at, ctx: Context, info: dict, rounds: int | None = None
):
    """After the search's own rounds (`_search`), on a plan for ice: the best route's steep
    descents and bridges excluded with what the search kept excluded, the router asked
    again, and the way round taken where it scores better (`better`, whose score holds the
    ice price), has less ice price with no very steep descent or unpaved way added
    (`ice_way_ok`) and passes the search's guards. Rounds of its own, so a way round the ice
    that is not worth it never costs the rider a calmer route the search found, and a
    bridge with no way round says nothing of the search (`info["limited"]` is left as it
    is; the review of PR #1542). A set the router refuses is asked once more by halves."""
    if not ctx.ice or best is None:
        return best, trip
    try:
        best, trip = _ice_paved(trip, best, first_exposure, stop_at, ctx, info)
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["snow_round"] = {**info.get("snow_round", {}), "refused": "time"}
    try:
        best, trip = _ice_trail(trip, best, first_exposure, stop_at, ctx, info)
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["snow_trail_round"] = {**info.get("snow_trail_round", {}), "refused": "time"}
    no_way: set = set()
    for _number in range(ICE_ROUNDS if rounds is None else rounds):
        routing.check_cancel(poll=False)
        targets = ice_targets(best, ctx, no_way)
        if not targets or stop_at - routing.clock() < REFINE_ROUND_MIN_S:
            break
        kept = [_exclusion(lon, lat, ctx) for lon, lat in ctx.kept_excludes]
        room = MAX_EXCLUDES - len(kept)
        if room <= 0:
            break
        targets = targets[:room]
        deadline = routing.Deadline(
            stop_at, min(ctx.deadline.per_call_s, routing.ALTERNATES_TIMEOUT_S)
        )
        taken = False
        attempts = [targets] + (_halves(targets) if len(targets) > 1 else [])
        try:
            for asked in attempts:
                request = {k: v for k, v in ctx.request.items() if k != "alternates"}
                request["exclude_locations"] = kept + [
                    _exclusion(t.point[0], t.point[1], ctx) for t in asked
                ]
                try:
                    candidate = routing._call(ctx.variant, "route", request, deadline).get("trip")
                except routing.RouterRefused:
                    continue
                if not (candidate or {}).get("legs") or past_ceiling(_trip_m(candidate), ctx):
                    continue
                read = analyse(candidate, ctx, routing.Deadline(stop_at, ctx.deadline.per_call_s))
                if (
                    read is not None
                    and read.events is not None
                    and ice_way_ok(read, best, ctx)
                    and better(read, best, ctx)
                    and not ice_busier(read, best, first_exposure, ctx)
                    and not more_lts4(read, ctx.first_lts4, ctx)
                    and not loop_refused(read, ctx)
                ):
                    # What the round traded, for the answer (r8 panel 2026-12-11, Gravel 2:
                    # Herndon to Great Falls on "likely" took 399 m more LTS 3 to leave
                    # 1,393 m of snowed dirt, and the answer said only `ice_rounds: 1`).
                    info.setdefault("ice_rounds_taken", []).append(
                        {"was": snow_figures(best, ctx), "took": snow_figures(read, ctx)}
                    )
                    best, trip, taken = read, candidate, True
                    ctx.kept_excludes = list(ctx.kept_excludes) + [t.point for t in asked]
                    info["ice_rounds"] = info.get("ice_rounds", 0) + 1
                    break
        except (routing.DeadlineExceeded, routing.RouterUnavailable):
            break
        if not taken:
            # No way round these worth taking: not asked again.
            no_way.update(t.point for t in targets)
    return best, trip


def _ice_router(trip, best, first_exposure, stop_at, ctx: Context, info: dict):
    """Before the ice rounds on a plan the search does not read (`refine_ice`): the router
    asked once with the route's steep descents and reported spots dearer (`core.ice_router`,
    Valhalla's `linear_cost_factors`), every one at once and softly, where a round excludes a
    few points hard. Its answer is read and held to the rounds' own rule and guards. Bridges
    are not sent (a line dears one way across, and the router takes the other); they are in
    the price either way (`Analysis.ice_m`). A refusal (a line the router could not follow
    refuses the whole request) is asked once more with the first half, then left."""
    from . import dedodge, ice_router

    factor = ice_router.factor(ctx.ice)
    if factor <= 1 or best is None or stop_at - routing.clock() < REFINE_ROUND_MIN_S:
        return best, trip
    coords = [p for leg in trip.get("legs") or [] for p in routing.decode_polyline6(leg["shape"])]
    asked = ice_router.lines(coords, best.ice_found, factor, dedodge.encode_polyline6)
    if not asked:
        return best, trip
    deadline = routing.Deadline(stop_at, ctx.deadline.per_call_s)
    info["ice_router"] = "kept"
    try:
        for attempt in (asked, asked[: len(asked) // 2]):
            if not attempt:
                break
            request = {k: v for k, v in ctx.request.items() if k != "alternates"}
            request["linear_cost_factors"] = attempt
            try:
                candidate = routing._call(ctx.variant, "route", request, deadline).get("trip")
            except routing.RouterRefused:
                info["ice_router"] = "refused"
                continue
            info["ice_router"] = "kept"
            if not (candidate or {}).get("legs") or past_ceiling(_trip_m(candidate), ctx):
                break
            # Its cost without what the lines added: the ice is priced once, in `ice_m`.
            candidate = ice_router.without_factors(
                candidate,
                [routing.decode_polyline6(line["shape"]) for line in attempt],
                factor,
                best.cost_s / best.length_m if best.length_m > 0 else 0.0,
            )
            read = analyse(candidate, ctx, deadline)
            if (
                read is not None
                and read.events is not None
                and ice_way_ok(read, best, ctx)
                and better(read, best, ctx)
                and not ice_busier(read, best, first_exposure, ctx)
                and not more_lts4(read, ctx.first_lts4, ctx)
                and not loop_refused(read, ctx)
            ):
                best, trip = read, candidate
                info["ice_router"] = "taken"
            break
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["ice_router"] = "time"
    return best, trip


def walker_lines(trip: dict, read: Analysis, flat_kmh: float) -> list[tuple[list, float]]:
    """The runs of `read`'s route that a rater found walkers on (`Analysis.walkers`, at the
    ride's time: all few outside the daytime, `walk_shared.loads_at`) and that
    cap a ride at `flat_kmh` (`walk_shared.cap_kmh`), as (line cut from the route's own shape,
    router factor): the ride's flat speed over the cap, so an edge's cost, its time times its
    stress, becomes its time at the cap times the same stress (`sidewalks.router_factor`'s
    rule). The longest first, at most `ice_router.MAX_LINES`. None where the ride is no faster
    than a run's cap: a 9 mph ride on a 10 mph path loses nothing there."""
    from . import ice_router

    loads = read.walkers or {}
    runs: list[list] = []  # [from_m, to_m, cap]
    at = 0.0
    last = -2
    for index, piece in enumerate(read.pieces):
        load = loads.get(index)
        cap = walk_shared.cap_kmh(piece, load) if load in walk_shared.WALKER_CAP_KMH else None
        if cap is not None and flat_kmh > cap:
            if runs and last == index - 1 and runs[-1][2] == cap:
                runs[-1][1] = at + piece.metres
            else:
                runs.append([at, at + piece.metres, cap])
            last = index
        at += piece.metres
    if not runs:
        return []
    coords = [p for leg in trip.get("legs") or [] for p in routing.decode_polyline6(leg["shape"])]
    out = []
    for a, b, cap in sorted(runs, key=lambda r: r[0] - r[1]):
        line = ice_router.cut(coords, a, b)
        if line:
            out.append((line, flat_kmh / cap))
    return out[: ice_router.MAX_LINES]


def walker_capped_m(read: Analysis, flat_kmh: float) -> float:
    """The metres of `read`'s route under a walker load that caps a ride at `flat_kmh`
    (`walk_shared.cap_kmh`, the runs `walker_lines` sends)."""
    loads = read.walkers or {}
    total = 0.0
    for index, piece in enumerate(read.pieces or []):
        load = loads.get(index)
        if load not in walk_shared.WALKER_CAP_KMH:
            continue
        cap = walk_shared.cap_kmh(piece, load)
        if cap is not None and flat_kmh > cap:
            total += piece.metres
    return total


def _walkers_router(trip, best, first_exposure, stop_at, ctx: Context, info: dict):
    """After the search's rounds: the router asked once with the kept route's runs of walker
    load priced at their caps (`walker_lines`, Valhalla's `linear_cost_factors`), as the ice
    pass prices its descents (`_ice_router`). Valhalla 3.9.1 times a bicycle at its own speed
    on every edge, so without this the search only re-ranks routes that ride a crowded
    promenade at full speed and never asks for the way beside it (the owner, 2026-12-13,
    "walker speed, not LTS": Penn Station to the Inner Harbor). Only where the ride is faster
    than a run's cap. The answer's cost comes back less what the lines added
    (`ice_router.without_factors`), so its reading times the walkers once
    (`walk_shared.shared_s` in `cost_s`), and it is kept only where `better` says so by that
    real cost, under the search's own guards. A refusal is asked once more with half the
    lines, then left."""
    from . import dedodge, ice_router

    if best is None or not best.walkers or stop_at - routing.clock() < REFINE_ROUND_MIN_S:
        return best, trip
    flat_kmh = presets.planning_speed_kmh(ctx.costing)
    sent = walker_lines(trip, best, flat_kmh)
    if not sent:
        return best, trip
    deadline = routing.Deadline(stop_at, ctx.deadline.per_call_s)
    # What a line's factor added, taken back at the line's own rate: its metres at the ride's
    # flat pace (the factor is that pace over the cap, `walker_lines`), never the route's
    # average cost a metre, which stress and the walkers' own time already inflate (review,
    # 2026-12-13: that took back too much and made the same route look cheaper).
    cost_per_m = 3.6 / flat_kmh if flat_kmh > 0 else 0.0
    best_capped_m = walker_capped_m(best, flat_kmh)
    info["walkers_router"] = "kept"
    try:
        for attempt in (sent, sent[: len(sent) // 2]):
            if not attempt:
                break
            request = {k: v for k, v in ctx.request.items() if k != "alternates"}
            request["linear_cost_factors"] = [
                {"shape": dedodge.encode_polyline6(line), "factor": factor}
                for line, factor in attempt
            ]
            try:
                candidate = routing._call(ctx.variant, "route", request, deadline).get("trip")
            except routing.RouterRefused:
                info["walkers_router"] = "refused"
                continue
            info["walkers_router"] = "kept"
            if not (candidate or {}).get("legs") or past_ceiling(_trip_m(candidate), ctx):
                break
            for factor in {factor for _line, factor in attempt}:
                lines = [line for line, f in attempt if f == factor]
                candidate = ice_router.without_factors(candidate, lines, factor, cost_per_m)
            read = analyse(candidate, ctx, deadline)
            if (
                read is not None
                and read.events is not None
                # The ask is for a way off the walkers: an answer that rides as many capped
                # metres is the same route (or no nearer), whatever its cost estimate says.
                and walker_capped_m(read, flat_kmh) < best_capped_m
                and better(read, best, ctx)
                and not _busier(read, first_exposure, ctx)
                and not more_lts4(read, ctx.first_lts4, ctx)
                and not loop_refused(read, ctx)
            ):
                best, trip = read, candidate
                info["walkers_router"] = "taken"
            break
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["walkers_router"] = "time"
    return best, trip


def refine_ice(trip: dict, ctx: Context) -> tuple[dict, dict]:
    """A plan for ice the search does not read (a long ride, a span past its limit;
    `routing.ICE_ROUTER_LIMITS`): the ice alone is looked round, by the router's own
    pricing (`_ice_router`) and then the search's ice rounds (`_ice_rounds`), under the same
    rule and guards as on any plan (never a busier route, a loop kept a loop, the ceiling
    held). The owner, 2026-12-06: "Why wouldn't we just put the penalties in with all
    formats?", "Bridges should get a general penalty by ice forecast", "loops and target
    distance [rides] should include the penalties", "all rides should have it"."""
    info: dict = {"ice_rounds": 0, "ice_router": None}
    if not ctx.ice:
        return trip, info
    try:
        best = analyse(trip, ctx, ctx.deadline)
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        return trip, info
    if best is None:
        return trip, info
    # The route was read with its ice priced (`routing._plan` says so on the answer, `applied`).
    info["read"] = True
    if not best.ice_found:
        return trip, info
    # Its own short budget, and the passes after it left their time (the red crossings', as
    # `refine_long` leaves it): these are the plans whose every reading is long.
    stop_at = min(
        routing.clock() + ICE_BUDGET_S,
        ctx.deadline.at - REFINE_TRACE_RESERVE_S - red_reserve_s(best.length_m),
    )
    first_exposure = best.rated_exposure_m
    ctx.first_avoid_m = best.avoid_junction_m
    ctx.first_red_m = best.red_m
    hold_lts45(ctx, best)
    ctx.first_busy_extra_m = busy_extra_m(best, ctx)
    ctx.first_snow_m = snow_exposure_m(best, ctx)
    ctx.first_lts4 = top_by_leg(best)
    try:
        best, trip = _ice_router(trip, best, first_exposure, stop_at, ctx, info)
        best, trip = _ice_rounds(trip, best, first_exposure, stop_at, ctx, info, rounds=1)
    except routing.RouterRefused:
        # A candidate the router would not trace: the route found so far stays.
        info["refused"] = True
    return trip, info


def _exclusion(lon: float, lat: float, ctx: Context, radius: int | None = None) -> dict:
    """One `exclude_locations` entry: an Avoid-rated junction's point (from a Target or a
    kept point) with `MATCH_RADIUS_M`, so every edge at it goes, else the point alone."""
    if radius is None and any(j.lon == lon and j.lat == lat for j in ctx.avoid):
        radius = int(avoid_model.MATCH_RADIUS_M)
    out: dict = {"lon": lon, "lat": lat}
    if radius:
        out["radius"] = radius
    return out


def crossing_targets(
    analysis: Analysis, ctx: Context, skip: frozenset | set = frozenset()
) -> list[Target]:
    """The Avoid-rated junctions the route passes, then the worst junctions: for each,
    the approach (a point on the edge the route arrives by) and the junction itself, every
    edge within `CROSSING_EXCLUDE_RADIUS_M` of it, so that the next round cannot come at
    the same crossing by another street (review of PR #421), while a sidepath or a bridge
    a few metres off the node stays open (J6).

    A red near the start, the end or a stop is a target as any other (routing hunt 4,
    J4-1: it was left, often the arterial crossing nearest the rider's home, even where
    the way round cost nothing); it is marked `at_end`, so a round it leaves no route
    (the only way out of a cul-de-sac) is asked again without it. `skip`: the reds' points
    a round found no way round (`_search`), left for the next worst."""
    avoid = avoid_targets(analysis, ctx)
    if ctx.group or not analysis.events:
        return avoid
    worst = sorted(
        (
            e
            for e in analysis.events
            if e.approach and e.cost_ft >= REFINE_MIN_EVENT_FT and (e.lon, e.lat) not in skip
        ),
        key=lambda e: -e.cost_ft,
    )
    out = list(avoid)
    for e in worst[:CROSSING_POINTS_PER_ROUND]:
        at_end = not _clear_of_ends(e.m, analysis.length_m, analysis.via_m)
        out.append(Target(e.approach, 4, at_end=at_end))
        out.append(Target((e.lon, e.lat), 4, CROSSING_EXCLUDE_RADIUS_M, at_end=at_end))
    return out


def _timed(search: Callable[[dict, Context], tuple[dict, dict]]):
    """`search` (`refine`, `refine_long`), with the seconds it took in its info
    (`search_s`), for the scorecard (docs/SCORECARD.md): a report, never a limit."""

    @functools.wraps(search)
    def timed(trip: dict, ctx: Context) -> tuple[dict, dict]:
        started = routing.clock()
        got, info = search(trip, ctx)
        info["search_s"] = round(routing.clock() - started, 2)
        return got, info

    return timed


@_timed
def refine(trip: dict, ctx: Context) -> tuple[dict, dict]:
    """The best of the original route, the router's own alternatives (where
    `Context.rank_alternates` asks for them) and the routes found by excluding what is
    worst about each in turn, and what the search did.

    The calm search goes down the tiers: the first round excludes the LTS 4 and
    Avoid stretches of the router's own route, later rounds every LTS 3 stretch
    of the candidate before, so the candidates are nested, each calmer and
    longer than the last, and the slider's rate picks among them. A round the
    router has no route for is asked again with only the LTS 4 stretches."""
    info = {
        "rate": ctx.rate,
        "rounds": 0,
        "excluded": 0,
        "limited": None,
        "original_m": None,
        "extra_distance_m": 0.0,
        "exposure_before_m": None,
        "exposure_after_m": None,
    }
    # The route the router gave is read inside the plan's own budget, exactly as
    # the answer would read it, and what it traced is remembered for the answer:
    # a trace that fails here is not asked for again (`routing._trace`). Only the
    # candidates are held to the search's shorter one.
    try:
        best = analyse(trip, ctx, ctx.deadline)
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["limited"] = "time"
        return trip, info
    if best is None:
        info["limited"] = "untraceable"
        return trip, info
    # The search's own time starts once the route is read: reading it is the
    # answer's work, done whether or not anything is searched.
    hard_stop = ctx.deadline.at - REFINE_TRACE_RESERVE_S
    if ctx.stop_at is not None:
        hard_stop = min(hard_stop, ctx.stop_at)
    # Longer in the later look (`core.calmer_later`), still within the plan's own deadline; a
    # long plan's leg (`stop_at`) has its share of the look's longer budget already.
    scale = routing.search_scale() if ctx.stop_at is None else 1.0
    stop_at = min(routing.clock() + ctx.search_budget_s * scale, hard_stop)
    # The Traffic-wins guard's reference, in rated metres (61, 409: `rated_exposure_m`).
    first_exposure = best.rated_exposure_m
    ctx.first_avoid_m = best.avoid_junction_m
    ctx.first_red_m = best.red_m
    hold_lts45(ctx, best)
    ctx.first_busy_extra_m = busy_extra_m(best, ctx)
    ctx.first_snow_m = snow_exposure_m(best, ctx)
    original = best
    info["original_m"] = round(best.length_m, 1)
    info["exposure_before_m"] = round(best.exposure_m, 1)
    info["lts4_m_before"] = round(best.lts4_m, 1)
    info["lts3_m_before"] = round(best.lts3_m, 1)
    ctx.first_lts4 = top_by_leg(best)
    if ctx.options is not None:
        ctx.options.append((trip, best))
    info["top_m_before"] = round(best.top_m, 1)
    # The red junctions, as the map draws them (`red_count`), on the route the search starts
    # from and the one it keeps: a "warning" detour then reads as bought by N crossings (the
    # r5 panel, Default 3: New Carrollton to Bowie at 80, 1.51 times the direct route, said
    # nothing of the reds that paid for its miles).
    info["reds_before"] = red_count(best)
    if ctx.exposure.hold_lts4:
        info["lts4_before_m"] = round(rated_lts4_m(best), 1)
    # On a plan for ice the calm search prices the ice as every other step does
    # (`priced_ice_m`; the all-types panel of 2026-12-10, B2: it ran with the ice unpriced and
    # took a busier, steeper alternative). The ice is then looked round on the route it kept:
    # first among the routes it read, the one it started from with them, then by rounds of
    # its own, asked after the search so a way round not worth its miles never costs a calmer
    # route the search found.
    ctx.ice_pool = [(trip, best, [])] if ctx.ice else None
    best, best_trip = _router_alternates(trip, best, first_exposure, stop_at, ctx, info)
    quick, quick_trip = best, best_trip
    best, best_trip = _search(best_trip, best, first_exposure, stop_at, ctx, info)
    best, best_trip = _other_turns(
        best_trip, best, original, quick, first_exposure, stop_at, ctx, info
    )
    best, best_trip = _off_lts45(best_trip, best, quick, first_exposure, stop_at, ctx, info)
    # Nor may a round give a much faster way back for nothing: it ranks without the waits.
    if ctx.faster_way and quick_trip is not trip and much_faster(quick, best):
        best, best_trip = quick, quick_trip
    # The router never sees a path's walkers: asked once with them priced (`_walkers_router`).
    best, best_trip = _walkers_router(best_trip, best, first_exposure, stop_at, ctx, info)
    best, best_trip = _ice_pool(best_trip, best, ctx, info)
    ctx.ice_pool = None
    best, best_trip = _ice_rounds(best_trip, best, first_exposure, stop_at, ctx, info)
    if ctx.wide:
        best, best_trip = _wide(best, best_trip, first_exposure, stop_at, ctx, info)
    if ctx.seek:
        best, best_trip = _seek(best, best_trip, first_exposure, ctx, info, original)
    info["extra_distance_m"] = round(best.length_m - (info["original_m"] or 0.0), 1)
    info["exposure_after_m"] = round(best.exposure_m, 1)
    info["lts4_m_after"] = round(best.lts4_m, 1)
    info["lts3_m_after"] = round(best.lts3_m, 1)
    info["top_m_after"] = round(best.top_m, 1)
    info["reds_after"] = red_count(best)
    if ctx.exposure.hold_lts4:
        info["lts4_after_m"] = round(rated_lts4_m(best), 1)
    if ctx.options is not None and ctx.alternates:
        pool = [(best_trip, best)] + [o for o in ctx.options if o[0] is not best_trip]
        ctx.candidate_reference = list(ctx.first_lts4)
        ctx.candidates = more_routes(
            pick_candidates(pool, ctx, ctx.first_lts4), ctx, ctx.first_lts4
        )
    return best_trip, info


# The router's own alternative routes (OWNER-DECISIONS 435, "Yes, rank alternatives by
# our own stress measures"): the calm search asks for them once, before its rounds,
# and every one is read and ranked with the router's first route and the search's
# detours by the same rule (`better`: the score below the top of the slider, the
# stress order and the worth of the extra miles at it) and the same guards. The
# rounds then start from whichever ranks first. Valhalla gives alternatives only
# between two locations, and `max_alternates` is 3 (valhalla/valhalla-*.json).
ROUTER_ALTERNATES = 3
# The ask and its readings stop this long before the search's own end, so that at
# least one exclusion round is always left the time to run (the rounds were the
# whole calm search before 435): a round's least and a second over, so an ask that
# times out at its own end still leaves one (re-check, correctness); and the ask is
# not started with less than ALTERNATES_MIN_S left before that. Loops never ask:
# their request has three locations or more.
ALTERNATES_ROUND_RESERVE_S = REFINE_ROUND_MIN_S + 1.0
ALTERNATES_MIN_S = 1.0
# The time allowed for the reading of the first route when the plan starts the ask
# beside it (`ask_alternates_early`): the ask runs on the router no longer than the
# search, starting after that reading, could wait for it, so that an answer it would
# never wait for does not keep a router slot (review of S2b).
EARLY_ALTERNATES_READ_S = 2.0


@dataclass
class EarlyAlternates:
    """The search's ask for the router's alternatives, started by the plan on the pool
    while its first route is read (`ask_alternates_early`): the variant and request
    asked (a copy, so later changes to the plan's own do not reach it) and the pending
    answer."""

    variant: str
    request: dict
    future: Future


def _alternates_request(request: dict) -> dict:
    """The search's ask for alternatives: the request without its work-zone points
    (`exclude_locations`), with ROUTER_ALTERNATES."""
    asked = {k: v for k, v in request.items() if k != "exclude_locations"}
    asked["alternates"] = ROUTER_ALTERNATES
    return asked


def _alternates_limit(variant: str, deadline: routing.Deadline) -> float:
    limit = min(deadline.per_call_s, routing.ALTERNATES_TIMEOUT_S)
    if variant in routing.TWIN_VARIANTS:
        limit = min(limit, routing.WEEKEND_TIMEOUT_S)
    return limit


def ask_alternates_early(
    variant: str, request: dict, deadline: routing.Deadline, beside_first: bool = False
) -> EarlyAlternates | None:
    """Start the search's ask for alternatives (`_router_alternates`) on the pool now,
    beside the reading of the first route, which it does not depend on (S2 of the
    v0.13.0 routing audit). Only where the pool is on: inline it would make the first
    route wait. None where it is off or there is no time for the ask. The ask runs
    no longer than the search could wait for it (EARLY_ALTERNATES_READ_S), the search
    waits for it no longer than it would have for its own ask, and asks again as
    before where the request has changed since.

    `beside_first`: started before the first route is asked (`routing._plan`'s
    `alternates_ahead`, routing speed 2026-12-13, item 1), not after it. Its deadline is
    then the latest the ask made after the first route could have had, the plan's own
    reserve (`deadline.at` less REFINE_TRACE_RESERVE_S and ALTERNATES_ROUND_RESERVE_S),
    so it is never earlier than that ask's: the time the first route and its reading will
    take is not known here (`_route` may make two calls, and a fallback another graph's),
    so the ask after it cannot be matched exactly. It still runs no longer than one call may
    (`_alternates_limit`), as the ask after the first route would, and the search waits for
    it no longer than for its own."""
    if not parallel.enabled():
        return None
    search_stop = deadline.at - REFINE_TRACE_RESERVE_S
    if not beside_first:
        search_stop = min(search_stop, routing.clock() + REFINE_BUDGET_S + EARLY_ALTERNATES_READ_S)
    alt_stop = search_stop - ALTERNATES_ROUND_RESERVE_S
    if alt_stop - routing.clock() < ALTERNATES_MIN_S:
        return None
    asked = copy.deepcopy(_alternates_request(request))
    future = parallel.submit(
        routing._call,
        variant,
        "route",
        copy.deepcopy(asked),
        routing.Deadline(alt_stop, _alternates_limit(variant, deadline)),
    )
    return EarlyAlternates(variant, asked, future)


def _router_alternates(trip, best, first_exposure, stop_at, ctx: Context, info: dict):
    """The best of the router's first route and its alternatives, read and ranked as
    every other candidate (see ROUTER_ALTERNATES), and its trip. The plan's own
    alternatives are used where it already asked for them with this request
    (`Context.router_trips`), and none are asked for again where that ask timed out.
    `info["alternates"]` says how many routes other than this one the router gave,
    how many could be read and passed the guards, whether one was taken, and
    `limited` (`time`: the ask or a reading ran out of its time; null otherwise), and,
    on a plan with snow priced, `refused`: each one ranked and not taken, with `why`
    (`snow_dirt`, `ice_price` or `score`) and both routes' figures (`kept`, `candidate`); it
    is absent where they were not asked for (`Context.rank_alternates` off, a plan
    with stops or a loop, or no time for it)."""
    locations = ctx.request.get("locations") or []
    if not ctx.rank_alternates or len(locations) != 2:
        return best, trip
    # The time a much faster way saves is time at junctions, which the router's cost leaves
    # out: with less than that to save, no alternative is asked for.
    if ctx.faster_way and best.junction_delay_s < FASTER_WAY_SAVES_S:
        return best, trip
    alt_stop = stop_at - ALTERNATES_ROUND_RESERVE_S
    given = ctx.router_trips
    if given is None and alt_stop - routing.clock() < ALTERNATES_MIN_S:
        routing._skipped_for_time()
        return best, trip
    found = {"given": 0, "ranked": 0, "taken": False, "limited": None}
    info["alternates"] = found
    first = best
    if given == []:
        # The plan's own ask for them timed out (`routing._route`): not asked again.
        found["limited"] = "time"
    if given is None:
        request = _alternates_request(ctx.request)
        early = ctx.early_alternates
        if early is not None and (early.variant != ctx.variant or early.request != request):
            # The request changed after the plan asked (the target fitting): asked again.
            early.future.cancel()
            early = None
        started = routing.clock()
        try:
            if early is not None:
                # Waited for no longer than the search's own ask would have run.
                # Read as every other pooled call is (`routing.await_future`), so a cancel of
                # the plan is seen while it waits, not seconds later (review of S7).
                answer = routing.await_future(early.future, timeout=max(alt_stop - started, 0.0))
                # Asked before the plan had settled its ferries (`core.ferries`).
                answer = routing._no_new_ferry(answer)
            else:
                answer = routing._call(
                    ctx.variant,
                    "route",
                    request,
                    routing.Deadline(alt_stop, _alternates_limit(ctx.variant, ctx.deadline)),
                )
        except routing.PlanCancelled:
            # A DeadlineExceeded, but not a slow router: the plan ends here (review of S7).
            raise
        except routing.RouterRefused:
            return best, trip
        except (routing.DeadlineExceeded, routing.RouterUnavailable, TimeoutError) as error:
            logger.warning(
                "the %s router did not answer the calm search's ask for alternatives in"
                " %.1f s (%s); searching without them",
                ctx.variant,
                routing.clock() - started,
                type(error).__name__,
            )
            found["limited"] = "time"
            return best, trip
        given = [answer.get("trip") or {}] + [
            (alternate or {}).get("trip") or {} for alternate in answer.get("alternates") or []
        ]
    own = tuple(leg.get("shape", "") for leg in trip.get("legs") or [])
    best_trip = trip
    # The router's routes are traced together (v0.7.0, "Faster routing" step 3), each then
    # read in turn below as before.
    routing.prefetch_traces(
        ctx.variant,
        ctx.costing,
        [
            candidate
            for candidate in given
            if (candidate.get("legs") or [])
            and tuple(leg.get("shape", "") for leg in candidate["legs"]) != own
            and not past_ceiling(_trip_m(candidate), ctx)
        ],
        routing.Deadline(alt_stop, ctx.deadline.per_call_s),
        ctx.traces,
    )
    for candidate in given:
        legs = candidate.get("legs") or []
        # The route the search starts from is not an alternative to itself.
        if not legs or tuple(leg.get("shape", "") for leg in legs) == own:
            continue
        found["given"] += 1
        if past_ceiling(_trip_m(candidate), ctx):
            continue
        if alt_stop - routing.clock() <= 0:
            found["limited"] = "time"
            break
        try:
            read = analyse(candidate, ctx, routing.Deadline(alt_stop, ctx.deadline.per_call_s))
        except (routing.DeadlineExceeded, routing.RouterUnavailable):
            found["limited"] = "time"
            break
        # The guards every candidate meets: not busier than the router's first route
        # (Traffic wins), the LTS 4 hold, and junctions that could be read.
        if read is None or read.events is None:
            continue
        # A much faster way answers to its own bounds, not Traffic wins (`much_faster`).
        # Held to the route the search began from, so two cannot add up past them.
        faster = ctx.faster_way and much_faster(read, first)
        if more_lts4(read, ctx.first_lts4, ctx):
            continue
        if not faster and _busier(read, first_exposure, ctx):
            continue
        # Past the direct guard's distance and not worth its miles over the first route.
        if too_long(read.length_m, ctx, read):
            continue
        found["ranked"] += 1
        if ctx.options is not None:
            ctx.options.append((candidate, read))
        if ctx.ice_pool is not None:
            ctx.ice_pool.append((candidate, read, []))
        if ctx.faster_way:
            if faster and door_s(read) + read.steep_s < door_s(best) + best.steep_s:
                best, best_trip = read, candidate
                found["taken"] = True
        elif not ctx.alternates_for_ice and better(read, best, ctx):
            best, best_trip = read, candidate
            found["taken"] = True
        elif not ctx.alternates_for_ice and ctx.snow and ctx.ice:
            # On a plan with snow priced, an alternative ranked and not taken says why and
            # both routes' figures, as a snow round does (`snow_figures`; r8 panel
            # 2026-12-11, Gravel 1: Georgetown to Great Falls on "likely" left the towpath for
            # the router's own paved line, the towpath alternative held for its 16.9 km of
            # snowed dirt, and the answer said only `taken: false`). `snow_dirt`: it adds
            # unpaved way under snow that its calm does not pay for (`snow_dirt_unpaid`);
            # `ice_price`: at the top of the slider, the ice and snow it adds, charged one
            # for one, is more than the stress it saves (`ice_price_refused`); `score`: the
            # ranking's own.
            why = alternate_refusal(read, best, ctx)
            found.setdefault("refused", []).append(
                {
                    "why": why,
                    "kept": snow_figures(best, ctx),
                    "candidate": snow_figures(read, ctx),
                    # Which part of the ranking refused it (`score_figures`, round 10).
                    **({"score": score_figures(read, best, ctx)} if why == "score" else {}),
                }
            )
    return best, best_trip


def _through_request(vias, ctx: Context, excludes=(), leg: int = 0) -> dict:
    """`_through`'s request: the leg's start, `vias` (each a `through` location) and its end,
    with `excludes` left out."""
    locations = ctx.request.get("locations") or []
    request = {k: v for k, v in ctx.request.items() if k not in ("alternates", "exclude_locations")}
    if excludes:
        request["exclude_locations"] = [_exclusion(lon, lat, ctx) for lon, lat in excludes]
    request["locations"] = [
        locations[leg],
        *({"lon": lon, "lat": lat, "type": "through"} for lon, lat in vias),
        locations[leg + 1],
    ]
    return request


def _round_deadline(stop_at: float, ctx: Context) -> routing.Deadline:
    """The deadline of one of the search's /route asks: the round's end, each call held to
    the alternatives' timeout."""
    return routing.Deadline(stop_at, min(ctx.deadline.per_call_s, routing.ALTERNATES_TIMEOUT_S))


def _through(
    vias,
    stop_at,
    ctx: Context,
    excludes=(),
    leg: int = 0,
    asked: Future | None = None,
    with_events: bool = True,
):
    """The router's route from the leg's start through `vias` (each a `through`
    location) to its end, read: (reading, trip), (None, None) where there is no
    route or it could not be read, or "time" where the budget or the router ran
    out. The reading's junctions may be None (the caller decides), and are where it is
    read without `with_events` (`analyse`). `leg` is the plan's leg (the stretch between
    consecutive locations); the one leg is asked for alone. `asked`: the same request's
    answer already asked for on the pool (`_through_request`), read here instead."""
    try:
        if asked is not None:
            answer = routing.await_future(asked)
        else:
            request = _through_request(vias, ctx, excludes, leg)
            answer = routing._call(ctx.variant, "route", request, _round_deadline(stop_at, ctx))
        candidate = answer.get("trip") or {}
        if not candidate.get("legs"):
            return None, None
        reading = routing.Deadline(stop_at, ctx.deadline.per_call_s)
        read = (
            analyse(candidate, ctx, reading)
            if with_events
            else analyse(candidate, ctx, reading, with_events=False)
        )
    except routing.RouterRefused:
        return None, None
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        return "time", None
    return read, candidate


# What a metre of each tier counts in the score (Analysis.exposure_m) on every
# ride but the stress-averse ones (`presets.Exposure`, OWNER-DECISIONS 250).
EXPOSURE_WEIGHTS = presets.EXPOSURE_STANDARD.weights
# The tiers the LTS 4 hold counts (OWNER-DECISIONS 250): LTS 4 and Avoid.
LTS4_TIERS = frozenset({"4", "5"})
# Metres of LTS 4 a candidate may have over the router's first route before the
# hold refuses it: a trace's rounding, not a stretch of road.
LTS4_SLACK_M = 1.0

Spans = list[tuple[float, float, float]]


def top_by_leg(analysis: Analysis) -> list[float]:
    """Each leg's top figure: LTS 4 and Avoid metres plus the cost of the red
    junctions in it (`Analysis.top_m`, but with the rated LTS 4 metres, `lts4_by_leg`),
    by traced metres (`leg_bounds`). LTS 4.5 and Avoid count LTS45_TOP_WEIGHT times, as in
    `top_m`, so the hold does not refuse a way round 4.5 that the ranking prefers."""
    bounds = leg_bounds(analysis)
    out = lts4_by_leg(analysis, 1.0 if analysis.shift else presets.LTS45_TOP_WEIGHT)
    for event in analysis.events or ():
        if presets.shifted_severity(avoidance_severity(event), analysis.shift) != "red":
            continue
        for k, (lo, hi) in enumerate(bounds):
            if lo <= event.m < hi or (k == len(bounds) - 1 and event.m >= hi):
                out[k] += event.cost_ft / model.FEET_PER_METRE
                break
    return out


def lts4_by_leg(analysis: Analysis, above: float = 1.0) -> list[float]:
    """Each leg's LTS 4 and Avoid metres, in traced metres (`leg_bounds`): the rated metres,
    not hill-weighted (409), so the LTS 4 hold never lets a candidate buy more LTS 4 by
    leaving out a hill. A metre of LTS 4.5 or Avoid counts `above` times (1: real metres)."""
    bounds = leg_bounds(analysis)
    out = [0.0] * len(bounds)
    along = 0.0
    for piece, cls in zip(analysis.pieces, analysis.classes, strict=False):
        tier = cls[0]
        a, b = along, along + piece.metres
        along = b
        # 3.5 counts half a metre (461a: the midpoint of LTS 3's 0 and LTS 4's 1).
        half = getattr(cls, "half", False)
        share = 1.0 if tier in LTS4_TIERS else 0.5 if tier == "3" and half else 0.0
        if not share:
            continue
        if tier == "5" or _is_lts45(cls):
            share *= above
        for k, (lo, hi) in enumerate(bounds):
            out[k] += share * max(0.0, min(b, hi) - max(a, lo))
    return out


def rated_lts4_m(analysis: Analysis) -> float:
    """The route's rated LTS 4 and Avoid metres, not hill-weighted (`lts4_by_leg`): the LTS 4
    hold's figure, and the answer's `lts4_before_m` and `lts4_after_m`."""
    return sum(lts4_by_leg(analysis))


def more_lts4(read: Analysis, reference: list[float], ctx: Context) -> bool:
    """Whether the LTS 4 hold refuses a candidate (OWNER-DECISIONS 250, amended by
    259): on a stress-averse ride, a larger top figure (LTS 4 and Avoid metres plus
    the cost of the red junctions, `Analysis.top_m`) than `reference` (the router's
    first route's, a leg's each) for the whole of it, or for any leg where it has
    the reference's legs. So LTS 4 may be traded for a red junction's worth, never
    for nothing, and never for leaving out a hill: the LTS 4 metres are the rated ones,
    not hill-weighted (409, `lts4_by_leg`). Never on another ride. The red junctions are
    those red by their own stress (`avoidance_severity`): one red for rush hour's factor
    alone buys no LTS 4 (calm 3, 2026-12-10: 226 m of last-resort sidewalk for a rated 3.5
    signal)."""
    if not ctx.exposure.hold_lts4 or not reference:
        return False
    legs = top_by_leg(read)
    if sum(legs) > sum(reference) + LTS4_SLACK_M:
        return True
    if len(legs) != len(reference):
        return False
    return any(got > first + LTS4_SLACK_M for got, first in zip(legs, reference, strict=True))


# A crossing-only round (the calm rate 0: no calm search, only ways round red junctions) is
# kept only within these bounds of the route the rounds began from (the route-fitness review
# of 2026-12-10, finding 3: four rounds added 1.27 mi and tripled the LTS 4 on a Fast ride,
# five added 430 m of US 41 on an E-bike).
#
# On a ride type without the LTS 4 hold, no more rated LTS 4 and Avoid than
# CROSSING_ROUND_LTS4_SLACK_M over it: about a short block ridden along the busy road to reach
# its signal, never a stretch of it. Our default, not measured. A stress-averse ride
# (`Exposure.hold_lts4`) keeps its own hold instead, unchanged (`more_lts4`, OWNER-DECISIONS
# 259: LTS 4 may be traded for a red junction's worth).
CROSSING_ROUND_LTS4_SLACK_M = 100.0
# On a ride type that is "as close to real time as possible" (`Context.time_first`, Fast: "a
# Fast rider is the one rider who would take the red junction to save a mile"), no more
# door-to-door time (riding, waits and walk-shared seconds) than the larger of these over it.
# Our defaults, not measured.
CROSSING_ROUND_ADDS_S = 60.0
CROSSING_ROUND_ADDS_SHARE = 0.03


def door_s(read: Analysis) -> float:
    """A reading's door-to-door time: the router's, its junction waits and what its opened
    park walks and its long sidewalk runs add (`plan`'s `duration_s`, less a Novice walk's
    change)."""
    return read.time_s + read.junction_delay_s + read.walk_shared_s + read.sidewalk_s


# A much faster way (Stephen, 2026-12-27: "Yes, build and measure it", a faster route may add a
# little LTS 3, never more LTS 4; docs/DEVELOPMENT.md, "The router's own alternatives"). The
# router's cost does not count the waits at junctions. At least this much door-to-door time
# saved, both in seconds and as a share, for at most this much more LTS 3 (a quarter mile).
# Our defaults, not measured.
FASTER_WAY_SAVES_S = 300.0
FASTER_WAY_SAVES_SHARE = 0.10
FASTER_WAY_LTS3_M = 400.0


def much_faster(read: Analysis, best: Analysis) -> bool:
    """Whether `read` may replace `best` for its time though it is busier: much faster door to
    door, with at least as much LTS 1, no more LTS 4 or Avoid (a trace's rounding aside), no
    more red or Avoid junctions, no more unrated way, which would pass as calm, and at most
    FASTER_WAY_LTS3_M more LTS 3. Rated metres, not hill-weighted, so a half step counts in its
    lower level, as the rider is shown it. The steepness it adds, at the hills slider's price
    (`steep_s`), comes off the time it saves."""
    saved = door_s(best) - door_s(read) - max(0.0, read.steep_s - best.steep_s)
    if saved < max(FASTER_WAY_SAVES_S, FASTER_WAY_SAVES_SHARE * door_s(best)):
        return False
    now, _ = rated_metres(read.pieces, read.rated_classes)
    then, _ = rated_metres(best.pieces, best.rated_classes)
    # As priced too: a known hazard road counts as LTS 4 (`hazard_priced`).
    priced, _ = rated_metres(read.pieces, read.classes)
    priced_then, _ = rated_metres(best.pieces, best.classes)
    return (
        now["1"] >= then["1"]
        and now["unknown"] <= then["unknown"] + LTS4_SLACK_M
        and now["3"] <= then["3"] + FASTER_WAY_LTS3_M
        and now["4"] + now["5"] <= then["4"] + then["5"] + LTS4_SLACK_M
        and priced["4"] + priced["5"] <= priced_then["4"] + priced_then["5"] + LTS4_SLACK_M
        and red_count(read) <= red_count(best)
        and read.avoid_junction_m <= best.avoid_junction_m
    )


def crossing_round_refused(read: Analysis, first: Analysis, ctx: Context) -> bool:
    """Whether a crossing-only round's route `read` is refused against `first`, the route
    the rounds began from (`CROSSING_ROUND_LTS4_SLACK_M`, `CROSSING_ROUND_ADDS_S`). Never
    where the calm search runs (a calm rate above 0), whose rounds have their own bars."""
    if ctx.rate > 0:
        return False
    # Not on a ride with the LTS 4 hold: `more_lts4` is its bar (OWNER-DECISIONS 259).
    if (
        not ctx.exposure.hold_lts4
        and rated_lts4_m(read) > rated_lts4_m(first) + CROSSING_ROUND_LTS4_SLACK_M
    ):
        return True
    return ctx.time_first and door_s(read) > crossing_round_limit_s(first)


def crossing_round_limit_s(first: Analysis) -> float:
    """The most door-to-door time a crossing-only round's route may take on Fast, against
    `first`, the route the rounds began from."""
    before = door_s(first)
    return before + max(CROSSING_ROUND_ADDS_S, CROSSING_ROUND_ADDS_SHARE * before)


def route_spans(
    analysis: Analysis,
    lo: float = 0.0,
    hi: float | None = None,
    weights: dict[str, float] | None = None,
) -> tuple[Spans, float | None]:
    """The route's busy stretches as (from, to, weight) in traced metres from
    `lo` (weighted by `weights`, the plan's exposure weights, EXPOSURE_WEIGHTS by
    default), between `lo` and `hi` (the whole route by default), and the traced
    length between them (None for a route with no pieces)."""
    weights = EXPOSURE_WEIGHTS if weights is None else weights
    busy: Spans = []
    along = 0.0
    for piece, cls in zip(analysis.pieces, analysis.classes, strict=False):
        tier = cls[0]
        a, b = along, along + piece.metres
        along = b
        if b <= lo or (hi is not None and a >= hi):
            continue
        a, b = max(a, lo), b if hi is None else min(b, hi)
        half = getattr(cls, "half", False)
        weight = half_weight(tier, weights) if half else weights.get(tier, 0.0)
        if weight:
            busy.append((a - lo, b - lo, weight))
    traced = (along if hi is None else min(hi, along)) - lo
    return busy, (traced or None)


def seek_weights(exposure: presets.Exposure) -> dict[str, float]:
    """The busy road the trail seek looks to replace (`_seek_corridors`): the plan's
    exposure weights for LTS 3 and worse only. LTS 2's weight (FOLLOWUP-LTS2-WEIGHT) is
    left out, so a stretch of LTS 2 never starts a trail seek or its router calls; the
    seek's guards still read the whole exposure, LTS 2 included."""
    return {tier: w for tier, w in exposure.weights.items() if tier != "2"}


def exposure_spans(analysis: Analysis) -> tuple[Spans, float | None]:
    """The route's busy stretches as (from, to, weight) in traced metres, and
    its traced length (None for a route with no pieces)."""
    return route_spans(analysis)


def leg_bounds(analysis: Analysis) -> list[tuple[float, float]]:
    """Where each leg of the route starts and ends, in traced metres."""
    total = sum(piece.metres for piece in analysis.pieces)
    edges = [0.0, *analysis.via_m, total]
    return list(zip(edges, edges[1:], strict=False))


def retrace_m(analysis: Analysis) -> float:
    """The metres of the route on an edge the same leg has already ridden, in either
    direction: an out-and-back along a way to a through point and back. Edges are
    matched by their middles (`_marks`), so the way out and the way back of one edge
    are the one edge. A leg is the stretch between the plan's own locations: a stop
    the rider placed down a dead end is theirs to ride out to and back from."""
    marks = _marks(analysis)
    legs = analysis.mark_legs if len(analysis.mark_legs) == len(marks) else None
    return _retrace_of(marks, legs, leg_bounds(analysis))


# How far either side of a long plan's cut the joined legs are looked at for riding back
# over their own way (`joined_retrace_m`).
CUT_REACH_M = 2_000.0


def joined_retrace_m(reads: list[Analysis], users: list[int]) -> float:
    """The metres a long plan's legs put together (`refine_long`) ride back over their own
    way across a cut, each of `reads` the reading of one cut leg and `users[j]` the plan's own
    leg it is part of. The cuts (`long_legs`) are not the rider's points, so the stretch
    either side of one is one leg; but each cut leg is searched on its own and a cut is a
    plain `break`, so leg j's route may reach the cut along its edge from the far end and leg
    j + 1's leave it back that way: an out-and-back at a place that is no stop, which each
    leg's own `retrace_m` cannot see (hunt V4). Counted as `retrace_m` counts, on the last
    CUT_REACH_M of the one and the first of the other, less what each of those rides twice
    on its own (its own leg's guard's)."""
    total = 0.0
    for j in range(len(reads) - 1):
        if users[j] != users[j + 1]:
            # A point of the rider's own: theirs to turn at.
            continue
        before, after = _marks(reads[j]), _marks(reads[j + 1])
        end = max((m[0] for m in before), default=0.0)
        tail = [m for m in before if m[0] >= end - CUT_REACH_M]
        head = [m for m in after if m[0] <= CUT_REACH_M]
        both = _retrace_of(tail + head, [0] * (len(tail) + len(head)), [])
        total += max(
            0.0,
            both - _retrace_of(tail, [0] * len(tail), []) - _retrace_of(head, [0] * len(head), []),
        )
    return total


def _retrace_of(marks: list, legs: list | None, bounds: list) -> float:
    """`retrace_m` on edge middles (`_marks`), each on the leg `legs` gives it, or by its
    metres along against `bounds` (`leg_bounds`) where there is no such list."""
    cell = RETRACE_MATCH_M
    seen: dict[tuple[int, int, int], list[tuple[float, float, float]]] = {}
    total = 0.0
    leg = 0
    for number, (along, lon, lat, metres) in enumerate(marks):
        if legs is not None:
            leg = legs[number]
        else:
            while leg < len(bounds) - 1 and along >= bounds[leg][1]:
                leg += 1
        x = lon * 111_320.0 * math.cos(math.radians(lat))
        y = lat * 110_540.0
        cx, cy = math.floor(x / cell), math.floor(y / cell)
        again = any(
            math.hypot(x - ox, y - oy) <= RETRACE_MATCH_M
            and abs(metres - om) <= max(RETRACE_MATCH_M, 0.1 * max(metres, om))
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            for ox, oy, om in seen.get((leg, cx + dx, cy + dy), ())
        )
        if again:
            total += metres
        else:
            seen.setdefault((leg, cx, cy), []).append((x, y, metres))
    return total


def doubles_back(read: Analysis, reference_m: float) -> bool:
    """Whether a candidate rides back over its own way more than RETRACE_SLACK_M past
    `reference_m`, the `retrace_m` of the route it would replace."""
    return retrace_m(read) > reference_m + RETRACE_SLACK_M


def _leg_trip(trip: dict, number: int) -> dict:
    """One leg of a trip as a trip of its own."""
    leg = (trip.get("legs") or [])[number]
    return {"legs": [leg], "summary": leg.get("summary") or {}}


# What a trip's summary adds up (the legs' own are summed the same way).
SUMMED = ("length", "time", "cost")


def _splice(trip: dict, number: int, leg_trip: dict) -> dict:
    """The trip with its `number`th leg replaced by the one leg of `leg_trip`."""
    legs = list(trip.get("legs") or [])
    old, new = legs[number], leg_trip["legs"][0]
    legs[number] = new
    summary = dict(trip.get("summary") or {})
    before, after = old.get("summary") or {}, new.get("summary") or {}
    for key in SUMMED:
        if key in summary and key in before and key in after:
            summary[key] = summary[key] - before[key] + after[key]
    return {**trip, "legs": legs, "summary": summary}


def _seek(best, best_trip, first_exposure, ctx: Context, info: dict, original=None):
    """The trail seek (`core.trailseek`), leg by leg (OWNER-DECISIONS 203): for
    each stretch between consecutive locations, the router's route through the
    entry and exit of the best corridors of trail and protected lane near the
    leg's line, each kept where it scores better and is not busier (the same
    score and the same Traffic-wins guard as every other candidate, the guard
    against the leg's own exposure as the router first gave it). A route is
    asked for one leg at a time, and a leg taken is spliced into the trip.

    The seek's whole budget is SEEK_BUDGET_S, past the search's; each leg that
    can run gets its share of what is left, by its straight-line span, and at
    least SEEK_LEG_MIN_S (a candidate's worth), what a leg leaves unused going to the next.
    On a plan with stops each leg's own route is read first, on an allowance of
    its own (SEEK_LEG_READ_S) that the budget is extended by, and a leg that runs
    out of its share ("time") leaves the rest to the legs after it.
    `info["seek"]` says what was found and asked: `asked` counts the proposals
    asked for, `routes` the router's routes (a proposal asked again without the
    exclusions is two), and `whole_trip` what became of a plan with stops'
    spliced trip (`taken`, `busier`, `unread`; None where nothing was spliced)."""
    seek = info["seek"] = {
        "corridors": 0,
        "asked": 0,
        "routes": 0,
        "taken": False,
        "limited": None,
        "whole_trip": None,
        "tried": [],
        "legs": 0,
    }
    if ctx.roadway_only:
        # A ride on the no-trail graph (Mass Ride, or any ride with trails off): there are
        # no trails to seek, and through points would snap to the roads beside
        # them (review r1).
        seek["limited"] = "roadway_only"
        return best, best_trip
    locations = ctx.request.get("locations") or []
    count = len(locations) - 1
    legs = best_trip.get("legs") or []
    if count < 1 or len(ctx.points) != len(locations) or len(legs) != count:
        seek["limited"] = "points"
        return best, best_trip
    seek["legs"] = count
    spans = [
        haversine(Point(*ctx.points[k][:2]), Point(*ctx.points[k + 1][:2])) for k in range(count)
    ]
    runnable = [k for k in range(count) if spans[k] >= trailseek.SEEK_MIN_SPAN_M]
    if not runnable:
        seek["limited"] = "span"
        return best, best_trip
    hard_stop = ctx.deadline.at - REFINE_TRACE_RESERVE_S
    if ctx.stop_at is not None:
        hard_stop = min(hard_stop, ctx.stop_at)
    stop_at = min(routing.clock() + ctx.seek_budget_s, hard_stop)
    if stop_at - routing.clock() < trailseek.SEEK_ROUND_MIN_S:
        seek["limited"] = "time"
        return best, best_trip
    # What the router first gave each leg: the guard's reference.
    first_legs = None
    if count > 1 and original is not None and len(original.via_m) == count - 1:
        first_legs = [
            sum(w * (b - a) for a, b, w in route_spans(original, lo, hi, ctx.exposure.weights)[0])
            for lo, hi in leg_bounds(original)
        ]
    trip, taken = best_trip, False
    # The latest the seek may run to at all is `hard_stop`, whatever the legs'
    # readings take.
    for turn, k in enumerate(runnable):
        before = stop_at - routing.clock()
        if before < trailseek.SEEK_ROUND_MIN_S:
            seek["limited"] = "time"
            break
        if count == 1:
            leg_trip, incumbent, reference = trip, best, first_exposure
            reference_lts4 = list(ctx.first_lts4)
            reference_junctions = ctx.first_avoid_m + ctx.first_red_m
        else:
            # The leg's own route, read with its junctions, on an allowance of
            # its own (combined correctness review, SF1): the reading is what
            # the leg is measured against, not one of its candidates, so it is
            # not taken out of the leg's share. Measured 0.45 to 0.6 s, which
            # left a leg given SEEK_LEG_MIN_S under SEEK_ROUND_MIN_S once it
            # had read its table, every time.
            leg_trip = _leg_trip(trip, k)
            started = routing.clock()
            try:
                incumbent = analyse(
                    leg_trip,
                    ctx,
                    routing.Deadline(
                        min(hard_stop, started + SEEK_LEG_READ_S), ctx.deadline.per_call_s
                    ),
                )
            except (routing.DeadlineExceeded, routing.RouterUnavailable):
                # This leg could not be read in its allowance; a later one may.
                seek["limited"] = "time"
                continue
            finally:
                stop_at = min(hard_stop, stop_at + (routing.clock() - started))
            if incumbent is None:
                continue
            reference = first_legs[k] if first_legs else incumbent.rated_exposure_m
            # The leg's red and Avoid junctions as it stands (P2-5): the router's first
            # route is not read leg by leg for its junctions.
            reference_junctions = incumbent.avoid_junction_m + incumbent.red_m
            reference_lts4 = (
                [ctx.first_lts4[k]]
                if len(ctx.first_lts4) == count
                else [sum(top_by_leg(incumbent))]
            )
        now = routing.clock()
        left = stop_at - now
        if left < trailseek.SEEK_ROUND_MIN_S:
            seek["limited"] = "time"
            break
        share = left * spans[k] / sum(spans[j] for j in runnable[turn:])
        leg_stop = min(stop_at, now + max(share, trailseek.SEEK_LEG_MIN_S))
        room = None if ctx.ceiling_m is None else ctx.ceiling_m - _trip_m(trip)
        rest_m = 0.0 if count == 1 else _trip_m(trip) - _trip_m(leg_trip)
        got = _seek_leg(
            k,
            leg_trip,
            incumbent,
            reference,
            leg_stop,
            ctx,
            seek,
            reference_lts4,
            room,
            rest_m,
            pooled=count == 1,
            reference_junctions_m=reference_junctions,
        )
        if got is not None:
            seek["taken"] = taken = True
            if count == 1:
                best, trip = got
            else:
                trip = _splice(trip, k, got[1])
        # A leg that ran out of its own share leaves the rest of the budget to
        # the legs after it (SF1: leg 0's "time" ended the loop, so the longer
        # leg 1 of Bethesda - Silver Spring - College Park was never tried); a
        # table that cannot be read cannot be read for any leg.
        if seek["limited"] == "table":
            break
    if count > 1 and taken:
        # One reading of the whole route, which the answer reuses: the legs'
        # traces are remembered, the junctions read once.
        try:
            read = analyse(trip, ctx, ctx.deadline)
        except (routing.DeadlineExceeded, routing.RouterUnavailable):
            read = None
        if read is None or read.events is None:
            seek["taken"] = False
            seek["whole_trip"] = "unread"
            seek["limited"] = seek["limited"] or "unread"
            return best, best_trip
        # Traffic wins for the whole trip too (OWNER-DECISIONS 61, 188: "2% +
        # 164 ft" for the plan): each leg's allowance is its own, so n legs
        # could otherwise add n x 50 m between them (review r1).
        # With the red and Avoid junctions on both sides, as `_busier` (hunt 2, P2-5): a
        # leg taken round a red crossing is not "busier" for the LTS 3 it takes on.
        if _busier(read, first_exposure, ctx):
            seek["taken"] = False
            # Its own key as well, so that a "time" from a later leg does not
            # hide it (review r2).
            seek["whole_trip"] = "busier"
            seek["limited"] = seek["limited"] or "busier"
            return best, best_trip
        # A loop's way back stays a different way (OWNER-DECISIONS 266).
        if loop_refused(read, ctx):
            seek["taken"] = False
            seek["whole_trip"] = "overlap"
            seek["limited"] = seek["limited"] or "overlap"
            return best, best_trip
        # And never past the ceiling.
        if too_long(read.length_m, ctx, read):
            seek["taken"] = False
            seek["whole_trip"] = "too_long"
            seek["limited"] = seek["limited"] or "too_long"
            return best, best_trip
        # And the extra miles worth the stress they save (OWNER-DECISIONS 268, 271).
        if read.length_m > best.length_m and not worth_it(best, read, ctx):
            seek["taken"] = False
            seek["whole_trip"] = "not_worth"
            seek["limited"] = seek["limited"] or "not_worth"
            return best, best_trip
        # And never more LTS 4 than the router's first route (item 250).
        if more_lts4(read, ctx.first_lts4, ctx):
            seek["taken"] = False
            seek["whole_trip"] = "more_lts4"
            seek["limited"] = seek["limited"] or "more_lts4"
            return best, best_trip
        # The spliced trip, read whole, is now the search's best and so the answer the
        # routes to choose from are picked against; a leg of it alone is never
        # pooled (B1, `pooled`).
        seek["whole_trip"] = "taken"
        return read, trip
    return best, trip


def _trip_m(trip: dict) -> float:
    """A trip's length in metres, from its summary."""
    return float((trip.get("summary") or {}).get("length", 0.0)) * 1000.0


def _seek_leg(
    k,
    leg_trip,
    incumbent,
    reference,
    stop_at,
    ctx: Context,
    seek: dict,
    reference_lts4=(),
    room_m: float | None = None,
    rest_m: float = 0.0,
    pooled: bool = True,
    reference_junctions_m: float = 0.0,
):
    """The seek on one leg: (reading, trip) of the leg if a candidate was kept,
    else None. `reference` is the leg's exposure as the router first gave it
    (the Traffic-wins guard's), and `reference_lts4` its LTS 4 and Avoid metres
    then, as a one-item list (the LTS 4 hold's, OWNER-DECISIONS 250). `room_m` is
    how many metres longer than the incumbent a candidate may be before the trip
    is past the ceiling (None: no limit), and `rest_m` the length of the rest of the
    trip (the diminishing-returns rule is the whole trip's, `worth_it`).
    `pooled`: whether the candidates read are kept in `Context.options` for the
    routes to choose from. Only where the leg is the whole trip: on a plan with
    more than one leg (a loop, stops) a leg's candidate is one leg of the trip, and
    is never offered as a whole route (combined correctness review, B1).
    `reference_junctions_m`: the reference's Avoid-junction and red-junction metres,
    added to its side of the guard as `_busier` adds them (hunt 2, P2-5)."""
    start, end = ctx.points[k][:2], ctx.points[k + 1][:2]
    span = haversine(Point(*start), Point(*end))
    shape = [
        point
        for leg in leg_trip.get("legs") or []
        for point in routing.decode_polyline6(leg.get("shape", ""))
    ]
    step = max(1, len(shape) // 400)
    guide = [[tuple(start), tuple(end)]] + ([shape[::step] + [shape[-1]]] if shape else [])
    band = trailseek.band_m(span)
    # The leg's deadline before the table, and the table's own statement timeout
    # inside what the leg has (review r1).
    left = stop_at - routing.clock()
    if left < trailseek.SEEK_ROUND_MIN_S:
        seek["limited"] = "time"
        return None
    try:
        segments = trailseek.corridor_segments(
            ctx.schema,
            guide,
            band,
            ctx.with_facility,
            # A road closed to cars is a corridor only on the graph that routes it as a
            # path (`routing.car_free_reading`, hunt X1): elsewhere the router prices it as
            # the road with cars, and a seek offering it would chase a calm it cannot ride.
            routing.car_free_reading(ctx.when, ctx.variant),
            ctx.avoid_gravel,
            timeout_s=min(trailseek.TABLE_TIMEOUT_S, left),
            # Only Road Bike asks to avoid gravel now (api.RouteIn), and its graph prices
            # winding trails as a busy street.
            avoid_winding=ctx.avoid_gravel,
        )
    except trailseek.SeekOutOfTime:
        logger.warning("the trail seek's table read ran past its time")
        seek["limited"] = "time"
        return None
    except routing.PlanCancelled:
        # A newer plan replaced this one: the plan ends here, not without the seek.
        raise
    except Exception:  # noqa: BLE001 - a plan is answered without the seek
        logger.warning("the trail seek could not read the segment table", exc_info=True)
        seek["limited"] = "table"
        return None
    # And again before the corridor search: there is no use finding corridors
    # there is no time to ask for.
    if stop_at - routing.clock() < trailseek.SEEK_ROUND_MIN_S:
        seek["limited"] = "time"
        return None
    route = shape or [tuple(start)]
    segments = trailseek.in_band(segments, start, end, route, band)
    busy, traced_m = route_spans(incumbent, weights=seek_weights(ctx.exposure))
    try:
        corridors = trailseek.find_corridors(
            segments,
            start,
            end,
            shape,
            busy,
            traced_m,
            ctx.rate,
            stop_at=stop_at - trailseek.SEEK_ROUND_MIN_S,
            clock=routing.clock,
        )
    except trailseek.SeekOutOfTime:
        seek["limited"] = "time"
        return None
    except trailseek.SeekError:
        logger.error("the trail seek's corridor search failed", exc_info=True)
        seek["limited"] = "error"
        return None
    seek["corridors"] += len(corridors)
    current = incumbent
    # Held to the leg's own route, not to the best candidate so far, so that each one
    # taken cannot raise the bar by another RETRACE_SLACK_M.
    incumbent_retrace_m = retrace_m(incumbent)
    # The exclusions the search kept for its best route, those in this leg's
    # band only (review r1: up to 150 were sent with every candidate, most of
    # them nowhere near the corridor).
    nearby = trailseek.points_in_band(ctx.kept_excludes, start, end, route, band)
    kept = None
    proposals = trailseek.propose(corridors)
    # Each proposal's first ask (with the kept exclusions) depends only on its vias and
    # `nearby`, so they are asked together on the pool, as `_wide` asks its routes
    # (routing speed 2026-12-13, item 1), and read below in the same order by the same
    # code: the same answers, judged in the same turn. The retries stay one at a time.
    first_asks = _seek_first_asks(proposals, nearby, stop_at, ctx, k)
    try:
        for number, proposal in enumerate(proposals):
            if stop_at - routing.clock() < trailseek.SEEK_ROUND_MIN_S:
                seek["limited"] = "time"
                break
            seek["asked"] += 1
            # With the exclusions the best route so far was found under (so that the
            # way to a trail is as calm as the way the search found), then, if the
            # router has no route with them, without; and without them as well where
            # the route with them is much longer than the corridor's detour says.
            excluded = list(nearby)
            seek["routes"] += 1
            read, candidate = _through(
                proposal.vias,
                stop_at,
                ctx,
                excluded,
                k,
                asked=first_asks[number] if first_asks is not None else None,
            )
            answers = []
            if read is None and excluded:
                seek["routes"] += 1
                read, candidate = _through(proposal.vias, stop_at, ctx, (), k)
                excluded = []
            elif (
                excluded
                and isinstance(read, Analysis)
                and read.length_m > _expected_m(incumbent, proposal)
                and stop_at - routing.clock() >= trailseek.SEEK_ROUND_MIN_S
            ):
                answers.append((read, candidate, excluded, None))
                seek["routes"] += 1
                read, candidate = _through(proposal.vias, stop_at, ctx, (), k)
                excluded = []
                answers.append((read, candidate, excluded, "longer"))
            if not answers:
                answers.append((read, candidate, excluded, None))
            out_of_time = False
            for read, candidate, excluded, retry in answers:
                if read == "time":
                    out_of_time = True
                    continue
                tried = {
                    "leg": k,
                    "excluded": len(excluded),
                    "corridors": len(proposal.corridors),
                    "gain_m": round(proposal.gain_m),
                    "detour_m": round(proposal.detour_m),
                    "outcome": "no_route",
                }
                if retry:
                    tried["retry"] = retry
                seek["tried"].append(tried)
                if read is None:
                    continue
                tried["length_m"] = round(read.length_m)
                tried["exposure_m"] = round(read.exposure_m)
                if read.events is None:
                    tried["outcome"] = "unread"
                    continue
                # The Traffic-wins guard in `_busier`'s form (hunt 2, P2-5): each pass through
                # an Avoid-rated junction and each red junction counted at its cost on both
                # sides. On the exposure alone, a trail corridor round an unsignalised red
                # crossing to a signal, with 150 m more LTS 3 on the way in, was "busier" here
                # and dropped, though the search takes the same route (the Kensington fix).
                busier = (
                    read.rated_exposure_m + read.avoid_junction_m + read.red_m
                    > _allowance(reference) + reference_junctions_m
                )
                tried["lts4_m"] = round(read.lts4_m)
                tried["lts3_m"] = round(read.lts3_m)
                if not ctx.maxcalm:
                    tried["score_gain_s"] = round(current.score(ctx) - read.score(ctx), 1)
                if busier:
                    tried["outcome"] = "busier"
                elif more_lts4(read, list(reference_lts4), ctx):
                    tried["outcome"] = "more_lts4"
                elif doubles_back(read, incumbent_retrace_m):
                    tried["outcome"] = "doubles_back"
                elif room_m is not None and read.length_m - incumbent.length_m > room_m:
                    tried["outcome"] = "too_long"
                elif better(read, current, ctx, rest_m):
                    tried["outcome"] = "taken"
                    kept, current = (read, candidate), read
                    if pooled and ctx.options is not None:
                        ctx.options.append((candidate, read))
                else:
                    tried["outcome"] = "not_better"
                    if pooled and ctx.options is not None:
                        ctx.options.append((candidate, read))
            if out_of_time:
                seek["limited"] = "time"
                break
    finally:
        # A loop that ends early (out of time, or a raise) leaves the proposals after it
        # unread: those still queued on the pool are cancelled, as `fewer_repeats` cancels
        # its, so they do not hold the router's slots (one already running ends at its own
        # deadline, never waited for).
        for future in first_asks or ():
            future.cancel()
    return kept


def _seek_first_asks(proposals, nearby, stop_at, ctx: Context, leg: int) -> list[Future] | None:
    """Each seek proposal's first /route (through its vias, with `nearby` excluded), started
    together on the pool, in the proposals' order; None where they are asked one at a time
    as before (the pool off, fewer than two proposals, or no time for one round)."""
    if (
        len(proposals) < 2
        or not parallel.enabled()
        or stop_at - routing.clock() < trailseek.SEEK_ROUND_MIN_S
    ):
        return None
    deadline = _round_deadline(stop_at, ctx)
    return [
        parallel.submit(
            routing._call,
            ctx.variant,
            "route",
            _through_request(proposal.vias, ctx, list(nearby), leg),
            deadline,
        )
        for proposal in proposals
    ]


def _allowance(exposure_m: float) -> float:
    """The most exposure a candidate may have against a reference's (the
    Traffic-wins guard: EXPOSURE_TOLERANCE and EXPOSURE_SLACK_M over it)."""
    return exposure_m * (1 + EXPOSURE_TOLERANCE) + EXPOSURE_SLACK_M


def _busier(read: Analysis, first_exposure: float, ctx: Context) -> bool:
    """The Traffic-wins guard against the router's first route, with each pass through
    an Avoid-rated junction counted as exposure at its penalty's quiet metres
    (`Analysis.avoid_junction_m`), and each red junction at its own cost in quiet metres
    (`Analysis.red_m`), on both sides: a way round an Avoid junction is not "busier" for
    the LTS 3 it takes on in place of it (308: the route uses one only where there is no
    reasonable alternative), nor is a way round a red crossing. The owner, 2026-10-23, of
    an unsignalised crossing of Connecticut Ave at Decatur Ave, Kensington, at rush hour:
    "essentially impassable". The search excluded it and the router found the way by the
    Plyers Mill Rd signal (about 0.3 mi (0.5 km) longer, 0.2 mi (0.3 km) more LTS 3 and
    no red junction), which this guard refused for its LTS 3 alone. A red junction counts
    one for one, as an Avoid-rated one does: a metre of its cost is a metre of LTS 3, and
    buys half a metre of LTS 4 at the standard weights (LTS 4 weighs 2; 8 on a stress-averse
    ride), so the guard still refuses 0.6 mi (1 km) of LTS 4 for one 4,500 ft (1,372 m) red
    crossing. With no Avoid or red junction on either it is
    the plain guard. The guard's tolerance (`_allowance`) is on the exposure alone: the
    first route's junctions are added at their cost, not scaled up with it. The
    exposure is the rated metres' (`Analysis.rated_exposure_m`, 409): hill avoidance never
    makes a route busier (61), so leaving out a busy climb does not excuse more busy road.

    The extra price of LTS 4.5 and Avoid counts on both sides too (`busy_extra_m`): a way
    round them may ride some LTS 3 in their place, as one round an Avoid-rated junction may.
    The router does not know that price; it is only counted here."""
    mine = read.avoid_junction_m + read.red_m + busy_extra_m(read, ctx)
    theirs = ctx.first_avoid_m + ctx.first_red_m + ctx.first_busy_extra_m
    return read.rated_exposure_m + mine > _allowance(first_exposure) + theirs


# A seek candidate asked with the search's exclusions is asked again without
# them when it is longer than the leg and the corridor's detour by more than
# this share and this many metres (review r1: 145 to 150 exclusions sent the
# router round them).
SEEK_RETRY_OVER = 0.15
SEEK_RETRY_SLACK_M = 500.0


def _expected_m(incumbent: Analysis, proposal) -> float:
    """The length past which a candidate is much longer than its corridor says."""
    return (incumbent.length_m + proposal.detour_m) * (1 + SEEK_RETRY_OVER) + SEEK_RETRY_SLACK_M


def _wide(best, best_trip, first_exposure, stop_at, ctx: Context, info: dict):
    """The wider candidates (WIDE_OFFSETS): the router's route through each
    point off the straight line, kept where it scores better and is not
    busier. `info["wide"]` says how many were asked and whether one was kept."""
    if len(ctx.points) != 2:
        return best, best_trip
    vias = wide_points(ctx.points)
    asked = taken = 0
    # The route the wide search starts from, held fixed as the guards above hold
    # `first_exposure`: each point taken cannot raise the bar.
    start_retrace_m = retrace_m(best)
    locations = ctx.request.get("locations") or []

    def wide_request(lon: float, lat: float) -> dict:
        request = {
            k: v for k, v in ctx.request.items() if k not in ("alternates", "exclude_locations")
        }
        request["locations"] = [
            locations[0],
            {"lon": lon, "lat": lat, "type": "through"},
            locations[-1],
        ]
        return request

    round_deadline = routing.Deadline(
        stop_at, min(ctx.deadline.per_call_s, routing.ALTERNATES_TIMEOUT_S)
    )
    # The wide routes do not depend on each other: asked together, and their traces
    # after them, on the pool (v0.7.0, "Faster routing" step 3); each is then read in
    # turn below, as before. Nothing is started without the time for one round.
    asking = None
    if (
        parallel.enabled()
        and len(vias) > 1
        and len(locations) >= 2
        and stop_at - routing.clock() >= REFINE_ROUND_MIN_S
    ):
        asking = [
            parallel.submit(
                routing._call, ctx.variant, "route", wide_request(lon, lat), round_deadline
            )
            for lon, lat in vias
        ]
        answered = []
        for future in asking:
            try:
                answered.append(routing.await_future(future).get("trip") or {})
            except routing.PlanCancelled:
                # Cancelled while waiting (`core.plan_cancel`): the loop below gives way.
                break
            except Exception:  # noqa: BLE001 - read again, and handled, in the loop below
                continue
        routing.prefetch_traces(
            ctx.variant,
            ctx.costing,
            answered,
            routing.Deadline(stop_at, ctx.deadline.per_call_s),
            ctx.traces,
        )
    for number, (lon, lat) in enumerate(vias):
        if stop_at - routing.clock() < REFINE_ROUND_MIN_S or len(locations) < 2:
            info["limited"] = info["limited"] or "time"
            break
        asked += 1
        try:
            if asking is not None:
                answer = routing.await_future(asking[number])
            else:
                answer = routing._call(ctx.variant, "route", wide_request(lon, lat), round_deadline)
            candidate = answer.get("trip") or {}
            if not candidate.get("legs"):
                continue
            read = analyse(candidate, ctx, routing.Deadline(stop_at, ctx.deadline.per_call_s))
        except routing.RouterRefused:
            continue
        except (routing.DeadlineExceeded, routing.RouterUnavailable):
            info["limited"] = info["limited"] or "time"
            break
        if read is None or read.events is None:
            continue
        busier = _busier(read, first_exposure, ctx)
        busier = busier or more_lts4(read, ctx.first_lts4, ctx)
        busier = busier or too_long(read.length_m, ctx, read)
        busier = busier or doubles_back(read, start_retrace_m)
        if better(read, best, ctx) and not busier:
            best, best_trip = read, candidate
            taken += 1
    info["wide"] = {"asked": asked, "taken": taken > 0}
    return best, best_trip


# The most times a plan asks for the way past its worst junctions by another movement
# (`_other_turns`). Our default, unmeasured.
OTHER_TURNS_ROUNDS = 2
# What such a route may add over the one already picked, metres: a light just past the bad
# turn, not a detour, which is the rounds' work (`_search`). Our default, unmeasured.
OTHER_TURNS_ADD_M = 400.0


def _other_turns(trip, best, first, began, first_exposure, stop_at, ctx: Context, info: dict):
    """`best` and its trip, or a route that leaves the first route's worst junctions by
    another street, where that ranks better. A crossing round (`crossing_targets`) closes
    the whole junction, and so the next light past a bad left too (Vineland to Millville,
    2026-12-29: 2.5 miles round); here only the edge the route leaves by is closed. Guarded
    as a round's route is; `began` is the route the rounds began from (`_search`). The exits
    are closed together, so one that is the only way on ends the asking."""
    closed: list[tuple[float, float]] = []
    current = first
    limit_m = best.length_m + OTHER_TURNS_ADD_M
    found = info["other_turns"] = {"asked": 0, "taken": False}
    for _ in range(OTHER_TURNS_ROUNDS):
        if ctx.group or not current.events:
            break
        worst = sorted(
            (e for e in current.events if e.leave and e.cost_ft >= REFINE_MIN_EVENT_FT),
            key=lambda e: -e.cost_ft,
        )
        new = [e.leave for e in worst[:CROSSING_POINTS_PER_ROUND] if e.leave not in closed]
        if not new or stop_at - routing.clock() < REFINE_ROUND_MIN_S:
            break
        closed += new
        request = {k: v for k, v in ctx.request.items() if k != "alternates"}
        request["exclude_locations"] = [
            *(request.get("exclude_locations") or []),
            *(_exclusion(lon, lat, ctx) for lon, lat in closed),
        ]
        points = [(p["lon"], p["lat"]) for p in request["exclude_locations"]]
        found["asked"] += 1
        try:
            answer = routing._call(
                ctx.variant,
                "route",
                request,
                routing.Deadline(
                    stop_at, min(ctx.deadline.per_call_s, routing.ALTERNATES_TIMEOUT_S)
                ),
            )
            candidate = answer.get("trip") or {}
            if not candidate.get("legs") or past_ceiling(_trip_m(candidate), ctx):
                break
            current = analyse(candidate, ctx, routing.Deadline(stop_at, ctx.deadline.per_call_s))
        except (
            routing.RouterRefused,
            routing.DeadlineExceeded,
            routing.RouterUnavailable,
        ):
            break
        if current is None or current.events is None:
            break
        if (
            _busier(current, first_exposure, ctx)
            or more_lts4(current, ctx.first_lts4, ctx)
            or crossing_round_refused(current, began, ctx)
            or loop_refused(current, ctx)
            or too_long(current.length_m, ctx, current)
            or current.length_m > limit_m
        ):
            continue
        if ctx.options is not None:
            ctx.options.append((candidate, current))
        if ctx.ice_pool is not None:
            ctx.ice_pool.append((candidate, current, points))
        if better(current, best, ctx):
            best, trip = current, candidate
            ctx.kept_excludes = points
            found["taken"] = True
    return best, trip


# The most times a plan asks the router for a way round the LTS 4.5 it rides (`_off_lts45`).
# Our default, unmeasured.
LTS45_ASKS = 3


def _lts45_points(read: Analysis, stretches: Sequence[tuple[int, int]]) -> list:
    """Points along these stretches of the route to exclude, one to an edge, as `calm_targets`
    picks them: clear of the route's ends, and thinned to CALM_POINTS_PER_ROUND."""
    ends = [0.0, *itertools.accumulate(float(p.metres) for p in read.pieces)]
    spans = [(ends[a], ends[b]) for a, b in stretches]
    kept: list[tuple[float, float]] = []
    for at, lon, lat, metres in _marks(read):
        if metres < CALM_MIN_EDGE_M or not any(lo <= at <= hi for lo, hi in spans):
            continue
        if not _is_lts45(read.rated_classes[min(bisect.bisect_left(ends, at), len(ends) - 1) - 1]):
            continue
        if kept and haversine(Point(*kept[-1]), Point(lon, lat)) < CALM_SAMPLE_M:
            continue
        if _clear_of_ends(at, read.length_m, read.via_m):
            kept.append((lon, lat))
    if len(kept) > CALM_POINTS_PER_ROUND:
        step = len(kept) / CALM_POINTS_PER_ROUND
        kept = [kept[int(i * step)] for i in range(CALM_POINTS_PER_ROUND)]
    return kept


def _off_lts45(trip, best, began, first_exposure, stop_at, ctx: Context, info: dict):
    """`best` and its trip, or a way round the LTS 4.5 it rides, where that ranks better with
    its extra price counted (`busy_extra_m`). The router prices LTS 4.5 as LTS 4 and does not
    know that price, so of a 4 and a 4.5 road it takes the shorter: it is asked, LTS45_ASKS
    times at most, with the ridden stretches excluded (`lts45_stretches`). All of them first;
    then, where that way round rides other LTS 4.5, that too; then, of several, each alone.
    Never past the detour limit (`Context.lts45_first`).
    Guarded as a round's route is, with Direct's time limit (`crossing_round_limit_s`) but not
    the crossing rounds' bar on more LTS 4 (`CROSSING_ROUND_LTS4_SLACK_M`): LTS 4 ridden in place
    of 4.5 is what the price is for, and the score charges every metre of it. Not above a calm
    rate of 0, whose rounds ask round every LTS 4 and 4.5 already (`_search`), and nothing is
    asked for a route that rides none."""
    if ctx.rate > 0 or not busy_extra_m(best, ctx) or past_lts45_limit(best, ctx):
        return best, trip
    ridden = lts45_stretches(best.pieces, best.rated_classes)
    if not ridden:
        return best, trip
    found = info["off_lts45"] = {"stretches": len(ridden), "asked": 0, "taken": False}

    def sets_of(read: Analysis, base: Sequence) -> list[list]:
        stretches = lts45_stretches(read.pieces, read.rated_classes)
        groups = [stretches] + ([[s] for s in stretches] if len(stretches) > 1 else [])
        points = [_lts45_points(read, group) for group in groups]
        return [[*base, *(p for p in new if p not in base)] for new in points if new]

    longest_m = lts45_detour_limit_m(ctx.lts45_first.ridden_m)
    waiting = sets_of(best, ctx.kept_excludes)
    sent: set[frozenset] = set()
    while waiting and found["asked"] < LTS45_ASKS:
        points = waiting.pop(0)[:MAX_EXCLUDES]
        if frozenset(points) in sent:
            continue
        if stop_at - routing.clock() < REFINE_ROUND_MIN_S:
            break
        sent.add(frozenset(points))
        request = {k: v for k, v in ctx.request.items() if k != "alternates"}
        request["exclude_locations"] = [
            *(request.get("exclude_locations") or []),
            *(_exclusion(lon, lat, ctx) for lon, lat in points),
        ]
        found["asked"] += 1
        try:
            answer = routing._call(ctx.variant, "route", request, _round_deadline(stop_at, ctx))
            candidate = answer.get("trip") or {}
            if not candidate.get("legs") or past_ceiling(_trip_m(candidate), ctx):
                continue
            if _trip_m(candidate) > longest_m:
                found["too_long"] = found.get("too_long", 0) + 1
                continue
            # Too slow for Fast by its riding time alone (`crossing_round_refused`): not read.
            ride_s = float((candidate.get("summary") or {}).get("time") or 0.0)
            if ctx.time_first and ride_s > crossing_round_limit_s(began):
                continue
            read = analyse(candidate, ctx, routing.Deadline(stop_at, ctx.deadline.per_call_s))
        except routing.RouterRefused:
            continue
        except (routing.DeadlineExceeded, routing.RouterUnavailable):
            break
        if read is None or read.events is None:
            continue
        if (
            _busier(read, first_exposure, ctx)
            or more_lts4(read, ctx.first_lts4, ctx)
            or (ctx.time_first and door_s(read) > crossing_round_limit_s(began))
            or loop_refused(read, ctx)
            or too_long(read.length_m, ctx, read)
            or not better(read, best, ctx)
        ):
            waiting[:0] = sets_of(read, points)[:1]
            continue
        if ctx.options is not None:
            ctx.options.append((candidate, read))
        best, trip = read, candidate
        ctx.kept_excludes = points
        found["taken"] = True
        waiting = sets_of(read, points)
    return best, trip


def _halves(targets: list[Target]) -> list[list[Target]]:
    """The first and the second half of a list of targets, for a round whose
    whole set sent the route past the ceiling."""
    if len(targets) < 4:
        return []
    middle = len(targets) // 2
    return [targets[:middle], targets[middle:]]


def early_stop_on() -> bool:
    """Whether the calm search stops at its bound (`CALM_EARLY_STOP`), or only records it."""
    from django.conf import settings

    return bool(getattr(settings, "CALM_EARLY_STOP", CALM_EARLY_STOP))


def early_stop_skipped(ctx: Context) -> str | None:
    """Why the early stop's bound does not hold on this search (None: it holds).

    - `maxcalm`: the top of the slider ranks by `calmer`, not by the score;
    - `ice`: a plan for ice keeps every round's route for its ice pool (`_ice_pool`), and the
      snow it may waive (`snow_waived_m`) can take cost off a candidate's score;
    - `options`: the rounds' routes are kept as options (a long plan's legs, the routes to
      offer), so a later round counts though it is not the best;
    - `hills`: a ride that seeks climbs (`hills_seek_weight`), or a hill factor under 1
      (none is, while `grade_stress.coefficient_for` is never negative), could take score off;
    - `rate`: a calm rate under 0 (none is) would too."""
    if ctx.maxcalm:
        return "maxcalm"
    if ctx.ice:
        return "ice"
    if ctx.options is not None:
        return "options"
    if ctx.hill_coefficient < 0 or ctx.hills_seek_weight > 0:
        return "hills"
    if ctx.rate < 0:
        return "rate"
    return None


def _early_stop_bound(current: Analysis, best: Analysis, seen: Sequence[Analysis], ctx) -> bool:
    """Whether no round after the one that read `current` can win over `best` (see
    CALM_EARLY_STOP): `current` is the route of the exclusions every later round keeps, so
    its router cost is the least any later round's can be; every other term of `score` is
    at least 0 but the router's climbing charge, which the rider's takes the place of, for
    which a margin (EARLY_STOP_CLIMB_FACTOR times the most of it net of the rider's on any
    route read so far, `seen`, at least EARLY_STOP_FLOOR_M) is kept."""
    router_s = current.cost_s - QUIET_COST_FACTOR * (current.walk_shared_s + current.sidewalk_s)
    net_climb_m = max((max(r.router_climb_m - r.hill_m, 0.0) for r in seen), default=0.0)
    margin_s = ctx.quiet_cost * max(EARLY_STOP_CLIMB_FACTOR * net_climb_m, EARLY_STOP_FLOOR_M)
    return router_s - margin_s >= best.score(ctx) - IMPROVEMENT_EPS_S


def _search(trip, best, first_exposure, stop_at, ctx: Context, info: dict):
    """The rounds of exclusion and re-routing (see `refine`): the best reading
    and its trip."""
    # The early stop (CALM_EARLY_STOP), on or in shadow: `at_round`, the round after which
    # its bound said no later round could win (None: never); `rounds_after`, the rounds run
    # after it all the same (shadow); `later_won`, whether one of them still took the best
    # (shadow: never, if the bound is sound); `skipped`, why the bound does not apply here.
    stop_on = early_stop_on()
    early = info["early_stop"] = {
        "on": stop_on,
        "at_round": None,
        "rounds_after": 0,
        "later_won": False,
        "skipped": early_stop_skipped(ctx),
    }
    seen = [best]
    current = best
    best_trip = trip
    # The route the rounds begin from, which a crossing-only round is held to.
    began = best
    rounds = REFINE_MAX_ROUNDS if ctx.rate > 0 else CROSSING_ONLY_ROUNDS
    excluded: list[Target] = []
    # Every exclusion set sent, so that none is sent twice (in any order).
    sent: set[frozenset] = set()
    # The nodes of the reds near an end a round had to leave out to find a route
    # (`Target.at_end`): not asked again (`crossing_targets`' `skip`).
    no_way: set = set()
    stale = 0
    for number in range(rounds):
        # A plan the rider has replaced (`core.plan_cancel`) ends here, between rounds,
        # rather than reading each round's routes only to find every call refused.
        routing.check_cancel(poll=False)
        # A crossing-only search past its first round is an answer as good as it was
        # with that round alone (before CROSSING_ONLY_ROUNDS was more than one): a later
        # round that cannot run or fails leaves `limited` unset, so the answer is cached
        # and says nothing. Not with a red still on the best route: there the round that
        # failed is said whatever stopped it (hunt S, low note: only the time branch did),
        # so the plan does not count as searched whole and the red pass still runs
        # (`core.red_crossings`).
        said = ctx.rate > 0 or number == 0 or red_count(best) > 0
        new = crossing_targets(current, ctx, no_way)
        if ctx.rate > 0:
            # LTS 4 and Avoid first, if the route has any; then everything busy.
            worst_first = number == 0 and any(c[0] in ("4", "5") for c in current.classes)
            new += calm_targets(current, ctx, 4 if worst_first else 3)
        have = {t.point for t in excluded}
        new = [t for t in dict.fromkeys(new) if t.point not in have]
        if not new:
            break
        # The router takes MAX_EXCLUDES at most: what does not fit is not
        # asked for (review r1: a list cut short at the limit could send the
        # same request again a round later).
        room = MAX_EXCLUDES - len(excluded)
        if room <= 0:
            info["limited"] = "excludes"
            break
        new = new[:room]
        if stop_at - routing.clock() < REFINE_ROUND_MIN_S:
            # A later crossing round the time does not reach, with a red still on the best
            # route, is said too, so the answer is not kept as if it were the search's
            # whole (the PC's check, 2026-10-23: a cold first plan stopped after two rounds
            # with both Kensington reds).
            if said:
                info["limited"] = "time"
            break
        round_deadline = routing.Deadline(
            stop_at, min(ctx.deadline.per_call_s, routing.ALTERNATES_TIMEOUT_S)
        )
        candidate, asked = None, excluded
        attempts = [excluded + new]
        # A red near an end may be the only way out (a cul-de-sac): without it.
        clear = [t for t in new if not t.at_end]
        if clear and len(clear) < len(new):
            attempts.append(excluded + clear)
        worst = [t for t in new if t.tier >= 4]
        if worst and len(worst) < len(new):
            attempts.append(excluded + worst)
        if lts4_as_avoid(ctx):
            # Novice and Nervous: its "worst" is every real LTS 3 (read a level up), so where no
            # route leaves all of it out, ask round its real LTS 4 and up alone (read as Avoid).
            avoid_only = [t for t in new if t.tier >= 5]
            if avoid_only and len(avoid_only) < len(worst or new):
                attempts.append(excluded + avoid_only)
        if ctx.ceiling_m is not None or ctx.over_direct is not None:
            # A set that sends the route past the ceiling is tried again with
            # less (each half of it).
            attempts.extend(excluded + half for half in _halves(new))
        attempts = [a for a in attempts if frozenset(t.point for t in a) not in sent]
        if not attempts:
            break
        over = False
        try:
            for asked in attempts:
                sent.add(frozenset(t.point for t in asked))
                request = {k: v for k, v in ctx.request.items() if k != "alternates"}
                request["exclude_locations"] = [
                    _exclusion(t.point[0], t.point[1], ctx, t.radius) for t in asked
                ]
                try:
                    answer = routing._call(ctx.variant, "route", request, round_deadline)
                except routing.RouterRefused:
                    # Every way out is excluded: ask again with less.
                    continue
                candidate = answer.get("trip") or {}
                if candidate.get("legs"):
                    if past_ceiling(_trip_m(candidate), ctx):
                        # Not read: it is past the ceiling, however calm.
                        over = True
                        candidate = None
                        continue
                    break
                candidate = None
            if candidate is None and not over and all(t.at_end for t in new):
                # Only reds near an end, with no way round (a cul-de-sac's only exit):
                # left, as the round never asked them, and the search goes on.
                no_way.update(t.point for t in new if t.radius)
                continue
            if candidate is None:
                # `ceiling`: the routes found were past the ceiling, which says
                # nothing of whether one is within the target (combined correctness
                # review, S2: it is not the no-fit answer's `target_distance`).
                if said:
                    info["limited"] = "ceiling" if over else "no_route"
                break
            current = analyse(candidate, ctx, routing.Deadline(stop_at, ctx.deadline.per_call_s))
        except (routing.DeadlineExceeded, routing.RouterUnavailable):
            if said:
                info["limited"] = "time"
            break
        kept = {t.point for t in asked}
        no_way.update(t.point for t in new if t.at_end and t.radius and t.point not in kept)
        excluded = asked
        info["excluded"] = len(excluded)
        if current is None:
            if said:
                info["limited"] = "untraceable"
            break
        info["rounds"] += 1
        seen.append(current)
        if early["at_round"] is not None:
            early["rounds_after"] += 1
        busier = _busier(current, first_exposure, ctx)
        # Never more LTS 4 than the router's first route on a stress-averse ride
        # (OWNER-DECISIONS 250), however much calmer the rest of it scores. A
        # round the hold refuses does not count against the search's patience
        # (GATE-corr SF2: it said nothing about whether the next round would
        # improve).
        held = more_lts4(current, ctx.first_lts4, ctx)
        # Nor, on a ride type without that hold, a crossing-only round that adds LTS 4, or on
        # Fast one that adds more than a little time (`crossing_round_refused`).
        held = held or crossing_round_refused(current, began, ctx)
        # A loop's way back stays a different way (OWNER-DECISIONS 266).
        busier = busier or loop_refused(current, ctx)
        # Past the direct guard's distance, a route is weighed as the first one was (the
        # all-types review, B1): not taken where it is not worth its miles over it, though
        # the search goes on from it.
        busier = busier or too_long(current.length_m, ctx, current)
        # A candidate whose junctions could not be read (the database or the
        # router failing) would score as if it had none: it is not taken
        # (review r1), though the search may go on from it.
        unread = current.events is None
        if ctx.options is not None and not (busier or held or unread):
            ctx.options.append((candidate, current))
        if ctx.ice_pool is not None and not (busier or held or unread):
            ctx.ice_pool.append((candidate, current, [t.point for t in excluded]))
        if better(current, best, ctx) and not (busier or held) and not unread:
            best, best_trip, stale = current, candidate, 0
            ctx.kept_excludes = [t.point for t in excluded]
            if early["at_round"] is not None:
                early["later_won"] = True
        elif not held:
            stale += 1
            # A crossing-only round that was not better is often one that found the next
            # red crossing along the same road: the next round, excluding both, is the
            # one that can reach a signal, so the crossing rounds all run; so do the calm
            # rounds while the best route still has a red (the PC's check, 2026-10-23: at
            # 90 the search gave up two rounds in with a 16th St NW stop sign).
            if stale >= REFINE_PATIENCE and ctx.rate > 0 and not red_count(best):
                break
        if (
            early["at_round"] is None
            and early["skipped"] is None
            and _early_stop_bound(current, best, seen, ctx)
        ):
            early["at_round"] = info["rounds"]
            if stop_on:
                # No later round can win: stopped, and not `limited` (nothing was cut short).
                break
    return best, best_trip


# --- A long trip, leg by leg (OWNER-DECISIONS 256, FOLLOWUP-LONG-CALM) ----------------

# The least time (seconds) a long plan must have left, after the router's own
# route, to be cut into legs at all; and what is kept back from the plan's budget
# for the whole route's junctions, read once at the end.
LONG_MIN_START_S = 12.0
LONG_FINAL_RESERVE_S = REFINE_TRACE_RESERVE_S
# And what the legs' searches leave, before that reserve, for the red-crossing pass that
# follows (`core.red_crossings.settle`, which needs `red_crossings.MIN_START_S` and a
# window's router call and reading or two): the legs shared out every second up to the
# reserve, so the last leg searched could end exactly where the pass needed to start and
# a leg whose only fault was a red crossing kept it (the 2026-11-08 hunt, S2). Seconds.
LONG_RED_RESERVE_S = 8.0
# On a long route the pass asks again stretch by stretch with every busy crossing (red and
# orange) left out (`red_crossings.cut`), so its time grows with the route: RED_PASS_S_PER_KM
# seconds a kilometer of route, never under LONG_RED_RESERVE_S nor over RED_PASS_MAX_S (DC to
# Richmond, 314 km: about 25 s for its 12 stretches, about 2 s each: a window route of about
# 25 km and a reading with only that stretch traced again). Both numbers our default,
# unmeasured; well inside every plan budget (`routing.plan_budget_s`).
RED_PASS_S_PER_KM = 0.08
RED_PASS_MAX_S = 30.0


def red_reserve_s(length_m: float) -> float:
    """The red-crossing pass's own time on a route of `length_m` (`RED_PASS_S_PER_KM`):
    what a long Trailmaxxing plan's leg searches leave it (`refine_long`), and how long it
    may go on asking past `red_crossings.MAX_ASKS`."""
    return min(RED_PASS_MAX_S, max(LONG_RED_RESERVE_S, RED_PASS_S_PER_KM * length_m / 1000.0))


# A leg's share of its time that goes to the exclusion rounds; the rest is the
# seek's.
LONG_SEARCH_SHARE = 0.7
# The least time share a leg is searched with (seconds): enough that its rounds' part
# (LONG_SEARCH_SHARE) holds a whole round, the least a round starts with (audit round 3,
# S31). Under it no round could run and the seek's part is too short to ask anything after
# its table read, so the leg could change nothing. A leg whose share by weight is less is
# given this much; once less than this is left, the legs still to come are skipped and keep
# the router's route.
LONG_LEG_MIN_S = REFINE_ROUND_MIN_S / LONG_SEARCH_SHARE + 0.1
# What a leg's weight counts a metre of LTS 4 or Avoid as, against a metre of
# LTS 3 (the order the search ranks by, in a weight).
LONG_LTS4_PRIORITY = 8.0


def _busy_flags(analysis: Analysis) -> list[bool]:
    # A half step on the cautious side (461a): 2.5 is busy.
    return [(cautious_tier(cls) or 0) >= 3 for cls in analysis.classes]


def long_legs(whole: Analysis, ctx: Context) -> list[dict]:
    """The legs a long trip is searched in: each stretch between the plan's own
    locations cut into pieces of about `legsplit.LEG_TARGET_SPAN_M` of straight
    line, at points on the router's own route (`legsplit.split_points`). Each is
    {"a", "b": locations, "user": the plan's leg}."""
    locations = ctx.request.get("locations") or []
    bounds = leg_bounds(whole)
    marks = _marks(whole)
    runs = legsplit.busy_runs([p.metres for p in whole.pieces], _busy_flags(whole))
    legs: list[dict] = []
    for k in range(len(locations) - 1):
        a, b = ctx.points[k][:2], ctx.points[k + 1][:2]
        count = legsplit.leg_count(haversine(Point(*a), Point(*b)))
        lo, hi = bounds[k] if k < len(bounds) else (0.0, 0.0)
        cuts = legsplit.split_points(marks, runs, lo, hi, count)
        stops = [locations[k]] + [
            {"lon": lon, "lat": lat, "type": "break"} for _at, lon, lat in cuts
        ]
        stops.append(locations[k + 1])
        legs.extend({"a": x, "b": y, "user": k} for x, y in zip(stops, stops[1:], strict=False))
    return legs


def _joined(trips: list[dict], like: dict) -> dict:
    """The legs' trips as one trip: each trip's legs, in order, with the
    summary's sums added up (the other keys are `like`'s, the router's own)."""
    summary = dict(like.get("summary") or {})
    for key in SUMMED:
        summary[key] = sum(float((t.get("summary") or {}).get(key, 0.0)) for t in trips)
    return {**like, "legs": [leg for t in trips for leg in t.get("legs") or []], "summary": summary}


def _merge_seek(seeks: list[tuple[int, dict]]) -> dict | None:
    """The legs' seek reports as one: the counts added, the rows named by leg."""
    if not seeks:
        return None
    out: dict = {
        "corridors": 0,
        "asked": 0,
        "routes": 0,
        "taken": False,
        "limited": None,
        "whole_trip": None,
        "tried": [],
        "legs": len(seeks),
    }
    for number, seek in seeks:
        for key in ("corridors", "asked", "routes"):
            out[key] += seek.get(key) or 0
        out["taken"] = out["taken"] or bool(seek.get("taken"))
        out["limited"] = out["limited"] or seek.get("limited")
        out["tried"].extend({**row, "leg": number} for row in seek.get("tried") or [])
    return out


def _point_of(location: dict) -> list[float]:
    return [location["lon"], location["lat"]]


# --- A loop (OWNER-DECISIONS 266) --------------------------------------------------------
#
# "Turn an out-and-back into a loop": the way back is asked for with the way out's
# edges excluded (`exclude_locations` at points along it, thinned until the router
# has a route: the overlap is preferred away, not forced, so a loop may still use the
# one bridge or the one access trail there is). The overlap is the metres of the way
# back on a way the way out also rides, over the way back's metres.
LOOP_OVERLAP_OK = 0.30
# At or past this share the way back is the way out: the answer says it is an
# out-and-back and keeps the router's own route.
LOOP_OUT_AND_BACK = 0.90
# Points are put along the way out this far apart (metres), and none within the
# search's endpoint clearance of its ends or a via point (a loop must be able to
# leave and arrive).
LOOP_SAMPLE_M = 120.0
# The thinning of the exclusions at each attempt (every n-th point), and the time the
# whole step may take (seconds).
LOOP_THINNING = (1, 2, 4, 8)
LOOP_BUDGET_S = 14.0
# A short way out (route fitness review 2026-12-10, 04 finding 4): with ENDPOINT_CLEARANCE_M
# (500 m) kept clear at both ends, a way out under 1,000 m had no point left to exclude, so
# nothing was asked and a trailhead loop was always the out-and-back (Cosca Regional Park,
# 1.0 mi, 100% shared). The clearance of a loop's way out is this share of it where that is
# less: the middle three fifths of any way out can be excluded. Our default, unmeasured.
LOOP_CLEARANCE_SHARE = 0.2
# Where the way back is still the way out, it is asked for once more round each of
# `core.bike_loop`'s shapes on the way out: the equilateral triangle on the leg's two ends,
# either side, through its third corner (`LOOP_TRIANGLE_DEG` off the leg, the leg's length
# from its end). A way back that doubles over itself to reach the corner (more than
# `hillseek.RETRACE_SLACK_M`) is a spur, not a loop, and is not taken.
LOOP_TRIANGLE_DEG = 60.0


def return_overlap(read: Analysis) -> tuple[float, float]:
    """(metres of the last leg on a stretch the legs before it ride, metres of the last
    leg): what a loop's way back shares with its way out. A stretch, not a way: another
    part of a long trail mapped as one way is not shared (`routing.Ridden`, M4-2)."""
    bounds = leg_bounds(read)
    if len(bounds) < 2:
        return 0.0, 0.0
    cut = bounds[-1][0]
    along = 0.0
    out = routing.Ridden()
    back = []
    for piece in read.pieces:
        if along < cut - 1e-6:
            out.add(piece)
        else:
            back.append(piece)
        along += piece.metres
    shared = sum(p.metres for p in back if out.has(p))
    return shared, sum(p.metres for p in back)


def overlap_share(read: Analysis) -> float:
    shared, back = return_overlap(read)
    return shared / back if back > 0 else 0.0


def loop_refused(read: Analysis, ctx: Context) -> bool:
    """Whether a candidate shares more of the way back with the way out than the loop
    has (or than LOOP_OVERLAP_OK, if the loop has less)."""
    if ctx.loop_overlap is None:
        return False
    return overlap_share(read) > max(ctx.loop_overlap, LOOP_OVERLAP_OK) + 0.005


def level_round_kept(
    read: Analysis,
    searched: Analysis,
    ctx: Context,
    read_as_lts3_m: float = 0.0,
    searched_as_lts3_m: float = 0.0,
    as_weight: float | None = None,
) -> bool:
    """Whether a route a trail-level round asked for (`mtb.settle`, `easy_mtb.settle`:
    the plan's own request again, with points on the harder trails excluded) may replace a
    route the plan's own request did not answer: the calm search's via detour, a loop's way
    back (`make_loop`), the target fit, the stops' fewer repeats (the third routing hunt,
    C3-1). The round's answer is the router's own route on the plan's request, so taken on
    harder metres alone it threw that work away: the busier direct route came back, a loop
    went back to the router's out-and-back. It is taken where it is no busier by the
    Traffic-wins guard (each Avoid-rated and red junction counted at its cost, as
    `red_crossings.takes`), not past the ceiling where the searched route was not, and on a
    loop no more of the way back on the way out than the loop has (`loop_refused`).
    Otherwise the searched route stays with its harder trail, which the answer says
    (`no_way_round`).

    `read_as_lts3_m`, `searched_as_lts3_m`: metres of each route the round reads at LTS 3
    whatever they are rated (`core.winding_round`: a winding trail, on Group Ride a shared
    path or unpaved way), counted as LTS 3 exposure here too (`EXPOSURE_WEIGHTS`), so the
    guard and the round's score read the same road. `as_weight`: the exposure weight they
    are counted at where it is not LTS 3's (Road Bike's winding trail, read at LTS 3.5:
    `winding_round.guard_weight`)."""
    return (
        level_round_refusal(read, searched, ctx, read_as_lts3_m, searched_as_lts3_m, as_weight)
        is None
    )


def level_round_refusal(
    read: Analysis,
    searched: Analysis,
    ctx: Context,
    read_as_lts3_m: float = 0.0,
    searched_as_lts3_m: float = 0.0,
    as_weight: float | None = None,
) -> str | None:
    """Which test of `level_round_kept` refuses the round's route, for the answer: `busier`
    (the Traffic-wins guard), `ceiling` (past it where the searched route was not) or `loop`
    (the way back on the way out); None where it is kept.

    On a plan with snow priced each route's snow counts as exposure on its own side
    (`snow_exposure_m`: unpaved snow on every ride, snowed trail and side path on a
    narrow-tire ride), so a way round a snowed towpath is not "busier" for the street it
    rides in its place (the round-7 panel of 2026-12-11, C: Trailmaxxing at "expected" kept
    899 m of towpath because the paved way round, 355 m shorter, read 214 m busier; Group
    Ride's keeps read a snowed path at LTS 1). Where the round already reads a snowed path
    at LTS 3 (`read_as_lts3_m`), the larger of the two readings counts, not both."""
    asked_m, allowed_m = level_round_sides(
        read, searched, ctx, read_as_lts3_m, searched_as_lts3_m, as_weight
    )
    if asked_m > allowed_m:
        return "busier"
    if too_long(read.length_m, ctx, read) and not too_long(searched.length_m, ctx, searched):
        return "ceiling"
    return "loop" if loop_refused(read, ctx) else None


def level_round_sides(
    read: Analysis,
    searched: Analysis,
    ctx: Context,
    read_as_lts3_m: float = 0.0,
    searched_as_lts3_m: float = 0.0,
    as_weight: float | None = None,
) -> tuple[float, float]:
    """The two sides of `level_round_refusal`'s `busier` test, in metres of exposure: what the
    round's route counts, and what the searched route allows it (its own count with the
    Traffic-wins allowance). The round's route is busier where the first is more. Also what
    the answer says of a refusal (`winding_round`'s `guard_m`)."""
    as_lts3 = EXPOSURE_WEIGHTS["3"] if as_weight is None else as_weight

    def snow(route: Analysis, as_lts3_m: float) -> float:
        path = snow_path_exposure_m(route, ctx)
        return snow_exposure_m(route, ctx) - path + max(path - as_lts3 * as_lts3_m, 0.0)

    return (
        read.rated_exposure_m
        + as_lts3 * read_as_lts3_m
        + snow(read, read_as_lts3_m)
        + read.avoid_junction_m
        + read.red_m,
        _allowance(searched.rated_exposure_m + as_lts3 * searched_as_lts3_m)
        + snow(searched, searched_as_lts3_m)
        + searched.avoid_junction_m
        + searched.red_m,
    )


def level_round_keeps(searched: dict, ctx: Context):
    """`level_round_kept` as the level rounds call it: a function of the round's trip,
    which reads both routes (remembered per plan) within the late deadline. A route that
    cannot be read in time is not taken.

    `keeps.whole()` is the searched route's reading (None where it cannot be read in time),
    for a round that prices some ways above their rating (`searched_kept`)."""
    deadline = late_deadline(ctx)

    def whole() -> Analysis | None:
        try:
            return analyse(searched, ctx, deadline)
        except (routing.DeadlineExceeded, routing.RouterUnavailable):
            return None

    def keeps(again: dict) -> bool:
        try:
            read = analyse(again, ctx, deadline) if whole() is not None else None
        except (routing.DeadlineExceeded, routing.RouterUnavailable):
            return False
        return read is not None and level_round_kept(read, whole(), ctx)

    keeps.whole = whole
    return keeps


def searched_kept(keeps, again: dict, priced) -> bool:
    """A level round's further test (`level_round_keeps`) read as the round itself reads its
    routes: `priced(whole)` is the round's own guard between its route and the searched
    route's reading `whole` (True: kept), with the ways the round prices counted at that
    price on both routes.

    Round 9 (the r8 panel of 2026-12-11, Road Bike 3 and Group Ride new 1). `keeps` read
    both routes by `level_round_kept` alone, so a winding trail (Road Bike, Fast), a shared
    path or a dry dirt towpath (Group Ride) and a rough or private way (`fit_round`) counted
    as the LTS 1 they are rated on the searched route, and the road beside them as busier:
    the round's own guard, which reads them at its price, passed the route and `keeps` then
    refused it "searched". Road Bike, Laurel to College Park: 8,668 m of winding trail off,
    1.07 mi shorter, +142 m of real LTS 4 of 433 m allowed, refused. Group Ride, Rockville
    to Poolesville: the road route 2.9 mi shorter with 111 m less real LTS 4, refused for
    +11,254 m of LTS 3 against 16.0 km of dirt read as calm. One guard, one reading.

    A `keeps` that carries no reading (a test's own function) is asked as it is."""
    whole_of = getattr(keeps, "whole", None)
    if whole_of is None:
        return bool(keeps(again))
    whole = whole_of()
    return whole is not None and bool(priced(whole))


def make_loop(trip: dict, ctx: Context) -> tuple[dict, dict]:
    """The plan's way back by a different way (OWNER-DECISIONS 266): the last leg of
    `trip` asked for again with points along the way out excluded, from all of them
    to fewer (LOOP_THINNING) to none, every one asked; the whole loop within the
    ceiling; the least stressful of those that share no more than LOOP_OVERLAP_OK of the
    way out, else the one that shares the least. Where the way back is the way out whatever is
    excluded (LOOP_OUT_AND_BACK) the router's own route stays, `fallback` says so.

    Returns (trip, info) with `info`: `overlap_pct` and `shared_m` of the trip
    returned, `return_m`, `excluded` (how many points), `tried` (routes asked for) and
    `fallback` (None, or "out_and_back", or why nothing was tried, or "time" where the
    ways back were not all asked for want of time and none was found or the router's own
    was kept), and `refused`, why each way back asked for was passed over, a count by
    reason."""
    info: dict = {
        "overlap_pct": None,
        "shared_m": None,
        "return_m": None,
        "excluded": 0,
        "tried": 0,
        "fallback": None,
        # Why each way back asked for was passed over, a count by reason (r7 panel 2026-12-11,
        # Gravel 2.2: Poolesville to Sugarloaf, `tried: 6, fallback: "out_and_back"`, and
        # nothing said which test dropped all six): `no_route` (the router had none with the
        # points excluded, or it could not be read), `too_long` (past the ceiling or the
        # direct guard), `unread` (its junctions could not be read), `through` (it rides a
        # private drive the router's own does not, `fit_round.adds_through`: never kept, as
        # the router's own way back, out-and-back or not, rides no such drive), `spur` (a
        # triangle's way back that doubles back), `shared` (read, and it shares
        # LOOP_OUT_AND_BACK or more of the way out) and `ranked` (read, and another ranked
        # before it).
        "refused": {},
        # The way back asked for once more without the private drives the ways back rode
        # (`_loop_drive_ask`), None where none rode one or a way back that fits without one
        # was found first: `excluded` (points on the drives, as `fit_round` asks round them),
        # `result` (`taken`, `ranked`, `through` where the answer still rides a drive, or why
        # it was not read), and `through_m`, `overlap_pct` of a way back read.
        "drive_ask": None,
    }

    def refuse(why: str) -> None:
        info["refused"][why] = info["refused"].get(why, 0) + 1

    def weigh(share: float, taken: bool) -> None:
        # A way back read and ranked: counted where it was not the one kept so far.
        if share >= LOOP_OUT_AND_BACK:
            refuse("shared")
        elif not taken:
            refuse("ranked")

    legs = trip.get("legs") or []
    locations = ctx.request.get("locations") or []
    if len(legs) < 2 or len(locations) != len(legs) + 1:
        info["fallback"] = "points"
        return trip, info
    k = len(legs) - 1
    from . import fit_round

    try:
        first = analyse(trip, ctx, ctx.deadline)
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["fallback"] = "time"
        return trip, info
    if first is None:
        info["fallback"] = "untraceable"
        return trip, info
    shared0, back0 = return_overlap(first)
    info.update(
        shared_m=round(shared0, 1), return_m=round(back0, 1), overlap_pct=_pct(shared0, back0)
    )
    out_trip = {"legs": legs[:k], "summary": trip.get("summary") or {}}
    try:
        out = analyse(out_trip, ctx, ctx.deadline, with_events=False)
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["fallback"] = "time"
        return trip, info
    if out is None:
        info["fallback"] = "untraceable"
        return trip, info
    total = sum(p.metres for p in out.pieces)
    if total <= 0:
        # A way out read as nothing shares nothing: not a loop found, a way out not read
        # (residual C-2, 2026-12-10).
        info["fallback"] = "untraceable"
        return trip, info
    clearance = min(ENDPOINT_CLEARANCE_M, LOOP_CLEARANCE_SHARE * total)
    points: list[tuple[float, float]] = []
    for at, lon, lat, metres in _marks(out):
        if metres < CALM_MIN_EDGE_M or not _clear_of_ends(at, total, out.via_m, clearance):
            continue
        if points and haversine(Point(*points[-1]), Point(lon, lat)) < LOOP_SAMPLE_M:
            continue
        points.append((lon, lat))
    stop_at = min(
        routing.clock() + LOOP_BUDGET_S * routing.search_scale(),
        ctx.deadline.at - REFINE_TRACE_RESERVE_S,
    )
    best: tuple[tuple, dict, Analysis, int, float] | None = None
    # The ways back that ride a private drive the router's own does not (`fit_round.
    # adds_through`), each (its vias, its exclusions, its reading): never kept, and the
    # drives they ride asked round once (`_loop_drive_ask`).
    drives: list[tuple[tuple, list, Analysis]] = []
    # The router's own way back competes with the asked ones under `_loop_before` (hunt 2,
    # P2-4): it was kept before only where every asked way back shared at least as much of
    # the way out, never ranked, so one that already came back by a different calm street
    # (20%, under LOOP_OVERLAP_OK) lost to an asked one sharing 8% over a kilometre of LTS 4,
    # both in the "shares little enough" class where the least stress is to decide. It is
    # read with its junctions, as the asked loops are; where they could not be read it is
    # not ranked and the old rule (kept unless one shares less) stands.
    seeded = first.events is not None
    if seeded:
        share_first = overlap_share(first)
        best = (
            _loop_rank(share_first, first, ctx),
            trip,
            first,
            0,
            share_first,
        )
    # Whether the asks stopped for the time (hunt 2, P2-3): a loop none of whose ways back
    # was read is not an out-and-back, and is not kept in the answer cache.
    cut_short = False
    asks: list[list[tuple[float, float]]] = []
    seen: set[frozenset] = set()
    for step in LOOP_THINNING:
        chosen = points[::step][:MAX_EXCLUDES]
        key = frozenset(chosen)
        if not chosen or key in seen:
            continue
        seen.add(key)
        asks.append(chosen)
    abandoned = threading.Event()
    asking = _ask_ways_back(asks, stop_at, ctx, k, abandoned)
    try:
        for number, chosen in enumerate(asks):
            future = asking[number] if asking else None
            # A way back still to be asked, or still being asked, needs a whole round; one
            # already answered (its trace with it) needs only the time to read it, which the
            # reads below are held to (review of S24: with the gate on every one, a slow
            # router's answers, all in hand, were passed over and the loop was the
            # out-and-back where asking them in turn found one).
            ready = future is not None and future.done()
            left = stop_at - routing.clock()
            if left <= 0 or (not ready and left < REFINE_ROUND_MIN_S):
                cut_short = True
                break
            info["tried"] += 1
            # The way back alone is read for its route only, without its junctions (audit
            # round 2, S24): the whole loop's reading below has them. So the gate is that
            # it could be read at all, not that its junctions were, or every way back would
            # be passed over and the loop would be the out-and-back.
            read, back_trip = _through(
                (), stop_at, ctx, chosen, k,
                asked=_way_back_answer(future, ctx) if future is not None else None,
                with_events=False,
            )  # fmt: skip
            if read == "time":
                cut_short = True
                break
            if read is None:
                refuse("no_route")
                continue
            joined = _splice(
                trip, k, {"legs": back_trip["legs"], "summary": back_trip.get("summary") or {}}
            )
            if too_long(_trip_m(joined), ctx):
                refuse("too_long")
                continue
            try:
                whole = analyse(joined, ctx, routing.Deadline(stop_at, ctx.deadline.per_call_s))
            except routing.PlanCancelled:
                raise
            except (routing.DeadlineExceeded, routing.RouterUnavailable):
                cut_short = True
                break
            if whole is None or whole.events is None:
                refuse("unread")
                continue
            # A way back by a private drive the router's own does not ride is never kept
            # (`core.fit_round`; route-fitness review 04, finding 3: the ranking below is by
            # stress, and a farm drive is LTS 1). The router's own way back rides no such
            # drive, so it is a way without one, the out-and-back included (the owner's rule:
            # unclear or private access is closed, and a drive is never ridden where a way
            # without one exists). What was missing was a second ask (the fresh-trip judge of
            # 2026-12-11, group pattern 1: Leesburg 79% retraced, Westminster 54%, FGCU 51%):
            # the drives are asked round once below (`_loop_drive_ask`).
            if fit_round.adds_through(whole, first, ctx):
                drives.append(((), chosen, whole))
                refuse("through")
                continue
            shared, back = return_overlap(whole)
            share = shared / back if back > 0 else 1.0
            ranked = _loop_rank(share, whole, ctx)
            taken = best is None or _loop_before(ranked, whole, best, ctx)
            weigh(share, taken)
            if taken:
                best = (ranked, joined, whole, len(chosen), share)
    finally:
        # The asks not read (the time ran out, or the plan was cancelled): one still queued
        # is never sent; one already running ends at its own deadline and does not go on to
        # its trace, and a cancelled plan waits for it before it gives back its routing slot
        # (`parallel.settle`). Their traces are never in `ctx.traces` until the way back is
        # read (`_way_back_answer`), so none is left there without a reader.
        abandoned.set()
        for future in asking or ():
            future.cancel()
    if (best is None or best[4] >= LOOP_OUT_AND_BACK) and not cut_short:
        # Still the way out whatever was excluded (or nothing could be): the triangle shapes.
        for corner in _triangle_corners(locations[k], locations[k + 1]):
            left = stop_at - routing.clock()
            if left < REFINE_ROUND_MIN_S:
                cut_short = True
                break
            info["tried"] += 1
            read, back_trip = _through((corner,), stop_at, ctx, (), k, with_events=False)
            if read == "time":
                cut_short = True
                break
            if read is None or _doubles_back(back_trip):
                refuse("no_route" if read is None else "spur")
                continue
            joined = _splice(
                trip, k, {"legs": back_trip["legs"], "summary": back_trip.get("summary") or {}}
            )
            if too_long(_trip_m(joined), ctx):
                refuse("too_long")
                continue
            try:
                whole = analyse(joined, ctx, routing.Deadline(stop_at, ctx.deadline.per_call_s))
            except (routing.DeadlineExceeded, routing.RouterUnavailable):
                cut_short = True
                break
            if whole is None or whole.events is None:
                refuse("unread")
                continue
            if fit_round.adds_through(whole, first, ctx):
                drives.append(((corner,), [], whole))
                refuse("through")
                continue
            shared, back = return_overlap(whole)
            share = shared / back if back > 0 else 1.0
            ranked = _loop_rank(share, whole, ctx)
            taken = best is None or _loop_before(ranked, whole, best, ctx)
            weigh(share, taken)
            if taken:
                best = (ranked, joined, whole, 0, share)
    if drives and (best is None or best[0][0]):
        # No way back that fits (shares no more than LOOP_OVERLAP_OK) without a private drive:
        # asked for once more without the drives.
        asked = _loop_drive_ask(drives, best, trip, first, k, ctx, info, refuse, weigh)
        if asked is not None:
            best = asked
    if best is None or best[4] >= LOOP_OUT_AND_BACK:
        # Hunt 2, P2-3: where the asks stopped for the time, the way back was not found
        # rather than not there. "out_and_back" says the way back is the way out whatever is
        # excluded; this says `time`, counted as a check skipped for the budget so the answer
        # is not kept for the rest of the day (`route_cache.keepable` also reads it).
        info["fallback"] = "time" if cut_short else "out_and_back"
        if cut_short:
            routing._skipped_for_time()
        return trip, info
    _ranked, joined, whole, excluded, share = best
    # The router's own way back kept: it ranked first (P2-4), or, where its junctions could not
    # be read, nothing the router gave shares less than it did. `info` already reads it.
    own = joined is trip or (
        not seeded and share >= overlap_share(first) and overlap_share(first) < LOOP_OUT_AND_BACK
    )
    if own:
        if cut_short:
            # Review of hunt 2 (P2-3 with P2-4): best starts as the router's own way back, so
            # where the asks stopped for the time and it shares under LOOP_OUT_AND_BACK it was
            # answered with `fallback` None, no skip counted, and kept for the day, though the
            # ways back that might have beaten it were never read. It says `time` as the
            # out-and-back does; its `overlap_pct` stays, and `routing.plan` still holds the
            # search to it.
            info["fallback"] = "time"
            routing._skipped_for_time()
        return trip, info
    shared, back = return_overlap(whole)
    info.update(
        shared_m=round(shared, 1),
        return_m=round(back, 1),
        overlap_pct=_pct(shared, back),
        excluded=excluded,
    )
    return joined, info


def _loop_drive_ask(drives, best, trip, first, k, ctx, info, refuse, weigh):
    """`make_loop`'s way back asked for once more with the private drives its ways back rode
    excluded (`drives`, each (vias, exclusions, reading)): points along every one of their
    through runs, as `fit_round` asks round them (`fit_round.exclusion_points`), with the
    exclusions (or the triangle's corner) of the one that ranked first. One router call and
    one reading, inside the plan's late deadline (`late_deadline`), only where no way back
    without such a drive fits. An answer that still rides one is never kept, as none asked
    first is. The new `best` where the answer ranks before it, else None; `info["drive_ask"]`
    says what came of it."""
    from . import fit_round

    lead = None
    for entry in drives:
        ranked = (_loop_rank(overlap_share(entry[2]), entry[2], ctx), None, entry[2])
        if lead is None or _loop_before(ranked[0], entry[2], lead[1], ctx):
            lead = (entry, ranked)
    lead = lead[0]
    points: list[tuple[float, float]] = []
    for _vias, _chosen, whole in drives:
        for point in fit_round.exclusion_points(
            fit_round.through_found(whole, ctx), "through", ctx.points
        ):
            if point not in points and len(points) < fit_round.POINTS_PER_ROUND:
                points.append(point)
    vias, chosen, _whole = lead
    excludes = [*points, *chosen[: max(MAX_EXCLUDES - len(points), 0)]]
    asked: dict = {"excluded": len(points), "result": None}
    info["drive_ask"] = asked
    if not points:
        asked["result"] = "no_points"
        return None
    late = late_deadline(ctx)
    if late.at - routing.clock() < REFINE_ROUND_MIN_S:
        asked["result"] = "time"
        routing._skipped_for_time()
        return None
    info["tried"] += 1
    read, back_trip = _through(vias, late.at, ctx, excludes, k, with_events=False)
    if read == "time":
        asked["result"] = "time"
        return None
    if read is None:
        refuse("no_route")
        asked["result"] = "no_route"
        return None
    joined = _splice(
        trip, k, {"legs": back_trip["legs"], "summary": back_trip.get("summary") or {}}
    )
    if too_long(_trip_m(joined), ctx):
        refuse("too_long")
        asked["result"] = "too_long"
        return None
    try:
        whole = analyse(joined, ctx, routing.Deadline(late.at, ctx.deadline.per_call_s))
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        asked["result"] = "time"
        return None
    if whole is None or whole.events is None:
        refuse("unread")
        asked["result"] = "unread"
        return None
    shared, back = return_overlap(whole)
    asked["through_m"] = round(fit_round.through_found(whole, ctx).metres("through"), 1)
    asked["overlap_pct"] = _pct(shared, back)
    if fit_round.adds_through(whole, first, ctx):
        refuse("through")
        asked["result"] = "through"
        return None
    share = shared / back if back > 0 else 1.0
    ranked = _loop_rank(share, whole, ctx)
    taken = best is None or _loop_before(ranked, whole, best, ctx)
    weigh(share, taken)
    asked["result"] = "taken" if taken else "ranked"
    return (ranked, joined, whole, len(excludes), share) if taken else None


def _triangle_corners(a: dict, b: dict) -> list[tuple[float, float]]:
    """The third corner of the equilateral triangle on a leg's two ends (router locations),
    on either side of it: `core.bike_loop`'s shape, with the leg as one side; none where the
    ends are one place."""
    ax, ay, bx, by = float(a["lon"]), float(a["lat"]), float(b["lon"]), float(b["lat"])
    # A local plane: a degree of longitude is cos(latitude) of a degree of latitude.
    squeeze = math.cos(math.radians((ay + by) / 2.0)) or 1.0
    dx, dy = (bx - ax) * squeeze, by - ay
    if dx == 0 and dy == 0:
        return []
    out = []
    for turn in (LOOP_TRIANGLE_DEG, -LOOP_TRIANGLE_DEG):
        cos, sin = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        out.append((ax + (dx * cos - dy * sin) / squeeze, ay + dx * sin + dy * cos))
    return out


def _doubles_back(trip: dict) -> bool:
    """Whether a way back through a triangle's corner rides out to it and back over the
    same way (`hillseek.retrace_m` past `hillseek.RETRACE_SLACK_M`): a spur."""
    from . import hillseek

    line: list[tuple[float, float]] = []
    for leg in trip.get("legs") or []:
        shape = routing.decode_polyline6(leg.get("shape", ""))
        line.extend(shape[1:] if line else shape)
    return hillseek.retrace_m([line]) > hillseek.RETRACE_SLACK_M


def _ask_ways_back(
    asks: list[list[tuple[float, float]]],
    stop_at: float,
    ctx: Context,
    k: int,
    abandoned: threading.Event,
) -> list[Future] | None:
    """`make_loop`'s ways back, each leg `k` with one of `asks` excluded, asked together on
    the pool, each with its own trace after it (audit round 2, S24, as `_wide` asks its
    routes): they do not depend on each other. None (each asked in turn, as before) where the
    pool is off, there is one, or there is not the time for one round. Not waited for here:
    `make_loop` reads each as soon as it answers (`_way_back_answer`). The pool's bound
    holds: at most ROUTER_PARALLEL_CALLS of them run at once beside the request's own thread
    (`core.parallel`, which also keeps them for a cancelled plan's `settle`), and each
    answer, a route of one leg and its trace, is held only until it is read. Once
    `abandoned` is set an ask that answers does not go on to its trace."""
    if not parallel.enabled() or len(asks) < 2 or stop_at - routing.clock() < REFINE_ROUND_MIN_S:
        return None
    deadline = _round_deadline(stop_at, ctx)
    reading = routing.Deadline(stop_at, ctx.deadline.per_call_s)
    return [
        parallel.submit(
            _way_back, ctx, _through_request((), ctx, chosen, k), deadline, reading, abandoned
        )
        for chosen in asks
    ]


def _way_back(
    ctx: Context,
    request: dict,
    deadline: routing.Deadline,
    reading: routing.Deadline,
    abandoned: threading.Event,
) -> tuple[dict, dict]:
    """On the pool: one way back's /route and then, where the plan keeps traces and the way
    back is still wanted, its legs' traces, as (answer, {shape: trace}). A trace that fails
    is left out, to be asked again by its reader."""
    answer = routing._call(ctx.variant, "route", request, deadline)
    traced: dict = {}
    if ctx.traces is None:
        return answer, traced
    for leg in (answer.get("trip") or {}).get("legs") or []:
        shape = leg.get("shape", "")
        if abandoned.is_set() or leg.get("drawn") or shape in traced:
            continue
        try:
            traced[shape] = routing.trace_leg(ctx.variant, ctx.costing, shape, reading)
        except Exception:  # noqa: BLE001 - its reader asks again and handles it
            continue
    return answer, traced


def _way_back_answer(future: Future, ctx: Context) -> Future:
    """A way back asked on the pool (`_way_back`), waited for: its traces put in the plan's
    `ctx.traces` for its reader, and its answer as a settled future for `_through` (or the
    error it raised, which `_through` handles as before)."""
    try:
        answer, traced = routing.await_future(future)
    except Exception as error:  # noqa: BLE001 - `_through` handles it, as before
        return parallel.done(error=error)
    if ctx.traces is not None:
        for shape, trace in traced.items():
            ctx.traces.setdefault(routing._trace_key(ctx.variant, ctx.costing, shape), trace)
    return parallel.done(answer)


def _loop_rank(share: float, whole: Analysis, ctx: Context) -> tuple:
    """A way back's place in `make_loop`'s order (`_loop_before`): (shares more than
    LOOP_OVERLAP_OK, then the stress by `Analysis.key` where it shares little enough, else
    the share). A way back by a private drive the router's own does not ride is not ranked:
    it is never kept (`make_loop`)."""
    if share > LOOP_OVERLAP_OK:
        return (True, share)
    return (False, whole.key(ctx))


def _loop_before(ranked: tuple, whole: Analysis, best: tuple, ctx: Context) -> bool:
    """Whether a way back (`ranked`, `whole`) is to be kept over `best`'s: one that
    shares no more than LOOP_OVERLAP_OK before one that shares more; among those, at
    the top of the slider, `better` (the stress order with diminishing returns on the
    whole loop's distance, OWNER-DECISIONS 268 and 271), else the least stress by
    `Analysis.key`; among the others, the least shared."""
    if ranked[0] != best[0][0]:
        return ranked[0] < best[0][0]
    if not ranked[0] and ctx.maxcalm:
        return better(whole, best[2], ctx)
    return ranked < best[0]


def _pct(shared: float, back: float) -> float | None:
    return round(100.0 * shared / back, 1) if back > 0 else None


# --- Fewer repeats ------------------------------------------------------------------------
#
# The owner, 2026-10-18: "Put a slight penalty on repeats. For instance, I'd probably not do
# a mile on a LTS4 road to avoid it, but I perfer to not repeat in most cases." A leg that
# rides a way an earlier leg of the plan already rode (the loop's way back is `make_loop`'s;
# this is every leg's, a stop's too) is asked for again with points along its repeated
# stretch excluded, and the new leg is kept where it is no busier and the distance it adds is
# at most REPEAT_WEIGHT of the repeated metres it saves: a repeated metre counts as 1.5 of
# a fresh one, so a repeat of a mile is worth up to half a mile more of equally calm riding,
# and never a metre more of LTS 4, Avoid or a red junction, nor more LTS 3 or orange
# junctions than the second level's tie step (`MAXCALM_STEPS`). The search after it
# (`refine`, `refine_long`) does not price repeats, so a calmer route it finds may
# repeat. Not on a Mass Ride (its route keeps its own rules) and not near a leg's ends:
# the last REPEAT_STOP_M of a leg into a stop and the first of the leg out of it are how
# the rider reaches it.
REPEAT_WEIGHT = 0.5
# Below this many metres repeated on a leg nothing is asked.
REPEAT_MIN_M = 300.0
REPEAT_STOP_M = 100.0
# The exclusions' thinning at each ask, and the time the whole step may take (seconds).
REPEAT_THINNING = (1, 3)
REPEAT_BUDGET_S = 8.0


def repeated_by_leg(read: Analysis) -> list[float]:
    """Each leg's metres on a stretch an earlier leg rides (`routing.Ridden`: the
    stretch, not the whole way, M4-2), but for the first and last REPEAT_STOP_M of the
    leg."""
    bounds = leg_bounds(read)
    out = [0.0] * len(bounds)
    ridden = routing.Ridden()
    along, leg = 0.0, 0
    mine: list = []
    for piece in read.pieces:
        middle = along + piece.metres / 2
        while leg < len(bounds) - 1 and middle >= bounds[leg][1]:
            for earlier in mine:
                ridden.add(earlier)
            mine = []
            leg += 1
        start, end = bounds[leg]
        if ridden.has(piece) and start + REPEAT_STOP_M <= middle <= end - REPEAT_STOP_M:
            out[leg] += piece.metres
        mine.append(piece)
        along += piece.metres
    return out


def repeat_charged_m(read: Analysis, ctx: Context) -> float:
    """`level3` with each repeated metre (`repeated_by_leg`) counted REPEAT_WEIGHT more."""
    return level3(read, ctx) + REPEAT_WEIGHT * sum(repeated_by_leg(read))


def fewer_repeats_better(read: Analysis, best: Analysis, ctx: Context) -> bool:
    """Whether `read` repeats less than `best` at a price the rider takes: not a metre
    more of LTS 4, Avoid or a red junction (`LTS4_SLACK_M`), no more LTS 3 than the
    tie step, no out-and-back of its own, and shorter once its repeats are charged."""
    if read.top_m > best.top_m + LTS4_SLACK_M or read.second_m > best.second_m + MAXCALM_STEPS[1]:
        return False
    if doubles_back(read, retrace_m(best)):
        # Out and back within a leg is a repeat too.
        return False
    return repeat_charged_m(read, ctx) < repeat_charged_m(best, ctx) - 1.0


def _repeat_points(read: Analysis, leg: int) -> list[tuple[float, float]]:
    """Points along `leg`'s repeated stretch, LOOP_SAMPLE_M apart, none within
    ENDPOINT_CLEARANCE_M of the leg's ends."""
    bounds = leg_bounds(read)
    start, end = bounds[leg]
    ridden = routing.Ridden()
    along = 0.0
    for piece in read.pieces:
        if along + piece.metres / 2 >= start:
            break
        ridden.add(piece)
        along += piece.metres
    points: list[tuple[float, float]] = []
    along = 0.0
    for piece in read.pieces:
        middle = along + piece.metres / 2
        along += piece.metres
        if not start + ENDPOINT_CLEARANCE_M <= middle <= end - ENDPOINT_CLEARANCE_M:
            continue
        if not ridden.has(piece) or piece.metres < CALM_MIN_EDGE_M:
            continue
        if points and haversine(Point(*points[-1]), Point(piece.lon, piece.lat)) < LOOP_SAMPLE_M:
            continue
        points.append((piece.lon, piece.lat))
    return points[:MAX_EXCLUDES]


def fewer_repeats(trip: dict, ctx: Context) -> tuple[dict, dict]:
    """The plan with each leg that repeats an earlier one's ways asked for again
    (`fewer_repeats_better`), first leg to last, within REPEAT_BUDGET_S. Returns (trip,
    info): `repeated_m` before and after, `tried` (routes asked for) and `changed` (legs
    replaced)."""
    info: dict = {"repeated_m": None, "was_m": None, "tried": 0, "changed": 0}
    legs = trip.get("legs") or []
    locations = ctx.request.get("locations") or []
    if ctx.group or len(legs) < 2 or len(locations) != len(legs) + 1:
        return trip, info
    try:
        best = analyse(trip, ctx, ctx.deadline)
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        return trip, info
    if best is None or best.events is None:
        return trip, info
    info["was_m"] = info["repeated_m"] = round(sum(repeated_by_leg(best)), 1)
    stop_at = min(routing.clock() + REPEAT_BUDGET_S, ctx.deadline.at - REFINE_TRACE_RESERVE_S)
    # A loop's way back is `make_loop`'s, already asked for.
    last = len(legs) - 1 if ctx.loop_overlap is not None else len(legs)
    for leg in range(1, last):
        if repeated_by_leg(best)[leg] < REPEAT_MIN_M:
            continue
        points = _repeat_points(best, leg)
        if not points:
            continue
        # The leg's thinnings depend only on its points: asked together on the pool and
        # read in turn below, as they were asked one after another (routing speed
        # 2026-12-13, item 1). One not read is not sent where it has not started.
        thinning = _repeat_asks(points, stop_at, ctx, leg)
        for number, step in enumerate(REPEAT_THINNING):
            if stop_at - routing.clock() < REFINE_ROUND_MIN_S:
                break
            info["tried"] += 1
            read, leg_trip = _through(
                (),
                stop_at,
                ctx,
                points[::step],
                leg,
                asked=thinning[number] if thinning is not None else None,
            )
            if read == "time":
                break
            if read is None:
                continue
            joined = _splice(
                trip, leg, {"legs": leg_trip["legs"], "summary": leg_trip.get("summary") or {}}
            )
            if too_long(_trip_m(joined), ctx):
                continue
            try:
                whole = analyse(joined, ctx, routing.Deadline(stop_at, ctx.deadline.per_call_s))
            except routing.PlanCancelled:
                raise
            except (routing.DeadlineExceeded, routing.RouterUnavailable):
                break
            if whole is None or whole.events is None or loop_refused(whole, ctx):
                continue
            if fewer_repeats_better(whole, best, ctx):
                trip, best = joined, whole
                info["changed"] += 1
                break
        for future in thinning or ():
            future.cancel()
    info["repeated_m"] = round(sum(repeated_by_leg(best)), 1)
    return trip, info


def _repeat_asks(points, stop_at, ctx: Context, leg: int) -> list[Future] | None:
    """`fewer_repeats`' asks of one leg, one per REPEAT_THINNING step, started together on
    the pool; None where they are asked one at a time (the pool off, or no time)."""
    if not parallel.enabled() or stop_at - routing.clock() < REFINE_ROUND_MIN_S:
        return None
    deadline = _round_deadline(stop_at, ctx)
    return [
        parallel.submit(
            routing._call,
            ctx.variant,
            "route",
            _through_request((), ctx, points[::step], leg),
            deadline,
        )
        for step in REPEAT_THINNING
    ]


# The routes offered (OWNER-DECISIONS 265: "return up to 3-4 candidate routes, not one,
# so the rider can pick the one they like"). There is no score for scenery: the rider
# judges that from the map. A candidate must be within the ceiling (and, where the rider
# set a target, no further past it than the answer, OWNER-DECISIONS 271), pass the hold,
# and be no worse than the answer by more than these bands (a near-tie on stress, where
# the variety matters): the top figure by ALT_TOP_BAND_M (about 500 ft) and the second
# by ALT_SECOND_BAND_M (about 0.5 mi); OWNER-DECISIONS 287(4), "Loosen a bit
# (Recommended)", from 45 m and 300 m, so that more genuine alternates show, each with
# its stats. It must also be meaningfully different from
# every candidate already chosen: it shares less than ALT_OVERLAP of the shorter one's
# road by matched way length (OWNER-DECISIONS 269, "Loosen a little (Recommended)": 70%,
# from 60%), or differs from it by at least ALT_DIFFERENT_M of road (a different
# corridor over a stretch: 70% of a 58 mi route is never different).
ALT_MAX = 4
ALT_OVERLAP = 0.70
ALT_DIFFERENT_M = 8_000.0
ALT_TOP_BAND_M = 150.0
ALT_SECOND_BAND_M = 800.0


def _road_m(read: Analysis) -> float:
    return sum(piece.metres for piece in read.pieces)


def shared_m(a: Analysis, b: Analysis) -> float:
    """The metres of `a`'s road on a way `b` also rides (matched by way, per piece)."""
    ways = {piece.way_id for piece in b.pieces if piece.way_id}
    return sum(piece.metres for piece in a.pieces if piece.way_id in ways)


def distinct_from(read: Analysis, chosen: list[Analysis]) -> bool:
    """Whether a route is meaningfully different from each of the chosen ones."""
    for other in chosen:
        mine, theirs = _road_m(read), _road_m(other)
        if mine <= 0 or theirs <= 0:
            return False
        shared = shared_m(read, other)
        if shared / min(mine, theirs) >= ALT_OVERLAP and mine - shared < ALT_DIFFERENT_M:
            return False
    return True


def over_answer(read: Analysis, answer: Analysis, ctx: Context) -> bool:
    """Whether a candidate goes further past the rider's target distance than the
    answer does (OWNER-DECISIONS 271: past the target only where it buys stress,
    which a near-tie with the answer does not)."""
    if ctx.target_m is None:
        return False
    return read.length_m > max(ctx.target_m, answer.length_m) + 0.5


def pick_candidates(pool: list, ctx: Context, reference: list[float]) -> list:
    """The answer and up to `ctx.alternates` - 1 others from `pool`, a list of
    (trip, reading) whose first is the answer: each within the ceiling (and no further
    past the rider's target than the answer, `over_answer`), the hold (against
    `reference`, the first route's top figure by leg), a near-tie with the answer on
    stress, and meaningfully different from those already chosen, in the order of
    `Analysis.key`."""
    if not pool:
        return []
    answer = pool[0]
    chosen = [answer]
    limit = max(ctx.alternates, 1)
    legs = len(answer[0].get("legs") or [])
    for trip, read in sorted(pool[1:], key=lambda o: o[1].key(ctx)):
        if len(chosen) >= limit:
            break
        if (
            # A whole route only: as many legs as the answer, so never one leg of
            # a loop or of a plan with stops (combined correctness review, B1).
            len(trip.get("legs") or []) != legs
            or read.events is None
            or too_long(read.length_m, ctx, read)
            or over_answer(read, answer[1], ctx)
            or more_lts4(read, reference, ctx)
            or read.top_m > answer[1].top_m + ALT_TOP_BAND_M
            or read.second_m > answer[1].second_m + ALT_SECOND_BAND_M
            or not distinct_from(read, [c[1] for c in chosen])
        ):
            continue
        chosen.append((trip, read))
    return chosen


# Where the search found no other route worth offering, the router is asked for one
# that avoids the roads of those already chosen (the loop's way back uses the same
# device): the points along the chosen routes are excluded, every ALT_SAMPLE_M, none
# within the search's endpoint clearance of an end or a stop, at most ALT_ASKS times
# and ALT_BUDGET_S seconds, and a route is kept only if `pick_candidates` would pick it
# (a near-tie on stress, within the ceiling, the hold, meaningfully different). A
# route that fails the near-tie ends the asking: avoiding more only makes it busier.
ALT_ASKS = 3
ALT_BUDGET_S = 9.0
ALT_SAMPLE_M = 150.0


def more_routes(chosen: list, ctx: Context, reference: list[float]) -> list:
    """`chosen` (a list of (trip, reading), the answer first) with the routes the router
    gives when the roads of those already chosen are excluded, as above."""
    if len(chosen) >= ctx.alternates:
        return chosen
    stop_at = min(routing.clock() + ALT_BUDGET_S, ctx.deadline.at - REFINE_TRACE_RESERVE_S)
    base = {k: v for k, v in ctx.request.items() if k not in ("alternates", "exclude_locations")}
    asked = 0
    while len(chosen) < ctx.alternates and asked < ALT_ASKS:
        if stop_at - routing.clock() < REFINE_ROUND_MIN_S:
            break
        points: list[tuple[float, float]] = []
        for _trip, read in chosen:
            total = _road_m(read)
            for at, lon, lat, metres in _marks(read):
                if metres < CALM_MIN_EDGE_M or not _clear_of_ends(at, total, read.via_m):
                    continue
                if points and haversine(Point(*points[-1]), Point(lon, lat)) < ALT_SAMPLE_M:
                    continue
                points.append((lon, lat))
        points = points[:: max(1, math.ceil(len(points) / MAX_EXCLUDES))]
        if not points:
            break
        asked += 1
        request = {**base, "exclude_locations": [{"lon": lon, "lat": lat} for lon, lat in points]}
        try:
            answer = routing._call(
                ctx.variant,
                "route",
                request,
                routing.Deadline(
                    stop_at, min(ctx.deadline.per_call_s, routing.ALTERNATES_TIMEOUT_S)
                ),
            )
            found = answer.get("trip") or {}
            if not found.get("legs") or past_ceiling(_trip_m(found), ctx):
                break
            read = analyse(found, ctx, routing.Deadline(stop_at, ctx.deadline.per_call_s))
        except routing.RouterRefused:
            break
        except (routing.DeadlineExceeded, routing.RouterUnavailable):
            break
        if read is None or read.events is None:
            break
        picked = pick_candidates([*chosen, (found, read)], ctx, reference)
        if len(picked) == len(chosen):
            break
        chosen = picked
    return chosen


def _joined_passages(reads: list[Analysis], starts: list[float]) -> list:
    """The legs' Avoid-junction passes (307) as the whole route's, in metres along the
    whole. A junction within `MATCH_RADIUS_M` of a joint (a via point, or where a long
    plan cut its legs) is passed by the end of one leg and the start of the next; the
    whole route's line passes it once (`avoid_model.passages`), so it counts once here:
    the next leg's first pass is dropped where it is the same junction as the leg
    before's last pass and both are within `LEAVE_RADIUS_M` of the joint."""
    found: list = []
    for read, start in zip(reads, starts, strict=True):
        for p in read.avoid_passages:
            at = p.m + start
            last = found[-1] if found else None
            if (
                last is not None
                and last.junction.id == p.junction.id
                and last.m < start
                and start - last.m <= avoid_model.LEAVE_RADIUS_M
                and p.m <= avoid_model.LEAVE_RADIUS_M
            ):
                continue
            found.append(avoid_model.Passage(p.junction, at))
    return found


def combine(reads: list[Analysis]) -> Analysis:
    """The readings of a route's legs as the reading of the whole: the figures added,
    the pieces and junctions in order (a leg read without its junctions has none)."""
    via, along = [], 0.0
    for read in reads[:-1]:
        along += _road_m(read)
        via.append(along)
    passages = _joined_passages(reads, [0.0, *via])
    # Each pass costs the same quiet metres (`analyse`), so the whole's figure is the
    # passes counted once each times one pass's.
    unit_m = next(
        (r.avoid_junction_m / len(r.avoid_passages) for r in reads if r.avoid_passages), 0.0
    )
    return Analysis(
        length_m=sum(r.length_m for r in reads),
        cost_s=sum(r.cost_s for r in reads),
        exposure_m=sum(r.exposure_m for r in reads),
        climb_m=sum(r.climb_m for r in reads),
        pieces=[p for r in reads for p in r.pieces],
        classes=[c for r in reads for c in r.classes],
        events=[e for r in reads for e in (r.events or [])],
        via_m=via,
        lts4_m=sum(r.lts4_m for r in reads),
        lts3_m=sum(r.lts3_m for r in reads),
        avoid_m=sum(r.avoid_m for r in reads),
        lts45_m=sum(r.lts45_m for r in reads),
        half35_m=sum(r.half35_m for r in reads),
        lts2_m=sum(r.lts2_m for r in reads),
        lts2_weight=max((r.lts2_weight for r in reads), default=0.0),
        effort_m=sum(r.effort_m for r in reads),
        avoid_passages=passages,
        avoid_junction_m=unit_m * len(passages),
        router_climb_m=sum(r.router_climb_m for r in reads),
        hill_m=sum(r.hill_m for r in reads),
        steep_s=sum(r.steep_s for r in reads),
        ice_m=sum(r.ice_m for r in reads),
        snow_m=sum(r.snow_m for r in reads),
        snow_unpaved_m=sum(r.snow_unpaved_m for r in reads),
        snow_path_m=sum(r.snow_path_m for r in reads),
        very_steep_m=sum(r.very_steep_m for r in reads),
        descent_m=sum(r.descent_m for r in reads),
        unpaved_m=sum(r.unpaved_m for r in reads),
        hill=[f for r in reads for f in (r.hill or [1.0] * len(r.pieces))],
        flat_exposure_m=sum(
            r.exposure_m if r.flat_exposure_m is None else r.flat_exposure_m for r in reads
        ),
        rated_lts2_m=sum(r.lts2_m if r.rated_lts2_m is None else r.rated_lts2_m for r in reads),
        real_classes=(
            [c for r in reads for c in r.rated_classes]
            if any(r.real_classes is not None for r in reads)
            else None
        ),
        shift=max((r.shift for r in reads), default=0),
        junction_delay_s=sum(r.junction_delay_s for r in reads),
        junction_ranked_s=sum(r.ranked_delay_s for r in reads),
        turns=sum(r.turns for r in reads),
        turn_load=sum(r.ranked_turns for r in reads),
        turn_lost_s=sum(r.turn_lost_s for r in reads),
        turn_sharp=sum(r.turn_sharp for r in reads),
        bend_lost_s=sum(r.bend_lost_s for r in reads),
        bends=[b for r in reads for b in r.bends],
        time_s=sum(r.time_s for r in reads),
        walk_shared_s=sum(r.walk_shared_s for r in reads),
        sidewalk_s=sum(r.sidewalk_s for r in reads),
        sidewalk_m=sum(r.sidewalk_m for r in reads),
        walkers=_joined_walkers(reads),
    )


def _joined_walkers(reads) -> dict | None:
    """The parts' walker loads, indexed into the joined pieces; None where no part read any."""
    if all(r.walkers is None for r in reads):
        return None
    joined: dict = {}
    offset = 0
    for read in reads:
        for index, load in (read.walkers or {}).items():
            joined[offset + index] = load
        offset += len(read.pieces)
    return joined


# What a metre of each level of `Analysis.key` is worth when a long plan shares the
# detour out among its legs (`choose_options`): the levels in order of magnitude, so a
# metre of the top figure is worth a thousand of the second. This orders the upgrades;
# whether one is worth its miles at all is the diminishing-returns rule
# (`stress_weight_m`, `distance_charge_m`).
CHOICE_WEIGHTS = (1000.0, 1.0, 0.01)


def frontier(options: list, ctx: Context) -> list:
    """The options a leg offers, as a chain from the shortest to the longest in which
    each is `calmer` than the one before: the first route and every candidate calmer
    than it, with those no calmer than a shorter one left out. Each is (trip, reading).
    Whether an upgrade is worth its miles is the whole trip's to say (`choose_options`)."""
    first = options[0]
    valid = [first] + [o for o in options[1:] if calmer(o[1], first[1], ctx)]
    valid.sort(key=lambda o: o[1].length_m)
    chain = [valid[0]]
    for option in valid[1:]:
        if calmer(option[1], chain[-1][1], ctx):
            chain.append(option)
    return chain


def _benefit(a: Analysis, b: Analysis, ctx: Context) -> float:
    """What `b` gains over `a` in the order of `Analysis.key`, weighted by CHOICE_WEIGHTS."""
    return sum(w * (x - y) for w, x, y in zip(CHOICE_WEIGHTS, a.key(ctx), b.key(ctx), strict=True))


def choose_options(
    chains: list, firsts_m: list[float], ceiling_m: float | None, ctx: Context, fixed_m: float = 0.0
) -> list:
    """The index in each leg's chain to answer, so that the legs together are within
    `ceiling_m` (None: no limit) and as calm as the extra miles are worth. Each leg starts
    at its first route (or the shortest option that beats it, which costs nothing), and
    the metres of detour then go where they buy the most, by the benefit of each upgrade
    per metre it adds: the best leg's, then the next, until what is left buys nothing.
    An upgrade is taken only where the stress it saves pays for its miles at the whole
    trip's length (`distance_charge_m`, OWNER-DECISIONS 268 and 271). `fixed_m` is the
    length of the legs that offer no choice, which count against the limit."""
    pos = []
    for chain, first_m in zip(chains, firsts_m, strict=True):
        shorter = [i for i, o in enumerate(chain) if o[1].length_m <= first_m + 0.5]
        pos.append(shorter[-1] if shorter else 0)
    total = fixed_m + sum(chain[p][1].length_m for chain, p in zip(chains, pos, strict=True))
    while True:
        best: tuple[float, int, int] | None = None
        for j, chain in enumerate(chains):
            now = chain[pos[j]][1]
            for k in range(pos[j] + 1, len(chain)):
                added = chain[k][1].length_m - now.length_m
                if ceiling_m is not None and total + added > ceiling_m:
                    continue
                gain = _benefit(now, chain[k][1], ctx)
                if gain <= 0:
                    continue
                saved = stress_saved_m(now, chain[k][1], ctx)
                blended = charged_m(chain[k][1], ctx) - charged_m(now, ctx)
                charge = distance_charge_m(total, total + added, ctx, blended)
                if charge > 0.0 and saved < charge:
                    continue
                ratio = gain / max(added, 1.0)
                if best is None or ratio > best[0]:
                    best = (ratio, j, k)
        if best is None:
            return pos
        _ratio, j, k = best
        total += chains[j][k][1].length_m - chains[j][pos[j]][1].length_m
        pos[j] = k


def _long_candidates(
    ctx, trip, joined, results, finals, reads, offered, first_tops, searched, chosen, chains
) -> list:
    """The routes a long plan offers (OWNER-DECISIONS 265): the answer, and the answer
    with one leg's route swapped for another the search read (a different corridor over
    that leg), picked by `pick_candidates` on the readings added up. The ones picked are
    read in full by the plan."""
    pool = [(joined, combine(finals))]
    chosen_at = dict(zip(searched, chosen, strict=True))
    for j in searched:
        keep = chains[searched.index(j)][chosen_at[j]]
        for option_trip, option_read in offered[j] or []:
            if option_trip is keep[0] or option_trip is results[j]:
                continue
            trips = list(results)
            reads_now = list(finals)
            trips[j], reads_now[j] = option_trip, option_read
            pool.append((_joined(trips, trip), combine(reads_now)))
    reference = [
        sum(
            first_tops[j] if first_tops[j] is not None else rated_lts4_m(reads[j])
            for j in range(len(reads))
        )
    ]
    ctx.candidate_reference = reference
    return pick_candidates(pool, ctx, reference)


# How many of a long plan's legs are searched at once (`long_legs_at_once`). 1, the default:
# one at a time on the request's thread, exactly as before the routing speed panel of
# 2026-12-13 (batch 2 item 8), each leg's own calls free to use the pool. 2: two legs at once
# on the pool (`parallel`), where it is on; unproven, and it may change routes (each leg is
# given its share of the time as if two run at once) and slow a leg, since a leg on a pool
# thread makes its own calls in turn (`parallel.enabled()` is False there: a pool thread never
# submits). Django's `settings.LONG_PARALLEL_LEGS`, where set, takes its place. Our default,
# unmeasured.
LONG_PARALLEL_LEGS = 1
# The plan's memos a leg searched on the pool reads and writes (`Context`): each such leg
# works on its own copy, made when it starts, and what it added is put back into the plan's
# own on the request's thread when it is read back (`_merge_memos`), so no two threads ever
# write one dict. `traces` and `analyses` are what the whole route's reading reuses after.
LEG_MEMOS = (
    "traces",
    "analyses",
    "located",
    "button_ways",
    "rater_reads",
    "rater_medians",
    "junction_roads",
)


def long_legs_at_once() -> int:
    """How many of a long plan's legs are searched at once (`LONG_PARALLEL_LEGS`): 1 where
    the pool is off, whatever is set."""
    from django.conf import settings

    if not parallel.enabled():
        return 1
    try:
        return max(1, int(getattr(settings, "LONG_PARALLEL_LEGS", LONG_PARALLEL_LEGS)))
    except (TypeError, ValueError):
        return LONG_PARALLEL_LEGS


def _merge_memos(ctx: Context, sub: Context) -> None:
    """What a leg searched on the pool remembered, put back into the plan's memos (each
    key kept as the plan first had it)."""
    for name in LEG_MEMOS:
        mine, theirs = getattr(ctx, name), getattr(sub, name)
        if theirs is mine:
            continue
        with _MEMO_LOCK:
            for key, value in theirs.items():
                mine.setdefault(key, value)


_MEMO_LOCK = threading.Lock()


def _own_memos(ctx: Context) -> dict:
    """Copies of the plan's memos, for a leg searched on the pool (`LEG_MEMOS`)."""
    with _MEMO_LOCK:
        return {name: dict(getattr(ctx, name)) for name in LEG_MEMOS}


def _leg_search(first: dict, sub: Context, watch=None) -> dict:
    """One leg's search (`refine`), on the pool: its info. It runs under the legs' own
    cancel watch (`watch`, a `routing._StopWatch`), so a sibling leg that raised ends it at
    its next round or router call (`refine_long`). A pool thread's own database connection
    is closed when it is done, as `api._leg_line` closes its."""
    watching = routing.watch_cancel(watch) if watch is not None else None
    try:
        _got, leg_info = refine(first, sub)
        return leg_info
    finally:
        if watching is not None:
            routing.unwatch_cancel(watching)
        if parallel.inside():
            from django.db import connections

            connections.close_all()


def _first_done(running: list) -> int:
    """The index in `running` ((leg, context, future)) of a leg's search that has ended,
    waited for on the request's thread so that a cancelled plan is seen while it waits
    (`routing.await_future`'s rule)."""
    while True:
        for index, (_j, _sub, future) in enumerate(running):
            if future.done():
                return index
        routing.check_cancel()
        wait_futures(
            [future for _j, _sub, future in running],
            timeout=routing.CANCEL_WAIT_STEP_S,
            return_when=FIRST_COMPLETED,
        )


def _start_leg(
    turn,
    j,
    order,
    weights,
    search_stop,
    slots,
    ctx,
    base_request,
    legs,
    firsts,
    slack,
    caps,
    watch=None,
) -> tuple[Context, Future] | None:
    """Start leg `j`'s search (`refine_long`), the `turn`th in `order`, with its share of
    the time left: by its weight among the legs not yet started, times the legs searched at
    once (`slots`), and at least LONG_LEG_MIN_S, so the worst legs, first in `order`, are
    searched until the time runs out; never past `search_stop`. None where less than that is
    left (the leg is skipped). Its context and the future of its info: with one leg at a time,
    searched here on the request's thread and already settled (what it raises, raised), as
    before the legs could run at once; with more, on the pool under `watch`."""
    now = routing.clock()
    rest = sum(weights[i] for i in order[turn:])
    left = search_stop - now
    if left < LONG_LEG_MIN_S:
        return None
    share = max(LONG_LEG_MIN_S, left * min(1.0, slots * weights[j] / rest))
    cap = None
    if ctx.ceiling_m is not None:
        cap = _trip_m(firsts[j]) + slack
    sub = dataclasses.replace(
        ctx,
        request={**base_request, "locations": [legs[j]["a"], legs[j]["b"]]},
        points=[_point_of(legs[j]["a"]), _point_of(legs[j]["b"])],
        first_lts4=[],
        kept_excludes=[],
        ceiling_m=cap,
        target_m=None,
        worth_rule=False,
        options=[],
        alternates=0,
        # Not on a long plan's legs: each has only its share of the time, and the
        # router's alternatives roughly double a long leg's route
        # (`routing.SEEK_MAX_SPAN_M`'s measurements).
        rank_alternates=False,
        stop_at=now + share,
        search_budget_s=share * LONG_SEARCH_SHARE,
        seek_budget_s=share * (1 - LONG_SEARCH_SHARE),
        **(_own_memos(ctx) if slots > 1 else {}),
    )
    caps[j] = cap
    if slots == 1:
        _got, leg_info = refine(firsts[j], sub)
        return sub, parallel.done(leg_info)
    return sub, parallel.submit(_leg_search, firsts[j], sub, watch)


# Corridor first (`core.calmer_later`'s look on a trip past LONG_CALM_SPAN_M; Stephen,
# 2026-12-22): the most of the look's time left the corridors' asks may take, so the search
# after them keeps the rest, and how long the band's table read may take. Our defaults,
# unmeasured.
CORRIDOR_SHARE = 1 / 3
CORRIDOR_TABLE_TIMEOUT_S = 5.0
# One corridor read and search at a time in a worker (the look's and the connector's stage).
_corridor_read = threading.Lock()


def corridor_first(
    trip: dict,
    ctx: Context,
    busy: Callable[[], bool] | None = None,
    stop_at: float | None = None,
):
    """The trip through the calmest of a few calm corridors through its middle
    (`trailseek.midline_corridors`), or the router's own `trip` where none is calmer, and what
    was done. Each corridor is one router call through a point on it (`_through`, one at a
    time), read for its stress alone and kept only where it is no busier than the best so far
    and better by the search's own ranking (`better`), and not too long for the plan's ceiling
    or direct guard (`too_long`). The search then starts from the route kept. Asked only in the
    later look, at the lowest priority: where `busy` says another plan wants the router, no
    more corridors are asked and the best so far is kept. `stop_at`: when the asks end, where
    not CORRIDOR_SHARE of the time left (the connector's corridor options,
    `routing._corridor_stage`)."""
    info: dict = {"corridors": 0, "asked": 0, "chosen": None, "limited": None}
    start, end = ctx.points[0][:2], ctx.points[-1][:2]
    if stop_at is None:
        now = routing.clock()
        stop_at = now + max(0.0, ctx.deadline.at - now) * CORRIDOR_SHARE
    if busy is not None and busy():
        info["limited"] = "busy"
        return trip, info
    if ratelimit.memory_tight():
        info["limited"] = "memory"
        return trip, info
    if not _corridor_read.acquire(blocking=False):
        info["limited"] = "corridor_read"
        return trip, info
    try:
        corridors, best = _corridors(trip, ctx, start, end, stop_at)
    except routing.PlanCancelled:
        raise
    except (routing.DeadlineExceeded, routing.RouterUnavailable, trailseek.SeekOutOfTime):
        info["limited"] = "time"
        return trip, info
    except Exception:  # noqa: BLE001 - the look searches the router's own route
        logger.warning("corridor first could not read the corridors", exc_info=True)
        info["limited"] = "table"
        return trip, info
    finally:
        _corridor_read.release()
    if best is None:
        info["limited"] = "untraceable"
        return trip, info
    info["corridors"] = len(corridors)
    kept = trip
    first = best
    for corridor in corridors:
        if busy is not None and busy():
            info["limited"] = "busy"
            break
        if stop_at - routing.clock() < trailseek.SEEK_ROUND_MIN_S:
            info["limited"] = "time"
            break
        info["asked"] += 1
        read, candidate = _through([corridor.via], stop_at, ctx, (), 0, with_events=False)
        if read == "time":
            info["limited"] = "time"
            break
        if read is None or too_long(read.length_m, ctx, read):
            continue
        exposure = read.rated_exposure_m + read.avoid_junction_m + read.red_m
        if exposure > first.rated_exposure_m + first.avoid_junction_m + first.red_m:
            continue
        # Workable, to show beside the route found (`other_corridors`).
        ctx.corridors.append((candidate, corridor))
        if exposure > best.rated_exposure_m + best.avoid_junction_m + best.red_m:
            continue
        if better(read, best, ctx):
            kept, best = candidate, read
            info["chosen"] = round(corridor.run_m)
    return kept, info


def _corridors(trip: dict, ctx: Context, start, end, stop_at: float):
    """`corridor_first`'s corridors (`trailseek.midline_corridors` on the middle window's read,
    `trailseek.midline_segments`) and the router's own trip's read, or ([], None) where that
    cannot be traced. How many each rule removed is logged (counts only)."""
    best = analyse(trip, ctx, routing.Deadline(stop_at, ctx.deadline.per_call_s), with_events=False)
    if best is None:
        return [], None
    shape = [
        p for leg in trip.get("legs") or [] for p in routing.decode_polyline6(leg.get("shape", ""))
    ]
    band = trailseek.corridor_band_m(haversine(Point(*start), Point(*end)))
    lines = trailseek.midline_segments(
        ctx.schema,
        start,
        end,
        band,
        ctx.with_facility,
        routing.car_free_reading(ctx.when, ctx.variant),
        ctx.avoid_gravel,
        timeout_s=min(CORRIDOR_TABLE_TIMEOUT_S, max(0.1, stop_at - routing.clock())),
        avoid_winding=ctx.avoid_gravel,
    )
    stats = {"ways": len(lines), "capped": lines.capped}
    try:
        corridors = trailseek.midline_corridors(
            lines, start, end, shape, band, stop_at=stop_at, clock=_cancellable_clock, stats=stats
        )
    finally:
        logger.info("corridor filters: %s", stats)
    return corridors, best


def _cancellable_clock() -> float:
    """`routing.clock`, raising PlanCancelled where the look was cancelled or gave way
    (`routing.check_cancel`), so a corridor search the seek times stops with it."""
    routing.check_cancel(poll=False)
    return routing.clock()


# The most other corridors shown beside the route found (with it, at most three).
CORRIDOR_ROUTES_MAX = 2


def other_corridors(trip: dict, ctx: Context) -> list[tuple[dict, str | None]]:
    """The workable corridors (`corridor_first`) whose way through the trip's middle is not
    the final `trip`'s, each with the name of the way at its through point (None unnamed), at
    most CORRIDOR_ROUTES_MAX: shown beside the route found (Stephen, 2026-12-22: "Possibly show
    the different corridors if they exist")."""
    if not ctx.corridors:
        return []
    start, end = ctx.points[0][:2], ctx.points[-1][:2]
    shape = [
        p for leg in trip.get("legs") or [] for p in routing.decode_polyline6(leg.get("shape", ""))
    ]
    out = []
    for found, corridor in ctx.corridors:
        if found is trip or trailseek.crosses_middle_near(shape, start, end, corridor.across_m):
            continue
        out.append((found, corridor_name(found, corridor.via)))
    return out[:CORRIDOR_ROUTES_MAX]


def corridor_name(trip: dict, via) -> str | None:
    """The name of the way `trip` rides where it passes nearest `via`, from its maneuvers."""
    best: tuple[float, str] | None = None
    for leg in trip.get("legs") or []:
        shape = routing.decode_polyline6(leg.get("shape", ""))
        if not shape:
            continue
        gaps = [haversine(Point(*p[:2]), Point(*via[:2])) for p in shape]
        at = min(range(len(gaps)), key=gaps.__getitem__)
        if best is not None and gaps[at] >= best[0]:
            continue
        for maneuver in leg.get("maneuvers") or []:
            if maneuver.get("begin_shape_index", 0) <= at <= maneuver.get("end_shape_index", -1):
                names = maneuver.get("street_names") or []
                if names:
                    best = (gaps[at], str(names[0]))
                break
    return None if best is None else best[1]


@_timed
def refine_long(trip: dict, ctx: Context) -> tuple[dict, dict]:
    """The search on a trip past the working span, leg by leg.

    The router's own route (`trip`) is read for its stress and cut into legs
    (`long_legs`); each leg's own route is asked for and read; the legs with
    busy road to avoid are searched one at a time, the worst first (LTS 4 and
    Avoid, then LTS 3), each with its share of the time left, by its weight, and
    the legs the time does not reach keep the router's route. Each leg's search may
    use all the detour the ceiling leaves the whole (it keeps every candidate it
    reads, with no price on distance of its own), and the detour is then shared out
    where it buys the most and is worth its miles for the whole trip
    (`choose_options`), so that the whole is never past the ceiling and no leg
    spends metres another could use better. The legs are put back
    together as one trip. If the whole is not as calm as the router's own route
    (LTS 4 and Avoid first, then LTS 3), or nothing changed, the router's own
    route is answered. `info["long"]` says what each leg did."""
    info: dict = {
        "rate": ctx.rate,
        "rounds": 0,
        "excluded": 0,
        "limited": None,
        "original_m": None,
        "extra_distance_m": 0.0,
        "exposure_before_m": None,
        "exposure_after_m": None,
    }
    started = routing.clock()
    if ctx.deadline.at - started < LONG_MIN_START_S:
        info["limited"] = "time"
        return trip, info
    try:
        whole = analyse(trip, ctx, ctx.deadline, with_events=False)
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["limited"] = "time"
        return trip, info
    if whole is None:
        info["limited"] = "untraceable"
        return trip, info
    info["original_m"] = round(whole.length_m, 1)
    info["exposure_before_m"] = round(whole.exposure_m, 1)
    info["lts4_m_before"] = round(whole.lts4_m, 1)
    info["lts3_m_before"] = round(whole.lts3_m, 1)
    if ctx.exposure.hold_lts4:
        info["lts4_before_m"] = round(rated_lts4_m(whole), 1)
    legs = long_legs(whole, ctx)
    long = info["long"] = {
        "legs": len(legs),
        "searched": 0,
        "skipped": 0,
        "stops": [sum(1 for leg in legs if leg["user"] == k) for k in range(len(ctx.points) - 1)],
    }
    hard_stop = ctx.deadline.at - LONG_FINAL_RESERVE_S
    base_request = {
        k: v for k, v in ctx.request.items() if k not in ("alternates", "exclude_locations")
    }
    # Each leg's own route, asked for and read (the stress alone: the junctions
    # are read for the legs that are searched).
    firsts: list[dict] = []
    reads: list[Analysis] = []
    leg_requests = [{**base_request, "locations": [leg["a"], leg["b"]]} for leg in legs]
    route_deadline = routing.Deadline(
        hard_stop, min(ctx.deadline.per_call_s, routing.ALTERNATES_TIMEOUT_S)
    )
    # The legs' routes do not depend on each other: asked together on the pool, and
    # their traces after them up to the first leg that failed (v0.7.0, "Faster routing"
    # step 3); each is then read in leg order below, as before, its failure too.
    asking = None
    if parallel.enabled() and len(legs) > 1:
        asking = [
            parallel.submit(routing._call, ctx.variant, "route", request, route_deadline)
            for request in leg_requests
        ]
        answered = []
        for future in asking:
            try:
                answered.append(routing.await_future(future).get("trip") or {})
            except Exception:  # noqa: BLE001 - read again, and handled, in the loop below
                break
        routing.prefetch_traces(
            ctx.variant,
            ctx.costing,
            answered,
            routing.Deadline(hard_stop, ctx.deadline.per_call_s),
            ctx.traces,
        )
    try:
        for number, request in enumerate(leg_requests):
            try:
                if asking is not None:
                    answer = routing.await_future(asking[number])
                else:
                    answer = routing._call(ctx.variant, "route", request, route_deadline)
                leg_trip = answer.get("trip") or {}
                read = None
                if leg_trip.get("legs"):
                    read = analyse(
                        leg_trip, ctx, routing.Deadline(hard_stop, ctx.deadline.per_call_s), False
                    )
            except routing.RouterRefused:
                read = None
            except (routing.DeadlineExceeded, routing.RouterUnavailable):
                info["limited"] = "time"
                return trip, info
            if read is None:
                info["limited"] = "split"
                return trip, info
            firsts.append(leg_trip)
            reads.append(read)
    finally:
        if asking is not None:
            # A leg that failed ends the search: the legs after it, not yet read, are not
            # asked for (those still queued on the pool are cancelled; one already running
            # ends at its own deadline, never waited for), so they do not hold the router's
            # slots after the plan has answered (audit R4).
            for future in asking[len(firsts) + 1 :]:
                future.cancel()
    results = list(firsts)
    finals = list(reads)
    infos: list[dict | None] = [None] * len(legs)
    caps: list[float | None] = [None] * len(legs)
    offered: list[list | None] = [None] * len(legs)
    first_tops: list[float | None] = [None] * len(legs)
    # The detour the ceiling leaves the whole, which each leg may use on its own.
    slack = 0.0
    if ctx.ceiling_m is not None:
        slack = max(ctx.ceiling_m - sum(_trip_m(t) for t in firsts), 0.0)
    # A leg's Avoid-rated junctions (307) count with its LTS 4, at their penalty's quiet
    # metres (`Analysis.avoid_junction_m`): a leg through one is searched, and first.
    weights = [LONG_LTS4_PRIORITY * (r.lts4_m + r.avoid_junction_m) + r.lts3_m for r in reads]
    order = sorted(
        (j for j in range(len(legs)) if weights[j] > 0),
        key=lambda j: (-(reads[j].lts4_m + reads[j].avoid_junction_m), -reads[j].lts3_m, j),
    )
    limited: str | None = None
    # The legs' searches end before the red pass's own time, longer on a longer route
    # (`red_reserve_s`).
    search_stop = hard_stop - red_reserve_s(whole.length_m)
    # The legs do not depend on each other until the detour is shared out below: with
    # LONG_PARALLEL_LEGS set past 1, up to that many are searched at once on the pool (the
    # routing speed panel of 2026-12-13, batch 2 item 8), each to its own deadline, and read
    # back by leg. By default, or with the pool off, one at a time, exactly as before.
    slots = long_legs_at_once()
    long["at_once"] = slots
    running: list[tuple[int, Context, Future]] = []
    # The legs' own cancel watch, chained to the plan's: set when the search ends early (a
    # leg raised, or the plan was cancelled), so a sibling still running on the pool stops
    # at its next round or router call, never calling the router after the plan's routing
    # slot is given back.
    watch = routing._StopWatch(routing._cancel_watch.get()) if slots > 1 else None

    def collect(index: int) -> None:
        j, sub, future = running.pop(index)
        infos[j] = future.result()
        offered[j] = sub.options
        first_tops[j] = sum(sub.first_lts4) if sub.first_lts4 else None
        long["searched"] += 1
        if slots > 1:
            _merge_memos(ctx, sub)

    try:
        for turn, j in enumerate(order):
            if len(running) >= slots:
                collect(_first_done(running))
            searched_leg = _start_leg(
                turn,
                j,
                order,
                weights,
                search_stop,
                slots,
                ctx,
                base_request,
                legs,
                firsts,
                slack,
                caps,
                watch,
            )
            if searched_leg is None:
                long["skipped"] += 1
                limited = "time"
                continue
            running.append((j, *searched_leg))
        while running:
            collect(_first_done(running))
    finally:
        # A leg that raised (a cancelled plan) ends the search: the legs not yet started
        # on the pool are not, and one still running stops at its next round or call.
        if running and watch is not None:
            watch.cancelled = True
        for _j, _sub, future in running:
            future.cancel()
    # The detour shared out among the legs that were searched.
    searched = [j for j in range(len(legs)) if offered[j]]
    chains = [frontier(offered[j], ctx) for j in searched]
    fixed_m = sum(_trip_m(firsts[j]) for j in range(len(legs)) if j not in searched)
    chosen = (
        choose_options(chains, [_trip_m(firsts[j]) for j in searched], ctx.ceiling_m, ctx, fixed_m)
        if searched
        else []
    )
    # (the other legs' lengths count against it)
    for j, chain, at in zip(searched, chains, chosen, strict=True):
        if chain[at][0] is not firsts[j]:
            results[j], finals[j] = chain[at]
    for leg_info in infos:
        if leg_info is None:
            continue
        info["rounds"] += leg_info["rounds"]
        info["excluded"] = max(info["excluded"], leg_info["excluded"])
        limited = "time" if leg_info["limited"] == "time" else (limited or leg_info["limited"])
    info["limited"] = limited
    # The early stop's record (CALM_EARLY_STOP), the legs' put together: `legs_at`, the legs
    # whose bound held ([leg, round]), and the rounds run after it and whether one won, summed.
    leg_stops = [(j, i.get("early_stop")) for j, i in enumerate(infos) if i and i.get("early_stop")]
    if leg_stops:
        info["early_stop"] = {
            "on": early_stop_on(),
            "legs_at": [[j, e["at_round"]] for j, e in leg_stops if e["at_round"] is not None],
            "rounds_after": sum(e["rounds_after"] for _j, e in leg_stops),
            "later_won": any(e["later_won"] for _j, e in leg_stops),
            "skipped": sorted({e["skipped"] for _j, e in leg_stops if e["skipped"]}),
        }
    long["per_leg"] = [
        {
            "leg": j,
            "m": round(_trip_m(results[j])),
            "first_m": round(_trip_m(firsts[j])),
            "lts4_m": [round(reads[j].lts4_m), round(finals[j].lts4_m)],
            "lts3_m": [round(reads[j].lts3_m), round(finals[j].lts3_m)],
            "searched": infos[j] is not None,
            "cap_m": None if caps[j] is None else round(caps[j]),
            "options": len(offered[j]) if offered[j] else 0,
            "limited": infos[j]["limited"] if infos[j] else None,
            "rounds": infos[j]["rounds"] if infos[j] else 0,
        }
        for j in range(len(legs))
    ]
    info["seek"] = _merge_seek([(j, i["seek"]) for j, i in enumerate(infos) if i and i.get("seek")])
    changed = any(results[j] is not firsts[j] for j in range(len(legs)))
    lts4 = sum(a.lts4_m for a in finals)
    lts3 = sum(a.lts3_m for a in finals)
    length = sum(_trip_m(t) for t in results)
    # The router's own route is answered if nothing changed, or if what is put
    # together is not as calm as it (or is past the ceiling).
    # LTS 4 a leg took on to avoid a red junction (the hold allows it,
    # OWNER-DECISIONS 259) is not counted against the whole.
    traded = sum(max(0.0, f.lts4_m - r.lts4_m) for f, r in zip(finals, reads, strict=True))
    lts4 -= traded
    # The Avoid-rated junctions (307) count with the LTS 4, as they do in each leg's
    # weight: a leg that goes round one, on LTS 3, is not "worse" for it.
    # The legs' passes are counted as the whole route's (`combine`): a junction at a
    # joint, which both legs beside it pass, counts once, as it does in `whole`.
    top = lts4 + combine(finals).avoid_junction_m
    whole_top = whole.lts4_m + whole.avoid_junction_m
    worse = top > whole_top + MAXCALM_STEPS[0] or (
        top > whole_top - MAXCALM_STEPS[0] and lts3 > whole.lts3_m + MAXCALM_STEPS[1]
    )
    lts4 += traded
    # Nor where the legs put together ride back over their own way, across a cut, more
    # than the legs' own first routes put together do (`joined_retrace_m`; hunt V4): a
    # U-turn at a place the rider never chose. The same slack as every candidate's
    # (`doubles_back`). Against the legs' firsts, like for like (hunt 2, P2-6): against the
    # router's whole route, which has no cut and so can have no such U-turn, a cut where
    # two legs nobody changed each reach the cut from the far end of its edge (a cut on a
    # one-way or dual carriageway, or a snap) sent every leg's gain back to the router's
    # route.
    users = [leg["user"] for leg in legs]
    retraced = changed and joined_retrace_m(finals, users) > (
        joined_retrace_m(reads, users) + RETRACE_SLACK_M
    )
    if retraced:
        long["retraced"] = True
    if not changed or worse or retraced or too_long(length, ctx):
        long["answered"] = "router"
        info["lts4_m_after"] = info["lts4_m_before"]
        info["lts3_m_after"] = info["lts3_m_before"]
        info["exposure_after_m"] = info["exposure_before_m"]
        if ctx.exposure.hold_lts4:
            info["lts4_after_m"] = info["lts4_before_m"]
        if info["seek"]:
            info["seek"] = {**info["seek"], "taken": False}
        return trip, info
    long["answered"] = "legs"
    joined = _joined(results, trip)
    if ctx.alternates > 1:
        ctx.candidates = _long_candidates(
            ctx, trip, joined, results, finals, reads, offered, first_tops, searched, chosen, chains
        )
    info["extra_distance_m"] = round(length - whole.length_m, 1)
    info["exposure_after_m"] = round(sum(a.exposure_m for a in finals), 1)
    info["lts4_m_after"] = round(lts4, 1)
    info["lts3_m_after"] = round(lts3, 1)
    if ctx.exposure.hold_lts4:
        # The hold's figure on the route kept, in rated metres (409).
        info["lts4_after_m"] = round(sum(rated_lts4_m(a) for a in finals), 1)
    # One reading of the whole route, which the answer reuses: the legs' traces
    # are remembered, the junctions read once across the joints. Inside the late
    # deadline, and not kept where the clock cut it short (S3): the answer then
    # reads the junctions itself, in its reserve.
    try:
        analyse(joined, ctx, late_deadline(ctx))
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        pass
    return joined, info
