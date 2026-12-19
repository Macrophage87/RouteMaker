"""The calmer-route search's later look (the owner, 2026-12-19: "Keep looking after showing
route").

A plan whose calm search ran out of time (`calm_search.limited` "time") is answered at once, as
before. Where Go asked for it (the `X-Calmer-Later: 1` header on its full plan), the same plan
is then made again on a thread of the same worker, at the lowest priority and with a longer
budget (`BUDGET_S`; the calm search's and the loop's own budgets grow with it,
`routing.search_scale`). Its route is offered only where it is calmer than the one answered by
the search's own ranking (`refine.better`, in the later plan's context) and no busier (the
Traffic-wins guard's exposure: rated busy metres, Avoid junctions and red junctions). Go asks
for it (GET /api/route/calmer/<token>, the token in `calm_search.later`) while the route sheet
shows and no ride has started, and offers it with one button.

**Low priority.** The look takes one of routing's deployment slots only while the pool is idle
enough that the route options could too (`ratelimit.CALMER_LATER_IN_FLIGHT`: `ROOM_FOR_OTHERS`
left free beside it), and one look runs at a time in the whole deployment. It waits up to
`SLOT_WAIT_S` for one (the plan's own slot is given back as its answer goes) and gives up after.
While it runs it looks every `WATCH_STEP_S` and stops at its next router call once the pool has
no free slot left, so a rider's plan is never held back for it for more than about a second.

**Privacy.** Nothing of it outlives two minutes from the plan's arrival (`KEEP_S`; the owner's
rule for a "from my location" start): the look is stopped `FINISH_S` before then whatever it
has made, its points and routes live only in its thread, and what it found is kept (the shared
route cache's memcached, else this worker's memory) only until then. The token is random and
says nothing about the ride.

`ENABLED` (env `CALMER_LATER=0` turns it off) is the one switch.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import secrets
import threading
import time
import zlib

from django.db import connections

from . import ratelimit, refine, route_cache, routing, timing

logger = logging.getLogger(__name__)

ENABLED = os.environ.get("CALMER_LATER", "1") != "0"
# The header Go's full plan sends to ask for a later look.
HEADER = "HTTP_X_CALMER_LATER"
# The later plan's whole budget, at most (our default, unmeasured): a long calm ride's
# (`routing.LONG_CALM_RIDE_BUDGET_S`), and never past what the two minutes leave.
BUDGET_S = 90.0
# Not started with less than this: more than the ordinary plan's own, or it is the same search.
MIN_BUDGET_S = routing.PLAN_BUDGET_S + 10.0
# Everything of a look is gone this long after the plan's arrival (the owner's two minutes),
# and the look stops this long before it.
KEEP_S = 120.0
FINISH_S = 10.0
# How long a look waits for a slot, and how often it looks whether the pool has filled.
SLOT_WAIT_S = 10.0
WATCH_STEP_S = 1.0

LOOKING = "looking"
FOUND = "found"
NONE = "none"


def asked(request) -> bool:
    return ENABLED and request.META.get(HEADER) == "1"


class Original:
    """The plan followed up: keeps its final route on each graph (`routing._plan`)."""

    budget_s = None

    def __init__(self) -> None:
        self.trips: dict = {}

    def final(self, variant, trip, ctx, deadline) -> None:
        self.trips[variant] = trip


class Look:
    """The later plan: whether its final route on each graph is calmer than the original's."""

    def __init__(self, budget_s: float, against: dict) -> None:
        self.budget_s = budget_s
        self.against = against
        self.calmer: dict = {}

    def final(self, variant, trip, ctx, deadline) -> None:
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


# --- What a look found, for two minutes at most --------------------------------------------

_lock = threading.Lock()
_kept: dict[str, tuple[dict, float]] = {}


def _name(token: str) -> str:
    return f"calmer-later:{token}"


def keep(token: str, said: dict, until: float) -> None:
    """Keep `said` for `token` until `until` (the routing clock), never past it."""
    ttl = until - routing.clock()
    if ttl < 1:
        forget(token)
        return
    shared = route_cache._shared()
    if shared is not None:
        try:
            stored = zlib.compress(json.dumps(said, separators=(",", ":")).encode(), 1)
            if len(stored) <= route_cache.MAX_SHARED_BYTES:
                shared.set(_name(token), stored, int(ttl))
            else:
                shared.set(_name(token), zlib.compress(b'{"state":"none"}'), int(ttl))
        except Exception:  # noqa: BLE001 - a look not kept is a look that found nothing
            logger.info("the shared cache could not keep a later look", exc_info=True)
        return
    with _lock:
        _kept[token] = (said, until)
    timer = threading.Timer(ttl, forget, (token,))
    timer.daemon = True
    timer.start()


