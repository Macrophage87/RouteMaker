"""gunicorn's settings for the api (docker/api-entrypoint.sh: `-c python:config.gunicorn_conf`).

The app and its big committed data files are loaded once, in the master, and shared with the
workers copy-on-write (`preload_app`, `when_ready`). Loaded lazily, each of six workers kept its
own copy (about +250 MB a worker with all of them, measured locally 2026-12-23), and the 2 GiB
api was OOM-killed many times a day (2026-12-21 to 12-23). `gc.freeze()` keeps a worker's
collections off the shared objects' headers, which would otherwise copy their pages.

A worker that has grown past GUNICORN_RECYCLE_RSS_MB of memory of its own (private pages, not
the ones it shares with the master) is retired after the request it has just answered, and the
arbiter forks a fresh one in its place. A sync worker keeps the memory a large plan grew it to.
`--max-requests` (the entrypoint) stays as the backstop.

A worker running a later look for a calmer route (core.calmer_later) is not retired: the look
is a daemon thread of this process, and the worker's exit would cut it off. The look calls
`retire_after_look` as it ends, so a worker the look grew is retired then, not after its next
request.

Nothing here imports Django at import time: the arbiter loads this module before the app.
With the app preloaded, a HUP does not load new code; a deploy recreates the container.
"""

from __future__ import annotations

import gc
import importlib
import os
import sys
import threading

# MB of a worker's own memory (USS). Measured locally (2026-12-23, 6 workers): 14 MB idle, 94 MB
# having read every data file; the master about 400 MB, shared. 200 keeps six full workers and
# the master near 1.6 GB of the 2 GiB cap; unmeasured on the beta. 0 turns the check off.
RECYCLE_RSS_MB_DEFAULT = 200

preload_app = True

# Committed files a worker would otherwise read for itself on first need, each kept for the
# process (lru_cache, or keyed by the file's mtime, which the image never changes): loaded once
# in the master. File-only: none opens a connection.
SHARED_LOADS = (
    ("routemaker.restricted_sites", "sites"),  # every plan
    ("core.barriers", "snapshot"),  # every plan
    ("core.hillseek", "load"),  # climbs.json: hill seek, climb guard, climbs_near
    ("core.intervals_near", "load"),  # intervals.json
    ("core.reach", "places"),
    ("core.survey_spots", "spots"),
    ("routemaker.deer_closures", "areas"),  # and ways()
)

# The name core.calmer_later gives a look's thread (core.calmer_later.LOOK_THREAD).
_LOOK_THREAD = "calmer-later"

# This process's gunicorn worker (post_worker_init), whether it is serving a request
# (pre_request, post_request), and whether a look's end retired it (retire_after_look).
_worker = None
_serving = False
_retired_by_look = False


def _recycle_rss_mb() -> int:
    try:
        return int(os.environ.get("GUNICORN_RECYCLE_RSS_MB", RECYCLE_RSS_MB_DEFAULT))
    except ValueError:
        return RECYCLE_RSS_MB_DEFAULT


def _private_kb(smaps_rollup: str) -> int | None:
    """Private_Clean + Private_Dirty, in kB, from the text of /proc/<pid>/smaps_rollup."""
    found = [
        int(line.split()[1])
        for line in smaps_rollup.splitlines()
        if line.startswith(("Private_Clean:", "Private_Dirty:"))
    ]
    return sum(found) if len(found) == 2 else None


def _own_bytes() -> int | None:
    """The memory this process alone holds (USS, from /proc/self/smaps_rollup): pages shared
    with the master copy-on-write are not counted (about 3 ms a read, measured locally). The
    resident set (/proc/self/statm) where the kernel has no smaps_rollup; None where neither
    is known."""
    try:
        with open("/proc/self/smaps_rollup", encoding="ascii") as rollup:
            kb = _private_kb(rollup.read())
        if kb is not None:
            return kb * 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        with open("/proc/self/statm", "rb") as statm:
            pages = int(statm.read().split()[1])
    except (OSError, ValueError, IndexError):
        return None
    return pages * os.sysconf("SC_PAGE_SIZE")


def _look_running() -> bool:
    """Whether a later look for a calmer route runs in this worker, other than the calling
    thread. A look's thread is started before the request that offers it returns, and adds
    itself to `_running` a moment later, so both are read."""
    later = sys.modules.get("core.calmer_later")
    if later is not None and getattr(later, "_running", None):
        return True
    current = threading.current_thread()
    return any(
        thread.name == _LOOK_THREAD and thread.is_alive() and thread is not current
        for thread in threading.enumerate()
    )


def _retire_if_over(worker, when: str) -> bool:
    limit_mb = _recycle_rss_mb()
    if worker is None or limit_mb <= 0 or not worker.alive:
        return False
    own = _own_bytes()
    if own is None or own <= limit_mb * 1024 * 1024 or _look_running():
        return False
    worker.log.info(
        "Retiring worker %s: %d MB of its own, over %d MB", when, own // (1024 * 1024), limit_mb
    )
    worker.alive = False
    return True


def when_ready(server) -> None:
    """In the master, after the app is loaded and before the first fork: load what every
    worker would load for itself, close any database connection, and freeze the collector so
    the workers share it all. A load that fails (a file missing in development) is logged and
    left to the worker, as before."""
    _load_shared(server.log)


def _load_shared(log) -> None:
    loads = [("the urlconf", _urlconf)]
    loads += [(f"{module}.{name}", _call(module, name)) for module, name in SHARED_LOADS]
    loads.append(("routemaker.lang.catalog", _catalogs))
    for what, load in loads:
        try:
            load()
        except Exception:  # noqa: BLE001 - never a reason the api does not start
            log.exception("Not preloaded: %s (each worker loads it itself)", what)
    try:
        from django.db import connections

        connections.close_all()
    except Exception:  # noqa: BLE001
        log.exception("Could not close the master's database connections")
    gc.collect()
    gc.freeze()


def _urlconf() -> object:
    return importlib.import_module("django.urls").get_resolver().url_patterns


def _call(module: str, name: str):
    return lambda: getattr(importlib.import_module(module), name)()


def _catalogs() -> None:
    lang = importlib.import_module("routemaker.lang")
    for code in lang.LANGUAGES:
        lang.catalog(code)


def post_worker_init(worker) -> None:
    global _worker
    _worker = worker


def pre_request(worker, req) -> None:
    global _serving
    _serving = True


def post_request(worker, req, environ, resp) -> None:
    global _serving, _retired_by_look
    _serving = False
    if _retired_by_look and _look_running():
        # A look's end retired the worker while this request started a new look: keep it.
        worker.alive = True
    _retired_by_look = False
    _retire_if_over(worker, "after this request")


def retire_after_look() -> None:
    """Called by a later look as it ends (core.calmer_later._run). Mid-request, post_request
    decides; between requests the sync worker is woken and leaves."""
    global _retired_by_look
    worker = _worker
    if _serving or not _retire_if_over(worker, "after a later look"):
        return
    _retired_by_look = True
    try:
        os.write(worker.PIPE[1], b"1")  # wakes its select, as gunicorn's reloader does
    except (AttributeError, OSError):
        pass
