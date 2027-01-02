"""The public JSON API, under /api/.

Django Ninja, as PLAN.md's Backend section has it: Pydantic request and response
models and an OpenAPI schema, served at /api/openapi.json, which is what the
front end's TypeScript types are generated from. The interactive docs page is
off: it loads its script from a third-party CDN, which the planned
Content-Security-Policy of `default-src 'self'` would refuse, and the schema is
all a client needs.

No endpoint the map and the planner use needs a sign-in. The owner's decision of
2026-09-26 is that the map and route planning work signed out, and that a signed-out
plan is not saved; so POST /api/route reads the routers and the segment table and writes
nothing but its rate-limit count. What stands in for the sign-in is the per-IP
limit (`core.ratelimit.ROUTING`), applied before the body is read.

The one exception is the road panel's stress editor (OWNER-DECISIONS 441g, 441h;
`core.stress_edits`): GET /api/me, GET /api/stress-edits/way/{id}, POST /api/stress-edits
and POST /api/stress-edits/{id}/undo. They are for an instance admin and are the first
authenticated writes here, so they carry a session, standing, a CSRF token, the same-site
check and per-account counts (see the section at the end of this module).

Every error POST /api/route answers is `{"error": "..."}` with the status the
shared contract names (another method on the path is Django's own 405, and
not JSON):
400 for input this API will not route (including a request too long to be
worth routing), 409 with `"code": "confirm_long"` when a signed-out long ride
has not been confirmed, 422 when the router finds no route, 429 with
Retry-After when the client's budget is spent or its routes are in flight, 502 when
the router does not answer, 503 with Retry-After when the deployment's routing
slots are all busy or the request's time budget ran out (a long ride's with
`"code": "long_ride_timed_out"`, not to be resent unasked), and 500 for anything
else - never a traceback, whatever DEBUG says.

A Bikeshare plan (`preset: "bikeshare"`, `core.bikeshare`) adds two answers of its own, each with
a `code`: 422 `no_bikeshare` where no dock can start or end the ride (no bike of the type, no free
slot, nothing in reach, no way on foot), and 503 `bikeshare_unavailable` with Retry-After where the
operator's station list could not be had. A missing availability feed is not an error: the plan
is made and says availability is unknown.

The two transit ride types (`bike-transit`, `bikeshare-transit`; `core.transit`) answer with a
ranked list of options (`transit.options`: riding the whole way always, the quickest transit
trips, and on Bikeshare + 🚶🚆🚌 walking the whole way where that is reasonable), one of them
planned: the body is its first ride leg and `transit` the rest of the trip,
scheduled. `transit_option` plans another by its key. They add 422 `no_transit` where no option
at all can be made (the sentence says why), and 503
`transit_unavailable` with Retry-After where the deployment has no transit schedule installed
(or, Bikeshare + 🚶🚆🚌, no bikeshare station list).

The checks run in this order, outermost first: the content type and declared
body size, then the per-minute count, then the in-flight slots, then Ninja's
parse and validation. The content type comes before the count on purpose: a
cross-site page can send a `text/plain` or form POST without a preflight, and
counting those would let any page a visitor opens spend that visitor's budget.
A malformed JSON body is counted, because only a script can send one.
"""

from __future__ import annotations

import dataclasses
import itertools
import json
import logging
import math
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import date, datetime, timedelta
from functools import partial, wraps
from typing import Annotated, ClassVar, Literal

from django.conf import settings
from django.db import connections
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from ninja import Field, NinjaAPI, Query, Schema, Status
from ninja.decorators import decorate_view
from ninja.errors import HttpError, ValidationError
from pydantic import (
    ConfigDict,
    StrictBool,
    StrictFloat,
    StrictInt,
    ValidationInfo,
    field_validator,
    model_serializer,
    model_validator,
)

from config.access_log import logged_path
from routemaker import coverage as coverage_areas
from routemaker import effort, ice_spots, lang, mtbmode, ridetime
from routemaker import zones as time_zones
from routemaker.geo import Point, haversine

from . import (
    audit,
    bike_loop,
    bikeshare,
    calmer_later,
    climbprofile,
    climbs_near,
    corridor,
    easy_mtb,
    follow,
    gaps,
    gbfs,
    geocode,
    intervalprofile,
    intervals_near,
    live_arrivals,
    long_trips,
    long_ways,
    map_match,
    micromobility,
    nearest,
    offline_network,
    offline_packs,
    offline_places,
    parallel,
    plan_cancel,
    plan_progress,
    presets,
    ratelimit,
    reach,
    ride_figures,
    ride_places,
    route_cache,
    router_memo,
    routing,
    run_plan,
    scenic_near,
    segment_info,
    share_links,
    stoporder,
    survey_spots,
    timing,
    trailprofile,
    transit,
    transit_live,
    walk_pricing,
    walk_turns,
    wmata_bus,
    wmata_live,
    wmata_trains,
)
from . import workzones as work_zones

logger = logging.getLogger(__name__)

# The largest body worth parsing. MAX_POINTS points with generous precision and
# whitespace, and a via index for each, are about 10 KB; Django's own ceiling is
# 2.5 MB, which is a hundred times what this endpoint can use and all of it parsed
# before the point count is checked.
MAX_BODY_BYTES = 16 * 1024
# A route request may also carry an opened file's line to follow (`RouteIn.follow`): its
# encoded text, every character of which JSON may escape as two.
ROUTE_MAX_BODY_BYTES = MAX_BODY_BYTES + 2 * follow.MAX_CHARS

# A start alone is a Run's loop of a target distance (`core.run_plan.target_loop`); every other
# plan needs a start and a destination (`RouteIn.dials_fit_the_preset`).
MIN_POINTS = 1
# Stephen, 2026-11-18, of the old ceiling of 25: "remove this limit". What binds a rider is the
# span (MAX_SPAN_M, 124 mi in straight lines); this is only the public API's abuse guard, a point
# about every 0.6 mi on the longest ride allowed. The routers take a few more locations than this
# (service_limits max_locations, scripts/build_valhalla_configs.py) so a loop's way back fits.
MAX_POINTS = 200
# Each leg is searched on its own (about five router calls a leg, measured on beta 2026-11-18:
# 13 calls for 2 points, 69 for 12, 118 for 25), so a request counts against the routing limit
# as one plan for each POINTS_PER_PLAN points it carries (`plan_cost`): up to 25 points is one,
# as before, and 200 is eight.
POINTS_PER_PLAN = 25
# Best order (POST /api/stop-order) keeps the old ceiling: its search grows far faster than a
# plan (frontend lib/stopOrder.ts ORDER_MAX_POINTS).
STOP_ORDER_MAX_POINTS = 25
# The stops a Bikeshare or transit trip takes (Stephen, 2026-11-03): each leg is a search of its
# own inside the one plan's budget, so a few.
MAX_TRIP_STOPS = 3

# A request's span: the sum of the straight-line distances between consecutive
# points. A route's cost grows with its length - the /route search, then one
# /trace_attributes per leg, then the stress join over every vertex - and the
# operations probe put a 25-point zig-zag across the box at 590 km and 15 s on
# its own, with five of them from one client holding all five of the stack's
# gunicorn workers for 22-43 s and /healthz unanswered for 21 s.
#
# Two figures, from the owner's decision of 2026-09-26 ("I'm on a 160 km ride
# right now. Maybe ask to confirm that a long ride is intended", then "Actually
# do that with anonymous visitors only"):
#
# - Past CONFIRM_SPAN_M a request is a long ride. A signed-out request must say
#   it means one (`confirm_long: true`) or gets 409 with code "confirm_long"
#   and the span, and the router is not called; a signed-in request does not
#   have to. Every long ride, signed in or not, also takes a long in-flight slot
#   (`ratelimit.LONG_ROUTING_IN_FLIGHT`: one per client, one in the deployment;
#   those two figures are the implementation's choice, not the owner's), and
#   has the long time limits (`routing.LONG_PLAN_BUDGET_S`, 50 s in all, the
#   owner's answer of 2026-09-26; `routing.LONG_CALM_RIDE_BUDGET_S`, 90 s, where it is
#   planned leg by leg, `routing.long_calm_for`).
# - Past MAX_SPAN_M nothing is planned: 400 "too long". 200 km is the owner's
#   answer of 2026-09-26 to "What's the longest ride anyone may plan?".
CONFIRM_SPAN_M = 150_000
MAX_SPAN_M = 200_000


# Human sentences give US customary first, metric in brackets (the owner,
# 2026-09-27: "This is a US-based map, so people are more used to miles over
# km. Have both, but metric should be secondary."; OWNER-DECISIONS 85). The
# fields (`span_km`, every `_m`) stay metric.
METRES_PER_MILE = 1609.344


def too_long() -> str:
    """The refusal past MAX_SPAN_M, naming the figure so a rider knows the limit."""
    return (
        f"the route is longer than {round(MAX_SPAN_M / METRES_PER_MILE)} mi "
        f"({MAX_SPAN_M // 1000} km) in straight lines, which is too "
        "long to plan in one request; split it into shorter parts"
    )


def plan_cost(points: list) -> int:
    """What a plan through `points` counts against the routing limit: one for each
    POINTS_PER_PLAN points or part of them (`POINTS_PER_PLAN`)."""
    return max(1, -(-len(points) // POINTS_PER_PLAN))


def _charge_points(request, body) -> HttpResponse | None:
    """Count a plan's points past the first POINTS_PER_PLAN against the routing limit (the
    decorator counted one plan already), or a 429 where the client has not the room. Nothing
    is counted for a refused request (`ratelimit.take`)."""
    extra = plan_cost(body.points) - 1
    if extra <= 0:
        return None
    client = ratelimit.client_key(ratelimit.client_address(request))
    decision = ratelimit.take(ratelimit.ROUTING, client, extra)
    if decision.allowed:
        return None
    refused = JsonResponse(
        {"error": "Too many requests from this address; try again shortly."}, status=429
    )
    refused["Retry-After"] = str(decision.retry_after_s)
    return refused


# The router's own request limits can refuse a route under MAX_SPAN_M, so this
# one names no figure.
ROUTER_TOO_LONG = (
    "the route is too long for the router to plan in one request; split it into shorter parts"
)

# The Retry-After on a 503 for a request whose time budget ran out.
DEADLINE_RETRY_S = 30

# The `code` on a long ride's 503 when its own budget ran out. A client that
# resends a 503 after its Retry-After should not resend this one by itself:
# the same ride may well take its whole budget again, holding the one long
# slot every time (front-end re-check, 2026-09-27). It is still a 503 with
# Retry-After, so a rider who asks again waits that out first.
LONG_RIDE_TIMED_OUT = "long_ride_timed_out"

api = NinjaAPI(
    title="RouteMaker",
    version="1",
    description=(
        "Public route planning for the RouteMaker region. No sign-in, except the road panel's"
        " stress editor (/api/me and /api/stress-edits), which is for instance admins."
    ),
    docs_url=None,
    urls_namespace="api",
)


class ErrorOut(Schema):
    error: str


class RouteRefusalOut(ErrorOut):
    """A 400 from POST /api/route; `code` names a refusal the app words itself
    (`mass_ride_outside_dc`, and `very_long` where the site plans trips that long:
    `core.long_trips`)."""

    code: str


Coordinate = Annotated[float, Field(allow_inf_nan=False)]
LonLat = Annotated[list[Coordinate], Field(min_length=2, max_length=2)]
PresetName = Literal[tuple(presets.PRESETS)]  # type: ignore[valid-type]
WhenName = Literal[ridetime.WHENS]  # type: ignore[valid-type]
CarryingName = Literal[presets.CARRYING_CARGO, presets.CARRYING_PEOPLE]
BikeName = Literal[presets.BIKE_CLASSIC, presets.BIKE_EBIKE]
EndingName = Literal[bikeshare.ENDING_DOCK, bikeshare.ENDING_OUTSIDE]
# The operator's station id: short text from its own feed, never trusted beyond its length.
StationId = Annotated[str, Field(min_length=1, max_length=64)]


# The options POST /api/route/neighbours plans (`route_neighbours`).
NeighbourKind = Literal["direct", "calmer", "fewer_turns", "paved", "less_waiting"]


def _check_trail_level(body: RouteIn | LoopShapesIn) -> None:
    """Refuses an `mtb_level` the ride type does not take."""
    if body.mtb_level is None or body.preset == presets.MOUNTAIN_BIKE:
        return
    if not (body.easy_mtb and body.preset in presets.EASY_MTB_PRESETS):
        raise ValueError("mtb_level applies to Mountain Bike, or with easy_mtb")
    if body.mtb_level == 0:
        raise ValueError("mtb_level 0 applies to the Mountain Bike ride type only")


def _known_language(value: str) -> str:
    return value if value in lang.LANGUAGES and (value == "en" or lang.catalog(value)) else "en"


class RouteIn(Schema):
    model_config = ConfigDict(extra="forbid")
    # Whether the points may be at most MAX_SPAN_M apart; not on a very long trip (`LongPlanIn`).
    span_limited: ClassVar[bool] = True

    points: list[LonLat] = Field(
        min_length=MIN_POINTS,
        max_length=MAX_POINTS,
        description=(
            "[lon, lat] pairs, start first, each inside the coverage area: at least two, or a"
            " start alone for a Run loop with `loop` and `target_distance_m`. Rebalance Ride"
            " takes the start alone: it ends at the dock that needs bikes."
        ),
    )
    preset: PresetName
    confirm_long: StrictBool = Field(
        default=False,
        description=(
            "Set true to plan a signed-out request longer than 93 mi (150 km) of straight line."
        ),
    )
    stress: StrictInt | None = Field(
        default=None,
        ge=presets.STRESS_MIN,
        le=presets.STRESS_MAX,
        description=(
            "The traffic-stress slider, rescaled on 2026-10-01: 0 is traffic tolerant (the"
            " planner warns at 10 or below; it is not the fastest route), 70 is Everyday's, 80"
            " keeps to low-stress ways unless avoiding them takes much longer (the old top),"
            " and above 80 a calm detour search accepts longer routes to avoid LTS 3, 4 and"
            " Avoid roads, rising to about 10 mi of extra riding for every mile of LTS 3 at"
            " 99. At 100 there is no rate: the search finds the least stressful route towards"
            " the target distance (`target_distance_m`), planning a long trip leg by leg"
            " (`calm_search`, `detour` in the answer). Absent: the preset's own start."
        ),
    )
    hills: StrictInt | None = Field(
        default=None,
        ge=presets.HILLS_MIN,
        le=presets.HILLS_MAX,
        description=(
            "The hills slider. Every climb costs the extra time it takes; the slider sets the"
            " rider's LT1 grade, past which a steepness penalty adds on: 1% at -100, 8% at 0,"
            " 15% at 100. Above 0 on every"
            ' ride type but Mountain Goat it is "fine with hills": the router\'s routes are'
            " compared that way (two-point plans up to 16 mi (25 km) of straight line;"
            " `hills_tolerate` in the answer). On Mountain Goat above 0 looks"
            " for climbs among the router's alternatives (two-point plans up to 31 mi (50 km)"
            " of straight line). Absent: the preset's own start. Mass Ride stops at 0."
        ),
    )
    when: WhenName | None = Field(
        default=None,
        description=(
            "When the ride is: weekend, weekday_rush (Mon-Fri 07-10 and 16-19), weekday_offpeak"
            " or night (21-07 any day). Absent: the setting of the moment the plan is made, in"
            " the region's time, or of `depart_at` where a transit trip or a run gives one."
        ),
    )
    carrying: CarryingName | None = Field(
        default=None,
        description=(
            "Cargo only: what the bike carries - `cargo`, or `people` for Cargo with "
            "passengers (people or pets) - which sets the stress slider's start."
        ),
    )
    assist: StrictBool = Field(
        default=False,
        description=(
            "Cargo and Own bike + transit only: electric assist, under e-bike rules. On Cargo a"
            " somewhat faster pace, the hills slider keeping its start; on Own bike + transit the"
            " bike legs ride as the E-bike ride type (15 mph, its hills start)."
        ),
    )
    avoid_gravel: StrictBool = Field(
        default=False,
        description=(
            "Retired: the box became the Road Bike ride type. Ticked on a rider's own-bike"
            " ride type it plans as `road-bike`; elsewhere it is ignored."
        ),
    )
    fewer_turns: StrictBool = Field(
        default=False,
        description=(
            '"Fewer turns": the ride type as it is, with turns charged at Group Ride\'s and Road'
            " Bike's higher price, so a route with fewer turns wins where one is near. Bike"
            " ride types only; ignored on Run and the transit and Bikeshare ride types."
        ),
    )
    paved: StrictBool = Field(
        default=False,
        description=(
            '"All paved": the ride type as it is, with gravel and dirt avoided wherever'
            " pavement runs near (not closed: a trip with no paved way still plans). Bike ride"
            " types only; ignored on Run and the transit and Bikeshare ride types."
        ),
    )
    avoid_ferries: StrictBool = Field(
        default=False,
        description=(
            '"Avoid ferries" (the owner, 2027-01-02): no ferry where there is any way by land.'
            " With none, the route takes one and its `ferries` says `needed`. Off, a ferry is"
            " ridden only where it saves real time (`core.ferries`). Bike ride types only;"
            " ignored on Run and the transit and Bikeshare ride types."
        ),
    )
    wait_weight: float | None = Field(
        default=None,
        ge=1.0,
        le=10.0,
        allow_inf_nan=False,
        description=(
            "Weigh junction waits (signals, stop signs, gaps in traffic) more when routes are"
            " ranked: a second stopped counts this many seconds of riding. Raises the ride"
            " type's own weight (1; 2 on Trailmaxxing, Gravel, Mountain Goat, Mountain Bike,"
            " Group Ride, Cargo and Tandem; 3 on Road Bike), never lowers it, and counts at"
            " most 5"
            " (`presets.MAX_WAIT_WEIGHT`). The waits shown are unchanged. null: the ride type's."
            " Bike ride types only; ignored on Run, Best order and the transit and Bikeshare"
            " ride types."
        ),
    )
    sharp_turn_weight: float | None = Field(
        default=None,
        ge=0.0,
        le=5.0,
        allow_inf_nan=False,
        description=(
            "Weigh sharp turns when routes are ranked: a sharp turn's or U-turn's extra price"
            " and the seconds a turn loses braking from speed count this many times. 0: a sharp"
            " turn costs no more than any other turn; the ride type's own is 1 (3 on Road Bike,"
            " 2 on Tandem and Cargo). Any turn still costs its plain price. null: the ride"
            " type's. Bike"
            " ride types only; ignored on Run, Best order and the transit and Bikeshare ride"
            " types."
        ),
    )
    bend_weight: float = Field(
        default=0.0,
        ge=0.0,
        le=presets.MAX_BEND_WEIGHT,
        allow_inf_nan=False,
        description=(
            'The Ride settings\' "Sharp bends": how many seconds of riding each second lost'
            " slowing for a bend too tight to ride at speed counts as when"
            " the router is asked once more for a way round the worst. Sweeping curves are"
            " free, and turns at junctions are `turn_cost_s`'s. Never onto more LTS 3,"
            " 4 or Avoid. 0, every"
            " ride type's own: bends are not read. Bike ride types only; ignored on Mass Ride,"
            " Run, Best order and the transit and Bikeshare ride types."
        ),
    )
    turn_cost_s: float | None = Field(
        default=None,
        ge=0.0,
        le=presets.MAX_TURN_COST_S,
        allow_inf_nan=False,
        description=(
            'The Ride settings\' "Turns": how many seconds of riding a plain turn counts as when'
            " routes are planned and ranked, in place of the ride type's own (15; 30 on Road"
            " Bike, Tandem and Group Ride) and of `fewer_turns`. What sharp turns, U-turns,"
            " quick second turns and braking add moves in step. null: the ride type's. Bike ride"
            " types only; ignored on the transit and Bikeshare ride types."
        ),
    )
    options: list[NeighbourKind] | None = Field(
        default=None,
        max_length=5,
        description=(
            "POST /api/route/neighbours only: which options to plan beside the rider's route."
            " null: direct and calmer (Go's More direct and Calmer). fewer_turns and"
            " paved are the same setting with `fewer_turns` or `paved` on; less_waiting"
            " with `wait_weight` at its most (Go's Less waiting). Ignored by"
            " POST /api/route."
        ),
    )
    trails_off: StrictBool = Field(
        default=False,
        description=(
            'The "Keep to roads, not trails" switch: plan on roadways only, with no bike'
            " paths, trails, footways or stairs, and the Key Bridge and Arlington Memorial"
            " Bridge roadways allowed. Any ride type, e-bike rides included. Mass Ride"
            " always rides this way, whatever is sent."
        ),
    )
    atv_trails: StrictBool = Field(
        default=False,
        description=(
            'Mountain Bike\'s "ATV trails" switch (the owner, 2026-12-24: "Have a switch, by'
            ' default off to add atv trails too"): the trails shared with ATVs and dirt bikes'
            " (nearly all the Hatfield-McCoy trails in southern West Virginia) may be ridden, and"
            " a route on one is warned in `road_hazards` (kind `atv`; a trail permit may be"
            " required). Off, the default, no ride is routed onto them, not even as a last"
            " resort. Mountain Bike alone: every other ride type never rides them, whatever is"
            " sent."
        ),
    )
    easy_mtb: StrictBool = Field(
        default=False,
        description=(
            "A bike of the rider's own on the standard graph (presets.EASY_MTB_PRESETS): the"
            ' "Easy MTB trails" choice (core.easy_mtb), up to `mtb_level` where given. Plan'
            " on the off-road graph as Gravel does, so mountain-bike trails rated 0 or 1 on"
            " `mtb:scale` or `mtb:scale:imba`, and unrated ones (grass and dirt), may be ridden,"
            " and steer off the trails rated 2 or harder; where the route still rides one,"
            " `easy_mtb.harder_m` says how much. Where the off-road router is not being served"
            " the ride is planned on the standard graph, as Gravel's is, and"
            " `easy_mtb.limited` is `no_offroad_graph`; with electric assist (Cargo) the"
            " ride keeps the e-bike graph and it is `electric_assist`. Off by default; trails"
            " off wins."
        ),
    )
    system_weight_kg: StrictInt | None = Field(
        default=None,
        description=(
            "The rider's total system weight in kilograms, rider plus bike plus load"
            " (OWNER-DECISIONS 264). The routing is designed for 25 to 700 (about 55 to 1,543 lb,"
            " 337, 352); a total outside that is accepted and planned at the nearer limit,"
            " silently, which the answer's dials echo (338, 352). Optional. Wherever the route"
            " choice prices climbing it weighs a climb by it, at every slider setting: a"
            " heavier system pays more for a climb; at the top of the stress slider it also"
            " weighs the effort-equivalent distance (`effort_m`). Absent: 90, or 120 for Cargo"
            " with passengers."
        ),
    )
    cycling_speed_kmh: float | None = Field(
        default=None,
        ge=presets.RIDER_SPEED_MIN_KMH,
        le=presets.RIDER_SPEED_MAX_KMH,
        description=(
            "The rider's own riding speed on the flat, in km/h (Plan's Riding speed): the pace"
            " the route is chosen and timed at instead of the ride type's (a faster rider loses"
            " more at each stop), hills and junction waits still counted. Ignored on Mass"
            " Ride (its speed band) and on a share bike."
            " Absent: the ride type's own."
        ),
    )
    run_pace_kmh: float | None = Field(
        default=None,
        ge=run_plan.RUN_PACE_MIN_KMH,
        le=run_plan.RUN_PACE_MAX_KMH,
        description=(
            "Run only: the runner's pace on the flat, in km/h (6.4 to 16.1, 4 to 10 mph). Absent:"
            " 9.7 km/h (6 mph, a 10:00 mile)."
        ),
    )
    debug_junctions: StrictBool = Field(
        default=False,
        description=(
            "Debug (OWNER-DECISIONS 468): add `junctions_debug` to the answer, listing every"
            " junction event of the route with its cost in calm miles, flagged or not. Off by"
            " default; it holds only facts about the route."
        ),
    )
    debug_timing: StrictBool = Field(
        default=False,
        description=(
            "Debug: add `timing` to the answer, the milliseconds each phase and step of this"
            " plan took and its router calls (the `Server-Timing` header's figures). Off by"
            " default; it holds no location."
        ),
    )
    closure_bypass: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(
        default_factory=list,
        max_length=50,
        description=(
            'v0.7.0, "Route through anyway": the ids of closures (`work_zones.closures[].id`)'
            " the rider chose to route through for this plan. The plan then uses them, and"
            " each is marked `bypassed` on the answer. Never remembered by the server."
        ),
    )
    ice: Literal["slight", "possible", "likely", "expected"] | None = Field(
        default=None,
        description=(
            "Plan for ice or snow (2026-12-06): steep descents and bridges cost the route"
            " choice more, on a bike ride, a run and a walk (a trip's bike legs and walks too),"
            " and the answer's `ice.spots` lists those still on the route. The value is how"
            " likely the ride's weather makes it, and scales the price: `possible` (near"
            " freezing after rain, melt or frost) half, `likely` (at or"
            " below freezing after them, or snow on the ground) full, `expected` (freezing"
            " rain, or an ice or winter storm alert) double. The app sends it unless the rider"
            " switched it off, and one level down where the rider reduced it (`slight`, a"
            " quarter, is `possible` reduced). null: not planned for ice. Never remembered by"
            " the server."
        ),
    )
    closures_now: StrictBool = Field(
        default=False,
        description=(
            "v0.9.1, Go and a ride: leave DDOT's occupancy permits off the answer. A permit"
            " says a road may be closed some time in its window, so it is never routed round;"
            " without this it is only flagged on the map (`work_zones.closures`, effect"
            " `possible`), never a description line, a spoken cue or the closure check."
        ),
    )
    barrier_avoid: list[LonLat] = Field(
        default_factory=list,
        max_length=20,
        description=(
            'Cargo and Tandem, "Go around" on a barrier\'s mark: barriers on the route'
            " (`barriers.items[]`, their `lon` and `lat`) the rider chose to go around, for this"
            " plan. Each is planned round as a stile is (`barrier_round`); where no way round is"
            " found it stays on the route and is named. Other ride types ignore it. Never"
            " remembered by the server."
        ),
    )
    blocked_lines: list[Annotated[list[LonLat], Field(min_length=2, max_length=50)]] = Field(
        default_factory=list,
        max_length=10,
        description=(
            'v0.8.2, Ride\'s "Road closed" button: stretches of road the rider found closed on'
            " this ride, each a line of [lon, lat] pairs, left out of the plan as a closure is."
            " Sent with the ride's re-plans only; never remembered by the server."
        ),
    )
    left_line: list[LonLat] = Field(
        default_factory=list,
        max_length=50,
        description=(
            "With `ride_replan`: the stretch of the planned line the rider just left on an"
            " automatic re-route, [lon, lat] pairs. The route is planned without it first, so"
            " the rider is sent on from the street they turned onto rather than back round to"
            " it; the route back along it is kept only where that saves half a mile or nothing"
            " else is found. Not a closure: nothing is said of it. Never remembered by the"
            " server."
        ),
    )
    lang: str = Field(
        default="en",
        max_length=16,
        description=(
            "The language of the route's sentences (the description list, hazards, work-zone"
            ' lines, climbs): one of routemaker.lang.LANGUAGES ("en", "es", "fr", "am", "zh", ...);'
            " one without a catalog yet, or any other, is answered in English, so an app that"
            " knows a language this server does not still gets its route. Street and place"
            " names, agencies' own notices and the closure cards' words are not translated."
        ),
    )
    avoid_stairs: StrictBool = Field(
        default=False,
        description=(
            "Settings' \"Avoid stairs\" (2026-11-02): the plan's walks (Bikeshare, transit, a"
            " walk to a station or a dock) keep off flights of steps wherever a step-free way is"
            " near. A walk beside the rider's own bike always does."
        ),
    )
    heading: float | None = Field(
        default=None,
        ge=0,
        lt=360,
        description=(
            "A ride's re-route: the way the rider is going at the first point, in degrees"
            " clockwise from north. A route that sets off back the other way (a U-turn) is"
            " answered only where it is at least half a mile (805 m) shorter than the best one"
            " that sets off ahead. Absent: either way, as before. Ignored on a followed line,"
            " a loop, Bikeshare and the transit ride types."
        ),
    )
    ride_replan: StrictBool = Field(
        default=False,
        description=(
            "A ride's re-plan: the first point is the rider. On a ride type that does not plan"
            " on dirt trails, a dirt trail there that runs the way the rider is going"
            ' (`heading`) opens them all to this plan (the owner, 2026-10-21: "If someone goes'
            ' onto a dirt trail, any reroutes should include dirt"); one there with no'
            " `heading`, or one the rider's heading crosses, opens that trail and those joined"
            " to it at most. Elsewhere a dirt trail under a stop, via or end is ridden, with"
            " the trails joined to it, but one under the start alone is not. The rider's"
            " target distance is not used: the re-plan is the rest of the ride."
        ),
    )
    dirt_ridden: StrictBool = Field(
        default=False,
        description=(
            "With `ride_replan`: the rider has been on a dirt trail this ride (an answer's"
            " `dirt_trails`), so this re-plan may ride any dirt trail wherever the rider is."
        ),
    )
    ahead_only: StrictBool = Field(
        default=False,
        description=(
            "With `heading`: the rider has ridden on past two re-routes' U-turns, so the route"
            " that sets off ahead is answered whatever turning round would save. A U-turn is"
            " still answered where there is no way ahead."
        ),
    )
    dirt_closed: StrictBool = Field(
        default=False,
        description=(
            "With `ride_replan`: the rider marked a dirt trail closed earlier this ride (an"
            " answer's `dirt_closed`), which says its conditions are bad (the owner,"
            " 2026-10-21: \"assume that means bad riding conditions until it's opted back"
            ' in"): this re-plan rides no dirt trail on a ride type that skips them.'
        ),
    )
    mtb_done: StrictBool = Field(
        default=False,
        description=(
            'With `ride_replan`: the rider pressed Ride\'s "End mountain biking" this ride (the'
            ' owner, 2026-11-08: "route you off mtb trails and onto something easier"):'
            " this re-plan leaves the Mountain Bike and off-road graphs for the standard one,"
            " with Easy MTB trails off and no dirt trail ridden."
        ),
    )
    loop: StrictBool = Field(
        default=False,
        description=(
            "Make it a loop (OWNER-DECISIONS 266): plan start to destination, then back to the"
            " start by a different way. A ride whose last point is its first is a loop whether"
            " or not this is set. The way back prefers roads the way out did not use, and the"
            " answer's `loop` says how much it shares. Not on Mass Ride."
        ),
    )
    out_and_back: StrictBool = Field(
        default=False,
        description=(
            "On a loop (`loop`, or a ride ending where it starts): come back the same way (Plan's"
            " Out and back; Stephen 2026-11-13). The way back is planned as any leg is, with no"
            " push off the way out and no price on riding a way twice, so on one destination it"
            " is the way out ridden back. Ignored on a ride that is not a loop."
        ),
    )
    mtb_level: StrictInt | None = Field(
        default=None,
        ge=0,
        le=4,
        description=(
            "Mountain Bike (docs/MTB-TOPO-PLAN.md, slice 6): the hardest trail level the"
            " rider takes, 1 (green, IMBA 1) to 4 (red, IMBA 4 and up); an unrated"
            " mountain-bike trail counts as 2. A route on a harder trail is answered only where"
            " none can be found without one, with `mtb.over_level_m` saying how much. Absent: 2."
            " 0 is no mountain-bike trails at all (the Surface setting's Gravel or Paved only):"
            " planned as after Ride's End mountain biking, on the standard graph."
            " With `easy_mtb` on another ride type that takes it: the hardest level, 1 to 4"
            " (absent: 1, the easy trails); 2 to 4 plan on the Mountain Bike graph, and"
            " `easy_mtb.harder_m` says the metres on trails harder than it."
        ),
    )
    mtb_preferred: StrictInt | None = Field(
        default=None,
        ge=1,
        le=4,
        description=(
            "Mountain Bike only (docs/MTB-TOPO-PLAN.md, second pass): the trail level the rider"
            " prefers, 1 to 4. Among the router's routes, trails at it cost least, a level"
            " away a little more, and further away as an unpaved path (never more)."
            " Never above `mtb_level`: a higher one is held to it (`mtb.preferred_level` says"
            " what was used). Absent: 2, or `mtb_level` where that is lower."
        ),
    )
    ride_size: StrictInt | None = Field(
        default=None,
        ge=100,
        le=2000,
        description=(
            "Mass Ride only (PLAN items 128, 129): the anticipated ride size, riders. The route"
            " choice prices roads that carry fewer riders a minute than this size needs (riders"
            " / 5, a 5-minute hold at a junction) and every big change in capacity"
            " (`mass_capacity` says how the route fares). Ignored on other ride types. Absent:"
            " 500."
        ),
    )
    party: StrictInt | None = Field(
        default=None,
        ge=1,
        le=bikeshare.PARTY_MAX,
        description=(
            "Bikeshare, Rebalance Ride and Bikeshare + transit only (Stephen, 2026-12-12): how many"
            " people ride together, each on a share bike, 1 to 8. A dock is picked up from only"
            " with that many bikes of the kind, and returned to only with that many free slots; a"
            " party of two or more starts at a dock, never a free-floating e-bike. Ignored on other"
            " ride types. Absent: 1."
        ),
    )
    bike: BikeName | None = Field(
        default=None,
        description=(
            "Bikeshare, Rebalance Ride and Bikeshare + transit only (OWNER-DECISIONS 243):"
            " `classic` (a few gears, heavier and slower, hill-averse) or `ebike` (hills barely"
            " count, assisted pace). On Bikeshare + transit every ride is dock to dock. Absent:"
            " classic."
        ),
    )
    ending: EndingName | None = Field(
        default=None,
        description=(
            "Bikeshare e-bike only (OWNER-DECISIONS 244): `dock` ends at the nearest dock with a"
            " free slot, `outside_dock` at the destination itself, outside a dock, where the"
            " system's rules allow it (Capital Bikeshare's, for an extra fee), a dock is near and"
            " it is in no known no-parking zone (otherwise the plan ends at a dock and says why)."
            " Absent: dock."
        ),
    )
    pickup_station: StationId | None = Field(
        default=None,
        description=(
            "Bikeshare only (OWNER-DECISIONS 466a): the id of the station the rider chose to take"
            " a bike from, from POST /api/bikeshare/stations. The plan starts there; if it can no"
            " longer start a ride (no bike of the type, not renting, not reporting) the answer is"
            " 422 `no_bikeshare` saying why. Absent: the nearest docks are tried."
        ),
    )
    dropoff_station: StationId | None = Field(
        default=None,
        description=(
            "Bikeshare only (OWNER-DECISIONS 466a): the id of the station the rider chose to"
            " return the bike to. The plan ends there, with the same refusal as `pickup_station`."
            " Not with the `outside_dock` ending. Absent: the nearest docks are tried."
        ),
    )
    avoid_stations: list[StationId] | None = Field(
        default=None,
        max_length=10,
        description=(
            "Bikeshare, Rebalance Ride and Bikeshare + transit only: the ids of stations the rider"
            " found not working. No bike is taken from or returned to one, and a Bikeshare plan"
            " starts at the nearest other dock with a bike."
        ),
    )
    depart_at: datetime | None = Field(
        default=None,
        description=(
            "When the ride or trip starts, ISO 8601 (with an offset, or local time at"
            " the start), within a year of now; not on Bikeshare or Rebalance Ride, which"
            " plan from the docks as they are now. Absent: now. A transit trip uses each"
            " system's own calendar for that day, holidays and published closures included; a"
            " run that starts or is estimated to finish after civil dusk or before civil dawn"
            " favours lit ways; a bike ride's closures are those in force then (Plan's start"
            " time, the owner, 2026-11-13). Where `when` is absent, the rides, junction waits"
            " and closures are planned at this moment's ride time too"
            " (`routemaker.ridetime.when_at`)."
        ),
    )
    transit_option: str | None = Field(
        default=None,
        min_length=1,
        # A trip with stops: its legs' keys, joined by "+" (`transit.joined`).
        max_length=80 * (MAX_TRIP_STOPS + 1) + MAX_TRIP_STOPS,
        pattern=r"^[a-z0-9>+-]+$",
        description=(
            "Transit ride types only: the `key` of one of the answer's `transit.options`, to plan"
            " that option (its route line, steps and total). Absent, or no longer an option: the"
            " quickest."
        ),
    )
    target_distance_m: StrictInt | None = Field(
        default=None,
        ge=presets.TARGET_DISTANCE_MIN_M,
        le=presets.TARGET_DISTANCE_MAX_M,
        description=(
            "The rider's target distance, in metres (OWNER-DECISIONS 256, 271), for the top"
            " of the stress slider (100) only, and ignored below it. A soft goal: the search"
            " finds the least stressful route (LTS 4 and Avoid metres plus very high stress"
            " junctions first, then LTS 3 plus higher stress junctions, then distance) at or"
            " under it, and goes past it only where the extra miles buy enough stress (a"
            " stricter bar than below it, OWNER-DECISIONS 268), never past 1.25 times it (1.6"
            " times on Trailmaxxing, whose ceiling is measured from the target)."
            " `calm_search.over_target_m` says how far over it the route is. Where no route"
            " is that short, the least stressful one found is answered, flagged. Absent: no"
            " target; the ceiling is 1.6 times the router's own route (at least a mile more),"
            " and each extra mile must buy enough stress. Ignored on a ride's re-plan"
            " (`ride_replan`), which plans the rest of the ride as if there were none: the"
            " target is the whole ride's."
        ),
    )

    keep_bike: StrictBool = Field(
        default=False,
        description=(
            "Own Bike + 🚆🚌 only: offer no trip that parks the bike (`parked_at`). The app sends"
            " it for the last leg of a trip with stops, planned from the stop: the ride may end"
            " where it began. A plan with stops never parks it."
        ),
    )
    stops_done: StrictInt = Field(
        default=0,
        ge=0,
        le=MAX_TRIP_STOPS,
        description=(
            "Trips with stops only: the stops already reached, sent as the rest of the trip is"
            " planned again from one of them, so the next is named by its number in the whole"
            ' plan ("stop 2").'
        ),
    )
    novice_legs: StrictBool = Field(
        default=False,
        description=(
            "Transit ride types only (v0.7.0, Calm): plan the bike legs as Calm"
            " does, every road read one level of traffic stress up, so the page can"
            " offer Own bike + Transit and Bikeshare + Transit beside a Calm route"
            " that still uses LTS 3 or worse (its `novice.transit`)."
        ),
    )
    novice_hop: list[LonLat] | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        description=(
            "With `novice_legs` (v0.11.0): where the Calm route's busiest stretch begins and"
            " ends (its `novice.busiest` `from` and `to`). The transit trips also board near"
            " the first and get off near the second, so one can ride, hop a train or bus past"
            " the stretch, and ride on; the quickest such trip is planned unless"
            " `transit_option` asks for another, and is marked `hop`."
        ),
    )
    quick: StrictBool = Field(
        default=False,
        description=(
            'v0.7.0, "Faster routing": answer the first good route at once - the router\'s own'
            " route with its closures, stress and description, and no search after it - marked"
            " `provisional`. The client then asks again without it for the full plan and swaps"
            " that in where it is better (Go, before Start only). Ignored where a first route"
            " cannot be shown alone (a loop, a long ride or long calm plan, Mountain Bike,"
            " Bikeshare and the transit ride types): the full plan is answered, not provisional."
        ),
    )
    candidates: StrictBool = Field(
        default=True,
        description=(
            "False answers the plan's route alone: no routes to choose from are looked for"
            " (`candidates` and `rank` are null), so a re-plan answers sooner and smaller."
            " Ride mode sends it on every re-plan, which uses only the first route (review"
            " speed-5). The route itself is planned as with true."
        ),
    )
    corridors: StrictBool = Field(
        default=False,
        description="Connector only: a long trip's other named corridors as `candidates`.",
    )
    via_points: list[StrictInt] = Field(
        default_factory=list,
        max_length=MAX_POINTS,
        description=(
            "v0.7.0, via points vs stops: the indices into `points` of the via points, which only"
            " shape the route. The route passes each without a U-turn or a stop; every other"
            " point is a stop. Never the first or the last point. Absent: every point is a stop,"
            " as before."
        ),
    )
    exact_points: list[StrictInt] = Field(
        default_factory=list,
        max_length=MAX_POINTS,
        description=(
            "v0.41.0: the indices into `points` asked for exactly where they are (a start, stop,"
            " via or end the rider forced): never moved off a last-resort sidewalk onto a bike"
            " way or a street, nor from an alley to the street a building fronts. A point inside"
            " a closed site still goes to its gate. Absent: each point may be moved so."
        ),
    )
    follow: str | None = Field(
        default=None,
        min_length=2,
        max_length=follow.MAX_CHARS,
        description=(
            "An opened file's line to follow exactly, encoded as Valhalla's polyline at precision"
            f" 6: at most {follow.MAX_POINTS:,} points inside the coverage area and 124 mi (200"
            " km) long. The route is then the router's match of that line on the ride type's"
            " graph, split into legs at `points` (each at the line's nearest vertex), with no"
            " search beside it; where the ride type cannot ride the line, the router's own way"
            " joins the parts it can (`follows_file`). Ignored on a loop and the two-point ride"
            " types. A line past those limits, or that matches no way at all, is planned"
            " through `points` instead. Where the line breaks the ride type's rules the route"
            " keeps to them and goes round, unless `follow_exact`."
        ),
    )
    follow_exact: bool = Field(
        default=False,
        description=(
            "The manual mode of `follow`: the line is followed as ridden, against one-way"
            " traffic, through restricted turns and along ways closed to bicycles (a road the"
            " police close for a parade). False (the default): the route keeps to the ride"
            " type's rules and goes round where the line breaks them. Ignored without `follow`."
        ),
    )

    straight_legs: list[StrictInt] = Field(
        default_factory=list,
        max_length=MAX_POINTS,
        description=(
            "v0.9.1, Plan's manual mode: the legs the rider drew, by index (leg i runs from"
            " `points[i]` to `points[i + 1]`). Each is the straight line between its points,"
            " ridden as drawn, its stress unknown; the other legs are routed as asked. The"
            " route is then the rider's own: no routes to choose from, calm search or detour"
            " check (`drawn_legs`). Ignored on a loop, with `follow`, and on the two-point ride"
            " types."
        ),
    )

    @field_validator("preset", mode="before")
    @classmethod
    def _renamed_ride_types(cls, value):
        """An old ride type's name (a link or a saved plan from before it was renamed) plans
        as the ride type it became: "kids" is Calm ("novice")."""
        return presets.resolve_preset(value) if isinstance(value, str) else value

    @field_validator("lang")
    @classmethod
    def _known_language(cls, value: str) -> str:
        """A language this server does not word is English, so the cache keeps one answer."""
        return _known_language(value)

    @model_validator(mode="after")
    def dials_fit_the_preset(self):
        # The "Avoid gravel" box became the Road Bike ride type (the owner, 2026-11-02:
        # "Replace the box"): an old link or saved plan with it ticked plans as Road Bike where
        # the ride was a rider's own bike (`presets.AVOID_GRAVEL_BECOMES`), and loses the box
        # elsewhere. Road Bike always carries it, which keeps unpaved climbs out of its search.
        if self.avoid_gravel and self.preset in presets.AVOID_GRAVEL_BECOMES:
            self.preset = presets.ROAD_BIKE
        self.avoid_gravel = self.preset == presets.ROAD_BIKE
        preset = presets.PRESETS[self.preset]
        run = self.preset == presets.RUN
        rebalance = self.preset == presets.REBALANCE
        if rebalance and len(self.points) > 1:
            # Stephen, 2026-11-07: "There's actually no real destination. You start where you
            # are" (core/bikeshare.py, Rebalance Ride). A page, link or saved plan from before
            # v0.22.0 still sends a start and a destination: it plans from the start alone,
            # never refused.
            self.points = self.points[:1]
        if (
            len(self.points) < 2
            and not (run and self.loop and self.target_distance_m)
            and not rebalance
        ):
            raise ValueError(
                "points need at least 2 places, a start and a destination; a start alone plans only"
                " a Run loop with loop and target_distance_m"
            )
        if run:
            # A loop from a start alone is sized up to RUN_TARGET_MAX_M; with stops placed the
            # target is a ceiling, as on a ride.
            if (
                len(self.points) == 1
                and self.target_distance_m is not None
                and self.target_distance_m > run_plan.RUN_TARGET_MAX_M
            ):
                raise ValueError("A run's target distance is at most 31 mi (50 km)")
            if self.transit_option is not None:
                raise ValueError("transit_option applies to the transit ride types only")
        elif self.run_pace_kmh is not None:
            raise ValueError("run_pace_kmh applies to the Run ride type only")
        if self.via_points:
            last = len(self.points) - 1
            if len(set(self.via_points)) != len(self.via_points) or any(
                not 0 < index < last for index in self.via_points
            ):
                raise ValueError(
                    "via_points are distinct indices of points between the start and the end"
                )
        if self.exact_points and (
            len(set(self.exact_points)) != len(self.exact_points)
            or any(not 0 <= index < len(self.points) for index in self.exact_points)
        ):
            raise ValueError("exact_points are distinct indices of points")
        if self.straight_legs:
            last = len(self.points) - 1
            if len(set(self.straight_legs)) != len(self.straight_legs) or any(
                not 0 <= index < last for index in self.straight_legs
            ):
                raise ValueError("straight_legs are distinct indices of legs between the points")
        if self.novice_legs and self.preset not in {
            presets.BIKE_TRANSIT,
            presets.BIKESHARE_TRANSIT,
        }:
            raise ValueError("novice_legs applies to the transit ride types with a bike only")
        if self.novice_hop is not None and not self.novice_legs:
            raise ValueError("novice_hop goes with novice_legs")
        if self.hills is not None and self.hills > 0 and not preset.hills_seek:
            raise ValueError(
                "Mass Ride does not look for climbs: a field that slows below balance speed on a"
                " climb walks, so the hills slider stops at the fastest time"
            )
        _check_trail_level(self)
        if self.mtb_preferred is not None and self.preset != presets.MOUNTAIN_BIKE:
            raise ValueError("mtb_preferred applies to the Mountain Bike ride type only")
        if self.easy_mtb and self.preset not in presets.EASY_MTB_PRESETS:
            raise ValueError("easy_mtb applies to a bike of the rider's own on the standard graph")
        if self.carrying is not None and preset.carrying is None:
            raise ValueError("carrying applies to the Cargo ride type only")
        if self.carrying is not None and self.carrying not in preset.carrying:
            # The type already says so; this keeps a load the preset has no
            # start for from reaching `presets.stress_start` as a KeyError
            # (mutation review r1, A11).
            raise ValueError("carrying is cargo or people")
        if self.stress is not None and self.stress > preset.stress_max:
            raise ValueError(
                "Mass Ride keeps to the most direct roadway: a field that takes the road is not"
                " steered onto side streets, so the traffic slider stays at its lowest"
            )
        if self.assist and (
            preset.assist_speed_kmh is None
            or self.preset in presets.BIKESHARE_PRESETS
            or self.preset == presets.BIKESHARE_TRANSIT
        ):
            raise ValueError("assist applies to the Cargo ride type and Own bike + transit only")
        if self.preset in presets.TRANSIT_PRESETS:
            # A start, stops and an end (Stephen, 2026-11-03: each stop starts a new trip):
            # each leg is planned from its two points, so none is a via.
            if len(self.points) > 2 + MAX_TRIP_STOPS or self.via_points:
                raise ValueError(
                    f"Transit ride types take a start, at most {MAX_TRIP_STOPS} stops and an end,"
                    " none of them vias: each leg's bike rides, Metro and bus are planned from"
                    " its two points"
                )
            if self.loop:
                raise ValueError("Transit ride types do not plan loops")
        elif self.transit_option is not None:
            raise ValueError("transit_option applies to the transit ride types only")
        if self.depart_at is not None and self.preset in presets.BIKESHARE_PRESETS:
            # The docks are read as they are now; a later start would plan with bikes that
            # may be gone by then.
            raise ValueError("Bikeshare and Rebalance Ride plan from the docks as they are now")
        if self.preset in presets.BIKESHARE_PRESETS:
            # A start, stops and an end (Stephen, 2026-11-03: each stop starts a new trip; for
            # Bikeshare in v0.22.0): each leg is a trip of its own. Rebalance Ride: a start alone.
            if len(self.points) > 2 + MAX_TRIP_STOPS or self.via_points:
                raise ValueError(
                    f"Bikeshare plans take a start, at most {MAX_TRIP_STOPS} stops and an end,"
                    " none of them vias: each leg's walk, ride between docks and walk are planned"
                    " from its two points"
                )
            if self.loop:
                raise ValueError("Bikeshare does not plan loops")
            if self.ending == bikeshare.ENDING_OUTSIDE and (self.bike or "classic") != "ebike":
                raise ValueError("only an e-bike can end outside a dock")
            if self.dropoff_station and self.ending == bikeshare.ENDING_OUTSIDE:
                raise ValueError("a chosen drop-off station means ending at a dock")
            if self.preset == presets.REBALANCE and self.ending == bikeshare.ENDING_OUTSIDE:
                raise ValueError("Rebalance Ride ends at a station that needs bikes, a dock")
        elif (
            (self.bike is not None and self.preset != presets.BIKESHARE_TRANSIT)
            or self.ending is not None
            or self.pickup_station is not None
            or self.dropoff_station is not None
        ):
            raise ValueError(
                "bike, ending, pickup_station and dropoff_station apply to Bikeshare and"
                " Rebalance Ride only (bike to Bikeshare + transit too)"
            )
        if (
            self.avoid_stations
            and self.preset not in presets.BIKESHARE_PRESETS
            and self.preset != presets.BIKESHARE_TRANSIT
        ):
            raise ValueError("avoid_stations applies to the bikeshare ride types only")
        return self

    @field_validator("depart_at")
    @classmethod
    def _depart_near_now(cls, value: datetime | None) -> datetime | None:
        return near_now(value)

    @field_validator("system_weight_kg")
    @classmethod
    def _weight_at_the_nearer_limit(cls, value: int | None) -> int | None:
        """OWNER-DECISIONS 338, 352: a weight outside the range is planned at the
        nearer limit, silently, not refused."""
        if value is None:
            return None
        return int(effort.clamp_mass_kg(value))

    @field_validator("points")
    @classmethod
    def inside_coverage(cls, points: list[list[float]]) -> list[list[float]]:
        for index, (lon, lat) in enumerate(points):
            if not coverage_areas.inside(lon, lat):
                raise ValueError(f"point {index} is outside the area this map covers")
        if coverage_areas.one_area(points) is None:
            raise ValueError("the points are in two of the map's areas, which no road joins")
        if cls.span_limited and span_m(points) > MAX_SPAN_M:
            raise ValueError(too_long())
        return points

    @field_validator("novice_hop")
    @classmethod
    def hop_inside_coverage(
        cls, points: list[list[float]] | None, info: ValidationInfo
    ) -> list[list[float]] | None:
        """A hop outside the area (an edited link) is left out, not refused: the trip is
        still planned, without it. Outside means outside the area the route's points are in
        (`routemaker.coverage`)."""
        if not points:
            return points
        route = info.data.get("points") or []
        if coverage_areas.one_area([*route, *points]) is None or not all(
            coverage_areas.inside(*p) for p in points
        ):
            return None
        return points

    @field_validator("follow")
    @classmethod
    def followable(cls, encoded: str | None) -> str | None:
        # Only text that is no line at all is refused; a line that cannot be followed (too
        # long, too many points, partly outside the area) is planned through `points`
        # instead (`_follow_line`), as a route always was.
        if encoded is not None:
            try:
                routing.decode_polyline6(encoded)
            except (IndexError, ValueError, TypeError):
                raise ValueError("follow is not a line encoded at precision 6") from None
        return encoded


def span_m(points: list[list[float]]) -> float:
    """The sum of the straight-line distances between consecutive points."""
    return sum(haversine(Point(*a), Point(*b)) for a, b in zip(points, points[1:], strict=False))


def signed_in(request) -> bool:
    """Whether the request carries a current session of an account in standing.

    Reading the session here changes nothing about CSRF: the endpoint changes
    no state, and a cross-site page cannot send it `application/json` without a
    preflight, which is never granted. A forged or stale cookie is simply no
    session - Django finds no row for it, and `SessionEpochMiddleware` signs
    out a session issued under an old epoch - so it is treated as anonymous.
    """
    user = getattr(request, "user", None)
    return bool(user is not None and user.is_authenticated and getattr(user, "is_active", False))


class ConfirmLongOut(Schema):
    error: str
    code: Literal["confirm_long"]
    span_km: int


# How far from now a trip's time may be (`depart_at`, `at`): a time near the year 1 or 9999
# overflowed in the time zone's conversion and answered 500 (review api-5).
WHEN_RANGE = timedelta(days=366)


def near_now(value: datetime | None) -> datetime | None:
    """`value` where it is within WHEN_RANGE of now (a time without an offset is local time at the
    trip's start, `on_trip_clock`; this check alone reads it as Eastern); otherwise a refusal,
    which the API answers 400."""
    if value is None:
        return None
    at = value if value.tzinfo is not None else value.replace(tzinfo=ridetime.ZONE)
    try:
        if abs(at - timezone.now()) <= WHEN_RANGE:
            return value
    except OverflowError:
        pass
    raise ValueError("the time must be within a year of now")


def on_trip_clock(view):
    """A view whose body has the trip's `points` (or a loop's `start`), answered by the clock of
    its start: what "now" is (rush hour, the weekend, night), a time sent without an offset, and
    "today"."""

    @wraps(view)
    def answered(request, body, *args, **kwargs):
        points = body.points if hasattr(body, "points") else [body.start]
        with time_zones.for_trip(points):
            return view(request, body, *args, **kwargs)

    return answered


BusyCode = Literal[
    "long_ride_timed_out", "bikeshare_unavailable", "transit_unavailable", "long_queued"
]


class BusyOut(Schema):
    error: str
    code: BusyCode | None = Field(
        default=None,
        description=(
            "`long_ride_timed_out`: a long ride ran out of its time budget: show it, and do not"
            " resend it without the rider asking. `bikeshare_unavailable`: the operator's station"
            " list could not be had. `transit_unavailable`: a transit ride type's schedule (or"
            " its bikeshare station list) is not available. `long_queued`: a long trip waits its"
            " turn; resend after Retry-After."
        ),
    )


class LineString(Schema):
    type: Literal["LineString"]
    coordinates: list[list[float]]


class StressOut(Schema):
    model_config = ConfigDict(populate_by_name=True)

    tier_1: float = Field(alias="1")
    tier_2: float = Field(alias="2")
    tier_3: float = Field(alias="3")
    tier_4: float = Field(alias="4")
    tier_5: float = Field(alias="5", description="Legal but avoid.")
    unknown: float


class FacilityOut(Schema):
    """Metres on each of the owner's facility classes; they sum to the distance."""

    path: float = Field(description="Traffic-free: off-road paths, and roads closed to cars.")
    protected: float = Field(description="Protected lanes, on the roadway or beside it.")
    lane: float = Field(description="Painted lanes.")
    none: float = Field(description="Ordinary streets, sharrows included.")
    unknown: float


class StressSpanOut(Schema):
    """One coloured section of the route (OWNER-DECISIONS item 81: "Could we
    also get a color on the route for what LTS it is?"), in whole metres along
    the route's traced length, in route order. Sections of one class are
    merged, and a section under 10 m is folded into its neighbour; `stress_m`
    and `facility_m` stay the exact totals. A leg that could not be traced,
    and every section of a plan whose joins ran past the budget, is one
    section with tier and facility null."""

    from_m: int
    to_m: int
    tier: int | None = Field(description="1-4, or 5 (legal but avoid); null: unknown.")
    facility: Literal["path", "protected", "lane", "none"] | None = Field(
        description="The facility class; null: unknown."
    )
    unpaved: bool | None = Field(
        default=None,
        description=(
            "Whether the section's segments are unpaved (OWNER-DECISIONS 302: the route"
            " line draws it in the brown ramp); null: not known."
        ),
    )
    rough: bool | None = Field(
        default=None,
        description=(
            "On an unpaved section: whether its surface is natural or rough (dirt, grass, a"
            " rutted track; the route line draws it brown) or not (gravel, drawn grey); null:"
            " not known (drawn brown), and on every paved or unknown section."
        ),
    )
    rpm: int | None = Field(
        default=None,
        description=(
            "A Mass Ride's only (OWNER-DECISIONS 325-327, 387): the lowest carrying capacity "
            "along the section, in riders per minute on the flat at 6-8 mph, from the segment "
            "table's mass_usable_width_m. Sections of a Mass Ride end where the capacity changes "
            "band (under 60, 60-120, 120-200, 200 and up), and a stretch marked Avoid is one "
            "section with null. Null on every section of any other ride type, and of a Mass "
            "Ride on a table built before the column, which the map then draws by stress."
        ),
    )
    outside_dc: bool | None = Field(
        default=None,
        description=(
            "A Mass Ride's only (OWNER-DECISIONS 427): true on a section outside the District,"
            " where capacity figures are not given (`rpm` null); null elsewhere."
        ),
    )
    half: bool | None = Field(
        default=None,
        description=(
            "A half step (OWNER-DECISIONS 461a): true where the section is half a level above"
            " `tier`, drawn in the half step's own colour (2026-10-30); null on a whole level."
        ),
    )
    sidewalk: bool | None = Field(
        default=None,
        description=(
            "True where the section is a sidewalk or crosswalk ridden as one: the route line"
            " draws it as grey concrete with dashes, not in its level's colour (the owner,"
            " 2026-12-10); null elsewhere."
        ),
    )


class DialsOut(Schema):
    """The slider positions and ride time the route was planned with."""

    stress: int
    hills: int
    when: WhenName
    carrying: CarryingName | None
    assist: bool
    avoid_gravel: bool = False
    fewer_turns: bool = Field(default=False, description='Whether "Fewer turns" was on.')
    paved: bool = Field(default=False, description='Whether "All paved" was on.')
    avoid_ferries: bool = Field(default=False, description='Whether "Avoid ferries" was on.')
    atv_trails: bool = Field(
        default=False, description='Whether Mountain Bike\'s "ATV trails" was on.'
    )
    wait_weight: float = Field(
        default=1.0,
        description=(
            "How many seconds of riding a second stopped at a junction counted when routes were"
            " ranked: the ride type's own weight, or the request's `wait_weight` where higher."
        ),
    )
    sharp_turn_weight: float = Field(
        default=1.0,
        description=(
            "What a sharp turn's extra and the seconds turns lose braking counted when routes"
            " were ranked: the ride type's own, or the request's `sharp_turn_weight`."
        ),
    )
    turn_cost_s: float | None = Field(
        default=None, description="The request's `turn_cost_s`, or null for the ride type's own."
    )
    bend_weight: float = Field(default=0.0, description="The request's `bend_weight`.")
    trails_off: bool = False
    easy_mtb: bool = Field(
        default=False, description="Whether the ride was planned with Easy MTB trails on."
    )
    mtb_level: int | None = Field(
        default=None,
        description="The hardest trail level asked for, 0 for no MTB trails; null at the default.",
    )
    mtb_preferred: int | None = Field(
        default=None, description="The preferred trail level asked for; null at the default."
    )
    target_distance_m: int | None = Field(
        default=None,
        description="The rider's target distance the route was planned towards, if set.",
    )
    system_weight_kg: int | None = Field(
        default=None,
        description="The rider total system weight climbs were weighed with, if set.",
    )
    loop: bool = Field(default=False, description="Whether the route was planned as a loop.")
    out_and_back: bool = Field(
        default=False, description="Whether the loop was planned to come back the same way."
    )


class HillClimbOut(Schema):
    """A categorised climb the route rides uphill (FOLLOWUP-HILL-SEEK, OWNER-DECISIONS
    205), from the Climbs layer's file (`core.hillseek`)."""

    id: str = Field(description="The climb's id in the Climbs layer's file.")
    category: Literal["5", "4", "3", "2", "1", "HC"]
    length_m: int
    gain_m: int = Field(description="Net height gained, metres.")
    grade_pct: float = Field(description="Average grade, percent to a tenth.")
    from_m: int = Field(description="Where the route reaches its foot, metres along.")
    to_m: int = Field(description="Where the route reaches its summit, metres along.")
    unpaved: bool
    name: str | None = Field(description="The long trail carrying most of it, if any.")
    text: str = Field(
        description='In words, US units first: "Category 4 climb, 0.8 miles (1.3 km) at'
        ' 5.0%, 262 ft (80 m) gained".'
    )
    sought: bool = Field(description="Whether the hill seek asked the router for it.")


class HillClimbSeekOut(Schema):
    """What the hill seek did (`core.hillseek`, FOLLOWUP-HILL-SEEK, OWNER-DECISIONS 205)."""

    near: int = Field(description="Climbs inside the distance budget's corridor.")
    asked: int = Field(description="Router calls made for routes through them.")
    found: int = Field(description="Routes found, added to those compared.")
    limited: Literal["no_climbs", "time"] | None = Field(
        description=(
            "`no_climbs`: this host has no Climbs layer file, so only the router's own"
            " alternatives were compared; `time`: the seek's time ran out."
        )
    )
    dropped: dict[str, int] = Field(
        default_factory=dict,
        description=(
            "Routes asked for that the router had none for (`refused`), a count. The"
            " candidates passed over for their length or for doubling back are counted in"
            " `worth.dropped`."
        ),
    )
    road: Literal["found", "same", "refused", "time"] | None = Field(
        default=None,
        description=(
            "The plain road route between the same points (the plan's request at Road Bike's"
            " costing, through no climb; not counted in `asked` or `found`), one more"
            " candidate for the same worth rule: `found`, `same` (a route already compared),"
            " `refused` (the router had none) or `time`. Null where it was not asked."
        ),
    )
    alternates: dict | None = Field(
        default=None,
        description=(
            "A loop or a plan with stops: the router's alternatives asked for leg by leg (one"
            " call a leg sought, three legs at most, inside the seek's time): `asked` (router"
            " calls) and `found` (routes added to those compared, each the router's own route"
            " with that leg replaced). Null on a two-point plan, whose own request has them."
        ),
    )


class DirtSeekOut(Schema):
    """What the dirt seek did (`core.dirtseek`): Gravel looking for gravel, Mountain Bike
    for trail up to the rider's level, inside a distance budget. Null where it did not run
    (another ride type, stops, a round trip from one place, a long ride, a re-plan)."""

    kind: Literal["gravel", "trail"]
    ratio: float = Field(
        description="The distance budget: the most a route through the dirt may be, as a"
        " multiple of the direct route's length (our default, not measured)."
    )
    near: int = Field(description="Runs of gravel or trail inside the budget's corridor.")
    asked: int = Field(description="Router calls made for routes through them.")
    found: int = Field(description="Routes found inside the budget, added to those compared.")
    limited: Literal["no_table", "no_index", "time"] | None = Field(
        description=(
            "`no_table`: the segment table could not say; `no_index`: the live table has not"
            " the partial index the read needs (`segment_gravel_geom_idx` for Gravel,"
            " `segment_ride_geom_idx` for Mountain Bike), so nothing was read or asked;"
            " `time`: the seek's time ran out."
        )
    )
    dropped: dict[str, int] = Field(
        default_factory=dict,
        description=(
            "Why runs and routes fell out, each a count: `ridden` (runs not asked for: the"
            " router's own routes ride them, on the run's line within 15 m), `short` (runs not"
            " asked for: they add under 400 m of dirt), `not_worth`"
            " (runs not asked for: their dirt is not worth the distance they add, as the ride"
            " type's own choice counts it), `refused` (the router had no route through the"
            " run), `over_budget` (the route came back longer than the budget; one run is"
            " asked again cut back, twice at most), `retrace` (it doubles back on itself) and"
            " `missed` (the route rides under 400 m more of the run it was asked through than"
            " the router's own routes do)."
        ),
    )
    chosen: bool = Field(default=False, description="Whether the route kept is one it found.")
    why: Literal["unread", "not_better", "not_more", "busier"] | None = Field(
        default=None,
        description=(
            "Why the router's own route was kept over the routes found: `unread` (a trace or"
            " the time ran out), `not_better` (Mountain Bike's ranking), `not_more` (Gravel:"
            " none rides 400 m more unpaved and a metre more for each metre longer), `busier`"
            " (Gravel: the one with more gravel is busier). Null where one was chosen or none"
            " was found."
        ),
    )
    unpaved_m: float | None = Field(
        default=None, description="Gravel: the unpaved metres of the route kept."
    )
    own_unpaved_m: float | None = Field(
        default=None, description="Gravel: the unpaved metres of the router's own route."
    )
    routes: list[dict] | None = Field(
        default=None,
        description=(
            "Mountain Bike: each route the choice read, the router's own first, as its ranking"
            " read it: `own`, `kept`, `length_m`, `trail_m`, `singletrack_m`, `over_level_m`,"
            " `breach_m` (connecting road past the rule), `lts4_m` (the LTS 4 and Avoid of"
            " it: a route with over 50 m more than one clear of it, 50 m or less, ranks"
            " below, whatever its length), `ice_m` (its"
            " ice price in road metres, on a plan for ice), `ranked_m` (what the ranking"
            " compared after that: the weighted length, the breach at its price and the ice)"
            " and `decided_by`, what ranked it against the best route before it: `level`,"
            " `lts4` (one of the two is clear of LTS 4 and Avoid) or `price` (`ranked_m`);"
            " null on the first. `lts4_m` is as ridden: where the start's pass rule walks the"
            " rider past the route's beginning the row says `start_cut_m` and `whole_lts4_m`"
            " (the walked start's with it)."
        ),
    )


class HillsSeekOut(Schema):
    """Present when the hills slider was past its detent on Mountain Goat, the one ride
    type where that seeks climbs (FOLLOWUP-HILLS-TOLERATE, OWNER-DECISIONS 242)."""

    candidates: int = Field(description="Routes compared, the direct one included.")
    chosen: int = Field(description="Which was kept; 0 is the direct route.")
    extra_climb_m: float
    extra_distance_m: float
    limited: Literal["two_points", "loop", "long_ride", "timed_out", "calm_first"] | None = Field(
        description=(
            "Why no alternatives were compared, if none were. `calm_first`: at the top of"
            " the stress slider, where seeking hills keeps the stress order and the target"
            " and only prefers climbing between equally calm routes (OWNER-DECISIONS 298(3))."
        )
    )
    climbs: list[HillClimbOut] = Field(
        default_factory=list,
        description="The categorised climbs the kept route rides uphill, in order (205).",
    )
    climb_seek: HillClimbSeekOut | None = Field(
        default=None,
        description=(
            "The hill seek: routes through the climbs near the line, compared with the"
            " router's own (205); null where it did not run."
        ),
    )
    worth: dict | None = Field(
        default=None,
        description=(
            "The candidate whose climbing came nearest to earning its extra riding (or earned"
            " most): `climb_m`, its credited climbing over the direct route's (sustained climbs"
            " in full, shorter rises of 2% or more over 150 m at half; `sustained_m` is the"
            " sustained part), `extra_m`, the extra riding charged (length, turns, waits, busy"
            " road; `parts` gives each in metres of riding: `length_m`, `turns_m`, `busy_m`,"
            " `wait_m`, `ice_m`; `busy_m` is the plan's exposure, LTS 3 once, LTS 4 twice and a"
            " half step such as LTS 2.5 at the midpoint of its two levels), `needs_m`, the"
            " climbing that extra riding must earn (0.015 of it), and `why` the direct"
            " route was kept: `no_candidate`, `no_climb`, `not_worth` or `unread`; null where a"
            " candidate was worth it. `dropped` counts the candidates passed over before"
            " that: `over_budget` (longer than the distance budget) and `retrace` (doubles"
            " back on itself), where there are any. `road`: true where the route kept is the"
            " seek's plain road route. `approach`: where a candidate was worth most, the LTS 4"
            " and Avoid metres it adds over the direct route (`lts4_m`) and whether it gave"
            " way for them to a calm candidate that climbs at least 0.8 times as much"
            " (`gave_way`; from 50 m). `forfeited`: each candidate that added 50 m or more of"
            " LTS 4 and Avoid and so was weighed by its sustained climbing alone: the road"
            " added (`lts4_m`), the roller credit taken off (`roller_m`) and what it was"
            " worth after (`net_m`; 0 or less: not chosen)."
            " `lts4_m` in `approach` and `forfeited` counts half of each LTS 3.5 metre, as"
            " the LTS 4 hold does: `rated_m` (LTS 4, 4.5 and Avoid added) and `half35_m` (half"
            " of the LTS 3.5 added) are its two parts. `parts.busy_by`: the busy charge by"
            " level (`lts15`, `lts2`, `lts25`, `lts3`, `lts35`, `lts4`, `lts45`, `avoid`), each"
            " the level's metres more than the direct route's times its weight."
            " Null where the climb search did not choose."
        ),
    )


class StressAdjustmentOut(Schema):
    """A curated stress adjustment the route rides over (the owner, 2026-09-27:
    "Only provide the warnings if the route goes over the road"). The why is
    present only for a public adjustment whose words the owner approved."""

    adjustment_id: str = Field(description="Stable across rebuilds; one per stretch.")
    tier: int = Field(description="The tier the route rode the stretch at.")
    adjusted: Literal[True]
    length_m: float
    direction: Literal["up", "down", "same"] | None = None
    category: (
        Literal[
            "speed",
            "road_conditions",
            "driver_behaviour",
            "intersection",
            "sightlines",
            "better_among_alternatives",
            "other",
        ]
        | None
    ) = None
    public_note: str | None = None
    display: Literal["route_only", "map"] | None = None


class HillsAvoidOut(Schema):
    """Present when the hills slider was below its detent: the router's alternatives
    weighed with each climb at its real time plus a steepness penalty past the LT1 grade
    the slider sets (`routemaker.hill_cost`), and brake-riding descents."""

    candidates: int = Field(description="Routes compared, the router's own included.")
    chosen: int = Field(description="Which was kept; 0 is the router's own route.")
    weight: float = Field(description="How much the brake-riding descent cost counted: -hills/100.")
    brake_grade: float | None = Field(
        description="The ride type's grade past which a descent costs; null: never."
    )
    grade_cost_s: float = Field(
        description=(
            "The kept route's climbing and descent cost, in the router's cost seconds, over its"
            " cost with the router's own climbing charge taken off (`routing.hill_s`)."
        )
    )
    direct_grade_cost_s: float = Field(description="The same for the router's own route.")
    group_price_s: float | None = Field(
        default=None,
        description=(
            "Where `priced` is `group`: the first part of `grade_cost_s`, the group's price"
            " for the kept route's grades (its climbing by the flow model, its steep grades"
            " either way, its ice), in the router's cost seconds; else null."
        ),
    )
    router_climb_s: float | None = Field(
        default=None,
        description=(
            "Where `priced` is `group`: the second part, the router's own climbing charge,"
            " which `grade_cost_s` takes off `group_price_s`, so `grade_cost_s` is negative"
            " where the router charged the climb more than the group pays; else null."
        ),
    )
    priced: Literal["rider", "group"] = Field(
        default="rider",
        description=(
            "Whose climbing the two costs are: one `rider`'s, or on a Mass Ride chosen by"
            " capacity the `group`'s by its flow model for the ride size (the price that"
            " choice used; the router's own climbing charge taken off)."
        ),
    )
    extra_distance_m: float
    limited: Literal["two_points", "loop", "long_ride", "timed_out"] | None = Field(
        description="Why no alternatives were compared, if none were."
    )
    kept_middle: bool = Field(
        description=(
            "The route is the hills slider's middle one, because the hill-avoiding route "
            "was busier (the owner: traffic wins)."
        )
    )


class HillsTolerateOut(Schema):
    """Present when the hills slider was past its detent on a ride type where that means
    "fine with hills" (every one but Mountain Goat; FOLLOWUP-HILLS-TOLERATE, OWNER-DECISIONS
    242): the router's routes compared with each climb at its real time and a steepness
    penalty only past the LT1 grade the slider sets, 8% to 15% (`routemaker.hill_cost`)."""

    candidates: int = Field(description="Routes compared, the router's own included.")
    chosen: int = Field(description="Which was kept; 0 is the router's own route.")
    weight: float = Field(description="The slider's position over 100.")
    discount_s: float = Field(
        description=(
            "The steepness penalty the detent would charge the kept route and this position"
            " does not, in the router's cost seconds; 0 at the top of the stress slider"
            " (`calm_first`)."
        )
    )
    extra_climb_m: float = Field(description="The kept route's climb over the router's own.")
    extra_distance_m: float
    limited: Literal["two_points", "loop", "long_ride", "timed_out", "calm_first"] | None = Field(
        description=(
            "Why no alternatives were compared, if none were. `calm_first`: at the top of"
            " the stress slider, where the stress order decides and its distance level"
            " already counts no climbing."
        )
    )


class RatedMoveOut(Schema):
    """One movement at a rated junction, as the raters read it."""

    move: Literal["cross", "left", "along"]
    level: float = Field(description="Its stress level, 1 to 5 in half steps.")
    wait_s: int | None = Field(
        default=None, description="The seconds the raters expect it to take; null if not given."
    )


class RatedJunctionOut(Schema):
    """The raters' reading of a junction (the junction run of 2026-11-19), where it set the
    junction's cost on this route."""

    move: Literal["cross", "left", "along"] = Field(
        description="The movement the route makes there."
    )
    level: float = Field(description="That movement's level: the marker's colour.")
    estimated: bool = Field(
        default=False, description="Our trained model gave the levels, not the raters."
    )
    moves: list[RatedMoveOut] = Field(
        description="Every movement that can be made there, for the junction's panel."
    )


class IntersectionOut(Schema):
    """One stressful junction of the route (OWNER-DECISIONS item 172: "put
    markers on intersections in a route, such as an orange marker for higher
    stress intersections and a red one for very high stress intersections.
    That way people know where to watch out or reroute."). Only flagged ones
    are here: a neighbourhood stop sign is never flagged, and a junction below
    the thresholds (`routemaker.intersections.ORANGE_MIN_FT`, `RED_MIN_FT`) is
    not either. On a Mass Ride the colour is the crossed road's tier (item
    138), orange for LTS 3 and red for LTS 4 or Avoid."""

    m: int = Field(description="Metres along the route's traced length.")
    lon: float
    lat: float
    severity: Literal["orange", "red"]
    reason: str = Field(
        description='What a click shows, US units first: "Left turn across a 4-lane 35 mph '
        '(56 km/h) road, no signal".'
    )
    crossed_tier: int | None = Field(
        description=(
            "The crossed road's LTS on the map, 1-5; null if unknown. Below 3 only where"
            " the junction read the road by its traffic, not its bike lane."
        )
    )
    crossed_half: bool = Field(
        default=False, description="The road is a half step above `crossed_tier` (2.5, 3.5, 4.5)."
    )
    movement: Literal["left", "straight", "right"]
    control: Literal["signal", "stop", "cross_stop", "all_stop", "none"]
    kind: str
    cost_ft: int = Field(description="The model's cost, in feet of equivalent quiet riding.")
    calm_mi: float | None = Field(
        default=None,
        description="The same cost in calm miles, 2 places (467); `calm_km` is the metric.",
    )
    calm_km: float | None = None
    time_band: Literal["weekday_rush", "weekend", "night"] | None = Field(
        default=None,
        description=(
            "The ride time that changed this junction's cost (468a, 469c-469e): more at"
            " weekday rush hours, less at the weekend or at night; null where the hour"
            " changed nothing (off-peak, a cap that holds at any hour, a rated junction)."
            " The planner says it in words."
        ),
    )
    rated: RatedJunctionOut | None = Field(
        default=None,
        description=(
            "The raters' reading, where it set this junction's cost (marked from level 3"
            " up); null where the model priced it."
        ),
    )
    group: int | None = Field(
        default=None,
        description=(
            "Mass Ride only: the number, from 1, of the group of signalized crossings this "
            "junction is one of (`intersection_groups`); null if it is in none. Every "
            "junction stays in the list and on the map."
        ),
    )


class JunctionDebugOut(Schema):
    """One junction event of the route, for the debug list (`debug_junctions`)."""

    m: int
    lon: float
    lat: float
    kind: str
    movement: Literal["left", "straight", "right"]
    control: Literal["signal", "stop", "cross_stop", "all_stop", "none"]
    crossed_tier: int | None
    crossed_half: bool = Field(
        default=False, description="The road is a half step above `crossed_tier` (2.5, 3.5, 4.5)."
    )
    cost_ft: int
    calm_mi: float
    calm_km: float
    text: str = Field(description='"0.55 calm mi (0.88 calm km)".')
    severity: Literal["orange", "red"] | None
    flagged: bool
    time_factor: float = Field(description="The ride-time factor applied (468a, 469c-469e).")
    assumed_speed: bool = Field(
        description=(
            "The cost read a speed the map does not give: the jurisdiction's statutory"
            " default (469), or 45 mph for an LTS 4 or Avoid road on an older table."
        )
    )
    reason: str


class IntersectionGroupOut(Schema):
    """A Mass Ride's run of signalized crossings, each within a quarter mile of the one
    before (OWNER-DECISIONS 233, 234), as the junction list shows it: one row that
    opens onto its members. Additive: absent from an older API, and null off a Mass
    Ride."""

    group: int = Field(description="Its number, from 1, as `intersections[].group`.")
    from_m: int = Field(description="Metres along the route to its first crossing.")
    to_m: int = Field(description="... to its last.")
    count: int = Field(description="How many crossings, at least 2.")
    lts4: int = Field(description="How many of the crossed roads are LTS 4 or Avoid.")
    streets: list[str] = Field(description="The first three streets crossed, as mapped.")
    more: int = Field(description="How many more streets than `streets` has.")
    severity: Literal["orange", "red"] = Field(description="Its worst member's.")
    members: list[int] = Field(description="Positions in `intersections` of its crossings.")
    text: str = Field(
        description='One phrase, US units first: "1.0 to 1.6 mi (1.6 to 2.6 km): 6 crossings '
        "with traffic signals (17th Street Northwest, 15th Street Northwest, 14th Street "
        'Northwest and 3 more), 2 of them heavy-traffic roads (LTS 4)". No severity: the row '
        "shows that. Never spans a stop (OWNER-DECISIONS 247)."
    )


class SeekOut(Schema):
    """What the trail seek did (`core.trailseek`, OWNER-DECISIONS 194): how many
    corridors of trail and protected lane it found beside the route, how many
    proposals through them it asked the router for, whether one was kept, and why it
    stopped short (`points`, `span`, `time`, `table`; null when it ran to its
    end). `tried` has one row for each route asked for: the corridors it went
    through, the exposure (weighted metres of LTS 3 and worse) the corridors
    replaced and the detour they added as the seek estimated them, the route's
    length and exposure, and `outcome`: `taken`, `not_better`, `busier`,
    `more_lts4` (more LTS 4 and Avoid metres than the router's first route, on
    Trailmaxxing and Cargo with passengers: OWNER-DECISIONS 250), `doubles_back`
    (it rides out along a way and back again, more than 164 ft (50 m) beyond what the
    route it would replace does), `too_long`, `unread` or `no_route`."""

    corridors: int
    asked: int
    routes: int | None = Field(
        default=None,
        description=(
            "How many routes the router was asked for: `asked` counts the proposals,"
            " and a proposal asked again without the search's exclusions is two routes."
        ),
    )
    taken: bool
    limited: str | None = None
    whole_trip: str | None = Field(
        default=None,
        description=(
            "On a plan with stops whose legs were spliced: `taken`, `busier` (past the"
            " whole trip's Traffic-wins allowance), `more_lts4` (more LTS 4 than the"
            " router's first route, OWNER-DECISIONS 250), `too_long`, `not_worth`, `overlap`"
            " or `unread`; null where nothing was"
            " spliced. Shown even where `limited` names an earlier stop, such as `time`."
        ),
    )
    tried: list[dict] = Field(default_factory=list)
    legs: int | None = Field(
        default=None,
        description=(
            "How many legs (stretches between consecutive locations) the seek ran over"
            " (OWNER-DECISIONS 203); each `tried` row names its `leg`."
        ),
    )


class LongSearchOut(Schema):
    """A trip past the calm search's working span, planned leg by leg
    (OWNER-DECISIONS 256): how many legs it was cut into, how many were searched
    and how many the time did not reach, the legs in each of the plan's own legs,
    and what was answered (`legs`, or the router's own `router` route where the
    legs were no calmer)."""

    legs: int
    searched: int
    skipped: int
    stops: list[int]
    answered: str | None = None
    retraced: bool = Field(
        default=False,
        description=(
            "True where the legs put together rode back over their own way across a cut more"
            " than the router's own route does (a U-turn at no stop), so the router's own route"
            " was answered."
        ),
    )
    per_leg: list[dict] = Field(
        default_factory=list,
        description=(
            "Each leg, in route order: its length, its LTS 4 and LTS 3 metres before and after,"
            " whether it was searched, the longest it was allowed, and why its search stopped."
        ),
    )


class AlternatesOut(Schema):
    """The router's own alternative routes the calm search ranked with its own
    (OWNER-DECISIONS 435, docs/DEVELOPMENT.md, "The router's own alternatives")."""

    given: int = Field(
        description="Routes the router gave other than the one the search started from."
    )
    ranked: int = Field(
        description=(
            "Of those, the ones read and ranked: not busier than the router's first route"
            " (or much faster for a little more LTS 3, `refine.much_faster`),"
            " within the LTS 4 hold and the ceiling, their junctions read."
        )
    )
    taken: bool = Field(description="Whether one ranked first and the search started from it.")
    limited: str | None = Field(
        default=None,
        description="`time`: the ask for them or a reading ran out of its time; null otherwise.",
    )
    refused: list[dict] | None = Field(
        default=None,
        description=(
            "On a plan with snow priced, each alternative ranked and not taken: `why`"
            " (`snow_dirt`: it adds unpaved way under snow that its calm does not pay for;"
            " `ice_price`: at the top of the stress slider, the ice and snow it adds,"
            " charged one for one, is more than the stress it saves; `score`: the ranking's"
            " own, with what it weighed under `score`: `kept_s`, `candidate_s`, `snow_waived_s`,"
            " at the top of the slider `calmer`, and `worth` (null, `busier_both` or"
            " `not_worth`, with `saved_m`, `added_m` and `ratio`)) and both routes' snow"
            " figures (`kept`, `candidate`). Null where none was."
        ),
    )


class CalmSearchOut(Schema):
    """What the search over the router's routes did (`core.refine`): the calm
    detour at the top of the stress slider and the avoidance of the worst
    crossings. `limited` says why it stopped short, or why it did not run:
    `time`, `no_route` (every way out was excluded), `untraceable`,
    `excludes` (the router's limit on exclusions was reached),
    `ceiling` (the routes the next round found were all past `ceiling_m`: a calmer,
    longer route may exist, and the route answered may well be within the target),
    `target_distance` (no route within the target distance was found: the least
    stressful one found is answered, `no_fit` true),
    `not_worth` (a spliced route's extra miles did not buy enough stress),
    `split` (a long trip could not be cut into legs), `span`,
    `long_ride`, `points`, `seeking`, `mass_ride`; null when it ran to its
    end. The planner says `time`, `untraceable`, `span`, `long_ride` and
    `seeking` to the rider in plain words where the rider asked for the calm
    detour (frontend/src/lib/summary.ts, `calmSearchNote`)."""

    rate: float = Field(description="Metres of detour accepted per metre of LTS 3 avoided.")
    rounds: int
    excluded: int
    limited: str | None
    original_m: float | None = None
    extra_distance_m: float | None = None
    exposure_before_m: float | None = None
    exposure_after_m: float | None = None
    seek: SeekOut | None = None
    alternates: AlternatesOut | None = Field(
        default=None,
        description=(
            "The router's own alternatives ranked with the search's routes (OWNER-DECISIONS"
            " 435); null where none were asked for (no calm search, stops, a loop, a long"
            " calm plan, or no time)."
        ),
    )
    later: str | None = Field(
        default=None,
        description=(
            "Where the search ran out of time (`limited` `time`) or did not run on a trip this"
            " long (`span`, `long_ride`), and on any trip past about 30 km; never on a loop, and"
            " only where the plan asked for it"
            " (header `X-Calmer-Later: 1`, Go's full plan, or `typed` where no point is the"
            " rider's location): the token of a later look for a"
            " calmer route, run at the lowest priority with a longer budget"
            " (GET /api/route/calmer/{token}; core.calmer_later). Null otherwise."
        ),
    )
    ice_rounds_taken: list[dict] | None = Field(
        default=None,
        description=(
            "On a plan for ice, what each ice round that took a way round traded: the"
            " route it left (`was`) and the one it took (`took`), in the snow rounds'"
            " figures. Null where none took one."
        ),
    )
    target_distance_m: float | None = Field(
        default=None,
        description=(
            "At the top of the stress slider (OWNER-DECISIONS 271): the rider's target distance,"
            " in metres; null where they set none."
        ),
    )
    target_distance_set: bool | None = Field(
        default=None, description="Whether the rider set `target_distance_m`."
    )
    ceiling_m: float | None = Field(
        default=None,
        description=(
            "The longest the search would go, in metres: 1.25 times the target distance (1.6"
            " times on Trailmaxxing: Stephen, 2026-12-11, its ceiling is from the target), or"
            " with no target 1.6 times the router's own route (OWNER-DECISIONS 268, 271)."
        ),
    )
    fits: bool | None = Field(
        default=None,
        description=(
            "Whether the route is within `target_distance_m` (null with no target). False"
            " where the extra miles bought enough stress, or where no route that short was"
            " found (`no_fit` is then true)."
        ),
    )
    no_fit: bool | None = Field(
        default=None,
        description=(
            "True only where no route within `target_distance_m` was found: the least"
            " stressful route found is answered, flagged by `over_target_m`, and `limited` is"
            " `target_distance` (OWNER-DECISIONS 267, 298(2); within the ceiling where one"
            " was, else the least stressful of all found). False where one was found; null"
            " with no target."
        ),
    )
    over_target_m: float | None = Field(
        default=None,
        description=(
            "How far past the target distance the route is, in metres (0 within it; null"
            " with no target). The planner always says it, miles first (OWNER-DECISIONS 271)."
        ),
    )
    fitted_at: int | None = Field(
        default=None,
        description=(
            "Where the router's own route was past the target distance, the traffic position"
            " (0-100) of the first route that fits it: a busier route than the ride type's own."
            " With no target, below the top of the slider, the same where the router's own"
            " route was more than a mile past the most direct route (the direct guard) and a"
            " busier position's route was kept because the longer one was not worth its miles."
        ),
    )
    direct_guard: dict | None = Field(
        default=None,
        description=(
            "What the direct guard weighed, where the router's own route was more than a mile"
            " past the most direct one below the top of the slider (`routing._worth_first`):"
            " `ratio` (metres a route may add per metre of LTS 3 saved: 1 at Everyday's start and"
            " below, 2 at 80), `kept_at` (the traffic position kept; null: the ride type's own),"
            " `routes` (shortest first: `at`, `length_m`, `lts3_m`, `lts4_m`, `top_m`, `second_m`"
            " (LTS 3 with the orange junctions' cost: what decides between equal top figures;"
            " in `top_m` a metre of LTS 4.5 or Avoid counts as 1.4 of LTS 4),"
            " `charged_m` (the distance the worth rule charges), `reds`,"
            " `longest_lts3_run_m`, `longest_lts4_run_m`, `longest_lts4_run_on` (that run's"
            " metres by kind of way, and its street), `run_weight_m` (the LTS 3 part of it"
            " only above Everyday's position on the slider), on a plan for ice `ice_m`,"
            " `snow_m`, `snow_path_m` and `very_steep_m` (its ice price and what of it is"
            " snow or steep descent), and `verdict`:"
            " `shortest`, `kept`, `not_calmer`, `not_worth`, `steeper`, `unread` or"
            " `off_sidewalk`), and the answered route's longest unbroken runs of LTS 3 or"
            " worse and of LTS 4 or worse (`busy_run_m`, `lts4_run_m`), which the planner says"
            " where a busier position was kept and a run is past a mile or a quarter mile."
            " A sidewalk and a footway beside a road are in no run. `middle`:"
            " what came of the route between (`kept`, `weighed`, or `none` with `middle_why`:"
            " `offroad`, `rung_kept` (a shorter route was kept), `off`, `no_gap`, `no_run`,"
            " `no_points`, `time`, `refused`, `router` or `not_shorter`), and `middle_gap_m`,"
            " the gap read between the own route and the nearest shorter one (asked from half"
            " a mile)."
        ),
    )
    long: LongSearchOut | None = None
    lts4_m_before: float | None = None
    lts4_m_after: float | None = None
    lts3_m_before: float | None = None
    lts3_m_after: float | None = None
    lts4_before_m: float | None = Field(
        default=None,
        description=(
            "Rides with the LTS 4 hold only (OWNER-DECISIONS 250): metres of LTS 4 and"
            " Avoid on the router's own route, which the search exceeds only to take off a red"
            " junction or LTS 4.5: the rated"
            " metres, not hill-weighted (OWNER-DECISIONS 409, `refine.rated_lts4_m`)."
        ),
    )
    lts4_after_m: float | None = Field(
        default=None, description="... and on the route the search kept."
    )
    reds_before: int | None = Field(
        default=None,
        description=(
            "Red (very high stress) junctions on the route the search started from, as the map"
            " draws them: with `reds_after`, how many crossings a longer route was bought by."
            " Null where the search did not read junctions (a long calm plan)."
        ),
    )
    reds_after: int | None = Field(
        default=None, description="... and on the route the search kept."
    )


class DetourOut(Schema):
    """How much longer the route is than the most direct legal one
    (`routemaker.detour`; OWNER-DECISIONS item 164: "just warn people"). `level`
    is null within the allowance of the larger of 1.25 times or 0.33 mi, then
    `note` up to 1.5 times, `warning` above, `strong` above 2 times. `basis` is
    what it was compared with: `direct_route`, or `straight_line` where the
    direct route could not be had (then only a route twice as long and 3 km more
    says `warning`)."""

    basis: Literal["direct_route", "straight_line"]
    reference_m: float
    ratio: float | None
    extra_m: float
    level: Literal["note", "warning", "strong"] | None
    avoided_m: float | None = Field(
        default=None, description="Metres of LTS 3 and worse the detour avoids, where known."
    )


class DescriptionShapeOut(Schema):
    """The ways at an unusual junction, in degrees from straight ahead as the rider
    arrives, clockwise positive, -180 to 180."""

    out: int = Field(description="The way the route takes.")
    others: list[int] = Field(description="Every other way, drawn dashed.")
    main: Literal["before", "after"] | None = Field(
        default=None,
        description=(
            "On a turn onto a service road beside a main road: the main road lies across the"
            " way in (crossed just before, as for a left) or across the way ahead (a right"
            " short of it)."
        ),
    )
    ring: Literal["right", "left"] | None = Field(
        default=None,
        description=(
            "On the way off a circle: drawn as a ring, entered bearing right (round it"
            " anticlockwise) or left; `others` are then the exits passed."
        ),
    )


class DescriptionExitOut(Schema):
    """The way off a circle (`describe.circle_exit`)."""

    number: int = Field(description="The exit taken, counting the streets off the ring passed.")
    circle: str | None = Field(description="The circle's name; null where it has none.")


class DescriptionTurnOut(Schema):
    """How the rider comes into a described stretch, or what a junction entry
    is: the movement, the street turned onto, who has the right of way where
    the junction model read the junction, and its severity where it flagged it."""

    movement: Literal["left", "straight", "right", "bear_left", "bear_right", "uturn"] | None = (
        Field(
            description="Null where the router gave no headings and no junction event did. "
            '"uturn": back the way the route came, on the same way (a dead end).'
        )
    )
    onto: str | None = Field(description="The street turned onto; null on a junction entry.")
    control: Literal["signal", "stop", "cross_stop", "all_stop", "none"] | None = Field(
        description="Null where the junction model did not read the junction."
    )
    severity: Literal["orange", "red"] | None = Field(
        description='"Higher stress" (orange) or "Very high stress" (red), where flagged.'
    )
    rated_level: float | None = Field(
        default=None,
        description=(
            "The raters' level for the movement made there, where a rating priced the"
            " flagged junction (3 or more); absent where the model priced it."
        ),
    )
    stay: bool | None = Field(
        default=None,
        description='A fork along one way: "Bear right to stay on ..."; absent elsewhere.',
    )
    shape: DescriptionShapeOut | None = Field(
        default=None,
        description=(
            "An unusual junction's shape, which the ride card draws in place of its plain"
            " arrow (`describe.junction_shape`); absent at a plain crossroads or T."
        ),
    )
    exit: DescriptionExitOut | None = Field(
        default=None,
        description='Off a circle: "Take the 3rd exit onto ... at Dupont Circle Northwest".',
    )
    toward: str | None = Field(
        default=None,
        description=(
            "On a turn onto an unnamed path that leads to a named one (`describe._toward`):"
            ' that one\'s name, said with the path ("Right onto the path to Rock Creek Trail");'
            " `onto` stays the path's own. Null elsewhere."
        ),
    )
    cross: str | None = Field(
        default=None,
        description=(
            "A short path across a road between two turns (`describe._crossing`): the road,"
            ' said in place of the turn ("Cross Redland Road"), or "the road" where it has no'
            " name; absent elsewhere. Ride draws it across the road."
        ),
    )
    across: str | None = Field(
        default=None,
        description=(
            'A turn just past a road crossed straight over: the road, said first ("Cross'
            ' Saint Paul Street, then right onto ..."); absent elsewhere.'
        ),
    )
    across_from: Literal["left", "right"] | None = Field(
        default=None,
        description=(
            "With `across`: the turn the route makes off a way alongside that road to cross it"
            ' (`describe._far_side_turns`; "Left across road then right"), so Ride draws the'
            " road alongside; absent where it goes straight over."
        ),
    )
    over: str | None = Field(
        default=None,
        description=(
            "A turn off a path beside a road that takes the route over that road (off a"
            " two-way track on the left side, right across the street it runs beside): the"
            " road, not said (the turn is said plainly); Ride draws the road alongside and the"
            " turn over it. Absent elsewhere."
        ),
    )


class DescriptionCrossingOut(Schema):
    """One crossing of a group, as a sub-entry of the full description
    (OWNER-DECISIONS 248: "a group lists its crossings with their mile markers")."""

    from_m: int = Field(description="Metres along the route, scaled as the entries are.")
    from_mi: float
    street: str | None = Field(description="The crossed street, as mapped; null if unnamed.")
    severity: Literal["orange", "red"] | None = None
    crossed_tier: int | None = None
    crossed_half: bool = Field(
        default=False, description="The road is a half step above `crossed_tier` (2.5, 3.5, 4.5)."
    )
    text: str = Field(
        description='One sentence: "At 1.1 mi (1.8 km): Cross 17th Street Northwest (LTS 4) '
        'at a signal (Very high stress junction)."'
    )


class DescriptionGroupOut(Schema):
    number: int = Field(description="As `intersections[].group`.")
    count: int
    lts4: int = Field(description="How many of the crossed roads are LTS 4 or Avoid.")
    streets: list[str] = Field(description="The first three streets crossed, as mapped.")
    more: int
    crossings: list[DescriptionCrossingOut] | None = Field(
        default=None,
        description=(
            "Every crossing of the group, in route order, in the full description "
            "(OWNER-DECISIONS 248); null in the overview, which keeps one line per group."
        ),
    )


class DescriptionRoadCrossingOut(Schema):
    """A busy road a stretch on a path crosses straight over (the owner, 2026-11-03: "when
    the trail crosses the road ... announce that"), for Ride's "Cross Layhill Road" cue."""

    at_m: int = Field(description="Metres along the route, scaled as the entries are.")
    road: str = Field(description='The road as mapped, or "the road" where it has no name.')


class DescriptionEntryOut(Schema):
    """One entry of the route's description (`routemaker.describe`; OWNER-DECISIONS
    220: blind cyclists, many riding as tandem stokers, need the route in words).
    Stretches, one street at one stress tier and facility, run end to end from 0;
    a `junction` is a flagged junction that is not a turn, at a point, and a
    `via` is where a via point is reached (`Stop 1`, as the points list calls it);
    a `walk` is a short stretch to walk the bicycle over (a kept
    `bicycle=dismount` connector; OWNER-DECISIONS 291(5)); an `avoid` is an
    Avoid-rated junction ahead (307), at a point, its `severity` "avoid"; a
    `workzone` is a live work zone the route runs along (FOLLOWUP-WORKZONES, 341-349),
    its `severity` "red" for a closure and "orange" for a zone with a penalty, or, at
    0 with no severity, the work-zone disclaimer or the feeds that could not be read;
    a `climb` is a categorised climb the route rides uphill where the hill seek ran
    (FOLLOWUP-HILL-SEEK, 205), from its foot to its summit; a `hazard` is a known road
    hazard the route rides (v0.10.0: cobblestones, rails in the road; a trail shared with ATVs
    and dirt bikes, 2026-12-24; `core.route_hazards`).
    Distances are along the route, scaled to `distance_m`. `text` is one plain
    sentence, US units first with the metric once, for reading aloud; the other
    fields are the same facts for a client that words them itself. Additive:
    older clients ignore it, and it is null where it could not be built."""

    kind: Literal["stretch", "junction", "via", "walk", "avoid", "workzone", "climb", "hazard"]
    from_m: int
    to_m: int
    from_mi: float
    to_mi: float
    street: str | None = Field(
        description="The street, an unnamed bike lane's name from the street beside it (\"9th"
        ' Street Northwest protected bike lane"), or "path" or "unnamed road"; null on a `via`'
        " and where a junction's road has no name."
    )
    tier: int | None = Field(description="1-5 on a stretch; null: not rated, or not a stretch.")
    facility: Literal["path", "protected", "lane", "none"] | None = Field(
        description=(
            'The bike facility: "none" where the map says the way has none, null where it'
            ' is not known (round-2 audit D28: Ride\'s "Bike lane ends" fires on "none" only).'
        )
    )
    oneway: bool | None = Field(
        default=None,
        description=(
            "On a stretch: whether its road is one-way where it ends; null where the map"
            " does not say (round-2 audit D26: Ride warns of a destination across a known"
            " two-way road only)."
        ),
    )
    turn: DescriptionTurnOut | None = Field(
        description="How the stretch is entered, where it begins at a change of street."
    )
    severity: Literal["orange", "red", "avoid"] | None = None
    via: int | None = Field(default=None, description="On a `via`: its number, from 1.")
    group: DescriptionGroupOut | None = Field(
        default=None,
        description=(
            "On a Mass Ride's entry for a group of signalized crossings "
            "(OWNER-DECISIONS 233, 234): what it says, as fields."
        ),
    )
    surface: Literal["unpaved", "partly unpaved"] | None = Field(
        default=None,
        description=(
            "On a stretch: unpaved where at least half of it is, partly unpaved where "
            "at least 0.1 mi is (OWNER-DECISIONS 280); null: paved or not known."
        ),
    )
    bridge_m: int | None = Field(
        default=None,
        description=(
            "On a stretch: its metres on bridges (OSM `bridge=*`), where at least 10 m are;"
            " null elsewhere. A short unnamed path over a creek is then a bridge, not a drop."
        ),
    )
    sidewalk_m: int | None = Field(
        default=None,
        description=(
            "On a stretch: its metres on sidewalks (an unnamed one beside a minor street is"
            ' called "path"); null where none are.'
        ),
    )
    crossing_stubs: int | None = Field(
        default=None,
        description=(
            "On a stretch of a side path: how many crosswalk stubs (the few metres drawn"
            " where it crosses a driveway or a side street) are said with it and not as"
            " entries of their own; null where none are. `stress_spans` keeps each at its"
            " own level, and `sidepath_crossings` counts and prices the crossings."
        ),
    )
    surface_unmapped_m: int | None = Field(
        default=None,
        description=(
            "On a Road Bike stretch: its metres of service road, driveway or track of 320 m or"
            ' more whose surface the map does not know (`text` then says "surface not mapped");'
            " null elsewhere."
        ),
    )
    natural_trail_m: int | None = Field(
        default=None,
        description=(
            "On a stretch, not on Mountain Bike: its metres on a mountain-bike trail (rated or"
            " unrated; `trail_levels`), where half of it or 0.1 mi is (with half or"
            ' more, `text` says "natural-surface trail" in place of "unpaved"); null elsewhere.'
        ),
    )
    blaze: str | None = Field(
        default=None,
        description=(
            "On a stretch whose `street` is a trail OpenStreetMap records a blaze for: its"
            ' color ("red"; `segment.trail_blaze`, `core.trail_blazes`), shown beside the'
            " name; null elsewhere, where its pieces record two, or before the rebuild."
        ),
    )
    text: str
    citation: str | None = Field(
        default=None,
        description=(
            'On a "workzone": its source and until when ("Source: DDOT permits, until'
            ' Nov 14."), shown in small text under `text` and never read out (v0.8.2);'
            " null elsewhere."
        ),
    )
    text_lanes_hidden: str | None = Field(
        default=None,
        description=(
            "On a stretch: `text` with painted lanes on LTS 4 and Avoid not called bike "
            'lanes, for the client switch "Show bike lanes on high-stress roads" '
            "(OWNER-DECISIONS 275); null where that is `text`."
        ),
    )
    kinds: list[Literal["cobbles", "rails", "atv", "ferry"]] | None = Field(
        default=None,
        description='On a "hazard": what it is, for the ride to word itself; null elsewhere.',
    )
    reason: str | None = Field(
        default=None,
        description=(
            'On an "avoid": the reason the junction is rated Avoid ("no safe crossing"),'
            " as `street` holds its name; null elsewhere or where none was given."
        ),
    )
    relation_name: bool = Field(
        default=False,
        description=(
            "On a stretch: its `street` is its trail's route relation's name, carried by "
            "no way of it itself; the ride gives no cue for a change onto such a name."
        ),
    )
    crossings: list[DescriptionRoadCrossingOut] | None = Field(
        default=None,
        description=(
            "On a stretch on a path, in the full description: the busy roads it crosses"
            " straight over that no turn or junction entry already says, in order; null"
            " where none."
        ),
    )


class MovedPointOut(Schema):
    """A trip point the planner moved (OWNER-DECISIONS 291(4)): one inside the
    National Zoo goes to its bike racks, so a route to the Zoo ends there. A Mass Ride's
    point on a street with rails in it goes to the nearest cross street (289,
    `core.mass_rails`)."""

    index: int = Field(description="The point's place in `points`, from 0.")
    asked: list[float] = Field(description="[lon, lat] as asked.")
    routed: list[float] = Field(description="[lon, lat] as routed.")
    reason: Literal["zoo_racks", "rail_street", "restricted_gate"]
    note: str = Field(description="One plain sentence to show the rider.")


class PointNoteOut(Schema):
    """A note on a trip point the route ends a leg at (the owner, 2026-10-29): a stop or the
    end on a road not open to the public, which stays routable as a destination."""

    index: int = Field(description="The point's place in `points`, from 0 (never the start).")
    reason: Literal["not_public"]
    note: str = Field(description="One plain sentence to show the rider.")


class ProfileClimbOut(Schema):
    """One sustained climb of the profile, for the chart's climbs table
    (OWNER-DECISIONS 322; on a Mass Ride also 328(c): the capacity it costs)."""

    from_m: int = Field(description="Metres along the route where it starts.")
    to_m: int
    gain_m: float
    avg_grade_pct: float
    max_grade_pct: float
    tier: int | None = Field(description="The highest LTS tier (1-5) of the sections it rides.")
    capacity_drop_pct: int | None = Field(
        default=None,
        description="Mass Ride only: the most the climb takes off a stretch's riders a minute.",
    )
    min_riders_per_min: int | None = Field(
        default=None, description="Mass Ride only: the least the climb carries."
    )


class ProfileFlowOut(Schema):
    narrowest_riders_per_min: int | None
    narrowest_m: int | None = Field(description="Metres along the route to the narrowest sample.")
    typical_riders_per_min: int | None = Field(description="The median over the route.")
    cruise_pace_ms: float | None = Field(
        default=None,
        description=(
            "The group's cruising pace, m/s (`routemaker.flow.CRUISE_PACE_MS`, 7 mph): with"
            " `level_riders_per_min`, the group's length at a ride size (PLAN items 128, 139)."
        ),
    )
    default_level_riders_per_min: float | None = Field(
        default=None,
        description=(
            "The level figure of the road a group's length is read on where no width is"
            " known anywhere on the route (`flow.GROUP_DEFAULT_WIDTH_M`, two 11 ft lanes)."
        ),
    )


class ProfileCrossingOut(Schema):
    """A Mass Ride's major junction (OWNER-DECISIONS 333, 396): one that crosses or joins a
    road of LTS 3 or higher, whatever its control, or any junction with a stress rating."""

    m: int
    street: str | None = Field(description="The cross street as mapped; null if unnamed.")
    severity: Literal["orange", "red"] | None = Field(
        description=(
            "The planner's junction marker (triangle, diamond); null where the junction is"
            " major only for the busy road it crosses or joins (a dot)."
        )
    )
    control: Literal["signal", "stop", "cross_stop", "all_stop", "none"]
    lanes: int | None = Field(description="Lanes of the street, both directions, if known.")
    crossed_tier: int | None = Field(
        description="The tier of the road that makes it major: crossed, or joined (`kind`)."
    )
    crossed_half: bool = Field(
        default=False, description="The road is a half step above `crossed_tier` (2.5, 3.5, 4.5)."
    )
    kind: Literal["flagged", "crossing", "joining"] = Field(
        default="flagged",
        description=(
            "Why it is major: a junction the planner flags, a busy road crossed (riding"
            " along a busy road past a busy cross street included), or a busy road joined."
        ),
    )
    corkers_needed: bool = Field(
        description=(
            "Corkers hold it (OWNER-DECISIONS 142, 400): the crossed or joined road is LTS 3"
            " or worse; a left or right turn onto such a road needs them as a crossing does."
        )
    )
    oneway: bool | None = Field(
        default=None,
        description=(
            "The crossed or joined road is one-way there (one approach to hold: 1 corker,"
            " PLAN item 139), two-way (false: 2), or not known (null)."
        ),
    )
    divided: bool | None = Field(
        default=None,
        description=(
            "A divided road: its two one-way carriageways counted as one junction, so two"
            " approaches to hold (2 corkers) whatever `oneway` says."
        ),
    )
    approach_lanes: int | None = Field(
        default=None,
        description=(
            "Through lanes on each approach of the crossed or joined road (per direction; a"
            " divided road's busier carriageway), if known: the chart holds one corker an"
            " approach lane where no signal holds the cross traffic, and one an approach at a"
            " signal (PLAN item 139)."
        ),
    )


class ProfileRangeOut(Schema):
    """A stretch of the profile, metres along the route, from where the stretch begins to
    where it ends (the route's own stretches, not the samples)."""

    from_m: int
    to_m: int


class ProfileCalmStepOut(Schema):
    """One stretch of the route at its own multiplier: the faint step line behind the
    rolling score."""

    from_m: int
    to_m: int
    ratio: float | None = Field(
        description="Calm miles a mile of it counts for; null where it is not rated."
    )
    tier: int | None


class ProfileCalmPointOut(Schema):
    """Calm metres counted at one place: a flagged junction, or an entry into Avoid. Every
    other junction counts in `ratio` and the total but is not listed."""

    m: int
    calm_m: int = Field(description="The calm (quiet-street) metres it counts for.")
    kind: Literal["junction", "avoid_entry"]
    severity: Literal["orange", "red"] | None = Field(
        default=None, description="A flagged junction's marker; null for the others."
    )
    rated_level: float | None = Field(
        default=None,
        description="The raters' level where a rating priced the flagged junction: its dot.",
    )


class ProfileCalmOut(Schema):
    """The rolling stress score (OWNER-DECISIONS 460.12, 461, 461a-e, 469b; `routemaker.calm`):
    calm miles per actual mile over the window centred on each sample (cut at the route's
    ends), each junction's cost at the ride's intersection weight counted once in every
    window that holds them (at the top of the slider, the worth rule's exchange). Each road
    counts at its own routing cost over the local quiet street's (`calm.quiet_factor`), so
    about 1.0 is all quiet-street riding; a path or a protected lane counts below it. Every
    ride type but Mass Ride."""

    window_m: int = Field(description="The window's length, metres (461e: about a mile).")
    ratio: list[float | None] = Field(
        description="At each of `profile.m`; null where the window holds nothing rated."
    )
    steps: list[ProfileCalmStepOut]
    points: list[ProfileCalmPointOut]
    total_calm_m: int = Field(description="The route's calm metres, junctions included.")
    rated_m: int = Field(description="The rated metres they are over.")
    junctions_counted: bool = Field(
        description="False where the junctions could not be read, so none are counted."
    )
    bands: list[float] = Field(
        description=(
            "Where the words change, read from representative roads at their own cost at"
            " this ride's slider position (`calm.bands`; LTS 1-2 below the first, LTS 3 to"
            " the second, LTS 4 above)."
        )
    )
    estimate: bool = Field(
        description=(
            "False where every road is priced by its own routing cost (its own speed, lanes"
            " and cycle lane, as the router costs it); true where some stretch took its"
            " tier's figure instead (the middle of the tier's modelled range), as a trace"
            " with no edge attributes does, or where the live tier and the graph disagree"
            " about grading (a stress edit since the last rebuild)."
        )
    )


class ProfileOut(Schema):
    """The route's elevation along its distance, for the route chart (OWNER-DECISIONS
    322, 323; Mass Ride 328, 332, 333, 396). Parallel arrays, one entry a router sample, in
    the order ridden: the router samples every `interval_m` along each leg, so `m` is the
    leg's start plus that spacing, never past the leg's end (a joint is two samples at one
    place; a leg with no elevation is a null height at each end). A route over about 60 km
    is thinned to close to 2,000 samples (`routemaker.profile.thin`: each window keeps its
    steepest grade, its highest and lowest heights, its lowest riders figure and its gaps),
    after every figure is worked out on every sample. On a Mass Ride there are riders
    samples too at each place the width changes (a pair at one distance, one each side)
    and along a leg with no elevation (a null height). `elevation_m` is null where the
    router had none, and `grade_pct` is read across four samples (`routemaker.profile`),
    signed, positive uphill."""

    interval_m: float
    m: list[int]
    elevation_m: list[float | None]
    grade_pct: list[float | None]
    climbs: list[ProfileClimbOut]
    riders_per_min: list[int | None] | None = Field(
        default=None,
        description=(
            "Mass Ride only: the grade-adjusted riders a minute at each sample"
            " (`routemaker.flow`, OWNER-DECISIONS 328); null where the width is unknown or"
            " the stretch is marked Avoid (325: no carrying capacity)."
        ),
    )
    level_riders_per_min: list[int | None] | None = Field(
        default=None,
        description=(
            "Mass Ride only: the level riders a minute at each sample, from the width alone"
            " (`flow.level_riders_per_min`), so the front end can read the group's length at"
            " each point; null where the width is unknown or the stretch is marked Avoid."
        ),
    )
    flow: ProfileFlowOut | None = None
    crossings: list[ProfileCrossingOut] | None = Field(
        default=None,
        description=(
            "Mass Ride only: the major junctions, in route order. Null where they were not"
            " checked (the junctions could not be read in time); an empty list is none."
        ),
    )
    crossings_complete: bool | None = Field(
        default=None,
        description=(
            "Mass Ride only: false where only the flagged junctions could be read (finding"
            " the busy-road ones failed), so `crossings` may be incomplete; null with"
            " `crossings` null."
        ),
    )
    avoid: list[ProfileRangeOut] | None = Field(
        default=None,
        description="Mass Ride only: the stretches marked Avoid (325), which carry no figure.",
    )
    unchecked: list[ProfileRangeOut] | None = Field(
        default=None,
        description=(
            "Mass Ride only: the stretches on a leg that could not be traced, where neither"
            " the width nor the junctions are known."
        ),
    )
    outside_dc: list[ProfileRangeOut] | None = Field(
        default=None,
        description="Mass Ride only: the stretches outside DC (427), which carry no figure.",
    )
    calm: ProfileCalmOut | None = Field(
        default=None,
        description=(
            "The rolling stress score, calm miles per mile (every ride type but Mass Ride);"
            " null on a Mass Ride or where it could not be built."
        ),
    )


class BikeshareStopOut(Schema):
    """A dock, a free-floating e-bike or the destination, as the plan uses it."""

    kind: Literal["dock", "free_bike", "outside_dock"]
    name: str
    lon: float
    lat: float
    station_id: str | None = Field(default=None, description="The operator's id for a dock.")
    availability: Literal["known", "unknown"]
    bikes_available: int | None = Field(
        description="Bikes of the chosen type at the dock; null: unknown or not a dock."
    )
    classic_available: int | None = None
    ebikes_available: int | None = None
    docks_available: int | None = Field(description="Free slots; null: unknown or not a dock.")


class WalkTurnOut(Schema):
    """A walk's turn (2026-11-02, turn-by-turn on foot; `core.walk_turns`): the app says it
    in the rider's language as it says a ride's turns."""

    movement: Literal["left", "right", "bear_left", "bear_right", "uturn", "cross"]
    street: str | None = Field(
        description="The street turned onto, or crossed; for a turn onto a way with no name what "
        'it is ("path", "sidewalk"); null: not known.'
    )
    point: list[float] = Field(description="[lon, lat] of the turn.")
    # A crossing's (`movement` "cross"; `core.walk_pricing`, 2026-11-02).
    control: Literal["signal", "crosswalk", "none"] | None = Field(
        default=None,
        description="A crossing's: at a signal, at a crosswalk with no signal, or neither.",
    )
    busy: bool | None = Field(default=None, description="A crossing's: a busy road is crossed.")
    slip: bool | None = Field(default=None, description="A crossing's: a slip lane is crossed.")


class BikeshareWalkOut(Schema):
    """A walk leg (Valhalla pedestrian costing)."""

    geometry: LineString
    distance_m: float
    duration_s: float
    to: str = Field(description="Where it goes: a dock's name, or `your destination`.")
    turns: list[WalkTurnOut] = Field(
        default_factory=list,
        description="Its turns in order, for turn-by-turn on foot (empty: none, or not asked).",
    )


class WalkInOut(Schema):
    """The walks at a route's ends where the ride stops short of the point asked (the
    owner, 2026-10-17: a memorial a bike is walked through; `routing.walk_in`)."""

    start: BikeshareWalkOut | None = Field(
        default=None, description="From the start asked to where the ride begins."
    )
    end: BikeshareWalkOut | None = Field(
        default=None, description="From where the ride ends to the end asked."
    )


class BikeshareFeeOut(Schema):
    name: str
    price: str = Field(description="As the operator publishes it, a decimal string.")
    currency: str
    description: str = Field(description="The operator's own words for the plan.")


class BikeshareEndingOut(Schema):
    """One way to end the ride (OWNER-DECISIONS 244). An E-bike has two: the dock, and the
    destination outside a dock where the system's rules allow it."""

    kind: Literal["dock", "outside_dock"]
    offered: bool
    chosen: bool = Field(description="Whether this plan ends this way.")
    reason: str | None = Field(
        description=(
            "Why an ending is not offered: `docks_only`, `far_from_docks`,"
            " `no_parking_zone` or `classic_bikes_end_at_docks`."
        )
    )
    reason_text: str | None
    fee: BikeshareFeeOut | None = Field(
        description=(
            "The out-of-dock fee, read from the operator's pricing plans, never assumed; null"
            " where no plan names one. Information, not a quote."
        )
    )
    fee_text: str | None
    walk_m: float | None = Field(description="The walk from the dock to the destination.")
    text: str


class BikeshareStepOut(Schema):
    kind: Literal["walk", "ride"]
    text: str


class BikeshareOptionEndOut(BikeshareStopOut):
    """One end of a route option: the stop, its walk, and how much riding it adds."""

    walk_m: float = Field(description="The walk to (or from) it; 0 for an outside-dock ending.")
    walk_s: float
    extra_m: float = Field(
        description=(
            "The riding it adds, straight-line metres: how much farther it is from the trip's"
            " other end than the rider's own point is, never below 0."
        )
    )
    on_the_way: bool = Field(description="It adds under 165 ft (50 m) of riding.")
    way_text: str = Field(
        description='"on your way", or "adds 0.2 mi (0.3 km) of riding": the reason, in words.'
    )


class BikeshareOptionOut(Schema):
    """One way to make the trip, a pick-up and a drop-off, the plan's own first, from docks chosen
    by the walk plus the extra riding each adds (stations on your way first; the owner,
    2026-10-11)."""

    rank: int = Field(description="1 is the best, and is the plan this answer routed.")
    chosen: bool = Field(description="Whether this answer's route, walks and steps are this one.")
    pickup: BikeshareOptionEndOut
    dropoff: BikeshareOptionEndOut
    pickup_station: str | None = Field(
        description="Send as `pickup_station` on POST /api/route to plan this option."
    )
    dropoff_station: str | None = Field(
        description="Send as `dropoff_station` (null with the `outside_dock` ending)."
    )
    ending: EndingName
    ride_m: float = Field(
        description=(
            "The routed ride when chosen; otherwise an estimate, scaled by how the chosen ride"
            " came out against its own (`total_s` too)."
        )
    )
    total_s: float = Field(
        description=(
            "Walking, riding, and taking and returning the bike; an estimate unless chosen."
        )
    )
    estimated: bool
    cost_m: float = Field(
        description="Both walks plus the extra riding (the station lists' rule); breaks ties."
    )
    text: str = Field(description="The option in plain words, US units first, for reading aloud.")


class BikeshareLaterOut(Schema):
    """One trip after a stop in a Bikeshare or Rebalance Ride trip with stops: where it picks
    up and returns the bike, its steps and its time, as planned now."""

    stop: int = Field(description="The stop it starts from, counted from 1.")
    start: BikeshareStopOut
    end: BikeshareStopOut
    ride_m: float
    walk_m: float
    total_s: float = Field(
        description="Walking, riding, and taking and returning the bike, without stops."
    )
    steps: list[BikeshareStepOut]
    summary: str = Field(description="The trip in plain words, US units first, for reading aloud.")


class BikeshareWalkInsteadOut(Schema):
    distance_m: float
    duration_s: float


class BikesharePlanOut(Schema):
    """The walks, docks, availability, fee and notes of a bikeshare plan
    (FOLLOWUP-BIKESHARE). The route body around it is the ride leg, dock to dock; the
    walks are here."""

    bike: BikeName
    rebalance: bool = Field(
        default=False,
        description=(
            "Rebalance Ride: picked up at a crowded station (at least 3/4 full) and returned to"
            " one that needs bikes (at most 1/4 full)."
        ),
    )
    ending: EndingName = Field(description="With stops, the last trip's; `endings` too.")
    start: BikeshareStopOut
    end: BikeshareStopOut
    walk_start: BikeshareWalkOut | None
    walk_end: BikeshareWalkOut | None
    ride_m: float
    ride_s: float
    walk_m: float
    walk_s: float
    dock_s: float = Field(
        default=0.0,
        description=(
            "Taking the bike (60 s) and returning it (30 s): OpenTripPlanner's defaults,"
            " unmeasured here. `total_s` is `walk_s`, `dock_s` and `ride_s` together."
        ),
    )
    total_s: float = Field(
        description="Walking, riding, and taking and returning the bike, without stops."
    )
    availability: Literal["live", "stale", "unknown"] = Field(
        description="`unknown`: the system's live counts could not be read, or we have none."
    )
    counts_published: bool = Field(
        default=True,
        description=(
            "False: we have no live counts of the system (Richmond's RVA Bike Share), so"
            " `availability` is always `unknown`."
        ),
    )
    operator: str = Field(
        default="cabi", description="The system's id, as GET /api/bikeshare/docks lists them."
    )
    endings: list[BikeshareEndingOut]
    pricing: list[BikeshareFeeOut] = Field(
        description="E-bike: the operator's price plans, as information."
    )
    pricing_note: str | None
    steps: list[BikeshareStepOut]
    summary: str = Field(description="The plan in plain words, US units first, for reading aloud.")
    notes: list[str]
    note_kinds: list[str] = Field(
        default_factory=list,
        description=(
            "Each of `notes`' kind, in the same order: `counts` unknown or old (`availability` says"
            " which), `long_walk`, `walk_instead`, `operator` the operator's alert, `outside` what"
            " to know before leaving an e-bike outside a dock, or why not to, `detail` why the plan"
            " is as it is. Empty: an older plan."
        ),
    )
    walk_instead: BikeshareWalkInsteadOut | None = Field(
        default=None, description="Walking the whole way, where it is as quick; else null."
    )
    options: list[BikeshareOptionOut] = Field(
        default_factory=list,
        description=(
            "Up to three pick-up and drop-off pairs: this plan's own (the quickest, or one within"
            " a minute of it with more bikes and slots to spare), then the others, quickest first,"
            " then, for an e-bike that may be left outside a dock, one with the other `ending`."
            " Bikeshare plans only. Another is planned by sending its `pickup_station`,"
            " `dropoff_station` and `ending`; that answer lists only the pair asked for, so keep"
            " this list."
        ),
    )
    credit: str = Field(description="The plain source citation (OWNER-DECISIONS 301).")
    later: list[BikeshareLaterOut] = Field(
        default_factory=list,
        description=(
            "A trip with stops (Bikeshare and Rebalance Ride, v0.22.0; each stop starts a new"
            " trip): the trips after the first, one per stop, in order. This body, its line and"
            " its other fields are the first trip's, to the first stop; each later trip is"
            " planned again when the rider gets to its stop. Empty: no stops."
        ),
    )
    trip_total_s: float | None = Field(
        default=None,
        description=(
            "A trip with stops: every trip's `total_s` together, without stops. Null: none, or"
            " a later trip could not be planned now (`later_note`)."
        ),
    )
    later_note: str | None = Field(
        default=None,
        description=(
            "A trip with stops whose later trip could not be planned now (no bike or dock near"
            " its stop, or no time left): which one, and that it is planned again at that stop."
            " `later` then lists the trips before it. Null: every trip was planned."
        ),
    )


class AvoidJunctionOut(Schema):
    """An Avoid-rated junction the route passes (FOLLOWUP-ISECT-AVOID, OWNER-DECISIONS
    307-310, 335): rated by a person, never by the model, and rare."""

    id: int
    name: str
    reason: str
    lon: float
    lat: float
    m: int = Field(description="Metres along the route, scaled to `distance_m`.")
    label: str = Field(
        description=(
            'The accessible name of its marker and list row (309): "Avoid-rated junction:'
            ' <name>, <reason>". The skull and crossbones the client draws beside it is'
            " hidden from assistive technology."
        )
    )


class AvoidSearchOut(Schema):
    """What the plan did about Avoid-rated junctions on its route (308, 335). Null where
    the route passes none."""

    passed: int = Field(description="Passes through Avoid-rated junctions the answer still makes.")
    penalty_s: int = Field(description="Their routing penalty, 1,800 cost seconds a pass (308).")
    decision: Literal["kept", "avoided"] = Field(
        description=(
            '"avoided": the way round replaced the route (it cost less than the route plus'
            ' the penalty, or the ride is Mass Ride or Group Ride, 307); "kept": the route'
            " still passes one, and `avoid_alternate` is the way round where one was found."
        )
    )
    alternate: Literal["found", "no_route", "time"] | None = Field(
        description="Whether the way round was found; null once it replaced the route."
    )
    avoided: int = Field(description="Passes the way round took out.")


class MassHazardSpanOut(Schema):
    """A rider-marked hazard on a Mass Ride's route (FOLLOWUP-MASSRIDE-MAP part 3; 325, 326),
    in whole metres along the traced route as `stress_spans` are measured."""

    from_m: int
    to_m: int
    level: Literal["caution", "warning"]
    level_name: str = Field(description='"Caution" or "Warning".')
    words: str = Field(description="The level in plain words.")
    reason: str = Field(description="The reporter's reason, as approved (never their name).")
    road: str


class RoadHazardSpanOut(Schema):
    """A known hazard the route rides (v0.10.0; `core.route_hazards`): cobblestones or rails
    in the road, a trail shared with ATVs and dirt bikes (`atv`), or a ferry, in whole metres
    along the traced route as `stress_spans` are measured."""

    from_m: int
    to_m: int
    kinds: list[Literal["cobbles", "rails", "atv", "ferry"]]
    road: str
    text: str = Field(description="One plain sentence, US units first with the metric once.")


class SeasonalFerryOut(Schema):
    """A ferry that runs part of the year (`core.ferries.seasonal_on`)."""

    name: str | None = Field(description="OpenStreetMap's name; null where it has none.")
    running: bool | None = Field(
        description="Whether the day of the ride (`depart_at`, else today) is in its season: false"
        " only where there is no way without it. With no dates known, November to April is out."
        " Null where no day was given (a very long trip). Check its dates either way."
    )


class FerriesOut(Schema):
    """What the route has to do with ferries (`core.ferries`)."""

    count: int = Field(description="How many ferries it rides (`road_hazards` has each).")
    distance_m: float
    needed: bool = Field(description="There is no way without a ferry.")
    left_out: bool = Field(
        description="A ferry the router offered was left out: too long a crossing, too little"
        " time saved, or out of its season."
    )
    seasonal: list[SeasonalFerryOut] = Field(
        default_factory=list, description="The seasonal ferries it rides; [] where none."
    )


class TrailLevelSpanOut(Schema):
    """A rated mountain-bike trail the route rides (2026-11-07; `routing.trail_level_spans`), in
    whole metres along the traced route as `stress_spans` are measured."""

    from_m: int
    to_m: int
    level: int = Field(
        description="1 green, 2 blue, 3 black, 4 red (the map's trail levels); 0 unrated."
    )


class TrailBlazeSpanOut(Schema):
    """A blazed trail the route rides (2026-12-24; `core.trail_blazes.ridden_spans`), in whole
    metres as `trail_levels`."""

    from_m: int
    to_m: int
    blaze: str = Field(description='Its blaze color ("red"; `pipeline.schema.BLAZE_COLORS`).')


class SteepGradeOut(Schema):
    """A steep stretch on a Mass Ride, a Novice and Nervous, Cargo or Tandem ride, or an E-bike
    ride's descent (v0.12.5, v0.28.0; `routemaker.steep_grades`): past 5% either way ("steep", an
    orange marker) or 8% ("very_steep", red), read in the riding direction, in whole metres along
    the router's elevation profile."""

    from_m: int
    to_m: int
    direction: Literal["up", "down"]
    level: Literal["steep", "very_steep"]
    grade_pct: int = Field(description="The steepest grade along it, a whole percent, unsigned.")
    text: str = Field(description="One plain sentence, US units first with the metric once.")


class IceSpotOut(Schema):
    """A stretch where ice forms first, on a route planned for possible ice or snow
    (`routemaker.ice_spots`): a steep descent (past 5%) or a bridge of 33 ft (10 m) or more, in
    whole metres along the route."""

    kind: Literal["descent", "bridge", "report"]
    from_m: int
    to_m: int
    grade_pct: int | None = Field(
        default=None, description="A descent's steepest grade, a whole percent; null on a bridge."
    )
    level: int | None = Field(
        default=None,
        description="A rider's report of snow or ice here (`kind` report): its level, 1 (easily "
        "avoided) to 5 (impassable); null where the spot is known only from earlier days.",
    )
    days_ago: int | None = Field(
        default=None, description="How many days ago that report was made; 0 is today."
    )


class IceOut(Schema):
    """What a plan asked with `ice` says: its route choice priced steep descents and bridges,
    and these are the ones still on the route, in riding order."""

    level: Literal["slight", "possible", "likely", "expected"]
    applied: bool = Field(
        default=True,
        description="Whether the route choice priced the ice. False on a Mass Ride, a climb"
        " search, a quick first answer and a plan that ran out of time: those are warned of"
        " their spots only, and the card says the route is not adjusted.",
    )
    snow_m: dict[str, int] | None = Field(
        default=None,
        description="The route's metres that paid the snow price, by who clears the way:"
        " `unpaved`, `trail` (off-street) and `side` (a side path or protected lane). Snow on"
        " the ground is priced from `likely` up; null below that, on Mountain Bike, on a run"
        " or a walk, and where the route choice did not price the ice.",
    )
    snow_scale: float | None = Field(
        default=None,
        description="What this ride type's snow price is multiplied by, by tire: 2 on Road"
        " Bike, Fast and Group Ride (narrow tires), else 1. Null wherever `snow_m` is.",
    )
    spots: list[IceSpotOut] | None = Field(
        description="Null on a walk (Walk, or a trip whose line is a walk): its ways were"
        " weighed for ice, and the spots still on it are not listed."
    )


class MassNarrowOut(Schema):
    """A stretch of a Mass Ride below what its ride size needs, in whole metres along the route."""

    from_m: int
    to_m: int
    street: str | None
    riders_per_min: int = Field(description="What it carries on the level; 0 where marked Avoid.")
    avoid: bool


class MassCorkerJunctionOut(Schema):
    m: int
    street: str | None
    corkers: int


class MassCorkersOut(Schema):
    """The corkers a group of the ride size holds at once (PLAN item 139; the Corker load chart)."""

    headline: int = Field(description="About this many corkers for the ride: the most at once x 2.")
    at_least: bool = Field(description="True where the junction list may be incomplete.")
    most_at_once: int
    most_at_once_m: int | None
    junctions_held_then: int
    rotation_factor: int
    junctions: list[MassCorkerJunctionOut]


class MassCapacityOut(Schema):
    """A Mass Ride's road capacity against its ride size and the corkers it needs
    (`routemaker.mass_route`), for the page and assistants to improve the route on."""

    riders: int
    need_riders_per_min: int
    hold_minutes: int
    narrowest_riders_per_min: int | None
    narrowest_m: int | None
    below_need_m: int
    capacity_changes: int
    capacity_price_s: float
    narrow_stretches: list[MassNarrowOut]
    corkers: MassCorkersOut | None
    choice: dict | None = Field(
        default=None,
        description=(
            "How the router's routes were weighed by capacity, where they were: each route's"
            " `capacity_s`, `narrow_s`, `below_need_m`, `self_overlap_m` and `self_overlap_s`."
            " On a plan with stops or a loop each leg is asked and chosen by itself: `legs`"
            " lists each leg's `candidates`, `chosen` (0 is the router's own) and `skipped`"
            " (`time`, `long_leg`, `no_route` or null), and each weighed row names its `leg`."
            " A leg's `self_overlap_m` and `self_overlap_s` are what it adds joined to the legs"
            " chosen before it; `joined` gives the two for the whole ride as chosen (null where"
            " a leg could not be read). Round 10: `steep_extra` says each route's marked steep"
            " metres (`steep_m`), whether one more route was asked round them (`asked`,"
            " `points`) and `why` none was weighed (`none_steep`, `an_alternate_has_none`,"
            " `time`, `no_point`, `no_route`)."
        ),
    )
    service_through_m: int = Field(
        default=0,
        description=(
            "Metres of service road, alley, parking aisle or driveway ridden through (not the"
            " way in or out at an end): priced as carrying nothing, and listed in"
            " `narrow_stretches` with `avoid` true."
        ),
    )
    self_overlap: dict | None = Field(
        default=None,
        description=(
            "Where the ride meets its own tail: `runs` of the route ridden again within the"
            " group's own length of the first pass (`from_m`, `to_m`, `street`, `gap_m` since"
            " the first pass, `group_m` the group's length there, strung along the streets it"
            " has just ridden at what each holds), their metres `m` and"
            " `wait_s`, the time the tail takes to clear at cruise. A stop on a one-way street"
            " can send a ride round the block and back onto its own tail: move the stop."
        ),
    )


class ScenicSpanOut(Schema):
    """A stretch of the route with a scenic designation (v0.12.3; `core.route_scenic`), in
    whole metres along the traced route as `stress_spans` are measured."""

    from_m: int
    to_m: int
    road: str
    designation: str = Field(
        description='As the road panel says it: "Rustic Road (Montgomery County)", several'
        ' joined by " · ".'
    )


class MtbOut(Schema):
    """A Mountain Bike plan's reading of its route (docs/MTB-TOPO-PLAN.md, slice 6;
    `core.mtb`)."""

    max_level: int = Field(description="The hardest trail level held, 1 to 4.")
    preferred_level: int | None = Field(
        default=None,
        description="The preferred trail level used, 1 to 4, never above `max_level`.",
    )
    limited: Literal["time", "untraced", "no_way_round", "no_mtb_graph"] | None = Field(
        default=None,
        description=(
            "Why the rules could not all be held: `time` (the budget ran out), `untraced`, "
            "`no_way_round` (no route without a harder trail was found), `no_mtb_graph` (the "
            "mountain-bike graph is not being served, so the route keeps to the standard graph"
            " and its trails are not weighed)."
        ),
    )
    candidates: int | None = Field(default=None, description="Routes weighed.")
    rounds: int | None = Field(default=None, description="Rounds of excluding harder trails.")
    trail_m: float | None = Field(
        default=None, description="Metres on trail (mountain-bike trails and unpaved paths)."
    )
    singletrack_m: float | None = Field(
        default=None, description="Metres on mountain-bike trails (singletrack)."
    )
    over_level_m: float | None = Field(
        default=None, description="Metres on trails harder than `max_level`; 0 when held."
    )
    long_lts3_m: float | None = Field(
        default=None,
        description=(
            "Metres of LTS 3 in busy runs of 0.5 mi (805 m) or more (a run goes on over LTS 4)."
        ),
    )
    lts4_m: float | None = Field(default=None, description="Metres of LTS 4 and Avoid road.")
    long_lts3_extra: float | None = Field(
        default=None,
        description=(
            "What a `long_lts3_m` metre counted in the ranking, in road metres more (3: our"
            " default, unmeasured)."
        ),
    )
    lts4_extra: float | None = Field(
        default=None,
        description=(
            "What an `lts4_m` metre counted in the ranked length, in road metres more (6: our"
            " default, unmeasured). It decides within `lts4_slack_m`, and between two routes"
            " that both ride more than that."
        ),
    )
    lts4_slack_m: float | None = Field(
        default=None,
        description=(
            "A route with more than this many metres more of LTS 4 and Avoid road than"
            " another that is clear of it (this many metres or less) ranks below it before"
            " any length (50: our default, unmeasured; the owner's rule of 2026-10-11, only"
            " where no route without them exists). Two routes that both ride more are ranked"
            " by the price (`lts4_extra`)."
        ),
    )
    road_round: dict | None = Field(
        default=None,
        description=(
            "The road round: where the route kept had 50 m or more of connecting road past"
            " the rule (`breach_m`, with its `length_m`), the router was asked once more with"
            " that road excluded. `asked`, `taken`, and `refused`: `no_way_round` (nothing to"
            " exclude clear of the plan's points, or the router had no route), `same_route`"
            " (the router answered the route itself), `not_better`"
            " (the way round ranks no better: a route clear of LTS 4 and Avoid first, then"
            " the price, theirs and a long LTS 3 run's), `held` (the search's route is"
            " kept), `time` or `untraced`. `lts4_m`:"
            " the LTS 4 and Avoid of `breach_m`. `found`: the way round's `length_m`,"
            " `breach_m`, `lts4_m`, `trail_m`, `over_level_m` and `ranked_m`, beside"
            " `kept_ranked_m`, and `decided_by`: `level`, `lts4` (one of the two is clear of"
            " LTS 4 and Avoid) or `price` (`ranked_m` against `kept_ranked_m`)."
            " Null where no such road is ridden."
        ),
    )
    easier_m: float | None = Field(
        default=None, description="Metres on trails easier than `preferred_level`."
    )
    harder_m: float | None = Field(
        default=None,
        description="Metres on trails harder than `preferred_level`, up to `max_level`.",
    )
    level_step: float | None = Field(
        default=None,
        description=(
            "The preference's discount step, as a share of a road metre (0.05): a trail metre"
            " counts `trail_weight` less `level_step` x max(0, `level_reach` - levels away from"
            " `preferred_level`)."
        ),
    )
    level_reach: int | None = Field(
        default=None, description="Levels the discount reaches from `preferred_level` (2)."
    )
    trail_weight: float | None = Field(
        default=None,
        description="What a mountain-bike trail metre counted in the ranking (0.5).",
    )
    path_trail_weight: float | None = Field(
        default=None,
        description=(
            "What an unpaved path metre that is not a mountain-bike trail counted in the"
            " ranking (0.75)."
        ),
    )
    singletrack_speed_kmh: float | None = Field(
        default=None, description="The singletrack speed the time is shown at (10 km/h)."
    )
    router_duration_s: float | None = Field(
        default=None, description="The router's own time, before the singletrack speed."
    )


class BarrierItemOut(Schema):
    """One barrier or flight of steps on a route (`core.barriers.reading`)."""

    kind: str = Field(description="The OSM barrier value (`stile`, `bollard`, ...), or `steps`.")
    word: str = Field(
        description=(
            "Its group for the route's line: `stile`, `kissing_gate`, `turnstile`, `steps`,"
            " `narrow_gap` (a gap mapped under 1.0 m), `bollard`, `cycle_barrier`, `gate` or"
            " `other`."
        )
    )
    lon: float
    lat: float
    width_m: float | None = Field(default=None, description="The mapped gap, where mapped.")
    width_mapped: bool = Field(
        description="False for a bollard or cycle barrier whose gap no one has mapped."
    )
    impassable: bool = Field(
        description=(
            "A cargo bike or tandem cannot pass (OWNER-DECISIONS 345): lifted over or squeezed"
            " through, steps, or a gap mapped under 1.0 m."
        )
    )
    at_m: float = Field(description="Metres along the route.")


class BarriersOut(Schema):
    """The barriers on a route (`core.barriers.reading`; backlog 2026-11-12 item 12)."""

    data: bool = Field(
        description=(
            "Whether a barrier list is loaded; false means nothing is known, never that there"
            " are none."
        )
    )
    built: str | None = Field(default=None, description="The extract date of the list.")
    counts: dict[str, int] = Field(default_factory=dict, description="Barriers by `word`.")
    impassable: int = 0
    unmapped_width: int = Field(
        default=0, description="Bollards and cycle barriers whose gap is not mapped."
    )
    items: list[BarrierItemOut] = Field(default_factory=list)


class BarrierInTheWayOut(Schema):
    kind: str
    word: str
    lon: float
    lat: float


class BarrierRoundOut(Schema):
    """Cargo's and Tandem's round off impassable barriers (`core.barriers.settle`)."""

    rounds: int = Field(default=0, description="Rounds of asking again round them.")
    impassable: int = Field(default=0, description="Impassable barriers still on the route.")
    limited: Literal["time", "no_way_round", "at_stop", "no_data", "excludes_full"] | None = Field(
        default=None,
        description=(
            "Why some are still on the route: `time`, `no_way_round` (no route without them"
            " was found), `at_stop` (beside one of the plan's own points, so not excluded) or"
            " `no_data` (no barrier list loaded) or `excludes_full` (the request's own"
            " exclusions fill the router's limit, so none could be added)."
        ),
    )
    in_the_way: list[BarrierInTheWayOut] = Field(default_factory=list)


class EasyMtbOut(Schema):
    """An Easy MTB trails plan's reading of its route (`core.easy_mtb`)."""

    max_level: int = Field(
        description="The hardest trail level held: 1, the easy trails, or the rider's 2 to 4."
    )
    rounds: int = Field(default=0, description="Rounds of excluding harder trails.")
    harder_m: float | None = Field(
        default=None,
        description="Metres on mountain-bike trails harder than `max_level`; 0 when held off.",
    )
    limited: (
        Literal["time", "untraced", "no_way_round", "no_offroad_graph", "electric_assist"] | None
    ) = Field(
        default=None,
        description=(
            "Why the harder trails could not all be held off: `time`, `untraced`,"
            " `no_way_round` (no route without one was found), `no_offroad_graph` (the"
            " off-road router is not being served, so the route keeps to the standard graph"
            " and its usual trails), `electric_assist` (a ride with electric assist is"
            " planned on the e-bike graph, which keeps to the usual trails)."
        ),
    )


class WorkZoneOut(Schema):
    """A live work zone the route runs along (FOLLOWUP-WORKZONES)."""

    id: str
    kind: Literal["closed", "unknown", "penalty", "lane"] = Field(
        description=(
            '"closed": closed to bicycles (left out where it could be); "unknown": every lane'
            ' closed and bicycles not mentioned (342(3): penalised, with a warning); "penalty":'
            ' rideable, with a heads-up (342(4)); "lane": a bike lane blocked with the road'
            " open (v0.7.0, DDOT permits): a warning only."
        )
    )
    penalty_s: float
    road: str | None
    description: str | None
    reason: str
    from_m: int
    to_m: int
    start: str | None
    end: str | None
    source: Literal[
        "md",
        "va",
        "de",
        "dc",
        "mpd",
        "alertdc",
        "reviewer",
        "ddot_advisory",
        "purple_line",
        "fcpa",
        "park_alert",
        "trail_hours",
        "protrack",
        "dcwater",
        "wssc",
        "sha",
        "moco",
    ]
    warning: bool = Field(description="True for a closure the rider may meet: shown in red.")
    text: str = Field(description="The heads-up as the description words it.")
    bypassed: bool = Field(default=False, description="Routed through: the rider's choice.")
    may_still_apply: bool = Field(
        default=False,
        description="No end given, on a later ride: warned of, not routed round (v0.7.0).",
    )


ClosureEffect = Literal[
    "on_route", "routed_round", "bypassed", "may_still_apply", "possible", "none"
]


class ClosureOut(Schema):
    """A closure drawn on the route's map, and its card (v0.7.0, "Closures on the map")."""

    id: str
    source: Literal[
        "md",
        "va",
        "de",
        "dc",
        "mpd",
        "alertdc",
        "reviewer",
        "ddot_advisory",
        "purple_line",
        "fcpa",
        "park_alert",
        "trail_hours",
        "protrack",
        "dcwater",
        "wssc",
        "sha",
        "moco",
    ]
    source_name: str = Field(
        description='The source as the card names it: "MPD traffic advisory, Oct 15".'
    )
    url: str | None = Field(description="The source's own page.")
    kind: Literal["closed", "unknown", "lane", "penalty"] = Field(
        description='"penalty" (v0.12.0): a rideable work zone, on the map with no route only.'
    )
    severity: Literal["red", "amber"] = Field(
        description=(
            '"red": a closed stretch (a barrier icon); "amber": a bike lane blocked, or'
            " construction that can be ridden through."
        )
    )
    winter: bool = Field(default=False, description="Closed only because it is winter.")
    soon: str | None = Field(
        default=None,
        description='Open now, and when it closes, today or tomorrow: "tomorrow 6:30 am".',
    )
    title: str = Field(
        description='What is closed: "Constitution Avenue NW closed, 14th St to 18th St".'
    )
    title_lang: Literal["en"] | None = Field(
        default=None, description="On a Spanish answer: the title is the agency's own English."
    )
    road: str | None
    when_text: str = Field(
        description='"Closed today 4:30 am to 1:30 pm", "Permit: road closed until Oct 20".'
    )
    start: str | None
    end: str | None
    effect: ClosureEffect = Field(
        description=(
            '"on_route": the route runs along it; "routed_round": the route goes round it;'
            ' "bypassed": routed through by the rider\'s choice; "may_still_apply": on the route,'
            ' no end given on a later ride, not routed round; "possible" (v0.9.1): a DDOT permit,'
            ' flagged only, never routed round; "none": no effect on the route.'
        )
    )
    delay_s: int | None = Field(
        description=(
            "The extra time the detour round it adds on this route (for a bypassed one, the time"
            " going round would add); null where it has none or it was not worked out in time."
        )
    )
    effect_text: str = Field(description='"Detour adds about 4 min", "No effect on your route".')
    can_bypass: bool = Field(description='Whether the card offers "Route through anyway".')
    bypassed: bool
    from_m: int | None = Field(description="Where the route meets it; null where it does not.")
    to_m: int | None
    point: LonLat = Field(
        description="Where its marker goes: the middle of its stretch, or its first point "
        "where the stretch could not be put on the road."
    )
    line: list[LonLat] = Field(
        description="Its stretch along the road; empty where the source gave only its ends "
        "and they could not be put on the road (never drawn as a straight line)."
    )


class ClosureNoticeOut(Schema):
    """A "Check before you go" notice: an NPS park alert, or an advisory that could not be
    placed on the map (v0.7.0). Text and a link; never routed round."""

    id: str
    source: Literal["nps", "mpd", "alertdc", "nps_deer", "mcparks"]
    source_name: str
    title: str
    text: str
    url: str | None
    area: str = Field(
        description='An NPS park code ("rocr"), "dc", or a deer-management closure\'s area'
        ' ("rocr-deer", "moco-G12").'
    )
    area_name: str | None
    point: LonLat | None = Field(description="The park's marker; null for a District-wide notice.")
    category: str | None
    when_text: str


class WorkZonesOut(Schema):
    """The route's work zones and how far they can be trusted (FOLLOWUP-WORKZONES)."""

    on_route: list[WorkZoneOut]
    routed_round: int = Field(
        description="Zones the plan left out: closures, and zones with a penalty it went round."
    )
    status: dict[str, Literal["current", "stale", "unavailable"]]
    stale: list[str]
    unchecked: str | None
    sources: list[str]
    disclaimer: str
    # v0.7.0 ("DC closures source"; "Closures on the map"). Additive.
    ride_at: str | None = Field(
        default=None, description="The ride's moment the zones were matched at."
    )
    closures: list[ClosureOut] = Field(
        default_factory=list,
        description="The closures to draw on the route's map: on it, or in force near it.",
    )
    notices: list[ClosureNoticeOut] = Field(
        default_factory=list, description='"Check before you go": park alerts and unplaced text.'
    )


class RouteBody(Schema):
    preset: PresetName
    variant: Literal[
        "standard", "no-trail", "ebike", "weekend", "offroad", "mtb", "paved", "paved-weekend"
    ]
    # A ride type that does not plan on dirt trails rides one here, as a point on one, or a
    # ride's re-plan, opened it (`core.trail_touch`). A ride sends `dirt_ridden` after one.
    dirt_trails: bool = False
    # Such a ride type's ride marked a dirt trail closed (`blocked_lines`, `dirt_closed`): no
    # dirt trail is ridden, and the ride sends `dirt_closed` for the rest of it.
    dirt_closed: bool = False
    geometry: LineString
    distance_m: float
    # The router's time plus `junction_delay_s`.
    duration_s: float
    # The seconds of `duration_s` the route's junctions add (stops, yields, signals;
    # `routemaker.junction_delay`), which the router's own time leaves out.
    junction_delay_s: float = 0.0
    # A ride's re-route on a busy road turned round at the signal ahead
    # (`routing._turn_at_signal`): the metres along the line to it. Null on every other route.
    turns_at_m: float | None = None
    # Where along the line `duration_s` falls, as [fraction of the length, seconds], hills
    # and junction waits in place (`routemaker.time_marks`), for a ride's arrival times.
    # Null where the router gave no time; the front end then spreads the time evenly.
    time_marks: list[list[float]] | None = None
    climb_m: float
    descent_m: float
    stress_m: StressOut
    # The metres of the route's legs (or of a long leg's windows, `routing.trace_leg`) the
    # router would not trace, or the plan's time ran out on, so whose stress is not rated (in
    # `stress_m.unknown`); 0 where every leg was read (review 2026-12-02, R1).
    unrated_m: float = 0.0
    # The part of `unrated_m` not read because the plan's time ran out (a leg's trace, or the
    # stress join past the budget). An answer with any is `provisional` and is not kept in the
    # answer cache (residual review 2026-12-10, R2).
    unread_m: float = 0.0
    facility_m: FacilityOut
    stress_adjustments: list[StressAdjustmentOut]
    stress_spans: list[StressSpanOut]
    # The elevation along the route for the route chart (OWNER-DECISIONS 322, 323), and on
    # a Mass Ride its riders a minute and major junctions (328, 333). Additive: null where
    # no leg had elevation.
    profile: ProfileOut | None = None
    dials: DialsOut
    hills_seek: HillsSeekOut | None
    dirt_seek: DirtSeekOut | None = None
    hills_avoid: HillsAvoidOut | None
    hills_tolerate: HillsTolerateOut | None = None
    attribution: list[str]
    # Index in geometry.coordinates of each leg's last vertex, one per leg
    # (points - 1); a leg starts where the one before it ends.
    leg_ends: list[int]
    arrival_side: Literal["left", "right"] | None = Field(
        default=None,
        description=(
            "Which side of the street the destination is on, from the router's destination"
            " maneuver (Ride mode's last cue: 'Destination on your right'); null where unknown."
        ),
    )
    leg_arrival_sides: list[Literal["left", "right"] | None] | None = Field(
        default=None,
        description=(
            "Which side of the street each leg ends on, one per leg as `leg_ends`, from its"
            " destination maneuver (Ride mode's stop cue: 'Destination on your left'); an entry"
            " is null where unknown, and the list is null from an answer that does not give it."
        ),
    )
    # The route's stressful junctions, in route order; null where they could not
    # be read in time (the route is answered all the same).
    intersections: list[IntersectionOut] | None
    # A Mass Ride's groups of signalized crossings (OWNER-DECISIONS 233, 234): additive,
    # empty or null elsewhere.
    intersection_groups: list[IntersectionGroupOut] | None = None
    # Every junction event with its cost, only when the request asks (`debug_junctions`).
    junctions_debug: list[JunctionDebugOut] | None = None
    # Where this request's time went, only when it asks (`debug_timing`; `core.timing`).
    timing: dict | None = None
    calm_search: CalmSearchOut | None
    detour: DetourOut | None
    # Side-street dodges found and what was done with them (OWNER-DECISIONS 272): null
    # on a loop, which keeps its way back as made, and on each of the routes to choose
    # from, which are answered as the search found them.
    dodges: DodgesOut | None = None
    start_cut: dict | None = Field(
        default=None,
        description=(
            "Where the ride began by riding away from its start and came back past it, and"
            " walking to that pass is quicker (`core.routing.pass_walk_start`): the ride"
            " begins at the pass. `cut_m` metres ridden less, `gap_m` from the start to the"
            " pass, `ride_s` the ride cut against `walk_s` the walk. Null where nothing was"
            " cut. `walk_in.start` is the walk where the pass is 60 m or more away."
        ),
    )
    start_pass: dict | None = Field(
        default=None,
        description=(
            "The pass `start_cut`'s rule weighed, taken or not: `cut_m`, `gap_m`, `ride_s`"
            " (the ride it would replace, in seconds by its own maneuvers' times: no turn"
            " charge, since it is compared with a walk's seconds), `walk_s` and `walk_m`"
            " where a walk was found, and"
            " `refused`: `no_walk`, `not_worth` (the walk is many times the gap), `slower`,"
            " or null where the ride was cut. Null where the route never comes back past"
            " its start."
        ),
    )
    door_to_door: dict | None = Field(
        default=None,
        description=(
            "The trip with its walk-ins (`walk_in`): `distance_m` and `duration_s` (the"
            " ride's own, which stay the moving time and pace, plus the walks), `walk_m`,"
            " `walk_s`. Null where nothing is walked at either end."
        ),
    )
    end_pass: dict | None = Field(
        default=None,
        description=(
            "The pass near the destination that `core.routing.pass_walk_end` weighed, taken"
            " or not: `cut_m` (the ride after the pass), `gap_m` from the pass to the point,"
            " `ride_s` the ride it would replace, `walk_s` and `walk_m` where a walk was found,"
            " and `refused`: `no_walk`, `not_worth`, `slower`, or null where the ride was cut"
            " there. Null where the route never passes near its end before reaching it."
        ),
    )
    red_crossings: RedCrossingsOut | None = Field(
        default=None,
        description=(
            "What the red-crossing pass did (`core.red_crossings`): where the crossing search"
            " did not run over the whole route, the way round the red junctions, then the"
            " orange ones, still on it, stretch by stretch and then one by one. Null where the"
            " pass did not run (the search covered the route, a loop, a first route, a followed"
            " or drawn line, a Mass Ride) and on the routes to choose from."
        ),
    )
    bends: BendsOut | None = Field(
        default=None,
        description=(
            "What the round off sharp bends did (`core.bend_round`), where the request's"
            " `bend_weight` is over 0; null elsewhere."
        ),
    )
    winding: WindingOut | None = Field(
        default=None,
        description=(
            "What the winding-trail round did on Group Ride and Fast (`core.winding_round`,"
            " hunt 4 P4-1): the route's winding trails read at LTS 3 and the router asked once"
            " more without them. Null where it did not run (other ride types, a first route,"
            " a followed or drawn line, trails off)."
        ),
    )
    fit_round: FitRoundOut | None = Field(
        default=None,
        description=(
            "What the fit round did (`core.fit_round`, route-fitness review 2026-12-10): a"
            " private drive or long unnamed service road ridden through, unknown surface on a"
            " service road or track under Road Bike, and rough unpaved path on a ride that is"
            " not Gravel, Mountain Bike or Mountain Goat, each priced and the router asked once"
            " more without it. Null where it did not run (a first route, a followed or drawn"
            " line, a climb seek, a Mass Ride, a walk or a run)."
        ),
    )
    steep_round: SteepRoundOut | None = Field(
        default=None,
        description=(
            "What the steep round did (`core.steep_round`): where the hills slider is well"
            " toward avoid (Cargo, Tandem, Group Ride, Calm, a classic share bike), the"
            " route's very steep climbs (past 8% for 100 m) asked round, to within 50 m of the"
            " route's ends. Null where it did not run."
        ),
    )
    novice_round: NoviceRoundOut | None = Field(
        default=None,
        description=(
            "What Calm's round past a busy stretch that cannot be walked did"
            " (`core.novice_walks.settle`). Null where it did not run (other ride types, a"
            " first route, a followed or drawn line)."
        ),
    )
    graph_fallback_from: str | None = Field(
        default=None,
        description=(
            "The ride type's own graph where the plan was not made on it (it is not being"
            " served, or its router did not answer); `variant` is the graph that answered."
            " Null where the plan was made on its own graph."
        ),
    )
    fast_direct: FastDirectOut | None = Field(
        default=None,
        description=(
            "What a Fast ride at its own traffic position weighed beside its own route"
            " (`routing._fast_direct`, `presets.fast_direct_reading`): the most direct end of"
            " the slider and, where that lost or won only by paying for busy road, the"
            " position halfway; of two that win, the larger margin (`saved_s` less"
            " `needed_s`) is taken. Null on any other plan (another ride type, a moved"
            " slider, a first route, a followed or drawn line)."
        ),
    )
    # The route in words, stretch by stretch (OWNER-DECISIONS 220). Additive:
    # absent or null where it could not be built.
    description: list[DescriptionEntryOut] | None = None
    # The same route with stretches under a quarter of a mile merged into their
    # neighbours (OWNER-DECISIONS 226): never fewer busy stretches or flagged
    # junctions, never across a stop. Both lists are sent so the client switches
    # without a second request and the merged sentences are worded in one place.
    description_overview: list[DescriptionEntryOut] | None = None
    moved_points: list[MovedPointOut] = Field(default_factory=list)
    fronted_points: list[int] = Field(
        default_factory=list,
        description=(
            "v0.41.0: the indices into `points` asked on the bike way or street beside a"
            " last-resort sidewalk, or on the street a building fronts, not where they were put,"
            " or that would be but for `exact_points` (Plan's Exact spot box shows on these)."
            " Not told to the rider."
        ),
    )
    point_notes: list[PointNoteOut] = Field(default_factory=list)
    walk_in: WalkInOut | None = None
    # The Avoid-rated junctions it passes, in route order (FOLLOWUP-ISECT-AVOID, 307-310),
    # and the notice the panel shows first and announces (335). Additive: empty and null
    # where it passes none, which is nearly always (the list ships empty).
    avoid_junctions: list[AvoidJunctionOut] = Field(default_factory=list)
    avoid_notice: str | None = Field(
        default=None,
        description=(
            '"This route goes through an Avoid-rated junction: <name>, <reason>." (335);'
            " null where it passes none."
        ),
    )
    # A Mass Ride's rider-marked hazards it passes, in riding order (FOLLOWUP-MASSRIDE-MAP
    # part 3, 325). Additive: null on every other ride type, empty where it passes none.
    mass_hazards: list[MassHazardSpanOut] | None = None
    # A Mass Ride's road capacity for its ride size and its corkers. Additive: null on every
    # other ride type.
    mass_capacity: MassCapacityOut | None = None
    # The known hazards it rides (v0.10.0; cobbles, rails, ATV trails, ferries), in riding order.
    # Additive: empty where it rides none or the table predates them.
    road_hazards: list[RoadHazardSpanOut] | None = None
    # Its ferries. Additive: null where it rides none and none was left out.
    ferries: FerriesOut | None = None
    # The scenic designations it rides (v0.12.3; rustic roads, byways, the East Coast
    # Greenway, US Bicycle Routes), in riding order. Additive: empty where it rides none.
    scenic_roads: list[ScenicSpanOut] | None = None
    # The rated mountain-bike trails it rides (2026-11-07), in riding order, for the ride's
    # stress ribbon. Additive: empty where it rides none, null from an older answer.
    trail_levels: list[TrailLevelSpanOut] | None = None
    trail_blazes: list[TrailBlazeSpanOut] | None = None
    # Steep grades (v0.12.5), in riding order, on a Mass Ride, Novice and Nervous, Cargo or
    # Tandem ride, and downhill on an E-bike (v0.28.0). Additive: null on every other ride
    # type, empty where there are none.
    steep_grades: list[SteepGradeOut] | None = None
    # Planned for possible ice or snow (2026-12-06). Additive: null where the plan was not
    # asked with `ice`; on a walk its `spots` are null (weighed, not listed).
    ice: IceOut | None = None
    # What riders' snow and ice reports from today or yesterday on the route read by themselves
    # (core.winter_reports, 2026-12-06). Additive: null with none.
    winter_reports: Literal["possible", "likely"] | None = None
    # The Mountain Bike ride type's reading of the route (slice 6). Additive: null on every
    # other ride type.
    mtb: MtbOut | None = None
    # The Easy MTB trails switch's reading (2026-11-08). Additive: null with it off.
    easy_mtb: EasyMtbOut | None = None
    # The barriers and steps on the line (backlog 2026-11-12 item 12). Additive: null from
    # an older answer; `data` false where no barrier list is loaded.
    barriers: BarriersOut | None = None
    # Cargo's and Tandem's round off impassable barriers (`core.barriers.settle`). Additive:
    # null on every other ride type.
    barrier_round: BarrierRoundOut | None = None
    # Live work zones (FOLLOWUP-WORKZONES, 341-349). Additive: null where work zones are
    # not running (no refresh stored yet).
    work_zones: WorkZonesOut | None = None
    loop: LoopOut | None = Field(
        default=None, description="Present on a loop: how much of the way back is the way out."
    )
    run: RunOut | None = Field(
        default=None, description="Present on a Run: what it was planned with and what it found."
    )
    effort_m: float | None = Field(
        default=None,
        description=(
            "The route's effort-equivalent distance in metres (OWNER-DECISIONS 262-264): its"
            " length weighted by the grade it rides, for the rider's system weight. Where the"
            " route was read for it (the top of the stress slider)."
        ),
    )


class DodgeOut(Schema):
    """One leave-and-rejoin of a road through side streets (OWNER-DECISIONS 272)."""

    street: str = Field(description="The road the route left and rejoined (lower case).")
    via: list[str] = Field(description="The streets it went through, by name.")
    lon: float
    lat: float
    length_m: float = Field(description="How far the dodge went, metres.")
    action: str | None = Field(
        description=(
            "`removed` (the main road's stretch replaced it), `kept`, `skipped` (no weave:"
            " not checked) or `unchecked` (the pass stopped first)."
        )
    )
    reason: str | None = Field(
        description=(
            "Why: `no_stress_gain` (removed), `stress` (it avoids enough), `top` (it avoids"
            " LTS 4, Avoid or a red junction), `longer`, `hills`, `events`, `no_route`,"
            " `no_splice`, `no_exclusion` or `untraceable` (kept); `short` (under 50 m) or"
            " `straight` (fewer than two turns) (skipped)."
        )
    )
    avoided_m: float | None = Field(
        description="The higher-stress metres the dodge avoids against the main road."
    )
    needed_m: float | None = Field(
        description=(
            "What it had to avoid to be kept: 0.25 mi plus 80 m a turn past two; at the"
            " top of the stress slider, more than 50 m whatever the turns."
        )
    )
    turns_saved: int | None = Field(description="Turns the main road saves over the dodge.")
    extra_m: float | None = Field(
        description="Metres the dodge adds over the main road (negative: it is shorter)."
    )


class RedCrossingsOut(Schema):
    """The red-crossing pass (`core.red_crossings.settle`, the owner, 2026-11-08: "It's
    taking people onto dangerous intersections.")."""

    reds: int | None = Field(
        description="The red junctions on the route it read; null where it could not read it."
    )
    decision: Literal["kept", "avoided"] = Field(
        description="`avoided`: the way round was taken; `kept`: the route stands."
    )
    limited: str | None = Field(
        description=(
            "Why it stopped short: `time` (out of the plan's time), `time_orange` (out of time"
            " after every red; only oranges left), `asks` (its most router calls made, or its"
            " own time spent), `unread` (the route or the way round could not be read),"
            " `no_route` (the router has no way round) or `error`; null where it ran."
        )
    )
    reds_after: int | None = Field(
        description="The red junctions on the way round; null where none was read."
    )
    busy: int | None = Field(
        default=None,
        description=(
            "The busy crossings on the route it read, and on each way round it took: the reds,"
            " and where no search ran the orange ones (LTS 3 or worse) too; null where it"
            " could not read it."
        ),
    )
    asked: int = Field(
        default=0,
        description=(
            "The busy crossings it asked a way round, alone or with the others on their"
            " stretch, once the router answered."
        ),
    )
    avoided: int = Field(default=0, description="The busy crossings it took a way round.")
    unasked: int | None = Field(
        default=None,
        description=(
            "The busy crossings left that it never asked round; null where the route was not read."
        ),
    )
    lts4_refused: int = Field(
        default=0,
        description=(
            "Calm: the ways round refused because, after their walks, they"
            " leave more real LTS 4 or worse ridden than the route kept (LTS 4 as Avoid)."
        ),
    )


class WindingAskOut(Schema):
    """One route the winding-trail round weighed (`core.winding_round.settle`), with the
    figures that decided (`winding_round.ask_figures`)."""

    kind: Literal["winding", "run", "paths", "dirt", "roads"] = Field(
        description=(
            "`winding`: asked with points on every winding trail excluded (Road Bike, Fast);"
            " `run`: on the longest winding run alone, after a refusal; `paths`: on Group"
            " Ride, on the shared paths and unpaved ways; `dirt`: on the unpaved ways alone;"
            " `roads`: the rider's own request asked on the roads-only graph."
        )
    )
    refused: str | None = Field(default=None, description="As `refused`; null where taken.")
    lts4_added_m: float | None = Field(
        default=None,
        description=(
            "Its rated LTS 4 and Avoid metres over the route's, each LTS 3.5 metre counted as"
            " half a metre (not what the trade counts: `real_lts4_added_m`)."
        ),
    )
    length_m: float | None = Field(default=None, description="The length of the route asked for.")
    kept_length_m: float | None = Field(
        default=None, description="The length of the route it was weighed against."
    )
    removed_m: float | None = Field(
        default=None,
        description="The priced metres (winding trail; Group Ride: path, unpaved) it takes off.",
    )
    real_lts4_added_m: float | None = Field(
        default=None,
        description="The LTS 4, 4.5 and Avoid metres it adds as rated: what the trade counts.",
    )
    lts4_allowed_m: float | None = Field(
        default=None,
        description=(
            "The most the trade allowed it to add: `removed_m` over 10 on Group Ride, over 20"
            " on Road Bike and Fast (our defaults, unmeasured), never under 1 m."
        ),
    )
    lts3_added_m: float | None = Field(
        default=None, description="Its LTS 3 metres (hill-weighted) over the route's."
    )
    reds_added: int | None = Field(
        default=None,
        description=(
            "The red junctions it has more than the route it was weighed against (negative:"
            " fewer); null where they have as many. With `red_price_s` and `score_better_s`."
        ),
    )
    red_price_s: float | None = Field(
        default=None,
        description=(
            "What the score charged each of them: the plan's price for a red junction, seconds"
            " of quiet riding (150 s at the traffic tolerant end of the slider to 1,500 s at"
            " the calm end, the owner's)."
        ),
    )
    score_better_s: float | None = Field(
        default=None,
        description=(
            "The cost seconds it scores better by with that price on and the priced metres"
            " read at the round's price (negative: worse, refused `score`)."
        ),
    )


class BendsOut(Schema):
    """The round off sharp bends (`core.bend_round.settle`)."""

    lost_s: float | None = Field(
        default=None, description="Seconds the route lost slowing for bends, after the round."
    )
    asked: bool = Field(default=False, description="Whether the router was asked round them.")
    taken: bool = Field(default=False, description="Whether its route replaced the plan's.")
    refused: str | None = Field(
        default=None,
        description=(
            "Why it did not: `score`, `lts4`, `avoid`, `busier`, `through` (a private drive),"
            " `ceiling`, `loop` or `searched`."
        ),
    )
    limited: str | None = Field(
        default=None,
        description="Why no route was weighed: `untraced`, `no_way_round`, `time` or `table`.",
    )


class WindingOut(Schema):
    """Group Ride's and Fast's winding-trail round (`core.winding_round.settle`; asked "Should
    Group Ride and Fast pay for winding trails the way Road Bike does?", the owner, 2026-11-09:
    "yes")."""

    winding_m: float = Field(
        description=(
            "Metres of winding trail on the route the round kept; on Group Ride, of every"
            " shared path and unpaved way, which its round reads at LTS 3 too."
        )
    )
    asked: bool = Field(description="Whether the router was asked again without them.")
    taken: bool = Field(description="Whether the route asked for replaced the plan's.")
    limited: str | None = Field(
        description=(
            "Why it stopped short: `time`, `untraced`, `no_way_round` or `table`; null where"
            " it ran."
        )
    )
    refused: str | None = Field(
        default=None,
        description=(
            "Why the last route asked for was not taken (on Group Ride the second ask, where"
            " the first was taken): `score` (no better with the priced metres read at LTS 3),"
            " `lts4` (more real LTS 4 than the trade allows: `asks`), `avoid`,"
            " `busier` (the Traffic-wins guard), `ceiling`, `loop` or `searched` (it would"
            " undo a search's route); null where it was taken or none was read."
        ),
    )
    lts4_added_m: float | None = Field(
        default=None,
        description=(
            "That route's (on Group Ride the second ask's, where the first was taken) rated"
            " LTS 4 and Avoid metres over the route's it was asked to replace; null where none"
            " was read."
        ),
    )
    roads: str | None = Field(
        default=None,
        description=(
            "Group Ride's road route, the plan asked on the roads-only graph and weighed by"
            " the same tests: `taken`, a refusal as `refused`'s, `same`, `refused` (the router"
            " had none), `time` or `untraced`; null where it was not asked."
        ),
    )
    asks: list[WindingAskOut] | None = Field(
        default=None,
        description="Every route the round weighed, in order, with the figures that decided.",
    )


class FastCandidateOut(Schema):
    """One more direct route Fast weighed against its own (`presets.fast_direct_reading`)."""

    position: int = Field(description="The traffic slider position it was planned at.")
    skipped: str | None = Field(
        description=(
            "Why it was not weighed: `failed` (no plan) or `unrated` (stretches it could not"
            " rate); null where it was."
        )
    )
    saved_s: float | None = Field(
        default=None, description="Seconds it saves door to door against the ride's own route."
    )
    added_busy_m: float | None = Field(
        default=None,
        description=(
            "Metres of LTS 4 and up it adds, weighted by level: LTS 4 as 1, LTS 4.5 as 1.25,"
            " Avoid as 1.5; a sidewalk rated LTS 4 and up, in a run of sidewalk over 100 m, as"
            " Avoid."
        ),
    )
    needed_s: float | None = Field(
        default=None,
        description=(
            "Seconds it had to save: a minute, and for each unbroken busy run 4 minutes for"
            " its first weighted mile, 6 for its second and 8 for each mile past, less the"
            " ride's own route's and the first quarter mile's worth."
        ),
    )
    wins: bool | None = Field(
        default=None,
        description=(
            "Whether it saved that much and added no more than a quarter mile of Avoid road"
            " (`road_avoid_added_m`)."
        ),
    )
    avoid_added_m: float | None = Field(
        default=None,
        description=(
            "Metres it adds over the ride's own route at the run price's Avoid weight: Avoid"
            " road, and such a sidewalk."
        ),
    )
    road_avoid_added_m: float | None = Field(
        default=None,
        description=(
            "Of `avoid_added_m`, the metres of road rated Avoid: what the quarter-mile cap"
            " reads (`avoid_cap_m`). Sidewalk a Fast rider uses is charged by the run price"
            " in `needed_s`, not capped."
        ),
    )
    avoid_cap_m: float | None = Field(
        default=None,
        description="The cap `road_avoid_added_m` is held to, metres (a quarter mile).",
    )
    sidewalk_avoid_added_m: float | None = Field(
        default=None,
        description=(
            "Of `avoid_added_m`, the metres that are sidewalk rated LTS 4 in a run of sidewalk"
            " over 100 m."
        ),
    )
    refused: str | None = Field(
        default=None,
        description=(
            "The test that refused it: `time` (it did not save `needed_s`), `ice` (it would"
            " have, but for the ice price it adds) or `avoid_cap` (it added more than a"
            " quarter mile of Avoid road); null where it wins or was not weighed."
        ),
    )
    ice_added_s: float | None = Field(
        default=None,
        description=(
            "On a plan for ice, the seconds of ice price it pays over the ride's own route,"
            " already taken off `saved_s`: each steep descent by its grade and the plan's"
            " level, bridges and snow."
        ),
    )
    steep_added_m: float | None = Field(
        default=None,
        description=(
            "On a plan for ice, the metres of very steep descent (8% or more) it rides more"
            " than the ride's own route. Priced in `ice_added_s`; it refuses nothing itself."
        ),
    )
    off_sidewalk: bool = Field(
        default=False,
        description=(
            "True on the candidate asked once more at the same position with the long"
            " sidewalk the one before it rode left out, where the quarter-mile cap refused"
            " that one only for such sidewalk."
        ),
    )


class FastDirectOut(Schema):
    """Fast's more direct candidates (`routing._fast_direct`)."""

    taken: int | None = Field(
        description="The position of the candidate answered; null where the ride's own was."
    )
    limited: str | None = Field(
        description=(
            "`time` where a candidate was not planned, or was cut short, for want of time;"
            " else null."
        )
    )
    candidates: list[FastCandidateOut] = Field(
        description="Each candidate planned, the most direct first."
    )
    own: dict | None = Field(
        default=None,
        description=(
            "Where a candidate was answered, the ride's own route it replaced: `distance_m`,"
            " `duration_s` and, on a snow plan, what its snow trail round asked"
            " (`snow_trail_round`)."
        ),
    )


class FitRoundOut(Schema):
    """The fit round (`core.fit_round.settle`)."""

    through_m: float = Field(
        description="Metres of private drive or long unnamed service road ridden through."
    )
    unknown_surface_m: float = Field(
        description="Metres of long service road or track of unknown surface (Road Bike only)."
    )
    rough_m: float = Field(
        description="Metres of rough unpaved way (0 on the dirt ride types and Road Bike)."
    )
    unpaved_m: float = Field(
        default=0.0,
        description=(
            "Metres the map knows are unpaved, rough or not, on Road Bike; on a ride planned at"
            " speed (over 20 km/h, or minding its surface as a cargo bike does), metres of"
            " unpaved path that are not rough; 0 on the others."
        ),
    )
    asked: int = Field(description="How many times the router was asked again.")
    taken: list[str] = Field(
        description=(
            "The kinds whose way round was taken: through, unknown_surface, unpaved, rough."
        )
    )
    limited: str | None = Field(
        description=(
            "Why it stopped short: `time`, `untraced`, `no_way_round` or `table`; null where"
            " it ran."
        )
    )
    refused: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "By kind, why a way round asked for was not taken: `score`, `not_less` (it rides"
            " as much of the kind), `worth` (longer and not worth its miles), `busier`,"
            " `ceiling`, `loop`, `searched` or `through` (it rides more private drive than"
            " the route kept). A way round the private drives that rides none is refused only"
            " on `ceiling`."
        ),
    )
    refused_routes: dict[str, dict[str, dict[str, float]]] = Field(
        default_factory=dict,
        description=(
            "By kind, the figures of the route kept and of the way round refused (`kept`,"
            " `way_round`: length_m, lts3_m, lts4_m, red_m, rough_m, through_m, unpaved_m,"
            " unknown_surface_m), so a retest can read why; where the way round is longer,"
            " `worth` too: `saved_m`, the stress it saves in metres of LTS 3, and `charge_m`,"
            " what its added miles had to save."
        ),
    )
    taken_routes: dict[str, dict[str, dict[str, float]]] = Field(
        default_factory=dict,
        description=(
            "By kind, the same figures where the way round was taken: `replaced`, `taken` and,"
            " where it is longer, `worth`."
        ),
    )
    drive_closed: dict[str, float | str | None] | None = Field(
        default=None,
        description=(
            "Where the route rode a private drive and a way round riding none was found, so"
            " was taken whatever its stress, score or worth (a drive is closed where a way"
            " round exists): `through_m`, the drive the route rode; the way round's `lts4_m`,"
            " `lts3_m` and `added_m` (metres longer, negative where shorter); and `overruled`,"
            " the test that would have refused it (`score`, `not_less`, `worth`, `busier`,"
            " `loop`) or null. Absent where no way round was found: then `through_m` says the"
            " drive ridden."
        ),
    )


class SteepRoundOut(Schema):
    """The steep round (`core.steep_round.settle`)."""

    very_steep_m: float = Field(
        description=(
            "Metres of very steep climb on the route kept, and on a ride type warned of"
            " steep descents its very steep descents of 10% or more."
        )
    )
    rounds: int = Field(description="How many times the router was asked again.")
    taken: bool = Field(description="Whether a way round replaced the plan's route.")
    limited: str | None = Field(
        description=(
            "Why very steep climb is still on the route: `time`, `untraced`, `no_way_round`"
            " (none asked for was better, or no point on the climbs could be excluded) or"
            " `error`; null where there was none or the way round was taken."
        )
    )
    refused: list[dict] = Field(
        default_factory=list,
        description=(
            "Each route asked for and not taken: `ask` (`steep`, `steep_and_red`, `walk_end`),"
            " `reason` (`ends`, `not_fewer`, `through` (it rides more private drive), `score`,"
            " `busier`, `ceiling`, `loop`, `keeps`, `walk_climbs`) and the figures of the route"
            " kept and of the way round (`kept`,"
            " `way_round`: length_m, very_steep_m, lts3_m, lts4_m, reds, score_s, walk_m, and"
            " push_s, what its very steep climbs cost pushed over the score, seconds of flat"
            " riding, on Cargo without assist); on `busier`, `busier_m` (how much busier,"
            " metres of LTS 3) and `push_saved_m` (the pushing saved, flat metres), which"
            " were weighed."
        ),
    )
    took: dict | None = Field(
        default=None,
        description=(
            "Where a way round was taken: the `ask` taken last, and the same figures of the"
            " route it `replaced` and the one `taken`; else null."
        ),
    )
    also_red: str | None = Field(
        default=None,
        description=(
            "`asked` where a way round refused on the score or as busier rode a red junction"
            " the route does not, and was asked once more with that left out too; `taken`"
            " where that route was taken; else null."
        ),
    )
    walk_end: str | None = Field(
        default=None,
        description=(
            "`asked` where a very steep stretch within 300 m of an end had no way round and"
            " that end was asked once as anywhere within 300 m of the point, the rest"
            " walked; `taken` where that route was taken; else null."
        ),
    )
    left: dict | None = Field(
        default=None,
        description=(
            "The steepest very steep stretch still on the route answered (from_m, to_m,"
            " direction, grade_pct), which the app says to the rider; null where none is."
        ),
    )
    stopped: str | None = Field(
        default=None,
        description=(
            "Why the rounds ended before all three were asked: `taken` (the route taken has"
            " no very steep stretch), `last_ask_has_none` (the route asked last was refused"
            " and has none to look round), `no_new_point`, `ends`, `no_way_round`,"
            " `untraced`; null where every round was asked or nothing was."
        ),
    )


class NoviceRoundOut(Schema):
    """Novice's round past a busy stretch that cannot be walked (`novice_walks.settle`)."""

    unwalked_m: float = Field(
        description="Metres of real LTS 4 or worse on the plan's route that no walk covers."
    )
    asked: bool = Field(description="Whether the router was asked again without them.")
    taken: bool = Field(description="Whether the route asked for replaced the plan's.")
    limited: str | None = Field(
        description="Why it stopped short: `time`, `untraced`, `no_way_round` or `error`."
    )
    refused: str | None = Field(
        default=None,
        description=(
            "Why the route asked for was not taken, the first test it failed: `gain` (under"
            " 80 m less LTS 4 ridden), `lts3` (more LTS 3 added than LTS 4 removed), `through`"
            " (it rides more private drive than the route kept),"
            " `junctions` (more junction cost, a real red junction at its price, than the"
            " LTS 4 taken off allows), `ceiling` (past the"
            " ride type's length ceiling) or `loop`; null where it was taken or not asked."
        ),
    )
    refused_route: dict[str, float] | None = Field(
        default=None,
        description=(
            "The figures of the route asked for and not taken: length_m, unwalked_m,"
            " lts4_ridden_m, lts3_m, junction_m (junction cost as Calm reads it), reds, and"
            " junction_allowed_m (the junction cost the LTS 4 it takes off allowed) and,"
            " where its junctions were read, junction_added_m (what it adds, each real red"
            " junction added at red_price_m at least). junction_m and reds are left out"
            " where it was refused before its junctions were read (`gain`, `lts3`)."
        ),
    )
    taken_route: dict[str, float] | None = Field(
        default=None,
        description="The same figures for a route asked for and taken, beside `route`.",
    )
    route: dict[str, float] | None = Field(
        default=None,
        description="The plan's own route's figures beside `refused_route` or `taken_route`.",
    )
    direct: dict | None = Field(
        default=None,
        description=(
            "Where the route was past 1.5 times the most direct one, that route read with its"
            " walks (`novice_walks.direct_instead`): `taken`, `refused` (the first test the"
            " direct route failed: `through` (it rides more private drive), `unwalked`, `lts4`,"
            " `junctions` or `worth`), `limited`,"
            " the two routes' figures (`route`, `direct`), and what the longer one saves and"
            " must save (`saved_m`, `charge_m`, metres of LTS 3). Where the direct route was"
            " refused and a middle route was read (the calmest of the ride's routes at busier"
            " slider positions within 1.5 times the direct one), `middle`: its figures, `at`"
            " (the position), `refused`, `saved_m`, `charge_m`, `limited`, `asked` (the"
            " positions the router was asked at), `within_m`, and `why` where no middle route"
            " was read: `time`, `no_answer`, `none_fits` (every route asked is longer than"
            " `within_m`), `no_rung` (no busier position to ask) or `same_route` (the direct or"
            " the plan's own again); `taken_route` says"
            " which was taken, `direct` or `middle`. A route refused `unwalked` from its trace"
            " alone has `walks_asked` false and no junction figures. Null within that line."
        ),
    )


class DodgesOut(Schema):
    """What the pass that takes out pointless side-street dodges did (`core.dedodge`,
    OWNER-DECISIONS 272). `limited` says why it stopped short: `time` or `checks`."""

    found: int
    removed: int
    kept: int
    skipped: int = Field(
        default=0, description="Found and not checked: under 50 m, or fewer than two turns."
    )
    checked: int
    saved_m: float = Field(description="The metres the replacements took off the route.")
    limited: str | None
    items: list[DodgeOut]


class RunOut(Schema):
    """A Run's planning (`core.run_plan`)."""

    pace_kmh: float = Field(description="The pace on the flat it is timed at, km/h.")
    dark: bool = Field(
        description=(
            "Planned after dark (its start or its estimated or planned finish between civil"
            " dusk and civil dawn, or the Night ride time): lit ways favoured."
        )
    )
    trail_m: float = Field(description="Metres on trails, park paths and tracks.")
    signals: int = Field(description="Signalled crossings on the way, each a wait for the light.")
    target_distance_m: float | None = Field(
        default=None,
        description=(
            "The rider's target, metres: from a start alone, a loop about that long; with stops"
            " placed, as Trailmaxxing's, the most trail at or under it."
        ),
    )
    fits: bool | None = Field(
        default=None, description="Whether the run is at or under its target (null: no target)."
    )


class LoopOut(Schema):
    """What a loop's way back shares with its way out (OWNER-DECISIONS 266)."""

    overlap_pct: float | None = Field(
        default=None,
        description="Percent of the way back, by length, on a way the way out also rides.",
    )
    shared_m: float | None = None
    return_m: float | None = None
    excluded: int = Field(default=0, description="Points along the way out the way back avoided.")
    tried: int = Field(default=0, description="Routes asked for the way back.")
    same_way: bool = Field(
        default=False,
        description=(
            "The rider asked to come back the same way (`out_and_back`): nothing was avoided."
        ),
    )
    fallback: str | None = Field(
        default=None,
        description=(
            "`out_and_back` where the way back is the way out whatever is avoided (one corridor:"
            " the router's own route is kept); `time`, `untraceable` or `points` where it could"
            " not be tried (`time` also where the time ran out before a way back was found)."
        ),
    )
    refused: dict[str, int] = Field(
        default_factory=dict,
        description=(
            "Why each way back asked for was passed over, a count by reason: `no_route` (the"
            " router had none), `too_long`, `unread` (its junctions could not be read),"
            " `through` (it rides a private drive the router's own does not), `spur` (it"
            " doubles back), `shared` (it shares 90% or more of the way out) and `ranked`"
            " (another way back ranked before it)."
        ),
    )


class CorridorOut(Schema):
    name: str | None = Field(
        default=None, description="The way it takes through the middle, or null unnamed."
    )


class CandidateOut(RouteBody):
    """Another route to choose from (OWNER-DECISIONS 265): a whole route body of its own,
    so the client draws and describes it as it does the answer."""

    rank: int = Field(description="2 or more: its place in the order of the stress levels.")
    over_target_m: float | None = Field(
        default=None,
        description=(
            "How far past the rider's target distance this route is, in metres (0 within it;"
            " null with no target), OWNER-DECISIONS 271."
        ),
    )
    corridor: CorridorOut | None = Field(
        default=None,
        description=(
            "Another calm corridor through the middle, named for its way there; null on other"
            " routes."
        ),
    )


class AvoidAlternateOut(RouteBody):
    """The best route round the Avoid-rated junctions the answer passes, however much
    longer (335): a whole route body of its own."""

    extra_distance_m: float = Field(description="How much longer than the answer, metres.")
    extra_duration_s: float = Field(description="How much longer than the answer, seconds.")
    bikeshare: BikesharePlanOut | None = Field(
        default=None,
        description=(
            "Bikeshare only: the answer's walks and docks around this way round, its ride and"
            " totals its own, so it is shown in place of the ride leg with the operator's credit."
        ),
    )


class ClosureThroughOut(RouteBody):
    """The standard way through the closures the answer goes round (v0.8.2): a whole route
    body of its own, drawn beside the answer, which Ride follows where the rider takes it."""

    extra_distance_m: float = Field(description="How much longer than the answer, metres.")
    extra_duration_s: float = Field(description="How much longer than the answer, seconds.")
    closure_ids: list[str] = Field(
        description="The closures (`work_zones.closures[].id`) it goes through."
    )


class TransitStepLiveOut(Schema):
    text: str = Field(
        description='"Live: Red Line toward Shady Grove in 3 min, 11 min."; "Live: bus 52 in 4 min,'
        ' 13 min."'
    )
    minutes: list[int]
    lines: list[str] = Field(
        default_factory=list,
        description="Each of `minutes`' own line, in step: lines that share the tracks to the"
        " step's last stop all count. Empty for a bus.",
    )
    source: Literal["live"] = "live"


class TransitAlertOut(Schema):
    """An incident for a one-line headline ("Red Line: single tracking, delays"), its text one tap
    away (core.alert_words)."""

    text: str = Field(description="WMATA's own words, whole.")
    lines: list[str] = Field(description='The trip\'s lines it is about: ["Red Line"].')
    kinds: list[str] = Field(
        description="What it is about: `no_service`, `closed`, `shuttle_buses`, `single_tracking`,"
        " `delays`. Empty: not sure, and `keep` is the whole text."
    )
    keep: list[str] = Field(
        description="WMATA's sentences to show without a tap, as written: a closure or a cut in"
        " service, or one whose meaning is not sure."
    )


class TransitLiveOut(Schema):
    warnings: list[str] = Field(
        description='Elevators out where your bike needs one: "Elevator out at X: carry your'
        ' bike on the stairs."'
    )
    alerts: list[str] = Field(description="WMATA's rail incidents on the lines used.")
    alert_items: list[TransitAlertOut] = Field(
        default_factory=list, description="The same incidents, in `alerts`' order, for a headline."
    )
    credit: str = Field(description='"Data: WMATA".')
    as_of: str = Field(description="When WMATA was read, local ISO time.")


class TransitStopOut(Schema):
    name: str
    point: list[float] = Field(description="[lon, lat]")
    after_s: int = Field(
        description="Seconds after leaving the step's first stop, as scheduled (the timetable's"
        " run times, scaled to the step's own ride time)."
    )


class TransitTowardOut(Schema):
    line: str = Field(description='"Orange Line".')
    toward: str = Field(description='Where it is signed to, its last stop: "New Carrollton".')


class TransitStepOut(Schema):
    mode: Literal[
        "ride",
        "take",
        "bikeshare",
        "walk",
        "enter",
        "exit",
        "metro",
        "rail",
        "light-rail",
        "subway",
        "bus",
        "ferry",
    ] = Field(
        description=(
            "`ride` your own bike; `take` walk to a bikeshare dock and take a bike; `bikeshare`"
            " ride it and dock it; `walk`; `enter` and `exit` a station or a ferry; and a transit"
            " leg by its system's mode: `metro` (WMATA), `rail` (MARC), `light-rail`, `subway`,"
            " `bus`, `ferry`."
        )
    )
    system: str | None = Field(
        default=None, description='A transit leg\'s system, by name: "Metro", "MARC".'
    )
    departs: str | None = Field(
        default=None,
        description=(
            'An infrequent service (over 15 min apart), or one WMATA predicts (`source` "live"):'
            ' the departure taken, "7:42 am".'
        ),
    )
    source: Literal["scheduled", "live"] | None = Field(
        default=None,
        description=(
            "A transit step's departure: \"live\", WMATA's next train or bus that the rider"
            " reaches the stop in time for (a plan for now; the time on board stays the"
            ' timetable\'s); else "scheduled". Null off transit.'
        ),
    )
    text: str = Field(description="The step in one sentence, US units first, for reading aloud.")
    seconds: int = Field(description="The step's time, without the wait.")
    wait_s: int = Field(
        description="The wait before it: for a service every 15 min or less, half the headway"
        " (a rider who does not time the trip); for a less frequent one, or one timed live, the"
        " time to spare between reaching the stop and the departure taken (`departs`)."
    )
    to: str | None = Field(description="Where the step ends, by name; null: no name.")
    lines: list[str] = Field(description="Metro lines or bus routes that run it.")
    line: str | None = Field(
        default=None, description="The line of the departure taken, where the step names one."
    )
    with_bike: bool = Field(description="Your own bike goes too (the elevator, the rack).")
    elevator: bool | None = Field(
        default=None, description="`enter` and `exit`: by the elevator. Null: an older plan."
    )
    first_train: str | None = Field(
        default=None,
        description='Before the line opens: its first train, "5:12 am". Null otherwise.',
    )
    bike: BikeName | None = Field(default=None, description="`take`: the bike taken.")
    counted_now: bool = Field(
        default=False,
        description="`take`: the dock's bikes are counted now, but taken later in the trip.",
    )
    parks_bike: bool = Field(
        default=False,
        description=(
            "Your own bike is locked up here, at the station or stop: a train or bus on the way"
            " takes none (`parked_note` of the option). The steps after it are without it."
        ),
    )
    route_line: bool = Field(
        description="This step is the answer's route line (its geometry is the body's)."
    )
    coordinates: list[list[float]] = Field(
        description=(
            "[lon, lat] for the map: Metro and bus through their stops, walks straight, the far"
            " end's ride as routed; empty for the route line's own step."
        )
    )
    stops: list[TransitStopOut] | None = Field(
        default=None,
        description=(
            "A transit step's stops in order, the one boarded and the one left included, for"
            " stop-by-stop directions (2026-11-02). Null off transit."
        ),
    )
    toward: str | None = Field(
        default=None,
        description='A transit step\'s way, by its last stop: "Shady Grove". Null off transit.',
    )
    towards: list[TransitTowardOut] | None = Field(
        default=None,
        description=(
            "Every train or bus that makes a transit step, by line and where it is signed to"
            ' ("Orange Line" to "New Carrollton", "Silver Line" to "Downtown Largo"), from the'
            " services running then. Null off transit."
        ),
    )
    every_min: int | None = Field(
        default=None,
        description="A frequent transit step's headway, minutes; null: it runs by the timetable.",
    )
    turns: list[WalkTurnOut] | None = Field(
        default=None,
        description=(
            "A walk's turns in order, where it was routed in time, for turn-by-turn on foot"
            " (2026-11-02). Null otherwise."
        ),
    )
    stress_spans: list[StressSpanOut] | None = Field(
        default=None,
        description=(
            "A ride after the route line (own bike or share bike), routed as the route line"
            " is: its sections by traffic stress along `coordinates`, in the form of the"
            " body's `stress_spans`. Null where it was not routed in time (a plain line)."
        ),
    )
    distance_m: float | None = Field(
        default=None,
        description="A ride after the route line, routed: its length, metres. Null otherwise.",
    )
    climb_m: float | None = Field(
        default=None, description="That ride's climb, metres, as the body's `climb_m`."
    )
    descent_m: float | None = Field(
        default=None, description="That ride's descent, metres, as the body's `descent_m`."
    )
    profile: ProfileOut | None = Field(
        default=None,
        description=(
            "That ride's elevation profile, as the body's `profile`, so the trip's chart and"
            " climbs cover every ride. Null where it was not routed in time."
        ),
    )
    live: TransitStepLiveOut | None = Field(
        default=None,
        description=(
            "A Metro step's next trains, or a Metrobus step's next buses, its way now, from"
            " WMATA (core.transit_live, core.wmata_bus)."
        ),
    )


class TransitOptionLegOut(Schema):
    mode: Literal[
        "walk", "ride", "bikeshare", "metro", "rail", "light-rail", "subway", "bus", "ferry"
    ]
    system: str | None = Field(default=None, description='A transit leg\'s system: "Metro".')
    lines: list[str] = Field(description='Its lines or routes: ["Red Line"], ["C53"].')
    minutes: int


class TransitOptionOut(Schema):
    key: str = Field(description="Send as `transit_option` on POST /api/route to plan it.")
    label: str = Field(
        description='The option in a few words: "Ride, Metro to X (Orange Line), ride".'
    )
    total_s: int
    minutes: int
    direct: bool = Field(description="Riding the whole way (on bikeshare: dock to dock).")
    walk: bool = Field(
        default=False,
        description=(
            "Walking the whole way (Bikeshare + 🚶🚆🚌, where walking is the quickest or the"
            " trip is under 1 mi (1.6 km))."
        ),
    )
    hop: bool = Field(
        default=False,
        description=(
            "Calm's hop past the busy stretch (v0.11.0, `novice_hop`): boards near"
            " where it begins and gets off near where it ends."
        ),
    )
    chosen: bool = Field(description="The option this answer plans.")
    busy_m: float | None = Field(
        default=None,
        description=(
            "Its rides' metres on busy roads (LTS 3 and up), said with its time (Stephen,"
            ' 2026-10-21: "arrive in X min with x mi of busy roads"); the options are ranked'
            " by their time with that riding and their junction waits counted again, so the"
            " list need not be in order of time. Null where a ride's roads are not known."
        ),
    )
    ride_m: float | None = Field(
        default=None,
        description="Its rides' metres, an estimate where not routed. Null: an older plan.",
    )
    elevator_out: bool = Field(
        default=False,
        description=(
            "It takes the rider's own bike through a Metro station whose elevators are all out:"
            " ranked 15 min down, its time unchanged; the row shows the outage (Stephen,"
            " 2026-10-21)."
        ),
    )
    parked_at: str | None = Field(
        default=None,
        description=(
            "Own Bike + 🚆🚌, where a train or bus on the way takes no bike (a ban by day or hour,"
            " a bus with no rack): the station or stop the bike is left at, by name; the rest is"
            " on foot, and by bikeshare where that is quicker. At most one option; ranked 10 min"
            " down, its time unchanged. Null: the bike goes the whole way."
        ),
    )
    parked_note: str | None = Field(
        default=None,
        description='Its flag, to show with it: "No bikes on this train: park yours at Paoli."',
    )
    legs: list[TransitOptionLegOut] = Field(
        default_factory=list,
        description=(
            'Its legs compactly, for its row ("🚶 4 min · 🚲 12 min · 🔴 18 min"): walks and'
            " rides with the station's way in or out, a transit leg with its wait."
        ),
    )


class TransitDepartureOut(Schema):
    """The chosen trip's first infrequent departure (the owner, 2026-10-12: "make it clear when
    the next departure would be and if cutting it close, put a timer")."""

    step: int = Field(description="Its index in `steps`.")
    system: str
    vehicle: str = Field(description='"the MARC Penn Line"')
    board_at: str | None = Field(description="The stop boarded, by name.")
    departs: str = Field(description='"7:42 am"')
    departs_at: str = Field(description="ISO 8601, local time with its offset.")
    arrive_at: str = Field(description="When the rider reaches the stop, as planned.")
    next: str | None = Field(description="The departure after it, or null within the hour.")
    next_at: str | None
    next_line: str | None = Field(
        default=None, description='The next one\'s line, where it is another: "Silver Line".'
    )
    spare_s: int = Field(description="Time to spare at the stop, as planned.")
    close: bool = Field(description="Under 5 minutes to spare: Go shows a countdown.")
    planned_at: str = Field(description="The moment the plan is for.")
    point: list[float] | None = Field(description="[lon, lat] of the stop, for the map's label.")
    label: str = Field(description='The map\'s label: "MARC 7:42 am · 6 min spare".')
    source: Literal["scheduled", "live"] = Field(
        default="scheduled", description='"live" where WMATA predicts the departure.'
    )


class TransitOut(Schema):
    """A transit ride type's trip (`core.transit`): scheduled, with WMATA's predicted
    departures on a plan for now (`core.transit_live`)."""

    mode: Literal["bike-transit", "bikeshare-transit", "walk", "walk-transit", "run"]
    key: str = Field(description="The chosen option's key.")
    asked_gone: bool = Field(
        default=False,
        description=(
            "The trip asked for (`transit_option`) is no longer one of the options (no longer"
            " scheduled, or its departure missed): the best is chosen in its place."
        ),
    )
    stop_steps: list[int] = Field(
        default_factory=list,
        description=(
            "A trip with stops: the index in `steps` where each trip after a stop begins (each"
            " stop starts a new trip, planned to leave as the one before arrives). Empty: none."
        ),
    )
    direct: bool = Field(description="The chosen option is riding the whole way.")
    total_s: int
    minutes: int
    summary: str = Field(
        description=(
            '"About N min door to door, scheduled.", or "..., with live departures." where'
            " `live_times`."
        )
    )
    bike_only_s: int | None = Field(description="Riding the whole way, for comparison.")
    comparison: str | None
    riding_quicker: bool = Field(description="Riding the whole way is at least as quick.")
    options: list[TransitOptionOut] = Field(
        description=(
            "The options, quickest first (the owner, 2026-10-12): riding the whole way always,"
            " and the quickest transit trip of each kind."
        )
    )
    steps: list[TransitStepOut]
    notes: list[str]
    note_kinds: list[str] = Field(
        default_factory=list,
        description=(
            "Each of `notes`' kind, in the same order: `idle` a line not running, or"
            " one that bars bikes and the trip does not take, `rule` a bike rule on board, `dock`"
            " a dock counted now, `times` where the times are from, `warning` anything else."
            " A note past the end of this list is a `warning`."
        ),
    )
    day_type: Literal["weekday", "saturday", "sunday"]
    band: str | None
    holiday: bool
    bike_blackout: bool = Field(
        description=(
            "Own Bike + 🚆🚌 on a Metro blackout date: no option takes the bike on Metro, and"
            " the notes say so; one may park it at a station (`parked_at`), whose own"
            " `parked_note` says it when it is chosen."
        )
    )
    scheduled: bool
    live_times: bool = Field(
        default=False,
        description=(
            "A departure on the chosen trip is WMATA's prediction (its step's `source` is"
            ' "live").'
        ),
    )
    credits: list[str] = Field(description="The schedules' sources, for the systems used.")
    departure: TransitDepartureOut | None = Field(
        default=None, description="The first infrequent departure, or null where there is none."
    )
    live: TransitLiveOut | None = Field(
        default=None,
        description="WMATA's live values on this trip (v0.7.0); null with none to hand.",
    )


class NoviceBusiestOut(Schema):
    model_config = ConfigDict(populate_by_name=True)

    name: str | None = Field(description="The road's name, or null where it has none.")
    metres: float
    level: int = Field(
        description=(
            "Its real level of traffic stress, 3 to 5 (Avoid): the worst level more than a"
            " crossing's length (80 m) of it is at or above, else the level most of it is at."
        )
    )
    lts4_m: float | None = Field(
        default=None, description="Its metres at real LTS 4 or worse (Calm's stretches)."
    )
    on_road_lts4_m: float | None = Field(
        default=None,
        description=(
            "Its metres at real LTS 4 or worse ridden on the named road's own carriageway:"
            " riding along the road, not crossing it. A run no longer than a crossing (80 m)"
            " is one of Calm's `stretches` where this is above 0."
        ),
    )
    from_: LonLat = Field(
        alias="from",
        description="[lon, lat] where it begins: send it, then `to`, as `novice_hop`.",
    )
    to: LonLat = Field(description="[lon, lat] where it ends.")


class HeldBusyOut(Schema):
    lts4_m: float = Field(
        description="Metres of real LTS 4 and Avoid road ridden (a sidewalk beside one left out)."
    )
    busiest: NoviceBusiestOut = Field(description="The longest run of it on one road.")
    limited: str | None = Field(
        default=None,
        description="Why the calm search stopped (`calm_search.limited`); null where it ran out.",
    )
    over_ceiling: bool = Field(
        description=(
            "The search stopped because the ways round were past the ceiling: on Trailmaxxing"
            " 1.6 times the rider's target distance where one is set, else 1.6 times the"
            " router's own route (at least a mile more)."
        )
    )
    ceiling_m: float | None = Field(
        default=None, description="That ceiling, metres; null where the plan had none."
    )


class NoviceWalkOut(Schema):
    """A short busy stretch the Novice walks the bike past on the sidewalk beside it (v0.11.0,
    `core.novice_walks`), also a "walk" entry of the directions."""

    from_m: int = Field(description="Where the stretch begins, metres along the route.")
    to_m: int = Field(description="Where it ends, metres along the route.")
    road: str | None = Field(description="The busy road's name; null where it has none.")
    ride_m: float = Field(description="The stretch's length as ridden, metres.")
    geometry: LineString = Field(description="The walk, on foot (pedestrian costing).")
    distance_m: float
    duration_s: float = Field(description="At walking pace beside a bike, in the route's time.")
    text: str = Field(description="The directions' line for it.")


class NoviceOut(Schema):
    busy_m: float = Field(
        description="Metres of real LTS 3 or worse ridden on the route (stretches walked left out)."
    )
    busiest: NoviceBusiestOut | None = Field(
        description=(
            "The worst run of LTS 3 or worse, by road, weighed by level; a run no longer than"
            " a crossing (80 m) only where there is no longer one. Null where there is none."
        )
    )
    stretches: list[NoviceBusiestOut] = Field(
        default_factory=list,
        description=(
            "Every busy run ridden that is longer than a crossing (about a block, 80 m), the"
            " worst first (`busiest` is the first), then any shorter run with real LTS 4 or"
            " worse ridden on the road's own carriageway (`on_road_lts4_m`): what the flag"
            " names. Stretches walked are left out."
        ),
    )
    busy_lts4_m: float = Field(
        default=0.0,
        description="Of `stretches`, the metres at real LTS 4 or Avoid (each run's `lts4_m`).",
    )
    over_ceiling: bool = Field(
        description=(
            "A busy stretch (LTS 3 or worse, past about a block, after the walks) is kept"
            " because the calmer routes found were past the ceiling of the rider's own target"
            " distance (1.25 times it). Calm has no distance ceiling of its own"
            ' (Stephen, 2026-12-11: "No cap"), so with no target this is always false; false'
            " on a calm route too."
        )
    )
    transit: bool = Field(
        description=(
            "Offer Own bike + Transit and Bikeshare + Transit beside this route (each requested"
            " with `novice_legs`): it still uses LTS 3 or worse, is held at its target"
            " distance's ceiling, or is past 1.5 times the most direct route (`detour.level`"
            " warning or strong)."
        )
    )
    walked_m: float = Field(
        default=0.0, description="Metres of real LTS 4 or worse walked past instead of ridden."
    )
    walks: list[NoviceWalkOut] = Field(
        default_factory=list,
        description="The short busy stretches walked on the sidewalk beside them, in order.",
    )


class AgainstTrafficOut(Schema):
    name: str | None = Field(description="The street's name; null where it has none.")
    distance_m: float = Field(description="How far the file rides against its traffic, metres.")


class RouteOut(RouteBody):
    follows_file: bool = Field(
        default=False,
        description=(
            "True where the route is the match of the request's `follow` line rather than a"
            " plan through its points; false on every other route, and where a `follow` line"
            " matched no way and the route was planned through the points instead."
        ),
    )
    against_traffic: list[AgainstTrafficOut] | None = Field(
        default=None,
        description=(
            "On a route that follows a file (`follows_file`): the stretches where the file rides"
            " against one-way traffic, in order, which the route goes round (or follows as the"
            " file goes, `follows_exactly`); empty where there are none, null on every other"
            " route and where it could not be read."
        ),
    )
    follows_exactly: bool = Field(
        default=False,
        description=(
            "True where the route follows the file in the manual mode (`follow_exact`), rules"
            " or not; false on every other route."
        ),
    )
    drawn_legs: list[int] | None = Field(
        default=None,
        description=(
            "The legs drawn as straight lines (`straight_legs`, Plan's manual mode), by index;"
            " null on a route with none."
        ),
    )
    provisional: bool = Field(
        default=False,
        description=(
            "True on a first route asked for with `quick`: the router's own route, its closures,"
            " stress and words, before the search (no calm search, candidates, detour check or"
            " Calm offer yet). Ask again without `quick` for the full plan. Also true on a"
            " plan whose time ran out before its route was read (`unread_m` over 0: stress"
            " `unknown` there): not a finished plan; ask again."
        ),
    )
    novice: NoviceOut | None = Field(
        default=None,
        description=(
            "Calm only (v0.7.0): how much busy road the route still uses, read on"
            " the real levels, and whether to offer transit beside it; null elsewhere."
        ),
    )
    held_busy: HeldBusyOut | None = Field(
        default=None,
        description=(
            "Trailmaxxing only: the route still rides more than 100 m of heavy-traffic road"
            " (real LTS 4 or Avoid), which the page flags; with the longest such run, why the"
            " search stopped and the ceiling it was held to. Null elsewhere, on a route with"
            " less, and on a first route (`quick`)."
        ),
    )
    avoid_search: AvoidSearchOut | None = None
    avoid_alternate: AvoidAlternateOut | None = Field(
        default=None,
        description=(
            "Where the answer still passes an Avoid-rated junction (335): the best route that"
            " avoids it, to offer as an alternate; null otherwise."
        ),
    )
    closure_through: ClosureThroughOut | None = Field(
        default=None,
        description=(
            "Where the answer goes round closures that would otherwise be on it (v0.8.2): the"
            " standard way through them, since a closure marked may not really be closed; null"
            " otherwise."
        ),
    )
    bikeshare: BikesharePlanOut | None = Field(
        default=None,
        description=(
            "Bikeshare only (OWNER-DECISIONS 243-245): the walks, docks, availability, fee and"
            " notes around this body, which is the ride leg between the docks."
        ),
    )
    transit: TransitOut | None = Field(
        default=None,
        description=(
            "Transit ride types only: the whole trip, step by step, around this body, which is"
            " its first ride leg."
        ),
    )
    rank: int | None = Field(
        default=None, description="1 where `candidates` has others: the answer's own place."
    )
    candidates: list[CandidateOut] | None = Field(
        default=None,
        description=(
            "At the top of the stress slider (OWNER-DECISIONS 265), up to three other routes"
            " to choose from, ranked after this one by the same order (LTS 4 and Avoid plus"
            " very high stress junctions, then LTS 3 plus higher stress junctions, then the"
            " distance the Hills slider weighs): each within the ceiling, no further past the"
            " target distance than this one, no more than a near-tie worse than it, and"
            " meaningfully different from it and from each other (less than 70% of the same"
            " road, or 5 mi of different road). Null where"
            " there are none: a trip with one obvious corridor has one route. Nothing scores"
            " scenery; the rider judges that from the map."
        ),
    )


# What Pydantic puts before the text of a ValueError raised in a validator.
VALUE_ERROR_PREFIX = "Value error, "


def _error(status: int, message: str) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


@api.exception_handler(ValidationError)
def invalid_input(request, exc: ValidationError):
    """Ninja's 422 for a body it cannot validate is the contract's 400.

    A refusal raised by one of RouteIn's own validators is a sentence this API
    wrote for a rider ("the route is longer than 200 km ..."), so it goes out as
    it was written: without the field path and Pydantic's "Value error, ",
    which the front end showed as "Points: Value error, the route ...". Pydantic's
    own messages ("Input should be ...") keep the field they are about.
    """
    problems = []
    for error in exc.errors[:5]:
        msg = error.get("msg", "invalid")
        if error.get("type") == "value_error":
            problems.append(msg.removeprefix(VALUE_ERROR_PREFIX))
            continue
        where = ".".join(str(part) for part in error.get("loc", ()) if part != "body")
        problems.append(f"{where}: {msg}" if where else msg)
    if request.path.startswith(STRESS_EDIT_PATHS):
        # The editor names the field a problem is about, so the form can focus it.
        first = next(
            (
                str(part)
                for error in exc.errors[:1]
                for part in reversed(error.get("loc", ()))
                if isinstance(part, str) and part != "body"
            ),
            None,
        )
        return _stress_error(400, "; ".join(p for p in problems if p) or "invalid request", first)
    if settings.LONG_TRIPS and request.path == "/api/route" and too_long() in problems:
        return JsonResponse({"error": too_long(), "code": "very_long"}, status=400)
    return _error(400, "; ".join(p for p in problems if p) or "invalid request")


@api.exception_handler(HttpError)
def http_error(request, exc: HttpError):
    """Ninja raises this itself for a body that is not JSON at all; the contract
    wants the same `{"error"}` shape as every other refusal."""
    return _error(exc.status_code, str(exc))


@api.exception_handler(Exception)
def unexpected(request, exc: Exception):
    """Anything else is a 500 with a fixed sentence and the traceback in the log.

    Ninja's own handler re-raises to Django, which under DJANGO_DEBUG=1 - the
    documented posture of a local stack on :80 - renders the full debug page:
    SQL, paths and settings, to anyone who can make a request fail.
    """
    logger.exception("unhandled error in %s %s", request.method, logged_path(request.path))
    if request.path.startswith(GEOCODE_PATHS):
        return _error(500, "Something went wrong looking up the place.")
    if request.path.startswith(STRESS_EDIT_PATHS):
        return _stress_error(500, "Something went wrong; nothing was changed.")
    return _error(500, "Something went wrong planning this route.")


# The place-search endpoints, whose unexpected failure is not a route's.
GEOCODE_PATHS = ("/api/geocode", "/api/reverse")
# The road panel's stress editor, whose answers are private and name the form field.
STRESS_EDIT_PATHS = (
    "/api/stress-edits",
    "/api/stress-suggestions",
    "/api/junction-suggestions",
    "/api/mass-hazards",
    "/api/closures/reviewed",
    "/api/closures/reports",
    "/api/closures/stretch",
    "/api/review",
    "/api/me",
)


def errors_as_json(view):
    """The outermost wrapper: the same fixed 500 for anything the limits raise.

    `decorate_view` wraps Ninja's `run`, whose exception handlers cover the
    parse and the view but not these decorators; without this a database that
    fails in the rate limiter - the first thing a request touches - reached
    Django's error page, which under DJANGO_DEBUG=1 is the debug page.
    """

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        # The request's time budget (`routing.plan`'s `started`) runs from
        # `core.middleware.RequestClockMiddleware`, the first middleware, so
        # the other middleware, the count and the slots are inside it. Only a
        # request that reached here without it is stamped now.
        if getattr(request, "routing_started", None) is None:
            request.routing_started = routing.clock()
        try:
            return view(request, *args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - every failure gets the one answer
            return unexpected(request, exc)

    return wrapped


def json_body_up_to(limit: int):
    """`json_body_only` with a larger ceiling for the body (POST /api/route's, which may
    carry a line to follow)."""

    def decorator(view):
        return _json_body_only(view, limit)

    return decorator


def json_body_only(view):
    """Refuse a non-JSON or oversized body before anything counts or parses it."""
    return _json_body_only(view, None)


def _json_body_only(view, limit: int | None):
    """`json_body_only`, the body at most `limit` bytes (None: MAX_BODY_BYTES).

    Requiring `application/json` also means a cross-site page cannot fire this
    endpoint from a plain form or `text/plain` fetch: a JSON content type is
    not CORS-safelisted, so the browser has to preflight it and no CORS header
    is ever granted here.
    """

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        content_type = request.META.get("CONTENT_TYPE", "").split(";")[0].strip().lower()
        if content_type != "application/json":
            return _error(400, "send the body as application/json")
        try:
            declared = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            return _error(400, "invalid Content-Length")
        # The declared length is the whole check: under WSGI Django reads at
        # most CONTENT_LENGTH bytes of the body, so a body longer than it
        # declares is never seen, and gunicorn refuses one with no length.
        most = MAX_BODY_BYTES if limit is None else limit
        if declared > most:
            return _error(400, f"the body is larger than {most} bytes")
        return view(request, *args, **kwargs)

    return wrapped


class CancelledOut(Schema):
    error: str
    code: Literal["plan_cancelled"]


# --- A superseded plan cancelled (routing audit S7, option B; core.plan_cancel) -------------
#
# The owner, 2026-10-27, approved reversing the scheduler's "one request at a time" rule for
# this: Go names each plan it sends (X-Plan-Id), and when the rider changes the plan while its
# full plan is still running, the page cancels that plan (POST /api/route/cancel) and sends
# the new one at once, naming the plan it replaces (X-Plan-Replaces). The cancelled plan stops
# at its next router call and answers 409 `plan_cancelled`; the new one may wait a moment for
# the slot it gives back (`ratelimit.replacing`). No router call is added anywhere: a cancel
# only takes calls away.


def _records_replaced_plan(view):
    """Before the slots: a plan that names the plan it replaces cancels that plan itself
    (a cancel the page sent may have been lost or be behind this request), and may then
    wait for the slot it gives back (`_replacing_wait_s`)."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        replaced = plan_cancel.replaces(request)
        if replaced is not None and replaced != plan_cancel.plan_id(
            request.META.get(plan_cancel.PLAN_ID_HEADER)
        ):
            plan_cancel.record(request, replaced)
            request.replaces_plan = True
        return view(request, *args, **kwargs)

    return wrapped


def _replacing_wait_s(request) -> float:
    return plan_cancel.REPLACE_WAIT_S if getattr(request, "replaces_plan", False) else 0.0


@api.post(
    "/route",
    response={
        200: RouteOut,
        400: RouteRefusalOut | ErrorOut,
        409: ConfirmLongOut | CancelledOut,
        422: ErrorOut,
        429: ErrorOut,
        500: ErrorOut,
        502: ErrorOut,
        503: BusyOut,
    },
    summary="Plan a route through two to 200 points on a preset",
    description=(
        "Optional headers (Go's full plans, frontend lib/routeScheduler.ts): `X-Plan-Id` names"
        " the plan, so POST /api/route/cancel can stop it, which answers 409 with `code`"
        " `plan_cancelled`; `X-Plan-Replaces` names a plan of the same client this one"
        " replaces: that plan is cancelled, and this one may wait up to a second for the slot"
        " it gives back instead of being refused at once. Ids are 8 to 64 of `A-Z a-z 0-9 _ -`."
        " A long trip answered 503 `long_queued` sends `X-Queued-S`, the seconds it has waited"
        " its turn, with each resend; `X-Go-Plan: 1` marks Go's plans, which never wait."
    ),
    by_alias=True,
)
# Ninja wraps these innermost first, so the order written is the reverse of the
# order they run in: the error guard, the content-type check, the count, a replaced plan's
# cancel, the slots.
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.ROUTING_IN_FLIGHT, wait_for=_replacing_wait_s),
    _records_replaced_plan,
    ratelimit.rate_limited(ratelimit.ROUTING),
    json_body_up_to(ROUTE_MAX_BODY_BYTES),
    errors_as_json,
)
@on_trip_clock
def route(request, body: RouteIn, response: HttpResponse):
    # Where the request's time goes, phase by phase (v0.7.0, "Faster routing" step 1): a
    # Server-Timing header on every answer, and one log line with no location in it.
    timings = timing.Timings(started=timing.now() - _waited_s(request))
    timings.mark("wait")
    progress = plan_progress.begin(request)
    if progress is not None:
        timings.passed = progress.passed
    token = timing.start(timings)
    # A plan that names itself can be cancelled (core.plan_cancel): its router calls ask.
    watch = plan_cancel.watch_for(request)
    watching = routing.watch_cancel(watch)
    # Its calls on the pool are kept, so a cancelled plan can wait for them (below).
    tracking = parallel.track() if watch is not None else None
    try:
        with (
            lang.speaking(body.lang),
            walk_turns.stairs_avoided(body.avoid_stairs),
            _walks_for_ice(body),
        ):
            answered = _route_answer(request, body, response)
    finally:
        if tracking is not None:
            if watch.cancelled:
                _settle_cancelled(request)
            parallel.untrack(tracking)
        routing.unwatch_cancel(watching)
        timing.stop(token)
    if watch is not None and watch.cancelled:
        # Whatever the plan made of its last moments, the page has moved on.
        answered = plan_cancel.cancelled_answer()
    if body.debug_timing:
        answered = _with_timing(answered, timings)
    header = timings.header()
    if isinstance(answered, HttpResponse):
        answered["Server-Timing"] = header
        status = answered.status_code
    else:
        response["Server-Timing"] = header
        status = getattr(answered, "status_code", 200)
    loop = routing.loop_wanted(body.points, body.loop, body.preset)
    timings.log(body.preset, span_m(routing.loop_points(body.points, loop)), status)
    return answered


def _settle_cancelled(request) -> None:
    """A cancelled plan's calls still on the pool, before its routing slot is given back
    (the in-flight decorator releases it after this view returns): the queued ones never go,
    and the running ones are waited for. Review of S7: a 409 answered at once left up to
    ROUTER_PARALLEL_CALLS calls running under a slot already given back, so beta's two slots
    could have the router see more than ROUTER_PARALLEL_CALLS + 1 calls each. The wait ends
    at the latest when the request's own budget does (LONGEST_PLAN_BUDGET_S from its
    arrival, the longest any plan has), as every router call is cut to what is left of that
    budget; never past LONG_ROUTER_TIMEOUT_S, the longest one call may take, so a request with
    no arrival time waits no longer than one call. Well inside gunicorn's 100 s."""
    limit_s = min(
        routing.LONG_ROUTER_TIMEOUT_S,
        max(0.0, routing.LONGEST_PLAN_BUDGET_S - _waited_s(request)),
    )
    if not parallel.settle(limit_s):
        logger.warning("a cancelled plan's router calls ran past its budget (%.0f s)", limit_s)


def _waited_s(request) -> float:
    """Seconds from the request's arrival (`RequestClockMiddleware`) to now: the `wait`
    phase. Read on the routing clock, at most 100 s (gunicorn's own timeout)."""
    started = getattr(request, "routing_started", None)
    if started is None:
        return 0.0
    try:
        # The monotonic clock `routing.clock` reads, read directly: the plan's own budget
        # clock is not advanced by measuring it.
        return min(100.0, max(0.0, float(time.monotonic() - started)))
    except (TypeError, ValueError):
        return 0.0


def _with_timing(answered, timings: timing.Timings):
    """A 200 answer with `timing`, the recorder's figures (`debug_timing`); any other answer
    as it is. A copy: the answer may be the cache's own."""
    if (
        isinstance(answered, Status)
        and answered.status_code == 200
        and isinstance(answered.value, dict)
    ):
        return Status(200, {**answered.value, "timing": timings.report()})
    return answered


def _route_answer(request, body: RouteIn, response: HttpResponse):
    """The plan's answer. A caller that is not the endpoint (the route-check harness calls
    this itself) has no recorder running, so a request that asks (`debug_timing`) is recorded
    here and gets `timing` all the same (round 10, 2026-12-11: rounds 4 to 9's stored answers
    had no time marks, so nobody could say which step of a 28 s plan was the slow one)."""
    if body.debug_timing and timing.current() is None:
        with timing.recording() as timings:
            answered = _route_answered(request, body, response)
        return _with_timing(answered, timings)
    return _route_answered(request, body, response)


def _route_answered(request, body: RouteIn, response: HttpResponse):
    # Never during a ride: its re-plan starts where the rider is, which may be just over the line,
    # and refusing it would leave the ride no way back into DC.
    refused = None if body.ride_replan else routing.mass_ride_outside_dc(body.preset, body.points)
    if refused is not None:
        return Status(400, {"error": refused, "code": "mass_ride_outside_dc"})
    # A loop is as long as its way back too.
    loop = routing.loop_wanted(body.points, body.loop, body.preset)
    span = span_m(routing.loop_points(body.points, loop))
    if span > MAX_SPAN_M:
        return Status(400, {"error": too_long()})
    if body.preset == presets.RUN and span_m(body.points) > RUN_MAX_SPAN_M:
        return Status(400, {"error": "A run is planned up to 50 mi (80 km) in straight lines."})
    # Run plans a long ride without asking.
    if (
        body.preset != presets.RUN
        and span > CONFIRM_SPAN_M
        and not body.confirm_long
        and not signed_in(request)
    ):
        return Status(
            409,
            {
                "error": (
                    f"This is a long ride, about {round(span / METRES_PER_MILE)} mi "
                    f"({round(span / 1000)} km) in straight lines. "
                    "Planning it takes longer; send the request again with confirm_long "
                    "set to plan it."
                ),
                "code": "confirm_long",
                "span_km": round(span / 1000),
            },
        )
    # A long trip under load waits its turn, short plans first (Stephen, 2026-12-22), until it
    # has waited LONG_QUEUE_AGED_S; a trip ridden right away never waits (`_waits_its_turn`).
    far = not routing.alternates_span_ok(routing.loop_points(body.points, loop))
    waits = _waits_its_turn(request, body)
    if (
        far
        and waits
        and _queued_s(request) < LONG_QUEUE_AGED_S
        and ratelimit.routing_crowded(request)
    ):
        return _long_queued()
    # The points are counted only once every refusal above has passed, so nothing is counted
    # for a refused request past the one plan the decorator counted.
    if body.preset == presets.RUN:
        charged = _charge_points(request, body)
        return charged if charged is not None else _run_answer(request, body)
    long_ride = span > CONFIRM_SPAN_M
    # A long calm plan (OWNER-DECISIONS 256) has the long ride's time limit, so it takes the long
    # ride's in-flight slot as well: one at a time in the deployment. It needs no confirmation
    # when it is not a long ride in straight lines. A long ride at Trailmaxxing's top is planned
    # leg by leg too, in its own longer budget (`routing.LONG_CALM_RIDE_BUDGET_S`; the owner,
    # 2026-12-12: Trailmaxxing is what we use for long rides), keeping the long ride's slot.
    long_calm = not loop and bool(
        routing.long_calm_for(
            body.preset,
            body.points,
            _stress_of(body),
            long_ride=long_ride,
            trails_off=body.trails_off,
        )
    )
    if not long_ride and not long_calm:
        charged = _charge_points(request, body)
        if charged is not None:
            return charged
        return _plan(request, body, response, long_ride=False, far=far)
    # The long slot before the points, so a trip waiting its turn is not counted at each resend.
    held, refusal = ratelimit.acquire(request, _long_slots(request))
    if refusal is not None:
        # A full deployment's (503) waits its turn; a client's own (429) is said as it is.
        return _long_queued() if waits and refusal.status_code == 503 else refusal
    # Given back once, as the plan's other corridors start (`routing._corridor_stage`).
    with routing.long_slot_held(lambda: ratelimit.release(held)):
        charged = _charge_points(request, body)
        if charged is not None:
            return charged
        return _plan(request, body, response, long_ride=long_ride, long_calm=long_calm, far=far)


# A long trip told to wait its turn asks again after this (our default, unmeasured).
LONG_QUEUE_RETRY_S = 5
# Past this long waiting its turn (`X-Queued-S`, the client's own count), a long trip is planned
# however crowded routing is, so none waits forever (our default, unmeasured); it still waits for
# the long slot where it takes one. The page gives up after 180 s (QUEUE_PATIENCE_S).
LONG_QUEUE_AGED_S = 90
LONG_QUEUE_MAX_S = 180
QUEUED_HEADER = "HTTP_X_QUEUED_S"
# Go's plans (`X-Go-Plan: 1`): ridden right away, from the rider's live location, so never queued.
GO_HEADER = "HTTP_X_GO_PLAN"


def _waits_its_turn(request, body: RouteIn) -> bool:
    """Whether a long trip may be told to wait its turn: not a ride's re-plan, nor Go's (its
    first route, `quick`, or its full plan, `X-Go-Plan: 1`), which are ridden right away."""
    return not (body.ride_replan or body.quick or request.META.get(GO_HEADER) == "1")


def _queued_s(request) -> float:
    """How long the client says this plan has waited its turn (`X-Queued-S`), 0 to
    LONG_QUEUE_MAX_S."""
    try:
        value = float(request.META.get(QUEUED_HEADER) or 0)
    except (TypeError, ValueError):
        return 0.0
    return min(float(LONG_QUEUE_MAX_S), value) if math.isfinite(value) and value > 0 else 0.0


def _long_queued() -> JsonResponse:
    """503 `long_queued`: a long trip waits its turn, and the page or connector asks again."""
    refusal = JsonResponse(
        {"error": "The planner is busy; long trips wait their turn.", "code": "long_queued"},
        status=503,
    )
    refusal["Retry-After"] = str(LONG_QUEUE_RETRY_S)
    return refusal


def _long_slots(request) -> ratelimit.InFlight:
    """The long ride's slots, with the wait of a plan that replaces one still running
    (`_records_replaced_plan`): that plan may hold the client's long slot as well."""
    wait_s = _replacing_wait_s(request)
    limit = ratelimit.LONG_ROUTING_IN_FLIGHT
    return ratelimit.replacing(limit, wait_s) if wait_s > 0 else limit


class CancelIn(Schema):
    plan_id: str = Field(
        # Anchored: a pattern alone matches anywhere in the value.
        pattern=f"^{plan_cancel.PLAN_ID.pattern}$",
        description="The `X-Plan-Id` the plan was sent with.",
    )


@api.post(
    "/route/cancel",
    # A plan_id that is not one is the contract's 400 (`invalid_input`), never a 422.
    response={204: None, 400: ErrorOut, 429: ErrorOut, 500: ErrorOut},
    summary="Stop a plan of this client's that a newer one has replaced",
    description=(
        "The plan sent with this `X-Plan-Id` from the same address stops at its next router"
        " call and answers 409 `plan_cancelled`; one not yet started stops at its first. A"
        " cancel stands for a minute, and answers 204 whether or not such a plan is running."
        " It takes no routing slot, so a plan holding them never delays it."
    ),
)
# No in-flight slot: the plan it stops holds the client's. Counted apart from routing, so a
# rider's edits never spend the routing budget twice.
@decorate_view(ratelimit.rate_limited(ratelimit.PLAN_CANCEL), json_body_only, errors_as_json)
def route_cancel(request, body: CancelIn):
    plan_cancel.record(request, body.plan_id)
    return Status(204, None)


class PlanProgressOut(Schema):
    step: Literal["route", "compare", "calm", "crossings", "answer"] | None = Field(
        description="The step the plan is on, in this order; null where it is not known."
    )


@api.get(
    "/route/progress/{plan_id}",
    response={200: PlanProgressOut, 429: ErrorOut, 500: ErrorOut},
    summary="Which step a plan of this client's is on",
    description=(
        "For a plan sent with this `X-Plan-Id` from the same address, while it runs:"
        " `route` (finding a route), `compare` (weighing other ways), `calm` (looking for calmer"
        " streets), `crossings` (looking for easier crossings), `answer` (reading the route's"
        " stress). It takes no routing slot."
    ),
)
@decorate_view(ratelimit.rate_limited(ratelimit.PLAN_PROGRESS), errors_as_json)
def route_progress(request, plan_id: str):
    return {"step": plan_progress.read(request, plan_id)}


class RideFiguresIn(Schema):
    """A route request's ride type and settings; its other fields are left unread, so the page
    sends the same settings it plans with."""

    preset: PresetName
    stress: StrictInt | None = Field(default=None, ge=presets.STRESS_MIN, le=presets.STRESS_MAX)
    hills: StrictInt | None = Field(default=None, ge=presets.HILLS_MIN, le=presets.HILLS_MAX)
    when: WhenName | None = None
    carrying: CarryingName | None = None
    assist: StrictBool = False
    bike: BikeName | None = None
    trails_off: StrictBool = False
    fewer_turns: StrictBool = False
    paved: StrictBool = False
    wait_weight: float | None = Field(default=None, ge=1, le=10)
    sharp_turn_weight: float | None = Field(default=None, ge=0, le=presets.MAX_SHARP_TURN_WEIGHT)
    turn_cost_s: float | None = Field(default=None, ge=0, le=presets.MAX_TURN_COST_S)
    bend_weight: float = Field(default=0.0, ge=0, le=presets.MAX_BEND_WEIGHT)
    system_weight_kg: StrictInt | None = None
    target_distance_m: StrictInt | None = Field(default=None, gt=0)
    cycling_speed_kmh: float | None = Field(
        default=None, ge=presets.RIDER_SPEED_MIN_KMH, le=presets.RIDER_SPEED_MAX_KMH
    )


class RideFiguresOut(Schema):
    mph: float = Field(description="The flat pace the ride is planned at.")
    road: list[float] = Field(
        description=(
            "Calm miles a mile of road counts as, at LTS 1 to 4.5 by half steps, then Avoid."
        )
    )
    junction: list[float] = Field(description="Calm miles a junction counts as, the same levels.")
    avoid_entry: float = Field(description="Calm miles added each time the ride enters Avoid.")
    entry_from: float = Field(description="The level that charge starts at: 5 (Avoid), or 4.")
    junction_times: list[float] = Field(
        description="How many times over a junction's cost counts, at LTS 3 and at LTS 4."
    )
    red_minutes: int = Field(description="The detour a very high stress junction is worth.")
    climb_time: list[float] = Field(
        description="Flat miles a half-mile climb's time counts as a mile, at 0 to 12%."
    )
    climb: list[float] = Field(description="The same with the steepness penalty.")
    surface: list[float] = Field(
        description="Paved miles a mile counts as: pavement, gravel, dirt, rough path."
    )
    loose_gravel: bool = Field(description="Packed gravel is priced as loose gravel.")
    turn: list[int] = Field(
        description="Seconds a turn counts as: a turn, the second of two, a sharp one, a U-turn."
    )
    wait_shown: list[int] = Field(
        description="Seconds of wait: a stop sign, a city light, a suburban big-road light."
    )
    wait: list[int] = Field(description="What each of those counts as, seconds.")
    bend_shown: list[float] = Field(
        description="Seconds lost at a bend of 15, 30, 50 and 100 ft radius."
    )
    bend: list[float] = Field(description="What each of those counts as, seconds.")


@api.post(
    "/ride-figures",
    response={200: RideFiguresOut, 400: ErrorOut, 429: ErrorOut, 500: ErrorOut},
    summary="What each setting of a ride type costs, for the graphs that explain it",
    description=(
        "The prices a plan with these settings weighs a typical road, junction, climb, surface,"
        " turn and wait at. No route is planned, and it takes no routing slot."
    ),
)
@decorate_view(ratelimit.rate_limited(ratelimit.RIDE_FIGURES), json_body_only, errors_as_json)
def ride_figures_for(request, body: RideFiguresIn):
    share = presets.BIKESHARE_BIKES[body.bike] if body.bike else None
    dials = routing.Dials(
        stress=body.stress,
        hills=body.hills,
        when=body.when,
        carrying=body.carrying,
        assist=body.assist or bool(share and share.assist),
        trails_off=body.trails_off,
        fewer_turns=body.fewer_turns,
        paved=body.paved,
        wait_weight=body.wait_weight,
        sharp_turn_weight=body.sharp_turn_weight,
        turn_cost_s=body.turn_cost_s,
        bend_weight=body.bend_weight,
        system_weight_kg=share.system_weight_kg if share else body.system_weight_kg,
        target_distance_m=body.target_distance_m,
        cycling_speed_kmh=presets.rider_speed(body.preset, body.cycling_speed_kmh),
    )
    return ride_figures.figures(body.preset, dials)


class CalmerLaterOut(Schema):
    state: Literal["looking", "found", "none"] = Field(
        description=(
            "`looking` while the later look runs, `found` with `route` where it found a calmer"
            " route, `none` where it found none, gave way to other plans, or has expired."
        )
    )
    route: RouteOut | None = None


@api.get(
    "/route/calmer/{token}",
    response={200: CalmerLaterOut, 429: ErrorOut, 500: ErrorOut},
    summary="What the calmer-route search's later look found",
    description=(
        "For a plan answered with `calm_search.later`: whether the later look, run at the"
        " lowest priority with a longer budget, found a calmer route than the one answered."
        " Kept no longer than two minutes from the plan's arrival, or five where no point was the"
        " rider's location (`X-Calmer-Later: typed`); `none` after that."
    ),
    by_alias=True,
)
@decorate_view(ratelimit.rate_limited(ratelimit.CALMER_LATER), errors_as_json)
def route_calmer(request, token: str):
    return calmer_later.read(token)


# --- Off-grid riding: the road network around a route (the owner, 2026-11-12) ---------------


def same_site(refusal: str):
    """A view decorator: refuse a request the browser says a foreign page sent, before it is
    counted, with `refusal`."""

    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            site = request.META.get("HTTP_SEC_FETCH_SITE", "").strip().lower()
            if site and site not in ("same-origin", "none"):
                return _error(403, refusal)
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


class OfflineNetworkIn(Schema):
    line: list[tuple[float, float]] = Field(
        min_length=2,
        max_length=offline_network.MAX_LINE_POINTS,
        description="The route's line, [lon, lat] pairs, as the route answer gave it.",
    )
    preset: str = Field(
        default="default", max_length=40, description="The ride type, for the levels' prices."
    )
    stress: int | None = Field(
        default=None, ge=0, le=100, description="The stress slider; none: the ride type's own."
    )
    carrying: str | None = Field(
        default=None, max_length=20, description="Cargo's load, as the route was asked."
    )

    @field_validator("line")
    @classmethod
    def line_inside_coverage(cls, line: list[tuple[float, float]]) -> list[tuple[float, float]]:
        if coverage_areas.one_area(line) is None:
            raise ValueError("the line must be inside the area this map covers")
        if offline_network.line_length_m(line) > offline_network.MAX_LINE_M:
            raise ValueError("the line is longer than the offline network is fetched for")
        return line


@api.post(
    "/offline/network",
    response={200: dict, 400: ErrorOut, 403: ErrorOut, 429: ErrorOut, 500: ErrorOut, 503: ErrorOut},
    summary="The road network within a mile of a route, for re-routing on the phone offline",
    description=(
        "Every way a bicycle may ride within about a mile of the line, cut at its junctions,"
        " with its stress level, one-way, walk and unpaved flags and name (format v1,"
        " frontend lib/offlineRouter.ts); `turns`, what the movements through its junctions cost"
        " (pipeline.offline_turns), absent where the build has no junction prices; and"
        " `level_factor`, the ride type's price of each level, then of the junctions"
        " (core.offline_network.level_factors). Map data for an area: the line is not kept. 503"
        " `not_built` until the first map rebuild that writes it."
    ),
)
# The last runs first, as on /api/route: the error guard, the site check, the content-type and
# size check, the count, then the slot, so a refused request never holds a tile slot.
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.OFFLINE_NETWORK_IN_FLIGHT),
    ratelimit.rate_limited(ratelimit.OFFLINE_NETWORK),
    json_body_up_to(offline_network.MAX_BODY_BYTES),
    same_site("the offline road network answers this site's own pages only"),
    errors_as_json,
)
def offline_network_view(request, body: OfflineNetworkIn):
    try:
        graph = offline_network.corridor_graph(body.line)
    except offline_network.NotBuilt:
        return Status(503, {"error": "not_built"})
    except offline_network.TooSlow:
        refusal = JsonResponse({"error": "too_slow"}, status=503)
        refusal["Retry-After"] = str(offline_network.TOO_SLOW_RETRY_S)
        return refusal
    factors = offline_network.level_factors(body.preset, body.stress, body.carrying)
    return {**graph, "level_factor": factors}


class OfflinePacksIn(Schema):
    preset: str = Field(
        default="default", max_length=40, description="The ride type, for the levels' prices."
    )
    stress: int | None = Field(
        default=None, ge=0, le=100, description="The stress slider; none: the ride type's own."
    )
    carrying: str | None = Field(
        default=None, max_length=20, description="Cargo's load, as the route was asked."
    )


@api.get(
    "/offline/packs",
    response={200: dict, 400: ErrorOut, 403: ErrorOut, 429: ErrorOut, 500: ErrorOut, 503: ErrorOut},
    summary="The maps for riding with no signal, and the ride's prices for their levels",
    description=(
        "The road network, an optional download (core.offline_packs): `maps`, each a named list"
        " of quarter-degree squares, and `squares`, each square's bytes and SHA-256; a square's"
        " file is `squares_dir` + `sq-` + its id + `.json.gz`, and maps overlap. A map built"
        " before the squares lists whole `packs` instead. Also"
        " `level_factor` as POST /offline/network answers it, and"
        " `level_factors`, each ride type's at its starting stress. 503"
        " `not_built` until the first map rebuild that builds them."
    ),
)
@decorate_view(
    ratelimit.rate_limited(ratelimit.OFFLINE_PACKS),
    same_site("the offline region packs answer this site's own pages only"),
    errors_as_json,
)
def offline_packs_view(request, params: Query[OfflinePacksIn]):
    found = offline_packs.manifest()
    if found is None:
        return Status(503, {"error": "not_built"})
    build = found["build_id"]
    # Whole packs, from a manifest of them; none beside squares, so a phone from before the
    # squares lists nothing and keeps what it has.
    packs = [
        {
            "id": pack["id"],
            "name": pack["name"],
            "bytes": pack["bytes"],
            "sha256": pack["sha256"],
            "url": f"/offline-packs/{found['dir']}/{pack['file']}",
            # Where it covers, for the phone's map of the areas and its pick of the pack to
            # open for a ride: from the regions as drawn now (core.offline_packs.area_of).
            "area": offline_packs.area_of(pack["id"]),
            # The packs of earlier builds it stands for: a phone that kept one of those
            # downloads this in its place (core.offline_packs.Region.replaces).
            "replaces": offline_packs.replaces(pack["id"]),
        }
        for pack in found.get("packs", [])
    ]
    squares = {}
    if found["v"] == offline_packs.SQUARES_VERSION:
        squares = {
            "squares_dir": f"/offline-packs/{found['dir']}/",
            "squares": {i: [s["bytes"], s["sha256"]] for i, s in found["squares"].items()},
            "maps": [
                {
                    "id": listed.id,
                    "name": listed.name,
                    "kind": listed.kind,
                    "far": listed.far,
                    "squares": listed.squares,
                    "replaces": listed.replaces,
                }
                for listed in offline_packs.listed_maps(found["squares"])
            ],
        }
    factors = offline_network.level_factors(params.preset, params.stress, params.carrying)
    return {
        "build_id": build,
        "built_at": found["built_at"],
        "graph_v": found["graph_v"],
        "packs": packs,
        "level_factor": factors,
        # Each ride type's own prices at its starting stress, so a route the phone plans with no
        # signal (frontend lib/offlinePlan.ts) is priced for the ride type then chosen, not the one
        # the list was asked for (v0.34.0 review: Novice was planned at Default's prices).
        "level_factors": {name: offline_network.level_factors(name) for name in presets.PRESETS},
        # The home box, [west, south, east, north]: each pack's area is drawn in full (`area`), so
        # only a phone from before 2026-12-20 reads it.
        "box": list(settings.COVERAGE_BBOX),
        **squares,
    }


class OfflinePlacesIn(Schema):
    square: str = Field(
        max_length=9, description='A square\'s id in GET /offline/packs: "-309_155".'
    )


class OfflineSystemOut(Schema):
    id: str
    name: str
    ebikes: bool = Field(description="It has e-bikes.")
    classic: bool = Field(description="It has classic bikes.")


class OfflinePlacesOut(Schema):
    square: str
    systems: list[OfflineSystemOut] = Field(description="The bikeshare systems of `docks`.")
    docks: list[tuple[int, str, str, float, float]] | None = Field(
        description="Each [index in `systems`, id, name, lon, lat]; null: not to be had now."
    )
    stop_systems: list[str] = Field(description="The transit systems of `stops`, by name.")
    stops: (
        list[
            tuple[
                int,
                str,
                float,
                float,
                Literal["rail", "bus", "ferry"],
                Literal["yes", "no", "unclear"],
            ]
        ]
        | None
    ) = Field(
        description=(
            "Each [index in `stop_systems`, name, lon, lat, kind, whether a bike boards there],"
            " Metro's left out as on the map; null: not to be had now."
        )
    )


@api.get(
    "/offline/places",
    response={200: OfflinePlacesOut, 400: ErrorOut, 403: ErrorOut, 429: ErrorOut, 500: ErrorOut},
    summary="The bikeshare docks and transit stops in one square of the fallback maps",
    description=(
        "Where they are, for a phone to keep with the map (core.offline_places): no bike counts"
        " and no times. A part that cannot be read now is null, never a short list: keep the copy"
        " held and ask again."
    ),
)
@decorate_view(
    ratelimit.rate_limited(ratelimit.OFFLINE_PLACES),
    same_site("the places of the offline maps answer this site's own pages only"),
    errors_as_json,
)
def offline_places_view(request, params: Query[OfflinePlacesIn], response: HttpResponse):
    try:
        found = offline_places.places(
            params.square,
            settings.TRANSIT_SCHEDULE_PATH,
            transit.moment_of(timezone.now()).service_day,
        )
    except ValueError as error:
        return Status(400, {"error": str(error)})
    whole = found["docks"] is not None and found["stops"] is not None
    keep = offline_places.KEEP_S if whole else offline_places.KEEP_PART_S
    response["Cache-Control"] = f"public, max-age={keep}"
    return found


# --- Go's "More direct" and "Calmer" (the owner, 2026-10-16) --------------------------------
#
# POST /api/route/neighbours plans the rider's trip a step more traffic tolerant and a step
# calmer than the rider's own setting (`presets.stress_notches`), and the named options asked
# for (`options`), for Go to offer beside the rider's own route (its two that change the most
# as Starts). Go asks once its own route is shown, and never waits on the answer:
# a plan or a ride's re-route asked for meanwhile is sent at once (frontend
# lib/routeScheduler.ts). So this request never takes a slot a plan needs (on a pool of
# two, beta's, a slot the rider's own plan needs: `ratelimit._free_beside`): it has routing's
# deployment slots at the lowest priority and a client slot of its own
# (`ratelimit.NEIGHBOURS_IN_FLIGHT`), and is refused at once when the pool is busy. It counts
# as two routing requests, for the two plans. The plans run one after the other on the
# request's own thread, through the route cache (Bikeshare's ride, between the rider's own
# docks, as a Bikeshare plan is, uncached), inside NEIGHBOURS_BUDGET_S: each plan stops at
# that budget's end (`routing.Deadline`), so nothing outlives the request, and one that fails
# or runs out of time is left out. Nothing is compared here: the page compares each with the
# routes it shows and keeps those that differ enough (frontend lib/neighbours.ts).

# The seconds the two plans may take together, inside the request's own budget.
# 25 since the calmer option became the trailmaxxed route (2026-10-19): the top of the slider
# runs the calm search at its full rate, which took longer than the old notch's one call.
NEIGHBOURS_BUDGET_S = 25
# What the request counts against the routing limit up front: one for each of Go's two plans;
# each plan asked past two is counted in the view (`route_neighbours`).
NEIGHBOURS_COST = 2
# What a loop's shapes (POST /api/route/loop-shapes) count against the routing limit, as three
# plans (our default): six to eighteen /route calls and up to nine traces, or for a ride that seeks
# hills a few hundred short ones (`core.hill_loop`), all held to one plan's slot and budget.
LOOP_SHAPES_COST = 3


class NeighbourOut(Schema):
    kind: NeighbourKind = Field(
        description=(
            "`direct`: two notches more traffic tolerant. `calmer`: the top of the slider"
            " (Go's Calmer). `fewer_turns`, `paved`: the rider's own setting with"
            " `fewer_turns` or `paved` on; `less_waiting`: with `wait_weight` at"
            " `presets.MAX_WAIT_WEIGHT` (asked for with `options`)."
        )
    )
    stress: int = Field(description="The traffic slider's position it was planned at.")
    route: RouteOut


class NeighboursOut(Schema):
    stress: int = Field(description="The rider's own position, as the notches were read from.")
    options: list[NeighbourOut] = Field(
        description=(
            "Those asked for in `options` (by default direct and calmer), in that order; empty"
            " on a ride type that offers none (Rebalance Ride, the transit ride types, Mass"
            " Ride), at both ends of a ride type's limits, on"
            " a long ride, and on a Bikeshare request that does not name its docks"
            " (`pickup_station`, and `dropoff_station` unless it ends outside a dock): a"
            " Bikeshare option keeps those docks and changes only the ride between them."
        )
    )


@api.post(
    "/route/neighbours",
    response={
        200: NeighboursOut,
        400: ErrorOut,
        422: ErrorOut,
        429: ErrorOut,
        500: ErrorOut,
        503: BusyOut,
    },
    summary="The same trip more direct and trailmaxxed (Go's route options)",
    by_alias=True,
)
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.NEIGHBOURS_IN_FLIGHT, slots=ratelimit.neighbour_slots),
    ratelimit.rate_limited(ratelimit.ROUTING, cost=NEIGHBOURS_COST),
    json_body_only,
    errors_as_json,
)
def route_neighbours(request, body: RouteIn):
    stress = _stress_of(body)
    loop = routing.loop_wanted(body.points, body.loop, body.preset)
    if span_m(routing.loop_points(body.points, loop)) > CONFIRM_SPAN_M:
        return Status(200, {"stress": stress, "options": []})
    # A trip with stops is planned trip by trip (`_bikeshare_body`): no options of the whole.
    # A Rebalance Ride's docks are its own choice (the station lists), and a trip with stops
    # is planned trip by trip (`_bikeshare_body`): no options of the whole.
    if body.preset == presets.REBALANCE or (
        body.preset == presets.BIKESHARE and len(body.points) > 2
    ):
        return Status(200, {"stress": stress, "options": []})
    if body.preset == presets.BIKESHARE and not _same_docks(body):
        return Status(200, {"stress": stress, "options": []})
    direct, calmer = presets.stress_notches(body.preset, stress)
    # "Fewer turns" and "All paved" (the backlog's "fewer turns" item, 2026-11-12): the rider's
    # own setting with the one choice on; not where the body already has it, nor on Bikeshare
    # (its ride between the docks is the option there), Mass Ride, Run or a transit ride type.
    # Planned in the order asked, so the page puts the one it wants most first, and one the
    # budget leaves no time for is the last.
    same = (
        None
        if body.preset in (presets.BIKESHARE, "mass-ride", presets.RUN)
        or body.preset in presets.TRANSIT_PRESETS
        else stress
    )
    at = {
        "direct": direct,
        "calmer": calmer,
        # Nor where the ride type already charges a turn that much (Group Ride, Road Bike).
        "fewer_turns": None
        if body.fewer_turns
        or (presets.own_turn_s(body.preset) if body.turn_cost_s is None else body.turn_cost_s)
        >= presets.FEWER_TURNS_PENALTY_S
        else same,
        "paved": None if body.paved or body.preset == presets.ROAD_BIKE else same,
        # "Less waiting" (the owner, 2026-12-16: "less stop time"): junction waits weighed
        # the most a caller may (`presets.MAX_WAIT_WEIGHT`); not where they already are.
        "less_waiting": None
        if presets.wait_weight_for(body.preset, body.wait_weight) >= presets.MAX_WAIT_WEIGHT
        else same,
    }
    wanted = [
        (kind, at[kind])
        for kind in dict.fromkeys(body.options or ("direct", "calmer"))
        if at[kind] is not None
        # A long calm plan takes the long ride's slot and budget: not offered as an option.
        and (
            loop
            or not routing.long_calm_for(
                body.preset, body.points, at[kind], long_ride=False, trails_off=body.trails_off
            )
        )
    ]
    # Each plan past the two the decorator counted is counted too (in the order asked: Go's
    # More direct and Calmer, then Fewer turns, All paved and Less waiting): where the client
    # has not the room for all, the last ones are left out, as many as it takes, never the
    # request refused, and nothing is counted for them (`ratelimit.take`), so the client's
    # next plan is not refused for options it never got. A plan of many points counts as
    # several (`plan_cost`), each option alike.
    cost = plan_cost(body.points)
    if len(wanted) * cost > NEIGHBOURS_COST:
        client = ratelimit.client_key(ratelimit.client_address(request))
        # At least what the decorator's count already paid for. A plan of more than 25 points
        # costs more than the decorator's two, so there none is planned without room: one
        # plan of up to 200 points for two would be a cheap way past the many-point charge
        # (the v0.28.0 release review).
        paid = NEIGHBOURS_COST // cost
        keep = len(wanted)
        while (
            keep > paid
            and not ratelimit.take(ratelimit.ROUTING, client, keep * cost - NEIGHBOURS_COST).allowed
        ):
            keep -= 1
        wanted = wanted[:keep]
    # The plans' budget runs out NEIGHBOURS_BUDGET_S from now, read as a plan's own budget.
    started = routing.clock() - (routing.PLAN_BUDGET_S - NEIGHBOURS_BUDGET_S)
    bodies = {
        kind: body.model_copy(
            update={
                "stress": notch,
                "quick": False,
                "candidates": False,
                "corridors": False,
                "options": None,
                **({kind: True} if kind in ("fewer_turns", "paved") else {}),
                # In place of a lower "Turns" of the rider's.
                **({"turn_cost_s": None} if kind == "fewer_turns" else {}),
                **({"wait_weight": presets.MAX_WAIT_WEIGHT} if kind == "less_waiting" else {}),
            }
        )
        for kind, notch in wanted
    }
    with (
        lang.speaking(body.lang),
        walk_turns.stairs_avoided(body.avoid_stairs),
        _walks_for_ice(body),
    ):
        answered = {kind: _neighbour(bodies[kind], started) for kind, _ in wanted}
    options = [
        {"kind": kind, "stress": notch, "route": answered[kind]}
        for kind, notch in wanted
        if answered.get(kind) is not None
    ]
    return Status(200, {"stress": stress, "options": options})


class LoopShapesIn(Schema):
    """A loop from a start and a distance (`core.bike_loop`): where it starts, its length, and
    the ride type and dials a plan of it would take."""

    model_config = ConfigDict(extra="forbid")

    start: LonLat = Field(description="[lon, lat]: where the loop starts and ends.")
    target_distance_m: float = Field(
        ge=bike_loop.TARGET_MIN_M,
        le=bike_loop.TARGET_MAX_M,
        description="The loop's length, metres: 3 mi to 100 mi (our default).",
    )
    preset: PresetName = Field(
        description=(
            "A bike ride type that plans loops: not Mass Ride, Bikeshare, Rebalance Ride, the"
            " transit ride types or Run (whose start-alone loop is POST /api/route's)."
        )
    )
    stress: StrictInt | None = Field(
        default=None, ge=presets.STRESS_MIN, le=presets.STRESS_MAX, description="As a plan's."
    )
    hills: StrictInt | None = Field(
        default=None, ge=presets.HILLS_MIN, le=presets.HILLS_MAX, description="As a plan's."
    )
    when: WhenName | None = Field(default=None, description="As a plan's.")
    carrying: CarryingName | None = Field(default=None, description="As a plan's.")
    assist: StrictBool = Field(default=False, description="As a plan's.")
    trails_off: StrictBool = Field(default=False, description="As a plan's.")
    easy_mtb: StrictBool = Field(default=False, description="As a plan's.")
    mtb_level: StrictInt | None = Field(default=None, ge=0, le=4, description="As a plan's.")
    depart_at: datetime | None = Field(default=None, description="As a plan's.")
    fewer_turns: StrictBool = Field(default=False, description='"Fewer turns", as a plan\'s.')
    turn_cost_s: float | None = Field(
        default=None, ge=0, le=presets.MAX_TURN_COST_S, description='"Turns", as a plan\'s.'
    )
    paved: StrictBool = Field(default=False, description='"All paved", as a plan\'s.')
    avoid_ferries: StrictBool = Field(default=False, description='"Avoid ferries", as a plan\'s.')
    cycling_speed_kmh: float | None = Field(
        default=None,
        ge=presets.RIDER_SPEED_MIN_KMH,
        le=presets.RIDER_SPEED_MAX_KMH,
        description="As a plan's.",
    )
    closure_bypass: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(
        default_factory=list, max_length=50, description="As a plan's."
    )
    closures_now: StrictBool = Field(default=False, description="As a plan's.")
    blocked_lines: list[Annotated[list[LonLat], Field(min_length=2, max_length=50)]] = Field(
        default_factory=list,
        max_length=10,
        description="Roads the rider marked closed, as a plan's: left out of every shape.",
    )

    @field_validator("depart_at")
    @classmethod
    def _depart_near_now(cls, value: datetime | None) -> datetime | None:
        return near_now(value)

    @field_validator("start")
    @classmethod
    def start_inside(cls, start: list[float]) -> list[float]:
        if not geocode.inside(start[0], start[1]):
            raise ValueError("the start is outside the area this map covers")
        return start

    @model_validator(mode="after")
    def a_loop_ride_type(self):
        if not bike_loop.offered(self.preset):
            raise ValueError(f"{self.preset} does not plan a loop from a start and a distance")
        _check_trail_level(self)
        return self


class LoopShapeOut(Schema):
    points: list[list[float]] = Field(
        description=(
            "Plan it through these (POST /api/route with `via_points` and `loop`): the start, its"
            " corners on the roads ridden, and the start again. A triangle has two corners; a loop"
            " that seeks hills has one or more on each climb."
        )
    )
    via_points: list[int] = Field(description="The corners' indices.")
    heading_deg: int = Field(description="The way the loop goes out, degrees from north.")
    distance_m: float = Field(description="About how long, metres: the router's own way round.")
    climb_m: float = Field(description="About how much climbing, metres.")
    quiet_pct: int | None = Field(
        description="About what share is LTS 1 and 2, percent; null where it could not be read."
    )
    busy_m: float | None = Field(description="About how much is LTS 3 or more, metres.")
    near_target: bool = Field(description="Within 12% of the target (our default).")
    spur_pct: int = Field(description="The share ridden twice, as an out-and-back spur, percent.")
    geometry: dict = Field(description="The router's own way round, a GeoJSON LineString.")


class LoopShapesOut(Schema):
    target_distance_m: float
    preset: str
    shapes: list[LoopShapeOut] = Field(
        description=(
            "One to three shapes, best first: near the target, fewest spurs, most quiet riding."
            " On a ride that seeks hills: most climbing, less busy and repeated road."
            " Their figures are the router's own way round, not yet the full plan's search."
        )
    )
    tried: int = Field(description="Triangles, or stretches of hilly loops, ridden.")
    ran_short: bool = Field(description="The search stopped early for want of time.")


@api.post(
    "/route/loop-shapes",
    response={
        200: LoopShapesOut,
        400: ErrorOut,
        422: ErrorOut,
        429: ErrorOut,
        500: ErrorOut,
        502: ErrorOut,
        503: BusyOut,
    },
    summary="Shapes for a loop of about a distance from a start (a bike ride type)",
    description=(
        "Triangles from the start in six directions, sized to the distance on the ride type's"
        " own graph and dials, and the best one to three of them with their miles, climb and"
        " share of quiet riding. A ride that seeks hills (Mountain Goat) gets the hilliest loops"
        " of about that length instead. Pick one and plan it with POST /api/route. Optional headers"
        " as POST /api/route's (`X-Plan-Id`, `X-Plan-Replaces`). Nothing is stored."
    ),
    by_alias=True,
)
# As /api/route's (innermost first): the error guard, the content-type check, the count, a
# replaced request's cancel, the slots. It counts as three plans on the routing limit
# (`LOOP_SHAPES_COST`).
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.ROUTING_IN_FLIGHT, wait_for=_replacing_wait_s),
    _records_replaced_plan,
    ratelimit.rate_limited(ratelimit.ROUTING, cost=LOOP_SHAPES_COST),
    json_body_only,
    errors_as_json,
)
@on_trip_clock
def route_loop_shapes(request, body: LoopShapesIn):
    watch = plan_cancel.watch_for(request)
    watching = routing.watch_cancel(watch)
    when, at = _start_time(body)
    dials = routing.Dials(
        stress=body.stress,
        hills=body.hills,
        when=when,
        zones_at=at,
        carrying=body.carrying,
        assist=body.assist,
        trails_off=body.trails_off,
        easy_mtb=body.easy_mtb,
        # On the graph its plan takes, Mountain Bike's level 0 included (`_no_mtb_trails`).
        mtb_level=None if _no_mtb_trails(body) else body.mtb_level,
        mtb_done=_no_mtb_trails(body),
        fewer_turns=body.fewer_turns,
        paved=body.paved,
        avoid_ferries=body.avoid_ferries,
        turn_cost_s=body.turn_cost_s,
        avoid_gravel=body.preset == presets.ROAD_BIKE,
        closure_bypass=tuple(body.closure_bypass),
        closures_now=body.closures_now,
        blocked=tuple(tuple((p[0], p[1]) for p in line) for line in body.blocked_lines),
        cycling_speed_kmh=presets.rider_speed(body.preset, body.cycling_speed_kmh),
        loop=True,
    )
    started = getattr(request, "routing_started", None)
    try:
        answered = Status(
            200,
            bike_loop.loop_shapes(body.start, body.target_distance_m, body.preset, dials, started),
        )
    except bike_loop.NoLoop as refusal:
        answered = JsonResponse({"error": str(refusal), "code": "no_loop"}, status=422)
    except routing.PlanCancelled:
        answered = None
    except routing.RouterUnavailable:
        answered = _error(503, "The router is not answering; try again shortly.")
        answered["Retry-After"] = str(DEADLINE_RETRY_S)
    finally:
        routing.unwatch_cancel(watching)
    # Whatever the search made of its last moments, a cancelled request is answered as one.
    if answered is None or (watch is not None and watch.cancelled):
        return plan_cancel.cancelled_answer()
    return answered


def _same_docks(body: RouteIn) -> bool:
    """Whether a Bikeshare request names the docks of the rider's own plan, so its options
    vary only the ride between them (the owner, 21:21): the pick-up dock, and the drop-off
    dock unless the ride ends outside one. A plan from a free e-bike has no dock to hold."""
    return body.pickup_station is not None and (
        body.dropoff_station is not None or body.ending == bikeshare.ENDING_OUTSIDE
    )


def _neighbour(body: RouteIn, started: float) -> dict | None:
    """One notch's plan, through the route cache, or None: whatever goes wrong, the option
    is left out. With a timing recorder of its own, not the request's: the route cache reads
    its count of failed router calls."""
    token = timing.start(timing.Timings())
    try:
        if body.preset == presets.BIKESHARE:
            # Only the ride between the rider's docks changes (`_same_docks`).
            return _bikeshare_body(body, started)
        return _planned(body, _bike_dials(body), started, False, False)
    except Exception as error:  # noqa: BLE001 - an option never fails the answer
        logger.warning("route neighbours: a notch was not planned: %s", type(error).__name__)
        return None
    finally:
        timing.stop(token)


# --- The nearest stations to pick up from or return to (OWNER-DECISIONS 466, 466a) ---------
#
# POST /api/bikeshare/stations lists the three stations nearest a point that are at least 3/4
# full (to take a bike) or at most 1/4 full (to return one), from the operator's live feed.
# A POST, with the points in the body and not the address, so a visitor's position is in no
# URL or log line; it is used for this one answer and kept nowhere. With `toward` (the trip's
# other end) the stations on the rider's way come first: each is ranked by its walk plus the
# extra riding it adds (`core.bikeshare`'s docstring). The rider chooses, and the plan can be
# asked to use the chosen station (`pickup_station`, `dropoff_station` on POST /api/route).


class NearbyStationsIn(Schema):
    model_config = ConfigDict(extra="forbid")

    point: LonLat = Field(description="[lon, lat]: where the rider will take or return a bike.")
    action: Literal["pickup", "dropoff"] = Field(
        description=(
            "`pickup`: stations at least 3/4 full that are renting. `dropoff`: stations at most"
            " 1/4 full that are taking bikes back."
        )
    )
    toward: LonLat | None = Field(
        default=None,
        description=(
            "[lon, lat]: the trip's other end, the destination for `pickup` and the start for"
            " `dropoff`. Stations on the way come first (each ranked by its walk plus the extra"
            " riding it adds). Absent: by distance alone."
        ),
    )

    @field_validator("point", "toward")
    @classmethod
    def inside_coverage(cls, point: list[float] | None) -> list[float] | None:
        if point is None:
            return None
        if not coverage_areas.inside(point[0], point[1]):
            raise ValueError("the point is outside the area this map covers")
        return point


class NearbyStationOut(Schema):
    station_id: str
    name: str
    lon: float
    lat: float
    percent_full: int = Field(description="Bikes as a percentage of bikes and free docks.")
    distance_m: float = Field(description="Straight line from the point.")
    bikes: int = Field(description="Bikes available, e-bikes included.")
    ebikes: int | None = Field(description="Null where the feed does not tell them apart.")
    docks: int = Field(description="Free docks.")
    extra_m: float | None = Field(
        default=None,
        description="The riding the station adds, straight-line metres; null without `toward`.",
    )
    on_the_way: bool | None = Field(
        default=None,
        description="It adds under 165 ft (50 m) of riding; null without `toward`.",
    )


class NearbyStationsOut(Schema):
    action: Literal["pickup", "dropoff"]
    availability: Literal["live", "stale", "unknown"] = Field(
        description="`unknown`: the system's live counts could not be read; none listed."
    )
    counts_published: bool = Field(
        default=True,
        description=(
            "False: we have no live counts of the system (Richmond's RVA Bike Share), so"
            " `availability` is always `unknown`."
        ),
    )
    stations: list[NearbyStationOut] = Field(
        description=(
            "Up to three, best first (nearest first without `toward`); fewer or none where"
            " fewer fit."
        )
    )
    credit: str = Field(description="The plain source citation (OWNER-DECISIONS 301).")


@api.post(
    "/bikeshare/stations",
    response={
        200: NearbyStationsOut,
        400: ErrorOut,
        422: ErrorOut,
        429: ErrorOut,
        500: ErrorOut,
        503: BusyOut,
    },
    summary="Three stations to pick up from (3/4 full) or return to (1/4 full), on your way first",
)
@decorate_view(
    ratelimit.rate_limited(ratelimit.BIKESHARE_STATIONS),
    json_body_only,
    errors_as_json,
)
def bikeshare_stations(request, body: NearbyStationsIn, response: HttpResponse):
    response["Cache-Control"] = "no-store"
    try:
        snapshot = micromobility.snapshot_for(body.point)
    except gbfs.Unavailable:
        refusal = JsonResponse(
            {
                # No lang is sent here (lib/stations.ts): the route's own 503 sentence, English.
                "error": bikeshare.unavailable_said(),
                "code": "bikeshare_unavailable",
            },
            status=503,
        )
        refusal["Retry-After"] = str(DEADLINE_RETRY_S)
        refusal["Cache-Control"] = "no-store"
        return refusal
    found = bikeshare.nearby_stations(body.point, body.action, snapshot, body.toward)
    availability = "unknown" if snapshot.status is None else ("stale" if snapshot.stale else "live")
    return Status(
        200,
        {
            "action": body.action,
            "availability": availability,
            "stations": [
                {
                    "station_id": s.station_id,
                    "name": s.name,
                    "lon": s.lon,
                    "lat": s.lat,
                    "percent_full": s.percent_full,
                    "distance_m": s.distance_m,
                    "bikes": s.bikes,
                    "ebikes": s.ebikes,
                    "docks": s.docks,
                    "extra_m": s.extra_m,
                    "on_the_way": s.on_the_way,
                }
                for s in found
            ],
            "credit": snapshot.system.credit,
            "counts_published": snapshot.system.counts,
        },
    )


# --- Bikeshare docks and free e-bikes on the map (v0.7.0; core.micromobility) ----------------
#
# GET /api/bikeshare/docks?bbox=west,south,east,north answers the docks and
# free e-bikes in the rider's map view, from each operator's one shared live copy. The view is
# bounded and the counts capped (core.micromobility), nothing is kept, and an operator whose
# licence is not recorded is never contacted: it is listed, with `licensed` false, and nothing
# of it is shown. A GET of a map view, as a tile is: no point of the rider's is in it.


class DocksIn(Schema):
    bbox: str = Field(
        max_length=120,
        description="The map's view: west,south,east,north in degrees, at most 0.25 by 0.2.",
    )
    operators: str = Field(
        default=",".join(o.id for o in micromobility.OPERATORS if o.on_by_default),
        max_length=400,
        description=(
            "Comma-separated operator ids to show (`operators` in the answer). Default: those"
            " on by default. Only the ones serving the view are asked, and none that is closed"
            " for its season."
        ),
    )


class DockOut(Schema):
    operator: str
    id: str
    name: str
    lon: float
    lat: float
    classic: int | None = Field(description="Classic bikes; null when availability is unknown.")
    ebikes: int | None = Field(description="E-bikes; null when availability is unknown.")
    docks: int | None = Field(description="Empty docks; null when availability is unknown.")
    bikes: int | None = Field(
        description="Bikes of both kinds; known where a feed does not tell them apart."
    )
    closed: bool = Field(description="Out of service, or silent for 30 minutes.")
    app_links: dict[str, str] = Field(
        description="https links into the operator's app, from its feed: android, ios, web."
    )


class FreeBikeOut(Schema):
    operator: str
    lon: float
    lat: float


class OperatorOut(Schema):
    id: str
    name: str
    initial: str
    colour: str
    licensed: bool = Field(description="False: its feed licence is not yet recorded; not shown.")
    on_by_default: bool
    docked: bool


class DocksOut(Schema):
    availability: Literal["live", "stale", "unknown", "unavailable"] = Field(
        description=(
            "`unknown`: the stations are known but not their counts; `unavailable`: the"
            " operator's feed could not be read."
        )
    )
    as_of: float | None = Field(description="When the feed was read, epoch seconds.")
    docks: list[DockOut]
    free_bikes: list[FreeBikeOut]
    operators: list[OperatorOut]
    credit: list[str] = Field(description="The plain source citations of what is in the view.")


def _operators_asked(text: str) -> list[micromobility.Operator]:
    """The operators of a comma-separated list, each once; ValueError on one we don't know."""
    wanted = list(dict.fromkeys(w.strip() for w in text.split(",") if w.strip()))
    unknown = [w for w in wanted if w not in micromobility.BY_ID]
    if unknown:
        raise ValueError(f"unknown operator: {', '.join(unknown)}")
    return [micromobility.BY_ID[w] for w in wanted]


@api.get(
    "/bikeshare/docks",
    response={200: DocksOut, 400: ErrorOut, 429: ErrorOut, 500: ErrorOut},
    summary="The bikeshare docks and free e-bikes in a map view, as they are now",
)
@decorate_view(ratelimit.rate_limited(ratelimit.BIKESHARE_DOCKS), errors_as_json)
def bikeshare_docks(request, params: Query[DocksIn], response: HttpResponse):
    response["Cache-Control"] = "no-store"
    try:
        box = micromobility.parse_bbox(params.bbox)
    except ValueError as error:
        return Status(400, {"error": str(error)})
    try:
        wanted = _operators_asked(params.operators)
    except ValueError as error:
        return Status(400, {"error": str(error)})
    docks: list[dict] = []
    free: list[dict] = []
    credit: list[str] = []
    availability = "unavailable"
    as_of: float | None = None
    for operator in wanted:
        if not micromobility.offered(operator) or not micromobility.serves(operator, box):
            continue
        client = micromobility.client_for(operator)
        if client is None:
            continue
        try:
            snapshot = client.snapshot()
        except gbfs.Unavailable:
            continue
        mine = (
            [
                {"operator": operator.id, **dataclasses.asdict(d)}
                for d in micromobility.docks_in(snapshot, box)
            ]
            if operator.docked
            else []
        )
        bikes = [
            {"operator": operator.id, "lon": lon, "lat": lat}
            for lon, lat in micromobility.free_bikes_in(snapshot, box)
        ]
        # A view meets one operator's area, or two whose counts are both unknown: the first's
        # availability is said.
        if operator.docked and availability == "unavailable":
            availability = (
                "unknown" if snapshot.status is None else ("stale" if snapshot.stale else "live")
            )
            as_of = snapshot.as_of
        if (mine or bikes) and snapshot.system.credit not in credit:
            credit.append(snapshot.system.credit)
        docks += mine[: micromobility.MAX_DOCKS - len(docks)]
        free += bikes[: micromobility.MAX_FREE_BIKES - len(free)]
    return Status(
        200,
        {
            "availability": availability,
            "as_of": as_of,
            "docks": docks,
            "free_bikes": free,
            "operators": [
                {
                    "id": o.id,
                    "name": o.name,
                    "initial": o.initial,
                    "colour": o.colour,
                    "licensed": micromobility.usable(o),
                    "on_by_default": o.on_by_default,
                    "docked": o.docked,
                }
                for o in micromobility.OPERATORS
            ],
            "credit": credit,
        },
    )


class SystemsIn(Schema):
    bbox: str = Field(
        max_length=120, description="The map's view, of any size: west,south,east,north."
    )
    operators: str = Field(
        default=",".join(o.id for o in micromobility.OPERATORS if o.on_by_default),
        max_length=400,
        description="Comma-separated operator ids, as GET /api/bikeshare/docks takes them.",
    )


class SystemOut(Schema):
    operator: str
    name: str
    lon: float = Field(description="Where to name it: the middle of its docks, in the view.")
    lat: float
    stations: int = Field(description="Its stations, in the view or not.")
    bikes: int | None = Field(
        description="Bikes at its stations that can be taken now; null when unknown."
    )
    counts: Literal["live", "stale", "none", "out"] = Field(
        description="Its bike counts: live, old, never published to us, or not to be had now."
    )
    closed: bool = Field(description="Closed for the winter (its months are our default).")


class SystemsOut(Schema):
    systems: list[SystemOut]


@api.get(
    "/bikeshare/systems",
    response={200: SystemsOut, 400: ErrorOut, 429: ErrorOut, 500: ErrorOut},
    summary="The bikeshare systems in a zoomed-out map view: stations, and bikes now",
)
@decorate_view(ratelimit.rate_limited(ratelimit.BIKESHARE_DOCKS), errors_as_json)
def bikeshare_systems(request, params: Query[SystemsIn], response: HttpResponse):
    response["Cache-Control"] = "no-store"
    try:
        box = micromobility.parse_bbox(params.bbox, any_size=True)
        wanted = _operators_asked(params.operators)
    except ValueError as error:
        return Status(400, {"error": str(error)})
    systems: list[dict] = []
    for operator in wanted:
        closed = micromobility.named(operator)
        if closed is None or not micromobility.serves(operator, box):
            continue
        client = micromobility.client_for(operator)
        if client is None or not operator.docked:
            continue
        try:
            found = micromobility.system_in(client.snapshot(), box)
        except gbfs.Unavailable:
            continue
        if found is not None:
            systems.append(
                {
                    "operator": operator.id,
                    "name": operator.name,
                    **dataclasses.asdict(found),
                    "closed": closed,
                }
            )
    return Status(200, {"systems": systems})


# --- Short map links (v0.7.0, "Open shared locations in RouteMaker"; core.share_links) -------
#
# POST /api/share/resolve follows a short map link (maps.app.goo.gl, goo.gl/maps, maps.apple) to
# the full link it stands for, which the browser then reads for its place. A POST, so the link
# (a place the rider may be going) is in no URL or log line; it is kept nowhere.


class ShareResolveIn(Schema):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(max_length=share_links.MAX_URL, description="A short map link.")


class ShareResolveOut(Schema):
    url: str = Field(description="The full map link the short one stands for.")


@api.post(
    "/share/resolve",
    response={200: ShareResolveOut, 400: ErrorOut, 429: ErrorOut, 500: ErrorOut, 502: ErrorOut},
    summary="Follow a short map link to the full link it stands for",
)
@decorate_view(ratelimit.rate_limited(ratelimit.SHARE_RESOLVE), json_body_only, errors_as_json)
def share_resolve(request, body: ShareResolveIn, response: HttpResponse):
    response["Cache-Control"] = "no-store"
    try:
        return Status(200, {"url": share_links.resolve(body.url)})
    except share_links.NotAShortLink:
        return Status(400, {"error": "That is not a short map link RouteMaker can open."})
    except share_links.Unresolved:
        return Status(502, {"error": "That link could not be opened just now; try again shortly."})


def _stress_of(body: RouteIn) -> int:
    """The traffic slider's position a request plans at."""
    if body.stress is not None:
        return body.stress
    return presets.stress_start(body.preset, body.carrying)


def _bikeshare_body(body: RouteIn, started: float | None) -> dict:
    """A Bikeshare or Rebalance Ride plan (`core.bikeshare`): the operator's feeds, the walks
    and the ride."""
    if started is None:
        started = routing.clock()
    bike = body.bike or presets.BIKE_CLASSIC
    profile = presets.BIKESHARE_BIKES[bike]
    dials = routing.Dials(
        stress=body.stress,
        hills=profile.hills if body.hills is None else body.hills,
        when=body.when,
        closure_bypass=tuple(body.closure_bypass),
        closures_now=body.closures_now,
        blocked=_blocked(body),
        assist=profile.assist,
        avoid_gravel=body.avoid_gravel,
        # "Keep to roads, not trails" is one switch on every ride type (463b).
        trails_off=body.trails_off,
        target_distance_m=body.target_distance_m,
        system_weight_kg=body.system_weight_kg or profile.system_weight_kg,
        # Planned for ice as any bike ride is (the owner, 2026-12-06: "Why not bikeshare?
        # People still ride in winter."): the ride between the docks; the walks to and from
        # them are weighed on foot (`_walks_for_ice`).
        ice=body.ice,
    )
    deadline = routing.Deadline(
        started + routing.PLAN_BUDGET_S - routing.ANSWER_RESERVE_S, routing.ROUTER_TIMEOUT_S
    )

    def docks_from(point: list[float]) -> gbfs.Snapshot:
        # The system local to where the ride starts: one system for a ride's both ends.
        closed = micromobility.closed_here(point)
        if closed is not None:
            raise bikeshare.NoBikeshare(bikeshare.closed_said(closed.system))
        return gbfs.without_stations(micromobility.snapshot_for(point), body.avoid_stations)

    services = bikeshare.RoutingServices(
        deadline,
        lambda points: routing.plan(
            points, body.preset, long_ride=False, started=started, dials=dials
        ),
    )

    if body.preset == presets.REBALANCE:
        # A start alone: the ride ends at the dock that needs bikes (core/bikeshare.py).
        return bikeshare.plan(
            body.points[0],
            None,
            bike,
            bikeshare.ENDING_DOCK,
            docks_from(body.points[0]),
            services,
            profile.speed_kmh,
            pickup_station=body.pickup_station,
            dropoff_station=body.dropoff_station,
            rebalance=True,
            party=body.party or 1,
        )
    last = len(body.points) - 2

    def leg(number: int) -> dict:
        # A chosen pick-up station is the start's, and a chosen drop-off station the end's (the
        # page's station lists are for those two points).
        return bikeshare.plan(
            body.points[number],
            body.points[number + 1],
            bike,
            # Left outside a dock at the destination alone: at a stop the bike goes back to one.
            (body.ending if number == last else None) or bikeshare.ENDING_DOCK,
            docks_from(body.points[number]),
            services,
            profile.speed_kmh,
            pickup_station=body.pickup_station if number == 0 else None,
            dropoff_station=body.dropoff_station if number == last else None,
            closest_start=number == 0 and bool(body.avoid_stations),
            party=body.party or 1,
        )

    found = leg(0)
    if last == 0:
        return found
    # Stops (Stephen, 2026-11-03: "Each stop starts a new trip"; Bikeshare in
    # v0.22.0): the rider returns the bike at each stop, and the trip from there is planned on its
    # own, inside the same budget. The body is the first trip's; the later ones are listed, and
    # planned again from the stop when the rider gets there (the bikes and docks free then).
    later = []
    note = None
    final = None  # the trip to the destination, where the bike may be left outside a dock
    for number in range(1, last + 1):
        # A later trip is a preview, planned again at its stop: one that cannot be planned now
        # never refuses the trip whose first leg was found (the 2026-11-07 review).
        try:
            plan = leg(number)["bikeshare"]
        except (
            bikeshare.NoBikeshare,
            gbfs.Unavailable,
            routing.TooLong,
            routing.NoRoute,
            routing.RouterUnavailable,
            routing.DeadlineExceeded,
        ) as error:
            logger.info(
                "bikeshare stops: trip from stop %d not planned: %s", number, type(error).__name__
            )
            note = LATER_NOT_PLANNED.format(stop=number + body.stops_done)
            break
        if number == last:
            final = plan
        later.append(
            {
                "stop": number + body.stops_done,
                "start": plan["start"],
                "end": plan["end"],
                "ride_m": plan["ride_m"],
                "walk_m": plan["walk_m"],
                "total_s": plan["total_s"],
                "steps": plan["steps"],
                "summary": plan["summary"],
            }
        )
    later_total = sum(trip["total_s"] for trip in later)
    # The way round an Avoid-rated junction (core.bikeshare) is the first trip too: it carries
    # the later trips as the plan does, so taking it keeps the stops.
    around = (found.get("avoid_alternate") or {}).get("bikeshare")
    for share in (found["bikeshare"], around):
        if not share:
            continue
        # Pick-up and drop-off pairs are the first trip's alone: none offered for the whole trip.
        share["options"] = []
        # Where the bike is left is the last trip's: its choice, its fee or why not. Nothing of it
        # is known while that trip is not planned.
        if final is None:
            share["endings"] = [e for e in share["endings"] if e["kind"] == bikeshare.ENDING_DOCK]
        else:
            share["ending"], share["endings"] = final["ending"], final["endings"]
            said = zip(final["notes"], final["note_kinds"], strict=True)
            outside = [text for text, kind in said if kind == "outside"]
            share["notes"] = outside + share["notes"]
            share["note_kinds"] = ["outside"] * len(outside) + share["note_kinds"]
        share["later"] = later
        share["later_note"] = note
        share["trip_total_s"] = None if note else round(share["total_s"] + later_total, 1)
    return found


# Said when a trip after a stop could not be planned just now (`_bikeshare_body`).
LATER_NOT_PLANNED = (
    "The trip from stop {stop} could not be planned just now. It is planned again when you get"
    " there, with the bikes and docks free then."
)


# A transit plan's candidate legs are routed only this long after the request arrived; the rest
# of the request's budget is the answer's own line (routing.plan).
TRANSIT_CANDIDATES_S = 12
# The trips planned in turn, at most, where one timed as routed is no longer the best. Our default
# (unmeasured): each is one or two routed rides, inside the plan's own budget.
BEST_LEFT_PASSES = 3

# Said when the router did not draw the answer's line in time.
UNROUTED_NOTE = (
    "The router did not answer in time, so the ride's line is drawn straight and its time is"
    " estimated."
)


def _unrouted_line(
    points: list[list[float]],
    preset_name: str,
    dials,
    seconds: float,
    metres: float | None = None,
) -> dict:
    """The answer's line when the router did not draw it: straight from end to end, its time
    the plan's own estimate, its streets unknown. Everything else in the body is empty. Also
    walking the whole way, the line as the pedestrian router walked it (`metres` its length)."""
    if metres is None:
        straight_m = sum(
            haversine(Point(*a), Point(*b)) for a, b in zip(points, points[1:], strict=False)
        )
        metres = straight_m * transit.DETOUR
    metres = round(metres, 1)
    preset = presets.PRESETS[preset_name]
    stress = presets.stress_start(preset_name, None) if dials.stress is None else dials.stress
    return {
        "preset": preset.name,
        "variant": preset.variant,
        "geometry": {
            "type": "LineString",
            "coordinates": [[round(lon, 6), round(lat, 6)] for lon, lat in points],
        },
        "distance_m": metres,
        "duration_s": round(seconds, 1),
        "climb_m": 0.0,
        "descent_m": 0.0,
        "stress_m": {"1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0, "5": 0.0, "unknown": metres},
        "facility_m": {"path": 0.0, "protected": 0.0, "lane": 0.0, "none": 0.0, "unknown": metres},
        "stress_adjustments": [],
        "stress_spans": [],
        "dials": {
            "stress": stress,
            "hills": preset.hills if dials.hills is None else dials.hills,
            "when": dials.when or routing.default_when(),
            "carrying": None,
            "assist": bool(dials.assist),
        },
        "hills_seek": None,
        "hills_avoid": None,
        "attribution": [],
        "leg_ends": [len(points) - 1],
        "intersections": None,
        "calm_search": None,
        "detour": None,
    }


def _walk_closures(plan: transit.Plan, zones, skip: int | None) -> list:
    """The closures the chosen trip's walks run along (`rules.along`), all but leg `skip` (the
    answer's own line, checked with its body), in trip order. A closure the trip was to go round
    that a walk still runs along (walked through where there was no way round, as
    `transit.RoutingServices` falls back) moves from `excluded` to `unexcluded`, so the summary
    does not count it as routed round."""
    if zones is None:
        return []
    checked = [*zones.passable, *zones.unexcluded, *zones.bypassed, *zones.uncertain]
    checked += zones.excluded
    found = []
    for index, leg in enumerate(plan.option.legs):
        if index == skip or leg.mode not in (transit.WALK, transit.TAKE):
            continue
        found.extend(work_zones.rules.along(leg.coordinates, checked))
    walked = {p.zone.zone_id for p in found}
    through = [z for z in zones.excluded if z.zone_id in walked]
    if through:
        zones.excluded = [z for z in zones.excluded if z.zone_id not in walked]
        zones.unexcluded.extend(through)
    return found


def _walked_line(
    plan: transit.Plan, preset_name: str, dials, services=None
) -> tuple[dict | None, transit.Plan]:
    """The answer's line is a walk (walking the whole way, or a trip whose line is a walk): the
    walk itself, as the pedestrian router walked it (or straight where it did not), timed at
    walking pace; no bike route is asked. `services` walks a leg not yet walked by the router
    (one the search walked already keeps its line and time). Returns the line and the plan with
    that walk's turns on its step, for turn by turn on foot, and the walk timed as walked: the
    infrequent departures' waits are worked out again from it, and a trip that can no longer
    catch one goes (`transit.with_rides`; hunt 4, X4-1: a 2.0 mi walk kept its 0.6 mi straight
    line's 16 min, and the trip was promised in less time than its first walk alone). The best
    left is planned instead: its own line walked here where it is a walk; where it is a ride,
    the line is None and the plan returned is that trip, for the caller to route its line (a
    walk is never drawn as a ride's line, nor a dropped trip kept)."""
    while True:
        leg = plan.legs[plan.ride]
        points = [list(p) for p in leg.coordinates]
        metres = None
        turns = leg.turns
        seconds = leg.seconds
        unwalked = services is not None and len(points) == 2
        walked = services.walk(points[0], points[-1]) if unwalked else None
        if walked is not None and len(walked.coordinates) >= 2:
            points = [list(p) for p in walked.coordinates]
            metres = walked.metres
            turns = walked.turns
            seconds = walked.seconds
        elif not leg.estimated:
            metres = sum(
                haversine(Point(*a), Point(*b)) for a, b in zip(points, points[1:], strict=False)
            )
        if turns != leg.turns:
            plan = _with_leg(plan, plan.ride, dataclasses.replace(leg, turns=turns))
        if seconds != leg.seconds:
            # As walked it may no longer be the best (2026-12-27: a 43 min trip was kept above
            # two of 27); the rider's own pick stays.
            timed = transit.with_rides(
                plan, {plan.ride: seconds}, keep=plan.picked or plan.option.hop
            )
            if timed.option.key != plan.option.key:
                # Its departure can no longer be caught, or another is now better: the best left.
                plan = timed
                if timed.option.walk or timed.legs[timed.ride].mode in (transit.WALK, transit.TAKE):
                    continue  # its own line walked, the same way
                return None, timed  # a ride's line: the caller routes it
            plan = timed
        line = _unrouted_line(points, preset_name, dials, seconds, metres)
        routed = walked is not None or (metres is not None and not leg.estimated)
        if ice_spots.scale(dials.ice) and routed:
            # The walk was chosen among the router's ways with ice weighed (`walk_pricing.icy`).
            line["ice"] = {"level": dials.ice, "applied": True, "spots": None}
        return line, plan


def _with_leg(plan: transit.Plan, index: int, leg: transit.Leg) -> transit.Plan:
    """The plan with its chosen option's leg `index` replaced."""
    option = plan.option
    legs = list(option.legs)
    legs[index] = leg
    options = list(plan.options)
    options[plan.chosen] = dataclasses.replace(option, legs=tuple(legs))
    return dataclasses.replace(plan, options=options)


def _walks_for_ice(body: RouteIn):
    """The block a plan asked with `ice` weighs its ways on foot for ice in
    (`walk_pricing.icy`): a run, a walk, and the walks of a trip or a share-bike ride."""
    weight = ice_spots.scale(body.ice)
    # The reports only on a plan on foot: a bike plan reads them for itself (`routing._plan`),
    # and its short walks to a dock or a station go without.
    on_foot = body.preset == presets.RUN or body.preset in presets.ON_FOOT_PRESETS
    reach_m = float(body.target_distance_m or 0)
    reports = routing.winter_priced(body.points, weight, reach_m) if weight and on_foot else ()
    return walk_pricing.icy(weight, reports)


# A run longer than this in straight lines is refused: a marathon's span with room to spare.
RUN_MAX_SPAN_M = 80_000


def _run_answer(request, body: RouteIn):
    """Run (`core.run_plan`): the answer, or the refusal where no way on foot was found (its
    length is refused before, in `_route_answer`)."""
    try:
        return Status(200, _run_body(body, getattr(request, "routing_started", None)))
    except run_plan.RunTimedOut as late:
        # Busy, not no way: the same retryable answer as a bike route that ran out of time.
        refusal = _error(503, str(late))
        refusal["Retry-After"] = str(DEADLINE_RETRY_S)
        return refusal
    except run_plan.RouterDown as down:
        return Status(502, {"error": str(down)})
    except run_plan.NoRun as refusal:
        return Status(422, {"error": str(refusal)})


def _ride_when(body: RouteIn, at: datetime) -> str:
    """The ride-time setting a trip or run is planned at: the rider's, else that of its
    departure where `depart_at` gives one, else the moment's.

    A trip leaving Saturday 10:00 asked for on a Wednesday took Saturday's timetable but routed
    its bike legs, junction waits and closures for Wednesday noon (the standard graph, weekday
    junction factors, Beach Drive not car-free); and a Tuesday 8 am trip asked for on a Sunday
    was priced as the weekend (hunt M2)."""
    if body.when:
        return body.when
    if body.depart_at is not None:
        return ridetime.when_at(at)
    return routing.default_when()


def _run_body(body: RouteIn, started: float | None) -> dict:
    """A run planned on foot (`core.run_plan`), answered as Walk's line is: the line, its time
    and length, and a `transit` block of one walk (mode "run") with its turns."""
    if started is None:
        started = routing.clock()
    at = body.depart_at or timezone.now()
    if at.tzinfo is None:
        at = at.replace(tzinfo=time_zones.here())
    # The closures in force at the run, matched as a ride's are: at its departure where one is
    # given, else at the ride-time dial's moment.
    when = _ride_when(body, at)
    zones_at = at if body.depart_at is not None else work_zones.ride_moment(when)
    # Not on a ride's re-plan: the target is the whole run's, and the re-plan the rest of it
    # (hunt V2, as `routing._plan`), which would otherwise share all of it among the legs left.
    target_m = (
        float(body.target_distance_m) if body.target_distance_m and not body.ride_replan else None
    )
    zones, exclude = work_zones.foot_zones(
        body.points,
        when,
        at=zones_at,
        blocked_lines=_blocked(body),
        bypass=body.closure_bypass,
        now_only=body.closures_now,
        reach_m=run_plan.zones_reach_m(body.points, target_m),
    )
    pace_kmh = run_plan.pace_of(body.run_pace_kmh)
    ask = run_plan.RunAsk(
        pace_kmh=pace_kmh,
        hills=0 if body.hills is None else body.hills,
        # Dark from the run's moment, the one its closures are matched at: a run asked for at
        # 10 pm with the dial on the weekend is Saturday morning's, not tonight's, as Reach
        # already has it (`core.reach`, hunt 2, T5). Dark at the start or at the estimated
        # finish (Stephen, 2026-11-09, hunt 4 X4-3).
        dark=run_plan.is_dark_over(
            zones_at,
            run_plan.estimated_s(body.points, pace_kmh, body.loop, target_m),
            body.when,
            body.points[0],
        ),
        loop=body.loop,
        target_m=target_m,
        exclude_polygons=tuple(exclude),
    )
    until = run_plan.deadline_from(started)
    first_started = routing.clock()
    try:
        run = run_plan.plan(body.points, ask, run_plan.Router(until))
    except (run_plan.RunTimedOut, run_plan.RouterDown):
        raise
    except run_plan.NoRun:
        # No way round the closures: run through them, each warned of, as a ride is
        # (`work_zones.drop_exclusions`); the roads the rider marked closed stay out.
        if zones is None or len(zones.exclude) <= len(zones.blocked):
            raise
        work_zones.drop_exclusions({}, zones)
        ask = dataclasses.replace(ask, exclude_polygons=tuple(zones.exclude))
        run = run_plan.plan(body.points, ask, run_plan.Router(until))
    calls = run.calls
    first_s = routing.clock() - first_started
    finish = zones_at + timedelta(seconds=run.seconds)
    if not ask.dark and run_plan.is_dark(finish, body.when, body.points[0]):
        # The estimate said the run ends in daylight, the planned run ends after dusk: plan it
        # once more with lit ways, inside the same deadline, only where as much time is left as
        # the first plan took, and keep it only where it ran whole (no call cut, no loop's
        # tries stopped for time); else the first plan stands.
        lit = dataclasses.replace(ask, dark=True)
        lit_router = run_plan.Router(until)
        if lit_router.left() < first_s:
            logger.info("a run ends after dusk: no time left to plan it again with lit ways")
        else:
            try:
                relit = run_plan.plan(body.points, lit, lit_router)
            except run_plan.NoRun as error:
                relit = None
                logger.info("a run's re-plan with lit ways found nothing: %s", error)
            calls += lit_router.calls
            kept = relit is not None and not lit_router.short
            logger.info(
                "a run ends after dusk: planned again with lit ways, %d router calls, %s",
                lit_router.calls,
                "kept" if kept else "the first plan kept",
            )
            if kept:
                run, ask = relit, lit
    dials = routing.Dials(stress=body.stress, hills=body.hills, when=when)
    answer = _unrouted_line(
        [list(p) for p in run.shape], presets.RUN, dials, run.seconds, run.metres
    )
    work_zones.with_work_zones(answer, zones)
    answer["climb_m"] = run.climb_m or 0.0
    answer["descent_m"] = run.descent_m or 0.0
    answer["leg_ends"] = run.leg_ends or answer["leg_ends"]
    answer["loop"] = run.loop
    # The loop and its target among the dials too, as a ride's (routing.py), so the connector's
    # link carries loop=1 and targetmi and a kept route re-plans as the loop it is: without
    # them a Run loop's link opened, or re-planned, as a one-way run (routing hunt 4, X4-4).
    answer["dials"]["loop"] = bool(run.loop)
    answer["dials"]["wait_weight"] = presets.wait_weight_for(presets.RUN)
    answer["dials"]["target_distance_m"] = int(target_m) if target_m else None
    answer["transit"] = run_plan.worded(transit.block(run_plan.as_plan(run, at)), run.seconds)
    # Planned for ice (`walk_pricing.icy`, the owner, 2026-12-06: "Can runs and walks be
    # done?"): the spots the run still passes, as a ride's answer lists them.
    if ice_spots.scale(body.ice):
        answer["ice"] = {"level": body.ice, "applied": True, "spots": ice_spots.public(run.ice)}
    answer["run"] = {
        "pace_kmh": ask.pace_kmh,
        "dark": ask.dark,
        "trail_m": run.trail_m,
        "signals": run.signals,
        "target_distance_m": ask.target_m,
        # A loop from a start alone is about its target, not under it: no "fits" to say.
        "fits": (
            None if ask.target_m is None or len(body.points) == 1 else run.metres <= ask.target_m
        ),
    }
    logger.info("run plan: %d router calls, %.1f s", calls, routing.clock() - started)
    return answer


def _transit_body(body: RouteIn, started: float | None) -> dict:
    """A transit ride type (`core.transit`): the options, the chosen one's first ride routed."""
    if started is None:
        started = routing.clock()
    when = body.depart_at or timezone.now()
    if when.tzinfo is None:
        when = when.replace(tzinfo=time_zones.here())
    # The service day, not the calendar date: owl trips after midnight are the day before's.
    schedule = transit.load(settings.TRANSIT_SCHEDULE_PATH, transit.moment_of(when).service_day)
    # The bike legs, junction waits and closures at the trip's own ride time (`_ride_when`).
    ride_when = _ride_when(body, when)
    # The bike ridden: the operator's classic or e-bike, or the rider's own, with a motor or not.
    share = body.preset == presets.BIKESHARE_TRANSIT
    bike = (body.bike or presets.BIKE_CLASSIC) if share else presets.BIKE_CLASSIC
    share_profile = presets.BIKESHARE_BIKES[bike]
    motor = share_profile.assist if share else bool(body.assist)
    # The docks first, and the candidates' clock after them (TB-8): a slow feed read must not
    # spend the candidates' budget. Feeds that cannot be read are no docks, with a note, not a
    # refusal (TB-2): the trip walks at both ends.
    share_snapshot = share_note = None
    if body.preset == presets.BIKESHARE_TRANSIT:
        try:
            share_snapshot = micromobility.snapshots_near(
                body.points, body.avoid_stations, transit.moment_of(when).service_day
            )
        except gbfs.Unavailable as error:
            logger.warning("bikeshare feeds unavailable for a transit plan: %s", error)
            share_snapshot = gbfs.Snapshot(fetched_at=0.0, stations=[], status={})
            share_note = "Bikeshare docks can't be read right now: walking at both ends."
    candidates_until = min(
        routing.clock() + TRANSIT_CANDIDATES_S,
        started + routing.PLAN_BUDGET_S - routing.ANSWER_RESERVE_S,
    )
    # The candidates' calls stop `TRANSIT_CANDIDATES_S` in, leaving the answer's own line
    # (routing.plan, below) the rest of the request's budget: a slow router estimates candidates,
    # it never times out the plan.
    # Novice and Nervous's transit options (v0.7.0): the bike legs priced as that ride type
    # prices roads, one level up; a share bike keeps its own pace.
    leg_preset = presets.NOVICE if body.novice_legs else body.preset
    # The legs at Novice's own traffic and hills sliders, not the ones the request carries: the
    # page offers these options with the transit ride type's starting dials (Bike + transit's
    # 70 and 0, Bikeshare + transit's 80), so the "Novice" legs were priced with Default's
    # traffic tolerance, no calm search and flat-indifferent hills, and Bikeshare + transit's
    # trip was chosen at Novice's own pricing but drawn and timed at 80 (hunt 2, C1).
    leg_stress = presets.stress_start(presets.NOVICE) if body.novice_legs else body.stress
    leg_hills = presets.PRESETS[presets.NOVICE].hills if body.novice_legs else body.hills
    if leg_hills is None and motor:
        leg_hills = presets.transit_hills(body.preset, bike, assist=motor)
    leg_costing = None
    if body.novice_legs and share:
        leg_costing = presets.costing(presets.NOVICE)
        leg_costing["bicycle"]["cycling_speed"] = share_profile.speed_kmh
    candidate_costing = leg_costing
    if candidate_costing is None:
        # The candidates priced at the rider's own traffic and hills sliders, as the answer's
        # line is (routing.plan): candidates timed at the ride type's own settings ranked one
        # trip quickest that came out slower once its line was routed at the rider's.
        stress = leg_stress
        if stress is None:
            stress = presets.stress_start(leg_preset, body.carrying)
        candidate_costing = presets.costing(leg_preset, stress, leg_hills, assist=motor)
    # The rider's own pace (Plan's Riding speed), so the trips are ranked as they are timed.
    own_speed = presets.rider_speed(body.preset, body.cycling_speed_kmh)
    if own_speed is None and body.novice_legs and motor and not share:
        # Novice has no motor of its own: its legs ride at the e-bike's pace all the same.
        own_speed = presets.PRESETS[body.preset].assist_speed_kmh
    if own_speed is not None:
        candidate_costing["bicycle"]["cycling_speed"] = own_speed
    # Every trip's walks (Walk's and Walk + transit's, and those to and from the bike or the
    # docks on Bike + and Bikeshare + transit) go round the closures that close the way on
    # foot, and the roads the rider marked closed, at the trip's departure
    # (`work_zones.foot_zones`).
    foot_zones, walk_exclude = work_zones.foot_zones(
        body.points,
        ride_when,
        at=when,
        blocked_lines=_blocked(body),
        bypass=body.closure_bypass,
        now_only=body.closures_now,
    )
    walk_keep = foot_zones.blocked if foot_zones is not None else walk_exclude
    # Every trip's rides on the graph and round the closures the answer's line takes
    # (`routing.plan`, with the `dials` below): the ride time's graph, the no-trail one with
    # "Keep to roads" on, and the closures to bicycles and the roads the rider marked closed
    # left out (hunt 2, C3: on the standard graph through every closure, the trip ranked best
    # could lose once its line was routed on the no-trail graph or round a closed bridge).
    ride_variant, ride_exclude, ride_keep = "standard", [], []
    if body.preset not in presets.ON_FOOT_PRESETS:
        # The graph served for it (`routing._served_variant`), as `routing.plan` falls back:
        # with the weekend router down or not promoted, every candidate ride was refused and
        # timed from the straight line, and the trips were ranked on those (hunt 3, T3-3).
        ride_variant = routing._served_variant(
            # Novice's legs keep Novice's graph: it takes no motor (`routing.plan`).
            presets.variant_for_ride(
                leg_preset,
                ride_when,
                assist=motor and not body.novice_legs,
                trails_off=body.trails_off,
            )
        )
        ride_zones, ride_exclude = work_zones.foot_zones(
            body.points,
            ride_when,
            at=when if body.depart_at is not None else None,
            blocked_lines=_blocked(body),
            bypass=body.closure_bypass,
            now_only=body.closures_now,
            on_foot=False,
        )
        ride_keep = ride_zones.blocked if ride_zones is not None else ride_exclude
    rides_on = {"ride_variant": ride_variant, "ride_exclude": ride_exclude, "ride_keep": ride_keep}
    services = transit.RoutingServices(
        candidates_until,
        leg_preset,
        costing=candidate_costing,
        when=ride_when,
        walk_exclude=walk_exclude,
        walk_keep=walk_keep,
        **rides_on,
    )
    # With stops, the first leg is planned here as a trip of its own; the legs after it are
    # searched once it is timed (`with_later_legs`, below).
    start, end = body.points[0], body.points[1]
    # WMATA's live reading (core.wmata_live), if any: read before the search, which ranks a
    # station with no working elevator on the way 15 min down, and used after it (below).
    live = wmata_live.client.snapshot()
    # On a federal holiday, typical Metro on the timetable WMATA's live trains show running,
    # where they can say (hunt 2, T9: `transit_live.holiday_day_type`); Sunday's otherwise.
    schedule = transit_live.with_holiday_service(schedule, live)

    def docks() -> list[gbfs.Snapshot] | None:
        # Asked for only once a trip on foot is found that a bike is barred from
        # (`transit._parked`): other plans never wait for this feed.
        try:
            day = transit.moment_of(when).service_day
            return micromobility.snapshots_near(body.points, day=day) or None
        except gbfs.Unavailable as error:
            logger.warning("bikeshare feeds unavailable for a parked bike's trip: %s", error)
            return None

    def own_bike_kmh() -> float:
        options = presets.costing(body.preset, assist=motor)["bicycle"]
        return presets.rider_speed(body.preset, body.cycling_speed_kmh) or options.get(
            "cycling_speed",
            presets.VALHALLA_DEFAULT_SPEED_KMH[options.get("bicycle_type", "Hybrid")],
        )

    def for_bikes(schedule: transit.Schedule, at: datetime) -> transit.Schedule:
        """The schedule an own bike is planned on: a station whose elevators are all out is ranked
        15 min down for it, so the next one over usually wins (Stephen, 2026-10-21). Those out
        now, for a trip leaving while they are out (`transit_live.holding`)."""
        blocked = transit_live.blocked_stations(live, transit.moment_of(at))
        return transit.with_elevators_out(
            schedule, [(station.lon, station.lat) for station in blocked]
        )

    def search(
        a: list[float],
        b: list[float],
        at: datetime,
        services=services,
        schedule=schedule,
        asked: str | None = None,
    ) -> transit.Plan:
        if body.preset == presets.WALK:
            plan = transit.plan_walk(schedule, a, b, at, services)
        elif body.preset == presets.WALK_TRANSIT:
            plan = transit.plan_walk_transit(schedule, a, b, at, services)
        elif body.preset == presets.BIKESHARE_TRANSIT:
            plan = transit.plan_bikeshare(
                schedule,
                a,
                b,
                at,
                services,
                share_snapshot,
                hop=body.novice_hop,
                party=body.party or 1,
                bike=bike,
                asked=asked,
            )
            if share_note is not None:
                plan.notes.insert(0, share_note)
        else:
            # Never parked on a trip with stops: a round trip would end at home without the bike,
            # and such a trip has no other option to choose (`transit.joined`).
            plan = transit.plan_bike(
                for_bikes(schedule, at),
                a,
                b,
                at,
                services,
                own_bike_kmh(),
                hop=body.novice_hop,
                docks=docks,
                park=len(body.points) == 2 and not body.keep_bike,
                asked=asked,
            )
        return plan

    searched = routing.clock()
    dials = routing.Dials(
        stress=leg_stress,
        hills=leg_hills,
        when=ride_when,
        # The line's closures at the trip's departure where it gives one, as its walks' are.
        zones_at=when if body.depart_at is not None else None,
        closure_bypass=tuple(body.closure_bypass),
        closures_now=body.closures_now,
        blocked=_blocked(body),
        avoid_gravel=body.avoid_gravel,
        trails_off=body.trails_off,
        assist=motor,
        # A share e-bike weighs what Bikeshare's does; the classic as it always has here.
        system_weight_kg=body.system_weight_kg
        or (share_profile.system_weight_kg if share and motor else None),
        # The lines are priced as the candidates were (`leg_costing`): a share bike priced as
        # Novice keeps the share bike's pace, so the trip is timed again (retime) at it.
        cycling_speed_kmh=(
            leg_costing["bicycle"]["cycling_speed"] if leg_costing is not None else own_speed
        ),
        # A trip's lines say no walks past busy stretches (`core.novice_walks`): the trip is
        # how Novice and Nervous gets past them here.
        novice_walks=False,
        # The bike legs planned for ice as any bike ride is (the owner, 2026-12-06); the walks
        # are weighed on foot (`_walks_for_ice`).
        ice=body.ice,
    )

    # WMATA's live reading (core.wmata_live), if any: a trip through a closed station is left out,
    # and the block says the live values (core.transit_live).
    # A plan for now takes its Metro steps' departures from WMATA's next trains, where they
    # cover them, before it is ranked.
    def chosen(plan: transit.Plan, key: str | None) -> transit.Plan:
        plan = transit_live.with_live_trains(plan, live)
        plan = transit_live.skip_closed(plan, live)
        # Novice and Nervous's hop past the busy stretch (v0.11.0): planned where there is one,
        # unless the rider chose another option.
        return transit.choose(plan, key, schedule, hop=body.novice_hop is not None)

    # A trip with stops is asked for by its legs' keys joined (`transit.joined`): the first is
    # the first leg's.
    asked_key = body.transit_option
    if asked_key is not None and len(body.points) > 2:
        asked_key = asked_key.split(transit.STOPS_KEY_SEP)[0]
    found = chosen(search(start, end, when, asked=asked_key), asked_key)

    def with_later_legs(plan: transit.Plan) -> transit.Plan:
        """Stops (Stephen, 2026-11-03: "Each stop starts a new trip"): each leg after the first
        searched as a trip of its own, leaving its stop as the leg before arrives (as timed),
        on its own service day's schedule and router calls, and its best option joined after.
        The first leg is the answer's line, timed and checked as any trip is."""
        later = list(itertools.pairwise(body.points[1:]))
        if not later:
            return plan
        plans = [plan]
        at = when + timedelta(seconds=plan.option.total_s)
        for number, (a, b) in enumerate(later):
            left = started + routing.PLAN_BUDGET_S - routing.ANSWER_RESERVE_S - routing.clock()
            leg_services = transit.RoutingServices(
                routing.clock() + max(0.0, min(TRANSIT_CANDIDATES_S, left) / (len(later) - number)),
                leg_preset,
                costing=candidate_costing,
                when=ride_when,
                walk_exclude=walk_exclude,
                walk_keep=walk_keep,
                **rides_on,
            )
            leg_schedule = transit_live.with_holiday_service(
                transit.load(settings.TRANSIT_SCHEDULE_PATH, transit.moment_of(at).service_day),
                live,
            )
            leg = chosen(search(a, b, at, leg_services, leg_schedule), None)
            plans.append(leg)
            at = at + timedelta(seconds=leg.option.total_s)
        return transit.joined(plans, body.stops_done)

    # The chosen trip's Metrobus steps' next buses (core.wmata_bus, v0.9.0), asked now, beside
    # the routing, so the answer waits for them little if at all.
    bus_ask = _ask_buses(found)

    # The trip's other walks and rides are routed for the map in what is left of the budget.
    def draw_until() -> float:
        return min(
            started + routing.PLAN_BUDGET_S - routing.ANSWER_RESERVE_S,
            routing.clock() + transit.DRAW_BUDGET_S,
        )

    draw = transit.RoutingServices(
        draw_until(),
        leg_preset,
        max_calls=transit.MAX_DRAW_CALLS,
        per_call_s=transit.DRAW_CALL_S,
        # Drawn at the candidates' pricing, the rider's sliders and pace (hunt 2, C4): at the
        # ride type's own (Bike + transit's 70 and 0, whatever the rider set) a leg drawn here
        # could show the LTS 3-4 roads the rider's settings left out, beside the candidates'
        # times.
        costing=candidate_costing,
        walk_exclude=walk_exclude,
        walk_keep=walk_keep,
        **rides_on,
    )

    def answered(answer: dict, plan: transit.Plan, lines: dict[int, dict] | None = None) -> dict:
        # The later rides routed for their stress colours (`lines`) are drawn as routed; the
        # trip's other walks and rides are routed for the map (transit.drawn).
        lines = lines or {}
        line_walked = plan.legs[plan.ride].mode in (transit.WALK, transit.TAKE)
        plan = with_later_legs(plan)
        buses = _buses_for(plan, bus_ask)
        plan = transit_live.with_live_buses(plan, buses)
        # Its time starts now: spent on the other trips routed since, it left the walks undrawn, and
        # a bus the walk misses was promised.
        draw.until = draw_until()
        again = transit.drawn(plan, draw, skip=lines)
        if again.option.key != plan.option.key:
            # A walk drawn for the map, timed as walked, can no longer catch its departure, and
            # the trip went (transit.drawn; hunt 4, X4-1): the best left is planned, its own line
            # routed or walked, and drawn in turn. Each pass drops one trip, so this ends; it is
            # not to be answered with again (`best_routed`).
            done[:] = [trip for trip in done if trip[1].option.key != plan.option.key]
            return answered(*best_left(again))
        plan = again
        # An own e-bike taken aboard is flagged where the system bans or limits them.
        block = _transit_block(
            plan, schedule, live, buses, later=when > timezone.now(), assist=bool(body.assist)
        )
        answer["transit"] = _with_leg_lines(block, lines)
        # The trip's other walks: each closure along one said, and one a walk goes through (no
        # way round it) no longer counted as routed round.
        walks = _walk_closures(plan, foot_zones, plan.option.ride if line_walked else None)
        if body.preset in presets.ON_FOOT_PRESETS or line_walked:
            # The walk's closures, warned of as a ride's are (a ride's line has its own).
            work_zones.with_work_zones(answer, foot_zones)
        notes = answer["transit"]["notes"]
        for text in dict.fromkeys(work_zones.rules.heads_up(p.zone) for p in walks):
            if text not in notes:
                notes.append(text)
        return answer

    routed_lines: dict[tuple, dict] = {}

    def line(points: list[list[float]]) -> dict | None:
        """The answer's line routed, or None when the router did not answer in time. Asked once:
        the trip planned in another's place often has the same ride."""
        ends = tuple(tuple(p) for p in points)
        if ends in routed_lines:
            return routed_lines[ends]
        try:
            answered = routing.plan(
                points, leg_preset, long_ride=False, started=started, dials=dials
            )
            # The ride type asked for, whichever ride type priced its bike leg.
            answered["preset"] = body.preset
            answered["novice"] = None
            # Novice prices its bike leg without a motor: the bike ridden still has one.
            answered["dials"]["assist"] = motor
            routed_lines[ends] = answered
            return answered
        except (routing.RouterUnavailable, routing.DeadlineExceeded) as error:
            logger.warning("transit plan: the answer's line was not routed: %s", error)
            return None

    def unrouted(points: list[list[float]], plan: transit.Plan) -> tuple[dict, transit.Plan]:
        # As a short leg is: drawn straight, the plan keeping its own (estimated) times.
        drawn = _unrouted_line(points, body.preset, dials, plan.legs[plan.ride].seconds)
        return drawn, dataclasses.replace(plan, notes=[*plan.notes, UNROUTED_NOTE])

    def walked(plan: transit.Plan, services=None) -> tuple[dict, transit.Plan, dict[int, dict]]:
        """The answer's line walked (`_walked_line`). Where the walk, timed as walked, can no
        longer catch its departure and the best trip left has a ride for its line, that trip is
        planned instead (`best_left`), never the dropped one kept (hunt 4, X4-1)."""
        answer, plan = _walked_line(plan, body.preset, dials, services)
        if answer is None:
            return best_left(plan)
        return answer, plan, {}

    # Each trip routed for this answer and still caught, as (answer, plan, lines).
    done: list[tuple[dict, transit.Plan, dict[int, dict]]] = []

    def settled(
        plan: transit.Plan,
        answer: dict,
        lines: dict[int, dict],
        timed: bool,
        keep: bool = False,
        passes: int = BEST_LEFT_PASSES,
    ) -> tuple[dict, transit.Plan, dict[int, dict]]:
        """The chosen trip with its rides timed as routed: the later rides' `lines`, and the route
        line's own `answer` (`timed`: it is a ride of the trip). The waits for infrequent
        departures are worked out again (transit.with_rides). Unless the rider picked the trip
        (`keep`), it is got off at a stop its ride passes where that is quicker
        (transit.at_passed_stops), and where another trip is now the best, that one is planned, up
        to `passes` in all: kept at its straight line's time, one was promised in 58 min and
        ridden in 85 (2026-12-27). After the last, the best of those routed is the answer."""
        rides = {**lines, plan.ride: answer} if timed else dict(lines)
        if not rides:
            return answer, plan, lines
        seconds = {index: float(a["duration_s"]) for index, a in rides.items()}
        # Their busy metres too, from the answers' own stress breakdowns, as the options say.
        busy = {index: _busy_m(a) for index, a in rides.items()}
        busy = {index: m for index, m in busy.items() if m is not None}
        try:
            stayed = transit.with_rides(plan, seconds, busy, keep=True)
        except transit.NoTransit:
            # The only trip left cannot be caught after all: one routed before it can.
            if not done:
                raise
            return best_routed(dataclasses.replace(plan, options=[], chosen=0))
        if stayed.option.key != plan.option.key:
            # Its departure cannot be caught after all, and it was left out: one trip fewer.
            return best_left(stayed, passes)
        done.append((answer, stayed, lines))
        if keep:
            # A trip with stops lists no others (`transit.joined`).
            return answer, others_timed(stayed) if len(body.points) == 2 else stayed, lines
        best = stayed
        if passes > 1:
            own = body.preset == presets.BIKE_TRANSIT
            best = transit.at_passed_stops(
                stayed,
                for_bikes(schedule, when) if own else schedule,
                start,
                end,
                {
                    index: a.get("geometry", {}).get("coordinates") or []
                    for index, a in rides.items()
                },
                own_bike_kmh() if own else transit.BIKESHARE_SPEED_KMH,
                None if own else share_snapshot,
                body.party or 1,
                bike,
                ready=trains_running,
            )
        best = dataclasses.replace(best, chosen=0)
        if best.option.key == stayed.option.key:
            return answer, best, lines
        return best_left(best, passes - 1) if passes > 1 else best_routed(best)

    def others_timed(kept: transit.Plan) -> transit.Plan:
        """The trip the rider picked, still chosen, with the trips listed above it timed as routed
        too, as many as are tried when none is picked. Left at their straight lines' times, one
        already found to take 85 min was offered again at 58, above the 64 picked (2026-12-27)."""
        plan, tried = kept, {kept.option.key}
        for _ in range(BEST_LEFT_PASSES - 1):
            top = dataclasses.replace(plan, chosen=0, picked=False)
            if top.option.key in tried:
                break
            tried.add(top.option.key)
            try:
                _, timed, _ = best_left(top, passes=1)
            except transit.NoTransit:
                break
            others = [o for o in timed.options if o.key != kept.option.key]
            options = transit.in_order([*others, kept.option])
            chosen = next(i for i, o in enumerate(options) if o.key == kept.option.key)
            plan = dataclasses.replace(kept, options=options, chosen=chosen, missed=timed.missed)
        return plan

    def best_routed(plan: transit.Plan) -> tuple[dict, transit.Plan, dict[int, dict]]:
        """The best of the trips already routed (`done`), chosen in `plan`."""
        answer, was, lines = min(done, key=lambda trip: transit.rank_key(trip[1].option))
        options = [o for o in plan.options if o.key != was.option.key] + [was.option]
        options = transit.in_order(options)
        chosen = next(i for i, o in enumerate(options) if o.key == was.option.key)
        return answer, dataclasses.replace(plan, options=options, chosen=chosen), lines

    def trains_running(plan: transit.Plan) -> transit.Plan:
        """`plan`'s trips on the live trains, less those through a station closed to them."""
        plan = transit_live.with_live_trains(plan, live)
        now = transit_live.holding(live, plan.moment)
        if now is None or plan.mode != presets.BIKE_TRANSIT:
            return plan
        open_ones = [o for o in plan.options if not transit_live.closed_on(o, now)]
        return dataclasses.replace(plan, options=open_ones, chosen=0)

    def best_left(
        timed: transit.Plan, passes: int = BEST_LEFT_PASSES
    ) -> tuple[dict, transit.Plan, dict[int, dict]]:
        """The trip planned in place of the chosen one: its departure cannot be caught after
        all and it was left out, or as routed it is no longer the best. Its own line is routed
        (or drawn start to end, or walked), and its later rides routed for their colours, and
        it is timed by them in turn (`settled`). Where the router has no time left for it, the best
        trip already routed is given back."""
        if any(trip[1].option.key == timed.option.key for trip in done):
            return best_routed(timed)
        leg = timed.legs[timed.ride]
        if timed.option.walk:
            return walked(timed)
        if body.preset in presets.ON_FOOT_PRESETS or (
            leg.mode in (transit.WALK, transit.TAKE) and not timed.option.direct
        ):
            # As the first pass: a walk of a few yards (a trip with no ride, started at the
            # stop) is drawn straight, never as a bike route over the transit.
            far = transit.line_m(leg) >= transit.MIN_LINE_M
            return walked(timed, draw if far else None)
        again_whole = timed.option.direct and body.preset == presets.BIKE_TRANSIT
        if again_whole:
            points = [list(start), list(end)]
        elif transit.line_m(leg) >= transit.MIN_LINE_M:
            points = [list(leg.coordinates[0]), list(leg.coordinates[-1])]
        else:
            again_whole = True
            points = [list(start), list(end)]
        later = {} if again_whole else _later_rides(timed, leg_preset, started, dials)
        try:
            answer = line(points)
            lines = _collected(later, started)
        finally:
            # A later ride not started yet is not asked; one still running past its wait is
            # left to its own deadline, not waited for.
            for pending in later.values():
                if isinstance(pending, Future):
                    pending.cancel()
        if answer is None:
            if done:
                return best_routed(timed)
            answer, timed = unrouted(points, timed)
            return answer, timed, lines
        # A ride drawn start to end in place of one of a few yards times nothing.
        own_line = not again_whole or timed.option.direct
        return settled(timed, answer, lines, own_line, passes=passes)

    if found.option.walk:
        return answered(*walked(found))
    leg = found.legs[found.ride]
    if body.preset in presets.ON_FOOT_PRESETS:
        # Walk + 🚆🚌 never rides: its line is its first walk, walked (straight where a few yards).
        far = transit.line_m(leg) >= transit.MIN_LINE_M
        return answered(*walked(found, draw if far else None))
    # The line is the chosen option's first ride (or walk). Riding directly there, or a line that
    # is a ride of a few yards (nothing the router could route), is drawn start to end instead, and
    # the plan keeps its own times. A line that is a walk of a few yards is drawn straight.
    short = transit.line_m(leg) < transit.MIN_LINE_M
    whole = (found.option.direct and body.preset == presets.BIKE_TRANSIT) or (
        short and leg.mode in (transit.RIDE, transit.SHARE)
    )
    retime = not whole or found.option.direct
    if not whole and leg.mode in (transit.WALK, transit.TAKE):
        # The line is a walk (Bikeshare + 🚶🚆🚌 with no ride worth a line): walked by the
        # pedestrian router, never the bike's, and timed as walked (`_walked_line`). A trip walked
        # with no ride at all has its first walk as its line however short (drawn straight).
        return answered(*walked(found, None if short else draw))
    if whole:
        ride_from, ride_to = list(start), list(end)
    else:
        ride_from = list(leg.coordinates[0])
        ride_to = list(leg.coordinates[-1])

    # Every later ride of the chosen option (the ride from the exit station to the destination,
    # the far end's bikeshare ride) is routed as the first is, with the same ride type and dials,
    # for its stress colours (the owner, v0.7.0: "it doesn't seem to include the LTS of the
    # section towards the destination"). They run beside the answer's own line on the router
    # pool (`core.parallel`, so a request never has more than its bound of router calls in
    # flight beside its own thread), inside the same budget; one that fails or runs out of time
    # keeps its plain line from the search, and the plan never fails for it.
    asked: list = []
    try:
        later = {} if whole else _later_rides(found, leg_preset, started, dials)
        asked.append(later)
        answer = line([ride_from, ride_to])
        lines = _collected(later, started)
        if answer is None:
            answer, found = unrouted([ride_from, ride_to], found)
            retime = False
        # The rider's own pick stays chosen; otherwise the best once routed is (Stephen,
        # 2026-10-21: a trip that came out at 34 min stayed chosen above riding at 31). Novice
        # and Nervous's hop, chosen because the rider asked to skip the busy stretch, stays too.
        keep = (body.transit_option is not None and found.asked is None) or found.option.hop
        answer, found, lines = settled(found, answer, lines, retime, keep)
    finally:
        # A later ride not started yet is not asked; one still running past its wait is left
        # to its own deadline, not waited for.
        for later in asked:
            for pending in later.values():
                if isinstance(pending, Future):
                    pending.cancel()
    answer = answered(answer, found, lines)
    logger.info(
        "transit plan %s: search %.1f s (candidates %.1f s, %d calls), line %.1f s",
        body.preset,
        searched - started - services.spent_s,
        services.spent_s,
        services.calls,
        routing.clock() - searched,
    )
    return answer


def _busy_m(answered: dict) -> float | None:
    """A routed answer's metres on busy roads (LTS 3 and up), or None without its breakdown."""
    stress = answered.get("stress_m")
    if not stress:
        return None
    return float(sum(stress.get(key, 0.0) for key in ("3", "4", "5")))


def _later_rides(
    plan: transit.Plan,
    leg_preset: str,
    started: float,
    dials: routing.Dials,
) -> dict[int, Future | Callable[[], dict | None]]:
    """Each ride of the chosen option after its route line (own bike or share bike, long
    enough to route): the same ride type, dials and budget, by the leg's index in the option.
    Sent to the router pool (`core.parallel`) to run beside the route line; where the pool is
    off (ROUTER_PARALLEL_CALLS=1), kept to run in turn after the line (`_collected`), so the
    line is never kept waiting behind them."""
    option = plan.option
    if option.parked_at is not None:
        # The only later ride is a bikeshare bike's, at its pace, not the rider's own; and a
        # classic (`transit._parked`), so without the motor or the hills start of an own e-bike.
        classic = presets.BIKESHARE_BIKES[presets.BIKE_CLASSIC]
        dials = dataclasses.replace(
            dials,
            cycling_speed_kmh=classic.speed_kmh,
            assist=False,
            hills=classic.hills if dials.assist else dials.hills,
        )
    later: dict[int, Future | Callable[[], dict | None]] = {}
    for index, leg in enumerate(option.legs):
        if index == option.ride or leg.mode not in (transit.RIDE, transit.SHARE):
            continue
        if transit.line_m(leg) < transit.MIN_LINE_M:
            continue
        points = [list(leg.coordinates[0]), list(leg.coordinates[-1])]
        if parallel.enabled():
            later[index] = parallel.submit(_leg_line, points, leg_preset, started, dials)
        else:
            later[index] = partial(_leg_line, points, leg_preset, started, dials)
    return later


def _leg_line(points: list[list[float]], leg_preset: str, started: float, dials) -> dict | None:
    """A later ride's line routed for its stress colours, or None: whatever goes wrong, the
    leg keeps the plain line it was found with. Without the request's timing recorder: a
    plan restarts its recorder's phases, which are the answer's own line's."""
    token = timing.start(None)
    on_pool = parallel.inside()
    try:
        return routing.plan(points, leg_preset, long_ride=False, started=started, dials=dials)
    except Exception as error:  # a later leg never fails the plan
        logger.warning("transit plan: a later ride's line was not routed: %s", error)
        return None
    finally:
        timing.stop(token)
        if on_pool:
            # The pool thread's own database connection (the plan reads the approved
            # junctions and the stress join): closed, as a pool thread is not the request's.
            connections.close_all()


def _collected(later: dict, started: float) -> dict[int, dict]:
    """The later rides that were routed in time, by leg index. A call still running when the
    request's router budget ends is let go: its leg keeps its plain line. One kept to run in
    turn (the pool off) runs here, after the line, while the budget lasts."""
    out: dict[int, dict] = {}
    end = started + routing.PLAN_BUDGET_S - routing.ANSWER_RESERVE_S
    for index, pending in later.items():
        if not isinstance(pending, Future):
            answered = pending() if routing.clock() < end else None
        else:
            try:
                answered = pending.result(timeout=max(0.0, end - routing.clock()))
            except FutureTimeout:
                logger.warning("transit plan: a later ride's line ran out of time")
                continue
        if answered is not None:
            out[index] = answered
    return out


def _with_leg_lines(block: dict, lines: dict[int, dict]) -> dict:
    """The `transit` block with each routed later ride's step drawn as routed, with its stress
    sections in the form the route's own line has them (`stress_spans`), for the map, its
    legend and the words to colour and say alike."""
    steps = block["steps"]
    for index, answered in lines.items():
        if index >= len(steps) or steps[index]["route_line"]:
            continue
        coordinates = answered.get("geometry", {}).get("coordinates") or []
        spans = answered.get("stress_spans")
        if len(coordinates) < 2 or not spans:
            continue
        steps[index]["coordinates"] = coordinates
        steps[index]["stress_spans"] = spans
        # Its length, climb and elevation, so the trip's totals and chart cover every ride, not
        # the first alone (Stephen, 2026-10-21: "The elevation and climbs are only shown for
        # the first stretch in a multi-modal trip").
        for field in ("distance_m", "climb_m", "descent_m", "profile"):
            if answered.get(field) is not None:
                steps[index][field] = answered[field]
    return block


def _transit_block(
    plan: transit.Plan, schedule, live, buses=None, later: bool = False, assist: bool = False
) -> dict:
    """The answer's `transit` block, with WMATA's live values where there are any. `later`: the
    trip leaves later than now. `assist`: the rider's own bike is an e-bike."""
    block = transit.block(plan, schedule, later, assist)
    return transit_live.annotate(block, plan, live, buses)


# Two threads for the plans' bus questions (core.wmata_bus.lives, which asks its stops at once).
_BUS_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="wmata-bus")


def _ask_buses(plan: transit.Plan) -> tuple[str, Future] | None:
    """The chosen trip's live bus lines, asked in the background; None with nothing to ask."""
    legs = transit_live.bus_legs(plan)
    if not legs or not wmata_live.configured():
        return None
    return plan.option.key, _BUS_POOL.submit(wmata_bus.client.lives, legs)


def _buses_for(plan: transit.Plan, asked) -> wmata_bus.StepLives | None:
    """The live bus lines for the trip answered: the ones asked, if it is still the trip asked
    about (else asked again), within `wmata_bus.PLAN_BUDGET_S`."""
    if asked is not None and asked[0] == plan.option.key:
        try:
            return asked[1].result(timeout=wmata_bus.PLAN_BUDGET_S)
        except Exception:  # noqa: BLE001 - a bus line is never worth a plan
            return None
    legs = transit_live.bus_legs(plan)
    if not legs or not wmata_live.configured():
        return None
    return wmata_bus.client.lives(legs)


def _transit_refusal(message: str, code: str, status: int):
    refusal = JsonResponse({"error": message, "code": code}, status=status)
    if status == 503:
        refusal["Retry-After"] = str(DEADLINE_RETRY_S)
    return refusal


# --- Stations closed for the day (the owner, 2026-10-12) ----------------------------------
#
# GET /api/transit/closures lists the rail stations with no service at all on a service day (a
# weekend or holiday a line does not run, or a closure published in the timetable), for the
# map to strike through and grey. A station outside its hours on a day it runs is not listed.


class ClosuresIn(Schema):
    at: datetime | None = Field(
        default=None,
        description=(
            "When, ISO 8601 (local time in Washington without an offset), within a year of"
            " now. Absent: now."
        ),
    )

    @field_validator("at")
    @classmethod
    def _at_near_now(cls, value: datetime | None) -> datetime | None:
        return near_now(value)


class ClosedStationOut(Schema):
    name: str
    system: str = Field(description='The system, by name: "Metro", "MARC".')
    lon: float
    lat: float
    reason: str = Field(description='"no MARC weekend service"')


class StationAlertOut(Schema):
    name: str
    lon: float
    lat: float
    alert: bool = Field(description="A WMATA incident names this station.")
    elevator_out: bool = Field(description="WMATA lists an elevator out here.")


class ClosuresOut(Schema):
    service_day: str = Field(description="The GTFS service day (before 3 am, the day before).")
    stations: list[ClosedStationOut]
    alerts: list[StationAlertOut] = Field(
        default_factory=list,
        description="Asked for now only: open Metro stations with a WMATA alert or elevator out.",
    )


@api.get(
    "/transit/closures",
    response={200: ClosuresOut, 400: ErrorOut, 429: ErrorOut, 500: ErrorOut, 503: BusyOut},
    summary="The rail stations with no service at all on a day, to grey on the map",
)
@decorate_view(ratelimit.rate_limited(ratelimit.COVERAGE), errors_as_json)
def transit_closures(request, params: Query[ClosuresIn], response: HttpResponse):
    when = params.at or timezone.now()
    if when.tzinfo is None:
        when = when.replace(tzinfo=ridetime.ZONE)
    try:
        schedule = transit.load(settings.TRANSIT_SCHEDULE_PATH, transit.moment_of(when).service_day)
    except transit.Unavailable:
        # No lang is sent here (the map's station layers): English, the route's own sentence.
        return _transit_refusal(transit.unavailable_said(), "transit_unavailable", 503)
    moment = transit.moment_of(when)
    stations = [
        {
            "name": c.stop.name,
            "system": c.system.name,
            "lon": c.stop.point[0],
            "lat": c.stop.point[1],
            "reason": c.reason,
        }
        for c in transit.closed_stations(schedule, moment)
    ]
    # Asked for now (no `at`): the Metro stations WMATA's incidents say are closed (the owner,
    # 2026-10-18), struck through on the map as a timetable closure is. Short-lived, so cached
    # for a minute, not five.
    live = wmata_live.client.snapshot() if params.at is None else None
    # Metro's own alone: another system's station may have the same name (VRE's Union Station).
    named = {s["name"] for s in stations if s["system"] == transit_live.METRO}
    seen: set[str] = set()
    for code in live.closed() if live is not None else {}:
        station = live.stations.get(code)
        if station is None or station.name in named or station.name in seen:
            continue
        seen.add(station.name)
        stations.append(
            {
                "name": station.name,
                "system": transit_live.METRO,
                "lon": station.lon,
                "lat": station.lat,
                "reason": "WMATA service alert",
            }
        )
    response["Cache-Control"] = f"public, max-age={60 if live is not None else 300}"
    return {
        "service_day": moment.service_day.isoformat(),
        "stations": stations,
        "alerts": _station_alerts(live, named | seen),
    }


def _station_alerts(live, closed_metro: set[str]) -> list[dict]:
    """The Metro stations a WMATA incident names, and those with an elevator out, for their
    small badges on the map (the owner, 2026-10-18: "Put a little notice marker on all the
    stations that have alerts", "For elevator out, use an X'd out elevator icon"). A closed
    station is struck through instead; a line-wide incident badges no station."""
    if live is None:
        return []
    named = live.named()
    lifts = live.elevator_out_codes()
    out: dict[str, dict] = {}
    for code in sorted(named | lifts):
        station = live.stations.get(code)
        if station is None or station.name in closed_metro:
            continue
        item = out.setdefault(
            station.name,
            {
                "name": station.name,
                "lon": station.lon,
                "lat": station.lat,
                "alert": False,
                "elevator_out": False,
            },
        )
        item["alert"] = item["alert"] or code in named
        item["elevator_out"] = item["elevator_out"] or code in lifts
    return list(out.values())


# --- A station's times, for its card (the owner, 2026-10-12) -------------------------------
#
# GET /api/transit/station-times: the lines at a map station now (or `at`), from the installed
# schedule (Metro on its typical timetable where no WMATA GTFS is): a frequent line's minutes
# between trains, and a commuter line's next train each way (core.transit.station_times). Small,
# and cached by the browser for a minute. With `all=1`, a commuter line's rest of today's trains
# each way too: the card's Timetable button. 503 where no schedule can be read: the card just says
# no times.


class StationTimesIn(Schema):
    lon: float = Field(ge=-180, le=180, description="The map station's point.")
    lat: float = Field(ge=-90, le=90)
    bus: bool = Field(
        default=False,
        description="A bus stop's card (GET /api/transit/stops): its buses, not trains.",
    )
    ferry: bool = Field(
        default=False,
        description="A ferry dock's card: its ferries, not trains. Ignored with `bus`.",
    )
    all: bool = Field(
        default=False,
        description=(
            "The station's timetable: each commuter line's `next` way also lists `departures`,"
            " the rest of that way's trains today. Ignored with `bus`."
        ),
    )
    at: datetime | None = Field(
        default=None,
        description=(
            "When, ISO 8601 (local time at the station without an offset), within a year of"
            " now. Absent: now."
        ),
    )

    @field_validator("at")
    @classmethod
    def _at_near_now(cls, value: datetime | None) -> datetime | None:
        return near_now(value)


class DepartureOut(Schema):
    time: str = Field(description='Local clock time: "5:42 pm".')
    at: datetime = Field(description="The departure, with its offset.")
    toward: str = Field(description="This train's last stop.")


class LineTimeOut(Schema):
    system: str = Field(description='The system, by name: "Metro", "MARC", "VRE".')
    mode: str = Field(default="rail", description='The system\'s mode: "metro", "rail", "bus", ...')
    line: str = Field(description='"Red Line", "Penn Line".')
    station: str = Field(description="The stop's name in the timetable.")
    kind: Literal["every", "next", "none"] = Field(
        description=(
            "`every`: a frequent line, `every_min` minutes between trains. `next`: the next train"
            " toward `toward`, at `time`. `none`: no more trains today toward `toward` (none at"
            " all today when `today` is false; `toward` null for both ways)."
        )
    )
    every_min: int | None = None
    toward: str | None = Field(default=None, description="The train's last stop.")
    time: str | None = Field(default=None, description='Local clock time: "5:42 pm".')
    at: datetime | None = Field(default=None, description="The departure, with its offset.")
    today: bool = True
    departures: list[DepartureOut] | None = Field(
        default=None,
        description=(
            "With `all`: a commuter line's trains left today that way, the next first; null"
            " otherwise (a frequent line's, a bus's, or without `all`)."
        ),
    )
    credit: str = Field(
        default="",
        description=(
            "The system's timetable credit, as its plans carry it (systems.json `credit`): some"
            " agencies' terms ask for words of their own (Fairfax Connector's)."
        ),
    )
    color: str | None = Field(
        default=None,
        description=(
            "A rail line's colour, \"#FB1303\": the feed's GTFS `route_color` (or systems.json"
            " `colors`); null where it gives none, and for a bus."
        ),
    )


class LiveTrainOut(Schema):
    line: str = Field(description='"Red Line".')
    toward: str = Field(description="The train's last stop.")
    end: list[float] | None = Field(
        default=None, description="WMATA's [lon, lat] for that last stop; null with no code."
    )
    track: str | None = Field(
        default=None,
        description=(
            'The platform track the trains leave from, "B01:1" (WMATA\'s station code and Group):'
            " trains on one track go one way. Null where WMATA gave no group."
        ),
    )
    minutes: list[int] = Field(description="Minutes until the next trains that way (0: arriving).")
    when: str = Field(description='"3 min, 11 min"; "arriving", "boarding".')


class LiveElevatorOut(Schema):
    words: str = Field(
        description='"Elevator out at Gallery Place: carry your bike on the stairs."'
    )
    where: str = Field(description="WMATA's description of the unit.")


class StationLiveOut(Schema):
    station: str
    trains: list[LiveTrainOut]
    elevators: list[LiveElevatorOut]
    alerts: list[str] = Field(description="WMATA's rail incidents on the station's lines.")
    credit: str = Field(description='"Data: WMATA".')
    as_of: str = Field(description="When WMATA was read, local ISO time.")


class LiveArrivalOut(Schema):
    system: str = Field(description='The system, by name: "PRT", "Ride On".')
    mode: str = Field(description='The system\'s mode: "bus", "light-rail", ...')
    line: str = Field(description='The route, as `lines` names it: "46", "Red Line".')
    toward: str | None = Field(
        default=None,
        description="The trip's last stop by the timetable; null where the feed does not say.",
    )
    at: list[int] = Field(
        default_factory=list,
        description=(
            "Each of the next arrivals as epoch seconds: the card counts its minutes from these"
            " when it draws them, so a kept answer does not say old minutes."
        ),
    )
    minutes: list[int] = Field(
        description="Minutes until each arrival when answered (0: now), for an older page."
    )
    times: list[str] = Field(description='The same arrivals as local clock times: "5:42 pm".')
    color: str | None = Field(default=None, description="A rail line's colour, as `lines` gives.")
    credit: str = Field(description='The feed\'s credit: "Data: Pittsburgh Regional Transit".')
    rider_terms: str | None = Field(
        default=None,
        description="Our page of terms these times are used under, where the feed asks.",
    )


class StationTimesOut(Schema):
    service_day: str = Field(description="The GTFS service day (before 3 am, the day before).")
    source: Literal["scheduled"] = Field(description="Where `lines` are from: the timetable.")
    lines: list[LineTimeOut]
    live: StationLiveOut | None = Field(
        default=None,
        description="A Metro station's live values (core.transit_live.station); null where none.",
    )
    arrivals: list[LiveArrivalOut] = Field(
        default_factory=list,
        description=(
            "Live arrivals from the agencies' GTFS-realtime (core.live_arrivals), by line and"
            " way: a line here is said live, its `lines` entries are the fallback. Empty where"
            " no feed, key or prediction is to hand, and with `at`."
        ),
    )


@api.get(
    "/transit/station-times",
    response={200: StationTimesOut, 400: ErrorOut, 429: ErrorOut, 500: ErrorOut, 503: BusyOut},
    summary="A rail station's lines now: minutes between trains, or the next train each way",
)
@decorate_view(ratelimit.rate_limited(ratelimit.STATION_TIMES), errors_as_json)
def transit_station_times(request, params: Query[StationTimesIn], response: HttpResponse):
    when = params.at or timezone.now()
    if when.tzinfo is None:
        when = when.replace(tzinfo=time_zones.zone_at(params.lon, params.lat))
    try:
        schedule = transit.load(settings.TRANSIT_SCHEDULE_PATH, transit.moment_of(when).service_day)
    except transit.Unavailable:
        # No lang is sent here (the map's station layers): English, the route's own sentence.
        return _transit_refusal(transit.unavailable_said(), "transit_unavailable", 503)
    moment = transit.moment_of(when)
    timetable = params.all and not params.bus
    found = transit.station_times(
        schedule,
        (params.lon, params.lat),
        when,
        bus=params.bus,
        timetable=timetable,
        ferry=params.ferry,
    )
    # Live values only for now: a time asked for (`at`) is the timetable's alone.
    live = (
        None
        if params.at or params.bus or params.ferry
        else transit_live.station((params.lon, params.lat), wmata_live.client.snapshot())
    )
    # The agencies' live arrivals at this stop (the owner, 2026-12-20: "When pressing the bus
    # stop, look up the live data"), read as the card opens; the timetable's where none.
    now = when.timestamp()
    arrivals = (
        []
        if params.at or params.all
        else live_arrivals.arrivals(
            schedule, (params.lon, params.lat), params.bus, now, ferry=params.ferry
        )
    )
    with time_zones.at(time_zones.zone_at(params.lon, params.lat)):
        said = [live_arrivals.as_out(a, now) for a in arrivals]
    # Live arrivals are kept 15 s (the page's own cache matches, lib/stationTimes.ts), so with the
    # feed's own 30 s a prediction is at most about a minute old; the minutes are counted on the
    # page from each arrival's `at`.
    response["Cache-Control"] = (
        "public, max-age=15" if arrivals else "public, max-age=30" if live else "public, max-age=60"
    )
    return {
        "service_day": moment.service_day.isoformat(),
        "source": transit.SCHEDULED,
        "lines": [_line_time(t, moment.service_day, departures=timetable) for t in found],
        "live": live,
        "arrivals": said,
    }


# --- The map's transit layer: stations and bus stops by box (the owner, 2026-12-18) ---------
#
# GET /api/transit/stops: the installed schedule's stops inside the map's view, each saying whether
# a bike boards there (core.transit.map_stops): rail stations from zoom 10, bus stops too from zoom
# 15, Metro left out (the map draws it from its own files). The page asks for a box snapped to a
# grid, so a pan back is the browser's cache; cached an hour. A box too wide for its zoom is refused
# (400); 503 where no schedule can be read, and the map then draws what it did before.


class TransitStopsIn(Schema):
    w: float = Field(ge=-180, le=180, description="The box's west edge.")
    s: float = Field(ge=-90, le=90)
    e: float = Field(ge=-180, le=180)
    n: float = Field(ge=-90, le=90)
    zoom: float = Field(ge=0, le=24, description="The map's zoom: rail from 10, bus from 15.")


class MapStopOut(Schema):
    system: str = Field(description='The system, by name: "PRT Light Rail", "Ride On".')
    name: str
    lon: float
    lat: float
    bus: bool = Field(description="A bus stop; else a rail station or a ferry dock.")
    bike: Literal["yes", "no", "unclear"] = Field(
        default="yes",
        description=(
            "Whether a bike boards here by the agency's rule: `no` (walk, or park the bike and"
            " ride), `unclear` (a bus agency that states no rule: taken as yes)."
        ),
    )
    colors: list[str] = Field(
        default_factory=list,
        description=(
            "A rail station's lines' colours, \"#FB1303\", in its system's order of lines (the"
            " feed's GTFS `route_color`); empty for a bus stop or lines with none."
        ),
    )
    rule: str | None = Field(
        default=None,
        description=(
            "The agency's bike rule in a few words, where it bars bikes at some hours or on some"
            ' days: "No bikes weekdays 6:30-9:30 am or 3:30-6:30 pm."; null otherwise.'
        ),
    )
    commuter: bool = Field(
        default=False,
        description=(
            "A commuter bus stop: served only at rush hour, or by a commuter bus agency. The map"
            " shows it only fully zoomed in."
        ),
    )
    ferry: bool = Field(
        default=False,
        description="A ferry dock, shown from a station's zooms; no other stop has it.",
    )
    street: bool = Field(
        default=False,
        description=(
            "A rail stop of lines that stop every few blocks, as a trolley's: the map shows it only"
            " closer in than a station. No other stop has it."
        ),
    )


class TransitStopsOut(Schema):
    stops: list[MapStopOut]
    truncated: bool = Field(description="More stops are in the box than one answer holds.")


@api.get(
    "/transit/stops",
    response={200: TransitStopsOut, 400: ErrorOut, 429: ErrorOut, 500: ErrorOut, 503: BusyOut},
    summary="The transit stations and bus stops inside a box, for the map's transit layer",
    exclude_unset=True,  # `ferry` is said of a dock alone
)
@decorate_view(ratelimit.rate_limited(ratelimit.TRANSIT_STOPS), errors_as_json)
def transit_stops(request, params: Query[TransitStopsIn], response: HttpResponse):
    if params.e <= params.w or params.n <= params.s:
        return Status(
            400, {"error": "The box must be east of its west edge and north of its south."}
        )
    span = (
        transit.MAP_BUS_SPAN_DEG
        if params.zoom >= transit.MAP_BUS_MIN_ZOOM
        else transit.MAP_RAIL_SPAN_DEG
    )
    # The page asks for at most the span, snapped to its grid: a float's last digit is not wider.
    if max(params.e - params.w, params.n - params.s) > span + 1e-6:
        return Status(400, {"error": f"The box is too wide for zoom {params.zoom:g}."})
    try:
        schedule = transit.load(
            settings.TRANSIT_SCHEDULE_PATH, transit.moment_of(timezone.now()).service_day
        )
    except transit.Unavailable:
        return _transit_refusal(transit.unavailable_said(), "transit_unavailable", 503)
    found, truncated = transit.map_stops(
        schedule, (params.w, params.s, params.e, params.n), params.zoom
    )
    response["Cache-Control"] = "public, max-age=3600"
    return {
        "stops": [
            {
                "system": stop.system,
                "name": stop.name,
                "lon": round(stop.point[0], 5),
                "lat": round(stop.point[1], 5),
                "bus": stop.bus,
                "bike": stop.bike,
                "colors": list(stop.colors),
                "rule": stop.rule or None,
                "commuter": stop.commuter,
                **({"ferry": True} if stop.ferry else {}),
                **({"street": True} if stop.street else {}),
            }
            for stop in found
        ],
        "truncated": truncated,
    }


class NextVehicleIn(Schema):
    system: Literal["Metro", "Metrobus"] = Field(description="The step's system.")
    line: str = Field(
        min_length=1, max_length=40, description='The step\'s line: "Red Line"; a route: "52".'
    )
    lon: float = Field(ge=-180, le=180, description="The boarding station or stop's point.")
    lat: float = Field(ge=-90, le=90)
    to_lon: float = Field(ge=-180, le=180, description="The step's last stop: its way.")
    to_lat: float = Field(ge=-90, le=90)


class NextVehicleOut(Schema):
    kind: Literal["train", "bus"]
    text: str = Field(
        description=(
            '"Next Red Line train is at Dupont Circle, 2 stations away."; "Bus 52 is 0.8 mi'
            ' away (1.3 km), 3 stops back."'
        )
    )
    label: str = Field(description="The map mark's name, for a screen reader.")
    point: list[float] = Field(description="[lon, lat] for the map's mark.")
    away: int | None = Field(
        description="Stations (or stops) before the rider's, for saying it again on a change."
    )
    credit: str = Field(description='"Data: WMATA".')
    source: Literal["live"] = "live"
    as_of: str = Field(description="When WMATA was read, local ISO time.")


class NextVehicleAnswer(Schema):
    vehicle: NextVehicleOut | None = Field(
        description="Where the next one the step's way is; null with no reading or none coming."
    )


@api.get(
    "/transit/next-vehicle",
    response={200: NextVehicleAnswer, 400: ErrorOut, 429: ErrorOut, 500: ErrorOut},
    summary="Where the next Metro train or Metrobus is, for a rider waiting to board it",
)
@decorate_view(ratelimit.rate_limited(ratelimit.NEXT_VEHICLE), errors_as_json)
def transit_next_vehicle(request, params: Query[NextVehicleIn], response: HttpResponse):
    """Asked about every 25 s by the page while its rider waits at a boarding (Ride mode, at the
    end of the ride to it), and never otherwise. With no WMATA key, WMATA not answering, or
    nothing matched, `vehicle` is null and the page shows nothing (core.wmata_trains,
    core.wmata_bus)."""
    board, alight = (params.lon, params.lat), (params.to_lon, params.to_lat)
    response["Cache-Control"] = "private, max-age=15"
    if not wmata_live.configured():
        return {"vehicle": None}
    if params.system == "Metro":
        found = transit_live.train_where(
            wmata_live.client.snapshot(), board, alight, params.line, wmata_trains.client.snapshot()
        )
        return {"vehicle": transit_live.vehicle_out("train", found)}
    try:
        today = transit.moment_of(timezone.now()).service_day
        schedule = transit.load(settings.TRANSIT_SCHEDULE_PATH, today)
    except transit.Unavailable:
        schedule = None
    back = transit_live.bus_stops_back(schedule, params.line, board, alight)
    found = wmata_bus.client.where(params.line, board, alight, back)
    return {"vehicle": transit_live.vehicle_out("bus", found)}


def _line_time(t: transit.LineTime, service_day, departures: bool = False) -> dict:
    # After midnight, a way's next train may be the new day's first: its own service day.
    service_day = t.service_day or service_day
    zone = time_zones.zone_at(*t.stop.point)

    def instant(minute: float) -> str:
        at = transit.day_zero(service_day) + timedelta(minutes=round(minute))
        return at.astimezone(zone).isoformat()

    timetable = None
    if departures and t.kind == transit.NEXT and t.departures:
        timetable = [
            {
                "time": transit.clock(minute, service_day, zone),
                "at": instant(minute),
                "toward": toward,
            }
            for minute, toward in t.departures
        ]
    return {
        "system": t.system.name,
        "mode": t.system.mode,
        "line": t.route,
        "station": t.stop.name,
        "kind": t.kind,
        "every_min": t.every_min,
        "toward": t.toward,
        "time": None if t.depart is None else transit.clock(t.depart, service_day, zone),
        "at": None if t.depart is None else instant(t.depart),
        "today": t.today,
        "departures": timetable,
        "credit": t.system.credit,
        "color": t.system.color(t.route),
    }


def _plan(
    request,
    body: RouteIn,
    response: HttpResponse,
    long_ride: bool,
    long_calm: bool = False,
    far: bool = False,
):
    started = getattr(request, "routing_started", None)
    # A rider's plan on this worker: a later look running here gives way at once (an ordinary
    # plan's in `_planned`, once no kept answer is found for it).
    if body.preset in presets.TRANSIT_PRESETS or body.preset in presets.BIKESHARE_PRESETS:
        calmer_later.give_way()
    if body.preset in presets.TRANSIT_PRESETS:
        try:
            return Status(200, _transit_body(body, started))
        except transit.NoTransit as refusal:
            return _transit_refusal(str(refusal), "no_transit", 422)
        except transit.Unavailable as error:
            logger.warning("transit plan refused: %s", error)
            return _transit_refusal(transit.unavailable_said(), "transit_unavailable", 503)
        except gbfs.Unavailable:
            return _transit_refusal(bikeshare.unavailable_said(), "transit_unavailable", 503)
        except (
            routing.TooLong,
            routing.NoRoute,
            routing.RouterUnavailable,
            routing.DeadlineExceeded,
        ) as error:
            return _router_refusal(error, body)
    if body.preset in presets.BIKESHARE_PRESETS:
        try:
            return Status(200, _bikeshare_body(body, started))
        except bikeshare.NoBikeshare as refusal:
            return JsonResponse({"error": str(refusal), "code": "no_bikeshare"}, status=422)
        except gbfs.Unavailable:
            refusal = JsonResponse(
                {"error": bikeshare.unavailable_said(), "code": "bikeshare_unavailable"},
                status=503,
            )
            refusal["Retry-After"] = str(DEADLINE_RETRY_S)
            return refusal
        except (
            routing.TooLong,
            routing.NoRoute,
            routing.RouterUnavailable,
            routing.DeadlineExceeded,
        ) as error:
            return _router_refusal(error, body)
    try:
        planned = _planned(
            body,
            _bike_dials(body),
            started,
            long_ride,
            long_calm,
            _later_asked(request, body),
            typed=calmer_later.typed(request),
            think=calmer_later.think(request),
            far=far,
            making=calmer_later.give_way,
        )
        return Status(200, planned)
    except (
        routing.TooLong,
        routing.NoRoute,
        routing.RouterUnavailable,
        routing.DeadlineExceeded,
    ) as error:
        return _router_refusal(error, body, long_ride or long_calm)


def _blocked(body: RouteIn) -> tuple[tuple[tuple[float, float], ...], ...]:
    """The roads the rider marked closed on this ride (`blocked_lines`), as the dials hold them."""
    return tuple(tuple((p[0], p[1]) for p in line) for line in body.blocked_lines)


def _start_time(body: RouteIn | LoopShapesIn) -> tuple[str | None, datetime | None]:
    """The ride time and the closures' moment a bike ride is planned at. With a start time
    (`depart_at`, Plan's day and time; the owner, 2026-11-13: Plan only), the ride time is that
    moment's where the rider chose none, and the closures are those in force then, as a transit
    trip's are (`_ride_when`)."""
    at = body.depart_at
    if at is not None and at.tzinfo is None:
        at = at.replace(tzinfo=time_zones.here())
    return body.when or (ridetime.when_at(at) if at is not None else None), at


def _bike_dials(body: RouteIn) -> routing.Dials:
    """The dials of a bike-only plan (not Bikeshare's nor a transit trip's), as asked."""
    when, at = _start_time(body)
    return routing.Dials(
        stress=body.stress,
        hills=body.hills,
        when=when,
        zones_at=at,
        closure_bypass=tuple(body.closure_bypass),
        closures_now=body.closures_now,
        blocked=_blocked(body),
        barrier_avoid=tuple((p[0], p[1]) for p in body.barrier_avoid),
        carrying=body.carrying,
        assist=body.assist,
        avoid_gravel=body.avoid_gravel,
        fewer_turns=body.fewer_turns,
        paved=body.paved,
        avoid_ferries=body.avoid_ferries,
        wait_weight=body.wait_weight,
        sharp_turn_weight=body.sharp_turn_weight,
        turn_cost_s=body.turn_cost_s,
        bend_weight=body.bend_weight,
        trails_off=body.trails_off,
        easy_mtb=body.easy_mtb,
        target_distance_m=body.target_distance_m,
        system_weight_kg=body.system_weight_kg,
        cycling_speed_kmh=presets.rider_speed(body.preset, body.cycling_speed_kmh),
        loop=body.loop,
        out_and_back=body.out_and_back,
        ice=body.ice,
        debug_junctions=body.debug_junctions,
        # Mountain Bike's level 0 (no trails, the Surface setting) is planned as `mtb_done`.
        mtb_level=None if _no_mtb_trails(body) else body.mtb_level,
        mtb_preferred=None if _no_mtb_trails(body) else body.mtb_preferred,
        ride_size=body.ride_size if body.preset == "mass-ride" else None,
        vias=tuple(body.via_points),
        exact=tuple(body.exact_points),
        follow=_follow_line(body),
        follow_exact=body.follow_exact,
        straight=tuple(body.straight_legs),
        heading=body.heading,
        fix_heading=body.heading,
        ride_replan=body.ride_replan,
        dirt_ridden=body.ride_replan and body.dirt_ridden,
        ahead_only=body.ahead_only,
        left=tuple((p[0], p[1]) for p in body.left_line) if body.ride_replan else (),
        dirt_closed=body.ride_replan and body.dirt_closed,
        mtb_done=(body.ride_replan and body.mtb_done) or _no_mtb_trails(body),
    )


def _no_mtb_trails(body: RouteIn | LoopShapesIn) -> bool:
    """Mountain Bike at level 0 (the Surface setting's Gravel or Paved only, the owner,
    2026-11-21: "People here can and should be able to adjust to anything"): no mountain-bike
    trail, planned as Ride's "End mountain biking" plans (`Dials.mtb_done`)."""
    return body.preset == presets.MOUNTAIN_BIKE and body.mtb_level == 0


def _trail_level(body: RouteIn) -> int:
    """`routing._easy_asked` from the request alone, for the answer cache's graph."""
    if not body.easy_mtb or body.preset not in presets.EASY_MTB_PRESETS or body.trails_off:
        return 0
    return easy_mtb.max_level_of(body.mtb_level)


def _follow_line(body: RouteIn) -> tuple[tuple[float, float], ...] | None:
    """The request's line to follow (`RouteIn.follow`), or None where it has none or the
    line is not one a route can follow; the plan is then made through its points."""
    if not body.follow:
        return None
    try:
        return tuple(follow.checked_line(body.follow))
    except follow.LineProblem as problem:
        logger.info("a line to follow was not followed: %s", problem)
        return None


def _later_asked(request, body: RouteIn) -> bool:
    """Whether a plan whose calm search runs out of time may be followed by a later look
    (`core.calmer_later`): asked for (Go's full plan), and an ordinary plan, not a ride's."""
    return (
        calmer_later.asked(request)
        and not body.quick
        and not body.ride_replan
        and _follow_line(body) is None
    )


def _atv_open(body: RouteIn) -> bool:
    """Mountain Bike's "ATV trails" switch, as asked: on for that ride type alone
    (`routing.atv_trails`). Off on every other, whatever is sent."""
    return bool(body.atv_trails) and body.preset == presets.MOUNTAIN_BIKE


@route_cache.reads_approvals_once
def _planned(
    body: RouteIn, dials, started: float | None, *args, typed: bool = False, **kwargs
) -> dict:
    """`_planned_here` with the rider's "ATV trails" switch (`_atv_open`; the owner, 2026-12-24:
    "Have a switch, by default off to add atv trails too")."""
    # The connector's `think` says "typed" of any place named, the rider's own address too.
    places = _places_typed(body, typed and not kwargs.get("think"))
    with routing.atv_trails(_atv_open(body)), router_memo.keeping(places, started):
        return _planned_here(body, dials, started, *args, typed=typed, **kwargs)


def _places_typed(body: RouteIn, typed: bool) -> bool:
    """Whether the router's answers may be kept longer (`router_memo.keeping`): the request says
    its points are all picked places (`typed`), and it is no ride's re-plan nor a file's line."""
    return typed and not body.ride_replan and _follow_line(body) is None


def _planned_here(
    body: RouteIn,
    dials,
    started: float | None,
    long_ride: bool,
    long_calm: bool,
    later: bool = False,
    typed: bool = False,
    think: bool = False,
    far: bool = False,
    making: Callable[[], None] | None = None,
) -> dict:
    """The plan's answer, from the short-term cache where an identical request was
    answered within its life (`core.route_cache`, v0.7.0 "Faster routing" step 5), else
    planned and kept there where it may be. `later`: a plan whose calm search runs out of time,
    or does not run on a trip this long, is followed by a later look for a calmer route
    (`core.calmer_later`); `typed`: no point is the rider's location, so it may keep longer;
    `think`: the connector's `think` asked for it; `far`: a trip past the alternates span, which
    always gets the look; `making` is called where the plan is made, not answered from the
    cache."""
    timings = timing.current()
    # The dials' ride time where they have one: a start time's (`_bike_dials`), not now's.
    when = dials.when or body.when or routing.default_when()
    key = route_cache.key_for(
        body.model_dump(mode="json"),
        when,
        routing.planning_time(when=when),
        # A long ride planned leg by leg has its own label: an answer kept from before it was
        # searched is never served for it.
        ("long_calm_ride" if long_calm else "long_ride")
        if long_ride
        else "long_calm"
        if long_calm
        else "",
    )
    if timings is not None:
        timings.mark("cache")
    if key is not None:
        kept = route_cache.get(key.key, quick=body.quick)
        if kept is not None:
            if timings is not None:
                timings.note("cache", "hit")
            return calmer_later.again(kept, key.key) if later else kept
    if making is not None:
        making()
    if timings is not None:
        timings.note("cache", "miss" if key is not None else "off")
    failures_before = timings.failures if timings is not None else 0
    # Not for Fast, whose answer may be one of its more direct candidates on the same graph, nor
    # round roads the rider marked closed, whose answer may be another plan's (`plan_onward`).
    original = (
        calmer_later.FollowUp()
        if later and not dials.blocked and not routing._fast_direct_asked(body.preset, dials)
        else None
    )
    try:
        with routing.following_up(original), routing.corridor_options(body.corridors):
            answered = routing.plan_onward(
                body.points,
                body.preset,
                long_ride=long_ride,
                started=started,
                dials=dials,
                quick=body.quick,
                candidates=body.candidates,
            )
    except (routing.NoRoute, routing.TooLong):
        if dials.follow is None:
            raise
        # The line matched no way on this ride type: planned through its points instead,
        # and the answer says it does not follow the file (`follows_file`).
        logger.info(
            "a followed line matched no way on %s; planning through its points", body.preset
        )
        dials = dataclasses.replace(dials, follow=None)
        answered = routing.plan_onward(
            body.points,
            body.preset,
            long_ride=long_ride,
            started=started,
            dials=dials,
            quick=body.quick,
            candidates=body.candidates,
        )
    if key is not None:
        preset = presets.PRESETS[body.preset]
        mtb_done = bool(body.ride_replan and body.mtb_done) or _no_mtb_trails(body)
        own_variant = presets.variant_for_ride(
            body.preset,
            when,
            bool(body.assist) and preset.assist_speed_kmh is not None,
            bool(body.trails_off),
            _trail_level(body),
            mtb_done,
        )
        while own_variant in routing.TWIN_VARIANTS and not routing._is_promoted(own_variant):
            # Planned on the graph the twin falls back to by design where no build of it is
            # promoted (`routing.twin_fallback`: Road Bike's weekend twin to the paved graph,
            # every other twin to the standard one); an answer from it while the twin is merely
            # down is not kept. Down the chain by promotion alone (hunt 3, P3-1: a weekend Road
            # Bike answer on `paved` was never kept while paved-weekend was unpromoted).
            own_variant = routing.twin_fallback(own_variant)
        ride_dials = (
            body.preset,
            when,
            bool(body.assist) and preset.assist_speed_kmh is not None,
            bool(body.trails_off),
            _trail_level(body),
            mtb_done,
        )
        if answered.get("variant") == "weekend" and presets.weekend_too(*ride_dials):
            # The weekend plan beside the ride's own won (`routing._plan_twice`): its graph is
            # one this ride plans on by design, so its answer is kept as the own graph's is.
            own_variant = "weekend"
        failures = (timings.failures if timings is not None else 0) - failures_before
        # An answer whose plan ran into the answer's reserve may have skipped work for time.
        budget_s = routing.plan_budget_s(long_ride, long_calm)
        late = started is not None and routing.clock() - started >= (
            budget_s - routing.ANSWER_RESERVE_S
        )
        # A plan cancelled meanwhile (core.plan_cancel) is answered 409 whatever it made, and
        # what it made may be cut short by the cancel: not kept (review of S7).
        if (
            not late
            and not routing.cancel_seen()
            and route_cache.keepable(answered, own_variant, failures)
        ):
            # A live location's two minutes count from the request, not from its answer.
            took = 0.0 if started is None or typed else max(0.0, routing.clock() - started)
            route_cache.put(key.key, answered, min(key.valid_s, route_cache.ttl_s() - took))
    if original is not None and dials.follow is None:
        answered = calmer_later.offer(
            answered,
            original,
            partial(
                routing.plan_onward,
                body.points,
                body.preset,
                long_ride=long_ride,
                dials=dials,
                candidates=body.candidates,
            ),
            started,
            routing.plan_budget_s(long_ride, long_calm),
            routing.loop_wanted(body.points, body.loop, body.preset),
            typed,
            long_trip=long_ride or long_calm,
            think=think,
            far=far,
        )
        token = (answered.get("calm_search") or {}).get("later")
        if token and key is not None:
            arrived = started if started is not None else routing.clock()
            calmer_later.remember(token, key.key, arrived + calmer_later.keep_s(typed))
    return answered


def _router_refusal(error: Exception, body: RouteIn, long_plan: bool = False):
    """The answer for a router error, the same for every ride type."""
    if isinstance(error, routing.TooLong):
        return Status(400, {"error": ROUTER_TOO_LONG})
    if isinstance(error, routing.NoRoute):
        message = "No route joins these points on this preset."
        if error.no_path and presets.PRESETS[body.preset].variant == "no-trail":
            # PLAN, Routing model: a no-route result on the no-trail variant
            # reports the disconnection rather than failing blankly.
            message += (
                " A Mass Ride routes only on roadways, and removing trails can leave"
                " no roadway-legal connection between two points."
            )
        elif error.no_path and body.trails_off:
            # The same for a ride with "Keep to roads, not trails" on, in its words.
            message += (
                ' With "Keep to roads, not trails" on, this ride uses only roadways, and'
                " there may be no roadway-legal connection between two points."
            )
        return Status(422, {"error": message})
    if isinstance(error, routing.RouterUnavailable):
        return Status(502, {"error": "The router is not answering; try again shortly."})
    # A JsonResponse rather than Status, so an ordinary 503 stays exactly
    # {"error"} instead of carrying "code": null.
    if long_plan:
        refusal = JsonResponse(
            {
                "error": (
                    "Planning this long ride ran out of time. Try again in"
                    f" {DEADLINE_RETRY_S} seconds, or split it into shorter parts."
                ),
                "code": LONG_RIDE_TIMED_OUT,
            },
            status=503,
        )
    else:
        refusal = _error(503, "Planning this route took too long; try again shortly.")
    refusal["Retry-After"] = str(DEADLINE_RETRY_S)
    return refusal


class StopOrderOut(Schema):
    order: list[int] = Field(
        description=(
            "The rider's points in the best order, as indices into `points`: the start first,"
            " the destination last unless the ride is a loop the rider chose, every point once."
        )
    )
    changed: bool = Field(description="Whether `order` differs from the order sent.")
    by: Literal["route_cost", "riding_time", "straight_line"] | None = Field(
        description=(
            "What chose the order: the router's cost on the ride's own graph and settings,"
            " riding time with stress and hills priced in, as any route is chosen (up to 10"
            " stops); its riding times alone (more stops, or when it gave no leg costs);"
            " straight-line distance when the router gave neither; or null when there was"
            " nothing to choose (fewer than two stops)."
        )
    )
    exact: bool = Field(
        description="Whether the order is proven the best (up to 13 stops) or only improved."
    )
    before_s: int | None = Field(description="Riding time of the order sent, seconds.")
    after_s: int | None = Field(description="Riding time of `order`, seconds.")
    before_m: int | None = Field(description="Length of the order sent, metres.")
    after_m: int | None = Field(description="Length of `order`, metres.")


@api.post(
    "/stop-order",
    response={
        200: StopOrderOut,
        400: ErrorOut,
        429: ErrorOut,
        500: ErrorOut,
        503: BusyOut,
    },
    summary="The order of a ride's stops that rides best (OWNER-DECISIONS 449)",
    by_alias=True,
)
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.ROUTING_IN_FLIGHT),
    ratelimit.rate_limited(ratelimit.ROUTING),
    json_body_only,
    errors_as_json,
)
@on_trip_clock
def stop_order(request, body: RouteIn, response: HttpResponse):
    """Stops in any order: the body is the route request's, and the answer is the order
    to put the points in. The start stays first and the destination last (in a loop
    the rider chose, every point after the start may move). Nothing is planned: the
    page reorders its points and asks for the route as usual. `confirm_long` and
    `target_distance_m` are accepted and play no part: past 93 mi (150 km) of straight
    line the order is by straight line, and the router is not asked."""
    if body.preset == "mass-ride":
        # OWNER-DECISIONS 449: hidden and off for Mass Ride, whose field rides the
        # route in the order the organiser set.
        return Status(400, {"error": "Mass Ride keeps its stops in the order given"})
    if len(body.points) > STOP_ORDER_MAX_POINTS:
        # The local search is not cut by its budget inside a round: 200 points took 86 s
        # on straight lines alone (review of #1340), past gunicorn's 60 s.
        return Status(
            400, {"error": f"Best order takes at most {STOP_ORDER_MAX_POINTS} stops and ends"}
        )
    # A loop is as long as its way back too, as for /route.
    loop = routing.loop_wanted(body.points, body.loop, body.preset)
    if span_m(routing.loop_points(body.points, loop)) > MAX_SPAN_M:
        return Status(400, {"error": too_long()})
    dials = routing.Dials(
        stress=body.stress,
        hills=body.hills,
        when=body.when,
        # The closures and the roads the rider marked closed, left out as the plan leaves
        # them out, and the rider's own speed, as the plan times its route.
        closure_bypass=tuple(body.closure_bypass),
        closures_now=body.closures_now,
        blocked=_blocked(body),
        cycling_speed_kmh=presets.rider_speed(body.preset, body.cycling_speed_kmh),
        carrying=body.carrying,
        assist=body.assist,
        avoid_gravel=body.avoid_gravel,
        # "Fewer turns", "All paved", "Avoid ferries": as the plan asks (`routing.ride_costing`).
        fewer_turns=body.fewer_turns,
        paved=body.paved,
        avoid_ferries=body.avoid_ferries,
        turn_cost_s=body.turn_cost_s,
        trails_off=body.trails_off,
        easy_mtb=body.easy_mtb,
        # Mountain Bike with no trails (level 0): on the graph its plan takes (`_no_mtb_trails`).
        mtb_level=None if _no_mtb_trails(body) else body.mtb_level,
        mtb_preferred=None if _no_mtb_trails(body) else body.mtb_preferred,
        mtb_done=_no_mtb_trails(body),
        loop=body.loop,
        out_and_back=body.out_and_back,
        ice=body.ice,
    )
    started = getattr(request, "routing_started", None)
    try:
        return Status(200, stoporder.order(body.points, body.preset, dials, started=started))
    except routing.DeadlineExceeded:
        refusal = _error(503, "Finding the best order took too long; try again shortly.")
        refusal["Retry-After"] = str(DEADLINE_RETRY_S)
        return refusal


# Snapping an opened GPX track to the map's ways (core.map_match; PLAN.md, Import: map matching):
# signed out or in, counted as routing is, and nothing kept. The body is the track's line, up to
# map_match.MAX_POINTS points, which is larger than a route request, so it is read here with its
# own cap rather than through `json_body_only`.
class MatchOut(Schema):
    line: list[list[float]] = Field(description="The snapped line, [lon, lat] pairs.")
    matched_share: float = Field(
        description="The share of the track's points the matcher put on a way, 0 to 1."
    )


@api.post(
    "/match",
    response={
        200: MatchOut,
        400: ErrorOut,
        422: ErrorOut,
        429: ErrorOut,
        500: ErrorOut,
        503: BusyOut,
    },
    summary="Snap an opened GPX track to the routable network on a ride type's graph",
)
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.ROUTING_IN_FLIGHT),
    ratelimit.rate_limited(ratelimit.ROUTING),
    errors_as_json,
)
def match_track(request):
    body, refusal = _json_body(request, map_match.MAX_BYTES)
    if refusal is not None:
        return refusal
    if not isinstance(body, dict) or set(body) - {
        "points",
        "preset",
        "trails_off",
        "assist",
        "easy_mtb",
        "mtb_level",
        "when",
    }:
        return _error(400, "Send the track as an object with points and a ride type.")
    preset = body.get("preset", "default")
    if not isinstance(preset, str) or preset not in presets.PRESETS:
        return _error(400, "Not a ride type this planner offers.")
    trails_off = body.get("trails_off", False)
    assist = body.get("assist", False)
    # "Easy MTB trails" and the ride time choose the graph as they do the route's (hunt 3, P3-3:
    # an Easy MTB track snapped on a graph that closes its trails, a weekday ride on Saturday's),
    # and so does the hardest trail level.
    easy = body.get("easy_mtb", False)
    level = body.get("mtb_level")
    when = body.get("when")
    if not all(isinstance(v, bool) for v in (trails_off, assist, easy)):
        return _error(400, "trails_off, assist and easy_mtb are true or false.")
    if level is not None and (type(level) is not int or level not in (0, *mtbmode.LEVELS)):
        return _error(400, "mtb_level is 0 to 4.")
    if when is not None and when not in ridetime.WHENS:
        return _error(400, "Not a ride time this planner offers.")
    try:
        points = map_match.checked_points(body.get("points"))
    except map_match.TrackProblem as problem:
        return _error(400, str(problem))
    try:
        answer = map_match.match(
            points,
            preset,
            getattr(request, "routing_started", None),
            trails_off=trails_off,
            assist=assist,
            easy_mtb=easy,
            when=when,
            mtb_level=level,
        )
    except routing.RouterRefused:
        return _error(
            422,
            "No street or path along the track could be found for this ride type: it may run"
            " where the map has no way, or where this ride type does not ride.",
        )
    except (routing.RouterUnavailable, routing.DeadlineExceeded):
        refusal = _error(503, "Snapping the track took too long or the router is busy; try again.")
        refusal["Retry-After"] = str(DEADLINE_RETRY_S)
        return refusal
    return JsonResponse(answer)


class NearestIn(RouteIn):
    """The route request's body, with `points` the rider's position and then the places."""

    points: list[LonLat] = Field(
        min_length=2,
        max_length=1 + nearest.MAX_PLACES,
        description=(
            "[lon, lat] pairs: where the rider is first, then one to"
            f" {nearest.MAX_PLACES} places, each inside the coverage area."
        ),
    )

    @field_validator("points")
    @classmethod
    def inside_coverage(cls, points: list[list[float]]) -> list[list[float]]:
        # Coverage only: the places are not a ride from one to the next, so the
        # route's span limit does not apply; one far off is measured in a straight line.
        for index, (lon, lat) in enumerate(points):
            if not coverage_areas.inside(lon, lat):
                raise ValueError(f"point {index} is outside the area this map covers")
        return points


class NearestPlaceOut(Schema):
    distance_m: int | None = Field(
        description=(
            "How far the place is, metres: by bike along the router's route, or in a straight"
            " line when `by` says so; null where the router found no way there."
        )
    )
    time_s: int | None = Field(
        description="Riding time there, seconds; null by straight line or with no way there."
    )


class NearestOut(Schema):
    by: Literal["riding", "straight_line"] = Field(
        description=(
            "How the distances were measured: by bike on the ride's own graph and settings,"
            " or in straight lines when the router gave none (or a place is over 93 mi"
            " (150 km) away)."
        )
    )
    places: list[NearestPlaceOut] = Field(
        description="One entry per place, in the order sent (`points` after the first)."
    )


@api.post(
    "/nearest",
    response={
        200: NearestOut,
        400: ErrorOut,
        429: ErrorOut,
        500: ErrorOut,
        503: BusyOut,
    },
    summary="How far a few places are to ride from the rider (nearest water, restroom, Metro)",
    by_alias=True,
)
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.ROUTING_IN_FLIGHT),
    ratelimit.rate_limited(ratelimit.ROUTING),
    json_body_only,
    errors_as_json,
)
@on_trip_clock
def nearest_places(request, body: NearestIn, response: HttpResponse):
    """The nearest water, restroom or Metro station (owner, 2026-10-10): the page sends
    where the rider is and the few nearest places in straight lines, with the ride's
    preset and dials; the answer is how far each is by bike on the ride's own graph, so
    the page offers the three nearest. Nothing is planned. `loop`, `confirm_long`,
    `target_distance_m` and `system_weight_kg` are accepted and play no part."""
    dials = routing.Dials(
        stress=body.stress,
        hills=body.hills,
        when=body.when,
        # As Best order's (`stop_order`): the plan's closures, blocked roads and speed.
        closure_bypass=tuple(body.closure_bypass),
        closures_now=body.closures_now,
        blocked=_blocked(body),
        cycling_speed_kmh=presets.rider_speed(body.preset, body.cycling_speed_kmh),
        carrying=body.carrying,
        assist=body.assist,
        avoid_gravel=body.avoid_gravel,
        # "Fewer turns", "All paved", "Avoid ferries": as the plan asks (`routing.ride_costing`).
        fewer_turns=body.fewer_turns,
        paved=body.paved,
        avoid_ferries=body.avoid_ferries,
        turn_cost_s=body.turn_cost_s,
        trails_off=body.trails_off,
        easy_mtb=body.easy_mtb,
        # Mountain Bike with no trails (level 0): on the graph its plan takes (`_no_mtb_trails`).
        mtb_level=None if _no_mtb_trails(body) else body.mtb_level,
        mtb_preferred=None if _no_mtb_trails(body) else body.mtb_preferred,
        mtb_done=_no_mtb_trails(body),
    )
    started = getattr(request, "routing_started", None)
    try:
        return Status(200, nearest.distances(body.points, body.preset, dials, started=started))
    except routing.DeadlineExceeded:
        refusal = _error(503, "Finding the nearest places took too long; try again shortly.")
        refusal["Retry-After"] = str(DEADLINE_RETRY_S)
        return refusal


# --- The ways along a line and beside it (the advocacy toolkit's corridor report, 2026-12-04) ---


class CorridorIn(Schema):
    """A planned route's line, for the connector's corridor report."""

    model_config = ConfigDict(extra="forbid")

    line: list[LonLat] = Field(
        min_length=2,
        max_length=corridor.MAX_POINTS,
        description="[lon, lat] points of the route's line, in riding order.",
    )


@api.post("/corridor", summary="The map's ways along a route's line and the bike ways beside it")
@decorate_view(ratelimit.rate_limited(ratelimit.CORRIDOR), json_body_only, errors_as_json)
def corridor_ways(request, body: CorridorIn):
    """Every way along the line, and each bike way mapped beside it, from the live table
    (core.corridor): what the route's own description cannot see (a contraflow lane, a
    protected lane mapped as its own path). Read only; nothing is kept."""
    try:
        ways = corridor.along([list(p) for p in body.line])
    except corridor.Unavailable:
        return _stress_error(503, "the map's ways could not be read just now")
    return JsonResponse({"ways": ways, "on_m": corridor.ON_M, "beside_m": corridor.BESIDE_M})


class GapsIn(Schema):
    """A spot and how far around it to look, for the connector's gaps_near."""

    model_config = ConfigDict(extra="forbid")

    point: LonLat = Field(description="[lon, lat] of the spot to look around.")
    radius_mi: float = Field(default=gaps.RADIUS_MI, ge=0.25, le=gaps.MAX_RADIUS_MI)
    limit: int = Field(default=10, ge=1, le=gaps.MAX_GAPS)


@api.post("/gaps", summary="Gaps in the calm network near a spot, ranked by what they would join")
@decorate_view(ratelimit.rate_limited(ratelimit.GAPS), json_body_only, errors_as_json)
def gaps_near(request, body: GapsIn):
    """The busy crossings and short busy links that split the calm streets near the spot into
    islands, ranked by the calm miles fixing each would join (core.gaps). Read only."""
    try:
        found = gaps.near(body.point[0], body.point[1], body.radius_mi, body.limit)
    except gaps.Unavailable:
        return _stress_error(503, "the map's network could not be read just now")
    return JsonResponse(found)


# --- Reach: where a rider can be in 15, 30, 45 and 60 minutes (Stephen, 2026-11-04) ----------


class ReachIn(Schema):
    """Where the rings start (or end), the ride type and its dials, and how to draw them."""

    model_config = ConfigDict(extra="forbid")

    points: list[LonLat] = Field(
        min_length=1,
        max_length=reach.MAX_POINTS,
        description=(
            f"[lon, lat] pairs, 1 to {reach.MAX_POINTS}, each inside the coverage area: where"
            " the rings start (or, with `direction` to, where they end)."
        ),
    )
    preset: PresetName = Field(
        description=(
            "The ride type whose graph, speed and traffic setting the rings use. Bikeshare rides"
            " the share bike (the classic, or the e-bike with `assist`); Walk and Run go on foot;"
            " the transit ride types have no rings yet."
        )
    )
    stress: StrictInt | None = Field(
        default=None,
        ge=presets.STRESS_MIN,
        le=presets.STRESS_MAX,
        description=(
            "Traffic tolerance, the route's own slider. Above Low-stress (80) the rings are"
            " Low-stress's: `stress_used` says which. Absent: the ride type's start."
        ),
    )
    hills: StrictInt | None = Field(
        default=None, ge=presets.HILLS_MIN, le=presets.HILLS_MAX, description="The hills slider."
    )
    when: WhenName | None = Field(default=None, description="The ride time, as a plan's.")
    carrying: CarryingName | None = Field(default=None, description="Cargo's load.")
    assist: StrictBool = Field(
        default=False,
        description="Cargo's electric assist; on Bikeshare, the share e-bike's rings.",
    )
    avoid_gravel: StrictBool = Field(default=False, description="As a plan's.")
    trails_off: StrictBool = Field(default=False, description="Keep to roads, not trails.")
    fewer_turns: StrictBool = Field(default=False, description='"Fewer turns", as a plan\'s.')
    turn_cost_s: float | None = Field(
        default=None, ge=0, le=presets.MAX_TURN_COST_S, description='"Turns", as a plan\'s.'
    )
    paved: StrictBool = Field(default=False, description='"All paved", as a plan\'s.')
    avoid_ferries: StrictBool = Field(default=False, description='"Avoid ferries", as a plan\'s.')
    cycling_speed_kmh: float | None = Field(
        default=None,
        ge=presets.RIDER_SPEED_MIN_KMH,
        le=presets.RIDER_SPEED_MAX_KMH,
        description="The rider's own speed on the flat, km/h. Absent: the ride type's.",
    )
    run_pace_kmh: float | None = Field(
        default=None,
        ge=run_plan.RUN_PACE_MIN_KMH,
        le=run_plan.RUN_PACE_MAX_KMH,
        description="Run only: the runner's pace, km/h.",
    )
    closure_bypass: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(
        default_factory=list, max_length=50, description="Closures ridden through, as a plan's."
    )
    closures_now: StrictBool = Field(default=False, description="As a plan's.")
    minutes: list[StrictInt] = Field(
        default_factory=lambda: list(reach.MINUTES),
        min_length=1,
        max_length=reach.MAX_RINGS,
        description=(
            f"The rings, minutes, each {reach.MIN_MINUTES} to {reach.MAX_MINUTES}."
            " Absent: 15, 30, 45 and 60."
        ),
    )
    direction: Literal["from", "to"] = Field(
        default="from",
        description="from: where you can get to from the points; to: where you can come from.",
    )
    combine: Literal["any", "all", "each"] = Field(
        default="any",
        description=(
            "With several points: any (within the time of at least one), all (within the time"
            " of every one: somewhere they can all reach) or each (a set of rings per point)."
        ),
    )
    calm: StrictBool = Field(
        default=False,
        description=(
            "Also the rings at Low-stress, to lay calm streets over the rider's own setting:"
            " for one point or a combined answer, on a bike ride type that can go calmer."
        ),
    )

    @model_validator(mode="after")
    def fits(self):
        for index, (lon, lat) in enumerate(self.points):
            if not coverage_areas.inside(lon, lat):
                raise ValueError(f"point {index} is outside the area this map covers")
        if any(not reach.MIN_MINUTES <= m <= reach.MAX_MINUTES for m in self.minutes):
            raise ValueError(f"minutes are {reach.MIN_MINUTES} to {reach.MAX_MINUTES} each")
        if self.preset in reach.NOT_YET:
            raise ValueError(
                "The transit ride types have no reach rings yet; pick a bike ride type, Walk or Run"
            )
        # As a plan's (`RouteIn.dials_fit_the_preset`): the old "Avoid gravel" box rides as Road
        # Bike on a rider's own bike, and is dropped elsewhere.
        if self.avoid_gravel and self.preset in presets.AVOID_GRAVEL_BECOMES:
            self.preset = presets.ROAD_BIKE
        self.avoid_gravel = self.preset == presets.ROAD_BIKE
        preset = presets.PRESETS[self.preset]
        if self.run_pace_kmh is not None and self.preset != presets.RUN:
            raise ValueError("run_pace_kmh applies to the Run ride type only")
        if self.stress is not None and self.stress > preset.stress_max:
            raise ValueError(f"this ride type's traffic slider stops at {preset.stress_max}")
        if self.carrying is not None and (
            preset.carrying is None or self.carrying not in preset.carrying
        ):
            raise ValueError("carrying applies to the Cargo ride type only")
        if self.assist and preset.assist_speed_kmh is None:
            raise ValueError("assist applies to the Cargo ride type only")
        return self


class ReachPlacesOut(Schema):
    metro: int = Field(description="Metro stations inside the ring.")
    racks: int = Field(description="Bike racks inside the ring.")
    food: int = Field(description="Places to eat inside the ring.")
    sights: int = Field(description="Places to see inside the ring.")


class ReachRingOut(Schema):
    minutes: int
    geometry: dict | None = Field(
        description="GeoJSON Polygon or MultiPolygon, lon/lat; null where nothing is reached."
    )
    area_sq_mi: float
    area_km2: float
    places: ReachPlacesOut = Field(description="Places inside (a ring holds the smaller ones).")


class ReachGroupOut(Schema):
    point: int | None = Field(
        description="The point these rings are from (index in `points`); null when combined."
    )
    rings: list[ReachRingOut] = Field(description="Smallest first.")
    metro_stations: list[str] = Field(description="Metro stations inside, nearest ring first.")


class ReachCalmOut(Schema):
    stress: int
    groups: list[ReachGroupOut]


class ReachOut(Schema):
    preset: str = Field(description="The ride type the rings are for.")
    minutes: list[int]
    direction: str
    combine: str
    stress_used: int | None = Field(
        description="The traffic setting the rings were drawn at; null on foot."
    )
    groups: list[ReachGroupOut]
    calm: ReachCalmOut | None
    calm_offered: bool = Field(
        description="Whether this ride type and setting have calmer rings to show at all."
    )
    unplaced: list[int] = Field(
        description="Points the router could not place on this ride type's map (left out)."
    )
    trail_level_applied: bool | None = Field(
        default=None,
        description=(
            "Mountain Bike: false, the rings take trails of every level (a plan keeps to the"
            " rider's); null on every other ride type."
        ),
    )


@api.post(
    "/reach",
    response={
        200: ReachOut,
        400: ErrorOut,
        422: ErrorOut,
        409: CancelledOut,
        429: ErrorOut,
        500: ErrorOut,
        502: ErrorOut,
        503: BusyOut,
    },
    summary="Where a rider can be in 15, 30, 45 and 60 minutes (reach rings, isochrones)",
    description=(
        "Counted on limits of its own, apart from routing's: the request, and each isochrone"
        " call it makes (a point on a layer: the rider's own, and Calm streets), as it is made;"
        " a call answered from the short-term cache, or not made, counts nothing. Optional"
        " headers, as POST /api/route's:"
        " `X-Plan-Id` names the request, so POST /api/route/cancel can stop it (409 `code`"
        " `plan_cancelled`); `X-Plan-Replaces` names the request this one replaces."
    ),
    by_alias=True,
)
# As /api/route's (innermost first): the error guard, the content-type check, the count, a
# replaced request's cancel, the slots.
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.ROUTING_IN_FLIGHT, wait_for=_replacing_wait_s),
    _records_replaced_plan,
    ratelimit.rate_limited(ratelimit.REACH),
    json_body_only,
    errors_as_json,
)
@on_trip_clock
def reach_rings(request, body: ReachIn, response: HttpResponse):
    """Reach (Stephen, 2026-11-04): the router's isochrones for the ride type and its dials,
    from one point or several, with the places inside each ring. Nothing is stored past
    `reach.KEEP_S`. A request that names itself stops at its next router call once
    cancelled (`core.plan_cancel`), and gives its slot back."""
    watch = plan_cancel.watch_for(request)
    watching = routing.watch_cancel(watch)
    try:
        answered = _reach_answer(request, body)
    finally:
        routing.unwatch_cancel(watching)
    if watch is not None and watch.cancelled:
        return plan_cancel.cancelled_answer()
    return answered


class _OverReachLimit(Exception):
    def __init__(self, retry_after_s: int) -> None:
        super().__init__(retry_after_s)
        self.retry_after_s = retry_after_s


def _reach_charge(request):
    """Count one isochrone call, just before it is made, on Reach's own limit; a call refused
    is not counted (`ratelimit.take`)."""
    client = ratelimit.client_key(ratelimit.client_address(request))

    def charge() -> None:
        decision = ratelimit.take(ratelimit.REACH_ISOCHRONES, client)
        if not decision.allowed:
            raise _OverReachLimit(decision.retry_after_s)

    return charge


def _reach_answer(request, body: ReachIn):
    dials = routing.Dials(
        stress=body.stress,
        hills=body.hills,
        when=body.when,
        closure_bypass=tuple(body.closure_bypass),
        closures_now=body.closures_now,
        cycling_speed_kmh=presets.rider_speed(body.preset, body.cycling_speed_kmh),
        carrying=body.carrying,
        assist=body.assist,
        avoid_gravel=body.avoid_gravel,
        fewer_turns=body.fewer_turns,
        paved=body.paved,
        avoid_ferries=body.avoid_ferries,
        turn_cost_s=body.turn_cost_s,
        trails_off=body.trails_off,
    )
    started = getattr(request, "routing_started", None)
    try:
        # A request cancelled before it started makes no call.
        routing.check_cancel()
        answer = reach.reach(
            body.points,
            body.preset,
            dials,
            minutes=body.minutes,
            direction=body.direction,
            combine=body.combine,
            calm=body.calm,
            run_pace_kmh=body.run_pace_kmh,
            started=started,
            charge=_reach_charge(request),
        )
    except _OverReachLimit as over:
        refusal = _error(429, "Too many requests from this address; try again shortly.")
        refusal["Retry-After"] = str(over.retry_after_s)
        return refusal
    except reach.ReachRefused as refusal:
        return _error(422, str(refusal))
    except routing.DeadlineExceeded:
        refusal = _error(503, "Drawing the rings took too long; try again shortly.")
        refusal["Retry-After"] = str(DEADLINE_RETRY_S)
        return refusal
    except routing.RouterUnavailable:
        refusal = _error(503, "The router is busy; try again shortly.")
        refusal["Retry-After"] = str(DEADLINE_RETRY_S)
        return refusal
    except routing.RouterRefused as refusal:
        logger.warning("reach: the router refused the rings (%s)", refusal.code)
        return _error(502, "The router could not draw these rings.")
    return Status(200, answer)


class CoverageGeometry(Schema):
    # A Polygon for a map of one area, a MultiPolygon (one polygon per area) for more.
    type: Literal["Polygon", "MultiPolygon"]
    coordinates: list[list[list[float]]] | list[list[list[list[float]]]]


class CoverageOut(Schema):
    type: Literal["Feature"]
    geometry: CoverageGeometry
    properties: dict


# How long a client may keep the coverage area. It changes only with the
# settings, which is a deploy.
COVERAGE_MAX_AGE_S = 3600
# And while it says the map is too old for ATV trails, which the next map swap changes: our default.
COVERAGE_MAX_AGE_OLD_MAP_S = 300


def coverage_ring() -> list[list[float]]:
    """The area this API routes in, as a closed ring, counter-clockwise.

    The home area's box (`settings.COVERAGE_BBOX`); `coverage_geometry` has every area.
    """
    return box_ring(settings.COVERAGE_BBOX)


def box_ring(box) -> list[list[float]]:
    west, south, east, north = box
    return [[west, south], [east, south], [east, north], [west, north], [west, south]]


def coverage_geometry() -> dict:
    """The areas this API routes in (`routemaker.coverage`), the edges of the same ground
    `RouteIn.inside_coverage` refuses points outside of. One area is a Polygon, as it always
    was; more are a MultiPolygon, one polygon each. An area with others joined to it (the home
    area with Virginia) is drawn as one, with no seam between them (`coverage.area_rings`)."""
    rings = coverage_areas.area_rings()
    if len(rings) == 1:
        return {"type": "Polygon", "coordinates": rings}
    return {"type": "MultiPolygon", "coordinates": [[ring] for ring in rings]}


@api.get(
    "/coverage",
    response={200: CoverageOut, 429: ErrorOut, 500: ErrorOut},
    summary="The area routes may be planned in, as a GeoJSON polygon",
)
@decorate_view(ratelimit.rate_limited(ratelimit.COVERAGE), errors_as_json)
def coverage(request, response: HttpResponse):
    atv_ready = routing.atv_trails_ready()
    max_age = COVERAGE_MAX_AGE_OLD_MAP_S if atv_ready is False else COVERAGE_MAX_AGE_S
    response["Cache-Control"] = f"public, max-age={max_age}"
    built = map_data_date()
    return {
        "type": "Feature",
        "geometry": coverage_geometry(),
        # The live map's date, for Settings' About line ("Map data from Nov 10, 2026"; backlog item
        # "Data that says how old it is", 2026-11-13). Left out before a first build.
        "properties": {
            **({"map_data": built.isoformat()} if built else {}),
            # Whether the live map is new enough for the ATV trails switch, which says so while it
            # is not. Left out where that is not known.
            **({} if atv_ready is None else {"atv_trails": atv_ready}),
            # The land outside the areas, greyed out, and the areas' edges over land.
            "beyond": coverage_areas.land_beyond(),
            # Where the bikeshare and transit ride types are offered (the owner, 2026-12-23).
            "ride_types": ride_places.described(
                settings.TRANSIT_SCHEDULE_PATH, transit.moment_of(timezone.now()).service_day
            ),
        },
    }


def map_data_date() -> date | None:
    """The day the map being served was built: the date part of the standard graph's build id
    (`20261110T170245Z`, `pipeline.run.new_build_id`), which `sync_upstreams` writes on a server
    that receives its map rather than building it. The OpenStreetMap extract it was built from is
    at most `SOURCE_EXTRACT_MAX_AGE` (six days) older. None with no promoted build, or an id that
    is not a date, or when the row cannot be read: the coverage answer never fails
    for want of a date."""
    from core.models import ValhallaUpstream

    try:
        rows = ValhallaUpstream.objects.filter(variant="standard")
        build_id = rows.values_list("build_id", flat=True).first()
        return datetime.strptime((build_id or "")[:8], "%Y%m%d").date()
    except Exception:  # noqa: BLE001 - a date is a nicety; the coverage mask must not fail over it
        return None


# --- Place search and place names ---------------------------------------------
#
# GET /api/geocode and GET /api/reverse proxy the self-hosted Photon
# (core.geocode), signed out by the owner's decision of 2026-09-27. They are
# GETs, and a GET is what any page on any site can make a visitor's browser
# send - an <img>, a prefetch - without a preflight; counting those would let
# a foreign page spend the visitor's search budget. A browser says where a
# request came from in Sec-Fetch-Site, which a page cannot set, so a request
# that says it is cross-site is refused before it is counted. A client that is
# not a browser sends no such header and is counted like anyone else.

MAX_QUERY_CHARS = 200
MIN_QUERY_CHARS = 2
LanguageName = Literal[tuple(settings.PHOTON_LANGUAGES)]  # type: ignore[valid-type]

# Seconds a browser may reuse an answer. The index changes monthly at most.
SEARCH_MAX_AGE_S = 300
REVERSE_MAX_AGE_S = 3600


def _check_inside(lat: float | None, lon: float | None) -> None:
    if (lat is None) != (lon is None):
        raise ValueError("send both lat and lon, or neither")
    if lat is not None and lon is not None and not geocode.inside(lon, lat):
        raise ValueError("the point is outside the area this map covers")


class GeocodeIn(Schema):
    q: str = Field(description="What to search for: a place, an address or a street.")
    lat: Coordinate | None = Field(default=None, description="Bias results towards this point.")
    lon: Coordinate | None = None
    limit: int = Field(default=geocode.DEFAULT_RESULTS, ge=1, le=geocode.MAX_RESULTS)
    lang: LanguageName = settings.PHOTON_LANGUAGES[0]

    @field_validator("q")
    @classmethod
    def a_real_query(cls, q: str) -> str:
        q = " ".join(q.split())
        if len(q) < MIN_QUERY_CHARS:
            raise ValueError(f"type at least {MIN_QUERY_CHARS} characters to search")
        if len(q) > MAX_QUERY_CHARS:
            raise ValueError(f"a search is at most {MAX_QUERY_CHARS} characters")
        return q

    @model_validator(mode="after")
    def point_inside(self):
        _check_inside(self.lat, self.lon)
        return self


class ReverseIn(Schema):
    lat: Coordinate
    lon: Coordinate
    lang: LanguageName = settings.PHOTON_LANGUAGES[0]

    @model_validator(mode="after")
    def point_inside(self):
        _check_inside(self.lat, self.lon)
        return self


class PlaceNameIn(ReverseIn):
    address: bool = Field(
        default=False,
        description="Name the point by its house number and street when one is near.",
    )


class PlaceOut(Schema):
    name: str = Field(description="A short name: the place, the street or trail, or 'near X'.")
    label: str = Field(description="One line naming it with its neighbourhood or town.")
    lon: float
    lat: float
    kind: str = Field(
        description=(
            "Search: Photon's layer (house, street, city, district, other, ...). Names for a"
            " point: 'street' or 'trail' when named from the route network, 'near' when not,"
            " 'address' when asked for the street address and a house number is near."
        )
    )
    osm_type: Literal["N", "W", "R"] | None = Field(
        default=None, description="The OSM element type of the result, when known."
    )
    osm_id: int | None = Field(default=None, description="The OSM element id, when known.")
    osm_key: str | None = Field(
        default=None, description="The OSM tag key that makes it a place (railway, shop, ...)."
    )
    osm_value: str | None = Field(
        default=None, description="That tag's value (station, bicycle, park, cycleway, ...)."
    )
    way_in: str | None = Field(
        default=None,
        description=(
            "Search: for an area (a park, refuge or campus), the name of the way in it was moved"
            " to (its visitor centre, entrance, parking, trailhead or boat launch), which"
            " lon and lat then are; null where the result is where it is."
        ),
    )
    of_kind: bool = Field(
        default=False,
        description=(
            "Search: it is one of the nearest of the kind of place asked for ('coffee',"
            " 'pharmacy near me', 'library in Bethesda'). These lead, nearest first."
        ),
    )


class PlacesOut(Schema):
    results: list[PlaceOut]
    attribution: list[str]


same_site_only = same_site("place search answers this site's own pages only")


GEOCODE_RESPONSES = {
    200: PlacesOut,
    400: ErrorOut,
    403: ErrorOut,
    429: ErrorOut,
    500: ErrorOut,
    502: ErrorOut,
    503: ErrorOut,
}

GEOCODER_DOWN = "Place search is not available right now; try again shortly."


def _places(response: HttpResponse, found: list[dict], max_age_s: int) -> Status:
    response["Cache-Control"] = f"private, max-age={max_age_s}"
    return Status(200, {"results": found, "attribution": list(geocode.ATTRIBUTION)})


@api.get(
    "/geocode",
    response=GEOCODE_RESPONSES,
    summary="Search for a place inside the coverage area",
)
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.GEOCODE_IN_FLIGHT, ratelimit.search_slots),
    ratelimit.rate_limited(ratelimit.GEOCODE),
    ratelimit.rate_limited(ratelimit.GEOCODE_BURST),
    same_site_only,
    errors_as_json,
)
def geocode_search(request, params: Query[GeocodeIn], response: HttpResponse):
    try:
        found = geocode.search(
            params.q, lat=params.lat, lon=params.lon, limit=params.limit, lang=params.lang
        )
    except geocode.Unavailable as unavailable:
        # Expected while Photon restarts or is being refreshed: one line, no
        # traceback per request.
        logger.warning("place search: the geocoder did not answer: %s", unavailable)
        return Status(502, {"error": GEOCODER_DOWN})
    return _places(response, found, SEARCH_MAX_AGE_S)


@api.get(
    "/reverse",
    response=GEOCODE_RESPONSES,
    summary="Name the place or street at a point inside the coverage area",
)
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.GEOCODE_IN_FLIGHT, ratelimit.name_slots),
    ratelimit.rate_limited(ratelimit.REVERSE),
    ratelimit.rate_limited(ratelimit.REVERSE_BURST),
    same_site_only,
    errors_as_json,
)
def geocode_reverse(request, params: Query[PlaceNameIn], response: HttpResponse):
    try:
        found = geocode.reverse(params.lat, params.lon, lang=params.lang, address=params.address)
    except geocode.Unavailable as unavailable:
        logger.warning("place name: neither the router nor the geocoder answered: %s", unavailable)
        return Status(502, {"error": GEOCODER_DOWN})
    return _places(response, found, REVERSE_MAX_AGE_S)


# --- What is known about the road at a map spot -------------------------------------
#
# GET /api/segment-info (OWNER-DECISIONS 441, 441a; core.segment_info): read only, signed
# out, counted per client like place names, refused when a foreign page sent it (as the
# place search is), and sharing the place names' router slot. The spot is in the query
# string, which no access log records (OWNER-DECISIONS 395), and is never logged here.

SEGMENT_INFO_MAX_AGE_S = 300


class CardIn(Schema):
    """What the road and junction cards both take: the reader's language."""

    lang: str = Field(
        default="en",
        max_length=16,
        description="The language of the card's words: 'es', or English for any other.",
    )

    @field_validator("lang")
    @classmethod
    def _language(cls, value: str) -> str:
        return _known_language(value)


# On the card's texts, only in an answer asked for in Spanish.
_CARD_LANG = Field(default=None, description="'en' on a value left in English in a Spanish card.")


class CardOut(Schema):
    """Leaves the `lang` marks out of an English answer, which stays as it was."""

    @model_serializer(mode="wrap")
    def _spanish_only(self, handler):
        said = handler(self)
        for key in ("lang", "detail_lang", "narrative_lang"):
            if said.get(key, "") is None:
                del said[key]
        return said


class SegmentInfoIn(CardIn):
    lat: Coordinate
    lon: Coordinate
    trail: bool = Field(
        default=False,
        description=(
            "A tap on the mountain-bike trail layer: describe the nearest such trail, ahead"
            " of a road beside it."
        ),
    )

    @model_validator(mode="after")
    def point_inside(self):
        _check_inside(self.lat, self.lon)
        return self


class InfoRowOut(CardOut):
    label: str
    value: str
    lang: str | None = _CARD_LANG
    source: str | None = Field(default=None, description="Where the value came from, in words.")


class InfoSectionOut(Schema):
    id: Literal["road", "stress", "traffic", "riding", "access", "mass"]
    heading: str
    rows: list[InfoRowOut]


class InfoSummaryOut(CardOut):
    id: str = Field(description="What the line is: stress, why, speed, lanes, traffic, ...")
    label: str
    value: str
    lang: str | None = _CARD_LANG


class RoadFactOut(CardOut):
    id: str = Field(description="What the fact is: speed, traffic, lanes, facility, shoulder, ...")
    label: str
    value: str
    lang: str | None = _CARD_LANG
    kind: Literal["record", "estimated"] = Field(
        description="A record (posted, counted, mapped, surveyed) or the classifier's estimate."
    )
    source: str | None = Field(default=None, description="Who published it, in a few words.")
    date: str | None = Field(default=None, description="The record's year, where it has one.")
    detail: str | None = Field(
        default=None, description="The full source and how the level uses it, behind (i)."
    )
    detail_lang: str | None = _CARD_LANG
    input: bool = Field(description="Whether the stress level reads it (pavement does not).")


class RoadEvidenceOut(Schema):
    records: int
    inputs: int
    strength: Literal["strong", "some", "thin"]
    words: str = Field(description="'Strong evidence: 4 of 5 from records'.")


class MoreLinkOut(Schema):
    label: str
    url: str
    system: str | None = Field(
        default=None,
        description="The trail system's name (MORE's, or the land manager's outside MORE's area).",
    )


class SegmentInfoOut(CardOut):
    found: bool = Field(description="Whether a road or path is within reach of the spot.")
    title: str = Field(
        description="The way's name, 'Unnamed Trail', 'Unnamed Path' or 'Unnamed Road', or"
        " 'No road here'."
    )
    tier: int | None = Field(default=None, description="Traffic stress, 1-4, or 5 for Avoid.")
    step: float | None = Field(
        default=None,
        description=(
            "The exact step, half steps included (1, 1.5, ... 4.5, 5); `tier` is its whole level."
        ),
    )
    half_steps: bool | None = Field(
        default=None,
        description="Whether the road data can hold a half step yet; null with no road.",
    )
    last_resort: bool = Field(
        default=False,
        description="A sidewalk routes use as a last resort: said in place of the level.",
    )
    open: bool | None = Field(
        default=None, description="Whether a bicycle may use it; null when not known."
    )
    osm_way_id: int | None = None
    distance_m: float | None = Field(default=None, description="How far the way is from the spot.")
    on_way: list[float] | None = Field(
        default=None,
        description="The nearest point on the way, [lon, lat]: where the Street View link opens.",
    )
    kind: str | None = Field(default=None, description="The kind of way, in a few words.")
    summary: list[InfoSummaryOut] = Field(
        default_factory=list,
        description="The panel's compact lines, one short fact each; sources are in sections.",
    )
    sections: list[InfoSectionOut]
    more: MoreLinkOut | None = Field(
        default=None,
        description=(
            "A mountain-bike trail's one link. In the DC-Baltimore area, MORE (Mid-Atlantic"
            " Off-Road Enthusiasts): its system's page (trailheads, trail info, the day's"
            " conditions), or MORE's trail guide where its names place it in no system. In"
            " another area, the page of the agency or trust that manages its land (CREW Land &"
            " Water Trust, a state park), or null where none is known; null on any other way."
        ),
    )
    mtb_trail: bool = Field(
        default=False,
        description=(
            "A mountain-bike trail the trail layer draws: its elevation profile is at"
            " /api/trails/{osm_way_id}/profile, and it has no traffic lines."
        ),
    )
    trail_open: str | None = Field(
        default=None,
        description=(
            "On a mountain-bike trail: 'offroad' where the Gravel, Mountain Goat and"
            " Mountain Bike ride types may route through it (Mountain Bike up to the"
            " rider's level), 'mtb' where only Mountain Bike may, 'atv' where only Mountain"
            " Bike with its ATV trails switch on may (a trail shared with ATVs and dirt"
            " bikes), null where none may."
        ),
    )
    trail_level: int | None = Field(
        default=None,
        description=(
            "On a mountain-bike trail: the level (1-4) Mountain Bike's hardest-level"
            " choice reads it at."
        ),
    )
    facts: list[RoadFactOut] = Field(
        default_factory=list,
        description="The facts behind the level, each with its source; none on a path or trail.",
    )
    evidence: RoadEvidenceOut | None = Field(
        default=None, description="How much of the level rests on records; null with no facts."
    )
    plain: str | None = Field(
        default=None, description="The road in one plain sentence from its facts."
    )
    narrative: str | None = Field(
        default=None, description="Why the road has its level, in one or two plain sentences."
    )
    lang: str | None = Field(default=None, description="'es' on a card worded in Spanish.")
    narrative_lang: str | None = Field(
        default=None,
        description="On a Spanish card, `narrative`'s own language: 'en' for a rater's note.",
    )
    attribution: list[str]


SEGMENT_INFO_ATTRIBUTION = ("© OpenStreetMap contributors (ODbL)",)


@api.get(
    "/segment-info",
    response={
        200: SegmentInfoOut,
        400: ErrorOut,
        403: ErrorOut,
        429: ErrorOut,
        500: ErrorOut,
        503: ErrorOut,
    },
    summary="What is known about the road or path nearest a spot",
)
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.GEOCODE_IN_FLIGHT, ratelimit.name_slots),
    ratelimit.rate_limited(ratelimit.SEGMENT_INFO),
    ratelimit.rate_limited(ratelimit.SEGMENT_INFO_BURST),
    same_site_only,
    errors_as_json,
)
def road_info(request, params: Query[SegmentInfoIn], response: HttpResponse):
    with lang.speaking(params.lang):
        found = segment_info.segment_info(params.lat, params.lon, params.trail)
    response["Cache-Control"] = f"private, max-age={SEGMENT_INFO_MAX_AGE_S}"
    return Status(200, {**found, "attribution": list(SEGMENT_INFO_ATTRIBUTION)})


# --- The scenic roads near a point (v0.12.3; core.scenic_near) --------------------------------
#
# GET /api/scenic-roads: the rustic roads, scenic byways, East Coast Greenway and US Bicycle
# Routes near a point, for the assistant connector's `scenic_roads_near` (the owner,
# 2026-10-25: "The goal would be for a new user to be able to make routes like this"). Read
# only, signed out, counted and limited as the road panel is.


class ScenicRoadsIn(Schema):
    lat: Coordinate
    lon: Coordinate
    miles: float = Field(
        default=5.0, gt=0, le=scenic_near.MAX_RADIUS_MI, description="How far to look, miles."
    )
    designation: str = Field(
        default="",
        max_length=40,
        description="Only roads whose designation holds this word: 'rustic', 'byway'.",
    )

    @model_validator(mode="after")
    def point_inside(self):
        _check_inside(self.lat, self.lon)
        return self


class ScenicRoadOut(Schema):
    road: str | None = Field(description="Its name, from the router; null where none is mapped.")
    designation: str = Field(description='As the road panel says it, several joined by " · ".')
    miles: float = Field(description="Its miles within reach.")
    lts_miles: dict[str, float] = Field(description='Miles at each stress: {"LTS 2": 1.4}.')
    lon_lat: list[float] = Field(description="A point on it: where a via point puts a route on it.")
    nearest: list[float] = Field(description="Its point nearest the one asked about.")
    away_mi: float


class ScenicRoadsOut(Schema):
    roads: list[ScenicRoadOut] = Field(description="Nearest first, at most 25.")
    attribution: list[str]


SCENIC_ROADS_ATTRIBUTION = (
    "© OpenStreetMap contributors (ODbL)",
    "Montgomery County Planning",
    "MDOT SHA",
)


@api.get(
    "/scenic-roads",
    response={
        200: ScenicRoadsOut,
        400: ErrorOut,
        403: ErrorOut,
        429: ErrorOut,
        500: ErrorOut,
        503: ErrorOut,
    },
    summary="The rustic roads, scenic byways and named bike routes near a point",
)
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.GEOCODE_IN_FLIGHT, ratelimit.name_slots),
    ratelimit.rate_limited(ratelimit.SCENIC_ROADS),
    ratelimit.rate_limited(ratelimit.SCENIC_ROADS_BURST),
    same_site_only,
    errors_as_json,
)
def scenic_roads(request, params: Query[ScenicRoadsIn], response: HttpResponse):
    try:
        found = scenic_near.near(params.lon, params.lat, params.miles, params.designation)
    except scenic_near.TimedOut:
        return Status(503, {"error": "the scenic road search took too long; try a smaller area"})
    response["Cache-Control"] = f"private, max-age={SEGMENT_INFO_MAX_AGE_S}"
    return Status(200, {"roads": found, "attribution": list(SCENIC_ROADS_ATTRIBUTION)})


# --- Climbs near a point (v0.12.3; core.climbs_near) ----------------------------------------
#
# GET /api/climbs-near: the categorised climbs within reach of a point, from the Climbs layer's
# file, for the assistant connector's `climbs_near` (the owner, 2026-10-25, of hill repeats for
# intervals: "Yep, add that"). Read only, signed out, counted and limited.


class ClimbsNearIn(Schema):
    lat: Coordinate
    lon: Coordinate
    miles: float = Field(
        default=5.0, gt=0, le=climbs_near.MAX_RADIUS_MI, description="How far to look, miles."
    )
    min_grade: float = Field(
        default=0.0, ge=0, le=30, description="Only climbs at least this steep on average, %."
    )
    on_minutes: float = Field(
        default=0.0, ge=0, le=60, description="Only climbs an effort this long fits up."
    )
    pace_mph: float = Field(default=18.0, ge=4, le=35, description="The effort's flat pace.")
    paved_only: bool = Field(default=False, description="Leave out gravel and MTB climbs.")
    quiet_only: bool = Field(default=False, description="Leave out climbs mostly on LTS 3+.")
    steepest: bool = Field(default=False, description="Steepest first, not nearest first.")

    @model_validator(mode="after")
    def point_inside(self):
        _check_inside(self.lat, self.lon)
        return self


class ClimbNearOut(Schema):
    id: str = Field(description="The climb's id in the Climbs layer's file.")
    name: str | None = Field(description="From its roads and the hill it runs up; null if none.")
    category: str = Field(description='"5" to "1" or "HC".')
    miles: float
    gain_ft: int
    grade_pct: float = Field(description="Average grade, %.")
    foot: list[float] = Field(description="Where it starts, [lon, lat].")
    summit: list[float] = Field(description="Where it tops out, [lon, lat].")
    through: list[list[float]] = Field(
        description="Points up it, near the foot to near the summit: via points that keep a"
        " plan on the climb."
    )
    surface: str = Field(description='"road", "path", "gravel" or "mountain-bike trail".')
    busy: bool | None = Field(
        description="Most of its roads are LTS 3 or higher; null where the file does not say."
    )
    away_mi: float


class ClimbsNearOut(Schema):
    climbs: list[ClimbNearOut] = Field(description="Nearest (or steepest) first, at most 25.")
    attribution: list[str]


CLIMBS_NEAR_ATTRIBUTION = (
    "© OpenStreetMap contributors (ODbL)",
    "USGS 3D Elevation Program",
)


@api.get(
    "/climbs-near",
    response={200: ClimbsNearOut, 400: ErrorOut, 403: ErrorOut, 429: ErrorOut, 503: ErrorOut},
    summary="The categorised climbs near a point",
)
@decorate_view(
    ratelimit.rate_limited(ratelimit.CLIMBS_NEAR),
    ratelimit.rate_limited(ratelimit.CLIMBS_NEAR_BURST),
    same_site_only,
    errors_as_json,
)
def climbs_near_point(request, params: Query[ClimbsNearIn], response: HttpResponse):
    try:
        found = climbs_near.near(
            params.lon,
            params.lat,
            params.miles,
            min_grade=params.min_grade,
            on_minutes=params.on_minutes,
            pace_mph=params.pace_mph,
            paved_only=params.paved_only,
            quiet_only=params.quiet_only,
            steepest=params.steepest,
        )
    except climbs_near.Unavailable:
        return Status(503, {"error": "this server has no climbs file"})
    response["Cache-Control"] = f"private, max-age={SEGMENT_INFO_MAX_AGE_S}"
    return Status(200, {"climbs": found, "attribution": list(CLIMBS_NEAR_ATTRIBUTION)})


# --- Interval-capable stretches near a point (core.intervals_near) ------------------------
#
# GET /api/intervals-near: the stretches an interval effort can run unbroken near a point, from
# the Intervals layer's file, for the assistant connector's `intervals_near` (the owner,
# 2026-11-16: "available for the MCP"). Read only, signed out, counted and limited.


class IntervalsNearIn(Schema):
    lat: Coordinate
    lon: Coordinate
    miles: float = Field(
        default=5.0, gt=0, le=intervals_near.MAX_RADIUS_MI, description="How far to look, miles."
    )
    min_miles: float = Field(default=0.0, ge=0, le=50, description="Only stretches this long.")
    paved_only: bool = Field(default=False, description="Leave out gravel stretches.")
    quiet_only: bool = Field(default=False, description="Leave out stretches mostly on LTS 3.")
    longest: bool = Field(default=False, description="Longest first, not nearest first.")
    no_bollards: bool = Field(
        default=False, description="Leave out stretches with bollards on them."
    )

    @model_validator(mode="after")
    def point_inside(self):
        _check_inside(self.lat, self.lon)
        return self


class IntervalNearOut(Schema):
    id: str = Field(description="The stretch's id in the Intervals layer's file.")
    name: str | None = Field(description="From its roads; null if none.")
    miles: float
    rise_ft: int = Field(description="Net rise from start to end.")
    grade_pct: float = Field(description="Average grade from start to end, %.")
    both_ways: bool = Field(description="It holds ridden either way, not only start to end.")
    start: list[float] = Field(description="Where an effort starts, [lon, lat].")
    end: list[float] = Field(description="Where it ends, [lon, lat].")
    through: list[list[float]] = Field(description="Points along it: via points for a plan.")
    surface: str = Field(description='"road", "path" or "gravel".')
    busy: bool = Field(description="Most of it is on LTS 3 roads.")
    bollards: int = Field(default=0, description="Bollards or blocks along it, ridden through.")
    away_mi: float


class IntervalsNearOut(Schema):
    intervals: list[IntervalNearOut] = Field(description="Nearest (or longest) first, at most 25.")
    attribution: list[str]


@api.get(
    "/intervals-near",
    response={200: IntervalsNearOut, 400: ErrorOut, 403: ErrorOut, 429: ErrorOut, 503: ErrorOut},
    summary="The interval-capable stretches near a point",
)
@decorate_view(
    ratelimit.rate_limited(ratelimit.INTERVALS_NEAR),
    ratelimit.rate_limited(ratelimit.INTERVALS_NEAR_BURST),
    same_site_only,
    errors_as_json,
)
def intervals_near_point(request, params: Query[IntervalsNearIn], response: HttpResponse):
    try:
        found = intervals_near.near(
            params.lon,
            params.lat,
            params.miles,
            min_miles=params.min_miles,
            paved_only=params.paved_only,
            quiet_only=params.quiet_only,
            longest=params.longest,
            no_bollards=params.no_bollards,
        )
    except intervals_near.Unavailable:
        return Status(503, {"error": "this server has no intervals file"})
    response["Cache-Control"] = f"private, max-age={SEGMENT_INFO_MAX_AGE_S}"
    return Status(200, {"intervals": found, "attribution": list(CLIMBS_NEAR_ATTRIBUTION)})


# --- The road panel's street photo (v0.7.0; core.street_photo) ------------------------------
#
# GET /api/street-photo: the newest Mapillary photo of the road at a point on it, looked up
# server-side so the Mapillary token never reaches a browser. 204 where no photo can be looked
# up (no token on this server, or Mapillary not answering): the panel then says nothing of one.


class StreetPhotoIn(Schema):
    lon: float = Field(ge=-180, le=180, description="The point on the road (the panel's on_way).")
    lat: float = Field(ge=-90, le=90)
    way: int | None = Field(
        default=None, ge=1, description="The road's OSM way id: the photo faces along it."
    )


class StreetPhotoOut(Schema):
    found: bool
    words: str | None = Field(default=None, description='"No street photo here." when none.')
    image_url: str | None = Field(
        default=None, description="The image, served by this server from Mapillary's host."
    )
    viewer_url: str | None = Field(default=None, description="Mapillary's viewer at the image.")
    captured: str | None = Field(default=None, description="The day it was taken, ISO 8601.")
    date_words: str | None = Field(default=None, description='"Photo from June 2021".')
    creator: str | None = Field(default=None, description="Its creator on Mapillary, if named.")
    credit: str | None = None
    credit_url: str | None = None
    licence: str | None = None
    licence_url: str | None = None


@api.get(
    "/street-photo",
    response={200: StreetPhotoOut, 204: None, 400: ErrorOut, 403: ErrorOut, 429: ErrorOut},
    summary="The newest Mapillary photo of the road at a point on it",
)
@decorate_view(ratelimit.rate_limited(ratelimit.STREET_PHOTO), same_site_only, errors_as_json)
def street_photo_view(request, params: Query[StreetPhotoIn], response: HttpResponse):
    from . import street_photo

    found = street_photo.client.photo(params.lon, params.lat, params.way)
    if found is None:
        return Status(204, None)
    response["Cache-Control"] = "private, max-age=600"
    return Status(200, found)


@api.get(
    "/street-photo/image/{image_id}",
    response={200: None, 400: ErrorOut, 403: ErrorOut, 404: ErrorOut, 429: ErrorOut},
    summary="A street photo's image file, fetched from Mapillary for the page",
)
@decorate_view(ratelimit.rate_limited(ratelimit.STREET_PHOTO), same_site_only, errors_as_json)
def street_photo_image_view(request, image_id: str):
    from . import street_photo

    if not image_id.isdigit() or len(image_id) > 30:
        return Status(404, {"error": "No such photo."})
    body = street_photo.client.image(image_id)
    if body is None:
        return Status(404, {"error": "No such photo."})
    served = HttpResponse(body, content_type="image/jpeg")
    served["Cache-Control"] = "private, max-age=3600"
    served["X-Content-Type-Options"] = "nosniff"
    return served


# --- One climb's elevation profile, for the map's climb card ------------------------

CLIMB_PROFILE_MAX_AGE_S = 86_400


class ClimbProfileOut(Schema):
    """One climb of the Climbs layer, as the map's climb card draws it
    (`core.climbprofile`): the file's figures, the steepest grade, and the heights
    along it from its foot to its summit, as the route chart's `profile`."""

    id: str
    category: str
    length_m: int
    gain_m: float
    avg_grade_pct: float
    max_grade_pct: float | None = Field(
        description=(
            "The steepest grade on it, percent, read across four samples as the route chart"
            " reads it."
        )
    )
    interval_m: int
    m: list[int] = Field(description="Metres from the climb's foot to each sample.")
    elevation_m: list[float | None]
    grade_pct: list[float | None]


@api.get(
    "/climbs/{climb_id}/profile",
    response={200: ClimbProfileOut, 404: ErrorOut, 429: ErrorOut, 500: ErrorOut, 503: ErrorOut},
    summary="One climb's elevation profile, from its foot to its summit (the map's climb card)",
)
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.ROUTING_IN_FLIGHT),
    ratelimit.rate_limited(ratelimit.CLIMB_PROFILE),
    errors_as_json,
)
def climb_profile(request, climb_id: str, response: HttpResponse):
    """Read-only: a climb is named by its id in the Climbs layer's file, never by a line,
    and its heights are the router's (USGS 3DEP), as a route's are."""
    if not (1 <= len(climb_id) <= 32 and climb_id.isalnum()):
        return Status(404, {"error": "There is no such climb."})
    try:
        climb = climbprofile.find(climb_id)
        if climb is None:
            return Status(404, {"error": "There is no such climb."})
        body = climbprofile.profile(climb)
    except climbprofile.Unavailable as error:
        logger.warning("climb profile unavailable: %s", error)
        refusal = JsonResponse(
            {"error": "The climb's elevation is not available right now. Try again shortly."},
            status=503,
        )
        refusal["Retry-After"] = str(DEADLINE_RETRY_S)
        return refusal
    if body is None:
        return Status(404, {"error": "There is no elevation for this climb."})
    response["Cache-Control"] = f"public, max-age={CLIMB_PROFILE_MAX_AGE_S}"
    return Status(200, body)


class IntervalProfileOut(Schema):
    """One stretch of the Intervals layer, as its hover card draws it
    (`core.intervalprofile`): the file's figures, the steepest grade, and the heights along it
    from its start to its end, as the route chart's `profile`."""

    id: str
    length_m: int
    rise_m: float
    avg_grade_pct: float
    minutes: float = Field(description="Minutes to ride it at 18 mph, slowed on a climb.")
    both_ways: bool
    bollards: int = Field(description="Bollards or blocks along it, ridden through.")
    max_grade_pct: float | None
    interval_m: int
    m: list[int] = Field(description="Metres from the stretch's start to each sample.")
    elevation_m: list[float | None]
    grade_pct: list[float | None]


@api.get(
    "/intervals/{stretch_id}/profile",
    response={200: IntervalProfileOut, 404: ErrorOut, 429: ErrorOut, 500: ErrorOut, 503: ErrorOut},
    summary="One interval stretch's elevation profile, start to end (the map's hover card)",
)
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.ROUTING_IN_FLIGHT),
    ratelimit.rate_limited(ratelimit.CLIMB_PROFILE),
    errors_as_json,
)
def interval_profile(request, stretch_id: str, response: HttpResponse):
    """Read-only: a stretch is named by its id in the Intervals layer's file, never by a line,
    and its heights are the router's (USGS 3DEP), as a climb's are."""
    if not (1 <= len(stretch_id) <= 32 and stretch_id.isalnum()):
        return Status(404, {"error": "There is no such stretch."})
    try:
        stretch = intervalprofile.find(stretch_id)
        if stretch is None:
            return Status(404, {"error": "There is no such stretch."})
        body = intervalprofile.profile(stretch)
    except intervalprofile.Unavailable as error:
        logger.warning("interval profile unavailable: %s", error)
        refusal = JsonResponse(
            {"error": "The stretch's elevation is not available right now. Try again shortly."},
            status=503,
        )
        refusal["Retry-After"] = str(DEADLINE_RETRY_S)
        return refusal
    if body is None:
        return Status(404, {"error": "There is no elevation for this stretch."})
    response["Cache-Control"] = f"public, max-age={CLIMB_PROFILE_MAX_AGE_S}"
    return Status(200, body)


# --- One mountain-bike trail's elevation profile, for the road panel ----------------

TRAIL_PROFILE_MAX_AGE_S = 86_400


class TrailProfileOut(Schema):
    """A mountain-bike trail's heights along it (`core.trailprofile`; the owner,
    2026-10-19: "Include an elevation profile of the trail if possible"), as the route
    chart's `profile`, with its climbing, descending and steepest grade."""

    way: int
    length_m: int
    gain_m: float
    loss_m: float
    max_grade_pct: float | None = Field(
        description=(
            "The steepest grade on it, either way, percent, read as the route chart reads it."
        )
    )
    interval_m: int
    m: list[int] = Field(description="Metres from the way's first point to each sample.")
    elevation_m: list[float | None]
    grade_pct: list[float | None]
    start: list[float] | None = Field(
        default=None, description="The way's first point, [lon, lat]: the chart's left end."
    )
    end: list[float] | None = Field(
        default=None, description="The way's last point, [lon, lat]: the chart's right end."
    )
    line: list[list[float]] | None = Field(
        default=None,
        description=(
            "The way's line, [lon, lat] pairs from start to end (thinned to at most 1000"
            " points): the map lights up the section the chart and the rating are of."
        ),
    )
    oneway: Literal["forward", "backward"] | None = Field(
        default=None,
        description=(
            "Ridden one way only: forward as the line is drawn, backward against it; left"
            " out where both ways. The chart then runs the way it is ridden."
        ),
    )


@api.get(
    "/trails/{way_id}/profile",
    response={200: TrailProfileOut, 404: ErrorOut, 429: ErrorOut, 500: ErrorOut, 503: ErrorOut},
    summary="One mountain-bike trail's elevation profile (the road panel, for a tapped trail)",
)
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.ROUTING_IN_FLIGHT),
    ratelimit.rate_limited(ratelimit.TRAIL_PROFILE),
    errors_as_json,
)
def trail_profile(request, way_id: int, response: HttpResponse):
    """Read-only: a trail is named by its OSM way id and read from the live table, never
    by a line; only a way the mountain-bike trail layer draws is answered."""
    if not 0 < way_id < 2**53:
        return Status(404, {"error": "There is no such trail."})
    try:
        body = trailprofile.profile(way_id)
    except trailprofile.Unavailable as error:
        logger.warning("trail profile unavailable: %s", error)
        refusal = JsonResponse(
            {"error": "The trail's elevation is not available right now. Try again shortly."},
            status=503,
        )
        refusal["Retry-After"] = str(DEADLINE_RETRY_S)
        return refusal
    if body is None:
        return Status(404, {"error": "There is no elevation for this trail."})
    response["Cache-Control"] = f"public, max-age={TRAIL_PROFILE_MAX_AGE_S}"
    return Status(200, body)


# --- Who is asking, and the road panel's stress editor -----------------------------
#
# GET /api/me and the three /api/stress-edits endpoints (OWNER-DECISIONS 441g, 441h, 441m, 460;
# core.stress_edits). The first authenticated writes in this API, so every one of these has
# all of: a session of an account in standing (401 without), instance-admin standing (403,
# and a refused write is audited), a CSRF token on writes (Django's own check, which Ninja
# does not apply to a view it has marked exempt), the same-site check, a JSON body of bounded
# size, and a count - per client address first, then per account. Nothing here carries a
# name or an id of a person: /api/me answers three yes/no flags, a path carries an OSM way id
# or an edit id, and a body is JSON, never a query string.

ME_MAX_AGE = "no-store"


class MeOut(Schema):
    signed_in: bool
    can_change_lts: bool = Field(
        description="An active instance admin: the road panel offers Change LTS."
    )
    can_suggest: bool = Field(
        description="The road panel offers Suggest a change (core.suggestions.may_suggest)."
    )
    can_review_closures: bool = Field(
        default=False,
        description=(
            "A reviewer: the road panel offers Mark closed, and Review lists closure reports"
            " (core.reviewed_closures.may_review)."
        ),
    )
    sign_in: bool = Field(
        default=False,
        description=(
            "Whether this server can sign anyone in (both Discord keys are set): the page offers"
            " Sign in with Discord only when it is true."
        ),
    )
    sign_in_choices: list[str] = Field(
        default_factory=list,
        description=(
            "The sign-ins offered to this browser, of discord, google and apple"
            " (core.sign_in_views): with more than Discord's, the page's buttons say Sign in and"
            " open /auth/sign-in."
        ),
    )
    long_trips: bool = Field(
        default=False,
        description="This site plans trips over the planner's limit (core.long_trips).",
    )


def _private(response: HttpResponse) -> HttpResponse:
    response["Cache-Control"] = ME_MAX_AGE
    response["Vary"] = "Cookie"
    return response


def _stress_error(status: int, message: str, field: str | None = None, code: str | None = None):
    body: dict = {"error": message}
    if field:
        body["field"] = field
    if code:
        body["code"] = code
    return _private(JsonResponse(body, status=status))


class StressEditErrorOut(Schema):
    error: str
    field: str | None = Field(default=None, description="The form field the error is about.")
    code: str | None = None


def same_site_editor(view):
    """`same_site_only`, with a sentence that fits the editor."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        site = request.META.get("HTTP_SEC_FETCH_SITE", "").strip().lower()
        if site and site not in ("same-origin", "none"):
            return _stress_error(403, "This answers this site's own pages only.")
        return view(request, *args, **kwargs)

    return wrapped


def _refused(request, user, detail: str) -> None:
    """Audit a refused write. Written here, outside any transaction the refusal unwound."""
    from .models import AuditLogEntry

    audit.record(
        user,
        "stress_edit",
        "override",
        "",
        AuditLogEntry.Outcome.REFUSED,
        detail=f"{request.method} {request.path.split('?')[0]}: {detail}"[:2000],
    )


def instance_admin_only(*, audited: bool, doing: str = "change traffic stress"):
    """A session of an active instance admin, or 401 (no session) or 403.

    `audited`: a write refused to a signed-in account is written to the audit log (the
    plan: every refused write is). A read refused is not, as the admin's page views are not.
    `doing` finishes the refusals' sentences ("Sign in to ...").
    """

    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not signed_in(request):
                return _stress_error(401, f"Sign in to {doing}.", code="signed_out")
            user = request.user
            if not getattr(user, "is_instance_admin", False):
                if audited:
                    _refused(request, user, "not an instance admin")
                return _stress_error(403, f"Only an instance admin can {doing}.", code="not_admin")
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


def _no_view():  # pragma: no cover - the callback Django's CSRF check is asked about
    return None


def csrf_protected(view):
    """Refuse a write that does not carry the CSRF token (Django's own check).

    Ninja marks every view it serves `csrf_exempt` and only checks the token itself for
    its own cookie authenticators, so `CsrfViewMiddleware` lets these through unchecked.
    The check is therefore made here, with the middleware's own `process_view`: the
    `X-CSRFToken` header against the `csrftoken` cookie, and the Origin or Referer against
    the host or `CSRF_TRUSTED_ORIGINS` on HTTPS.
    """
    from django.middleware.csrf import CsrfViewMiddleware

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        refusal = CsrfViewMiddleware(lambda r: None).process_view(request, _no_view, (), {})
        if refusal is not None:
            _refused(request, request.user, "missing or wrong CSRF token")
            return _stress_error(
                403,
                "This page's security token is missing or out of date. Reload the page and "
                "try again.",
                code="csrf",
            )
        return view(request, *args, **kwargs)

    return wrapped


@api.get(
    "/me",
    response={200: MeOut, 403: ErrorOut, 429: ErrorOut, 500: ErrorOut},
    summary="Yes/no flags: signed in, may change traffic stress, may suggest, sign-in offered",
)
@decorate_view(
    ratelimit.rate_limited(ratelimit.ME),
    same_site_only,
    errors_as_json,
)
def me(request, response: HttpResponse):
    """No name and no id, so nothing here can leak into a link or a log."""
    from django.middleware.csrf import get_token

    from . import reviewed_closures, suggestions

    signed = signed_in(request)
    can_change = bool(signed and getattr(request.user, "is_instance_admin", False))
    can_suggest = bool(signed and suggestions.may_suggest(request.user))
    can_review = bool(signed and reviewed_closures.may_review(request.user))
    if can_change or can_suggest or can_review:
        # Sets the `csrftoken` cookie the editor sends back as `X-CSRFToken`.
        get_token(request)
    _private(response)
    from .auth_views import sign_in_available
    from .sign_in_views import offered

    return Status(
        200,
        {
            "signed_in": signed,
            "can_change_lts": can_change,
            "can_suggest": can_suggest,
            "can_review_closures": can_review,
            "sign_in": sign_in_available(),
            # The sign-ins this browser is offered (core.sign_in_views): ["discord"] alone keeps
            # "Sign in with Discord"; more, and the buttons say "Sign in" and open the choice.
            "sign_in_choices": offered(request),
            "long_trips": settings.LONG_TRIPS,
        },
    )


@api.get(
    "/test-site",
    response={200: None, 401: ErrorOut, 403: ErrorOut, 429: ErrorOut, 500: ErrorOut},
    summary="A page that may ask whether the test site is up (instance admin)",
)
@decorate_view(
    ratelimit.rate_limited(ratelimit.ME),
    same_site_editor,
    instance_admin_only(audited=False, doing="open the test site"),
    errors_as_json,
)
def test_site(request):
    from . import test_site

    return _private(test_site.page())


# GET and POST /api/me/go: a signed-in rider's own My Go (UI-CLEANUP, the owner's choice 2 of
# 2026-10-11; core.models.MyGo): the view the app opens in, the ride type Go uses and the Home the
# Go sheet's Home chip rides to. The rider's own settings and nobody else's, so no standing is
# needed beyond being signed in; a write carries the CSRF token (set by the GET) and is counted
# per address and per account. Signed out it is 401: the front end keeps the same choices in the
# browser instead.


class HomeIn(Schema):
    model_config = ConfigDict(extra="forbid")

    lon: StrictFloat
    lat: StrictFloat
    label: str = Field(default="", max_length=120)

    @model_validator(mode="after")
    def inside_coverage(self):
        if not coverage_areas.inside(self.lon, self.lat):
            raise ValueError("Home is outside the area this map covers")
        return self


class MyGoIn(Schema):
    """The whole of My Go: what is left out is cleared (an empty `open_in` is by screen size,
    an empty `ride` is Default, a null `home` is none)."""

    model_config = ConfigDict(extra="forbid")

    open_in: Literal["", "go", "plan"] = ""
    ride: str = Field(default="", max_length=32)
    home: HomeIn | None = None

    @field_validator("ride")
    @classmethod
    def known_ride(cls, ride: str) -> str:
        ride = presets.resolve_preset(ride)
        if ride and ride not in presets.PRESETS:
            raise ValueError("not a ride type this planner offers")
        return ride


class HomeOut(Schema):
    lon: float
    lat: float
    label: str


class MyGoOut(Schema):
    open_in: Literal["", "go", "plan"] = Field(
        description="Empty: by screen size (a phone opens in Go, a wider screen in Plan)."
    )
    ride: str = Field(description="A ride type id; empty is Default.")
    home: HomeOut | None


SIGNED_OUT = "You are signed out. Sign in, then try again."


def signed_in_only(view):
    """A session of an account in standing, or 401: what these keep is the rider's own."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not signed_in(request):
            # One sentence for every guarded endpoint (saved routes, settings, the 311 log,
            # places, shared links, Garmin, Wahoo, My Go): My routes shows it as written.
            return _stress_error(401, SIGNED_OUT, code="signed_out")
        return view(request, *args, **kwargs)

    return wrapped


def _my_go_out(row) -> dict:
    home = None
    if row is not None and row.home_lat is not None and row.home_lon is not None:
        home = {"lon": row.home_lon, "lat": row.home_lat, "label": row.home_label}
    return {
        "open_in": row.open_in if row is not None else "",
        "ride": presets.resolve_preset(row.ride) if row is not None else "",
        "home": home,
    }


@api.get(
    "/me/go",
    response={200: MyGoOut, 401: StressEditErrorOut, 403: StressEditErrorOut, 429: ErrorOut},
    summary="The signed-in rider's My Go: the view to open in, Go's ride type, and Home",
)
@decorate_view(
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.ME),
    errors_as_json,
)
def my_go_read(request, response: HttpResponse):
    from django.middleware.csrf import get_token

    from .models import MyGo

    # Sets the `csrftoken` cookie the save sends back as `X-CSRFToken`.
    get_token(request)
    _private(response)
    return Status(200, _my_go_out(MyGo.objects.filter(user=request.user).first()))


@api.post(
    "/me/go",
    response={
        200: MyGoOut,
        400: StressEditErrorOut,
        401: StressEditErrorOut,
        403: StressEditErrorOut,
        429: ErrorOut,
    },
    summary="Save the signed-in rider's My Go (the whole of it)",
)
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.MY_GO_WRITES),
    csrf_protected,
    signed_in_only,
    json_body_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def my_go_save(request, body: MyGoIn, response: HttpResponse):
    from .models import MyGo, SharedRoute

    home = body.home
    before = MyGo.objects.filter(user=request.user).values_list("home_lon", "home_lat").first()
    after = (round(home.lon, 5), round(home.lat, 5)) if home else (None, None)
    if before is not None and before != (None, None) and tuple(before) != after:
        # Home cleared or moved: a link's frozen circle round the old Home is a point near it, so
        # it goes, and those links lose their image rather than show the old Home uncovered.
        SharedRoute.objects.filter(owner=request.user, preview_zone__isnull=False).update(
            preview_zone=None, preview_image=False, preview_png=None, preview_key=""
        )
    row, _ = MyGo.objects.update_or_create(
        user=request.user,
        defaults={
            "open_in": body.open_in,
            "ride": body.ride,
            # About a metre: all a Home chip needs, and no finer than the rider picked it.
            "home_lat": round(home.lat, 5) if home else None,
            "home_lon": round(home.lon, 5) if home else None,
            "home_label": home.label.strip() if home else "",
        },
    )
    _private(response)
    return Status(200, _my_go_out(row))


# GET and POST /api/me/places: a signed-in rider's favorite places (Stephen 2026-10-26: "For
# signed in users, allow for favorite destinations"; core.models.MyGo.places). Go's Favorites chip
# lists Home first, then Work once set, then these. Saved whole, on their own (a My Go save never
# touches them), with My Go's guards; never logged, and deleted with the account.

FAVORITE_PLACES_MAX = 20


class FavoritePlaceIn(Schema):
    model_config = ConfigDict(extra="forbid")

    lon: StrictFloat
    lat: StrictFloat
    label: str = Field(min_length=1, max_length=120)
    # Work (Stephen 2026-10-26: "Home and if set work would be the top 2 favorites"): at most one.
    work: bool = False

    @model_validator(mode="after")
    def inside_coverage(self):
        if not coverage_areas.inside(self.lon, self.lat):
            raise ValueError("A favorite place is outside the area this map covers")
        if not self.label.strip():
            raise ValueError("A favorite place needs a name")
        return self


class FavoritePlacesIn(Schema):
    """The whole list, in the rider's order: what is left out is removed."""

    model_config = ConfigDict(extra="forbid")

    places: list[FavoritePlaceIn] = Field(default_factory=list, max_length=FAVORITE_PLACES_MAX)

    @model_validator(mode="after")
    def one_work_each_place_once(self):
        if sum(1 for p in self.places if p.work) > 1:
            raise ValueError("Only one place can be Work")
        spots = [(round(p.lon, 5), round(p.lat, 5)) for p in self.places]
        if len(set(spots)) != len(spots):
            raise ValueError("A place is in the list twice")
        return self


class FavoritePlaceOut(Schema):
    lon: float
    lat: float
    label: str
    work: bool


class FavoritePlacesOut(Schema):
    places: list[FavoritePlaceOut]


def _places_out(row) -> dict:
    kept = row.places if row is not None and isinstance(row.places, list) else []
    return {
        "places": [
            {"lon": p["lon"], "lat": p["lat"], "label": p["label"], "work": bool(p.get("work"))}
            for p in kept
            if isinstance(p, dict) and {"lon", "lat", "label"} <= set(p)
        ]
    }


@api.get(
    "/me/places",
    response={
        200: FavoritePlacesOut,
        401: StressEditErrorOut,
        403: StressEditErrorOut,
        429: ErrorOut,
    },
    summary="The signed-in rider's favorite places (Work among them)",
)
@decorate_view(
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.ME),
    errors_as_json,
)
def favorite_places_read(request, response: HttpResponse):
    from django.middleware.csrf import get_token

    from .models import MyGo

    get_token(request)
    _private(response)
    return Status(200, _places_out(MyGo.objects.filter(user=request.user).first()))


@api.post(
    "/me/places",
    response={
        200: FavoritePlacesOut,
        400: StressEditErrorOut,
        401: StressEditErrorOut,
        403: StressEditErrorOut,
        429: ErrorOut,
    },
    summary="Save the signed-in rider's favorite places (the whole list)",
)
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.MY_GO_WRITES),
    csrf_protected,
    signed_in_only,
    json_body_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def favorite_places_save(request, body: FavoritePlacesIn, response: HttpResponse):
    from .models import MyGo

    places = [
        {
            # About a metre, as Home.
            "lon": round(p.lon, 5),
            "lat": round(p.lat, 5),
            "label": p.label.strip(),
            **({"work": True} if p.work else {}),
        }
        for p in body.places
    ]
    row, _ = MyGo.objects.update_or_create(user=request.user, defaults={"places": places})
    _private(response)
    return Status(200, _places_out(row))


# Saved settings and saved routes (v0.7.0 plan, "Discord sign-in on, with saved settings and
# routes"; core.accounts, core.models.AccountSettings and SavedRoute). The rider's own and
# nobody else's: signed in, same site, CSRF on every write, counted per account. Signed out it is
# 401 and the page keeps its settings on the device, as before.


def _json_body(request, max_bytes: int):
    """The parsed JSON body, or an error response: the same checks as `json_body_only`, with the
    cap this endpoint needs."""
    content_type = request.META.get("CONTENT_TYPE", "").split(";")[0].strip().lower()
    if content_type != "application/json":
        return None, _stress_error(400, "Send the body as application/json.")
    try:
        declared = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        return None, _stress_error(400, "Invalid Content-Length.")
    # The declared length, and the body itself (a missing or understated length is not trusted).
    if declared > max_bytes or len(request.body) > max_bytes:
        return None, _stress_error(400, f"The body is larger than {max_bytes // 1024} KB.")
    try:
        # NaN and Infinity are not JSON (Python's parser takes them by default).
        body = json.loads(request.body or b"null", parse_constant=_not_json)
    except (ValueError, RecursionError):
        # RecursionError: nesting deeper than the parser's stack (a few thousand "[").
        return None, _stress_error(400, "The body is not JSON.")
    if _holds_nul(body):
        # The database keeps no NUL in text or JSON: refused here, not at the save.
        return None, _stress_error(400, "The body holds a NUL character.")
    return body, None


def _not_json(word: str):
    raise ValueError(f"{word} is not JSON")


def _holds_nul(value) -> bool:
    """Whether any string in the parsed body, a key or a value, holds a NUL character."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if "\x00" in item:
                return True
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return False


def _settings_out(row) -> dict:
    return {
        "settings": row.data if row is not None else None,
        "updated_at": row.updated_at.isoformat() if row is not None else None,
    }


@api.get("/me/settings", summary="The signed-in rider's saved settings (null when none yet)")
@decorate_view(
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.ME),
    errors_as_json,
)
def account_settings_read(request):
    from django.middleware.csrf import get_token

    from .models import AccountSettings

    get_token(request)
    row = AccountSettings.objects.filter(user=request.user).first()
    return _private(JsonResponse(_settings_out(row)))


@api.post("/me/settings", summary="Save the signed-in rider's settings (the whole document)")
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def account_settings_save(request):
    from . import accounts
    from .models import AccountSettings

    body, refusal = _json_body(request, accounts.SETTINGS_MAX_BYTES + 1024)
    if refusal is not None:
        return refusal
    data = body.get("settings") if isinstance(body, dict) else None
    problem = accounts.settings_problem(data)
    if problem:
        return _stress_error(400, problem, field="settings")
    # One row per account, last write wins (the plan).
    row, _ = AccountSettings.objects.update_or_create(user=request.user, defaults={"data": data})
    return _private(JsonResponse(_settings_out(row)))


# --- Survey spots (core.survey_spots; the owner, 2026-11-25) --------------------------------
#
# Stretches whose rating was a low-confidence call, for riders to check on the spot. The layer
# and the connector read them signed out, the same list for everyone: the page leaves out the
# spots answered on that device. An answer needs an account (it makes the count, the account's
# only survey row, core.models.SurveyTally); the answer row itself keeps no account
# (core.models.SurveyAnswer).


class SurveyBoxIn(Schema):
    west: Coordinate
    south: Coordinate
    east: Coordinate
    north: Coordinate


class SurveyNearIn(Schema):
    lat: Coordinate
    lon: Coordinate
    miles: float = Field(default=3.0, gt=0, le=survey_spots.MAX_RADIUS_MI)

    @model_validator(mode="after")
    def point_inside(self):
        _check_inside(self.lat, self.lon)
        return self


@api.get("/survey/spots", summary="The survey spots in a map view")
@decorate_view(ratelimit.rate_limited(ratelimit.SURVEY_SPOTS), same_site_only, errors_as_json)
def survey_spots_in_view(request, params: Query[SurveyBoxIn]):
    if params.east <= params.west or params.north <= params.south:
        return _stress_error(400, "the view's west must be less than east, south less than north")
    try:
        found = survey_spots.in_box(params.west, params.south, params.east, params.north)
    except survey_spots.Unavailable:
        return _stress_error(503, "this server has no survey spots")
    return _private(JsonResponse({"spots": found}))


@api.get("/survey/near", summary="The survey spots near a point, nearest first")
@decorate_view(ratelimit.rate_limited(ratelimit.SURVEY_SPOTS), same_site_only, errors_as_json)
def survey_spots_near(request, params: Query[SurveyNearIn]):
    try:
        found = survey_spots.near(params.lon, params.lat, params.miles)
    except survey_spots.Unavailable:
        return _stress_error(503, "this server has no survey spots")
    return _private(JsonResponse({"spots": found}))


@api.get("/survey/spots/{spot_id}/questions", summary="A survey spot's questions")
@decorate_view(ratelimit.rate_limited(ratelimit.SURVEY_SPOTS), same_site_only, errors_as_json)
def survey_spot_questions(request, spot_id: str):
    try:
        if not survey_spots.known(spot_id):
            return _stress_error(404, "no such survey spot")
        return _private(JsonResponse({"questions": survey_spots.questions_for(spot_id)}))
    except survey_spots.Unavailable:
        return _stress_error(503, "this server has no survey spots")


@api.get("/me/survey", summary="The signed-in rider's survey count")
@decorate_view(
    signed_in_only, same_site_editor, ratelimit.rate_limited(ratelimit.ME), errors_as_json
)
def survey_mine(request):
    return _private(JsonResponse(survey_spots.mine(request.user)))


@api.post("/survey/answer", summary="Answer a survey spot's questions")
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.SURVEY_ANSWERS),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def survey_answer(request):
    from . import report_log

    body, refusal = _json_body(request, 4096)
    if refusal is not None:
        return refusal
    if not isinstance(body, dict) or not isinstance(body.get("spot"), str):
        return _stress_error(400, "say which spot", field="spot")
    try:
        problem, out = survey_spots.record(
            body["spot"], body.get("answers"), request.user, report_log.today()
        )
    except survey_spots.Unavailable:
        return _stress_error(503, "this server has no survey spots")
    if problem:
        status = 409 if problem == survey_spots.ANSWERED_TODAY else 400
        return _stress_error(status, problem, field="answers")
    return _private(JsonResponse(out))


# The 311 log (core.report_log; core.models.Report311Log): the whole log, last write wins, like
# the settings. Signed out it is 401 and the log stays on the device.


def _report_log_owner(user) -> str:
    """A tag the page keeps with its copy of the account's 311 log, so a copy left by one account
    is never merged into another's on the same device. Derived from the account with the server's
    key: the same for one account, and no id can be read from it."""
    from django.utils.crypto import salted_hmac

    return salted_hmac("core.report311_log.owner", str(user.pk)).hexdigest()[:24]


def _report_log_out(row, user) -> dict:
    from . import report_log

    return {
        # Each day served as noon in Washington (report_log.served), so a page of the release
        # before shows the right day.
        "entries": report_log.served(row.entries) if row is not None else None,
        "updated_at": row.updated_at.isoformat() if row is not None and row.updated_at else None,
        "owner": _report_log_owner(user),
    }


@api.get("/me/report311-log", summary="The signed-in rider's 311 log (null when none yet)")
@decorate_view(
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.ME),
    errors_as_json,
)
def report311_log_read(request):
    from django.middleware.csrf import get_token

    from . import report_log
    from .models import Report311Log

    get_token(request)
    row = Report311Log.objects.filter(user=request.user).first()
    if row is not None:
        # A save by the api of the release before (during a deploy, or after a rollback) kept
        # times: cut to days here, as the next save would.
        cut = [report_log.dated(e) for e in row.entries or []]
        if cut != row.entries:
            Report311Log.objects.filter(pk=row.pk, entries=row.entries).update(entries=cut)
            row.entries = cut
    return _private(JsonResponse(_report_log_out(row, request.user)))


@api.post("/me/report311-log", summary="Save the signed-in rider's 311 log (the whole log)")
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def report311_log_save(request):
    from django.db import transaction

    from . import report_log
    from .models import Report311Log

    body, refusal = _json_body(request, report_log.LOG_MAX_BYTES + 1024)
    if refusal is not None:
        return refusal
    entries = body.get("entries") if isinstance(body, dict) else None
    problem = report_log.log_problem(entries)
    if problem:
        return _stress_error(400, problem, field="entries")
    # Merged with what the account has, by entry (core.report_log.merge_logs), not replaced: a
    # device with an old copy keeps what another device logged. The answer is the merged log.
    with transaction.atomic():
        # The row first (two first saves at once: get_or_create takes the other's), then locked.
        Report311Log.objects.get_or_create(user=request.user, defaults={"entries": []})
        row = Report311Log.objects.select_for_update().get(user=request.user)
        row.entries = report_log.merge_logs(row.entries or [], entries)
        row.updated_at = report_log.today()
        row.save(update_fields=["entries", "updated_at"])
    return _private(JsonResponse(_report_log_out(row, request.user)))


def _on_ebike(inputs) -> bool:
    """Whether a kept plan was made on an e-bike, by its dials: an own bike's assist, or a share
    bike's kind. A list names its ride type by it (frontend lib/presets.ts EbikeId)."""
    dials = (inputs or {}).get("dials")
    return isinstance(dials, dict) and (dials.get("assist") is True or dials.get("bike") == "ebike")


def _route_summary(row) -> dict:
    return {
        "id": row.pk,
        "name": row.name,
        "source": row.source,
        # A fixed route (the owner, 2026-11-10): its line, never planned again.
        "fixed": row.fixed,
        "distance_m": row.distance_m,
        "preset": (row.inputs or {}).get("preset", ""),
        "ebike": _on_ebike(row.inputs),
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
        # v0.7.0 closures (core.saved_route_alerts): the closures in force along the line, as
        # last checked; [] where none.
        "closure_alerts": list(row.closure_alerts or []),
        "tags": list(row.tags or []),
        "archived_at": row.archived_at.isoformat() if row.archived_at else None,
        "opened_at": row.opened_at.isoformat() if row.opened_at else None,
        "replaced_by": row.replaced_by_id,
        # The row's sketch, climb, quiet share, street names, start and end (core.route_sketch);
        # null before they are made.
        "figures": row.figures,
    }


def _line_ends():
    """A line's first and last vertex as the database reads them from it, so the line itself (a
    megabyte, for a long file) is never sent here."""
    from django.db.models.fields.json import KeyTransform

    return KeyTransform(0, "line"), KeyTransform(-1, "line")


def _keep_figures(row, figures: dict) -> None:
    """Keeps a listed saved route's figures. An update, not a save: the route's own updated_at
    stays as the rider left it. Only while the figures are as read, so a version saved meanwhile
    keeps its own."""
    was = {"figures__isnull": True} if row.figures is None else {"figures": row.figures}
    type(row).objects.filter(pk=row.pk, **was).update(figures=figures)
    row.figures = figures


def _route_full(row) -> dict:
    return {
        **_route_summary(row),
        "line": row.line,
        "inputs": row.inputs,
        "answer": row.answer,
        "gpx": row.gpx,
    }


def _saved_route(request, route_id: int):
    from .models import SavedRoute

    # Another account's route is "not found", never "forbidden": no route is shared.
    return SavedRoute.objects.filter(user=request.user, pk=route_id).first()


@api.get("/me/routes", summary="The signed-in rider's saved routes, last opened or made first")
@decorate_view(
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.ME),
    errors_as_json,
)
def saved_routes_list(request):
    from django.db.models.functions import Coalesce
    from django.middleware.csrf import get_token

    from . import route_sketch
    from .models import SavedRoute

    get_token(request)
    # The one last opened or made first (the owner, 2026-11-09: "make routes go in descending
    # order from when they were last created or opened"); an open is never before its making.
    rows = SavedRoute.objects.filter(user=request.user).order_by(
        Coalesce("opened_at", "created_at").desc(), "-pk"
    )
    listed = list(rows.defer("line", "answer", "gpx"))
    # A route saved before its figures were kept gets them now, once, its line and answer read this
    # one time (core.route_sketch). One that lacks only its streets and ends has them added from
    # its answer and its line's first and last vertex, which the database takes from the line.
    unmade = {r.pk: r for r in listed if not route_sketch.made(r.figures)}
    whole = [pk for pk, r in unmade.items() if r.figures is None]
    # A few at a time (a full account's first read after the figures came is 200 lines).
    for full in SavedRoute.objects.filter(pk__in=whole).only("pk", "line", "answer").iterator(20):
        _keep_figures(unmade[full.pk], route_sketch.figures(full.line, full.answer))
    if len(whole) < len(unmade):
        partly = SavedRoute.objects.filter(pk__in=unmade.keys() - whole)
        for pk, *found in partly.values_list("pk", "answer", *_line_ends()).iterator(20):
            _keep_figures(unmade[pk], route_sketch.added(unmade[pk].figures, *found))
    return _private(
        JsonResponse(
            {
                # The summary reads none of the heavy fields; a route's GPX alone may be 4 MB.
                "routes": [_route_summary(r) for r in listed],
                "max": SavedRoute.MAX_PER_ACCOUNT,
            }
        )
    )


@api.post("/me/routes", summary="Save a route: its exact line, the plan's inputs and a name")
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def saved_routes_add(request):
    return _add_saved_route(request)


def _add_saved_route(request, versions: bool = True, prune: bool = True):
    """POST /api/me/routes, and the site's MCP connector's save with `versions` False (it only
    adds; core.connector). `prune` False (a connector grant not allowed to organize My routes,
    whose rider was told it deletes nothing): a full account is refused, the archive untouched."""
    from django.db import transaction

    from . import accounts
    from .models import SavedRoute, User

    body, refusal = _json_body(request, accounts.ROUTE_MAX_BYTES)
    if refusal is not None:
        return refusal
    if not isinstance(body, dict):
        return _stress_error(400, "Send the route as an object.")
    name = body.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > accounts.NAME_MAX:
        return _stress_error(
            400, f"Give the route a name of up to {accounts.NAME_MAX} characters.", field="name"
        )
    source = body.get("source", SavedRoute.Source.PLAN)
    if source not in SavedRoute.Source.values:
        return _stress_error(400, "Not a kind of route this planner saves.", field="source")
    line = body.get("line")
    problem = accounts.line_problem(line)
    if problem:
        return _stress_error(400, problem, field="line")
    distance = body.get("distance_m")
    if not accounts._finite(distance) or distance <= 0:
        return _stress_error(400, "The route's distance is missing.", field="distance_m")
    inputs = body.get("inputs", {})
    problem = accounts.inputs_problem(inputs)
    if problem:
        return _stress_error(400, problem, field="inputs")
    # An opened file keeps the route shown for it too (v0.9.0, "share the exact route"), so it
    # reopens as that line, followed by the rules or exactly (`follows_exactly`).
    answer = body.get("answer")
    if answer is not None and not isinstance(answer, dict):
        return _stress_error(400, "Send the route's answer as an object.", field="answer")
    if answer is not None:
        answer, problem = _clean_answer(answer)
        if problem:
            return _stress_error(400, problem, field="answer")
    gpx = body.get("gpx", "") or ""
    if not isinstance(gpx, str) or (gpx and source != SavedRoute.Source.GPX):
        return _stress_error(400, "Only an opened GPX file keeps its text.", field="gpx")
    tags, problem = accounts.clean_tags(body.get("tags", []))
    if problem:
        return _stress_error(400, problem, field="tags")
    # A fixed route (the owner, 2026-11-10): kept as its line, never planned again. Left out:
    # by its via points (our default).
    fixed = body.get("fixed", False)
    if not isinstance(fixed, bool):
        return _stress_error(400, "Say fixed as true or false.", field="fixed")
    # The route this one replaces (the MCP connector's save_route, on the rider's word): archived
    # once this one is saved, and pointing at it.
    replaces = body.get("replaces")
    if replaces is not None and (not isinstance(replaces, int) or isinstance(replaces, bool)):
        return _stress_error(400, "Not a saved route.", field="replaces")
    # The route the rider agreed to delete to make room (the app's answer to a full account's
    # proposal); only the site's own pages send it, never the MCP connector.
    make_room = body.get("make_room")
    if make_room is not None and (
        not versions or not isinstance(make_room, int) or isinstance(make_room, bool)
    ):
        return _stress_error(400, "Not a saved route.", field="make_room")
    # Add GPX in Load route: a full account refuses the save, as the connector's `prune` False
    # does, so files added together never delete an archived route.
    keep_archived = body.get("keep_archived", False)
    if not isinstance(keep_archived, bool):
        return _stress_error(400, "Say keep_archived as true or false.", field="keep_archived")
    prune = prune and not keep_archived
    # The assistant's draft this saves (Save in Load route, or at the end of a ride on it): no
    # longer listed as a draft once saved. Only the site's own pages send it.
    from_draft = body.get("from_draft")
    if from_draft is not None and (
        not versions or not isinstance(from_draft, str) or not _shared_id_ok(from_draft)
    ):
        return _stress_error(400, "Not one of your drafts.", field="from_draft")
    if from_draft is not None and isinstance(inputs.get("hash"), str):
        # A Group or Mass Ride draft's link carries its ride's key: My routes keeps the plan, never
        # the key, so each ride opened from it is new (as the connector's own save_route does).
        inputs = {**inputs, "hash": _without_ride_marks(inputs["hash"])}
    version_of = body.get("version_of")
    if version_of is not None and not versions:
        return _stress_error(400, "An assistant only adds routes.", field="version_of")
    if version_of is not None:
        # Saved again: a new latest version of that route, not another route (so not counted
        # toward the account's cap).
        if not isinstance(version_of, int) or isinstance(version_of, bool):
            return _stress_error(400, "Not a saved route.", field="version_of")
        if replaces is not None:
            return _stress_error(400, "A new version replaces nothing.", field="replaces")
        content = {
            "source": source,
            "line": line,
            "distance_m": float(distance),
            "inputs": inputs,
            "answer": answer,
            "gpx": gpx,
            # Left out (an older page): the route stays as it was, fixed or by its via points.
            "fixed": fixed if "fixed" in body else None,
        }
        return _save_version(
            request, version_of, name.strip(), content, tags if "tags" in body else None
        )
    with transaction.atomic():
        # Taken in turn per account, so two saves at once cannot both pass the cap.
        User.objects.select_for_update().filter(pk=request.user.pk).first()
        old = None
        if replaces is not None:
            old = _locked_route(request, replaces)
            if old is None:
                return _stress_error(
                    404, "The route it replaces is not in your account.", code="not_found"
                )
        mine = SavedRoute.objects.filter(user=request.user)
        if mine.count() >= SavedRoute.MAX_PER_ACCOUNT:
            # Room is made from the archive, the longest archived first (the owner, 2026-11-07).
            oldest = (
                mine.filter(archived_at__isnull=False)
                .exclude(pk=replaces)
                .order_by("archived_at", "pk")
                .select_for_update()
                .first()
                if prune
                else None
            )
            if oldest is None and make_room is not None:
                # The one the rider agreed to delete.
                oldest = mine.exclude(pk=replaces).filter(pk=make_room).select_for_update().first()
            if oldest is None:
                return _full_account(mine.exclude(pk=replaces))
            made_room = {"id": oldest.pk, "name": oldest.name}
            oldest.delete()
        else:
            made_room = None
        row = SavedRoute.objects.create(
            user=request.user,
            name=name.strip(),
            source=source,
            line=line,
            distance_m=float(distance),
            inputs=inputs,
            answer=answer,
            gpx=gpx,
            fixed=fixed,
            tags=tags,
        )
        if old is not None:
            from django.utils import timezone

            old.archived_at = old.archived_at or timezone.now()
            old.replaced_by = row
            old.save(update_fields=["archived_at", "replaced_by", "updated_at"])
        if from_draft is not None:
            _draft_saved(request.user, from_draft)
    from . import saved_route_alerts

    saved_route_alerts.check(row)
    out = _route_summary(row)
    if made_room:
        out["made_room"] = made_room  # the route deleted for it, for the app to say
    return _private(JsonResponse(out, status=201))


def _without_ride_marks(fragment: str) -> str:
    """The plan's link fragment without a ride's key, mark or leader (`k=`, `ride=`, `lead=`;
    mcp/routemaker_mcp.py without_ride_marks)."""
    lead = "#" if fragment.startswith("#") else ""
    marks = ("k=", "ride=", "lead=")
    return lead + "&".join(
        p for p in fragment.lstrip("#").split("&") if p and not p.startswith(marks)
    )


def _shared_id_ok(route_id: str) -> bool:
    from . import shared_routes

    return shared_routes.id_ok(route_id)


def _draft_saved(user, route_id: str) -> None:
    """The draft whose link is `route_id`, the rider's own, was saved: no longer listed."""
    from .connector import mark_saved
    from .models import SharedRoute

    link = (
        SharedRoute.objects.filter(pk=route_id, owner=user, connector_draft__isnull=False)
        .select_related("connector_draft")
        .first()
    )
    if link is not None:
        mark_saved(link.connector_draft)


def _full_account(rows):
    """409 for a save past the cap with nothing archived, proposing the route longest unopened
    (from its creation where never opened) for the rider to delete (the owner, 2026-11-07)."""
    from django.db.models.functions import Coalesce

    from .models import SavedRoute

    body: dict = {
        "error": f"You have {SavedRoute.MAX_PER_ACCOUNT} saved routes, the most an account keeps."
        " Archive or delete one in Load route to save this one.",
        "code": "full",
    }
    stale = (
        rows.annotate(last=Coalesce("opened_at", "created_at"))
        .order_by("last", "pk")
        .only("pk", "name", "opened_at", "created_at")
        .first()
    )
    if stale is not None:
        body["propose"] = {
            "id": stale.pk,
            "name": stale.name,
            "opened_at": stale.opened_at.isoformat() if stale.opened_at else None,
            "created_at": stale.created_at.isoformat(),
        }
    return _private(JsonResponse(body, status=409))


# The rider's Garmin connection (core.garmin_views; the owner, 2026-10-23): Settings shows it and
# disconnects it. Connecting is a page visit (/auth/garmin/start), since Garmin's consent is a page.


def _garmin_out(user) -> dict:
    from . import garmin
    from .models import GarminLink

    link = GarminLink.objects.filter(user=user).first()
    return {
        "available": garmin.offered(),
        "connected": link is not None,
        "connected_at": link.created_at.isoformat() if link else None,
        "last_used_at": link.last_used_at.isoformat() if link and link.last_used_at else None,
    }


@api.get("/me/garmin", summary="Whether the rider's Garmin account is connected")
@decorate_view(
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.ME),
    errors_as_json,
)
def garmin_read(request):
    return _private(JsonResponse(_garmin_out(request.user)))


@api.post("/me/garmin/delete", summary="Disconnect the rider's Garmin account")
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def garmin_delete(request):
    from .garmin_views import disconnect

    disconnect(request.user)
    return _private(JsonResponse(_garmin_out(request.user)))


# Garmin's own per-rider cap is 200 calls a day; a send is one or two.
GARMIN_COURSE_MAX_BYTES = 2 * 1024 * 1024


@api.post("/me/garmin/courses", summary="Send the route shown to the rider's Garmin as a course")
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def garmin_course_send(request):
    """Body: {"name", "preset", "line": [[lon, lat, ele], ...], "saved_route": id or null}.
    200 {"sent": "added" | "updated"}; 409 {"error", "code": "not_connected"} when there is no
    live connection (Settings offers Connect again); 502 {"error"} when Garmin refused or could
    not be reached (the app then hands the file on); 400 for a line no course can be made from."""
    from . import garmin, garmin_courses

    body, error = _json_body(request, GARMIN_COURSE_MAX_BYTES)
    if error is not None:
        return error
    if not isinstance(body, dict):
        return _stress_error(400, "Send an object.")
    saved = body.get("saved_route")
    if saved is not None and (not isinstance(saved, int) or isinstance(saved, bool)):
        return _stress_error(400, "saved_route is a route's id, or null.", field="saved_route")
    try:
        course = garmin_courses.build(
            str(body.get("name") or ""), str(body.get("preset") or ""), body.get("line")
        )
    except garmin_courses.BadLine as bad:
        return _stress_error(400, str(bad), field="line")
    try:
        sent, _course_id = garmin_courses.send(request.user, course, saved)
    except garmin.NotConnected as ended:
        return _stress_error(409, str(ended), code="not_connected")
    except garmin.GarminError as failed:
        return _stress_error(502, str(failed))
    return _private(JsonResponse({"sent": sent}))


# The rider's Wahoo connection (core.wahoo_views; the owner, 2026-10-23), as Garmin's above.


def _wahoo_out(user) -> dict:
    from . import wahoo
    from .models import WahooLink

    link = WahooLink.objects.filter(user=user).first()
    return {
        "available": wahoo.offered(),
        "connected": link is not None,
        "connected_at": link.created_at.isoformat() if link else None,
        "last_used_at": link.last_used_at.isoformat() if link and link.last_used_at else None,
    }


@api.get("/me/wahoo", summary="Whether the rider's Wahoo account is connected")
@decorate_view(
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.ME),
    errors_as_json,
)
def wahoo_read(request):
    return _private(JsonResponse(_wahoo_out(request.user)))


@api.post("/me/wahoo/delete", summary="Disconnect the rider's Wahoo account")
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def wahoo_delete(request):
    from .wahoo_views import disconnect

    disconnect(request.user)
    return _private(JsonResponse(_wahoo_out(request.user)))


# The FIT file as base64 (at most 2 MB, core.wahoo_routes.MAX_FIT_BYTES) and the line beside it;
# the account's paths take bodies up to 5 MB (Caddyfile @routes_body, the beta's nginx).
WAHOO_ROUTE_MAX_BYTES = 4 * 1024 * 1024


@api.post("/me/wahoo/routes", summary="Send the route shown to the rider's Wahoo app")
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def wahoo_route_send(request):
    """Body: {"name", "line": [[lon, lat, ele], ...], "fit": base64, "saved_route": id or null}.
    200 {"sent": "added" | "updated"}; 409 {"error", "code": "not_connected"} when there is no
    live connection; 502 {"error"} when Wahoo refused or could not be reached; 400 for a line or
    file no route can be made from. In each failure the app hands the file on instead."""
    from . import wahoo, wahoo_routes

    body, error = _json_body(request, WAHOO_ROUTE_MAX_BYTES)
    if error is not None:
        return error
    if not isinstance(body, dict):
        return _stress_error(400, "Send an object.")
    saved = body.get("saved_route")
    if saved is not None and (not isinstance(saved, int) or isinstance(saved, bool)):
        return _stress_error(400, "saved_route is a route's id, or null.", field="saved_route")
    try:
        form = wahoo_routes.build(str(body.get("name") or ""), body.get("line"), body.get("fit"))
    except wahoo_routes.BadLine as bad:
        return _stress_error(400, str(bad), field="line")
    try:
        sent, _route_id = wahoo_routes.send(request.user, form, saved)
    except wahoo.NotConnected as ended:
        return _stress_error(409, str(ended), code="not_connected")
    except wahoo.WahooError as failed:
        return _stress_error(502, str(failed))
    return _private(JsonResponse({"sent": sent}))


# Assistant apps the rider connected through the site's own MCP connector (core.connector; the
# owner, 2026-10-19: "Sure, add that in"): listed in Settings, each with Disconnect, which ends
# that app's access at once.


def _connected_app_out(grant) -> dict:
    return {
        "id": grant.pk,
        "name": grant.client.name or "An assistant app",
        "created_at": grant.created_at.isoformat(),
        "last_used_at": grant.last_used_at.isoformat() if grant.last_used_at else None,
    }


def _connected_apps(user) -> list[dict]:
    from .models import ConnectorGrant

    rows = (
        ConnectorGrant.objects.select_related("client")
        .filter(user=user, refresh_digest__isnull=False)
        .order_by("-created_at")
    )
    return [_connected_app_out(g) for g in rows]


@api.get("/me/connected-apps", summary="Assistant apps connected to the rider's account")
@decorate_view(
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.ME),
    errors_as_json,
)
def connected_apps_read(request):
    return _private(JsonResponse({"apps": _connected_apps(request.user)}))


@api.post("/me/connected-apps/{grant_id}/delete", summary="Disconnect one assistant app")
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def connected_app_delete(request, grant_id: int):
    from .models import ConnectorGrant

    # The app's drafts, their links and GPX links go with its grant (ConnectorDraft.grant).
    ConnectorGrant.objects.filter(user=request.user, pk=grant_id).delete()
    return _private(JsonResponse({"apps": _connected_apps(request.user)}))


# Saved-route versions (core.models.SavedRouteVersion): a save naming `version_of` replaces that
# route's line and inputs, keeping what it was as a version; restoring a version does the same
# with the version's. The owner's own: another account's route is "not found", as above.
VERSION_FIELDS = ("source", "line", "distance_m", "inputs", "answer", "gpx", "fixed")


def _content_saved_at(row):
    """When the route's latest version was saved: when the one before it was replaced, or when
    the route was first saved."""
    last = row.versions.order_by("-replaced_at", "-pk").values_list("replaced_at", flat=True)
    return last.first() or row.created_at


def _version_size(fields: dict) -> int:
    """A version's bytes: its line, inputs and answer as JSON, and the file text it keeps."""
    held = (fields["line"], fields["inputs"], fields["answer"])
    return len(json.dumps(held, separators=(",", ":"))) + len(fields["gpx"].encode())


def _version_gpx(version) -> str:
    """A version's file text: its own, or (kept once) that of the first version after it that
    keeps one, else the route's."""
    if not version.gpx_same_as_next:
        return version.gpx
    later = (
        version.route.versions.filter(gpx_same_as_next=False, replaced_at__gt=version.replaced_at)
        .order_by("replaced_at", "pk")
        .values_list("gpx", flat=True)
        .first()
    )
    return version.route.gpx if later is None else later


def _replace_content(row, content: dict) -> None:
    """Keep the route as it is as a version, then make `content` the latest. Called in a
    transaction with the route's row locked."""
    from django.utils import timezone

    from .models import SavedRouteVersion, User

    # Taken in turn per account, so the account's byte cap is counted one save at a time.
    User.objects.select_for_update().filter(pk=row.user_id).first()
    kept = {f: getattr(row, f) for f in VERSION_FIELDS}
    # The same file as the content replacing it: kept once, by the newer one.
    same_file = bool(kept["gpx"]) and kept["gpx"] == content["gpx"]
    if same_file:
        kept["gpx"] = ""
    SavedRouteVersion.objects.create(
        route=row,
        saved_at=_content_saved_at(row),
        replaced_at=timezone.now(),
        gpx_same_as_next=same_file,
        size_bytes=_version_size(kept),
        **kept,
    )
    for f, value in content.items():
        setattr(row, f, value)
    row.save()
    # Past the caps the oldest go: per route, then across the account. Taking the oldest first
    # never strands a version that keeps its file in a later one.
    stale = list(
        row.versions.order_by("-replaced_at", "-pk").values_list("pk", flat=True)[
            SavedRouteVersion.MAX_PER_ROUTE :
        ]
    )
    SavedRouteVersion.objects.filter(pk__in=stale).delete()
    everything = SavedRouteVersion.objects.filter(route__user_id=row.user_id)
    total = sum(everything.values_list("size_bytes", flat=True))
    if total > SavedRouteVersion.MAX_BYTES_PER_ACCOUNT:
        from django.db.models import F

        drop = []
        # Archived routes' versions first, the longest archived first (the owner, 2026-11-07:
        # "Archived routes are deleted first, longest time in archive first"); then the oldest.
        order = (F("route__archived_at").asc(nulls_last=True), "replaced_at", "pk")
        for pk, size in everything.order_by(*order).values_list("pk", "size_bytes"):
            if total <= SavedRouteVersion.MAX_BYTES_PER_ACCOUNT:
                break
            drop.append(pk)
            total -= size
        SavedRouteVersion.objects.filter(pk__in=drop).delete()


def _same_content(row, content: dict) -> bool:
    # The answer is the planner's words about the same line and inputs; it does not decide.
    return all(getattr(row, f) == content[f] for f in VERSION_FIELDS if f != "answer")


def _locked_route(request, route_id: int):
    from .models import SavedRoute

    return SavedRoute.objects.select_for_update().filter(user=request.user, pk=route_id).first()


def _save_version(request, route_id: int, name: str, content: dict, tags=None):
    """Saved again. `tags` given (a cleaned list) replaces the route's; None keeps them."""
    from django.db import transaction

    with transaction.atomic():
        row = _locked_route(request, route_id)
        if row is None:
            return _stress_error(404, "That saved route is not in your account.", code="not_found")
        if content.get("fixed") is None:
            content = {**content, "fixed": row.fixed}
        changed = not _same_content(row, content)
        if changed:
            _replace_content(row, content)
        fields = []
        if row.name != name:
            row.name = name
            fields.append("name")
        if tags is not None and tags != row.tags:
            row.tags = tags
            fields.append("tags")
        if fields:
            row.save(update_fields=[*fields, "updated_at"])
    if changed:
        from . import saved_route_alerts

        saved_route_alerts.check(row)  # a new line: its closures and box again
    return _private(JsonResponse({**_route_summary(row), "versioned": changed}))


@api.get("/me/routes/{route_id}/versions", summary="A saved route's versions, newest first")
@decorate_view(
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.ME),
    errors_as_json,
)
def saved_route_versions(request, route_id: int):
    from . import accounts
    from .models import SavedRouteVersion

    row = _saved_route(request, route_id)
    if row is None:
        return _stress_error(404, "That saved route is not in your account.", code="not_found")
    kept = list(
        row.versions.order_by("-replaced_at", "-pk").values(
            "id", "saved_at", "distance_m", "source", "inputs", "fixed"
        )
    )
    latest = {
        "id": None,
        "saved_at": _content_saved_at(row),
        "distance_m": row.distance_m,
        "source": row.source,
        "inputs": row.inputs,
        "fixed": row.fixed,
    }
    entries = [latest, *kept]
    out = []
    for i, entry in enumerate(entries):
        if i + 1 < len(entries):
            change = accounts.change_phrase(entries[i + 1], entry)
        else:
            # The oldest kept: the first save, unless older versions went past the cap.
            change = "First saved" if entry["saved_at"] == row.created_at else ""
        out.append(
            {
                "id": entry["id"],
                "saved_at": entry["saved_at"].isoformat(),
                "distance_m": entry["distance_m"],
                "source": entry["source"],
                "fixed": entry["fixed"],
                "change": change,
            }
        )
    return _private(JsonResponse({"versions": out, "max": SavedRouteVersion.MAX_PER_ROUTE}))


@api.post(
    "/me/routes/{route_id}/versions/{version_id}/restore",
    summary="Make an earlier version of a saved route its latest again",
)
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def saved_route_restore(request, route_id: int, version_id: int):
    from django.db import transaction

    with transaction.atomic():
        row = _locked_route(request, route_id)
        version = row.versions.filter(pk=version_id).first() if row is not None else None
        if version is None:
            return _stress_error(404, "That version is not in your account.", code="not_found")
        content = {f: getattr(version, f) for f in VERSION_FIELDS}
        content["gpx"] = _version_gpx(version)
        # Restoring makes a new latest version: the one it replaces stays in the list.
        changed = not _same_content(row, content)
        if changed:
            _replace_content(row, content)
    if changed:
        from . import saved_route_alerts

        saved_route_alerts.check(row)  # a new line: its closures and box again
    return _private(JsonResponse(_route_full(row)))


@api.get("/me/routes/{route_id}", summary="One saved route, with its line, inputs and answer")
@decorate_view(
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.ME),
    errors_as_json,
)
def saved_route_read(request, route_id: int):
    from django.utils import timezone

    from .models import SavedRoute

    row = _saved_route(request, route_id)
    if row is None:
        return _stress_error(404, "That saved route is not in your account.", code="not_found")
    # Opened: when the rider last used it, for a full account's proposal (updated_at unchanged).
    row.opened_at = timezone.now()
    SavedRoute.objects.filter(pk=row.pk).update(opened_at=row.opened_at)
    return _private(JsonResponse(_route_full(row)))


@api.patch("/me/routes/{route_id}", summary="Rename, tag, archive or restore a saved route")
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def saved_route_rename(request, route_id: int):
    return _change_saved_route(request, route_id)


def _change_saved_route(request, route_id: int):
    """PATCH /api/me/routes/{id}, and the site's MCP connector's organize_route (core.connector).
    Body: any of {"name": text, "tags": [text, ...], "archived": true | false}; what is left
    out stays as it is. Restoring an archived route forgets what replaced it."""
    from django.db import transaction

    from . import accounts

    body, refusal = _json_body(request, MAX_BODY_BYTES)
    if refusal is not None:
        return refusal
    if not isinstance(body, dict) or not ({"name", "tags", "archived"} & body.keys()):
        return _stress_error(400, "Send a name, tags or archived.")
    name = body.get("name")
    if "name" in body and (
        not isinstance(name, str) or not name.strip() or len(name.strip()) > accounts.NAME_MAX
    ):
        return _stress_error(
            400, f"Give the route a name of up to {accounts.NAME_MAX} characters.", field="name"
        )
    tags = None
    if "tags" in body:
        tags, problem = accounts.clean_tags(body["tags"])
        if problem:
            return _stress_error(400, problem, field="tags")
    archived = body.get("archived")
    if "archived" in body and not isinstance(archived, bool):
        return _stress_error(400, "archived is true or false.", field="archived")
    with transaction.atomic():
        # Locked, so a save making room cannot delete it under this change.
        row = _locked_route(request, route_id)
        if row is None:
            return _stress_error(404, "That saved route is not in your account.", code="not_found")
        _apply_change(row, body, name, tags, archived)
    return _private(JsonResponse(_route_summary(row)))


def _apply_change(row, body: dict, name, tags, archived) -> None:
    from django.utils import timezone

    fields = []
    if "name" in body:
        row.name = name.strip()
        fields.append("name")
    if tags is not None:
        row.tags = tags
        fields.append("tags")
    if archived is True and row.archived_at is None:
        row.archived_at = timezone.now()
        fields.append("archived_at")
    elif archived is False and row.archived_at is not None:
        row.archived_at = None
        row.replaced_by = None
        fields += ["archived_at", "replaced_by"]
    if fields:
        row.save(update_fields=[*fields, "updated_at"])


@api.delete("/me/routes/{route_id}", summary="Delete a saved route")
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def saved_route_delete(request, route_id: int):
    row = _saved_route(request, route_id)
    if row is None:
        return _stress_error(404, "That saved route is not in your account.", code="not_found")
    row.delete()
    return _private(JsonResponse({"deleted": route_id}))


# Shared routes (v0.7.0, "share the identical route"; core.shared_routes, core.models.SharedRoute):
# the Share button keeps the exact line under a 128-bit id the page made, and the link it shares
# opens that line unchanged. Signed out or in; nothing of the sharer is kept. Kept a year after
# it was last opened (or permanently, or until a date, as the sharer chose); the expired go at
# every share and open.


# The longest single string a kept answer may hold: the planner's own words (a turn, a notice,
# an attribution) are a sentence or two; nothing it writes comes near this.
ANSWER_STRING_MAX = 2000


def _longest_string(value) -> int:
    if isinstance(value, str):
        return len(value)
    if isinstance(value, dict):
        return max((max(len(k), _longest_string(v)) for k, v in value.items()), default=0)
    if isinstance(value, list):
        return max((_longest_string(v) for v in value), default=0)
    return 0


def _clean_answer(answer) -> tuple[dict | None, str | None]:
    """A kept route's answer as the planner's own (`RouteOut`), or (None, why not). A saved or
    shared answer is served back as planner output, so it is read through the same schema the
    planner answers with: keys it does not name are dropped, a malformed one is refused, and no
    string in it is longer than `ANSWER_STRING_MAX`."""
    import pydantic

    try:
        model = RouteOut.model_validate(answer)
    except pydantic.ValidationError:
        return None, "The route's answer is not one this planner gives."
    out = model.model_dump(mode="json", by_alias=True)
    if _longest_string(out) > ANSWER_STRING_MAX:
        return None, "The route's answer holds text longer than this planner writes."
    return out, None


def _shared_out(row) -> dict:
    return {
        "id": row.pk,
        "name": row.name,
        "source": row.source,
        "distance_m": row.distance_m,
        "line": row.line,
        "inputs": row.inputs,
        "answer": row.answer,
        "gpx": row.gpx,
        "created_at": row.created_at.isoformat(),
        "keep": row.keep,
        "delete_after": row.delete_after.isoformat() if row.delete_after else None,
    }


def _draft_until(row) -> str | None:
    """An assistant's draft: when it goes (core.models.ConnectorDraft.KEPT), so the app can offer
    its owner Save, as Load route does, at the end of a ride on it."""
    from .models import ConnectorDraft

    if row.connector_draft_id is None:
        return None
    return (row.created_at + ConnectorDraft.KEPT).isoformat()


def _purge_shared(now) -> None:
    from . import shared_routes

    shared_routes.prune(now)


@api.post("/shared-routes", summary="Keep a shared route's exact line under the link's id")
@decorate_view(
    same_site_only,
    ratelimit.rate_limited(ratelimit.SHARED_ROUTE_WRITES),
    errors_as_json,
)
def shared_route_add(request):
    return _add_shared_route(request)


def _add_shared_route(request, max_bytes: int | None = None):
    """POST /api/shared-routes, and the site's MCP connector's link to a very long trip, which may
    be as large as a saved route (`max_bytes`; core.connector)."""
    from django.db import IntegrityError, transaction
    from django.utils import timezone

    from . import shared_routes
    from .models import SharedRoute

    body, refusal = _json_body(request, max_bytes or shared_routes.MAX_BYTES)
    if refusal is not None:
        return refusal
    problem = shared_routes.body_problem(body)
    if problem:
        return _stress_error(400, problem[0], field=problem[1])
    answer = body.get("answer")
    if answer is not None:
        answer, problem = _clean_answer(answer)
        if problem:
            return _stress_error(400, problem, field="answer")
    now = timezone.now()
    _purge_shared(now)
    keep = body.get("keep", "year")
    owner = request.user if signed_in(request) else None
    problem = shared_routes.quota_problem(owner, keep, now)
    if problem:
        return _stress_error(problem[0], problem[1], field=problem[2])
    delete_after = (
        shared_routes.delete_after_of(body.get("delete_after"), timezone.localdate(now))
        if keep == "until"
        else None
    )
    from . import share_preview

    if shared_routes.gone(body["id"]):
        # A link kept before and gone: its id is never another route's.
        return _stress_error(409, "That link's route is already kept.", code="taken")
    try:
        with transaction.atomic():
            row = SharedRoute(
                id=body["id"],
                name=(body.get("name") or "").strip() or shared_routes.DEFAULT_NAME,
                source=body.get("source", "plan"),
                line=body["line"],
                distance_m=float(body["distance_m"]),
                inputs=body.get("inputs", {}),
                answer=shared_routes.public_answer(answer) if answer is not None else None,
                gpx=body.get("gpx", "") or "",
                created_at=now,
                last_opened_at=now,
                keep=keep,
                delete_after=delete_after,
                # Signed in, the owner, so only they can turn the link off (nothing else of them).
                owner=owner,
                # Missing (a page from before previews) is no image: it never said where Home is.
                preview_image=body.get("preview_image", False),
            )
            # Home's circle as it is now, kept where the route starts, ends or stops in it.
            share_preview.freeze_zone(row)
            row.save(force_insert=True)
    except IntegrityError:
        # Ids are 128 random bits: a taken one is a resend, never another rider's to replace.
        return _stress_error(409, "That link's route is already kept.", code="taken")
    # Its preview image drawn now by the worker, not on a chat app's first fetch.
    share_preview.draw_later(row)
    response = JsonResponse({"id": row.pk}, status=201)
    response["Cache-Control"] = "no-store"
    return response


@api.get("/shared-routes/{route_id}", summary="A shared route's exact line, as it was shared")
@decorate_view(
    same_site_only,
    ratelimit.rate_limited(ratelimit.SHARED_ROUTE_READS),
    errors_as_json,
)
def shared_route_read(request, route_id: str):
    from django.utils import timezone

    from . import shared_routes
    from .models import SharedRoute

    gone = _stress_error(
        404, "That shared route is no longer kept; its link plans it again.", code="not_found"
    )
    if not shared_routes.id_ok(route_id):
        return gone
    row = SharedRoute.objects.filter(pk=route_id).first()
    now = timezone.now()
    if row is None or shared_routes.expired(row, now):
        _purge_shared(now)
        return gone
    if row.revoked_at is not None:
        # Turned off by its owner: the page says so and plans nothing (core.shared_routes.REVOKED).
        response = _stress_error(410, shared_routes.REVOKED, code="revoked")
        response["Cache-Control"] = "no-store"
        return response
    # The owner's own draft (an assistant's): Save is offered them, and each open puts it on top
    # of Load route (the owner, 2026-11-09: "most recent on top").
    own_draft = (
        row.connector_draft_id is not None
        and request.user.is_authenticated
        and row.owner_id == request.user.pk
    )
    # A year's keeping counts from the last open; written at most once a day.
    if own_draft or row.last_opened_at < now - shared_routes.TOUCH_EVERY:
        SharedRoute.objects.filter(pk=row.pk).update(last_opened_at=now)
    out = _shared_out(row)
    if own_draft:
        out["draft_until"] = _draft_until(row)
    response = JsonResponse(out)
    response["Cache-Control"] = "no-store"
    return response


# A signed-in sharer's own shared links (My routes in Plan): listed, turned off, or swapped for a
# new link. Another account's link is "not found", as a saved route is.


def _owned_shared(request, route_id: str):
    from . import shared_routes
    from .models import SharedRoute

    if not shared_routes.id_ok(route_id):
        return None
    return SharedRoute.objects.filter(
        owner=request.user, pk=route_id, revoked_at__isnull=True
    ).first()


def _shared_summary(request, row) -> dict:
    from . import shared_routes

    return {
        "id": row.pk,
        "name": row.name,
        "source": row.source,
        "distance_m": row.distance_m,
        "created_at": row.created_at.isoformat(),
        "keep": row.keep,
        "delete_after": row.delete_after.isoformat() if row.delete_after else None,
        "link": shared_routes.link_of(row, f"{request.scheme}://{request.get_host()}"),
    }


SHARED_NOT_YOURS = "That shared link is not one of yours."


@api.get("/me/shared-routes", summary="The signed-in rider's shared links still working")
@decorate_view(
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.ME),
    errors_as_json,
)
def my_shared_routes(request):
    from django.middleware.csrf import get_token
    from django.utils import timezone

    from . import shared_routes
    from .models import SharedRoute

    get_token(request)
    now = timezone.now()
    # An assistant's drafts are listed in Load route instead (/me/drafts): one link a revision
    # here was the clutter the owner did not want (2026-11-09).
    rows = SharedRoute.objects.filter(
        owner=request.user, revoked_at__isnull=True, connector_draft__isnull=True
    ).order_by("-created_at", "pk")
    links = [
        _shared_summary(request, r)
        for r in rows.defer("line", "answer", "gpx", "preview_png")
        if not shared_routes.expired(r, now)
    ]
    return _private(JsonResponse({"links": links}))


@api.get("/me/drafts", summary="The routes an assistant app drafted for you and you have not saved")
@decorate_view(
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.ME),
    errors_as_json,
)
def my_drafts(request):
    """Listed in Load route beside the saved routes, each route's newest linked revision (the owner,
    2026-11-09: "They should be listed just like saved routes, just ones that disappear"), with
    when it goes. Opened by its link's id (GET /api/shared-routes/{id}); saved with POST
    /api/me/routes and `from_draft`."""
    from . import route_sketch
    from .connector import linked_revision, newest_drafts
    from .models import ConnectorDraft, SharedRoute

    first, last = _line_ends()
    newest = newest_drafts(ConnectorDraft.objects.filter(user=request.user))
    drafts = [row for row in map(linked_revision, newest) if row is not None]
    links = {
        link.connector_draft_id: link
        for link in SharedRoute.objects.filter(
            owner=request.user,
            revoked_at__isnull=True,
            connector_draft_id__in=[d.pk for d in drafts],
        )
        .order_by("created_at")
        .only(
            "pk", "name", "source", "distance_m", "inputs", "last_opened_at", "connector_draft_id"
        )
        .annotate(first=first, last=last)
    }
    out = []
    for draft in drafts:
        link = links.get(draft.pk)
        if link is None:  # its link was turned off: nothing to open
            continue
        out.append(
            {
                "id": link.pk,
                "name": link.name,
                "source": link.source,
                "distance_m": link.distance_m,
                "preset": (link.inputs or {}).get("preset", ""),
                "ebike": _on_ebike(link.inputs),
                "created_at": draft.created_at.isoformat(),
                # Its link's last open (written at most once a day), for the list's order.
                "opened_at": max(link.last_opened_at, draft.created_at).isoformat(),
                "expires_at": (draft.created_at + ConnectorDraft.KEPT).isoformat(),
                # As a saved route's figures.ends: Load route puts versions of a trip together.
                "ends": route_sketch.ends(link.first, link.last),
            }
        )
    return _private(JsonResponse({"drafts": out}))


@api.delete("/me/drafts/{route_id}", summary="Delete one of your assistant drafts")
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def my_draft_delete(request, route_id: str):
    """Delete from Load route (the owner, 2026-11-09: "also add delete"): the draft whose link
    this is, with every revision of its route and their links, at once. The assistant's chat
    then finds no draft, as after a week."""
    from .connector import delete_route_drafts
    from .models import SharedRoute

    link = (
        SharedRoute.objects.filter(pk=route_id, owner=request.user, connector_draft__isnull=False)
        .select_related("connector_draft")
        .first()
        if _shared_id_ok(route_id)
        else None
    )
    if link is None:
        return _stress_error(404, "That draft is not one of yours.", code="not_found")
    draft = link.connector_draft
    if trip_id := draft.data.get("trip"):
        # Or the trip it came from would take its place in the list.
        long_trips.cancel(request.user, trip_id)
    delete_route_drafts(draft)
    return _private(JsonResponse({"deleted": True}))


# Trips over the planner's limit, planned in the background (core.long_trips, which says what each
# answer holds): the account's own. Off unless LONG_TRIPS=1: then every one of these is a 404.


class LongPlanIn(RouteIn):
    """A route request for a very long trip: as POST /api/route's, however far apart its points
    (`long_trips.create` has the limit)."""

    span_limited: ClassVar[bool] = False


class LongTripIn(Schema):
    model_config = ConfigDict(extra="forbid")

    plan: LongPlanIn
    names: list[Annotated[str, Field(max_length=300)]] = Field(
        default_factory=list, max_length=2, description="The start's and the end's names."
    )
    places: str = Field(
        default="",
        max_length=16,
        description=(
            '"picked": the start and the end are places the rider typed or picked, their Home or a'
            ' Favorite, never their location. "start": only the start is, which is refused'
            " (`location_end`), as is anything else (`location_start`)."
        ),
    )
    day_mi: float = Field(
        default=long_ways.DAY_MI,
        ge=10,
        le=300,
        description="About how far a day, in miles: how far apart the towns on each way are.",
    )
    always_pick: StrictBool = Field(
        default=False, description="Wait for a pick though only one way is found."
    )
    reuse: StrictBool = Field(
        default=False,
        description="Answer the kept trip of the same places and settings, where there is one.",
    )
    test: StrictBool = Field(
        default=False, description="An assistant's trip that only checks the app: never listed."
    )


class NightIn(Schema):
    model_config = ConfigDict(extra="forbid")

    point: LonLat
    name: str = Field(default="", max_length=300)


class LongTripPickIn(Schema):
    model_config = ConfigDict(extra="forbid")

    way: StrictInt = Field(description="The way's `n`.")
    nights: list[NightIn] = Field(
        default_factory=list, description="Places to stop for the night, in order along the way."
    )


# Each refusal (`long_trips.Refused.code`): its status, and what the rider reads.
LONG_TRIP_REFUSALS = {
    "location_start": (
        400,
        "Pick a start from search or the map. Very long trips can't start from your location.",
    ),
    "location_end": (
        400,
        "Pick an end from search or the map. Very long trips can't end at your location.",
    ),
    "ride_type": (400, "This ride type can't plan over 124 mi (200 km) yet. Everyday can."),
    "two_points": (400, "Over 124 mi (200 km), use just a start and an end."),
    "not_long": (400, "This trip isn't over 124 mi (200 km). Plan it as usual."),
    "too_long": (400, "That's too far to plan, even as a very long trip."),
    "way": (400, "That isn't one of this trip's ways."),
    "nights": (400, f"Use at most {long_trips.NIGHTS_MAX} night stops."),
    "not_found": (404, "This trip is gone. Trips are kept 7 days."),
    "not_ready": (409, "This trip isn't ready for that."),
    "two_open": (429, "You have two long trips open. Cancel one first."),
    "too_many": (429, "Too many long trips started in the last hour. Try later."),
    "queue_full": (503, "Too many long trips are waiting. Try later."),
}


def _long_trip_refusal(refused: long_trips.Refused) -> JsonResponse:
    status, message = LONG_TRIP_REFUSALS[refused.code]
    body: dict = {"error": message, "code": refused.code}
    if refused.index is not None:
        body["index"] = refused.index
        body["error"] = (
            f"Night stop {refused.index + 1} is over 15 mi (24 km) from this way, or out of order."
        )
    response = _private(JsonResponse(body, status=status))
    if refused.retry_after_s:
        response["Retry-After"] = str(refused.retry_after_s)
    return response


def _long_trips_on(view):
    """Outside the sign-in: with LONG_TRIPS off, nothing is here."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not settings.LONG_TRIPS:
            return _stress_error(404, "Not found.", code="not_found")
        return view(request, *args, **kwargs)

    return wrapped


def _says_why(view):
    """Innermost: `long_trips.Refused` as its answer."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except long_trips.Refused as refused:
            return _long_trip_refusal(refused)

    return wrapped


LONG_TRIP_READ = (
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.ME),
    _long_trips_on,
    errors_as_json,
)
LONG_TRIP_WRITE = (
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    _long_trips_on,
    errors_as_json,
)


@api.post("/me/long-trips", summary="Start planning a trip over the planner's limit")
@decorate_view(json_body_only, *LONG_TRIP_WRITE)
@_says_why
def long_trip_start(request, body: LongTripIn):
    """201 {"id", "state"}; then GET the trip until its state says what is next."""
    plan = body.plan
    if plan.loop or plan.out_and_back or plan.follow or plan.straight_legs:
        raise long_trips.Refused("two_points")
    started = long_trips.create(
        request.user,
        plan.points,
        body.names,
        plan.preset,
        _bike_dials(plan),
        picked_start=body.places in ("picked", "start"),
        picked_end=body.places == "picked",
        language=plan.lang,
        day_mi=body.day_mi,
        always_pick=body.always_pick,
        reuse=body.reuse,
        test=body.test,
    )
    return _private(JsonResponse(started, status=201))


@api.get("/me/long-trips", summary="The signed-in rider's trips over the planner's limit")
@decorate_view(*LONG_TRIP_READ)
def long_trips_list(request):
    from django.middleware.csrf import get_token

    get_token(request)
    return _private(JsonResponse({"trips": long_trips.listed(request.user)}))


@api.get("/me/long-trips/{trip_id}", summary="One very long trip: where it stands, and its ways")
@decorate_view(*LONG_TRIP_READ)
@_says_why
def long_trip_read(request, trip_id: str):
    from django.middleware.csrf import get_token

    get_token(request)
    trip = long_trips.get(request.user, trip_id)
    if trip is None:
        raise long_trips.Refused("not_found")
    return _private(JsonResponse(trip))


@api.post("/me/long-trips/{trip_id}/pick", summary="Plan a very long trip by one of its ways")
@decorate_view(json_body_only, *LONG_TRIP_WRITE)
@_says_why
def long_trip_pick(request, trip_id: str, body: LongTripPickIn):
    nights = [{"point": night.point, "name": night.name} for night in body.nights]
    return _private(JsonResponse(long_trips.pick(request.user, trip_id, body.way, nights)))


@api.post("/me/long-trips/{trip_id}/retry", summary="Go on with a very long trip that stopped")
@decorate_view(*LONG_TRIP_WRITE)
@_says_why
def long_trip_retry(request, trip_id: str):
    return _private(JsonResponse(long_trips.retry(request.user, trip_id)))


@api.delete("/me/long-trips/{trip_id}", summary="Cancel a very long trip, and delete it")
@decorate_view(*LONG_TRIP_WRITE)
@_says_why
def long_trip_cancel(request, trip_id: str):
    if not long_trips.cancel(request.user, trip_id):
        raise long_trips.Refused("not_found")
    return _private(HttpResponse(status=204))


@api.get("/me/long-trips/{trip_id}/route", summary="A planned very long trip, to open or to save")
@decorate_view(*LONG_TRIP_READ)
@_says_why
def long_trip_route(request, trip_id: str):
    """As GET /api/me/routes/{id}, `fixed`; 409 `not_ready` until it is done."""
    return _private(JsonResponse(long_trips.route(request.user, trip_id)))


@api.post("/me/shared-routes/{route_id}/revoke", summary="Turn off one of your shared links")
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def my_shared_route_revoke(request, route_id: str):
    from django.utils import timezone

    from . import shared_routes

    row = _owned_shared(request, route_id)
    if row is None:
        return _stress_error(404, SHARED_NOT_YOURS, code="not_found")
    shared_routes.revoke(row, timezone.now())
    return _private(JsonResponse({"revoked": route_id}))


@api.post(
    "/me/shared-routes/{route_id}/regenerate",
    summary="A new link for one of your shared routes; the old link is turned off",
)
@decorate_view(
    ratelimit.user_rate_limited(ratelimit.ACCOUNT_WRITES),
    csrf_protected,
    signed_in_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    # A new link is a new shared route: counted with Share's.
    ratelimit.rate_limited(ratelimit.SHARED_ROUTE_WRITES),
    errors_as_json,
)
def my_shared_route_regenerate(request, route_id: str):
    from django.utils import timezone

    from . import share_preview, shared_routes

    now = timezone.now()
    row = _owned_shared(request, route_id)
    if row is None or shared_routes.expired(row, now):
        return _stress_error(404, SHARED_NOT_YOURS, code="not_found")
    fresh = shared_routes.regenerate(row, now)
    share_preview.draw_later(fresh)
    return _private(JsonResponse(_shared_summary(request, fresh), status=201))


# The closures a kept line runs along now (v0.7.0 plan, "GPX export as close to identical as
# possible, closure warning first", with its correction: mainly when a kept route is opened or
# ridden). Public, like planning; the line is only measured, never kept.
class AreaClosuresIn(CardIn):
    bbox: str = Field(
        max_length=120,
        description="The map's view: west,south,east,north in degrees, at most 0.4 by 0.3.",
    )
    permits: bool = Field(
        default=False,
        description=(
            "Also potential closures: DDOT's permits and planned work (Plan's Potential"
            " closures switch); off by default."
        ),
    )
    soon: bool = Field(
        default=False,
        description="Also closures that start later today or tomorrow, each marked `soon`.",
    )


class AreaClosuresOut(Schema):
    closures: list[ClosureOut]


# GET /api/closures/map?bbox=west,south,east,north (v0.12.0): the closures in force now in the
# map's view, drawn with no route as with one (core.workzones.area_rows). A GET of a map view,
# as a tile is: no point of the rider's is in it.
@api.get(
    "/closures/map",
    response={200: AreaClosuresOut, 400: ErrorOut, 429: ErrorOut, 500: ErrorOut},
    summary="The closures and construction in force now in a map view",
)
@decorate_view(ratelimit.rate_limited(ratelimit.CLOSURES_MAP), errors_as_json)
def closures_map(request, params: Query[AreaClosuresIn], response: HttpResponse):
    from . import workzones as work_zones

    response["Cache-Control"] = "no-store"
    try:
        box = work_zones.parse_area(params.bbox)
    except ValueError as error:
        return Status(400, {"error": str(error)})
    with lang.speaking(params.lang):
        rows = work_zones.area_rows(box, permits=params.permits, soon=params.soon)
    return Status(200, {"closures": rows})


class RatedJunctionsIn(Schema):
    bbox: str = Field(
        max_length=120,
        description="The map's view: west,south,east,north in degrees, at most 0.04 by 0.03.",
    )
    every: bool = Field(
        default=False,
        description="Every rated junction, the quiet ones too (the map's very closest zoom).",
    )


# A junction's control as the map's rows and the card name it (core.junction_raters.CONTROL_KEYS).
ControlKey = Literal["signal", "all_way_stop", "stop", "yield", "crosswalk", "none"]


class RatedMapJunctionOut(Schema):
    lon: float
    lat: float
    level: float = Field(description="Its hardest movement's level, 1 to 5: the dot's colour.")
    moves: list[RatedMoveOut] = Field(description="Every movement that can be made there.")
    control: ControlKey = Field(
        default="none",
        description="The signal or sign mapped there, strongest of its nodes, an all-way stop "
        "told apart where `mark_all_way_stops` stored one; 'none' where nothing is mapped.",
    )


class RatedJunctionsOut(Schema):
    junctions: list[RatedMapJunctionOut] = Field(description="The view's middle first.")
    cut: bool = Field(
        default=False,
        description="The box held more than the most answered: those furthest from its middle "
        "were left out.",
    )


# GET /api/junctions/rated?bbox=west,south,east,north: the junctions the raters rated 3 or
# more, and every signaled one or one stored as an all-way stop (`mark_all_way_stops`), in the
# map's view, for its dots at the closest zooms (the owner, 2026-11-20: "They should only show
# at intersections at the closest zoom or on a planned route"; 2026-12-11: "Rated 3+ plus
# signals, all-way stops"). A GET of a
# map view, as a tile is: no point of the rider's is in it. The ratings change only at a
# load, so the answer may be kept a while.
@api.get(
    "/junctions/rated",
    response={200: RatedJunctionsOut, 400: ErrorOut, 429: ErrorOut, 500: ErrorOut},
    summary="The rated junctions (LTS 3+, signaled or all-way stops, or every one) in a "
    "zoomed-in map view",
)
@decorate_view(ratelimit.rate_limited(ratelimit.JUNCTIONS_RATED), errors_as_json)
def junctions_rated(request, params: Query[RatedJunctionsIn], response: HttpResponse):
    from . import junction_raters

    try:
        box = junction_raters.parse_box(params.bbox)
    except ValueError as error:
        return Status(400, {"error": str(error)})
    response["Cache-Control"] = "public, max-age=300"
    return Status(200, junction_raters.in_box(box, every=params.every))


class JunctionFactsIn(CardIn):
    lon: Coordinate
    lat: Coordinate

    @model_validator(mode="after")
    def point_inside(self):
        _check_inside(self.lat, self.lon)
        return self


class JunctionRoadOut(Schema):
    name: str = Field(
        description="The road's name, or 'Unnamed Trail', 'Unnamed Path' or 'Unnamed Road'."
    )
    level: str = Field(description="Its riding level in words: 'LTS 3'.")
    step: float = Field(description="Its riding level, 1 to 5 in half steps.")
    path: bool = Field(description="A path or trail: no traffic to rate, so no facts.")
    arms: list[float] = Field(
        default_factory=list,
        description="The directions it leaves the junction by, degrees from north (the drawing).",
    )
    no_entry: list[float] = Field(
        default_factory=list,
        description="Its arms a bike may not ride in by toward the junction (a one-way), as the "
        "router says; empty where it does not say.",
    )
    no_exit: list[float] = Field(
        default_factory=list,
        description="Its arms a bike may not ride out along away from the junction.",
    )
    facts: list[RoadFactOut] = Field(
        description="The road panel's facts the level reads, each a record or an estimate."
    )


class JunctionFactsOut(CardOut):
    found: bool = Field(description="Whether a rated junction is within reach of the spot.")
    control: RoadFactOut | None = Field(
        default=None, description="The signal or sign mapped there, or 'None mapped' (estimated)."
    )
    control_key: ControlKey | None = Field(
        default=None,
        description="The card's control line: as the map's rows, an all-way stop told apart.",
    )
    roads: list[JunctionRoadOut] = Field(
        default_factory=list, description="The roads meeting there, the busiest first."
    )
    evidence: RoadEvidenceOut | None = None
    assumed: str = Field(default="", description="What no map holds, which the raters assumed.")
    rated: str | None = Field(
        default=None, description="When the ratings were loaded: 'November 2026'."
    )
    lang: str | None = Field(default=None, description="'es' on a card worded in Spanish.")


# GET /api/junctions/facts?lon=&lat= (the owner, 2026-12-09: "The junction dots should have the
# known input data similar to how we show data on roadways and should state where things are
# inferred"; core.junction_facts): read only, signed out, counted and refused from a foreign page
# as the road panel is, sharing its router slot. The spot is a junction's own place, in the query
# string, never logged here.
@api.get(
    "/junctions/facts",
    response={200: JunctionFactsOut, 400: ErrorOut, 403: ErrorOut, 429: ErrorOut, 500: ErrorOut},
    summary="What a rated junction's rating rests on: its control and the roads meeting there",
)
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.GEOCODE_IN_FLIGHT, ratelimit.name_slots),
    ratelimit.rate_limited(ratelimit.JUNCTIONS_FACTS),
    ratelimit.rate_limited(ratelimit.JUNCTIONS_FACTS_BURST),
    same_site_only,
    errors_as_json,
)
def junction_facts(request, params: Query[JunctionFactsIn], response: HttpResponse):
    from . import junction_facts as facts

    response["Cache-Control"] = f"private, max-age={SEGMENT_INFO_MAX_AGE_S}"
    with lang.speaking(params.lang):
        found = facts.junction_facts(params.lon, params.lat)
    return Status(200, found)


class ClosuresStampOut(Schema):
    stamp: str = Field(
        description="A fingerprint of the closures in force now; it changes when they do."
    )


# GET /api/closures/stamp (Stephen 2026-11-12, sudden closures): a ride asks each minute whether
# the closures in force changed, and checks its line (POST /api/closures/check) only when they
# did. Nothing of the rider's is sent.
@api.get(
    "/closures/stamp",
    response={200: ClosuresStampOut, 429: ErrorOut, 500: ErrorOut},
    summary="A fingerprint of the closures in force now, which changes when they do",
)
@decorate_view(ratelimit.rate_limited(ratelimit.CLOSURES_STAMP), errors_as_json)
def closures_stamp(request, response: HttpResponse):
    from . import workzones as work_zones

    response["Cache-Control"] = "no-store"
    return Status(200, {"stamp": work_zones.closures_stamp()})


CLOSURE_LINE_MAX_POINTS = 10_000
CLOSURE_BODY_MAX_BYTES = 512 * 1024
CLOSURE_BYPASS_MAX = 50


@api.post("/closures/check", summary="The closures in force now that a route's line runs along")
@decorate_view(
    same_site_only,
    ratelimit.rate_limited(ratelimit.CLOSURE_CHECK),
    errors_as_json,
)
def closures_check(request):
    from . import accounts
    from . import workzones as work_zones

    body, refusal = _json_body(request, CLOSURE_BODY_MAX_BYTES)
    if refusal is not None:
        return refusal
    line = body.get("line") if isinstance(body, dict) else None
    problem = accounts.line_problem(line)
    if problem is None and len(line) > CLOSURE_LINE_MAX_POINTS:
        problem = f"Send at most {CLOSURE_LINE_MAX_POINTS:,} points; thin the line first."
    # Additive (v0.7.0, "DC closures source"): the plan's ride-time dial, so a closure is
    # matched at the ride, not today; and the closures the rider chose to route through.
    extra = body if isinstance(body, dict) else {}
    when = extra.get("when")
    if problem is None and when is not None and when not in ridetime.WHENS:
        problem = f"when is one of {', '.join(ridetime.WHENS)}."
    # Plan's Leave at, as /route takes it (`RouteIn.depart_at`): the line at that start.
    at = None
    if problem is None and extra.get("depart_at") is not None:
        try:
            at = near_now(datetime.fromisoformat(extra["depart_at"]))
        except (TypeError, ValueError):
            problem = "depart_at is an ISO 8601 time within a year of now."
        else:
            at = at if at.tzinfo is not None else at.replace(tzinfo=time_zones.zone_of(line))
    bypass = extra.get("bypass") or []
    if problem is None and (
        not isinstance(bypass, list)
        or len(bypass) > CLOSURE_BYPASS_MAX
        or not all(isinstance(b, str) and 0 < len(b) <= 200 for b in bypass)
    ):
        problem = f"bypass is a list of at most {CLOSURE_BYPASS_MAX} closure ids."
    # v0.9.1, Go and a ride: only the closures known to be on, not DDOT's permits.
    now_only = extra.get("now_only", False)
    if problem is None and not isinstance(now_only, bool):
        problem = "now_only is true or false."
    if problem:
        return _error(400, problem)
    # The dialog's own words in the rider's language (lib/closureCheck.ts sends it).
    asked = extra.get("lang")
    with (
        lang.speaking(asked if isinstance(asked, str) else None),
        time_zones.for_trip((line[0], line[-1])),
    ):
        found = work_zones.closures_on(line, at=at, when=when, bypass=bypass, now_only=now_only)
    return JsonResponse(found)


WEATHER_BODY_MAX_BYTES = 4096
# /weather/hours also takes the line's shore samples for the tide check (core.tides.MAX_SHORE).
WEATHER_HOURS_BODY_MAX_BYTES = 16384


@api.post(
    "/weather/check",
    summary="NWS alerts and the rain, storms and gales forecast along the line still to ride",
)
@decorate_view(
    same_site_only,
    ratelimit.rate_limited(ratelimit.WEATHER_CHECK),
    errors_as_json,
)
def weather_check(request):
    """Stephen 2026-10-24 (core.weather): a few points along the line still to ride, each with
    the seconds until the rider gets there; the NWS alerts in force there during the ride and
    the first point where rain is forecast. The points are rounded, never logged or kept."""
    from . import weather

    body, refusal = _json_body(request, WEATHER_BODY_MAX_BYTES)
    if refusal is not None:
        return refusal
    points = body.get("points") if isinstance(body, dict) else None
    problem = weather.points_problem(points)
    if problem:
        return _error(400, problem)
    kept = weather.inside_indices(points)
    if not kept:
        return _error(400, "the points are outside the area this map covers")
    found = weather.shared().check([tuple(points[i]) for i in kept])
    for key in ("rain", "storm", "gale"):
        if found.get(key) is not None:
            # Counted among the points asked: told as a place in the points sent.
            found[key]["index"] = kept[found[key]["index"]]
    if len(kept) < len(points):
        # Points past the edge were not asked: never read as "no alerts, no rain" there.
        found["unchecked"] = sorted({*found["unchecked"], "alerts", "rain"})
    out = JsonResponse(found)
    out["Cache-Control"] = "no-store"
    return out


@api.post("/weather/hours", summary="Hour-by-hour weather at points along a route")
@decorate_view(
    same_site_only,
    ratelimit.rate_limited(ratelimit.WEATHER_HOURS),
    errors_as_json,
)
def weather_hours(request):
    """Stephen 2026-12-03 (core.ride_weather): the ride weather sheet's numbers, by the hour from
    yesterday to two days ahead, at a few points along the route. Rounded, never logged or kept."""
    from . import ride_weather, tides, weather

    body, refusal = _json_body(request, WEATHER_HOURS_BODY_MAX_BYTES)
    if refusal is not None:
        return refusal
    points = body.get("points") if isinstance(body, dict) else None
    problem = ride_weather.points_problem(points)
    if problem:
        return _error(400, problem)
    kept = [i for i, p in enumerate(points) if weather.coverage.inside(p[0], p[1])]
    if not kept:
        return _error(400, "the points are outside the area this map covers")
    found = ride_weather.shared().check([tuple(points[i]) for i in kept])
    # Each point sent gets its cell's place, or null past the map's edge.
    at = [None] * len(points)
    for i, cell in zip(kept, found["at"], strict=True):
        at[i] = cell
    found["at"] = at
    # Stephen 2026-12-05 (core.tides): the nearest tide station to the line's denser `shore`
    # samples, minor; left out where the body has none.
    shore = body.get("shore") if isinstance(body, dict) else None
    if shore is not None and tides.shore_problem(shore) is None:
        found["tide"] = tides.shared().near_soon([tuple(p) for p in shore])
    out = JsonResponse(found)
    out["Cache-Control"] = "no-store"
    return out


# Riders' reports of snow and ice (core.winter_reports; the owner, 2026-12-06: "put a winter
# weather reporting tool on the route"). A spot, a day and a level: no account is read (signed
# in or not), no time is kept, and the position never reaches a log.
WINTER_REPORT_BODY_MAX_BYTES = 256


def _winter_point(lon, lat):
    """The point, or None where it is not one inside the map."""
    from . import weather

    if isinstance(lon, bool) or isinstance(lat, bool):
        return None
    if not isinstance(lon, int | float) or not isinstance(lat, int | float):
        return None
    if not (-180 <= lon <= 180 and -90 <= lat <= 90) or not weather.coverage.inside(lon, lat):
        return None
    return float(lon), float(lat)


@api.get("/winter-reports/near", summary="The worst current snow or ice report near a point")
@decorate_view(same_site_only, ratelimit.rate_limited(ratelimit.WINTER_REPORT_NEAR), errors_as_json)
def winter_report_near(request, lon: float, lat: float):
    """What a 0 ("No snow or ice") here would clear: the level of the worst current report
    within 330 ft (100 m), or null."""
    from . import winter_reports

    point = _winter_point(lon, lat)
    out = JsonResponse({"level": winter_reports.near_level(*point) if point else None})
    out["Cache-Control"] = "no-store"
    return out


@api.get("/winter-reports", summary="The current snow and ice reports inside a box, for the map")
@decorate_view(same_site_only, ratelimit.rate_limited(ratelimit.WINTER_REPORT_NEAR), errors_as_json)
def winter_reports_shown(request, west: float, south: float, east: float, north: float):
    """Each current report in the box: its spot, its level (1 to 5) and how many days ago it was
    made. No account and no time of day: neither is kept. At most 500, the worst first."""
    from . import winter_reports

    ok = -180 <= west < east <= 180 and -90 <= south < north <= 90
    out = JsonResponse({"reports": winter_reports.shown(west, south, east, north) if ok else []})
    out["Cache-Control"] = "no-store"
    return out


@api.get("/plowed-streets", summary="DC's plowed streets inside a box, for the map in a storm")
@decorate_view(
    same_site_only, ratelimit.rate_limited(ratelimit.PLOWED_STREETS_NEAR), errors_as_json
)
def plowed_streets_shown(request, west: float, south: float, east: float, north: float):
    """While a DC snow storm's plowing counts (`routemaker.plowed.shown`): DC's tracked plow
    routes, streets and light-plow areas, as plowed (at least 95% done, or a block a DDOT
    inspector saw clear), partly plowed, or not started (or a block an inspector saw snowy).
    `storm` false and nothing else between storms, before the feeds are first read, and for a
    box away from DC (which does not start a read of DC's feeds)."""
    from routemaker import plowed as plowed_rules

    from . import plowed_streets

    ok = -180 <= west < east <= 180 and -90 <= south < north <= 90
    w, s, e, n = plowed_rules.DC_BOX
    near = ok and west <= e and east >= w and south <= n and north >= s
    found = plowed_streets.current() if near else None
    out = JsonResponse(plowed_rules.shown(found, west, south, east, north))
    out["Cache-Control"] = "no-store"
    return out


@api.post("/winter-reports", summary="Report snow or ice at a spot (0 clears a report there)")
@decorate_view(same_site_only, ratelimit.rate_limited(ratelimit.WINTER_REPORT), errors_as_json)
def winter_report_send(request):
    from . import winter_reports

    body, refusal = _json_body(request, WINTER_REPORT_BODY_MAX_BYTES)
    if refusal is not None:
        return refusal
    body = body if isinstance(body, dict) else {}
    level = body.get("level")
    if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 5:
        return _error(400, "level is a whole number from 0 to 5")
    point = _winter_point(body.get("lon"), body.get("lat"))
    if point is None:
        return _error(400, "lon and lat are a point inside the area this map covers")
    # The page's own random token, made when it opened (the owner, 2026-12-09): only a digest
    # of it is kept, so the same page reporting a spot twice counts once.
    token = winter_reports.token_of(body.get("token"))
    out = JsonResponse(winter_reports.record(point[0], point[1], level, token=token))
    out["Cache-Control"] = "no-store"
    return out


# Ride mode's 311 (v0.7.0 "Go riding fixes" item 3; core.dc311): whether the server sends a
# report to DC 311 itself (only with DC311_API_KEY set), and the sending. Off, the problem stays
# in the 311 log for the rider to send. The position and the words go to DC only, never a log.
REPORT_311_BODY_MAX_BYTES = 2048


def _report311_who(request) -> str:
    """The signed-in rider as a 311 ticket and the per-account count name them: a keyed digest."""
    return ratelimit.client_key(f"user:{request.user.pk}")


def _report311_refused(status: int, message: str, code: str):
    out = JsonResponse({"error": message, "code": code}, status=status)
    out["Cache-Control"] = "no-store"
    return out


@api.get("/report311", summary="Whether Ride mode's 311 reports are sent to DC from here")
@decorate_view(
    ratelimit.rate_limited(ratelimit.REPORT_311_STATUS),
    same_site_only,
    errors_as_json,
)
def report311_status(request):
    from . import dc311

    # On for a signed-in rider (signed out, the problem stays in the 311 log): the answer carries
    # a short-lived ticket, signed for this account, that a send must bring back.
    on = dc311.enabled() and signed_in(request)
    response = JsonResponse(
        {"enabled": True, "ticket": dc311.ticket(_report311_who(request))}
        if on
        else {"enabled": False}
    )
    response["Cache-Control"] = "no-store"
    return response


FEEDBACK_BODY_MAX_BYTES = 12_288


@api.get("/feedback", summary="Whether riders' feedback can be sent from here")
@decorate_view(ratelimit.rate_limited(ratelimit.FEEDBACK_STATUS), same_site_only, errors_as_json)
def feedback_status(request):
    from . import feedback

    response = JsonResponse({"enabled": feedback.enabled()})
    response["Cache-Control"] = "no-store"
    return response


@api.post("/feedback", summary="Send a rider's feedback to the owner (nothing is kept here)")
@decorate_view(
    same_site_only,
    ratelimit.rate_limited(ratelimit.FEEDBACK),
    errors_as_json,
)
def feedback_send(request):
    """The words and the place-free details go to the owner's Discord forum (core.feedback);
    nothing is stored, and the words never reach a log."""
    from . import feedback

    if not feedback.enabled():
        return _report311_refused(503, "Feedback is not set up here.", "off")
    body, refusal = _json_body(request, FEEDBACK_BODY_MAX_BYTES)
    if refusal is not None:
        return refusal
    body = body if isinstance(body, dict) else {}
    text = body.get("text")
    if not isinstance(text, str) or not (
        feedback.TEXT_MIN <= len(text.strip()) <= feedback.TEXT_MAX
    ):
        return _error(
            400, f"text is {feedback.TEXT_MIN} to {feedback.TEXT_MAX} characters of feedback."
        )
    if not ratelimit.hit(ratelimit.FEEDBACK_ALL, "all").allowed:
        return _report311_refused(429, "Feedback from the app is paused for now.", "busy")
    try:
        feedback.send(text, feedback.clean_details(body.get("details")))
    except feedback.NotSent:
        return _report311_refused(502, "It could not be sent. Try again later.", "not_sent")
    out = JsonResponse({"sent": True})
    out["Cache-Control"] = "no-store"
    return out


@api.post("/usage", summary="Count one use of a tool only the browser sees (a ride started)")
@decorate_view(same_site_only, ratelimit.rate_limited(ratelimit.USAGE), errors_as_json)
def usage_count(request):
    """Adds one to today's total for `tool` (core.usage): a name from `usage.CLIENT_TOOLS` and
    nothing else, so nothing about the rider or the ride is sent or kept."""
    from . import usage

    body, refusal = _json_body(request, 256)
    if refusal is not None:
        return refusal
    tool = body.get("tool") if isinstance(body, dict) else None
    if not isinstance(tool, str) or tool not in usage.CLIENT_TOOLS:
        return _error(400, "tool is one of: " + ", ".join(sorted(usage.CLIENT_TOOLS)) + ".")
    usage.tally(tool)
    return HttpResponse(status=204)


@api.post("/report311/where", summary="Which 311 website takes a problem at a point")
@decorate_view(
    ratelimit.in_flight_limited(ratelimit.GEOCODE_IN_FLIGHT, ratelimit.name_slots),
    ratelimit.rate_limited(ratelimit.REVERSE),
    ratelimit.rate_limited(ratelimit.REVERSE_BURST),
    same_site_only,
    json_body_only,
    errors_as_json,
)
def report311_where(request, body: ReverseIn):
    """The 311 log's site for an entry (core.report_log.where): an id the page knows, or null
    where the point is in no jurisdiction the log names. The point is not kept, and comes in the
    body, so no request line in a log names it."""
    from . import report_log

    try:
        found = report_log.where(body.lat, body.lon, lang=body.lang)
    except geocode.Unavailable as unavailable:
        logger.warning("311 log: the geocoder did not answer: %s", unavailable)
        out = JsonResponse({"error": GEOCODER_DOWN}, status=502)
        out["Cache-Control"] = "no-store"
        return out
    out = JsonResponse({"where": found})
    out["Cache-Control"] = "no-store"
    return out


@api.post("/report311", summary="Send one Ride mode report to DC 311 (only with a DC key)")
@decorate_view(
    same_site_only,
    ratelimit.rate_limited(ratelimit.REPORT_311),
    errors_as_json,
)
def report311_send(request):
    from . import dc311

    body, refusal = _json_body(request, REPORT_311_BODY_MAX_BYTES)
    if refusal is not None:
        return refusal
    body = body if isinstance(body, dict) else {}
    kind, lat, lon = body.get("kind"), body.get("lat"), body.get("lon")
    description = body.get("description", "")
    if kind not in dc311.KINDS:
        return _error(400, f"kind is one of {', '.join(dc311.KINDS)}.")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lat, lon)):
        return _error(400, "lat and lon are numbers.")
    if not isinstance(description, str) or len(description) > dc311.DESCRIPTION_MAX:
        return _error(400, f"description is text of at most {dc311.DESCRIPTION_MAX} characters.")
    if dc311.enabled():
        if not signed_in(request):
            return _report311_refused(401, "Sign in to send reports from here.", "signed_out")
        who = _report311_who(request)
        if not dc311.ticket_ok(body.get("ticket"), who):
            return _report311_refused(
                403, "Ask the server again, then send the report.", "no_ticket"
            )
        if not ratelimit.hit(ratelimit.REPORT_311_ACCOUNT, who).allowed:
            return _report311_refused(
                429, "You have sent this hour's reports from here; text 311 instead.", "busy"
            )
        everyone = ratelimit.Limit(
            scope=dc311.GLOBAL_SCOPE, requests=dc311.HOURLY_MAX, window_s=3600
        )
        if not ratelimit.hit(everyone, "all").allowed:
            return _report311_refused(429, "DC 311 reports from here are paused for now.", "busy")
    try:
        ident = dc311.send(kind, float(lat), float(lon), description)
    except dc311.NotSent as refused:
        out = JsonResponse({"error": refused.message, "code": refused.code}, status=refused.status)
        out["Cache-Control"] = "no-store"
        return out
    out = JsonResponse({"sent": True, "id": ident})
    out["Cache-Control"] = "no-store"
    return out


# Mass Ride and Group Ride links: the other riders as dots, and alerts (v0.7.0 plan;
# core.ride_presence). No sign-in: a ride is an id derived from the link's key and a rider a
# random per-ride token. Dots, paths and alerts come sealed by the phones, in POST bodies only,
# kept in memory for 2 minutes, never logged; a post in plain numbers is refused.
# The fine limits are per token, in memory; the database counts only a generous ceiling per
# address (a whole ride's phones can share one carrier address) and per ride, by keyed digest.


# decorate_view wraps in order, so the last is outermost: a foreign page is refused before it
# is counted against its address. A write is counted against its ride inside the write itself,
# under the ride's one lock (ride_presence._counted).
RIDE_READ_GUARDS = (ratelimit.rate_limited(ratelimit.RIDE_LINKS), same_site_editor, errors_as_json)
# Writes have their own, smaller, address limit (ratelimit.RIDE_POSTS: they make riders).
RIDE_WRITE_GUARDS = (ratelimit.rate_limited(ratelimit.RIDE_POSTS), same_site_editor, errors_as_json)


def _ride_call(request, fn):
    from . import ride_presence

    try:
        answer = fn(ride_presence)
    except ride_presence.Refused as refused:
        out = _stress_error(refused.status, refused.message)
        if refused.retry_after_s:
            out["Retry-After"] = str(refused.retry_after_s)
        return out
    return _private(JsonResponse(answer or {"ok": True}))


def _ride_body(request):
    body, refusal = _json_body(request, 2048)
    if refusal is None and not isinstance(body, dict):
        refusal = _stress_error(400, "Send an object.")
    return body, refusal


@api.get("/rides/{ride_id}", summary="The other riders' dots on a ride link, and its alerts")
@decorate_view(*RIDE_READ_GUARDS)
def ride_read(request, ride_id: str):
    token = request.META.get("HTTP_X_RIDE_TOKEN", "")
    # A broadcast link's leader key (core.ride_presence.leader_key): marks the sharer's dot.
    leader = request.META.get("HTTP_X_RIDE_LEADER", "")
    return _ride_call(request, lambda rp: rp.read(ride_id, token, leader=leader))


@api.post(
    "/rides/{ride_id}/here",
    summary="Show this rider's sealed dot for 2 min; with read, answer the ride's read too",
)
@decorate_view(*RIDE_WRITE_GUARDS)
def ride_here(request, ride_id: str):
    body, refusal = _ride_body(request)
    if refusal is not None:
        return refusal
    # `"read": true` (a newer page) answers the ride's read as well, so a sharing phone makes one
    # request a pace (the owner, 2026-11-01: battery audit); an older page gets {"ok": true} and
    # reads apart, as before. The leader key comes in the body, or in the header a read uses.
    leader = body.get("leader") or request.META.get("HTTP_X_RIDE_LEADER", "")

    def post(rp):
        answer = rp.post_position(
            ride_id,
            body.get("token", ""),
            body.get("sealed"),
            answer_read=body.get("read") is True,
            leader=leader if isinstance(leader, str) else "",
        )
        return {"ok": True, **answer} if answer is not None else None

    return _ride_call(request, post)


@api.post(
    "/rides/{ride_id}/path",
    summary="A broadcast leader's sealed route and ridden path, kept in memory for 2 min",
)
@decorate_view(*RIDE_WRITE_GUARDS)
def ride_path(request, ride_id: str):
    from . import ride_presence

    body, refusal = _json_body(request, ride_presence.PATH_BODY_BYTES)
    if refusal is None and not isinstance(body, dict):
        refusal = _stress_error(400, "Send an object.")
    if refusal is not None:
        return refusal
    return _ride_call(
        request,
        lambda rp: rp.post_path(ride_id, body.get("token", ""), body.get("sealed")),
    )


@api.post("/rides/{ride_id}/leave", summary="Stop showing this rider's dot at once")
@decorate_view(*RIDE_WRITE_GUARDS)
def ride_leave(request, ride_id: str):
    body, refusal = _ride_body(request)
    if refusal is not None:
        return refusal
    return _ride_call(request, lambda rp: rp.leave(ride_id, body.get("token", "")))


@api.post("/rides/{ride_id}/alerts", summary="Send a sealed alert to everyone on the ride link")
@decorate_view(*RIDE_WRITE_GUARDS)
def ride_alert(request, ride_id: str):
    body, refusal = _ride_body(request)
    if refusal is not None:
        return refusal
    return _ride_call(
        request,
        lambda rp: rp.send_alert(ride_id, body.get("token", ""), body.get("sealed")),
    )


@api.post("/rides/{ride_id}/alerts/{alert_id}/clear", summary="Clear an alert you sent")
@decorate_view(*RIDE_WRITE_GUARDS)
def ride_alert_clear(request, ride_id: str, alert_id: str):
    body, refusal = _ride_body(request)
    if refusal is not None:
        return refusal
    return _ride_call(
        request, lambda rp: rp.clear_alert(ride_id, body.get("token", ""), alert_id[:32])
    )


class StepOut(Schema):
    value: float = Field(description="1 to 5 by halves (1.5 is a half step; 5 is Avoid).")
    words: str


class CategoryOut(Schema):
    id: str
    label: str


class CurrentOut(Schema):
    step: float = Field(description="The road's level now, half steps included.")
    words: str
    source: Literal["classifier", "file", "admin", "panel", "agent"]
    at_least: bool
    category: str | None = None
    public_note: str | None = None
    display: str | None = None
    private_reason: str | None = Field(
        default=None, description="For the admin only; never shown to a rider."
    )
    when: str | None = None
    by: Literal["you", "another admin"] | None = None


class RecentEditOut(Schema):
    id: int
    action: str
    at: str
    can_undo: bool


class StretchOut(Schema):
    name: str
    osm_way_ids: list[int] = Field(description="Send these as osm_way_ids to change them all.")
    pieces: int
    length_m: float
    capped: bool = Field(description="True where the stretch goes on past the most one edit takes.")
    expected: str = Field(description="The stretch's own token, sent back with a stretch edit.")


class StretchStateOut(Schema):
    stretch: StretchOut | None = Field(
        default=None,
        description="The named stretch the road piece is in, or null where it is the only piece.",
    )


class EditorStateOut(Schema):
    osm_way_id: int
    classifier_step: int | None = Field(
        default=None, description="Null when an earlier override hides it."
    )
    can_raise_only: bool
    current: CurrentOut
    expected: str = Field(description="Send back unchanged with the edit; a mismatch is a 409.")
    steps: list[StepOut]
    categories: list[CategoryOut]
    reason_max: int
    note_max: int
    recent_edit: RecentEditOut | None = None
    pieces: int
    half_steps: bool = Field(
        default=True,
        description="False until the live table can hold a half step (the next data update).",
    )


@api.get(
    "/stress-edits/way/{osm_way_id}",
    response={
        200: EditorStateOut,
        401: StressEditErrorOut,
        403: StressEditErrorOut,
        404: StressEditErrorOut,
        429: ErrorOut,
        500: ErrorOut,
    },
    summary="The stress editor's starting state for one way (instance admin)",
)
@decorate_view(
    instance_admin_only(audited=False),
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def stress_edit_state(request, osm_way_id: int, response: HttpResponse):
    from django.middleware.csrf import get_token

    from . import stress_edits

    get_token(request)
    try:
        state = stress_edits.editor_state(request.user, osm_way_id)
    except stress_edits.EditRefused as refused:
        return _stress_error(refused.status, refused.message, refused.field, refused.code)
    _private(response)
    return Status(200, state)


@api.get(
    "/stress-edits/way/{osm_way_id}/stretch",
    response={
        200: StretchStateOut,
        401: StressEditErrorOut,
        403: StressEditErrorOut,
        404: StressEditErrorOut,
        429: ErrorOut,
        500: ErrorOut,
    },
    summary="The named stretch a road piece is in, for the editor's extent choice (instance admin)",
)
@decorate_view(
    instance_admin_only(audited=False),
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def stress_edit_stretch(request, osm_way_id: int, response: HttpResponse):
    from . import stress_edits

    try:
        stretch = stress_edits.stretch_state(osm_way_id)
    except stress_edits.EditRefused as refused:
        return _stress_error(refused.status, refused.message, refused.field, refused.code)
    _private(response)
    return Status(200, {"stretch": stretch})


class StressEditIn(Schema):
    model_config = ConfigDict(extra="forbid")

    osm_way_ids: list[StrictInt] = Field(
        min_length=1,
        max_length=40,
        description="One road piece, or a named stretch's pieces (the editor state's stretch).",
    )
    step: StrictFloat = Field(
        description="The level, 1 to 5 by halves (1.5, 2.5, 3.5, 4.5 are half steps; 5 is Avoid)."
    )
    at_least: StrictBool = Field(
        default=False, description="Only raise it: keep the current level where it is higher."
    )
    category: str = Field(max_length=40, description="Why, in a category the panel can show.")
    reason: str = Field(
        max_length=2000, description="Private. Required, at most 500 characters; never shown."
    )
    public_note: str | None = Field(
        default=None, max_length=1000, description="Optional note riders may read."
    )
    display: Literal["route_only", "map"] = "route_only"
    expected: str = Field(max_length=64)


class EditedWayOut(Schema):
    osm_way_id: int
    step: float
    changed: bool = Field(
        description="False where the road already had this level (or met the floor)."
    )


class StressEditOut(Schema):
    edit_id: int
    ways: list[EditedWayOut]
    generation: int = Field(description="Added to the stress tile URLs as ?rev= by the editor.")
    undo_until: str = Field(description="When the Undo stops being offered, ISO 8601.")


STRESS_EDIT_RESPONSES = {
    200: StressEditOut,
    400: StressEditErrorOut,
    401: StressEditErrorOut,
    403: StressEditErrorOut,
    404: StressEditErrorOut,
    409: StressEditErrorOut,
    429: ErrorOut,
    500: ErrorOut,
}


def _edit_out(result) -> dict:
    from . import stress_edits

    return {
        "edit_id": result.edit.pk,
        "ways": result.ways,
        "generation": result.generation,
        "undo_until": (result.edit.at + stress_edits.UNDO_WINDOW).isoformat(),
    }


def _edit_refusal(request, refused) -> JsonResponse:
    if refused.status == 409:
        _refused(request, request.user, f"{refused.code}: {refused.message}")
    return _stress_error(refused.status, refused.message, refused.field, refused.code)


# Ninja wraps these innermost first, so the order written is the reverse of the order they
# run in: the error guard, the address count, the same-site check, the JSON body, the
# account (401, 403), the CSRF token, then the account's own count.
STRESS_WRITE = (
    ratelimit.user_rate_limited(ratelimit.STRESS_EDIT_WRITES),
    csrf_protected,
    instance_admin_only(audited=True),
    json_body_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)


@api.post(
    "/stress-edits",
    response=STRESS_EDIT_RESPONSES,
    summary="Change a road's traffic stress at once (instance admin)",
)
@decorate_view(*STRESS_WRITE)
def stress_edit_create(request, body: StressEditIn, response: HttpResponse):
    from . import stress_edits

    try:
        tier, half = stress_edits.split_step(body.step)
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    spec = stress_edits.Spec(
        tier=tier,
        half=half,
        at_least=body.at_least,
        category=body.category,
        reason=body.reason,
        public_note=body.public_note.strip() if body.public_note else None,
        display=body.display,
    )
    try:
        result = stress_edits.apply(request.user, body.osm_way_ids, spec, body.expected)
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    return Status(200, _edit_out(result))


class SurfaceEditIn(Schema):
    model_config = ConfigDict(extra="forbid")

    osm_way_ids: list[StrictInt] = Field(
        min_length=1, max_length=40, description="One road piece, or a named stretch's pieces."
    )
    surface: Literal["rough", "gravel", "sand", "dirt"] | None = Field(
        description="The surface routes should price it as; null takes the penalty off."
    )
    reason: str = Field(
        max_length=2000, description="Private. Required, at most 500 characters; never shown."
    )


class SurfaceEditOut(Schema):
    changed: list[int] = Field(description="The ways whose penalty changed (the rest had it).")
    message: str


@api.post(
    "/stress-edits/surface",
    response={**STRESS_EDIT_RESPONSES, 200: SurfaceEditOut},
    summary="Set a road's surface penalty, for the next map rebuild (instance admin)",
)
@decorate_view(*STRESS_WRITE)
def stress_edit_surface(request, body: SurfaceEditIn, response: HttpResponse):
    from . import stress_edits

    try:
        rows = stress_edits.set_surface(request.user, body.osm_way_ids, body.surface, body.reason)
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    what = "taken off" if body.surface is None else "set"
    return Status(
        200,
        {
            "changed": [row.osm_way_id for row in rows],
            "message": (
                f"Surface penalty {what}. It applies at the next map rebuild."
                if rows
                else "Nothing changed: the road already had that."
            ),
        },
    )


class UndoIn(Schema):
    model_config = ConfigDict(extra="forbid")


@api.post(
    "/stress-edits/{edit_id}/undo",
    response=STRESS_EDIT_RESPONSES,
    summary="Undo a change within 30 minutes (instance admin)",
)
@decorate_view(*STRESS_WRITE)
def stress_edit_undo(request, edit_id: int, body: UndoIn, response: HttpResponse):
    from . import stress_edits

    try:
        result = stress_edits.undo(request.user, edit_id)
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    return Status(200, _edit_out(result))


# ---- Rider suggestions (441h, 460.4, 460.5; core.suggestions) ----


def suggester_only(view):
    """A session of an account the suggestion setting allows, or 401 / 403 (audited)."""
    from . import suggestions

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not signed_in(request):
            return _stress_error(401, "Sign in to suggest a change.", code="signed_out")
        if not suggestions.may_suggest(request.user):
            _refused(request, request.user, "may not suggest")
            return _stress_error(
                403, "Suggestions are not open to your account.", code="not_allowed"
            )
        return view(request, *args, **kwargs)

    return wrapped


class SuggestionIn(Schema):
    model_config = ConfigDict(extra="forbid")

    osm_way_id: StrictInt
    lat: StrictFloat = Field(ge=-90, le=90, description="The spot the rider asked about.")
    lon: StrictFloat = Field(ge=-180, le=180)
    step: StrictFloat = Field(description="The suggested level, 1 to 5 by halves.")
    reason: str = Field(max_length=2000, description="Required, at most 500 characters.")


class SuggestionCreatedOut(Schema):
    id: int
    message: str


class ReviewNoteOut(Schema):
    agree: bool
    reason: str


class ReviewTalliesOut(Schema):
    agree: int
    disagree: int
    mine: Literal["agree", "disagree"] | None = Field(
        default=None, description="Your own mark on it, if any."
    )
    notes: list[ReviewNoteOut] = Field(
        default_factory=list, description="The one-line reasons given, oldest first, unnamed."
    )


class SuggestionOut(Schema):
    id: int
    osm_way_id: int
    road: str
    lat: float
    lon: float
    current_step: float
    current_words: str
    step: float
    words: str
    reason: str
    signed_out: bool = Field(
        default=False, description="Sent from the short form by someone not signed in (v0.7.0)."
    )
    reasons: list[str] = Field(default_factory=list, description="The one-tap reasons' keys.")
    agree: int = Field(
        default=1, description="Open sends for the road that agree with it, itself included."
    )
    reviews: ReviewTalliesOut | None = Field(
        default=None, description="Second reviewers' agree and disagree marks (v0.7.0)."
    )
    status: Literal["pending", "sent_to_discord"]
    created_at: str
    sent_at: str | None = None


class SuggestionListOut(Schema):
    suggestions: list[SuggestionOut]


class SuggestionDoneOut(Schema):
    id: int
    status: str
    message: str
    generation: int | None = None


class PollOptionOut(Schema):
    letter: str
    label: str
    tier: int | None = Field(description="The level a vote for it means; null for Not sure.")


class DiscordPostOut(Schema):
    id: int
    status: str
    post: str = Field(description="Ready to paste: at most 2,000 characters, no mentions.")
    characters: int
    options: list[PollOptionOut]


SUGGESTION_RESPONSES = {
    400: StressEditErrorOut,
    401: StressEditErrorOut,
    403: StressEditErrorOut,
    404: StressEditErrorOut,
    409: StressEditErrorOut,
    429: ErrorOut,
    500: ErrorOut,
}

# The review's three actions: the editor's guards with a count of their own (a larger one), so a
# long review does not use up the admin's editing budget.
REVIEW_WRITE = (
    ratelimit.user_rate_limited(ratelimit.SUGGEST_REVIEW_WRITES),
    *STRESS_WRITE[1:],
)

SUGGEST_WRITE = (
    ratelimit.user_rate_limited(ratelimit.SUGGEST_WRITES),
    csrf_protected,
    suggester_only,
    json_body_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)


@api.post(
    "/stress-suggestions",
    response={200: SuggestionCreatedOut, **SUGGESTION_RESPONSES},
    summary="Suggest a road's traffic stress level (a rider the settings allow)",
)
@decorate_view(*SUGGEST_WRITE)
def stress_suggestion_create(request, body: SuggestionIn, response: HttpResponse):
    from . import stress_edits, suggestions

    try:
        suggestion = suggestions.create(
            request.user, body.osm_way_id, body.lat, body.lon, body.step, body.reason
        )
    except stress_edits.EditRefused as refused:
        return _stress_error(refused.status, refused.message, refused.field, refused.code)
    _private(response)
    return Status(
        200,
        {
            "id": suggestion.pk,
            "message": "Thanks. Your suggestion was sent to the map's admins. "
            "Nothing changes on the map until one of them reviews it.",
        },
    )


# ---- Signed-out suggestions (v0.7.0; core.signed_out_suggestions) ----
#
# GET /api/stress-suggestions/ticket?way=: the short form's ticket, asked when it opens on a road
# (proof the send came from an opened panel), and the CSRF cookie the send carries back.
# POST /api/stress-suggestions/signed-out: the send. No account, address or device is stored.


class SuggestTicketIn(Schema):
    # At most a Postgres bigint: a larger id is a 400 here, not the database's overflow (a 500).
    way: int = Field(ge=1, le=2**63 - 1, description="The road's OSM way id.")


class SuggestTicketOut(Schema):
    ticket: str
    reasons: list[list[str]] = Field(description="The one-tap reasons: [key, words], in order.")


class SignedOutSuggestionIn(Schema):
    model_config = ConfigDict(extra="forbid")

    osm_way_id: StrictInt
    lat: StrictFloat = Field(ge=-90, le=90, description="The point on the road.")
    lon: StrictFloat = Field(ge=-180, le=180)
    step: StrictFloat = Field(description="1 to 5 by halves (5 is Avoid).")
    reasons: list[str] = Field(max_length=6, description="Keys of the one-tap reasons.")
    other: str = Field(default="", max_length=1000, description="Other's words, at most 200.")
    ticket: str = Field(max_length=500)
    website: str = Field(default="", max_length=200, description="Left empty (a honeypot).")
    from_ride: StrictBool = Field(
        default=False,
        description="Sent from the ride summary: the day is kept, never the time.",
    )


SIGNED_OUT_THANKS = (
    "Thanks. Your suggestion was sent for review. Nothing changes on the map until it is reviewed."
)


@api.get(
    "/stress-suggestions/ticket",
    response={200: SuggestTicketOut, 400: ErrorOut, 403: StressEditErrorOut, 429: ErrorOut},
    summary="The short suggestion form's ticket for a road (anyone)",
)
@decorate_view(same_site_editor, ratelimit.rate_limited(ratelimit.SEGMENT_INFO), errors_as_json)
def stress_suggestion_ticket(request, params: Query[SuggestTicketIn], response: HttpResponse):
    from django.middleware.csrf import get_token

    from . import signed_out_suggestions as quick

    get_token(request)
    _private(response)
    return Status(
        200,
        {"ticket": quick.ticket(params.way), "reasons": [[k, w] for k, w in quick.REASONS.items()]},
    )


@api.post(
    "/stress-suggestions/signed-out",
    response={200: SuggestionCreatedOut, **SUGGESTION_RESPONSES},
    summary="Suggest a road's traffic stress level from the short form (anyone)",
)
@decorate_view(
    csrf_protected,
    json_body_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def stress_suggestion_signed_out(request, body: SignedOutSuggestionIn, response: HttpResponse):
    from . import signed_out_suggestions as quick
    from . import stress_edits

    _private(response)
    try:
        suggestion = quick.create(
            ratelimit.client_address(request),
            body.osm_way_id,
            body.lat,
            body.lon,
            body.step,
            body.reasons,
            body.other,
            body.ticket,
            body.website,
            from_ride=body.from_ride,
        )
    except quick.Dropped:
        return Status(200, {"id": 0, "message": SIGNED_OUT_THANKS})
    except stress_edits.EditRefused as refused:
        return _stress_error(refused.status, refused.message, refused.field, refused.code)
    return Status(200, {"id": suggestion.pk, "message": SIGNED_OUT_THANKS})


@api.get(
    "/stress-suggestions/open",
    response={200: SuggestionListOut, **SUGGESTION_RESPONSES},
    summary="The suggestions waiting for review (instance admin)",
)
@decorate_view(
    instance_admin_only(audited=False),
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def stress_suggestion_list(request, response: HttpResponse):
    from django.middleware.csrf import get_token

    from . import suggestions

    get_token(request)
    _private(response)
    return Status(
        200,
        {
            "suggestions": [
                suggestions.summary(s, request.user) for s in suggestions.open_suggestions()
            ]
        },
    )


class SuggestionReviewIn(Schema):
    model_config = ConfigDict(extra="forbid")

    verdict: Literal["agree", "disagree"]
    reason: str = Field(default="", max_length=1000, description="Optional, one line of 200.")


class SuggestionReviewOut(Schema):
    id: int
    message: str
    reviews: ReviewTalliesOut


@api.post(
    "/stress-suggestions/{suggestion_id}/review",
    response={200: SuggestionReviewOut, **SUGGESTION_RESPONSES},
    summary="Agree or disagree with a waiting suggestion: advice, not a decision (reviewer)",
)
@decorate_view(*REVIEW_WRITE)
def stress_suggestion_review(
    request, suggestion_id: int, body: SuggestionReviewIn, response: HttpResponse
):
    from . import stress_edits, suggestions

    try:
        suggestion = suggestions.review(
            request.user, suggestion_id, body.verdict == "agree", body.reason
        )
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    tallies = suggestions.tallies(suggestion, request.user)
    return Status(
        200,
        {
            "id": suggestion.pk,
            "message": f"You {body.verdict} with the suggestion for "
            f"{suggestion.road_name or 'the road'}. {suggestions.tallies_words(tallies)}. "
            "Approving still takes Approve now.",
            "reviews": tallies,
        },
    )


class MySuggestionIn(Schema):
    way: int = Field(ge=1, le=2**63 - 1, description="The road piece's OSM way id.")


class MySuggestionOut(Schema):
    id: int
    osm_way_id: int
    step: float
    words: str
    status: Literal["pending", "sent_to_discord", "approved", "deleted"]
    status_words: str
    created_at: str
    decided_at: str | None = None


class MySuggestionAnswerOut(Schema):
    suggestion: MySuggestionOut | None = Field(
        description="Your latest suggestion for the road, or null when you have sent none."
    )


@api.get(
    "/stress-suggestions/mine",
    response={
        200: MySuggestionAnswerOut,
        401: StressEditErrorOut,
        403: StressEditErrorOut,
        429: ErrorOut,
        500: ErrorOut,
    },
    summary="Your own latest suggestion for a road and its status (signed in)",
)
@decorate_view(
    same_site_editor,
    # Asked on every road panel a signed-in rider opens: a budget of its own, like the photo's.
    ratelimit.rate_limited(ratelimit.MY_SUGGESTION),
    errors_as_json,
)
def stress_suggestion_mine(request, params: Query[MySuggestionIn], response: HttpResponse):
    from . import suggestions

    if not signed_in(request):
        return _stress_error(401, "Sign in to see your suggestions.", code="signed_out")
    _private(response)
    return Status(200, {"suggestion": suggestions.mine(request.user, params.way)})


@api.post(
    "/stress-suggestions/{suggestion_id}/approve",
    response={200: SuggestionDoneOut, **SUGGESTION_RESPONSES},
    summary="Approve a suggestion now: applied at once as your edit (instance admin)",
)
@decorate_view(*REVIEW_WRITE)
def stress_suggestion_approve(request, suggestion_id: int, body: UndoIn, response: HttpResponse):
    from . import segment_info, stress_edits, suggestions

    try:
        suggestion, result = suggestions.approve(request.user, suggestion_id)
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    words = segment_info.words_for(suggestion.tier, suggestion.half)
    level = "Avoid" if suggestion.tier == 5 else f"LTS {segment_info.step_label(suggestion.step)}"
    return Status(
        200,
        {
            "id": suggestion.pk,
            "status": suggestion.status,
            "message": f"Approved. {suggestion.road_name or 'The road'} is now {level}"
            + (f", {words[0].lower()}{words[1:]}." if suggestion.tier != 5 else ".")
            + " The map shows it now, and zoomed out within a few hours.",
            "generation": result.generation,
        },
    )


@api.post(
    "/stress-suggestions/{suggestion_id}/delete",
    response={200: SuggestionDoneOut, **SUGGESTION_RESPONSES},
    summary="Delete a suggestion (instance admin)",
)
@decorate_view(*REVIEW_WRITE)
def stress_suggestion_delete(request, suggestion_id: int, body: UndoIn, response: HttpResponse):
    from . import stress_edits, suggestions

    try:
        suggestion = suggestions.delete(request.user, suggestion_id)
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    return Status(200, {"id": suggestion.pk, "status": suggestion.status, "message": "Deleted."})


@api.post(
    "/stress-suggestions/{suggestion_id}/discord",
    response={200: DiscordPostOut, **SUGGESTION_RESPONSES},
    summary="Send a suggestion to Discord: the poll to paste, and the suggestion marked sent",
)
@decorate_view(*REVIEW_WRITE)
def stress_suggestion_discord(request, suggestion_id: int, body: UndoIn, response: HttpResponse):
    from . import stress_edits, suggestions

    try:
        suggestion, post = suggestions.send_to_discord(
            request.user, suggestion_id, request.build_absolute_uri("/")
        )
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    return Status(
        200,
        {
            "id": suggestion.pk,
            "status": suggestion.status,
            "post": post.text,
            "characters": len(post.text),
            "options": [
                {"letter": o.letter, "label": o.label, "tier": o.tier} for o in post.options
            ],
        },
    )


# ---- Mass Ride hazards (FOLLOWUP-MASSRIDE-MAP part 3, OWNER-DECISIONS 325-327; core.mass_hazards)
#
# A rider the suggestion setting allows marks a road piece Caution or Warning, with a reason; an
# instance admin reviews it with the suggestions' three actions. The approved ones are a small
# public GeoJSON layer the Mass Ride map draws as side rails. The writes have every guard the
# suggestions have, and the same hourly count (ratelimit.SUGGEST_WRITES).

# How long a browser may keep the approved layer before asking again (a 304 when unchanged).
MASS_HAZARDS_MAX_AGE_S = 60


class MassHazardIn(Schema):
    model_config = ConfigDict(extra="forbid")

    osm_way_id: StrictInt
    lat: StrictFloat = Field(
        ge=-90, le=90, description="A spot on the road: checked, then dropped (never kept)."
    )
    lon: StrictFloat = Field(ge=-180, le=180)
    level: str = Field(max_length=16, description='"caution" or "warning".')
    reason: str = Field(max_length=2000, description="Required, at most 500 characters.")


class MassHazardOut(Schema):
    id: int
    osm_way_id: int
    road: str
    lat: float | None = Field(description="The road piece's middle (4 decimals), for the map.")
    lon: float | None
    level: Literal["caution", "warning"]
    level_name: str
    words: str
    reason: str
    status: Literal["pending", "sent_to_discord"]
    created_at: str
    sent_at: str | None = None


class MassHazardListOut(Schema):
    hazards: list[MassHazardOut]


class HazardPollOptionOut(Schema):
    letter: str
    label: str
    level: str | None = Field(description='"caution", "warning", "none" (no mark); null: not sure.')


class HazardDiscordPostOut(Schema):
    id: int
    status: str
    post: str = Field(description="Ready to paste: at most 2,000 characters, no mentions.")
    characters: int
    options: list[HazardPollOptionOut]


@api.get(
    "/mass-hazards",
    response={200: dict, 304: None, 403: ErrorOut, 429: ErrorOut, 500: ErrorOut},
    summary="The approved Mass Ride hazards, as GeoJSON (the Mass Ride map's side rails)",
)
@decorate_view(ratelimit.rate_limited(ratelimit.MASS_HAZARDS), same_site_only, errors_as_json)
def mass_hazard_layer(request, response: HttpResponse):
    """Public and cacheable: the level, its words, the reason and the road's name of each
    approved hazard, and the road piece's line. Nothing about who reported it."""
    from . import mass_hazards

    body, etag = mass_hazards.approved_layer()
    from .stress_tiles import _matches

    if _matches(request, etag):
        answer = HttpResponse(status=304)
    else:
        answer = JsonResponse(body, content_type="application/geo+json")
    answer["ETag"] = etag
    answer["Cache-Control"] = f"public, max-age={MASS_HAZARDS_MAX_AGE_S}"
    return answer


@api.post(
    "/mass-hazards",
    response={200: SuggestionCreatedOut, **SUGGESTION_RESPONSES},
    summary="Mark a road piece Caution or Warning for Mass Rides (a rider the settings allow)",
)
@decorate_view(*SUGGEST_WRITE)
def mass_hazard_create(request, body: MassHazardIn, response: HttpResponse):
    from . import mass_hazards, stress_edits

    try:
        hazard = mass_hazards.create(
            request.user, body.osm_way_id, body.lat, body.lon, body.level, body.reason
        )
    except stress_edits.EditRefused as refused:
        return _stress_error(refused.status, refused.message, refused.field, refused.code)
    _private(response)
    return Status(
        200,
        {
            "id": hazard.pk,
            "message": "Thanks. Your hazard report was sent to the map's admins. Nothing "
            "changes on the Mass Ride map until one of them reviews it.",
        },
    )


@api.get(
    "/mass-hazards/open",
    response={200: MassHazardListOut, **SUGGESTION_RESPONSES},
    summary="The hazard reports waiting for review (instance admin)",
)
@decorate_view(
    instance_admin_only(audited=False),
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def mass_hazard_list(request, response: HttpResponse):
    from django.middleware.csrf import get_token

    from . import mass_hazards

    get_token(request)
    _private(response)
    return Status(200, {"hazards": [mass_hazards.summary(h) for h in mass_hazards.open_reports()]})


@api.post(
    "/mass-hazards/{hazard_id}/approve",
    response={200: SuggestionDoneOut, **SUGGESTION_RESPONSES},
    summary="Approve a hazard report now: on the Mass Ride map at once (instance admin)",
)
@decorate_view(*REVIEW_WRITE)
def mass_hazard_approve(request, hazard_id: int, body: UndoIn, response: HttpResponse):
    from . import mass_hazards, stress_edits

    try:
        hazard = mass_hazards.approve(request.user, hazard_id)
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    road = hazard.road_name or "The road"
    return Status(
        200,
        {
            "id": hazard.pk,
            "status": hazard.status,
            "message": f"Approved. {road} is marked {hazard.get_level_display()} on the Mass "
            "Ride map now.",
        },
    )


@api.post(
    "/mass-hazards/{hazard_id}/delete",
    response={200: SuggestionDoneOut, **SUGGESTION_RESPONSES},
    summary="Delete a hazard report (instance admin)",
)
@decorate_view(*REVIEW_WRITE)
def mass_hazard_delete(request, hazard_id: int, body: UndoIn, response: HttpResponse):
    from . import mass_hazards, stress_edits

    try:
        hazard = mass_hazards.delete(request.user, hazard_id)
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    return Status(200, {"id": hazard.pk, "status": hazard.status, "message": "Deleted."})


@api.post(
    "/mass-hazards/{hazard_id}/discord",
    response={200: HazardDiscordPostOut, **SUGGESTION_RESPONSES},
    summary="Send a hazard report to Discord: the poll to paste, and the report marked sent",
)
@decorate_view(*REVIEW_WRITE)
def mass_hazard_discord(request, hazard_id: int, body: UndoIn, response: HttpResponse):
    from . import mass_hazards, stress_edits

    try:
        hazard, post = mass_hazards.send_to_discord(
            request.user, hazard_id, request.build_absolute_uri("/")
        )
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    return Status(
        200,
        {
            "id": hazard.pk,
            "status": hazard.status,
            "post": post.text,
            "characters": len(post.text),
            "options": [
                {"letter": o.letter, "label": o.label, "level": o.level} for o in post.options
            ],
        },
    )


# ---- Rider suggestions for junctions (OWNER-DECISIONS 232; core.junction_suggestions) ----


class JunctionAtOut(Schema):
    lon: float = Field(description="The junction's node, never the spot asked about.")
    lat: float
    name: str = Field(description='"Oak Street and Elm Street", or "An unnamed junction".')
    roads: list[str]


class JunctionSuggestionIn(Schema):
    model_config = ConfigDict(extra="forbid")

    lat: StrictFloat = Field(ge=-90, le=90, description="A spot at the junction; not stored.")
    lon: StrictFloat = Field(ge=-180, le=180)
    level: StrictInt | None = Field(
        default=None, description="2 easy, 3 takes patience, 4 hard, 5 Avoid; or null."
    )
    direction: Literal["more", "less"] | None = Field(
        default=None, description="More or less dangerous than shown; or null."
    )
    shown: Literal["none", "orange", "red", "avoid"] | None = Field(
        default=None, description="The marker the rider's route showed there, if any."
    )
    reason: str = Field(max_length=2000, description="Required, at most 500 characters.")


class JunctionSuggestionOut(Schema):
    id: int
    junction: str
    lat: float
    lon: float
    current_level: int
    current_words: str
    level: int
    words: str
    direction: Literal["more", "less"] | None = None
    reason: str
    status: Literal["pending", "sent_to_discord"]
    created_at: str
    sent_at: str | None = None
    # Approved Avoid junctions Approve now would withdraw there; the review warns first.
    withdraws_avoid: int = 0


class JunctionSuggestionListOut(Schema):
    suggestions: list[JunctionSuggestionOut]


@api.get(
    "/junction-suggestions/at",
    response={200: JunctionAtOut, **SUGGESTION_RESPONSES},
    summary="The junction nearest a spot, for a rider the settings allow to suggest",
)
@decorate_view(
    suggester_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def junction_at(request, lat: float, lon: float, response: HttpResponse):
    from django.middleware.csrf import get_token

    from . import junction_suggestions, stress_edits

    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return _stress_error(400, "That spot is not on the map.", "lat")
    try:
        node = junction_suggestions.locate(lat, lon)
    except stress_edits.EditRefused as refused:
        return _stress_error(refused.status, refused.message, refused.field, refused.code)
    get_token(request)
    _private(response)
    return Status(
        200, {"lon": node.lon, "lat": node.lat, "name": node.name, "roads": list(node.roads)}
    )


@api.post(
    "/junction-suggestions",
    response={200: SuggestionCreatedOut, **SUGGESTION_RESPONSES},
    summary="Suggest a junction's danger level (a rider the settings allow)",
)
@decorate_view(*SUGGEST_WRITE)
def junction_suggestion_create(request, body: JunctionSuggestionIn, response: HttpResponse):
    from . import junction_suggestions, stress_edits

    try:
        suggestion = junction_suggestions.create(
            request.user,
            body.lat,
            body.lon,
            body.level,
            body.direction or "",
            body.shown,
            body.reason,
        )
    except stress_edits.EditRefused as refused:
        return _stress_error(refused.status, refused.message, refused.field, refused.code)
    _private(response)
    return Status(
        200,
        {
            "id": suggestion.pk,
            "message": f"Thanks. Your suggestion for {suggestion.name} was sent to the map's "
            "admins. Nothing changes on the map until one of them reviews it.",
        },
    )


@api.get(
    "/junction-suggestions/open",
    response={200: JunctionSuggestionListOut, **SUGGESTION_RESPONSES},
    summary="The junction suggestions waiting for review (instance admin)",
)
@decorate_view(
    instance_admin_only(audited=False),
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
def junction_suggestion_list(request, response: HttpResponse):
    from django.middleware.csrf import get_token

    from . import junction_suggestions

    get_token(request)
    _private(response)
    return Status(
        200,
        {
            "suggestions": [
                junction_suggestions.summary(s) for s in junction_suggestions.open_suggestions()
            ]
        },
    )


@api.post(
    "/junction-suggestions/{suggestion_id}/approve",
    response={200: SuggestionDoneOut, **SUGGESTION_RESPONSES},
    summary="Approve a junction suggestion now: the next plan uses it (instance admin)",
)
@decorate_view(*REVIEW_WRITE)
def junction_suggestion_approve(request, suggestion_id: int, body: UndoIn, response: HttpResponse):
    from . import junction_suggestions, stress_edits

    try:
        suggestion = junction_suggestions.approve(request.user, suggestion_id)
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    if suggestion.target_level == junction_suggestions.AVOID:
        rated = "now rated Avoid"
    else:
        words = junction_suggestions.LEVEL_WORDS[suggestion.target_level]
        rated = f"now rated {words[0].lower()}{words[1:]}"
    return Status(
        200,
        {
            "id": suggestion.pk,
            "status": suggestion.status,
            "message": f"Approved. {suggestion.name} is {rated}. "
            "Routes planned from now on use it.",
        },
    )


@api.post(
    "/junction-suggestions/{suggestion_id}/delete",
    response={200: SuggestionDoneOut, **SUGGESTION_RESPONSES},
    summary="Delete a junction suggestion (instance admin)",
)
@decorate_view(*REVIEW_WRITE)
def junction_suggestion_delete(request, suggestion_id: int, body: UndoIn, response: HttpResponse):
    from . import junction_suggestions, stress_edits

    try:
        suggestion = junction_suggestions.delete(request.user, suggestion_id)
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    return Status(200, {"id": suggestion.pk, "status": suggestion.status, "message": "Deleted."})


@api.post(
    "/junction-suggestions/{suggestion_id}/discord",
    response={200: DiscordPostOut, **SUGGESTION_RESPONSES},
    summary="Send a junction suggestion to Discord: the poll to paste, and it is marked sent",
)
@decorate_view(*REVIEW_WRITE)
def junction_suggestion_discord(request, suggestion_id: int, body: UndoIn, response: HttpResponse):
    from . import junction_suggestions, stress_edits

    try:
        suggestion, post = junction_suggestions.send_to_discord(
            request.user, suggestion_id, request.build_absolute_uri("/")
        )
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    return Status(
        200,
        {
            "id": suggestion.pk,
            "status": suggestion.status,
            "post": post.text,
            "characters": len(post.text),
            "options": [
                {"letter": o.letter, "label": o.label, "tier": o.tier} for o in post.options
            ],
        },
    )


# ---- Closures a reviewer entered or confirmed (v0.7.0 closures; core.reviewed_closures) ----
#
# A reviewer (an instance admin, or a reviewer role in a configured Discord server) enters a
# closure from the road panel, or confirms or rejects a rider's report, and ends one early. The
# closures take part in routing and the closure check as a feed's do, credited to the site their
# source link names, or "Confirmed by a RouteMaker reviewer" without one. Every write carries
# the CSRF token and is counted per account.


def reviewer_only(*, audited: bool):
    """A session of an account that may review closures, or 401 / 403."""

    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            from . import reviewed_closures

            if not signed_in(request):
                return _stress_error(401, "Sign in to review closures.", code="signed_out")
            if not reviewed_closures.may_review(request.user):
                if audited:
                    _refused(request, request.user, "not a reviewer")
                doing = "enter a closure" if audited else "review closures"
                return _stress_error(
                    403, f"Only a RouteMaker reviewer can {doing}.", code="not_reviewer"
                )
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


CLOSURE_REVIEW_WRITE = (
    ratelimit.user_rate_limited(ratelimit.SUGGEST_REVIEW_WRITES),
    csrf_protected,
    reviewer_only(audited=True),
    json_body_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)
CLOSURE_REVIEW_READ = (
    reviewer_only(audited=False),
    same_site_editor,
    ratelimit.rate_limited(ratelimit.STRESS_EDIT_CLIENT),
    errors_as_json,
)


class ReviewedClosureIn(Schema):
    model_config = ConfigDict(extra="forbid")

    osm_way_ids: list[StrictInt] | None = Field(
        default=None, description="The road pieces closed (at most 40), or a drawn `line`."
    )
    line: list[list[float]] | None = Field(
        default=None, description="A drawn stretch, [[lon, lat], ...], in place of the ways."
    )
    reason: str = Field(max_length=500, description="Required, at most 500 characters.")
    start: str | None = Field(default=None, description="The first day, YYYY-MM-DD (today).")
    end: str | None = Field(
        default=None, description="The last day, YYYY-MM-DD; none: until a reviewer ends it."
    )
    url: str = Field(default="", max_length=500, description="The source's link, optional.")
    # default=True (closed on foot unless the reviewer says not): Claude's default, not measured.
    on_foot: bool = Field(
        default=True,
        description="Closed to people on foot too (Run and Walk route round it); false for a"
        " road closed to traffic whose sidewalk stays open.",
    )
    agent_key: str = Field(
        default="",
        max_length=100,
        description="An agent's closure only: the agency alert it follows. With no `end`, it"
        " lasts one day until extended (core.reviewed_closures, Agent closures).",
    )
    winter: bool = Field(default=False, description="Closed only because it is winter.")


class ClosureExtendIn(Schema):
    model_config = ConfigDict(extra="forbid")

    end: str | None = Field(
        default=None,
        description="The new last day, YYYY-MM-DD (the region's tomorrow); one the closure"
        " lasts to already leaves it as it is.",
    )


class ClosureConfirmIn(Schema):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(
        default="", max_length=500, description="The report's fixed reasons where empty."
    )
    start: str | None = None
    end: str | None = None
    url: str = Field(default="", max_length=500)
    # default=True (closed on foot unless the reviewer says not): Claude's default, not measured.
    on_foot: bool = Field(
        default=True,
        description="Closed to people on foot too (Run and Walk route round it); false for a"
        " road closed to traffic whose sidewalk stays open.",
    )


class ReviewedClosureOut(Schema):
    id: int
    road: str
    osm_way_ids: list[int]
    reason: str
    start: str | None
    end: str | None
    url: str | None
    when_text: str
    from_report: bool
    point: list[float] | None
    agent_key: str | None = None
    winter: bool = False


class ClosureReportOut(Schema):
    id: int
    osm_way_id: int
    road: str
    reason: str
    reason_fixed: str = Field(description="The one-tap reasons' words only: the form's start.")
    lat: float
    lon: float
    created_at: str


class ClosureReviewOut(Schema):
    closures: list[ReviewedClosureOut]
    reports: list[ClosureReportOut]


class ClosureDoneOut(Schema):
    id: int
    message: str


class ClosureStretchOut(Schema):
    name: str
    osm_way_ids: list[int]
    pieces: int
    length_m: float
    capped: bool
    expected: str


class ClosureStretchAnswer(Schema):
    stretch: ClosureStretchOut | None


def _closure_said(closure) -> str:
    from . import reviewed_closures

    said = reviewed_closures.summary(closure)
    return (
        f"Closure confirmed: {said['road']}, {said['when_text'][0].lower()}"
        f"{said['when_text'][1:]}. New plans route round it within a minute."
    )


@api.get(
    "/closures/reviewed",
    response={200: ClosureReviewOut, **SUGGESTION_RESPONSES},
    summary="The closures reviewers confirmed, in force or to come, and riders' reports (reviewer)",
)
@decorate_view(*CLOSURE_REVIEW_READ)
def reviewed_closures_list(request, response: HttpResponse):
    from django.middleware.csrf import get_token

    from . import reviewed_closures

    get_token(request)
    _private(response)
    return Status(
        200,
        {
            "closures": [
                reviewed_closures.summary(c)
                for c in reviewed_closures.live_rows().order_by("start", "pk")
            ],
            "reports": [
                reviewed_closures.report_summary(r) for r in reviewed_closures.open_reports()
            ],
        },
    )


@api.get(
    "/closures/stretch/{osm_way_id}",
    response={200: ClosureStretchAnswer, **SUGGESTION_RESPONSES},
    summary="The named stretch a road piece is in, for Mark closed's extent choice (reviewer)",
)
@decorate_view(*CLOSURE_REVIEW_READ)
def reviewed_closure_stretch(request, osm_way_id: int, response: HttpResponse):
    from . import stress_edits

    try:
        stretch = stress_edits.stretch_state(osm_way_id)
    except stress_edits.EditRefused as refused:
        return _stress_error(refused.status, refused.message, refused.field, refused.code)
    _private(response)
    return Status(200, {"stretch": stretch})


@api.post(
    "/closures/reviewed",
    response={201: ClosureDoneOut, **SUGGESTION_RESPONSES},
    summary="Enter a closure: road pieces or a drawn line, reason, dates, source (reviewer)",
)
@decorate_view(*CLOSURE_REVIEW_WRITE)
def reviewed_closure_create(request, body: ReviewedClosureIn, response: HttpResponse):
    from . import reviewed_closures, stress_edits

    try:
        closure = reviewed_closures.create(
            request.user,
            way_ids=body.osm_way_ids,
            reason=body.reason,
            start=body.start,
            end=body.end,
            url=body.url,
            line=body.line,
            on_foot=body.on_foot,
            agent_key=body.agent_key,
            winter=body.winter,
        )
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    return Status(201, {"id": closure.pk, "message": _closure_said(closure)})


@api.post(
    "/closures/reviewed/{closure_id}/extend",
    response={200: ClosureDoneOut, **SUGGESTION_RESPONSES},
    summary="Move a confirmed closure's last day on (reviewer; an agent's while its alert stays)",
)
@decorate_view(*CLOSURE_REVIEW_WRITE)
def reviewed_closure_extend(
    request, closure_id: int, body: ClosureExtendIn, response: HttpResponse
):
    from . import reviewed_closures, stress_edits

    try:
        closure = reviewed_closures.extend(request.user, closure_id, body.end)
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)

    if closure.end is None:
        said = "Closed until a reviewer ends it."
    else:
        last = (
            closure.end.astimezone(time_zones.zone_of(closure.lines[0])) - timedelta(seconds=1)
        ).date()
        at_least = "at least " if closure.open_ended else ""
        said = f"Closed {at_least}through {last.isoformat()}."
    return Status(200, {"id": closure.pk, "message": said})


@api.post(
    "/closures/reviewed/{closure_id}/end",
    response={200: ClosureDoneOut, **SUGGESTION_RESPONSES},
    summary="End a confirmed closure now (reviewer)",
)
@decorate_view(*CLOSURE_REVIEW_WRITE)
def reviewed_closure_end(request, closure_id: int, body: UndoIn, response: HttpResponse):
    from . import reviewed_closures, stress_edits

    try:
        closure = reviewed_closures.end_now(request.user, closure_id)
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    road = closure.road or "The drawn stretch"
    return Status(200, {"id": closure.pk, "message": f"Ended. {road} is open again for new plans."})


@api.post(
    "/closures/reports/{report_id}/confirm",
    response={201: ClosureDoneOut, **SUGGESTION_RESPONSES},
    summary="Confirm a rider's closure report: the closure on its road piece (reviewer)",
)
@decorate_view(*CLOSURE_REVIEW_WRITE)
def closure_report_confirm(request, report_id: int, body: ClosureConfirmIn, response: HttpResponse):
    from . import reviewed_closures, stress_edits

    try:
        closure = reviewed_closures.confirm_report(
            request.user, report_id, body.reason, body.start, body.end, body.url, body.on_foot
        )
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    return Status(201, {"id": closure.pk, "message": _closure_said(closure)})


@api.post(
    "/closures/reports/{report_id}/reject",
    response={200: ClosureDoneOut, **SUGGESTION_RESPONSES},
    summary="Reject a rider's closure report (reviewer)",
)
@decorate_view(*CLOSURE_REVIEW_WRITE)
def closure_report_reject(request, report_id: int, body: UndoIn, response: HttpResponse):
    from . import reviewed_closures, stress_edits

    try:
        report = reviewed_closures.reject_report(request.user, report_id)
    except stress_edits.EditRefused as refused:
        return _edit_refusal(request, refused)
    _private(response)
    return Status(200, {"id": report.pk, "message": "Rejected. The report is deleted."})


# ---- Review: the instance admin's queue of roads to rule on (core.stress_review) ----
#
# GET /api/review/queues, /api/review/items, /api/review/map, /api/review/road/{way} and
# /api/review/rulings; POST /api/review/rulings and /api/review/rulings/{id}/undo. Instance admins
# only (401 signed out, 403 otherwise), with the editor's guards on the writes. What is listed here
# may carry ratings whose public use is pending (agency_lts.PENDING_AGENCIES): it is never cached
# and never reaches a rider.

REVIEW_QUEUES = Literal[
    "rebuild",
    "disagreement",
    "sidepath",
    "narrow_rural",
    "works_closure",
    "rematch",
    "painted_lane",
    "dc_no_bike",
    "facts_changed",
]


class ReviewAnyOut(Schema):
    """The answer as `core.stress_review` builds it (queues, items, features or rulings)."""

    model_config = ConfigDict(extra="allow")


class ReviewItemsIn(Schema):
    queue: REVIEW_QUEUES = "rebuild"
    kind: str = Field(default="", max_length=40)
    source: str = Field(default="", max_length=40)
    area: str = Field(default="", max_length=200)
    open_only: bool = Field(default=True, description="Only roads with no ruling yet.")
    page: int = Field(default=1, ge=1, le=100000)
    per_page: int = Field(default=25, ge=1, le=100)
    way: int | None = Field(default=None, description="One road (a tap on Review's map).")


class ReviewMapIn(Schema):
    queues: str = Field(
        default="rebuild,disagreement",
        max_length=200,
        description="The lists to draw, comma-separated (Review's map switches).",
    )
    west: float = Field(ge=-180, le=180)
    south: float = Field(ge=-90, le=90)
    east: float = Field(ge=-180, le=180)
    north: float = Field(ge=-90, le=90)
    zoom: float = Field(ge=0, le=24, description="Below 10 count badges; below 13 simplified.")


class ReviewNextIn(Schema):
    lists: str = Field(default="", max_length=200, description="The lists to go through, in order.")
    queue: REVIEW_QUEUES = "rebuild"
    way: int | None = Field(default=None, description="The road open now, if any.")
    direction: int = Field(default=1, ge=-1, le=1, description="1: after it; -1: before it.")
    open_only: bool = Field(default=True, description="Only roads with no ruling yet.")
    wrap: bool = Field(default=True, description="Past the last list, round to the first.")


def _review_lists(text: str) -> list[str]:
    from typing import get_args

    known = set(get_args(REVIEW_QUEUES))
    return [q for q in (part.strip() for part in text.split(",")) if q in known]


class ReviewRoadIn(Schema):
    queue: REVIEW_QUEUES | None = Field(
        default=None, description="rebuild: the facts of the build waiting in staging as well."
    )


class ReviewRulingIn(Schema):
    model_config = ConfigDict(extra="forbid")

    queue: REVIEW_QUEUES
    osm_way_ids: list[StrictInt] = Field(min_length=1, max_length=200)
    decision: Literal["accept", "reject", "set"]
    step: StrictFloat | None = Field(
        default=None, description="Change LTS: 1 to 5 by halves (5 is Avoid)."
    )
    reason: str = Field(default="", max_length=2000, description="Private; optional.")
    source: str | None = Field(
        default=None,
        max_length=40,
        description="Change LTS to the level this listed source holds; the evidence names it.",
    )


class ReviewRulingsIn(Schema):
    queue: REVIEW_QUEUES | None = None


REVIEW_RESPONSES = {200: ReviewAnyOut, **SUGGESTION_RESPONSES}

# Review's own counts (ratelimit.REVIEW_READS, REVIEW_RULINGS, REVIEW_RULINGS_CLIENT), never the
# road panel's editor's: browsing a list by keyboard reads fast, and a long review never spends
# the admin's editing budget.
REVIEW_READ = (
    ratelimit.rate_limited(ratelimit.REVIEW_READS),
    instance_admin_only(audited=False, doing="use Review"),
    same_site_editor,
    errors_as_json,
)
REVIEW_RULING_WRITE = (
    ratelimit.user_rate_limited(ratelimit.REVIEW_RULINGS),
    csrf_protected,
    instance_admin_only(audited=True, doing="use Review"),
    json_body_only,
    same_site_editor,
    ratelimit.rate_limited(ratelimit.REVIEW_RULINGS_CLIENT),
    errors_as_json,
)


def _review_answer(body: dict) -> JsonResponse:
    return _private(JsonResponse(body))


@api.get("/review/queues", response=REVIEW_RESPONSES, summary="Review's queues (instance admin)")
@decorate_view(*REVIEW_READ)
def review_queues(request):
    from django.middleware.csrf import get_token

    from . import stress_review

    get_token(request)
    return _review_answer({"queues": stress_review.queue_summary()})


@api.get("/review/items", response=REVIEW_RESPONSES, summary="A page of a queue (instance admin)")
@decorate_view(*REVIEW_READ)
def review_items(request, params: Query[ReviewItemsIn]):
    from . import stress_review

    return _review_answer(
        stress_review.page(
            params.queue,
            kind=params.kind,
            source=params.source,
            area=params.area,
            open_only=params.open_only,
            number=params.page,
            size=params.per_page,
            way=params.way,
        )
    )


@api.get(
    "/review/map",
    response=REVIEW_RESPONSES,
    summary="The listed roads in a view, for Review's map (instance admin)",
)
@decorate_view(*REVIEW_READ)
def review_map(request, params: Query[ReviewMapIn]):
    from . import stress_review

    # A view's roads only, at most stress_review.MAP_CAP; badges far out, simplified lines below
    # a street's zoom, both read from what was made when the lists were computed.
    box = (params.west, params.south, params.east, params.north)
    refusal = stress_review.view_refusal(*box, params.zoom)
    if refusal:
        return _private(JsonResponse({"error": refusal}, status=400))
    return _review_answer(stress_review.map_view(_review_lists(params.queues), box, params.zoom))


@api.get(
    "/review/next",
    response=REVIEW_RESPONSES,
    summary="The next road in the lists' order: Next discrepancy, Previous and Next road",
)
@decorate_view(*REVIEW_READ)
def review_next(request, params: Query[ReviewNextIn]):
    from . import stress_review

    found = stress_review.next_road(
        _review_lists(params.lists),
        params.queue,
        params.way,
        direction=1 if params.direction >= 0 else -1,
        open_only=params.open_only,
        wrap=params.wrap,
    )
    return _review_answer({"next": found})


@api.get(
    "/review/road/{osm_way_id}",
    response=REVIEW_RESPONSES,
    summary="The facts behind a road's rating and its history (instance admin)",
)
@decorate_view(*REVIEW_READ)
def review_road(request, osm_way_id: int, params: Query[ReviewRoadIn]):
    from . import stress_review

    return _review_answer(stress_review.road_detail(osm_way_id, params.queue or ""))


@api.get(
    "/review/street-photo",
    response={200: StreetPhotoOut, 204: None, **SUGGESTION_RESPONSES},
    summary="The road panel's street photo, for Review's rows and cards (instance admin)",
)
@decorate_view(*REVIEW_READ)
def review_street_photo(request, params: Query[StreetPhotoIn]):
    """The road panel's own lookup (core.street_photo), counted in Review's reads: a list shows a
    photo a row. Its image is the panel's own path (GET /api/street-photo/image/{id})."""
    from . import street_photo

    found = street_photo.client.photo(params.lon, params.lat, params.way)
    if found is None:
        return _private(HttpResponse(status=204))
    return _review_answer(found)


@api.get("/review/rulings", response=REVIEW_RESPONSES, summary="Recent rulings (instance admin)")
@decorate_view(*REVIEW_READ)
def review_rulings(request, params: Query[ReviewRulingsIn]):
    from . import stress_review

    return _review_answer({"rulings": stress_review.recent_rulings(params.queue)})


@api.post("/review/rulings", response=REVIEW_RESPONSES, summary="Rule on roads (instance admin)")
@decorate_view(*REVIEW_RULING_WRITE)
def review_rule(request, body: ReviewRulingIn):
    from . import stress_edits, stress_review

    try:
        made, refused = stress_review.rule(
            request.user,
            body.queue,
            body.osm_way_ids,
            body.decision,
            step=body.step,
            reason=body.reason,
            source=body.source,
        )
    except stress_edits.EditRefused as refusal:
        return _edit_refusal(request, refusal)
    generation = max((r.edit.generation for r in made if r.edit_id), default=None)
    # A road a stretch (every way of it is ruled, each its own row) or a way alone.
    count = len({r.stretch or r.osm_way_id for r in made})
    message = f"{count} road{'s' if count != 1 else ''} ruled" + (
        f"; {len(refused)} could not be: {refused[0]['error']}" if refused else "."
    )
    return _review_answer(
        {
            "rulings": [stress_review.ruling_out(r) for r in made],
            "refused": refused,
            "generation": generation,
            "message": message,
        }
    )


@api.post(
    "/review/rulings/{ruling_id}/undo",
    response=REVIEW_RESPONSES,
    summary="Undo a ruling within 30 minutes (instance admin)",
)
@decorate_view(*REVIEW_RULING_WRITE)
def review_undo(request, ruling_id: int, body: UndoIn):
    from . import stress_edits, stress_review

    try:
        ruling, generation = stress_review.undo(request.user, ruling_id)
    except stress_edits.EditRefused as refusal:
        return _edit_refusal(request, refusal)
    return _review_answer(
        {"ruling": stress_review.ruling_out(ruling), "generation": generation, "message": "Undone."}
    )
