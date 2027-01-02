"""A short-term cache of route answers (v0.7.0, "Faster routing" step 5).

Re-opening a plan, Undo, the Home chip and Go's early start (step 4) ask for the same
route again within minutes; each used to be a whole plan. An answer is kept here for
`TTL_S` (2 minutes) and given again for an identical request, so those are instant. Two
minutes, not longer, because a re-route in a ride and a "from my location" plan start at the
rider's live position, which is kept no longer than that (the owner, 2026-10-22 and
2026-10-29).

**The key** is everything the answer is made from:

- the whole request as validated (`RouteIn`: the points, the ride type and every dial,
  the closures routed through, the via points), less `quick`, which only says how much
  of the plan to wait for (a full answer kept answers a quick request too); the points
  are rounded to 1e-5 degrees (about 1 m; `POINT_PLACES`);
- whether it was planned as a long ride, or a long calm plan;
- the ride time: the setting asked for, or the one of the moment where none was (so a
  plan made just before the evening rush is not given once the rush starts), and the
  instant the router is asked about (`routing.planning_time`), and whether the closures
  are matched at now or at the start of the setting's next window (`workzones.ride_moment`);
- the live segment table and its edit generation (`stress_tiles.live_state`): a
  promotion, or any road-panel edit or undo (`stress_edits.bump_generation`), is a new
  key, so no answer from before it is given again;
- the closures (`core.workzones.snapshot`): every zone with its kind and window, each
  feed's status and read time, and the notices, so a refresh that changes any of them
  is a new key; and an answer is not kept past the next moment a zone starts or ends
  (`valid_until`), nor past the next local midnight (the closures' "today" words);
- the approved Avoid junctions, junction ratings and Mass Ride hazards, which the plan
  reads at request time.

**Not kept:** Bikeshare and the transit ride types (live availability and departures);
an answer from another graph than the ride's own (a weekend or off-road router that was
down: it is answered again once that router is back); and an answer the budget cut short
(a router call that failed for want of time or an answer, `timing.Timings.failures`, or
a search that stopped for time, a trail seek whose table read was cut short, a red-crossing
pass that could not finish), so a retry can do better; nor a plan the rider cancelled
(`core.plan_cancel`), which is answered 409 and may have been cut short by the cancel.

**Where it is kept.** Where `settings.CACHES` has a `routes` cache
(`ROUTE_CACHE_LOCATION`, a memcached the api's workers share; audit S14, the owner's
sign-off of 2026-10-27 for a ~16 MB memcached on beta), every worker reads and keeps
answers there, so a repeat finds the answer whichever worker takes it. The answer is kept
as compressed JSON, never pickle (anything on the compose network can write to memcached);
one whose stored form is past memcached's 1 MB item limit is not kept there (it is planned
again when asked), and a cache that is down, full or slow is passed over in silence: the
plan is made as if nothing were kept. Its keys also carry the running code's fingerprint,
so an answer made by the release before a deploy is never given by the one after it.
memcached runs with no disk and logs nothing, so nothing in it is a location in a log or
on disk. The router's own answers share it (`core.router_memo`).

Without one (the tests, a stack with no memcached), one cache per process as before
(gunicorn's workers do not share it), at most `MAX_ENTRIES` answers, least recently
used first out. Nothing in it is a location in a log or on disk; it lives only in the
worker's memory, like the request it answers.
"""

from __future__ import annotations

import contextvars
import functools
import hashlib
import json
import logging
import threading
import time
import zlib
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)

TTL_S = 2 * 60
MAX_ENTRIES = 128
# Points are compared at this many decimal places of a degree: 1e-5 is about 1.1 m of
# latitude and 0.9 m of longitude here. It was 1e-4 (the plan's "same points rounded to
# ~10 m"), but the plan reads the exact points: a stop snaps within `routing.STOP_RADIUS_M`
# (15 m) and a point on a dirt trail opens it within `trail_touch.TOUCH_M` (15 m), so a
# marker dragged a few metres onto a trail, or across a divided road, rounded to the same
# 10 m cell and was answered with the route from before for the keep's life (hunt P5: the
# owner's "if you enter it or mark a waypoint in it, it will continue to route through"
# silently ignored). A repeat of one request sends the same points, so it still hits.
POINT_PLACES = 5

