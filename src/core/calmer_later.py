"""The calmer-route search's later look (the owner, 2026-12-19: "Keep looking after showing
route").

A plan whose calm search ran out of time (`calm_search.limited` "time"), or did not run on a trip
this long ("span", "long_ride"; the owner, 2026-12-19: "But longer rides are where people want a
calmer search"), or is a trip past `refine.LONG_CALM_SPAN_M` (Stephen, 2026-12-22: "on a longer
distance taking time to think would make more sense"), is answered at once, as before.
Where Go asked for it (the `X-Calmer-Later: 1`
header on its full plan), the same plan is then made again on a thread of the same worker, at
the lowest priority and with a longer budget (`BUDGET_S`; the calm search's and the loop's own
budgets grow with it, `routing.search_scale`). A trip this long is searched leg by leg in it, as
a long calm plan is (`FollowUp.long`, `refine.refine_long`), on any ride type but a loop. Its
route is offered only where it is calmer than the one answered by
the search's own ranking (`refine.better`, in the later plan's context) and no busier (the
Traffic-wins guard's exposure: rated busy metres, Avoid junctions and red junctions; and, of the
two answers, the metres at stress 3, 4 and Avoid, the Avoid junctions and the red junctions
they pass, `answered_busier`). Not for Fast, whose answer may be one of its more direct
candidates on the same graph rather than the route compared, nor for a plan round roads the
rider marked closed, whose answer may be another plan's (`routing.plan_onward`). Go asks
for it (GET /api/route/calmer/<token>, the token in `calm_search.later`) while the route sheet
shows and no ride has started, and offers it with one button.

**Low priority.** The look takes one of routing's deployment slots only while the pool is idle
enough that the route options could too (`ratelimit.CALMER_LATER_IN_FLIGHT`: `ROOM_FOR_OTHERS`
left free beside it), and one look runs at a time in the whole deployment. It lets Go's route
options, asked for as the route shows, start first (`OPTIONS_GRACE_S`), and waits up to
`SLOT_WAIT_S` for a slot (the plan's own is given back as its answer goes), and as long as
route options run, while it still fits in its window; it gives up after. It gives way at its
next router call as soon as a rider's plan starts on its worker (`give_way`), or, looked at
every `WATCH_STEP_S`, once any other plan takes a routing slot or none is left (route options
started beside it on a full pool, never refused for it: `ratelimit.NEIGHBOURS_IN_FLIGHT`); its
calls on the router pool are settled before its slot is given back.

**Corridor first.** On a trip past `refine.LONG_CALM_SPAN_M` the look first asks the router for
the trip through each of a few calm corridors through its middle, one call at a time, and
searches the calmest (`refine.corridor_first`; Stephen, 2026-12-22). Before each call it looks
whether another plan wants the router (`FollowUp.busy`), and asks no more where one does: a
longer trip's extra calls come after everyone else's. Up to two other corridors that worked, no
busier than the route answered, come with the route found as its routes to choose from, each
named for its way through the middle (`corridor`; Stephen, 2026-12-22: "Possibly show the
different corridors if they exist"), kept as long as it is.

**Privacy.** Nothing of it outlives two minutes from the plan's arrival (`KEEP_S`; the owner's
rule for a "from my location" start), or about five where every point is a typed or map-picked
place, none the rider's location (`KEEP_TYPED_S`, `TYPED_BUDGET_S`; the owner, 2026-12-19:
"Longer for typed places"). Go says so with `X-Calmer-Later: typed`, as the connector does (it
has no "my location"); any other ask is kept to two minutes. (The router's own answers are kept
apart, by `core.router_memo`'s rule.) The look is stopped `FINISH_S`
before then whatever it has made, its points and routes live only in its thread, and what it
found is kept in the shared route cache's memcached only until then (memcached's own expiry).
With no shared cache no look is started: Go's asks would reach other workers. The token is
random and says nothing about the ride.

`ENABLED` (env `CALMER_LATER=0` turns it off) is the one switch.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import secrets
import sys
import threading
import time
import zlib

from django.db import connections

from . import parallel, ratelimit, refine, route_cache, routing, timing

logger = logging.getLogger(__name__)

ENABLED = os.environ.get("CALMER_LATER", "1") != "0"
# The header Go's full plan sends to ask for a later look: "1", or TYPED where no point is the
# rider's location (Go's own say; the connector's plans are typed). Unsaid is the location's.
HEADER = "HTTP_X_CALMER_LATER"
TYPED = "typed"
# Sent with it by the connector's `think` (mcp/routemaker_mcp.py think_header): a trip that can
# wait, so a typed look may take TYPED_BUDGET_S however long the trip.
THINK_HEADER = "HTTP_X_CALMER_THINK"
# The later plan's whole budget, at most (our default, unmeasured): a long calm ride's
# (`routing.LONG_CALM_RIDE_BUDGET_S`), and never past what the two minutes leave.
BUDGET_S = 90.0
# Not started with less than this past the plan's own budget where its search ran out of time,
# or it is the same search; where none ran (a trip this long), past an ordinary plan's.
MORE_S = 10.0
MIN_BUDGET_S = routing.PLAN_BUDGET_S + MORE_S
# Why the search did not run on a trip this long (`routing._refine_limit`).
LONG = ("span", "long_ride")
# Everything of a look is gone this long after the plan's arrival (the owner's two minutes),
# and the look stops this long before it.
KEEP_S = 120.0
FINISH_S = 10.0
# The same for a plan of typed places alone (the owner, 2026-12-19: "about 5 minutes"; our
# default), and its look's budget at most (our default, unmeasured) on a long trip or the
# connector's `think`: a 150 km+ calm ride that used its own 90 s still has time for one. Any
# other typed look keeps BUDGET_S, so an ordinary plan does not hold the one look for 240 s.
KEEP_TYPED_S = 300.0
TYPED_BUDGET_S = 240.0
# How long a look waits for a slot, and how often it looks whether the pool has filled.
SLOT_WAIT_S = 10.0
WATCH_STEP_S = 1.0
# How long a look lets Go's route options (POST /api/route/neighbours, sent as the route
# shows) start before it asks for a slot (our default, unmeasured).
OPTIONS_GRACE_S = 3.0

# What a token may be (`secrets.token_urlsafe(16)` makes 22 characters).
TOKEN = re.compile(r"[A-Za-z0-9_-]{16,64}")

LOOKING = "looking"
FOUND = "found"
NONE = "none"


def asked(request) -> bool:
    return ENABLED and request.META.get(HEADER) in ("1", TYPED)


def typed(request) -> bool:
    """Whether the plan's points are all typed or map-picked places, none the rider's location,
    as its ask says; where it does not say, they are taken as the location."""
    return request.META.get(HEADER) == TYPED


def think(request) -> bool:
    """Whether the connector's `think` asked for the look."""
    return request.META.get(THINK_HEADER) == "1"


