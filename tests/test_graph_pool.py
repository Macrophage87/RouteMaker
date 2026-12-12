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
            # A failing build fails at once; the others take their time. A failure that
            # waited as long as its neighbours raced them on a busy runner: the other
            # worker could finish one build and start another before it landed.
            if job in self.fail:
                raise self.fail[job]
            time.sleep(self.seconds)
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
    recorder = Recorder(seconds=0.2, fail={"ebike": boom})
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
    budget = subprocess.TimeoutExpired(["valhalla_build_tiles"], 1)

    def build(job):
        if job == "standard":
            time.sleep(0.05)
            raise budget
        # The other worker sees the kill at its next command.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            graph_pool.raise_if_stopped()
            time.sleep(0.01)
        return job

    began = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired) as raised:
        build_all(JOBS[:2], build, lambda job, result: None, 2)
    assert raised.value is budget
    assert time.monotonic() - began < 3, "the other build was stopped between commands"


def test_a_failed_command_lets_the_running_builds_finish() -> None:
    """A build that fails (not the budget) starts nothing new, but the build beside it
    runs all of its commands and is finished, so its checkpoint is written."""
    commands: list[str] = []
    finished: list[str] = []

    def build(job):
        if job == "standard":
            time.sleep(0.05)
            raise RuntimeError("the tile build exited 1")
        for step in ("tiles", "extract"):
            graph_pool.raise_if_stopped()
            time.sleep(0.2)
            commands.append(f"{job} {step}")
        return job

    with pytest.raises(RuntimeError, match="exited 1"):
        build_all(JOBS, build, lambda job, result: finished.append(job), 2)
    assert commands == ["no-trail tiles", "no-trail extract"]
    assert finished == ["no-trail"]


@pytest.mark.parametrize(
    "failure",
    [
        subprocess.TimeoutExpired(["valhalla_build_tiles"], 1),
        graph_pool.RebuildTimedOut("no time left to run valhalla_build_tiles"),
        KeyboardInterrupt(),
    ],
    ids=["budget", "between-commands", "interrupt"],
)
def test_the_budget_or_an_interruption_kills_the_running_builds(failure) -> None:
    assert graph_pool.kills_running_builds(failure)
    assert not graph_pool.kills_running_builds(RuntimeError("exited 1"))
    own_limit = subprocess.TimeoutExpired(["valhalla_service"], 120)
    own_limit.budget_exhausted = False
    assert not graph_pool.kills_running_builds(own_limit), "a read's own limit"


def test_the_deadline_bounds_the_wait() -> None:
    """Past the attempt's deadline the caller stops waiting on the builds: their
    commands are killed and the budget's error is raised."""

    def build(job):
        return graph_pool.subprocess_run()(["sh", "-c", "sleep 60"], capture_output=True)

    began = time.monotonic()
    with pytest.raises(graph_pool.RebuildTimedOut):
        build_all(["a", "b"], build, lambda job, r: None, 2, deadline=time.monotonic() + 0.5)
    assert time.monotonic() - began < 10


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


# `sh -c 'sleep 60 & wait'` keeps a grandchild holding the pipes: killing only the
# shell would leave `communicate` waiting the full minute for it.
SHELLS = [["sh", "-c", "sleep 60"], ["sh", "-c", "sleep 60 & wait"]]


@pytest.mark.parametrize("command", SHELLS, ids=["sleep", "grandchild"])
def test_a_kill_stops_a_running_command_and_its_children_promptly(command) -> None:
    signal = graph_pool.StopSignal()
    threading.Timer(0.3, lambda: signal.stop(kill=True)).start()
    began = time.monotonic()
    with pytest.raises(GraphBuildStopped):
        graph_pool.stoppable_run(signal, command, capture_output=True, check=True)
    assert time.monotonic() - began < 5


@pytest.mark.parametrize("command", SHELLS, ids=["sleep", "grandchild"])
def test_a_timeout_kills_the_command_and_its_children_promptly(command) -> None:
    began = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        graph_pool.stoppable_run(graph_pool.StopSignal(), command, capture_output=True, timeout=0.3)
    assert time.monotonic() - began < 5