FULL = "full"
QUICK = "quick"

# The shared cache's alias in `settings.CACHES` (config.settings.caches_for).
SHARED = "routes"
# memcached's largest item is 1 MB (its `-I` default); a stored answer past this, which
# leaves room for the key and the item's header, is not sent at all.
MAX_SHARED_BYTES = 1024 * 1024 - 4096


@dataclass
class _Entry:
    body: dict
    expires: float


_lock = threading.Lock()
_entries: OrderedDict[tuple[str, str], _Entry] = OrderedDict()


def ttl_s() -> float:
    """How long an answer is kept: `settings.ROUTE_CACHE_TTL_S`, `TTL_S` unless set, and never
    past `TTL_S`; 0 turns the cache off (the test suite, whose tests change the segment table
    under a plan directly, without the edit generation an edit bumps)."""
    from django.conf import settings

    try:
        return min(float(TTL_S), max(0.0, float(getattr(settings, "ROUTE_CACHE_TTL_S", TTL_S))))
    except (TypeError, ValueError):
        return float(TTL_S)


def _drop_expired(now: float) -> None:
    """Forget every answer past its life (called with `_lock` held), so none waits in a worker's
    memory for a read or a push to find it."""
    for slot in [slot for slot, entry in _entries.items() if entry.expires <= now]:
        del _entries[slot]


def _later(delay: float, run: Callable[[], None]) -> None:
    timer = threading.Timer(delay, run)
    timer.daemon = True
    timer.start()


# A sweep is due: one at a time, so a busy worker starts no pile of timers.
_sweep_due = False


def _sweep() -> None:
    """Forget what has expired even when no read or push comes, so a quiet worker keeps no
    route, and its start, past its 2 minutes (as core.weather and core.ride_presence sweep)."""
    global _sweep_due
    with _lock:
        _sweep_due = False
        now = _clock()
        _drop_expired(now)
        if _entries:
            _schedule(max(0.0, min(e.expires for e in _entries.values()) - now))


def _schedule(delay: float) -> None:
    """A sweep in `delay` seconds, unless one is due (called with `_lock` held)."""
    global _sweep_due
    if not _sweep_due:
        _sweep_due = True
        _later(delay, _sweep)


def clear() -> None:
    """Forget every answer (the tests; an operator's shell): the shared cache's too."""
    with _lock:
        _entries.clear()
    shared = _shared()
    if shared is not None:
        try:
            shared.clear()
        except Exception:  # noqa: BLE001 - a cache that is down holds nothing to clear
            logger.info("the shared route cache could not be cleared", exc_info=True)


def size() -> int:
    """The answers this process keeps itself (none where the cache is shared)."""
    with _lock:
        return len(_entries)


def _shared():
    """The shared cache (`SHARED` in `settings.CACHES`), or None where there is none."""
    from django.conf import settings
    from django.core.exceptions import ImproperlyConfigured

    try:
        if SHARED not in settings.CACHES:
            return None
    except ImproperlyConfigured:  # a module that never loads Django (the tests' teardown)
        return None
    from django.core.cache import caches

    try:
        return caches[SHARED]
    except Exception:  # noqa: BLE001 - an image without pymemcache: each worker keeps its own
        if not _unusable:
            _unusable.append(True)
            logger.warning(
                "the shared route cache cannot be used; each worker keeps its own", exc_info=True
            )
        return None


# Set once the shared cache could not be made, so that is logged once a process.
_unusable: list[bool] = []


_code_memo: list[str] = []


def _code() -> str:
    """A fingerprint of the running code (`core` and `routemaker`), made once a process:
    the shared cache outlives a deploy, and an answer is the code's as much as the
    request's."""
    if not _code_memo:
        digest = hashlib.sha256()
        root = Path(__file__).resolve().parent.parent
        for package in ("core", "routemaker"):
            for path in sorted((root / package).rglob("*.py")):
                digest.update(str(path.relative_to(root)).encode())
                digest.update(path.read_bytes())
        _code_memo.append(digest.hexdigest()[:16])
    return _code_memo[0]


