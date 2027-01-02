"""Router answers kept between plans (routing speed 2026-12-13, item 2).

A plan's `/route` answers (the first route, the direct probe, the search's asks) and its
`/locate` answers (`refine.locator`) depend on nothing but the request and the graph the
router serves: no slider position, rider or clock changes them. Go's quick route and then its
full plan, a slider nudge, Undo and a repeat plan ask many of the same questions again, and
each used to be asked of the router anew. They are kept here, for the answer cache's life
(`route_cache.ttl_s`, 2 minutes; 0, as in the test suite, keeps nothing), or `TYPED_TTL_S`, 30
minutes, for a plan whose points are all picked places (`keeping`). The 2 minutes are for live
locations, which a planned route is not (the owner, 2027-01-01); a plan that does not say is
taken as one.

**The key** is the graph's build as the settings table names it (`ValhallaUpstream`: the
build id and the time the row was written, read once when the plan starts, `begin_plan`),
the running code's fingerprint (a memcached outlives a deploy), the router's URL, the
endpoint and the whole request as sent (canonical JSON: the points, the costing and its
dials, the closures it routes round, the ride time), as one SHA-256. A swap writes the row,
so nothing from before it is read after it. A graph with no promoted build in the table (a
development stack) keeps nothing, since nothing would tell its builds apart. A promotion
writes the row before the host restarts the router, whose `/status` names the new file all
the while, so answers asked in between are the old graph's under the new key: a graph whose
row is younger than `SETTLE_S` keeps nothing.

**What is kept**: answers only, never a refusal, a timeout or a failure. A kept answer is
given as a fresh copy (each reader may change its own), so a repeat reads exactly what the
router said: it came as JSON and is kept as JSON. The calls keep their own clock: a call with
no time left, or of a cancelled plan, fails as before, whether or not its answer is kept. A
kept `/route` answer keeps the time the router took for it, and a plan that reads it counts
that time as spent (`replayed_s`): the first route's time sizes later rounds
(`routing._sidewalks_router`), and a repeat answered in no time would leave them only the
smallest round.

**Where**: in the memcached the api's workers share (`route_cache.SHARED`), where there is
one, so a revised plan finds them whichever worker takes it; the worker then keeps no copy of
its own. Without one, in the worker's own memory, at most `settings.ROUTER_MEMO_BYTES` (8 MB
unless set), least recently used first out. Either way as compressed JSON, never pickle
(anything on the compose network can write to memcached), and a picked
plan's for 30 minutes from the router's answer, any other's until 2 minutes after its request
came: a read never makes it longer, and a worker's own are swept when it ends.
A memcached that is down, full or slow is a miss and the router is asked. Nothing is written
to disk or a log.
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import logging
import threading
import time
import zlib
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from functools import partial

logger = logging.getLogger(__name__)

DEFAULT_BYTES = 8 * 1024 * 1024
# What is kept: the endpoints whose answers are the request's and the graph's alone.
ENDPOINTS = frozenset({"route", "locate"})
# How long after its row is written a graph keeps nothing: the router may still serve the map
# before. Beta's restart comes up to about 7 minutes after the swap, in a pass of at most 15
# (scripts/beta/restart-routers.sh).
SETTLE_S = 25 * 60
# How long the answers of a plan of picked places are kept (our default, unmeasured).
TYPED_TTL_S = 30 * 60
# A plan asks the shared cache up to a few hundred times, so one that answers, but slowly, is
# left alone for SHARED_REST_S after SHARED_SLOW_RUN calls in a row over SHARED_SLOW_S. (One
# that fails is left alone by its client.) Our defaults.
SHARED_SLOW_S = 0.05
SHARED_SLOW_RUN = 3
SHARED_REST_S = 30.0

_lock = threading.Lock()
# This process's own answers, where no cache is shared: key -> (expires at (monotonic), what
# `_pack` made).
_entries: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
_bytes = 0
_sweep_at: float | None = None
# This process's client of the shared cache, with the `settings.CACHES` it was made from.
_client: tuple[object, object] | None = None
_slow_run = 0
_rest_until = 0.0

# The builds served when the plan running in this context began: variant -> stamp; None
# outside a plan or where nothing is kept.
_stamps: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar(
    "router_memo_stamps", default=None
)
# The router time the plan running in this context was spared by kept answers (`replayed_s`):
# one list per plan, shared with its pool calls (`core.parallel` copies the context). A plan
# run beside others (`_plan_twice`'s weekend plan, `_fast_ahead`) takes its own list when it
# starts timing its first route (`begin_window`), so its siblings' hits are not its own.
_replayed: contextvars.ContextVar[list[float] | None] = contextvars.ContextVar(
    "router_memo_replayed", default=None
)

# Whether the plan running in this context, its pool calls' too, has only picked places
# (`keeping`).
_typed: contextvars.ContextVar[bool] = contextvars.ContextVar("router_memo_typed", default=False)
# When the request the plan running in this context answers came (`_clock`): a live location's
# two minutes count from there, through a long plan and its later look, not from each answer.
_arrived: contextvars.ContextVar[float | None] = contextvars.ContextVar(
    "router_memo_arrived", default=None
)


def _clock() -> float:
    return time.monotonic()


def ttl_s() -> float:
    from . import route_cache

    return route_cache.ttl_s()


@contextmanager
def keeping(typed: bool, arrived: float | None = None) -> Iterator[None]:
    """Plans made in here, and the later looks they start, keep their answers TYPED_TTL_S where
    `typed`: every point a picked place, none the rider's location. Any other's go `ttl_s` after
    the request `arrived` (now, where not given)."""
    token = _typed.set(typed)
    arrived_token = _arrived.set(_clock() if arrived is None else arrived)
    try:
        yield
    finally:
        _arrived.reset(arrived_token)
        _typed.reset(token)


def max_bytes() -> int:
    from django.conf import settings

    try:
        return max(0, int(getattr(settings, "ROUTER_MEMO_BYTES", DEFAULT_BYTES)))
    except (TypeError, ValueError):
        return DEFAULT_BYTES


def _read_stamps() -> dict[str, str]:
    from django.utils import timezone

    from core.models import ValhallaUpstream

    settled = timezone.now() - timedelta(seconds=SETTLE_S)
    return {
        variant: f"{build_id}@{updated_at.isoformat()}"
        for variant, build_id, updated_at in ValhallaUpstream.objects.exclude(
            build_id=""
        ).values_list("variant", "build_id", "updated_at")
        if updated_at <= settled
    }


def begin_plan(started: float | None = None) -> tuple[contextvars.Token, contextvars.Token]:
    """Read the builds served, for the plan running in this context (on its own thread: the
    pool's never read the database). Nothing is kept where the cache is off or the table
    cannot be read. `started`: when its request came, unless `keeping` has said.

    Returns the tokens `end_plan` takes: the plan ends its keeping there (in a `finally`), so
    a later router call on the same worker thread outside a plan (a gunicorn sync worker
    serves every request on one thread) keeps nothing and never reads an answer kept under
    builds read before a map swap."""
    arrived = _arrived.get()
    if arrived is None:
        arrived = _clock() if started is None else started
    arrived_token = _arrived.set(arrived)
    if ttl_s() <= 0 or max_bytes() <= 0:
        return _stamps.set(None), arrived_token
    try:
        stamps = _read_stamps()
    except Exception:  # noqa: BLE001 - a plan is made all the same, keeping nothing
        logger.warning("the served builds could not be read; router answers are not kept")
        stamps = None
    _replayed.set([0.0])
    return _stamps.set(stamps), arrived_token


def keep_nothing() -> None:
    """Nothing asked from here on in this context is kept, nor answered from what is."""
    _stamps.set(None)


def end_plan(tokens: tuple[contextvars.Token, contextvars.Token]) -> None:
    """Put back what `begin_plan` replaced: outside a plan, nothing is kept."""
    token, arrived_token = tokens
    try:
        _stamps.reset(token)
        _arrived.reset(arrived_token)
    except ValueError:  # a token of another context: leave this one keeping nothing
        _stamps.set(None)
        _arrived.set(None)


def key(variant: str, url: str, endpoint: str, payload: dict) -> str | None:
    """The key of a call, or None where its answer is not kept (outside a plan, the cache
    off, a graph with no promoted build, an endpoint not kept)."""
    if endpoint not in ENDPOINTS:
        return None
    stamps = _stamps.get()
    if not stamps:
        return None
    stamp = stamps.get(variant)
    if not stamp:
        return None
    try:
        body = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        return None
    from . import route_cache

    parts = (route_cache._code(), variant, stamp, url, endpoint, body)
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def begin_window() -> None:
    """Count kept answers afresh from here, for this context and the pool calls it submits
    after: a sibling plan copied from the same context keeps adding to the old list, not to
    this one."""
    _replayed.set([0.0])


def replayed_s() -> float:
    """The router seconds the kept answers this plan has read took when first asked: read
    before and after a call to count a kept answer's time as the call's own."""
    replayed = _replayed.get()
    return replayed[0] if replayed else 0.0


def _replay(took_s: float) -> None:
    replayed = _replayed.get()
    if replayed is not None:
        with _lock:
            replayed[0] += took_s


def _pack(answer, took_s: float) -> bytes:
    body = json.dumps([max(0.0, took_s), answer], separators=(",", ":"))
    return zlib.compress(body.encode(), 1)


def get(name: str | None):
    """The answer kept under `name`, or None (`get_many`)."""
    return get_many([name])[0]


def put(name: str | None, answer, took_s: float = 0.0) -> None:
    """Keep `answer` under `name` (`put_many`)."""
    put_many({name: answer}, took_s)


def get_many(names: list[str | None]) -> list:
    """For each of `names`, the answer kept under it (a fresh copy), or None. A hit counts the
    time the router took for it in this plan's `replayed_s`."""
    asked = list({name for name in names if name is not None})
    if not asked:
        return [None] * len(names)
    client = _shared()
    if client is not None:
        found = _ask(lambda: client.get_many([_shared_name(name) for name in asked])) or {}
        blobs = {name: found.get(_shared_name(name)) for name in asked}
    else:
        blobs = _own_get(asked)
    out = []
    for name in names:
        answer = None
        if name is not None and isinstance(blobs[name], bytes):
            try:
                took_s, answer = json.loads(zlib.decompress(blobs[name]))
                _replay(float(took_s))
            except (TypeError, ValueError, zlib.error):  # not what `_pack` made: a miss
                answer = None
        out.append(answer)
    return out


def put_many(answers: dict[str | None, object], took_s: float = 0.0) -> None:
    """Keep each of `answers` under its name for the plan's life (`keeping`), within its size, with
    `took_s`, the router's time for it, counted again by each plan that reads it
    (`replayed_s`)."""
    ttl = ttl_s()
    if ttl <= 0 or max_bytes() <= 0:
        return
    try:
        blobs = {name: _pack(answer, took_s) for name, answer in answers.items() if name}
    except (TypeError, ValueError):  # an answer that cannot be kept is not kept
        return
    arrived = _arrived.get()
    if _typed.get():
        ttl = TYPED_TTL_S
    elif arrived is not None:
        ttl = min(ttl, arrived + ttl - _clock())
        if ttl <= 0:
            return
    client = _shared()
    if client is None:
        _own_put(blobs, ttl)
        return
    from . import route_cache

    # memcached keeps whole seconds, never past the answer's life.
    timeout = int(ttl)
    stored = {
        _shared_name(name): blob
        for name, blob in blobs.items()
        if len(blob) <= route_cache.MAX_SHARED_BYTES
    }
    if stored and timeout >= 1:
        _ask(lambda: client.set_many(stored, timeout))


# --- The cache the api's workers share ------------------------------------------------------


def _shared_name(name: str) -> str:
    return f"router:{name}"


def _shared():
    """This process's client of the cache the api's workers share, or None where there is none.
    One client for the plan's thread and the pool's (its connections are pooled, and kept from
    one request to the next): `caches` makes one, and a connection, for each context."""
    global _client
    from django.conf import settings
    from django.core.cache import caches

    from . import route_cache

    made_from = settings.CACHES
    if _client is not None and _client[0] is made_from:
        return _client[1]
    if route_cache._shared() is None:
        return None
    with _lock:
        if _client is None or _client[0] is not made_from:
            _client = (made_from, caches.create_connection(route_cache.SHARED))
        return _client[1]


def _ask(call: Callable[[], object]):
    """`call()` on the shared cache, or None: it failed, or the cache rests for being slow."""
    global _slow_run, _rest_until
    began = _clock()
    if began < _rest_until:
        return None
    try:
        return call()
    except Exception:  # noqa: BLE001 - a cache that fails is passed over: the router is asked
        return None
    finally:
        ended = _clock()
        with _lock:
            _slow_run = _slow_run + 1 if ended - began > SHARED_SLOW_S else 0
            if _slow_run >= SHARED_SLOW_RUN:
                _slow_run = 0
                _rest_until = ended + SHARED_REST_S
                logger.warning("the shared cache is slow; router answers are not kept for now")


# --- This process's own memory, where no cache is shared ------------------------------------


def _own_get(names: list[str]) -> dict[str, bytes | None]:
    found: dict[str, bytes | None] = {}
    with _lock:
        _drop_expired()
        for name in names:
            entry = _entries.get(name)
            found[name] = entry[1] if entry else None
            if entry:
                _entries.move_to_end(name)
    return found


def _own_put(blobs: dict[str, bytes], ttl: float) -> None:
    global _bytes
    limit = max_bytes()
    with _lock:
        for name, blob in blobs.items():
            if len(blob) > limit // 4:
                continue
            if name in _entries:
                _drop(name)
            _entries[name] = (_clock() + ttl, blob)
            _bytes += len(blob)
            while _bytes > limit:
                _drop(next(iter(_entries)))
        _schedule()


def _drop(name: str) -> None:
    """Forget one entry (called with `_lock` held)."""
    global _bytes
    _bytes -= len(_entries.pop(name)[1])


def _drop_expired() -> None:
    """Forget every answer past its life (called with `_lock` held)."""
    now = _clock()
    for name in [name for name, entry in _entries.items() if entry[0] <= now]:
        _drop(name)


def _schedule() -> None:
    """A sweep when the next answer expires, unless one is due by then (called with `_lock`
    held), so a quiet worker keeps none past its life (as `route_cache` sweeps)."""
    global _sweep_at
    from . import route_cache

    if not _entries:
        return
    first = min(entry[0] for entry in _entries.values())
    if _sweep_at is None or first < _sweep_at:
        _sweep_at = first
        route_cache._later(max(0.0, first - _clock()), partial(_sweep, first))


def _sweep(at: float) -> None:
    global _sweep_at
    with _lock:
        if at != _sweep_at:  # an earlier sweep took its place
            return
        _sweep_at = None
        _drop_expired()
        _schedule()


def clear() -> None:
    """Forget this process's own answers, and that the shared cache was slow."""
    global _bytes, _slow_run, _rest_until
    with _lock:
        _entries.clear()
        _bytes = 0
        _slow_run, _rest_until = 0, 0.0


def size() -> int:
    """The answers this process keeps itself (none where the cache is shared)."""
    with _lock:
        return len(_entries)