def test_a_stop_without_a_kill_lets_a_running_command_end() -> None:
    signal = graph_pool.StopSignal()
    threading.Timer(0.1, signal.stop).start()
    result = graph_pool.stoppable_run(
        signal, ["sh", "-c", "sleep 0.5; echo done"], capture_output=True, text=True
    )
    assert result.stdout == "done\n"
    # And the same build's next command still runs.
    assert graph_pool.stoppable_run(signal, python("pass")).returncode == 0


def test_a_command_is_not_started_after_a_kill() -> None:
    signal = graph_pool.StopSignal()
    signal.stop(kill=True)
    with pytest.raises(GraphBuildStopped):
        graph_pool.stoppable_run(signal, python("pass"))


def test_the_child_class_is_the_callers() -> None:
    """`popen=` starts the child (stage timing's own Popen, say), in a session of its
    own."""
    started = []

    class Recording(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            started.append(kwargs)
            super().__init__(*args, **kwargs)

    signal = graph_pool.StopSignal()
    graph_pool.stoppable_run(signal, python("pass"), popen=Recording)
    assert started and started[0]["start_new_session"] is True
    seen = []

    def build(job):
        seen.append(graph_pool.subprocess_run(popen=Recording)(python("pass")).returncode)

    build_all(["a"], build, lambda job, r: None, 1)
    assert seen == [0] and len(started) == 2


def test_the_pipeline_runner_lets_the_other_graph_finish_when_one_fails() -> None:
    """Through `pipeline.run._run_command`, the production runner: a command that
    fails in one graph leaves the other graph's command to finish, and that graph is
    finished (its checkpoint written); the failure raised is the real one."""
    from pipeline.run import CommandFailed, _run_command

    finished = []

    def build(job):
        if job == "slow":
            return _run_command(python("import time; time.sleep(1); print('built')"))
        time.sleep(0.2)
        return _run_command(python("import sys; sys.exit(4)"))

    with pytest.raises(CommandFailed) as raised:
        build_all(["slow", "fails"], build, lambda job, r: finished.append((job, r.stdout)), 2)
    assert " exited 4: " in str(raised.value)
    assert finished == [("slow", "built\n")]


def test_the_pipeline_runner_is_killed_when_another_graph_runs_out_of_time() -> None:
    """The budget running out in one graph kills the other's command at once."""
    from pipeline.run import _run_command

    def build(job):
        if job == "slow":
            return _run_command(["sh", "-c", "sleep 60 & wait"])
        return _run_command(python("import time; time.sleep(60)"), deadline=time.monotonic() + 0.3)

    began = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired) as raised:
        build_all(["slow", "times-out"], build, lambda job, r: None, 2)
    assert raised.value.budget_exhausted is True
    assert time.monotonic() - began < 10, "the slow command was killed, not waited for"


def test_the_budget_still_ends_a_command_in_a_pool() -> None:
    """The rebuild's deadline reaches a worker's command as it does a serial one,
    marked as the budget's (the worker's retry rule reads that)."""
    from pipeline.run import _run_command

    def build(job):
        return _run_command(python("import time; time.sleep(60)"), deadline=time.monotonic() + 0.5)

    with pytest.raises(subprocess.TimeoutExpired) as raised:
        build_all(["a", "b"], build, lambda job, r: None, 2)
    assert raised.value.budget_exhausted is True


def test_a_pooled_command_is_recorded_in_the_stage_timings() -> None:
    """Each parallel graph's command keeps its timing record (#1587): the pool's
    runner starts it as a `MeasuredPopen`, and a failed or killed one is recorded too."""
    from pipeline import stage_timing
    from pipeline.run import CommandFailed, _run_command

    def build(job):
        if job == "fails":
            return _run_command(python("import sys; sys.exit(4)"))
        return _run_command(python("print('built')"))

    recorder = stage_timing.Recorder(None)
    with recorder.active(), recorder.stage("build_tiles"):
        build_all(["a", "b"], build, lambda job, r: None, 2)
        with pytest.raises(CommandFailed):
            build_all(["fails"], build, lambda job, r: None, 2)
    commands = recorder.run["stages"][0]["commands"]
    assert sorted(child["exit"] for child in commands) == [0, 0, 4]
    for child in commands:
        assert child["command"].startswith("python")
        assert child["cpu_s"] is not None and child["maxrss_bytes"] > 0
        assert child["worker_rss_at_spawn_bytes"] > 0