def _shared_name(key: str, kind: str) -> str:
    return f"{_code()}:{key}:{kind}"


def _shared_get(shared, key: str, kinds: tuple[str, ...]) -> dict | None:
    try:
        found = shared.get_many([_shared_name(key, kind) for kind in kinds])
        for kind in kinds:
            stored = found.get(_shared_name(key, kind))
            if isinstance(stored, bytes):
                return json.loads(zlib.decompress(stored))
    except Exception:  # noqa: BLE001 - a cache that fails is passed over: the plan is made
        logger.info("the shared route cache could not be read", exc_info=True)
    return None


def _shared_put(shared, key: str, kind: str, body: dict, ttl: float) -> None:
    # memcached keeps whole seconds; never past the answer's life.
    timeout = int(ttl)
    try:
        if kind == FULL:
            # The full plan supersedes its first route.
            shared.delete(_shared_name(key, QUICK))
        if timeout < 1:
            return
        stored = zlib.compress(json.dumps(body, separators=(",", ":")).encode(), 1)
        if len(stored) > MAX_SHARED_BYTES:
            logger.info(
                "an answer of %d bytes is too large for the shared route cache", len(stored)
            )
            return
        shared.set(_shared_name(key, kind), stored, timeout)
    except Exception:  # noqa: BLE001 - an answer not kept is planned again when asked
        logger.info("the shared route cache could not keep an answer", exc_info=True)


def _clock() -> float:
    return time.monotonic()


def get(key: str, quick: bool = False) -> dict | None:
    """The answer kept for `key`: the full plan's, or for a quick request the first
    route's where no full plan is kept. None where neither is, or it has expired."""
    kinds = (FULL, QUICK) if quick else (FULL,)
    shared = _shared()
    if shared is not None:
        return _shared_get(shared, key, kinds)
    now = _clock()
    with _lock:
        _drop_expired(now)
        for kind in kinds:
            entry = _entries.get((key, kind))
            if entry is None:
                continue
            if entry.expires <= now:
                del _entries[(key, kind)]
                continue
            _entries.move_to_end((key, kind))
            return entry.body
    return None


def put(key: str, body: dict, valid_s: float = TTL_S) -> None:
    """Keep `body` for `key`, for `valid_s` seconds at most (never past `TTL_S`)."""
    kind = QUICK if body.get("provisional") else FULL
    ttl = max(0.0, min(float(valid_s), ttl_s()))
    if ttl <= 0:
        return
    shared = _shared()
    if shared is not None:
        _shared_put(shared, key, kind, body, ttl)
        return
    with _lock:
        now = _clock()
        _drop_expired(now)
        _entries[(key, kind)] = _Entry(body, now + ttl)
        _schedule(ttl)
        _entries.move_to_end((key, kind))
        if kind == FULL:
            # The full plan supersedes its first route.
            _entries.pop((key, QUICK), None)
        while len(_entries) > MAX_ENTRIES:
            _entries.popitem(last=False)


# --- The key -------------------------------------------------------------------------


def _rounded(points: list) -> list:
    return [
        [round(float(lon), POINT_PLACES), round(float(lat), POINT_PLACES)] for lon, lat in points
    ]


def request_part(fields: dict) -> dict:
    """The request's own part of the key: every field but `quick`, points rounded."""
    part = {k: v for k, v in fields.items() if k != "quick"}
    part["points"] = _rounded(part.get("points") or [])
    return part


def _edits_part() -> list:
    """The live table, its optional columns and its edit generation."""
    from . import stress_tiles

    oid, columns, generation = stress_tiles.live_state()
    return [oid, sorted(columns), generation]


_closures_memo: tuple[object, str, tuple, tuple] | None = None


