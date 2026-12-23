"""gunicorn's settings for the api (docker/api-entrypoint.sh: `-c python:config.gunicorn_conf`).

One hook: a worker that has grown past GUNICORN_RECYCLE_RSS_MB of resident memory is retired
after the request it has just answered, and the arbiter starts a fresh one in its place. A sync
worker keeps the memory a large plan grew it to: on the beta its six workers sat at 170 to 542 MB
each, and the 2 GiB api was OOM-killed many times a day (2026-12-21 to 12-23). `--max-requests`
(the entrypoint) stays as the backstop, but alone it lets a grown worker hold its memory for
hundreds more requests.

A worker running a later look for a calmer route (core.calmer_later) is not retired: the look
is a daemon thread of this process, and the worker's exit would cut it off. It is retired after
a later request, once the look has ended.

Nothing here imports Django: the arbiter loads this module too.
"""

from __future__ import annotations

import os
import sys
import threading

# 300 MB: our default, unmeasured (a fresh worker measured about 170 MB on the beta, 2026-12-23).
# 0 turns the check off.
RECYCLE_RSS_MB_DEFAULT = 300

# The names core.calmer_later gives its threads ("calmer-later", "calmer-later-watch").
_LOOK_THREAD_PREFIX = "calmer-later"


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
    """Whether a later look for a calmer route runs in this worker. Its thread is started
    before the request that offers it returns, and adds itself to `_running` a moment later, so
    both are read."""
    later = sys.modules.get("core.calmer_later")
    if later is not None and getattr(later, "_running", None):
        return True
    return any(
        thread.name.startswith(_LOOK_THREAD_PREFIX) and thread.is_alive()
        for thread in threading.enumerate()
    )


def post_request(worker, req, environ, resp) -> None:
    limit_mb = _recycle_rss_mb()
    if limit_mb <= 0 or not worker.alive:
        return
    rss = _rss_bytes()
    if rss is None or rss <= limit_mb * 1024 * 1024:
        return
    if _look_running():
        return
    worker.log.info(
        "Retiring worker after this request: %d MB resident, over %d MB",
        rss // (1024 * 1024),
        limit_mb,
    )
    worker.alive = False
