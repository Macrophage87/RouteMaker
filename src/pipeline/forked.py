"""Running one pure function over slices of a list on idle cores, by fork.

The rebuild's preparation is one Python thread on a many-core box (the build-speed
audit, 2026-12-10). Some of its loops are the same pure measure applied to every way
in turn - the agency layers' conflation (`pipeline.conflation`) is the largest - and
each way's answer depends on nothing the loop wrote for another way. Such a loop can be
cut into slices of the way list, each slice measured in a forked child, and the slices'
answers put back together in slice order: the same answers, in the same order, from
the same Python arithmetic, so the result is the serial one bit for bit.

Fork, not spawn: a child starts with the parent's memory, so nothing is pickled on the
way in (the ways, the agency features and their index are read where they lie, the
pages shared copy-on-write) and only each slice's answers are pickled on the way back,
which keeps every float exact. A child touching an object still copies the page it is
on (its reference count changes), and the objects a task reads are strewn across the
heap among everything else, so a task that reads the extract's own objects copies about
the pages of everything it reads: measured on the rebuild box, four conflation workers
reading the ways' lines added 15 GB to an 11.8 GB process (memory lens, 2026-12-22). A
task that reads much should read a packed copy made before the fork, with no Python
object per item (`pipeline.conflation.WayView`, and `will_fork` to make it only when it
will be read). The cyclic collector is frozen across the fork (`gc.freeze`) so a child's
collection does not walk, and so copy, the whole inherited heap.

Where fork is not available, with one worker, or for a list too short to be worth a
fork, the function runs over the whole list in this process: the code path every test
of the matchers already runs.

This module is the one place the rebuild forks a pool, and any later pool should use it
(`map_slices`, or `worker_cap` and `start_child` with its own executor), because three
things must hold for every forked pool in the rebuild:

- A child resets SIGTERM and SIGINT to their defaults and drops the signal wakeup fd
  (`start_child`). The rebuild runs in a thread of procrastinate's worker, whose asyncio
  loop installs no-op Python handlers for both signals and points the wakeup fd at its
  own pipe. A forked child inherits them, so when one child dies and the pool
  terminates the others with SIGTERM, they ignore it and the parent waits on them
  forever (review of PR #1591, 2026-12-10).
- The parent waits only as long as the attempt's budget has left (`deadline`): at the
  deadline it kills the children and raises `RebuildTimedOut`, the same failure as a
  binary killed by the budget.
- The pool is never larger than the cores this process may run on (`worker_cap`), so
  a host that pins the rebuild to fewer cores than it has gets that many workers.

Stage timings (`pipeline.stage_timing`, #1587): the fork happens inside a running stage,
often inside a `@stage_timing.step` (`conflation.conflate`, `conflate_blocks`), while
the stage's memory sampler thread is alive. A forked child gets only the forking
thread, and the sampler takes no lock a child could inherit held (it reads cgroup files
and waits on its own `Event`; see `stage_timing._Sampler`), so the fork is safe with it
running (Python's DeprecationWarning about forking a multi-threaded process is about
such locks, and does not apply). A child records nothing: `start_child` drops the
inherited recorder (`stage_timing.forget_in_child`), so a step-decorated function called
in a slice is a plain call there, and the parent's step around `map_slices` times the
whole fan-out, children included (their CPU in `children_cpu_s` once reaped).
"""

from __future__ import annotations

import gc
import multiprocessing
import os
import signal
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import TypeVar

from pipeline import stage_timing
from pipeline.rebuild import RebuildTimedOut

T = TypeVar("T")

# The slices are this many per worker, so a slow slice (a dense downtown) does not
# leave the other workers idle at the end. Our default (unmeasured).
SLICES_PER_WORKER = 4

# A list shorter than this is measured in this process: a fork and a pool cost tens of
# milliseconds, more than a few thousand ways take. Our default (unmeasured).
MIN_PARALLEL_ITEMS = 5_000

# The task the children run, set in the parent just before the fork so that a child
# finds it in its inherited memory: it is a closure over the caller's lists, which is
# exactly what must not be pickled.
_task: Callable[[int, int], object] | None = None
# Set in a child, so a task that itself calls `map_slices` runs serially there.
_in_child = False
# `run_apart` forks only while this is True. The test suite turns it off
# (tests/conftest.py): it keeps the override files' parse for the whole session, which
# a child's parse would not fill, and every rebuild test would read them again.
RUN_APART = True


def can_fork() -> bool:
    return "fork" in multiprocessing.get_all_start_methods()


def available_cores() -> int:
    """The cores this process may run on, on this host: `os.process_cpu_count` (Python
    3.13; it honors an affinity mask or a container's cpuset), else `os.cpu_count`."""
    counter = getattr(os, "process_cpu_count", None) or os.cpu_count
    return counter() or 1


def worker_cap(requested: int) -> int:
    """`requested` workers, at least 1 and never more than this host's `available_cores`."""
    return max(1, min(int(requested), available_cores()))


