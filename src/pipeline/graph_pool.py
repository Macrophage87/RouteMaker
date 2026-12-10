"""Building several graphs at once (REBUILD_GRAPH_PARALLELISM).

BUILD_TILES builds each variant's graph with its own `valhalla_build_tiles` run,
and about half of a run is Valhalla's single-threaded parse, so one build at a
time leaves most of a multi-core box idle. `build_all` runs up to N builds at
once in worker threads (each one a child process doing the real work), and
hands every finished build back to the calling thread, which does all the
bookkeeping: the build log, the checkpoint manifest, the context's lists. So
nothing shared is written from two threads, and the hasher and the context stay
single-threaded as they were.

When one build fails, no build that has not started is started. What happens to
the builds already running depends on the failure:

- A command that failed (`CommandFailed`, or any other ordinary error) lets them
  finish: each one's own commands run to the end and it is finished in the calling
  thread, so its checkpoint is written and the next attempt resumes from it. Killing
  a nearly finished graph because another one failed throws away hours of work.
- The time budget running out (`TimeoutExpired` from the budget, `RebuildTimedOut`)
  or an interruption (`KeyboardInterrupt`, `SystemExit`, the calling thread
  interrupted while waiting) kills them: the child of each running build is killed,
  with its whole process group, and the build ends at once. They could not finish
  inside the budget anyway.

Builds that finished keep their checkpoints either way. The exception raised is the
one that failed first, not a stop it caused in another build, so the run row names
the real cause (a command's own output, or the time budget running out).

Every pool child is started in a session (process group) of its own, and a kill is
`os.killpg(pid, SIGKILL)`: a child that started children of its own, such as
`sh -c`, does not leave them holding the output pipes the pool is reading.

Only the pool's own threads are ever given a stop signal. Outside a pool
`subprocess_run()` is `subprocess.run` itself and `raise_if_stopped()` does
nothing, so a parallelism of 1, which never starts a pool, runs exactly the
serial code it always did.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from signal import SIGKILL
from typing import TypeVar

from .rebuild import RebuildTimedOut

logger = logging.getLogger(__name__)

Job = TypeVar("Job")
Result = TypeVar("Result")


class GraphBuildStopped(RuntimeError):
    """A build was not started, or its command was killed, because another
    build of the same pool failed first. Never the error `build_all` raises."""


def kills_running_builds(error: BaseException) -> bool:
    """Whether a failure kills the builds already running, rather than only keeping
    new ones from starting: the budget running out, or an interruption."""
    if not isinstance(error, Exception):  # KeyboardInterrupt, SystemExit
        return True
    if isinstance(error, RebuildTimedOut):
        return True
    if isinstance(error, subprocess.TimeoutExpired):
        # `_run_command` marks a timeout that is a command's own shorter limit with
        # False; one it did not mark is the budget's.
        return getattr(error, "budget_exhausted", True)
    return False


def _kill_group(process: subprocess.Popen) -> None:
    """SIGKILL the child's whole process group (it leads one: start_new_session)."""
    try:
        os.killpg(process.pid, SIGKILL)
    except OSError:  # already gone
        pass


