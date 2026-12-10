"""Building several graphs at once (REBUILD_GRAPH_PARALLELISM).

BUILD_TILES builds each variant's graph with its own `valhalla_build_tiles` run,
and about half of a run is Valhalla's single-threaded parse, so one build at a
time leaves most of a multi-core box idle. `build_all` runs up to N builds at
once in worker threads (each one a child process doing the real work), and
hands every finished build back to the calling thread, which does all the
bookkeeping: the build log, the checkpoint manifest, the context's lists. So
nothing shared is written from two threads, and the hasher and the context stay
single-threaded as they were.

A failure in one build stops the others: builds not yet started are not
started, and the child process of each build that is running is killed
(`stoppable_run`). Builds that finished before the stop keep their checkpoints,
so the next attempt resumes from them as it would after a serial failure. The
exception raised is the one that failed first, not a stop it caused in another
build, so the run row names the real cause (a command's own output, or the time
budget running out).

Only the pool's own threads are ever given a stop signal. Outside a pool
`subprocess_run()` is `subprocess.run` itself and `raise_if_stopped()` does
nothing, so a parallelism of 1, which never starts a pool, runs exactly the
serial code it always did.
"""

from __future__ import annotations

import logging
import subprocess
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import TypeVar

logger = logging.getLogger(__name__)

Job = TypeVar("Job")
Result = TypeVar("Result")


class GraphBuildStopped(RuntimeError):
    """A build was not started, or its command was killed, because another
    build of the same pool failed first. Never the error `build_all` raises."""


class StopSignal:
    """Set by the first failure, which it keeps (`cause`); kills the children
    registered with it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stopped = False
        self._processes: set[subprocess.Popen] = set()
        self.cause: BaseException | None = None
        self.later: list[BaseException] = []

    @property
    def stopped(self) -> bool:
        return self._stopped

    def stop(self, cause: BaseException | None = None) -> None:
        """Stop, and remember `cause` if it is the first failure. A build that was
        stopped (`GraphBuildStopped`) is never a cause."""
        with self._lock:
            if cause is not None and not isinstance(cause, GraphBuildStopped):
                if self.cause is None:
                    self.cause = cause
                else:
                    self.later.append(cause)
            self._stopped = True
            running = list(self._processes)
        for process in running:
            try:
                process.kill()
            except OSError:  # already gone
                pass

    def register(self, process: subprocess.Popen) -> bool:
        """Track a running child; False (and the child is killed) once stopped."""
        with self._lock:
            if not self._stopped:
                self._processes.add(process)
                return True
        process.kill()
        return False

    def unregister(self, process: subprocess.Popen) -> None:
        with self._lock:
            self._processes.discard(process)


_local = threading.local()


def current_signal() -> StopSignal | None:
    """The stop signal of the pool this thread is a worker of, if any."""
    return getattr(_local, "signal", None)


def raise_if_stopped() -> None:
    """Called before each command of a build: a stopped pool starts nothing more."""
    signal = current_signal()
    if signal is not None and signal.stopped:
        raise GraphBuildStopped("another graph's build failed")


def stoppable_run(
    signal: StopSignal,
    command: Sequence[str],
    *,
    capture_output: bool = False,
    text: bool = False,
    check: bool = False,
    timeout: float | None = None,
) -> subprocess.CompletedProcess:
    """`subprocess.run` for the arguments `pipeline.run._run_command` passes,
    with the child registered so that a stop kills it. Its timeout kills the
    child and raises `TimeoutExpired`, as `subprocess.run` does."""
    pipe = subprocess.PIPE if capture_output else None
    with subprocess.Popen(command, stdout=pipe, stderr=pipe, text=text) as process:
        if not signal.register(process):
            process.communicate()
            raise GraphBuildStopped(f"another graph's build failed before {command[0]} started")
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            process.kill()
            error.output, error.stderr = process.communicate()
            raise
        except BaseException:
            process.kill()
            raise
        finally:
            signal.unregister(process)
        returncode = process.poll()
    if returncode and signal.stopped:
        raise GraphBuildStopped(f"{command[0]} was stopped: another graph's build failed")
    if check and returncode:
        raise subprocess.CalledProcessError(returncode, command, stdout, stderr)
    return subprocess.CompletedProcess(command, returncode, stdout, stderr)


def subprocess_run() -> Callable[..., subprocess.CompletedProcess]:
    """`subprocess.run` outside a pool; inside one, the stoppable equivalent."""
    signal = current_signal()
    if signal is None:
        return subprocess.run
    return lambda command, **options: stoppable_run(signal, command, **options)


def _in_pool(signal: StopSignal, build: Callable[[Job], Result], job: Job) -> Result:
    _local.signal = signal
    try:
        raise_if_stopped()
        return build(job)
    except BaseException as error:
        # Stopped here, in the worker, at once: the calling thread may be busy
        # finishing another graph, and a free worker must not take a new one.
        signal.stop(error)
        raise
    finally:
        _local.signal = None


def build_all(
    jobs: Sequence[Job],
    build: Callable[[Job], Result],
    finish: Callable[[Job, Result], None],
    parallelism: int,
    name: Callable[[Job], str] = str,
) -> None:
    """Run `build(job)` for every job, at most `parallelism` at once, in order of
    starting; call `finish(job, result)` in this thread as each one succeeds.

    The first failure (of a build, or of its `finish`) stops the rest and is
    raised once every running build has ended. Builds that succeeded are
    finished even after a stop, so their checkpoints are written.
    """
    if parallelism < 1:
        raise ValueError(f"parallelism must be at least 1, not {parallelism}")
    signal = StopSignal()

    with ThreadPoolExecutor(max_workers=parallelism, thread_name_prefix="graph") as pool:
        pending: dict[Future, tuple[int, Job]] = {
            pool.submit(_in_pool, signal, build, job): (index, job)
            for index, job in enumerate(jobs)
        }
        try:
            while pending:
                done, _ = wait(pending, return_when=FIRST_COMPLETED)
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
                            signal.stop(failure)
                    if error is not None and error is signal.cause:
                        logger.warning(
                            "the %s graph's build failed; stopping the other graph builds",
                            name(job),
                        )
        except BaseException:
            # This thread was interrupted while waiting: stop the children so the
            # pool's own exit, which waits on its threads, does not wait on them.
            signal.stop()
            raise
    if signal.cause is not None:
        for later in signal.later:
            logger.warning("another graph build also failed: %r", later)
        raise signal.cause