def start_child() -> None:
    """The first thing a forked pool child runs: SIGTERM and SIGINT back to their
    defaults and no signal wakeup fd, so the pool can always stop it (module docstring)."""
    global _in_child
    _in_child = True
    # Records nothing in the child: the parent's step times the fan-out (docstring).
    stage_timing.forget_in_child()
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    try:
        signal.set_wakeup_fd(-1)
    except ValueError:
        # Not this interpreter's main thread: then it never had a wakeup fd to drop.
        pass


def _kill_children(pool: ProcessPoolExecutor) -> None:
    """SIGKILL every child of `pool` still running. A child's answers are only ever
    returned, never written, so nothing is left half done."""
    for process in list((getattr(pool, "_processes", None) or {}).values()):
        if process.is_alive():
            process.kill()


def _run_slice(start: int, stop: int) -> object:
    assert _task is not None
    return _task(start, stop)


def slices(count: int, pieces: int) -> list[tuple[int, int]]:
    """`range(count)` cut into at most `pieces` consecutive (start, stop) slices of
    near-equal size, in order, none empty."""
    pieces = max(1, min(pieces, count))
    size, extra = divmod(count, pieces)
    out = []
    start = 0
    for piece in range(pieces):
        stop = start + size + (1 if piece < extra else 0)
        if stop > start:
            out.append((start, stop))
        start = stop
    return out


def run_apart(task: Callable[[], T], deadline: float | None = None) -> T:
    """`task()` in one forked child, its answer pickled back (with `map_slices`' signal,
    deadline and failure handling); here where fork is not available, in a child, or with
    `RUN_APART` off.

    For a step that reads large files to get a small answer (the override files, ~460 MB
    of JSON, for the rows' fingerprints and the facts-changed report): parsed here, the
    documents' millions of small objects would be freed when the step ends but the
    memory would stay with the process, its arenas pinned by the long-lived objects
    allocated among them (the standing-set lens, 2026-12-22, measured +320 MB kept for
    the facts-changed report alone). Parsed in a child, they go with the child. `task`
    must write nothing this process reads afterwards except through its return value."""
    if not RUN_APART or _in_child or not can_fork():
        return task()
    return _fan_out(lambda _start, _stop: task(), [(0, 1)], 1, deadline, time.monotonic)[0]


def will_fork(count: int, workers: int, min_items: int | None = None) -> bool:
    """Whether `map_slices` with these arguments measures the slices in forked children
    rather than in one call here, so a caller can pack what the children read first
    (`pipeline.conflation.WayView`) only when they will read it."""
    if min_items is None:
        min_items = MIN_PARALLEL_ITEMS
    return worker_cap(workers) > 1 and count >= max(min_items, 2) and not _in_child and can_fork()


def map_slices(
    task: Callable[[int, int], T],
    count: int,
    workers: int,
    min_items: int | None = None,
    deadline: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    slices_per_worker: int = SLICES_PER_WORKER,
) -> list[T]:
    """`task(start, stop)` over consecutive slices covering `range(count)`, in slice
    order. With `workers` above 1, fork available and `count` at least `min_items`
    (None: MIN_PARALLEL_ITEMS), the slices run in up to `workers` forked children;
    otherwise one call, `task(0, count)`, runs here. `task` must read only what it was
    given and write nothing the caller reads afterwards except its return value, which
    must pickle.

    `deadline` (a `clock` instant, the attempt's own) bounds the wait for the children:
    when it passes, the children are killed and `RebuildTimedOut` is raised. Any failure
    (a child's error, a dead child's `BrokenProcessPool`) kills the remaining children
    before it reaches the caller. `workers` is capped by `worker_cap`; more
    `slices_per_worker` for a list whose work is very uneven."""
    if not will_fork(count, workers, min_items):
        return [task(0, count)]
    workers = worker_cap(workers)
    parts = slices(count, workers * slices_per_worker)
    return _fan_out(task, parts, workers, deadline, clock)


def _fan_out(
    task: Callable[[int, int], T],
    parts: list[tuple[int, int]],
    workers: int,
    deadline: float | None,
    clock: Callable[[], float],
) -> list[T]:
    """`task` over `parts` in up to `workers` forked children, in order (`map_slices`)."""
    global _task
    _task = task
    gc.freeze()
    try:
        pool = ProcessPoolExecutor(
            max_workers=min(workers, len(parts)),
            mp_context=multiprocessing.get_context("fork"),
            initializer=start_child,
        )
        try:
            futures = [pool.submit(_run_slice, start, stop) for start, stop in parts]
            answers = []
            for future in futures:
                timeout = None if deadline is None else max(0.0, deadline - clock())
                try:
                    answers.append(future.result(timeout=timeout))
                except FutureTimeout:
                    raise RebuildTimedOut(
                        f"the budget ran out with {sum(not f.done() for f in futures)} of "
                        f"{len(futures)} slices still being measured in forked workers"
                    ) from None
        except BaseException:
            _kill_children(pool)
            pool.shutdown(wait=True, cancel_futures=True)
            raise
        pool.shutdown(wait=True)
        return answers
    finally:
        gc.unfreeze()
        _task = None