def _daily_edges(zones, now: datetime) -> list[datetime]:
    """The moments today (by the closure's own place's clock) at which a closure with daily hours
    (`Zone.daily`) opens or closes, inside its own window. Hunt 2, T8: only a zone's start and
    end were moments, so a plan at 8:58 kept through a daily 9:00-15:00 closure from 9:00 until
    its time to live ran out. Today's alone: a key is kept no later than midnight
    (`key_for`)."""
    from routemaker import zones as time_zones

    edges = []
    for zone in zones:
        clock = time_zones.zone_of(zone.line)
        local = now.astimezone(clock)
        day = datetime(local.year, local.month, local.day, tzinfo=clock)
        for hour, minute in (zone.daily[:2], zone.daily[2:]):
            edge = (day + timedelta(hours=hour, minutes=minute)).astimezone(UTC)
            if zone.start is not None and edge < zone.start:
                continue
            if zone.end is not None and edge >= zone.end:
                continue
            edges.append(edge)
    return edges


def _closures_part(now: datetime) -> tuple[str, datetime | None]:
    """A digest of the closures the planner reads, and the next moment after `now` at
    which one of them starts or ends, or a daily one opens or closes (None: none does)."""
    global _closures_memo
    from routemaker import deer_closures

    from . import workzones

    found = workzones.snapshot()
    memo = _closures_memo
    if memo is not None and memo[0] is found:
        digest, moments, daily = memo[1], memo[2], memo[3]
    else:
        rows = sorted(
            json.dumps(zone.to_json(), sort_keys=True, default=str) for zone in found.zones
        )
        made = {
            "zones": rows,
            "status": sorted(found.status.items()),
            "read_at": sorted((k, str(v)) for k, v in found.read_at.items()),
            "notices": [repr(notice) for notice in found.notices],
        }
        digest = hashlib.sha256(json.dumps(made, sort_keys=True).encode()).hexdigest()
        moments = tuple(
            sorted(
                {
                    moment
                    for zone in found.zones
                    for moment in (zone.start, zone.end)
                    if isinstance(moment, datetime)
                }
                # A deer-management notice comes in an hour before its window (v0.12.3).
                | deer_closures.moments(found.notices)
            )
        )
        daily = tuple(zone for zone in found.zones if zone.daily is not None)
        _closures_memo = (found, digest, moments, daily)
    upcoming = min(
        (m for m in (*moments, *_daily_edges(daily, now)) if m > now),
        default=None,
    )
    return digest, upcoming


# The approvals one request has read (`approval`), by name: the key and the plan it misses
# read the same ones, once. None outside `reads_approvals_once`.
_approvals_read: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "approvals_read", default=None
)


def reads_approvals_once(fn):
    """`fn` (one route request) with each approval read at most once in it (`approval`)."""

    @functools.wraps(fn)
    def run(*args, **kwargs):
        token = _approvals_read.set({})
        try:
            return fn(*args, **kwargs)
        finally:
            _approvals_read.reset(token)

    return run


def approval(name: str, read: Callable[[], object]):
    """`read()`, the approval `name`, as this request first read it (`reads_approvals_once`);
    read afresh outside one."""
    memo = _approvals_read.get()
    if memo is None:
        return read()
    if name not in memo:
        memo[name] = read()
    return memo[name]


def avoid_list() -> tuple:
    """The approved Avoid junctions (`avoid_junctions.approved`)."""
    from . import avoid_junctions

    return approval("avoid", avoid_junctions.approved)


def junction_ratings() -> tuple:
    """The approved rider ratings of junctions (`junction_suggestions.approved_ratings`)."""
    from .junction_suggestions import approved_ratings

    return approval("ratings", approved_ratings)


def mass_ride_hazards() -> dict:
    """A Mass Ride's approved hazards (`mass_hazards.approved`)."""
    from . import mass_hazards

    return approval("hazards", mass_hazards.approved)


def beacons() -> tuple:
    """The active flashing beacons (`flashing_signals.active`)."""
    from . import flashing_signals

    return approval("beacons", flashing_signals.active)


def rater_version() -> str:
    """The raters' junction ratings' version (`junction_raters.digest`): a reload changes
    every plan that crosses a rated junction."""
    from . import junction_raters

    return approval("raters", junction_raters.digest)


