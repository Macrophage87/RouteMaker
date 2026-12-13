"""Router answers kept between plans (routing speed 2026-12-13, item 2).

A plan's `/route` answers (the first route, the direct probe, the search's asks) and its
`/locate` answers (`refine.locator`) depend on nothing but the request and the graph the
router serves: no slider position, rider or clock changes them. Go's quick route and then its
full plan, a slider nudge, Undo and a repeat plan ask many of the same questions again, and
each used to be asked of the router anew. They are kept here, for the answer cache's life
(`route_cache.ttl_s`, 2 minutes; 0, as in the test suite, keeps nothing).

**The key** is the graph's build as the settings table names it (`ValhallaUpstream`: the
build id and the time the row was written, read once when the plan starts, `begin_plan`),
the router's URL, the endpoint and the whole request as sent (canonical JSON: the points,
the costing and its dials, the closures it routes round, the ride time). A swap writes the
row, so nothing from before it is read after it. A graph with no promoted build in the table
(a development stack) keeps nothing, since nothing would tell its builds apart. A promotion
writes the row before the deploy host restarts the router, so answers asked in between are
the old graph's under the new key; the answer cache (`route_cache`) keeps whole answers made
then for the same 2 minutes, so this keeps them no longer than it does.

**What is kept**: answers only, never a refusal, a timeout or a failure. A kept answer is
given as a fresh copy (each reader may change its own), so a repeat reads exactly what the
router said. The calls keep their own clock: a call with no time left, or of a cancelled
plan, fails as before, whether or not its answer is kept. A kept `/route` answer keeps the
time the router took for it, and a plan that reads it counts that time as spent
(`replayed_s`): the first route's time sizes later rounds (`routing._sidewalks_router`), and
a repeat answered in no time would leave them only the smallest round.

**Where**: in the worker's own memory, at most `settings.ROUTER_MEMO_BYTES` (8 MB unless
set) of compressed answers, least recently used first out. Nothing is written to disk or a
log, and nothing leaves the process.
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import logging
import pickle
import threading
import time
import zlib
from collections import OrderedDict

logger = logging.getLogger(__name__)

DEFAULT_BYTES = 8 * 1024 * 1024
# What is kept: the endpoints whose answers are the request's and the graph's alone.
ENDPOINTS = frozenset({"route", "locate"})

_lock = threading.Lock()
# key -> (expires at (monotonic), compressed pickle, the router's time for it in seconds)
_entries: OrderedDict[str, tuple[float, bytes, float]] = OrderedDict()
_bytes = 0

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


def _clock() -> float:
    return time.monotonic()


def ttl_s() -> float:
    from . import route_cache

    return route_cache.ttl_s()


def max_bytes() -> int:
    from django.conf import settings

    try:
        return max(0, int(getattr(settings, "ROUTER_MEMO_BYTES", DEFAULT_BYTES)))
    except (TypeError, ValueError):
        return DEFAULT_BYTES


def _read_stamps() -> dict[str, str]:
    from core.models import ValhallaUpstream

    return {
        variant: f"{build_id}@{updated_at.isoformat() if updated_at else ''}"
        for variant, build_id, updated_at in ValhallaUpstream.objects.exclude(
            build_id=""
        ).values_list("variant", "build_id", "updated_at")
    }


def begin_plan() -> contextvars.Token:
    """Read the builds served, for the plan running in this context (on its own thread: the
    pool's never read the database). Nothing is kept where the cache is off or the table
    cannot be read.

    Returns the token `end_plan` takes: the plan ends its keeping there (in a `finally`), so
    a later router call on the same worker thread outside a plan (a gunicorn sync worker
    serves every request on one thread) keeps nothing and never reads an answer kept under
    builds read before a map swap."""
    if ttl_s() <= 0 or max_bytes() <= 0:
        return _stamps.set(None)
    try:
        stamps = _read_stamps()
    except Exception:  # noqa: BLE001 - a plan is made all the same, keeping nothing
        logger.warning("the served builds could not be read; router answers are not kept")
        stamps = None
    _replayed.set([0.0])
    return _stamps.set(stamps)


def end_plan(token: contextvars.Token) -> None:
    """Put back what `begin_plan` replaced: outside a plan, nothing is kept."""
    try:
        _stamps.reset(token)
    except ValueError:  # a token of another context: leave this one keeping nothing
        _stamps.set(None)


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
    digest = hashlib.sha256("\x1f".join((variant, stamp, url, endpoint, body)).encode()).hexdigest()
    return digest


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


def get(name: str | None):
    """The answer kept under `name` (a fresh copy), or None. A hit counts the time the router
    took for it in this plan's `replayed_s`."""
    if name is None:
        return None
    with _lock:
        entry = _entries.get(name)
        if entry is None:
            return None
        expires, blob, took_s = entry
        if expires <= _clock():
            _drop(name)
            return None
        _entries.move_to_end(name)
        replayed = _replayed.get()
        if replayed is not None:
            replayed[0] += took_s
    return pickle.loads(zlib.decompress(blob))  # noqa: S301 - our own process's bytes


def put(name: str | None, answer, took_s: float = 0.0) -> None:
    """Keep `answer` under `name` for the cache's life, within its size, with `took_s`, the
    router's time for it, counted again by each plan that reads it (`replayed_s`)."""
    global _bytes
    if name is None:
        return
    ttl = ttl_s()
    limit = max_bytes()
    if ttl <= 0 or limit <= 0:
        return
    try:
        blob = zlib.compress(pickle.dumps(answer, protocol=pickle.HIGHEST_PROTOCOL), 1)
    except Exception:  # noqa: BLE001 - an answer that cannot be kept is not kept
        return
    if len(blob) > limit // 4:
        return
    with _lock:
        if name in _entries:
            _drop(name)
        _entries[name] = (_clock() + ttl, blob, max(0.0, took_s))
        _bytes += len(blob)
        while _bytes > limit and _entries:
            _drop(next(iter(_entries)))


def _drop(name: str) -> None:
    """Forget one entry (called with `_lock` held)."""
    global _bytes
    _expires, blob, _took_s = _entries.pop(name)
    _bytes -= len(blob)


def clear() -> None:
    global _bytes
    with _lock:
        _entries.clear()
        _bytes = 0


def size() -> int:
    with _lock:
        return len(_entries)
