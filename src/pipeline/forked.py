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
on (its reference count changes), so the extra memory is about the pages of the ways
the children read - at most one extra copy of the way lines across all children
together, since each reads only its slice - plus each child's own working set. The
cyclic collector is frozen across the fork (`gc.freeze`) so a child's collection does
not walk, and so copy, the whole inherited heap.

Where fork is not available, with one worker, or for a list too short to be worth a
fork, the function runs over the whole list in this process: the code path every test
of the matchers already runs.
"""

from __future__ import annotations

import gc
import multiprocessing
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from typing import TypeVar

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


def can_fork() -> bool:
    return "fork" in multiprocessing.get_all_start_methods()


def _child_started() -> None:
    global _in_child
    _in_child = True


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


def map_slices(
    task: Callable[[int, int], T],
    count: int,
    workers: int,
    min_items: int | None = None,
) -> list[T]:
    """`task(start, stop)` over consecutive slices covering `range(count)`, in slice
    order. With `workers` above 1, fork available and `count` at least `min_items`
    (None: MIN_PARALLEL_ITEMS), the slices run in up to `workers` forked children;
    otherwise one call, `task(0, count)`, runs here. `task` must read only what it was
    given and write nothing the caller reads afterwards except its return value, which
    must pickle."""
    global _task
    if min_items is None:
        min_items = MIN_PARALLEL_ITEMS
    if workers <= 1 or count < max(min_items, 2) or _in_child or not can_fork():
        return [task(0, count)]
    parts = slices(count, workers * SLICES_PER_WORKER)
    _task = task
    gc.freeze()
    try:
        with ProcessPoolExecutor(
            max_workers=min(workers, len(parts)),
            mp_context=multiprocessing.get_context("fork"),
            initializer=_child_started,
        ) as pool:
            futures = [pool.submit(_run_slice, start, stop) for start, stop in parts]
            return [future.result() for future in futures]
    finally:
        gc.unfreeze()
        _task = None