def winter_stamp(ice: bool = True) -> str:
    """The riders' snow and ice reports' state (`winter_reports.stamp`), read once a request:
    all of them for a plan for ice, which prices every report of two winters; only the fresh
    ones otherwise, which are all such a plan reads (`routing.winter_level_on`)."""
    from . import winter_reports

    if ice:
        return approval("winter", winter_reports.stamp)
    return approval("winter-fresh", lambda: winter_reports.stamp(fresh_only=True))


def plowed():
    """DC's streets its plows have finished (`core.plowed_streets.current`), read once a
    request, so a plan and its cache key read the same."""
    from . import plowed_streets

    return approval("plowed", plowed_streets.current)


def plowed_stamp(ice: bool) -> str:
    """`plowed()`'s digest on a plan for ice ("" with none, and on any other plan)."""
    found = plowed() if ice else None
    return getattr(found, "stamp", "") or ""


def _approved_part(preset: str) -> list:
    """The approvals the plan reads at request time, read as the plan reads them."""
    hazards = []
    if preset == "mass-ride":
        for way, hazard in sorted(mass_ride_hazards().items()):
            fields = {k: str(v) for k, v in vars(hazard).items() if not k.startswith("_")}
            hazards.append([way, sorted(fields.items())])
    return [
        [repr(item) for item in avoid_list()],
        [repr(item) for item in junction_ratings()],
        hazards,
        [repr(item) for item in beacons()],
        rater_version(),
    ]


@dataclass(frozen=True)
class Key:
    key: str
    # Seconds the answer may be kept: TTL_S, or less where a closure starts or ends,
    # or the day turns, before then.
    valid_s: float


def key_for(
    fields: dict, when: str, planning_at: str, long_plan: str, now: datetime | None = None
) -> Key | None:
    """The key for a request (`fields`: the validated request), planned with the ride
    time `when` (the setting used) and `planning_at` (the router's instant), as
    `long_plan` ("", "long_ride", "long_calm" or "long_calm_ride"). None where the state it
    depends on cannot be read: that request is planned, and not kept."""
    from routemaker import ridetime
    from routemaker import zones as time_zones

    if ttl_s() <= 0:
        return None
    now = now or datetime.now(UTC)
    try:
        closures, next_change = _closures_part(now)
        made = {
            "request": request_part(fields),
            "when": when,
            "planning_at": planning_at,
            # The moment closures are matched at (`workzones.ride_moment`): now while the dial
            # is on the setting of the moment, else the start of its next window (Weekend: the
            # soonest of its instants). A dial set to "weekday peak" is now at 8:55 and today's
            # 16:00 at 10:05, with the same `when`; that start moves only as now enters it.
            "ride_now": ridetime.when_at(now) == when,
            "long": long_plan,
            "edits": _edits_part(),
            "closures": closures,
            "approved": _approved_part(str(fields.get("preset"))),
            # Every bike plan reads the riders' fresh snow and ice reports (`winter_reports` in the
            # answer), and a plan for ice prices all of them: a new or cleared one is another
            # answer.
            "winter": winter_stamp(ice=bool(fields.get("ice"))),
            # A plan for ice reads DC's plowed streets (`routemaker.plowed`): a route finished
            # or a block seen clear is another answer.
            "plowed": plowed_stamp(bool(fields.get("ice"))),
        }
        digest = hashlib.sha256(json.dumps(made, sort_keys=True, default=str).encode()).hexdigest()
    except Exception:  # noqa: BLE001 - a plan is never refused for want of its key
        logger.warning("the route cache key could not be made", exc_info=True)
        return None
    valid_s = ttl_s()
    if next_change is not None:
        valid_s = min(valid_s, (next_change - now).total_seconds())
    for clock in time_zones.in_hand():
        local = now.astimezone(clock)
        midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        valid_s = min(valid_s, (midnight - local).total_seconds())
    return Key(digest, valid_s)