def keep_s(typed: bool) -> float:
    """How long from a plan's arrival anything of its look is kept."""
    return KEEP_TYPED_S if typed else KEEP_S


class FollowUp:
    """A plan's final route on each graph (`routing._plan`). The plan followed up (`against`
    None) keeps its own in `trips`; the later look (its `budget_s`, and `against` those) keeps
    in `calmer` whether its own is calmer, never where it is too long for the plan's ceiling or
    direct guard (`refine.too_long`). `long`: the look searches leg by leg. `seeking`: the
    graphs whose plan followed up kept a climb or dirt seek's route, which a look never
    searches. `unsearched`: why each graph's search did not run (`routing._refine_limit`), None
    where it did."""

    def __init__(
        self, budget_s: float | None = None, against: dict | None = None, long: bool = False
    ) -> None:
        self.budget_s = budget_s
        self.against = against
        self.long = long
        self.trips: dict = {}
        self.calmer: dict = {}
        self.seeking: set = set()
        self.unsearched: dict = {}

    def busy(self) -> bool:
        """Whether another plan wants the router (`_others_routing`): a long trip's look asks
        for no more corridors (`refine.corridor_first`; Stephen, 2026-12-22: "longer trips get
        lower priority during busy times"). Never on the plan followed up."""
        return self.against is not None and _others_routing()

    def final(self, variant, trip, ctx, deadline) -> None:
        if self.against is None:
            self.trips[variant] = trip
            return
        old = self.against.get(variant)
        if old is None or ctx is None:
            return
        try:
            new_read = refine.analyse(trip, ctx, deadline)
            old_read = refine.analyse(old, ctx, deadline)
        except (
            routing.DeadlineExceeded,
            routing.RouterUnavailable,
            routing.RouterRefused,
            routing.NoRoute,
        ):
            return
        if refine.too_long(routing._trip_length_m(trip), ctx, new_read):
            # Past the guard's distance and not worth it, or past the ceiling: never offered
            # (the calmer-later re-review, blocking: a long look on a road ride had no wall).
            self.calmer[variant] = False
            return
        self.calmer[variant] = calmer(new_read, old_read, ctx)


