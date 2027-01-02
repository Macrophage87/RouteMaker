"""One route, planned through the preset's Valhalla variant, with its stats.

The request path PLAN.md's Deployment section describes: a routing call plus
database queries, synchronous, nothing saved. A signed-out plan is not stored
anywhere (owner decision of 2026-09-26), and nothing here writes.

Three calls per leg set at most:

1. `/route` on the preset's variant with the preset's costing options, which
   gives the shape, distance, moving time and - with `elevation_interval` -
   an evenly spaced elevation profile.
2. `/trace_attributes` on each leg's shape, to the same variant and costing
   (PLAN, Stats source: tracing a Mass Ride route against the standard variant
   would return edges that route could not have used), with
   `shape_match: edge_walk` and a `map_snap` fallback. It gives each edge's OSM
   way id and length.
3. One query joining those edges to the live segment table, for the stress
   breakdown.

The join follows PLAN's Stats source: by `edge.way_id` plus position, so that an
edge spanning several segments of one way has its length apportioned between
them. Each edge is cut at its shape vertices, each piece goes to the nearest
segment of the same way, and the edge's reported length is shared between its
pieces in proportion to their ground length. Pieces are per traversal, so a
route that rides the same way twice counts it twice (PLAN: the out-and-back
fixture). A way with no segment row, and any leg the router refused to trace
by both matches, counts as "unknown" rather than being guessed at; a router
that stops answering mid-trace is a 502 like any other.

That is a deviation from PLAN's Stats source in one respect, recorded in the
handoff: the plan asks for "linear overlap of the edge shape against stored
segment geometry", and what is here is the nearest same-way segment to each
piece's midpoint. The two agree wherever a piece lies along one segment, which
is nearly every piece - the promoted build has 1,357,800 segments on 1,341,939
ways - and differ only for a piece that straddles a segment boundary, whose
length all goes to the segment nearer its middle instead of being split there.

Every request has one time budget, `PLAN_BUDGET_S` (`LONG_PLAN_BUDGET_S` for a
long ride), counted from when Django's first middleware sees it
(`core.middleware.RequestClockMiddleware`), so the other middleware, the count,
the slots and the answer are inside it.
gunicorn kills a worker at its 100 s timeout and Caddy then answers an empty
502; the budget ends the request well before that. The router calls get the
budget less `ANSWER_RESERVE_S`, kept back for the stress join and the
answer, and each call's socket timeout is the smaller of its per-call limit
and what is left of that. A /route that runs out of it is 503 with
Retry-After; a trace that does leaves its leg, and the legs after it, unknown,
so a route already found is still answered.

Climb and descent come from the route's elevation profile through
`routemaker.measure.elevation_gain`, the same hysteresis definition the
reference-route invariants use, so the number a test asserts and the number a
rider is shown come from one function. Descent is the same definition applied
to the profile turned upside down.
"""

from __future__ import annotations

import bisect
import contextvars
import copy
import dataclasses
import functools
import hashlib
import http.client
import itertools
import json
import logging
import math
import threading
import time
import urllib.error
import urllib.request
import weakref
from array import array
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import FIRST_EXCEPTION, Future
from concurrent.futures import wait as wait_futures
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from struct import pack
from types import MappingProxyType

from django.conf import settings
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from pipeline.schema import (
    HAZARD_COLUMN,
    MASS_WIDTH_COLUMN,
    MTB_NAME_COLUMN,
    MTB_ONLY_COLUMN,
    ROADSIDE_COLUMN,
    ROUGH_COLUMN,
    SCENIC_COLUMN,
    SIDEPATH_NAME_COLUMN,
    STRESS_HALF_COLUMN,
    TRAIL_BLAZE_COLUMN,
    TRAIL_NAME_COLUMN,
    TRAIL_RUN_COLUMN,
    WALKERS_COLUMN,
    validate_schema_name,
)
from pipeline.variants import PAVED_GRAPHS as PAVED_VARIANTS
from pipeline.variants import WEEKEND_GRAPHS as WEEKEND_VARIANTS
from pipeline.variants import Variant
from routemaker import avoid_junctions as avoid_rules
from routemaker import (
    calm,
    circleparks,
    climbs,
    describe,
    flow,
    grade_stress,
    hazards,
    hill_cost,
    ice_spots,
    intersections,
    junction_delay,
    mass_route,
    mdot_aadt,
    mtbmode,
    restricted_sites,
    ridetime,
    sidepath_crossings,
    sidewalks,
    steep_grades,
    time_marks,
    trace_junctions,
    trace_match,
    trace_windows,
    unnamed,
    walk_shared,
    zoo,
)
from routemaker import detour as detour_rules
from routemaker import plowed as plowed_rules
from routemaker import profile as profile_rules
from routemaker import sidewalks as sidewalk_rules
from routemaker.facility import FACILITIES, SHARED_SIDEWALK_PREFIX
from routemaker.geo import (
    Point,
    bearing,
    bearing_delta,
    bearing_lonlat,
    haversine,
    haversine_lonlat,
)
from routemaker.lang import t
from routemaker.massflow import band_of
from routemaker.measure import elevation_gain

from . import (
    avoid_junctions,
    barriers,
    beside_roads,
    easy_mtb,
    ferries,
    held_busy,
    junction_raters,
    mass_hazards,
    mass_rails,
    mtb,
    novice_walks,
    parallel,
    presets,
    route_cache,
    route_hazards,
    route_scenic,
    router_memo,
    segment_info,
    street_front,
    timing,
    trail_blazes,
    trail_touch,
    trail_words,
    walk_turns,
)
from . import workzones as work_zones

logger = logging.getLogger(__name__)

# Metres between elevation samples. 3DEP at 1 arc-second is about 30 m on the
# ground here, so a finer interval samples the same cell twice.
ELEVATION_INTERVAL_M = 30
# The rider's stops are matched to every way within this many metres of where they
# were put, and the router takes the one the route costs least from (Valhalla's
# location `radius`), rather than only the nearest. A stop put on the Fairfax County
# Parkway Trail lies 4.5 m from a ramp and 5.9 m from the trail; matched to the ramp
# alone, the route left the trail for 0.6 mi of the Avoid-rated parkway to reach it
# (Stephen, 2026-10-11).
STOP_RADIUS_M = 15
# A via point is matched to the way it sits on alone (the router's nearest way, `radius` 0),
# not the cheapest within STOP_RADIUS_M: a via the rider drops on a road beside a trail means
# that road, and the cheapest way near it was the trail (Stephen, 2026-11-16: "When there's a
# road that parallels a trail, it's currently difficult to have it prefer the road on that
# stretch"). A via only shapes the route, so the ramp-beside-a-trail case above is a stop's.
# A via on a last-resort sidewalk is asked on the bike way or the street beside it instead
# (`street_front.kerb_point`), unless the rider pinned it with Exact spot (Stephen, 2026-12-14:
# "Exact spot to pin, given that there's now an override"); a via on a road stays on that road.
VIA_RADIUS_M = 0

# The whole request's budget, from its arrival to its answer. gunicorn's
# --timeout is 100 s (GUNICORN_TIMEOUT in docker/api-entrypoint.sh), and this is
# an answer well inside it rather than a killed worker.
PLAN_BUDGET_S = 40

# Of each budget, the seconds no router call may use: the stress join over the
# traced pieces and the serialised answer. For a long route with the host
# loaded the two together took about 3 s (review round 3).
ANSWER_RESERVE_S = 3
# What the answer's own reads of the segment table get once the search has ended, however little
# of the budget is left: a search that used it all left them a few hundred milliseconds, and the
# route found was thrown away for a 503 (Union Station to the Inner Harbor on beta, 2026-12-29,
# half its tries). Never past the longest budget, which gunicorn's timeout allows for, nor for a
# connector call past its own (`long_calm_capped`). Our default, unmeasured; the reads take 1.5
# to 3 s on beta.
ANSWER_READS_S = 15

# How long one router call may take, at most, before the answer is 502; it is
# also never more than what is left of the budget. The plan's latency target
# is p95 under 3 s for a 50-mile preview, but an ordinary plan is up to 150 km
# of straight line: on a loaded host the /route for a 169 km Mass Ride loop
# spanning 141 km took 20.8 s and 23.5 s (review round 3), which a fixed 20 s
# made a 502 with most of the budget unspent. 35 s is nearly all of the 37 s
# the budget leaves the routers, and still lets a trace start after it.
ROUTER_TIMEOUT_S = 35

# A long ride (past 150 km of straight line) has more of both; the owner's
# answer of 2026-09-26 is 50 s in all for a confirmed long ride, where
# ordinary plans keep 40 s. A single long leg is one /route search, and on
# the real routers with the host loaded a cold one - its graph tiles not yet
# in the router's cache - took 43.9 s for Culpeper to Baltimore, 150.4 km of
# straight line and 183 km routed, and the same request 9.5 s warm. Only one
# long ride runs at a time in the whole api (core.ratelimit.
# LONG_ROUTING_IN_FLIGHT), so the longer hold is one worker's. 50 s leaves
# gunicorn's kill (60 s then, 100 s since `LONG_CALM_RIDE_BUDGET_S`) ten seconds or more.
LONG_ROUTER_TIMEOUT_S = 45
LONG_PLAN_BUDGET_S = 50

# A long ride that is also a long calm plan (`long_calm_for`: Trailmaxxing at the top of the
# slider, planned leg by leg) has longer still: the owner, 2026-12-12: Trailmaxxing is what we
# use for long rides, and DC to Richmond (past 150 km of straight line since Virginia was added)
# had no calm search at all. 150 to 200 km of straight line is 13 to 17 legs of
# `legsplit.LEG_TARGET_SPAN_M`, about half again a 30 to 150 km plan's; 90 s is our default,
# unmeasured. Each router call keeps `LONG_ROUTER_TIMEOUT_S`, it still holds the one long slot
# (core.ratelimit.LONG_ROUTING_IN_FLIGHT), and gunicorn's --timeout (100 s) leaves it ten
# seconds. What the search does not reach in it keeps the router's own route, "time" limited
# (`refine.refine_long`).
LONG_CALM_RIDE_BUDGET_S = 90
# The longest budget any plan has, which gunicorn's --timeout must stay ten seconds past.
LONGEST_PLAN_BUDGET_S = max(PLAN_BUDGET_S, LONG_PLAN_BUDGET_S, LONG_CALM_RIDE_BUDGET_S)


# The most a long calm ride's budget may be where a caller must do more work inside the same
# web request after the plan (the connector saves a draft and draws the route after it: #1693,
# `connector.InProcessApi.route`); None: `LONG_CALM_RIDE_BUDGET_S` whole.
_long_calm_cap_s: contextvars.ContextVar[float | None] = contextvars.ContextVar(
    "long_calm_cap_s", default=None
)


@contextmanager
def long_calm_capped(cap_s: float) -> Iterator[None]:
    """Plans made inside give a long calm ride at most `cap_s` (`plan_budget_s`)."""
    token = _long_calm_cap_s.set(cap_s)
    try:
        yield
    finally:
        _long_calm_cap_s.reset(token)


# The plan running here as the calmer-route search's later look (`core.calmer_later`), or the
# plan it follows up, which keeps its final route for it; None on every other plan. Its
# `budget_s` (None on the plan followed up) is the whole plan's budget, and the search's own
# budgets grow with it (`search_scale`); `final` is told the plan's final route.
_follow_up: contextvars.ContextVar = contextvars.ContextVar("follow_up", default=None)


@contextmanager
def following_up(follow_up) -> Iterator[None]:
    """Plans made inside are `follow_up`'s (`core.calmer_later`)."""
    token = _follow_up.set(follow_up)
    try:
        yield
    finally:
        _follow_up.reset(token)


# The connector's `alternatives` on a long trip (Stephen, 2026-12-22): {"done": bool} while asked.
_corridor_options: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "corridor_options", default=None
)
# Claims `done` once a request, against a sibling plan on the pool that shares the dict.
_corridor_claim = threading.Lock()
# The stage's time after the plan, and its latest end from arrival. Our defaults, unmeasured.
CORRIDOR_OPTIONS_S = 20.0
CORRIDOR_OPTIONS_END_S = 75.0
# The share of the stage the router calls take. Our default, unmeasured.
CORRIDOR_OPTIONS_ASK_SHARE = 0.6


@contextmanager
def corridor_options(asked: bool) -> Iterator[None]:
    """Plans made inside answer a long trip's other corridors where `asked` (`_corridor_stage`)."""
    token = _corridor_options.set({"done": False} if asked else None)
    try:
        yield
    finally:
        _corridor_options.reset(token)


# The rider's "ATV trails" switch (the owner, 2026-12-24: "Have a switch, by default off to add
# atv trails too"). The Mountain Bike graph keeps the trails shared with ATVs and dirt bikes open
# as its only toll edges (`pipeline.trail_closures.atv_switched`, lua/graph.lua); every other
# graph closes them. Off, the default, every path search on that graph asks the router's hard
# `exclude_tolls` and keeps its points off them (`_atv_closed`), so no ride enters one, not even
# as a last resort; on, they may be ridden, and a route on one is warned
# (`routemaker.hazards.ATV`). Set for a plan by `atv_trails`; anything planned outside one has
# it off. A graph built before v0.50.0 marks none, and its toll edges are OpenStreetMap's real
# tolls: every search on it is sent as asked (`_atv_marked`).
_atv_trails: contextvars.ContextVar[bool] = contextvars.ContextVar("atv_trails", default=False)
# The graph that keeps them, and the router calls that search for a path on it (not a trace,
# which follows a line it is given, nor a locate).
ATV_GRAPH = "mtb"
ATV_SEARCHES = frozenset({"route", "optimized_route", "sources_to_targets", "isochrone"})


@contextmanager
def atv_trails(on: bool) -> Iterator[None]:
    """Plans made inside may ride the trails shared with ATVs where `on` (`_atv_trails`)."""
    token = _atv_trails.set(bool(on))
    try:
        yield
    finally:
        _atv_trails.reset(token)


# By schema: the live segment table's oid, and whether it has an ATV trail.
_atv_tables: dict[str, tuple[int, bool]] = {}
# The plan's own answer (`plan`), which its router calls on the pool read in place of the
# database; None outside a plan.
_plan_atv_marked: contextvars.ContextVar[bool | None] = contextvars.ContextVar(
    "plan_atv_marked", default=None
)
# The longest the look for one may take, once a table: our default.
ATV_LOOK_S = 2.0
# No graph built before this can mark them (`pipeline.run.new_build_id`): lua/graph.lua's toll
# edges came in just after (#2004).
ATV_FIRST_BUILD = "20261225T010000Z"


def _too_old_for_atv(build: str) -> bool:
    return build < ATV_FIRST_BUILD


def atv_trails_ready() -> bool | None:
    """Whether the Mountain Bike graph served is new enough for the "ATV trails" switch to do
    anything (GET /api/coverage, for the line by the switch); None where it cannot be told."""
    from core.models import ValhallaUpstream

    try:
        rows = ValhallaUpstream.objects.filter(variant=ATV_GRAPH)
        build = rows.values_list("build_id", flat=True).first()
    except Exception:  # noqa: BLE001 - the coverage answer must not fail over it
        logger.warning("the Mountain Bike graph's build could not be read", exc_info=True)
        return None
    return not _too_old_for_atv(build) if build else None


def _atv_marked() -> bool:
    """Whether the Mountain Bike graph's toll edges are the ATV trails and nothing else. The
    served graph's build settles it: every graph since `ATV_FIRST_BUILD` marks them and writes
    every other way toll-free, whatever the live tables say (between a map's files and its
    tables, a new graph can serve over the old tables, which mark none).

    Only where no build is named is the live table read: the rebuild writes
    `bike_access_reason = 'atv'` from the same closure that marks the way `rm:atv` for the graph
    (`trail_closures.atv_switched`). That answer is kept by the table's oid, which a swap or a
    rollback changes.

    The row is written before the routers restart: until they do, a new map's holds are sent
    to the old graph.

    Where the table cannot be read, the last answer for it, or else True: a detour round a toll
    road is safer than an ATV trail the rider left off. Such a plan is not kept."""
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    try:
        # In a context of its own: this is read before the plan's time and cancel watch are set.
        return contextvars.Context().run(_read_atv_marked, schema)
    except Exception:  # noqa: BLE001 - planned all the same
        logger.warning("whether the map marks ATV trails could not be read", exc_info=True)
        known = _atv_tables.get(schema)
        if known is not None:
            return known[1]
        _skipped_for_time()
        return True


def _read_atv_marked(schema: str) -> bool:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT to_regclass(%s)::oid, "
            "(SELECT build_id FROM valhalla_upstream WHERE variant = %s)",
            [f"{schema}.segment", ATV_GRAPH],
        )
        oid, build = cursor.fetchone()
    # No look at the table, which could run out of time or be older than the graph.
    if build:
        return not _too_old_for_atv(build)
    if oid is None:
        return False
    known = _atv_tables.get(schema)
    if known is not None and known[0] == oid:
        return known[1]
    marked = False
    if segment_info.has_columns(schema, MTB_ONLY_COLUMN, "bike_access_reason"):
        with plan_cursor(ATV_LOOK_S) as cursor:
            # Every ATV trail is `mtb_only`, which the ride layer's partial index holds.
            cursor.execute(
                f"SELECT EXISTS (SELECT 1 FROM {schema}.segment "
                f"WHERE {MTB_ONLY_COLUMN} AND bike_access_reason = 'atv')"
            )
            marked = bool(cursor.fetchone()[0])
    _atv_tables[schema] = (oid, marked)
    return marked


# The request's point lists that the router snaps to the graph.
_ATV_POINT_LISTS = ("locations", "sources", "targets")


def _atv_closed(variant: str, endpoint: str, payload: dict) -> dict:
    """The router call as sent: on the Mountain Bike graph with "ATV trails" off, a path search
    that never enters a trail shared with ATVs (`_atv_trails`). Two holds, both needed:
    Valhalla's `exclude_tolls` on the request's costing, which 3.9.1 checks only on a move from
    a toll-free edge onto a toll edge (`CheckExclusions`), and `search_filter.exclude_toll` on
    every point, so no start, stop or end is snapped onto one and follows it from there. Every
    other call, and every call on a graph that marks none (`_atv_marked`), is sent as it is."""
    if variant != ATV_GRAPH or endpoint not in ATV_SEARCHES or _atv_trails.get():
        return payload
    costing = payload.get("costing")
    if not isinstance(costing, str):
        return payload
    marked = _plan_atv_marked.get()
    if not (_atv_marked() if marked is None else marked):
        return payload
    options = dict(payload.get("costing_options") or {})
    options[costing] = {**(options.get(costing) or {}), "exclude_tolls": True}
    sent = {**payload, "costing_options": options}
    for key in _ATV_POINT_LISTS:
        points = payload.get(key)
        if isinstance(points, list):
            sent[key] = [_off_atv(point) for point in points]
    return sent


def _off_atv(point):
    """A point of a path search kept from snapping onto a trail shared with ATVs
    (`_atv_closed`), with any search filter it already has."""
    if not isinstance(point, dict):
        return point
    return {**point, "search_filter": {**(point.get("search_filter") or {}), "exclude_toll": True}}


@dataclass
class _LongSlot:
    """The long slot a request holds (`api._route_answered`): given back once, and only by the
    thread that took it (an advisory lock is its connection's)."""

    release: Callable[[], None] | None
    thread: int = field(default_factory=threading.get_ident)

    def ours(self) -> bool:
        return self.thread == threading.get_ident()

    def give_back(self) -> None:
        give, self.release = self.release, None
        if give is not None:
            give()


_long_slot: contextvars.ContextVar[_LongSlot | None] = contextvars.ContextVar(
    "long_slot", default=None
)


@contextmanager
def long_slot_held(release: Callable[[], None]) -> Iterator[None]:
    """Plans made inside hold the long slot: `release` runs once, before the stage or here."""
    held = _LongSlot(release)
    token = _long_slot.set(held)
    try:
        yield
    finally:
        _long_slot.reset(token)
        held.give_back()


def corridor_options_wanted(points: list, loop: bool, fixed: bool, more_after: bool) -> bool:
    """Whether a plan answers its other corridors: asked and not yet run, past
    `alternates_span_ok`, not a loop, a line followed or the later look.

    A plan holding the long slot gives it back before the stage, so it runs the stage only
    where that is the request's last routing work: on the slot's own thread, and `more_after`
    False (no weekend plan to weigh it against, no Fast candidates after it)."""
    asked = _corridor_options.get()
    held = _long_slot.get()
    return bool(
        asked is not None
        and not asked.get("done")
        and getattr(_follow_up.get(), "against", None) is None
        and (held is None or (held.ours() and not more_after))
        and len(points) == 2
        and not loop
        and not fixed
        and not alternates_span_ok(points)
    )


def _claim_corridor_options() -> bool:
    """Whether this plan is the one to run the stage: True once a request."""
    asked = _corridor_options.get()
    if asked is None:
        return False
    with _corridor_claim:
        if asked["done"]:
            return False
        asked["done"] = True
        return True


def _corridors_busy() -> bool:
    """Whether another plan or Go's route options want the router: the stage gives way."""
    from . import calmer_later

    return calmer_later._others_routing() or calmer_later._options_running()


def _corridor_stage(trip: dict, ctx, started: float, deadline: Deadline):
    """The plan's other corridors (`refine.corridor_first`, `refine.other_corridors`) and the
    deadline to read them by: `CORRIDOR_OPTIONS_S` from now, never past `CORRIDOR_OPTIONS_END_S`
    from arrival or the connector's cap (`long_calm_capped`). An answer whose stage started and
    gave way or ran out of time is not kept in the answer cache (`_skipped_for_time`)."""
    from . import refine

    now = clock()
    end = started + min(CORRIDOR_OPTIONS_END_S, _long_calm_cap_s.get() or math.inf)
    until = min(end, now + CORRIDOR_OPTIONS_S)
    # No time left: no stage, and nothing cut short, so the answer may still be kept.
    if until <= now or not _claim_corridor_options():
        return deadline, []
    # Ordinary low-priority work from here, as the later look: another long plan may start.
    held = _long_slot.get()
    if held is not None:
        held.give_back()
    stage = Deadline(min(end, max(deadline.at, until)), deadline.per_call_s)
    # The segment table's reads may run to the stage's end too (`plan_cursor`).
    _plan_ends.set(max(_plan_ends.get() or 0.0, stage.at))
    ask_until = now + (until - now) * CORRIDOR_OPTIONS_ASK_SHARE
    ctx.corridors = []
    try:
        _kept, info = refine.corridor_first(trip, ctx, _corridors_busy, stop_at=ask_until)
    except PlanCancelled:
        raise
    except DeadlineExceeded:
        _skipped_for_time()
        return stage, []
    logger.info("corridor options: %s", info)
    # Cut short for a reason that passes (the router, time, memory, the worker's one read): the
    # answer is not kept, so the next ask may find the corridors.
    if info.get("limited") in ("busy", "time", "memory", "corridor_read"):
        _skipped_for_time()
    return stage, refine.other_corridors(trip, ctx)


def search_scale() -> float:
    """How many times its usual budget the calm search and the loop's ways back have: the later
    look's budget over the ordinary plan's (`core.calmer_later`), else 1."""
    follow_up = _follow_up.get()
    budget_s = getattr(follow_up, "budget_s", None)
    return max(1.0, budget_s / PLAN_BUDGET_S) if budget_s else 1.0


def plan_budget_s(long_ride: bool, long_calm: bool) -> float:
    """The whole request's budget: the long calm ride's for a long ride planned leg by leg
    (no more than `long_calm_capped` allows, never under the long ride's), the long ride's for
    any other long ride or long calm plan, else the ordinary one; the later look's own where
    this plan is one (`core.calmer_later`)."""
    budget_s = getattr(_follow_up.get(), "budget_s", None)
    if budget_s:
        return float(budget_s)
    if long_ride and long_calm:
        cap_s = _long_calm_cap_s.get()
        if cap_s is None:
            return LONG_CALM_RIDE_BUDGET_S
        # Never below any other long ride's budget: a capped caller keeps what it had before.
        return min(LONG_CALM_RIDE_BUDGET_S, max(LONG_PLAN_BUDGET_S, cap_s))
    if long_ride or long_calm:
        return LONG_PLAN_BUDGET_S
    return PLAN_BUDGET_S


class Pause:
    """Stops `clock` for the work running under it (`pausable`), its pool calls' too, while any
    of them holds it: a search that waits for riders' plans keeps its whole budget."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._holders = 0
        self._since = 0.0
        # Seconds stopped so far, for the caller to say.
        self.stopped_s = 0.0

    def now(self) -> float:
        with self._lock:
            return (self._since if self._holders else time.monotonic()) - self.stopped_s

    @contextmanager
    def hold(self) -> Iterator[None]:
        with self._lock:
            if not self._holders:
                self._since = time.monotonic()
            self._holders += 1
        try:
            yield
        finally:
            with self._lock:
                self._holders -= 1
                if not self._holders:
                    self.stopped_s += time.monotonic() - self._since


_pause: contextvars.ContextVar[Pause | None] = contextvars.ContextVar("pause", default=None)


@contextmanager
def pausable() -> Iterator[Pause]:
    """What runs in here reads a clock the `Pause` can stop (`Pause.hold`, from a cancel watch's
    `check`, which every router call asks first: `watch_cancel`)."""
    pause = Pause()
    token = _pause.set(pause)
    try:
        yield pause
    finally:
        _pause.reset(token)


def clock() -> float:
    """The monotonic clock every budget is read from, less any time it was stopped (`pausable`)."""
    pause = _pause.get()
    return time.monotonic() if pause is None else pause.now()


# PLAN, Time-dependent behavior: requests carry a planning time so conditional
# restrictions are evaluated rather than ignored; type 3 is invariant time,
# which keeps bidirectional A*. The time is the ride-time setting's
# (`routemaker.ridetime`): the owner's three settings of 2026-09-27, the
# weekend one being PLAN's own default of the next Saturday at 9:00.

STRESS_KEYS = ("1", "2", "3", "4", "5", "unknown")
FACILITY_KEYS = (*FACILITIES, "unknown")

# Valhalla's error codes, sorted by what they mean to the person asking.
# No path between the points (442, 443): the one case where a no-trail
# variant's missing crossings are the likely explanation.
NO_PATH_CODES = frozenset({442, 443})
# The code a way refused for its ferry is refused by (`_no_new_ferry`): no path.
NO_PATH_BUT_FERRY = 442
# No routable edge near a location (170, 171): no route, but not for want of a
# crossing.
NO_EDGE_CODES = frozenset({170, 171})
# The 15x family is the service's request limits - too many locations, a path
# over the distance limit (154), too many shape points and so on. The request
# asked for too much, which is the caller's 400. Any other refusal is still
# reported as no route, and logged, because it means this module built a
# request the router does not accept.
REQUEST_LIMIT_CODES = frozenset(range(150, 160))
# The closures' polygons past the router's limits (167: their perimeter, 176: their vertices).
# The plan's own packing keeps under both (`routemaker.workzones.PERIMETER_BUDGET_M`), but where
# the router refuses them anyway the plan is asked again with fewer closures, farthest first,
# never answered no route for it (hunt Q1, 2026-11-08: such a refusal was a plain no route).
EXCLUDE_LIMIT_CODES = frozenset({167, 176})


class RouterUnavailable(Exception):
    """The variant's router did not answer, or answered with a server error."""


class RouterTimedOut(RouterUnavailable):
    """The variant's router was reached and gave no answer inside the call's limit: one slow
    request, which may be this plan's own (a long Gravel ride under load), not a router that
    cannot be reached (`_twin_timed_out`)."""


class RouterRefused(Exception):
    """The router answered 4xx, or 500 with one of its catch-all codes;
    `code` is Valhalla's error_code if it gave one."""

    def __init__(self, status: int, code: int | None, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


class StrayTrails(Exception):
    """A route planned on the off-road graph for a dirt trail a point touches
    (`core.trail_touch`) took dirt trails no point touches: `rings` leave them out, and
    `plan` plans again; `touched` is the trails each point touches, not looked up again."""

    def __init__(self, rings: tuple, touched: tuple[frozenset[int], ...]) -> None:
        super().__init__(f"{len(rings)} dirt trail run(s) no point touches")
        self.rings = rings
        self.touched = touched


# How many times a plan is made again without the dirt trails it found for itself
# (`StrayTrails`) before it is made on the ride type's own graph, the touched trail closed.
STRAY_ROUNDS = 3


class NoRoute(Exception):
    """No route joins these points on this preset's variant.

    `no_path` is true only when the router said there is no path at all, as
    opposed to no road near a point or some other refusal.
    """

    def __init__(self, message: str, no_path: bool = False) -> None:
        super().__init__(message)
        self.no_path = no_path


class StraySideRoute(NoRoute):
    """A side route (a candidate, the way round a junction or through a closure) of such a
    plan takes a dirt trail no point touches: that side route alone is dropped."""


class TooLong(Exception):
    """The router refused the request as beyond one of its limits."""


class DeadlineExceeded(Exception):
    """The request's time budget ran out before the router had answered."""


class PlanCancelled(DeadlineExceeded):
    """The rider replaced this plan with a newer one (POST /api/route/cancel,
    `core.plan_cancel`): its budget is spent at once. A DeadlineExceeded, so every step
    that already gives way for time gives way for it too, and the plan ends without
    another router call (each later `_call` raises it again)."""


# Valhalla's catch-all error codes, one per service stage (src/exceptions.cc).
UNKNOWN_ERROR_CODES = frozenset({199, 299, 499})


def _transport(url: str, payload: dict, timeout: float) -> dict:
    """POST JSON, return JSON. The one place this module touches the network."""
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        try:
            body = json.loads(error.read() or b"{}")
        except (OSError, http.client.HTTPException, ValueError):
            # Unreadable, cut off or not JSON: the status alone decides.
            body = {}
        if not isinstance(body, dict):
            body = {}
        # From 3.6.0 Valhalla answers its catch-all "Unknown" errors (199, 299,
        # 499: an exception it did not classify while serving this request) with
        # 500 rather than 400 (valhalla/valhalla#5359). That is still one
        # request the router could not serve, not a router that is down, so it
        # is a refusal as it was under 3.5.1: read as an outage it would mark a
        # weekend or off-road router down for every rider over one bad request.
        if 400 <= error.code < 500 or (
            error.code == 500 and body.get("error_code") in UNKNOWN_ERROR_CODES
        ):
            raise RouterRefused(
                error.code, body.get("error_code"), str(body.get("error", ""))
            ) from error
        raise RouterUnavailable(f"router answered {error.code}") from error
    except TimeoutError as error:
        raise RouterTimedOut(str(error)) from error
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise RouterTimedOut(str(error)) from error
        raise RouterUnavailable(str(error)) from error
    except (
        ConnectionError,
        # A reply cut off part way (IncompleteRead, BadStatusLine): review api-2.
        http.client.HTTPException,
        ValueError,
    ) as error:
        raise RouterUnavailable(str(error)) from error


@dataclass(frozen=True)
class Deadline:
    """When the request's budget ends (monotonic), and the most one call may take."""

    at: float
    per_call_s: float


# When the plan running in this context must be done (monotonic; `plan` sets it, in a
# context of its own): its segment-table reads run under a statement timeout of what is
# left (`plan_cursor`), so a slow or blocked database ends the plan as its clock does, 503
# with retry advice, not at gunicorn's kill (review speed-9). None outside a plan.
_plan_ends: contextvars.ContextVar[float | None] = contextvars.ContextVar("plan_ends", default=None)
# Seconds a plan's own deadline ends before its budget would end it, for a plan another must
# follow inside the same budget (`_plan_ahead_first`); only that deadline: its clock
# (`started`), and so the half-budget gate, the segment reads and the weekend twin's, are kept.
_deadline_held_s: contextvars.ContextVar[float] = contextvars.ContextVar(
    "deadline_held_s", default=0.0
)
# Postgres's query_canceled, which a statement timeout raises.
QUERY_CANCELED = "57014"


@contextmanager
def plan_cursor(cap_s: float | None = None) -> Iterator:
    """A cursor for one of the plan's own reads of the segment table, under a statement
    timeout of the time the plan has left, or `cap_s` where that is less; a read it cancels
    raises DeadlineExceeded. Outside a plan, a cursor under `cap_s`, or a plain one."""
    # A plan cancelled meanwhile reads no more (as found by a router call's ask: no poll here).
    check_cancel(poll=False)
    ends = _plan_ends.get()
    if ends is None and cap_s is None:
        with connection.cursor() as cursor:
            yield cursor
        return
    left_s = cap_s if ends is None else ends - clock()
    if cap_s is not None:
        left_s = min(left_s, cap_s)
    left_ms = int(left_s * 1000)
    if left_ms <= 0:
        raise DeadlineExceeded("no time left to read the segment table")
    outer = connection.in_atomic_block
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            previous = None
            if outer:
                # Inside a caller's transaction the setting would outlive this read.
                cursor.execute("SELECT current_setting('statement_timeout')")
                previous = cursor.fetchone()[0]
            cursor.execute("SELECT set_config('statement_timeout', %s, true)", [str(left_ms)])
            yield cursor
            if previous is not None:
                cursor.execute("SELECT set_config('statement_timeout', %s, true)", [previous])
    except DatabaseError as error:
        if _canceled(error):
            raise DeadlineExceeded(f"a segment table read ran past {left_ms} ms") from error
        raise


def _canceled(error: BaseException) -> bool:
    """Whether `error` (Django's wrapper, or the driver's own error under it) is
    Postgres canceling the statement: psycopg's QueryCanceled, or sqlstate (psycopg 3)
    or pgcode (psycopg 2) 57014."""
    try:
        from psycopg.errors import QueryCanceled
    except ImportError:  # pragma: no cover - psycopg 3 is the driver in use
        QueryCanceled = ()  # noqa: N806
    for each in (error, error.__cause__):
        if each is None:
            continue
        if isinstance(each, QueryCanceled):
            return True
        for name in ("sqlstate", "pgcode"):
            if getattr(each, name, None) == QUERY_CANCELED:
                return True
    return False


# The cancel watch of the plan running in this context (`core.plan_cancel.Watch`), or None:
# the API sets it for a request that names its plan (X-Plan-Id). Server-side cancel of a
# superseded Go plan, the owner, 2026-10-27 (routing audit S7, option B): "approved". Each
# router call asks it first, so a cancelled plan stops at its next call: the flag is seen
# between calls, never inside one. The pool's tasks carry it with the request's context.
_cancel_watch: contextvars.ContextVar = contextvars.ContextVar("cancel_watch", default=None)


def watch_cancel(watch) -> contextvars.Token:
    """Run what follows in this context under `watch` (`core.plan_cancel.Watch`, or None)."""
    return _cancel_watch.set(watch)


def unwatch_cancel(token: contextvars.Token) -> None:
    _cancel_watch.reset(token)


def check_cancel(poll: bool = True) -> None:
    """Raise PlanCancelled where the plan running here has been cancelled. `poll`: ask
    the store (at most every `plan_cancel.POLL_S`, from the request's own thread only);
    otherwise only what an earlier ask found."""
    watch = _cancel_watch.get()
    if watch is not None:
        watch.check(poll)


def cancel_seen() -> bool:
    """Whether the plan running here has been found cancelled (no ask of the store)."""
    watch = _cancel_watch.get()
    return watch is not None and watch.cancelled


# How often the request's thread, blocked on calls it gave the pool, asks whether its plan
# has been cancelled (`await_future`): the pool's threads never read the store, so without this a
# cancel waited for every call already submitted (each up to ALTERNATES_TIMEOUT_S).
CANCEL_WAIT_STEP_S = 0.1


def await_future(future: Future, timeout: float | None = None):
    """`future.result(timeout)`, read on the request's thread so that a cancel of its plan
    (`check_cancel`) is seen while it waits: it raises PlanCancelled within about a
    CANCEL_WAIT_STEP_S of the flag being seen, and the calls not yet started never go (the
    pool's threads see the watch's `cancelled` at their next call). Where no plan is
    watched, or on a pool thread, exactly `future.result(timeout)`. `timeout` (seconds, or
    None for no limit): TimeoutError past it, as `future.result` raises, the future left
    running (the early alternatives' ask, `refine._router_alternates`, review of S7)."""
    watch = _cancel_watch.get()
    if watch is None or parallel.inside():
        return future.result(timeout=timeout)
    ends = None if timeout is None else clock() + max(timeout, 0.0)
    while not future.done():
        try:
            watch.check()
        except PlanCancelled:
            future.cancel()
            raise
        step = CANCEL_WAIT_STEP_S
        if ends is not None:
            left = ends - clock()
            if left <= 0:
                raise TimeoutError
            step = min(step, left)
        wait_futures([future], timeout=step, return_when=FIRST_EXCEPTION)
    return future.result()


def _own_context(fn):
    """`fn` run in a copy of the caller's context, so what it sets there (`_plan_ends`)
    ends with it."""

    @functools.wraps(fn)
    def run(*args, **kwargs):
        return contextvars.copy_context().run(fn, *args, **kwargs)

    return run


def _skipped_for_time() -> None:
    """A check left out because too little of the budget was left for it, or a read of the
    segment table that failed (its names, walks or notes are then missing), or a road look-up
    of a router that is down (`beside_roads`, `street_front`): counted as a
    failed router call, so the plan answered without it is not kept in the answer cache
    (`core.route_cache.keepable`)."""
    timing.record_call(0.0, True)


def _excludes_unwalked(endpoint: str, payload: dict) -> dict:
    """A `/route` with no reachability asked of its `exclude_locations`: by default the router
    walks the graph 50 nodes both ways from every edge near each of them, 60 to 100 ms a call
    (measured 2026-12-29), to say whether a route could start there, which an exclusion never
    needs. The points a route starts, stops and ends at keep the router's own."""
    points = payload.get("exclude_locations")
    if endpoint != "route" or not isinstance(points, list) or not points:
        return payload
    unwalked = [{"minimum_reachability": 0, **p} if isinstance(p, dict) else p for p in points]
    return {**payload, "exclude_locations": unwalked}


def _no_new_ferry(answer: dict) -> dict:
    """A /route's answer without the trips on a ferry the plan did not keep (`ferries.kept`);
    refused as no path where that is every one."""
    kept = ferries.kept(answer)
    if kept is None:
        raise RouterRefused(400, NO_PATH_BUT_FERRY, "only by a ferry this plan left out")
    return kept


def _call(variant: str, endpoint: str, payload: dict, deadline: Deadline) -> dict:
    """One router call inside the request's budget."""
    url = f"{settings.VALHALLA_UPSTREAMS[variant]}/{endpoint}"
    payload = _excludes_unwalked(
        endpoint, ferries.sent(endpoint, _atv_closed(variant, endpoint, payload))
    )
    began = timing.now()
    failed = True
    try:
        # Inside the try: a cancelled plan's call, and one skipped for want of time,
        # count as failed, so the answer is never kept in the answer cache
        # (`core.route_cache.keepable`).
        remaining = deadline.at - clock()
        if remaining <= 0:
            raise DeadlineExceeded(f"no time left for {endpoint}")
        check_cancel()
        # A /route asked before of the same graph is answered as the router answered it
        # (`core.router_memo`, routing speed 2026-12-13, item 2): after the checks above,
        # so a call with no time left, or of a cancelled plan, fails as it did.
        kept_as = router_memo.key(variant, url, endpoint, payload) if endpoint == "route" else None
        answer = router_memo.get(kept_as)
        if answer is None:
            asked_at = timing.now()
            answer = _transport(url, payload, min(deadline.per_call_s, remaining))
            router_memo.put(kept_as, answer, timing.now() - asked_at)
        failed = False
        return _no_new_ferry(answer) if endpoint == "route" else answer
    except RouterRefused:
        # An answer, if not a route: nothing was cut short.
        failed = False
        raise
    except RouterUnavailable as error:
        if clock() >= deadline.at:
            raise DeadlineExceeded(f"{endpoint} ran past the budget") from error
        raise
    finally:
        # Server-Timing's `router` (`core.timing`): every call's own time, and whether it
        # failed for want of an answer (a plan the answer cache then does not keep).
        timing.record_call(timing.now() - began, failed)


def planning_time(now: datetime | None = None, when: str = ridetime.WEEKEND) -> str:
    """The next instant of a ride-time setting, as Valhalla's local time.

    For the weekend that is the next Saturday at 9:00, PLAN's own default; the
    weekday settings are the next Tuesday at 8:00 and at 12:00
    (`routemaker.ridetime.REPRESENTATIVE_TIME`).
    """
    return ridetime.representative_time(when, now or timezone.now())


def default_when(now: datetime | None = None) -> str:
    """The ride-time setting of the moment the plan is made."""
    return ridetime.when_at(now or timezone.now())


def decode_polyline6(encoded: str) -> list[tuple[float, float]]:
    """Valhalla's encoded shape (precision 6) as [(lon, lat), ...]."""
    return trace_junctions.decode_polyline6(encoded)


def climb_and_descent(elevations: list[float | None]) -> tuple[float, float]:
    points = [Point(0.0, 0.0, e) for e in elevations]
    inverted = [Point(0.0, 0.0, None if e is None else -e) for e in elevations]
    return elevation_gain(points), elevation_gain(inverted)


@dataclass(frozen=True)
class Piece:
    """A stretch of one traversed edge, between two consecutive shape vertices."""

    way_id: int
    lon: float
    lat: float
    metres: float
    # What the route description reads (routemaker.describe): the edge's street
    # names, Valhalla's `use`, and the compass headings it begins and ends on.
    # Not part of a piece's identity, and all optional: a trace from a router
    # that was not asked for them (an older one, a test double) has none.
    names: tuple[str, ...] = field(default=(), compare=False)
    use: str = field(default="", compare=False)
    heading_in: float | None = field(default=None, compare=False)
    heading_out: float | None = field(default=None, compare=False)
    # The edge's costing attributes (`calm.road_of_edge`), which the rolling stress score
    # prices each road by (docs/stress/stress-number.md section 4); None from a trace that
    # has none.
    road: calm.Road | None = field(default=None, compare=False)
    # Where the piece's edge begins at a fork the route leaves the straight-ahead way
    # by (`describe.fork_movement`): the movement to say there; None elsewhere, and on
    # every piece of an edge but its first.
    fork: str | None = field(default=None, compare=False)
    # The other ways at the node the piece's edge begins at, each (its heading away from
    # the node, Valhalla's `use`, its road class and driveability), for the ride card's
    # junction diagram (`describe.junction_shape`); None on every piece of an edge but
    # its first.
    others: tuple | None = field(default=None, compare=False)
    # The other ways at the junctions just short of that node (`describe.SHAPE_NEAR_M`),
    # as `others`: where a main road was crossed just before a turn onto its service
    # road; None elsewhere.
    prior: tuple | None = field(default=None, compare=False)
    # The compass bearing of the piece's own stretch, unwrapped along the trace: each
    # piece's is the one before's plus the turn between them (-180 to 180), so the
    # difference between two pieces' is the way the route really turned between them
    # (`describe.turn_between`: a hairpin right reads +190, never a left of -170).
    bearing: float | None = field(default=None, compare=False)
    # The turn the route's own line makes at the node the piece's edge begins at, clockwise
    # positive, each side a chord over up to `describe.LINE_SPAN_M` (`_line_headings`); None
    # on every piece of an edge but its first, and where the line runs out within
    # `describe.JUNCTION_M` of the node.
    turn: float | None = field(default=None, compare=False)
    # Whether another way a bicycle may ride away on meets that node (`_choice_of`); None
    # where `turn` is.
    choice: bool | None = field(default=None, compare=False)
    # Whether the piece's edge is on the way the edge before was on and the line goes back
    # there over the points it came in on (`_retraces`): a turnaround on the way itself,
    # said as a U-turn (`describe.UTURN_DEG`, round-3 audit D31). False on every piece of
    # an edge but its first.
    retrace: bool = field(default=False, compare=False)
    # Whether the edge is on a bridge (`edge.bridge`, asked by
    # `trace_junctions.TRACE_ATTRIBUTES`): the description says how much of a stretch is
    # (`describe.Atom.bridge`).
    bridge: bool = field(default=False, compare=False)


def _heading(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


# The plan's memo of its readings of each trace (audit S19): the trace cut into pieces
# (`pieces_of_trace`) and its junctions and edge middles (`trace_junctions.read_edges`), read
# at the leg's start once and shifted for each caller. A plan reads the same trace several
# times: the hill guards' `_exposure` (the kept trip twice), the calm search's
# `refine.analyse` (a stress-only reading is never kept as an analysis) and the answer.
# Keyed by the trace object's id. Each entry holds the trace itself: that keeps the id from
# being reused, and it also pins the trace (its whole parsed JSON) for as long as the entry
# lives. The cap counts pieces, not those traces, so `_plan_rounds` empties the memo with the
# rounds' own traces before the final round, whose traces are new objects no entry can match
# (review of audit S19). Pieces and junctions are frozen, so the entries' are shared, in new
# lists; an analysis kept for the plan holds the same pieces, so an entry adds little beside
# it. At most READING_MEMO_PIECES pieces, the least recently used trace dropped first: about
# 0.5 KB a piece with its junctions, so a few MB at most beside the plan's own analyses and
# traces (measured in tests/test_trace_reading.py, `test_the_memo_holds_little_beside_the_
# plans_own_analyses`, which leaves the traces out as the plan holds them anyway). `plan`
# sets it for its own context and clears it as it ends; None outside a plan (nothing
# remembered).
_reading_memo: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "reading_memo", default=None
)
READING_MEMO_PIECES = 12_000


@dataclass
class _Reading:
    trace: dict
    pieces: tuple[Piece, ...] | None = None
    edges: trace_junctions.EdgeReading | None = None


def trace_reading(
    trace: dict, shape: list | None = None, edges: bool = False, marks: bool = False
) -> tuple[list[Piece], trace_junctions.EdgeReading | None]:
    """The trace's pieces (`pieces_of_trace`, a new list) and, with `edges` or `marks`, its
    junctions (and with `marks` its edge middles) at the leg's start, `trace_junctions.
    read_edges`; `shape` the leg's own shape decoded, read only where the trace has none.
    Read once a plan (`_reading_memo`), the trace's shape decoded once for all of it."""
    memo = _reading_memo.get()
    entry = memo.pop(id(trace), None) if memo is not None else None
    if entry is None or entry.trace is not trace:
        entry = _Reading(trace)
    want_edges = edges or marks
    need_edges = want_edges and (entry.edges is None or (marks and entry.edges.marks is None))
    encoded = trace.get("shape") or ""
    own = decode_polyline6(encoded) if entry.pieces is None or need_edges else None
    if entry.pieces is None:
        entry.pieces = tuple(pieces_of_trace(trace, own))
    found = entry.edges
    if need_edges:
        found = trace_junctions.read_edges(trace, shape or [], marks, own)
        # Only a reading of the trace's own shape is kept: one read from the leg's is the
        # leg's, not the trace's.
        if encoded:
            entry.edges = found
    if memo is not None:
        memo[id(trace)] = entry  # the most recently used last
        held = sum(len(kept.pieces or ()) for kept in memo.values())
        while held > READING_MEMO_PIECES and len(memo) > 1:
            dropped = memo.pop(next(iter(memo)))
            held -= len(dropped.pieces or ())
    return list(entry.pieces), found if want_edges else None


def pieces_of_trace(trace: dict, shape: list | None = None) -> list[Piece]:
    """Cut every traced edge at its shape vertices, apportioning its length. `shape` is the
    trace's own shape decoded, where the caller has it already (`trace_reading`)."""
    if shape is None:
        shape = decode_polyline6(trace.get("shape", ""))
    to_metres = 1609.344 if trace.get("units") == "miles" else 1000.0
    pieces: list[Piece] = []
    # The last edge kept: the node a fork is read at is where it ends; and every one
    # kept, with its length, for the junctions just short of that node.
    before: dict | None = None
    kept: list[tuple[dict, float]] = []
    # The last stretch's bearing, unwrapped (`Piece.bearing`).
    unwrapped: float | None = None
    # How far along the route's line each piece begins, on the line's own measure
    # (`_one_turn_per_junction`).
    along: list[float] = []
    walked = 0.0
    # The vertices the trace's edges begin at: its nodes (`_line_point`).
    nodes = frozenset(
        e["begin_shape_index"]
        for e in trace.get("edges", [])
        if isinstance(e.get("begin_shape_index"), int)
    )
    for edge in trace.get("edges", []):
        length = float(edge.get("length") or 0.0) * to_metres
        begin, end = edge.get("begin_shape_index"), edge.get("end_shape_index")
        # An index past the shape is a response this module does not
        # understand, and is skipped rather than guessed at. `begin == end` is
        # not: it is an edge that starts and ends on one vertex, and its length
        # is kept, on that vertex.
        if length <= 0 or begin is None or end is None or end < begin or end >= len(shape):
            continue
        way_id = int(edge.get("way_id") or 0)
        names = tuple(n for n in edge.get("names") or () if isinstance(n, str) and n.strip())
        # Keyword arguments for every piece of this edge.
        info = {
            "names": names,
            "use": str(edge.get("use") or ""),
            "heading_in": _heading(edge.get("begin_heading")),
            "heading_out": _heading(edge.get("end_heading")),
            "road": calm.road_of_edge(edge, miles=trace.get("units") == "miles"),
            "bridge": bool(edge.get("bridge")),
        }
        line_in = line_out = turn = None
        choice = None
        retrace = False
        if before is not None:
            retrace = bool(way_id) and way_id == int(before.get("way_id") or 0)
            retrace = retrace and _retraces(shape, begin)
            line_in, line_out, first, last = _line_headings(shape, begin, nodes)
            turn = _line_turn(shape, line_in, line_out, first, last)
            choice = _choice_of(
                before,
                line_in if line_in is not None else _heading(before.get("end_heading")),
                line_out if line_out is not None else info["heading_in"],
            )
        fork = _fork_of(before, edge, line_in, line_out)
        others = _others_of(before)
        prior = _behind_of(kept)
        before = edge
        kept.append((edge, length))
        stretches = []
        for a, b in zip(shape[begin:end], shape[begin + 1 : end + 1], strict=True):
            stretches.append((a, b, haversine_lonlat(a, b)))
        ground = sum(s[2] for s in stretches)
        if ground <= 0:
            # A degenerate edge: all its length on its first vertex.
            (lon, lat) = shape[begin]
            along.append(walked)
            pieces.append(
                Piece(
                    way_id,
                    lon,
                    lat,
                    length,
                    **info,
                    fork=fork,
                    others=others,
                    prior=prior,
                    turn=turn,
                    choice=choice,
                    retrace=retrace,
                )
            )
            continue
        for a, b, d in stretches:
            if d > 0:
                along.append(walked)
                walked += d
                compass = bearing_lonlat(a, b)
                unwrapped = (
                    compass
                    if unwrapped is None
                    else unwrapped + (compass - unwrapped + 540.0) % 360.0 - 180.0
                )
                pieces.append(
                    Piece(
                        way_id,
                        (a[0] + b[0]) / 2,
                        (a[1] + b[1]) / 2,
                        length * d / ground,
                        **info,
                        fork=fork,
                        others=others,
                        prior=prior,
                        bearing=unwrapped,
                        turn=turn,
                        choice=choice,
                        retrace=retrace,
                    )
                )
                fork = None
                others = None
                prior = None
                turn = None
                choice = None
                retrace = False
    return _one_turn_per_junction(pieces, along)


# How near the line must come back to the points it went out on, at a node, for the turn
# there to be a retrace (`_retraces`): a dead end's way back is the same points, give or
# take the router's rounding.
RETRACE_M = 1.0


def _retraces(shape: list, at: int) -> bool:
    """Whether the route's line, at shape vertex `at`, goes back over the points it came
    in on: the first vertex on from `at` lies on the last stretch in (within RETRACE_M of
    it), or the last vertex in lies on the first stretch out (a leg begun part way along
    the way, short of the node). Only where both stretches have a length."""
    if not 0 < at < len(shape) - 1:
        return False
    node = shape[at]
    back = next((shape[j] for j in range(at - 1, -1, -1) if shape[j] != node), None)
    ahead = next((shape[j] for j in range(at + 1, len(shape)) if shape[j] != node), None)
    if back is None or ahead is None:
        return False
    return (
        _off_stretch_m(ahead, node, back) <= RETRACE_M
        or _off_stretch_m(back, node, ahead) <= RETRACE_M
    )


def _off_stretch_m(point: tuple, a: tuple, b: tuple) -> float:
    """How far `point` is from the stretch from `a` to `b` (each lon, lat), in metres, on
    a flat projection about `a` (a few metres of a node)."""
    scale = math.cos(math.radians(a[1]))
    bx, by = (b[0] - a[0]) * scale, b[1] - a[1]
    px, py = (point[0] - a[0]) * scale, point[1] - a[1]
    length2 = bx * bx + by * by
    f = 0.0 if length2 <= 0 else max(0.0, min(1.0, (px * bx + py * by) / length2))
    near = (a[0] + bx * f / scale, a[1] + by * f)
    return haversine_lonlat(point, near)


def _one_turn_per_junction(pieces: list[Piece], along: list[float]) -> list[Piece]:
    """`pieces` with each junction's turn read once. Nodes nearer one another than
    `describe.JUNCTION_M` along the line (`along`: where each piece begins, on the line's
    own measure, never the trace's lengths, so the two always agree) are one junction,
    and the line is read through them all (`_line_point`), so each reads the same turn:
    it is left on one of them, the one where the way changes (the turn is onto it) or
    else the sharpest, and the others are straight on, with no fork of their own. Nodes
    further apart each read their own turn, the line stopping at the other."""
    nodes = [i for i, p in enumerate(pieces) if p.turn is not None]
    clusters: list[list[int]] = []
    for i in nodes:
        if clusters and along[i] - along[clusters[-1][-1]] < describe.JUNCTION_M:
            clusters[-1].append(i)
        else:
            clusters.append([i])
    out = list(pieces)
    for cluster in clusters:
        if len(cluster) < 2:
            continue
        changes = [
            i
            for i in cluster
            if i > 0
            and (pieces[i].names, pieces[i].use) != (pieces[i - 1].names, pieces[i - 1].use)
        ]
        keep = max(changes or cluster, key=lambda i: abs(pieces[i].turn))
        for i in cluster:
            if i != keep:
                out[i] = dataclasses.replace(pieces[i], turn=0.0, fork=None)
        out[keep] = _junction_reading(pieces, cluster, keep)
        if out[keep].fork is not None and pieces[keep].fork is None:
            for i in cluster:
                if i != keep and pieces[i].fork is not None:
                    out[i] = dataclasses.replace(out[i], others=None)
                    break
    return out


def _junction_reading(pieces: list[Piece], cluster: list[int], keep: int) -> Piece:
    """The piece that keeps a junction's turn (`_one_turn_per_junction`), with a fork read
    at one of its other nodes (`_fork_of`, the line read through them all, so the same
    turn) where the kept node read none, and that node's other ways (moved off it there,
    so no way is counted twice). Dropped with that node's turn, the junction's fork went
    unsaid (the owner, 2026-11-10, on the Bethesda Trolley Trail at Charles Street: the
    trail bears right off the crosswalk where a sidepath carries straight on along Old
    Georgetown Road, 1 m past the node where the crosswalk ends; "a very common turn to
    miss"). Never on a roundabout, whose exits are counted from each node's own ways."""
    kept = pieces[keep]
    if kept.fork is not None or any(_on_roundabout(pieces[i]) for i in cluster):
        return kept
    mate = next((i for i in cluster if i != keep and pieces[i].fork is not None), None)
    if mate is None:
        return kept
    return dataclasses.replace(
        kept, fork=pieces[mate].fork, others=(kept.others or ()) + (pieces[mate].others or ())
    )


def _on_roundabout(piece: Piece) -> bool:
    return bool(piece.road and piece.road.roundabout)


def _line_point(shape: list, at: int, step: int, nodes: frozenset[int]) -> tuple:
    """Where the route's line is `describe.LINE_SPAN_M` from vertex `at`, walking `step`
    (1 on, -1 back): (the point, the last vertex walked to). It stops short at another
    node at least `describe.JUNCTION_M` away, so a turn at the next junction never tilts
    this one, and goes on past a nearer one, as part of the same junction. The point is
    None where the line runs out within JUNCTION_M."""
    here = shape[at]
    gone = 0.0
    j = at
    while 0 <= j + step < len(shape):
        if j != at and j in nodes and gone >= describe.JUNCTION_M:
            return here, j
        nxt = shape[j + step]
        d = haversine_lonlat(here, nxt)
        if d > 0 and gone + d >= describe.LINE_SPAN_M:
            f = (describe.LINE_SPAN_M - gone) / d
            return (here[0] + (nxt[0] - here[0]) * f, here[1] + (nxt[1] - here[1]) * f), j + step
        gone += d
        here = nxt
        j += step
    return (here if gone >= describe.JUNCTION_M else None), j


def _line_headings(shape: list, at: int, nodes: frozenset[int]) -> tuple:
    """The compass headings the route's own line arrives at shape vertex `at` on and
    leaves it on, each a chord to `_line_point`, and the first and last vertices they
    span. Valhalla's headings are the edge's own, so a tiny edge at a junction (a kerb
    or crossing node a few metres on) can tilt them far off the way the rider goes (the
    owner, 2026-10-23, on Sligo Creek Trail: "Left to stay on" a gentle bend)."""
    if not 0 <= at < len(shape):
        return None, None, at, at
    node = shape[at]
    back, first = _line_point(shape, at, -1, nodes)
    ahead, last = _line_point(shape, at, 1, nodes)
    return (
        bearing_lonlat(back, node) if back is not None else None,
        bearing_lonlat(node, ahead) if ahead is not None else None,
        first,
        last,
    )


def _line_turn(
    shape: list, line_in: float | None, line_out: float | None, first: int, last: int
) -> float | None:
    """The turn the route's line makes at a node (`Piece.turn`), clockwise positive: from
    its chords (`_line_headings`), but past `describe.HAIRPIN_DEG` on the side the line
    itself winds between vertices `first` and `last` (its segments' turns added up), so a
    turnaround right a little past straight back reads +190, never -170."""
    if line_in is None or line_out is None:
        return None
    turn = (line_out - line_in + 540.0) % 360.0 - 180.0
    if abs(turn) < describe.HAIRPIN_DEG:
        return turn
    wound = 0.0
    previous = None
    for a, b in zip(shape[first:last], shape[first + 1 : last + 1], strict=True):
        if haversine_lonlat(a, b) <= 0:
            continue
        compass = bearing_lonlat(a, b)
        if previous is not None:
            wound += (compass - previous + 540.0) % 360.0 - 180.0
        previous = compass
    sides = [
        t for t in (turn, turn - 360.0, turn + 360.0) if abs(t) <= 360.0 - describe.HAIRPIN_DEG
    ]
    return min(sides, key=lambda t: abs(t - wound))


def _choice_of(before: dict, heading_in: float | None, heading_out: float | None) -> bool:
    """Whether another way a bicycle may ride away on meets the node `before` ends at
    (`Piece.choice`): not one of `describe.FORK_IGNORED_USES`, nor a sidewalk, nor one
    that runs back nearly the way the rider came (`describe.CHOICE_BACK_DEG`) and lies
    well off the route's own way out (`describe.CHOICE_BACK_CLEAR_DEG`), which no one
    takes for the way on (Rock Creek Trail, the Mount Vernon and Custis Trails)."""

    def apart(a: float, b: float) -> float:
        return abs((a - b + 540.0) % 360.0 - 180.0)

    return any(
        (heading := _heading(other.get("begin_heading"))) is not None
        and (
            heading_in is None
            or apart(heading, heading_in) <= describe.CHOICE_BACK_DEG
            or (
                heading_out is not None
                and apart(heading, heading_out) <= describe.CHOICE_BACK_CLEAR_DEG
            )
        )
        and other.get("use") not in describe.FORK_IGNORED_USES
        and other.get("use") not in describe.SHAPE_IGNORED_USES
        and other.get("cyclability") not in ("none", "backward")
        for other in (before.get("end_node") or {}).get("intersecting_edges") or []
    )


def _fork_of(
    before: dict | None,
    edge: dict,
    line_in: float | None = None,
    line_out: float | None = None,
) -> str | None:
    """`describe.fork_movement` at the node between two traced edges: the other
    ways there are the first edge's `end_node.intersecting_edges`. The route's own
    way is read from its line (`_line_headings`) where it is known, else from
    Valhalla's headings of the two edges."""
    if before is None:
        return None
    others = [
        (_heading(other.get("begin_heading")), other.get("use"), other.get("cyclability"))
        for other in (before.get("end_node") or {}).get("intersecting_edges") or []
    ]
    return describe.fork_movement(
        line_in if line_in is not None else _heading(before.get("end_heading")),
        line_out if line_out is not None else _heading(edge.get("begin_heading")),
        others,
        trail=edge.get("use") in describe.TRAIL_USES,
    )


def _others_of(before: dict | None) -> tuple | None:
    """The other ways at the node a traced edge begins at (`describe.junction_shape`):
    the edge before's `end_node.intersecting_edges`, each (heading away, use, road class,
    driveability)."""
    if before is None:
        return None
    return tuple(
        (
            _heading(other.get("begin_heading")),
            other.get("use"),
            other.get("road_class"),
            other.get("driveability"),
        )
        for other in (before.get("end_node") or {}).get("intersecting_edges") or []
    )


def _behind_of(kept: list[tuple[dict, float]]) -> tuple | None:
    """The other ways at the junctions within `describe.SHAPE_NEAR_M` short of the node
    the last edge kept ends at, as `_others_of`; None where none."""
    found: list = []
    gap = 0.0
    for i in range(len(kept) - 1, 0, -1):
        gap += kept[i][1]
        if gap >= describe.SHAPE_NEAR_M:
            break
        found.extend(_others_of(kept[i - 1][0]) or ())
    return tuple(found) or None


# One row per piece, in the pieces' order: the tier and facility class of the
# segment nearest the piece on its way. The breakdown sums them; the route's
# coloured sections (`stress_spans`) keep their order. The answer's scenic roads and stress
# adjustments are read in it too (audit S17), each where the table has its columns.
_STRESS_JOIN = """
SELECT {tier}, {facility}, seg.is_unpaved, seg.road_lanes,
       seg.road_oneway{capacity_out}{half_out}{rough_out}{hazard_out}{scenic_out}{adjustment_out}{walkers_out}{sidewalk_out}{roadside_out}
FROM unnest(%s::bigint[], %s::float8[], %s::float8[])
     WITH ORDINALITY AS p(way_id, lon, lat, ordinality)
LEFT JOIN LATERAL (
    SELECT s.stress_tier, s.is_unpaved, {traits}, {columns}
    FROM {schema}.segment AS s
    WHERE s.osm_way_id = p.way_id
    ORDER BY s.geometry <-> ST_SetSRID(ST_MakePoint(p.lon, p.lat), 4326)
    LIMIT 1
) AS seg ON true
ORDER BY p.ordinality
"""

# Whether the live segment table has the Mass Ride capacity column
# (`pipeline.schema.MASS_WIDTH_COLUMN`): written by the first rebuild after the
# capacity map shipped. Without it a Mass Ride's sections carry no capacity and
# the map draws them by stress, as it did. Every such check reads the one shared
# answer, `segment_info.live_columns` (review CH-1).


def _has_capacity_column(schema: str) -> bool:
    return segment_info.has_columns(schema, MASS_WIDTH_COLUMN)


# Whether the live segment table has the half-step column (`pipeline.schema.
# STRESS_HALF_COLUMN`): written by the first rebuild after half steps shipped, or added in
# place by `manage.py add_stress_half_column`. Without it every piece is a whole step.


def _has_half_column(schema: str) -> bool:
    return segment_info.has_columns(schema, STRESS_HALF_COLUMN)


# A road closed to motor traffic only at set times is a path for a ride inside
# the closure, and the road it is otherwise for any other (routemaker.facility).
_FACILITY_AT = "CASE WHEN %s = ANY(seg.car_free_when) THEN 'path' ELSE seg.facility END"
# And its stress is a closed road's: tier 1, as the weekend graph routes it
# (pipeline.run.facility_derived), rather than the tier of the road with cars on it.
_TIER_AT = "CASE WHEN %s = ANY(seg.car_free_when) THEN 1 ELSE seg.stress_tier END"

# Whether the live segment table has the facility columns yet. They arrive with
# the first rebuild after this code; until then the breakdown is all unknown
# rather than an error.


def _has_trait_columns(schema: str) -> bool:
    from .junctions import has_trait_columns

    return has_trait_columns(schema)


def _sql_text(value: str) -> str:
    """`value` as an SQL string literal (a constant of ours, never a rider's words)."""
    return "'" + value.replace("'", "''") + "'"


def _sidewalk_read(schema: str) -> str | None:
    """The expression over `s` that says a segment is a sidewalk or crosswalk ridden as one, for
    the route line's concrete sections (`PieceClass.sidewalk`), or None where the table has not
    the columns. As the map's own `sidewalk` (core.stress_tiles.sidewalk_rule): one the
    last-resort rule priced with no override row, or a "sidewalk beside" a street where the table
    names side paths; unlike the map, a trail link is a sidewalk on the route too."""
    if not segment_info.has_columns(schema, "stress_rule", "stress_adjustment_id"):
        return None
    terms = [
        "(s.stress_adjustment_id IS NULL AND s.stress_rule = "
        f"{_sql_text(sidewalks.LAST_RESORT_RULE)})"
    ]
    if segment_info.has_columns(schema, SIDEPATH_NAME_COLUMN):
        terms.append(
            f"coalesce(starts_with(s.{SIDEPATH_NAME_COLUMN}, "
            f"{_sql_text(SHARED_SIDEWALK_PREFIX)}), false)"
        )
    return f"({' OR '.join(terms)})"


def _roadside_read(schema: str) -> str | None:
    """The expression over `s` that says a segment is a path beside a road, for the crossings
    along a side path (`PieceClass.roadside`, `routemaker.sidepath_crossings`), or None where
    the table has none of the columns. Either the rebuild's own `roadside`, which it decides for
    the trails the map draws only (`facility.roadside_start`: false on every other way), or a
    sidewalk the map does not draw: a trail-class way of map class "hidden"
    (`facility.map_class`: a sidewalk or a crosswalk; a private or indoor path is one too, and
    is not ridden). The second term is what the route-fitness review of 2026-12-11 (r7, D) found
    missing: a sidewalk a rater's row rates a side path (`sidewalks.SIDEPATH`, most of Southwest
    Florida's side paths) is neither a drawn trail nor a sidewalk "ridden as one"
    (`_sidewalk_read` leaves out one with an override row), so 5 to 15 km of it beside Tamiami
    Trail and Summerlin Road counted no crossing. A crosswalk is marked by it as well and is
    never the path beside (`sidepath_crossings.beside_reader` reads paths only)."""
    terms = []
    if segment_info.has_columns(schema, ROADSIDE_COLUMN):
        terms.append(f"coalesce(s.{ROADSIDE_COLUMN}, false)")
    if segment_info.has_columns(schema, "is_trail_class", "map_class"):
        terms.append("(s.is_trail_class AND s.map_class = 'hidden')")
    return f"({' OR '.join(terms)})" if terms else None


def _has_facility_columns(schema: str) -> bool:
    return segment_info.has_columns(schema, "facility", "car_free_when")


# The facility classes a ride on the roadway does not use: a mass ride takes
# the general lanes whatever the street marks for bicycles (the owner,
# 2026-09-27: "Mass rides don't need to consider these. Even protected bike
# lanes aren't used."), so on a Mass Ride their length is "none". Only there:
# a rider with "Keep to roads, not trails" on rides the lanes the road has, and
# its breakdown says so (the trails-off correctness review, 3), though the
# no-trail graph gives them no credit (`facility_neutral`).
ROADWAY_ONLY_AS_NONE = frozenset({"protected", "lane"})


class PieceClass(tuple):
    """A piece's (stress key, facility key), as `classify` answers it, with the
    segment's surface beside it: `unpaved` True, False, or None where not known
    (OWNER-DECISIONS 280, for the route description). Still a pair, so every
    reader that unpacks (tier, facility) is unchanged. It also carries the road's
    through lanes a direction and whether it is one-way where the segment table has
    them (None where not), which a Mass Ride's flow figure reads the width from
    (`routemaker.flow`, OWNER-DECISIONS 328)."""

    unpaved: bool | None
    lanes: int | None
    oneway: bool | None
    # The segment's Mass Ride usable width, metres (`pipeline.schema.MASS_WIDTH_COLUMN`:
    # the ride's own direction, parked cars out, DC's Roadway Block first; OWNER-DECISIONS
    # 404, 406), and the riders a minute on the flat it gives (`rpm`), or None where the
    # table has none. The route chart reads its width from here, so the chart and the
    # capacity map always agree (`_flow_stretches`).
    width_m: float | None
    rpm: int | None
    # A half step (OWNER-DECISIONS 441i-441l, 461a): the piece is half a level above its
    # stress key ("3" and half is 3.5). The key stays the whole level, so the breakdown and
    # every reader that compares keys read the lower level; the ranking reads the half as
    # the midpoint (`core.refine`, docs/stress/stress-number.md section 3).
    half: bool
    # Whether the segment's surface sheds riders (`routemaker.stress.is_rough`: dirt, grass and
    # the like, a rutted track); None where the table has no such column. An unpaved section
    # that is rough is drawn brown, any other unpaved one gravel grey (the owner, 2026-10-21).
    rough: bool | None
    # Whether the segment is a sidewalk or crosswalk ridden as one (`SIDEWALK_READ`): the route
    # line draws it as concrete, not in its level's colour (the owner, 2026-12-10: "Sidewalks on
    # paths still show up as red. Let's make it clear that this is a sidewalk, not a stressful
    # road", then "Maybe make it grey with dashes, so it looks like concrete?").
    sidewalk: bool
    # Whether the segment is a path beside a road (`_roadside_read`: a drawn trail's
    # `pipeline.schema.ROADSIDE_COLUMN`, OWNER-DECISIONS 403: its tags say a side path or
    # sidewalk, or its geometry keeps within 25 m of a road; or a sidewalk the map does not
    # draw, a rater's side path included), which makes a crossing along it a side path's
    # (`routemaker.sidepath_crossings`); False where the table has no such columns.
    roadside: bool

    def __new__(
        cls,
        tier: str,
        facility: str,
        unpaved: bool | None = None,
        lanes: int | None = None,
        oneway: bool | None = None,
        width_m: float | None = None,
        half: bool = False,
        rough: bool | None = None,
        sidewalk: bool = False,
        roadside: bool = False,
    ):
        pair = super().__new__(cls, (tier, facility))
        pair.unpaved = unpaved
        pair.lanes = lanes
        pair.oneway = oneway
        pair.width_m = width_m
        pair.rpm = round(flow.level_riders_per_min(width_m)) if width_m is not None else None
        pair.half = bool(half) and tier in ("1", "2", "3", "4")
        pair.rough = rough
        pair.sidewalk = bool(sidewalk)
        pair.roadside = bool(roadside)
        return pair

    def __getnewargs__(self):
        return (
            self[0],
            self[1],
            self.unpaved,
            self.lanes,
            self.oneway,
            self.width_m,
            self.half,
            self.rough,
            self.sidewalk,
            self.roadside,
        )


class Classes(list):
    """`classify`'s answer: a list of `PieceClass`, with each piece's hazard kinds beside
    it (`hazards`, as `route_hazards.kinds_of` reads them), read in the same query rather than
    a second one over the same pieces (audit S16); None where the live table has no hazard
    column. Beside the classes, not on them: `refine.shift_classes` and `hazard_priced`
    make new ones.

    The answer's scenic designations and stress adjustments are read in the same query too
    (audit S17), kept only for the pieces that have one, by the piece's index: `scenic`
    {index: designation in words} (as `route_scenic.designations_of` reads them) and
    `adjustments` {index: (id, the table's own tier, direction, category, note, display)}
    (as `adjustments_used` groups them). None where the table has no such columns. Off the
    per-piece classes, so their long text costs nothing on the pieces without it."""

    hazards: list[tuple[str, ...]] | None = None
    scenic: dict[int, str] | None = None
    adjustments: dict[int, tuple] | None = None
    # A rater's walker load {index: few, steady or crowded} (`pipeline.schema.WALKERS_COLUMN`),
    # for the pieces that have one; None where the table has no such column (`walkers_read`).
    walkers: dict[int, str] | None = None


def hazards_read(classes, pieces: list) -> list[tuple[str, ...]] | None:
    """The hazard kinds `classify` read beside `classes` for `pieces`, or None where it read
    none (a table without the column, or classes not from `classify`)."""
    kinds = getattr(classes, "hazards", None)
    return kinds if kinds is not None and len(kinds) == len(pieces) else None


# The plan's memo of its stress readings (`classify`, audit S18): a hill-avoiding plan reads
# the trip it keeps two or three times (`calmer_or_own`, `no_busier_than_middle`, then the
# calm search's `refine.analyse`), each the same nearest-segment search with the same answer.
# Keyed by the live table's name, the ride time and a digest of the pieces' ways and points;
# each entry the readings as plain rows, each row kept once (the rows repeat: a few hundred
# distinct in a long route), and the hazard kinds beside: about 16 bytes a piece, so under
# 1 MB at STRESS_MEMO_TRIPS long routes. Only a reading that finished is kept. `plan` sets it
# for its own context and clears it as it ends; None outside a plan (nothing remembered).
_stress_memo: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "stress_memo", default=None
)
# The most readings remembered, the least recently used dropped first.
STRESS_MEMO_TRIPS = 8

# The same plan's reading of each piece alone, keyed by the live table's name and the ride time,
# then the piece's way and point: the candidate routes of a search share most of their
# stretches, and each piece's nearest-segment search is its own (the lateral join), so a piece
# read once is not read again, whichever trip it comes in. The most pieces kept bounds it on
# the 512M worker (about 250 bytes each); past it a reading is not added. Set and cleared by
# `plan` as `_stress_memo` is; None outside a plan (a reading keeps its pieces for itself).
_piece_memo: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "piece_memo", default=None
)
PIECE_MEMO_PIECES = 80_000


# The graph this plan was routed on, once the router has answered (`_plan`): a road closed
# to motor traffic at set times (`segment.car_free_when`) reads as a path at tier 1 only on
# a graph that prices it so, and only in the ride time it does (`car_free_reading`). Set and
# cleared by `plan` as `_stress_memo` is; None outside a plan, or before the router answers.
_routed_graph: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "routed_graph", default=None
)
# A ride time no closure is in: what `classify` reads a closure against where the graph the
# plan was routed on does not open it.
NO_CAR_FREE_TIME = ""


def car_free_reading(when: str, graph: str | None) -> str:
    """The ride time a plan routed on `graph` reads timed closures in: `when` where the graph
    prices a closure in that ride time as a path, `NO_CAR_FREE_TIME` elsewhere, and `when`
    where no graph is known (outside a plan).

    Only the weekend graphs open a timed closure, and only one for the weekend
    (`pipeline.run.facility_derived`): the standard graph's weekend twin, and since the
    owner's "New weekend graph" of 2026-11-08 Road Bike's (`Variant.PAVED_WEEKEND`). Until
    hunt X1 (2026-11-08) the route's colours, breakdown, description and the planner's own
    ranking read every closure in the plan's ride time on every graph, so on E-bike, Road Bike
    (before its weekend graph), Gravel, Mountain Bike, "Keep to roads", a weekday or night
    closure, or a weekend ride whose weekend router was down, the route was shown and ranked
    on a car-free path the router had priced as the road with cars. The map's own tiles still
    draw such a road as a path in its ride times (the owner, OWNER-DECISIONS 67)."""
    if graph is None:
        return when
    if graph in WEEKEND_GRAPHS and when == ridetime.WEEKEND:
        return when
    return NO_CAR_FREE_TIME


# The graphs `car_free_reading` opens weekend closures on (`pipeline.variants.WEEKEND_GRAPHS`).
WEEKEND_GRAPHS = frozenset(v.value for v in WEEKEND_VARIANTS)


def _stress_key(schema: str, when: str, pieces: list[Piece]) -> tuple:
    digest = hashlib.blake2b(digest_size=16)
    digest.update(array("q", [p.way_id for p in pieces]).tobytes())
    digest.update(array("d", [p.lon for p in pieces]).tobytes())
    digest.update(array("d", [p.lat for p in pieces]).tobytes())
    return (schema, when, len(pieces), digest.digest())


# Where a stress reading's row (`PieceClass`'s arguments, in order) says it is a sidewalk.
_ROW_SIDEWALK = 8


def corner_sidewalks_as_links(rows: list[tuple], pieces: list, adjusted=()) -> list[tuple]:
    """`rows` with each run of last-resort sidewalk (LTS 4, crosswalks included) that meets a
    path or cycle track and is at most `sidewalks.STUB_M` long read as a link (LTS 3): the few
    metres of corner between a trail and its crosswalk. The map cannot say so, as a way has
    one level and is never split: the Bethesda Trolley Trail meets a crosswalk by 6 m of a
    sidewalk 1,215 m long (OSM 770909648), a last resort for the rest of its length (the
    owner, 2026-12-27: "17m suggests it's a weird corner bug again"). `sidewalks.stubs` is
    the same join mapped as a footway of its own. A piece in `adjusted` (indexes) keeps the
    level its rater gave it."""
    last_resort = str(sidewalk_rules.LAST_RESORT_TIER)

    def corner(i: int) -> bool:
        return rows[i][0] == last_resort and bool(rows[i][_ROW_SIDEWALK]) and i not in adjusted

    def trail(i: int) -> bool:
        return (
            0 <= i < len(rows)
            and rows[i][1] in ("path", "protected")
            and not rows[i][_ROW_SIDEWALK]
        )

    out = list(rows)
    for is_corner, group in itertools.groupby(range(len(rows)), key=corner):
        if not is_corner:
            continue
        run = list(group)
        if sum(pieces[i].metres for i in run) <= sidewalk_rules.STUB_M and (
            trail(run[0] - 1) or trail(run[-1] + 1)
        ):
            for i in run:
                out[i] = (str(sidewalk_rules.TIER), *rows[i][1:])
    return out


def classify(pieces: list[Piece], when: str, roadway_only: bool = False) -> list[tuple[str, str]]:
    """Each piece's stress key ("1".."5" or "unknown") and facility key
    ("path", "protected", "lane", "none" or "unknown"), in the pieces' order,
    for a ride at `when`, each a `PieceClass` that also carries the segment's
    surface. With `roadway_only` (a ride that takes the roadway: Mass Ride,
    not every ride on the no-trail variant), bicycle lanes of either class are
    "none"; a road closed to cars is still a path. A `Classes`, with the
    pieces' hazard kinds beside. Read once a plan (`_stress_memo`); each call is
    given classes of its own."""
    if not pieces:
        return Classes()
    # A timed closure is read only where the routed graph opens it (`car_free_reading`).
    when = car_free_reading(when, _routed_graph.get())
    # The schema name comes from settings and is validated the way every DDL
    # that names it is; an identifier cannot be a query parameter.
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    memo = _stress_memo.get()
    key = _stress_key(schema, when, pieces) if memo is not None else None
    found = memo.pop(key, None) if memo is not None else None
    if found is None:
        found = _read_stress(pieces, when, schema)
    if memo is not None:
        memo[key] = found  # the most recently used last
        while len(memo) > STRESS_MEMO_TRIPS:
            memo.pop(next(iter(memo)))
    # A reading without the scenic and adjustment parts leaves them to queries of their own.
    rows, hazards, *side = found
    rows = corner_sidewalks_as_links(rows, pieces, (side[0][1] if side else None) or ())
    classes = Classes()
    for tier, kind, *rest in rows:
        # After the lookup, so a Mass Ride and any other plan share one reading.
        if roadway_only and kind in ROADWAY_ONLY_AS_NONE:
            kind = "none"
        classes.append(PieceClass(tier, kind, *rest))
    if hazards is not None:
        classes.hazards = list(hazards)
    scenic, adjustments, *walkers = side[0] if side else (None, None)
    if scenic is not None:
        classes.scenic = dict(scenic)
    if adjustments is not None:
        classes.adjustments = dict(adjustments)
    if walkers and walkers[0] is not None:
        classes.walkers = dict(walkers[0])
    return classes


def walkers_read(classes, pieces: list) -> dict[int, str] | None:
    """The walker loads `classify` read beside `classes` ({piece index: load}, the pieces with
    one; `routemaker.walk_shared.shared_s` times them), or None where it read none (a table
    without the column, or classes not from `classify`)."""
    if len(classes) != len(pieces):
        return None
    return getattr(classes, "walkers", None)


def scenic_read(classes, pieces: list) -> list[str | None] | None:
    """Each piece's scenic designations as `classify` read them beside `classes`, in the
    pieces' order (`route_scenic.along`'s `designations`), or None where it read none."""
    if len(classes) != len(pieces):
        return None
    return designations_from(getattr(classes, "scenic", None), pieces)


def designations_from(found: dict | None, pieces: list) -> list[str | None] | None:
    """The designations of `found` ({index: designation}, as `Classes.scenic`) as a list a
    piece; None where `found` is None."""
    if found is None:
        return None
    return [found.get(i) for i in range(len(pieces))]


def adjustments_read(classes, pieces: list) -> list[dict] | None:
    """`adjustments_used(pieces)` from the adjustments `classify` read beside `classes`,
    with no query of its own (audit S17); None where it read none."""
    if len(classes) != len(pieces):
        return None
    return adjustments_from(getattr(classes, "adjustments", None), pieces)


def adjustments_from(found: dict | None, pieces: list) -> list[dict] | None:
    """`adjustments_used`'s answer built from `found` ({index: (id, tier, direction,
    category, note, display)}, as `Classes.adjustments`) by its query's own rules: a piece on
    no segment or on no adjustment is left out; the metres are summed per (id, tier,
    direction, category, note, display), each in the order the route first rides it. None
    where `found` is None."""
    if found is None:
        return None
    metres: dict[tuple, float] = {}
    for index in sorted(found):
        key = found[index]
        metres[key] = metres.get(key, 0.0) + pieces[index].metres
    return [_adjustment_entry(*key, total) for key, total in metres.items()]


def _read_stress(pieces: list[Piece], when: str, schema: str) -> tuple[list[tuple], list | None]:
    """`classify`'s reading of the segment table: a row a piece (the `PieceClass` arguments,
    before the roadway-only lanes are made "none"), and the hazard kinds (None where the
    table has no hazard column)."""
    with_facility = _has_facility_columns(schema)
    with_capacity = _has_capacity_column(schema)
    with_half = _has_half_column(schema)
    with_rough = segment_info.has_columns(schema, ROUGH_COLUMN)
    with_hazard = segment_info.has_columns(schema, HAZARD_COLUMN)
    with_scenic = segment_info.has_columns(schema, SCENIC_COLUMN)
    with_adjustments = _has_adjustment_columns(schema)
    with_walkers = segment_info.has_columns(schema, WALKERS_COLUMN)
    sidewalk_read = _sidewalk_read(schema)
    roadside_read = _roadside_read(schema)
    with_roadside = roadside_read is not None
    query = _STRESS_JOIN.format(
        schema=schema,
        tier=_TIER_AT if with_facility else "seg.stress_tier",
        facility=_FACILITY_AT if with_facility else "NULL",
        columns=("s.facility, s.car_free_when" if with_facility else "NULL AS facility")
        + (f", s.{MASS_WIDTH_COLUMN}" if with_capacity else "")
        + (f", s.{STRESS_HALF_COLUMN}" if with_half else "")
        + (f", s.{ROUGH_COLUMN}" if with_rough else "")
        + (f", s.{HAZARD_COLUMN}" if with_hazard else "")
        + (f", s.{SCENIC_COLUMN}" if with_scenic else "")
        + ("".join(f", s.{name}" for name in ADJUSTMENT_COLUMNS) if with_adjustments else "")
        + (f", s.{WALKERS_COLUMN}" if with_walkers else "")
        + (f", {sidewalk_read} AS rm_sidewalk" if sidewalk_read else "")
        + (f", {roadside_read} AS rm_roadside" if with_roadside else ""),
        traits=(
            "s.road_lanes, s.road_oneway"
            if _has_trait_columns(schema)
            else "NULL::smallint AS road_lanes, NULL::boolean AS road_oneway"
        ),
        capacity_out=f", seg.{MASS_WIDTH_COLUMN}" if with_capacity else "",
        # A road closed to cars in this ride time is a path at tier 1, never a half step.
        half_out=(
            ""
            if not with_half
            else ", CASE WHEN %s = ANY(seg.car_free_when) THEN false "
            f"ELSE seg.{STRESS_HALF_COLUMN} END"
            if with_facility
            else f", seg.{STRESS_HALF_COLUMN}"
        ),
        rough_out=f", seg.{ROUGH_COLUMN}" if with_rough else "",
        hazard_out=f", seg.{HAZARD_COLUMN}" if with_hazard else "",
        scenic_out=f", seg.{SCENIC_COLUMN}" if with_scenic else "",
        # In `adjustments_used`'s order: the id, then the table's own tier (as it groups by
        # it: never the ride time's), then the why.
        adjustment_out=(
            f", seg.{ADJUSTMENT_COLUMNS[0]}, seg.stress_tier"
            + "".join(f", seg.{name}" for name in ADJUSTMENT_COLUMNS[1:])
            if with_adjustments
            else ""
        ),
        walkers_out=f", seg.{WALKERS_COLUMN}" if with_walkers else "",
        sidewalk_out=", seg.rm_sidewalk" if sidewalk_read else "",
        roadside_out=", seg.rm_roadside" if with_roadside else "",
    )
    whens = ([when, when] + ([when] if with_half else [])) if with_facility else []
    # Each piece once: those read already in this plan (`_piece_memo`) and those repeated in
    # `pieces` are not asked for again.
    memo = _piece_memo.get()
    known = memo.setdefault((schema, when), {}) if memo is not None else {}
    keys = [pack("qdd", p.way_id, p.lon, p.lat) for p in pieces]
    asked: dict[bytes, Piece] = {}
    for key, piece in zip(keys, pieces, strict=True):
        if key not in known and key not in asked:
            asked[key] = piece
    # The rows repeat as `classify` keeps them, so the plan's share one set (under None and 0).
    seen: dict[tuple, tuple] = memo.setdefault(None, {}) if memo is not None else {}
    kept: dict = memo.setdefault(0, {}) if memo is not None else {}
    fresh: dict[bytes, tuple] = {}
    if asked:
        sent = list(asked.values())
        arrays = [[p.way_id for p in sent], [p.lon for p in sent], [p.lat for p in sent]]
        with plan_cursor() as cursor:
            cursor.execute(query, whens + arrays)
            for key, row in zip(asked, cursor.fetchall(), strict=True):
                tier, kind = row[0], row[1]
                unpaved = row[2] if len(row) > 2 and isinstance(row[2], bool) else None
                lanes = row[3] if len(row) > 3 and isinstance(row[3], int) else None
                oneway = row[4] if len(row) > 4 and isinstance(row[4], bool) else None
                # After the five fixed columns: the capacity, the half step, the surface's
                # roughness and the hazards, each where the table has it, in that order.
                extra = list(row[5:])
                width = extra.pop(0) if with_capacity else None
                half = extra.pop(0) is True if with_half else False
                rough = extra.pop(0) if with_rough else None
                rough = rough if isinstance(rough, bool) else None
                hazard = extra.pop(0) if with_hazard else None
                # Then the scenic designations and the adjustment, each kept once (they repeat).
                words = None
                if with_scenic:
                    words = route_scenic.designation_of(extra.pop(0))
                    if words is not None:
                        words = kept.setdefault(words, words)
                adjustment = None
                if with_adjustments:
                    adjustment = tuple(extra[:6])
                    del extra[:6]
                    # No segment, or no adjustment on it: the adjustments' own query leaves it out.
                    if adjustment[0] is None:
                        adjustment = None
                    else:
                        adjustment = kept.setdefault(adjustment, adjustment)
                # Then the walker load, where a rater recorded one.
                load = extra.pop(0) if with_walkers else None
                load = load if load in walk_shared.WALKER_LOADS else None
                # Then whether it is a sidewalk (`_sidewalk_read`), and last whether it is a
                # path beside a road (`PieceClass.roadside`).
                sidewalk = bool(sidewalk_read) and bool(extra) and extra.pop(0) is True
                roadside = with_roadside and bool(extra) and extra[0] is True
                read = (
                    str(tier) if tier in (1, 2, 3, 4, 5) else "unknown",
                    kind if kind in FACILITY_KEYS else "unknown",
                    unpaved,
                    lanes,
                    oneway,
                    None if width is None else float(width),
                    half,
                    rough,
                    sidewalk,
                    roadside,
                )
                fresh[key] = (seen.setdefault(read, read), hazard, words, adjustment, load)
        if memo is None or len(known) + len(fresh) <= PIECE_MEMO_PIECES:
            known.update(fresh)
    rows: list[tuple] = []
    hazard_values = []
    scenic: dict[int, str] | None = {} if with_scenic else None
    adjustments: dict[int, tuple] | None = {} if with_adjustments else None
    walkers: dict[int, str] | None = {} if with_walkers else None
    for index, key in enumerate(keys):
        read, hazard, words, adjustment, load = fresh.get(key) or known[key]
        rows.append(read)
        if with_hazard:
            hazard_values.append(hazard)
        if words is not None:
            scenic[index] = words
        if adjustment is not None:
            adjustments[index] = adjustment
        if load is not None:
            walkers[index] = load
    hazards = route_hazards.decoded(hazard_values) if with_hazard else None
    return rows, hazards, (scenic, adjustments, walkers)


def breakdown(
    pieces: list[Piece], when: str, roadway_only: bool = False
) -> tuple[dict[str, float], dict[str, float]]:
    """Metres per stress tier and per facility class, for a ride at `when`.

    Stress is keyed "1".."5" and "unknown", facility "path", "protected",
    "lane", "none" and "unknown"; each sums to the traced length
    (`classify`, summed).
    """
    return totals(zip(pieces, classify(pieces, when, roadway_only), strict=True))


def totals(classified) -> tuple[dict[str, float], dict[str, float]]:
    """Metres per stress key and per facility key of (piece, (tier, facility)) pairs."""
    stress = dict.fromkeys(STRESS_KEYS, 0.0)
    facility = dict.fromkeys(FACILITY_KEYS, 0.0)
    for piece, (tier, kind) in classified:
        stress[tier] += piece.metres
        facility[kind] += piece.metres
    return stress, facility


# A coloured section shorter than this is folded into its neighbour: a few
# metres of a crossing or a driveway cannot be seen on the map at any zoom the
# planner is used at, and a long ride would otherwise carry thousands of them.
# The totals (`stress_m`, `facility_m`) are summed from the pieces, not from
# the sections, so they stay exact.
MIN_SPAN_M = 10.0


def stress_spans(stretches: list[tuple], capacity: bool = False) -> list[dict]:
    """The route's coloured sections, in route order.

    `stretches` is (metres, stress key, facility key[, unpaved[, rpm[, outside DC[, half[,
    rough[, sidewalk]]]]]]) in the order ridden; the answer is [{from_m, to_m, tier, facility,
    unpaved}] in whole metres along the route, adjacent equal sections merged and those
    under MIN_SPAN_M folded into the one before (or, first on the route, the one after). `tier` is
    1-5 or null (unknown); `facility` is the class or null; `unpaved` True or False
    where the segments say, else null (OWNER-DECISIONS 302: the route line draws an
    unpaved section in the brown ramp, so a section ends where the surface changes). An
    unpaved section also says `rough`: True on a natural surface (brown), False on gravel
    (grey; the owner, 2026-10-21), None where the table does not say (brown, as before).
    A sidewalk is a section of its own and says `sidewalk: true` (the route line draws it as
    concrete; the owner, 2026-12-10).

    With `capacity` (a Mass Ride on a table that has the capacity column; OWNER-DECISIONS
    325-327) a section also ends where the capacity changes band, and carries `rpm`: the
    lowest capacity along it, riders a minute, or null where the segments have none. A
    stretch marked Avoid (tier 5) is one section whatever its capacity: it shows only
    "Avoid" (325). A section folded into its neighbour does not lower the neighbour's
    `rpm`, so a section's figure always lies in the band its colour says. A stretch
    outside the District (OWNER-DECISIONS 427; border roads are inside, 420) is its own
    section with `rpm` null and `outside_dc` true: Mass Ride figures are not supported there.
    """
    # Pieces are cut at every shape vertex, so a long stretch of one class
    # arrives as many short pieces: they are joined before anything is judged
    # too short to show.
    spans: list[list] = []  # [length, tier, facility, unpaved, band, lowest rpm]
    for stretch in stretches:
        metres, tier, kind = stretch[:3]
        # A half step is a section of its own (OWNER-DECISIONS 461a): its key carries the
        # half ("3h"), and the section says `half: true`.
        if len(stretch) > 6 and stretch[6] and tier in ("1", "2", "3", "4"):
            tier = f"{tier}h"
        # So is a sidewalk (`PieceClass.sidewalk`): its key carries "s"; it says `sidewalk: true`.
        # Never on Avoid, which keeps its own look and stays one section (325, 397).
        if len(stretch) > 8 and stretch[8] and tier not in ("unknown", "5"):
            tier = f"{tier}s"
        unpaved = stretch[3] if len(stretch) > 3 else None
        # The surface key: an unpaved stretch's roughness splits it from gravel (True, False or
        # None).
        if unpaved is True:
            unpaved = ("rough", stretch[7] if len(stretch) > 7 else None)
        outside = capacity and len(stretch) > 5 and bool(stretch[5])
        rpm = stretch[4] if capacity and len(stretch) > 4 and not outside else None
        band = (
            "outside"
            if outside
            else band_of(rpm)
            if capacity and rpm is not None and tier != "5"
            else None
        )
        if spans and spans[-1][1:5] == [tier, kind, unpaved, band]:
            spans[-1][0] += metres
            spans[-1][5] = _lowest(spans[-1][5], rpm)
        else:
            spans.append([metres, tier, kind, unpaved, band, rpm])
    folded: list[list] = []
    for span in spans:
        if folded and (span[0] < MIN_SPAN_M or folded[-1][1:5] == span[1:5]):
            folded[-1][0] += span[0]
            if folded[-1][1:5] == span[1:5]:
                folded[-1][5] = _lowest(folded[-1][5], span[5])
        elif folded and folded[-1][0] < MIN_SPAN_M:
            # The first section was the short one: it takes this one's class.
            folded[-1] = [folded[-1][0] + span[0], *span[1:]]
        else:
            folded.append(list(span))
    out = []
    at = 0.0
    for length, tier, kind, unpaved, _band, rpm in folded:
        start, at = at, at + length
        if out and out[-1]["to_m"] == round(at):
            out[-1]["to_m"] = round(at)
            continue
        sidewalk = tier.endswith("s")
        tier = tier.removesuffix("s")
        half = tier.endswith("h")
        tier = tier.removesuffix("h")
        entry = {
            "from_m": round(start),
            "to_m": round(at),
            "tier": int(tier) if tier != "unknown" else None,
            "facility": kind if kind != "unknown" else None,
            "unpaved": unpaved if not isinstance(unpaved, tuple) else True,
        }
        if isinstance(unpaved, tuple):
            entry["rough"] = unpaved[1]
        if half:
            entry["half"] = True
        if sidewalk:
            entry["sidewalk"] = True
        if capacity:
            entry["rpm"] = None if tier == "5" else rpm
            if _band == "outside":
                entry["outside_dc"] = True
        out.append(entry)
    return out


def _lowest(a: int | None, b: int | None) -> int | None:
    """The lower of two capacities, ignoring a missing one."""
    return b if a is None else a if b is None else min(a, b)


_ADJUSTMENT_JOIN = """
SELECT seg.stress_adjustment_id, seg.stress_tier, seg.stress_adjustment_direction,
       seg.stress_adjustment_category, seg.stress_adjustment_note,
       seg.stress_adjustment_display, sum(p.metres)
FROM unnest(%s::bigint[], %s::float8[], %s::float8[], %s::float8[])
     WITH ORDINALITY AS p(way_id, lon, lat, metres, ordinality)
JOIN LATERAL (
    SELECT s.stress_tier, s.stress_adjustment_id, s.stress_adjustment_direction,
           s.stress_adjustment_category, s.stress_adjustment_note, s.stress_adjustment_display
    FROM {schema}.segment AS s
    WHERE s.osm_way_id = p.way_id
    ORDER BY s.geometry <-> ST_SetSRID(ST_MakePoint(p.lon, p.lat), 4326)
    LIMIT 1
) AS seg ON true
WHERE seg.stress_adjustment_id IS NOT NULL
GROUP BY 1, 2, 3, 4, 5, 6
ORDER BY min(p.ordinality)
"""
ADJUSTMENT_COLUMNS = (
    "stress_adjustment_id",
    "stress_adjustment_direction",
    "stress_adjustment_category",
    "stress_adjustment_note",
    "stress_adjustment_display",
)


def _has_adjustment_columns(schema: str) -> bool:
    return segment_info.has_columns(schema, *ADJUSTMENT_COLUMNS)


def adjustments_used(pieces: list[Piece]) -> list[dict]:
    """The curated stress adjustments the route rides over, in route order.

    The owner, 2026-09-27: "In many cases there's an acceptable trail. Only
    provide the warnings if the route goes over the road." So a note belongs
    in the answer of a route that uses the stretch, and this is where it
    comes from. Each entry is the adjustment's id, the tier the route rode at
    and the metres on it; the why (direction, category, note, display) is null
    except where the segment table carries it, which is a public adjustment whose
    words the owner approved (`pipeline.writers._adjustment_columns`). A
    hidden one is only "adjusted". Empty until the live table has the columns.
    """
    if not pieces:
        return []
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    if not _has_adjustment_columns(schema):
        return []
    arrays = [
        [p.way_id for p in pieces],
        [p.lon for p in pieces],
        [p.lat for p in pieces],
        [p.metres for p in pieces],
    ]
    query = _ADJUSTMENT_JOIN.format(schema=schema)
    used = []
    with plan_cursor() as cursor:
        cursor.execute(query, arrays)
        for adjustment_id, tier, direction, category, note, display, metres in cursor.fetchall():
            used.append(
                _adjustment_entry(adjustment_id, tier, direction, category, note, display, metres)
            )
    return used


def _adjustment_entry(adjustment_id, tier, direction, category, note, display, metres) -> dict:
    """One entry of `adjustments_used`. The why is null where the table holds none: a
    hidden or unapproved adjustment, which the writer never fills."""
    return {
        "adjustment_id": adjustment_id,
        "tier": tier,
        "adjusted": True,
        "length_m": round(float(metres), 1),
        "direction": direction,
        "category": category,
        "public_note": note,
        "display": display,
    }


# The longest routed leg the routers trace (valhalla/*.json `service_limits.trace.max_distance`):
# the route API's 200 km of straight line (`core.api.MAX_SPAN_M`) at up to 2.5 times that once
# routed and stretched by the calm search. At 200 km a leg of about 155 km of straight line came
# back unrated (review 2026-12-02, R1); tests/test_valhalla_config.py ties the two.
# It is a limit on one call, and a leg past CLOSE_SNAP_ONLY_M is asked in windows far under it,
# so a longer leg is traced too: no leg needs the 500 km now. The routers keep it.
TRACE_MAX_ROUTED_M = 500_000
# Past this a leg is traced in windows of about 50 miles (`routemaker.trace_windows`), and a
# window whose edge walk is refused is asked again by the close (10 m) map snap only: a plain
# 50 m one of a 319 km leg wound through a city took a router past 1 GB. Until v0.57.0 the leg
# was asked whole, so one refused corner could leave the whole ride unrated (DC to
# Charlottesville on Gravel, 2027-01-02). The close snap's own cost is in pull request 2266. GPX
# matching keeps its own 200 km (`core.map_match`): a rider's track is not on the graph.
CLOSE_SNAP_ONLY_M = 200_000
# How `trace_leg` matches a leg's shape (routemaker.trace_match, kept apart from Django so the
# real-tile check can ask the tiles the same way).
TRACE_MATCHES = trace_match.MATCHES
# The router gives an edge's length in whole metres (kilometres to three places). An edge
# whose line is at least this long (metres) cannot round to none, and a leg at least this long
# has a trace with some length (`_mend_trace`, `trace_leg`). From the router's rounding.
NO_LENGTH_MIN_M = 1.0


def _mend_trace(trace: dict) -> float:
    """The metres of the trace's edges, after giving each edge the router sent without a
    length the length of its own line in the trace's shape (in place, so every reader of
    the trace reads the same). Residual C-2, 2026-12-10: a short trailhead loop's way out
    was traced with no length at all, so half the ride was not rated or timed and the loop
    search read the way back as sharing nothing with a way out of 0 m."""
    to_metres = 1609.344 if trace.get("units") == "miles" else 1000.0
    edges = [edge for edge in trace.get("edges") or [] if isinstance(edge, dict)]
    bare = [
        edge
        for edge in edges
        if float(edge.get("length") or 0.0) <= 0
        and isinstance(edge.get("begin_shape_index"), int)
        and isinstance(edge.get("end_shape_index"), int)
        and edge["end_shape_index"] > edge["begin_shape_index"] >= 0
    ]
    if bare:
        shape = decode_polyline6(trace.get("shape", ""))
        for edge in bare:
            line = shape[edge["begin_shape_index"] : edge["end_shape_index"] + 1]
            if edge["end_shape_index"] >= len(shape):
                continue
            ground = sum(haversine_lonlat(a, b) for a, b in zip(line, line[1:], strict=False))
            if ground >= NO_LENGTH_MIN_M:
                edge["length"] = ground / to_metres
    return sum(max(0.0, float(edge.get("length") or 0.0)) for edge in edges) * to_metres


def trace_leg(
    variant: str, costing: dict, shape: str, deadline: Deadline, length_m: float | None = None
) -> dict | None:
    """The leg's edges, by edge walk, then by a close map snap, then by a plain one; None if
    none works. A leg past CLOSE_SNAP_ONLY_M is asked window by window, never the plain snap
    (`_trace_windows`): a window refused both ways is an unrated stretch of the trace, its
    `unrated_m` (`_trace`). `length_m`: the leg's routed length where the caller has it, else
    its shape's (a decode, small beside the call)."""
    if length_m is None:
        length_m = _shape_length_m(shape)
    if length_m > CLOSE_SNAP_ONLY_M:
        trace = _trace_windows(variant, costing, shape, deadline)
    else:
        trace = _trace_line(variant, costing, shape, deadline, length_m, TRACE_MATCHES)
    if trace is None:
        # Said in the answer as `unrated_m` (`plan`), not only here.
        logger.warning("no trace of a leg on %s: its stress is not rated", variant)
    return trace


def _trace_windows(variant: str, costing: dict, shape: str, deadline: Deadline) -> dict | None:
    """A long leg's trace, asked one window at a time (`routemaker.trace_windows`), each by
    edge walk and, only where that is refused, by the close map snap; None where every window
    was refused. Each call keeps the plan's deadline and its cancel check (`_call`)."""
    from .dedodge import encode_polyline6

    lines = trace_windows.windows(decode_polyline6(shape))
    parts = []
    for line in lines:
        asked = shape if len(lines) == 1 else encode_polyline6(line)
        metres = _line_length_m(line)
        trace = _trace_line(variant, costing, asked, deadline, metres, TRACE_MATCHES[:2])
        if trace is None:
            logger.warning("no trace of %.0f km of a long leg on %s", metres / 1000.0, variant)
        parts.append((line, trace))
    if len(parts) == 1:
        return parts[0][1]
    whole = trace_windows.joined(parts)
    if whole is None:
        return None
    points, trace = whole
    return {**trace, "shape": encode_polyline6(points)}


def _trace_line(
    variant: str, costing: dict, shape: str, deadline: Deadline, length_m: float, matches: tuple
) -> dict | None:
    """One line's trace by the first of `matches` the router takes; None if it takes none."""
    for match, options in matches:
        payload = {
            "encoded_polyline": shape,
            "shape_match": match,
            "costing": "bicycle",
            "costing_options": costing,
            "filters": {
                "attributes": [
                    "edge.way_id",
                    "edge.length",
                    "edge.begin_shape_index",
                    "edge.end_shape_index",
                    # The route description's street names (routemaker.describe).
                    "edge.names",
                    "shape",
                    # What the intersection model reads (core.junctions), and what the
                    # rolling stress score prices each road by (routemaker.calm).
                    *dict.fromkeys(trace_junctions.TRACE_ATTRIBUTES + calm.TRACE_ATTRIBUTES),
                ],
                "action": "include",
            },
        }
        if options is not None:
            payload["trace_options"] = options
        try:
            answer = _call(variant, "trace_attributes", payload, deadline)
            # A match with no length for a leg that has one is no trace of it: the next
            # match is asked, and with none the leg is said as not rated, never as 0 m.
            if length_m >= NO_LENGTH_MIN_M and _mend_trace(answer) <= 0:
                logger.warning("trace_attributes %s on %s gave a leg no length", match, variant)
                continue
            return answer
        except RouterRefused as refusal:
            logger.info(
                "trace_attributes %s%s refused on %s: %s",
                match,
                "" if options is None else f" {options}",
                variant,
                refusal,
            )
    return None


def busy_and_waits(
    variant: str, costing: dict, shape: str, when: str, deadline: Deadline
) -> tuple[float, float] | None:
    """One routed leg's metres on busy roads (LTS 3 and up, Avoid included) and its junction
    waits in seconds (`routemaker.junction_delay`, which `plan` adds to its time), read from
    its trace as `plan` reads a route's; None where it could not be traced. For the transit
    ride types' candidate rides (core.transit), which are routed without a trace."""
    from .flashing_signals import active as active_beacons

    trace = _trace(variant, costing, shape, deadline)
    if trace is None:
        return None
    # Read on the graph it was routed on (`car_free_reading`): outside a plan no graph is
    # set, so a weekend ride on the no-trail graph ("Keep to roads") counted Beach Drive and
    # Sligo Creek, roads with cars there, as tier-1 paths (hunt 3, T3-4; hunt X1 on a plan).
    pieces = pieces_of_trace(trace)
    graph_token = _routed_graph.set(variant)
    try:
        classes = classify(pieces, when)
    finally:
        _routed_graph.reset(graph_token)
    stress, _facility = totals(zip(pieces, classes, strict=True))
    junctions = trace_junctions.junctions_of_trace(trace, decode_polyline6(shape), 0.0)
    beacons = active_beacons()
    # Timed without the junction model's signal points (hunt J5): these candidate rides
    # have no /locate events, so a signal is read from the trace alone. The time is the
    # waits shown, a suburban signal's longer wait included (2026-11-08). A roadside path
    # takes its road's priority as `plan` times it, from the roads beside already read
    # (`beside_ranks` without `ask`: no /locate here).
    found = junction_waits(
        junctions,
        beacons,
        when=when,
        speed_kmh=presets.planning_speed_kmh(costing),
        beside=beside_ranks(junctions, pieces, classes, ask=False),
    )
    return stress["3"] + stress["4"] + stress["5"], float(sum(w.seconds for w in found))


@dataclass(frozen=True)
class Dials:
    """Where the rider has the sliders and the ride-time setting.

    `None` is the preset's own starting position (`core.presets`); `when`
    `None` is the setting of the moment the plan is made.
    """

    stress: int | None = None
    hills: int | None = None
    when: str | None = None
    # The ride's own moment, where it has one (a transit trip's `depart_at`), for the closures
    # its line is matched against; None: the dial's (`work_zones.ride_moment`). Hunt M2.
    zones_at: datetime | None = None
    carrying: str | None = None
    assist: bool = False
    avoid_gravel: bool = False
    # The rider's "Fewer turns" and "All paved" (`presets.with_rider_choices`; the backlog's
    # "fewer turns" item, 2026-11-12): a higher turn charge, and gravel avoided, on the ride
    # type's own costing.
    fewer_turns: bool = False
    paved: bool = False
    # A higher weight on the junction waits than the ride type's own (`presets.wait_weight_for`;
    # the owner, 2026-11-20: "let the MCP server increase those penalties more"): a second
    # stopped counts this many seconds of riding in the ranking, up to `presets.MAX_WAIT_WEIGHT`.
    # None: the ride type's. The waits shown are unchanged.
    wait_weight: float | None = None
    # The rider's "Sharp turns" (`presets.sharp_turn_weight_for`; the owner, 2026-11-20: "I find
    # sharp turns pretty fun, but I hate standing at lights"): what a sharp turn's extra and the
    # seconds turns lose to braking count in the ranking, 0 to 5. None: the ride type's.
    sharp_turn_weight: float | None = None
    # The rider's "Turns" (`presets.MAX_TURN_COST_S`): what a plain turn counts as, in seconds, 0
    # to 60, in place of the ride type's own and of "Fewer turns". None: the ride type's.
    turn_cost_s: float | None = None
    # The rider's "Sharp bends" (`presets.MAX_BEND_WEIGHT`): what a second lost slowing for a bend
    # counts as in `core.bend_round` and among equally calm routes, 0 to 5. 0: bends are not read.
    bend_weight: float = 0.0
    # "Keep to roads, not trails" (trails off): plan on the no-trail graph, whatever the ride type
    # (`presets.variant_for_ride`). Mass Ride is always on it.
    trails_off: bool = False
    # The rider's "Target distance" (metres, OWNER-DECISIONS 271), for the top of the
    # stress slider only (`presets.maxcalm_for`): a soft goal with a hard ceiling
    # (`presets.target_ceiling_m`); None: no target, `presets.default_ceiling_m`.
    target_distance_m: int | None = None
    # The rider's total system weight in kilograms (OWNER-DECISIONS 264): rider, bike
    # and load, for the effort the Hills slider's avoid half weighs at the top of the
    # stress slider; None: `presets.system_weight_for`.
    system_weight_kg: int | None = None
    # Off by default: the answer lists EVERY junction with its cost (`junctions_debug`),
    # flagged or not, for re-running a sample with all junctions counted (468).
    debug_junctions: bool = False
    # Mountain Bike only: the hardest trail level the rider takes, 1-4 (docs/MTB-TOPO-PLAN.md,
    # slice 6); None: `routemaker.mtbmode.DEFAULT_MAX_LEVEL`, level 2.
    mtb_level: int | None = None
    # Mountain Bike only, the second pass: the trail level the rider prefers, 1-4, never above
    # `mtb_level` (`mtbmode.preferred_level`); None: level 2, or `mtb_level` where that is lower.
    mtb_preferred: int | None = None
    # "Easy MTB trails" (the owner, 2026-11-08; `presets.EASY_MTB_PRESETS`): plan on the off-road
    # graph as Gravel does and steer off the trails rated 2 or harder (`core.easy_mtb`); with
    # `mtb_level` 2 to 4 beside it (the Surface setting, 2026-11-21), on the Mountain Bike graph
    # and off the trails harder than that.
    easy_mtb: bool = False
    # v0.7.0 "Route through anyway": the closures this plan routes through (their ids).
    closure_bypass: tuple[str, ...] = ()
    # Cargo and Tandem, "Go around" on a barrier's mark (`core.barriers.avoid_set`): the
    # barriers, as [lon, lat] to six decimals, this plan is planned round as an impassable one.
    barrier_avoid: tuple[tuple[float, float], ...] = ()
    # A dirt trail a point is on is ridden on a ride type that does not plan on them
    # (`core.trail_touch`); False plans on the ride type's own graph alone. Set by `plan`.
    trail_touch: bool = True
    # The dirt trails each point touches, in order, once looked up (None: not yet). Set by
    # `plan`.
    trail_touched: tuple[frozenset[int], ...] | None = None
    # A ride's re-plan: the first point is the rider, so a dirt trail there counts, and any
    # dirt trail may be ridden (`core.trail_touch`). `dirt_ridden`: the rider has been on one
    # this ride, so any may be ridden wherever the rider is now.
    ride_replan: bool = False
    dirt_ridden: bool = False
    # With `ride_replan`: the rider marked a dirt trail closed earlier this ride (an answer's
    # `dirt_closed`), so no dirt trail is ridden, whatever `blocked` still holds.
    dirt_closed: bool = False
    # With `ride_replan`: the rider pressed Ride's "End mountain biking" (the owner, 2026-11-08:
    # "route you off mtb trails and onto something easier"). The ride leaves the Mountain Bike and
    # off-road graphs for the standard one (`presets.variant_for_ride`), "Easy MTB trails" goes
    # off, and no dirt trail is ridden, as after `dirt_closed`.
    mtb_done: bool = False
    # The dirt trails such a plan found for itself, each a short strip across it (a ring),
    # left out as `blocked` is. Set by `plan`.
    trail_strays: tuple[tuple[tuple[float, float], ...], ...] = ()
    # A Mass Ride leaves the rail streets near it out of every request (`core.mass_rails`,
    # OWNER-DECISIONS 289); False once no route was found without them. Set by `plan`.
    mass_rails: bool = True
    # v0.9.1, Go and a ride: DDOT's permits, which say a road may be closed
    # (`routemaker.workzones.possible`), left off the answer. A plan flags them only.
    closures_now: bool = False
    # v0.8.2, Ride's "Road closed" button: stretches of road the rider found closed on this
    # ride, each a line of (lon, lat), left out of every request the plan makes.
    blocked: tuple[tuple[tuple[float, float], ...], ...] = ()
    # Via points (v0.7.0, "Via points vs stops"): the indices of the rider's points that
    # only shape the route. The router passes them without a U-turn or a stop
    # (`VIA_LOCATION_TYPE`); every other point is a stop ("break"), as before.
    vias: tuple[int, ...] = ()
    # The points the rider asked for exactly where they put them (the request's `exact_points`;
    # the owner, 2026-12-14: "there needs to be a mechanism to force a
    # point"): never moved to a street front, a kerb or a bike way (`street_front`).
    exact: tuple[int, ...] = ()
    # The pace the plan's costing rides at instead of the ride type's own (km/h); None: its
    # own. Set by the rider's Riding speed (`presets.rider_speed`), and by a transit trip's lines
    # priced as Novice on a share bike (`api._transit_body`, `novice_legs` on Bikeshare + Transit),
    # so the lines are timed as its candidates were.
    cycling_speed_kmh: float | None = None
    # Novice and Nervous's walks past a short busy stretch (`core.novice_walks`); off for a
    # transit trip's lines priced as Novice (`novice_legs`), which say no walks.
    novice_walks: bool = True
    # An opened file's line to follow exactly, [(lon, lat), ...] (`core.follow`); None: plan.
    follow: tuple[tuple[float, float], ...] | None = None
    # Follow it exactly, rules or not (`core.follow.EXACT`): the manual mode.
    follow_exact: bool = False
    # Plan's manual mode (v0.9.1): the legs the rider drew as straight lines, by index (leg i
    # runs from point i to point i + 1); the others are routed (`_drawn`).
    straight: tuple[int, ...] = ()
    # "Make it a loop" (OWNER-DECISIONS 266): return to the start by a different way.
    # A ride whose last point is its first is a loop whatever this says.
    loop: bool = False
    # A ride's re-route: the way the rider is going at the first point (degrees clockwise from
    # north), so the route sets off that way rather than turning round (`plan_onward`); None:
    # either way.
    heading: float | None = None
    # The same heading, as the request gave it, kept where `plan_onward` plans without
    # `heading` first: what the dirt-trail rule reads of a ride's re-plan (is the rider going
    # along the trail at the fix, `trail_touch.followed`), whichever of its plans this is.
    fix_heading: float | None = None
    # A re-route after the rider has ridden on past two U-turns (the owner, 2026-10-20: "give two
    # reroutes and on the third time assume that the user wants to stay on that path"): the route
    # that sets off ahead is taken whatever turning round would save (`plan_onward`).
    ahead_only: bool = False
    # Mass Ride's "Anticipated ride size" (PLAN items 128, 129), riders: the capacity a road
    # needs, which the route choice prices (`choose_by_capacity`); None: 500.
    ride_size: int | None = None
    # The graph this plan is made on in place of `presets.variant_for_ride`'s; None: that one.
    # Set by `plan` alone, for the weekend plan it makes beside a ride's own (`_plan_twice`):
    # such a plan never falls back to another graph (it is given up instead).
    graph: str | None = None
    # Plan's "Out and back" (Stephen 2026-11-13): with `loop`, come back the same way: the way
    # back is planned as any leg is, not pushed off the way out (`refine.make_loop`). Appended.
    out_and_back: bool = False
    # Planned for possible ice or snow (the owner, 2026-12-06; `routemaker.ice_spots`): steep
    # descents and bridges are priced in the route choice and listed on the answer. The page
    # asks it when the ride's weather says so and the rider has not switched it off, with how
    # likely it reads it (`ice_spots.LEVELS`), which scales the prices; None: not asked. Appended.
    ice: str | None = None
    # Points, (lon, lat), whose ways every request of this plan leaves out (`exclude_locations`),
    # and the rounds that keep their exclusions keep (`refine.Context.kept_excludes`). Set by
    # `_fast_direct` alone, for Fast's candidate asked off the long sidewalk it brought
    # (`_fast_sidewalk_points`); never by a rider. Appended.
    exclude_points: tuple[tuple[float, float], ...] = ()
    # A ride's automatic re-route (the owner, 2026-12-16: "people will make turns due to current
    # conditions, like a right turn at a red light ... It shouldn't just try putting back on the
    # route"): the stretch of the planned line the rider just left, a line of (lon, lat). Left out
    # of a second plan where the first rides back along it (`plan_onward`), trimmed and cut as a
    # marked road is but never by the rider (`work_zones.left_rings`); never said or warned of.
    # Appended.
    left: tuple[tuple[float, float], ...] = ()
    # A ride's re-route on a busy road (the owner, 2026-12-16: "If it's a busy road, then perhaps
    # a turn around at a signal"): the signal ahead, (lon, lat), where the route may turn round
    # (`_turn_at_signal`). Set by `plan_onward` alone. Appended.
    turn_at: tuple[float, float] | None = None
    # The rider's "Avoid ferries" (the owner, 2027-01-02; `core.ferries`): no ferry where there
    # is any way by land. Appended.
    avoid_ferries: bool = False
    # A seasonal ferry is left out on a day it does not run (`core.ferries`): the ride's own day
    # (`zones_at`), else today. False on a very long trip's stretches, which have no date.
    ferry_seasons: bool = True

    @property
    def turn_choice(self) -> bool | float:
        """The rider's turn choice for `presets.with_rider_choices`: "Turns" in seconds where
        set, else whether "Fewer turns" is on."""
        return self.fewer_turns if self.turn_cost_s is None else float(self.turn_cost_s)


def _same_pace(options: dict, request: dict) -> dict:
    """`options` (a fresh `presets.costing`) at the pace `request` is routed at, so a derived
    request (the detour probe, the target fit, the middle of the hills) times its route as the
    plan's own does (`Dials.cycling_speed_kmh`)."""
    speed = ((request.get("costing_options") or {}).get("bicycle") or {}).get("cycling_speed")
    if speed is not None:
        options["bicycle"]["cycling_speed"] = speed
    return options


# How a via point is sent to the router (v0.7.0, "Via points vs stops"). The plan names
# Valhalla's "through" (no forced stop, no U-turn). "break_through" is the same at the
# point itself (no U-turn) but keeps the leg there, so the answer keeps one leg per point
# and every per-leg figure (`leg_ends`, the calm search's legs, the stop list's distances)
# lines up with the rider's points as before; the page does not announce or number a via
# point, and the description lists it as "Via point at ..." and reads the turn at it as
# any other (`via_boundaries`, round-3 audit D29), so nothing reads it as a stop.
VIA_LOCATION_TYPE = "break_through"


def location_type(index: int, count: int, vias: tuple[int, ...]) -> str:
    """The router's type for the rider's point `index` of `count`: a via point's
    (`VIA_LOCATION_TYPE`) where the point is one and not an end, else a stop's."""
    if 0 < index < count - 1 and index in vias:
        return VIA_LOCATION_TYPE
    return "break"


def location_radius(index: int, count: int, vias: tuple[int, ...]) -> int:
    """The router's `radius` for the rider's point `index` of `count`: a via point's
    (`VIA_RADIUS_M`, the way it sits on) where `location_type` makes it one, else a stop's."""
    if location_type(index, count, vias) == VIA_LOCATION_TYPE:
        return VIA_RADIUS_M
    return STOP_RADIUS_M


def via_boundaries(count: int, vias, legs: int) -> tuple[int, ...]:
    """The leg boundaries the route rides through at a via point, for the description
    (`describe_route`), each by the number of the leg it begins: the rider's point there,
    one of `vias` (`location_type`). Empty where the answer's legs are not one per gap
    between the `count` points, as then a boundary is not known to be a point's."""
    if legs != count - 1:
        return ()
    return tuple(sorted(i for i in set(vias or ()) if 0 < i < count - 1))


# Novice and Nervous (v0.7.0 plan): real LTS 3 or worse along the bike route past this
# (metres, about a block, so a crossing of a busy road is not counted as riding on it), or a
# route held at the ceiling, offers transit and bikeshare beside it (`novice_note`).
NOVICE_BUSY_SLACK_M = 80.0


def _busy_weight(cls, exposure: presets.Exposure) -> float:
    """What a metre of a busy piece weighs in `busiest_stretch`: the ride's own exposure
    weight for its real level (LTS 3, LTS 4, Avoid), a half step the midpoint of its two."""
    by_tier = {"3": exposure.lts3, "4": exposure.lts4, "5": exposure.avoid}
    above = {"3": exposure.lts4, "4": exposure.avoid, "5": exposure.avoid}
    tier = cls[0]
    weight = by_tier[tier]
    if getattr(cls, "half", False):
        weight = (weight + above[tier]) / 2.0
    return weight


def busy_stretches(
    pieces: list, classes: list, exposure: presets.Exposure | None = None
) -> list[dict]:
    """Every run of real LTS 3 or worse along a route, by the road's name, the worst first:
    each with its name (None where the road has none), its metres, its level (below), and
    where it begins and ends (`from` and `to`, [lon, lat], the middles of its first and last
    pieces, near enough for the stations around them; v0.11.0, the transit hop past it,
    `transit.plan_bike`'s `hop`). Worst by its metres weighed at the ride's exposure weights
    (`exposure`, Novice's where not given): the r5 panel, 2026-12-11 (Novice finding 2),
    Columbia to Ellicott City named 1,229 m of LTS 3 on Frederick Road, not the 520 m of
    unwalked LTS 4 on Columbia Road, which weighs four times as much at Novice's 8 to 1.

    A run no longer than a crossing (NOVICE_BUSY_SLACK_M, the line the busy total already
    reads by) comes after every longer one, whatever its level: the R7 panel, Novice finding
    2.4, Fort Myers led with "36 ft" of a crossing piece and Fairfax with 130 ft of path while
    266 m of University Drive went unnamed.

    The r8 panel of 2026-12-11 (Novice 4), two rules more, each by the run's own metres:

    - A run that rides more than a crossing's length of real LTS 4 or worse (`lts4_m`, past
      NOVICE_BUSY_SLACK_M) comes before every run that does not, whatever their lengths: on
      this ride LTS 4 is Avoid, and Bowie to Jug Bay led with Croom Road (LTS 3) while White
      House Road and Old Crain Highway (LTS 4, ridden unwalked) came fourth and fifth.
    - A run's `level` is the worst level more than a crossing's length of it is at or above,
      and where no level has that much, the level most of its metres are at: one short piece
      no longer names the whole run (Sarasota listed "LTS 4, 0.2 mi (316 m)" for a path with
      47 m of LTS 4). `lts4_m` is the run's metres at real LTS 4 or worse, which
      `novice_note`'s `busy_lts4_m` adds up. No number new: the crossing's length is the
      line the flag already reads by.

    Round 10 (the r9 panel, Novice 3): a short run was taken for a crossing by its length
    alone. Glenmont to Olney rode 9 m of Bel Pre Road at LTS 4, from a side path's end to
    the signal, and nothing said so. Each run now says `on_road_lts4_m`, its metres at real
    LTS 4 or worse on a named road's own carriageway (`novice_walks.ALONG_USES`): riding
    along the road, which a crosswalk, a turn channel or a path across it is not. The flag
    names a run with any (`novice_note`)."""
    weights = exposure or presets.EXPOSURE_NOVICE
    # [name, metres, metres by level, first piece, last piece, weighed, on-road LTS 4+ metres]
    runs: list[list] = []
    last = None
    for piece, cls in zip(pieces, classes, strict=False):
        tier = cls[0]
        busy = tier in ("3", "4", "5")
        if not busy:
            last = None
            continue
        names = getattr(piece, "names", None) or ()
        name = names[0] if names else None
        weighed = piece.metres * _busy_weight(cls, weights)
        on_road = (
            piece.metres
            if tier in novice_walks.WALK_TIERS
            and name
            and getattr(piece, "use", "") in novice_walks.ALONG_USES
            else 0.0
        )
        if last is not None and last[0] == name:
            last[1] += piece.metres
            last[2][int(tier)] += piece.metres
            last[4] = piece
            last[5] += weighed
            last[6] += on_road
        else:
            by_level = {3: 0.0, 4: 0.0, 5: 0.0}
            by_level[int(tier)] = piece.metres
            last = [name, piece.metres, by_level, piece, piece, weighed, on_road]
            runs.append(last)

    def lts4_m(run: list) -> float:
        return run[2][4] + run[2][5]

    runs.sort(
        key=lambda run: (
            run[1] > NOVICE_BUSY_SLACK_M,
            lts4_m(run) > NOVICE_BUSY_SLACK_M,
            run[5],
        ),
        reverse=True,
    )
    return [
        {
            "name": name,
            "metres": round(metres, 1),
            "level": _run_level(by_level),
            "lts4_m": round(by_level[4] + by_level[5], 1),
            "on_road_lts4_m": round(on_road, 1),
            "from": [round(first.lon, 6), round(first.lat, 6)],
            "to": [round(final.lon, 6), round(final.lat, 6)],
        }
        for name, metres, by_level, first, final, _weighed, on_road in runs
    ]


def _run_level(by_level: dict[int, float]) -> int:
    """A busy run's level from its metres at each (`busy_stretches`): the worst level more
    than a crossing's length (NOVICE_BUSY_SLACK_M) of it is at or above; where none has that
    much (a run no longer than a crossing), the level most of its metres are at, the worse
    of two with as many."""
    for level in (5, 4):
        if sum(metres for at, metres in by_level.items() if at >= level) > NOVICE_BUSY_SLACK_M:
            return level
    if sum(by_level.values()) > NOVICE_BUSY_SLACK_M:
        return 3
    return max(by_level, key=lambda at: (by_level[at], at))


def busiest_stretch(
    pieces: list, classes: list, exposure: presets.Exposure | None = None
) -> dict | None:
    """The busiest run of real LTS 3 or worse along a route (`busy_stretches`' first); None
    where there is no such run."""
    runs = busy_stretches(pieces, classes, exposure)
    return runs[0] if runs else None


def novice_note(
    stress_m: dict,
    calm_search: dict | None,
    busiest: dict | None,
    walked_m: float = 0.0,
    walks: list[dict] | None = None,
    detour: dict | None = None,
    stretches: list[dict] | None = None,
) -> dict:
    """Novice and Nervous's reading of its own route (v0.7.0 plan, item 4): its real LTS 3
    and worse metres ridden, the busiest stretch ridden, whether the search was held at the
    ceiling, and whether to offer Own bike + Transit and Bikeshare + Transit beside it. The
    busy stretches walked instead (v0.11.0, `core.novice_walks`: `walked_m` of them, the
    walks themselves in `walks`) are not ridden, and are left out of the busy metres.
    The offer is made for a long way round too: where the answer's own detour warning
    (`detour`, `routemaker.detour`: past 1.5 times the direct route) is a warning or a strong
    one (the 2026-12-10 route review, gentle 2: Glenmont to Olney, 1.84 times the direct route
    and 88 minutes, drew no offer because little of it was busy).

    `stretches` (`busy_stretches`): every busy run the flag is to name, the worst first, each
    longer than a crossing (NOVICE_BUSY_SLACK_M), and `busy_lts4_m`, the metres of them at
    LTS 4 or worse. The R7 panel, Novice finding 2.4 (the owner, 2026-12-11: an unavoidable
    busy stretch "should be clearly flagged"): Bowie to Jug Bay said "Croom Road, 0.8 mi" on
    a trip with 4.9 mi of busy road on eight roads, 387 m of it unwalked LTS 4.

    Round 10 (the r9 panel, Novice 3; the owner: real LTS 4 is Avoid for this rider at any
    length, and what cannot be avoided is flagged): a run no longer than a crossing is named
    too where it is not one, that is where any of it is real LTS 4 or worse ridden on the
    road's own carriageway (`busy_stretches`' `on_road_lts4_m`). It is named and counted in
    `busy_lts4_m`; nothing is refused for it (a price, not a veto: the rounds weigh it as
    they did). The longer runs still come first."""
    named = [
        run
        for run in stretches or []
        if run["metres"] > NOVICE_BUSY_SLACK_M or run.get("on_road_lts4_m", 0.0) > 0
    ]
    busy_m = max(0.0, sum(float(stress_m.get(key, 0.0)) for key in ("3", "4", "5")) - walked_m)
    held = bool(calm_search) and (calm_search or {}).get("limited") == "ceiling"
    long_way = (detour or {}).get("level") in (detour_rules.WARNING, detour_rules.STRONG)
    # `over_ceiling` is the busy stretch kept because the calmer way was too long, not merely
    # a search that stopped at its ceiling: a calm route at about 1.0 times the direct one
    # never says it (the 2026-12-10 route review, R5 Novice panel, low item). Novice and
    # Nervous has no ceiling of its own (Stephen 2026-12-11: "No cap"), so the only one
    # left is the rider's own target distance's (`presets.target_ceiling_m`): with none set,
    # it is never said.
    busy = busy_m > NOVICE_BUSY_SLACK_M
    return {
        "busy_m": round(busy_m, 1),
        "busiest": busiest,
        "stretches": named,
        # The metres at real LTS 4 or worse themselves (`busy_stretches`' `lts4_m`), not the
        # whole of each run whose worst piece is (the r8 panel, Novice 4: Sarasota said 316 m
        # for 67 m ridden); a stretch given without them (an older caller) counts whole.
        "busy_lts4_m": round(
            sum(run.get("lts4_m", run["metres"] if run["level"] >= 4 else 0.0) for run in named),
            1,
        ),
        "over_ceiling": held and busy,
        "transit": busy or held or long_way,
        "walked_m": round(walked_m, 1),
        "walks": walks or [],
    }


# A ride ends where it starts if its last point is within this of its first (metres).
LOOP_SAME_M = 50.0


def is_round_trip(points: list) -> bool:
    """Whether the points start and end in the same place, with a place between."""
    return len(points) >= 3 and haversine(Point(*points[0]), Point(*points[-1])) <= LOOP_SAME_M


def loop_wanted(points: list, flag: bool, preset_name: str) -> bool:
    """Whether a plan is a loop (OWNER-DECISIONS 266): the rider asked for one, or the
    ride ends where it starts. Not on a Mass Ride, which is one route by design."""
    return preset_name != "mass-ride" and len(points) >= 2 and (flag or is_round_trip(points))


def loop_points(points: list, loop: bool) -> list:
    """The points a loop is planned through: the rider's, and the start again unless
    the ride already ends there."""
    if not loop or is_round_trip(points):
        return points
    return [*points, points[0]]


# A piece is on a stretch ridden before where a piece ridden before on the same way has its
# middle within this many metres (routing hunt 4, M4-2). Pieces run between the trace's shape
# vertices, so the same stretch ridden either way has the same middle; the slack is for a
# piece cut short at a stop. Claude's default, not measured.
RIDDEN_MATCH_M = 5.0


class Ridden:
    """The stretches a route has ridden so far, by way and place: a piece is on one where
    a piece ridden before is on the same way with its middle within RIDDEN_MATCH_M. A long
    trail mapped as one way is not ridden in full once any part of it is (M4-2: a loop's
    way back on another part of a perimeter trail is no repeat)."""

    def __init__(self, pieces=()) -> None:
        self._cells: dict[tuple[int, int, int], list[tuple[float, float]]] = {}
        for piece in pieces:
            self.add(piece)

    @staticmethod
    def _xy(piece) -> tuple[float, float]:
        return (
            piece.lon * 111_320.0 * math.cos(math.radians(piece.lat)),
            piece.lat * 110_540.0,
        )

    def add(self, piece) -> None:
        if not piece.way_id:
            return
        x, y = self._xy(piece)
        cell = (piece.way_id, math.floor(x / RIDDEN_MATCH_M), math.floor(y / RIDDEN_MATCH_M))
        self._cells.setdefault(cell, []).append((x, y))

    def has(self, piece) -> bool:
        if not piece.way_id:
            return False
        x, y = self._xy(piece)
        cx, cy = math.floor(x / RIDDEN_MATCH_M), math.floor(y / RIDDEN_MATCH_M)
        return any(
            math.hypot(x - ox, y - oy) <= RIDDEN_MATCH_M
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            for ox, oy in self._cells.get((piece.way_id, cx + dx, cy + dy), ())
        )


def loop_stats(pieces: list, leg_runs: list) -> dict | None:
    """What a loop's way back shares with its way out, from its traced pieces and the
    run of pieces of each leg: `shared_m` of `return_m` metres, as `overlap_pct`; None
    where the last leg was not traced. Shared is the stretches the way out rode
    (`Ridden`), not every metre of a way it touched (M4-2)."""
    if len(leg_runs) < 2 or not isinstance(leg_runs[-1], tuple):
        return None
    start, end = leg_runs[-1]
    out = Ridden(pieces[:start])
    back = pieces[start:end]
    shared = sum(piece.metres for piece in back if out.has(piece))
    total = sum(piece.metres for piece in back)
    return {
        "shared_m": round(shared, 1),
        "return_m": round(total, 1),
        "overlap_pct": round(100.0 * shared / total, 1) if total > 0 else None,
    }


# How many alternatives a climb search asks the router for, besides its best
# route. The service's `max_alternates` is 3 (valhalla/valhalla-*.json).
SEEK_ALTERNATES = 3

# The longest straight-line span a climb search runs on. Measured on the live
# standard router (2026-09-27, host loaded): three alternates roughly doubled a
# warm 12 km search (0.2 s to 1-2 s) and a warm 65 km one (1.9 s to 3.6 s),
# but a cold 65 km search took 51 s with them and 39 s without, past the 40 s
# budget either way. Past this span the direct route is kept and the answer
# says so, rather than risking a 503 for a route that was always available.
SEEK_MAX_SPAN_M = 50_000

# The avoid half's span, shorter: it is where Cargo, Group Ride, E-bike and
# Mass Ride start, so most of their rides ask for alternatives, and on the live
# router (OPS review, 2026-09-28, host loaded) a 42-48 km request with them took
# 43-47 s where the plain one answered in 33 s.
AVOID_MAX_SPAN_M = 25_000

# How much longer a way on the map is than its straight line, for how far from the rider's
# points a climb search can go (`zones_reach_m`): run_plan's first guess too.
ROUTED_PER_STRAIGHT = 1.3


def zones_reach_m(
    points: list,
    climb_seek: bool,
    hills: int,
    target_m: float | None,
    preset_name: str | None = None,
) -> float:
    """How far from the straight lines through `points` the plan can go, for the closures it
    looks up (audit 2026-11-05: a closure more than 5 km from the points was neither routed
    round nor warned of): a climb search between two points up to `seek_distance_ratio` times
    the direct way, a plan sized to the rider's target up to its ceiling. 0 otherwise (the
    closures' own margin, `rules.BOX_MARGIN_M`)."""
    reach = 0.0
    if climb_seek and (len(points) == 2 or legs_seekable(points, False)):
        # A plan with stops or a loop is sought leg by leg (`legs_seekable`), each leg within
        # its share of the budget.
        straight = sum(
            haversine(Point(*a[:2]), Point(*b[:2]))
            for a, b in zip(points, points[1:], strict=False)
        )
        allowed = presets.seek_distance_ratio(hills) * ROUTED_PER_STRAIGHT * straight
        reach = work_zones.rules.detour_reach_m(points, allowed)
    if target_m:
        allowed = presets.target_ceiling_m(target_m, preset_name)
        reach = max(reach, work_zones.rules.detour_reach_m(points, allowed))
    return reach


# The most a request for alternatives may take before it is asked again
# without them, inside what is left of the budget: the search for a better
# climb or a gentler route is worth a few seconds, not the ride.
ALTERNATES_TIMEOUT_S = 18

# The weekend router, a fourth service that may not be up yet (between the
# deploy and `up -d valhalla-weekend`) or may hang: one call to it may take at
# most this long before the ride is planned on the standard graph, and a
# failure is remembered this long, so every weekend ride in the meantime goes
# straight to the standard graph instead of paying the failure again.
WEEKEND_TIMEOUT_S = 15
WEEKEND_FAILURE_TTL_S = 60

# The traffic-wins check (`no_busier_than_middle`) runs after the ride's own
# route and before the answer's traces, so it must leave those traces their
# time: the middle call and its two exposure traces run inside what is left of
# the budget less this reserve, and are skipped - the hill-avoiding route kept -
# when less than MIDDLE_MIN_S would be left for the middle call (correctness
# review, round 3: a slow first route and a hung middle call answered at 37 s
# with the whole breakdown "unknown").
MIDDLE_TRACE_RESERVE_S = 8
MIDDLE_MIN_S = 4
_weekend_failed_at: float | None = None
# The off-road router (`Variant.OFFROAD`, Gravel and Mountain Goat) is a fifth
# service and falls back to the standard graph exactly as the weekend one does,
# on the same timeout and failure memory: a deployment that has not built it
# yet, or whose router is down, still answers, without the mountain-bike class.
_offroad_failed_at: float | None = None
# The Mountain Bike router (`Variant.MTB`, docs/MTB-TOPO-PLAN.md, slice 6), a sixth behind the
# same profile, falls back the same way: the ride is then planned on the standard graph and
# its answer says so (`mtb.limited` = no_mtb_graph).
_mtb_failed_at: float | None = None
# The Road Bike router (`Variant.PAVED`), a seventh behind the same profile, falls back the
# same way: the ride is then planned on the standard graph, where gravel is packed gravel, and
# the page warns the rider from the answer's `variant` (frontend/src/lib/roadBike.ts).
_paved_failed_at: float | None = None
# Road Bike's weekend router (`Variant.PAVED_WEEKEND`; the owner, 2026-11-08: "Road bikes
# absolutely use those parkways on the weekends. It's probably their most common destination.",
# "New weekend graph"), an eighth behind the same profile. It falls back to the paved graph, not
# the standard one (`TWIN_FALLBACK`): a weekend Road Bike ride whose weekend router is down or
# unpromoted keeps its paved pricing and loses only the car-free parkways, and if the paved
# router is down too it goes on to the standard graph, where the page's Road Bike warning says
# so (frontend/src/lib/roadBike.ts, which also says when the parkways were lost).
_paved_weekend_failed_at: float | None = None
TWIN_VARIANTS = (
    Variant.WEEKEND.value,
    Variant.OFFROAD.value,
    Variant.MTB.value,
    Variant.PAVED.value,
    Variant.PAVED_WEEKEND.value,
)
# The graph a twin falls back to while it is not served; the standard graph where none is named.
TWIN_FALLBACK = MappingProxyType({Variant.PAVED_WEEKEND.value: Variant.PAVED.value})


def twin_fallback(variant: str) -> str:
    """The graph a ride on twin `variant` is planned on while that twin is not served."""
    return TWIN_FALLBACK.get(variant, Variant.STANDARD.value)


# The graphs whose rides take a dirt trail the rider touched (`core.trail_touch`): the standard
# graph and its weekend twin, which a Saturday or Sunday daytime ride plans on (a weekday holiday
# is off-peak, on the standard graph: `routemaker.ridetime`), and the e-bike graph (the E-bike
# ride type, Cargo with assist, a share e-bike). Each closes the dirt trails
# (`pipeline.trail_closures.graph_reason` lifts the mountain-bike class on the off-road and
# Mountain Bike graphs only), and a touched ride is planned on the off-road graph instead, with
# the ride type's own costing. The e-bike graph was left out until hunt R4 (2026-11-08): an
# E-bike rider's stop on a Northwest Branch trail snapped to the nearest open way, and Ride
# turned them off the trail they were on, the Lake Needwood complaint the owner fixed for
# Default. The off-road graph has no `electric_bicycle=no` bar (`pipeline.variants`), which
# the coverage had no way carrying when checked (docs/DEVELOPMENT.md, "Trails off", 463a).
# Road Bike's paved graph stays out: a road bike is not taken onto dirt.
TRAIL_TOUCH_VARIANTS = frozenset(
    {Variant.STANDARD.value, Variant.WEEKEND.value, Variant.EBIKE.value}
)
# The graphs a plan with trails opened (`trail_touch`) is made on, whose other trails are left
# out as strays: the off-road graph, and Mountain Bike's after "End mountain biking" from a trail.
STRAY_GRAPHS = frozenset({Variant.OFFROAD.value, Variant.MTB.value})


def _weekend_down() -> bool:
    return _weekend_failed_at is not None and clock() - _weekend_failed_at < WEEKEND_FAILURE_TTL_S


def _offroad_down() -> bool:
    return _offroad_failed_at is not None and clock() - _offroad_failed_at < WEEKEND_FAILURE_TTL_S


def _mtb_down() -> bool:
    return _mtb_failed_at is not None and clock() - _mtb_failed_at < WEEKEND_FAILURE_TTL_S


def _paved_down() -> bool:
    return _paved_failed_at is not None and clock() - _paved_failed_at < WEEKEND_FAILURE_TTL_S


def _paved_weekend_down() -> bool:
    return (
        _paved_weekend_failed_at is not None
        and clock() - _paved_weekend_failed_at < WEEKEND_FAILURE_TTL_S
    )


def _twin_down(variant: str) -> bool:
    if variant == Variant.PAVED_WEEKEND.value:
        return _paved_weekend_down()
    if variant == Variant.PAVED.value:
        return _paved_down()
    if variant == Variant.MTB.value:
        return _mtb_down()
    return _offroad_down() if variant == Variant.OFFROAD.value else _weekend_down()


def _promoted_row(variant: str) -> bool:
    """Whether a build of this variant has been promoted: its settings row
    exists. A deployment before its first rebuild with the graph, or after a
    rollback that withdrew it, has none."""
    from core.models import ValhallaUpstream

    return ValhallaUpstream.objects.filter(variant=variant).exclude(build_id="").exists()


def _weekend_is_promoted() -> bool:
    return _promoted_row(Variant.WEEKEND.value)


def _offroad_is_promoted() -> bool:
    return _promoted_row(Variant.OFFROAD.value)


def _mtb_is_promoted() -> bool:
    return _promoted_row(Variant.MTB.value)


def _paved_is_promoted() -> bool:
    return _promoted_row(Variant.PAVED.value)


def _paved_weekend_is_promoted() -> bool:
    return _promoted_row(Variant.PAVED_WEEKEND.value)


def _is_promoted(variant: str) -> bool:
    if variant == Variant.PAVED_WEEKEND.value:
        return _paved_weekend_is_promoted()
    if variant == Variant.PAVED.value:
        return _paved_is_promoted()
    if variant == Variant.MTB.value:
        return _mtb_is_promoted()
    if variant == Variant.OFFROAD.value:
        return _offroad_is_promoted()
    return _weekend_is_promoted()


def _served_variant(variant: str) -> str:
    """`variant`, or the first graph down its fallback chain (`twin_fallback`) that is not
    known down and has a promoted build: the standard graph at the end."""
    while variant in TWIN_VARIANTS and (_twin_down(variant) or not _is_promoted(variant)):
        fallback = twin_fallback(variant)
        logger.info("the %s graph is not being served; planning on the %s graph", variant, fallback)
        variant = fallback
    return variant


def _mark_weekend(ok: bool) -> None:
    global _weekend_failed_at
    _weekend_failed_at = None if ok else clock()


# A twin router that times out (`RouterTimedOut`) is marked down only at this many timeouts
# in a row, each within WEEKEND_FAILURE_TTL_S of the one before; an answer in between starts
# the count again. One timeout falls back for that plan alone (r5 panel 2026-12-11, Gravel
# finding 1: one slow off-road call put every Gravel and Mountain Goat plan for the next minute
# on the standard map, 4 of 15 plans). A router that cannot be reached at all (refused, a
# server error) is still marked down at once. Two, so a hung router costs at most two plans
# WEEKEND_TIMEOUT_S each before the rest go straight to the fallback: our default (unmeasured).
TWIN_TIMEOUTS_TO_MARK = 2
# Per twin: (timeouts in a row, when the last was).
_twin_timeouts: dict[str, tuple[int, float]] = {}


def _twin_timed_out(variant: str) -> bool:
    """Count a timeout of twin `variant`'s router; mark it down (`_mark_twin`) and answer
    True at the TWIN_TIMEOUTS_TO_MARK-th in a row, else False (the plan falls back alone)."""
    count, last = _twin_timeouts.get(variant, (0, float("-inf")))
    now = clock()
    count = count + 1 if now - last < WEEKEND_FAILURE_TTL_S else 1
    if count >= TWIN_TIMEOUTS_TO_MARK:
        _twin_timeouts.pop(variant, None)
        _mark_twin(variant, False)
        return True
    _twin_timeouts[variant] = (count, now)
    return False


def _twin_unanswered(variant: str, error: RouterUnavailable) -> None:
    """Remember that twin `variant`'s router did not answer: down at once where it could not be
    reached, and where it was only slow at the second timeout in a row (`_twin_timed_out`)."""
    if not isinstance(error, RouterTimedOut):
        _mark_twin(variant, False)
    elif not _twin_timed_out(variant):
        logger.warning("the %s router timed out; this request alone falls back", variant)


def _mark_twin(variant: str, ok: bool) -> None:
    global _offroad_failed_at, _mtb_failed_at, _paved_failed_at, _paved_weekend_failed_at
    if ok:
        _twin_timeouts.pop(variant, None)
    if variant == Variant.PAVED_WEEKEND.value:
        _paved_weekend_failed_at = None if ok else clock()
    elif variant == Variant.PAVED.value:
        _paved_failed_at = None if ok else clock()
    elif variant == Variant.MTB.value:
        _mtb_failed_at = None if ok else clock()
    elif variant == Variant.OFFROAD.value:
        _offroad_failed_at = None if ok else clock()
    else:
        _mark_weekend(ok)


def _climb_of(trip: dict) -> float:
    return climb_and_descent(
        [e for leg in trip.get("legs") or [] for e in leg.get("elevation") or []]
    )[0]


def grade_profile(trip: dict) -> list[tuple[float, float | None]]:
    """The trip's elevation profile, (metres along it, elevation), in the order
    ridden: the router samples every ELEVATION_INTERVAL_M along each leg."""
    profile: list[tuple[float, float | None]] = []
    offset = 0.0
    for leg in trip.get("legs") or []:
        heights = leg.get("elevation") or []
        length_m = float((leg.get("summary") or {}).get("length", 0.0)) * 1000.0
        # The router's last sample is at the leg's end, not a whole interval on: clamp, as
        # `routemaker.profile.sample_positions` does, or the leg's last window reads up to
        # an interval too long and its grade too gentle (terrain hunt 3, T3-7).
        profile.extend(
            (offset + min(i * ELEVATION_INTERVAL_M, length_m), h) for i, h in enumerate(heights)
        )
        offset += length_m
        # A leg's samples do not join the next leg's: a gap between them.
        profile.append((offset, None))
    return profile


def refine_flat_speed_ms(costing: dict) -> float:
    """`refine.flat_speed_ms`: the request's flat riding speed, metres a second."""
    from . import refine

    return refine.flat_speed_ms(costing)


def _quiet_cost(costing: dict) -> float:
    """`refine.quiet_cost_per_m`: the router's cost of a quiet metre at this costing."""
    from . import refine

    return refine.quiet_cost_per_m(costing)


def _router_cost(trip: dict) -> float:
    """Valhalla's own cost of a trip: its time with every cost-only penalty
    the request priced in (the stress penalty, the tier-5 entry charge, the
    grade penalty, maneuvers, gates). A body without it (an older router)
    falls back to the time."""
    summary = trip.get("summary") or {}
    return float(summary.get("cost", summary.get("time", 0.0)))


@dataclass(frozen=True)
class HillPrice:
    """What the route choice needs to price a trip's climbing (`hill_s`): the rider's system
    weight and flat speed, the hills slider's position (which sets the LT1 grade,
    `hill_cost.lt1_grade_for`), the request's `use_hills` (whose router charge is taken off),
    and, on the avoid half, the weight of the sustained-descent cost past the ride type's
    brake grade (`climbs.descent_cost_s`)."""

    mass_kg: float
    flat_ms: float
    hills: int
    use_hills: float
    descent_weight: float = 0.0
    brake_grade: float | None = None
    # A Mass Ride's or a Novice and Nervous ride's price for steep grades either way
    # (`routemaker.steep_grades`, the owner, 2026-10-26).
    steep: bool = False
    # An electric assist's watts up a climb (`hill_cost.ASSIST_W`; `assist_watts_for`), which
    # shorten the climbing time the rider pays (hunt finding E2, 2026-11-08) and the slider's
    # steepness penalty with it (Stephen, 2027-01-01); 0 on a bike without one.
    assist_w: float = 0.0
    # A plan for possible ice or snow (`routemaker.ice_spots`, the owner, 2026-12-06): steep
    # descents priced on every bike ride type (runs and walks: `walk_pricing.icy`). Its
    # bridges are priced where the route's pieces are read (`refine.Analysis.ice_m`); a trip
    # alone does not say where its bridges are. The weight of how likely the ice is
    # (`ice_spots.scale`); 0: not planned for it.
    ice: float = 0.0
    # DC's plowed streets (`routemaker.plowed.Plowed`), whose descents are clear; None: none.
    plowed: object = None
    # A trip's whole ice price, weighed seconds of flat riding (`ice_reader`: descents,
    # bridges, riders' reports and snow, as the search reads it, `refine.read_ice`); None
    # where the trips could not all be read in time, and the descents alone are priced.
    ice_read: Callable[[dict], float | None] | None = None
    # A plan for ice, not on Mountain Bike (`refine.Context.ice_hold_steep`, which it sets):
    # very steep descent a route adds is weighed at the ice price. The choice among the
    # router's routes here prices every descent already (`ice_s`), so it holds nothing more
    # (until round 8 it struck out each trip with more 8% descent than the router's own).
    ice_hold_steep: bool = False


def trip_line(trip: dict) -> list[tuple[float, float]]:
    """A trip's line of (lon, lat), its legs joined, in riding order."""
    return [p for leg in trip.get("legs") or [] for p in decode_polyline6(leg.get("shape", ""))]


def _icy_descents(trip: dict, profile: list, price: HillPrice) -> list:
    """A trip's steep descents on a plan for ice (`ice_spots.descents`), those on DC streets
    the plows have finished left out (`routemaker.plowed.on_line`)."""
    found = ice_spots.descents(profile)
    if not price.plowed or not found:
        return found
    legs = [
        (
            decode_polyline6(leg.get("shape", "")),
            float((leg.get("summary") or {}).get("length", 0.0)) * 1000.0,
        )
        for leg in trip.get("legs") or []
    ]
    return ice_spots.descents(profile, plowed_rules.on_line(legs, price.plowed))


def ice_descent_s(trip: dict, profile: list, price: HillPrice) -> float:
    """What a trip's steep descents cost a plan for ice, seconds of flat riding at "likely"
    (`ice_spots.descent_s_per_m`)."""
    return sum(
        s.length_m * ice_spots.descent_s_per_m(s.grade) for s in _icy_descents(trip, profile, price)
    )


def ice_s(trip: dict, profile: list, price: HillPrice) -> float:
    """What a plan for ice charges a trip in the choice among the router's routes, weighed
    seconds of flat riding: the plan's one ice price (`HillPrice.ice_read`, the search's own
    reading) where the trips could be read, else its steep descents alone."""
    whole = price.ice_read(trip) if price.ice_read is not None else None
    return price.ice * ice_descent_s(trip, profile, price) if whole is None else whole


def _snow_waived_s(trip: dict, against: dict, price: HillPrice) -> float:
    """The seconds of `trip`'s ice price the choice among the router's routes leaves out
    where it is weighed against `against`: the snow it pays over it, where `against` is the
    busier at the rider's own stress weights (`refine.snow_waived_m`'s rule, from the traces
    the ice price was read by: the rated metres' exposure past the Traffic-wins tolerance,
    or more LTS 4 and Avoid on a ride with the LTS 4 hold; no junctions are read here). 0
    where the trips were not read (`ice_reader`'s `busy`)."""
    from . import refine

    busy = getattr(price.ice_read, "busy", None)
    mine, theirs = (busy(trip), busy(against)) if busy else (None, None)
    if mine is None or theirs is None:
        return 0.0
    # Never the unpaved share (`refine.snow_waived_m`, the residual panel of 2026-12-11):
    # only the trail and side-path snow `trip` pays over `against`.
    waivable = min(mine[0] - theirs[0], (mine[0] - mine[3]) - (theirs[0] - theirs[3]))
    if waivable <= 0:
        return 0.0
    # On a narrow-tire ride each trip's snowed trail and side path count as exposure on its
    # own side (`refine.busier_than`): a plowed LTS 3 street is no busier than the trail.
    busier = theirs[1] + theirs[4] > refine._allowance(mine[1]) + mine[4] or (
        price.ice_read.hold_lts4 and theirs[2] > mine[2] + refine.LTS4_SLACK_M
    )
    if not busier:
        return 0.0
    # At most what the busier trip's extra exposure buys, a metre for a metre (the worth
    # rule's ratio at 80 and below, `refine.worth_ratio`; this choice has no slider rate):
    # a little busier waives a little snow. LTS 4 counts at the ride's own weight here.
    # On a narrow-tire ride less the snowed trail and side path `trip` rides over `against`,
    # counted as exposure above (`refine.snow_waived_m`): the excess alone buys the waiver.
    excess_m = theirs[1] - mine[1] - max(mine[4] - theirs[4], 0.0)
    bought_s = max(excess_m, 0.0) / price.flat_ms if price.flat_ms > 0 else 0.0
    return min(waivable, bought_s)


def _ice_cheaper(
    trip: dict, score: float, best: dict, best_score: float, price: HillPrice, quiet_cost: float
) -> bool:
    """Whether `trip` at `score` beats `best` at `best_score` in the choice among the
    router's routes (by more than HILLS_EPS_S), each one's snow left out against a busier
    one (`_snow_waived_s`); the plain comparison on a plan not for ice."""
    if price.ice and price.ice_read is not None:
        per_s = quiet_cost * price.flat_ms
        score -= per_s * _snow_waived_s(trip, best, price)
        best_score -= per_s * _snow_waived_s(best, trip, price)
    return score < best_score - HILLS_EPS_S


def _ice_take(
    trips: list[dict],
    scored: list[tuple[int, float]],
    best: int,
    index: int,
    score: float,
    price: HillPrice,
    quiet_cost: float,
) -> int:
    """The choice's best after `trips[index]` at `score` is weighed, `scored` holding the
    trips weighed before it (index, score). The first weighed is the best; a later one
    becomes it only where it is cheaper than the best (`_ice_cheaper`) and than every
    earlier trip whose snow is left out against it (`_snow_waived_s`), so a calm trip in
    between never hands a trail's choice to a busier one."""
    if not scored:
        return index
    by_index = dict(scored)
    trip = trips[index]
    if not _ice_cheaper(trip, score, trips[best], by_index[best], price, quiet_cost):
        return best
    if not (price.ice and price.ice_read is not None):
        return index
    for other, other_score in scored:
        if (
            other != best
            and _snow_waived_s(trips[other], trip, price) > 0
            and not _ice_cheaper(trip, score, trips[other], other_score, price, quiet_cost)
        ):
            return best
    return index


def ice_reader(
    variant: str,
    costing: dict,
    when: str,
    deadline: Deadline,
    traces: dict | None,
    ice: float,
    snow: bool,
    reports: tuple = (),
    plowed=None,
    roadway_only: bool = False,
    exposure=None,
    snow_scale: float = 1.0,
    snow_path_exposure: float = 0.0,
) -> Callable[[dict], float | None]:
    """A trip's whole ice price for the choice among the router's routes, weighed seconds of
    flat riding: the search's own reading (`refine.read_ice`) of the trip's traces, which the
    plan keeps (`traces`), so the search does not ask for them again. None for a trip that
    cannot be read in time. Each trip is read once. Without `ask` a trip is read only from
    traces the plan already has, so a figure for the answer never asks the router.

    With `exposure` (the ride's `presets.Exposure`) the reader also says how busy each trip
    it read is, for `_snow_waived_s`: `.busy(trip)` gives its snow seconds, its rated
    exposure at the ride's weights, its LTS 4 and Avoid metres (Novice's read a level up,
    as the search reads them), its unpaved snow seconds and, on a narrow-tire ride, its
    snowed trail and side path read as LTS 3 metres (`snow_path_exposure`,
    `refine.snow_path_exposure_m`), from the same pieces; `.hold_lts4` is the ride's.
    `snow_scale`: the ride type's multiple of the snow price (`presets.snow_scale`)."""
    from . import refine

    # By the trip itself (the plan keeps its trips while it chooses among them).
    read: dict[int, float | None] = {}
    busy: dict[int, tuple[float, float, float, float, float]] = {}

    def one(trip: dict, ask: bool = True) -> float | None:
        key = id(trip)
        if key in read:
            return read[key]
        if not ask and any(
            _trace_key(variant, costing, leg.get("shape", "")) not in (traces or {})
            for leg in trip.get("legs") or []
        ):
            return None
        pieces: list[Piece] = []
        try:
            for leg in trip.get("legs") or []:
                trace = _trace(variant, costing, leg.get("shape", ""), deadline, traces)
                if trace is None:
                    read[key] = None
                    return None
                pieces.extend(trace_reading(trace)[0])
        except PlanCancelled:
            raise
        except (DeadlineExceeded, RouterUnavailable):
            read[key] = None
            return None
        classes = classify(pieces, when, roadway_only)
        iced = refine.read_ice(
            grade_profile(trip),
            pieces,
            classes,
            trip_line(trip),
            ice,
            snow,
            reports,
            plowed,
            snow_scale,
        )
        read[key] = iced.seconds
        if exposure is not None:
            shifted = refine.shift_classes(classes, exposure.shift)
            stress, halves = refine.rated_metres(pieces, shifted)
            busy[key] = (
                iced.snow_s,
                refine.flat_exposure_m(pieces, shifted, exposure.weights),
                refine.stress_totals(stress, halves)["lts4_m"],
                iced.snow_unpaved_s,
                snow_path_exposure
                * sum(iced.snow_m.get(k, 0.0) for k in (ice_spots.TRAIL, ice_spots.SIDE)),
            )
        return read[key]

    one.busy = lambda trip: busy.get(id(trip))
    one.hold_lts4 = bool(exposure is not None and exposure.hold_lts4)
    return one


def winter_priced(points: list, ice_scale: float, reach_m: float = 0.0) -> tuple:
    """The riders' snow and ice reports round a plan's points, priced
    (`routemaker.winter_reports.Priced`); none where the table cannot be read. The table is
    read once a request (`route_cache.approval`)."""
    from routemaker import winter_reports as winter_rules

    from . import winter_reports

    try:
        key = "winter:" + repr(
            ([[round(float(p[0]), 3), round(float(p[1]), 3)] for p in points], round(reach_m))
        )
        found = route_cache.approval(key, lambda: winter_reports.within(points, reach_m=reach_m))
        return tuple(winter_rules.weigh(found, ice_scale))
    except Exception:  # noqa: BLE001 - a plan is never refused for want of the reports
        logger.warning("the winter reports could not be read", exc_info=True)
        return ()


def winter_level_on(trip: dict, points: list, preset_name: str) -> str | None:
    """The winter level the fresh reports on a bike ride's route read; None with none, on
    foot, or where the table cannot be read."""
    from routemaker import winter_reports as winter_rules

    from . import winter_reports

    if preset_name == presets.RUN or preset_name in presets.ON_FOOT_PRESETS:
        return None
    try:
        # Only today's and yesterday's, few and by the day's index: this runs on every bike
        # plan, winter or not (review 2026-12-06: it weighed two winters of history each time).
        key = "winter-fresh:" + repr(
            [[round(float(p[0]), 3), round(float(p[1]), 3)] for p in points]
        )
        fresh = route_cache.approval(key, lambda: winter_reports.fresh_within(points))
    except Exception:  # noqa: BLE001 - a plan is never refused for want of the reports
        logger.warning("the fresh winter reports could not be read", exc_info=True)
        return None
    if not fresh:
        return None
    priced = [p for p in winter_rules.weigh(fresh, 0.0) if p.level is not None]
    line = [p for leg in trip.get("legs") or [] for p in decode_polyline6(leg.get("shape", ""))]
    return winter_rules.level_from(winter_rules.on_route(line, priced))


def assist_watts_for(preset_name: str, assist: bool) -> float:
    """The motor's watts the hills price climbs at (`HillPrice.assist_w`): `hill_cost.ASSIST_W`
    on the E-bike ride type and on a ride with electric assist (a share e-bike, Cargo Bike's
    assist toggle), else 0. Before 2026-11-08 every ride climbed at the rider's own power, so
    an e-bike's faster flat speed made its climbs dearer than a plain bike's (presets.py: "the
    motor takes the climb")."""
    return hill_cost.ASSIST_W if assist or preset_name == "ebike" else 0.0


def rider_hill_s(trip: dict, price: HillPrice, quiet_cost: float) -> float:
    """What a trip's climbing and steep descents cost the rider, in the router's cost
    seconds: the climbs' extra time plus their steepness penalty past the LT1 grade the
    slider sets (`hill_cost.hill_cost_m`, the owner, 2026-10-23: "always assume time
    equivalent, but the slider should determine a further penalty for steepness"), plus the
    avoid half's descent cost, and on a Mass Ride or a Novice and Nervous ride the steep
    grades' price (`routemaker.steep_grades`)."""
    profile = grade_profile(trip)
    rider_m = hill_cost.hill_cost_m(
        profile, price.mass_kg, price.flat_ms, price.hills, price.assist_w
    )
    if price.steep:
        rider_m += steep_grades.penalty_s(profile) * price.flat_ms
    if price.ice:
        rider_m += ice_s(trip, profile, price) * price.flat_ms
    descents = sum(
        climbs.descent_cost_s(run, price.brake_grade)
        for run in climbs.runs(profile)
        if run.rise_m < 0
    )
    return quiet_cost * rider_m + price.descent_weight * descents


def hill_s(trip: dict, price: HillPrice, quiet_cost: float) -> float:
    """What a trip's climbing adds to its router cost once the router's own climbing charge
    (`climbs.router_climb_m`) is swapped for the rider's (`rider_hill_s`): negative where
    the router charged more than the rider pays."""
    charge_m = climbs.router_climb_m(grade_profile(trip), price.use_hills)
    return rider_hill_s(trip, price, quiet_cost) - quiet_cost * charge_m


def mass_hill_s(
    trip: dict,
    price: HillPrice,
    quiet_cost: float,
    riders: int,
    stretches: Callable[[dict], list[tuple] | None],
) -> float:
    """A Mass Ride's `hill_s` in its choice by capacity (`choose_by_capacity`): its climbing
    priced by the ride's own flow model for `riders` (`mass_route.hill_s`, seconds of the
    group's time) in place of one rider's breathing threshold at the slider's -95, which is
    near its cap by 3-4% and so cannot tell a steady 3% from an 8% pitch (the r5 panel of
    2026-12-11, Mass Ride 1); the steep grades' price (`steep_grades.penalty_s`) and the ice
    as before; the router's own climbing charge taken off. `stretches`: the trip's capacity
    stretches (`capacity_stretches`); where they cannot be read, its climbing is priced as
    every samples' width were unknown."""
    priced_s, charge_s = mass_hill_parts(trip, price, quiet_cost, riders, stretches)
    return priced_s - charge_s


def mass_hill_parts(
    trip: dict,
    price: HillPrice,
    quiet_cost: float,
    riders: int,
    stretches: Callable[[dict], list[tuple] | None],
) -> tuple[float, float]:
    """`mass_hill_s`'s two parts, both in the router's cost seconds: the group's price for
    the trip's grades (its climbing by the flow model, the steep grades' price either way,
    the ice), and the router's own climbing charge that is taken off it. The answer says
    both (`hills_avoid.group_price_s`, `router_climb_s`): the net alone read -243.5 on a
    climb with three steep pitches and +1,429.8 on the same street downhill, where the
    router charges nothing (the r8 panel of 2026-12-11, Mass Ride, small)."""
    profile = grade_profile(trip)
    try:
        found = stretches(trip) or []
    except (DeadlineExceeded, RouterUnavailable):
        found = []
    group_s = mass_route.hill_s(profile, found, riders)
    seconds = group_s + steep_grades.penalty_s(profile)
    if price.ice:
        seconds += ice_s(trip, profile, price)
    charge_m = climbs.router_climb_m(profile, price.use_hills)
    return quiet_cost * seconds * price.flat_ms, quiet_cost * charge_m


# A Mass Ride is offered one more route to weigh where every route the router gave climbs or
# descends a marked steep stretch (`steep_candidate`; the r5 panel, Mass Ride 2): the plan's
# own request with points every MASS_STEEP_SAMPLE_M along those stretches excluded, clear of
# the ends by MASS_STEEP_CLEAR_M, at most MASS_STEEP_POINTS. Our defaults, unmeasured.
MASS_STEEP_SAMPLE_M = 60.0
MASS_STEEP_CLEAR_M = 100.0
MASS_STEEP_POINTS = 30


def steep_candidate(
    trips: list[dict], request: dict, variant: str, deadline: Deadline, said: dict | None = None
):
    """A Mass Ride's route round the marked steep stretches (5% and up, 100 m and up, either
    way, `steep_grades.stretches`) of the router's own route, where each of `trips` rides
    one: its trip, or None where there is none, no point to exclude, or no time (one router
    call, inside the middle's reserve, `MIDDLE_TRACE_RESERVE_S`).

    `said` (round 10: the r9 panel, Mass Ride 2, "no extra route weighed" with nothing to
    say why): filled with `steep_m` (each of `trips`' marked steep metres, in order),
    `asked` (whether the router was asked), `points` (how many were left out) and `why`
    where no route came of it: `none_steep` (the router's own route rides none),
    `an_alternate_has_none` (a route already weighed misses them, so the choice has its way
    round), `time`, `no_point` (none clear of the ends), `no_route`; null where one did."""
    if said is None:
        said = {}
    steep = [steep_grades.stretches(grade_profile(t)) for t in trips]
    said.update(
        steep_m=[round(sum(s.length_m for s in found)) for found in steep],
        asked=False,
        points=0,
        why=None,
    )
    if not trips or not steep[0]:
        said["why"] = "none_steep"
        return None
    if any(not found for found in steep):
        said["why"] = "an_alternate_has_none"
        return None
    by = Deadline(deadline.at - MIDDLE_TRACE_RESERVE_S, deadline.per_call_s)
    if by.at - clock() < MIDDLE_MIN_S:
        said["why"] = "time"
        return None
    own = trips[0]
    found = steep[0]
    line = _trip_line(own)
    along = [0.0]
    for a, b in zip(line, line[1:], strict=False):
        along.append(along[-1] + haversine_lonlat(a, b))
    total = along[-1]
    points: list[dict] = []
    last = None
    for i, at in enumerate(along):
        if not MASS_STEEP_CLEAR_M <= at <= total - MASS_STEEP_CLEAR_M:
            continue
        if not any(s.from_m <= at <= s.to_m for s in found):
            continue
        if last is not None and at - last < MASS_STEEP_SAMPLE_M:
            continue
        points.append({"lon": line[i][0], "lat": line[i][1]})
        last = at
        if len(points) >= MASS_STEEP_POINTS:
            break
    if not points:
        said["why"] = "no_point"
        return None
    said.update(asked=True, points=len(points))
    asked = {k: v for k, v in request.items() if k != "alternates"}
    asked["exclude_locations"] = [*(request.get("exclude_locations") or []), *points]
    try:
        answer, _timed_out = _route(variant, asked, by)
    except (RouterRefused, RouterUnavailable, DeadlineExceeded):
        said["why"] = "no_route"
        return None
    got = answer.get("trip") or {}
    if not got.get("legs"):
        said["why"] = "no_route"
        return None
    return got


def choose_by_hills(trips: list[dict], price: HillPrice, quiet_cost: float) -> int:
    """The index of the trip whose router cost, with its climbing priced as the rider pays
    it (`hill_s`), is least: both halves of the hills slider on every ride type but
    Mountain Goat (whose right half seeks climbs, `choose_climb`). Toward "fine with hills"
    the LT1 grade rises, so a climb costs little more than its time and the shorter or more
    direct route wins where it is about as quick; toward avoid the grade falls and the
    steepness penalty grows. The stress, turn and gate
    prices stay. The first trip, the router's own best, is kept unless another saves more
    than HILLS_EPS_S (the elevation samples' noise). On a plan for ice the plan's one ice
    price is in it (`ice_s`): a trip with more very steep descent than the router's own pays
    for it there, by grade and level, and is no longer struck out (round 8, the r7 panel, B).
    """
    best, scored = 0, []
    for index, trip in enumerate(trips):
        score = _router_cost(trip) + hill_s(trip, price, quiet_cost)
        best = _ice_take(trips, scored, best, index, score, price, quiet_cost)
        scored.append((index, score))
    return best


def choose_by_steep(trips: list[dict], price: HillPrice, quiet_cost: float) -> int:
    """The index of the trip whose router cost plus its steep grades' price
    (`routemaker.steep_grades`) is least: a Mass Ride or Novice ride where the hills slider
    does not price climbing itself, and any ride planned for possible ice, by the plan's one
    ice price (`ice_s`). The router's own route is kept unless another saves more than
    HILLS_EPS_S; on a plan for ice a trip's very steep descent is in that price, not a
    reason to strike it out (round 8, the r7 panel, B)."""
    best, scored = 0, []
    for index, trip in enumerate(trips):
        profile = grade_profile(trip)
        steep_m = steep_grades.penalty_s(profile) * price.flat_ms if price.steep else 0.0
        if price.ice:
            steep_m += ice_s(trip, profile, price) * price.flat_ms
        score = _router_cost(trip) + quiet_cost * steep_m
        best = _ice_take(trips, scored, best, index, score, price, quiet_cost)
        scored.append((index, score))
    return best


# What an alternative must save, in the router's cost seconds, for the hills choice to take
# it over the router's own route: a few seconds is the elevation samples' noise.
HILLS_EPS_S = 5.0


def capacity_stretches(
    variant: str,
    costing: dict,
    trip: dict,
    when: str,
    deadline: Deadline,
    traces: dict | None = None,
    names: bool = False,
) -> list[tuple] | None:
    """A trip's Mass Ride stretches (`_flow_stretches`: metres, usable width, note; its
    street name fourth with `names`, else None; its place fifth, `_placed`), read as the
    answer reads them: a service way ridden through (`_mid_service`) is marked Avoid in
    both; None where a leg cannot be traced."""
    prefetch_traces(variant, costing, [trip], deadline, traces)
    pieces: list[Piece] = []
    leg_counts: list[int] = []
    for leg in trip.get("legs") or []:
        trace = _trace(variant, costing, leg.get("shape", ""), deadline, traces)
        if trace is None:
            return None
        read = trace_reading(trace)[0]
        pieces.extend(read)
        leg_counts.append(len(read))
    classes = classify(pieces, when, roadway_only=True)
    capacity = _has_capacity_column(validate_schema_name(settings.SEGMENT_SCHEMA_LIVE))
    outside = [_outside_dc(piece) for piece in pieces]
    found = _flow_stretches([(0, len(pieces))], pieces, classes, capacity, outside)
    # The choice's read (`choose_by_capacity`): a service way ridden through is priced as
    # Avoid (`_mid_service`). The answer's route chart reads `_flow_stretches` itself and keeps
    # the way's own width.
    for i in _mid_service(pieces, leg_counts):
        found[i] = (found[i][0], None, STRETCH_AVOID)
    # Each stretch's street (None unless asked for) and its place (`_placed`), which the
    # choice reads a ride meeting its own tail from (`mass_route.self_overlap`).
    runs = [(0, len(pieces))]
    found = _named(found, runs, pieces) if names else [(*one, None) for one in found]
    return _placed(found, runs, pieces)


# The router's uses of a service way: a service road (a real alley reads as one: the graph puts
# its "alley" on Avoid roads, `street_front.ALLEY_CLASS`), a parking aisle, a driveway, a
# drive-through, spelled as the router's trace answers its `use` ("drive_through", as
# `routemaker.describe` reads it; OSM's own tag is "drive-through").
MASS_SERVICE_USES = frozenset({"service_road", "parking_aisle", "driveway", "drive_through"})
# How near a leg's start or end a run of service way may begin or end and still be the way in or
# out of the place itself (a station car park, a park road), not a way through. Our default,
# unmeasured: about a block's frontage.
MASS_SERVICE_END_M = 100.0


def _mid_service(pieces: list[Piece], leg_counts: list[int]) -> list[int]:
    """The pieces of a Mass Ride route on a service way (`MASS_SERVICE_USES`) in a run that
    neither begins within MASS_SERVICE_END_M of its leg's start nor ends within it of the
    leg's end: an alley or service road used as a through street.

    The R5 residual panel, Mass Ride finding 4 (2026-12-11): Mount Vernon Square to Benning
    Road turned off New York Ave onto 93 m of service road and back onto K St, counted at 99
    riders a minute (`massflow.DEFAULT_LANES["service"]`, one full lane), and a 93 m alley
    saved a turn's 30 s. Hundreds of riders through an alley meet delivery trucks and blind
    garage exits; the choice prices such a run as a stretch marked Avoid (`mass_route.price`:
    it carries nothing), so a router route that keeps to the streets wins where there is one.
    `leg_counts`: the number of pieces of each leg, in order."""
    out: list[int] = []
    begin = 0
    for count in leg_counts:
        leg = pieces[begin : begin + count]
        total = sum(p.metres for p in leg)
        at = 0.0
        run: list[int] = []
        run_from = 0.0
        for offset, piece in enumerate([*leg, None]):
            service = piece is not None and piece.use in MASS_SERVICE_USES
            if service:
                if not run:
                    run_from = at
                run.append(begin + offset)
            elif run:
                if run_from >= MASS_SERVICE_END_M and at <= total - MASS_SERVICE_END_M:
                    out += run
                run = []
            if piece is not None:
                at += piece.metres
        begin += count
    return out


def _service_marked(
    stretches: list[tuple], leg_runs: list, pieces: list[Piece]
) -> tuple[list[tuple], float]:
    """The answer's stretches (`_flow_stretches`, one a traced piece, one an untraced leg)
    with a service way ridden through marked Avoid, as the choice priced it (`_mid_service`,
    `capacity_stretches`), and the metres so marked. The R7 panel of 2026-12-11, Mass Ride 4:
    a route kept with a 137 m service road mid-route listed it at 99 riders a minute,
    `avoid: false`, when the choice had priced it as carrying nothing."""
    out = list(stretches)
    marked_m = 0.0
    at = 0
    for run in leg_runs:
        if not isinstance(run, tuple):
            at += 1
            continue
        count = run[1] - run[0]
        for i in _mid_service(pieces[run[0] : run[1]], [count]):
            one = out[at + i]
            out[at + i] = (one[0], None, STRETCH_AVOID, *one[3:])
            marked_m += float(one[0])
        at += count
    return out, marked_m


def _placed(stretches: list[tuple], leg_runs: list, pieces: list[Piece]) -> list[tuple]:
    """`_named`'s stretches with each one's place fifth, (way id, lon, lat) of its piece's
    middle (None on a leg that was not traced): what `mass_route.self_overlap` tells a
    stretch ridden twice by."""
    places: list[tuple | None] = []
    for run in leg_runs:
        if isinstance(run, tuple):
            places.extend(
                (pieces[i].way_id, pieces[i].lon, pieces[i].lat) for i in range(run[0], run[1])
            )
        else:
            places.append(None)
    return [(*stretch, place) for stretch, place in zip(stretches, places, strict=True)]


def _mass_capacity(
    stretches: list[tuple],
    profile: dict | None,
    length_m: float,
    riders: int,
    choice: dict | None,
    service_through_m: float = 0.0,
) -> dict | None:
    """The answer's `mass_capacity`: what the route carries against what the ride size needs,
    where it falls short, and the corkers it needs (`routemaker.mass_route`); None where it
    cannot be read (the route is answered without it). `service_through_m`: the metres of
    service way ridden through, which `stretches` already mark Avoid (`_service_marked`).
    `self_overlap`: where the ride meets its own tail (`mass_route.self_overlap`), from the
    stretches' places (`_placed`); empty where they carry none."""
    try:
        priced = mass_route.price(stretches, riders)
        narrowest = priced.narrowest_riders_per_min
        return {
            "service_through_m": round(service_through_m),
            "self_overlap": mass_route.self_overlap(stretches, riders),
            "riders": riders,
            "need_riders_per_min": priced.need_per_min,
            "hold_minutes": mass_route.HOLD_MINUTES,
            "narrowest_riders_per_min": None if narrowest is None else round(narrowest),
            "narrowest_m": None if priced.narrowest_m is None else round(priced.narrowest_m),
            "below_need_m": round(priced.below_need_m),
            "capacity_changes": priced.transitions,
            "capacity_price_s": round(priced.total_s, 1),
            "narrow_stretches": mass_route.narrow_stretches(stretches, priced.need_per_min),
            "corkers": mass_route.corker_load(profile, length_m, riders),
            "choice": choice,
        }
    except Exception:  # noqa: BLE001 - the route is answered without its capacity summary
        logger.warning("the Mass Ride capacity summary could not be built", exc_info=True)
        return None


def _named(stretches: list[tuple], leg_runs: list, pieces: list[Piece]) -> list[tuple]:
    """`_flow_stretches`' stretches with each one's street name fourth (None on a leg that
    was not traced, or an unnamed way), for the answer's narrow stretches."""
    names: list[str | None] = []
    for run in leg_runs:
        if isinstance(run, tuple):
            names.extend(
                (pieces[i].names[0] if pieces[i].names else None) for i in range(run[0], run[1])
            )
        else:
            names.append(None)
    return [(*stretch, name) for stretch, name in zip(stretches, names, strict=True)]


# The app says it in the rider's language from the answer's `code` (frontend/src/lib/api.ts).
MASS_RIDE_OUTSIDE_DC = (
    "Mass Ride is calibrated to road data only available inside DC, so its start, stops and end"
    " must be in the District. To ride outside DC, switch to Group Ride with trails off."
)


def mass_ride_outside_dc(preset: str | None, points) -> str | None:
    """The refusal of a Mass Ride with a start, stop or end outside the District, else None
    (the owner, 2026-10-29: "Don't leave DC on a mass ride. The laws in other jurisdictions are
    too different for us to accommodate a multi-jurisdiction mass ride.", then chose to refuse
    its points outside DC). A route between points in DC that still crosses the line plans,
    with the app's leaves-DC note; `choose_by_capacity` prefers one that stays in."""
    from .mass_tiles import inside_dc

    if preset != "mass-ride" or all(inside_dc(lon, lat) for lon, lat in points):
        return None
    return MASS_RIDE_OUTSIDE_DC


# Mass Ride's out-of-DC measure is rounded to this before it decides (`choose_by_capacity`).
OUTSIDE_DC_STEP_M = 50.0


def choose_by_capacity(
    trips: list[dict],
    hill_part: Callable[[dict], float],
    riders: int,
    variant: str,
    costing: dict,
    when: str,
    deadline: Deadline,
    traces: dict | None = None,
    before: Sequence[tuple] = (),
) -> tuple[int, dict | None]:
    """A Mass Ride's choice among the router's routes by road capacity (PLAN "Mass Ride map
    and mode", items 120-123, 128; `routemaker.mass_route`): the index of the trip that leaves
    DC least (the owner, 2026-10-29), then whose router cost plus its climbing (`hill_part`)
    plus its capacity price for a group of `riders` is least, and what was weighed. The
    router's own route is kept unless another saves more than HILLS_EPS_S. Busier roads are
    not held against an alternative: a Mass Ride is corked and judged by what a road carries,
    not its LTS (OWNER-DECISIONS 125, 325). Where the router's own route cannot be read in
    time, (0, None): the caller chooses as before; an alternative that cannot be read is
    passed over.

    `before`: the stretches of the legs already chosen ahead of these routes, where they
    are one leg of a ride with stops (`mass_legs_by_capacity`): each route's wait for its
    own tail is read on the ride so far joined to it, less what the ride so far already
    waits, so a second pass of a block the leg before rode is in the choice."""
    from . import refine

    prefetch_traces(variant, costing, trips, deadline, traces)
    best, best_score, best_outside = 0, None, 0
    lapped_before = mass_route.self_overlap(before, riders) if before else {"m": 0, "wait_s": 0.0}
    weighed: list[dict] = []
    for index, trip in enumerate(trips):
        try:
            stretches = capacity_stretches(variant, costing, trip, when, deadline, traces)
        except (DeadlineExceeded, RouterUnavailable):
            stretches = None
        except Exception:  # noqa: BLE001 - a reading that fails costs the choice, not the plan
            logger.warning("a Mass Ride route could not be read for capacity", exc_info=True)
            stretches = None
        if stretches is None:
            if index == 0:
                return 0, None
            continue
        priced = mass_route.price(stretches, riders)
        # The capacity price is seconds at cruise; the router's cost and the hill price are
        # router cost, about QUIET_COST_FACTOR times riding time (`rider_hill_s` scales by the
        # quiet cost a metre), so it is scaled the same before they are added. Until
        # 2026-12-11 it was added as plain seconds and counted for under half (the R5
        # residual panel, Mass Ride finding 5).
        # A route that meets its own tail (`mass_route.self_overlap`; the R7 panel, Mass
        # Ride 1) pays the time its tail takes to clear, scaled as the capacity price is.
        lapped = mass_route.self_overlap([*before, *stretches], riders)
        if before:
            lapped = {
                "m": max(0, lapped["m"] - lapped_before["m"]),
                "wait_s": round(max(0.0, lapped["wait_s"] - lapped_before["wait_s"]), 1),
            }
        score = (
            _router_cost(trip)
            + hill_part(trip)
            + refine.QUIET_COST_FACTOR * (priced.total_s + lapped["wait_s"])
        )
        # Out of DC least first, whatever the price (the owner, 2026-10-29: "Don't leave DC on a
        # mass ride"); to the nearest OUTSIDE_DC_STEP_M, so a few metres traced over the line
        # by a bridge's end decide nothing.
        outside = round(priced.outside_m / OUTSIDE_DC_STEP_M)
        weighed.append(
            {
                "route": index,
                "capacity_s": round(priced.total_s, 1),
                "narrow_s": round(priced.narrow_s, 1),
                "outside_dc_m": round(priced.outside_m),
                "transitions": priced.transitions,
                "below_need_m": round(priced.below_need_m),
                "self_overlap_m": lapped["m"],
                "self_overlap_s": lapped["wait_s"],
            }
        )
        if (
            best_score is None
            or outside < best_outside
            or (outside == best_outside and score < best_score - HILLS_EPS_S)
        ):
            best, best_score, best_outside = index, score, outside
    return best, {"riders": riders, "routes_weighed": weighed, "chosen": best}


def mass_legs_by_capacity(
    whole: dict,
    request: dict,
    hill_part: Callable[[dict], float],
    riders: int,
    variant: str,
    costing: dict,
    when: str,
    deadline: Deadline,
    traces: dict | None = None,
) -> tuple[dict, dict | None]:
    """A Mass Ride with stops, or a loop, chosen by capacity leg by leg: the trip to answer
    and what was weighed (`mass_capacity.choice`, with `legs`), or (`whole`, None) where
    nothing could be weighed.

    The router gives alternatives only between two points, so until the R7 panel of
    2026-12-11 (Mass Ride 2) a plan with more than two points answered the router's own
    route with `choice: null`: capacity, the group's hill price and the alley price weighed
    nothing, on the rides most organisers plan (a loop, a regroup stop). Union Station,
    Lincoln Park, Navy Yard at 1,000 riders rode 7,181 of 8,939 m below need beside three
    avenues running the same way. Each leg is asked for by itself as the plan's own request
    between its two points with alternates (SEEK_ALTERNATES), and chosen by the one score a
    two-point Mass Ride is (`choose_by_capacity`); a leg whose own route wins keeps the
    whole trip's leg as it was, and the legs are joined (`refine._joined`).

    Bounded: one router call a leg, each only inside the middle's reserve
    (MIDDLE_TRACE_RESERVE_S, MIDDLE_MIN_S: the existing limits of this choice), a leg no
    longer than the avoid half's span (AVOID_MAX_SPAN_M); a leg not asked or not read keeps
    the router's own, and `limited` says "time" where the clock stopped it. Not where the
    plan has a via point (its legs are not one a pair of points).

    Round 9 (the r8 panel of 2026-12-11, Mass Ride 1): the legs are scored together for the
    ride meeting its own tail. Each leg's routes are read joined to the legs already chosen
    (`choose_by_capacity`'s `before`), so a leg that comes back onto a block the leg before
    it rode pays the tail's wait in its own choice (Union Station, Lincoln Park, Navy Yard:
    the first pass of 11th St was on leg 1 and the second on leg 2, and neither leg alone
    had a lap); and the ride as joined is read once at the end (`choice["joined"]`:
    `self_overlap_m`, `self_overlap_s`). In the order ridden only: a leg already chosen is
    not chosen again for the one after it. The legs chosen are read from the traces the
    choice and the answer make anyway, inside the same reserve; no router call is added."""
    from . import refine

    locations = request.get("locations") or []
    legs = whole.get("legs") or []
    if len(locations) < 3 or len(legs) != len(locations) - 1:
        return whole, None
    if any(location.get("type", "break") != "break" for location in locations):
        return whole, None
    by = Deadline(deadline.at - MIDDLE_TRACE_RESERVE_S, deadline.per_call_s)
    base = {k: v for k, v in request.items() if k not in ("alternates", "locations")}
    kept: list[dict] = []
    rows: list[dict] = []
    weighed: list[dict] = []
    limited = None
    changed = False

    def ridden(upto: int) -> list[tuple] | None:
        """The stretches of the first `upto` legs kept, joined; None where one cannot be
        read in the time left (the legs are then scored apart, as before round 9)."""
        out: list[tuple] = []
        for one in kept[:upto]:
            try:
                found = capacity_stretches(variant, costing, one, when, by, traces)
            except (DeadlineExceeded, RouterUnavailable):
                return None
            except Exception:  # noqa: BLE001 - costs the tail's reading, not the plan
                logger.warning("a Mass Ride leg could not be read for its tail", exc_info=True)
                return None
            if found is None:
                return None
            out.extend(found)
        return out

    for number, own in enumerate(legs):
        own_trip = {"legs": [own], "summary": dict(own.get("summary") or {})}
        row: dict = {"leg": number, "candidates": 1, "chosen": 0, "skipped": None}
        rows.append(row)
        kept.append(own_trip)
        a, b = locations[number], locations[number + 1]
        if haversine(Point(a["lon"], a["lat"]), Point(b["lon"], b["lat"])) > AVOID_MAX_SPAN_M:
            row["skipped"] = "long_leg"
            continue
        if limited or by.at - clock() < MIDDLE_MIN_S:
            limited = row["skipped"] = "time"
            continue
        try:
            check_cancel(poll=False)
            answer, _timed_out = _route(
                variant, {**base, "locations": [a, b], "alternates": SEEK_ALTERNATES}, by
            )
        except (RouterRefused, RouterUnavailable):
            row["skipped"] = "no_route"
            continue
        except DeadlineExceeded:
            limited = row["skipped"] = "time"
            continue
        found = [answer.get("trip") or {}] + [
            (other or {}).get("trip") or {} for other in answer.get("alternates") or []
        ]
        found = [one for one in found if one.get("legs")]
        row["candidates"] = len(found)
        if len(found) < 2:
            continue
        chosen, info = choose_by_capacity(
            found, hill_part, riders, variant, costing, when, by, traces, ridden(number) or ()
        )
        if info is None:
            limited = row["skipped"] = "time"
            continue
        row["chosen"] = chosen
        weighed.extend({**one, "leg": number} for one in info["routes_weighed"])
        if chosen:
            kept[-1] = found[chosen]
            changed = True
    if not weighed:
        return whole, None
    together = ridden(len(kept))
    lapped = mass_route.self_overlap(together, riders) if together else None
    choice = {
        "riders": riders,
        # The ride as joined, for its own tail; null where a leg could not be read.
        "joined": (
            None
            if lapped is None
            else {"self_overlap_m": lapped["m"], "self_overlap_s": lapped["wait_s"]}
        ),
        "routes_weighed": weighed,
        "chosen": 1 if changed else 0,
        "legs": rows,
        "limited": limited,
    }
    return (refine._joined(kept, whole) if changed else whole), choice


def _trace(
    variant: str,
    costing: dict,
    shape: str,
    deadline: Deadline,
    traces: dict | None = None,
    length_m: float | None = None,
    partial: bool = False,
) -> dict | None:
    """`trace_leg`, remembered in `traces` (one plan's) so that a route traced
    for a guard is not traced again for the answer. A trace that raised is not
    remembered. `length_m`: the leg's routed length, where known (`trace_leg`).
    A long leg's trace with a stretch the router refused is None, as where the whole leg was
    refused, unless `partial` (the answer's own reading): a route weighed against another
    would read calmer for the miles not rated."""
    trace = _remembered_trace(variant, costing, shape, deadline, traces, length_m)
    return None if trace is not None and not partial and trace.get("unrated_m") else trace


def _remembered_trace(
    variant: str,
    costing: dict,
    shape: str,
    deadline: Deadline,
    traces: dict | None,
    length_m: float | None,
) -> dict | None:
    """`_trace`'s, unrated stretches and all."""
    if traces is None:
        return trace_leg(variant, costing, shape, deadline, length_m)
    key = _trace_key(variant, costing, shape)
    if key not in traces:
        traces[key] = trace_leg(variant, costing, shape, deadline, length_m)
    prefetched = isinstance(traces[key], Future)
    try:
        return _settled(traces, key)
    except DeadlineExceeded:
        # A trace prefetched for a step held to a shorter deadline than this reader's (the
        # middle-of-the-hills check runs to its own, `_middle_or_avoid`): its running out is
        # not this reader's. Asked again inline, within this reader's own budget.
        if not prefetched or deadline.at - clock() <= 0:
            raise
    traces[key] = trace_leg(variant, costing, shape, deadline, length_m)
    return traces[key]


def _trace_key(variant: str, costing: dict, shape: str) -> tuple:
    return (variant, shape, json.dumps(costing, sort_keys=True))


def _settled(traces: dict, key):
    """`traces[key]`, waiting for it where it is still being asked for on the pool
    (`prefetch_traces`). One that raised is not remembered, as before: the error is
    raised here, once, to the reader that would have asked for it."""
    value = traces[key]
    if isinstance(value, Future):
        try:
            value = await_future(value)
        except BaseException:
            if traces.get(key) is value:
                del traces[key]
            raise
        traces[key] = value
    return value


def prefetch_traces(
    variant: str,
    costing: dict,
    trips: list[dict],
    deadline: Deadline,
    traces: dict | None,
    at_least: int = 2,
) -> None:
    """Start the traces of `trips`' legs together on the pool (`core.parallel`, v0.7.0
    step 3), so the reader that walks them one by one (`_trace`) finds them asked for
    already. Only legs not asked for yet; nothing where the pool is off, there is no
    plan's `traces` to keep them in, or fewer than `at_least` legs are wanted (one leg
    alone is asked inline, unless something else runs beside it). Each call keeps the
    plan's deadline."""
    if traces is None or not parallel.enabled():
        return
    wanted: dict[tuple, tuple[str, float]] = {}
    for trip in trips:
        for leg in (trip or {}).get("legs") or []:
            if leg.get("drawn"):
                continue
            shape = leg.get("shape", "")
            key = _trace_key(variant, costing, shape)
            if key not in traces and key not in wanted:
                wanted[key] = (shape, _leg_length_m(leg))
    if not wanted or len(wanted) < at_least:
        return
    for key, (shape, length_m) in wanted.items():
        traces[key] = parallel.submit(trace_leg, variant, costing, shape, deadline, length_m)


def _shape_length_m(shape: str) -> float:
    """An encoded shape's length in metres."""
    return _line_length_m(decode_polyline6(shape))


def _line_length_m(points: list[tuple[float, float]]) -> float:
    return sum(haversine(Point(*a), Point(*b)) for a, b in zip(points, points[1:], strict=False))


def _leg_length_m(leg: dict) -> float:
    """A routed leg's length in metres, from the router's summary."""
    return float((leg.get("summary") or {}).get("length", 0.0)) * 1000.0


def _exposure(
    variant: str,
    costing: dict,
    trip: dict,
    when: str,
    deadline: Deadline,
    traces: dict | None = None,
    exposure: presets.Exposure = presets.EXPOSURE_STANDARD,
):
    """A trip's traffic exposure by the plan's weights (`presets.Exposure`: LTS 3
    once, LTS 4 twice and Avoid three times unless the ride type weighs them
    otherwise; LTS 2 only on the rides that weigh it for itself, never its tiebreak
    share, `presets.gate_exposure`) and its metres of LTS 4 and Avoid, as (exposure, metres); None
    when a leg cannot be traced. A half step counts as the calm search counts it, at
    its midpoint (`refine.half_exposure_m`, `refine.stress_totals`; review RL-7)."""
    read = _exposure_read(variant, costing, trip, when, deadline, traces, exposure)
    return None if read is None else read[:2]


# The levels an exposure reading is made of, for the answer (`_exposure_read`'s third item):
# each whole level and each half step, by its key in `stress_m` and whether it is the half.
_EXPOSURE_LEVELS = (
    ("lts15", "1", True), ("lts2", "2", False), ("lts25", "2", True), ("lts3", "3", False),
    ("lts35", "3", True), ("lts4", "4", False), ("lts45", "4", True), ("avoid", "5", False),
)  # fmt: skip


def _exposure_read(
    variant: str,
    costing: dict,
    trip: dict,
    when: str,
    deadline: Deadline,
    traces: dict | None = None,
    exposure: presets.Exposure = presets.EXPOSURE_STANDARD,
    keep: dict | None = None,
):
    """`_exposure`, with what its two figures are made of as a third item (round 10; r8 and
    r9 panels 2026-12-11, Mountain Goat: a busy charge of 6,989 m and an `approach.lts4_m`
    of 1,077 m could not be matched to a route whose answer says LTS 3 2,557 m and LTS 4
    254 m): `busy`, each level's metres and what a metre of it weighs (a half step at the
    midpoint of its two levels, `refine.half_weight`, so LTS 2.5 weighs half of LTS 3 on a
    ride where LTS 2 weighs nothing), and `lts4`, the LTS 4 figure's parts: `rated_m` (LTS 4,
    4.5 and Avoid) and `half35_m` (half of each LTS 3.5 metre, as the LTS 4 hold has read it
    since 461a). None when a leg cannot be traced. `keep`, where given, is given the pieces
    and their rated classes (`pieces`, `classes`), for the caller to read again."""
    from . import refine

    prefetch_traces(variant, costing, [trip], deadline, traces)
    pieces: list[Piece] = []
    for leg in trip.get("legs") or []:
        trace = _trace(variant, costing, leg.get("shape", ""), deadline, traces)
        if trace is None:
            return None
        pieces.extend(trace_reading(trace)[0])
    rated = classify(pieces, when)
    if keep is not None:
        keep.update(pieces=pieces, classes=rated)
    classes = refine.shift_classes(rated, exposure.shift)
    stress = totals(zip(pieces, classes, strict=True))[0]
    halves = refine.half_metres(pieces, classes)
    # A gate, not a ranking: LTS 2's tiebreak share is left out (`presets.gate_exposure`).
    weights = presets.gate_exposure(exposure).weights
    busy = {}
    for name, tier, half in _EXPOSURE_LEVELS:
        metres = halves[tier] if half else stress[tier] - halves.get(tier, 0.0)
        weight = refine.half_weight(tier, weights) if half else weights.get(tier, 0.0)
        busy[name] = (metres, weight)
    read = refine.stress_totals(stress, halves)
    return (
        sum(weights[tier] * stress[tier] for tier in weights)
        + refine.half_exposure_m(halves, weights),
        read["lts4_m"],
        {
            "busy": busy,
            "lts4": {"rated_m": stress["4"] + stress["5"], "half35_m": read["half35_m"]},
        },
    )


def _hold_refuses(held: tuple, reference: tuple, exposure: presets.Exposure) -> bool:
    """Whether the LTS 4 hold (OWNER-DECISIONS 250) refuses a route: on a
    stress-averse ride, more LTS 4 and Avoid metres than the reference's (an
    exposure reading's second item), with `refine.LTS4_SLACK_M` of slack."""
    from . import refine

    return exposure.hold_lts4 and held[1] > reference[1] + refine.LTS4_SLACK_M


def calmer_or_own(
    trips: list[dict],
    chosen: int,
    variant: str,
    costing: dict,
    when: str,
    deadline: Deadline,
    traces: dict | None = None,
    exposure: presets.Exposure = presets.EXPOSURE_STANDARD,
) -> int:
    """`chosen`, if it is no busier than the router's own route, else 0. Busier
    is by the plan's exposure weights, and on a ride with the LTS 4 hold (Trailmaxxing,
    Cargo with passengers) an alternative with more LTS 4 and Avoid metres is
    never chosen, so that the search after it measures its hold against the
    router's own route (GATE-corr SF1).

    The avoid half weighs sustained grades the router's cost cannot see, and
    on a few plans that bought a gentler profile with busier roads
    (correctness review, 2026-09-28: Foggy Bottom to Mount Pleasant at stress
    90 took 1.1 km more of LTS 3-4 to save 7.5 s of sustained climbing). The
    hills slider never trades calm roads for busy ones: the alternative is
    traced, and kept only if its exposure is no worse than the router's own
    route's. Only when an alternative won, so a plain plan pays nothing.
    """
    if chosen == 0:
        return 0
    # Both routes' traces at once (v0.7.0 step 3); read below in the same order.
    prefetch_traces(variant, costing, [trips[0], trips[chosen]], deadline, traces)
    try:
        own = _exposure(variant, costing, trips[0], when, deadline, traces, exposure)
        alternative = _exposure(variant, costing, trips[chosen], when, deadline, traces, exposure)
    except (DeadlineExceeded, RouterUnavailable):
        return 0
    if own is None or alternative is None or alternative[0] > own[0]:
        return 0
    if _hold_refuses(alternative, own, exposure):
        return 0
    return chosen


def _middle_limits(variant: str, deadline: Deadline) -> tuple[Deadline, float]:
    """The middle check's own deadline, and the longest its /route may take
    (`no_busier_than_middle`)."""
    step = Deadline(deadline.at - MIDDLE_TRACE_RESERVE_S, deadline.per_call_s)
    limit = min(deadline.per_call_s, ALTERNATES_TIMEOUT_S, step.at - clock())
    if variant in TWIN_VARIANTS:
        limit = min(limit, WEEKEND_TIMEOUT_S)
    return step, limit


def _middle_request(request: dict, middle_costing: dict) -> dict:
    return {key: value for key, value in request.items() if key != "alternates"} | {
        "costing_options": middle_costing
    }


def _ask_middle_early(
    request: dict, variant: str, middle_costing: dict, deadline: Deadline
) -> tuple[str, dict, Future] | None:
    """The middle check's /route (`no_busier_than_middle`) started on the pool beside the
    first route: it depends on the request alone. Its graph, its request (a copy, so later
    changes to the plan's own do not reach it) and the pending answer; None where the pool
    is off or there is no time for it."""
    if not parallel.enabled():
        return None
    step, limit = _middle_limits(variant, deadline)
    if limit < MIDDLE_MIN_S:
        return None
    asked = copy.deepcopy(_middle_request(request, middle_costing))
    future = parallel.submit(
        _call, variant, "route", copy.deepcopy(asked), Deadline(step.at, limit)
    )
    return variant, asked, future


def no_busier_than_middle(
    trip: dict,
    request: dict,
    variant: str,
    costing: dict,
    middle_costing: dict,
    when: str,
    deadline: Deadline,
    traces: dict | None = None,
    exposure: presets.Exposure = presets.EXPOSURE_STANDARD,
    ahead: tuple[str, dict, Future] | None = None,
) -> tuple[dict, bool]:
    """The route to answer on the avoid half, and whether it is the middle's.

    The owner, 2026-09-28 (OWNER-DECISIONS item 61), asked whether hill
    avoidance may make a route busier: "Traffic wins (Recommended)". Valhalla's
    own `use_hills` trades grade against the stress penalty inside its cost, so
    at the avoid end the router's own route can be flatter and busier than the
    same trip at the middle of the hills slider (89 plans of the correctness
    reviewer's grid). So the same trip is asked for again at the middle - one
    /route without alternatives, at most ALTERNATES_TIMEOUT_S - and both are
    traced: if the hill-avoiding route's exposure (by the plan's weights, LTS 3 +
    2 x LTS 4 + 3 x tier 5 metres unless the ride type weighs them otherwise) is
    worse, the middle's route is the answer, unless it has more LTS 4 and Avoid
    metres and the ride holds them (GATE-corr SF1). A middle call
    or a trace that fails, or no time left, keeps the hill-avoiding route.

    All of it runs inside the budget less MIDDLE_TRACE_RESERVE_S, which is the
    answer's own traces' time, and none of it runs if that leaves the middle
    call less than MIDDLE_MIN_S; on the weekend graph the middle call is held
    to WEEKEND_TIMEOUT_S, as every call there is.

    `ahead`: the middle's route already asked for beside the first (`_ask_middle_early`),
    read where it is this very ask (the same graph and request); a fresh ask where not.
    """
    step, limit = _middle_limits(variant, deadline)
    if limit < MIDDLE_MIN_S:
        _skipped_for_time()
        return trip, False
    middle_request = _middle_request(request, middle_costing)
    # The hill-avoiding route's own trace runs beside the middle's /route (v0.7.0 step 3).
    prefetch_traces(variant, costing, [trip], step, traces, at_least=1)
    try:
        answer = (
            _no_new_ferry(await_future(ahead[2]))
            if ahead is not None and ahead[:2] == (variant, middle_request)
            else _call(variant, "route", middle_request, Deadline(step.at, limit))
        )
        middle = answer.get("trip") or {}
        if not middle.get("legs"):
            return trip, False
        own = _exposure(variant, costing, trip, when, step, traces, exposure)
        calmer = _exposure(variant, middle_costing, middle, when, step, traces, exposure)
    except (DeadlineExceeded, RouterUnavailable, RouterRefused):
        return trip, False
    if own is None or calmer is None or own[0] <= calmer[0]:
        return trip, False
    if _hold_refuses(calmer, own, exposure):
        return trip, False
    return middle, True


# --- What a climb is worth (route fitness review 2026-12-10, 04 finding 2) -------------------
#
# The climb search kept whichever route within the distance budget had the most feet of total
# ascent, and weighed nothing else: Fells Point to Druid Hill Park took 2.2 mi more, 21 more
# turns, 10 more minutes of waits and 0.9 mi of LTS 4 for 132 ft, none of it a climb. Now a
# longer route must earn its extra riding in sustained climbing.
#
# A sustained climb: a run of `routemaker.climbs.runs` (it keeps rising through a 3 m dip or a
# block of flat) that averages the grade the profile chart lists a climb from
# (`routemaker.profile.MIN_CLIMB_GRADE`, 3%) and gains at least this: 3% held for a quarter
# mile (400 m). Our default, unmeasured. Humps and rollers under it count for nothing.
SUSTAINED_MIN_GAIN_M = 12.0
# The floor: the sustained climbing a route must gain over the direct one for each metre of
# extra riding it costs: half the grade the chart lists a climb from
# (`routemaker.profile.MIN_CLIMB_GRADE`, 3%), so 79 ft a mile (15 m a km). A detour to a hill
# rides up it and down again, so it gains half its climb's grade for each extra metre at
# best: at this floor the gentlest hill the app calls a climb breaks even ridden from its
# foot, and a steeper one earns its approach. It was 150 ft a mile (the first review's
# default), which only a climb of 5.7% or more with no approach at all could earn, and both
# Mountain Goat trips of the re-test kept the direct route (residual review 2026-12-10, C 5).
# Our default, unmeasured against riders; `hills_seek.worth` on the answer gives the best
# candidate's figures to check it by.
CLIMB_PER_EXTRA_M = profile_rules.MIN_CLIMB_GRADE / 2
# The extra riding is the extra length plus, in metres of riding at the ride's flat speed
# (`refine_flat_speed_ms`): each extra turn at the ranking's turn charge
# (`presets.CALM_MANEUVER_PENALTY_S`, 15 s, our default, unmeasured) or the ride's own where
# it charges more, each extra second waited at a junction, and each extra metre of busy road
# by the plan's exposure weights (`presets.Exposure`: LTS 3 once, LTS 4 twice, Avoid three
# times). Only what is more than the direct route's counts.


def sustained_climb_m(trip: dict) -> float:
    """The metres a trip gains on sustained climbs (`SUSTAINED_MIN_GAIN_M`)."""
    from routemaker import climbs as climb_runs
    from routemaker import profile as route_profile_rules

    return sum(
        run.rise_m
        for run in climb_runs.runs(grade_profile(trip))
        if run.rise_m >= SUSTAINED_MIN_GAIN_M and run.grade >= route_profile_rules.MIN_CLIMB_GRADE
    )


# Shorter rises earn part credit in the worth rule (r7 panel 2026-12-11, Mountain Goat 2.1:
# Bethesda to Poolesville by road gains 360 m more than the towpath, of which 217 m counted,
# the rollers of the Agricultural Reserve earning nothing, and the dry rider kept 766 ft of
# towpath where the ice plan of the same trip climbs 1,949 ft). A run of `climbs.runs` (5 m
# of rise at least, `climbs.MIN_RISE_M`) that is not a sustained climb but averages this
# grade over at least a kick's length (`climbs.KICK_M`, 150 m: the owner's "10% can be done
# for 100m of riding, people would just sprint before it") counts at this weight. 2% and a
# half: the panel's guess, our defaults, unmeasured. Humps shorter than a kick, and rises
# under 2%, still count for nothing (Fells Point to Druid Hill, the review above).
ROLLER_MIN_GRADE = 0.02
ROLLER_WEIGHT = 0.5


def climb_credit_m(trip: dict) -> float:
    """The metres of climbing the worth rule credits a trip (`choose_climb`): its sustained
    climbs in full (`sustained_climb_m`) and its shorter rises at ROLLER_WEIGHT
    (ROLLER_MIN_GRADE, over `climbs.KICK_M` or more)."""
    from routemaker import climbs as climb_runs
    from routemaker import profile as route_profile_rules

    total = 0.0
    for run in climb_runs.runs(grade_profile(trip)):
        if run.rise_m <= 0:
            continue
        if run.rise_m >= SUSTAINED_MIN_GAIN_M and run.grade >= route_profile_rules.MIN_CLIMB_GRADE:
            total += run.rise_m
        elif run.grade >= ROLLER_MIN_GRADE and run.length_m >= climb_runs.KICK_M:
            total += ROLLER_WEIGHT * run.rise_m
    return total


# A candidate that adds this much LTS 4 or Avoid road over the router's own route, wherever on
# the route it is, gives way to a calm candidate that climbs about as well
# (`hillseek.CALM_CLIMB_SHARE`), as one that rides a busy climb does (`choose_climb`; r7 panel
# 2026-12-11, Mountain Goat 2.4: 208 m of Massachusetts Avenue at LTS 4 ridden to reach a
# sought climb, the guard reading the climb's own roads only). 50 m, so a crossing does not
# decide it: our default, unmeasured. A price beside the exposure charge, never a ban: with
# no calm candidate the route stays.
#
# The roller credit does not buy that road (r8 panel 2026-12-11, Mountain Goat 1: Dupont to
# Silver Spring took 208 m of Massachusetts Avenue at LTS 4, and Bethesda to Poolesville on
# ice 407 m of Darnestown Road, for routes whose gain was two thirds rollers at half credit:
# 33.9 m and 55.3 m sustained of 109.1 m and 221.0 m credited; the guard could not give way,
# no calm candidate having 0.8 of that credit). A candidate that adds APPROACH_LTS4_M or more
# is weighed by its sustained climbing alone: the part of its gain that is rollers
# (`ROLLER_WEIGHT`) comes off what it is worth, and off the climbing a calm candidate is
# held to. A price in the worth rule's own unit, no new number: the route still wins where
# its sustained climbs earn its extra riding. `hills_seek.worth.forfeited` says each.
APPROACH_LTS4_M = 50.0


def seek_prices(
    variant: str,
    costing: dict,
    trip: dict,
    when: str,
    deadline: Deadline,
    traces: dict | None = None,
    exposure: presets.Exposure = presets.EXPOSURE_STANDARD,
    lts4: Callable[[float], None] | None = None,
    detail: Callable[[dict, dict], object] | None = None,
) -> tuple[float, float] | None:
    """What the climb search charges a trip beside its length and turns: its busy metres by
    the plan's exposure weights (`_exposure`) and its junction waits in seconds (as
    `busy_and_waits` reads them, from the trace alone: no junction model and no side-path
    crossing price is in them; a roadside path takes the road beside's priority where that
    road is already read, `beside_ranks` without `ask`); None where it cannot be read.
    `lts4`, where given, is told the trip's metres of LTS 4 and Avoid (`choose_climb`'s
    approach guard), from the same reading; `detail`, where given, what that figure and the
    busy metres are made of (`_exposure_read`'s `lts4` and `busy`), for the answer."""
    from .flashing_signals import active as active_beacons

    try:
        kept: dict = {}
        read = _exposure_read(variant, costing, trip, when, deadline, traces, exposure, kept)
        if read is None:
            return None
        beacons = active_beacons()
        wait_s = 0.0
        for leg in trip.get("legs") or []:
            shape = leg.get("shape", "")
            trace = _trace(variant, costing, shape, deadline, traces)
            if trace is None:
                return None
            junctions = trace_junctions.junctions_of_trace(trace, decode_polyline6(shape), 0.0)
            beside = beside_ranks(junctions, kept["pieces"], kept["classes"], ask=False)
            found = junction_waits(junctions, beacons, when=when, beside=beside)
            wait_s += sum(w.seconds for w in found)
    except (DeadlineExceeded, RouterUnavailable):
        return None
    if lts4 is not None:
        lts4(float(read[1]))
    if detail is not None:
        detail(read[2]["lts4"], read[2]["busy"])
    return read[0], wait_s


def _guard_climbs(sought, points: Sequence[Sequence[float]], budget_m: float) -> list:
    """The climbs a route within the budget could ride, for `choose_climb`'s busy-climb
    guard: the file's within the budget's reach (`hillseek.candidates_for_naming`), with the
    hill seek's corridor where it ran (`sought`, `hill_seek`), each once. The seek's corridor
    alone is drawn at the plan's own circuity, so a busy climb the router's own route rides
    could fall outside it, and the guard would not see it (review of #1631)."""
    from . import hillseek

    file_near = hillseek.candidates_for_naming(
        hillseek.load() or (), points[0], points[-1], budget_m
    )
    seek_near = sought.near if sought is not None and sought.limited != "no_climbs" else []
    return list({c.id: c for c in [*seek_near, *file_near]}.values())


def choose_climb(
    trips: list[dict],
    ratio: float,
    climbs: Sequence = (),
    points: Sequence[Sequence[float]] = (),
    prices: Callable[[int], tuple[float, ...] | None] | None = None,
    flat_speed_ms: float = 5.0,
    turn_s: float = presets.CALM_MANEUVER_PENALTY_S,
    said: dict | None = None,
    ahead: Callable[[list[int]], None] | None = None,
    lts4_m: Callable[[int], float | None] | None = None,
    lts4_parts: Callable[[int], dict | None] | None = None,
    busy_by: Callable[[int], dict | None] | None = None,
) -> int:
    """The index of the trip whose sustained climbing is worth most within `ratio` of the
    first's length.

    `lts4_parts` and `busy_by`, where given, are what a trip's LTS 4 figure and its busy
    metres are made of once `prices` has read it (`_exposure_read`), for the answer only:
    `said["approach"]` and each `forfeited` row say `rated_m` (LTS 4, 4.5 and Avoid added
    over the first) and `half35_m` (half of the LTS 3.5 added), which sum to their `lts4_m`,
    and `said["parts"]["busy_by"]` the busy charge by level (each level's metres more than
    the first's times its weight; they sum to the charge before it is floored at 0).

    `lts4_m`, where given, is a trip's metres of LTS 4 and Avoid road once `prices` has read
    it (None where it has not): the approach guard below.

    `ahead`, where given, is told the trips `prices` is about to be asked for, all at once,
    so their traces can be started together (`prefetch_traces`) and not one after another.

    `said`, where given, is filled for the answer (`hills_seek.worth`) with the candidate
    that came nearest (or was worth most): `climb_m`, its sustained climbing over the first's,
    `extra_m`, the extra riding it was charged, and `why` the first was kept: `no_candidate`
    (none inside the budget), `no_climb` (none climbs more), `not_worth` (the climb does not
    earn its extra riding) or `unread`; None where a candidate was worth it. `dropped`,
    where there are any, counts the candidates the two tests before the worth rule passed
    over (round 3 review 2026-12-10, C 4: `no_candidate` did not say which): `over_budget`
    (longer than `ratio` times the first) and `retrace` (it doubles back, below).

    The first trip is the router's own best route at the hills detent, so it is
    the direct route the budget is measured against, and it is what is kept
    when nothing else is worth its extra riding.

    Worth (route fitness review 2026-12-10): a trip's credited climbing over the first's
    (`climb_credit_m`: its sustained climbs, and its shorter rises at half), less
    `CLIMB_PER_EXTRA_M` for each metre of extra riding: its extra
    length, turns (`turn_s` each at `flat_speed_ms`), and, with `prices` (a trip's index to
    its busy metres and junction waits, `seek_prices`; None where unread, and the trip is then
    not chosen), its extra waits and busy road. A trip worth nothing more than the first is
    not chosen. `prices` is asked only for the first and for trips still worth something
    by length and turns, so a plan whose direct route stays traces nothing more.

    Two guards (the owner, 2026-11-08, hunts P3 and V7). A trip that rides back over its own
    way more than the first does (`hillseek.retrace_m`, past `hillseek.RETRACE_SLACK_M`) is
    not chosen: a through point that snapped off the climb's line made a route up, down and up
    again, which climbs more and so was the one kept. And a trip that rides uphill a busy
    climb of `climbs` (the Climbs file's `busy`: most of its roads LTS 3 or higher) gives way
    to the calm trip worth most, where that climbs at least `hillseek.CALM_CLIMB_SHARE`
    as much ("Skip busy climbs if there's a better calm one, yes, unless intentionally
    chosen"): a climb a point of the plan (`points`) lies on was chosen, and stays; the start,
    and the start again at a loop's or round trip's end, choose nothing. The same guard
    covers the way to a climb: a trip with APPROACH_LTS4_M more LTS 4 and Avoid road than the
    first (`lts4_m`) gives way to such a calm trip too, one that neither rides a busy climb
    nor adds that road; `said["approach"]` gives the figures where the guard looked.

    `said` also gets `parts`, what `extra_m` is made of for the candidate it names
    (`length_m`, `turns_m`, `busy_m`, `wait_m`, `ice_m`, each in metres of riding),
    `sustained_m`, the part of `climb_m` that is sustained climbing, and `needs_m`, the
    climbing `extra_m` must earn (`CLIMB_PER_EXTRA_M` of it), so a near miss can be seen.

    The roller credit does not buy LTS 4 (see APPROACH_LTS4_M): a trip that adds that much
    LTS 4 and Avoid road over the first (`lts4_m`) is worth its sustained gain only, the
    roller part of its gain taken off, and the calm trip it gives way to is held to
    `hillseek.CALM_CLIMB_SHARE` of its climbing without that part. `said["forfeited"]`
    lists each such trip: the road it adds (`lts4_m`), the roller credit taken off
    (`roller_m`) and what it was worth after (`net_m`).
    """
    from . import hillseek, refine

    direct = float((trips[0].get("summary") or {}).get("length", 0.0))
    legs = [
        [decode_polyline6(leg.get("shape", "")) for leg in trip.get("legs") or []] for trip in trips
    ]
    limit_m = hillseek.retrace_m(legs[0]) + hillseek.RETRACE_SLACK_M
    within = []
    dropped = {"over_budget": 0, "retrace": 0}
    for index, trip in enumerate(trips[1:], start=1):
        if float((trip.get("summary") or {}).get("length", 0.0)) > direct * ratio:
            dropped["over_budget"] += 1
        elif hillseek.retrace_m(legs[index]) > limit_m:
            dropped["retrace"] += 1
        else:
            within.append(index)
    climbed = {index: climb_credit_m(trips[index]) for index in [0, *within]}
    sustained = {index: sustained_climb_m(trips[index]) for index in [0, *within]}
    turns = {index: refine.turns_of(trips[index]) for index in [0, *within]}

    def adds_lts4(index: int) -> float:
        """The LTS 4 and Avoid metres a trip has over the first's; 0 where unread."""
        if lts4_m is None or not index:
            return 0.0
        own_lts4, read_lts4 = lts4_m(0), lts4_m(index)
        if own_lts4 is None or read_lts4 is None:
            return 0.0
        return max(0.0, read_lts4 - own_lts4)

    def lts4_split(index: int) -> dict:
        """What `adds_lts4` is made of, for the answer; empty where unread."""
        if lts4_parts is None or not index or adds_lts4(index) <= 0:
            # Nothing added (or less than the first's): no parts to sum to `lts4_m`'s 0.
            return {}
        own_parts, read_parts = lts4_parts(0), lts4_parts(index)
        if not own_parts or not read_parts:
            return {}
        return {
            key: round(read_parts.get(key, 0.0) - own_parts.get(key, 0.0), 1)
            for key in ("rated_m", "half35_m")
        }

    def busy_split(index: int) -> dict:
        """The busy charge by level, in metres of riding; empty where unread."""
        if busy_by is None or not index:
            return {}
        own_busy, read_busy = busy_by(0), busy_by(index)
        if not own_busy or not read_busy:
            return {}
        out = {}
        for level, (metres, weight) in read_busy.items():
            charge = weight * (metres - own_busy.get(level, (0.0, weight))[0])
            if abs(charge) >= 0.05:
                out[level] = round(charge, 1)
        return out

    def roller_gain(index: int) -> float:
        """The part of a trip's credited gain over the first that is not sustained climbing."""
        gain = climbed[index] - climbed[0]
        return max(0.0, gain - max(sustained[index] - sustained[0], 0.0))

    # The roller credit a trip gave up for the LTS 4 it adds (APPROACH_LTS4_M).
    forfeit: dict[int, float] = {}
    forfeited: list[dict] = []
    # What each candidate's extra riding is made of, for the answer (`said["parts"]`).
    parts: dict[int, dict[str, float]] = {}

    def extra_m(index: int) -> float:
        """The extra riding by length and turns."""
        return max(_trip_length_m(trips[index]) - direct * 1000.0, 0.0) + (
            max(turns[index] - turns[0], 0) * turn_s * flat_speed_ms
        )

    worth = {0: 0.0}
    # Each candidate's extra riding and what it nets, the ones not worth it too (`said`).
    extra = {index: extra_m(index) for index in within}
    for index in within:
        length_part = max(_trip_length_m(trips[index]) - direct * 1000.0, 0.0)
        parts[index] = {"length_m": length_part, "turns_m": extra[index] - length_part}
    net = {
        index: climbed[index] - climbed[0] - CLIMB_PER_EXTRA_M * extra[index] for index in within
    }
    unread = False
    for index in within:
        if net[index] > 0:
            worth[index] = net[index]
    if prices is not None and len(worth) > 1:
        if ahead is not None:
            ahead(sorted(worth))
        own = prices(0)
        for index in [i for i in worth if i]:
            read = prices(index) if own is not None else None
            if read is None:
                unread = True
                del worth[index], net[index]
                continue
            busy_part = max(read[0] - own[0], 0.0)
            wait_part = max(read[1] - own[1], 0.0) * flat_speed_ms
            priced_m = busy_part + wait_part
            parts[index].update(busy_m=busy_part, wait_m=wait_part)
            if len(read) > 2 and len(own) > 2:
                # The ice, signed: less ice than the first is a credit (`_plan`'s `seek_price`).
                priced_m += (read[2] - own[2]) * flat_speed_ms
                parts[index]["ice_m"] = (read[2] - own[2]) * flat_speed_ms
            extra[index] += priced_m
            net[index] -= CLIMB_PER_EXTRA_M * priced_m
            if adds_lts4(index) >= APPROACH_LTS4_M and roller_gain(index) > 0:
                forfeit[index] = roller_gain(index)
                net[index] -= forfeit[index]
                forfeited.append(
                    {
                        "lts4_m": round(adds_lts4(index), 1),
                        "roller_m": round(forfeit[index], 1),
                        "net_m": round(net[index], 1),
                        **lts4_split(index),
                    }
                )
            worth[index] = net[index]
            if worth[index] <= 0:
                del worth[index]
    if said is not None:
        said.clear()
        if any(dropped.values()):
            said["dropped"] = {why: count for why, count in dropped.items() if count}
        nearest = max(net, key=lambda index: net[index], default=None)
        if nearest is not None:
            said["climb_m"] = round(climbed[nearest] - climbed[0], 1)
            said["sustained_m"] = round(sustained[nearest] - sustained[0], 1)
            said["extra_m"] = round(extra[nearest], 1)
            said["needs_m"] = round(CLIMB_PER_EXTRA_M * extra[nearest], 1)
            said["parts"] = {key: round(value, 1) for key, value in parts[nearest].items()}
            if busy_split(nearest):
                said["parts"]["busy_by"] = busy_split(nearest)
        if forfeited:
            said["forfeited"] = forfeited
        if len(worth) > 1:
            said["why"] = None
        elif nearest is None:
            said["why"] = "unread" if unread else "no_candidate"
        else:
            # `not_worth` where any candidate climbs more, not only the nearest: the one
            # that came nearest can be a short flat route beside a climb that cost too much.
            said["why"] = "not_worth" if any(climbed[i] > climbed[0] for i in net) else "no_climb"
    eligible = sorted(worth)

    def most(indices: list[int]) -> int:
        # The first on a tie: the router's own before the others.
        best = indices[0]
        for index in indices[1:]:
            if worth[index] > worth[best]:
                best = index
        return best

    best = most(eligible)
    climbs = list(climbs)

    approach = adds_lts4(best) >= APPROACH_LTS4_M
    if said is not None and best and lts4_m is not None:
        said["approach"] = {
            "lts4_m": round(adds_lts4(best), 1), "gave_way": False, **lts4_split(best)
        }  # fmt: skip
    if not climbs and not approach:
        return best

    def line(index: int) -> list[tuple[float, float]]:
        out: list[tuple[float, float]] = []
        for shape in legs[index]:
            out.extend(shape[1:] if out else shape)
        return out

    # The points that can choose a climb: not the start (the owner, of dirt trails, 2026-10-21:
    # a start is not chosen by standing on it, `core.trail_touch`), nor the start again at the
    # end of a loop or a round trip. A ride from home at a busy climb's foot did not pick it.
    choosing = list(points[1:])
    if choosing and haversine(Point(*points[0][:2]), Point(*choosing[-1][:2])) <= LOOP_SAME_M:
        choosing = choosing[:-1]
    points = choosing
    if not approach and not hillseek.rides_busy(line(best), climbs, points):
        return best
    calm = [
        index
        for index in eligible
        if climbed[index] >= hillseek.CALM_CLIMB_SHARE * (climbed[best] - forfeit.get(best, 0.0))
        and not hillseek.rides_busy(line(index), climbs, points)
        and adds_lts4(index) < APPROACH_LTS4_M
    ]
    if not calm:
        return best
    kept = most(calm)
    if said is not None and approach and kept != best:
        said["approach"]["gave_way"] = True
        said["approach"]["kept_lts4_m"] = round(adds_lts4(kept), 1)
    return kept


def _through_run_m(
    trip: dict, variant: str, costing: dict, when: str, deadline, traces, points
) -> float | None:
    """A trip's metres of private drive ridden through (`core.fit_round.through_m`), from its
    traces; None where it cannot be read in time."""
    from . import fit_round

    pieces: list = []
    try:
        for leg in trip.get("legs") or []:
            trace = _trace(variant, costing, leg.get("shape", ""), deadline, traces)
            if trace is None:
                return None
            pieces.extend(trace_reading(trace)[0])
        return fit_round.through_m(pieces, classify(pieces, when), points)
    except PlanCancelled:
        raise
    except (DeadlineExceeded, RouterUnavailable):
        return None


def _trip_line(trip: dict) -> list[tuple[float, float]]:
    """A trip's line, its legs joined."""
    line: list[tuple[float, float]] = []
    for leg in trip.get("legs") or []:
        shape = decode_polyline6(leg.get("shape", ""))
        line.extend(shape[1:] if line else shape)
    return line


def hill_seek(
    trips: list[dict],
    points: list,
    request: dict,
    variant: str,
    deadline: Deadline,
    ratio: float,
    avoid_gravel: bool = False,
):
    """The hill seek (`core.hillseek`, FOLLOWUP-HILL-SEEK, OWNER-DECISIONS 205): routes
    through the categorised climbs near the line, within `ratio` of the router's own
    route, for the climb search to choose among with the router's own. Each is one
    /route with the climb's points as `through` locations, inside the seek's own
    budget and short of the answer's traces; a route the router has none for is
    skipped, and a router out of time ends the seek.

    One more candidate needs no climb to go through (round 3 review 2026-12-10, C 4): the
    plain road route between the same points, the plan's own request at Road Bike's costing
    (`_road_asker`). The seeker's own route is a calm one, and where that is a flat trail
    every climb near it is a way off the trail and back (Bethesda to Poolesville: 766 ft on
    the towpath, where Road Bike climbs 1,750 ft), so no through route passed the retrace
    and budget tests. It is one router call, started on the pool beside the through asks
    and inside the same seek budget, and is judged with them by `choose_climb`: the same
    budget, worth rule and busy-road price. `Seek.road` is its trip, where it answered
    with a route that is not one of `trips` already, and `Seek.road_said` what came of
    the ask (`found`, `same`, `refused`, `time`; None where it was not asked)."""
    from . import hillseek

    ask, left = _through_asker(request, variant, deadline)
    road = parallel.submit(_road_asker(request, variant, deadline))
    own_m = _trip_length_m(trips[0])
    seek_legs = seek_legs_of(trips, points, ratio)
    usable = seek_usable(trips[0], own_m * ratio)
    # A loop's or a stop plan's legs get the router's alternatives too (r7 panel 2026-12-11,
    # Mountain Goat 2.2: the one-way's climb came from a router alternative, and the router
    # gives alternatives between two points only, so the loop of the same pair climbed less
    # than its one-way): one two-point /route with alternatives for each leg sought, the
    # longest `hillseek.MAX_CANDIDATES` of them, started beside the through asks and inside
    # the same seek budget; each alternative is the router's own route with that leg replaced.
    alternates = []
    if len(points) > 2:
        longest = sorted(seek_legs, key=lambda leg: -leg.budget_m)[: hillseek.MAX_CANDIDATES]
        for leg in sorted(longest, key=lambda leg: leg.index):
            leg_ask = _leg_alternates_asker(request, variant, deadline, leg.index)
            alternates.append((leg.index, parallel.submit(leg_ask)))
    sought = hillseek.seek_legs(
        hillseek.load(),
        seek_legs,
        ask,
        left,
        avoid_gravel=avoid_gravel,
        usable=usable,
    )

    def shapes(one: dict) -> list:
        return [leg.get("shape", "") for leg in one.get("legs") or []]

    if alternates:
        from . import refine

        said = {"asked": 0, "found": 0}
        for index, future in alternates:
            asked, found = await_future(future)
            said["asked"] += int(asked)
            for leg_trip in found:
                joined = refine._splice(trips[0], index, leg_trip)
                if any(shapes(joined) == shapes(one) for one in [*trips, *sought.trips]):
                    continue
                why = usable(joined)
                if why is not None:
                    sought.drop(why)
                    continue
                sought.trips.append(joined)
                sought.asked_for.append(())
                if sought.legs is None:
                    sought.legs = []
                sought.legs.append((index,))
                said["found"] += 1
        sought.alternates = said
    try:
        asked, trip = await_future(road)
    except hillseek.OutOfTime:
        sought.limited = sought.road_said = "time"
        return sought
    if not asked:
        return sought
    if not (trip and trip.get("legs")):
        sought.road_said = "refused"
    elif any(shapes(trip) == shapes(one) for one in [*trips, *sought.trips]):
        sought.road_said = "same"
    else:
        sought.road, sought.road_said = trip, "found"
    return sought


def legs_seekable(points: list, long_ride: bool) -> bool:
    """Whether a climb search with stops or on a loop seeks leg by leg (`hill_seek`): not on
    a long ride, every leg inside the seek's span (`SEEK_MAX_SPAN_M`) and at least one leg
    between two places (residual panel 2026-12-11, Mountain Goat 1)."""
    spans = [
        haversine(Point(*a[:2]), Point(*b[:2])) for a, b in zip(points, points[1:], strict=False)
    ]
    return (
        not long_ride
        and bool(spans)
        and max(spans) <= SEEK_MAX_SPAN_M
        and any(span > LOOP_SAME_M for span in spans)
    )


def seek_legs_of(trips: list[dict], points: list, ratio: float) -> list:
    """The legs the hill seek looks along (`hillseek.seek_legs`): each leg of the router's own
    route between two of the plan's points that are not one place, its budget `ratio` times
    the router's own way along it, its corridor at that way's own circuity
    (`dirtseek.plan_circuity`), and the router's own routes' lines on it. A two-point plan is
    one leg, as before; a loop or a plan with stops is sought leg by leg (residual panel
    2026-12-11, Mountain Goat 1), each leg its own share of the budget by its length."""
    from . import dirtseek, hillseek

    legs = []
    count = len(trips[0].get("legs") or [])
    if count != len(points) - 1:
        count = 0
    for index in range(count if len(points) > 2 else 1):
        start = (float(points[index][0]), float(points[index][1]))
        end = (float(points[index + 1][0]), float(points[index + 1][1]))
        span_m = haversine(Point(*start), Point(*end))
        if len(points) > 2 and span_m <= LOOP_SAME_M:
            continue
        way_m = _leg_m(trips[0], index) if len(points) > 2 else _trip_length_m(trips[0])
        already = []
        for trip in trips:
            trip_legs = trip.get("legs") or []
            if len(points) == 2:
                already.append(_trip_line(trip))
            elif index < len(trip_legs):
                already.append(decode_polyline6(trip_legs[index].get("shape", "")))
        legs.append(
            hillseek.Leg(
                index, start, end, way_m * ratio, tuple(already),
                # The corridor at the plan's own circuity, as the dirt seek's is: the router's
                # own route over the straight lines between the plan's points.
                dirtseek.plan_circuity(way_m, span_m),
            )
        )  # fmt: skip
    return legs


def seek_usable(own: dict, most_m: float):
    """`usable(trip, proposal)` for a seek (`hillseek.ask_each`): why a route answered is no
    use to the climb search, as `choose_climb` would drop it (`over_budget`: longer than `most_m`;
    `retrace`: it rides back over its own way more than the router's own by
    `hillseek.RETRACE_SLACK_M`), None where it is of use. Read as each answer comes in, so
    the seek asks the next climb in its place (residual panel 2026-12-11, Mountain Goat 2)."""
    from . import hillseek

    def legs_of(trip: dict) -> list:
        return [decode_polyline6(leg.get("shape", "")) for leg in trip.get("legs") or []]

    limit_m = hillseek.retrace_m(legs_of(own)) + hillseek.RETRACE_SLACK_M

    def usable(trip: dict, _proposal=None) -> str | None:
        if _trip_length_m(trip) > most_m:
            return "over_budget"
        if hillseek.retrace_m(legs_of(trip)) > limit_m:
            return "retrace"
        return None

    return usable


def _road_asker(request: dict, variant: str, deadline: Deadline):
    """The hill seek's ask for the plain road route (`hill_seek`): the plan's own request
    at Road Bike's own costing, with no through point. It answers (whether the router was
    asked, the trip or None): not asked where the plan is already at that costing or the
    seek has under `hillseek.ROUND_MIN_S` left.

    The candidate is a road for the plan's rider, so it keeps the plan's pace, set or not
    (`presets.planning_speed_kmh`: Mountain Goat's 20 km/h, not Road Bike's 25, which timed
    the road route a fifth faster than every route it is weighed against), and at least the
    plan's own turn penalty (review of #1628)."""
    from . import hillseek

    own = request.get("costing_options") or {}
    costing = _same_pace(presets.costing(presets.ROAD_BIKE), request)
    same = costing == own
    road = costing["bicycle"]
    road["cycling_speed"] = presets.planning_speed_kmh(own)
    road["maneuver_penalty"] = max(
        road.get("maneuver_penalty") or 0, (own.get("bicycle") or {}).get("maneuver_penalty") or 0
    )
    ask, left = _through_asker({**request, "costing_options": costing}, variant, deadline)

    def road_route() -> tuple[bool, dict | None]:
        if same or left() < hillseek.ROUND_MIN_S:
            return False, None
        return True, ask([])

    return road_route


def _leg_alternates_asker(request: dict, variant: str, deadline: Deadline, index: int):
    """The hill seek's ask for one leg's alternatives (`hill_seek`): one /route between the
    plan's `index`th point and its next, at the plan's own costing, with `SEEK_ALTERNATES`
    alternatives, inside the seek's own budget and short of the answer's traces, as a
    through ask is (`_through_asker`). It answers (whether the router was asked, the
    alternatives' trips, each one leg): not asked with under `hillseek.ROUND_MIN_S` left;
    none where the router refuses or runs out of time (the seek goes on without them)."""
    from . import hillseek

    stop_at = min(clock() + hillseek.SEEK_BUDGET_S, deadline.at - hillseek.TRACE_RESERVE_S)
    locations = request.get("locations") or []

    def ask() -> tuple[bool, list[dict]]:
        if index + 1 >= len(locations) or stop_at - clock() < hillseek.ROUND_MIN_S:
            return False, []
        trial = {key: value for key, value in request.items() if key != "alternates"} | {
            "locations": [
                {**locations[index], "type": "break"},
                {**locations[index + 1], "type": "break"},
            ],
            "alternates": SEEK_ALTERNATES,
        }
        call = Deadline(stop_at, min(deadline.per_call_s, ALTERNATES_TIMEOUT_S))
        try:
            answer = _call(variant, "route", trial, call)
        except (RouterRefused, DeadlineExceeded, RouterUnavailable):
            return True, []
        found = [
            (alternate or {}).get("trip") or {} for alternate in answer.get("alternates") or []
        ]
        return True, [trip for trip in found if len(trip.get("legs") or []) == 1]

    return ask


def _through_asker(request: dict, variant: str, deadline: Deadline):
    """(ask, left) for a seek (`hillseek.seek`, `dirtseek.seek`): `ask(vias)` is one /route
    of the plan's request with the points as `through` locations between its first point and
    its second (the rest of the plan after them: a loop's way back), or, given {leg: points}
    (`hillseek.seek_legs`), each leg's points between that leg's own two, inside the seek's
    own budget and short of the answer's traces; `left()` the seconds the seek may still
    spend."""
    from . import hillseek

    stop_at = min(clock() + hillseek.SEEK_BUDGET_S, deadline.at - hillseek.TRACE_RESERVE_S)
    plain = {key: value for key, value in request.items() if key != "alternates"}
    locations = plain.get("locations") or []

    def ask(vias) -> dict | None:
        by_leg = vias if isinstance(vias, dict) else {0: vias}
        trial = dict(plain)
        trial["locations"] = []
        for index, location in enumerate(locations):
            trial["locations"].append(location)
            trial["locations"].extend(
                {"lon": lon, "lat": lat, "type": "through"} for lon, lat in by_leg.get(index, ())
            )
        call = Deadline(stop_at, min(deadline.per_call_s, ALTERNATES_TIMEOUT_S))
        try:
            answer = _call(variant, "route", trial, call)
        except RouterRefused:
            return None
        except (DeadlineExceeded, RouterUnavailable) as error:
            raise hillseek.OutOfTime(str(error)) from error
        return answer.get("trip") or None

    return ask, lambda: stop_at - clock()


def _leg_m(trip: dict, index: int) -> float:
    legs = trip.get("legs") or []
    if len(legs) == 1:
        return _trip_length_m(trip)
    return float((legs[index].get("summary") or {}).get("length", 0.0)) * 1000.0


# A trail run may ride back over its own way this share of its length more than the router's
# own route does, beside `hillseek.RETRACE_SLACK_M` (residual panel 2026-12-11, Mountain Bike 1:
# in a stacked-loop trail park the way in and out of a loop is often shared for more than 50 m,
# and such routes were dropped for doubling back). Our default (unmeasured), the panel's; the
# trail kind only (Mountain Bike).
DIRT_RETRACE_SHARE = 0.1


def dirt_seek(
    kind: str,
    trips: list[dict],
    points: list,
    request: dict,
    variant: str,
    deadline: Deadline,
    max_level: int = 0,
):
    """The dirt seek (`core.dirtseek`; the route-fitness review of 2026-12-10, 04-1 and
    04-5): routes through the gravel (Gravel) or the mountain-bike trail up to `max_level`
    (Mountain Bike) near the line from the plan's first point to its second, each one /route
    with the run's points as `through` locations. Only those inside the distance budget
    (`dirtseek.BUDGET_RATIO` times the router's own way there) that do not double back on
    themselves more than the router's own (`hillseek.retrace_m`; a trail run DIRT_RETRACE_SHARE
    of its length more) are kept, for `dirt_choice` to choose among; what dropped the others
    is counted (`Seek.dropped`: `over_budget`, `retrace`, `missed` (it does not ride the run
    it was asked through), and the seek's own `refused`, `ridden`, `short` and `not_worth`),
    each read as it comes in and replaced by the next run, and a single run over the budget
    asked again cut back, sized from what came back (`dirtseek.keep_m`). On a loop the
    way back is sought too (`dirtseek.seek_legs`). A table that cannot be read, has not the
    kind's index (`dirtseek.index_ready`: no read is made, so the seek costs nothing) or says
    nothing leaves the plan as it was: `limited` says why.

    The runs are sized at the plan's own circuity (`dirtseek.plan_circuity`), the router's
    own way along each leg over its straight line."""
    from . import dirtseek, hillseek

    start = (float(points[0][0]), float(points[0][1]))
    end = (float(points[1][0]), float(points[1][1]))
    ratio = dirtseek.BUDGET_RATIO[kind]
    out_m = _leg_m(trips[0], 0)
    budget_m = out_m * ratio
    span_m = haversine(Point(*start), Point(*end))
    circuity = dirtseek.plan_circuity(out_m, span_m)
    reach_m = dirtseek.width_m(span_m, budget_m, circuity)
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    try:
        if not dirtseek.index_ready(schema, kind):
            return hillseek.Seek(limited="no_index")
        segments = dirtseek.segments(schema, start, end, reach_m, kind, max_level)
    except PlanCancelled:
        raise
    except DeadlineExceeded:
        return hillseek.Seek(limited="time")
    except DatabaseError:
        logger.warning("the dirt seek could not read the segment table", exc_info=True)
        segments = None
    if segments is None:
        return hillseek.Seek(limited="no_table")
    ask, left = _through_asker(request, variant, deadline)
    lines = [
        [decode_polyline6(leg.get("shape", "")) for leg in trip.get("legs") or []] for trip in trips
    ]
    legs = [hillseek.Leg(0, start, end, budget_m, tuple(one[0] for one in lines if one), circuity)]
    # A loop's way back too (residual panel 2026-12-11, Mountain Bike 1: the seek read the way
    # out only), from the same read: its corridor is the way out's.
    if len(points) == 3 and len(trips[0].get("legs") or []) == 2:
        back_m = _leg_m(trips[0], 1)
        back = (float(points[2][0]), float(points[2][1]))
        legs.append(
            hillseek.Leg(
                1, end, back, back_m * ratio, tuple(one[1] for one in lines if len(one) > 1),
                dirtseek.plan_circuity(back_m, haversine(Point(*end), Point(*back))),
            )
        )  # fmt: skip
    # The budget, on the whole route: the router's own, and the budget's share of the legs
    # sought.
    most_m = _trip_length_m(trips[0]) + (ratio - 1.0) * sum(
        _leg_m(trips[0], leg.index) for leg in legs
    )
    retrace_limit = hillseek.retrace_m(lines[0]) + hillseek.RETRACE_SLACK_M

    own_m = _trip_length_m(trips[0])

    def usable(trip: dict, proposal: tuple) -> str | None:
        if _trip_length_m(trip) > most_m:
            return "over_budget"
        allowed = retrace_limit
        if kind == dirtseek.TRAIL:
            allowed += DIRT_RETRACE_SHARE * sum(run.length_m for run in proposal[1])
        legs_of = [decode_polyline6(leg.get("shape", "")) for leg in trip.get("legs") or []]
        if hillseek.retrace_m(legs_of) > allowed:
            return "retrace"
        # It must ride what it was asked through (r7 panel 2026-12-11, Mountain Bike 2.1: a
        # route "found" was kept whether or not it rode its run, and `dirt_choice` then took
        # one a few metres shorter by its weights with no more singletrack: Wakefield, 30 m).
        # A route that rides under `dirtseek.MIN_RUN_M` more of its runs than the router's
        # own routes do is `missed`, and the next run is asked in its place. From the lines
        # alone: no trace, no router call.
        index, runs_asked = proposal
        leg = next((one for one in legs if one.index == index), None)
        if leg is not None and index < len(legs_of):
            more_m = sum(
                max(
                    0.0,
                    dirtseek.ridden_share(run, [legs_of[index]])
                    - dirtseek.ridden_share(run, leg.already),
                )
                * run.length_m
                for run in runs_asked
            )
            if more_m < dirtseek.MIN_RUN_M:
                return "missed"
        return None

    def retry(proposal: tuple, trip: dict, why: str):
        index, runs_asked = proposal
        run = runs_asked[0]
        cuts = run.id.count(dirtseek.CUT)
        if why != "over_budget" or len(runs_asked) != 1 or cuts >= dirtseek.MAX_CUTS:
            return None
        keep_m = dirtseek.keep_m(run.length_m, own_m, most_m, _trip_length_m(trip))
        if keep_m < dirtseek.MIN_RUN_M:
            return None
        return index, (dirtseek.cut_back(run, keep_m),)

    return dirtseek.seek_legs(segments, legs, ask, left, kind, usable, retry)


def unpaved_m(
    trip: dict, variant: str, costing: dict, when: str, deadline: Deadline, traces: dict | None
) -> float | None:
    """The metres of a route on ways the table says are unpaved; None where a leg cannot be
    traced."""
    total = 0.0
    for leg in trip.get("legs") or []:
        trace = _trace(variant, costing, leg.get("shape", ""), deadline, traces)
        if trace is None:
            return None
        pieces = trace_reading(trace)[0]
        total += sum(
            piece.metres
            for piece, cls in zip(pieces, classify(pieces, when), strict=True)
            if getattr(cls, "unpaved", None) is True
        )
    return total


def dirt_choice(
    kind: str,
    trips: list[dict],
    own: int,
    sought: Sequence[int],
    variant: str,
    costing: dict,
    when: str,
    deadline: Deadline,
    traces: dict | None,
    exposure: presets.Exposure,
    max_level: int | None = None,
    preferred_level: int | None = None,
    ice_read: Callable[[dict], float | None] | None = None,
    start_cut: Callable[[dict], float] | None = None,
) -> tuple[int, dict]:
    """Which of `trips` a plan with a dirt seek keeps: `own` (the index already chosen) or
    one of `sought` (the seek's routes), and what the answer says of it.

    Gravel: the largest unpaved share (`dirtseek.choose`), and never a busier route for it
    (`calmer_or_own`, "Traffic wins"). Mountain Bike: its own ranking (`mtbmode.better`: the
    rider's level, LTS 4 and Avoid, then the ranked length, a trail mile at half a road mile), as
    `mtb.settle` ranks the router's routes. A route that cannot be traced, or a budget that
    runs out, keeps `own`. `why` says why `own` was kept: `unread` (a trace or the time ran
    out), `not_better` (Mountain Bike's ranking), `not_more` (Gravel: no route with
    `dirtseek.MIN_MORE_M` more unpaved worth its extra length) or `busier`; None where a
    seek's route was chosen.

    Mountain Bike: `routes` gives each route's figures as the ranking read them, and with
    `ice_read` (a plan for ice: a trip's ice price in seconds, None where unread) each route's
    ice is in its ranked length (`mtbmode.Reading.priced_m`); `ice_priced` says whether it
    was.

    Round 10 (r9 panel 2026-12-11, Mountain Bike 1), Mountain Bike: `start_cut`, where
    given, is the metres of a trip's beginning the start's pass rule will walk the rider
    past (`pass_walk_start`; 0 where none): its LTS 4 and Avoid are read as ridden, past
    that cut (`mtb.lts4_after`), and the row says `start_cut_m`."""
    from . import dirtseek, mtb

    info: dict = {"chosen": False, "why": "unread"}
    order = [own, *sought]
    # The routes' traces at once, not one after another (`prefetch_traces`).
    prefetch_traces(variant, costing, [trips[index] for index in order], deadline, traces)
    try:
        if kind == dirtseek.TRAIL:
            level = mtbmode.clamp_level(max_level)
            preferred = mtbmode.preferred_level(preferred_level, level)
            best, best_reading = own, None
            # Each route's own figures on the answer (`dirt_seek.routes`, the router's own
            # first; r7 panel 2026-12-11, Mountain Bike 2.1 and 2.4: "found 2, not_better" could
            # not say which test of the ranking refused them).
            rows: list[dict] = []
            read_at: list[int] = []
            info["routes"] = rows
            # On a plan for ice the seek's routes and the router's own are weighed with their
            # ice (`ice_read`, the search's own price: Mountain Bike's has no snow in it), in
            # road metres at the ride's flat speed, all of them or none (Mountain Bike 2.8: a
            # seek route kept said `ice.applied: false`).
            iced: dict[int, float] = {}
            if ice_read is not None:
                for index in order:
                    seconds = ice_read(trips[index])
                    if seconds is None:
                        iced = {}
                        break
                    iced[index] = float(seconds) * refine_flat_speed_ms(costing)
            info["ice_priced"] = bool(iced)
            for index in order:
                found = mtb.reading_of(
                    trips[index], variant, costing, when, deadline, traces, level,
                    preferred_level=preferred,
                )  # fmt: skip
                if found is None:
                    if index == own:
                        info["ice_priced"] = False
                        return own, info
                    continue
                cut_m = float(start_cut(trips[index])) if start_cut is not None else 0.0
                reading = dataclasses.replace(
                    found[0],
                    priced_m=iced.get(index, 0.0),
                    # As ridden: the start's pass rule walks the rider past the first `cut_m`.
                    lts4_m=mtb.lts4_after(found[2], cut_m) if cut_m > 0 else found[0].lts4_m,
                )
                read_at.append(index)
                rows.append(
                    {
                        "own": index == own,
                        # What ranks it against the best before it (`mtbmode.decided_by`):
                        # `lts4` only where one of the two is clear of LTS 4 and Avoid.
                        "decided_by": (
                            None
                            if best_reading is None
                            else mtbmode.decided_by(reading, best_reading)
                        ),
                        "kept": False,
                        "length_m": round(reading.length_m, 1),
                        "trail_m": round(reading.trail_m, 1),
                        "singletrack_m": round(reading.singletrack_m, 1),
                        "over_level_m": round(reading.over_level_m, 1),
                        "breach_m": round(reading.breach_m, 1),
                        "lts4_m": round(reading.lts4_m, 1),
                        "ice_m": round(reading.priced_m, 1),
                        "ranked_m": round(reading.ranked_m, 1),
                    }
                )
                if cut_m > 0:
                    # The whole route's LTS 4 and Avoid, the walked start's with it.
                    rows[-1]["start_cut_m"] = round(cut_m)
                    rows[-1]["whole_lts4_m"] = round(found[0].lts4_m, 1)
                if best_reading is None or mtbmode.better(reading, best_reading):
                    best, best_reading = index, reading
            for index, row in zip(read_at, rows, strict=True):
                row["kept"] = index == best
            info["chosen"] = best != own
            info["why"] = None if best != own else "not_better"
            return best, info
        measured = [
            (index, _trip_length_m(trips[index]), metres)
            for index in order
            if (metres := unpaved_m(trips[index], variant, costing, when, deadline, traces))
            is not None
        ]
        if not measured or measured[0][0] != own:
            return own, info
        pick = measured[dirtseek.choose([m[1] for m in measured], [m[2] for m in measured])]
        info["unpaved_m"] = round(pick[2], 1)
        info["own_unpaved_m"] = round(measured[0][2], 1)
        best = pick[0]
        info["why"] = None if best != own else "not_more"
        # No busier than the route it would replace: `own`, which a hills or steep-grade
        # choice may already have made calmer than the router's first.
        pair = [trips[own], trips[best]]
        if best != own and (
            calmer_or_own(pair, 1, variant, costing, when, deadline, traces, exposure) != 1
        ):
            best = own
            info["unpaved_m"] = info["own_unpaved_m"]
            info["why"] = "busier"
        info["chosen"] = best != own
        return best, info
    except (DeadlineExceeded, RouterUnavailable):
        return own, info


def _route(variant: str, request: dict, deadline: Deadline) -> tuple[dict, bool]:
    """One /route, and whether a request for alternatives was abandoned.

    A request with alternatives gets at most ALTERNATES_TIMEOUT_S; if it does
    not answer in that, the same route is asked again without them inside what
    is left of the budget, and the ride keeps the router's own route. The
    weekend router gets at most WEEKEND_TIMEOUT_S in all, so a hung one leaves
    the standard graph time to answer: a request for alternatives it does not
    answer is not asked again there, and the caller falls back to the
    standard graph (correctness review, round 2: the retry made it 30 s).
    """
    limit = deadline.per_call_s
    if variant in TWIN_VARIANTS:
        limit = min(limit, WEEKEND_TIMEOUT_S)
    if "shape" in request:
        return _followed(variant, request, Deadline(deadline.at, limit)), False
    if DRAWN_KEY in request:
        return _drawn(variant, request, Deadline(deadline.at, limit)), False
    if "alternates" not in request:
        return _call(variant, "route", request, Deadline(deadline.at, limit)), False
    alternates_limit = min(limit, ALTERNATES_TIMEOUT_S)
    try:
        return _call(variant, "route", request, Deadline(deadline.at, alternates_limit)), False
    except RouterUnavailable:
        if variant in TWIN_VARIANTS:
            raise
        logger.warning(
            "the %s router did not answer a request for alternatives in %s s; asking without",
            variant,
            alternates_limit,
        )
        plain = {key: value for key, value in request.items() if key != "alternates"}
        return _call(variant, "route", plain, Deadline(deadline.at, limit)), True


def _followed(variant: str, request: dict, deadline: Deadline) -> dict:
    """A followed line's `/trace_route` (`core.follow.request_for`), as one trip along the line:
    its breaks, and its ends where the match stops short of the line's, joined by routes."""
    from . import follow

    line = [(p["lon"], p["lat"]) for p in request["shape"]]
    options = request.get("costing_options") or {}
    exact = follow.is_exact(options)

    def trace_attributes(payload: dict) -> dict:
        return _call(variant, "trace_attributes", payload, deadline)

    # The router's own way across a gap keeps every rule the ride type rides by.
    bridge = {k: v for k, v in request.items() if k not in follow.TRACE_ONLY}
    bridge["costing_options"] = follow.without_ignored(request.get("costing_options") or {})

    def route_between(a, b) -> dict | None:
        asked = {
            **bridge,
            "locations": [
                {"lon": a[0], "lat": a[1], "type": "break", "radius": STOP_RADIUS_M},
                {"lon": b[0], "lat": b[1], "type": "break", "radius": STOP_RADIUS_M},
            ],
        }
        try:
            legs = (_call(variant, "route", asked, deadline).get("trip") or {}).get("legs") or []
        except (RouterRefused, RouterUnavailable):
            return None
        return legs[0] if len(legs) == 1 else None

    around = None
    if not exact and len(line) >= 2:
        # By default the file's stretches against one-way traffic are left out of the match,
        # and the router goes round them (`follow.wrong_way`); and where the file itself goes
        # round a corner on its crosswalks, it is put back on the road (`follow.uncut`).
        keep = {i for i, p in enumerate(request["shape"]) if p.get("type") == VIA_LOCATION_TYPE}
        keep |= {0, len(line) - 1}
        ridden = follow.as_ridden(line, trace_attributes, options)
        found = (
            None
            if ridden is None
            else follow.wrong_way(line, keep, trace_attributes, options, answer=ridden)
        )
        dropped: set[int] = set()
        if found is not None:
            dropped, around = found
        cuts = [] if ridden is None else follow.crosswalk_cuts(ridden, keep)
        shape = follow.uncut(request["shape"], cuts, route_between, dropped) if cuts else None
        if shape is None and dropped:
            shape = [p for i, p in enumerate(request["shape"]) if i not in dropped]
        if shape is not None:
            request = {**request, "shape": shape}
    answer = _call(variant, "trace_route", request, deadline)

    joined = follow.joined(answer, line, route_between, request.get("elevation_interval"))
    joined["against_traffic"] = (
        follow.against_traffic(_trip_line(joined["trip"]), trace_attributes, options)
        if exact
        else around
        if around is None
        else follow.gone_round(around, _trip_line(joined["trip"]))
    )
    return joined


# The key `plan` puts its drawn legs under in the request it hands `_route` (never sent).
DRAWN_KEY = "_straight_legs"
# The pace a drawn leg is timed at where the costing names none: Valhalla's own default
# for each bicycle type (km/h).
BICYCLE_TYPE_KMH = {"Road": 25.0, "Cross": 20.0, "Hybrid": 18.0, "Mountain": 16.0}


def straight_leg(a, b, speed_kmh: float, heights=None) -> dict:
    """A leg drawn by the rider (Plan's manual mode): the straight line from `a` to `b`,
    shaped as a router's leg so the plan reads it as one. Its length is the line's, its
    time at `speed_kmh`; `heights` are its elevations every ELEVATION_INTERVAL_M where they
    are known. `drawn` marks it: it is not traced, so its stress is unknown."""
    from .dedodge import encode_polyline6

    a, b = (float(a[0]), float(a[1])), (float(b[0]), float(b[1]))
    km = haversine(Point(*a), Point(*b)) / 1000.0
    seconds = km / speed_kmh * 3600.0 if speed_kmh > 0 else 0.0
    leg = {
        "shape": encode_polyline6([a, b]),
        "summary": {"length": km, "time": seconds, "cost": seconds},
        # A start and an arrival, as a router's leg has, and nothing between: no turns.
        "maneuvers": [
            {
                "type": 1,
                "length": km,
                "time": seconds,
                "begin_shape_index": 0,
                "end_shape_index": 1,
            },
            {"type": 4, "length": 0.0, "time": 0.0, "begin_shape_index": 1, "end_shape_index": 1},
        ],
        "drawn": True,
    }
    if heights is not None:
        leg["elevation"] = list(heights)
    return leg


def samples_along(a, b, interval_m: float) -> list[tuple[float, float]]:
    """Points every `interval_m` along the straight line `a`-`b`, and its end: where a router's
    leg has its elevations (`elevation_interval`) and `grade_profile` places them."""
    metres = haversine(Point(*a), Point(*b))
    # A last step under a centimetre is rounding, not a sample of its own.
    steps = max(1, math.ceil((metres - 0.01) / interval_m)) if interval_m else 1
    shares = [i * interval_m / metres for i in range(steps)] if steps > 1 else [0.0]
    return [(a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s) for s in [*shares, 1.0]]


def _heights(variant: str, line: list, deadline: Deadline) -> list | None:
    """The router's elevations of `line`'s points (`/height`), or None where it has none."""
    try:
        answer = _call(
            variant, "height", {"shape": [{"lon": p[0], "lat": p[1]} for p in line]}, deadline
        )
    except (RouterRefused, RouterUnavailable):
        return None
    heights = answer.get("height")
    if not isinstance(heights, list) or len(heights) != len(line):
        return None
    return [h if isinstance(h, (int, float)) and h > -1000 else None for h in heights]


def _by_land_if_avoided(variant: str, request: dict, deadline: Deadline) -> dict:
    """One run's `/route` beside drawn legs. Where "Avoid ferries" was lifted because some run
    has no way without one, each is still asked by land first: the others take no boat."""
    rule = ferries.current()
    if rule is not None and rule.avoid and not rule.none:
        try:
            with ferries.no_boat(rule):
                return _call(variant, "route", request, deadline)
        except RouterRefused as refusal:
            if refusal.code not in NO_PATH_CODES:
                raise
    return _call(variant, "route", request, deadline)


def _drawn(variant: str, request: dict, deadline: Deadline) -> dict:
    """A plan with legs the rider drew (`DRAWN_KEY`, Plan's manual mode), as one trip: each
    drawn leg the straight line between its points (`straight_leg`), each run of the other
    legs one `/route` through its points, as the plan would ask it. One leg per pair of
    points, as `VIA_LOCATION_TYPE` keeps them, so `leg_ends` line up with the points."""
    drawn = set(request[DRAWN_KEY])
    asked = {k: v for k, v in request.items() if k not in (DRAWN_KEY, "alternates")}
    locations = asked["locations"]
    bicycle = (asked.get("costing_options") or {}).get("bicycle") or {}
    speed = bicycle.get("cycling_speed") or BICYCLE_TYPE_KMH.get(
        bicycle.get("bicycle_type", "Hybrid"), BICYCLE_TYPE_KMH["Hybrid"]
    )
    interval = asked.get("elevation_interval")
    # A router that refuses `/height` (its config without the action) is asked once a plan.
    heights_served = True
    legs: list[dict] = []
    i = 0
    while i < len(locations) - 1:
        if i in drawn:
            a = (locations[i]["lon"], locations[i]["lat"])
            b = (locations[i + 1]["lon"], locations[i + 1]["lat"])
            heights = None
            if interval:
                samples = samples_along(a, b, interval)
                heights = _heights(variant, samples, deadline) if heights_served else None
                heights_served = heights is not None
                heights = heights or [None] * len(samples)
            legs.append(straight_leg(a, b, float(speed), heights))
            i += 1
            continue
        j = i + 1
        while j < len(locations) - 1 and j not in drawn:
            j += 1
        # A run's own ends are where it stops: the run before or after a drawn leg starts there.
        run = [dict(location) for location in locations[i : j + 1]]
        run[0]["type"] = run[-1]["type"] = "break"
        answer = _by_land_if_avoided(variant, {**asked, "locations": run}, deadline)
        legs.extend((answer.get("trip") or {}).get("legs") or [])
        i = j
    summary = {
        key: sum(float((leg.get("summary") or {}).get(key, 0.0)) for leg in legs)
        for key in ("length", "time", "cost")
    }
    return {"trip": {"legs": legs, "summary": summary, "units": "kilometers"}}


def plan_alternates(request: dict, trips: list, timed_out: bool, refitted: bool) -> list | None:
    """The router's routes the calm search may rank as this request's alternatives
    (OWNER-DECISIONS 435, `refine.Context.router_trips`): the plan's own where it asked
    for them (the hills slider's avoid half) and the request was not asked again with
    another costing since (`refitted`: the target fitting, `_fit_target` and
    `_past_target`); an empty list where that ask timed out, so none is asked again;
    None where the search must ask for itself."""
    if "alternates" not in request or refitted:
        return None
    return [] if timed_out else trips


def searched_route(refined: dict | None, replaced: bool = False) -> bool:
    """Whether the calm search weighed the route answered: it ran at least one round and was
    not cut short (`calm_search.rounds`, `limited`), and nothing after it swapped in a route
    it did not read (`replaced`: Mountain Bike's choice, `mtb.settle`, which can answer a
    router alternative or a route of its level rounds; the 2026-11-08 hunt, S4). The red
    pass and the Avoid-junction pass take a route not searched as theirs to weigh."""
    return (
        refined is not None
        and not replaced
        and (refined.get("rounds") or 0) > 0
        and not refined.get("limited")
    )


def straight_span_m(points: list) -> float:
    """The sum of the straight-line distances between consecutive points."""
    return sum(haversine(Point(*a), Point(*b)) for a, b in zip(points, points[1:], strict=False))


def alternates_span_ok(points: list) -> bool:
    """Whether the calm search may rank the router's own alternatives on this plan: only up
    to `refine.LONG_CALM_SPAN_M` of straight line, as before the search ran further (backlog
    2026-11-12, "Long rides get the calm search"). Past it the alternatives roughly double a
    long route's router call (`SEEK_MAX_SPAN_M`'s measurements) and, asked early, hold a
    second pool slot beside the plan's own (on beta's pool of two, both), as a long plan's
    legs never ask for them either (`refine.refine_long`). The review of PR #1231."""
    from . import refine

    return straight_span_m(points) <= refine.LONG_CALM_SPAN_M


def long_calm_for(
    preset_name: str, points: list, stress: int, long_ride: bool, trails_off: bool = False
) -> bool:
    """Whether a plan is a long calm plan (OWNER-DECISIONS 256): the top of the
    stress slider on a ride type that plans past the calm search's working span
    leg by leg (`Preset.long_calm`, Trailmaxxing), for a start and an end and
    stops that are past `refine.LONG_CALM_SPAN_M` of straight line, a long ride past
    the confirm span too (the owner, 2026-12-12: Trailmaxxing is what we use for long
    rides; it runs in `LONG_CALM_RIDE_BUDGET_S`, `long_ride` only setting which budget
    the plan has, `plan_budget_s`). The Hills slider seeking
    climbs does not change it: at the top of the stress slider seeking hills keeps
    the stress order and the target (OWNER-DECISIONS 298(3)). Not with trails off
    ("Keep to roads, not trails"): the leg-by-leg search spends the long ride's
    budget looking for trails, which that ride has turned off (the trails-off
    correctness review, 7), so it plans as any other ride at the top does."""
    from . import refine

    return (
        not trails_off
        and presets.PRESETS[preset_name].long_calm
        and presets.maxcalm_for(stress)
        and len(points) >= 2
        and straight_span_m(points) > refine.LONG_CALM_SPAN_M
    )


# The reasons the search did not run (`_refine_limit`) on which a plan for ice still looks
# round its ice (`refine.refine_ice`).
# Not a climb search: its route was chosen for its climb, which the plan's own request does not
# carry, so every candidate would be the flatter direct route (the review of PR #1548). It
# prices its ice where it weighs its candidates (`_plan`'s `seek_price`), as a Mass Ride does
# in its capacity choice (`choose_by_capacity`'s `hill_part`), and is warned of its ice spots.
ICE_ROUTER_LIMITS = frozenset({"long_ride", "span"})

# The reasons the search did not run on which the router is asked once more with the route's
# sidewalks priced at the owner's 6 mph (2026-12-10; `_sidewalks_router`): the plans whose route
# is the router's own. Not a Mass Ride, a climb or dirt seek, a drawn or followed line (each keeps
# its own choice), a quick answer (Go's first route, which a full plan follows), nor a plan out
# of time.
SIDEWALK_ROUTER_LIMITS = frozenset({"long_ride", "span"})
# The most sidewalk runs one ask prices, the longest first. Ten ice lines cost no measurable
# time (core.ice_router, measured 2026-12-06); our default, unmeasured past that.
SIDEWALK_ROUTER_MAX_LINES = 20
# The ask is made only with this many times the first router call's time left past the
# answer's trace reserve: one for the ask, one for each of the two routes' traces its guards
# read (a route this long routes and traces in about the same time). Our default, unmeasured.
SIDEWALK_ROUTER_CALLS = 3


def _sidewalks_router(
    trip: dict,
    request: dict,
    variant: str,
    costing: dict,
    deadline: Deadline,
    traces,
    ctx=None,
    first_route_s: float = 0.0,
) -> tuple[dict, str | None]:
    """The route asked for once more with each run of sidewalk it rides priced at the owner's
    6 mph (2026-12-10, "Let's lower sidewalks to 6 mph"; `sidewalks.SIDEWALK_SPEED_KMH`), on a
    plan the search does not run on (`SIDEWALK_ROUTER_LIMITS`), and what came of it.

    The owner, 2026-12-13: "Make sure the router properly prices sidewalk travel." Valhalla
    3.9.1 times a bicycle on every edge at the request's `cycling_speed` (by surface and grade;
    5.1 km/h where it must dismount; sif/bicyclecost.cc), so no costing option and no tag the
    remap could write times a sidewalk at 6 mph, and the route it chose rode sidewalk at ordinary
    speed and was then shown at 6 mph (DC to Richmond on Default: 99 min slower than
    Trailmaxxing for 0.5 mi less). Its `linear_cost_factors` make an edge dearer by a factor,
    at request time and with no rebuild, as a plan for ice prices its descents
    (`core.ice_router`, whose measurements this follows: lines cut from the route's own shape,
    a refusal asked once more with half of them). The factor is the ride's flat speed over 6 mph
    (`sidewalks.router_factor`): the edge's cost, its time times its stress, becomes its time at
    6 mph times the same stress, so no stress weight moves. Every run is priced, connectors
    too: per edge, a short connector at 6 mph costs seconds, so it stays usable.

    `trip` must be the router's own answer to `request` (`_plan` asks only then): the ask is
    that request again, and its answer replaces the route.

    One pass: the lines are the sidewalks of `trip`, so a sidewalk the new route rides that
    `trip` did not is not priced by the router (the time shown and any later reading still time
    it at 6 mph, `sidewalks.duration_s`, `refine.sidewalk_time_s`).

    Only with time for the ask and both routes' traces left (`SIDEWALK_ROUTER_CALLS` times
    `first_route_s`, the first router call's time, past the answer's trace reserve and at
    least a search round's), so a long ride keeps its full trace. With `ctx` (the plan's
    `refine.Context`) the answer is held to the passes' own guards and kept only where it is
    not past the ceiling, no busier than the route (the Traffic-wins guard with its Avoid and
    red junctions, the LTS 4 hold), and on a loop shares no more of its way back.

    The router's answer is kept with its cost less what the lines added
    (`ice_router.without_factors`): any later reading of it (`refine.analyse`) prices its long
    sidewalk runs once, by `refine.sidewalk_time_s`. Its time is the router's own, so the time
    shown slows its sidewalk meters once (`_sidewalks_timed`)."""
    from . import dedodge, ice_router, refine

    if "bicycle" not in costing:
        return trip, None
    need_s = max(refine.REFINE_ROUND_MIN_S, SIDEWALK_ROUTER_CALLS * first_route_s)
    if deadline.at - clock() < need_s + refine.REFINE_TRACE_RESERVE_S:
        return trip, "time"
    factor = sidewalk_rules.router_factor(refine.flat_speed_ms(costing) * 3.6)
    if factor <= 1.0:
        return trip, None
    try:
        pieces = mtb._pieces(trip, variant, costing, deadline, traces)
    except PlanCancelled:
        raise
    except (DeadlineExceeded, RouterUnavailable, RouterRefused):
        return trip, "time"
    spans = sidewalk_rules.run_spans_m(pieces or [])
    if not spans:
        return trip, None
    coords = [p for leg in trip.get("legs") or [] for p in decode_polyline6(leg.get("shape", ""))]
    cuts = [ice_router.cut(coords, a, b) for a, b in sorted(spans, key=lambda s: s[0] - s[1])]
    sent = [line for line in cuts if line][:SIDEWALK_ROUTER_MAX_LINES]
    if not sent:
        return trip, None
    summary = trip.get("summary") or {}
    length_m = float(summary.get("length", 0.0)) * 1000.0
    cost_per_m = float(summary.get("cost", summary.get("time", 0.0))) / length_m if length_m else 0
    ask_by = Deadline(deadline.at - refine.REFINE_TRACE_RESERVE_S, deadline.per_call_s)
    said = None
    for attempt in (sent, sent[: len(sent) // 2]):
        if not attempt:
            break
        asked = {k: v for k, v in request.items() if k != "alternates"}
        asked["linear_cost_factors"] = [
            {"shape": dedodge.encode_polyline6(line), "factor": factor} for line in attempt
        ]
        try:
            answer = _call(variant, "route", asked, ask_by).get("trip") or {}
        except RouterRefused:
            # A line the router could not follow refuses the whole request (error 233).
            said = "refused"
            continue
        except PlanCancelled:
            raise
        except (DeadlineExceeded, RouterUnavailable):
            return trip, "time"
        if not answer.get("legs"):
            return trip, "none"
        answer = ice_router.without_factors(answer, attempt, factor, cost_per_m)
        if ctx is None:
            return answer, "priced"
        return _sidewalks_held(trip, answer, ctx, ask_by)
    return trip, said


def _sidewalks_held(trip: dict, answer: dict, ctx, deadline: Deadline) -> tuple[dict, str]:
    """`_sidewalks_router`'s answer held to the passes' guards against the route it would
    replace (as the ice pass holds its own, `refine._ice_router`): kept, or the route kept and
    why. A guard that cannot read either route keeps the route."""
    from . import refine

    if refine.past_ceiling(refine._trip_m(answer), ctx):
        return trip, "ceiling"
    try:
        before = refine.analyse(trip, ctx, deadline)
        read = refine.analyse(answer, ctx, deadline) if before is not None else None
    except PlanCancelled:
        raise
    except (DeadlineExceeded, RouterUnavailable, RouterRefused):
        return trip, "time"
    if before is None or read is None or read.events is None:
        return trip, "unread"
    busier = read.rated_exposure_m + read.avoid_junction_m + read.red_m > (
        refine._allowance(before.rated_exposure_m) + before.avoid_junction_m + before.red_m
    )
    if busier or refine.more_lts4(read, refine.top_by_leg(before), ctx):
        return trip, "busier"
    if refine.loop_refused(read, ctx):
        return trip, "loop"
    return answer, "priced"


def faster_way_for(
    preset_name: str,
    stress_dial: float,
    hills_dial: float,
    wait_weight: float,
    ice: float,
    asked: bool = False,
) -> bool:
    """Whether the plan reads the router's alternatives for a much faster one
    (`refine.much_faster`; Stephen, 2026-12-27): Everyday, where the calm search or a wait
    weight does not already rank them, and not on a plan for ice, which has its own rule, or
    one whose rider moved the hills slider off its start or the middle, which has weighed
    them for its climbing. Nor where the rider `asked` for paved ways, or fewer or gentler
    turns: the rule weighs none of them."""
    return (
        preset_name == "default"
        and presets.calm_rate_for(stress_dial) <= 0
        and hills_dial in (0, presets.DEFAULT_HILLS)
        and wait_weight <= 1
        and ice <= 0
        and not asked
    )


def _early_alternates_wanted(
    stress_dial, request, points, quick, fixed, loop, long_calm, preset_name, long_ride,
    climb_seek, deadline,
) -> bool:  # fmt: skip
    """Whether the plan starts the calm search's ask for the router's alternatives early
    (`refine.ask_alternates_early`), but for the target-length test on its first route."""
    return bool(
        presets.calm_rate_for(stress_dial) > 0
        and "alternates" not in request
        and len(points) == 2
        and not (quick or fixed or loop or long_calm)
        and _refine_limit(preset_name, points, long_ride, climb_seek, deadline, long_calm) is None
        and alternates_span_ok(points)
    )


def corridor_first_wanted(points: list, loop: bool, fixed: bool) -> bool:
    """Whether a plan asks for its trip through a few corridors before it searches
    (`refine.corridor_first`): only in the calmer-route search's later look
    (`core.calmer_later`, at the lowest priority, so the route answered at once is never
    slowed), on a start and an end past `refine.LONG_CALM_SPAN_M` of straight line, where the
    router's alternatives are not asked (`alternates_span_ok`), not a loop or a line followed."""
    from . import refine

    follow_up = _follow_up.get()
    return bool(
        follow_up is not None
        and getattr(follow_up, "against", None) is not None
        and len(points) == 2
        and not loop
        and not fixed
        and straight_span_m(points) > refine.LONG_CALM_SPAN_M
    )


def _refine_limit(
    preset_name: str,
    points: list,
    long_ride: bool,
    seeking: bool,
    deadline: Deadline,
    long_calm: bool = False,
) -> str | None:
    """Why the search over the router's routes does not run on this plan, or
    None where it does. A Mass Ride has its own rules (OWNER-DECISIONS 133 to
    136, 171: its crossings are priced for the group, and its slider is locked),
    and the search runs only for a start and an end, inside what is left of the
    budget."""
    from . import refine

    if preset_name == "mass-ride":
        return "mass_ride"
    if len(points) < 2:
        return "points"
    # A long ride planned leg by leg (`long_calm_for`) is searched as any long calm plan.
    if long_ride and not long_calm:
        return "long_ride"
    if seeking:
        return "seeking"
    if straight_span_m(points) > refine.REFINE_MAX_SPAN_M and not long_calm:
        return "span"
    if deadline.at - clock() < refine.REFINE_ROUND_MIN_S + refine.REFINE_TRACE_RESERVE_S:
        return "time"
    return None


def _events(refine_context, legs: list, raws: list, deadline: Deadline) -> list | None:
    """The route's junction events: the search's, where it read this very
    route, else read now. None where they could not be read in time."""
    from . import refine

    analysed = refine_context.analyses.get(tuple(leg.get("shape", "") for leg in legs))
    if analysed is not None:
        return analysed.events
    try:
        return refine.events_of_raws(raws, refine_context, deadline)
    except (DeadlineExceeded, RouterUnavailable):
        return None


# Whether the live segment table has the walk_bike column yet (a table built
# before NO-BIKE-PATHS has none; the route then carries no walk notes).


def _has_walk_column(schema: str) -> bool:
    return segment_info.has_columns(schema, "walk_bike")


def trail_level_spans(leg_runs: list, pieces: list[Piece]) -> list[dict]:
    """The rated mountain-bike trails the route rides (Stephen, 2026-11-07: "add mountain bike
    trail difficulty to the ribbon"): [{from_m, to_m, level}] in whole metres along the traced
    pieces, as `stress_spans` are measured, `level` 1-4 (green, blue, black, red; the map's
    `mtb_level`), or 0 on an unrated mountain-bike trail, neighbouring pieces of one level
    joined. A table without the column, or a failed query, has none."""
    if not pieces:
        return []
    try:
        traits = mtb.way_traits([p.way_id for p in pieces])
    except Exception:  # noqa: BLE001 - a route is answered without its trail levels
        logger.warning("the trail levels could not be read", exc_info=True)
        _skipped_for_time()
        return []
    # An unrated mountain-bike trail is level 0 (Stephen, 2026-11-07: "on unrated, give that a
    # color too"); an ordinary path or road has none.
    levels = {
        way: (level if level in mtbmode.LEVELS else 0)
        for way, (only, level, _trail) in traits.items()
        if level in mtbmode.LEVELS or only
    }
    if not levels:
        return []
    spans: list[dict] = []
    at = 0.0
    for run in leg_runs:
        if not isinstance(run, tuple):
            at += float(run)
            continue
        for index in range(run[0], run[1]):
            piece = pieces[index]
            level = levels.get(piece.way_id)
            start, at = at, at + piece.metres
            if level is None:
                continue
            last = spans[-1] if spans else None
            if last is not None and last["level"] == level and abs(last["to_m"] - start) < 0.5:
                last["to_m"] = at
            else:
                spans.append({"from_m": start, "to_m": at, "level": level})
    return [
        {"from_m": round(s["from_m"]), "to_m": round(s["to_m"]), "level": s["level"]}
        for s in spans
        if round(s["to_m"]) > round(s["from_m"])
    ]


def walk_spans(leg_runs: list, pieces: list[Piece]) -> list[tuple[float, float]]:
    """The stretches of the route over a short `bicycle=dismount` connector that
    routing keeps (OWNER-DECISIONS 291(5)): (from, to) in metres along the traced
    pieces, neighbouring pieces on such ways joined. A table without the column,
    or a failed query, has none: the route is answered without the note."""
    if not pieces:
        return []
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    try:
        if not _has_walk_column(schema):
            return []
        with plan_cursor() as cursor:
            cursor.execute(
                f"SELECT DISTINCT osm_way_id FROM {schema}.segment "
                "WHERE osm_way_id = ANY(%s) AND walk_bike",
                [sorted({p.way_id for p in pieces})],
            )
            walking = {row[0] for row in cursor.fetchall()}
    except Exception:  # noqa: BLE001 - a route is answered without its walk notes
        logger.warning("the walk-your-bike ways could not be read", exc_info=True)
        _skipped_for_time()
        return []
    if not walking:
        return []
    spans: list[tuple[float, float]] = []
    at = 0.0
    open_from: float | None = None
    for run in leg_runs:
        if not isinstance(run, tuple):
            at += float(run)
            if open_from is not None:
                spans.append((open_from, at - float(run)))
                open_from = None
            continue
        for index in range(run[0], run[1]):
            piece = pieces[index]
            if piece.way_id in walking:
                if open_from is None:
                    open_from = at
            elif open_from is not None:
                spans.append((open_from, at))
                open_from = None
            at += piece.metres
        if open_from is not None:
            spans.append((open_from, at))
            open_from = None
    return spans


# What a Mass Ride's stretch with no width is (`_flow_stretches`): marked Avoid (325: no
# carrying capacity, said "Avoid"), or on a leg that could not be traced (neither its
# width nor its junctions are known, so its intersections were not checked).
STRETCH_AVOID = "avoid"
STRETCH_UNTRACED = "untraced"
# Outside the District (OWNER-DECISIONS 427): Mass Ride figures are not supported there yet,
# so the stretch has no width and no riders a minute; border roads count as inside (420).
STRETCH_OUTSIDE_DC = "outside_dc"


@functools.lru_cache(maxsize=1)
def _stop_as_yield_states() -> tuple[tuple[tuple[float, float, float, float], list], ...]:
    """(box, polygons) of each outlined state whose law lets a rider take a stop sign as a
    yield (`StateLaw.stop_as_yield`). The District has its own boundary."""
    from routemaker import cbd, state_law

    from .workzones import STATE_OUTLINES

    found = []
    for feature in json.loads(STATE_OUTLINES.read_text())["features"]:
        law = state_law.law(feature["properties"]["state"])
        if law is None or not law.stop_as_yield:
            continue
        polygons = cbd._polygons(feature["geometry"])
        xs, ys = zip(*(p for polygon in polygons for p in polygon[0]), strict=True)
        found.append(((min(xs), min(ys), max(xs), max(ys)), polygons))
    return tuple(found)


def stop_as_yield(lon: float, lat: float) -> bool:
    """Whether a rider may take a stop sign at this point as a yield sign: inside the
    District, its border roads not included, or a state whose law allows it
    (`_stop_as_yield_states`). Delaware's asks for a road crossed of two lanes or fewer; the
    junction model rolls only where that road is a neighborhood street
    (`routemaker.junction_delay.ROLL_MAX_BUSY_RANK`), which is read as that."""
    from routemaker.cbd import in_polygons

    from .mass_tiles import dc_boundary, inside_dc

    west, south, east, north = dc_boundary()[1]
    if west <= lon <= east and south <= lat <= north:
        return inside_dc(lon, lat, tolerance_m=0.0)
    return any(
        w <= lon <= e and s <= lat <= n and in_polygons((lon, lat), polygons)
        for (w, s, e, n), polygons in _stop_as_yield_states()
    )


def suburban_signal(lon: float, lat: float) -> bool:
    """Whether a signal at this point is timed as a suburban one: outside the major
    cities (`core.city_limits`, `routemaker.junction_delay`)."""
    from .city_limits import in_major_city

    return not in_major_city(lon, lat)


def _has_button_column(schema: str) -> bool:
    return segment_info.has_columns(schema, "button_operated")


def button_ways(
    junctions,
    signals=frozenset(),
    cache: dict | None = None,
) -> frozenset[int]:
    """The OSM ways the route arrives or leaves a signal on, of the crossings and paths, that
    the map tags `button_operated=yes` (`segment.button_operated`, set at the rebuild by
    `pipeline.signals.button_ways`): the junction-delay model reads a signal crossed from one
    as needing its button (the owner, 2026-11-08). Only a signal (the trace's, or one of the
    junction model's `signals` points) can become a button, so a route with no signal reached
    on a crossing or a path asks nothing. `cache`: the ways already asked about in this plan
    (way id -> tagged), shared by the calm search's candidates. A table built before the
    column, or a failed query, has none; a plan out of time or cancelled stops here."""
    uses = trace_junctions.PATH_USES | {trace_junctions.CROSSING_USE}
    wanted = {
        way
        for j in junctions
        if j.signal or (j.lon, j.lat) in signals
        for way, use in ((j.in_way, j.in_use), (j.out_way, j.out_use))
        if use in uses and way
    }
    if not wanted:
        return frozenset()
    known = cache if cache is not None else {}
    ask = sorted(way for way in wanted if way not in known)
    if ask:
        found = _tagged_button_ways(ask)
        if found is None:
            return frozenset()
        known.update({way: way in found for way in ask})
    return frozenset(way for way in wanted if known.get(way))


def _tagged_button_ways(ways: list[int]) -> frozenset[int] | None:
    """Of `ways`, those `segment.button_operated` marks; empty on a table built before the
    column, None where the read failed (not kept: the next candidate asks again)."""
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    try:
        if not _has_button_column(schema):
            return frozenset()
        with plan_cursor() as cursor:
            cursor.execute(
                f"SELECT DISTINCT osm_way_id FROM {schema}.segment "
                "WHERE osm_way_id = ANY(%s) AND button_operated",
                [ways],
            )
            return frozenset(row[0] for row in cursor.fetchall())
    except DeadlineExceeded:
        # Out of time, or the plan cancelled (`PlanCancelled`): the plan stops, as at any read.
        raise
    except Exception:  # noqa: BLE001 - a route is timed without the map's beg buttons
        logger.warning("the button-operated crossings could not be read", exc_info=True)
        _skipped_for_time()
        return None


def sidepath_crossings_of(
    raws: Sequence,
    pieces: Sequence,
    classes: Sequence,
    events: Sequence | None,
    tally: dict | None = None,
    beside: dict | None = None,
) -> list:
    """The route's crossings along a side path, priced (`routemaker.sidepath_crossings`): its
    raw junctions, its pieces and their rated classes in order (a path beside a road is a piece
    whose class says `roadside` or `sidewalk`), and the junction model's events (None: not read),
    whose priced junctions are not priced again and whose signals count. `tally`, where given,
    is filled with what each test dropped and the metres of path read as beside a road
    (`beside_m`), for the answer (`sidepath_crossings.summary`). `beside`: the route's
    `beside_ranks`, by which a side street crossed on the road's own right of way is not
    priced; None: every crossing is."""
    stretches = [
        (
            piece.metres,
            getattr(piece, "use", "") or "",
            bool(getattr(cls, "roadside", False) or getattr(cls, "sidewalk", False)),
        )
        for piece, cls in zip(pieces, classes, strict=False)
    ]
    along = sidepath_crossings.beside_reader(stretches)
    found = sidepath_crossings.crossings(
        raws, along, events, intersections.signal_points(events), tally, beside_rank=beside
    )
    if tally is not None:
        tally["beside_m"] = sum(
            metres
            for metres, use, roadside in stretches
            if roadside and use in sidepath_crossings.PATH_USES
        )
    return found


def beside_ranks(
    raws: Sequence,
    pieces: Sequence,
    classes: Sequence,
    deadline: Deadline | None = None,
    ask: bool = True,
) -> dict:
    """By junction point, the rank (`junction_delay.ROAD_RANK`) of the road a rider arriving
    there on a path beside a road runs beside, which the junction's wait takes its priority
    from (`junction_delay.delay_at`'s `beside`; the owner, 2026-12-12: a cycle track "with the
    same light cycle" as the road beside it). Only a path the map reads as beside a road (a
    piece whose class says `roadside` or `sidewalk`, as `sidepath_crossings_of` reads it): the
    road read from `/locate` along the way (`beside_roads.classes_of`), else a road at the
    node itself that runs along the path (`junction_delay.beside_rank_at`). A park trail, and
    a roadside path whose road is read neither way, is not in it: it gives way as before. A
    short connector at a track's end takes the track's road (`_connector_ranks`).
    `deadline`: the caller's own (a candidate's), which the `/locate` keeps within; without
    `ask`, no `/locate` at all: only the roads already read (`beside_roads.classes_of`)."""
    roadside = [
        bool(getattr(cls, "roadside", False) or getattr(cls, "sidewalk", False)) for cls in classes
    ]
    ways = {
        piece.way_id
        for piece, beside in zip(pieces, roadside, strict=False)
        if beside and getattr(piece, "use", "") in sidepath_crossings.PATH_USES
    }
    if not ways:
        return {}
    by_way = beside_roads.classes_of(list(pieces), roadside, deadline, ask)
    out: dict = {}
    for raw in raws:
        if raw.in_use not in sidepath_crossings.PATH_USES or raw.in_way not in ways:
            continue
        rank = (
            junction_delay.road_rank(by_way[raw.in_way])
            if raw.in_way in by_way
            else junction_delay.beside_rank_at(raw)
        )
        if rank is not None and rank < junction_delay.NO_RANK:
            out[(raw.lon, raw.lat)] = rank
    _connector_ranks(raws, out, ways)
    return out


# The longest short connector at a roadside track's end (a `cycleway=crossing` or a link) that
# takes the track's road (`_connector_ranks`), metres along the route. Our default, unmeasured:
# the 14th St NW southbound track's end at R St (way 1216811731) is about 30 m.
CONNECTOR_MAX_M = 35.0


def _connector_ranks(raws: Sequence, out: dict, ways: set) -> None:
    """A short connector at the end of a roadside track takes the track's road, in `out`
    (`beside_ranks`'): a path way entered from a path `out` ranks, left within
    CONNECTOR_MAX_M of where it was entered, either onto a road of that same rank (the
    track's own road) or onto a roadside path (`ways`), leaving it on a heading parallel to
    the one the rider rode the track on (`junction_delay.parallel`): a link onto a cross
    street of the same rank (U St NW off 14th St's track), or onto a cross street's own side
    path, turns off the road and takes none of its priority. Each of its junctions then has the
    track's rank where it has none of its own. Its bend into the road is often more than
    `beside_roads.BESIDE_ANGLE` off the road (14th St NW's southbound end at R St, about 39
    degrees), so neither `/locate` nor `junction_delay.beside_rank_at` reads its road, and its
    end was timed as a path coming out onto a primary road (the owner, 2026-12-13). A park
    trail, a long link, and one that comes out onto another road, are left as they were."""
    raws = sorted(raws, key=lambda raw: raw.m)
    for k, entry in enumerate(raws):
        rank = out.get((entry.lon, entry.lat))
        if (
            rank is None
            or entry.in_use not in sidepath_crossings.PATH_USES
            or entry.out_use not in sidepath_crossings.PATH_USES
            or entry.out_way == entry.in_way
        ):
            continue
        link = entry.out_way
        along: list = []
        for raw in raws[k + 1 :]:
            if raw.in_way != link or raw.m - entry.m > CONNECTOR_MAX_M:
                break
            along.append(raw)
            if raw.out_way != link:
                break
        if not along or along[-1].out_way == link:
            continue  # not left within reach: a long way, not a connector
        if any(raw.in_use not in sidepath_crossings.PATH_USES for raw in along):
            continue
        end = along[-1]
        onto_own_road = (
            end.out_use not in sidepath_crossings.PATH_USES
            and junction_delay.road_rank(end.out_class) == rank
        )
        onto_track = end.out_use in sidepath_crossings.PATH_USES and end.out_way in ways
        ahead = junction_delay.parallel(end.out_heading, entry.in_heading)
        if (onto_own_road or onto_track) and ahead:
            for raw in along:
                out.setdefault((raw.lon, raw.lat), rank)


def junction_waits(
    junctions,
    beacons,
    events=None,
    stop_s_per_ft: float | None = None,
    button_cache: dict | None = None,
    when: str | None = None,
    raters: Sequence = (),
    rater_medians: dict | None = None,
    speed_kmh: float | None = None,
    beside: dict | None = None,
) -> list[junction_delay.Wait]:
    """A route's junction waits (`routemaker.junction_delay.waits`), read as `plan` and the
    calm search read them: stop signs taken as yields (`stop_as_yield`), the beacons, and the
    junction model's signals, big roads and (with `stop_s_per_ft`, the ranking's seconds of
    waiting a foot of the junction model's cost is worth) its stop-sign prices, where there
    are `events`; suburban signals by `suburban_signal`, the map's beg buttons by
    `button_ways` (`button_cache`: its answers kept for the plan); a signal's time shown by
    the ride-time setting `when` (None: not known). With `raters` (`core.junction_raters`)
    and their `rater_medians`, a wait at a rated junction is scaled by its rated seconds
    (`junction_delay.rater_scaled`). `speed_kmh`: the pace the ride is planned at, which a
    full stop's seconds grow with (`junction_delay.stop_speed_extra_s`). `beside`: by junction
    point, the road a rider on a path beside a road takes the priority of (`beside_ranks`)."""
    junctions = list(junctions)
    signals = intersections.signal_points(events)
    stop_extra = None
    if events is not None and stop_s_per_ft is not None:
        stop_extra = {
            point: ft * stop_s_per_ft for point, ft in intersections.stop_extra_ft(events).items()
        }
    found = junction_delay.waits(
        junctions,
        stop_as_yield,
        lambda lon, lat: intersections.beacon_at(lon, lat, beacons) is not None,
        # The junction model's signals, up the roads' arms too (hunt J5).
        signals,
        suburban=suburban_signal,
        big=intersections.big_signal_points(events),
        own_big=intersections.own_big_signal_points(events),
        buttons=button_ways(junctions, signals, button_cache),
        stop_extra_s=stop_extra,
        when=when,
        speed_kmh=speed_kmh,
        beside=beside,
        all_way=intersections.all_way_points(events),
    )
    return junction_delay.rater_scaled(found, junctions, raters, rater_medians or {}, beside)


def _outside_dc(piece) -> bool:
    """Whether a traced piece lies outside the District (its midpoint; a piece with no
    position is taken as inside)."""
    from .mass_tiles import inside_dc

    lon, lat = getattr(piece, "lon", None), getattr(piece, "lat", None)
    return lon is not None and lat is not None and not inside_dc(lon, lat)


def _flow_stretches(
    leg_runs: list,
    pieces: list[Piece],
    classes: list,
    capacity: bool = False,
    outside: list[bool] | None = None,
) -> list[tuple[float, float | None, str | None]]:
    """(metres, physical usable width, note) along the route in the order ridden, as the
    stress sections are cut (`stress_spans`): the width a Mass Ride's group has, None with
    `STRETCH_AVOID` on a stretch marked Avoid and with `STRETCH_UNTRACED` on a leg that
    could not be traced.

    With `capacity` (the live table has `segment.mass_usable_width_m`) the width is the
    segment's own, as the capacity map colours it (`PieceClass.width_m`: the ride's own
    direction, parked cars out, DC's Roadway Block first; OWNER-DECISIONS 404, 406), so the
    chart and the map always agree; a piece on no segment has none. Without the column (a
    table built before the rebuild bundle) it is `routemaker.flow.usable_width_m`'s
    estimate from the classifier's lanes. `outside`: each piece's `_outside_dc`, where the
    caller has already read it (audit S20)."""
    out: list[tuple[float, float | None, str | None]] = []
    for run in leg_runs:
        if isinstance(run, tuple):
            for i in range(run[0], run[1]):
                klass = classes[i]
                avoid = flow.is_avoid(klass[0])
                beyond = outside[i] if outside is not None else _outside_dc(pieces[i])
                if avoid or beyond:
                    width = None
                elif capacity:
                    width = getattr(klass, "width_m", None)
                else:
                    width = flow.usable_width_m(
                        klass[0],
                        klass[1],
                        getattr(klass, "lanes", None),
                        getattr(klass, "oneway", None),
                    )
                note = STRETCH_AVOID if avoid else STRETCH_OUTSIDE_DC if beyond else None
                out.append((pieces[i].metres, width, note))
        else:
            out.append((run, None, STRETCH_UNTRACED))
    return out


def _calm_pieces(leg_runs: list, pieces: list[Piece], classes: list) -> list[calm.Costed]:
    """The traced pieces as the rolling stress score prices them (`calm.Costed`), in the order
    ridden and cut as the stress sections are (`stress_spans`): each piece's length, tier,
    facility and edge attributes, so each road counts at its own routing cost. A leg that
    could not be traced is one unrated stretch."""
    out: list[calm.Costed] = []
    for run in leg_runs:
        if isinstance(run, tuple):
            for i in range(run[0], run[1]):
                tier, kind = classes[i][0], classes[i][1]
                out.append(
                    (
                        pieces[i].metres,
                        int(tier) if tier in STRESS_KEYS and tier != "unknown" else None,
                        kind if kind != "unknown" else None,
                        pieces[i].road,
                        getattr(classes[i], "half", False) is True,
                    )
                )
        else:
            out.append((run, None, None, None))
    return out


def _round_or_none(value: float | None, places: int = 1) -> float | None:
    return None if value is None else round(value, places)


def _int_or_none(value: float | None) -> int | None:
    return None if value is None else round(value)


def _note_of(stretch: tuple) -> str | None:
    return stretch[2] if len(stretch) > 2 else None


def _stretch_ranges(stretches: list[tuple], note: str, end_m: float) -> list[dict]:
    """The runs of stretches with this note, as {from_m, to_m}, by the stretches' own
    summed metres (correctness re-review R1: never read off the samples, which step
    over a stretch shorter than their spacing and trim a range by up to a spacing at
    each end), clipped to the profile's end."""
    found: list[tuple[float, float]] = []
    at = 0.0
    start: float | None = None
    for stretch in stretches:
        begin, at = at, at + stretch[0]
        on = _note_of(stretch) == note
        if on and start is None:
            start = begin
        elif not on and start is not None:
            found.append((start, begin))
            start = None
    if start is not None:
        found.append((start, at))
    return [
        {"from_m": round(a), "to_m": round(min(b, end_m))} for a, b in found if a < end_m and b > a
    ]


def _height_between(
    samples: list[tuple[float, float | None]],
    grade_at: list[float | None],
    sample_m: list[float],
    x: float,
) -> tuple[float | None, float | None]:
    """The height and grade a riders sample at `x` is drawn with: a sample's own where
    one is there, else the line between its two neighbours (the chart draws that line
    anyway) with the nearer one's grade; None across a gap."""
    j = bisect.bisect_right(sample_m, x)
    if j > 0 and sample_m[j - 1] == x:
        return samples[j - 1][1], grade_at[j - 1]
    if j == 0 or j >= len(samples):
        return None, None
    (m0, h0), (m1, h1) = samples[j - 1], samples[j]
    if h0 is None or h1 is None or m1 <= m0:
        return None, None
    t = (x - m0) / (m1 - m0)
    return h0 + t * (h1 - h0), grade_at[j - 1] if t < 0.5 else grade_at[j]


def _flow_samples(
    samples: list[tuple[float, float | None]],
    grade_at: list[float | None],
    legs: list,
    stretches: list[tuple],
    interval_m: float,
) -> tuple[list[tuple[float, float | None]], list[float | None], list[int | None], list[bool]]:
    """The positions a Mass Ride's riders are read at (correctness re-review R1): the
    elevation samples; one every `interval_m` along a leg the router gave no heights for
    (a None height: the line stays broken, but the riders figure is drawn); and a pair at
    each place the width or the note changes, the end of one stretch and the start of the
    next at one distance, so a stretch shorter than the sample spacing (a one-block
    bottleneck, a crossing-length Avoid) is never stepped over and the riders line steps
    where the width does. The climbs are found on the elevation samples alone, before
    this.

    (samples, grades, the stretch each is on, and whether it is on the elevation
    grid: the typical figure is read from those only, so a boundary pair does not weigh
    in it twice)."""
    sample_m = [m for m, _h in samples]
    end_m = sample_m[-1]
    rows: list[tuple[float, int | None, float | None, float | None, bool]] = [
        (m, None, h, g, True) for (m, h), g in zip(samples, grade_at, strict=True)
    ]
    for leg in legs:
        if leg.heights:
            continue
        k = 1
        while k * interval_m < leg.length_m:
            rows.append((leg.start_m + k * interval_m, None, None, None, True))
            k += 1
    at = 0.0
    previous = None
    for i, stretch in enumerate(stretches):
        begin, at = at, at + stretch[0]
        key = (stretch[1], _note_of(stretch))
        if previous is not None and key != previous and 0.0 < begin < end_m:
            height, grade = _height_between(samples, grade_at, sample_m, begin)
            rows.append((begin, i - 1, height, grade, False))
            rows.append((begin, i, height, grade, False))
        previous = key
    found = flow.stretch_index([row[0] for row in rows], stretches)
    rows = [
        (m, index if index is not None else found[k], h, g, regular)
        for k, (m, index, h, g, regular) in enumerate(rows)
    ]
    rows.sort(key=lambda row: (row[0], -1 if row[1] is None else row[1]))
    return (
        [(m, h) for m, _i, h, _g, _r in rows],
        [g for _m, _i, _h, g, _r in rows],
        [i for _m, i, _h, _g, _r in rows],
        [r for _m, _i, _h, _g, r in rows],
    )


def _crossing_out(major) -> dict:
    return {
        "m": round(major.m),
        "street": describe.street_name_of(major),
        "severity": major.severity,
        "control": major.control.value,
        "lanes": major.lanes,
        "crossed_tier": major.crossed_tier,
        "crossed_half": getattr(major, "crossed_half", False),
        "kind": getattr(major, "kind", intersections.MAJOR_FLAGGED),
        "corkers_needed": major.corkers_needed,
        "oneway": getattr(major, "oneway", None),
        "divided": getattr(major, "divided", False),
        "approach_lanes": getattr(major, "approach_lanes", None),
    }


def route_profile(
    legs: list,
    spans: list[dict],
    flow_stretches: list[tuple] | Callable[[], list[tuple]] | None = None,
    majors: list | None = None,
    majors_complete: bool = True,
    calm_pricing: calm.Pricing | Callable[[], calm.Pricing] | None = None,
    events: list | None = None,
    calm_pieces: list[calm.Costed] | None = None,
) -> dict | None:
    """The route's elevation profile for the chart (OWNER-DECISIONS 322, 323), from the
    router's per-leg samples (`ELEVATION_INTERVAL_M`): where each sample is along the
    route, its height, the grade there (`routemaker.profile`), and the sustained climbs.

    On a Mass Ride (`flow_stretches`: (metres, width, note) along the route,
    `_flow_stretches`) it also has the grade-adjusted riders a minute at each sample
    (OWNER-DECISIONS 328, `routemaker.flow`), the narrowest point, the capacity each climb
    costs, where the route is marked Avoid (325) or was not traced, and the major junctions
    (`majors`, OWNER-DECISIONS 333, 396). `majors` None is "not checked" (the junctions
    were not read: over budget, or the reads failed), sent as `crossings: null`, never as
    an empty list, which says there are none. `majors_complete` False is a list of the
    flagged junctions only (finding the busy-road ones failed: `junctions.with_majors`),
    sent with `crossings_complete: false` so the chart says it may be incomplete
    (correctness re-review R3). `flow_stretches` may be given as a function that makes
    them, so a failure there costs only the chart (operations re-review B).

    The Avoid and untraced ranges are the stretches' own (`_stretch_ranges`), and on a
    Mass Ride the riders are read at the stretch boundaries and along legs without
    heights too (`_flow_samples`).

    Off a Mass Ride (`calm_pricing` given) it also has the rolling stress score
    (`routemaker.calm`, OWNER-DECISIONS 460.12, 461d, 461e): calm miles per mile over the
    mile around each sample, from the sections (`spans`) and the junction `events` (None:
    not read, so not counted, and the answer says so); the highest window's sample is kept
    when a long route is thinned. `calm_pricing` may be a function that makes it. Each road
    is priced by its own routing cost from `calm_pieces`, the traced pieces with their
    edges' attributes (`calm.Costed`); without them each section takes its tier's figure,
    an estimate, and the answer says so. A failure there costs only the score, sent as
    `calm: null`.

    The climbs (`climbs.runs`) are found once, and every figure is worked out on every
    sample; a long route's arrays are then thinned to about `profile.MAX_SAMPLES`
    (`profile.thin`). None where no leg had any elevation: the route is answered all the
    same."""
    try:
        if callable(flow_stretches):
            flow_stretches = flow_stretches()
        chart_legs = []
        offset = 0.0
        for leg in legs:
            length = float((leg.get("summary") or {}).get("length", 0.0)) * 1000.0
            chart_legs.append(profile_rules.Leg(offset, length, leg.get("elevation") or []))
            offset += length
        samples = profile_rules.sample_positions(chart_legs, ELEVATION_INTERVAL_M)
        if not any(height is not None for _m, height in samples):
            return None
        sample_m = [m for m, _h in samples]
        grade_at = profile_rules.grades(samples)
        runs = climbs.runs(samples)
        found = profile_rules.climb_list(samples, grade_at, spans, runs)
        riders = level = None
        regular: list[bool] = [True] * len(samples)
        if flow_stretches is not None:
            samples, grade_at, where, regular = _flow_samples(
                samples, grade_at, chart_legs, flow_stretches, ELEVATION_INTERVAL_M
            )
            sample_m = [m for m, _h in samples]
            pairs = [(stretch[0], stretch[1]) for stretch in flow_stretches]
            riders, level = flow.per_sample(samples, grade_at, pairs, runs, where)
        rows = []
        for climb in found:
            row = {
                "from_m": round(climb.from_m),
                "to_m": round(climb.to_m),
                "gain_m": round(climb.gain_m, 1),
                "avg_grade_pct": round(climb.avg_grade * 100, 1),
                "max_grade_pct": round(climb.max_grade * 100, 1),
                "tier": climb.tier,
                "capacity_drop_pct": None,
                "min_riders_per_min": None,
            }
            if riders is not None and level is not None:
                on = [
                    (riders[i], level[i])
                    for i in profile_rules.inside(sample_m, climb.from_m, climb.to_m)
                    if riders[i] is not None and level[i]
                ]
                if on:
                    row["capacity_drop_pct"] = round(max(100 * (1 - r / v) for r, v in on))
                    row["min_riders_per_min"] = round(min(r for r, _v in on))
            rows.append(row)
        heights = [h for _m, h in samples]
        keep = profile_rules.thin(heights, grade_at, riders)
        pricing = None
        if calm_pricing is not None:
            try:
                pricing = calm_pricing() if callable(calm_pricing) else calm_pricing
                peak = calm.peak_index(spans, events, pricing, sample_m, pieces=calm_pieces)
                if peak is not None and peak not in keep:
                    keep = sorted([*keep, peak])
            except Exception:  # noqa: BLE001 - the chart is drawn without the score
                logger.warning("the rolling stress score could not be built", exc_info=True)
                pricing = None
        body: dict = {
            "interval_m": ELEVATION_INTERVAL_M,
            "m": [round(sample_m[i]) for i in keep],
            "elevation_m": [_round_or_none(heights[i]) for i in keep],
            "grade_pct": [
                _round_or_none(None if grade_at[i] is None else grade_at[i] * 100) for i in keep
            ],
            "climbs": rows,
            "riders_per_min": None,
            "level_riders_per_min": None,
            "flow": None,
            "crossings": None,
            "avoid": None,
            "unchecked": None,
            "outside_dc": None,
            "crossings_complete": None,
            "calm": None,
        }
        if pricing is not None:
            try:
                body["calm"] = calm.score(
                    spans, events, pricing, [sample_m[i] for i in keep], pieces=calm_pieces
                )
            except Exception:  # noqa: BLE001 - the chart is drawn without the score
                logger.warning("the rolling stress score could not be built", exc_info=True)
        if riders is not None:
            body["riders_per_min"] = [_int_or_none(riders[i]) for i in keep]
            # The group's length at a ride size is read from these (PLAN items 128, 139).
            body["level_riders_per_min"] = [
                _int_or_none(level[i]) if level is not None else None for i in keep
            ]
            known = [(round(r), m) for m, r in zip(sample_m, riders, strict=True) if r is not None]
            narrow = min(known, default=None)
            typical = sorted(
                round(r) for r, on in zip(riders, regular, strict=True) if r is not None and on
            )
            body["flow"] = {
                "narrowest_riders_per_min": narrow[0] if narrow else None,
                "narrowest_m": round(narrow[1]) if narrow else None,
                "typical_riders_per_min": typical[len(typical) // 2] if typical else None,
                "cruise_pace_ms": round(flow.CRUISE_PACE_MS, 4),
                "default_level_riders_per_min": round(
                    flow.level_riders_per_min(flow.GROUP_DEFAULT_WIDTH_M), 2
                ),
            }
            end_m = sample_m[-1]
            body["avoid"] = _stretch_ranges(flow_stretches, STRETCH_AVOID, end_m)
            body["unchecked"] = _stretch_ranges(flow_stretches, STRETCH_UNTRACED, end_m)
            # 427: the parts of a Mass Ride outside DC, said in words, with no figure.
            body["outside_dc"] = _stretch_ranges(flow_stretches, STRETCH_OUTSIDE_DC, end_m)
            body["crossings"] = None if majors is None else [_crossing_out(x) for x in majors]
            body["crossings_complete"] = None if majors is None else bool(majors_complete)
        return body
    except Exception:  # noqa: BLE001 - a route is answered without its profile
        logger.warning("the route profile could not be built", exc_info=True)
        return None


# Valhalla's maneuver types for arriving with the destination on the right or the left
# (`DirectionsLeg_Maneuver_Type`: kDestinationRight 5, kDestinationLeft 6; kDestination 4
# says no side).
_DESTINATION_SIDES = {5: "right", 6: "left"}


def arrival_side_of(trip: dict) -> str | None:
    """Which side of the street the destination is on (v0.7.0 "Go riding fixes" item 5):
    the last leg's destination maneuver, else the destination location's `side_of_street`
    as the router stated it. None where it says neither (a route made of pieces, an older
    router, a destination on the line itself)."""
    try:
        legs = trip.get("legs") or []
        maneuvers = (legs[-1].get("maneuvers") or []) if legs else []
        if maneuvers:
            side = _DESTINATION_SIDES.get(maneuvers[-1].get("type"))
            if side:
                return side
        locations = trip.get("locations") or []
        side = (locations[-1] or {}).get("side_of_street") if locations else None
        return side if side in ("left", "right") else None
    except (AttributeError, IndexError, TypeError):
        return None


def leg_arrival_side(leg: dict) -> str | None:
    """Which side of the street a leg's end is on, from its own destination maneuver
    (round-2 audit D17: every rider point is a break, so every leg ends with one); None
    where the router says no side (a stop on the line itself, a drawn leg, a leg without
    maneuvers)."""
    try:
        maneuvers = leg.get("maneuvers") or []
        return _DESTINATION_SIDES.get(maneuvers[-1].get("type")) if maneuvers else None
    except (AttributeError, IndexError, TypeError):
        return None


# A trail relation names an unnamed way only where its named run is longer than this
# (a quarter mile).
RELATION_NAME_MIN_RUN_M = 1609.344 / 4


def sidepath_names_of(pieces: list[Piece]) -> dict[int, str]:
    """The names of the route's ways that have no name of their own, by way id: the
    name of the trail's route relation the way is in (`segment.trail_name`,
    `pipeline.trail_routes.way_name`), as a `describe.RelationName`, so a change of
    trail on a way named only by its relation is in the description (the owner,
    2026-10-16); else its street-side name (`segment.sidepath_name`,
    `routemaker.facility.side_street_names`). The trail's name comes first, as the map
    labels the way: an unnamed stretch of the Metropolitan Branch Trail beside Blair
    Road was "Blair Road Northwest bike lane", and the ride said "Continue onto
    Metropolitan Branch Trail" where it went on as the trail it already was (the
    owner, 2026-10-27: "why continue"). A relation name is taken only for a named run
    (`trail_run_m`) longer than RELATION_NAME_MIN_RUN_M and never a national or
    international route's (`describe.NATIONAL_ROUTE_NAME`): the table keeps no network
    per way, and an East Coast Greenway connector is not "onto East Coast Greenway";
    nor one that is only a route number ("MDBR 190", Maryland's bike route on River Road:
    `describe.ROUTE_NUMBER`); such a way keeps its street-side name. Empty where the live
    table has neither column yet (a table built before it) or the query fails: those
    ways are then just "path"."""
    ids = sorted({p.way_id for p in pieces if not p.names and p.way_id})
    if not ids:
        return {}
    try:
        schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
        side = segment_info.has_columns(schema, SIDEPATH_NAME_COLUMN)
        trail = segment_info.has_columns(schema, TRAIL_NAME_COLUMN, TRAIL_RUN_COLUMN)
        if not side and not trail:
            return {}
        # On a road the column names the side path it asks riders to use (review RL-1), never the
        # road itself: only a trail-class way's side-path name describes the way.
        side_sql = f"max({SIDEPATH_NAME_COLUMN}) FILTER (WHERE is_trail_class)" if side else "NULL"
        trail_sql = (
            f"max({TRAIL_NAME_COLUMN}) FILTER (WHERE {TRAIL_RUN_COLUMN} > %s)" if trail else "NULL"
        )
        with plan_cursor() as cursor:
            cursor.execute(
                f"SELECT osm_way_id, {side_sql}, {trail_sql} FROM {schema}.segment "
                "WHERE osm_way_id = ANY(%s) GROUP BY osm_way_id",
                [RELATION_NAME_MIN_RUN_M, ids] if trail else [ids],
            )
            names: dict[int, str] = {}
            for way, side_name, trail_name in cursor.fetchall():
                own = describe.without_route(str(trail_name or ""))
                if (
                    own
                    and not describe.NATIONAL_ROUTE_NAME.search(own)
                    and not describe.ROUTE_NUMBER.match(own)
                ):
                    names[int(way)] = describe.RelationName(own)
                elif side_name:
                    names[int(way)] = str(side_name)
            return names
    except Exception:  # noqa: BLE001 - the description says "path" without them
        logger.warning("the street-side names of unnamed ways could not be read", exc_info=True)
        _skipped_for_time()
        return {}


def way_blazes_of(pieces: list[Piece]) -> dict[int, str]:
    """The blaze color of each of the route's ways that has one (`segment.trail_blaze`,
    `core.trail_blazes`), by way id; a way whose segments record two, none. Empty where the
    live table has no such column yet (a table built before it) or the query fails: the
    directions then show no blaze."""
    ids = sorted({p.way_id for p in pieces if p.way_id})
    if not ids:
        return {}
    try:
        schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
        if not segment_info.has_columns(schema, TRAIL_BLAZE_COLUMN):
            return {}
        with plan_cursor() as cursor:
            cursor.execute(
                f"SELECT osm_way_id, min({TRAIL_BLAZE_COLUMN}), "
                f"count(DISTINCT {TRAIL_BLAZE_COLUMN}) FROM {schema}.segment "
                f"WHERE osm_way_id = ANY(%s) AND {TRAIL_BLAZE_COLUMN} IS NOT NULL "
                "GROUP BY osm_way_id",
                [ids],
            )
            return {int(way): str(blaze) for way, blaze, count in cursor.fetchall() if count == 1}
    except Exception:  # noqa: BLE001 - the directions show no blaze without them
        logger.warning("the trails' blaze colors could not be read", exc_info=True)
        _skipped_for_time()
        return {}


def _way_names_of(pieces: list[Piece]) -> dict[int, str]:
    """The names the description gives the route's unnamed ways: the rebuild's street-side
    and trail names (`sidepath_names_of`), then, for an unnamed service road, path or
    sidewalk still without one, the major road it runs beside (`beside_roads.names_of`)."""
    names = sidepath_names_of(pieces)
    try:
        names.update(beside_roads.names_of(pieces, names))
    except Exception:  # noqa: BLE001 - the ways are then just "service road" or "path"
        logger.warning("the roads beside the route's unnamed ways could not be read", exc_info=True)
    return names


def crossed_roads_of(pieces: list[Piece]) -> dict[int, str]:
    """The road each of the route's crosswalks crosses (`beside_roads.crossed_names`)."""
    try:
        return beside_roads.crossed_names(pieces)
    except Exception:  # noqa: BLE001 - the crossing is then "the road"
        logger.warning("the roads the route's crosswalks cross could not be read", exc_info=True)
        return {}


def unnamed_blazed_names(pieces: list[Piece], blazes: dict[int, str], names) -> dict[int, str]:
    """The name shown ("Unnamed Trail"; `routemaker.unnamed`, Stephen, 2026-12-22), with its blaze,
    for each of the route's blazed ways (`way_blazes_of`) with no name of its own, none in `names`
    and none stored. Empty where there is none or the query fails: the ways are then "path"."""
    ids = sorted({p.way_id for p in pieces if not p.names and p.way_id in blazes} - set(names))
    if not ids:
        return {}
    columns = ("is_trail_class", "mtb_only", "is_unpaved", "facility", "stress_rule")
    try:
        schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
        with plan_cursor() as cursor:
            cursor.execute(
                f"SELECT DISTINCT ON (osm_way_id) osm_way_id, {', '.join(columns)} "
                f"FROM {schema}.segment WHERE osm_way_id = ANY(%s) "
                f"AND {TRAIL_NAME_COLUMN} IS NULL AND {MTB_NAME_COLUMN} IS NULL "
                "ORDER BY osm_way_id, ordinal",
                [ids],
            )
            return {
                int(way): unnamed.UnnamedName(
                    unnamed.unnamed_name(
                        {**dict(zip(columns, row, strict=True)), "trail_blaze": blazes[way]}
                    ),
                    blazes[way],
                )
                for way, *row in cursor.fetchall()
            }
    except Exception:  # noqa: BLE001 - the description says "path" without them
        logger.warning("the unnamed blazed ways could not be read", exc_info=True)
        _skipped_for_time()
        return {}


def _piece_names(piece: Piece, side_names: dict[int, str]) -> tuple[str, ...]:
    """A piece's names for the description: its own, else its way's in `side_names`; a
    road-beside name (`describe.BesideName`) in place of its own too."""
    side = side_names.get(piece.way_id)
    if side is not None and (not piece.names or isinstance(side, describe.BesideName)):
        return (side,)
    return piece.names


def describe_route(
    leg_runs: list,
    pieces: list[Piece],
    classes: list,
    events: list | None,
    summary: dict,
    walks: list[tuple[float, float]] | None = None,
    side_names: dict[int, str] | None = None,
    through: tuple[int, ...] = (),
    crossed: dict[int, str] | None = None,
) -> tuple[list[dict], list[dict]] | None:
    """The route as words, in full and as an overview (`routemaker.describe`,
    OWNER-DECISIONS 220 and 226): built
    from the pieces and junction events the plan already has, with no router
    call. `side_names` (`sidepath_names_of`) names a piece of a way with no name of
    its own after the street it runs alongside ("9th Street Northwest protected bike
    lane"), or after its trail's route relation (a `describe.RelationName`): a stretch
    named only so is flagged `relation_name`. `through` are the leg boundaries that are
    via points, by the number of the leg each begins (`via_boundaries`): the description
    reads a turn there as anywhere else and numbers the stops among themselves (round-3
    audit D29). `crossed` is the road each crosswalk piece crosses, by the piece's index
    (`crossed_roads_of`). None where it could not be built: the route is answered all the same."""
    side_names = side_names or {}
    try:
        # A relation's name that no way of the route carries itself: only that is "by relation".
        own = {n.lower() for piece in pieces for n in piece.names}
        by_relation = frozenset(
            n.lower()
            for n in side_names.values()
            if isinstance(n, describe.RelationName) and n.lower() not in own
        )
        legs: list = []
        for run in leg_runs:
            if isinstance(run, tuple):
                legs.append(
                    [
                        describe.Atom(
                            pieces[i].metres,
                            classes[i][0],
                            classes[i][1],
                            _piece_names(pieces[i], side_names),
                            pieces[i].use,
                            pieces[i].heading_in,
                            pieces[i].heading_out,
                            getattr(classes[i], "unpaved", None),
                            bool(pieces[i].road and pieces[i].road.roundabout),
                            pieces[i].fork,
                            pieces[i].others,
                            pieces[i].prior,
                            bearing=pieces[i].bearing,
                            turn=pieces[i].turn,
                            choice=bool(pieces[i].choice),
                            oneway=getattr(classes[i], "oneway", None),
                            retrace=bool(getattr(pieces[i], "retrace", False)),
                            bridge=bool(getattr(pieces[i], "bridge", False)),
                            crossed=(crossed or {}).get(i),
                        )
                        for i in range(run[0], run[1])
                    ]
                )
            else:
                legs.append(run)
        length = float(summary.get("length", 0.0)) * 1000.0
        return describe.describe_both(
            legs, events, length or None, walks, by_relation, through=through
        )
    except Exception:  # noqa: BLE001 - a route is answered without its description
        logger.warning("the route description could not be built", exc_info=True)
        return None


def _intersection_rows(events: list) -> list[dict]:
    """The flagged junctions of a route, as the contract has them (OWNER-DECISIONS
    172): where, orange or red, why, and the crossed road's tier. A
    neighbourhood stop sign is never flagged."""
    return [
        {
            "m": round(event.m),
            "lon": round(event.lon, 6),
            "lat": round(event.lat, 6),
            "severity": event.severity,
            "reason": event.reason,
            "crossed_tier": event.crossed_tier,
            "crossed_half": getattr(event, "crossed_half", False),
            "movement": event.movement.value,
            "control": event.control.value,
            "kind": event.kind,
            "cost_ft": round(event.cost_ft),
            "calm_mi": round(intersections.calm_miles(event.cost_ft), 2),
            "calm_km": round(
                intersections.calm_miles(event.cost_ft) * intersections.KM_PER_MILE, 2
            ),
            "group": event.group,
            "time_band": event.time_band,
            "rated": _rated_out(event),
        }
        for event in events
        if event.flagged
    ]


def _rated_out(event) -> dict | None:
    """The raters' reading of a flagged junction whose cost a rating set, or our trained
    model's (`estimated`): the movement the route makes there and, for each movement that can
    be made, its level and seconds."""
    rater = getattr(event, "rater", None)
    move = getattr(event, "rater_move", None)
    level = event.rater_level
    if rater is None or move is None or level is None:
        return None
    return {
        "move": move,
        "level": level,
        "estimated": rater.by_model,
        "moves": [
            {"move": name, "level": level, "wait_s": None if wait is None else round(wait)}
            for name, level, wait in zip(
                intersections.RATER_MOVES, rater.stress, rater.delay_s, strict=True
            )
            if level is not None
        ],
    }


def _junction_debug_rows(events: list) -> list[dict]:
    """EVERY junction event of a route, flagged or not, with its cost (OWNER-DECISIONS
    468: "an API debug field listing every junction"). Off unless the request sets
    `debug_junctions`. Only route-derived facts: no account, no request detail."""
    return [
        {
            "m": round(event.m),
            "lon": round(event.lon, 6),
            "lat": round(event.lat, 6),
            "kind": event.kind,
            "movement": event.movement.value,
            "control": event.control.value,
            "crossed_tier": event.crossed_tier,
            "crossed_half": getattr(event, "crossed_half", False),
            "cost_ft": round(event.cost_ft),
            "calm_mi": round(intersections.calm_miles(event.cost_ft), 3),
            "calm_km": round(
                intersections.calm_miles(event.cost_ft) * intersections.KM_PER_MILE, 3
            ),
            "text": intersections.calm_text(event.cost_ft),
            "severity": event.severity,
            "flagged": event.flagged,
            "time_factor": event.time_factor,
            "assumed_speed": event.assumed_speed,
            "reason": event.reason,
        }
        for event in events
    ]


def _intersection_groups(events: list) -> list[dict]:
    """A Mass Ride's groups of signalized crossings (OWNER-DECISIONS 233 and 234),
    for the junction list: where each runs, how many, the first streets, how many
    are LTS 4, its worst severity, and its sentence. `members` are positions in
    the `intersections` list, which holds every crossing as before."""
    flagged = [event for event in events if event.flagged]
    rows = []
    for group in intersections.crossing_groups(flagged):
        streets = describe.group_streets(group)
        rows.append(
            {
                "group": group.number,
                "from_m": round(group.from_m),
                "to_m": round(group.to_m),
                "count": group.count,
                "lts4": group.lts4,
                "streets": streets[: describe.MAX_NAMED_STREETS],
                "more": max(len(streets) - describe.MAX_NAMED_STREETS, 0),
                "severity": group.severity,
                "members": [i for i, event in enumerate(flagged) if event.group == group.number],
                "text": describe.group_words(group, group.from_m, group.to_m),
            }
        )
    return rows


# The least time the direct route's probe is started with; and the busy-road
# comparison, which traces it as well, wants this much more.
DETOUR_PROBE_MIN_S = 4
DETOUR_AVOIDED_MIN_S = 7
# The least time left for the probe to be asked early, beside the search (`_ask_direct_early`,
# audit S23): the busy-road comparison's and the calm search's trace reserve on top, so a
# plan short of time never gives a router slot to it that the search needs.
EARLY_DIRECT_MIN_S = DETOUR_AVOIDED_MIN_S + 6


def _direct_request(
    request: dict, preset_name: str, dials: tuple
) -> tuple[dict, dict, tuple[str, str]]:
    """The detour check's ask for the most direct legal route (`_detour`): its costing, the
    request, and the key it is remembered by in a plan's traces (OWNER-DECISIONS 265).
    `dials`: (the traffic slider, assist, avoid gravel, "Fewer turns", "All paved"). The
    direct route is the ride's own with the traffic and hills sliders at 0: "All paved" and
    "Fewer turns" kept, so it is one the rider's choices allow (review 2026-12-02, R7: it ran
    on gravel the rider had ruled out)."""
    _stress_dial, assist, _avoid_gravel, fewer_turns, paved = dials
    direct_costing = _same_pace(
        presets.with_rider_choices(
            presets.costing(preset_name, 0, 0, assist=assist), fewer_turns, paved
        ),
        request,
    )
    direct_request = {
        key: value
        for key, value in request.items()
        if key not in ("alternates", "exclude_locations")
    } | {"costing_options": direct_costing}
    return (
        direct_costing,
        direct_request,
        ("direct-route", json.dumps(direct_request, sort_keys=True)),
    )


def _beyond_allowance(route_m: float, straight_m: float) -> bool:
    """Whether a route of `route_m` is past the detour warning's allowance of the straight
    line, where the direct route is asked for (`_detour`)."""
    return straight_m > 0 and route_m > max(
        straight_m * detour_rules.SILENT_RATIO, straight_m + detour_rules.SILENT_EXTRA_M
    )


def _ask_direct_early(
    first_m: float,
    straight_m: float,
    request: dict,
    variant: str,
    preset_name: str,
    dials: tuple,
    deadline: Deadline,
    traces: dict,
) -> dict[tuple[str, str], Future]:
    """The detour check's direct route started on the pool now, beside the search, where
    its answer will almost surely be wanted (audit S23, round 1's S6 without the
    neighbours): above Default (where `_detour` asks for it), or past the direct guard's
    ceiling over the straight line (where the guard does), never on a Mass Ride, where
    the router's first route (`first_m`) is already past the allowance (a calmer route is
    longer still), with EARLY_DIRECT_MIN_S to spare, on the pool only. {its key: the
    future}, for `_detour` to read; empty where not asked."""
    if (
        preset_name == "mass-ride"
        or not parallel.enabled()
        or not _beyond_allowance(first_m, straight_m)
        # At or below Default only where the direct guard (`_direct_guard`) or `_detour` asks.
        or (
            dials[0] <= presets.STRESS_DEFAULT_AT
            and first_m <= presets.direct_ceiling_m(straight_m)
        )
        or deadline.at - clock() < EARLY_DIRECT_MIN_S
    ):
        return {}
    _costing, direct_request, direct_key = _direct_request(request, preset_name, dials)
    if direct_key in traces:
        return {}
    future = parallel.submit(
        _call,
        variant,
        "route",
        copy.deepcopy(direct_request),
        Deadline(deadline.at, min(deadline.per_call_s, ALTERNATES_TIMEOUT_S)),
    )
    return {direct_key: future}


def _direct_route(
    request: dict,
    variant: str,
    preset_name: str,
    dials: tuple,
    deadline: Deadline,
    traces: dict,
    early: dict | None = None,
) -> tuple[dict, dict, float]:
    """The most direct legal route (`_direct_request`): its costing, the trip and its metres
    ({} and 0 where it could not be had). Asked once for a plan and its candidate routes
    (OWNER-DECISIONS 265), remembered in `traces`; `early`: the ask already started
    (`_ask_direct_early`), read where its key is this request's."""
    direct_costing, direct_request, direct_key = _direct_request(request, preset_name, dials)
    asked = (early or {}).pop(direct_key, None)
    if direct_key in traces:
        direct, direct_m = traces[direct_key]
        return direct_costing, direct, direct_m
    try:
        answer = (
            await_future(asked)
            if asked is not None and not asked.cancelled()
            else _call(
                variant,
                "route",
                direct_request,
                Deadline(deadline.at, min(deadline.per_call_s, ALTERNATES_TIMEOUT_S)),
            )
        )
        direct = answer.get("trip") or {}
        direct_m = float((direct.get("summary") or {}).get("length", 0.0)) * 1000.0
    except (DeadlineExceeded, RouterUnavailable, RouterRefused):
        direct, direct_m = {}, 0.0
    traces[direct_key] = (direct, direct_m)
    return direct_costing, direct, direct_m


def _novice_middle_route(
    request: dict,
    variant: str,
    preset_name: str,
    ride: tuple[int, int, bool],
    rider: tuple[bool, bool],
    within_m: float,
    late: Deadline,
    said: dict | None = None,
) -> tuple[dict, int] | None:
    """A route between a plan's long calm route and the most direct one, for Novice and
    Nervous (`novice_walks.direct_instead`; round 9, the r8 panel of 2026-12-11, Novice 3):
    the calmest route the ride's own costing gives at a busier slider position that is no
    longer than `within_m` (the detour warning's line, 1.5 times the direct route), and the
    position it was found at; None where there is none or no time. `ride`: the plan's slider
    position, its hills dial and assist; `rider`: "Fewer turns" and "All paved".

    The positions are the direct guard's ladder (`_fit_target`: FIT_STRESS_LADDER below the
    ride's own, its last, 0, left out as the direct route's own; then FIT_BISECT_STEPS middles
    between the calmest that fits and the one before).

    Planning time (round 10; the r9 panel of 2026-12-11, Novice 1: Bowie to Jug Bay went
    from 23.8 to 27.6 s, five routes of a 31 mi trip asked one after another): the rungs
    after the first are asked ahead on the pool (`core.parallel`, each under its own
    recorder, as `_fit_target`'s lookahead), while the first is asked on the plan's own
    thread; they are read in the ladder's order and the first that fits is taken, as
    before, so the same route is found. A rung past the one taken is never read or waited
    for (at most one plain /route more than before, none where the pool is off, where the
    rungs are asked one after another as before). The middles are still asked one after
    another, each needing the answer before.

    Bounded: five router calls at most, each inside the late deadline (`late`), none started
    with less than DETOUR_PROBE_MIN_S left before it, and none started more than the Novice
    round's own budget (`novice_walks.BUDGET_S`, 3 s; our default, unmeasured) after the
    first: a long trip's ladder ends with the calmest route found by then, or none, and the
    plan's route stays. A ladder cut either way is a check left out for time: the plan is
    not kept in the answer cache (`_skipped_for_time`).
    Written apart from `_fit_target`, whose own time rule (FIT_MIN_S, a whole plan's rung)
    is a first route's, not a late reading's.

    `said` (round 10: rounds 8 and 9 had readings that came back with nothing and no word
    why) is filled for the answer (`novice_round.direct.middle`): `asked`, the positions the
    router was asked at, `within_m`, and `why` where no route is given: `time` (the ladder
    was cut for the time left before a rung fit), `no_answer` (the router gave no rung's
    route in time), `none_fits` (every route asked is longer than `within_m`) or `no_rung`
    (the ride's own position is at or below the ladder's busiest rung); None where one is."""
    stress_dial, hills_dial, assist = ride
    stop = clock() + novice_walks.BUDGET_S
    said = {} if said is None else said
    said.update(asked=[], within_m=round(within_m), why=None)

    def route_at(position: int):
        """The route at a position: the trip, None where there is none, False for no time."""
        options = _same_pace(
            presets.with_rider_choices(
                presets.costing(preset_name, position, hills_dial, assist=assist), *rider
            ),
            request,
        )
        asked = {k: v for k, v in request.items() if k != "alternates"} | {
            "costing_options": options
        }
        try:
            answer = _call(
                variant,
                "route",
                asked,
                Deadline(late.at, min(late.per_call_s, ALTERNATES_TIMEOUT_S)),
            )
        except RouterRefused:
            return None
        except (DeadlineExceeded, RouterUnavailable):
            return False
        found = answer.get("trip") or {}
        return found if found.get("legs") else None

    def in_time() -> bool:
        """Whether another position may be asked: not past the round's own budget nor too
        near the late deadline."""
        return clock() < stop and late.at - clock() >= DETOUR_PROBE_MIN_S

    def route_ahead(position: int):
        # Its own recorder, joined to the request's only where it is read: a rung never read
        # that failed does not stop the answer being cached (`_fit_target`'s `route_ahead`).
        recorder = timing.Timings()
        token = timing.start(recorder)
        try:
            return route_at(position), recorder, None
        except Exception as error:  # noqa: BLE001 - raised where it is read
            return None, recorder, error
        finally:
            timing.stop(token)

    def ask(position: int, future=None):
        """The route at a position as `route_at` gives it, read from `future` where it was
        asked ahead; False, unasked, where `in_time` says no."""
        if future is None:
            if not in_time():
                # Left out for time, so not kept in the answer cache (`route_cache.keepable`),
                # as a walk past `novice_walks.BUDGET_S` is not. A slower router must not fix
                # a day's answer.
                _skipped_for_time()
                return False
            said["asked"].append(position)
            return route_at(position)
        got, recorder, error = await_future(future)
        timing.join(recorder)
        if error is not None:
            raise error
        return got

    def fits(found) -> bool:
        return bool(found) and _trip_length_m(found) <= within_m

    over = min(stress_dial, presets.STRESS_TODAYS_TOP)
    best: tuple[dict, int] | None = None
    rungs = [rung for rung in FIT_STRESS_LADDER if 0 < rung < stress_dial]
    ahead: dict[int, Future] = {}
    if len(rungs) > 1 and parallel.enabled() and in_time():
        for rung in rungs[1:]:
            said["asked"].append(rung)
            ahead[rung] = parallel.submit(route_ahead, rung)
    why = "no_rung"
    try:
        for rung in rungs:
            got = ask(rung, ahead.pop(rung, None))
            if got is False:
                # No rung past it, as when asked one after another.
                why = "no_answer" if rung in said["asked"] else "time"
                break
            if fits(got):
                best = (got, rung)
                break
            # Longer than the line, or no route at that position.
            why = "none_fits" if got or why == "none_fits" else "no_answer"
            over = rung
    finally:
        for future in ahead.values():
            future.cancel()
    if best is None:
        said["why"] = why
        return None
    for _step in range(FIT_BISECT_STEPS):
        middle = (over + best[1]) // 2
        if middle in (over, best[1]):
            break
        got = ask(middle)
        if got is False:
            break
        if fits(got):
            best = (got, middle)
        else:
            over = middle
    return best


def _detour(
    route_m: float,
    straight_m: float,
    request: dict,
    variant: str,
    preset_name: str,
    dials: tuple,
    busy_m: float,
    when: str,
    deadline: Deadline,
    traces: dict,
    early: dict | None = None,
) -> dict | None:
    """How much longer the route is than the most direct legal one, for the
    answer's warning (OWNER-DECISIONS 164; `routemaker.detour`).

    Nothing to say, and no second route asked for, while the route is within
    the allowance of the straight line, which the direct route can only exceed.
    Otherwise the router is asked for the most direct route (the traffic
    tolerant end, the hills detent); where it cannot be had in time, or on a
    Mass Ride, which is the direct route by design, the straight line is the
    reference and only a route twice as long says so. `early`: the direct route
    already asked for (`_ask_direct_early`), by its key, read where the key is this
    request's; a fresh ask where it is not."""
    if not _beyond_allowance(route_m, straight_m):
        return None
    stress_dial = dials[0]
    # At or below Default the rider asked for no calm detour, and a route within
    # NOTE_MAX_RATIO (1.5 times) of the straight line cannot be more than that of the
    # direct one, which only exceeds it: a note at most. So the second route is asked for
    # from just above Default, or, at any position, where the route is past 1.5 times the
    # straight line, where a warning is possible (the r5 panel, Cargo 3: carrying cargo at
    # 70, 1.99 times the straight line said nothing, the same route 1.57 times the direct
    # one, a warning; it was asked only from twice the straight line).
    asked_for_calm = stress_dial > presets.STRESS_DEFAULT_AT or route_m > (
        detour_rules.NOTE_MAX_RATIO * straight_m
    )
    probe = preset_name != "mass-ride" and asked_for_calm
    if probe and deadline.at - clock() < DETOUR_PROBE_MIN_S:
        _skipped_for_time()
        probe = False
    if probe:
        direct_costing, direct, direct_m = _direct_route(
            request, variant, preset_name, dials, deadline, traces, early
        )
        if direct_m > 0:
            avoided = None
            level = detour_rules.level(route_m, direct_m)
            if level is not None and deadline.at - clock() >= DETOUR_AVOIDED_MIN_S:
                try:
                    prefetch_traces(variant, direct_costing, [direct], deadline, traces)
                    pieces: list[Piece] = []
                    for leg in direct.get("legs") or []:
                        trace = _trace(
                            variant, direct_costing, leg.get("shape", ""), deadline, traces
                        )
                        if trace is None:
                            raise RouterUnavailable("no trace")
                        pieces.extend(trace_reading(trace)[0])
                    direct_stress, _facility = breakdown(pieces, when)
                    avoided = direct_stress["3"] + direct_stress["4"] + direct_stress["5"] - busy_m
                except (DeadlineExceeded, RouterUnavailable):
                    avoided = None
            return detour_rules.describe(route_m, direct_m, detour_rules.DIRECT_ROUTE, avoided)
    return detour_rules.describe(route_m, straight_m, detour_rules.STRAIGHT_LINE)


def _joined_runs(runs: list, pieces: list) -> tuple[int, int] | float:
    """The runs of the legs a plan's leg was searched in, as one: a run of traced
    pieces where all of them are (their pieces are in order, end to start), else
    the plan leg's length in metres, untraced."""
    if all(isinstance(run, tuple) for run in runs):
        return (runs[0][0], runs[-1][1])
    return float(
        sum(
            sum(piece.metres for piece in pieces[run[0] : run[1]])
            if isinstance(run, tuple)
            else run
            for run in runs
        )
    )


# The least time left (seconds) for reading and describing one more candidate route
# (OWNER-DECISIONS 265): its junctions, and its description built from them.
ALTERNATE_MIN_S = 6


# The traffic positions a target distance that the router's own route is past is
# asked at, calmest first, until a route fits (`_fit_target`): Default's, a balanced
# one, and the most direct.
FIT_STRESS_LADDER = (presets.STRESS_DEFAULT_AT, 40, 0)
# The least time left for another rung (a whole-trip /route and no more).
FIT_MIN_S = 12


# After the ladder finds the calmest rung that fits, the stretch between it and the
# rung before (the one that did not) is bisected this many times for a calmer route
# that still fits: a target between two rungs' routes is common (Union Station to
# Baltimore Penn at 50 mi: the calm route is 58 mi, the direct one 40).
FIT_BISECT_STEPS = 3


def _trip_length_m(trip: dict) -> float:
    return float((trip.get("summary") or {}).get("length", 0.0)) * 1000.0


def _fit_target(
    trip: dict,
    request: dict,
    costing: dict,
    trace_costing: dict,
    target_m: float | None,
    preset_name: str,
    hills_dial: int,
    assist: bool,
    avoid_gravel: bool,
    variant: str,
    deadline: Deadline,
    rider: tuple[bool, bool] = (False, False),
    below: int | None = None,
    found: Callable[[tuple], None] | None = None,
    lookahead: bool = False,
) -> tuple[tuple | None, list[tuple], bool]:
    """The first route for a rider's target distance (OWNER-DECISIONS 256, 271): the
    router's own route if it is within it, else the calmest route the router gives
    that is, from its own costing at the traffic positions of FIT_STRESS_LADDER and
    then between the last two (FIT_BISECT_STEPS). Each route is a tuple of the trip,
    the request and costings to search with, and the traffic position it was found at
    (None: the ride's own). Returns the route that fits (None where none does) and
    every route found past the target, the router's own first (`_past_target`
    chooses among them: the target is soft), and whether the ladder was left unfinished
    for want of time (hunt 2, P2-2): then that none fits is not known, and the plan is
    not told "no route within your target". `below`: the slider's own position where the
    distance to fit is the direct guard's (`_direct_guard`), on any ride: only the rungs
    busier than it are asked.

    Round 4, 2026-12-10 (speed; the guard's ladder was five /route calls one after another
    on Laurel to College Park). The positions asked, their order and what is made of each
    answer are as before; two things run beside them on the pool (`core.parallel`):

    - `found`, where given, is told each route the caller will read whatever comes next
      (each one past the distance as it is found, and the one that fits at the end), so
      the direct guard starts its trace while the ladder goes on (`_plan`);
    - with `lookahead` (the direct guard's ladder only, never a rider's target, whose
      routes are long ones) the position asked next is started on the pool while the one
      being asked is asked on the plan's own thread (never queued behind the pool's longer
      tasks), for either answer (the next rung or middle if this one is past the distance,
      the first or next middle if it fits), so a ladder of five calls waits for about three.
      The one not needed is never read: at most one plain /route a step more than before,
      none where the pool is off, and none started with less than FIT_MIN_S left."""
    length = _trip_length_m(trip)
    own = (trip, request, costing, trace_costing, None)
    if target_m is None or length <= target_m:
        return own, [], False
    past = [own]
    # The positions asked for ahead on the pool (`ahead`), each read at most once (`ask`).
    asked_ahead: dict[int, Future] = {}

    def ahead(*positions: int | None) -> None:
        if not lookahead or not parallel.enabled():
            return
        for position in positions:
            if position is not None and position not in asked_ahead:
                asked_ahead[position] = parallel.submit(route_ahead, position)

    def route_ahead(position: int):
        # A call asked ahead keeps its own recorder, joined to the request's only where it
        # is read (`ask`): one never read that failed does not stop the answer being cached.
        recorder = timing.Timings()
        token = timing.start(recorder)
        try:
            return route_at(position), recorder, None
        except Exception as error:  # noqa: BLE001 - raised where it is read
            return None, recorder, error
        finally:
            timing.stop(token)

    def ask(position: int):
        future = asked_ahead.pop(position, None)
        if future is None:
            return route_at(position)
        got, recorder, error = await_future(future)
        timing.join(recorder)
        if error is not None:
            raise error
        return got

    def between(a: int, b: int) -> int | None:
        """The bisection's middle of two positions, None where there is none between."""
        middle = (a + b) // 2
        return None if middle in (a, b) else middle

    def done(fit: tuple | None, unfinished: bool) -> tuple:
        for future in asked_ahead.values():
            future.cancel()
        if fit is not None and found is not None:
            found(fit)
        return fit, past, unfinished

    def over_target(answer: tuple) -> None:
        past.append(answer)
        if found is not None:
            found(answer)

    def route_at(position: int):
        """The route at a traffic position: (length m, the tuple), or None where there
        is none or the router refused it, and False where there is no time.

        A refusal is the router's answer for that costing (a 442 at Default's with
        closures in the request, say), not the time running out: the next rung is still
        asked (hunt 2, P2-2; it stopped the whole ladder before)."""
        options = _same_pace(
            presets.with_rider_choices(
                presets.costing(preset_name, position, hills_dial, assist=assist), *rider
            ),
            request,
        )
        asked = {k: v for k, v in request.items() if k != "alternates"} | {
            "costing_options": options
        }
        try:
            answer = _call(
                variant, "route", asked, Deadline(deadline.at, min(deadline.per_call_s, 30))
            )
        except RouterRefused:
            return None
        except (DeadlineExceeded, RouterUnavailable):
            return False
        found = answer.get("trip") or {}
        if not found.get("legs"):
            return None
        return _trip_length_m(found), (found, asked, options, options, position)

    over = presets.STRESS_TODAYS_TOP  # the calmest position that is not the router's own
    ladder = FIT_STRESS_LADDER
    if below is not None:
        over = min(over, below)
        ladder = tuple(rung for rung in ladder if rung < below)
    for index, rung in enumerate(ladder):
        if deadline.at - clock() < FIT_MIN_S:
            # No router call failed, so without this the plan answered past its target
            # was kept in the answer cache for the day (hunt 2, P2-2).
            _skipped_for_time()
            return done(None, True)
        # With it, what is asked next: the next rung if it is past the distance (or
        # refused), the first middle if it fits.
        # The rung asked now is asked here (`ask`), not queued on the pool behind longer tasks.
        ahead(ladder[index + 1] if index + 1 < len(ladder) else None, between(over, rung))
        got = ask(rung)
        if got is False:
            # The failed call is counted by `_call`: not kept in the cache.
            return done(None, True)
        if got is None:
            continue
        found_m, answer = got
        if found_m > target_m:
            over = rung
            over_target(answer)
            continue
        # This rung fits: look between it and the one before for a calmer one that does.
        best, fits = answer, rung
        for step in range(FIT_BISECT_STEPS):
            middle = (over + fits) // 2
            if middle in (over, fits) or deadline.at - clock() < FIT_MIN_S:
                break
            if step + 1 < FIT_BISECT_STEPS:
                # The next middle: above this one if it fits, below it if not.
                ahead(between(over, middle), between(middle, fits))
            probe = ask(middle)
            if probe is False:
                break
            if probe is None:
                # Refused: no route there, so look between it and the one that fits, as
                # past the target. Left as it was, the same position was asked again
                # (review 2026-12-02, R10).
                over = middle
                continue
            probe_m, probe_answer = probe
            if probe_m <= target_m:
                best, fits = probe_answer, middle
            else:
                over = middle
                over_target(probe_answer)
        return done(best, False)
    return done(None, False)


def _direct_guard(
    trip: dict,
    points: list,
    request: dict,
    variant: str,
    preset_name: str,
    dials: tuple,
    deadline: Deadline,
    traces: dict,
    early: dict | None = None,
    allow_m: float = 0.0,
    from_floor: bool = False,
) -> float | None:
    """The distance the direct guard holds a plan's first route against, in metres, where the
    router's own route is past it; None where it is within it, or the direct route could not
    be had (the 2026-12-10 route review, calm 1 and gentle 2).

    The router's own route at a slider position has no limit against the most direct legal
    one: at `use_roads` 0.10 (Default) Sarasota Bayfront to Siesta Key came to 14.5 mi against
    6.9 mi, an hour more to ride 0.54 mi of LTS 3 in place of 2.35 mi, and nothing after it
    looked (the worth rule weighs the search's candidates against that route, and the ceiling
    is a multiple of it). So a first route past `presets.direct_ceiling_m` of the direct one
    (1.5 times, the literature's limit, and a mile) is weighed against the routes at busier
    slider positions (`_fit_target`'s ladder): below the top each must be worth its miles
    over the shorter one by the search's own rule (`_worth_first`). Below the top of the
    slider only: at the top no ride type is held (Novice and Nervous was capped there until
    Stephen's "No cap", 2026-12-11).

    No second route is asked for while the first is within that of the straight line, which
    the direct route can only exceed. `dials`: as `_direct_request`'s. `allow_m`: metres the
    distance is longer by, an off-road ride's dirt (`_dirt_allowance`).

    `from_floor` (as the plan asks it): once the direct
    route has been asked for, a first route more than a mile past it is weighed too,
    against the routes within that (`presets.direct_floor_m`), not only one past 1.5 times
    it. The ladder's `_worth_first` keeps a long route that earns its miles, so the 1.5 times
    was a cliff that added nothing but luck (the r5 panel, E-bike 1: Tenleytown to Georgetown
    Waterfront, a first route of 8,795 m 7 m under 1.5 times a 5,868 m direct route, 1.65
    times the straight line, never weighed)."""
    first_m = _trip_length_m(trip)
    straight_m = sum(
        haversine(Point(*a), Point(*b)) for a, b in zip(points, points[1:], strict=False)
    )
    if first_m <= presets.direct_ceiling_m(straight_m) + allow_m:
        return None
    if deadline.at - clock() < FIT_MIN_S:
        _skipped_for_time()
        return None
    _costing, _direct, direct_m = _direct_route(
        request, variant, preset_name, dials, deadline, traces, early
    )
    if direct_m <= 0:
        return None
    cap_m = presets.direct_ceiling_m(direct_m) + allow_m
    if first_m > cap_m:
        return cap_m
    floor_m = presets.direct_floor_m(direct_m) + allow_m
    return floor_m if from_floor and first_m > floor_m else None


def _dirt_allowance(
    trip: dict,
    points: list,
    variant: str,
    costing: dict,
    when: str,
    deadline: Deadline,
    traces: dict | None,
    preset_name: str,
) -> float | None:
    """The metres an off-road ride (Gravel, Mountain Bike, Mountain Goat) may be past the
    direct guard's distance: the unpaved metres its own first route rides, one for one (our
    default, unmeasured: `dirtseek.WORTH`, what Gravel's own choice asks of a longer route).
    None where the route cannot be read: then the ride is not held, as before.

    On Mountain Bike its trail counts as dirt too, as its own ranking reads trail
    (`mtb.way_traits`: a mountain-bike trail, or an unpaved trail-class way), and the
    allowance is what that ranking saves for the trail and the dirt ridden, not their
    metres one for one (below). The unpaved metres are the table's `is_unpaved`, unknown on a
    way with no `surface` tag (`stress.inferred_unpaved`), as most singletrack is; by that
    alone a Mountain Bike ride on untagged singletrack had no allowance for the very trail
    it is for (round 4, the check of #1627 against the dirt seek).

    These rides were exempt from the guard outright, their miles buying trail, which the
    worth rule does not count (the all-types review of 2026-12-10, C3: Mountain Bike,
    Sarasota Bayfront to Siesta Key, 14.5 mi against 6.75 mi with no metre of trail or
    unpaved way; Laurel to College Park 1.77 times the direct route, Tenleytown 1.62,
    Wheaton 1.59, none with any). So the exemption is the dirt ridden: with none the ride is
    held as Default is. Nothing is read for a route within the guard's distance of the
    straight line, which asks for nothing either; the trace read here is the one the search
    reads next (`traces`)."""
    straight_m = sum(
        haversine(Point(*a), Point(*b)) for a, b in zip(points, points[1:], strict=False)
    )
    if _trip_length_m(trip) <= presets.direct_ceiling_m(straight_m):
        return 0.0
    try:
        dirt_m = unpaved_m(trip, variant, costing, when, deadline, traces)
        if dirt_m is None:
            return None
        if preset_name != mtb.PRESET:
            return dirt_m
        # The same traces, read by the trail rules (no level is held here: trail is trail).
        found = mtb.reading_of(
            trip, variant, costing, when, deadline, traces, mtbmode.clamp_level(None)
        )
        if found is None:
            return dirt_m
        # Credited at what the ranking saves for it, not one for one (r7 panel 2026-12-11,
        # Mountain Bike 2.3: Darnestown to Riley's Lock was allowed about 23.7 km for a 6.84 km
        # trip, a towpath metre counting as a singletrack one): a trail metre by its own
        # weight under a road metre's (`Reading.weighted_m`: 0.5 to 0.6 a singletrack metre,
        # 0.25 an unpaved path's), and an unpaved metre the trail rules do not read as trail
        # (a track) as an unpaved path's. Derived from the ranking's weights: no number new.
        reading = found[0]
        saved_m = reading.length_m - reading.weighted_m
        return saved_m + (1.0 - mtbmode.PATH_TRAIL_WEIGHT) * max(0.0, dirt_m - reading.trail_m)
    except (DeadlineExceeded, RouterUnavailable):
        return None


def _sidewalks_as_avoid(read):
    """A reading as the direct guard weighs it: each metre of sidewalk in a run longer than a
    connector (`sidewalk_rules.CONNECTOR_M`, the run test of `sidewalk_rules._runs`) counts as
    a metre of Avoid, on every ride type, as Fast and Group Ride already rank them
    (`presets.EXPOSURE_OFF_SIDEWALKS`).

    The guard's shorter routes are the router's at busier slider positions, and those are
    where the sidewalks beside arterials come from (the all-types review of 2026-12-10, B3
    and A3: Laurel to College Park, 104 m of sidewalk became 784 m on every calm ride type,
    384 m of it beside Ammendale Rd on Group Ride, whose riders "skip them"). A sidewalk rated
    LTS 4 counted as any LTS 4 road, and one rated lower as nothing; the owner's rule (#1607)
    is sidewalks "only where nothing reasonable is left".

    The metres are moved, not surcharged (review of #1627): each such metre leaves its own
    level's figure, joins `lts4_m` where it was not LTS 4 or Avoid already, and `avoid_m`
    where it was not Avoid. So the top figure (`Analysis.top_m`) counts a sidewalk's metres
    once, whatever it was rated (a surcharge in weighted metres made 400 m of LTS 4 sidewalk
    rank calmer than 400 m of LTS 1 sidewalk), and the worth rule weighs each at Avoid's 3
    (`refine.WORTH_WEIGHTS`: the existing weight, our default). The reading the search keeps
    is not changed."""
    lts4 = avoid = 0.0
    less = {"lts2_m": 0.0, "lts3_m": 0.0, "lts45_m": 0.0, "half35_m": 0.0}
    for run in sidewalk_rules._runs(read.pieces):
        if sum(float(read.pieces[i].metres) for i in run) <= sidewalk_rules.CONNECTOR_M:
            continue
        for i in run:
            cls = read.classes[i] if i < len(read.classes) else None
            level = cls[0] if cls else ""
            if level == "5":
                continue
            metres = float(read.pieces[i].metres)
            # What the piece counts in its own level's figure: hill-weighted (409), a half
            # step split between its two levels (`refine.stress_totals`).
            own = metres * (read.hill[i] if i < len(read.hill) else 1.0)
            half = bool(getattr(cls, "half", False))
            avoid += metres
            if level == "4":
                less["lts45_m"] += own if half else 0.0
                continue
            was_lts4 = 0.5 * own if level == "3" and half else 0.0
            lts4 += max(0.0, metres - was_lts4)
            # Its half of LTS 4 is Avoid now, not a half step the worth rule nets against
            # LTS 3 (`refine.stress_saved_m`, `Analysis.half35_m`).
            less["half35_m"] += was_lts4
            if level == "3":
                less["lts3_m"] += 0.5 * own if half else own
            elif level == "2":
                less["lts2_m"] += 0.5 * own if half else own
                less["lts3_m"] += 0.5 * own if half else 0.0
            elif level == "1" and half:
                less["lts2_m"] += 0.5 * own
    if avoid <= 0:
        return read
    return dataclasses.replace(
        read,
        lts4_m=read.lts4_m + lts4,
        avoid_m=read.avoid_m + avoid,
        sidewalk_avoid_m=read.sidewalk_avoid_m + avoid,
        **{name: max(0.0, getattr(read, name) - cut) for name, cut in less.items()},
    )


# A long unbroken busy run weighs more than its metres where the direct guard weighs two routes
# (`_run_weight_m`; the r7 panel of 2026-12-11, Default 1 and 4, Tandem 2.1). The worth rule
# counts stress by the metre, so one run of 4.13 mi of LTS 3 (Penn Station to Linthicum at 80,
# 51% of the trip) weighed as the same metres in short pieces, and 806 m of unbroken LTS 4
# (Columbia to Ellicott City) as eight 100 m pieces. A price, not a wall: each metre of a run
# past these lengths counts GUARD_RUN_FACTOR times more.
# - GUARD_RUN_LTS3_M: a mile of LTS 3 or worse in one run (our default, unmeasured; the longest
#   run on the route that trip had before was 1,516 m, and read as fair).
# - GUARD_RUN_LTS4_M: a quarter mile of LTS 4 or worse in one run (our default, the length
#   Fast's direct choice already prices an Avoid run from, `presets.FAST_DIRECT_LTS4_M`).
# - GUARD_RUN_GAP_M: a calm gap this short does not end a run (a side street's mouth; the
#   Novice walks' join gap, `novice_walks.JOIN_GAP_M`, our default).
# - GUARD_RUN_FACTOR: once more (our default, unmeasured).
#
# The LTS 3 part follows the slider (`_run_lts3_share`; round 9, the r8 panel of 2026-12-11,
# Road Bike 1, Group Ride new 1, E-bike 1): none at Default's 70 and below, all of it at 80
# ("low stress"), a line between. The same two positions the guard's ratio rises between
# (`_guard_ratio`), so no new number; the line is our default, unmeasured. It was the same at
# every position and ride type, so a Road Bike and a Group Ride at 40 paid for the 4 mi of
# unbroken LTS 3 country road they go out to ride (Rockville to Poolesville: 21.8 to 25.6 mi
# and 22.1 to 25.8 mi, the club roads left for side paths and 9.9 mi of towpath), and an
# E-bike at 70 for 2.5 km of it (Laurel to College Park, 16.8 to 18.5 mi). A long run of
# LTS 4 is not what any slider position asks for: that part stays whole everywhere.
GUARD_RUN_LTS3_M = 1609.344
GUARD_RUN_LTS4_M = presets.FAST_DIRECT_LTS4_M
GUARD_RUN_GAP_M = novice_walks.JOIN_GAP_M
GUARD_RUN_FACTOR = 1.0
# The metres the guard lets a route add for each metre of LTS 3 it saves, at the old top of
# the slider (80, "low stress"), rising in a line from 1 at Default's 70 (`_guard_ratio`): our
# default, unmeasured. The worth rule's own ratio is 1 at 80 and below, so a rider who asked
# for 80 was weighed as one who asked for 20 (the r7 panel, Default 1: fitted at 20).
GUARD_RATIO_AT_TODAYS_TOP = 2.0


# A way on foot beside a road that the map does not tag a sidewalk (round 10; the r9 panel of
# 2026-12-11, Tandem 2: Naples Pier to the Botanical Garden, a 696 m "LTS 4 run" that was 605 m
# of footway and 91 m of crosswalk, weighed as 696 m of the arterial at Tandem's 8 a metre).
# Valhalla's `use` says "sidewalk" only for `footway=sidewalk`; a plain `highway=footway` or
# `pedestrian` way reads "footway" or "pedestrian". Such a way rated LTS 3 or worse has that
# level from the road beside it (a path away from traffic is LTS 1 or 2), so the direct guard
# reads it as it reads a sidewalk in two places: not the road at a ride's held LTS 4 weight
# (`_held_lts4_credit_m`), and the end of a run (`_busy_runs`). It is not moved to Avoid as a
# sidewalk is (`_sidewalks_as_avoid`): it counts once, at its own rating. No new number.
GUARD_FOOT_USES = frozenset({"footway", "pedestrian"})


def _foot_beside_road(piece, cls) -> bool:
    """Whether the direct guard reads a piece as a sidewalk: one by its use
    (`sidewalk_rules.SIDEWALK_USE`), or a footway or pedestrian way (GUARD_FOOT_USES) rated
    LTS 3 or worse, which only the road beside it makes it."""
    use = getattr(piece, "use", "")
    if use == sidewalk_rules.SIDEWALK_USE:
        return True
    return use in GUARD_FOOT_USES and (cls[0] if cls else "") in ("3", "4", "5")


def _on_long_foot_way(read) -> set[int]:
    """The indices of the route's pieces on a foot way beside a road that is not tagged a
    sidewalk (`_foot_beside_road`), in a run of them longer than a connector
    (`sidewalk_rules.CONNECTOR_M`; crosswalks between two such pieces are in the run, as in
    `sidewalk_rules._runs`): the ones a ride that holds LTS 4 does not count at its own LTS 4
    weight (`_held_lts4_credit_m`), as it does not count a long sidewalk."""
    out: set[int] = set()
    current: list[int] = []
    pending: list[int] = []

    def close() -> None:
        if sum(float(read.pieces[i].metres) for i in current) > sidewalk_rules.CONNECTOR_M:
            out.update(current)

    for i, (piece, cls) in enumerate(zip(read.pieces, read.rated_classes, strict=False)):
        use = getattr(piece, "use", "")
        if use != sidewalk_rules.SIDEWALK_USE and _foot_beside_road(piece, cls):
            current += pending + [i]
            pending = []
        elif use == sidewalk_rules.CROSSWALK_USE and current:
            pending.append(i)
        else:
            close()
            current, pending = [], []
    close()
    return out


def _busy_runs(read) -> tuple[list[float], list[float]]:
    """The route's unbroken busy runs as the direct guard reads them, in rated metres (the real
    levels, `Analysis.rated_classes`, not hill-weighted): the runs of LTS 3 or worse, and the
    runs of LTS 4 or worse, each a list of lengths. A calm gap up to GUARD_RUN_GAP_M does not
    end a run (its metres are not counted in it); a sidewalk is not the road beside it and
    ends one (`_sidewalks_as_avoid` weighs a long sidewalk on its own), and so does a footway
    beside a road that is not tagged one (`_foot_beside_road`)."""
    runs: dict[int, list[float]] = {3: [], 4: []}
    open_m = {3: 0.0, 4: 0.0}
    gap_m = {3: 0.0, 4: 0.0}
    for piece, cls in zip(read.pieces, read.rated_classes, strict=False):
        metres = float(piece.metres)
        tier = cls[0] if cls else ""
        sidewalk = _foot_beside_road(piece, cls)
        level = 0 if sidewalk else 4 if tier in ("4", "5") else 3 if tier == "3" else 0
        for floor in (3, 4):
            if level >= floor:
                open_m[floor] += metres
                gap_m[floor] = 0.0
                continue
            gap_m[floor] += metres
            if open_m[floor] and (sidewalk or gap_m[floor] > GUARD_RUN_GAP_M):
                runs[floor].append(open_m[floor])
                open_m[floor] = 0.0
    for floor in (3, 4):
        if open_m[floor]:
            runs[floor].append(open_m[floor])
    return runs[3], runs[4]


def _run_lts3_share(ctx) -> float:
    """How much of a long LTS 3 run's weight the plan's slider position pays
    (`_run_parts_m`): none at Default's position and below (`presets.STRESS_DEFAULT_AT`, 70),
    all of it at the old top (`presets.STRESS_TODAYS_TOP`, 80, "low stress") and above, a line
    between (our default, unmeasured; the positions `_guard_ratio` rises between). A rider
    who set the slider at 40 asked for LTS 3 roads; one who set it at 80 did not ask for four
    miles of one. All of it on a context with no slider position (`Context.stress` None)."""
    stress = getattr(ctx, "stress", None)
    if stress is None or ctx.maxcalm:
        return 1.0
    span = presets.STRESS_TODAYS_TOP - presets.STRESS_DEFAULT_AT
    return min(1.0, max(0.0, (stress - presets.STRESS_DEFAULT_AT) / span))


def _run_parts_m(read, ctx) -> tuple[float, float]:
    """The two parts of `_run_weight_m`, in metres of LTS 3: (what the runs of LTS 3 or worse
    past GUARD_RUN_LTS3_M count, at the LTS 3 weight and the slider's share of it,
    `_run_lts3_share`; what the runs of LTS 4 or worse past GUARD_RUN_LTS4_M count, at the LTS
    4 weight, at every slider position)."""
    from . import refine

    lts3_runs, lts4_runs = _busy_runs(read)
    weights = refine.WORTH_WEIGHTS
    lts4 = ctx.exposure.lts4 if ctx.exposure.hold_lts4 else weights.lts4
    over3 = sum(max(0.0, run - GUARD_RUN_LTS3_M) for run in lts3_runs)
    over4 = sum(max(0.0, run - GUARD_RUN_LTS4_M) for run in lts4_runs)
    share = _run_lts3_share(ctx) if over3 else 0.0
    return (
        GUARD_RUN_FACTOR * share * weights.lts3 * over3,
        GUARD_RUN_FACTOR * lts4 * over4,
    )


def _run_weight_m(read, ctx) -> float:
    """What the route's long unbroken busy runs count over and above their metres where the
    direct guard weighs it, in metres of LTS 3 (`refine.stress_weight_m`'s unit): each metre
    of a run of LTS 3 or worse past GUARD_RUN_LTS3_M at the LTS 3 weight, as far as the
    slider's position asks (`_run_lts3_share`: none at 70 and below, all at 80), and each
    metre of a run of LTS 4 or worse past GUARD_RUN_LTS4_M at the LTS 4 weight
    (`refine.WORTH_WEIGHTS`; the ride's own on a ride that holds LTS 4,
    `_held_lts4_credit_m`), times GUARD_RUN_FACTOR. 0 for a route whose busy road comes in
    shorter pieces."""
    return sum(_run_parts_m(read, ctx))


# The ways the direct guard credits as paved trail (`_trail_credit_m`) are the segment table's
# "path" facility (an open trail or cycleway, and a shared-use path beside a road the table
# classes "path", as the Broadneck Trail beside College Parkway: the router prices the two
# alike; a side path the table classes "protected" is not one), rated LTS 1 or 2 and not
# unpaved (that is an off-road ride's dirt, credited on its own), less a sidewalk or a footway
# beside a road (`_foot_beside_road`) and these uses.
GUARD_TRAIL_NOT_USES = frozenset(
    {sidewalk_rules.SIDEWALK_USE, sidewalk_rules.CROSSWALK_USE, "mountain_bike"}
)


def _trail_credit_m(read, ctx) -> float:
    """What a route's paved off-road trail saves in the ride's own costing over the same metres
    of quiet street, in metres of quiet street: the direct guard's credit for it (round 11, the
    held-out fresh trips of 2026-12-11, off-road 2 and calm 1).

    The guard counted only LTS 3 and up as busy and, on an off-road ride, only unpaved metres
    as worth miles, so a route on a paved trail weighed as one on LTS 1-2 streets and the
    shorter won (Tandem, Sandy Point to City Dock at 80: 2.2 mi of the Broadneck Trail left for
    St Margarets Road; Gravel, Patuxent to the BWI Trail). Each ride type already prices a trail
    below a street in its own costing: the router's cost of a metre of it at the ride's
    `use_roads` over a quiet street's (`calm.road_multiplier`: Valhalla's bicycle edge cost from
    the edge's own attributes as the trace returns them; `calm.facility_factor` where the trace
    gave none), so each trail metre is credited one less that multiple. No number new: on a
    plain cycleway 0.31 of a metre at Default's position (70), 0.36 at 80 and above, 0.12 at
    40, nothing toward the direct end (where the router prices a path above a quiet street),
    and nothing on the no-trail graph. Which ways count: GUARD_TRAIL_NOT_USES's note. The
    classes are the rated ones (Novice and Nervous read every way a level up in the search, not
    here).

    The credit is distance, never stress (`_guard_calmer`): a trail route with more in either
    stress figure is no calmer for it. Gravel, Oscar Scherer to Nokomis Beach, stays on Casey
    Key Road for that: its Legacy Trail route's second figure was 1,646 m against 279 m (its
    orange crossings), not a tie.

    None on Road Bike's graphs (`PAVED_VARIANTS`; review of #1677): Road Bike's own trail price
    is not the restated one. Its graph prices a winding trail as an LTS 3 street and its plan
    pays a half step more (`core.winding_round`), and it turns at a higher price
    (`presets.HIGH_MANEUVER_PENALTY_S`, its sharp-turn weight), none of which the trace's edge
    attributes carry; and the owner's Road Bike (2026-11-02) is a rider who keeps
    off shared trails where roads serve. Credited at the hybrid's saving, Leesburg to Manassas
    at 70 would go back from 26.2 mi to the 34.6 mi route east on the W&OD and through the
    Chantilly side paths (the fresh judges' "better" row, fast-road pattern A). No number new:
    Road Bike's guard is as it was before round 11."""
    from . import refine

    variant = getattr(ctx, "variant", None)
    if variant == Variant.NO_TRAIL.value or variant in {v.value for v in PAVED_VARIANTS}:
        return 0.0
    options = (getattr(ctx, "costing", None) or {}).get("bicycle") or {}
    pricing = calm.Pricing(use_roads=options.get("use_roads", refine.VALHALLA_DEFAULT_USE_ROADS))
    credit_m = 0.0
    for piece, cls in zip(read.pieces, read.rated_classes, strict=False):
        if len(cls) < 2 or cls[1] != "path" or cls[0] not in ("1", "2"):
            continue
        if getattr(cls, "unpaved", None) is True or _foot_beside_road(piece, cls):
            continue
        if getattr(piece, "use", "") in GUARD_TRAIL_NOT_USES:
            continue
        costed, _agreed = calm.road_multiplier(
            int(cls[0]), "path", getattr(piece, "road", None), pricing,
            bool(getattr(cls, "half", False)),
        )  # fmt: skip
        if costed is not None:
            credit_m += float(piece.metres) * max(0.0, 1.0 - costed)
    return credit_m


def _guard_calmer(longer, shorter, runs: tuple, ctx, credits: tuple = (0.0, 0.0)) -> bool:
    """`refine.calmer` as the direct guard asks it of two routes: whether `longer` ranks
    before `shorter` by the tie steps down the ranking's figures (`refine.MAXCALM_STEPS`,
    `Analysis.key`), each route's long unbroken runs counted in them (`runs`: `_run_parts_m`
    of `longer`, then of `shorter`, read before their sidewalks are moved). The LTS 4 part
    joins the top figure, in its metres of LTS 4 (the part over the worth rule's LTS 4
    weight: a metre past a quarter mile counts once more, four times more on a ride that
    holds LTS 4 at 8), and the LTS 3 part the second.

    Round 9 (the r8 panel of 2026-12-11, Default 2 and Tandem 1: Columbia to Ellicott City).
    The run weight was read only after this test, so a route with 806 m of unbroken LTS 4 and
    no red junction was "calmer" than the plan's own route with 205 m and one red, whose
    cost sits in the same top figure, and the run's 3,534 m of weight was never weighed
    against that junction. Now the run is in the figure the junction is in; which of the two
    is worth its miles is still the worth rule's to say (`_guard_verdict`). No new number.

    `credits` (`_trail_credit_m` of `longer`, then of `shorter`) come off the third figure, the
    distance: between two routes as calm by the two stress figures, a route on paved trail is
    the shorter by what its own costing saves on it (round 11). The stress figures are as
    they were: a trail counts the same as a quiet street there (OWNER-DECISIONS 257)."""
    from . import refine

    per_lts4 = refine.WORTH_WEIGHTS.lts4
    per_lts3 = refine.WORTH_WEIGHTS.lts3

    def key(read, parts: tuple, credit_m: float) -> tuple:
        top, second, third = read.key(ctx)
        return (top + parts[1] / per_lts4, second + parts[0] / per_lts3, third - credit_m)

    for step, got, have in zip(
        refine.MAXCALM_STEPS,
        key(longer, runs[0], credits[0]),
        key(shorter, runs[1], credits[1]),
        strict=True,
    ):
        if have - got > step:
            return True
        if got - have > step:
            return False
    return False


def _guard_ratio(ctx) -> float:
    """Metres the direct guard lets a route add for each metre of LTS 3 it saves: the worth
    rule's own ratio (`refine.worth_ratio`), and between Default's position and the old top
    of the slider (70 to 80, where that ratio is 1 throughout) a line from 1 to
    GUARD_RATIO_AT_TODAYS_TOP, whichever is more. So the guard weighs "low stress" (80) as a
    rider who asked for calm, not as Default; at and below Default nothing changes, and above
    80 the worth rule's ratio takes over where it is larger (about 2.8 at 95). The slider's
    position is the plan's own (`Context.stress`), not the busier rung's being weighed."""
    from . import refine

    base = refine.worth_ratio(ctx)
    stress = getattr(ctx, "stress", None)
    if stress is None or ctx.maxcalm:
        return base
    span = presets.STRESS_TODAYS_TOP - presets.STRESS_DEFAULT_AT
    share = min(1.0, max(0.0, (stress - presets.STRESS_DEFAULT_AT) / span))
    return max(base, 1.0 + (GUARD_RATIO_AT_TODAYS_TOP - 1.0) * share)


def _on_long_sidewalk(read) -> set[int]:
    """The indices of the route's pieces on a sidewalk run longer than a connector
    (`sidewalk_rules.CONNECTOR_M`): the ones `_sidewalks_as_avoid` counts as Avoid."""
    return {
        i
        for run in sidewalk_rules._runs(read.pieces)
        if sum(float(read.pieces[i].metres) for i in run) > sidewalk_rules.CONNECTOR_M
        for i in run
    }


def _guard_worth(shorter, longer, ctx, offroad: bool = False) -> bool:
    """Whether `longer` is calmer than `shorter` and worth its miles over it, as the direct
    guard weighs two routes (`_guard_verdict`, which also says why not)."""
    return _guard_verdict(shorter, longer, ctx, offroad) is None


def _guard_verdict(shorter, longer, ctx, offroad: bool = False) -> str | None:
    """None where `longer` is calmer than `shorter` and worth its miles over it, as the direct
    guard weighs two routes (`refine.calmer`, `refine.worth_it`), the first route
    (`_worth_first`) and every later one (`_weigh_later`) alike; else why not: `not_calmer`
    or `not_worth`. At the guard's ratio (`_guard_ratio`: a metre added per metre of LTS 3
    saved at Default and below, two at 80); sidewalks as Avoid (`_sidewalks_as_avoid`); a long
    unbroken busy run above its metres (`_run_weight_m`: what `longer` has less of it than
    `shorter` counts as stress saved, and what it has more as stress added), in the calmer
    test too (`_guard_calmer`), so a long run of LTS 4 is weighed against a red junction and
    does not lose to one unread; the runs' credit is net of what `longer` loses by the metre,
    so that junction is not free either.

    `offroad` (Gravel, Mountain Goat, Mountain Bike): the unpaved metres `longer` rides more
    than `shorter` (`Analysis.unpaved_m`) come off its length before the worth rule, one for
    one (`dirtseek.WORTH`, our default, unmeasured: what Gravel's own choice asks of a longer
    route), never to less than `shorter`'s. The guard's shorter routes are the paved ones, and
    the worth rule counts no dirt, so a guarded Gravel ride lost its trail to them (review of
    #1627).

    On every ride the paved off-road trail `longer` rides more than `shorter` is credited the
    same way, at what the ride's own costing saves on it (`_trail_credit_m`), with the dirt and
    under the same floor, and in the calmer test's distance figure (`_guard_calmer`): a trail
    route weighed as one on LTS 1-2 streets, and the shorter won (round 11, the held-out fresh
    trips of 2026-12-11).

    On a ride that holds LTS 4 (`Exposure.hold_lts4`: Tandem, Cargo with passengers, Novice and
    Nervous) the rated LTS 4 and Avoid metres `longer` saves count at the ride's own LTS 4
    weight, not the worth rule's 2 (`_held_lts4_credit_m`): the guard weighed a Tandem as
    Default (the r5 panel, Tandem 1: Columbia to Ellicott City at 80 traded 2.2 mi for 806 m of
    unbroken LTS 4 on Columbia Road and a left across it). On Novice and Nervous a calmer route
    that takes real LTS 4 and up off the shorter one is worth any miles (`refine.worth_it`,
    `refine.avoid_removed`: Stephen, 2026-12-11, "treat LTS4+ like Avoid for Novice").

    Very steep descent is a price in this weighing, not a route struck from it (round 8, the
    r7 panel of 2026-12-11, B): the worth rule's charged distance counts a plan for ice's
    price for every descent by grade and level (`refine.priced_ice_m`) and, dry, on a ride
    type warned of descents, what its very steep ones cost past the 8% line
    (`refine.Analysis.descent_m`, `refine.dry_descent_s`). Between two routes as busy as
    each other that charged distance is what `refine.calmer` ranks by (`refine.level3`), so
    a shorter route whose descent costs more than the metres it saves stays out."""
    from . import dirtseek, refine

    # Before any credit changes a length: the detour limit reads real metres.
    ctx = refine.lts45_held(ctx, shorter, longer)
    first = refine.lts45_answers_to(longer, shorter, ctx)
    if first is not None and (why := _guard_verdict(first, longer, ctx, offroad)):
        return why
    # The runs are read before the sidewalks are moved: the pieces are the same either way.
    runs = (_run_parts_m(longer, ctx), _run_parts_m(shorter, ctx))
    run_m = sum(runs[1]) - sum(runs[0])
    # The trail is read before the sidewalks are moved too (a sidewalk is no trail either way).
    credits = (_trail_credit_m(longer, ctx), _trail_credit_m(shorter, ctx))
    shorter, longer = _sidewalks_as_avoid(shorter), _sidewalks_as_avoid(longer)
    if not _guard_calmer(longer, shorter, runs, ctx, credits):
        return "not_calmer"
    ratio = _guard_ratio(ctx)
    # No credit takes `longer` below `shorter`'s length, nor raises one already below it (the
    # pair's roles are by charged distance, `_worth_first`).
    floor_m = min(shorter.length_m, longer.length_m)
    # The paved trail `longer` rides more, at its costing's saving, and on an off-road ride its
    # extra dirt one for one: never the same metre twice (`_trail_credit_m` counts no unpaved).
    credit_m = max(0.0, credits[0] - credits[1])
    if offroad:
        credit_m += dirtseek.WORTH * max(0.0, longer.unpaved_m - shorter.unpaved_m)
    if credit_m:
        longer = dataclasses.replace(longer, length_m=max(floor_m, longer.length_m - credit_m))
    # In metres of LTS 3 saved, each worth `ratio` metres of length: the held LTS 4, and the
    # long runs (which may be negative: `longer` rides the longer run, and pays for it).
    # The runs' credit is stress saved, so it is not spent at `shorter`'s length: what is
    # left of it past the metres added takes `longer` below that, and so pays what the worth
    # rule charges beside length (climbing, an ice price, a priced descent). Floored there,
    # the rest was thrown away, and a route that shed a 4 mi run was "not worth" a few metres
    # of climbing on a weekday and worth it at the weekend (round 9; the r8 panel of
    # 2026-12-11, Default 1: Penn Station to Linthicum at 80, 6.1 and 9.8 km of credit
    # against 1.4 and 1.8 km added). The held LTS 4 and the dirt keep the floor.
    #
    # The runs' credit is net of what `longer` loses by the metre (review of #1662). With the
    # runs in the calmer test, `longer` can be the calmer one with more in its top figure by
    # the metre (a red junction against the run it leaves). The worth rule charges nothing
    # where the credit covers the metres added, and then never reads the stress saved, so
    # that junction was free: 1 km of LTS 4 in one run bought 1.2 km of riding and a red
    # junction at Default, where the run less the junction is worth 0.4 km. What `longer`
    # loses by the metre (`refine.stress_saved_m` below nothing) comes off the credit first,
    # at the guard's ratio, its junctions' part at the worth rule's own (as below); the
    # credit is never less than nothing for it. Not where `longer` takes a red junction off,
    # whose price the worth rule adds to the stress saved itself. No new number.
    base = refine.worth_ratio(ctx)
    run_len_m = run_m * ratio
    netted = False
    # The worth rule at the guard's ratio: the calm rate that gives it (`refine.worth_ratio`).
    # What is a price of its own (LTS 4.5's extra) counts once under it, not `ratio` times.
    weighed = ctx
    if ratio != base:
        rate = (ratio - 1.0) / (refine.WORTH_DEFAULT - 1.0) * presets.CALM_RATE_MAX
        weighed = dataclasses.replace(ctx, rate=rate)
    if run_m > 0.0 and refine.red_count(shorter) <= refine.red_count(longer):
        by_metre_m = refine.stress_saved_m(shorter, longer, weighed)
        if by_metre_m < 0.0:
            junction_m = _guard_junction_m(shorter) - _guard_junction_m(longer)
            lost_m = ratio * by_metre_m - (ratio - base) * junction_m
            run_len_m = max(0.0, run_len_m + lost_m)
            netted = True
    credit_len_m = _held_lts4_credit_m(shorter, longer, ctx) * ratio + run_len_m
    if credit_len_m:
        floor_m -= max(0.0, run_len_m)
        longer = dataclasses.replace(
            longer,
            length_m=max(floor_m, longer.length_m - credit_len_m),
        )
        # Nothing after this raises `longer` back to `shorter`'s length.
        floor_m = min(floor_m + max(0.0, run_len_m), longer.length_m)
    if ratio != base:
        # The guard's ratio scales stress metres only. A red junction (and an Avoid-rated
        # one) has a price of its own, which counts once, at the worth rule's own ratio:
        # what the guard's ratio would add to it goes back on `longer`'s length (and comes
        # off it, down to `shorter`'s, where `longer` is the one with more of them).
        # A red's price in riding (`refine.red_price_saved_m`, the slider's own, 25 min at
        # the calm end) is likewise the worth rule's, not the guard's: what the guard's
        # ratio would take from it (the reds' cost counted at `ratio`, not `base`) comes
        # back off `longer`'s length, so a red taken off buys its price here as there.
        # (Already counted so where the runs' credit was netted of them, above.)
        junction_m = 0.0 if netted else _guard_junction_m(shorter) - _guard_junction_m(longer)
        red_price_m = base * refine.red_price_saved_m(
            shorter, longer, ctx
        ) - ratio * refine.red_price_saved_m(shorter, longer, weighed)
        longer = dataclasses.replace(
            longer,
            length_m=max(floor_m, longer.length_m + junction_m * (ratio - base) - red_price_m),
        )
    return None if refine.worth_it(shorter, longer, weighed) else "not_worth"


def _guard_junction_m(read) -> float:
    """A route's red and Avoid-rated junctions as the worth rule counts them, in metres of
    LTS 3 (`refine._top_weight_m`'s junction part): the red ones' cost at the LTS 4 weight
    and each Avoid-rated one's penalty. The part of the stress saved that `_guard_ratio`
    does not scale (`_guard_verdict`); what a red's price adds over its cost
    (`refine.red_price_saved_m`) is kept unscaled there too."""
    from . import refine

    return refine.WORTH_WEIGHTS.lts4 * read.red_m + read.avoid_junction_m


def _held_lts4_credit_m(shorter, longer, ctx) -> float:
    """What the rated LTS 4 and Avoid metres `longer` rides fewer than `shorter`
    (`refine.rated_lts4_m` of the real levels: the metres only, not hill-weighted, and no
    junction's cost, which is what `refine.WORTH_WEIGHTS` keeps at 1/2/3) count on a ride that
    holds LTS 4, over and above the worth rule's own LTS 4 weight: (the ride's LTS 4 weight -
    `WORTH_WEIGHTS.lts4`) a metre, in metres of LTS 3 saved. 0 on any other ride, and where
    `longer` saves none. The weights are the ride's own (item 250: 8 a metre of LTS 4, our
    default, unmeasured), so the metres bought are bounded by the metres saved; the routes
    weighed are the router's own and the ladder's (`_worth_first`), and later ones up to the
    ride type's ceiling (`_over_direct`).

    A sidewalk's metres are not counted (`_on_long_sidewalk`: the ones `_sidewalks_as_avoid`
    already weighs at Avoid's 3): the map rates a sidewalk by the road beside it, so with this
    credit on top a metre of sidewalk beside an LTS 4 road weighed 3 + 6 = 9 on Tandem, more
    than a metre of the road itself (2 + 6 = 8), and bought 3.3 mi to leave a kilometre of it
    (the r7 panel of 2026-12-11, Tandem 2.2: Naples Pier to the Botanical Garden, 1.75 times
    the direct route). That was sidewalk-as-Avoid for Tandem by another door; Tandem stays
    with the calm types (Stephen, 2026-12-11). No new number.

    A footway beside a road that the map does not tag a sidewalk is not counted either
    (`_on_long_foot_way`; round 10, the r9 panel, Tandem 2: that kilometre was 605 m of plain
    footway, which kept the 8 a metre the sidewalk rule had taken off)."""
    from . import refine

    if not ctx.exposure.hold_lts4:
        return 0.0

    def real_lts4_m(read) -> float:
        # The rated levels, not a level up (Novice and Nervous, `Exposure.shift`): their real
        # LTS 3 is their held LTS 4 in the search, and at 8 a metre here it would buy back any
        # long router's route below the top (Sarasota to Siesta Key, 2.1 times direct).
        real = getattr(read, "real_classes", None)
        classes = list(read.classes if real is None else real)
        # A long footway beside a road reads as a long sidewalk does (`_on_long_foot_way`).
        on_sidewalk = _on_long_sidewalk(read) | _on_long_foot_way(read)
        if not on_sidewalk and real is None:
            return refine.rated_lts4_m(read)
        # A sidewalk's piece reads as LTS 1 here: its metres are in no level's figure.
        classes = [("1", None) if i in on_sidewalk else cls for i, cls in enumerate(classes)]
        return refine.rated_lts4_m(dataclasses.replace(read, classes=classes))

    # Less any red and Avoid-rated junction cost `longer` adds (`Analysis.top_m` less its
    # metres): the hold ranks a red as LTS 4 (259), so LTS 4 traded for reds saves nothing
    # at 8 a metre, and the guard's `refine.calmer` lets a top figure within its 15 m tie
    # step through, which would otherwise credit the metres traded at 6 each.
    junctions_m = (shorter.red_m + shorter.avoid_junction_m) - (
        longer.red_m + longer.avoid_junction_m
    )
    saved_m = real_lts4_m(shorter) - real_lts4_m(longer) + min(0.0, junctions_m)
    extra = ctx.exposure.lts4 - refine.WORTH_WEIGHTS.lts4
    return max(0.0, saved_m) * max(0.0, extra)


def _weigh_later(first: dict, ctx, offroad: bool = False):
    """The direct guard's worth test for a route found after the first (`_over_direct`'s
    `weigh`): whether its reading is calmer than the kept first route `first` and worth its
    miles over it (`_guard_worth`; `offroad` as there). The first route's reading is the
    search's own, remembered for the plan (`refine.analyse`), so nothing is asked of the
    router; a route that cannot be weighed (its junctions unread, or the first route's reading
    out of time) is not worth them.

    `ctx` is held weakly: it holds this test (`refine.Context.over_direct`), and a loop would
    keep every reading of a finished plan in memory until Python's collector ran."""
    from . import refine

    held = weakref.ref(ctx)

    def worth(read) -> bool:
        ctx = held()
        if ctx is None or read is None or read.events is None:
            return False
        try:
            kept = refine.analyse(first, ctx, refine.late_deadline(ctx))
        except (DeadlineExceeded, RouterUnavailable):
            return False
        if kept is None or kept.events is None:
            return False
        return _guard_worth(kept, read, ctx, offroad)

    return worth


def _over_direct(
    points: list,
    first_m: float,
    request: dict,
    variant: str,
    preset_name: str,
    dials: tuple,
    deadline: Deadline,
    traces: dict,
    early: dict | None = None,
    allow_m: float = 0.0,
    weigh: Callable | None = None,
):
    """The direct guard on the routes found after the first (`refine.Context.over_direct`,
    the residual review of 2026-12-10, R3 and R5): whether a route's length is past the
    guard's distance (`presets.direct_ceiling_m` of the direct route), or past the first
    route's own length where that is already past it and was kept as worth its miles
    (`_worth_first`). The guard looked at the first route only, so the search after it added
    miles with no limit against the direct route (Novice, Glenmont to Olney: a first route
    1.48 times the direct one answered at 1.84; New Carrollton to Bowie at 80: 1.54).

    Past that distance a later route is weighed as the first one is, not refused (the
    all-types review of 2026-12-10, B1 and A3): the first route had a worth test and every
    later one a wall, so the search ran no round on Laurel to College Park on any calm ride
    type, and Novice, Wheaton to Rockville, kept an unsignalled crossing of a 3-lane 35 mph
    road because the way round was 70 m past it. With the route's reading (`read`) the answer
    is whether it is not worth its miles over the first route (`weigh`, `_weigh_later`), up
    to the ride type's own ceiling (`presets.default_ceiling_m`: 1.6 times; none on Novice and
    Nervous, Stephen's "No cap" of 2026-12-11) of the guard's distance or the first route,
    whichever is longer, past which it is too long whatever it saves: a backstop, so that no
    route is read that far out; the worth test is the limit. (Below the top of the slider
    there was no ceiling before the guard, only the worth rule, and the wall also refused
    the way round an Avoid-rated junction, a 30 minute penalty: tests/test_avoid_junctions.py.
    The guard is never set at the top.) With no reading, or no `weigh`, the
    distance is the wall it was. `over.past_ceiling(length_m)`
    is the test for a route not read yet: past that ceiling only, so the route is read and
    then weighed (`refine.past_ceiling`). `allow_m`: as `_direct_guard`'s.

    The direct route is asked for only when a route is first past that distance of the
    straight line, which the direct route can only exceed: once for a plan, the ask the
    detour warning makes for such a route anyway (`_direct_route` remembers it), and not
    with less than DETOUR_PROBE_MIN_S left. Nothing is held where it cannot be had."""
    straight_m = sum(
        haversine(Point(*a), Point(*b)) for a, b in zip(points, points[1:], strict=False)
    )
    free_m = max(first_m, presets.direct_ceiling_m(straight_m) + allow_m)
    direct_key = _direct_request(request, preset_name, dials)[2]
    # Whether the probe was left out for want of time: said once, however many routes ask.
    skipped: list[bool] = []

    def held(length_m: float) -> tuple[float, float | None] | None:
        """The guard's distance and the ceiling past it (None: no ceiling); None where nothing
        is held."""
        if length_m <= free_m:
            return None
        if direct_key not in traces and deadline.at - clock() < DETOUR_PROBE_MIN_S:
            if not skipped:
                skipped.append(True)
                _skipped_for_time()
            return None
        direct_m = _direct_route(request, variant, preset_name, dials, deadline, traces, early)[2]
        if direct_m <= 0:
            return None
        guard_m = max(first_m, presets.direct_ceiling_m(direct_m) + allow_m)
        return guard_m, presets.default_ceiling_m(guard_m, preset_name)

    def over(length_m: float, read=None) -> bool:
        limits = held(length_m)
        if limits is None or length_m <= limits[0]:
            return False
        if weigh is None or read is None or (limits[1] is not None and length_m > limits[1]):
            return True
        return not weigh(read)

    def past_ceiling(length_m: float) -> bool:
        limits = held(length_m)
        wall = None if limits is None else limits[0 if weigh is None else 1]
        return wall is not None and length_m > wall

    over.past_ceiling = past_ceiling
    return over


def _guard_runs_answered(trip: dict, ctx) -> dict:
    """The answered route's longest unbroken runs of LTS 3 or worse and of LTS 4 or worse
    (`_busy_runs`), for `calm_search.direct_guard`: `busy_run_m` and `lts4_run_m`, None where
    the route cannot be read in the time left (it is read already by the passes before, so
    nothing is asked of the router as a rule)."""
    from . import refine

    try:
        read = refine.analyse(trip, ctx, refine.late_deadline(ctx))
    except (DeadlineExceeded, RouterUnavailable, RouterRefused):
        read = None
    if read is None:
        return {"busy_run_m": None, "lts4_run_m": None}
    lts3_runs, lts4_runs = _busy_runs(read)
    return {
        "busy_run_m": round(max(lts3_runs, default=0.0), 1),
        "lts4_run_m": round(max(lts4_runs, default=0.0), 1),
    }


def _guard_figures(option: tuple, read, ctx) -> dict:
    """One route the direct guard weighed, for the answer (`calm_search.direct_guard`): the
    slider position it was asked at (None: the plan's own), its length, its LTS 3 and LTS 4
    metres as the guard counts them (sidewalks as Avoid), its red junctions, its longest
    unbroken runs and what they add to its weight (`_run_weight_m`)."""
    from . import refine

    figures: dict = {"at": option[4], "length_m": round(_trip_length_m(option[0]), 1)}
    if read is None:
        return {**figures, "verdict": "unread"}
    weighed = _sidewalks_as_avoid(read)
    lts3_runs, lts4_runs = _busy_runs(read)
    return {
        **figures,
        "lts3_m": round(weighed.lts3_m, 1),
        "lts4_m": round(weighed.lts4_m, 1),
        "top_m": round(weighed.top_m, 1),
        # The second figure (LTS 3 with the orange junctions' cost, the side-path crossings
        # and LTS 2 at the ride's weight) and the distance the worth rule charges: what
        # decides "not_calmer" between two routes with the same top figure (round 9, the r8
        # panel, Cargo new 1: a route with 380 m less LTS 3 read "not calmer" for three
        # slip-lane crossings the answer did not show).
        "second_m": round(weighed.second_m, 1),
        "charged_m": round(refine.charged_m(read, ctx), 1),
        # What its paved off-road trail saves in the ride's own costing (round 11): what the
        # guard takes off its distance against a route with less (`_trail_credit_m`).
        "trail_credit_m": round(_trail_credit_m(read, ctx), 1),
        "reds": refine.red_count(read),
        "longest_lts3_run_m": round(max(lts3_runs, default=0.0), 1),
        "longest_lts4_run_m": round(max(lts4_runs, default=0.0), 1),
        "longest_lts4_run_on": _longest_lts4_run_on(read),
        "run_weight_m": round(_run_weight_m(read, ctx), 1),
        **_guard_ice_figures(read, ctx),
        "verdict": None,
    }


def _guard_ice_figures(read, ctx) -> dict:
    """On a plan for ice, what of a guarded route's charged distance is its ice price
    (`refine.priced_ice_m`, metres of flat riding), how much of that is snow (`snow_m`; the
    rest is steep descents, bridges and riders' reports), its real metres of trail and side
    path under the snow price and its metres of very steep descent. Nothing on a dry plan.

    Round 10 (the r9 panel of 2026-12-11, Group Ride new 1: Rockville to Poolesville at
    "likely" kept the rung with 2,083 m of unbroken LTS 4, the calmer rungs "not_worth" by
    7.9 to 13.2 km more ice price, and the answer could not say whether that was snow, which
    is waived against a busier route, or descents, which are not). Reporting only."""
    from . import refine

    if not getattr(ctx, "ice", 0.0):
        return {}
    return {
        "ice_m": round(refine.priced_ice_m(read, ctx), 1),
        "snow_m": round(read.snow_m, 1),
        "snow_path_m": round(read.snow_path_m, 1),
        "very_steep_m": round(read.very_steep_m, 1),
    }


def _longest_lts4_run_on(read) -> dict | None:
    """What the route's longest unbroken run of LTS 4 or worse is ridden on, for the answer
    (`_guard_figures`): its metres by the way's kind (`Piece.use`: "road", "cycleway",
    "path"...; a sidewalk and a footway beside a road are never in a run, `_busy_runs`) and
    the first street
    named along it. None where the route has no such run. Round 9 (the r8 panel, Tandem 2:
    Naples Pier to the Botanical Garden, a 696 m run weighed at 8 a metre that an earlier
    panel read as sidewalk: the answer could not say which it was)."""
    best: list = []
    current: list = []
    gap: list = []
    for piece, cls in zip(read.pieces, read.rated_classes, strict=False):
        tier = cls[0] if cls else ""
        sidewalk = _foot_beside_road(piece, cls)
        if not sidewalk and tier in ("4", "5"):
            current.append(piece)
            gap = []
            continue
        gap.append(piece)
        if current and (sidewalk or sum(float(p.metres) for p in gap) > GUARD_RUN_GAP_M):
            if sum(float(p.metres) for p in current) > sum(float(p.metres) for p in best):
                best = current
            current = []
    if sum(float(p.metres) for p in current) > sum(float(p.metres) for p in best):
        best = current
    if not best:
        return None
    by_use: dict[str, float] = {}
    for piece in best:
        use = getattr(piece, "use", "") or "unknown"
        by_use[use] = by_use.get(use, 0.0) + float(piece.metres)
    name = next((n for p in best for n in (getattr(p, "names", None) or ()) if n), None)
    return {"by_use_m": {use: round(m, 1) for use, m in by_use.items()}, "street": name}


def _worth_first(
    own: tuple,
    fit: tuple | None,
    past: list[tuple],
    ctx,
    offroad: bool = False,
    said: dict | None = None,
) -> tuple:
    """Which first route a plan below the top of the slider keeps where the router's own is
    past the direct guard's distance (`_direct_guard`), from `_fit_target`'s: the shortest
    found, then each longer one in turn where it is calmer and worth its miles over the one
    kept so far (`refine.calmer`, `refine.worth_it`: at the slider's own ratio, a metre added
    per metre of LTS 3 saved at 80 and below). So a long first route that avoids a long busy
    road stays (Glenmont to Olney at 80, 1.57 times the direct route by Georgia Ave), and one
    that adds an hour for a mile and a half of LTS 3 does not. A route that cannot be read in
    time is not chosen; `own` (the router's own) where none can be, and where it cannot be
    read itself: a busier route is never kept unweighed against it (the reading is read first,
    and the search reuses it). Each is read inside the late deadline (`refine.late_deadline`),
    keeping the answer's reserve.

    Each pair is weighed by `_guard_worth`, sidewalks as Avoid and, on an off-road ride
    (`offroad`), its extra dirt credited. A route with more very steep descent (8% and up,
    `Analysis.very_steep_m`) than the router's own is among those weighed, with that descent
    priced (`_guard_worth`: the ice price on a plan for ice, `refine.dry_descent_s` on a dry
    plan for a ride warned of descents). Until round 8 it was struck out before any weighing
    (the all-types review, B2: Fast, Tenleytown to Georgetown with ice "likely", was given
    the dry route and its 150 m at 8% in place of the route chosen for the ice), which left
    the ladder only its busiest rung where the calm ones had a short descent (the r7 panel,
    B: Group Ride, Rockville to Poolesville with ice "likely", 2,697 m of LTS 4 to miss 270 m
    at 8%; E-bike, Tenleytown to Georgetown, 0.94 mi longer downhill than up).

    Which of a pair is the shorter one is read by charged distance (`refine.charged_m`: its
    metres, its climbing, its ice and its priced descents), not raw length: a route shorter on
    the map whose descent costs more than the metres it saves is the longer one of the two,
    and stays only where it is calmer than the other and worth that (review of #1657: the
    descent's price was weighed only where the longer route on the map was the calmer one).

    `said`: filled with what was weighed, for the answer (`calm_search.direct_guard`; the r7
    panel of 2026-12-11: testers could not see why a rung was kept): the ratio
    (`_guard_ratio`), each route's figures shortest first (`_guard_figures`) with its verdict
    (`shortest`, `kept`, `not_calmer`, `not_worth`, `unread`, `off_sidewalk`), and
    the position kept (`kept_at`, None: the plan's own).

    Where the router's own route is kept and the ladder left a gap below it, one route
    between is asked for and weighed with the rest (`_middle_route`, round 9): its row
    carries `middle: true`, and `said["middle"]` is `kept` or `weighed`. Kept, it is the
    plan's own request with the own route's detour excluded, at the plan's own position.
    Where none was weighed `said["middle"]` is `none` and `said["middle_why"]` the reason
    (`_middle_route`'s, or `offroad`, or `rung_kept`: a shorter route was kept)."""
    from . import refine

    read_by = refine.late_deadline(ctx)
    routes: list[dict] = []
    if said is not None:
        said.update(ratio=round(_guard_ratio(ctx), 2), kept_at=None, routes=routes)

    def read(option: tuple):
        try:
            got = refine.analyse(option[0], dataclasses.replace(ctx, costing=option[3]), read_by)
        except (DeadlineExceeded, RouterUnavailable):
            return None
        return got if got is not None and got.events is not None else None

    own_read = read(own)
    if own_read is None:
        return own
    # The own route by its trip: `_fit_target` hands it back in a tuple of its own.
    longer = [o for o in past if o[0] is not own[0]]
    options = ([fit] if fit is not None else []) + longer + [own]
    middle: tuple | None = None

    def weigh() -> tuple:
        """The route kept of `options` and its reading; `routes` filled with each one's
        figures and verdict, shortest first."""
        best, current = own, None
        routes.clear()
        for option in sorted(options, key=lambda o: _trip_length_m(o[0])):
            got = own_read if option is own else read(option)
            figures = _guard_figures(option, got, ctx)
            if option is middle:
                figures["middle"] = True
            routes.append(figures)
            if got is None:
                continue
            if current is None:
                figures["verdict"] = "shortest"
                best, current = option, got
                refine.hold_lts45(ctx, got)
            elif refine.charged_m(got, ctx) >= refine.charged_m(current, ctx):
                why = _guard_verdict(current, got, ctx, offroad)
                figures["verdict"] = why or "kept"
                if why is None:
                    best, current = option, got
            elif _guard_verdict(got, current, ctx, offroad) is None:
                # Longer on the map and less charged distance: the one kept so far is the
                # longer of the two as the worth rule reads them, and is calmer and worth it.
                figures["verdict"] = "not_calmer"
            else:
                figures["verdict"] = "kept"
                best, current = option, got
        return best, current

    best, current = weigh()
    # Why no middle route was weighed, for the answer (`middle_why`; round 10).
    no_middle: dict = {}
    if offroad:
        no_middle = {"why": "offroad"}
    elif not _same_route(best[0], own[0]):
        no_middle = {"why": "rung_kept"}
    else:
        # The router's own route kept over a ladder with nothing near it: one route between
        # is asked for and weighed with the rest (`_middle_route`). Not on an off-road ride,
        # whose own route is longer for the dirt it asked for. The route kept is the own
        # route where it is that route, whichever option brought it (`_same_route`).
        middle = _middle_route(
            own, own_read, [read(o) for o in options if o is not own], ctx, no_middle
        )
        if middle is not None:
            options.append(middle)
            best, current = weigh()
            if best is middle:
                added = middle[1]["exclude_locations"][len(own[1].get("exclude_locations") or []) :]
                ctx.kept_excludes = [*ctx.kept_excludes, *((e["lon"], e["lat"]) for e in added)]
    if best is not own and current is not None:
        # The busier position's route kept, on a ride that skips sidewalks: the same route
        # asked for off the sidewalk it brought, kept where the guard's own weighing takes it.
        off = _off_sidewalks(best, current, own_read, ctx)
        got = read(off) if off is not None else None
        if (
            got is not None
            and got.length_m <= own_read.length_m
            and _guard_worth(current, got, ctx, offroad)
        ):
            # The exclusions are kept for the ice rounds' asks (`Context.kept_excludes`); the
            # main search does not ask with them (its rounds set their own), and stays off
            # that sidewalk by the ride's own sidewalk price (`presets.sidewalk_weight`).
            added = off[1]["exclude_locations"][len(best[1].get("exclude_locations") or []) :]
            ctx.kept_excludes = [*ctx.kept_excludes, *((e["lon"], e["lat"]) for e in added)]
            best = off
            routes.append({**_guard_figures(off, got, ctx), "verdict": "off_sidewalk"})
    if said is not None:
        said["kept_at"] = best[4]
        if middle is not None:
            said["middle"] = "kept" if best is middle else "weighed"
        else:
            # No route between was weighed, and why (round 10: rounds 8 and 9 could not
            # tell "none qualified" from "the ask never ran").
            said["middle"] = "none"
        if "why" in no_middle:
            said["middle_why"] = no_middle["why"]
        if "gap_m" in no_middle:
            # The gap below the own route that was read, asked or not.
            said["middle_gap_m"] = no_middle["gap_m"]
    return best


def _same_route(one: dict, other: dict) -> bool:
    """Whether two trips are the same route: every leg drawn, the same legs' shapes, and the
    same length as the router gives it (to the metre: its lengths are km to three places, so
    under half a metre apart is the same figure, not a tolerance). The router answers the
    same route at more than one slider position, each as its own option."""

    def shapes(trip: dict) -> list:
        return [leg.get("shape") for leg in trip.get("legs") or []]

    drawn = shapes(one)
    return one is other or (
        bool(drawn)
        and all(drawn)
        and drawn == shapes(other)
        and abs(_trip_length_m(one) - _trip_length_m(other)) < 0.5
    )


# The direct guard's middle route (round 9; the r8 panel of 2026-12-11, E-bike 1 and 3).
# The guard's shorter routes are the router's at busier slider positions, and the router's
# answers jump: Tenleytown to Georgetown downhill on an E-bike was the position-10 route
# (4.41 mi with 518 m of LTS 4) or the router's own (5.46 mi, out to Rock Creek Trail and
# back); positions 15, 20 and 40 all returned the own route, so the 4.52 mi street route the
# same plan rides uphill was never weighed, and the own route was kept as worth its miles
# over the only other one there was. Where the own route is kept and is GUARD_MIDDLE_GAP_M
# or more longer than the nearest shorter route read, the plan's own request is asked once
# more with points along the own route's longest stretch off that shorter route excluded
# (its detour), and the answer is weighed with the others by the same rule (`_guard_verdict`):
# kept only where it is calmer than the shorter ones and worth its miles, and the own route
# stays where it is worth its miles over the middle one too. A price decides, never the ask.
# One router call and one reading, inside the late deadline, and none with less than
# FIT_MIN_S left. GUARD_MIDDLE_GAP_M: half a mile, our default, unmeasured (a gap shorter
# than that hides no route worth a call). 0 turns it off.
#
# Round 10 (the r9 panel of 2026-12-11, E-bike 1): it was asked on none of 208 plans, though
# eight had the own route kept half a mile or more past the nearest shorter one. The ask ran
# only where the option kept was the router's own (`best is own`), and on each of the eight
# a busier position had answered the own route again: of two options with the same route
# the one listed first is kept, and the own is listed last. The test is now the route
# (`_same_route`), and every way out of the ask says why on the answer
# (`calm_search.direct_guard.middle_why`): `offroad`, `rung_kept` (a shorter route was kept),
# `off` (GUARD_MIDDLE_GAP_M is 0), `no_gap` (with `middle_gap_m`, the gap there was),
# `no_run` (the own route has no stretch off the shorter one), `no_points` (none of it clear
# of the plan's own points), `time` (under FIT_MIN_S left), `refused` (the router had no
# route), `router` (it did not answer in time) and `not_shorter` (its route is the own
# route again, or longer).
GUARD_MIDDLE_GAP_M = 1609.344 / 2


def _middle_route(
    own: tuple, own_read, shorter_reads: list, ctx, why: dict | None = None
) -> tuple | None:
    """The plan's own request asked with the own route's detour excluded, as a route for
    `_worth_first` to weigh (GUARD_MIDDLE_GAP_M); None where the ladder left no such gap,
    there is no stretch to exclude, or the router has no other route or no time for it.
    `why`: filled with the reason for a None (`why`) and the gap read (`gap_m`)."""
    from . import fit_round, refine

    why = {} if why is None else why

    def none(reason: str) -> None:
        why["why"] = reason
        return None

    if not GUARD_MIDDLE_GAP_M:
        return none("off")
    below = max(
        (r for r in shorter_reads if r is not None and r.length_m < own_read.length_m),
        key=lambda r: r.length_m,
        default=None,
    )
    if below is not None:
        why["gap_m"] = round(own_read.length_m - below.length_m, 1)
    if below is None or own_read.length_m - below.length_m < GUARD_MIDDLE_GAP_M:
        return none("no_gap")
    ridden = Ridden(below.pieces)
    pieces = own_read.pieces
    runs = fit_round._runs(pieces, lambda i: not ridden.has(pieces[i]))
    if not runs:
        return none("no_run")
    longest = max(runs, key=lambda run: sum(float(pieces[i].metres) for i in run))
    points = fit_round.exclusion_points(
        fit_round.Found(pieces, runs=[longest]), "through", ctx.points
    )
    if not points:
        return none("no_points")
    late = refine.late_deadline(ctx)
    if late.at - clock() < FIT_MIN_S:
        _skipped_for_time()
        return none("time")
    asked = {k: v for k, v in own[1].items() if k != "alternates"}
    asked["exclude_locations"] = [
        *(asked.get("exclude_locations") or []),
        *({"lon": lon, "lat": lat} for lon, lat in points),
    ]
    try:
        answer = _call(
            ctx.variant, "route", asked,
            Deadline(late.at, min(ctx.deadline.per_call_s, 30)),
        )  # fmt: skip
    except PlanCancelled:
        raise
    except RouterRefused:
        return none("refused")
    except (DeadlineExceeded, RouterUnavailable):
        return none("router")
    found = answer.get("trip") or {}
    if not found.get("legs"):
        return none("refused")
    if _trip_length_m(found) >= _trip_length_m(own[0]):
        # No other route, or a longer one: the guard looks for a shorter route to weigh.
        return none("not_shorter")
    return (found, asked, own[2], own[3], own[4])


def _off_sidewalks(kept: tuple, read, own_read, ctx) -> tuple | None:
    """The direct guard's kept route asked for once more with its long sidewalk runs left out
    (`exclude_locations` at points along them, `fit_round.exclusion_points`: about 40 m apart
    and clear of the plan's own points, so the ride can still arrive by one), as a route for
    `_worth_first` to weigh: None where the ride does not skip sidewalks, the route brought
    none, or the router has no such route or no time for it.

    Only on a ride that ranks a sidewalk longer than a connector as Avoid (Fast, Group Ride
    and a ride planned over 15 mph, `presets.sidewalk_weight`; the owner, 2026-12-10: "Fast
    and group rides skip them"; Tandem stays with the calm types, 2026-12-11,
    `presets.TANDEM_SKIPS_SIDEWALKS`), and only where the kept route rides more such sidewalk than
    the router's own did: the guard's shorter routes are the router's at busier slider
    positions, whose costing takes the sidewalk beside an arterial, and no step after the
    guard looks for the way off it (below the top the search asks only round red crossings).
    The all-types review of 2026-12-10, A3: Group Ride, Laurel to College Park, was moved to
    the route at position 30 and with it onto 384 m of sidewalk beside Ammendale Rd, where
    Road Bike and E-bike ride 111 m of LTS 4 in the road's bike lane; weighing the sidewalk
    as Avoid (#1627) chose between the routes found and found no third. A calm ride keeps the
    sidewalk the router chose beside a busy road, as the map prices it for them.

    No new number: the run test is `sidewalk_rules.CONNECTOR_M`, the choice `_guard_worth`'s.
    Cost: one router call and one reading, on those plans alone."""
    from . import fit_round, refine

    brought_m = sidewalk_rules.longer_than_connectors_m(read.pieces)
    if brought_m <= sidewalk_rules.longer_than_connectors_m(own_read.pieces):
        return None
    flat_kmh = refine.flat_speed_ms(kept[3] or ctx.costing) * 3.6
    if not presets.sidewalk_weight(ctx.exposure, flat_kmh):
        return None
    runs = [
        run
        for run in sidewalk_rules._runs(read.pieces)
        if sum(float(read.pieces[i].metres) for i in run) > sidewalk_rules.CONNECTOR_M
    ]
    found = fit_round.Found(read.pieces, runs=runs)
    points = fit_round.exclusion_points(found, "through", ctx.points)
    if not points:
        return None
    # Inside the late deadline, as its reading is (`refine.late_deadline`), keeping the
    # answer's reserve.
    late = refine.late_deadline(ctx)
    if late.at - clock() < FIT_MIN_S:
        _skipped_for_time()
        return None
    asked = {k: v for k, v in kept[1].items() if k != "alternates"}
    asked["exclude_locations"] = [
        *(asked.get("exclude_locations") or []),
        *({"lon": lon, "lat": lat} for lon, lat in points),
    ]
    try:
        answer = _call(
            ctx.variant, "route", asked,
            Deadline(late.at, min(ctx.deadline.per_call_s, 30)),
        )  # fmt: skip
    except PlanCancelled:
        raise
    except (RouterRefused, DeadlineExceeded, RouterUnavailable):
        return None
    off = answer.get("trip") or {}
    if not off.get("legs"):
        return None
    return (off, asked, kept[2], kept[3], kept[4])


def _past_target(fit: tuple | None, past: list[tuple], ceiling_m: float, ctx) -> tuple:
    """Which first route a plan keeps where the router's own route is past the rider's
    target distance (OWNER-DECISIONS 267, 268, 271), from `_fit_target`'s:
    - where one fits, the route past the target (within the ceiling) that is calmer
      and worth its miles over it (`refine.better`, whose diminishing-returns bar is
      the stricter one past the target), else the one that fits;
    - where none fits (267, "Least-stress route, flagged"), the least stressful within
      the ceiling, in the order of 258-262 (`refine.calmer`, then the shorter), else,
      none being within the ceiling, the least stressful of all those found, in the
      same order (OWNER-DECISIONS 298(2), "Calmest found, flagged (Recommended)": it
      amends the shortest, as first built), flagged with how far over the target it is.
    A route that cannot be read in time is not chosen; where none can be, the shortest.
    Each is read inside the late deadline (`refine.late_deadline`, combined correctness
    review S3), keeping the answer's reserve."""
    from . import refine

    within = sorted(
        (o for o in past if _trip_length_m(o[0]) <= ceiling_m), key=lambda o: _trip_length_m(o[0])
    )
    late = refine.late_deadline(ctx)

    def read(option: tuple):
        try:
            got = refine.analyse(option[0], dataclasses.replace(ctx, costing=option[3]), late)
        except (DeadlineExceeded, RouterUnavailable):
            return None
        return got if got is not None and got.events is not None else None

    if fit is not None:
        current = read(fit) if within else None
        if current is None:
            return fit
        best = fit
        for option in within:
            got = read(option)
            if got is not None and refine.better(got, current, ctx):
                best, current = option, got
        return best
    if not within:
        within = sorted(past, key=lambda o: _trip_length_m(o[0]))
    best, current = within[0], None
    for option in within:
        got = read(option)
        if got is None:
            continue
        if current is None or refine.calmer(got, current, ctx):
            best, current = option, got
    return best


def target_fields(final_m: float, target_m: float | None, ceiling_m: float | None) -> dict:
    """What the answer says of the distance at the top of the slider (OWNER-DECISIONS
    271): the rider's target and whether they set one, the ceiling, whether the route
    is within the target, and how far over it it is (0 within it; None without one)."""
    over = None if target_m is None else round(max(final_m - target_m, 0.0), 1)
    return {
        "target_distance_m": round(target_m, 1) if target_m is not None else None,
        "target_distance_set": target_m is not None,
        "ceiling_m": round(ceiling_m, 1) if ceiling_m is not None else None,
        "fits": None if target_m is None else final_m <= target_m,
        "over_target_m": over,
    }


ZOO_NOTE = (
    "This point is inside the National Zoo, where bicycles are not ridden beyond the "
    "bike racks by the Harvard Street entrance. The route goes to the racks."
)


def move_zoo_points(points: list[list[float]]) -> tuple[list[list[float]], list[dict]]:
    """A trip point inside the Zoo is moved to its bike racks: a route to the
    Zoo ends at the racks (OWNER-DECISIONS 291(4)). Returns the points and, for
    each one moved, what the answer reports (`moved_points`)."""
    out: list[list[float]] = []
    moved: list[dict] = []
    for index, (lon, lat) in enumerate(points):
        target = zoo.redirect(lon, lat)
        if target is None:
            out.append([lon, lat])
            continue
        out.append([target[0], target[1]])
        moved.append(
            {
                "index": index,
                "asked": [round(lon, 6), round(lat, 6)],
                "routed": [round(target[0], 6), round(target[1], 6)],
                "reason": "zoo_racks",
                "note": ZOO_NOTE,
            }
        )
    return out, moved


# A trip point inside a closed site (a military area or a secured federal compound, whose roads
# the rebuild closes to bicycles) goes to the site's nearest gate, and the answer says so (the
# owner, 2026-11-12: "route them to the gate and they can figure it out themselves", then "That
# works for me"; `routemaker.restricted_sites`). Short, as Ride and Go text is translated.
RESTRICTED_NOTES = {
    "start": "Restricted site. Route starts at the gate.",
    "end": "Restricted site. Route ends at the gate.",
    "stop": "Restricted site. Route goes to the gate.",
}


def restricted_note(index: int, last: int, loop: bool = False) -> str:
    """What the answer says of a point moved to a gate, by where the point is in the trip: on a
    loop the last point asked is a turnaround, not the end."""
    which = "start" if index == 0 else "end" if index == last and not loop else "stop"
    return t(RESTRICTED_NOTES[which])


def move_restricted_points(
    points: list[list[float]],
    skip: set[int] | frozenset[int] = frozenset(),
    loop: bool = False,
) -> tuple[list[list[float]], list[dict]]:
    """A trip point inside a closed site is moved to its nearest gate (`restricted_sites.redirect`).
    `skip` are points not to move: one already moved, or a ride's re-plan's start (the rider).
    Not moved either: a point that would land where the point before it is routed (two
    buildings on one campus with one nearest gate), which would plan a trip of nothing; it is
    routed as asked, as before. Returns the points and, for each one moved, what the answer
    reports (`moved_points`)."""
    out: list[list[float]] = []
    moved: list[dict] = []
    last = len(points) - 1
    for index, point in enumerate(points):
        lon, lat = point[0], point[1]
        found = None if index in skip else restricted_sites.redirect(lon, lat)
        gate = None if found is None else [found[1][0], found[1][1]]
        if gate is None or (out and out[-1][:2] == gate):
            out.append(list(point))
            continue
        out.append(gate)
        moved.append(
            {
                "index": index,
                "asked": [round(lon, 6), round(lat, 6)],
                "routed": [round(gate[0], 6), round(gate[1], 6)],
                "reason": "restricted_gate",
                "note": restricted_note(index, last, loop),
            }
        )
    return out, moved


# A stop or the end on a road not open to the public (the owner, 2026-10-29: "It would only be
# routed to if there's a destination that would use those roads. Basically when you set a
# destination: This end point is not typically open to the public, make sure you're authorized
# to go here."). Such roads stay routable as a destination; one the route only passes along
# says nothing. The reasons are `segment.bike_access_reason`'s (core.segment_info.ACCESS_WORDS):
# private or no public access (an `access` or `vehicle` of no, private, permit, restricted or
# military, or `bicycle=private`), a military or secure site, and a farm or forest track with
# no sign it is public.
NOT_PUBLIC_REASONS = ("private", "military", "secured", "track", "gated")
NOT_PUBLIC_NOTE = (
    "This end point is not typically open to the public, make sure you're authorized to go here."
)


def not_public_ends(pieces: list[Piece], leg_runs: list, count: int) -> list[dict]:
    """The `point_notes` of the stops and the end whose leg finishes on a road not open to the
    public (NOT_PUBLIC_REASONS): each {index, reason, note}, `index` the point's in the rider's
    `count` points (leg k ends at point k + 1). The start is not one: it is not a destination.
    An untraced leg says nothing."""
    ends: dict[int, int] = {}
    for k, run in enumerate(leg_runs):
        if k + 1 >= count or not isinstance(run, tuple) or run[1] <= run[0]:
            continue
        way = pieces[run[1] - 1].way_id
        if way:
            ends[k + 1] = way
    if not ends:
        return []
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    try:
        if not segment_info.has_columns(schema, "bike_access_reason"):
            return []
        with plan_cursor() as cursor:
            cursor.execute(
                f"SELECT DISTINCT osm_way_id FROM {schema}.segment "
                "WHERE osm_way_id = ANY(%s) AND bike_access_reason = ANY(%s)",
                [sorted(set(ends.values())), list(NOT_PUBLIC_REASONS)],
            )
            closed = {int(row[0]) for row in cursor.fetchall()}
    except Exception:  # noqa: BLE001 - a route is answered without its end notes
        logger.warning("the not-public end roads could not be read", exc_info=True)
        _skipped_for_time()
        return []
    return [
        {"index": index, "reason": "not_public", "note": t(NOT_PUBLIC_NOTE)}
        for index, way in sorted(ends.items())
        if way in closed
    ]


# A stop the bike cannot be ridden to the door of (the owner, 2026-10-17: "There are some
# cases where people could mark stops on a bike trip that should have a dismount like the
# MLK or FDR memorial. In those cases, we should let them route there, but switch to walk
# mode. You're almost always able to portage your bike."): where the ride ends farther than
# WALK_IN_MIN_M from the point the rider put, the walk from the ride's end to it, on foot,
# is answered beside the route (`walk_in`), up to WALK_IN_MAX_M. Below the minimum the
# rider is there; past the maximum the walk is not the last few steps, and is not offered.
# 60 m (about 200 ft): a geocoded address or a map tap often sits 25-60 m off the street,
# and that is not a walk.
WALK_IN_MIN_M = 60.0
WALK_IN_MAX_M = 800.0
WALK_IN_SPEED_KMH = 4.8  # bikeshare.WALK_SPEED_KMH: walking beside a bike
# The least of the budget a walk-in may start with; it is a few hundred metres on foot.
WALK_IN_MIN_LEFT_S = 1.0
# The most one walk-in call may take, so a slow one leaves the candidates their time.
WALK_IN_CALL_S = 2.0
# A walk-in is offered only where it is worth walking (the r5 panel of 2026-12-11, Cargo 4:
# Fells Point to Druid Hill Park walked 668 m back along the trail just ridden to end 35 m
# nearer the point): no longer than WALK_IN_GAP_RATIO times the straight gap it closes plus
# WALK_IN_GAP_ADD_M (the reviewer's figures), and ending at most WALK_IN_LEFT_SHARE of that
# gap from the point (it closes at least half of it). Our defaults, unmeasured.
WALK_IN_GAP_RATIO = 3.0
WALK_IN_GAP_ADD_M = 100.0
WALK_IN_LEFT_SHARE = 0.5


def walk_worth_it(walk: dict, gap_m: float, asked: list[float], to_point: bool) -> bool:
    """Whether a walk-in (`walk_leg`) closing a straight gap of `gap_m` to `asked` is worth
    offering (`WALK_IN_GAP_RATIO`, `WALK_IN_GAP_ADD_M`, `WALK_IN_LEFT_SHARE`); `to_point`:
    the walk ends at `asked` (the destination's), else starts there (the start's)."""
    if walk["distance_m"] > WALK_IN_GAP_RATIO * gap_m + WALK_IN_GAP_ADD_M:
        return False
    line = walk["geometry"]["coordinates"]
    at = line[-1] if to_point else line[0]
    return haversine(Point(*at[:2]), Point(*asked[:2])) <= WALK_IN_LEFT_SHARE * gap_m


# A walk past a busy stretch (`novice_walks`) prefers sidewalks and footpaths to the
# road's own edge by this factor (Valhalla's `sidewalk_factor` and `walkway_factor`): a
# sidewalk mapped as its own way is only reached by crossing to it, which a walk that
# starts on the road would otherwise not do.
WALKWAY_PREFERENCE = 0.5


def walk_leg(
    a: list[float],
    b: list[float],
    deadline: Deadline,
    prefer_walkways: bool = False,
    closures: tuple[list, list] = ([], []),
) -> dict | None:
    """The walk from `a` to `b` on the standard graph's pedestrian costing, as the answer
    carries it, or None where there is none on foot, it is too long, or no time is left.
    `prefer_walkways`: keep to sidewalks and paths where there are (`WALKWAY_PREFERENCE`).
    `closures`: (the rings to leave out, those kept where the walk is refused with them), the
    plan's on foot (`foot_closures`), as a transit trip's and a run's walks leave them out
    (review 2026-12-02, R9: a Novice walk and a walk-in were drawn through a closure)."""
    if deadline.at - clock() < WALK_IN_MIN_LEFT_S:
        return None
    # Walking beside a bike: never up a flight of steps where a step-free way is near
    # (2026-11-02, with Avoid stairs; a bike is carried up stairs).
    pedestrian: dict = walk_turns.step_free({"walking_speed": WALK_IN_SPEED_KMH})
    if prefer_walkways:
        pedestrian["sidewalk_factor"] = WALKWAY_PREFERENCE
        pedestrian["walkway_factor"] = WALKWAY_PREFERENCE
    # Its maneuvers; the router's own way, not priced among others (`walk_pricing`): a walk-in
    # or a walk past a busy stretch is a few hundred metres, checked inside a small budget,
    # and a longer way round could fail the checks the router's own way passes.
    payload = walk_turns.directions(
        {
            # Neither end in the tunnel under a DC circle park, as a ride's stops (the second
            # 2026-11-08 hunt, P7).
            "locations": [
                {"lon": p[0], "lat": p[1], "type": "break", **circle_park_filter(p[0], p[1])}
                for p in (a, b)
            ],
            "costing": "pedestrian",
            "costing_options": {"pedestrian": pedestrian},
            "units": "kilometers",
        }
    )
    payload.pop("alternates", None)
    payload.pop("elevation_interval", None)
    exclude, keep = closures
    if exclude:
        payload["exclude_polygons"] = list(exclude)
    capped = Deadline(deadline.at, min(deadline.per_call_s, WALK_IN_CALL_S))
    try:
        answer = _call(Variant.STANDARD.value, "route", payload, capped)
    except RouterRefused as refusal:
        if len(exclude) > len(keep):
            # No walk round them (or an end inside one's strip): asked again with only the roads
            # the rider marked closed left out, as a transit trip's walks are (`transit`).
            return walk_leg(a, b, deadline, prefer_walkways, (keep, keep))
        if refusal.code not in NO_PATH_CODES | NO_EDGE_CODES:
            logger.warning("a walk-in was refused: %s", refusal)
        return None
    except PlanCancelled:
        return None
    except DeadlineExceeded:
        if len(exclude) > len(keep):
            # A walk round the closures can take the router longer than its call allows: asked
            # again as a refusal is, while the walk's time lasts (`walk_leg` checks it).
            return walk_leg(a, b, deadline, prefer_walkways, (keep, keep))
        return None
    except RouterUnavailable:
        return None
    legs = (answer.get("trip") or {}).get("legs") or []
    if not legs:
        return None
    leg = legs[0]
    metres = float((leg.get("summary") or {}).get("length", 0.0)) * 1000.0
    if metres > WALK_IN_MAX_M:
        return None
    shape = decode_polyline6(leg.get("shape", ""))
    return {
        "geometry": {
            "type": "LineString",
            "coordinates": [[round(lon, 6), round(lat, 6)] for lon, lat in shape],
        },
        "distance_m": round(metres, 1),
        "duration_s": round(float((leg.get("summary") or {}).get("time", 0.0)), 1),
        # Its turns, for turn-by-turn on foot (2026-11-02).
        "turns": walk_turns.turns_of(leg, shape),
    }


# The least time left for one more router call in pricing a walk (`walk_asker`): a trace or a
# `/locate` of a short walk. With less, the walk is taken as the router gave it.
WALK_PRICE_MIN_LEFT_S = 0.5
# The most one walk's pricing may take in all (its traces and its `/locate`), and any one of
# its calls: a short walk's trace is tens of milliseconds, so a slow router costs a walk its
# pricing, never the plan its time.
WALK_PRICE_BUDGET_S = 1.5
WALK_PRICE_CALL_S = 1.0


def walk_asker(deadline: Deadline, variant: str = Variant.STANDARD.value):
    """The router, as `walk_pricing` asks it (`walk_pricing.Ask`): its answer, or None where it
    refused, could not be reached or no time is left, so a walk is never lost to its pricing.
    All its calls together are held to WALK_PRICE_BUDGET_S from now, within `deadline`."""

    budget = Deadline(
        min(deadline.at, clock() + WALK_PRICE_BUDGET_S),
        min(deadline.per_call_s, WALK_PRICE_CALL_S),
    )

    def ask(action: str, payload: dict):
        if budget.at - clock() < WALK_PRICE_MIN_LEFT_S:
            return None
        try:
            return _call(variant, action, payload, budget)
        except (RouterRefused, RouterUnavailable, DeadlineExceeded) as error:
            logger.info("a walk's %s was not answered: %s", action, error)
            return None

    return ask


# What a walk beside a busy road may be on (`walk_roadside_m`): Valhalla's uses that are
# not a carriageway, and the road classes a walk may follow without a sidewalk.
WALKWAY_USES = frozenset(
    {
        "footway",
        "sidewalk",
        "path",
        "pedestrian",
        "cycleway",
        "pedestrian_crossing",
        "steps",
        "mountain_bike",
        "bridleway",
        "living_street",
        "elevator",
    }
)
MAIN_ROAD_CLASSES = frozenset(
    {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified"}
)
# How far from the walk's line its map-snap fallback may look for an edge: the walk is the
# router's own line, so it lies on the graph, and a small radius keeps it from snapping a
# carriageway walk onto a separately mapped sidewalk beside it, or the other way round.
WALK_SNAP_RADIUS_M = 10


def walk_roadside_m(line: list, deadline: Deadline) -> float | None:
    """The metres of a walk (`walk_leg`'s line) along a main road's carriageway with no
    sidewalk mapped on it, as the standard graph's pedestrian costing traces it; None
    where it cannot be traced or no time is left (`novice_walks`: such a walk is not
    offered)."""
    if len(line) < 2 or deadline.at - clock() < WALK_IN_MIN_LEFT_S:
        return None
    payload = {
        "shape": [{"lon": p[0], "lat": p[1]} for p in line],
        "shape_match": "edge_walk",
        "costing": "pedestrian",
        "costing_options": {"pedestrian": {"walking_speed": WALK_IN_SPEED_KMH}},
        "filters": {
            "attributes": ["edge.length", "edge.use", "edge.road_class", "edge.sidewalk"],
            "action": "include",
        },
        "units": "kilometers",
    }
    # By edge walk, and where that is refused by map snap held to WALK_SNAP_RADIUS_M, as
    # `trace_leg` falls back (audit round 3, R6): without it a walk the edge walk could not
    # follow was quietly not offered. Both are held to the walk check's own deadline.
    answer = None
    snap = {"shape_match": "map_snap", "trace_options": {"search_radius": WALK_SNAP_RADIUS_M}}
    for extra in ({}, snap):
        try:
            answer = _call(
                Variant.STANDARD.value,
                "trace_attributes",
                {**payload, **extra},
                Deadline(deadline.at, min(deadline.per_call_s, WALK_IN_CALL_S)),
            )
            break
        except RouterRefused as refusal:
            logger.info("walk trace %s refused: %s", extra.get("shape_match", "edge_walk"), refusal)
        except (DeadlineExceeded, RouterUnavailable):
            return None
    if answer is None:
        return None
    edges = answer.get("edges") or []
    if not edges:
        return None
    metres = 0.0
    for edge in edges:
        if str(edge.get("use") or "") in WALKWAY_USES:
            continue
        if str(edge.get("road_class") or "") not in MAIN_ROAD_CLASSES:
            continue
        if str(edge.get("sidewalk") or "none") in ("left", "right", "both"):
            continue
        metres += float(edge.get("length") or 0.0) * 1000.0
    return round(metres, 1)


def foot_closures(points: list, when: str, dials: Dials):
    """A plan's walks' closures (`walk_leg`), read once and only when first asked: (the rings
    to leave out on foot, the rider's marked roads among them, kept where a walk is refused
    with the rest), as `work_zones.foot_zones` gives a run's and a transit trip's walks. None
    to leave out where they cannot be read: a walk is never lost to them."""
    found: list = []

    def closures() -> tuple[list, list]:
        if not found:
            try:
                zones, exclude = work_zones.foot_zones(
                    points,
                    when,
                    at=dials.zones_at,
                    blocked_lines=dials.blocked,
                    bypass=dials.closure_bypass,
                    now_only=dials.closures_now,
                )
                keep = zones.blocked if zones is not None else exclude
                found.append((list(exclude), list(keep)))
            except Exception:  # noqa: BLE001 - the walk is still answered
                logger.warning("the closures on foot could not be read", exc_info=True)
                found.append(([], []))
        return found[0]

    return closures


def walk_in(
    asked_start: list[float] | None,
    asked_end: list[float] | None,
    line: list,
    deadline: Deadline,
    closures=lambda: ([], []),
    end_walk: dict | None = None,
    start_walk: dict | None = None,
) -> dict | None:
    """The walks at either end of a route whose ride stops short of the point asked
    (`WALK_IN_MIN_M`): from the start asked to where the ride begins, and from where it
    ends to the end asked. None where neither end needs one. A point the planner moved
    (the Zoo's racks) is passed as None: the route goes where it was moved to. `closures`:
    the plan's on foot (`walk_leg`), asked for only where a walk is. `end_walk`: the walk
    already found from where the ride ends (`pass_walk_end`'s, which cut the ride there),
    used as the end's walk rather than asked again, so a ride stopped short for it is never
    answered without it when the plan's time has run low since. `start_walk`: the same at
    the start (`pass_walk_start`'s)."""
    if len(line) < 2:
        return None
    found: dict[str, dict | None] = {"start": None, "end": None}
    for key, asked, ride_end, a_to_b in (
        ("start", asked_start, line[0], False),
        ("end", asked_end, line[-1], True),
    ):
        if asked is None:
            continue
        gap = haversine(Point(*asked[:2]), Point(*ride_end[:2]))
        if gap < WALK_IN_MIN_M:
            continue
        if a_to_b and end_walk is not None:
            # Already found, and found worth walking, from this very ride end.
            found[key] = {**end_walk, "to": "your destination"}
            continue
        if not a_to_b and start_walk is not None:
            found[key] = {**start_walk, "to": "the route"}
            continue
        a, b = (list(ride_end), list(asked)) if a_to_b else (list(asked), list(ride_end))
        leg = walk_leg(a, b, deadline, closures=closures())
        if leg is not None and walk_worth_it(leg, gap, asked, a_to_b):
            found[key] = {**leg, "to": "your destination" if a_to_b else "the route"}
    return found if any(found.values()) else None


# Where a route passes near its destination and then rides on round to reach it, stopping at
# the pass and walking in is weighed by time (`pass_walk_end`; the r5 panel of 2026-12-11,
# E-bike 4: Venice to Payne Park passed 255 m from the park, then rode 1.8 km more round to a
# path the e-bike graph reaches only from the far side). The pass is within PASS_WALK_M of the
# point (the reviewer's figure), the ride after it at least PASS_RIDE_RATIO times that and
# PASS_MIN_SAVED_M more than it: our defaults, unmeasured. The walk is taken only where it is
# quicker than the ride it replaces and is itself worth walking (`walk_worth_it`).
PASS_WALK_M = 300.0
PASS_RIDE_RATIO = 3.0
PASS_MIN_SAVED_M = 200.0


def trim_leg_end(leg: dict, k: int, shape: list, along: list[float]) -> dict:
    """`leg` ending at its shape's vertex `k` (`along`: metres to each vertex): its length,
    time and cost by the share kept, its elevations to there, its maneuvers to there with
    an arrival at `k`."""
    from .dedodge import encode_polyline6

    total = along[-1] or 1.0
    share = along[k] / total
    summary = dict(leg.get("summary") or {})
    for key in ("length", "time", "cost"):
        if key in summary:
            summary[key] = float(summary[key]) * share
    out = {**leg, "shape": encode_polyline6(shape[: k + 1]), "summary": summary}
    heights = leg.get("elevation")
    if heights:
        # The router's samples are every ELEVATION_INTERVAL_M of its own length.
        kept_m = float(summary.get("length", 0.0)) * 1000.0
        out["elevation"] = list(heights[: int(kept_m // ELEVATION_INTERVAL_M) + 1])
    kept = [dict(m) for m in leg.get("maneuvers") or [] if int(m.get("begin_shape_index", 0)) < k]
    if kept:
        kept[-1]["end_shape_index"] = min(int(kept[-1].get("end_shape_index", k)), k)
        out["maneuvers"] = [
            *kept,
            {"type": 4, "length": 0.0, "time": 0.0, "begin_shape_index": k, "end_shape_index": k},
        ]
    return out


def pass_walk_end(
    trip: dict,
    asked: list[float],
    deadline: Deadline,
    closures=lambda: ([], []),
    said: dict | None = None,
) -> tuple[dict, dict] | None:
    """`trip` stopped where its last leg passes nearest the destination asked (`PASS_WALK_M`,
    `PASS_RIDE_RATIO`, `PASS_MIN_SAVED_M`), where walking in from there (`walk_leg`) is
    quicker than riding the rest and worth walking (`walk_worth_it`), with that walk (the
    answer's walk-in, `walk_in`'s `end_walk`); None where it is not, or no walk is found in
    the time. One walk asked at most, inside `walk_leg`'s own cap.

    Round 10 (the r9 panel of 2026-12-11, Cargo 2). `said`: filled with the figures of the
    pass weighed (`cut_m` ridden less, `gap_m`, `ride_s`, and `walk_s`, `walk_m` where a
    walk was found) and, where the ride was not cut, why (`refused`: `no_walk`, `not_worth`,
    `slower`), for the answer (`end_pass`), as the start's pass has had since round 9
    (`pass_walk_start`): this one returned None with no word. Reporting only: which pass is
    cut is unchanged."""
    legs = trip.get("legs") or []
    if not legs or legs[-1].get("drawn"):
        return None
    leg = legs[-1]
    shape = decode_polyline6(leg.get("shape", ""))
    if len(shape) < 3:
        return None
    along = [0.0]
    for a, b in zip(shape, shape[1:], strict=False):
        along.append(along[-1] + haversine_lonlat(a, b))
    total = along[-1]
    best, best_gap = None, None
    for k in range(1, len(shape) - 1):
        gap = haversine(Point(*shape[k][:2]), Point(*asked[:2]))
        rest = total - along[k]
        if (
            gap <= PASS_WALK_M
            and rest >= PASS_RIDE_RATIO * gap
            and rest - gap >= PASS_MIN_SAVED_M
            and (best_gap is None or gap < best_gap)
        ):
            best, best_gap = k, gap
    if best is None:
        return None
    rest_s = float((leg.get("summary") or {}).get("time", 0.0)) * (total - along[best]) / total
    figures = {
        "cut_m": round(total - along[best]),
        "gap_m": round(best_gap),
        "ride_s": round(rest_s, 1),
    }

    def refused(why: str, walk: dict | None = None) -> None:
        if said is not None:
            said.update(figures, refused=why)
            if walk is not None:
                said.update(
                    walk_s=round(float(walk["duration_s"]), 1),
                    walk_m=round(float(walk["distance_m"])),
                )

    walk = walk_leg(list(shape[best][:2]), list(asked[:2]), deadline, closures=closures())
    if walk is None:
        return refused("no_walk")
    if not walk_worth_it(walk, best_gap, asked, True):
        return refused("not_worth", walk)
    if walk["duration_s"] >= rest_s:
        return refused("slower", walk)
    trimmed = trim_leg_end(leg, best, shape, along)
    summary = dict(trip.get("summary") or {})
    for key in ("length", "time", "cost"):
        if key in summary:
            summary[key] = (
                float(summary[key])
                - float((leg.get("summary") or {}).get(key, 0.0))
                + float(trimmed["summary"].get(key, 0.0))
            )
    if said is not None:
        said.update(
            figures,
            walk_s=round(float(walk["duration_s"]), 1),
            walk_m=round(float(walk["distance_m"])),
            refused=None,
        )
    return {**trip, "legs": [*legs[:-1], trimmed], "summary": summary}, walk


def trim_leg_start(leg: dict, k: int, shape: list, along: list[float]) -> dict:
    """`leg` beginning at its shape's vertex `k` (`along`: metres to each vertex), as
    `trim_leg_end` ends one: its length, time and cost by the share kept, its elevations
    from there, its maneuvers from there with their shape indices moved down by `k`."""
    from .dedodge import encode_polyline6

    total = along[-1] or 1.0
    share = (total - along[k]) / total
    summary = dict(leg.get("summary") or {})
    for key in ("length", "time", "cost"):
        if key in summary:
            summary[key] = float(summary[key]) * share
    out = {**leg, "shape": encode_polyline6(shape[k:]), "summary": summary}
    heights = leg.get("elevation")
    if heights:
        # The router's samples are every ELEVATION_INTERVAL_M of its own length.
        out["elevation"] = list(heights[int(along[k] // ELEVATION_INTERVAL_M) :])
    kept = [dict(m) for m in leg.get("maneuvers") or [] if int(m.get("end_shape_index", 0)) > k]
    if kept:
        for m in kept:
            m["begin_shape_index"] = max(0, int(m.get("begin_shape_index", 0)) - k)
            m["end_shape_index"] = max(0, int(m.get("end_shape_index", 0)) - k)
        out["maneuvers"] = kept
    return out


def pass_walk_start(
    trip: dict,
    asked: list[float],
    deadline: Deadline,
    closures=lambda: ([], []),
    said: dict | None = None,
) -> tuple[dict, dict, dict] | None:
    """`pass_walk_end` at the start: `trip` begun where its first leg comes back nearest the
    start asked after riding away from it, where walking there is quicker than riding round
    and worth walking, with that walk (`walk_in`'s `start_walk`) and the figures that decided
    it (`cut_m` ridden less, `gap_m`, `ride_s`, `walk_s`); None where it is not.

    The R7 panel of 2026-12-11, E-bike 3 (seen in r5 too): King St Metro to Rosslyn began on
    the station's one-way service road, whose exit turns away from the trip, rode about
    500 m out and back with a U-turn in a 10 m service stub, and came back past the start.
    The end has had this rule since the r5 panel (`pass_walk_end`); the same three lines
    decide here (PASS_WALK_M, PASS_RIDE_RATIO, PASS_MIN_SAVED_M: no new number), and the
    same tests of the walk (`walk_worth_it`, quicker than the ride it replaces). Every ride
    type but a Mass Ride.

    Round 9 (the r8 panel: the same start, unchanged, `start_cut` null and nothing to say
    why). The ride the walk replaces was timed as its share of the whole leg's time by
    length, so 500 m with four turns, a U-turn and a signal counted as 500 m of an 8.8 mi
    ride at its average speed. It is now timed by its own maneuvers where the router gave
    their times (`_head_s`). No new number. `said`: filled with the figures of the pass
    weighed and, where it was not taken, why (`refused`: `no_walk`, `not_worth`, `slower`),
    for the answer (`start_pass`).

    Round 10 (the r9 panel, Group Ride new 2: Vienna to Reston began with a 389 m walk of
    316.6 s in place of 752 m of riding, about 2.5 min slower door to door). Round 9 also
    added the plan's turn charge (`maneuver_penalty`, 30 s on Group Ride and Road Bike) to
    the ride for each of its turns. That charge is a ranking price, not time, and it was
    compared with the walk's real seconds: 752 m read as 6.0 min of riding and lost to a
    5.3 min walk. Like is now compared with like: the walk's seconds against the ride's own
    seconds as the router timed them, which hold what its turns really take. `ride_s` on the
    answer is that time.

    One walk asked at most, inside `walk_leg`'s own cap, and not at all where the straight
    line on foot (WALK_IN_SPEED_KMH) is already no quicker than the ride it would replace,
    so a route with a bend near its start costs nothing."""
    legs = trip.get("legs") or []
    if not legs or legs[0].get("drawn"):
        return None
    leg = legs[0]
    shape = decode_polyline6(leg.get("shape", ""))
    if len(shape) < 3:
        return None
    along = [0.0]
    for a, b in zip(shape, shape[1:], strict=False):
        along.append(along[-1] + haversine_lonlat(a, b))
    total = along[-1]
    if total <= 0:
        return None
    walk_ms = WALK_IN_SPEED_KMH / 3.6
    best, best_gap = None, None
    for k in range(1, len(shape) - 1):
        gap = haversine(Point(*shape[k][:2]), Point(*asked[:2]))
        head = along[k]
        if (
            gap <= PASS_WALK_M
            and head >= PASS_RIDE_RATIO * gap
            and head - gap >= PASS_MIN_SAVED_M
            and (best_gap is None or gap < best_gap)
            and gap / walk_ms < _head_s(leg, k, along)
        ):
            best, best_gap = k, gap
    if best is None:
        return None
    head_s = _head_s(leg, best, along)
    figures = {"cut_m": round(along[best]), "gap_m": round(best_gap), "ride_s": round(head_s, 1)}

    def refused(why: str, walk: dict | None = None) -> None:
        if said is not None:
            said.update(figures, refused=why)
            if walk is not None:
                said.update(
                    walk_s=round(float(walk["duration_s"]), 1),
                    walk_m=round(float(walk["distance_m"])),
                )

    walk = walk_leg(list(asked[:2]), list(shape[best][:2]), deadline, closures=closures())
    # A pass nearer than a walk-in is said from (WALK_IN_MIN_M) is where the rider stands:
    # the walk is still asked, so the ride begins only where there is a way on foot to it.
    if walk is None:
        return refused("no_walk")
    if not walk_worth_it(walk, max(best_gap, WALK_IN_MIN_M), asked, False):
        return refused("not_worth", walk)
    if walk["duration_s"] >= head_s:
        return refused("slower", walk)
    trimmed = trim_leg_start(leg, best, shape, along)
    summary = dict(trip.get("summary") or {})
    for key in ("length", "time", "cost"):
        if key in summary:
            summary[key] = (
                float(summary[key])
                - float((leg.get("summary") or {}).get(key, 0.0))
                + float(trimmed["summary"].get(key, 0.0))
            )
    cut = {**figures, "walk_s": round(float(walk["duration_s"]), 1)}
    if said is not None:
        said.update(cut, refused=None)
    return {**trip, "legs": [trimmed, *legs[1:]], "summary": summary}, walk, cut


def _head_s(leg: dict, k: int, along: list[float]) -> float:
    """The time riding `leg` from its start to its shape's vertex `k` takes, in seconds
    (`pass_walk_start`): the router's own times of the maneuvers that far (the one `k` falls
    in by its share of length), else, where the leg carries no maneuver times, the leg's
    time by the share of its length. Real seconds only, since it is compared with a walk's:
    no ranking charge for its turns (round 10)."""
    total = along[-1] or 1.0
    maneuvers = leg.get("maneuvers") or []
    if not maneuvers or not all("time" in m for m in maneuvers):
        return float((leg.get("summary") or {}).get("time", 0.0)) * along[k] / total
    ridden = 0.0
    for m in maneuvers:
        begin, end = int(m.get("begin_shape_index", 0)), int(m.get("end_shape_index", 0))
        if begin >= k:
            break
        span = along[min(end, len(along) - 1)] - along[begin]
        share = 1.0 if end <= k or span <= 0 else (along[k] - along[begin]) / span
        ridden += float(m["time"]) * share
    return ridden


def walk_in_for(offered: dict, answer: dict) -> dict | None:
    """The answer's walk-in on a route offered beside it (a candidate, the way round an
    Avoid-rated junction) whose ride starts and ends where the answer's does, so the
    walk stays when the rider picks it; None where an end differs (no second walk is
    asked for: the answer's own budget is spent on the candidates)."""
    walk = answer.get("walk_in")
    line, own = offered["geometry"]["coordinates"], answer["geometry"]["coordinates"]
    if not walk or len(line) < 2 or len(own) < 2:
        return None
    for i in (0, -1):
        if haversine(Point(*line[i][:2]), Point(*own[i][:2])) >= WALK_IN_MIN_M:
            return None
    return walk


def circle_park_filter(lon: float, lat: float) -> dict:
    """A trip point inside one of DC's circle parks is never matched to a tunnel
    (`routemaker.circleparks`, owner 2026-10-17): Dupont, Scott and Thomas Circles
    each sit over a road underpass, so a point in the middle of one can lie nearer
    the tunnel below it than the walkways it stands on, and the route would end in
    the underpass instead of in the park. Valhalla's `search_filter` keeps it to
    the ways at street level."""
    if circleparks.contains((lon, lat)):
        return {"search_filter": {"exclude_tunnel": True}}
    return {}


# --- The weekend plan beside a ride's own (the owner, 2026-11-08: "We can do the plan twice.") ---
#
# A weekend Gravel, Mountain Goat, Mountain Bike or Easy MTB trails ride rides a graph that keeps
# the mountain-bike class open (`presets.weekend_too`), which the weekend graph closes, so the
# weekend graph cannot simply replace it; on its own graph a road closed to cars at the weekend
# (Beach Drive) is a road with cars. Such a ride is planned on both, and the better route kept by
# the ride type's own ranking (`_weekend_wins`). Only where a weekend car-free way is near the
# ride (`weekend_closure_near`; the owner: "In most cases, weekend closures aren't going to matter
# for MTB, is there a way to check?"): the weekend graph differs from the standard graph only on
# those ways (`pipeline.variants`, `segment.car_free_when`).

# How far round the box of the ride's start, stops and end a weekend car-free way still makes the
# weekend plan worth asking for (metres). Not the first route's corridor: the weekend route can
# go somewhere else. Claude's default, not measured.
WEEKEND_CLOSURE_BUFFER_M = 3000.0

# Once a weekend ride's own route is ready, how long the weekend plan beside it on the pool is
# still waited for, at least (`_plan_twice`; as long again as the own plan took where that is
# longer, never past the plans' deadline). Claude's default, not measured (hunt 3, P3-6): room
# for a weekend plan a few calls behind the own one to finish, short of the answer's reserve,
# so a clean own route is still kept in the answer cache.
WEEKEND_WAIT_AFTER_OWN_S = 10.0
# Metres a degree of latitude holds, for the buffer in degrees.
_M_PER_DEG_LAT = 111_320.0


class _GraphLeft(Exception):
    """The weekend plan beside a ride's own could not be made on the weekend graph alone (a stop
    on a dirt trail it closes, `core.trail_touch`): given up, the ride's own plan answered."""


def ride_prices(preset_name: str, dials: Dials, stress_dial: int, hills_dial: int) -> dict:
    """The fields of `refine.Context` the ride type and the rider's choices alone decide: how
    each route is priced. One place for `_plan` and `long_ways`, so a whole way is ranked by the
    prices a plan is."""
    from . import refine

    return dict(
        group=preset_name == "mass-ride",
        rate=presets.calm_rate_for(stress_dial),
        stress=stress_dial,
        weight=refine.intersection_weight(stress_dial),
        hills=hills_dial,
        # The hill factor's coefficient is the hills slider's (409; the owner: "The sliders
        # control the various coefficients for each component"), 0 at "fine with hills".
        hill_coefficient=grade_stress.coefficient_for(hills_dial),
        brake_grade=presets.PRESETS[preset_name].brake_grade,
        mass_kg=presets.system_weight_for(preset_name, dials.carrying, dials.system_weight_kg),
        avoid_gravel=bool(dials.avoid_gravel),
        fewer_turns=dials.fewer_turns,
        turn_cost_s=dials.turn_cost_s,
        turn_scale=presets.turn_scale(preset_name, dials.turn_cost_s),
        bend_weight=0.0 if preset_name == "mass-ride" else dials.bend_weight,
        wait_weight=presets.wait_weight_for(preset_name, dials.wait_weight),
        sharp_weight=presets.sharp_turn_weight_for(preset_name, dials.sharp_turn_weight),
        road_bike_buttons=presets.road_bike_buttons_for(preset_name),
        time_first=presets.time_first(preset_name),
        exposure=presets.exposure_for(preset_name, dials.carrying),
        maxcalm=presets.maxcalm_for(stress_dial),
        # A red junction's price at this slider position (Stephen, 2026-12-11).
        red_detour_s=refine.red_detour_s_for(stress_dial),
        # Cargo Bike and Tandem: no median-refuge credit where no signal holds the road.
        long_bike=presets.long_bike(preset_name),
        steep_grades=preset_name in steep_grades.RIDE_TYPES,
        # A dry plan on a ride type warned of steep descents prices its very steep descent in
        # the worth rule's distance (`refine.Analysis.descent_m`; not Mountain Bike, never
        # warned).
        descent_hold=steep_grades.DOWN in steep_grades.warned_directions(preset_name),
    )


@dataclass(frozen=True)
class _Ranking:
    """What `_weekend_wins` weighs of one plan's final route: the calm search's reading of it
    (`refine.Analysis`, with the plan's `refine.Context`), Mountain Bike's (`mtbmode.Reading`),
    and the metres of trail rated 2 or harder on an Easy MTB trails ride (`easy_mtb`)."""

    analysis: object | None
    ctx: object | None
    mtb: object | None
    harder_m: float | None
    # The ride type whose ranking holds: a Mountain Bike ride, an Easy MTB trails ride.
    mtb_ride: bool = False
    easy_ride: bool = False


# Where a plan made for `_plan_twice` leaves its final route's `_Ranking` ({"ranking": ...});
# None on every other plan.
_ranking_slot: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "ranking_slot", default=None
)


def weekend_closure_near(
    points: list[list[float]], buffer_m: float = WEEKEND_CLOSURE_BUFFER_M
) -> bool:
    """Whether a way closed to cars at the weekend (`segment.car_free_when` holds "weekend") lies
    in the box round the ride's points, padded by `buffer_m`. One read of the live segment table,
    through its ride-layer index (`pipeline.schema.RIDE_INDEX_PREDICATE` holds every timed
    closure). True where it cannot be read: the weekend plan is then asked for all the same."""
    if not points:
        return False
    lons = [float(p[0]) for p in points]
    lats = [float(p[1]) for p in points]
    pad_lat = buffer_m / _M_PER_DEG_LAT
    widest = max(abs(lat) for lat in lats)
    pad_lon = buffer_m / (_M_PER_DEG_LAT * max(math.cos(math.radians(widest)), 0.1))
    box = (min(lons) - pad_lon, min(lats) - pad_lat, max(lons) + pad_lon, max(lats) + pad_lat)
    try:
        schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
        if not _has_facility_columns(schema):
            return True
        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT EXISTS (SELECT 1 FROM {schema}.segment WHERE "  # noqa: S608 - validated
                "cardinality(car_free_when) > 0 AND %s = ANY(car_free_when) "
                "AND geometry && ST_MakeEnvelope(%s, %s, %s, %s, 4326))",
                [ridetime.WEEKEND, *box],
            )
            return bool(cursor.fetchone()[0])
    except DatabaseError:
        logger.warning("the weekend closures near a ride could not be read", exc_info=True)
        return True


def _easy_asked(preset_name: str, dials: Dials) -> int:
    """The hardest trail level a plan rides on "Easy MTB trails" (`core.easy_mtb`), or 0 where
    it rides none: asked, on a ride type that offers it, and neither trails off (which wins,
    `presets.variant_for_ride`) nor after Ride's "End mountain biking" (`Dials.mtb_done`). 1 is
    the easy trails; 2 to 4 is the rider's hardest level (the Surface setting, 2026-11-21), on
    the Mountain Bike graph (`presets.variant_for_ride` takes this number as its `easy_mtb`)."""
    asked = (
        bool(dials.easy_mtb)
        and preset_name in easy_mtb.PRESETS
        and not dials.trails_off
        and not dials.mtb_done
    )
    return easy_mtb.max_level_of(dials.mtb_level) if asked else 0


def calm_pricing(
    exposure, stress: int, target: bool, variant: str, quiet_cost_s: float
) -> calm.Pricing:
    """The calm-mile prices at a ride's settings, for its profile and its (i) graphs."""
    from . import refine

    return calm.Pricing(
        use_roads=presets.use_roads_for(stress),
        rate=presets.calm_rate_for(stress),
        weights=(exposure.lts3, exposure.lts4, exposure.avoid),
        maxcalm=presets.maxcalm_for(stress),
        target=target,
        no_trail=variant == Variant.NO_TRAIL.value,
        quiet_cost_s=quiet_cost_s,
        junction_weight=refine.intersection_weight(stress),
        lts45_extra=not exposure.lts4_as_avoid,
    )


def ride_variant(preset_name: str, dials: Dials) -> str:
    """The graph a ride's route is first asked on, from the ride type and the rider's choices
    (`presets.variant_for_ride`: the ride time, assist, trails off, Easy MTB trails, "End
    mountain biking"), or the graph the plan was told to use (`Dials.graph`). One place for
    `_plan` and `stoporder.ride_graph` (review of the R2 fix). `_plan` may then move the ride
    to the off-road graph where a point is on a dirt trail (`trail_touch`), which needs the
    points and is its own."""
    preset = presets.PRESETS[preset_name]
    return dials.graph or presets.variant_for_ride(
        preset_name,
        dials.when or default_when(),
        bool(dials.assist) and preset.assist_speed_kmh is not None,
        bool(dials.trails_off),
        _easy_asked(preset_name, dials),
        dials.mtb_done,
    )


def ride_costing(
    preset_name: str, stress_dial: int, hills_dial: int, assist: bool, dials: Dials
) -> dict:
    """The costing a ride's route is asked with, from the ride type and the rider's choices:
    the sliders, the assist, "Fewer turns" and "All paved" (`presets.with_rider_choices`),
    Mountain Bike's price after "End mountain biking" and the rider's own speed. One place for
    `_plan` and every endpoint that asks the router as the plan would (`stoporder.ride_graph`:
    Best order, Nearest, Reach, Loop shapes), so a rider's choice reaches them all (review
    2026-12-02, R2: Best order, Nearest, Reach and Loop shapes left out the last four)."""
    costing = presets.with_rider_choices(
        presets.costing(preset_name, stress_dial, hills_dial, assist=assist),
        dials.turn_choice,
        dials.paved,
    )
    if dials.mtb_done and preset_name == mtb.PRESET:
        # After "End mountain biking", Mountain Bike's costing no longer seeks paths over roads
        # (its `use_roads` 0): Default's, so a calm road is as welcome as a path.
        costing["bicycle"]["use_roads"] = presets.use_roads_for(presets.stress_start("default"))
    if dials.cycling_speed_kmh is not None:
        costing["bicycle"]["cycling_speed"] = float(dials.cycling_speed_kmh)
    if dials.avoid_ferries:
        costing["bicycle"]["exclude_ferries"] = True
    return costing


def _weekend_ride(preset_name: str, dials: Dials) -> bool:
    """Whether this ride is one `plan` may plan twice (`presets.weekend_too`): not on the rider's
    own line (a followed file, drawn legs). No read: the closure check is `_weekend_too`'s."""
    following = dials.follow is not None and not dials.loop
    if following or (bool(dials.straight) and not dials.loop):
        return False
    preset = presets.PRESETS[preset_name]
    when = dials.when or default_when()
    assist = bool(dials.assist) and preset.assist_speed_kmh is not None
    trails_off = bool(dials.trails_off)
    easy = _easy_asked(preset_name, dials)
    return presets.weekend_too(preset_name, when, assist, trails_off, easy, dials.mtb_done)


def _weekend_too(preset_name: str, dials: Dials, points: list[list[float]]) -> bool:
    """Whether `plan` makes the weekend plan beside this ride's own from the start
    (`_weekend_ride`): only near a weekend closure round the ride's points. A ride with none
    near them is checked again round its own route (`_plan_twice`, `near=False`)."""
    return _weekend_ride(preset_name, dials) and weekend_closure_near(points)


def _weekend_wins(weekend: _Ranking | None, own: _Ranking | None) -> bool:
    """Whether the weekend plan's route replaces the ride's own, by the ride type's own ranking:
    Mountain Bike's trail rules (`mtbmode.better`, as `mtb.settle` picks among routes); on Easy
    MTB trails, fewer metres of harder trail first (as `easy_mtb.settle` keeps a route); then
    the calm search's comparison (`refine.better`, as the search and the passes after it pick a
    route), in the ride's own plan's context. Never on stress alone, and the ride's own on a tie
    or where either cannot be read."""
    from . import refine

    if weekend is None or own is None:
        return False
    if weekend.mtb_ride or own.mtb_ride:
        # Mountain Bike ranks by its trail rules alone: where either route cannot be read by
        # them (its own graph down, a leg untraced), the ride's own stands.
        if weekend.mtb is None or own.mtb is None:
            return False
        return mtbmode.better(weekend.mtb, own.mtb)
    if weekend.easy_ride or own.easy_ride:
        if weekend.harder_m is None or own.harder_m is None:
            return False
        if abs(weekend.harder_m - own.harder_m) > easy_mtb.TOLERANCE_M:
            return weekend.harder_m < own.harder_m
    if weekend.analysis is None or own.analysis is None or own.ctx is None:
        return False
    return refine.better(weekend.analysis, own.analysis, own.ctx)


# The seconds of the plan's budget that must be left for a ferry to be weighed by asking the way
# without it, and for the stress of the two to be read beside their times. Our defaults.
FERRY_ASK_MIN_S = 8.0
FERRY_READ_MIN_S = 15.0


def _ferries_out(ridden: list[dict], said: ferries.Settled, trip: dict) -> dict | None:
    """What a route says of ferries: how many it rides and their metres (`road_hazards`' own),
    whether every way takes one, whether one was left out, and the seasonal ones it rides."""
    found = [entry for entry in ridden if hazards.FERRY in entry["kinds"]]
    if not found and not said.left_out:
        return None
    return {
        "count": len(found),
        "distance_m": sum(entry["to_m"] - entry["from_m"] for entry in found),
        "needed": bool(found) and said.needed,
        "left_out": said.left_out,
        "seasonal": ferries.seasonal_on(trip, (ferries.current() or ferries.Rule()).day),
    }


def _ferry_asks(variant, costing, when, deadline, traces) -> tuple[Callable, Callable]:
    """The two callables `ferries.settle` weighs a boat by: a route asked of the router, and a
    trip's stretches read from its trace."""

    def ask(asked: dict) -> dict | None:
        if deadline.at - clock() < FERRY_ASK_MIN_S:
            raise DeadlineExceeded("no time left to weigh a ferry")
        try:
            return _route(variant, asked, deadline)[0]
        except RouterRefused:
            return None

    def read(trip: dict) -> list[ferries.Stretch] | None:
        if deadline.at - clock() < FERRY_READ_MIN_S:
            _skipped_for_time()
            return None
        pieces: list[Piece] = []
        for leg in trip.get("legs") or []:
            trace = _trace(variant, costing, leg.get("shape", ""), deadline, traces)
            if trace is None:
                return None
            pieces.extend(trace_reading(trace)[0])
        return [
            ferries.Stretch(
                piece.metres,
                cls[0] in ("4", "5"),
                " / ".join(piece.names) if piece.use in hazards.FERRY_USES else None,
            )
            for piece, cls in zip(pieces, classify(pieces, when), strict=True)
        ]

    return ask, read


def _settle_ferries(
    answer, request, points, rule, variant, costing, when, deadline, traces
) -> ferries.Settled:
    """`ferries.settle` with the plan's own router and clock. Where the router or the time fails
    part way, the first route and its ferries stand, and the answer is not cached."""
    ask, read = _ferry_asks(variant, costing, when, deadline, traces)
    try:
        return ferries.settle(answer, request, points, rule, ask, read)
    except PlanCancelled:
        raise
    except (DeadlineExceeded, RouterUnavailable) as error:
        logger.warning("a ferry was not weighed: %s", error)
        _skipped_for_time()
        rule.left_out = ()
        rule.allowed = tuple(one.line for one in ferries.crossings(answer.get("trip") or {}))
        return ferries.Settled(answer)


# How long one whole-trip search may take (`whole_way`), under the standard router's own
# `timeout_seconds` (scripts/build_valhalla_configs.py); DC to Boston took 11 to 37 s on a
# 4-core machine, 2027-01-02.
WHOLE_WAY_TIMEOUT_S = 110.0
# Every search a whole way may need: the way itself, the same with "Avoid ferries" lifted, and
# those `ferries.settle` asks where it takes a boat.
WHOLE_WAY_BUDGET_S = WHOLE_WAY_TIMEOUT_S * (3 + 2 * ferries.ROUNDS)


@dataclass(frozen=True)
class WholeWay:
    trip: dict
    # The places on the boats left out (`ferries.Rule`), for the trip's other ways to leave out
    # from the start.
    left_out: tuple[tuple[float, float], ...]
    # Seconds each search took, in the order asked: more than one only for a ferry.
    searches: tuple[float, ...]


@_own_context
def whole_way(
    points: list,
    costing: dict,
    *,
    avoid_ferries: bool = False,
    walls: Sequence[list] = (),
    left_out: tuple = (),
    traces: dict | None = None,
) -> WholeWay:
    """One way for a trip of any length on the standard graph (`core.long_ways`), its points after
    the first and before the last ridden through. One search, never asked again: each holds one
    to two gigabytes in the router, so a retry is the rider's to make. Only a ferry asks more
    (`ferries.settle`). `walls`: rings no way may cross. `costing`: `ride_costing`'s.

    Raises NoRoute, TooLong, RouterUnavailable or DeadlineExceeded. Nothing is kept in the
    router's memo (`core.router_memo`): one answer could fill it."""
    router_memo.keep_nothing()
    variant = Variant.STANDARD.value
    when = ridetime.WEEKDAY_OFFPEAK
    bicycle = {k: v for k, v in costing["bicycle"].items() if k != "exclude_ferries"}
    costing = {**costing, "bicycle": bicycle}
    vias = tuple(range(1, len(points) - 1))
    request = {
        "locations": [
            {
                "lon": lon,
                "lat": lat,
                "type": location_type(index, len(points), vias),
                "radius": location_radius(index, len(points), vias),
                **circle_park_filter(lon, lat),
            }
            for index, (lon, lat) in enumerate(points)
        ],
        "costing": "bicycle",
        "costing_options": costing,
        "elevation_interval": ELEVATION_INTERVAL_M,
        "date_time": {"type": 3, "value": planning_time(when=when)},
        # The maneuvers say where its ferries are (`ferries.crossings`).
        "directions_type": "maneuvers",
        "units": "kilometers",
    }
    if walls:
        request["exclude_polygons"] = list(walls)
    deadline = Deadline(clock() + WHOLE_WAY_BUDGET_S, WHOLE_WAY_TIMEOUT_S)
    _plan_ends.set(deadline.at)
    rule = ferries.begin(avoid_ferries)
    rule.left_out = tuple(left_out)
    router_ask, read = _ferry_asks(
        variant, costing, when, deadline, {} if traces is None else traces
    )
    searches: list[float] = []

    def timed(ask: Callable[[], dict | None]) -> dict | None:
        began = clock()
        try:
            return ask()
        finally:
            searches.append(clock() - began)

    def first() -> dict:
        return timed(lambda: _call(variant, "route", request, deadline))

    try:
        try:
            answer = first()
        except RouterRefused as refusal:
            # "Avoid ferries" where there is no way without one, as `_plan` lifts it.
            if not (rule.none and refusal.code in NO_PATH_CODES):
                raise
            rule.none = False
            answer = first()
    except RouterRefused as refusal:
        if refusal.code in REQUEST_LIMIT_CODES:
            raise TooLong(str(refusal)) from refusal
        raise NoRoute(str(refusal), no_path=refusal.code in NO_PATH_CODES) from refusal
    said = ferries.settle(
        answer, request, points, rule, lambda asked: timed(lambda: router_ask(asked)), read
    )
    return WholeWay(said.answer["trip"], rule.left_out, tuple(searches))


@dataclass
class _WeekendPlan:
    body: dict | None = None
    ranking: _Ranking | None = None
    # The router calls the weekend plan failed or skipped (its own `timing.Timings`): where its
    # body is answered with any, the answer is not kept in the answer cache
    # (`_skipped_for_time`), as the ride's own plan's would not be.
    failures: int = 0


def _weekend_plan(
    points, preset_name, long_ride, started, dials, quick, candidates
) -> _WeekendPlan:
    """The weekend plan beside a ride's own, on the router pool or after it. Never raises but
    for a cancel: whatever goes wrong, the ride's own plan is answered (the weekend router
    down is today's behaviour). With a timing recorder of its own: a plan restarts its
    recorder's phases, which are the ride's own plan's, and its failed calls are counted
    apart, for `_plan_twice` to count only where its body is answered."""
    recorder = timing.Timings()
    token = timing.start(recorder)
    on_pool = parallel.inside()
    slot: dict = {}
    try:
        # Only the ride's own plan answers its other corridors (`_corridor_stage`).
        with corridor_options(False):
            body = _plan_alone(
                points, preset_name, long_ride, started, dials, quick, candidates, slot
            )
        return _WeekendPlan(body, slot.get("ranking"), recorder.failures)
    except PlanCancelled:
        raise
    except Exception as error:  # noqa: BLE001 - the ride's own plan is answered
        logger.info("no weekend plan beside the ride's own: %r", error)
        return _WeekendPlan()
    finally:
        timing.stop(token)
        if on_pool:
            # The pool thread's own database connection, closed as `api._leg_line` closes its.
            from django.db import connections

            connections.close_all()


# `electric_assist` too: a weekend Cargo ride with assist is also planned on the weekend graph,
# where Easy MTB trails reads the route as usual, but its trails were never open to it.
_GRAPH_DOWN = frozenset({"no_mtb_graph", "no_offroad_graph", "electric_assist"})


def _keep_graph_down_notice(own: dict, answer: dict) -> None:
    """The weekend route answers a ride whose own router is down: the rider is still told that
    its trails were not there (`mtb.limited` no_mtb_graph, `easy_mtb.limited` no_offroad_graph,
    on the own plan's answer). The weekend plan's own reading ran on its graph and says nothing
    of the router that is down (release review, 2026-11-09)."""
    for key in ("mtb", "easy_mtb"):
        info = own.get(key)
        if isinstance(info, dict) and info.get("limited") in _GRAPH_DOWN:
            mine = answer.get(key)
            if isinstance(mine, dict):
                answer[key] = {**mine, "limited": info["limited"]}
            else:
                answer[key] = dict(info)


def _plan_twice(
    points: list[list[float]],
    preset_name: str,
    long_ride: bool,
    started: float,
    dials: Dials,
    quick: bool,
    candidates: bool,
    near: bool = True,
) -> dict:
    """A weekend ride planned on its own graph and on the weekend graph, the better route kept
    (`_weekend_wins`); its `variant` says which graph won. Each is a whole plan on its graph (the
    search, the red crossings, the Avoid junctions, `mtb.settle` or `easy_mtb.settle`, the
    reread), so the route kept is answered as a single-graph plan answers it. The weekend plan
    runs on the router pool beside the ride's own, as a transit trip's later rides do
    (`core.parallel`); where the pool is off (or this is a pool thread) it runs after it, in
    what is left of the budget. Where the weekend router is down or not promoted, the ride's
    own plan alone, as before.

    `near`: whether a weekend closure lies round the ride's points (`weekend_closure_near`).
    Where none does, the ride's own route is planned first and the weekend plan made after it
    only where one lies round that route (hunt 3: a loop or a target ride can reach Beach Drive
    from points more than `WEEKEND_CLOSURE_BUFFER_M` from it)."""
    if not _weekend_is_promoted():
        return _plan_alone(points, preset_name, long_ride, started, dials, quick, candidates)
    if _weekend_down():
        if near:
            # As a weekend ride whose router is down: answered, never kept in the answer cache.
            _skipped_for_time()
        return _plan_alone(points, preset_name, long_ride, started, dials, quick, candidates)
    weekend_dials = dataclasses.replace(dials, graph=Variant.WEEKEND.value)
    args = (points, preset_name, long_ride, started, weekend_dials, quick, candidates)
    pending = parallel.submit(_weekend_plan, *args) if near and parallel.enabled() else None
    # Away from any closure round the points, the own plan reads its route's box first and
    # ranks its route only where a closure lies in it (`_plan`, "gate").
    slot: dict = {} if near else {"gate": True}
    own_error: Exception | None = None
    own = None
    try:
        try:
            own = _plan_alone(
                points, preset_name, long_ride, started, dials, quick, candidates, slot
            )
        except (NoRoute, TooLong, DeadlineExceeded, RouterUnavailable) as error:
            own_error = error
        if not near and (own is None or "ranking" not in slot):
            # No closure round its points or its route: the ride's own, as a single plan.
            if own is None:
                raise own_error
            return own
        if pending is None:
            weekend = _weekend_plan(*args)
        else:
            # The plans' own deadline, and once the ride's own route is ready, at most as long
            # again as it took, or WEEKEND_WAIT_AFTER_OWN_S where that is longer (hunt 3, P3-6:
            # waiting into the answer's reserve kept a clean own route out of the cache).
            ends = started + _ride_budget_s(*args[:5]) - ANSWER_RESERVE_S
            if own is not None:
                now = clock()
                ends = min(ends, now + max(now - started, WEEKEND_WAIT_AFTER_OWN_S))
            try:
                weekend = await_future(pending, max(0.0, ends - clock()))
            except TimeoutError:
                # Not done in time: given up, the ride's own answered. It ends at its own
                # deadline; its calls are its own, not the answer's.
                pending.cancel()
                weekend = _WeekendPlan()
    except BaseException:
        # A cancel, or anything else the own plan raised (hunt 3, P3-5): a weekend plan not yet
        # started on the pool never starts, so it takes no pool thread or router slot after
        # the answer.
        if pending is not None:
            pending.cancel()
        raise
    if own is None:
        if weekend.body is None:
            raise own_error
        logger.info("the weekend graph answered a ride its own graph did not (%s)", own_error)
        if weekend.failures or not isinstance(own_error, (NoRoute, TooLong)):
            # Its own graph's router or the time failed, not the ride: not kept.
            _skipped_for_time()
        return weekend.body
    if weekend.body is not None and own.get("variant") == Variant.STANDARD.value:
        # The ride's own router down or not promoted: its own plan fell back to the standard
        # graph, whose weekend twin is the weekend graph, the same ways with the car-free roads
        # open. Its route is taken over the standard one outright: with no trail reading on the
        # fallback (`harder_m`, `mtb` None) the ranking always kept the standard route, roads
        # with cars and all (hunt 3, P3-4).
        logger.info("the ride's own graph fell back to standard; the weekend route answered")
        if weekend.failures or _own_fell_back(own, preset_name, dials):
            # Cut short, or answered while the ride's own router is down: not kept.
            _skipped_for_time()
        _keep_graph_down_notice(own, weekend.body)
        return weekend.body
    if weekend.body is not None and _weekend_wins(weekend.ranking, slot.get("ranking")):
        logger.info("the weekend plan's route ranks above the ride's own; answered")
        if weekend.failures or _own_fell_back(own, preset_name, dials):
            # A weekend route cut short, or one weighed against the standard graph's while the
            # ride's own router is down: answered, never kept in the answer cache.
            _skipped_for_time()
        return weekend.body
    return own


def _ride_budget_s(points, preset_name, long_ride, _started, dials) -> float:
    """The budget the ride's own plan runs in (`_plan`, `plan_budget_s`): the long calm
    ride's for a long ride planned leg by leg, the long ride's for any other long ride or a
    long calm plan, else the ordinary one."""
    stress = (
        presets.stress_start(preset_name, dials.carrying) if dials.stress is None else dials.stress
    )
    loop = loop_wanted(points, dials.loop, preset_name)
    long_calm = not loop and long_calm_for(
        preset_name, loop_points(points, loop), stress, long_ride, trails_off=bool(dials.trails_off)
    )
    return plan_budget_s(long_ride, bool(long_calm))


def _own_fell_back(own: dict, preset_name: str, dials: Dials) -> bool:
    """Whether the ride's own plan was answered off its own graph while that graph is promoted:
    its router down, the twin fallback to the standard graph taken."""
    preset = presets.PRESETS[preset_name]
    assist = bool(dials.assist) and preset.assist_speed_kmh is not None
    trails_off = bool(dials.trails_off)
    easy = _easy_asked(preset_name, dials)
    graph = presets.variant_for_ride(
        preset_name, dials.when or default_when(), assist, trails_off, easy, dials.mtb_done
    )
    if own.get("variant") == graph:
        return False
    return graph not in TWIN_VARIANTS or _is_promoted(graph)


@_own_context
def plan(
    points: list[list[float]],
    preset_name: str,
    long_ride: bool = False,
    started: float | None = None,
    dials: Dials | None = None,
    quick: bool = False,
    candidates: bool = True,
) -> dict:
    """Route through `points` on `preset_name`, returning the contract's body (`_plan`).

    A plan that rides a dirt trail a point touches and found others for itself
    (`StrayTrails`) is made again without them, STRAY_ROUNDS times at most, then on the
    ride type's own graph, the dirt trails closed as before. So it is too where leaving them
    out leaves no route. A round checks the router's own route for strays before its search
    (`_early_strays`, audit S12 part 1), so one that strays there starts the next at once.

    The rounds share their traces and `/locate` answers (audit S12, part 2): a round
    re-plans the whole search with the strays left out, and most of what it traces and
    locates the round before already had. Both are keyed by what was asked (the shape and
    costing; the graph, place and radius), never by the round, so a later round reads
    nothing a different question answered. They are dropped before the final plan on the
    ride type's own graph, which asks other questions and so would only hold them longer
    on the 512M worker.

    A weekend ride on the off-road, Mountain Bike or e-bike graph near a road closed to cars at
    the weekend (round its points, or else round its own route) is planned on the weekend graph
    too, and the better route kept (`_plan_twice`).

    A Mass Ride leaves the rail streets near it out (`core.mass_rails`, OWNER-DECISIONS 289);
    where that leaves no path, it is planned again with them open, and the route names the
    rails it rides (`road_hazards`).

    A Fast ride left at its own traffic position is planned at the most direct end of the
    slider too, and that route kept where the time it saves is worth the LTS 4 it adds
    (`_fast_direct`).
    """
    dials = dials or Dials()
    if started is None:
        started = clock()
    # The builds the routers serve, for the router answers kept between plans
    # (`core.router_memo`): read once, here, on the plan's own thread, and put back when the
    # plan ends, so a later `/route` call on this thread outside a plan keeps nothing.
    memo_token = router_memo.begin_plan(started)
    # Read here for the same reason; `_own_context` ends it with the plan.
    if preset_name == mtb.PRESET or ride_variant(preset_name, dials) == ATV_GRAPH:
        _plan_atv_marked.set(_atv_marked())
    try:
        return _plan_with_memo(points, preset_name, long_ride, started, dials, quick, candidates)
    finally:
        router_memo.end_plan(memo_token)


def _plan_with_memo(points, preset_name, long_ride, started, dials, quick, candidates) -> dict:
    """`plan`, its builds read (`router_memo.begin_plan`)."""
    args = (points, preset_name, long_ride, started, dials, quick, candidates)
    # Fast's plans read many of the same junctions: one set of `/locate` answers for the
    # ride's own plan and its candidates (`_located_shared`). The set is dropped when the
    # plan ends (`_plan_graphs` clears its own the same way), so no later plan on this
    # thread reads answers from before a map reload.
    shared = None
    if not quick and _fast_direct_asked(preset_name, dials):
        shared = _located_shared.set({})
    try:
        # Fast's most direct candidate is always weighed beside a full plan (`_fast_direct`),
        # so it is planned on the pool beside the ride's own and not after it (`_fast_ahead`).
        ahead = _fast_ahead(*args)
        try:
            own = _plan_graphs(*args)
        except BaseException:
            if ahead is not None:
                ahead.stop()
            raise
        if not _fast_direct_applies(preset_name, dials, own):
            if ahead is not None:
                ahead.stop()
            return own
        answer = _fast_direct(own, *args, ahead=ahead)
        # Fast's candidates, which keep their own recorders: their time, named, on the
        # request's.
        timing.mark("fast")
        return answer
    finally:
        if shared is not None:
            _located_shared.reset(shared)


def _fast_direct_applies(preset_name: str, dials: Dials, own: dict) -> bool:
    """Whether a plan is a Fast ride at its own traffic position, planned in full: not a
    provisional answer (Go's quick first route, which is asked again in full), nor a followed
    file or a rider's own line, nor a Ride re-route."""
    return not own.get("provisional") and _fast_direct_asked(preset_name, dials)


def _fast_direct_asked(preset_name: str, dials: Dials) -> bool:
    """`_fast_direct_applies` by what the plan was asked alone, before its own route is known."""
    if preset_name != presets.FAST:
        return False
    if dials.follow is not None or dials.straight:
        return False
    if dials.heading is not None or dials.fix_heading is not None:
        # A Ride re-route (`plan_onward`): the rider is waiting on the road, so it keeps its
        # time and is planned once (the residual fix review of #1621).
        return False
    return dials.stress is None or dials.stress == presets.stress_start(preset_name)


# The seconds of the plan's budget that must be left for Fast to plan a more direct candidate
# (`_fast_direct`). Until 2026-12-10 it was half the budget, which on a slow minute left a
# suburban Fast ride without its direct route and nothing in the answer to say so (the residual
# review, lens A finding 2). Measured on the retest PC (2026-12-10, four Fast trips, the
# plan's time before and after the direct plan was added): a direct plan took 1.4 to 7.8 s.
FAST_CANDIDATE_MIN_S = 10.0


# The `/locate` answers the plans of one request share, where it makes more than one for the
# same trip (`plan`: Fast's own and its more direct candidates); None: each plan its own.
# Round 4, 2026-12-10 (speed): each of Fast's three plans asked `/locate` for every junction
# of every route it read, most of them the junctions the plan before had just asked about.
# An answer is keyed by what was asked (the graph, the locate costing's name, the place and
# radius: `refine.locator`), which no slider position changes, so a plan reads nothing a
# different question answered. A plan on the pool reads and writes the same dict: an answer
# asked twice at once is the same answer.
_located_shared: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "located_shared", default=None
)


def _fast_ends(points, preset_name, long_ride, started, dials) -> float:
    """When the time for Fast's candidates ends: the plan's own deadline, which ends early by
    what a plan that follows it holds back (`_deadline_held_s`)."""
    ends = started + _ride_budget_s(points, preset_name, long_ride, started, dials)
    return ends - ANSWER_RESERVE_S - _deadline_held_s.get()


@dataclass
class _FastCandidate:
    """A plan of Fast's at a more direct position (`_fast_candidate`): its answer or what it
    raised, and the router calls it failed or skipped (its own `timing.Timings`)."""

    body: dict | None = None
    error: Exception | None = None
    failures: int = 0
    # How long the plan took, for the request's timing (`timing`'s `fast` phase).
    seconds: float = 0.0


class _StopWatch:
    """A cancel watch of its own (`watch_cancel`) for a plan the request may give up on while
    it runs on the pool (Fast's candidate, `_FastAhead`), chained to the request's own
    (`parent`, a `core.plan_cancel.Watch` or None). A started pool task cannot be stopped by
    `Future.cancel()`; with `cancelled` set, its next router call (`_call`'s `check_cancel`)
    raises PlanCancelled, so it ends there and gives back its pool thread, database
    connection and router slot. A cancel of the request's own plan reaches it as before."""

    def __init__(self, parent) -> None:
        self.parent = parent
        self.stopped = False

    @property
    def cancelled(self) -> bool:
        return self.stopped or (self.parent is not None and self.parent.cancelled)

    @cancelled.setter
    def cancelled(self, value: bool) -> None:
        self.stopped = value

    def check(self, poll: bool = True) -> None:
        if self.stopped:
            raise PlanCancelled("the plan gave this candidate up")
        if self.parent is not None:
            self.parent.check(poll)


@dataclass
class _FastAhead:
    """Fast's most direct candidate started on the pool (`_fast_ahead`), and its own stop."""

    future: Future
    watch: _StopWatch

    def stop(self) -> None:
        """Give it up: never started if still queued, else ended at its next router call."""
        self.watch.cancelled = True
        self.future.cancel()


def _fast_candidate(
    position, points, preset_name, long_ride, started, dials, quick, candidates, watch=None
) -> _FastCandidate:
    """Fast's plan at `position`, on the router pool or in turn. Never raises but for a cancel;
    with a timing recorder of its own, as `_weekend_plan`. `watch`: its own cancel watch
    (`_StopWatch`), where it runs on the pool."""
    recorder = timing.Timings()
    token = timing.start(recorder)
    watching = watch_cancel(watch) if watch is not None else None
    on_pool = parallel.inside()
    try:
        at = dataclasses.replace(dials, stress=position)
        # Only the ride's own plan answers its other corridors (`_corridor_stage`).
        with corridor_options(False):
            body = _plan_graphs(points, preset_name, long_ride, started, at, quick, candidates)
        return _FastCandidate(body, None, recorder.failures, recorder.total_s())
    except PlanCancelled:
        raise
    except Exception as error:  # noqa: BLE001 - the ride's own plan is answered
        return _FastCandidate(None, error, recorder.failures, recorder.total_s())
    finally:
        if watching is not None:
            unwatch_cancel(watching)
        timing.stop(token)
        if on_pool:
            # The pool thread's own database connection, closed as `_weekend_plan` closes its.
            from django.db import connections

            connections.close_all()


def _fast_ahead(
    points, preset_name, long_ride, started, dials, quick, candidates
) -> _FastAhead | None:
    """Fast's most direct candidate (`_fast_direct`), started on the router pool beside the
    ride's own plan, as the weekend plan is (`_plan_twice`); None where it is not: another
    ride, a quick ask (most are answered provisional and planned once), no time for a
    candidate, or the pool off (then it is planned after the ride's own, as before).

    Round 4, 2026-12-10 (speed): the candidates were planned one after another after the
    ride's own, three whole plans on a suburban Fast trip (measured on the retest PC, same
    load: Bethesda to Poolesville 7.1 to 8.1 s with one candidate, 11.6 s with two). The
    most direct one is weighed on every such plan and depends on nothing the ride's own plan
    finds, so it runs beside it: the same plan, asked the same way, read in the same place.
    The halfway position still waits for the reading that decides whether it is planned.
    It runs under its own cancel watch (`_StopWatch`), so a plan that has no use for it
    ends it at its next router call (`_FastAhead.stop`), not at its deadline."""
    if quick or not parallel.enabled() or not _fast_direct_asked(preset_name, dials):
        return None
    if _fast_ends(points, preset_name, long_ride, started, dials) - clock() < FAST_CANDIDATE_MIN_S:
        return None
    watch = _StopWatch(_cancel_watch.get())
    future = parallel.submit(
        _fast_candidate, presets.STRESS_MIN,
        points, preset_name, long_ride, started, dials, quick, candidates, watch,
    )  # fmt: skip
    return _FastAhead(future, watch)


def _answer_ice(body: dict, snow: bool = True, snow_scale: float = 1.0) -> tuple[float, float]:
    """A plan's answer's ice price as its `ice` block gives it (the plan's level, its steep
    descents and bridges, `snow_m` where snow was priced), seconds of flat riding by
    `ice_spots`' own prices, and its metres of very steep descent (8% or more, as the answer
    shows the grade, `refine.very_steep_of`); (0, 0) on a plan not for ice. Riders' reports
    are left out: the answer does not carry their price. `snow`: whether its snow counts
    (left out of both routes where either answer has no `snow_m`); `snow_scale`: the ride
    type's multiple of the snow price (`presets.snow_scale`)."""
    block = body.get("ice") or {}
    weight = ice_spots.scale(block.get("level"))
    if not weight:
        return 0.0, 0.0
    seconds = steep_m = 0.0
    very_steep_pct = round(steep_grades.VERY_STEEP * 100)
    for spot in block.get("spots") or []:
        length = float(spot.get("to_m") or 0.0) - float(spot.get("from_m") or 0.0)
        if spot.get("kind") == ice_spots.DESCENT:
            grade_pct = float(spot.get("grade_pct") or 0.0)
            seconds += weight * length * ice_spots.descent_s_per_m(grade_pct / 100.0)
            if grade_pct >= very_steep_pct:
                steep_m += length
        elif spot.get("kind") == ice_spots.BRIDGE:
            seconds += weight * ice_spots.bridge_spot_s(length)
    snow = (block.get("snow_m") or {}) if snow else {}
    seconds += (
        snow_scale
        * ice_spots.snow_weight(weight)
        * ice_spots.snow_s({kind: float(snow.get(kind) or 0.0) for kind in ice_spots.SNOW_S_PER_M})
    )
    return seconds, steep_m


def _ice_against(direct: dict, own: dict) -> tuple[float, float]:
    """What `fast_direct_reading` weighs of the ice (the residual panel of 2026-12-11, r5
    Fast 3): the ice price the direct route pays over the ride's own, each descent in it by
    its grade and the plan's level (`_answer_ice`), and the metres of very steep descent (8%
    or more as shown) it rides more than the ride's own, for the answer. The price decides;
    the metres refuse nothing (round 8, the r7 panel, Fast 5: as a veto they refused a
    route that saved 13 of 34 minutes for 150 m at 8%)."""
    snow = all(((body.get("ice") or {}).get("snow_m") is not None) for body in (direct, own))
    # Fast's own snow price, by tire (`presets.snow_scale`), as its plans were priced.
    scale = presets.snow_scale(presets.FAST)
    direct_s, direct_steep = _answer_ice(direct, snow, scale)
    own_s, own_steep = _answer_ice(own, snow, scale)
    return direct_s - own_s, max(0.0, direct_steep - own_steep)


def _fast_direct(
    own, points, preset_name, long_ride, started, dials, quick, candidates, ahead=None
) -> dict:
    """Fast's own route, or a more direct one where that wins (`presets.fast_direct_reading`):
    the most direct end of the slider first, then the position halfway to Fast's own, so a
    ride whose direct road is all arterial still has a middle route. Of two that win, the one
    with the larger margin (the seconds it saves past the seconds its busy road asks) is
    taken: until 2026-12-10 the first win was, so the middle was never weighed where the most
    direct route won (the all-types review, lens A finding 1: Bethesda to Poolesville, 51
    minutes saved for 2.94 unbroken miles of LTS 4).

    Each candidate is weighed only with FAST_CANDIDATE_MIN_S of the budget left once the
    ride's own is planned, is planned to the plan's own deadline and with a timing recorder
    of its own (`_fast_candidate`): whatever goes wrong with it, the ride's own is answered.
    The most direct one may already be planned or under way on the pool (`ahead`,
    `_fast_ahead`); it is waited for to the plan's deadline. One cut short
    is still a rated route and is weighed; one with stretches it could not rate, or more
    metres of unknown level than the ride's own, is not.
    The halfway position is not planned where the most direct route saves under a minute
    (most city trips, where it is the ride's own route or close to it), nor where it wins and
    its busy road asks nothing past the free quarter mile: a route halfway could have the
    larger margin only by being quicker than the most direct one.

    What was weighed is on the answer (`fast_direct`), and a reading the clock cut short says
    so (`limited`), so the answer cache does not keep it (`route_cache.keepable`). The answer's
    dials keep the position the rider sees, the ride type's own."""
    ends = _fast_ends(points, preset_name, long_ride, started, dials)
    middle = (presets.STRESS_MIN + presets.stress_start(preset_name)) // 2
    info: dict = {"taken": None, "limited": None, "candidates": []}
    answer, margin_s = own, None
    took: list[str] = []
    for position in dict.fromkeys((presets.STRESS_MIN, middle)):
        # The most direct position's plan, where it was started ahead: the first weighed.
        pending, ahead = ahead, None
        if ends - clock() < FAST_CANDIDATE_MIN_S:
            info["limited"] = "time"
            if pending is not None:
                pending.stop()
            break
        if pending is None:
            found = _fast_candidate(
                position, points, preset_name, long_ride, started, dials, quick, candidates
            )
        else:
            try:
                found = await_future(pending.future, max(0.0, ends + ANSWER_RESERVE_S - clock()))
            except TimeoutError:
                # Not done by the plan's own deadline's end: given up, as one that failed.
                pending.stop()
                found = _FastCandidate(None, DeadlineExceeded("the candidate ran out of time"))
        took.append(f"p{position}={found.seconds * 1000:.0f}ms")
        body = found.body
        if body is None:
            logger.info("no Fast plan at position %s beside its own: %r", position, found.error)
            late = isinstance(found.error, DeadlineExceeded)
            info["limited"] = "time" if late else info["limited"]
            info["candidates"].append({"position": position, "skipped": "failed"})
            continue
        if found.failures:
            info["limited"] = "time"
        # Metres the candidate could not rate, or whose level it could not read where the
        # ride's own could (`stress_m`'s "unknown", a segment read the clock cut short): they
        # would weigh as calm, so it is not weighed (the residual fix review of #1621).
        unknown_m = float((body.get("stress_m") or {}).get("unknown") or 0.0)
        if body.get("unrated_m") or unknown_m > float(
            (own.get("stress_m") or {}).get("unknown") or 0.0
        ):
            info["limited"] = "time" if unknown_m else info["limited"]
            info["candidates"].append({"position": position, "skipped": "unrated"})
            continue
        read = presets.fast_direct_reading(body, own, *_ice_against(body, own))
        info["candidates"].append({"position": position, "skipped": None, **read})
        leads = read["wins"] and (margin_s is None or read["saved_s"] - read["needed_s"] > margin_s)
        if leads:
            logger.info("Fast's route at position %s saves the time its LTS 4 asks", position)
            info["taken"] = position
            answer, margin_s = body, read["saved_s"] - read["needed_s"]
        if leads and presets.fast_direct_off_sidewalk_worth(read):
            # Taken with a long sidewalk rated LTS 4 in it: asked once more off that sidewalk
            # (`_fast_off_sidewalk`), each position that is taken once, so the halfway one
            # too (the R7 panel, Fast finding 1). A candidate that does not lead is not asked:
            # no plan is spent on a route that would not be answered.
            off = _fast_off_sidewalk(
                body, own, position, points, preset_name, long_ride, started, dials, quick,
                candidates, ends, info,
            )  # fmt: skip
            if off is not None:
                off_read = info["candidates"][-1]
                gained_s = off_read["saved_s"] - off_read["needed_s"]
                if off_read["wins"] and (margin_s is None or gained_s > margin_s):
                    logger.info("Fast's route at position %s off its sidewalk wins", position)
                    info["taken"] = position
                    answer, margin_s = off, gained_s
        if read["saved_s"] < presets.FAST_DIRECT_SAVES_S or (
            read["wins"] and read["needed_s"] <= presets.FAST_DIRECT_SAVES_S
        ):
            # The most direct route does not save the minute, and one halfway to it will not
            # either; or it wins and asks nothing for its busy road: no third plan.
            break
    if took:
        timing.note("fast", "/".join(took))
    if answer is not own:
        answer["dials"] = {**answer["dials"], "stress": own["dials"]["stress"]}
        # The ride's own route, which the answer no longer shows: its length and time, and on
        # a snow plan what its snow trail round asked and why its way round was or was not
        # taken (`refine._ice_trail`; the r8 panel of 2026-12-11, Fast new 1: nothing said
        # whether a street route had been weighed before the arterial was).
        info["own"] = {
            "distance_m": own.get("distance_m"),
            "duration_s": own.get("duration_s"),
            "snow_trail_round": (own.get("calm_search") or {}).get("snow_trail_round"),
        }
    answer["fast_direct"] = info
    return answer


def _fast_sidewalk_points(body: dict, points) -> list[tuple[float, float]]:
    """Points on a Fast candidate's long sidewalk rated LTS 4 (`presets.fast_sidewalk_spans`),
    read off its line about `fit_round.SAMPLE_M` apart and clear of the plan's own points by
    `fit_round.CLEARANCE_M`, at most `fit_round.POINTS_PER_ROUND`: the spacing and limits of
    the direct guard's ask off a sidewalk (`_off_sidewalks`); no new number."""
    from . import fit_round

    spans = presets.fast_sidewalk_spans(body)
    line = ((body.get("geometry") or {}).get("coordinates")) or []
    if not spans or len(line) < 2:
        return []
    out: list[tuple[float, float]] = []
    at = 0.0
    since = fit_round.SAMPLE_M
    span = 0
    for a, b in zip(line, line[1:], strict=False):
        step = haversine(Point(a[0], a[1]), Point(b[0], b[1]))
        middle_m = at + step / 2.0
        at += step
        while span < len(spans) and spans[span][1] <= middle_m:
            span += 1
            since = fit_round.SAMPLE_M
        if span == len(spans):
            break
        if middle_m < spans[span][0]:
            continue
        since += step
        here = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
        if since < fit_round.SAMPLE_M or any(
            haversine(Point(*here), Point(p[0], p[1])) < fit_round.CLEARANCE_M for p in points
        ):
            continue
        out.append((round(here[0], 6), round(here[1], 6)))
        since = 0.0
        if len(out) >= fit_round.POINTS_PER_ROUND:
            break
    return out


def _fast_off_sidewalk(
    body,
    own,
    position,
    points,
    preset_name,
    long_ride,
    started,
    dials,
    quick,
    candidates,
    ends,
    info,
) -> dict | None:
    """A Fast candidate taken with a long sidewalk rated LTS 4 in it
    (`presets.fast_direct_off_sidewalk_worth`), planned once more at its position with
    that sidewalk left out (`Dials.exclude_points`, `_fast_sidewalk_points`), and weighed as
    any candidate: its reading is added to `info["candidates"]` with `off_sidewalk` set, and
    its answer returned where it was read; else None.

    The R5 residual panel, Fast finding 1 (2026-12-11): Bethesda to Poolesville's candidate at
    position 5 saved 2,447 s against the 923 s its busy road asked, and was refused for
    1,640 m of LTS 4 sidewalk beside the road a Fast rider would ride, so Fast rode 41 minutes
    longer. The same route off that sidewalk rides the road beside it, which the run price
    then charges as any busy road. The direct guard asks so already (`_off_sidewalks`, #1630).

    Bounded as the candidates are: one plan, only with FAST_CANDIDATE_MIN_S of the plan's
    time left, planned to the plan's own deadline; at most once for each position that is
    taken (`_fast_direct`), so two a plan at most."""
    if ends - clock() < FAST_CANDIDATE_MIN_S:
        info["limited"] = "time"
        return None
    excluded = _fast_sidewalk_points(body, points)
    if not excluded:
        return None
    asked = dataclasses.replace(dials, exclude_points=(*dials.exclude_points, *excluded))
    found = _fast_candidate(
        position, points, preset_name, long_ride, started, asked, quick, candidates
    )
    entry = {"position": position, "off_sidewalk": True}
    off = found.body
    if off is None:
        logger.info("no Fast plan at position %s off its sidewalk: %r", position, found.error)
        if isinstance(found.error, DeadlineExceeded):
            info["limited"] = "time"
        info["candidates"].append({**entry, "skipped": "failed"})
        return None
    if found.failures:
        info["limited"] = "time"
    unknown_m = float((off.get("stress_m") or {}).get("unknown") or 0.0)
    if off.get("unrated_m") or unknown_m > float((own.get("stress_m") or {}).get("unknown") or 0.0):
        info["limited"] = "time" if unknown_m else info["limited"]
        info["candidates"].append({**entry, "skipped": "unrated"})
        return None
    read = presets.fast_direct_reading(off, own, *_ice_against(off, own))
    info["candidates"].append({**entry, "skipped": None, **read})
    return off


def _plan_graphs(
    points: list[list[float]],
    preset_name: str,
    long_ride: bool,
    started: float,
    dials: Dials,
    quick: bool,
    candidates: bool,
) -> dict:
    """`plan` on the ride's graph or graphs: the weekend graph beside its own where a car-free
    road is near (`_plan_twice`), and a Mass Ride's rail streets."""
    if dials.graph is None:
        near = _weekend_too(preset_name, dials, points)
        if near or _weekend_ride(preset_name, dials):
            return _plan_twice(
                points, preset_name, long_ride, started, dials, quick, candidates, near=near
            )
    if preset_name == mass_rails.PRESET and dials.mass_rails:
        try:
            return _plan_alone(points, preset_name, long_ride, started, dials, quick, candidates)
        except NoRoute as refused:
            if not refused.no_path or not mass_rails.lines_near(points):
                raise
            logger.info("no Mass Ride route without the rail streets; planning with them open")
            dials = dataclasses.replace(dials, mass_rails=False)
    return _plan_alone(points, preset_name, long_ride, started, dials, quick, candidates)


def _plan_alone(
    points: list[list[float]],
    preset_name: str,
    long_ride: bool,
    started: float | None,
    dials: Dials | None,
    quick: bool,
    candidates: bool,
    ranking: dict | None = None,
) -> dict:
    """`plan` on one graph. `ranking`, where given, is given the final route's ranking
    (`_Ranking`, under "ranking") for `_plan_twice` to compare."""
    ranking_token = _ranking_slot.set(ranking)
    # Its stress readings, for its own context only (audit S18), dropped as it ends: a pool
    # task still running after it holds a copy of the context, never the readings.
    memo: dict = {}
    memo_token = _stress_memo.set(memo)
    pieces_read: dict = {}
    pieces_token = _piece_memo.set(pieces_read)
    # And its readings of each trace (audit S19), the same way.
    readings: dict = {}
    readings_token = _reading_memo.set(readings)
    graph_token = _routed_graph.set(None)
    try:
        return _plan_rounds(points, preset_name, long_ride, started, dials, quick, candidates)
    finally:
        _ranking_slot.reset(ranking_token)
        _routed_graph.reset(graph_token)
        memo.clear()
        pieces_read.clear()
        readings.clear()
        # Unset as well as emptied: a plan run in the caller's own thread (a test, a script)
        # leaves no memo behind for a reading made after it.
        _stress_memo.reset(memo_token)
        _piece_memo.reset(pieces_token)
        _reading_memo.reset(readings_token)


def _plan_rounds(
    points: list[list[float]],
    preset_name: str,
    long_ride: bool,
    started: float | None,
    dials: Dials | None,
    quick: bool,
    candidates: bool,
) -> dict:
    """`plan`'s rounds."""
    if started is None:
        started = clock()
    dials = dials or Dials()
    traces: dict = {}
    shared = _located_shared.get()
    located: dict = {} if shared is None else shared
    for _round in range(STRAY_ROUNDS):
        try:
            return _plan_round(
                points, preset_name, long_ride, started, dials, quick, candidates,
                traces=traces, located=located,
            )  # fmt: skip
        except StrayTrails as found:
            logger.info("planning again without %s", found)
            dials = dataclasses.replace(
                dials,
                trail_touched=found.touched,
                trail_strays=dials.trail_strays + tuple(map(_ring_tuple, found.rings)),
            )
        except PlanCancelled:
            # A newer plan replaced this one: no round on the ride type's own graph either.
            raise
        except (NoRoute, DeadlineExceeded, RouterUnavailable):
            # Leaving the strays out left no route, or no time for another round: the plan
            # the ride type makes on its own graph, in what is left of the budget.
            if not dials.trail_strays:
                raise
            logger.info("no route without the dirt trails found; planning without dirt trails")
            break
    dials = dataclasses.replace(dials, trail_touch=False, trail_strays=())
    traces.clear()
    if shared is None:
        located.clear()
    # The earlier rounds' readings too: keyed by trace objects the final round never asks
    # about, and each entry pins its trace, so keeping them would hold every trace above
    # through the final round all the same (review of audit S19). The stress memo stays: it is
    # keyed by the pieces read, which the final round can ask again, and holds no trace.
    readings = _reading_memo.get()
    if readings is not None:
        readings.clear()
    return _plan_round(points, preset_name, long_ride, started, dials, quick, candidates)


def _plan_round(*args, **kwargs) -> dict:
    """`_plan`, with the calm search's early ask for the router's alternatives
    (`refine.ask_alternates_early`) cancelled however the plan ends. The search cancels it
    once it is done with it; where anything between the ask and the search raises (a router
    or database error, the clock), one still queued on the pool is never sent, so beta's
    two router slots never run an ask nobody waits for (review of audit batch 1, S2b). One
    already running ends at its own deadline, as before."""
    early: list[Future] = []
    try:
        return _plan(*args, early=early, **kwargs)
    finally:
        for future in early:
            future.cancel()


def _over_budget(rings) -> bool:
    """Past the router's polygon limits as the closures are packed (`rules.over_budget`: the
    router's own count, with a margin)."""
    return work_zones.rules.over_budget(rings)


# At most this many times a plan the router refused for its closures is asked again with fewer.
CLOSURE_RETRIES = 4


def _round_the_closures(variant, request, refusal, zones_plan, points, deadline, again_of):
    """The router's answer to the plan's request after it refused it (`refusal`) for the
    closures in it, each retry with fewer of them; NoRoute where none is left to take out.

    - Past the router's polygon limits (`EXCLUDE_LIMIT_CODES`): the farther half of the
      closures is taken out, and so on (`work_zones.drop_farthest`).
    - No path (442, 443): first only the closures and other rings that meet the router's
      edges at the destination and each via (`_stop_rings`), which it can never arrive on
      while a ring meets them (hunt K2/Q3, 2026-11-08: a closure on the destination's edge
      once let every closure on the trip back in). The roads the rider marked closed and the
      dirt-trail strips are let go there too, never anywhere else. Then every closure: plan
      through them, each one warned of in red, rather than answer no route (the rider can
      walk through or choose; `work_zones.drop_exclusions`).

    Every closure taken out is warned of on the route as one that could not be left out."""
    at_stops_tried = False
    for _ in range(CLOSURE_RETRIES):
        code = refusal.code
        closures = zones_plan is not None and bool(zones_plan.excluded)
        if code in EXCLUDE_LIMIT_CODES and closures:
            dropped = work_zones.drop_farthest(request, zones_plan, points)
            logger.info(
                "closures: the router refused their polygons (%s); %d taken out", code, len(dropped)
            )
        elif code in NO_PATH_CODES and not at_stops_tried and request.get("exclude_polygons"):
            at_stops_tried = True
            ids, rings = _stop_rings(variant, request, zones_plan, deadline)
            gone = work_zones.drop_closures(request, zones_plan, ids) if ids else []
            let_go = work_zones.drop_rings(request, zones_plan, rings)
            if not gone and not let_go:
                if not closures:
                    raise NoRoute(str(refusal), no_path=True) from refusal
                work_zones.drop_exclusions(request, zones_plan)  # nothing at the stops
            else:
                logger.info(
                    "closures: %d at the stops taken out, %d rings let go", len(gone), let_go
                )
        elif code in NO_PATH_CODES and closures:
            work_zones.drop_exclusions(request, zones_plan)
        else:
            raise NoRoute(str(refusal), no_path=code in NO_PATH_CODES) from refusal
        try:
            return _route(variant, again_of(request), deadline)
        except RouterRefused as again:
            refusal = again
    raise NoRoute(str(refusal), no_path=refusal.code in NO_PATH_CODES) from refusal


def _after_no_way(
    rule, asked, variant, request, refusal, zones_plan, points, deadline, again_of
) -> tuple[dict, bool]:
    """The router's answer after it refused the plan's first request (`asked`): round the
    closures (`_round_the_closures`), and under "Avoid ferries" (`rule.none`) with a boat only
    where there is no way without one:

    1. no path by land: a boat, every closure still left out;
    2. none either: by land, with the closures in the way let in;
    3. only then a boat with closures let in, from the closures as they first were."""

    def round_them(why):
        return _round_the_closures(variant, request, why, zones_plan, points, deadline, again_of)

    if not rule.none:
        return round_them(refusal)
    by_boat = refusal
    if refusal.code in NO_PATH_CODES:
        rule.none = False
        try:
            return _route(variant, asked, deadline)
        except RouterRefused as again:
            by_boat = again
        rule.none = True
    rings = request.get("exclude_polygons")
    zones = (
        {k: copy.copy(v) for k, v in vars(zones_plan).items()} if zones_plan is not None else None
    )
    try:
        return round_them(refusal)
    except NoRoute as none_by_land:
        if not none_by_land.no_path:
            raise
    if rings is not None:
        request["exclude_polygons"] = rings
    if zones is not None:
        vars(zones_plan).update(zones)
    rule.none = False
    return round_them(by_boat)


def _stop_rings(variant, request, zones_plan, deadline) -> tuple[list[str], list]:
    """The closures and other rings in `request` that meet the router's candidate edges at the
    destination and each via (`work_zones.at_stops`), the edges read with a verbose `/locate`
    of those points as the route asks for them; none where the router cannot say."""
    stops = request.get("locations", [])[1:]
    if not stops:
        return [], []
    payload = {
        "locations": [
            {k: v for k, v in stop.items() if k in ("lon", "lat", "radius", "search_filter")}
            for stop in stops
        ],
        "costing": request.get("costing", "bicycle"),
        "costing_options": request.get("costing_options") or {},
        "verbose": True,
    }
    try:
        located = _call(variant, "locate", payload, deadline)
    except PlanCancelled:
        raise
    except Exception as error:  # noqa: BLE001 - every closure is then let in, as before
        logger.info("closures: the stops' edges could not be read (%s)", type(error).__name__)
        return [], []
    edges = []
    for location in located if isinstance(located, list) else []:
        for edge in (location or {}).get("edges") or []:
            shape = ((edge or {}).get("edge_info") or {}).get("shape")
            if isinstance(shape, str) and shape:
                edges.append([list(p) for p in decode_polyline6(shape)])
    return work_zones.at_stops(edges, zones_plan, request)


def _ring_tuple(ring) -> tuple[tuple[float, float], ...]:
    return tuple((float(lon), float(lat)) for lon, lat in ring)


def _plan(
    points: list[list[float]],
    preset_name: str,
    long_ride: bool = False,
    started: float | None = None,
    dials: Dials | None = None,
    quick: bool = False,
    candidates: bool = True,
    traces: dict | None = None,
    located: dict | None = None,
    early: list[Future] | None = None,
) -> dict:
    """Route through `points` on `preset_name`, returning the contract's body.

    `long_ride` gives the request the long-ride time limits, and `started`
    (from `clock()`) is when the request arrived; the budget runs from then,
    or from now if it is not given. `dials` are the sliders and the ride time.
    `quick` asks for the first good route only (`quick_applies`; v0.7.0, "Faster
    routing" step 2): the answer then says `provisional`. `candidates` False looks for
    no routes to choose from beside the answer (Ride mode's re-plans, review speed-5).
    Raises NoRoute, TooLong, RouterUnavailable, DeadlineExceeded, or KeyError
    for an unknown preset. `traces` and `located` are `plan`'s, shared by its rounds; a
    plan of its own where they are not given. `early` is given the pending early ask for
    alternatives, for `_plan_round` to cancel.
    """
    if started is None:
        started = clock()
    timing.restart()
    dials = dials or Dials()
    asked_points = [list(p) for p in points]
    points, moved_points = move_zoo_points(points)
    moved_indices = {m["index"] for m in moved_points}
    preset = presets.PRESETS[preset_name]
    stress_dial = (
        presets.stress_start(preset_name, dials.carrying) if dials.stress is None else dials.stress
    )
    hills_dial = preset.hills if dials.hills is None else dials.hills
    # The slider's right half (FOLLOWUP-HILLS-TOLERATE, OWNER-DECISIONS 242): it seeks
    # climbs on Mountain Goat only; everywhere else it is "fine with hills".
    right_half = hills_dial > 0 and preset.hills_seek
    seeking = right_half and not preset.hills_tolerate
    tolerating = right_half and preset.hills_tolerate
    maxcalm = presets.maxcalm_for(stress_dial)
    # Seeking hills at the top of the stress slider keeps the stress order and the
    # target; only the effort tiebreak (`refine.level3`) inverts, to prefer climbing
    # (OWNER-DECISIONS 298(3), "Keep stress order + target (Recommended)"). Below the
    # top the slider is the climb search among the router's alternatives, as before.
    calm_seek = seeking and maxcalm
    climb_seek = seeking and not maxcalm
    # "Fine with hills" below the top of the stress slider weighs the router's own
    # alternatives with each climb at its time and no steepness penalty (`choose_by_hills`).
    # At the top the stress order decides and its third level counts each climb's time
    # (`refine.level3`): said as "calm_first".
    calm_tolerate = tolerating and maxcalm
    direct_tolerate = tolerating and not maxcalm
    tolerate_weight = presets.tolerate_weight(hills_dial) if tolerating else 0.0
    # An opened file's line, followed rather than planned (`core.follow`): the router's
    # trace of it is the route, and nothing is searched for beside it. Not where the rider
    # asked for a loop: that is planned, its way back by another way.
    following = dials.follow is not None and not dials.loop
    from . import follow

    # Plan's manual mode (Stephen 2026-10-19, "a 'manual mode' where you can just route
    # directly"): the legs the rider drew are straight lines, the rest routed as asked
    # (`_drawn`). Like a followed line, the route is the rider's own: nothing is searched
    # for beside it. Not on a loop, nor with a line to follow, which is the whole ride.
    drawing = bool(dials.straight) and not following and not dials.loop
    fixed = following or drawing
    # A Mass Ride's start, stop or end on a street with rails in it goes to the nearest cross
    # street, and says so (OWNER-DECISIONS 289, `core.mass_rails`). Not a ride's re-plan's
    # start, which is the rider, nor a point already moved.
    rail_lines: list = []
    if preset_name == mass_rails.PRESET and not fixed:
        skip = set(moved_indices) | ({0} if dials.ride_replan else set())
        points, rail_moved = mass_rails.move_off_rails(points, skip=sorted(skip))
        if rail_moved:
            moved_points = sorted(moved_points + rail_moved, key=lambda m: m["index"])
            moved_indices |= {m["index"] for m in rail_moved}
        if dials.mass_rails:
            rail_lines = mass_rails.lines_near(points)
    # A point inside a closed site goes to its gate (`move_restricted_points`). Not a ride's
    # re-plan's start, which is the rider, nor a point already moved, nor a line the rider drew
    # or opened, which is ridden as it is.
    if not fixed:
        skip = set(moved_indices) | ({0} if dials.ride_replan else set())
        points, gate_moved = move_restricted_points(points, skip=skip, loop=bool(dials.loop))
        if gate_moved:
            moved_points = sorted(moved_points + gate_moved, key=lambda m: m["index"])
            moved_indices |= {m["index"] for m in gate_moved}
    # A loop is planned through its start again (OWNER-DECISIONS 266); a followed line is
    # already the whole ride.
    loop = not fixed and loop_wanted(points, dials.loop, preset_name)
    # A stop or the end whose nearest way is an alley behind its building is reached from the
    # street the building fronts (`street_front`; Stephen, 2026-12-03), and one whose nearest way
    # is a last-resort sidewalk, the start and a via point too, from the bike way or the street
    # beside it (2026-12-09; vias, Stephen 2026-12-14: "Exact spot to pin, given that there's now
    # an override"). After the loop is decided, so the move never makes or unmakes one. Not a
    # point already moved, nor a line the rider drew or opened, nor a ride's own position
    # replanned, nor a point the rider asked for exactly (`dials.exact`). The rider's point stays
    # as asked in the answer, which says which were moved, or would be but for the rider's pin
    # (`fronted_points`), for Plan's Exact spot box on those rows alone.
    fronted_points: list[int] = []
    if not fixed:
        destinations = street_front.destinations(len(points), dials.vias, loop=loop)
        fronted = [i for i in destinations if i not in moved_indices]
        start = [] if dials.ride_replan or 0 in moved_indices else [0]
        vias = [
            i for i in range(1, len(points)) if i not in destinations and i not in moved_indices
        ]
        points, fronted_points = street_front.to_street_fronts(
            points, fronted, kerb_only=start + vias, exact=dials.exact
        )
    points = loop_points(points, loop)
    # A long calm plan (Trailmaxxing at the top of the slider past the calm
    # search's working span, planned leg by leg) has the long ride's time
    # limits: 50 s in all, under gunicorn's 60 s timeout, as the owner chose
    # for a long ride (2026-09-26). It is the same plan the ordinary budget
    # would cut short after its first legs, and no more than the router calls
    # a long ride makes (docs/OPERATIONS.md, "Long calm plans"). A long ride planned so has
    # `LONG_CALM_RIDE_BUDGET_S` (the owner, 2026-12-12: Trailmaxxing is what we use for long
    # rides).
    # So is the later look at a trip whose calm search did not run for its length
    # (`core.calmer_later`, `FollowUp.long`), whatever the ride type, but not with trails off
    # (the trails-off correctness review, 7, as `long_calm_for`). Such a look (`look_long`)
    # keeps the direct guard its ride type has below the top of the slider.
    own_long_calm = long_calm_for(
        preset_name, points, stress_dial, long_ride, trails_off=bool(dials.trails_off)
    )
    look_long = (
        getattr(_follow_up.get(), "long", False) and not dials.trails_off and not own_long_calm
    )
    long_calm = not loop and not fixed and (own_long_calm or look_long)
    budget_s = plan_budget_s(long_ride, long_calm)
    per_call_s = LONG_ROUTER_TIMEOUT_S if long_ride or long_calm else ROUTER_TIMEOUT_S
    deadline = Deadline(started + budget_s - ANSWER_RESERVE_S - _deadline_held_s.get(), per_call_s)
    # The segment table's reads may run to the end of the whole budget, the answer's own
    # reserve included (`plan_cursor`).
    _plan_ends.set(started + budget_s)
    # The first good route only, where that is a route the rider may be shown (Go,
    # `quick_applies`): the router's own route, its closures, stress and words, with no
    # search after it. The full plan follows it from the client.
    # A followed line is a single router call already: never a first route with more to come.
    quick = quick and not fixed and quick_applies(preset_name, loop, long_ride, long_calm)
    exposure = presets.exposure_for(preset_name, dials.carrying)
    # The approved Avoid-rated junctions (FOLLOWUP-ISECT-AVOID, 307-310, 335), read at
    # request time: empty as shipped.
    # Each of these is read once a request: the answer cache's key read them already where
    # it was made (`route_cache.approval`).
    avoid_list = route_cache.avoid_list()
    # A Mass Ride's rider-marked hazards (FOLLOWUP-MASSRIDE-MAP part 3, 325), read once a plan:
    # empty as shipped, and never read for another ride type (325: "for this mode only").
    hazard_list = route_cache.mass_ride_hazards() if preset_name == "mass-ride" else {}
    # The approved rider ratings of junctions (OWNER-DECISIONS 232), read the same way.
    junction_ratings = route_cache.junction_ratings()
    # The flashing beacons the map has as signals (the owner's and MDOT SHA's), the same way.
    beacons = route_cache.beacons()
    # The raters' junction ratings, read only where any are loaded. A Mass Ride's junction
    # reading keeps its own stress (`refine.events_of_raws`); its waits are scaled as any.
    raters_loaded = junction_raters.loaded()
    # The rider's target distance counts at the top of the slider only, and never on a ride's
    # re-plan (`ride_replan`): the target is the whole ride's, and the re-plan is the rest of
    # it from where the rider is. Held to it, the rest could take up to 1.25 times the whole
    # ride's target with its miles priced as cheap (`refine.distance_charge_m`), so a re-route
    # 5 km from the end of a 40 km ride could go 12 km round for a little less LTS 3 (hunt
    # V2). The rest of the ride is planned as a plan with no target is: the ceiling on what
    # is left (`presets.default_ceiling_m`) and every extra mile worth its stress.
    target_m = (
        float(dials.target_distance_m)
        if dials.target_distance_m and maxcalm and not dials.ride_replan
        else None
    )
    when = dials.when or default_when()
    # Whether a shared path's walkers are at their daytime load at the ride's time: its start
    # where it has one, else now or the dial's setting (`walk_shared.daytime_for`).
    walkers_daytime = walk_shared.daytime_for(dials.when, dials.zones_at, timezone.now())
    assist = bool(dials.assist) and preset.assist_speed_kmh is not None
    trails_off = bool(dials.trails_off)
    # "Easy MTB trails" (`core.easy_mtb`): on the ride types that offer it, and not with trails
    # off, which wins (`presets.variant_for_ride`), nor after Ride's "End mountain biking".
    easy_asked = _easy_asked(preset_name, dials)
    variant = ride_variant(preset_name, dials)
    # The weekend plan `_plan_twice` makes beside the ride's own: on the weekend graph or not
    # at all, and its route read by the ride type's own rules there (`mtb.settle`,
    # `easy_mtb.settle`), as on the ride's own graph.
    weekend_beside = dials.graph == Variant.WEEKEND.value
    # A dirt trail the rider put a stop, via or end on (the owner, 2026-10-20: "Don't plan on
    # the route, but if you enter it or mark a waypoint in it, it will continue to route
    # through"): planned on the off-road graph, where it is open, with this ride type's
    # costing; the dirt trails the plan finds for itself are left out again (`StrayTrails`,
    # `core.trail_touch`). The start alone does not (2026-10-21: "I wouldn't use that as a
    # start for routing unless "opted-in""), but on a ride's re-plan the start is the rider:
    # on a dirt trail, or after one, any dirt trail may be ridden ("If someone goes onto a dirt
    # trail, any reroutes should include dirt"). A dirt trail the rider marked closed on this
    # ride says its conditions are bad: no dirt trail at all for the rest of the ride
    # (2026-10-21: "assume that means bad riding conditions until it's opted back in").
    # A weekend ride on the standard graph's weekend twin, or an e-bike ride, where dirt
    # trails are closed just the same, follows the same rule (`TRAIL_TOUCH_VARIANTS`).
    touched_trails: frozenset[int] = frozenset()
    # "End mountain biking" from on a trail: that trail's level, the hardest the way off rides.
    exit_at: int | None = None
    per_point: tuple[frozenset[int], ...] = ()
    dirt_closed = False
    any_dirt = False
    if (
        variant in TRAIL_TOUCH_VARIANTS
        and dials.trail_touch
        and dials.follow is None
        and not dials.straight
    ):
        dirt_closed = (
            dials.dirt_closed
            # After "End mountain biking" in a ride; not Mountain Bike with no trails chosen
            # (the Surface setting's Gravel), whose dirt paths open as Default's do.
            or (dials.mtb_done and dials.ride_replan)
            or (bool(dials.blocked) and trail_touch.closed_on_dirt(dials.blocked))
        )
        # "End mountain biking" pressed on a trail (the owner, 2026-11-08: "It still routes on
        # trails if you're on one correct? It should get people back to a road or path (gravel
        # or paved) through the easiest route possible"): the trail under the rider, the
        # mountain-bike class or rated singletrack, is opened with the trails joined to it, on
        # the graph that has it (Mountain Bike's for its own rides, else the off-road one), and
        # no other trail; every other run on one is left out as a stray, as on any ride.
        exit_trails: frozenset[int] = frozenset()
        if dials.mtb_done and dials.ride_replan and points:
            if dials.trail_touched is not None:
                exit_trails = dials.trail_touched[0]
            else:
                (exit_trails,) = trail_touch.touched(
                    points[:1], reasons=trail_touch.OFF_ROAD_REASONS
                )
            if exit_trails and weekend_beside:
                # The weekend graph closes that trail and would snap the rider's fix to the
                # nearest open way, a route Ride then reads as off route (release review,
                # 2026-11-09): the ride's own plan, which opens it, answers.
                raise _GraphLeft("End mountain biking from a trail the weekend graph closes")
            if exit_trails:
                touched_trails = exit_trails
                exit_at = trail_touch.exit_level(exit_trails)
                per_point = (exit_trails, *(frozenset() for _ in points[1:]))
                variant = Variant.MTB.value if preset_name == mtb.PRESET else Variant.OFFROAD.value
        if not dirt_closed:
            per_point = dials.trail_touched
            if per_point is None:
                per_point = trail_touch.touched(points)
            # Not the start, nor the start again at the end of a loop or a round trip.
            # The weekend plan beside a ride's own (`weekend_beside`) tests every point: the
            # ride's own graph opens the trail its start (or a loop's end) is on, where the
            # weekend graph would snap it to the nearest open way instead (hunt 3, PL3-6).
            chosen = per_point if dials.ride_replan or weekend_beside else per_point[1:]
            if (
                not dials.ride_replan
                and not weekend_beside
                and len(points) > 1
                and is_round_trip(points)
            ):
                chosen = chosen[:-1]
            # On a ride's re-plan the start is the rider's fix, and being within TOUCH_M of a
            # dirt trail is not being on it (hunt V5): a re-route on a paved trail where a horse
            # trail crosses or runs beside opened every dirt trail for the rest of the ride.
            # With the rider's heading, the trail under the fix counts only where it runs the
            # way the rider is going (`trail_touch.followed`), and then, the rider being on
            # dirt, any dirt trail may be ridden ("If someone goes onto a dirt trail, any
            # reroutes should include dirt"). Without one, the trail under the fix is opened
            # with the trails joined to it, as a stop on it is, and no other.
            on_dirt = False
            fix_heading = dials.fix_heading if dials.fix_heading is not None else dials.heading
            if dials.ride_replan and per_point and per_point[0]:
                if fix_heading is None:
                    start_trails = per_point[0]
                else:
                    start_trails = trail_touch.followed(points[0], fix_heading, per_point[0])
                    on_dirt = bool(start_trails)
                chosen = (start_trails, *chosen[1:])
            touched_trails = frozenset().union(*chosen)
            any_dirt = dials.ride_replan and (dials.dirt_ridden or on_dirt)
            if touched_trails or any_dirt:
                if weekend_beside:
                    # The ride's own graph opens the trail; the weekend graph never does.
                    raise _GraphLeft("a point is on a dirt trail the weekend graph closes")
                variant = Variant.OFFROAD.value
    # Bike lanes are "none" in the breakdown on a ride that takes the roadway (Mass
    # Ride, whose own graph is no-trail), not on every trails-off ride.
    lanes_as_roadway = preset.variant == Variant.NO_TRAIL.value
    avoid_gravel = bool(dials.avoid_gravel)
    costing = ride_costing(preset_name, stress_dial, hills_dial, assist, dials)
    # Said of each request as it is sent (`ferries.sent`), not on the plan's own costing: lifted
    # where there is no way without one, and a trace follows whatever was ridden.
    costing["bicycle"].pop("exclude_ferries", None)
    ferry_rule = ferries.begin(
        dials.avoid_ferries and not following,
        dials.ride_replan,
        timezone.localtime(dials.zones_at, ridetime.ZONE).date() if dials.ferry_seasons else None,
    )
    if following and dials.follow_exact:
        # The manual mode: the file is followed the way it goes, a one-way ridden against its
        # traffic, a turn the map restricts and a way closed to bicycles (a road the police
        # close for a parade) matched as ridden. Otherwise the ride type's rules hold, and
        # the router goes round where the file breaks them (`_followed`).
        costing["bicycle"].update(follow.EXACT)
    request = {
        "locations": [
            {
                "lon": lon,
                "lat": lat,
                "type": location_type(index, len(points), dials.vias),
                "radius": location_radius(index, len(points), dials.vias),
                **circle_park_filter(lon, lat),
            }
            for index, (lon, lat) in enumerate(points)
        ],
        "costing": "bicycle",
        "costing_options": costing,
        "elevation_interval": ELEVATION_INTERVAL_M,
        "date_time": {"type": 3, "value": planning_time(when=when)},
        # Maneuvers, without their narrative: the destination maneuver says which side of
        # the street the destination is on (`arrival_side_of`, v0.7.0 "Go riding fixes" 5).
        "directions_type": "maneuvers",
        "units": "kilometers",
    }
    if dials.exclude_points:
        request["exclude_locations"] = [
            {"lon": lon, "lat": lat} for lon, lat in dials.exclude_points
        ]
    if dials.heading is not None and not following and not loop:
        # Only the ways that set off within HEADING_TOLERANCE_DEG of the rider's heading.
        request["locations"][0].update(
            heading=round(dials.heading) % 360, heading_tolerance=HEADING_TOLERANCE_DEG
        )
    # Live work zones (FOLLOWUP-WORKZONES, 341-349), in force at the ride time: a closure
    # to bicycles is left out of every request this plan makes (the derived requests
    # copy this one), and the zones a rider may pass are weighed once the router has
    # answered (`work_zones.settle_penalties`). None where no refresh has ever run.
    # The roads the rider marked closed on this ride (v0.8.2): left out as a closure is,
    # after the closures' own rings, and kept out where those are let back in. They take
    # the router's polygon budget first (the latest kept), and the closures fit the rest.
    # The strips across dirt trails a plan found for itself (`plan`) are always kept, a few
    # metres each: the rider's own fit beside them, the earliest let go first.
    strips = [[list(p) for p in ring] for ring in dials.trail_strays]
    # A Mass Ride's rail streets (OWNER-DECISIONS 289, `core.mass_rails`): left out as the
    # strips are, cut where a way crosses them so the rails are still crossed. A ride's
    # re-plan keeps the stretch by the rider open, so the rider can set off.
    if rail_lines:
        strips += mass_rails.rings(rail_lines, keep_near=points[:1] if dials.ride_replan else ())
    blocked = work_zones.blocked_rings(dials.blocked)
    # The stretch of the planned line a ride's re-route left (`Dials.left`), before the marked
    # roads, which give way to it: it is a few hundred metres and goes where it does not fit.
    left = work_zones.left_rings(dials.left, points[:1]) if dials.left else []
    if left and _over_budget(strips + left):
        left = []
    while blocked and _over_budget(strips + left + blocked):
        blocked = blocked[1:]
    blocked = strips + left + blocked
    # What the plan does before it reads the work zones: its points, a Mass Ride's rail
    # streets and hazards (table reads only that ride makes), the request (round 3 review
    # 2026-12-10, C 5: a Mass Ride's time rose with the same route and no step said where).
    timing.step("setup")
    zones_plan = work_zones.plan_zones(
        points,
        when,
        bypass=dials.closure_bypass,
        reserve=work_zones.rules.budget_used(blocked),
        now_only=dials.closures_now,
        at=dials.zones_at,
        reach_m=zones_reach_m(points, climb_seek, hills_dial, target_m, preset_name),
    )
    if zones_plan is not None:
        zones_plan.blocked = blocked
        zones_plan.exclude = list(zones_plan.exclude) + blocked
    timing.step("zones_read")
    on_foot = foot_closures(asked_points, when, dials)
    if zones_plan is not None and following:
        # The file's line is followed through them: each is warned of in red instead.
        work_zones.drop_exclusions(request, zones_plan)
    elif zones_plan is not None and zones_plan.exclude:
        request["exclude_polygons"] = list(zones_plan.exclude)
    elif blocked:
        request["exclude_polygons"] = list(blocked)
    # Past the detent the hills slider is a climb search among the router's
    # alternatives. Valhalla computes alternatives only between two locations,
    # and not inside a long ride's budget, so anything else keeps the route
    # the detent gives and says so.
    # Below it the slider also weighs sustained climbs and brake-riding
    # descents (routemaker.climbs; the owner, 2026-09-28) among the same
    # alternatives, by `-hills/100`.
    # "Fine with hills" asks for them as the avoid half does, inside its shorter span:
    # it is where the E-bike ride type starts (242).
    avoiding = hills_dial < 0
    seek_limited = "calm_first" if calm_seek or calm_tolerate else None
    if climb_seek or avoiding or direct_tolerate:
        span_limit = SEEK_MAX_SPAN_M if climb_seek else AVOID_MAX_SPAN_M
        if len(points) != 2 and not (climb_seek and legs_seekable(points, long_ride)):
            # A loop runs through its start again, so it is never two points: it says it is a
            # loop, not that it has stops the rider did not add (review 2026-12-02, R4). A
            # climb search with stops or on a loop seeks leg by leg (`hill_seek`), with no
            # alternatives (the router gives them between two points only).
            seek_limited = "loop" if loop else "two_points"
        elif len(points) != 2:
            pass
        elif long_ride or haversine(Point(*points[0]), Point(*points[1])) > span_limit:
            seek_limited = "long_ride"
        elif not quick:
            request["alternates"] = SEEK_ALTERNATES
    # Mountain Bike ranks the router's own routes by its trail rules (`core.mtb`): two-point
    # plans ask for them, as the hills search does.
    if preset_name == mtb.PRESET and len(points) == 2 and not long_ride:
        request.setdefault("alternates", SEEK_ALTERNATES)
    # Planned for possible ice or snow (`routemaker.ice_spots`): the router's own routes are
    # asked for as the hills search asks, inside the avoid half's span, so there is another
    # way to choose when the first rides a steep descent (the review of PR #1541: the Default
    # ride asked for none, and its route never changed).
    if (
        ice_spots.scale(dials.ice)
        and preset_name != presets.RUN
        and preset_name not in presets.ON_FOOT_PRESETS
        and len(points) == 2
        and not (long_ride or quick or fixed)
        and haversine(Point(*points[0]), Point(*points[1])) <= AVOID_MAX_SPAN_M
    ):
        request.setdefault("alternates", SEEK_ALTERNATES)
    # A twin not served falls back (`twin_fallback`), Road Bike's weekend twin to the paved
    # graph and on to the standard one if that is not served either.
    if (
        weekend_beside
        and variant in TWIN_VARIANTS
        and (_twin_down(variant) or not _is_promoted(variant))
    ):
        raise RouterUnavailable("the weekend graph is not being served")
    # The graph this ride plans on where it is served: the answer says so where it was not
    # (`graph_fallback_from`).
    own_graph = variant
    variant = _served_variant(variant)
    # The first router call: the plan's own request, or the trace of the followed line.
    if following:
        asked = follow.request_for(dials.follow, points, request)
    elif drawing:
        asked = {**request, DRAWN_KEY: dials.straight}
    elif dials.turn_at is not None:
        # Through the signal as Valhalla's "via": a U-turn may be made there, and no leg begins.
        # The first ask alone: what the plan asks after it does not, and `_turn_at_signal`
        # checks the route it answers.
        first, *rest = request["locations"]
        via = {"lon": dials.turn_at[0], "lat": dials.turn_at[1], "type": "via"}
        others = {k: v for k, v in request.items() if k != "alternates"}
        asked = {**others, "locations": [first, via, *rest]}
    else:
        asked = request

    # The calm search's ask for the router's alternatives (below, "early_alternates") depends
    # on the request alone, but for its target-length test: where every other condition holds
    # and there is no target to test, it starts now, beside the first route, instead of after
    # it (routing speed 2026-12-13, item 1). It is used below only where the ask made there
    # would be the same ask (the same graph and request); otherwise it is cancelled and,
    # where wanted, asked again there as before.
    def early_alternates_wanted() -> bool:
        # Read when called: the request as it then is.
        return _early_alternates_wanted(
            stress_dial, request, points, quick, fixed, loop, long_calm, preset_name, long_ride,
            climb_seek, deadline,
        )  # fmt: skip

    alternates_ahead = None
    if (
        early is not None
        and not fixed
        # Where the target test could yet refuse it, it is asked after the route as before.
        and not (maxcalm and target_m is not None)
        and early_alternates_wanted()
    ):
        from . import refine

        # Its deadline is no earlier than the ask made after the first route would have
        # had (`ask_alternates_early`'s `beside_first`).
        alternates_ahead = refine.ask_alternates_early(
            variant, request, deadline, beside_first=True
        )
        if alternates_ahead is not None:
            early.append(alternates_ahead.future)
    # The middle check's route (`no_busier_than_middle`) depends on the request alone too, and
    # every plan that avoids hills asks for it: beside the first route, not after it.
    middle_costing = None
    middle_ahead = None
    if avoiding and not quick and not fixed:
        middle_costing = _same_pace(
            presets.with_rider_choices(
                presets.costing(preset_name, stress_dial, 0, assist=assist),
                dials.turn_choice,
                dials.paved,
            ),
            request,
        )
        # Not on a Mass Ride, whose route is chosen by capacity, nor of a twin graph, which may
        # be down and is then asked once.
        if early is not None and preset_name != "mass-ride" and variant not in TWIN_VARIANTS:
            middle_ahead = _ask_middle_early(request, variant, middle_costing, deadline)
            if middle_ahead is not None:
                early.append(middle_ahead[2])
    # How long the first router call took, fallbacks included: what one more ask of a route
    # this long and its trace are expected to take (`_sidewalks_router`'s budget). Timed on
    # `timing.now`, as `_call` times each call: a duration, not a read of the budget, so the
    # plan reads `clock()` exactly as often as it did before this timing was added.
    # A kept answer (`core.router_memo`) counts the time the router took for it, so a repeat
    # plan sizes its later rounds as the first did, not as if the router had answered at once.
    # A fresh count: sibling plans (the weekend plan, `_fast_ahead`) share the context's
    # list until each begins its own window, and their hits are not this route's time.
    router_memo.begin_window()
    first_asked_at = timing.now()
    replayed_before = router_memo.replayed_s()
    try:
        # Twins that refused with no edge, remembered as down only once a graph they fall
        # back to answers.
        refused: list[tuple[str, int | None]] = []
        while True:
            try:
                answer, timed_out = _route(variant, asked, deadline)
                if variant in TWIN_VARIANTS:
                    _mark_twin(variant, True)
                break
            except RouterUnavailable as error:
                # The weekend graph is a fourth router, and a deployment that has
                # not built it yet - or one whose weekend router is down or hung -
                # still answers a weekend ride, on the graph it is the twin of
                # (`twin_fallback`). The answer names the graph it came from, and the
                # failure is remembered for WEEKEND_FAILURE_TTL_S.
                if variant not in TWIN_VARIANTS:
                    raise
                _twin_unanswered(variant, error)
                if weekend_beside:
                    raise
                fallback = twin_fallback(variant)
                logger.warning(
                    "the %s router did not answer; planning on the %s graph", variant, fallback
                )
                # A fallback already known down or not promoted is passed over, not asked
                # and waited out again (Road Bike's weekend twin falls back to the paved one).
                variant = _served_variant(fallback)
            except RouterRefused as refusal:
                # A weekend router with no tiles - started on an empty directory
                # before the first weekend promotion, or after a rollback withdrew
                # it - stays up and answers every ride 170/171, "no suitable
                # edges" (OPS review, 2026-09-28). That is asked of the graph it falls
                # back to too, and only if that graph answers is the weekend one taken
                # to be missing its tiles and remembered as down; a point the standard
                # graph cannot place either is a real refusal and is reported as one.
                if variant not in TWIN_VARIANTS or refusal.code not in NO_EDGE_CODES:
                    raise
                if weekend_beside:
                    # Beside the ride's own plan the weekend graph never falls back: it is
                    # only taken as missing its tiles if the graph it is the twin of answers.
                    _route(twin_fallback(variant), asked, deadline)
                    _mark_twin(variant, False)
                    raise RouterUnavailable("the weekend router placed no edge") from refusal
                refused.append((variant, refusal.code))
                variant = _served_variant(twin_fallback(variant))
        for twin, code in refused:
            _mark_twin(twin, False)
            logger.warning(
                "the %s router placed no edge the %s graph could (code %s); "
                "planning on the %s graph",
                twin,
                variant,
                code,
                variant,
            )
        if timed_out and not (calm_seek or calm_tolerate):
            seek_limited = "timed_out"
    except RouterRefused as refusal:
        if refusal.code in REQUEST_LIMIT_CODES:
            raise TooLong(str(refusal)) from refusal
        if refusal.code not in NO_PATH_CODES | NO_EDGE_CODES:
            logger.warning(
                "the %s router refused a route request (%s, code %s): %s",
                variant,
                refusal.status,
                refusal.code,
                refusal,
            )
        # The rider's drawn legs stay drawn (`_drawn`).
        straight = dials.straight
        answer, timed_out = _after_no_way(
            ferry_rule,
            asked,
            variant,
            request,
            refusal,
            zones_plan,
            points,
            deadline,
            (lambda asked: {**asked, DRAWN_KEY: straight}) if drawing else (lambda asked: asked),
        )

    # Which of its ferries stay (`core.ferries`), before anything is asked beside this route.
    ferry_said = ferries.Settled(answer)
    traces = {} if traces is None else traces
    if not fixed:
        if early and ferries.crossings(answer.get("trip") or {}):
            # Asked before it was decided: asked again under the rule.
            for future in early:
                future.cancel()
            alternates_ahead = middle_ahead = None
        ferry_said = _settle_ferries(
            answer, request, points, ferry_rule, variant, costing, when, deadline, traces
        )
        answer = ferries.kept(ferry_said.answer) or ferry_said.answer
    elif ferry_rule.avoid and not ferry_rule.none:
        # Beside legs the rider drew: a boat only where a run of the others had no other way.
        ferry_said.needed = bool(ferries.crossings(answer.get("trip") or {}))
    timing.mark("route")
    first_route_s = timing.now() - first_asked_at + (router_memo.replayed_s() - replayed_before)
    # The graph that answered, the weekend twin's fallback included: what the route's
    # readings of timed closures follow (`car_free_reading`, hunt X1).
    _routed_graph.set(variant)
    delays = None
    if zones_plan is not None and not fixed:
        answer = work_zones.settle_penalties(
            answer,
            request,
            zones_plan,
            lambda trial: _route(variant, trial, deadline)[0],
            lambda: deadline.at - clock(),
        )
    # This plan's traces, so a route the guards traced is not traced again; `plan`'s, where
    # it re-plans without stray dirt trails, so a later round does not trace them again.
    if (touched_trails or any_dirt) and variant in STRAY_GRAPHS:
        # The router's own route is checked for stray dirt trails at once, before the search
        # and anything started beside it, so a round that strays starts again without them
        # now instead of after the whole search (audit S12, part 1; the owner, 2026-10-27
        # 7:52 PM ET: "make the banked changes"). Its traces are the plan's, which the search
        # and the answer read again, so a route that does not stray is traced once as before.
        stray = _early_strays(
            answer.get("trip") or {},
            variant,
            costing,
            deadline,
            traces,
            touched_trails,
            any_dirt,
            exit_at,
        )
        if stray:
            raise StrayTrails(tuple(stray), per_point)
    if zones_plan is not None and not fixed:
        # What each closure did to this route and the time its detour adds (v0.7.0,
        # "Closures on the map"): the card's "Detour adds about 4 min". It changes no
        # route, so it runs beside the rest of the plan (v0.7.0 "Faster routing", step
        # 3) and is waited for before the closures are written on the answer.
        delays = parallel.submit(
            work_zones.measure_delays,
            answer,
            dict(request),
            zones_plan,
            lambda trial, variant=variant: _route(variant, trial, deadline)[0],
            lambda: deadline.at - clock(),
        )
        timing.mark("zones")
    routed_at = clock()
    trips = [answer.get("trip") or {}] + [
        (alternate or {}).get("trip") or {} for alternate in answer.get("alternates") or []
    ]
    # The calm search's ask for the router's alternatives (`refine._router_alternates`)
    # depends on the request alone: where the search will make it, it starts now on the
    # pool, beside the reading of this route, instead of after it (v0.13.0 routing audit,
    # S2). Not where the plan asked for them itself, nor where the target fitting will
    # ask again with another request (this route is past the target).
    early_alternates = None
    if (
        not (maxcalm and target_m is not None and _trip_length_m(trips[0]) > target_m)
        and early_alternates_wanted()
    ):
        from . import refine

        if alternates_ahead is not None and (
            alternates_ahead.variant == variant
            and alternates_ahead.request == refine._alternates_request(request)
        ):
            # The ask started beside the first route is this very ask.
            early_alternates, alternates_ahead = alternates_ahead, None
        else:
            early_alternates = refine.ask_alternates_early(variant, request, deadline)
            if early_alternates is not None and early is not None:
                early.append(early_alternates.future)
    if alternates_ahead is not None:
        # Not this plan's ask after all: not sent where it has not started.
        alternates_ahead.future.cancel()
    avoid_weight = -hills_dial / 100 if avoiding else 0.0
    # Steep grades warned of and priced either way (`routemaker.steep_grades`): a Mass Ride
    # and a Novice and Nervous ride, wherever the hills slider sits.
    steep_ride = preset_name in steep_grades.RIDE_TYPES
    # The directions it is warned of them in: those two, and unpriced, Cargo, Tandem and E-bike.
    steep_warned = steep_grades.warned_directions(preset_name)
    # Planned for possible ice or snow (`routemaker.ice_spots`, the owner, 2026-12-06): a
    # bike ride the page asked it for. A run and a walk are weighed for it where their ways
    # are chosen (`walk_pricing.icy`), not here.
    # Its weight grows with how likely the page reads the ice (`ice_spots.scale`); 0: not asked.
    ice_ride = (
        ice_spots.scale(dials.ice)
        if preset_name != presets.RUN and preset_name not in presets.ON_FOOT_PRESETS
        else 0.0
    )
    # The riders' snow and ice reports round the plan, priced for it
    # (`routemaker.winter_reports.weigh`; the owner, 2026-12-06: "current and historic data
    # should be factored in"): read once, only on a plan for ice. A read that fails prices none.
    ice_reports: tuple = ()
    if ice_ride and not fixed:
        # A loop or a target may stray from its points by half its length.
        ice_reports = winter_priced(points, ice_ride, float(dials.target_distance_m or 0))
    # DC's streets its plows have finished (`routemaker.plowed`, the owner, 2026-12-09): their
    # descents count as clear (their bridges keep their price). Read once a request, only on a
    # plan for ice; what was last read, never waited for (`core.plowed_streets`).
    plowed = route_cache.plowed() if ice_ride and not fixed else None
    # How the route choice prices climbing (`HillPrice`): the rider's weight and speed, the
    # slider's steepness scale, the router's own charge to take off, the avoid half's descents.
    hill_price = HillPrice(
        mass_kg=presets.system_weight_for(preset_name, dials.carrying, dials.system_weight_kg),
        flat_ms=refine_flat_speed_ms(costing),
        hills=hills_dial,
        use_hills=float((costing.get("bicycle") or {}).get("use_hills", 1.0)),
        descent_weight=avoid_weight,
        brake_grade=preset.brake_grade,
        steep=steep_ride,
        ice=ice_ride,
        plowed=plowed,
        assist_w=assist_watts_for(preset_name, assist),
        # Every plan for ice but Mountain Bike's (fat bikes: the ice is a price only). It was
        # the rides that avoid hills alone (the slider's avoid half, or one that prices steep
        # grades); the direct guard held every ride with a rule of its own, and the two were
        # made this one (the coordinator's choice for the owner, 2026-12-10: our default,
        # unmeasured). A hold on swaps, never a closure.
        ice_hold_steep=bool(ice_ride) and preset_name != mtb.PRESET,
    )
    # The detour check's direct route depends on the request alone: where it will surely be
    # asked for, it starts now on the pool, beside the search, as the early alternatives do
    # (audit S23). Not on a first route or the rider's own line (no detour check), nor where
    # the target fitting will ask with another request. One not read is cancelled however
    # the plan ends (`_plan_round`; one already running ends at its own deadline).
    early_direct: dict[tuple[str, str], Future] = {}
    if not (quick or fixed or (maxcalm and target_m is not None)):
        early_direct = _ask_direct_early(
            _trip_length_m(trips[0]),
            sum(haversine(Point(*a), Point(*b)) for a, b in zip(points, points[1:], strict=False)),
            request,
            variant,
            preset_name,
            (stress_dial, assist, avoid_gravel, dials.turn_choice, dials.paved),
            deadline,
            traces,
        )
        if early is not None:
            early.extend(early_direct.values())
    # The hill seek (FOLLOWUP-HILL-SEEK, 205): routes through the climbs near the line
    # join the router's own, where the climb search runs at all; without the climbs
    # file it asks nothing and the search is the router's alternatives alone, as before.
    # Not on a round trip (it ends within LOOP_SAME_M of its start): the corridor round
    # a line of no length is a circle, and a route there through a climb is an
    # out-and-back up it and down again, not a ride through it. A loop has its stops
    # (`loop_points`), so it is already a two-point limit; this is the start and end
    # put on one place.
    timing.step("early")
    # Two points on one place: a round trip with no leg to seek along. A loop or a plan with
    # stops is sought leg by leg (`seek_legs_of`), each leg between two places.
    round_trip = len(points) == 2 and (
        haversine(Point(*points[0]), Point(*points[-1])) <= LOOP_SAME_M
    )
    sought = None
    if climb_seek and seek_limited is None and not round_trip and not quick and not fixed:
        sought = hill_seek(
            trips,
            points,
            request,
            variant,
            deadline,
            presets.seek_distance_ratio(hills_dial),
            avoid_gravel,
        )
        trips = trips + sought.trips + ([sought.road] if sought.road else [])
    timing.step("hill_seek")
    # The dirt seek (`core.dirtseek`; the route-fitness review of 2026-12-10, 04-1 and 04-5):
    # Gravel goes looking for gravel and Mountain Bike for trail up to the rider's level,
    # between the plan's first point and its second: a two-point plan, or a loop's way out
    # and its way back (`dirtseek.seek_legs`). Not with stops, on a round trip from
    # one place, a ride's re-plan, a target distance, a long ride, the weekend plan beside the
    # ride's own, nor where Mountain Bike's own graph is not the one answering (the standard
    # graph has no singletrack to ride). Gravel on a fallback graph still seeks: a run that
    # graph does not ride is not chosen, its route having no more unpaved than the router's.
    # Imported here, as the hill seek is: `core.hillseek` imports this module on its way in.
    from . import dirtseek

    dirt_kind = (
        dirtseek.TRAIL
        if preset_name == mtb.PRESET and variant == Variant.MTB.value and not dials.mtb_done
        else dirtseek.GRAVEL
        if preset_name == "gravel"
        else None
    )
    dirt = None
    dirt_from = len(trips)
    if (
        dirt_kind is not None
        and not (quick or fixed or long_ride or trails_off or weekend_beside)
        and not (dials.ride_replan or dials.target_distance_m)
        # Nor on a plan for ice or snow (dirt is not plowed), one asked to keep to pavement, or
        # an out and back (its way back is the router's own, not the way out). Mountain Bike
        # seeks on ice too: it pays no snow price (the fat-bike rule; residual panel
        # 2026-12-11, Mountain Bike 7).
        and not ((ice_ride and dirt_kind != dirtseek.TRAIL) or dials.paved or avoid_gravel)
        and not dials.out_and_back
        and len(points) == (3 if loop else 2)
        and LOOP_SAME_M < haversine(Point(*points[0]), Point(*points[1])) <= SEEK_MAX_SPAN_M
        and len(trips[0].get("legs") or []) == len(points) - 1
    ):
        # The router's own route is traced at this costing whatever the seek finds (by the
        # choice among the seek's routes, the hills choice or the search after it): started
        # now, beside the seek's asks (round 4, 2026-12-10, speed).
        prefetch_traces(variant, costing, [trips[0]], deadline, traces, at_least=1)
        dirt = dirt_seek(
            dirt_kind, trips, points, request, variant, deadline,
            mtbmode.clamp_level(dials.mtb_level),
        )  # fmt: skip
        trips = trips + dirt.trips
    timing.step("dirt_seek")
    # A plan for ice chooses among the router's routes by the price the search reads them
    # with (`ice_reader`, `refine.read_ice`: descents, bridges, riders' reports, snow), not
    # by its descents alone (the all-types panel of 2026-12-10, B2). All the trips or none, so
    # no two are compared by different prices; their traces are the ones the search reads
    # them by, started together, and only inside the time the middle's check keeps to
    # (MIDDLE_TRACE_RESERVE_S, MIDDLE_MIN_S). A climb search reads only the candidates it
    # weighs (`seek_price`).
    ice_weighed: list[bool] = []
    if ice_ride and len(trips) > 1 and not (fixed or quick or climb_seek):
        ice_by = Deadline(deadline.at - MIDDLE_TRACE_RESERVE_S, deadline.per_call_s)
        if ice_by.at - clock() < MIDDLE_MIN_S:
            _skipped_for_time()
        else:
            prefetch_traces(variant, costing, trips, ice_by, traces)
            ice_read = ice_reader(
                variant, costing, when, ice_by, traces, ice_ride, preset_name != mtb.PRESET,
                ice_reports, plowed, lanes_as_roadway, exposure,
                presets.snow_scale(preset_name), presets.snow_path_exposure(preset_name),
            )  # fmt: skip
            if all([ice_read(one) is not None for one in trips]):
                hill_price = dataclasses.replace(hill_price, ice_read=ice_read)
    timing.step("ice_choice")
    # A Mass Ride chooses among the router's routes by road capacity for its ride size
    # (`choose_by_capacity`), its climbing priced as the rest of this choice prices it.
    ride_size = mass_route.fit_ride_size(dials.ride_size)
    # The router gives alternatives only between two points and on the avoid half
    # (`AVOID_MAX_SPAN_M`), where a Mass Ride starts: with stops or vias, or a longer span, its
    # route is the router's own and `mass_capacity` only reports on it.
    capacity_choice = None
    if preset_name == "mass-ride" and not fixed and not quick and len(trips) > 1:
        # One more route where every route the router gave rides a steep stretch, weighed
        # with the rest and kept only where chosen (`steep_candidate`; the r5 panel, Mass
        # Ride 2: Georgetown to Tenleytown climbed Wisconsin Ave at 7-8% on all three).
        steep_said: dict = {}
        steep_extra = steep_candidate(trips, request, variant, deadline, steep_said)
        weighed_trips = [*trips, steep_extra] if steep_extra is not None else trips
        chosen, capacity_choice = choose_by_capacity(
            weighed_trips,
            # The group's climbing by its own flow model (`mass_hill_s`; Mass Ride 1).
            lambda one: mass_hill_s(
                one,
                hill_price,
                _quiet_cost(costing),
                ride_size,
                lambda t: capacity_stretches(variant, costing, t, when, deadline, traces),
            ),
            ride_size,
            variant,
            costing,
            when,
            deadline,
            traces,
        )
        if capacity_choice is not None:
            # Why no route round the steep stretches was weighed, where none was (round 10).
            capacity_choice["steep_extra"] = steep_said
        if chosen == len(trips):
            trips.append(steep_extra)
        # Its ice is priced in that choice (item 10 of the all-types panel, B6): said on the
        # answer (`ice.applied`) where the routes were read for it.
        if capacity_choice is not None and hill_price.ice_read is not None:
            ice_weighed.append(True)
    elif (
        preset_name == "mass-ride"
        and not fixed
        and not quick
        and not long_ride
        and len(trips) == 1
        and len(points) > 2
    ):
        # With stops, or a loop: chosen by the same score leg by leg (`mass_legs_by_capacity`;
        # the R7 panel, Mass Ride 2). The route chosen is weighed beside the router's own,
        # which stays first, as the steep candidate is.
        by_leg, capacity_choice = mass_legs_by_capacity(
            trips[0],
            request,
            lambda one: mass_hill_s(
                one,
                hill_price,
                _quiet_cost(costing),
                ride_size,
                lambda t: capacity_stretches(variant, costing, t, when, deadline, traces),
            ),
            ride_size,
            variant,
            costing,
            when,
            deadline,
            traces,
        )
        chosen = 0
        if by_leg is not trips[0]:
            trips.append(by_leg)
            chosen = 1
    climb_worth: dict = {}
    # The legs on which the route kept rides what a seek went looking for, and that route.
    sought_legs: tuple[int, ...] = ()
    sought_trip = None
    if capacity_choice is not None:
        pass  # chosen by capacity, above
    elif fixed:
        chosen = 0
    elif climb_seek:
        ratio = presets.seek_distance_ratio(hills_dial)
        climbs_near = _guard_climbs(sought, points, _trip_length_m(trips[0]) * ratio)
        # What each candidate worth its length and turns is charged for its waits and busy
        # road (`seek_prices`), each read once.
        seek_read: dict[int, tuple[float, ...] | None] = {}
        # On a plan for ice a candidate's ice price counts with its waits, both seconds of
        # flat riding: a climb must be worth the icy descent it brings (Mountain Goat priced
        # no ice at all: the all-types panel of 2026-12-10, B6). Read from the traces the
        # prices above already asked for; a candidate it cannot be read for is not chosen.
        seek_ice = (
            ice_reader(
                variant,
                costing,
                when,
                deadline,
                traces,
                ice_ride,
                preset_name != mtb.PRESET,
                ice_reports,
                plowed,
                lanes_as_roadway,
                snow_scale=presets.snow_scale(preset_name),
            )  # fmt: skip
            if ice_ride
            else None
        )

        # Each candidate's LTS 4 and Avoid metres, read with its price (the approach guard),
        # what that figure is made of and what its busy charge is made of (`seek_prices`).
        seek_lts4: dict[int, float] = {}
        seek_lts4_parts: dict[int, dict] = {}
        seek_busy: dict[int, dict] = {}

        def seek_price(index: int) -> tuple[float, ...] | None:
            # On a plan for ice, the ice apart (a third figure): `choose_climb` counts it
            # signed, so a candidate with less ice than the router's own is credited for it
            # (the residual panel of 2026-12-11, r5 Mountain Goat 4: only the excess counted).
            if index not in seek_read:
                read = seek_prices(
                    variant, costing, trips[index], when, deadline, traces, exposure,
                    lts4=lambda metres, at=index: seek_lts4.__setitem__(at, metres),
                    detail=lambda parts, busy, at=index: (
                        seek_lts4_parts.__setitem__(at, parts),
                        seek_busy.__setitem__(at, busy),
                    ),
                )  # fmt: skip
                if read is not None and seek_ice is not None:
                    iced = seek_ice(trips[index])
                    read = None if iced is None else (read[0], read[1], iced)
                    if iced is not None:
                        ice_weighed.append(True)
                seek_read[index] = read
            return seek_read[index]

        # A candidate that rides a private drive through, where the router's own route does
        # not, is passed over: the seek reads climb, not the graph's destination-only charge
        # (`core.fit_round.seek_choice`; route-fitness review 04, 2026-12-10).
        # It chooses among the trips still kept, so a price is asked by the kept trip's own
        # place in `trips`.
        from . import fit_round

        place = {id(one): index for index, one in enumerate(trips)}

        chosen = fit_round.seek_choice(
            trips,
            lambda kept: choose_climb(
                kept,
                ratio,
                climbs_near,
                points,
                prices=lambda index: seek_price(place[id(kept[index])]),
                flat_speed_ms=refine_flat_speed_ms(costing),
                turn_s=dials.turn_cost_s
                if dials.turn_cost_s is not None
                else max(
                    presets.CALM_MANEUVER_PENALTY_S,
                    float((costing.get("bicycle") or {}).get("maneuver_penalty") or 0),
                ),
                said=climb_worth,
                lts4_m=lambda index: seek_lts4.get(place[id(kept[index])]),
                lts4_parts=lambda index: seek_lts4_parts.get(place[id(kept[index])]),
                busy_by=lambda index: seek_busy.get(place[id(kept[index])]),
                # The priced routes' traces at once (as `dirt_choice` starts its own).
                ahead=lambda indices: prefetch_traces(
                    variant, costing, [kept[index] for index in indices], deadline, traces
                ),
            ),
            lambda one: _through_run_m(one, variant, costing, when, deadline, traces, points),
        )
        # On a plan for ice the route kept is read for its ice too, the router's own where no
        # candidate was weighed (its traces are the answer's own): the answer says what snow it
        # rides (`ice.snow_m`, `applied`; the residual panel of 2026-12-11, r5 Mountain Goat 4:
        # `applied: false, snow_m: null` on 10.9 to 23 km of snowy towpath).
        if seek_ice is not None and not ice_weighed:
            prefetch_traces(variant, costing, [trips[chosen]], deadline, traces)
            if seek_ice(trips[chosen]) is not None:
                ice_weighed.append(True)
        # Whether the route kept is the seek's plain road route (`hill_seek`).
        if sought is not None and trips[chosen] is sought.road:
            climb_worth["road"] = True
        # The legs the route kept rides a sought climb on (`hillseek.seek_legs`).
        if sought is not None and sought.legs is not None:
            for index, one in enumerate(sought.trips):
                if trips[chosen] is one:
                    sought_legs, sought_trip = sought.legs[index], one
    elif direct_tolerate or avoiding:
        # Never a busier route for it (`calmer_or_own`, "Traffic wins").
        chosen = calmer_or_own(
            trips,
            choose_by_hills(trips, hill_price, _quiet_cost(costing)),
            variant,
            costing,
            when,
            deadline,
            traces,
            exposure,
        )
    elif (steep_ride or ice_ride) and not calm_tolerate:
        # Elsewhere on the slider a Mass Ride or Novice ride still weighs its steep grades
        # alone (`choose_by_steep`), never a busier route for it.
        chosen = calmer_or_own(
            trips,
            choose_by_steep(trips, hill_price, _quiet_cost(costing)),
            variant,
            costing,
            when,
            deadline,
            traces,
            exposure,
        )
    else:
        chosen = 0
    dirt_info = None
    # Whether the start's pass rule runs on this plan (`pass_walk_start`, below), and what it
    # would cut of a route's beginning: Mountain Bike's dirt choice reads LTS 4 as ridden
    # (round 10; r9 panel 2026-12-11, Mountain Bike 1). One walk asked a route at most,
    # inside `walk_leg`'s own cap and only where the route comes back past its start; kept
    # by the first leg's shape, so a route is asked once.
    start_pass_on = (
        not (loop or fixed or quick)
        and preset_name != "mass-ride"
        and 0 not in moved_indices
        and not dials.ride_replan
        and dials.heading is None
        and dials.fix_heading is None
    )
    start_cuts: dict[str, float] = {}

    def start_pass_of(one: dict, said: dict | None = None):
        # The start's pass rule as this plan asks it: one call, so the ranking's cut below and
        # the answer's (after the passes) are the same rule.
        # Real seconds only (round 10, Y): the router's turn charge is not time.
        return pass_walk_start(one, asked_points[0], deadline, on_foot, said=said)

    def start_cut_m(one: dict) -> float:
        if not start_pass_on:
            return 0.0
        key = ((one.get("legs") or [{}])[0]).get("shape", "")
        if key not in start_cuts:
            try:
                begun = start_pass_of(one)
            except (DeadlineExceeded, RouterUnavailable, RouterRefused):
                begun = None
            start_cuts[key] = float(begun[2]["cut_m"]) if begun is not None else 0.0
        return start_cuts[key]

    if dirt is not None:
        dirt_info = {"kind": dirt_kind, "ratio": dirtseek.BUDGET_RATIO[dirt_kind], **dirt.info()}
        if dirt.trips and capacity_choice is None:
            chosen, said = dirt_choice(
                dirt_kind, trips, chosen, range(dirt_from, len(trips)), variant, costing, when,
                deadline, traces, exposure, dials.mtb_level, dials.mtb_preferred,
                # A plan for ice: the price the trips were read with above (`ice_choice`),
                # where every one of them was read.
                ice_read=hill_price.ice_read if dirt_kind == dirtseek.TRAIL else None,
                # Mountain Bike reads LTS 4 as ridden, past the start's pass rule's cut.
                start_cut=start_cut_m if dirt_kind == dirtseek.TRAIL else None,
            )  # fmt: skip
            # A seek route kept on a plan for ice was weighed with its ice: the answer says
            # so (`ice.applied`; r7 panel 2026-12-11, Mountain Bike 2.8).
            if said.pop("ice_priced", False) and said.get("chosen"):
                ice_weighed.append(True)
            dirt_info.update(said)
            # The legs the route kept rides its sought run on (`dirtseek.seek_legs`).
            for index, one in enumerate(dirt.trips):
                if trips[chosen] is one and dirt.legs is not None:
                    sought_legs, sought_trip = dirt.legs[index], one
        logger.info("dirt seek: %s", dirt_info)
    trip = trips[chosen]
    if hill_price.ice_read is not None:
        # The choice is made: what the answer says of the route's grade cost (`hills_avoid`)
        # reads the ice price from the traces the plan has, and asks for none.
        hill_price = dataclasses.replace(
            hill_price, ice_read=functools.partial(hill_price.ice_read, ask=False)
        )
    kept_middle = False
    trace_costing = costing
    # Not on a Mass Ride weighed by capacity: the middle's check is by LTS, which would undo
    # a wider road chosen for the group (OWNER-DECISIONS 125, 325).
    if middle_costing is not None and capacity_choice is None:
        trip, kept_middle = no_busier_than_middle(
            trip, request, variant, costing, middle_costing, when, deadline, traces, exposure,
            ahead=middle_ahead,
        )  # fmt: skip
        if kept_middle:
            # Traced with the costing it was routed with, which the check
            # already did: the trace is reused, not asked for again.
            trace_costing = middle_costing
            # And the search's candidates routed with it too (hunt P4). The score takes the
            # router's own climbing charge off at the trace costing's `use_hills`
            # (`refine.use_hills_of`, `Analysis.router_climb_m`) and adds the rider's own
            # climb price back (`hill_m`, at the rider's hills dial), so the router's charge
            # cancels only where the route was asked for at that `use_hills`. Candidates asked
            # for at the plan's hill-avoiding one (0.4 at -60) against the middle's route (1.0)
            # each paid about 390 flat metres a 30 m climb the route they would replace did not,
            # and the search and the red pass under-took calmer routes on exactly the plans
            # that avoid hills. The rider's hill price still weighs every candidate.
            request = {**request, "costing_options": middle_costing}
    # The calm detour and crossing avoidance (core.refine): the router's own
    # routes, searched for a better score. Only where it can run inside the
    # budget; `refined` says what it did, or why it did not.
    from . import dedodge, refine, steep_round, trailseek, winding_round

    # The choice among the routes, the seeks' and the router's own: their traces and prices.
    timing.step("pick")
    timing.mark("choose")
    # A route kept for its gravel or its trail is the seek's, as a climb search's route is: the
    # search over the router's routes would weigh it by stress and length alone and put the
    # router's own back.
    dirt_kept = bool(dirt_info and dirt_info.get("chosen"))
    if climb_seek or dirt_kept:
        # No later look for it: inside one the search would not run either ("seeking").
        follow_up = _follow_up.get()
        if follow_up is not None and getattr(follow_up, "seeking", None) is not None:
            follow_up.seeking.add(variant)
    refine_limited = _refine_limit(
        preset_name, points, long_ride, climb_seek or dirt_kept, deadline, long_calm
    )
    if quick:
        refine_limited = "quick"
    elif fixed:
        refine_limited = "follow" if following else "drawn"
    follow_up = _follow_up.get()
    if getattr(follow_up, "unsearched", None) is not None:
        # The answer says it only where the calm rate is above 0 (`refined` below).
        follow_up.unsearched[variant] = refine_limited
    ceiling = None
    fitted_at = None
    fit, past, fit_unfinished = None, [], False
    # The rider's target distance and the ceiling hold on a loop past the search's span too
    # (the 2026-11-08 hunt, R1): a loop's span counts the way out and the way back, so a
    # Trailmaxxing or Novice loop about 15 km (9.3 mi) out lost its target with its search.
    # A one-way plan past the span is a long calm plan (searched leg by leg) or has a
    # destination that sets its length.
    fitting = refine_limited is None or (bool(loop) and refine_limited == "span")
    # The direct guard (`_direct_guard`, 2026-12-10): where the router's own route is past
    # 1.5 times the most direct one, the distance it is held against. Never at the top of the
    # slider (Trailmaxxing's long detours are the owner's, 163 and 164, "just warn people";
    # Novice and Nervous has no distance ceiling, Stephen 2026-12-11: "No cap. Unlike
    # Trailmaxxing, this is intended for people who can't accept busier stretches"); below
    # it on every ride, the off-road ones (Gravel, Mountain Bike, Mountain Goat) with the
    # unpaved metres their route rides added to the distance (`_dirt_allowance`): their miles
    # buy trail, which the worth rule does not count, so they are exempt by the dirt ridden
    # and no further. Never where the rider set a target, on a loop, or where no search runs
    # (a first route, a followed line, a Mass Ride, a climb or dirt seek kept, a long plan).
    direct_cap = None
    # What the guard weighed, for the answer (`calm_search.direct_guard`).
    guard_said: dict = {}
    # A later look searched leg by leg only for the look (`look_long`) keeps it: below the top
    # of the slider it has no ceiling otherwise (the calmer-later re-review, blocking).
    guarded = (
        refine_limited is None
        and not loop
        and (not long_calm or look_long)
        and target_m is None
        and not maxcalm
    )
    dirt_allowed_m: float | None = 0.0
    # An off-road ride's extra dirt is credited where the guard weighs two routes too
    # (`_guard_worth`).
    offroad_ride = preset_name in presets.OFFROAD_PRESETS or preset_name == mtb.PRESET
    if guarded and offroad_ride:
        dirt_allowed_m = _dirt_allowance(
            trip, points, variant, trace_costing, when, deadline, traces, preset_name
        )
        guarded = dirt_allowed_m is not None
    guard_args = (
        request, variant, preset_name,
        (stress_dial, assist, avoid_gravel, dials.turn_choice, dials.paved),
        deadline, traces, early_direct, dirt_allowed_m or 0.0,
    )  # fmt: skip
    # The guard reads every route its ladder keeps (`_worth_first`), the router's own first:
    # each one's trace is started on the pool as it is found, beside the ladder's next ask,
    # and read where it was read before (round 4, 2026-12-10, speed). To the deadline those
    # readings keep (`refine.late_deadline`).
    guard_read_by = Deadline(deadline.at - refine.REFINE_TRACE_RESERVE_S, deadline.per_call_s)
    # Two positions can give the same route, which is read once (`refine.analyse` keeps a
    # reading by its shapes), at the costing of the first read: the first told here, as
    # `_worth_first` reads them (the router's own, then the others in the ladder's order).
    guard_told: set[tuple] = set()

    def guard_trace(option: tuple) -> None:
        shapes = tuple(leg.get("shape", "") for leg in option[0].get("legs") or [])
        if shapes not in guard_told:
            guard_told.add(shapes)
            prefetch_traces(variant, option[3], [option[0]], guard_read_by, traces, at_least=1)

    if guarded:
        # The router's own route is read whatever the guard finds (by `_worth_first`, else
        # by the search that then runs): its trace starts beside the guard's ask for the
        # direct route, not after it.
        guard_trace((trip, request, costing, trace_costing, None))
        # Weighed from the mile floor past the direct route (`from_floor`).
        direct_cap = _direct_guard(trip, points, *guard_args, from_floor=True)
    if maxcalm and fitting:
        fit, past, fit_unfinished = _fit_target(
            trip, request, costing, trace_costing, target_m, preset_name, hills_dial, assist,
            avoid_gravel, variant, deadline, (dials.turn_choice, dials.paved),
        )  # fmt: skip
        if fit is not None:
            trip, request, costing, trace_costing, fitted_at = fit
        ceiling = (
            presets.target_ceiling_m(target_m, preset_name)
            if target_m
            else presets.default_ceiling_m(_trip_length_m(trip), preset_name)
        )
    # Routes to choose from beside the answer: at the top of the slider, never on a Mass Ride,
    # and not where the request wants the route alone (a ride's re-plan, review speed-5).
    offering = maxcalm and preset_name != "mass-ride" and candidates
    faster_way = faster_way_for(
        preset_name,
        stress_dial,
        hills_dial,
        presets.wait_weight_for(preset_name, dials.wait_weight),
        ice_ride,
        asked=dials.paved
        or (dials.fewer_turns and dials.turn_cost_s is None)
        or (dials.turn_cost_s or 0) > presets.own_turn_s(preset_name)
        or (dials.sharp_turn_weight or 0) > 1
        or dials.bend_weight > 0,
    )
    refine_context = refine.Context(
        walkers_daytime=walkers_daytime,
        variant=variant,
        request=request,
        kept_excludes=list(dials.exclude_points),
        costing=trace_costing,
        when=when,
        deadline=deadline,
        traces=traces,
        located={} if located is None else located,
        points=points,
        roadway_only=variant == Variant.NO_TRAIL.value,
        lanes_as_roadway=lanes_as_roadway,
        with_facility=_has_facility_columns(validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)),
        **ride_prices(preset_name, dials, stress_dial, hills_dial),
        hills_seek_weight=hills_dial / 100 if calm_seek else 0.0,
        assist_w=hill_price.assist_w,
        quiet_cost=refine.quiet_cost_per_m(trace_costing),
        wide=refine.wide_search_for(presets.calm_rate_for(stress_dial)),
        seek=trailseek.seek_for(presets.calm_rate_for(stress_dial)),
        schema=validate_schema_name(settings.SEGMENT_SCHEMA_LIVE),
        ceiling_m=ceiling,
        target_m=target_m,
        # Up to ALT_MAX routes to choose from (OWNER-DECISIONS 265).
        alternates=refine.ALT_MAX if offering else 0,
        # The router's own alternatives ranked with the calm search's (OWNER-DECISIONS 435):
        # the plan's own, where it asked for them with the request the search starts
        # from (none again where that ask timed out), else asked for by the search.
        # Refitted only where the target fitting asked again (`past`): a route already
        # within the target is the plan's own request, its alternatives already in `trips`.
        # And on a ride type that weighs its waits more than riding (Road Bike, 3x), at every
        # stress: a router alternative with fewer lights is the choice the weight is for.
        rank_alternates=(
            presets.calm_rate_for(stress_dial) > 0
            or presets.wait_weight_for(preset_name, dials.wait_weight) > 1
            # And on a plan for ice: an alternative round a bridge or a descent.
            or ice_ride > 0
            # And on Everyday, for a much faster way (`refine.much_faster`).
            or faster_way
        )
        and alternates_span_ok(points),
        faster_way=faster_way,
        # Ranked for the ice alone (a dry plan here does not rank them): read for the ice
        # pool, where the ice is priced and `ice_way_ok` holds, never taken on the dry score.
        alternates_for_ice=ice_ride > 0
        and presets.calm_rate_for(stress_dial) <= 0
        and presets.wait_weight_for(preset_name, dials.wait_weight) <= 1,
        # Not the plan's own alternatives where the middle's route was kept: they were asked
        # at the hill-avoiding costing, and the search's are asked at the middle's (P4).
        router_trips=plan_alternates(request, trips, timed_out, bool(past) or kept_middle),
        early_alternates=early_alternates,
        options=[] if offering and not long_calm else None,
        avoid=avoid_list,
        junction_ratings=junction_ratings,
        beacons=beacons,
        raters=junction_raters.near if raters_loaded else None,
        rater_medians=junction_raters.medians() if raters_loaded else {},
        ice=ice_ride,
        # Snow on the ground is priced too at "likely" and up, never on Mountain Bike (the
        # owner, 2026-12-10: fat bikes ride snow; `ice_spots.snow_weight`).
        snow=preset_name != mtb.PRESET,
        # By tire (the round-7 panel of 2026-12-11, C): the narrow-tire types pay twice the
        # snow price and read a snowed trail as LTS 3 in the guards (`presets.snow_scale`).
        snow_scale=presets.snow_scale(preset_name),
        snow_path_exposure=presets.snow_path_exposure(preset_name),
        ice_hold_steep=hill_price.ice_hold_steep,
        ice_reports=ice_reports,
        plowed=plowed,
    )
    if past:
        # The router's own route is past the target: the calmer route past it where
        # that is worth its miles, or the least stressful where none fits (267).
        trip, request, costing, trace_costing, fitted_at = _past_target(
            fit, past, ceiling, refine_context
        )
        refine_context.request = request
        refine_context.costing = trace_costing
        refine_context.quiet_cost = refine.quiet_cost_per_m(trace_costing)
    if direct_cap is not None:
        # The router's own route is past the direct guard's distance: the routes at busier
        # positions, and of them and the router's own the longest that is worth its miles
        # (`_worth_first`). The search then starts from it, with its costing, as it does from
        # a route fitted to a target.
        own_first = (trip, request, costing, trace_costing, None)
        guard_fit, guard_past, _unfinished = _fit_target(
            trip, request, costing, trace_costing, direct_cap, preset_name, hills_dial,
            assist, avoid_gravel, variant, deadline, (dials.turn_choice, dials.paved),
            stress_dial, guard_trace, True,
        )  # fmt: skip
        # The search ranks the router's alternatives of the route it starts from, and asks
        # for them again where that is not the router's own (`refine._router_alternates`).
        # The route that fits is the one most often kept (every guarded plan of the all-types
        # timing run, 2026-12-10), so its ask starts now, beside the readings that decide
        # (`_worth_first`), as the plan's own starts beside its first reading
        # (`refine.ask_alternates_early`): the same ask, read by the search as its own.
        # Where another route is kept it is cancelled, and never read (round 4, speed).
        fit_alternates = None
        # Not for `faster_way`, which asks only once the kept route's junctions are read.
        if (
            guard_fit is not None
            and refine_context.rank_alternates
            and not refine_context.faster_way
            and len(points) == 2
        ):
            fit_alternates = refine.ask_alternates_early(variant, guard_fit[1], deadline)
            if fit_alternates is not None and early is not None:
                early.append(fit_alternates.future)
        kept_first = _worth_first(
            own_first, guard_fit, guard_past, refine_context, offroad_ride, guard_said
        )
        if fit_alternates is not None and kept_first is not guard_fit:
            fit_alternates.future.cancel()
        elif fit_alternates is not None:
            if early_alternates is not None:
                # The plan's own early ask answered another costing.
                early_alternates.future.cancel()
            early_alternates = refine_context.early_alternates = fit_alternates
        if kept_first is not own_first:
            trip, request, costing, trace_costing, fitted_at = kept_first
            refine_context.own_request = own_first[1]
            refine_context.request = request
            refine_context.costing = trace_costing
            refine_context.quiet_cost = refine.quiet_cost_per_m(trace_costing)
            # The plan's own alternatives answered another costing.
            refine_context.router_trips = None
    if guarded:
        # The guard holds the final route too (the residual review, R3 and R5): nothing after
        # the first route adds miles past the direct guard's distance unless it is worth
        # them as the first route had to be (`_weigh_later`), up to the ride type's ceiling.
        refine_context.over_direct = _over_direct(
            points, _trip_length_m(trip), *guard_args,
            weigh=_weigh_later(trip, refine_context, offroad_ride),
        )  # fmt: skip
    timing.step("direct_fit")
    # The route the plan's own `request` answers, as the level rounds of `mtb.settle` and
    # `easy_mtb.settle` re-ask it: a route the passes below put in its place (a loop's way
    # back, the fewer repeats, the calm search) is held to `refine.level_round_kept` there,
    # so a round does not swap it back for the router's own (the third routing hunt, C3-1).
    asked_trip = trip
    loop_info = None
    if loop and dials.out_and_back:
        # Out and back on purpose: the router's own way back, which on one destination is the
        # way out ridden back; nothing is excluded and nothing is held off it.
        loop_info = {"same_way": True}
    elif loop and trip is sought_trip and len(points) - 2 in sought_legs:
        # The way back rides a climb or a trail a seek went looking for (`hill_seek`,
        # `dirt_seek`, leg by leg): asking it again off the way out would trade it for the
        # calmest way back. What it shares with the way out is said, as for any loop.
        loop_info = {
            "overlap_pct": None, "shared_m": None, "return_m": None, "excluded": 0, "tried": 0,
            "fallback": None,
        }  # fmt: skip
        try:
            loop_read = refine.analyse(trip, refine_context, refine_context.deadline)
        except (DeadlineExceeded, RouterUnavailable):
            loop_read = None
        if loop_read is not None:
            shared, back = refine.return_overlap(loop_read)
            loop_info.update(
                shared_m=round(shared, 1),
                return_m=round(back, 1),
                overlap_pct=refine._pct(shared, back),
            )
            # The way back is the seek's, as `make_loop`'s is below: the passes after this
            # leave it alone (`refine.fewer_repeats` asks no loop's way back again) and hold
            # their candidates to what it shares with the way out (`refine.loop_refused`).
            # Unset, `fewer_repeats` asked the way back again and kept it by stress and
            # length, which count no trail: Wakefield's loop kept the seek's 1,906 m of
            # singletrack and answered 30 m (r8 panel 2026-12-11, Mountain Bike 2).
            refine_context.loop_overlap = shared / back if back > 0 else 0.0
    elif loop:
        # The way back by a different way, before the search, which then keeps it so.
        trip, loop_info = refine.make_loop(trip, refine_context)
        # A loop whose ways back ran out of time keeps the router's own way back, which the
        # search is held to as well where it shares under LOOP_OUT_AND_BACK (review of hunt 2).
        overlap = loop_info["overlap_pct"]
        if (
            overlap is not None
            and loop_info["fallback"] in (None, "time")
            and (loop_info["fallback"] is None or overlap < refine.LOOP_OUT_AND_BACK * 100.0)
        ):
            refine_context.loop_overlap = overlap / 100.0
    if (
        len(trip.get("legs") or []) > 1
        and not quick
        and not fixed
        and not (loop and dials.out_and_back)
    ):
        # A slight price on riding a way twice (the owner, 2026-10-18): each later leg that
        # repeats an earlier one's ways is asked for again (`refine.fewer_repeats`). Not on an
        # out and back, which rides its way twice on purpose.
        trip, repeat_info = refine.fewer_repeats(trip, refine_context)
        logger.info("fewer repeats: %s", repeat_info)
    timing.step("loop")
    refined = None
    # A plan the rider has replaced (`core.plan_cancel`) starts no search.
    check_cancel()
    if refine_limited is None:
        if past and fit is None and not fit_unfinished:
            # No route fits the target (OWNER-DECISIONS 267): the least stressful one
            # found is the answer, flagged with how far over it is, and nothing is
            # searched. Not where the ladder ran out of time (hunt 2, P2-2): that none
            # fits is then not known, and the search runs as on any plan, on the least
            # stressful route found and within the ceiling, with what time is left.
            refined = {
                "rate": refine_context.rate,
                "rounds": 0,
                "excluded": 0,
                "limited": "target_distance",
                "no_fit": True,
            }
        else:
            # In the later look at a long trip, the calmest of a few corridors through its
            # middle first (`refine.corridor_first`; Stephen, 2026-12-22), which the search
            # then starts from. Never in the plan answered at once.
            if corridor_first_wanted(points, loop, fixed):
                trip, corridors = refine.corridor_first(
                    trip, refine_context, getattr(_follow_up.get(), "busy", None)
                )
                logger.info("corridor first: %s", corridors)
            if long_calm:
                trip, refined = refine.refine_long(trip, refine_context)
            else:
                trip, refined = refine.refine(trip, refine_context)
    elif refine_context.rate > 0 and not quick and not fixed:
        # A calm search was asked for and could not run: say so.
        refined = {
            "rate": refine_context.rate,
            "rounds": 0,
            "excluded": 0,
            "limited": refine_limited,
        }
        if past and fit is None and not fit_unfinished:
            # A loop past the span fitted to its target (R1) where no route fits it.
            refined["no_fit"] = True
    timing.step("calm")
    if early_alternates is not None:
        # Not started yet where the search ended before it was wanted: not asked at all.
        early_alternates.future.cancel()
    # A plan for ice the search did not read (a long ride, a span past its limit): the ice
    # alone is looked round (`refine.refine_ice`: the router's own pricing of the route's steep
    # descents and reported spots, then one of the search's ice rounds), under the search's
    # rule and guards, with bridges in the price. Not a Mass Ride nor a climb search, which
    # keep their own choice, priced for the ice among the routes they weigh, and are warned of
    # their ice spots (`ice` on the answer).
    # Whether the route choice priced the ice, for the card (`ice.applied` on the answer; the
    # review of 2026-12-09): the search read the route, or the ice pass did. Not where no route
    # fitted the target, the first read ran out of time or could not be traced, nor on the
    # plans neither runs on (a quick answer; a Mass Ride or a climb search with no other
    # route to weigh).
    ice_applied = bool(ice_ride) and (
        (
            refine_limited is None
            and (refined or {}).get("limited") not in ("target_distance", "time", "untraceable")
        )
        # Or the choice among the router's routes priced it where no search runs: a Mass
        # Ride's capacity choice, a climb search's candidates (`ice_weighed`).
        or bool(ice_weighed)
    )
    # A plan the search did not run on rides the router's own route, which Valhalla priced
    # with its sidewalks at ordinary speed: asked once more with them at 6 mph
    # (`_sidewalks_router`; the owner, 2026-12-13). Only where the route is still the router's
    # own answer to `request`, which is what it asks again: not a loop's way back
    # (`refine.make_loop`), a long ride's fewer repeats, nor a route chosen from among the
    # router's alternatives or a seek's (each would be undone). Never on a Mass Ride (its
    # capacity choice) nor a quick answer (`refine_limited` is "quick", not in the limits).
    # Not where the ice pass runs: it asks the plan's request again with its own lines and
    # would replace this answer, so the two are not merged into one ask; the ice pass's route
    # is timed at 6 mph on its sidewalks as any route is (`sidewalks.duration_s`).
    ice_pass = bool(ice_ride) and refine_limited in ICE_ROUTER_LIMITS
    if (
        refine_limited in SIDEWALK_ROUTER_LIMITS
        and not quick
        and preset_name != "mass-ride"
        and capacity_choice is None
        and not ice_pass
        and trip is asked_trip
        and not any(trip is other for other in trips[1:])
    ):
        trip, sidewalk_said = _sidewalks_router(
            trip, request, variant, trace_costing, deadline, traces,
            ctx=refine_context, first_route_s=first_route_s,
        )  # fmt: skip
        if sidewalk_said is not None:
            logger.info("sidewalk router: %s", sidewalk_said)
    timing.step("sidewalks")
    if ice_pass:
        trip, ice_info = refine.refine_ice(trip, refine_context)
        logger.info("ice pass: %s", ice_info)
        ice_applied = bool(ice_info.get("read"))
    timing.step("ice")
    # Mountain Bike (docs/MTB-TOPO-PLAN.md, slice 6): the rider's hardest trail level held, the
    # trail-seeking ranking and the connecting-road rule, on the route as it now is and the
    # router's own alternatives (`core.mtb.settle`). Before the dodge and Avoid passes, so what
    # they say (`dodges`, `avoid_search`) is said of the route answered; should they change it,
    # it is read again after them (`mtb.reread`). Only on its own graph: a trails-off ride, or
    # one the standard graph answered while the mountain-bike router was down, has no trails
    # to weigh.
    mtb_info = None
    # And on the weekend plan beside the ride's own (`_plan_twice`), where the trails are closed
    # but the rules still rank the router's routes and say what the route rides.
    mtb_level_held = (
        preset_name == mtb.PRESET
        and (variant == Variant.MTB.value or weekend_beside)
        and not fixed
        and not dials.mtb_done
    )
    # Whether the route answered is still the one the search chose: Mountain Bike's choice
    # may swap in a router alternative, or a route its level rounds asked for, that no
    # crossing search has read, so the passes after it must not take it as searched (the
    # 2026-11-08 hunt, S4).
    mtb_replaced = False
    if mtb_level_held:
        searched_trip = trip
        trip, mtb_info = mtb.settle(
            # A loop is weighed alone: the router's alternatives are not loops.
            [trip] if loop else trips, trip, request, variant, trace_costing, when,
            deadline, traces,
            dials.mtb_level, points, preferred_level=dials.mtb_preferred,
            # The trails above the rider's level it steered off, which every later way
            # round keeps out (P1).
            level_excludes=refine_context.level_excludes,
            keeps=None if trip is asked_trip else refine.level_round_keeps(trip, refine_context),
        )  # fmt: skip
        if trip is not searched_trip:
            mtb_replaced = True
            # The routes to choose from were near-ties of the route it replaced: none are
            # offered beside a route they were not weighed against (as the Avoid pass).
            refine_context.candidates = refine_context.candidates[:1]
    elif preset_name == mtb.PRESET and not trails_off and not dials.mtb_done and not fixed:
        # Trails off and "End mountain biking" are the rider's own choice; this is the router not
        # being there.
        mtb_info = {
            "max_level": mtbmode.clamp_level(dials.mtb_level),
            "preferred_level": mtbmode.preferred_level(dials.mtb_preferred, dials.mtb_level),
            "limited": "no_mtb_graph",
        }
    mtb_trip = trip
    # "Easy MTB trails" (the owner, 2026-11-08): the trails rated 2 or harder held off the route
    # as Mountain Bike holds a rider's level (`core.easy_mtb.settle`), after the calm search
    # chose it and before the passes after it, which keep the same trails out. Where the
    # off-road router was not there the ride was planned on the standard graph, as Gravel's
    # is, and the answer says so (`no_offroad_graph`).
    easy_info = None
    easy_held = (
        easy_asked
        and (variant in (Variant.OFFROAD.value, Variant.MTB.value) or weekend_beside)
        and not fixed
    )
    if easy_held:
        searched_trip = trip
        trip, easy_info = easy_mtb.settle(
            trip, request, variant, trace_costing, deadline, traces, points,
            level_excludes=refine_context.level_excludes,
            keeps=None if trip is asked_trip else refine.level_round_keeps(trip, refine_context),
            max_level=easy_asked,
        )  # fmt: skip
        if trip is not searched_trip:
            mtb_replaced = True
            refine_context.candidates = refine_context.candidates[:1]
    elif easy_asked and not fixed:
        easy_info = easy_mtb.no_graph(easy_asked, assist=assist)
    easy_trip = trip
    timing.step("mtb")
    # Winding trails for Group Ride and Fast (hunt 4 P4-1). Asked "Should Group Ride and Fast
    # pay for winding trails the way Road Bike does?", the owner, 2026-11-09: "yes". Road Bike
    # pays in its own graphs; these two share the standard and weekend graphs with every other
    # ride type and have no calm search, so the price is put on here: the route's winding
    # trails read at LTS 3, and the router asked once more without them (`core.winding_round`).
    # After the calm search and before the red pass, which then reads the route answered.
    winding_info = None
    if winding_round.applies(preset_name) and not quick and not fixed and not trails_off:
        winding_trip_before = trip
        trip, winding_info = winding_round.settle(
            trip,
            refine_context,
            keeps=None if trip is asked_trip else refine.level_round_keeps(trip, refine_context),
            # Road Bike's graph prices them at LTS 3; here the half step more (review 01, 6).
            road_bike=preset_name == winding_round.ROAD_BIKE,
            # Group Ride's path rule: shared paths and, unless the rider turned a dirt
            # surface on, unpaved ways are read at LTS 3 too.
            paths=winding_round.paths_priced(preset_name),
            unpaved=winding_round.paths_priced(preset_name) and not easy_asked,
        )
        logger.info("winding trails: %s", winding_info)
        if trip is not winding_trip_before:
            mtb_replaced = True
            refine_context.candidates = refine_context.candidates[:1]
    timing.step("winding")
    # The ways a ride does not fit (the route-fitness review, 2026-12-10; `core.fit_round`): a
    # private drive or a long unnamed service road ridden through pays the graph's
    # destination-only charge, unknown surface on a service road or track is packed gravel to
    # a road bike, and rough unpaved path is read at about LTS 2.5 on a ride that is not
    # Gravel, Mountain Bike or Mountain Goat; the router asked once more without each. Not on
    # a climb seek, whose choice the round's ask (the plan's own request) would trade away
    # (`fit_round.seek_choice` holds its candidates instead), nor on a kept dirt seek, whose
    # through-points that ask lacks (v0.37.0 review), nor on a walk or a run.
    fit_info = None
    if (
        not quick
        and not fixed
        and not climb_seek
        and not dirt_kept
        and request.get("costing") == "bicycle"
        and preset_name != "mass-ride"
    ):
        from . import fit_round

        fit_trip_before = trip
        trip, fit_info = fit_round.settle(
            trip,
            refine_context,
            fit_round.rules_for(preset_name, bool(easy_asked), request.get("costing_options")),
            keeps=None if trip is asked_trip else refine.level_round_keeps(trip, refine_context),
        )
        logger.info("fit round: %s", fit_info)
        if trip is not fit_trip_before:
            mtb_replaced = True
            refine_context.candidates = refine_context.candidates[:1]
    timing.step("fit_round")
    # Sharp bends, where the rider weighs them: the router has no price for a bend, so it is asked
    # once more without the route's worst (`core.bend_round`). Where the fit round runs.
    bend_info = None
    if (
        refine_context.bend_weight > 0
        and not quick
        and not fixed
        and not climb_seek
        and not dirt_kept
        and request.get("costing") == "bicycle"
    ):
        from . import bend_round

        bend_trip_before = trip
        trip, bend_info = bend_round.settle(
            trip,
            refine_context,
            keeps=None if trip is asked_trip else refine.level_round_keeps(trip, refine_context),
        )
        logger.info("bend round: %s", bend_info)
        if trip is not bend_trip_before:
            mtb_replaced = True
            refine_context.candidates = refine_context.candidates[:1]
    timing.step("bend_round")
    # Cargo and Tandem round the barriers they cannot pass (OWNER-DECISIONS 345; backlog
    # 2026-11-12 item 12): a stile, kissing gate, turnstile, steps or a gap mapped under 1.0 m
    # on the route is excluded and the router asked again, a few rounds (`core.barriers`).
    # After the level rounds and before the red pass, which keeps the exclusions
    # (`level_excludes`). Where none clears them the answer names the barrier in the way.
    barrier_info = None
    barrier_trip = trip
    if barriers.applies(preset_name) and not quick and not fixed:
        trip, barrier_info = barriers.settle(
            trip, request, variant, deadline, points,
            level_excludes=refine_context.level_excludes,
            avoid=barriers.avoid_set(dials.barrier_avoid),
            # Not held to the level rounds' guard (`refine.level_round_keeps`): a barrier a cargo
            # bike or tandem cannot pass ends the trip, so a busier or longer way round it is
            # still the way (the owner, 2026-11-12: "Exclude").
        )  # fmt: skip
        if trip is not barrier_trip:
            mtb_replaced = True
            refine_context.candidates = refine_context.candidates[:1]
        barrier_trip = trip
    timing.step("barriers")
    # Novice and Nervous: a stretch of real LTS 4 that cannot be walked (no sidewalk beside
    # it) is asked round once, and that route taken where it rides less of it after its own
    # walks (`novice_walks.settle`; route-fitness review 2026-12-10, 03 finding 4). After the
    # calm search, which cannot tell a busy run with a sidewalk from one without, and before
    # the red pass, which keeps the exclusions (`level_excludes`).
    novice_round = None
    # A Novice walk found once a plan is not asked for again (residual review 2026-12-10,
    # items 8 and 9): the round below walks the route's busy stretches to see what is left
    # ridden, and the answer then asked the router for the same walks, two calls each, a
    # second time. Only walks found are kept: one not found (no way on foot, or no time left
    # for it) is asked again as before.
    walks_found: dict = {}

    def novice_walk(a, b, until):
        key = ("leg", tuple(a), tuple(b))
        if key not in walks_found:
            leg = walk_leg(a, b, until, prefer_walkways=True, closures=on_foot())
            if leg is None:
                return None
            walks_found[key] = leg
        return walks_found[key]

    def novice_roadside_m(line, until):
        key = ("roadside", tuple(tuple(p) for p in line))
        if key not in walks_found:
            metres = walk_roadside_m(line, until)
            if metres is None:
                return None
            walks_found[key] = metres
        return walks_found[key]

    if preset_name == presets.NOVICE and dials.novice_walks and not quick and not fixed:
        novice_trip = trip

        def novice_walker():
            # One small budget for each route's walks, as the answer's own (below).
            until = Deadline(min(deadline.at, clock() + novice_walks.BUDGET_S), deadline.per_call_s)
            return (
                lambda a, b: novice_walk(a, b, until),
                lambda line: novice_roadside_m(line, until),
            )

        # A long way round is read against the direct route with its walks made
        # (`novice_walks.direct_instead`; the r7 panel of 2026-12-11, Novice 2.3): on a plain
        # plan (two points, no target, no loop), past 1.5 times the straight line, which the
        # direct route can only exceed, and with the time the detour warning's own ask of
        # that route wants (DETOUR_PROBE_MIN_S; it is asked once for the plan, `_direct_route`).
        direct_said = None
        late = refine.late_deadline(refine_context)

        def late_walker():
            # As `novice_walker`, inside the late deadline: what these readings add to a plan
            # is never taken from the answer's reserve.
            until = Deadline(min(late.at, clock() + novice_walks.BUDGET_S), deadline.per_call_s)
            return (
                lambda a, b: novice_walk(a, b, until),
                lambda line: novice_roadside_m(line, until),
            )

        if (
            len(points) == 2
            and not loop
            and target_m is None
            and _trip_length_m(trip)
            > detour_rules.NOTE_MAX_RATIO * haversine(Point(*points[0]), Point(*points[1]))
            and late.at - clock() >= DETOUR_PROBE_MIN_S
        ):
            _costing, direct_trip, direct_m = _direct_route(
                request, variant, preset_name, guard_args[3], late, traces, early_direct
            )

            middle_said: dict = {}

            def novice_middle():
                # The route between the two, asked only where the direct one is refused.
                return _novice_middle_route(
                    request, variant, preset_name, (stress_dial, hills_dial, assist),
                    (dials.turn_choice, dials.paved), detour_rules.NOTE_MAX_RATIO * direct_m, late,
                    middle_said,
                )  # fmt: skip

            trip, direct_said = novice_walks.direct_instead(
                trip, direct_trip, refine_context, late_walker, novice_middle
            )
            if direct_said is not None and middle_said:
                # What the ladder asked, and why it gave no route where it gave none.
                direct_said["middle"] = {
                    "at": None,
                    "limited": None,
                    **middle_said,
                    **(direct_said.get("middle") or {}),
                }
            # The direct route or the middle one: not the request's own route either way
            # (`red_crossings.plain`).
            refine_context.novice_direct = trip is not novice_trip
        trip, novice_round = novice_walks.settle(trip, refine_context, novice_walker)
        if direct_said is not None:
            novice_round["direct"] = direct_said
        logger.info("novice unwalkable stretches: %s", novice_round)
        # The passes after this one hold a way round to the same reading (`red_crossings.takes`).
        refine_context.novice_walker = late_walker
        if trip is not novice_trip:
            mtb_replaced = True
            refine_context.candidates = refine_context.candidates[:1]
    timing.step("novice")
    # A way round a very steep climb, where the hills slider is well toward "avoid" (where
    # Cargo, Tandem, Group Ride, Novice and Bikeshare's classic bike start; `core.steep_round`,
    # route-fitness review 2026-12-10, 03 finding 3): hill avoidance above only chose among
    # the router's own alternates. Not a Mass Ride, which keeps its own choice (its streets
    # are chosen for the group, and its steep grades are priced and marked), nor a climb seek,
    # a kept dirt seek or a quick answer. On a ride type warned of steep descents (Cargo,
    # Tandem, E-bike, Novice) its very steep descents are looked round too, at any hills
    # setting (`steep_round.directions_for`; the r5 panel, Cargo 5 and E-bike 2).
    steep_info = None
    steep_directions = steep_round.directions_for(preset_name, hills_dial)
    if (
        steep_directions
        and preset_name != "mass-ride"
        and not quick
        and not fixed
        and not climb_seek
        and not dirt_kept
    ):
        steep_trip = trip
        trip, steep_info = steep_round.settle(
            trip,
            refine_context,
            keeps=None if trip is asked_trip else refine.level_round_keeps(trip, refine_context),
            directions=steep_directions,
            pushed=steep_round.pushes(preset_name),
        )
        logger.info("steep round: %s", steep_info)
        if trip is not steep_trip:
            mtb_replaced = True
            refine_context.candidates = refine_context.candidates[:1]
    timing.step("steep")
    # Gravel and Mountain Goat ride the same mountain-bike class (`segment.mtb_only`) on the
    # off-road graph, and their answers time it at Mountain Bike's singletrack pace too, as
    # Easy MTB's do. Hunt 4 M4-5 asked "Should Gravel and Mountain Goat use 6 mph on MTB
    # trails?"; the owner, 2026-11-09: "That really differs a lot by terrain, but use a
    # reasonable default for all." The one pace for all terrain (mtbmode.SINGLETRACK_SPEED_KMH)
    # is Claude's default, not measured. The time shown changes; the ranking does not.
    offroad_dirt_timed = (
        preset_name in presets.OFFROAD_PRESETS and variant == Variant.OFFROAD.value and not fixed
    )
    # A red (very high stress) crossing still on the answer where the crossing search did not
    # run over the whole route (a plan past REFINE_MAX_SPAN_M, a long Trailmaxxing plan
    # searched leg by leg, a search cut short, a climb seek, a route Mountain Bike's choice
    # swapped in): each red asked round, then the orange crossings stretch by stretch and one
    # by one, and taken where it is better (`core.red_crossings`), with asks and time for the
    # route's length
    # (`red_crossings.asks_for`, `refine.red_reserve_s`; the owner, 2026-12-16, of DC to
    # Richmond: "a lot of high stress intersections"); before the dodge pass, which weighs its
    # way round as any other.
    # The owner, 2026-11-08, of the GW Parkway at grade at Tulane Dr on a Mount Vernon ride:
    # "It's taking people onto dangerous intersections." On a loop too (the 2026-11-08 hunt,
    # R1 and H4: a loop past about 15 km out had no crossing search and no red pass at all):
    # each red by its own stretch of the route, so the way back stays as `make_loop` made it
    # (OWNER-DECISIONS 266).
    red_info = None
    refine_context.seek_climb = bool(climb_seek)
    if not quick and not fixed:
        from . import red_crossings

        whole_searched = searched_route(refined, mtb_replaced) and not long_calm
        red_trip = trip
        trip, red_info = red_crossings.settle(
            trip, refine_context, whole_searched, refined, loop=bool(loop)
        )
        if trip is not red_trip:
            # The routes to choose from were near-ties of the route it replaced.
            refine_context.candidates = refine_context.candidates[:1]
        if red_info is not None:
            logger.info("red crossings: %s", red_info)
    timing.step("red")
    # No weaving through side streets beside a busier road unless it buys a
    # meaningful length of calm (OWNER-DECISIONS 272, 273): the main road's stretch
    # replaces such a dodge. A loop's way back is kept as it was made, not to share
    # more of the way out (266). The answer's route alone: the routes to choose from
    # are the search's near-ties, picked again against the answer as it now is
    # (`dedodge.settle`), so the pass's bounds are the plan's.
    dodges = None
    if not loop and not quick and not fixed:
        trip, dodges = dedodge.apply(trip, refine_context)
        dedodge.settle(trip, refine_context, refined, dodges)
    timing.step("dodge")
    # An Avoid-rated junction still on the answer (307-310, 335): the way round, taken
    # where it is worth 30 minutes a pass and the search did not already weigh it (on
    # Mass Ride and Group Ride, where it adds no LTS 4 and not too much distance; never
    # on a loop), else offered (`core.avoid_junctions`). `searched` is what the search
    # did: at least one round, not cut short.
    avoid_info, avoid_trip = None, None
    if avoid_list and not quick and not fixed:
        searched = searched_route(refined, mtb_replaced)
        trip, avoid_info, avoid_trip = avoid_junctions.settle(
            trip,
            refine_context.request,
            variant,
            preset_name,
            deadline,
            avoid_list,
            searched,
            ctx=refine_context,
            loop=bool(loop),
        )
        if avoid_info is not None and avoid_info["decision"] == "avoided":
            dodges = None
            # The routes to choose from were near-ties of the route it replaced: none
            # are offered beside a route they were not weighed against.
            refine_context.candidates = refine_context.candidates[:1]
    if refined is not None and not maxcalm and fitted_at is not None:
        # The direct guard's busier first route (`_worth_first`), for the debug reading.
        refined["fitted_at"] = fitted_at
    if refined is not None and guard_said:
        # What the guard weighed (`_worth_first`'s `said`), and the answered route's longest
        # unbroken busy runs, which the planner's line reads (`_guard_runs_answered`).
        refined["direct_guard"] = guard_said | _guard_runs_answered(trip, refine_context)
    if refined is not None and maxcalm:
        refined.update(target_fields(_trip_length_m(trip), target_m, ceiling))
        if fitted_at is not None:
            refined["fitted_at"] = fitted_at
        # `no_fit`: no route within the target was found (OWNER-DECISIONS 267, 298(2));
        # the front end says so on it alone (combined correctness review, S2). Null
        # without a target.
        if target_m is None:
            refined["no_fit"] = None
        elif refined.get("no_fit") and dodges and dodges["removed"] and refined["fits"]:
            # No route fitted the target until a dodge was taken out of the least
            # stressful: only then is the flag cleared (mutation review, X16).
            refined["no_fit"] = False
            refined["limited"] = None
        else:
            refined["no_fit"] = bool(refined.get("no_fit"))
    if mtb_level_held and mtb_info is not None and trip is not mtb_trip:
        # A dodge taken out, or the way round an Avoid-rated junction, changed the route
        # `mtb.settle` chose: its figures, the over-level warning's among them, are read again
        # from the route answered.
        again = mtb.reread(
            trip, variant, trace_costing, when, deadline, traces, dials.mtb_level,
            dials.mtb_preferred,
        )  # fmt: skip
        if again is not None:
            limited = mtb_info.get("limited")
            if again["over_level_m"] > 1.0 and limited is None:
                limited = "no_way_round"
            mtb_info.update({**again, "limited": limited})
    if barrier_info is not None and trip is not barrier_trip:
        # A later pass changed the route the barrier round chose: what is in the way is read
        # again from the route answered.
        barriers.reread(trip, barrier_info, avoid=barriers.avoid_set(dials.barrier_avoid))
    if easy_held and easy_info is not None and trip is not easy_trip:
        again = easy_mtb.reread(trip, variant, trace_costing, deadline, traces, easy_asked)
        if again is not None:
            easy_info.update(easy_mtb.read_again(easy_info, again))

    timing.step("avoid")
    # A long calm plan searched in legs of its own answers in the plan's legs: the
    # grouping of its search legs into the plan's, the answer's and its candidates'
    # alike (combined correctness review, S1: a candidate kept the search's legs, and
    # its description a "Stop 1" the rider never placed).
    long_info = (refined or {}).get("long") or {}
    plan_groups = long_info.get("stops") if long_info.get("answered") == "legs" else None
    timing.mark("search")
    reads_end = _plan_ends.get()
    if reads_end is not None:
        cap_s = _long_calm_cap_s.get()
        latest_s = LONGEST_PLAN_BUDGET_S if cap_s is None else cap_s + ANSWER_READS_S
        _plan_ends.set(max(reads_end, min(started + latest_s, clock() + ANSWER_READS_S)))

    # The walks the pass rules cut the ride for (`pass_walk_end`, `pass_walk_start`), set
    # before the plan's own route is read: its metres on foot count in the detour's length,
    # and the cut ride's effort is read from its own profile (round 10: the r9 panel, Cargo
    # 2, three cut plans answered `detour` and `effort_m` null).
    cut_walk = {"m": 0.0}

    def _answer(
        trip: dict, refined: dict | None, alternate: bool = False, dodges_of: dict | None = None
    ) -> dict:
        """The contract's body for one route (the plan's own, or one of its
        candidates, OWNER-DECISIONS 265)."""
        legs = trip.get("legs") or []
        if not legs:
            raise NoRoute("the router returned no legs")

        coordinates: list[tuple[float, float]] = []
        elevations: list[float | None] = []
        stress = dict.fromkeys(STRESS_KEYS, 0.0)
        facility = dict.fromkeys(FACILITY_KEYS, 0.0)
        pieces: list[Piece] = []
        # Where the route passes a node, for the intersection model, and how far
        # along the traced length it has got.
        raw_junctions: list = []
        traced_m = 0.0
        # The metres the router would not trace (`trace_leg`: it refused every match), said
        # in the answer rather than shown only as "not rated" (review 2026-12-02, R1). A drawn
        # leg, or one the budget ran out on, is not counted.
        refused_m = 0.0
        # The part of it inside legs traced but for a stretch (`trace_leg`'s windows).
        gaps_m = 0.0
        # The metres left unread because the plan's time ran out (a leg's trace, or the stress
        # join past the budget): said in the answer too (`unread_m`), which is then marked
        # `provisional` and not kept, rather than answered as a finished plan (residual
        # review 2026-12-10, R2: a route answered after 51.5 s with every metre "unknown").
        unread_m = 0.0
        # The route in the order ridden, for its coloured sections: each leg is
        # either a run of traced pieces (start, end) or an untraced length.
        leg_runs: list[tuple[int, int] | float] = []
        # The index in `coordinates` of each leg's last vertex: the joints are
        # shared, so leg k runs from leg_ends[k - 1] (or 0) to leg_ends[k]. The
        # front end reads which leg a point on the line belongs to from these.
        leg_ends: list[int] = []
        # The side of the street each leg ends on (`leg_arrival_side`), one per leg as
        # `leg_ends`: a stop's side for its cue (round-2 audit D17).
        leg_sides: list[str | None] = []
        # Where each leg begins along the traced length: the stops (and the start,
        # which no crossing lies before), which a Mass Ride's crossing group never
        # spans (OWNER-DECISIONS 247).
        stops_m: list[float] = []
        # Each leg's trace and shape, for telling a route over or under an Avoid-rated
        # junction from one through it (`avoid_junctions.graded_line`, J6).
        graded_legs: list = []
        # Every leg's trace at once (v0.7.0 step 3), read in order below.
        prefetch_traces(variant, trace_costing, [trip], deadline, traces)
        for leg in legs:
            stops_m.append(traced_m)
            shape = decode_polyline6(leg.get("shape", ""))
            coordinates.extend(shape[1:] if coordinates else shape)
            leg_ends.append(len(coordinates) - 1)
            leg_sides.append(leg_arrival_side(leg))
            elevations.extend(leg.get("elevation") or [])
            refused = False
            out_of_time = False
            try:
                # A leg the rider drew follows no road: it is not traced, and its stress is
                # unknown (`_drawn`).
                trace = (
                    None
                    if leg.get("drawn")
                    else _trace(
                        variant,
                        trace_costing,
                        leg.get("shape", ""),
                        deadline,
                        traces,
                        _leg_length_m(leg),
                        partial=True,
                    )
                )
                refused = trace is None and not leg.get("drawn")
            except DeadlineExceeded:
                # The route is found, so it is answered; a leg left untraced is
                # unknown, and once the budget is gone `_call` starts no more.
                logger.info("the budget ran out tracing a leg on %s", variant)
                trace = None
                out_of_time = True
            graded_legs.append((trace, shape))
            if trace is None:
                untraced = float(leg.get("summary", {}).get("length", 0.0)) * 1000.0
                if refused:
                    refused_m += untraced
                if out_of_time:
                    unread_m += untraced
                stress["unknown"] += untraced
                facility["unknown"] += untraced
                leg_runs.append(untraced)
                traced_m += untraced
            else:
                gaps_m += trace.get("unrated_m", 0.0)
                start = len(pieces)
                made, read = trace_reading(trace, shape, edges=True)
                pieces.extend(made)
                leg_runs.append((start, len(pieces)))
                raw_junctions.extend(trace_junctions.junctions_along(read, traced_m))
                traced_m += sum(piece.metres for piece in pieces[start:])
        refused_m += gaps_m
        # The router's seconds along the line, read before a long plan's legs are grouped.
        router_at = time_marks.router_marks(legs, coordinates, leg_ends)
        dirt_trails = False
        if (touched_trails or any_dirt) and variant in STRAY_GRAPHS:
            ways = trail_touch.off_road_ways([piece.way_id for piece in pieces])
            stray = trail_touch.stray_rings(pieces, ways, touched_trails, any_dirt, exit_at)
            if stray:
                if alternate:
                    # A side route (a candidate, the way round a junction or through a
                    # closure) is dropped, not the plan made again.
                    raise StraySideRoute("a side route takes a dirt trail no point touches")
                _wait_for_delays(delays)
                raise StrayTrails(tuple(stray), per_point)
            dirt_trails = trail_touch.rides_dirt(pieces, ways)
        # A long calm plan was searched in legs of its own: the answer has the plan's
        # legs, as the front end reads which leg a point on the line belongs to, and
        # a Mass Ride's stops and the description's are the plan's stops.
        groups = plan_groups
        if groups:
            if sum(groups) == len(legs):
                ends = list(itertools.accumulate(groups))
                first = [e - g for e, g in zip(ends, groups, strict=True)]
                leg_ends = [leg_ends[e - 1] for e in ends]
                leg_sides = [leg_sides[e - 1] for e in ends]
                stops_m = [stops_m[f] for f in first]
                leg_runs = [
                    _joined_runs(leg_runs[f:e], pieces) for f, e in zip(first, ends, strict=True)
                ]
        traced_at = clock()
        # The joins over the traced pieces are the work after the routers, and the
        # budget's reserve is for them. Once the budget itself is gone they are
        # skipped - the route is answered with its stress unknown - rather than run
        # past it (correctness review, 2026-09-28: one request took 49 s). The answer's own
        # time (ANSWER_READS_S) counts as the budget here.
        over_budget = traced_at >= max(started + budget_s, _plan_ends.get() or 0.0)
        effort_m = None
        hazard_kinds = None
        # The scenic roads as the stress query read them (audit S17), else read below.
        designations = None
        analysed = None
        if over_budget:
            untraced = sum(piece.metres for piece in pieces)
            unread_m += untraced - gaps_m
            stress["unknown"] += untraced
            facility["unknown"] += untraced
            used_adjustments: list[dict] = []
            # Unknown along its whole length, as its totals are.
            classes = [("unknown", "unknown")] * len(pieces)
        else:
            analysed = refine_context.analyses.get(tuple(leg.get("shape", "") for leg in legs))
            effort_m = round(analysed.effort_m, 1) if analysed is not None else None
            if effort_m is None and not alternate and cut_walk["m"] > 0:
                # A ride the pass rule cut is not one the search read: its effort by the
                # same model, from its own profile (`refine.analyse` reads it so).
                from routemaker import effort as effort_model

                ride_m = float((trip.get("summary") or {}).get("length", 0.0)) * 1000.0
                effort_m = round(
                    effort_model.effort_equivalent_m(
                        grade_profile(trip), ride_m, refine_context.mass_kg
                    )
                    or ride_m,
                    1,
                )
            if analysed is not None and len(analysed.pieces) == len(pieces):
                classes = analysed.rated_classes
                hazard_kinds = analysed.hazard_kinds
                designations = designations_from(analysed.scenic, pieces)
                read_adjustments = adjustments_from(analysed.adjustments, pieces)
            else:
                classes = classify(pieces, when, roadway_only=lanes_as_roadway)
                hazard_kinds = hazards_read(classes, pieces)
                designations = scenic_read(classes, pieces)
                read_adjustments = adjustments_read(classes, pieces)
            traced_stress, traced_facility = totals(zip(pieces, classes, strict=True))
            for key, metres in traced_stress.items():
                stress[key] += metres
            for key, metres in traced_facility.items():
                facility[key] += metres
            # As the stress query read them (audit S17), else in a query of their own.
            used_adjustments = (
                adjustments_used(pieces) if read_adjustments is None else read_adjustments
            )
        # Each piece outside the District or not, read once for the sections and the flow
        # chart both (audit S20); a Mass Ride's only.
        outside_dc = (
            [_outside_dc(piece) for piece in pieces] if preset_name == "mass-ride" else None
        )
        stretches: list[tuple] = []
        for run in leg_runs:
            if isinstance(run, tuple):
                stretches.extend(
                    (
                        pieces[i].metres,
                        *classes[i],
                        getattr(classes[i], "unpaved", None),
                        getattr(classes[i], "rpm", None),
                        outside_dc is not None and outside_dc[i],
                        getattr(classes[i], "half", False),
                        getattr(classes[i], "rough", None),
                        getattr(classes[i], "sidewalk", False),
                    )
                    for i in range(run[0], run[1])
                )
            else:
                stretches.append((run, "unknown", "unknown"))
        capacity = preset_name == "mass-ride" and _has_capacity_column(
            validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
        )
        spans = stress_spans(stretches, capacity=capacity)
        events = None
        if not over_budget:
            events = _events(refine_context, legs, raw_junctions, deadline)
        # A Mass Ride's major junctions ride beside the events (`junctions.events_of`); the
        # numbering below makes a plain list of them.
        majors = getattr(events, "majors", None)
        majors_complete = getattr(events, "complete", True)
        if events is not None and majors is None and refine_context.group:
            # Events with no majors beside them: the flagged ones stand in, and the chart
            # says the list may be incomplete (correctness re-review R3).
            majors = intersections.majors_of_events(events)
            majors_complete = False
        if events is not None and refine_context.group:
            events = intersections.number_groups(events, stops_m)
        walks = [] if over_budget else walk_spans(leg_runs, pieces)
        trail_levels = [] if over_budget else trail_level_spans(leg_runs, pieces)
        profiled_from = clock()
        mass_ride = preset_name == "mass-ride"
        profile = route_profile(
            legs,
            spans,
            (lambda: _flow_stretches(leg_runs, pieces, classes, capacity, outside_dc))
            if mass_ride
            else None,
            majors if mass_ride else None,
            majors_complete,
            None
            if mass_ride
            else lambda: calm_pricing(
                exposure, stress_dial, target_m is not None, variant, refine_context.quiet_cost
            ),
            events,
            None if mass_ride else _calm_pieces(leg_runs, pieces, classes),
        )
        profile_s = clock() - profiled_from
        way_names = _way_names_of(pieces)
        blazes = {} if over_budget else way_blazes_of(pieces)
        way_names.update(unnamed_blazed_names(pieces, blazes, way_names))
        described = describe_route(
            leg_runs,
            pieces,
            classes,
            events,
            trip.get("summary") or {},
            walks,
            way_names,
            via_boundaries(len(points), dials.vias, len(leg_runs)),
            {} if over_budget else crossed_roads_of(pieces),
        )
        described_full, described_overview = described if described else (None, None)
        # A long service road or track of unknown surface under a road bike, which the fit round
        # priced and did not ride round, is said (r5 panel 2026-12-11, Road Bike finding 6).
        if request.get("costing") == "bicycle":
            from . import fit_round

            if fit_round.rules_for(preset_name).unknown_surface:
                total = float((trip.get("summary") or {}).get("length", 0.0)) * 1000.0 or None
                # Words added to a description never cost the plan its answer, as the
                # description itself never does (`describe_route`).
                try:
                    described_full, described_overview = (
                        fit_round.say_unmapped(part, leg_runs, pieces, classes, total)
                        for part in (described_full, described_overview)
                    )
                except Exception:  # noqa: BLE001 - the route is answered without the words
                    logger.warning("the unmapped-surface words could not be added", exc_info=True)
        # A stretch on a mountain-bike trail says "natural-surface trail", not "unpaved", on
        # every ride type but Mountain Bike (`core.trail_words`; Stephen, 2026-12-11, of
        # Gravel on level 1 and unrated singletrack). Words only, never the plan's answer.
        if trail_levels and preset_name != mtb.PRESET:
            try:
                total = float((trip.get("summary") or {}).get("length", 0.0)) * 1000.0 or None
                measured = trail_words.traced_m(leg_runs, pieces)
                described_full, described_overview = (
                    trail_words.say_natural(part, trail_levels, measured, total)
                    for part in (described_full, described_overview)
                )
            except Exception:  # noqa: BLE001 - the route is answered without the words
                logger.warning("the natural-surface words could not be added", exc_info=True)
        # A stretch on a blazed trail carries its blaze color, which Go's steps and Ride's card
        # show beside its name (`core.trail_blazes`; Stephen, 2026-12-21). Never the words.
        if not over_budget and (described_full or described_overview):
            try:
                blaze_spans = trail_blazes.piece_spans(
                    leg_runs,
                    pieces,
                    lambda piece: _piece_names(piece, way_names),
                    blazes,
                )
                total = float((trip.get("summary") or {}).get("length", 0.0)) * 1000.0 or None
                measured = trail_words.traced_m(leg_runs, pieces)
                described_full, described_overview = (
                    trail_blazes.say_blazes(part, blaze_spans, measured, total)
                    for part in (described_full, described_overview)
                )
            except Exception:  # noqa: BLE001 - the route is answered without its blazes
                logger.warning("the trails' blazes could not be added", exc_info=True)
        # The Avoid-rated junctions it passes (307, 335), at their distance along the
        # route as the router measures it; each also an entry of the description.
        # Read from the traces: a bridge over or a tunnel under one is no pass (J6).
        avoid_line, avoid_separated, avoid_nodes = (
            avoid_junctions.graded_line(graded_legs, raw_junctions)
            if avoid_list
            else (coordinates, None, [])
        )
        avoid_found = (
            avoid_rules.passages(
                avoid_line, avoid_list, separated=avoid_separated, nodes=avoid_nodes
            )
            if avoid_list
            else []
        )
        line_m = avoid_rules.line_length_m(avoid_line)
        length_m = float((trip.get("summary") or {}).get("length", 0.0)) * 1000.0
        avoid_scale = length_m / line_m if line_m > 0 and length_m > 0 else 1.0
        described_full = avoid_rules.with_entries(described_full, avoid_found, avoid_scale)
        described_overview = avoid_rules.with_entries(described_overview, avoid_found, avoid_scale)
        # The known hazards it rides (v0.10.0, `core.route_hazards`): said in place in the
        # directions and drawn as symbols on the route only.
        # Their kinds as the stress query read them (audit S16), else read here.
        hazards_ridden = route_hazards.along(leg_runs, pieces, hazard_kinds)
        described_full = route_hazards.with_entries(described_full, hazards_ridden)
        described_overview = route_hazards.with_entries(described_overview, hazards_ridden)
        # Its rustic roads, byways and named bike routes (v0.12.3): for the connector's road list.
        scenic_ridden = [] if over_budget else route_scenic.along(leg_runs, pieces, designations)
        # The climbs the route rides uphill, where the hill seek ran (205): each named in
        # `hills_seek.climbs` and as an entry of the description.
        climbs_ridden = []
        if sought is not None and not alternate and len(coordinates) >= 2:
            from . import hillseek

            pool = hillseek.candidates_for_naming(
                hillseek.load() or (),
                coordinates[0],
                coordinates[-1],
                line_m,
                hillseek.route_box(coordinates),
            )
            climbs_ridden = hillseek.ridden(coordinates, pool)
            asked_ids = {c.id for proposal in sought.asked_for for c in proposal}
            climb_entries = [hillseek.entry(item, avoid_scale) for item in climbs_ridden]
            described_full = hillseek.with_entries(described_full, climb_entries)
            described_overview = hillseek.with_entries(described_overview, climb_entries)
            climbs_ridden = [
                {**hillseek.row(item, avoid_scale), "sought": item.climb.id in asked_ids}
                for item in climbs_ridden
            ]
        joined_at = clock()
        if joined_at - started > budget_s:
            logger.warning(
                "a %s plan on %s took %.1f s, past its %s s budget: route %.1f s, trace %.1f s, "
                "joins %.1f s (the chart's profile %.2f s of them)%s",
                preset_name,
                variant,
                joined_at - started,
                budget_s,
                routed_at - started,
                traced_at - routed_at,
                joined_at - traced_at,
                profile_s,
                " (skipped)" if over_budget else "",
            )

        summary = trip.get("summary") or {}
        climb, descent = climb_and_descent(elevations)
        hills_seek = None
        if calm_seek and not alternate and not fixed:
            # No climb search among alternatives: the stress order chose, and the
            # climbing only broke its ties (298(3)).
            hills_seek = {
                "candidates": 1,
                "chosen": 0,
                "extra_climb_m": 0.0,
                "extra_distance_m": 0.0,
                "limited": seek_limited,
                "climbs": [],
                "climb_seek": None,
            }
        elif seeking and not alternate and not fixed:
            direct = trips[0].get("summary") or {}
            hills_seek = {
                "candidates": len(trips),
                "chosen": chosen,
                "extra_climb_m": round(climb - _climb_of(trips[0]), 1),
                "extra_distance_m": round(
                    (float(summary.get("length", 0.0)) - float(direct.get("length", 0.0))) * 1000.0,
                    1,
                ),
                "limited": seek_limited,
                # The climbs ridden (205), and what the hill seek did; null where it
                # did not run (the search was limited, or at the top of the stress slider).
                "climbs": climbs_ridden,
                "climb_seek": None if sought is None else sought.info(),
                # What the best candidate climbed for its extra riding, and why the direct
                # route was kept (`choose_climb`); null where another rule chose.
                "worth": climb_worth or None,
            }
        hills_tolerate = None
        if tolerating and not alternate and not fixed:
            direct = trips[0].get("summary") or {}
            # The climbing cost not charged, in the router's cost seconds: what the detent's
            # LT1 grade would charge the kept route over what this position's does.
            # None at the top of the stress slider, where the stress order decides
            # (`calm_first`).
            kept_profile = grade_profile(trip)
            at = {
                h: sum(
                    hill_cost.profile_cost_s(
                        kept_profile, hill_price.mass_kg, hill_price.flat_ms, h, hill_price.assist_w
                    )
                )
                for h in (0, hills_dial)
            }
            discount_m = (at[0] - at[hills_dial]) * hill_price.flat_ms if direct_tolerate else 0.0
            hills_tolerate = {
                "candidates": len(trips) if direct_tolerate else 1,
                "chosen": chosen if direct_tolerate else 0,
                "weight": round(tolerate_weight, 2),
                "discount_s": round(discount_m * _quiet_cost(costing), 1),
                "extra_climb_m": round(climb - _climb_of(trips[0]), 1),
                "extra_distance_m": round(
                    (float(summary.get("length", 0.0)) - float(direct.get("length", 0.0))) * 1000.0,
                    1,
                ),
                "limited": seek_limited,
            }
        hills_avoid = None
        if avoiding and not alternate and not fixed:
            direct = trips[0].get("summary") or {}
            # A Mass Ride chosen by capacity priced its climbing by the group's flow model
            # (`mass_hill_s`), not one rider's: the answer says that price, the one the
            # choice used (the R7 panel of 2026-12-11, Mass Ride 7: the rider's 26,656 s on
            # Wisconsin Ave, and "chosen 1, 1,650.9 against 1,164.4" read as hill avoidance
            # picking the hillier route). Its routes were traced for the choice, so this
            # asks the router nothing.
            by_group = preset_name == "mass-ride" and capacity_choice is not None

            def grade_parts(one: dict) -> tuple[float, float]:
                return mass_hill_parts(
                    one,
                    hill_price,
                    _quiet_cost(costing),
                    ride_size,
                    lambda t: capacity_stretches(variant, costing, t, when, deadline, traces),
                )

            def grade_cost(one: dict) -> float:
                if not by_group:
                    return rider_hill_s(one, hill_price, _quiet_cost(costing))
                priced_s, charge_s = grade_parts(one)
                return priced_s - charge_s

            # The group's net figure reads negative wherever the router charged the climb
            # more than the group pays for it: its two parts are said beside it.
            group_parts = grade_parts(trip) if by_group else (None, None)
            # Chosen leg by leg, a loop or a ride with stops was not held to two points.
            by_leg = by_group and bool((capacity_choice or {}).get("legs"))
            hills_avoid = {
                "candidates": len(trips),
                "chosen": chosen,
                "weight": round(avoid_weight, 2),
                "brake_grade": preset.brake_grade,
                "grade_cost_s": round(grade_cost(trip), 1),
                "direct_grade_cost_s": round(grade_cost(trips[0]), 1),
                "priced": "group" if by_group else "rider",
                "group_price_s": None if group_parts[0] is None else round(group_parts[0], 1),
                "router_climb_s": None if group_parts[1] is None else round(group_parts[1], 1),
                "extra_distance_m": round(
                    (float(summary.get("length", 0.0)) - float(direct.get("length", 0.0))) * 1000.0,
                    1,
                ),
                "limited": None if by_leg and seek_limited == "two_points" else seek_limited,
                "kept_middle": kept_middle,
            }
        straight_m = sum(
            haversine(Point(*a), Point(*b)) for a, b in zip(points, points[1:], strict=False)
        )
        # Not on a first route (`quick`): the direct route it would be weighed against is a
        # second /route, and the full plan that follows says it.
        detour = (
            None
            if quick or fixed
            else _detour(
                # With the metres walked where the pass rule cut the ride for a walk: the
                # trip is the ride and the walk, and the cut ride alone can be shorter than
                # the direct route it is measured against.
                round(
                    float(summary.get("length", 0.0)) * 1000.0
                    + (0.0 if alternate else cut_walk["m"]),
                    1,
                ),
                straight_m,
                request,
                variant,
                preset_name,
                dials=(stress_dial, assist, avoid_gravel, dials.turn_choice, dials.paved),
                busy_m=stress["3"] + stress["4"] + stress["5"],
                when=when,
                deadline=deadline,
                traces=traces,
                early=early_direct,
            )
        )
        # The time its junctions cost the rider, which the router's own time leaves out
        # (`routemaker.junction_delay`): part of the time shown.
        # Outside the major cities a signal across a big road waits longer (the owner,
        # 2026-11-08).
        road_beside = beside_ranks(raw_junctions, pieces, classes, deadline)
        found_waits = junction_waits(
            raw_junctions,
            beacons,
            events,
            when=when,
            raters=(
                junction_raters.near([(j.lon, j.lat) for j in raw_junctions])
                if raters_loaded
                else ()
            ),
            rater_medians=junction_raters.medians() if raters_loaded else {},
            speed_kmh=presets.planning_speed_kmh(trace_costing),
            # A path beside a road takes that road's priority (the owner, 2026-12-12).
            beside=road_beside,
        )
        waits = [(w.m, w.seconds) for w in found_waits]
        delay = float(sum(wait for _m, wait in waits))
        # The crossings along a side path the junction model did not price
        # (`routemaker.sidepath_crossings`): what Fast's direct rule weighs, and the rider's count.
        crossed_tally: dict = {}
        crossed = sidepath_crossings_of(
            raw_junctions, pieces, classes, events, crossed_tally, road_beside
        )
        route_m = round(float(summary.get("length", 0.0)) * 1000.0, 1)
        route_s = float(summary.get("time", 0.0))
        # Park walks opened by rule, and paths a rater found walkers on, are shared with people
        # on foot: timed at no more than their caps (`routemaker.walk_shared.shared_s`).
        # Outside the daytime every load reads as few (`walk_shared.loads_at`; the
        # search's reading has it so already).
        walk_shared_s = walk_shared.shared_s(
            pieces,
            analysed.walkers
            if analysed is not None and len(analysed.pieces) == len(pieces)
            else walk_shared.loads_at(walkers_read(classes, pieces), walkers_daytime),
            presets.planning_speed_kmh(trace_costing),
        )
        # Novice and Nervous (v0.11.0, `core.novice_walks`): the short stretches of real LTS 4
        # or worse with a sidewalk beside them, walked; on the plan's own route only, so the
        # candidates do not spend its time.
        walked: list[dict] = []
        novice_classes = classes
        if (
            preset_name == presets.NOVICE
            and dials.novice_walks
            and not over_budget
            and not quick
            and not alternate
        ):
            # One small budget for all of them, so they never hold a slow plan up.
            walks_until = Deadline(
                min(deadline.at, clock() + novice_walks.BUDGET_S), deadline.per_call_s
            )
            walked = novice_walks.walks(
                novice_walks.stretches(leg_runs, pieces, classes),
                coordinates,
                sum(p.metres for p in pieces)
                + sum(float(r) for r in leg_runs if not isinstance(r, tuple)),
                route_m,
                lambda a, b: novice_walk(a, b, walks_until),
                lambda line: novice_roadside_m(line, walks_until),
            )
            if novice_round is not None:
                # The round's figure as the route answered has it: read before the red pass
                # and the passes after it, it went stale where one of them swapped the route
                # (the r7 panel of 2026-12-11, Novice 2.1: `unwalked_m` 0 beside 264 m ridden).
                walked_pieces = {i for walk in walked for i in walk["pieces"]}
                novice_round["unwalked_m"] = round(
                    novice_walks.unwalked_m(
                        [
                            found
                            for found in novice_walks.stretches(leg_runs, pieces, classes)
                            if found["to_m"] - found["from_m"] >= novice_walks.least_m(found)
                            and not set(found["pieces"]) <= walked_pieces
                        ]
                    ),
                    1,
                )
            if walked:
                described_full = novice_walks.with_entries(described_full, walked)
                described_overview = novice_walks.with_entries(described_overview, walked)
                gone = {i for walk in walked for i in walk["pieces"]}
                novice_classes = [
                    PieceClass("1", "none") if i in gone else cls for i, cls in enumerate(classes)
                ]
        # The walked pieces' own metres, as `stress` counts them (a join gap left out).
        walked_m = sum(
            pieces[i].metres
            for walk in walked
            for i in walk["pieces"]
            if classes[i][0] in novice_walks.WALK_TIERS
        )
        walk_change_s = novice_walks.time_change_s(walked, route_m, route_s)
        # The stretches on DC streets its plows have finished: no ice spot (`routemaker.plowed`).
        plowed_on = plowed_rules.on_pieces(pieces, plowed) if ice_ride and plowed else None
        # A Mass Ride's stretches as its choice read them (`capacity_stretches`): named,
        # placed, a service way ridden through marked Avoid (`_service_marked`).
        mass_marked: tuple[list[tuple], float] = ([], 0.0)
        if preset_name == "mass-ride" and not over_budget:
            mass_marked = _service_marked(
                _placed(
                    _named(
                        _flow_stretches(leg_runs, pieces, classes, capacity, outside_dc),
                        leg_runs,
                        pieces,
                    ),
                    leg_runs,
                    pieces,
                ),
                leg_runs,
                pieces,
            )
        return {
            "preset": preset.name,
            "variant": variant,
            "dirt_trails": dirt_trails,
            "dirt_closed": dirt_closed,
            "geometry": {
                "type": "LineString",
                "coordinates": [[round(lon, 6), round(lat, 6)] for lon, lat in coordinates],
            },
            "distance_m": round(float(summary.get("length", 0.0)) * 1000.0, 1),
            "duration_s": round(route_s + delay + walk_change_s + walk_shared_s, 1),
            "junction_delay_s": round(delay, 1),
            # A re-route's route ahead: the signal it may turn round at (`plan_onward` reads and
            # drops it, so it is never answered).
            # On the first leg alone, where the via goes; none on a drawn plan, which sends none.
            **(
                {SIGNAL_AHEAD_KEY: signal_ahead(raw_junctions, stops_m[1:2] or [traced_m])}
                if dials.heading is not None and not alternate and not drawing
                else {}
            ),
            "sidepath_crossings": sidepath_crossings.summary(crossed, crossed_tally),
            # Where along the line that time falls, hills and junction waits in place, for a
            # ride's arrival times (`routemaker.time_marks`).
            "time_marks": time_marks.time_marks(router_at, waits, traced_m),
            "climb_m": round(climb, 1),
            "descent_m": round(descent, 1),
            # Every barrier and flight of steps on the line, and whether its width is mapped
            # (`core.barriers.reading`; backlog 2026-11-12 item 12).
            "barriers": barriers.reading(coordinates),
            "stress_m": {key: round(metres, 1) for key, metres in stress.items()},
            "unrated_m": round(refused_m + unread_m, 1),
            "unread_m": round(unread_m, 1),
            "facility_m": {key: round(metres, 1) for key, metres in facility.items()},
            "stress_adjustments": used_adjustments,
            "stress_spans": spans,
            "profile": profile,
            "dials": {
                "stress": stress_dial,
                "hills": hills_dial,
                "when": when,
                "carrying": presets.carrying_of(preset_name, dials.carrying),
                "assist": assist,
                "avoid_gravel": avoid_gravel,
                "fewer_turns": dials.fewer_turns,
                "turn_cost_s": dials.turn_cost_s,
                "bend_weight": dials.bend_weight,
                "paved": dials.paved,
                "avoid_ferries": dials.avoid_ferries,
                # "ATV trails" (`atv_trails`): on only where asked, on Mountain Bike.
                "atv_trails": _atv_trails.get(),
                "wait_weight": presets.wait_weight_for(preset_name, dials.wait_weight),
                "sharp_turn_weight": presets.sharp_turn_weight_for(
                    preset_name, dials.sharp_turn_weight
                ),
                # What was planned, not what was asked: Mass Ride is always trails-off.
                "trails_off": trails_off or preset.variant == Variant.NO_TRAIL.value,
                "easy_mtb": bool(easy_asked),
                # Level 0 (no MTB trails) is planned as `mtb_done`.
                "mtb_level": 0 if dials.mtb_done else dials.mtb_level,
                "mtb_preferred": dials.mtb_preferred,
                "target_distance_m": int(target_m) if target_m else None,
                # Echoed wherever given: the hills price weighs a climb by it at every
                # setting (`HillPrice`), not only the top's effort model (review 2026-12-02,
                # R11: it was echoed as null below the top while it priced the route).
                "system_weight_kg": dials.system_weight_kg,
                "loop": loop,
                "out_and_back": bool(loop and dials.out_and_back),
            },
            "hills_seek": hills_seek,
            "dirt_seek": dirt_info,
            "hills_avoid": hills_avoid,
            "hills_tolerate": hills_tolerate,
            "attribution": list(ATTRIBUTION),
            "leg_ends": leg_ends,
            "arrival_side": arrival_side_of(trip),
            "leg_arrival_sides": leg_sides,
            "intersections": None if events is None else _intersection_rows(events),
            "intersection_groups": None if events is None else _intersection_groups(events),
            "junctions_debug": (
                _junction_debug_rows(events)
                if dials.debug_junctions and events is not None
                else None
            ),
            "calm_search": refined,
            "dodges": dodges_of,
            "effort_m": effort_m,
            "loop": (
                {**({} if alternate else loop_info or {}), **(loop_stats(pieces, leg_runs) or {})}
                if loop
                else None
            ),
            "detour": detour,
            "description": described_full,
            "description_overview": described_overview,
            "moved_points": moved_points,
            # The points asked on the bike way, street or front beside where they were put, or
            # that would be but for Exact spot (`street_front`; 2026-12-14): said nowhere, Plan's
            # Exact spot box shows on them.
            "fronted_points": fronted_points,
            # A stop or the end on a road not open to the public (the owner, 2026-10-29).
            "point_notes": (
                []
                if over_budget or len(leg_runs) != len(points) - 1
                else not_public_ends(pieces, leg_runs, len(asked_points))
            ),
            "avoid_junctions": avoid_junctions.rows(avoid_found, avoid_scale),
            "avoid_notice": avoid_rules.notice(avoid_found),
            # The known hazards the route rides (v0.10.0): cobbles, rails; [] where none.
            "road_hazards": hazards_ridden,
            # Its ferries (`core.ferries`), for the page's "Avoid ferries"; null where this trip
            # has nothing to do with one.
            "ferries": _ferries_out(hazards_ridden, ferry_said, trip),
            # The scenic designations it rides (v0.12.3): rustic roads, byways; [] where none.
            "scenic_roads": scenic_ridden,
            # The rated mountain-bike trails it rides (2026-11-07), for the ride's stress
            # ribbon; [] where none.
            "trail_levels": trail_levels,
            # The blazed trails it rides, for the route line's band; [] where none.
            "trail_blazes": trail_blazes.ridden_spans(leg_runs, pieces, blazes),
            # Steep grades past 5% and 8% (v0.12.5, `routemaker.steep_grades`), in riding
            # order, metres along the router's profile: either way on a Mass Ride, Novice,
            # Cargo or Tandem ride, downhill on an E-bike (v0.28.0); null on other ride types.
            "steep_grades": (
                steep_grades.public(steep_grades.stretches(grade_profile(trip), steep_warned))
                if steep_warned
                else None
            ),
            # Planned for possible ice or snow (2026-12-06, `routemaker.ice_spots`): the steep
            # descents and bridges still on the route, in riding order; null where not asked, and on
            # a followed file or drawn legs, which nothing was chosen for. `applied`: whether the
            # route choice priced the ice (the search, or the ice pass on a long ride or span),
            # so the card says "adjusted" only then (the review of 2026-12-09); false on a Mass
            # Ride, a climb search, a quick first answer and a plan out of time, which are
            # warned of their spots only.
            "ice": (
                {
                    "level": dials.ice,
                    "applied": ice_applied,
                    # Additive, 2026-12-10: the route's metres that pay the snow price, by
                    # who clears the way ("unpaved", "trail", "side": `ice_spots.snow_kind`);
                    # null where snow is not priced (below "likely", Mountain Bike, or the
                    # route choice did not price the ice).
                    "snow_m": (
                        {
                            kind: round(m)
                            for kind, m in ice_spots.snow_metres(pieces, classes).items()
                        }
                        if ice_applied
                        and preset_name != mtb.PRESET
                        and ice_spots.snow_weight(ice_ride)
                        else None
                    ),
                    # Additive, 2026-12-11: the ride type's multiple of the snow price, by
                    # tire (`presets.snow_scale`: 2 on Road Bike, Fast and Group Ride); null
                    # wherever `snow_m` is.
                    "snow_scale": (
                        presets.snow_scale(preset_name)
                        if ice_applied
                        and preset_name != mtb.PRESET
                        and ice_spots.snow_weight(ice_ride)
                        else None
                    ),
                    "spots": ice_spots.public(
                        ice_spots.descents(grade_profile(trip), plowed_on)
                        + ice_spots.bridges(pieces)
                        + ice_spots.reported(trip_line(trip), ice_reports)
                    ),
                }
                if ice_ride and not fixed
                else None
            ),
            # What riders' reports from today or yesterday on this route read by themselves
            # (`routemaker.winter_reports.level_from`): "possible" or "likely", so the page
            # plans for ice where the weather alone would not; null with none.
            "winter_reports": winter_level_on(trip, points, preset_name),
            # A Mass Ride's approved hazards in riding order (325); null on other ride types.
            "mass_hazards": (
                mass_hazards.along(leg_runs, pieces, classes, hazard_list)
                if preset_name == "mass-ride"
                else None
            ),
            # A Mass Ride's road capacity for its ride size and the corkers it needs
            # (`routemaker.mass_route`), for the page and the assistants' tool to improve on;
            # null on other ride types.
            "mass_capacity": (
                _mass_capacity(
                    mass_marked[0],
                    profile,
                    max(_trip_length_m(trip), ((profile or {}).get("m") or [0])[-1] or 0, 1),
                    ride_size,
                    None if alternate else capacity_choice,
                    mass_marked[1],
                )
                if preset_name == "mass-ride" and not over_budget
                else None
            ),
            # Novice and Nervous (v0.7.0): the busiest stretch, read on the real levels.
            # Not on a first route (`quick`): the offer is decided on the route the search
            # settles, so it does not come and go as the better route arrives.
            "novice": (
                novice_note(
                    stress,
                    refined,
                    busiest_stretch(pieces, novice_classes, exposure),
                    walked_m,
                    novice_walks.public(walked),
                    detour,
                    busy_stretches(pieces, novice_classes, exposure),
                )
                if preset_name == presets.NOVICE and not over_budget and not quick
                else None
            ),
            # Trailmaxxing: the heavy-traffic road the answer still rides, flagged, with why
            # the search stopped and the ceiling it was held to (`core.held_busy`; the r7
            # panel, Trailmaxxing 1). Not on a first route, as Novice's note.
            "held_busy": (
                held_busy.note(pieces, novice_classes, refined)
                if held_busy.applies(preset_name) and not over_budget and not quick
                else None
            ),
        }

    # A route that passes near its destination and then rides on round to it stops at the
    # pass where walking in is quicker (`pass_walk_end`; the r5 panel, E-bike 4); the walk-in
    # below walks it. Not a loop, a followed file, a first route, a point the planner moved,
    # or a Mass Ride (a group is not walked in).
    last_index = len(asked_points) - 1
    pass_walk = None
    end_pass: dict = {}
    if (
        not (loop or fixed or quick)
        and preset_name != "mass-ride"
        and last_index not in (moved_indices)
    ):
        passed = pass_walk_end(trip, asked_points[last_index], deadline, on_foot, end_pass)
        if passed is not None:
            trip, pass_walk = passed
    # The same at the start (`pass_walk_start`; the R7 panel, E-bike 3: a start on a one-way
    # service road rode 500 m out and back to pass the start again). Not a Ride re-route
    # either: its start is the rider, riding.
    start_walk = start_cut = None
    start_pass: dict = {}
    if start_pass_on:
        begun = start_pass_of(trip, said=start_pass)
        if begun is not None:
            trip, start_walk, start_cut = begun
    timing.step("pass_walk")
    cut_walk["m"] = sum(float(walk["distance_m"]) for walk in (pass_walk, start_walk) if walk)
    answered = _answer(trip, refined, dodges_of=dodges)
    timing.step("read")
    end_index = 0 if loop else len(asked_points) - 1
    answered["walk_in"] = walk_in(
        None if 0 in moved_indices else asked_points[0],
        None if end_index in moved_indices else asked_points[end_index],
        answered["geometry"]["coordinates"],
        deadline,
        on_foot,
        # The pass's walk, already found: a ride cut short for it always carries it.
        end_walk=pass_walk,
        start_walk=start_walk,
    )
    # What the start's pass rule cut and why (`pass_walk_start`); null where it cut nothing.
    answered["start_cut"] = start_cut
    cut_short = start_cut is not None or pass_walk is not None
    if cut_short and mtb_level_held and mtb_info is not None:
        # Mountain Bike's figures are the route's as ridden (round 10; r9 panel 2026-12-11,
        # Mountain Bike 1: `mtb.lts4_m` said 339 m of a route cut to 242 m), whichever end was
        # cut. Read from the trace the answer just made of the route as cut; kept as they were
        # where it cannot. Easy MTB trails' the same way.
        again = mtb.reread(
            trip, variant, trace_costing, when, deadline, traces, dials.mtb_level,
            dials.mtb_preferred,
        )  # fmt: skip
        if again is not None:
            mtb_info.update({**again, "limited": mtb_info.get("limited")})
    if cut_short and easy_held and easy_info is not None:
        again = easy_mtb.reread(trip, variant, trace_costing, deadline, traces, easy_asked)
        if again is not None:
            easy_info.update(easy_mtb.read_again(easy_info, again))
    # The pass that rule weighed, taken or not, and why not (`refused`); null where the route
    # never comes back past its start.
    answered["start_pass"] = start_pass or None
    # The same for the end's pass (`pass_walk_end`).
    answered["end_pass"] = end_pass or None
    timing.step("walk_in")
    _wait_for_delays(delays)
    body = work_zones.with_work_zones(answered, zones_plan)
    # A first route, or one the plan's time ran out on before it was read (`unread_m`): either
    # way not the finished plan, and the page asks once more for it (`provisional`). Not a
    # followed file's: the second ask does not carry its line, and would plan another route.
    body["provisional"] = quick or (body.get("unread_m", 0.0) > 0 and not following)
    body["follows_file"] = following
    body["against_traffic"] = answer.get("against_traffic") if following else None
    body["follows_exactly"] = following and dials.follow_exact
    body["drawn_legs"] = sorted(dials.straight) if drawing else None
    # What the red-crossing pass did (`core.red_crossings.settle`), in the answer and not
    # only in the log (hunt S5): the answer cache reads its `limited` (`route_cache.keepable`)
    # and a reader of the answer sees a pass cut short. Null where it did not run.
    body["red_crossings"] = red_info
    # What the winding-trail round did on Group Ride and Fast (`core.winding_round`); null
    # where it did not run. The answer cache reads its `limited`.
    body["winding"] = winding_info
    # What the fit round did (`core.fit_round`): private drives ridden through, unknown
    # surface under a road bike, rough unpaved path on an everyday ride. Null where it did
    # not run. The answer cache reads its `limited`.
    body["fit_round"] = fit_info
    if bend_info is not None:
        body["bends"] = bend_info
    # What the steep round (`core.steep_round`) and Novice's round past a busy stretch that
    # cannot be walked (`novice_walks.settle`) did, as the two above; null where each did not
    # run. The answer cache reads their `limited`.
    if steep_info is not None:
        # The stretch said to the rider is read on the route answered, not on the steep round's
        # own: the red pass, the dodge pass, the fit and ice rounds and the stop at a pass run
        # after it and may have left that stretch, or brought another.
        steep_info["left"] = steep_round.left_of(trip, steep_directions)
    body["steep_round"] = steep_info
    body["novice_round"] = novice_round
    # The ride's own graph where the plan was not made on it (not served, or its router did
    # not answer: `twin_fallback`); null where it was. `variant` is the graph that answered.
    body["graph_fallback_from"] = own_graph if own_graph != variant else None
    # What Fast weighed beside its own route (`_fast_direct`), set there; null on every other
    # plan.
    body["fast_direct"] = None
    # What Cargo's and Tandem's barrier round did (`core.barriers.settle`): the impassable
    # barriers still in the way, and why. Null on other ride types.
    body["barrier_round"] = barrier_info
    timing.mark("answer")

    def _with_mtb(
        answered: dict, info: dict | None, easy: dict | None = None, timed: dict | None = None
    ) -> dict:
        """A Mountain Bike route's reading on its body, and its time at about 6 mph
        (10 km/h) on singletrack (`mtbmode.duration_s`), the router's own time kept; and an
        Easy MTB trails route's reading (`easy_mtb`), its time on the mountain-bike class at
        the same pace where `timed`, its trip, is given (`easy_mtb.dirt_m`; the owner, round
        3, 2026-11-08: "Yes", as Mountain Bike on the same trails: costing finding C3-7), and
        a Gravel or Mountain Goat route's the same way (`offroad_dirt_timed`; the owner,
        2026-11-09, hunt 4 M4-5)."""
        answered["mtb"] = info
        answered["easy_mtb"] = easy
        singletrack_m = info.get("singletrack_m") if info else None
        dirt_timed = (easy_held and easy is not None) or offroad_dirt_timed
        if not singletrack_m and dirt_timed and timed is not None:
            try:
                singletrack_m = easy_mtb.dirt_m(timed, variant, trace_costing, deadline, traces)
            except (DeadlineExceeded, RouterUnavailable, RouterRefused):
                # Not read in time: the router's own time, as before.
                singletrack_m = None
        if singletrack_m:
            # The junction delay is added after the singletrack retiming, so the router's
            # own time stays the router's and the delay is not scaled with the trail.
            delay = answered.get("junction_delay_s") or 0.0
            router_s = answered["duration_s"] - delay
            if info and info.get("singletrack_m"):
                info["router_duration_s"] = round(router_s, 1)
            answered["duration_s"] = round(
                mtbmode.duration_s(router_s, answered["distance_m"], singletrack_m) + delay,
                1,
            )
        _sidewalks_timed(answered, timed)
        return answered

    def _sidewalks_timed(answered: dict, timed: dict | None) -> None:
        """A route's sidewalk meters timed at `sidewalks.SIDEWALK_SPEED_KMH` (the owner,
        2026-12-10: "Let's lower sidewalks to 6 mph"), its other meters at the router's time,
        the junction delay kept apart as for singletrack. Only a bicycle's ride, from the plan's
        own traces; the router's time where they cannot be read in time."""
        if (
            timed is None
            or drawing
            or preset_name == presets.RUN
            or preset_name in presets.ON_FOOT_PRESETS
            or "bicycle" not in trace_costing
        ):
            # Nor a plan with a drawn leg: a straight line drawn by hand is not traced (its
            # length is unknown stress), so the router's time stands.
            return
        try:
            pieces = mtb._pieces(timed, variant, trace_costing, deadline, traces)
        except (DeadlineExceeded, RouterUnavailable, RouterRefused):
            return
        sidewalk_m = sum(
            piece.metres for piece in pieces or () if piece.use == sidewalk_rules.SIDEWALK_USE
        )
        if sidewalk_m <= 0 or not answered.get("distance_m"):
            return
        delay = answered.get("junction_delay_s") or 0.0
        router_s = answered["duration_s"] - delay
        answered["duration_s"] = round(
            sidewalk_rules.duration_s(router_s, answered["distance_m"], sidewalk_m) + delay, 1
        )

    def _offered_easy(offered: dict) -> dict | None:
        """An Easy MTB trails reading of a route offered beside the answer: its own, so a
        harder trail on it is said when it is shown."""
        if not easy_held:
            return easy_info
        return easy_mtb.reread(offered, variant, trace_costing, deadline, traces, easy_asked)

    def _offered_mtb(offered: dict) -> dict | None:
        """The reading of a route offered beside the answer (a candidate, the way round an
        Avoid-rated junction): its own, so a harder trail on it is said when it is shown."""
        if not mtb_level_held:
            return None
        return mtb.reread(
            offered, variant, trace_costing, when, deadline, traces, dials.mtb_level,
            dials.mtb_preferred,
        )  # fmt: skip

    _with_mtb(body, mtb_info, easy_info, trip)
    # The trip with its walk-ins: `distance_m` and `duration_s` are the ride's own (the app's
    # moving time and pace), so a ride cut short for a walk read quicker than the trip is
    # (round 10: 11.7 min beside a 3.8 min walk). Null where nothing is walked. Read
    # once the ride has its own time, the slower sidewalks and singletrack in it.
    walks = [walk for walk in (body["walk_in"] or {}).values() if walk]
    body["door_to_door"] = (
        {
            "distance_m": round(body["distance_m"] + sum(float(w["distance_m"]) for w in walks), 1),
            "duration_s": round(body["duration_s"] + sum(float(w["duration_s"]) for w in walks), 1),
            "walk_m": round(sum(float(w["distance_m"]) for w in walks), 1),
            "walk_s": round(sum(float(w["duration_s"]) for w in walks), 1),
        }
        if walks
        else None
    )
    body["avoid_search"] = avoid_info
    body["avoid_alternate"] = None
    if avoid_list:
        avoid_junctions.record(avoid_junctions.passages_of(trip, avoid_list))
    if avoid_trip is not None:
        # The best route round the junction, however much longer (335), answered as a
        # whole route of its own so the client draws and describes it as it does this one:
        # a trace for each of its legs.
        if deadline.at - clock() >= ALTERNATE_MIN_S:
            try:
                around = work_zones.with_work_zones(_answer(avoid_trip, None, True), zones_plan)
                _with_mtb(around, _offered_mtb(avoid_trip), _offered_easy(avoid_trip), avoid_trip)
                around["walk_in"] = walk_in_for(around, body)
                around["extra_distance_m"] = round(around["distance_m"] - body["distance_m"], 1)
                around["extra_duration_s"] = round(around["duration_s"] - body["duration_s"], 1)
                body["avoid_alternate"] = around
            except StraySideRoute:
                pass
            except (DeadlineExceeded, RouterUnavailable, NoRoute):
                avoid_info["alternate"] = "time"
        else:
            avoid_info["alternate"] = "time"
    # The standard way through the closures this route goes round (v0.8.2; the owner,
    # 2026-10-17: "several closures marked that aren't actually closed. We should have
    # both the standard route and the detour"): a whole route of its own, drawn beside
    # it, which Ride follows where the rider takes it.
    body["closure_through"] = None
    through = None if zones_plan is None else zones_plan.through
    if through is not None and deadline.at - clock() >= ALTERNATE_MIN_S:
        try:
            standard = work_zones.with_work_zones(_answer(through, None, True), zones_plan)
            _with_mtb(standard, _offered_mtb(through), _offered_easy(through), through)
            standard["extra_distance_m"] = round(standard["distance_m"] - body["distance_m"], 1)
            standard["extra_duration_s"] = round(standard["duration_s"] - body["duration_s"], 1)
            standard["closure_ids"] = sorted(zones_plan.affecting)
            body["closure_through"] = standard
        except (DeadlineExceeded, RouterUnavailable, NoRoute):
            pass
    candidates = []
    # The candidates' traces at once (v0.7.0 step 3); each is read in full below, in order.
    prefetch_traces(
        variant,
        trace_costing,
        [found for found, _reading in refine_context.candidates[1:]],
        deadline,
        traces,
    )
    for found, _reading in refine_context.candidates[1:]:
        # Each is read in full (its traces are remembered, its junctions read once
        # across the joints of a long plan), inside what is left of the budget.
        if deadline.at - clock() < ALTERNATE_MIN_S:
            break
        # A candidate is answered as the search found it (its `dodges` null): the
        # dodge pass is the answer's alone, one bounded pass a plan.
        try:
            refine.analyse(found, refine_context, deadline)
            candidate = work_zones.with_work_zones(_answer(found, None, True), zones_plan)
            _with_mtb(candidate, _offered_mtb(found), _offered_easy(found), found)
            candidate["walk_in"] = walk_in_for(candidate, body)
            if maxcalm and target_m:
                candidate["over_target_m"] = target_fields(
                    _trip_length_m(found), target_m, ceiling
                )["over_target_m"]
            candidates.append({**candidate, "rank": len(candidates) + 2})
        except StraySideRoute:
            continue
        except (DeadlineExceeded, RouterUnavailable, NoRoute):
            break
    follow_up = _follow_up.get()
    if follow_up is not None:
        # The final route, for the calmer-route search's later look (`core.calmer_later`),
        # read before the other corridors below so that they can never cost it the route.
        follow_up.final(variant, trip, refine_context, deadline)
    # The later look's other calm corridors through a long trip's middle, each a whole route
    # of its own after the routes to choose from, named for the way it takes there
    # (`refine.other_corridors`; Stephen, 2026-12-22: "Possibly show the different corridors
    # if they exist"). Only in the look (`refine.corridor_first`), and only where it found a
    # calmer route.
    found_calmer = follow_up is not None and bool(getattr(follow_up, "calmer", {}).get(variant))
    others = refine.other_corridors(trip, refine_context) if found_calmer else []
    staged = False
    # A weekend plan to weigh it against (`_plan_twice`) or Fast's candidates come after it.
    more_after = _ranking_slot.get() is not None or _fast_direct_asked(preset_name, dials)
    if not others and corridor_options_wanted(points, loop, fixed, more_after):
        # The connector's `alternatives` on a long trip (Stephen, 2026-12-22: "Have the MCP
        # server present options too"), in a budget of their own. `_answer` reads `deadline`.
        deadline, others = _corridor_stage(trip, refine_context, started, deadline)
        staged = True
    for found, name in others:
        # The stage's routes give way to other plans as its asks did, memory and all.
        if deadline.at - clock() < ALTERNATE_MIN_S or (staged and _corridors_busy()):
            if staged:
                _skipped_for_time()
            break
        try:
            refine.analyse(found, refine_context, deadline)
            candidate = work_zones.with_work_zones(_answer(found, None, True), zones_plan)
            _with_mtb(candidate, _offered_mtb(found), _offered_easy(found), found)
            candidate["walk_in"] = walk_in_for(candidate, body)
            candidate["corridor"] = {"name": name}
            candidates.append({**candidate, "rank": len(candidates) + 2})
        except StraySideRoute:
            continue
        except (DeadlineExceeded, RouterUnavailable, NoRoute):
            break
    body["candidates"] = candidates or None
    body["rank"] = 1 if candidates else None
    timing.mark("more")
    slot = _ranking_slot.get()
    if slot is not None and slot.get("gate"):
        # `_plan_twice` with no weekend closure round the ride's points: the route's own box
        # is read, and the route ranked for the weekend plan only where one lies in it.
        if not weekend_closure_near(body["geometry"]["coordinates"]):
            slot = None
    if slot is not None:
        # The route answered, read for `_plan_twice` to weigh against the other graph's.
        analysis = mtb_reading = None
        try:
            analysis = refine.analyse(trip, refine_context, deadline)
        except (DeadlineExceeded, RouterUnavailable, RouterRefused, NoRoute):
            pass
        if mtb_level_held:
            level = mtbmode.clamp_level(dials.mtb_level)
            try:
                found = mtb.reading_of(
                    trip, variant, trace_costing, when, deadline, traces, level,
                    preferred_level=mtbmode.preferred_level(dials.mtb_preferred, level),
                )  # fmt: skip
            except (DeadlineExceeded, RouterUnavailable, RouterRefused):
                found = None
            mtb_reading = None if found is None else found[0]
        slot["ranking"] = _Ranking(
            analysis=analysis,
            ctx=refine_context,
            mtb=mtb_reading,
            harder_m=(easy_info or {}).get("harder_m") if easy_held else None,
            mtb_ride=preset_name == mtb.PRESET,
            easy_ride=bool(easy_asked),
        )
    return body


# A re-route's U-turn (the owner, 2026-10-18: "Penalize U turns. Basically you'd have to save
# about half a mile on that road for it to make sense", "For rerouting"). A route that sets off
# back the way the rider is going is kept only where it is at least UTURN_SAVING_M shorter than
# the best one that sets off ahead.
UTURN_SAVING_M = 1609.344 / 2
# The seconds of a re-route's budget held back from the plan ahead after two U-turns
# (`_plan_ahead_first`) for the plain plan made where it fails: a plan ahead that ran out of
# time left the plain one none, and the rider was told the plan took too long rather than given
# a route (review 2026-12-02, R8). A plain plan's first route takes a few seconds; Claude's
# figure, not measured.
AHEAD_FALLBACK_RESERVE_S = 10.0
# A start this far from the rider's heading is a U-turn.
UTURN_MIN_DEG = 120.0
# How far along the route its setting-off direction is read: past the snap to the road.
UTURN_READ_M = 25.0
# A U-turn on a road this stressful or more is never asked for where a route sets off ahead,
# whatever it saves (the owner, 2026-12-16: "U turns are also not really possible on busy
# roads"). LTS 3 is Claude's default, not measured.
UTURN_BUSY_TIER = 3
# There, a U-turn worth making is made at the next signal on the rider's road instead, if it is
# this near (half a mile; our default, unmeasured), and still saves UTURN_SAVING_M
# (`_turn_at_signal`; the owner, 2026-12-16: "If it's a busy road, then perhaps a turn around at
# a signal").
SIGNAL_TURN_M = 1609.344 / 2
# The answer's key for that signal, on a plan with a heading; `plan_onward` drops it.
SIGNAL_AHEAD_KEY = "signal_ahead"
# The answer's key, on a re-route turned round there, for the metres along its line to the
# signal: the front end counts it as a U-turn ridden past unless the rider rides on past that
# point (frontend/src/lib/navigate.ts uturnStep).
TURNS_AT_KEY = "turns_at_m"
# Valhalla's `heading_tolerance` for the route that sets off ahead: wide enough for a GPS
# heading's wobble and a bend, never wide enough to take the way back.
HEADING_TOLERANCE_DEG = 75


def sets_off_back(answer: dict, heading: float) -> bool:
    """Whether the route in `answer` (`plan`'s body) sets off back the way the rider is heading."""
    line = [Point(lon, lat) for lon, lat in answer["geometry"]["coordinates"]]
    if len(line) < 2:
        return False
    along = 0.0
    for a, b in zip(line, line[1:], strict=False):
        along += haversine(a, b)
        if along >= UTURN_READ_M:
            break
    if along < 1.0:
        return False
    return bearing_delta(bearing(line[0], b), heading) >= UTURN_MIN_DEG


def turns_round_busy(answer: dict) -> bool:
    """Whether the route in `answer` turns round on a busy road: a section it rides within its
    first `UTURN_READ_M` (the rider's own road) is `UTURN_BUSY_TIER` or more (Avoid too). A
    section of unknown stress is not taken for busy."""
    return any(
        (span.get("tier") or 0) >= UTURN_BUSY_TIER
        for span in answer.get("stress_spans") or []
        if float(span.get("from_m") or 0.0) < UTURN_READ_M
    )


def signal_ahead(junctions, leg_end_m=(float("inf"),)) -> tuple[float, float] | None:
    """The first signal a route's junctions (`trace_junctions.RawJunction`, in order) reach
    within SIGNAL_TURN_M and before its first leg ends (`leg_end_m`, one figure), straight on
    along the road it sets off on; None where it turns first."""
    for junction in junctions:
        if junction.m > min(SIGNAL_TURN_M, leg_end_m[0]):
            return None
        if junction.signal:
            return (junction.lon, junction.lat)
        if junction.movement != intersections.Movement.STRAIGHT:
            return None
    return None


# How far along the route a road the rider marked closed may start and still be taken for one
# the route rides through from its first edge (`plan_onward`): Ride's "Go round" marks the road
# from 100 ft to 600 ft ahead of the rider (frontend/src/lib/roadClosed.ts), and the snap and
# the trim take a little more.
BLOCKED_START_M = 250.0
# The route planned the other way is kept only where it is at most this many times the route
# through the marked road, or this much longer, whichever allows more (2 mi, 3.2 km).
BLOCKED_DETOUR_RATIO = 2.0
BLOCKED_DETOUR_SLACK_M = 3_200.0


def plan_onward(
    points: list[list[float]],
    preset_name: str,
    long_ride: bool = False,
    started: float | None = None,
    dials: Dials | None = None,
    quick: bool = False,
    candidates: bool = True,
) -> dict:
    """`_plan_onward`, checked against the roads the rider marked closed (`dials.blocked`;
    hunt K1, 2026-11-08). The router lets a left-out edge be the route's first, so a re-plan
    from a rider on a long edge with the marked stretch ahead on it rode straight through it.
    A route that runs along a marked road it reaches within `BLOCKED_START_M` is planned again
    setting off the other way (a heading opposite its own start, which leaves the rider's edge
    by its other end); where that plan fails or runs along one too, the first route is kept and
    says so in red (`work_zones.warn_blocked`), as one that runs along a marked road further on
    does."""
    dials = dials or Dials()
    answered = _plan_on_from_left(points, preset_name, long_ride, started, dials, quick, candidates)
    answered.pop(SIGNAL_AHEAD_KEY, None)
    dials = dataclasses.replace(dials, left=())
    if not dials.blocked:
        return answered
    coordinates = (answered.get("geometry") or {}).get("coordinates") or []
    through = work_zones.through_blocked(coordinates, dials.blocked)
    if not through:
        return answered
    if (
        through[0].from_m <= BLOCKED_START_M
        and dials.follow is None
        and not loop_wanted(points, dials.loop, preset_name)
        and len(coordinates) >= 2
    ):
        onward = _setting_off(coordinates)
        if onward is not None:
            timings = timing.current()
            if timings is not None:
                timings.note("blocked", "replanned the other way")
            turned = dataclasses.replace(
                _graph_won(answered, preset_name, dials),
                heading=(onward + 180.0) % 360,
                ahead_only=False,
            )
            try:
                other = plan(
                    points, preset_name, long_ride=long_ride, started=started, dials=turned,
                    quick=quick, candidates=candidates,
                )  # fmt: skip
            except PlanCancelled:
                raise
            except (NoRoute, TooLong, RouterUnavailable, DeadlineExceeded, _GraphLeft) as error:
                logger.info(
                    "a marked road ahead: no route the other way (%s)", type(error).__name__
                )
            else:
                line = (other.get("geometry") or {}).get("coordinates") or []
                # Kept only where it really keeps off the marked road (checked at the wider
                # `rules.ALONG_M`, so a route a few metres beside it does not pass) and is not
                # far longer than the route through it (review of hunt K1, 2026-11-08).
                first_m = float(answered.get("distance_m") or 0.0)
                other_m = float(other.get("distance_m") or 0.0)
                off_it = not work_zones.rules.along(
                    line,
                    [
                        work_zones.rules.Zone(f"blocked-{i}", "rider", "closed", 0.0,
                                              tuple(map(tuple, b)), None, None, None, None)
                        for i, b in enumerate(dials.blocked)
                        if len(b) >= 2
                    ],
                )  # fmt: skip
                if off_it and other_m <= max(
                    BLOCKED_DETOUR_RATIO * first_m, first_m + BLOCKED_DETOUR_SLACK_M
                ):
                    other.pop(SIGNAL_AHEAD_KEY, None)
                    return other
                logger.info("a marked road ahead: the way the other way is not kept")
    logger.info("the route runs along %d road(s) the rider marked closed", len(through))
    return work_zones.warn_blocked(answered, through)


def _plan_on_from_left(
    points: list[list[float]],
    preset_name: str,
    long_ride: bool,
    started: float | None,
    dials: Dials,
    quick: bool,
    candidates: bool,
) -> dict:
    """`_plan_onward`, kept off the stretch of the planned line the rider just left
    (`dials.left`; the owner, 2026-12-16: "people will make turns due to current conditions,
    like a right turn at a red light ... It shouldn't just try putting back on the route"). The
    route is planned as before; where it rides back along that stretch (`work_zones.rides_left`),
    it is planned again with the stretch left out, from the street the rider is on, rejoining
    the planned line further on where that is best. Going back to it is a kind of U-turn, so the
    first is kept only where it saves UTURN_SAVING_M (never with `dials.ahead_only`), as a
    U-turn is, or where the second plan fails or runs out of time (on the first's clock): the
    rider is never left without a route."""
    plain = dataclasses.replace(dials, left=())
    if not dials.left or dials.follow is not None:
        return _plan_onward(points, preset_name, long_ride, started, plain, quick, candidates)
    begun = clock() if started is None else started
    answered = _plan_onward(points, preset_name, long_ride, begun, plain, quick, candidates)
    coordinates = (answered.get("geometry") or {}).get("coordinates") or []
    if not work_zones.rides_left(coordinates, dials.left, points[:1]):
        return answered
    timings = timing.current()
    if timings is not None:
        timings.note("left", "replanned")
    try:
        onward = _plan_onward(
            points, preset_name, long_ride, begun, _graph_won(answered, preset_name, dials),
            quick, candidates,
        )  # fmt: skip
    except PlanCancelled:
        raise
    except (NoRoute, TooLong, RouterUnavailable, DeadlineExceeded, _GraphLeft) as error:
        logger.info("a re-route back along the stretch left: no other (%s)", type(error).__name__)
        return answered
    saving = float(onward["distance_m"]) - float(answered["distance_m"])
    if saving >= UTURN_SAVING_M and not dials.ahead_only:
        logger.info("a re-route back along the stretch left: it saves %.0f m", saving)
        return answered
    return onward


def _graph_won(answered: dict, preset_name: str, dials: Dials) -> Dials:
    """`dials` for a second plan of the same ride (a re-plan's way ahead, or the other way round
    a marked road), on the graph the first plan's route came from where `plan` planned it twice
    or could have (`_weekend_ride`): the weekend graph where its route won, the ride's own where
    that did. The second plan is then made once, on that graph, not twice again in what the
    first left of the budget, where its weekend plan was the one most often dropped for time
    (hunt 3, P3-7). A first route from a fallback graph leaves the dials as they are."""
    # A name `presets.PRESETS` does not hold (a caller's own, as `plan` takes) is planned once.
    if (
        dials.graph is not None
        or preset_name not in presets.PRESETS
        or not _weekend_ride(preset_name, dials)
    ):
        return dials
    won = answered.get("variant")
    preset = presets.PRESETS[preset_name]
    assist = bool(dials.assist) and preset.assist_speed_kmh is not None
    trails_off = bool(dials.trails_off)
    easy = _easy_asked(preset_name, dials)
    own = presets.variant_for_ride(
        preset_name, dials.when or default_when(), assist, trails_off, easy, dials.mtb_done
    )
    if won in (Variant.WEEKEND.value, own):
        return dataclasses.replace(dials, graph=won)
    return dials


def _setting_off(coordinates) -> float | None:
    """The bearing the route's line sets off on, read `UTURN_READ_M` along it."""
    line = [Point(lon, lat) for lon, lat in coordinates]
    along = 0.0
    b = line[0]
    for a, b in zip(line, line[1:], strict=False):
        along += haversine(a, b)
        if along >= UTURN_READ_M:
            break
    if along < 1.0:
        return None
    return bearing(line[0], b)


def _plan_onward(
    points: list[list[float]],
    preset_name: str,
    long_ride: bool = False,
    started: float | None = None,
    dials: Dials | None = None,
    quick: bool = False,
    candidates: bool = True,
) -> dict:
    """`plan`, with a re-route's U-turn penalised: where `dials.heading` is given and the route
    sets off back the other way, the best route that sets off ahead is planned too, and the
    U-turn kept only where it saves UTURN_SAVING_M (never with `dials.ahead_only`, where the
    route ahead is planned first: `_plan_ahead_first`, nor on a busy road: `turns_round_busy`,
    where it may be made at a signal ahead instead: `_turn_at_signal`). Anything that stops the
    second plan (no route ahead, no time left) keeps the first: the rider is never left without
    one."""
    dials = dials or Dials()
    heading = dials.heading
    asked = dict(long_ride=long_ride, started=started, quick=quick, candidates=candidates)
    # A turn at a signal (`_turn_at_signal`) has what this budget leaves.
    begun = clock() if started is None else started
    if (
        heading is not None
        and dials.ahead_only
        and dials.follow is None
        and not loop_wanted(points, dials.loop, preset_name)
    ):
        return _plan_ahead_first(points, preset_name, dials, heading, asked)
    answered = plan(points, preset_name, dials=dataclasses.replace(dials, heading=None), **asked)
    # `plan` sets no heading on a followed line or a loop: a second plan would be the same.
    if (
        heading is None
        or dials.follow is not None
        or loop_wanted(points, dials.loop, preset_name)
        or not sets_off_back(answered, heading)
    ):
        return answered
    timings = timing.current()
    if timings is not None:
        timings.note("uturn", "replanned")
    try:
        ahead = plan(points, preset_name, dials=_graph_won(answered, preset_name, dials), **asked)
    except PlanCancelled:
        # A DeadlineExceeded too, but the rider has moved on: no answer is kept (review of S7).
        raise
    except (NoRoute, TooLong, RouterUnavailable, DeadlineExceeded, _GraphLeft) as error:
        logger.info("a re-route turns round: no route ahead (%s)", type(error).__name__)
        return answered
    saving = float(ahead["distance_m"]) - float(answered["distance_m"])
    worth = saving >= UTURN_SAVING_M and not dials.ahead_only
    busy = turns_round_busy(answered)
    # The router takes the way back where it has no way ahead within its tolerance.
    if (worth and not busy) or sets_off_back(ahead, heading):
        logger.info("a re-route turns round: it saves %.0f m", saving)
        return answered
    if worth and ahead.get(SIGNAL_AHEAD_KEY):
        return _turn_at_signal(points, preset_name, dials, ahead, {**asked, "started": begun})
    return ahead


def _turn_at_signal(
    points: list[list[float]], preset_name: str, dials: Dials, ahead: dict, asked: dict
) -> dict:
    """`_plan_onward` where a U-turn worth making is on a busy road: the route turning round at
    the signal ahead (`signal_ahead`), kept where it sets off ahead and saves UTURN_SAVING_M over
    the route ahead, as any U-turn must. Anything that stops it keeps the route ahead."""
    timings = timing.current()
    if timings is not None:
        timings.note("uturn", "at a signal")
    lon, lat = ahead[SIGNAL_AHEAD_KEY]
    dials = dataclasses.replace(_graph_won(ahead, preset_name, dials), turn_at=(lon, lat))
    try:
        turned = plan(points, preset_name, dials=dials, **asked)
    except PlanCancelled:
        raise
    except (NoRoute, TooLong, RouterUnavailable, DeadlineExceeded, _GraphLeft) as error:
        logger.info("a re-route turns round at a signal: no route (%s)", type(error).__name__)
        return ahead
    saving = float(ahead["distance_m"]) - float(turned["distance_m"])
    if saving < UTURN_SAVING_M or sets_off_back(turned, dials.heading):
        return ahead
    logger.info("a re-route turns round at a signal: it saves %.0f m", saving)
    return {**turned, TURNS_AT_KEY: turns_at_m(turned, (lon, lat))}


def turns_at_m(answer: dict, signal: tuple[float, float]) -> float:
    """The metres along `answer`'s line to its point nearest `signal`, where it turns round."""
    line = [Point(lon, lat) for lon, lat in answer["geometry"]["coordinates"]]
    at = Point(*signal)
    along, best_m, best_d = 0.0, 0.0, float("inf")
    for i, point in enumerate(line):
        if i:
            along += haversine(line[i - 1], point)
        gap = haversine(point, at)
        if gap < best_d:
            best_m, best_d = along, gap
    return round(best_m, 1)


def _plan_ahead_first(
    points: list[list[float]], preset_name: str, dials: Dials, heading: float, asked: dict
) -> dict:
    """`plan_onward` after the rider has ridden on past two U-turns (`dials.ahead_only`): the
    route that sets off ahead is planned first, as it is the answer whatever turning round would
    save (audit S5; the owner approved planning ahead first on 2026-10-27). Where that plan
    answers, its route is the answer at once, even where it still turns round: it is the way
    ahead the rider chose by riding past two U-turns, and a second plan would cost beta a whole
    plan (audit round 2, R1 option; the owner, 2026-10-27 7:52 PM ET: "make the banked
    changes"). The plan that ignores the heading is made only where the first fails, on the
    same `started`: it has what time the first left, and the first's deadline ends
    AHEAD_FALLBACK_RESERVE_S early (`_deadline_held_s`), so at least that is left (review
    2026-12-02, R8). Its clock is the plan's own, so what is timed from it is unchanged."""
    timings = timing.current()
    if timings is not None:
        timings.note("uturn", "ahead first")
    begun = asked.get("started")
    if begun is None:
        begun = clock()
    asked = {**asked, "started": begun}
    held = _deadline_held_s.set(_deadline_held_s.get() + AHEAD_FALLBACK_RESERVE_S)
    try:
        ahead = plan(points, preset_name, dials=dials, **asked)
    except PlanCancelled:
        # A DeadlineExceeded too, but no second plan is started for a rider who has moved on
        # (review of S7).
        raise
    except (NoRoute, TooLong, RouterUnavailable, DeadlineExceeded) as error:
        logger.info("a re-route ahead only: no route ahead (%s)", type(error).__name__)
    else:
        if sets_off_back(ahead, heading):
            # The router takes the way back where it has no way ahead within its tolerance.
            logger.info("a re-route ahead only: the route ahead turns round, kept")
        return ahead
    finally:
        _deadline_held_s.reset(held)
    if timings is not None:
        timings.note("uturn", "ahead first, replanned")
    return plan(points, preset_name, dials=dataclasses.replace(dials, heading=None), **asked)


def _early_strays(
    trip: dict,
    variant: str,
    costing: dict,
    deadline: Deadline,
    traces: dict,
    touched_trails: frozenset[int],
    any_dirt: bool,
    exit_at: int | None = None,
) -> list:
    """The strips across the stray dirt trails (`trail_touch.stray_rings`) of the router's own
    route `trip`, read as the answer reads them (`_plan`, audit S12 part 1); none where a leg
    is drawn or the router cannot trace it now: the answer's own check still runs. A cancel is
    raised (review of S7)."""
    legs = trip.get("legs") or []
    if not legs or any(leg.get("drawn") for leg in legs):
        return []
    prefetch_traces(variant, costing, [trip], deadline, traces)
    pieces: list[Piece] = []
    for leg in legs:
        try:
            trace = _trace(variant, costing, leg.get("shape", ""), deadline, traces)
        except PlanCancelled:
            raise
        except (DeadlineExceeded, RouterUnavailable) as error:
            logger.info("dirt trails: no early check (%s)", type(error).__name__)
            return []
        if trace is not None:
            pieces.extend(pieces_of_trace(trace))
    ways = trail_touch.off_road_ways([piece.way_id for piece in pieces])
    return trail_touch.stray_rings(pieces, ways, touched_trails, any_dirt, exit_at)


def quick_applies(preset_name: str, loop: bool, long_ride: bool, long_calm: bool) -> bool:
    """Whether a plan may answer its first good route alone (`plan(quick=True)`; v0.7.0,
    "Faster routing" step 2). Not a loop (its way back is made by the search), a long
    ride or a long calm plan (planned leg by leg), nor Mountain Bike, whose hardest-level
    rule picks among the router's routes: a first route there could be one the rider
    must not be sent on. Bikeshare and the transit ride types plan their own way."""
    return not (loop or long_ride or long_calm or preset_name == mtb.PRESET)


def _wait_for_delays(delays: Future | None) -> None:
    """The closures' delay probes started beside the plan (`work_zones.measure_delays`):
    waited for, as the closures are written from them. They never fail a plan."""
    if delays is None:
        return
    try:
        delays.result()
    except Exception:  # noqa: BLE001 - a delay not worked out is None, as before
        logger.info("closures: the delays could not be worked out", exc_info=True)


# The credits are brief, as an in-text citation is (OWNER-DECISIONS 306: "keep it
# brief and put the full information in documentation"); docs/SOURCES.md is the
# reference list, and tests/test_credits.py holds each line here to an entry there.
# ODbL keeps its own form, and the District's CC BY 4.0 layers keep what that licence
# asks of a credit (section 3(a)(1)): the licence, linked, and that they were adapted.
# PLAN, Licensing, and the public-tier rules in force (owner decision of
# 2026-09-26): ODbL attribution for everything OpenStreetMap-derived, which is
# the route itself and its stress tiers. DDOT's traffic volume ("2024 Traffic
# Volume" on Open Data DC) is CC BY 4.0, whose section 3(a)(1)(B) asks that an
# adaptation say it was modified and link the licence: the counts are
# normalised and fed to the classifier, so the credit says "adapted". VDOT's
# volume layer states no licence and is credited plainly. USGS 3DEP for the
# elevation the climb is computed from. DDOT's Central Business District boundary
# (fixtures/cbd, CC BY 4.0) decides which sidewalks bicycles may not ride
# (routemaker.cbd), so it shares DDOT's line. The Architect of the Capitol's
# jurisdiction polygon (fixtures/cbd, Open Data DC, DC GIS, CC BY 4.0) decides
# which of those sidewalks are the Capitol grounds' and exempt, and has a line of
# its own; it is used as published, so it is not marked adapted. DC's Roadway
# Block (fixtures/datasets, Open Data DC, DDOT / DC GIS, CC BY 4.0) sets the
# posted speed, the lanes each way, one-way streets, bike lanes, parking and,
# where no count layer reached a street, the traffic count the District's stress
# tiers are scored on (routemaker.agency_roads), and is parsed and combined with
# OSM, so it is credited as adapted. Baltimore's street centerline, bike
# facilities and multiuse trails (Open Baltimore; open licence by Baltimore City
# Code Art. 1 §9-1(h)) set Baltimore's speeds where OSM has none, its one-way
# streets, and the bike lanes and trail access the 2026-10-01 override file
# corrects; the credit line is the owner's (OWNER-DECISIONS 159), the items
# themselves carry none. Montgomery County Planning's Bicycle Level of Traffic
# Stress sets the Montgomery County roads loaded as Avoid (OWNER-DECISIONS 149,
# 181); its licence asks for "attribution to the Montgomery County Planning
# Department", in the same change as the rows. Protomaps is credited by the map,
# which draws its basemap; nothing in a route response comes from it.
ATTRIBUTION = (
    "© OpenStreetMap contributors (ODbL)",
    "DC Open Data (CC BY 4.0, adapted): https://creativecommons.org/licenses/by/4.0/",
    "VDOT",
    # MDOT SHA's traffic counts (FOLLOWUP-MDOT-AADT): Maryland iMAP's terms ask that
    # derived data acknowledge the State of Maryland, so the credit names it.
    mdot_aadt.CREDIT,
    # DDOT's Pavement Condition Index (DC-PCI): District streets' smoothness reading.
    # District data terms (CC0 1.0 or CC BY 4.0, credited), owner-confirmed 2026-10-16.
    "DDOT Pavement Condition Index (DC GIS)",
    # DDOT's bus lanes (#1822): shown in the road panel and to raters, never priced.
    "DDOT Bus Lanes (DC GIS)",
    # Traffic estimates on uncounted roads (`pipeline.traffic_estimates`): never priced.
    "FHWA Highway Performance Monitoring System (HPMS)",
    "Open Baltimore",
    # Alexandria's posted speeds where OSM has none (PLAN.md item 183), CC0 from the
    # city's OpenData portal; credited as every source is (OWNER-DECISIONS 301).
    "City of Alexandria",
    "Montgomery County Planning Department",
    "USGS 3DEP",
    "U.S. Census Bureau",
)