class StopSignal:
    """Set by the first failure, which it keeps (`cause`). Once `stopped`, no new
    build starts; once `killed` as well, the registered children are killed and
    no further command starts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stopped = False
        self._killed = False
        self._processes: set[subprocess.Popen] = set()
        self.cause: BaseException | None = None
        self.later: list[BaseException] = []

    @property
    def stopped(self) -> bool:
        return self._stopped

    @property
    def killed(self) -> bool:
        return self._killed

    def stop(self, cause: BaseException | None = None, *, kill: bool = False) -> None:
        """Stop new builds, and remember `cause` if it is the first failure; with
        `kill`, kill the running children too. A build that was stopped
        (`GraphBuildStopped`) is never a cause."""
        with self._lock:
            if cause is not None and not isinstance(cause, GraphBuildStopped):
                if self.cause is None:
                    self.cause = cause
                else:
                    self.later.append(cause)
            self._stopped = True
            if kill:
                self._killed = True
            running = list(self._processes) if self._killed else []
        for process in running:
            _kill_group(process)

    def register(self, process: subprocess.Popen) -> bool:
        """Track a running child; False (and the child is killed) once killed."""
        with self._lock:
            if not self._killed:
                self._processes.add(process)
                return True
        _kill_group(process)
        return False

    def unregister(self, process: subprocess.Popen) -> None:
        with self._lock:
            self._processes.discard(process)


_local = threading.local()


def current_signal() -> StopSignal | None:
    """The stop signal of the pool this thread is a worker of, if any."""
    return getattr(_local, "signal", None)


def raise_if_stopped() -> None:
    """Called before each command of a build: a killed pool runs nothing more. (A
    pool that is only stopped lets a running build run its remaining commands.)"""
    stops = current_signal()
    if stops is not None and stops.killed:
        raise GraphBuildStopped("another graph's build ran out of time or was interrupted")


def stoppable_run(
    stops: StopSignal,
    command: Sequence[str],
    *,
    capture_output: bool = False,
    text: bool = False,
    check: bool = False,
    timeout: float | None = None,
    popen: type[subprocess.Popen] = subprocess.Popen,
) -> subprocess.CompletedProcess:
    """`subprocess.run` for the arguments `pipeline.run._run_command` passes,
    with the child registered so that a kill reaches it. Its timeout kills the
    child and raises `TimeoutExpired`, as `subprocess.run` does.

    `popen` is the class that starts the child, for a caller that needs its own
    (one that keeps the child's resource usage, say); it is handed
    `start_new_session=True` on top of `subprocess.Popen`'s usual arguments."""
    pipe = subprocess.PIPE if capture_output else None
    with popen(command, stdout=pipe, stderr=pipe, text=text, start_new_session=True) as process:
        if not stops.register(process):
            process.communicate()
            raise GraphBuildStopped(
                f"another graph's build was stopped before {command[0]} started"
            )
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            _kill_group(process)
            error.output, error.stderr = process.communicate()
            raise
        except BaseException:
            _kill_group(process)
            raise
        finally:
            stops.unregister(process)
        returncode = process.poll()
    if returncode and stops.killed:
        raise GraphBuildStopped(f"{command[0]} was killed: another graph's build ran out of time")
    if check and returncode:
        raise subprocess.CalledProcessError(returncode, command, stdout, stderr)
    return subprocess.CompletedProcess(command, returncode, stdout, stderr)


def subprocess_run(
    popen: type[subprocess.Popen] = subprocess.Popen,
) -> Callable[..., subprocess.CompletedProcess]:
    """`subprocess.run` outside a pool; inside one, `stoppable_run` starting its
    child with `popen`."""
    stops = current_signal()
    if stops is None:
        return subprocess.run
    return lambda command, **options: stoppable_run(stops, command, popen=popen, **options)


def _in_pool(stops: StopSignal, build: Callable[[Job], Result], job: Job) -> Result:
    _local.signal = stops
    try:
        if stops.stopped:
            raise GraphBuildStopped("another graph's build failed before this one started")
        return build(job)
    except BaseException as error:
        # Stopped here, in the worker, at once: the calling thread may be busy
        # finishing another graph, and a free worker must not take a new one.
        stops.stop(error, kill=kills_running_builds(error))
        raise
    finally:
        _local.signal = None


def build_all(
    jobs: Sequence[Job],
    build: Callable[[Job], Result],
    finish: Callable[[Job, Result], None],
    parallelism: int,
    name: Callable[[Job], str] = str,
    deadline: float | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Run `build(job)` for every job, at most `parallelism` at once, in order of
    starting; call `finish(job, result)` in this thread as each one succeeds.

    The first failure (of a build, or of its `finish`) keeps the rest from
    starting, kills the running ones if it is the budget's or an interruption
    (`kills_running_builds`), and is raised once every running build has ended.
    Builds that succeeded are finished even after a stop, so their checkpoints
    are written. This thread waits no longer than `deadline`: past it, the
    running builds are killed, as when one of their commands times out.
    """
    if parallelism < 1:
        raise ValueError(f"parallelism must be at least 1, not {parallelism}")
    stops = StopSignal()

    with ThreadPoolExecutor(max_workers=parallelism, thread_name_prefix="graph") as pool:
        pending: dict[Future, tuple[int, Job]] = {
            pool.submit(_in_pool, stops, build, job): (index, job) for index, job in enumerate(jobs)
        }
        try:
            while pending:
                timeout = None
                if deadline is not None and not stops.killed:
                    timeout = max(0.0, deadline - clock())
                done, _ = wait(pending, timeout=timeout, return_when=FIRST_COMPLETED)
                if not done:
                    stops.stop(
                        RebuildTimedOut("the time budget ran out while graphs were building"),
                        kill=True,
                    )
                    continue
                # In job order within one wake, so that two builds ending together
                # are finished in the same order every time.
                for future in sorted(done, key=lambda f: pending[f][0]):
                    _, job = pending.pop(future)
                    error = future.exception()
                    if error is None:
                        try:
                            finish(job, future.result())
                        except BaseException as failure:  # noqa: BLE001 - raised below
                            error = failure
                            stops.stop(failure, kill=kills_running_builds(failure))
                    if error is not None and error is stops.cause:
                        logger.warning(
                            "the %s graph's build failed; %s",
                            name(job),
                            "killing the other graph builds"
                            if stops.killed
                            else "starting no other graph build, letting the running ones end",
                        )
        except BaseException:
            # This thread was interrupted while waiting: kill the children so the
            # pool's own exit, which waits on its threads, does not wait on them.
            stops.stop(kill=True)
            raise
    if stops.cause is not None:
        for later in stops.later:
            logger.warning("another graph build also failed: %r", later)
        raise stops.cause