def _exposure(read) -> float:
    return read.rated_exposure_m + read.avoid_junction_m + read.red_m


def calmer(new, old, ctx) -> bool:
    """Whether `new` is to replace `old`: no busier (the Traffic-wins guard's exposure, with no
    tolerance), and better by the search's own ranking (`refine.better`)."""
    if new is None or old is None:
        return False
    if _exposure(new) > _exposure(old):
        return False
    return refine.better(new, old, ctx)


def _corridors_kept(route: dict, keep) -> dict:
    """`route`, its other corridors (`corridor` candidates) kept only where `keep` says, its
    routes to choose from ranked again in order, and none where none is left."""
    kept = [c for c in route.get("candidates") or [] if not c.get("corridor") or keep(c)]
    ranked = [{**c, "rank": i + 2} for i, c in enumerate(kept)]
    return {**route, "candidates": ranked or None, "rank": 1 if ranked else None}


def with_corridors(route: dict, before: tuple[float, int, int]) -> dict:
    """The route found, its other corridors (`refine.other_corridors`) kept only where no
    busier than the route answered (`answered_busier`, their red junctions as the picker
    counts them)."""
    return _corridors_kept(route, lambda c: not answered_busier(c, before, candidate=True))


def without_corridors(said: dict) -> dict:
    """`said`, its route's other corridors left out (too large to keep with them)."""
    route = said.get("route")
    if not isinstance(route, dict) or not route.get("candidates"):
        return said
    return {**said, "route": _corridors_kept(route, lambda _c: False)}


def busy_m(answered: dict) -> float:
    """An answer's own busy metres: stress 3, 4 and Avoid ("5")."""
    stress = answered.get("stress_m") or {}
    return sum(float(stress.get(tier) or 0.0) for tier in ("3", "4", "5"))


def reds(answered: dict) -> int:
    """The red junctions an answer passes, as its red-crossing pass read them (`reds_after`
    where the way round was taken); 0 where none was read."""
    info = answered.get("red_crossings") or {}
    count = info.get("reds_after") if info.get("decision") == "avoided" else info.get("reds")
    return int(count or 0)


def candidate_reds(candidate: dict) -> int:
    """A route to choose from's red junctions, as the picker counts them: it has no
    red-crossing pass of its own, only its `intersections`."""
    return sum(1 for j in candidate.get("intersections") or [] if j.get("severity") == "red")


def exposure_of(answered: dict, candidate: bool = False) -> tuple[float, int, int]:
    """What the final guard compares of an answer (`answered_busier`): its busy metres, its
    Avoid junctions and its red junctions (a route to choose from's `candidate_reds`)."""
    red = candidate_reds(answered) if candidate else reds(answered)
    return busy_m(answered), len(answered.get("avoid_junctions") or []), red


def answered_busier(new: dict, before: tuple[float, int, int], candidate: bool = False) -> bool:
    """Whether the answer `new` (a route to choose from where `candidate`) is busier than the
    one answered (`before`, its `exposure_of`) by any of the three: more busy metres, more
    Avoid junctions or more red junctions."""
    return any(a > b for a, b in zip(exposure_of(new, candidate), before, strict=True))


# --- What a look found, for two minutes at most (five for typed places) -------------------


def _store():
    """The shared route cache's memcached (`route_cache._shared`), or None."""
    return route_cache._shared()


def _name(token: str, space: str) -> str:
    return f"{space}:{token}"


def keep(token: str, said: dict, until: float, space: str = "calmer-later") -> None:
    """Keep `said` for `token` (in `space`) in the shared cache until `until` (the routing
    clock), never past it: memcached's expiry drops it."""
    shared = _store()
    if shared is None:
        return
    ttl = int(until - routing.clock())
    try:
        if ttl < 1:
            shared.delete(_name(token, space))
            return
        stored = zlib.compress(json.dumps(said, separators=(",", ":")).encode(), 1)
        if len(stored) > route_cache.MAX_SHARED_BYTES:
            # The route found alone, its other corridors left out, before nothing.
            stored = zlib.compress(
                json.dumps(without_corridors(said), separators=(",", ":")).encode(), 1
            )
        if len(stored) > route_cache.MAX_SHARED_BYTES:
            stored = zlib.compress(b'{"state":"none"}')
        shared.set(_name(token, space), stored, ttl)
    except Exception:  # noqa: BLE001 - a look not kept is a look that found nothing
        logger.info("the shared cache could not keep a later look", exc_info=True)


