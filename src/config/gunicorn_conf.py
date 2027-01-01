"""gunicorn's settings for the api (docker/api-entrypoint.sh: `-c python:config.gunicorn_conf`).

The app and its committed data files load once in the master and are shared copy-on-write
(preload_app, when_ready); gc.freeze() keeps workers from copying those pages. Four of them
(closed sites, barriers, climbs, intervals) are in mapped files instead (routemaker.compact.mapped).

A worker holding more than GUNICORN_RECYCLE_OWN_MB of memory of its own (USS: not the pages it
shares with the master) is retired after its request and a fresh one forked; `--max-requests`
(the entrypoint) is the backstop. Not while a later look for a calmer route (core.calmer_later)
runs in it, a daemon thread its exit would cut off: the look calls `retire_after_look` as it
ends. A worker that leaves skips the interpreter's own teardown (`worker_exit`), which would
copy the pages it shares.

Nothing here imports Django at import time: the arbiter loads this module before the app.
With the app preloaded, a HUP does not load new code; a deploy recreates the container.
"""

from __future__ import annotations

import atexit
import gc
import importlib
import os
import sys
import threading

# MB of a worker's own memory (USS); 0: off. 250 is our default, unmeasured on the beta: a worker
# that has read the transit timetable held about 173 MB before it was packed (v0.49.0), and at
# 150 each such request retired it.
RECYCLE_OWN_MB_DEFAULT = 250

# How often a worker's garbage collector looks (`gc.set_threshold`; Python's own: 700, 10, 10).
# Its looks were about a tenth of the plans' processor time (measured locally,
# docs/DEVELOPMENT.md). 50,000 is our default. What it would leave longer, such as a plan held
# by a refused router call's traceback, `_collect` frees after the request.
GC_THRESHOLD = (50_000, 10, 10)

preload_app = True

# What a worker would otherwise read for itself on first need, each kept for the process: loaded
# once in the master. All but the last two are committed files (lru_cache, or keyed by the file's
# mtime, which the image never changes). The medians are read from the database (`when_ready`
# closes the connection before the first fork); each call still checks the table's version, so a
# worker reads them again after a ratings load. Rows edited in place would not change it: no code
# does that. The transit timetable, installed or from the database, is not kept in the master: it
# is packed into a file there, which each worker maps, and a worker packs a later one itself.
SHARED_LOADS = (
    # The first four go into files the workers map: the master keeps next to nothing of them.
    ("routemaker.restricted_sites", "sites"),  # every plan
    ("core.barriers", "snapshot"),  # every plan
    ("core.hillseek", "load"),  # climbs.json: hill seek, climb guard, climbs_near
    ("core.intervals_near", "load"),  # intervals.json
    ("core.reach", "places"),
    ("core.place_kinds", "own_places"),  # restrooms, water and repair stands, for place search
    ("core.survey_spots", "spots"),
    ("routemaker.deer_closures", "areas"),  # and ways()
    ("core.junction_raters", "medians"),  # every plan: three medians over the whole table
    ("core.transit", "preload"),  # packed into a file the workers map: the master keeps none
)

# The name core.calmer_later gives a look's thread (core.calmer_later.LOOK_THREAD).
_LOOK_THREAD = "calmer-later"

# This process's gunicorn worker (post_worker_init), whether it is serving a request
# (pre_request, post_request), and whether a look's end retired it (retire_after_look).
_worker = None
_serving = False
_retired_by_look = False
# Whether this worker has logged that it cannot measure its own memory.
_unmeasured_logged = False


def _recycle_own_mb() -> int:
    try:
        return int(os.environ.get("GUNICORN_RECYCLE_OWN_MB", RECYCLE_OWN_MB_DEFAULT))
    except ValueError:
        return RECYCLE_OWN_MB_DEFAULT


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
    with the master copy-on-write are not counted (about 3 ms a read, measured locally). None
    where the kernel has no smaps_rollup: the resident set would count the shared pages, and
    every preloaded worker would be over the limit."""
    try:
        with open("/proc/self/smaps_rollup", encoding="ascii") as rollup:
            kb = _private_kb(rollup.read())
    except (OSError, ValueError, IndexError):
        return None
    return None if kb is None else kb * 1024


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


def _collect() -> None:
    """A full collection, where enough was made since the last one for the collector to have
    looked at least once: a plan, not each small request."""
    if any(gc.get_count()[1:]):
        gc.collect()


def _retire_if_over(worker, when: str) -> bool:
    global _unmeasured_logged
    _collect()
    limit_mb = _recycle_own_mb()
    if worker is None or limit_mb <= 0 or not worker.alive:
        return False
    own = _own_bytes()
    if own is None:
        if not _unmeasured_logged:
            _unmeasured_logged = True
            worker.log.warning("No /proc/self/smaps_rollup: only --max-requests recycles workers")
        return False
    if own <= limit_mb * 1024 * 1024 or _look_running():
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
    for module, name in SHARED_LOADS:
        try:
            getattr(importlib.import_module(module), name)()
        except Exception as exc:  # noqa: BLE001 - never a reason the api does not start
            server.log.warning("Not preloaded: %s: %s", f"{module}.{name}", exc)
    for what, load in (("the urlconf", _urlconf), ("the catalogs", _catalogs)):
        try:
            load()
        except Exception as exc:  # noqa: BLE001
            server.log.warning("Not preloaded: %s: %s", what, exc)
    try:
        from django.db import connections

        connections.close_all()
    except Exception:  # noqa: BLE001
        server.log.exception("Could not close the master's database connections")
    gc.collect()
    gc.freeze()


def _urlconf() -> None:
    importlib.import_module("django.urls").get_resolver().url_patterns  # noqa: B018 - loads it


def _catalogs() -> None:
    lang = importlib.import_module("routemaker.lang")
    for code in lang.LANGUAGES:
        lang.catalog(code)


def post_worker_init(worker) -> None:
    global _worker
    _worker = worker
    gc.set_threshold(*GC_THRESHOLD)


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


def worker_exit(server, worker) -> None:
    """A worker that leaves normally ends here: its threads joined, its `atexit` calls made and its
    output flushed, as Python does, but without freeing every object first. That writes to each page
    shared with the master, so a leaving worker held about 100 MB more for a moment (measured
    locally), and all six at once when the api stops. gunicorn calls this in the master too, for a
    worker already gone. Any other exit (a worker that could not start) goes on as before."""
    leaving = sys.exc_info()[1]
    if os.getpid() != worker.pid or not isinstance(leaving, SystemExit) or leaving.code:
        return
    try:
        threading._shutdown()  # as multiprocessing's own children do before os._exit
        atexit._run_exitfuncs()
        sys.stdout.flush()
        sys.stderr.flush()
    finally:
        os._exit(0)