def forget(token: str) -> None:
    with _lock:
        _kept.pop(token, None)


def read(token: str) -> dict:
    """What the look `token` has found: `state` looking, found (with `route`) or none."""
    shared = route_cache._shared()
    if shared is not None:
        try:
            stored = shared.get(_name(token))
            if isinstance(stored, bytes):
                return json.loads(zlib.decompress(stored))
        except Exception:  # noqa: BLE001 - read as nothing found
            logger.info("the shared cache could not read a later look", exc_info=True)
        return {"state": NONE}
    with _lock:
        found = _kept.get(token)
        if found is None or found[1] <= routing.clock():
            _kept.pop(token, None)
            return {"state": NONE}
        return found[0]


# --- The look ------------------------------------------------------------------------------


def offer(answered: dict, original: Original, plan, arrived: float | None) -> dict:
    """`answered`, with `calm_search.later` naming a look started for it, where its calm search
    ran out of time and there is time for one; else `answered` as it is. `plan(started=...)` makes
    the plan again (`routing.plan_onward` with the request's points and dials)."""
    search = answered.get("calm_search") or {}
    if not ENABLED or search.get("limited") != "time":
        return answered
    if answered.get("variant") not in original.trips:
        return answered
    now = routing.clock()
    until = (arrived if arrived is not None else now) + KEEP_S
    if until - FINISH_S - now - SLOT_WAIT_S < MIN_BUDGET_S:
        return answered
    token = secrets.token_urlsafe(16)
    keep(token, {"state": LOOKING}, until)
    # The request's own context (its language, stairs, ice walks), less what is the request's
    # alone: its timing recorder and the pool calls it settles on a cancel.
    context = contextvars.copy_context()
    _start("calmer-later", context.run, _run, token, dict(original.trips), plan, until)
    return {**answered, "calm_search": {**search, "later": token}}


def _run(token: str, against: dict, plan, until: float) -> None:
    from . import parallel

    timing.start(timing.Timings())
    parallel._submitted.set(None)
    stop = routing._StopWatch(routing._cancel_watch.get())
    routing.watch_cancel(stop)
    held = None
    done = threading.Event()
    said: dict = {"state": NONE}
    try:
        held = _slot(until)
        if held is None:
            return
        budget_s = min(BUDGET_S, until - FINISH_S - routing.clock())
        if budget_s < MIN_BUDGET_S:
            return
        _start("calmer-later-watch", _watch, stop, done, until)
        look = Look(budget_s, against)
        with routing.following_up(look):
            answered = plan(started=routing.clock())
        if not stop.cancelled and look.calmer.get(answered.get("variant")):
            said = {"state": FOUND, "route": answered}
    except routing.PlanCancelled:
        logger.info("a later look for a calmer route gave way")
    except Exception:  # noqa: BLE001 - a look that fails found nothing
        logger.info("a later look for a calmer route failed", exc_info=True)
    finally:
        done.set()
        keep(token, said, until)
        if held is not None:
            ratelimit.release(held)
        connections.close_all()
        against.clear()


def _start(name: str, target, *args) -> None:
    threading.Thread(target=target, args=args, name=name, daemon=True).start()


def _slot(until: float):
    """The look's slot, waited for up to SLOT_WAIT_S; None where none came."""
    gives_up = min(routing.clock() + SLOT_WAIT_S, until - FINISH_S - MIN_BUDGET_S)
    while True:
        held = ratelimit.take_background(ratelimit.CALMER_LATER_IN_FLIGHT, ratelimit.SITE_WIDE)
        if held is not None or routing.clock() + WATCH_STEP_S > gives_up:
            return held
        time.sleep(WATCH_STEP_S)


def _watch(stop, done: threading.Event, until: float) -> None:
    """Stop the look once the routing pool has no free slot, or its time is up."""
    try:
        while not done.wait(WATCH_STEP_S):
            if routing.clock() >= until - FINISH_S or _pool_full():
                stop.cancelled = True
                return
    finally:
        connections.close_all()


def _pool_full() -> bool:
    try:
        return ratelimit.deployment_free(ratelimit.CALMER_LATER_IN_FLIGHT) < 1
    except Exception:  # noqa: BLE001 - not known: gives way
        return True