def read(token: str, space: str = "calmer-later") -> dict:
    """What the look `token` has found: `state` looking, found (with `route`) or none."""
    shared = _store()
    if shared is None or not TOKEN.fullmatch(token):
        return {"state": NONE}
    try:
        stored = shared.get(_name(token, space))
        if isinstance(stored, bytes):
            return json.loads(zlib.decompress(stored))
    except Exception:  # noqa: BLE001 - read as nothing found
        logger.info("the shared cache could not read a later look", exc_info=True)
    return {"state": NONE}


def remember(token: str, plan: str, until: float) -> None:
    """Keep the look `token` with the plan answered from the route cache under `plan` (its
    key), as long as what the look finds."""
    keep(plan, {"token": token}, until, "plan")


# `api.CalmSearchOut`'s required fields, for a plan whose `calm_search` is null.
NOT_SEARCHED = {"rate": 0.0, "rounds": 0, "excluded": 0, "limited": None}


def _named(answered: dict, token: str | None) -> dict:
    """`answered` with its look's `token` in `calm_search`, whole where it had none."""
    search = answered.get("calm_search") or NOT_SEARCHED
    return {**answered, "calm_search": {**search, "later": token}}


def again(answered: dict, plan: str) -> dict:
    """The kept answer of `plan` with the look first started for it, while that look is under
    way or has found a route: asked again within two minutes, the trip has no look of its own
    (the kept answer has not the plan's own routes to compare one with)."""
    token = read(plan, "plan").get("token")
    if token is None or read(token)["state"] == NONE:
        return answered
    return _named(answered, token)


# A look's thread name; config.gunicorn_conf reads it to keep a worker running a look.
LOOK_THREAD = "calmer-later"

# The looks running in this process, each by its stop (`give_way`).
_running: set = set()


def give_way() -> None:
    """A rider's plan has started on this worker: every look running here stops at its next
    router call."""
    for stop in list(_running):
        stop.cancelled = True


# --- The look ------------------------------------------------------------------------------


def offer(
    answered: dict,
    original: FollowUp,
    plan,
    arrived: float | None,
    own_s: float = routing.PLAN_BUDGET_S,
    loop: bool = False,
    typed: bool = False,
    long_trip: bool = False,
    think: bool = False,
    far: bool = False,
) -> dict:
    """`answered`, with `calm_search.later` naming a look started for it, where its calm search
    ran out of time in the plan's budget (`own_s`) or did not run on a trip this long (not a
    `loop`), or on any `far` trip (past `refine.LONG_CALM_SPAN_M`, not a loop), and there is time
    for one; else `answered` as it is. `plan(started=...)` makes the
    plan again (`routing.plan_onward` with the request's points and dials). `typed`: no point is
    the rider's location, so the look may keep KEEP_TYPED_S (`keep_s`), and search up to
    TYPED_BUDGET_S on a `long_trip` (a long ride or long calm plan) or for the connector's
    `think`."""
    search = answered.get("calm_search") or {}
    limited = search.get("limited")
    # A far trip thinks longer while the server is idle (Stephen, 2026-12-22); the look yields.
    far = far and not loop and limited is None
    # At stress 80 or below (`presets.STRESS_TODAYS_TOP`) the answer does not say its search did
    # not run: without the reason, the look would skip its own search too.
    why = original.unsearched.get(answered.get("variant")) if far else limited
    long = why in LONG and not loop
    if not ENABLED or not (limited == "time" or long or far) or routing.cancel_seen():
        return answered
    if _store() is None:
        # Go's asks would reach other workers, which never see this one's memory.
        return answered
    if far and ratelimit.memory_tight():
        # A far trip's extra look only where the container has memory to spare.
        logger.info("a later look for a far trip skipped: memory tight")
        return answered
    if answered.get("variant") not in original.trips:
        return answered
    if answered.get("variant") in original.seeking:
        # Seeking climbs or dirt: the look's search would not run ("seeking").
        return answered
    now = routing.clock()
    until = (arrived if arrived is not None else now) + keep_s(typed)
    min_s = (routing.PLAN_BUDGET_S if long else own_s) + MORE_S
    if until - FINISH_S - now < min_s:
        return answered
    token = secrets.token_urlsafe(16)
    keep(token, {"state": LOOKING}, until)
    # The request's own context (its language, stairs, ice walks), less what is the request's
    # alone: its timing recorder and the pool calls it settles on a cancel.
    context = contextvars.copy_context()
    against = dict(original.trips)
    before = exposure_of(answered)
    most_s = TYPED_BUDGET_S if typed and (long or long_trip or think) else BUDGET_S
    _start(LOOK_THREAD, context.run, _run, token, against, before, plan, until, min_s, long, most_s)
    return _named(answered, token)


