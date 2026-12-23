"""gunicorn's settings for the api (docker/api-entrypoint.sh: `-c python:config.gunicorn_conf`).

One hook: a worker that has grown past GUNICORN_RECYCLE_RSS_MB of resident memory is retired
after the request it has just answered, and the arbiter starts a fresh one in its place. A sync
worker keeps the memory a large plan grew it to: on the beta its six workers sat at 170 to 542 MB
each, and the 2 GiB api was OOM-killed many times a day (2026-12-21 to 12-23). `--max-requests`
(the entrypoint) stays as the backstop, but alone it lets a grown worker hold its memory for
hundreds more requests.

A worker running a later look for a calmer route (core.calmer_later) is not retired: the look
is a daemon thread of this process, and the worker's exit would cut it off. The look calls
`retire_after_look` as it ends, so a worker the look grew is retired then, not after its next
request.

Nothing here imports Django: the arbiter loads this module too.
"""

from __future__ import annotations

import os
import sys
import threading

# 300 MB: our default, unmeasured (a fresh worker measured about 170 MB on the beta, 2026-12-23).
# 0 turns the check off.
RECYCLE_RSS_MB_DEFAULT = 300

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


def _rss_bytes() -> int | None:
    """This process's resident set, from /proc/self/statm (one small read); None where unknown."""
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
    rss = _rss_bytes()
    if rss is None or rss <= limit_mb * 1024 * 1024 or _look_running():
        return False
    worker.log.info(
        "Retiring worker %s: %d MB resident, over %d MB", when, rss // (1024 * 1024), limit_mb
    )
    worker.alive = False
    return True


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
