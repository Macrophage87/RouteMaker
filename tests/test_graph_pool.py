"""Building several graphs at once (pipeline.graph_pool, REBUILD_GRAPH_PARALLELISM).

The scheduling is tested here with fake builds; the real handlers building graphs in
parallel, with checkpoints and a resume, are in test_rebuild_checkpoints.py.
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time

import pytest

from pipeline import graph_pool
from pipeline.graph_pool import GraphBuildStopped, build_all

JOBS = ["standard", "no-trail", "ebike", "weekend", "offroad", "mtb", "paved", "paved-weekend"]


class Recorder:
    """Fake builds that record when each started and ended, and how many ran at once."""

    def __init__(self, seconds: float = 0.02, fail: dict | None = None) -> None:
        self.seconds = seconds
        self.fail = fail or {}
        self.lock = threading.Lock()
        self.running = 0
        self.most = 0
        self.started: list[str] = []
        self.finished: list[str] = []
        self.finish_threads: set[int] = set()

    def build(self, job: str) -> str:
        with self.lock:
            self.running += 1
            self.most = max(self.most, self.running)
            self.started.append(job)
        try:
            time.sleep(self.seconds)
            if job in self.fail:
                raise self.fail[job]
            return job.upper()
        finally:
            with self.lock:
                self.running -= 1

    def finish(self, job: str, result: str) -> None:
        assert result == job.upper()
        self.finished.append(job)
        self.finish_threads.add(threading.get_ident())


@pytest.mark.parametrize("parallelism", [1, 2, 3, 8, 20])
def test_every_job_is_built_and_finished_with_at_most_n_at_once(parallelism) -> None:
    recorder = Recorder()
    build_all(JOBS, recorder.build, recorder.finish, parallelism)
    assert sorted(recorder.finished) == sorted(JOBS)
    assert recorder.most <= parallelism
    assert recorder.finish_threads == {threading.get_ident()}, "bookkeeping in the caller"


def test_jobs_start_in_order_and_one_at_a_time_runs_in_order() -> None:
    recorder = Recorder()
    build_all(JOBS, recorder.build, recorder.finish, 1)
    assert recorder.started == JOBS and recorder.finished == JOBS


def test_two_at_once_really_overlap() -> None:
    recorder = Recorder(seconds=0.2)
    began = time.monotonic()
    build_all(JOBS[:4], recorder.build, recorder.finish, 2)
    assert recorder.most == 2
    assert time.monotonic() - began < 0.7, "four 0.2 s builds two at a time"


def test_a_failure_stops_the_jobs_not_started_and_is_raised() -> None:
    boom = RuntimeError("ebike failed")
    recorder = Recorder(fail={"ebike": boom})
    with pytest.raises(RuntimeError) as raised:
        build_all(JOBS, recorder.build, recorder.finish, 2)
    assert raised.value is boom
    # Two workers: once ebike fails, at most the one build already running ends;
    # nothing after it starts.
    assert "paved-weekend" not in recorder.started
    assert len(recorder.started) <= JOBS.index("ebike") + 2
    # What finished before the failure, or alongside it, keeps its bookkeeping.
    assert {"standard", "no-trail"} <= set(recorder.finished)
    assert "ebike" not in recorder.finished


def test_the_first_failure_is_raised_not_a_stop_it_caused() -> None:
    first = RuntimeError("first")
    second = RuntimeError("second")
    gate = threading.Event()

    def build(job):
        if job == "standard":
            raise first
        if job == "no-trail":
            gate.wait(5)
            raise second
        return job.upper()

    def finish(job, result):
        pass

    def stopped_then_fail(job):
        try:
            return build(job)
        finally:
            gate.set()

    with pytest.raises(RuntimeError) as raised:
        build_all(JOBS, stopped_then_fail, finish, 2)
    assert raised.value is first


def test_a_stop_is_never_the_error_raised() -> None:
    def build(job):
        if job == "standard":
            time.sleep(0.05)
            raise ValueError("real cause")
        # The other worker sees the stop at its next command.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            graph_pool.raise_if_stopped()
            time.sleep(0.01)
        return job

    with pytest.raises(ValueError, match="real cause"):
        build_all(JOBS[:2], build, lambda job, result: None, 2)


def test_a_failing_finish_stops_the_rest_too() -> None:
    recorder = Recorder()

    def finish(job, result):
        if job == "standard":
            raise OSError("disk full writing the manifest")
        recorder.finish(job, result)

    with pytest.raises(OSError, match="disk full"):
        build_all(JOBS, recorder.build, finish, 2)
    assert "paved-weekend" not in recorder.started


def test_no_stop_signal_outside_a_pool() -> None:
    assert graph_pool.current_signal() is None
    assert graph_pool.subprocess_run() is subprocess.run
    graph_pool.raise_if_stopped()  # nothing to stop

    seen = []
    build_all(
        ["a"],
        lambda job: seen.append(graph_pool.current_signal()),
        lambda job, r: None,
        1,
    )
    assert seen[0] is not None
    assert graph_pool.current_signal() is None


@pytest.mark.parametrize("parallelism", [0, -1])
def test_parallelism_below_one_is_refused(parallelism) -> None:
    with pytest.raises(ValueError):
        build_all(JOBS, str, lambda job, r: None, parallelism)


# --- the stoppable runner -----------------------------------------------------------


def python(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def test_the_stoppable_runner_behaves_as_subprocess_run() -> None:
    signal = graph_pool.StopSignal()
    options = {"capture_output": True, "text": True, "check": True}
    command = python("import sys; print('out'); print('err', file=sys.stderr)")
    ours = graph_pool.stoppable_run(signal, command, **options)
    theirs = subprocess.run(command, **options)
    assert (ours.returncode, ours.stdout, ours.stderr) == (
        theirs.returncode,
        theirs.stdout,
        theirs.stderr,
    )
    failing = python("import sys; print('why', file=sys.stderr); sys.exit(3)")
    with pytest.raises(subprocess.CalledProcessError) as raised:
        graph_pool.stoppable_run(signal, failing, **options)
    assert raised.value.returncode == 3 and raised.value.stderr == "why\n"
    began = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        graph_pool.stoppable_run(signal, python("import time; time.sleep(30)"), timeout=0.3)
    assert time.monotonic() - began < 10


def test_a_stop_kills_a_running_command() -> None:
    signal = graph_pool.StopSignal()
    threading.Timer(0.3, signal.stop).start()
    began = time.monotonic()
    with pytest.raises(GraphBuildStopped):
        graph_pool.stoppable_run(
            signal, python("import time; time.sleep(30)"), capture_output=True, check=True
        )
    assert time.monotonic() - began < 10


def test_a_command_is_not_started_after_a_stop() -> None:
    signal = graph_pool.StopSignal()
    signal.stop()
    with pytest.raises(GraphBuildStopped):
        graph_pool.stoppable_run(signal, python("pass"))


def test_the_pipeline_runner_is_stopped_when_another_graph_fails() -> None:
    """Through `pipeline.run._run_command`, the production runner: a long command in
    one graph is killed when the other graph fails, and the failure raised is the
    real one."""
    from pipeline.run import _run_command

    def build(job):
        if job == "slow":
            return _run_command(python("import time; time.sleep(60)"))
        time.sleep(0.2)
        return _run_command(python("import sys; sys.exit(4)"))

    began = time.monotonic()
    with pytest.raises(Exception) as raised:
        build_all(["slow", "fails"], build, lambda job, r: None, 2)
    assert " exited 4: " in str(raised.value)
    assert not isinstance(raised.value, GraphBuildStopped)
    assert time.monotonic() - began < 20, "the slow command was killed, not waited for"


def test_the_budget_still_ends_a_command_in_a_pool() -> None:
    """The rebuild's deadline reaches a worker's command as it does a serial one,
    marked as the budget's (the worker's retry rule reads that)."""
    from pipeline.run import _run_command

    def build(job):
        return _run_command(python("import time; time.sleep(60)"), deadline=time.monotonic() + 0.5)

    with pytest.raises(subprocess.TimeoutExpired) as raised:
        build_all(["a", "b"], build, lambda job, r: None, 2)
    assert raised.value.budget_exhausted is True