def _run(
    token: str,
    against: dict,
    before: tuple[float, int, int],
    plan,
    until: float,
    min_s: float = MIN_BUDGET_S,
    long: bool = False,
    most_s: float = BUDGET_S,
) -> None:
    timing.start(timing.Timings())
    tracked = parallel.track()
    stop = routing._StopWatch(routing._cancel_watch.get())
    routing.watch_cancel(stop)
    _running.add(stop)
    held = None
    done = threading.Event()
    said: dict = {"state": NONE}
    try:
        held = _slot(until, min_s)
        if held is None or stop.cancelled:
            return
        budget_s = min(most_s, until - FINISH_S - routing.clock())
        if budget_s < min_s:
            return
        _start("calmer-later-watch", _watch, stop, done, until)
        look = FollowUp(budget_s, against, long)
        with routing.following_up(look):
            answered = plan(started=routing.clock())
        if (
            not stop.cancelled
            and look.calmer.get(answered.get("variant"))
            and not answered_busier(answered, before)
        ):
            route = _named(answered, None)
            route["calm_search"]["limited"] = None
            said = {"state": FOUND, "route": with_corridors(route, before)}
    except routing.PlanCancelled:
        logger.info("a later look for a calmer route gave way")
    except Exception:  # noqa: BLE001 - a look that fails found nothing
        logger.info("a later look for a calmer route failed", exc_info=True)
    finally:
        done.set()
        _running.discard(stop)
        keep(token, said, until)
        # Its calls still on the router pool end before its slot is given back.
        stop.cancelled = True
        parallel.settle(routing.LONG_ROUTER_TIMEOUT_S)
        parallel.untrack(tracked)
        if held is not None:
            ratelimit.release(held)
        connections.close_all()
        against.clear()
        # A worker the look grew past its limit is retired now (gunicorn only).
        conf = sys.modules.get("config.gunicorn_conf")
        if conf is not None:
            conf.retire_after_look()


def _start(name: str, target, *args) -> None:
    threading.Thread(target=target, args=args, name=name, daemon=True).start()


def _slot(until: float, min_s: float):
    """The look's slot, after OPTIONS_GRACE_S, waited for up to SLOT_WAIT_S, or SLOT_WAIT_S
    past route options still running, while `min_s` still fits; None where none came."""
    latest = until - FINISH_S - min_s
    if routing.clock() + OPTIONS_GRACE_S < latest:
        time.sleep(OPTIONS_GRACE_S)
    gives_up = min(routing.clock() + SLOT_WAIT_S, latest)
    while True:
        held = ratelimit.take_background(ratelimit.CALMER_LATER_IN_FLIGHT, ratelimit.SITE_WIDE)
        if held is not None and _others_routing():
            ratelimit.release(held)
            held = None
        if held is None and _options_running():
            gives_up = min(max(gives_up, routing.clock() + SLOT_WAIT_S), latest)
        if held is not None or routing.clock() + WATCH_STEP_S > gives_up:
            return held
        time.sleep(WATCH_STEP_S)


def _watch(stop, done: threading.Event, until: float) -> None:
    """Stop the look once another plan takes a routing slot or none is left, or its time is
    up."""
    try:
        while not done.wait(WATCH_STEP_S):
            if routing.clock() >= until - FINISH_S or _others_routing():
                stop.cancelled = True
                return
    finally:
        connections.close_all()


def _others_routing() -> bool:
    """Whether a plan holds a routing slot beside the look's own (route options, which it
    waits out, are not one), or none is left, so the next plan would be refused."""
    limit = ratelimit.CALMER_LATER_IN_FLIGHT
    try:
        free = ratelimit.deployment_free(limit)
        options = ratelimit.running(ratelimit.NEIGHBOURS_IN_FLIGHT)
    except Exception:  # noqa: BLE001 - not known: gives way
        return True
    return free == 0 or limit.total - free - options > 1


def _options_running() -> bool:
    """Whether Go's route options are being planned anywhere in the deployment."""
    try:
        return ratelimit.running(ratelimit.NEIGHBOURS_IN_FLIGHT) > 0
    except Exception:  # noqa: BLE001 - not known: not waited for
        return False