# The trail seek's and the red-crossing pass's `limited` that say the answer was cut short
# (not "nothing to do": a seek with no corridor, a way round that was busier, no way round).
# Not the red pass's "time_orange" (the plan's deadline after every red was asked round, only
# orange crossings left, which no pass asked before) nor its "asks" (its asks or its own time,
# `refine.red_reserve_s`, spent): a long plan is not unkept, and planned again, for them alone.
SEEK_CUT_SHORT = frozenset({"time", "table", "error", "unread"})
RED_CUT_SHORT = frozenset({"time", "unread", "error"})


def keepable(body: dict, own_variant: str, failures: int) -> bool:
    """Whether an answer may be kept: planned on the ride's own graph, and not cut short
    by the budget (a failed or skipped router call, or a search or pass that stopped for
    time)."""
    if failures:
        return False
    if body.get("variant") != own_variant:
        return False
    # The plan's time ran out before its route was read (`unread_m`, residual review
    # 2026-12-10, R2): answered as `provisional`, never kept.
    if (body.get("unread_m") or 0) > 0:
        return False
    calm_search = body.get("calm_search") or {}
    if calm_search.get("limited") == "time":
        return False
    # The trail seek cut short (hunt S5): its table read past its own statement timeout
    # (`time`, most likely on a cold database just after a deploy), the table not read
    # (`table`), the corridor search failing (`error`), or the whole route not read
    # (`unread`). No router call failed, so `failures` is 0, but the trail corridor was not
    # offered: kept, every repeat got the answer without it until local midnight.
    if (calm_search.get("seek") or {}).get("limited") in SEEK_CUT_SHORT:
        return False
    # The red-crossing pass cut short the same way: a red junction it may have gone round.
    if (body.get("red_crossings") or {}).get("limited") in RED_CUT_SHORT:
        return False
    # A loop whose ways back ran out of time (hunt 2, P2-3): the router's own route, often
    # the way out ridden back, answered without the way back being found. `make_loop`
    # counts it as a skipped check too; this holds where that count is not read.
    if (body.get("loop") or {}).get("fallback") == "time":
        return False
    # The dirt seek skipped because the live table had not its index yet (`no_index`, just
    # after a rebuild: `routing.dirt_seek`): the seek was not made, and the index follows the
    # table, so the answer without it is not kept (review of #1628).
    if (body.get("dirt_seek") or {}).get("limited") == "no_index":
        return False
    for field in ("hills_seek", "hills_avoid", "hills_tolerate"):
        if (body.get(field) or {}).get("limited") == "timed_out":
            return False
    # The passes that give up on the clock without a router call to fail: the router's
    # alternatives, the dodge pass, the hill seek and the way round an Avoid junction.
    stopped = (
        (calm_search.get("alternates") or {}).get("limited"),
        (body.get("dodges") or {}).get("limited"),
        ((body.get("hills_seek") or {}).get("climb_seek") or {}).get("limited"),
        # The dirt seek's table read or router calls (`core.dirtseek`).
        (body.get("dirt_seek") or {}).get("limited"),
        (body.get("avoid_search") or {}).get("alternate"),
        # Easy MTB trails' rounds off the harder trails (`core.easy_mtb`).
        (body.get("easy_mtb") or {}).get("limited"),
        # Group Ride's and Fast's winding-trail round (`core.winding_round`, hunt 4 P4-1).
        (body.get("winding") or {}).get("limited"),
        # The fit round (`core.fit_round`, route-fitness review 2026-12-10).
        (body.get("fit_round") or {}).get("limited"),
        # The round off sharp bends, where the rider weighs them (`core.bend_round`).
        (body.get("bends") or {}).get("limited"),
        # The steep round and Novice's round past an unwalkable stretch (residual review).
        (body.get("steep_round") or {}).get("limited"),
        (body.get("novice_round") or {}).get("limited"),
        # Fast's more direct candidates, skipped or cut short by the clock
        # (`routing._fast_direct`).
        (body.get("fast_direct") or {}).get("limited"),
        # Cargo's and Tandem's round off impassable barriers (`core.barriers`).
        (body.get("barrier_round") or {}).get("limited"),
    )
    return "time" not in stopped
