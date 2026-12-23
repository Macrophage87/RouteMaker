"""The rebuild's per-stage timings (`pipeline.stage_timing`): observation only."""

from __future__ import annotations

import json
import signal
import subprocess
import sys

import pytest

from pipeline import stage_timing
from pipeline.rebuild import RebuildFailed, Stage, run_rebuild


def _cgroup(tmp_path, anon=3 * 2**30, file=2**30):
    root = tmp_path / "cgroup"
    root.mkdir()
    (root / "memory.stat").write_text(f"anon {anon}\nfile {file}\nkernel 123\n")
    (root / "memory.current").write_text(str(anon + file))
    (root / "memory.peak").write_text(str(anon + file + 5))
    return root


def test_a_stage_records_time_memory_steps_and_children(tmp_path):
    out = tmp_path / "reports" / stage_timing.TIMINGS_NAME
    recorder = stage_timing.Recorder(out, {"job_id": 7}, cgroup=_cgroup(tmp_path), interval=0.01)

    @stage_timing.step
    def inner(x):
        return x * 2

    @stage_timing.step
    def outer():
        return inner(1) + inner(2)

    # More than the worker holds, so the child's peak cannot be the worker's resident set
    # carried into it (which `ru_maxrss` also counts); `b"x" * n` touches every page.
    worker = stage_timing._own_rss()
    size = worker + 200 * 2**20
    with recorder.active(), recorder.stage("classify_stress"):
        assert outer() == 6
        stage_timing.run([sys.executable, "-c", f"b = b'x' * {size}"])

    run = json.loads(out.read_text())["runs"][-1]
    assert run["job_id"] == 7
    (stage,) = run["stages"]
    assert stage["stage"] == "classify_stress" and stage["outcome"] == "completed"
    assert stage["wall_s"] >= 0 and stage["cpu_s"] >= 0
    assert stage["anon_max_bytes"] == 3 * 2**30
    assert stage["memory_end"]["cgroup"] == {
        "anon": 3 * 2**30,
        "file": 2**30,
        "current": 4 * 2**30,
        "peak": 4 * 2**30 + 5,
    }
    assert stage["steps"]["test_stage_timing.outer"]["calls"] == 1
    assert stage["steps"]["test_stage_timing.outer > test_stage_timing.inner"]["calls"] == 2
    (child,) = stage["commands"]
    assert child["command"] == "python3" or child["command"].startswith("python")
    assert child["exit"] == 0
    # The worker's resident set as it started the child, and the child's own peak from its
    # wait4 rusage: at least what it allocated, and so above the worker's.
    assert child["worker_rss_at_spawn_bytes"] >= worker // 2
    assert child["maxrss_bytes"] >= size > child["worker_rss_at_spawn_bytes"]


def test_a_step_keeps_the_highest_memory_seen_while_it_ran(tmp_path):
    """A short rise inside one step is that step's (and its outer step's) and no other's."""
    root = _cgroup(tmp_path, anon=100)
    recorder = stage_timing.Recorder(cgroup=root, interval=3600)

    def hold(anon):
        (root / "memory.stat").write_text(f"anon {anon}\nfile 1\n")
        recorder._sampler._take()

    with recorder.active(), recorder.stage("inject_tags"):
        with recorder.step("outer"):
            with recorder.step("spike"):
                hold(900)
                hold(200)
            with recorder.step("quiet"):
                hold(300)
        with recorder.step("later"):
            hold(150)
    steps = recorder.run["stages"][0]["steps"]
    assert {name: step["anon_max_bytes"] for name, step in steps.items()} == {
        "outer > spike": 900,
        "outer > quiet": 300,
        "outer": 900,
        "later": 150,
    }


def test_a_short_steps_memory_counts_for_its_outer_step_and_stage(tmp_path):
    root = _cgroup(tmp_path, anon=100)
    recorder = stage_timing.Recorder(cgroup=root, interval=3600)
    with recorder.active(), recorder.stage("inject_tags"):
        with recorder.step("outer"):
            with recorder.step("short"):
                (root / "memory.stat").write_text("anon 900\nfile 1\n")
            (root / "memory.stat").write_text("anon 100\nfile 1\n")
    stage = recorder.run["stages"][0]
    assert stage["anon_max_bytes"] == stage["steps"]["outer"]["anon_max_bytes"] == 900


def test_a_command_that_times_out_is_recorded_as_killed():
    recorder = stage_timing.Recorder(None)
    with recorder.active(), recorder.stage("build_tiles"):
        with pytest.raises(subprocess.TimeoutExpired):
            stage_timing.run(["sleep", "5"], timeout=0.2)
    (stage,) = recorder.run["stages"]
    (child,) = stage["commands"]
    assert child["command"] == "sleep"
    # Killed at the timeout, and reaped, so its own usage is still there.
    assert child["exit"] == -signal.SIGKILL
    assert 0.2 <= child["wall_s"] < 5
    assert child["cpu_s"] is not None and child["maxrss_bytes"] > 0
    assert child["worker_rss_at_spawn_bytes"] > 0


def test_a_quiet_step_is_summed_and_named_by_its_class():
    class Writer:
        @stage_timing.step(quiet=True)
        def flush(self):
            return 1

    recorder = stage_timing.Recorder(None)
    with recorder.active(), recorder.stage("write_segments"):
        assert sum(Writer().flush() for _ in range(3)) == 3
    (stage,) = recorder.run["stages"]
    assert stage["steps"]["test_stage_timing.Writer.flush"]["calls"] == 3


def test_a_runner_of_its_own_records_through_measured_popen():
    """The hook for a pool that starts its own children."""
    recorder = stage_timing.Recorder(None)
    with recorder.active(), recorder.stage("build_tiles"):
        process = stage_timing.MeasuredPopen([sys.executable, "-c", "pass"])
        process.wait()
        stage_timing.record_command([sys.executable, "-c", "pass"], process, 0.1)
    (child,) = recorder.run["stages"][0]["commands"]
    assert child["exit"] == 0 and child["maxrss_bytes"] > 0
    assert child["worker_rss_at_spawn_bytes"] == process.rss_at_spawn > 0


def test_a_sampler_that_fails_to_start_fails_the_stage_cleanly(tmp_path, monkeypatch):
    def broken(self):
        raise RuntimeError("no thread")

    monkeypatch.setattr(stage_timing._Sampler, "__enter__", broken)
    recorder = stage_timing.Recorder(None, cgroup=_cgroup(tmp_path))
    with pytest.raises(RuntimeError, match="no thread"), recorder.stage("elevation"):
        pass
    assert recorder.run["stages"][0]["outcome"] == "failed"


def test_without_a_cgroup_only_rusage_is_recorded(tmp_path):
    recorder = stage_timing.Recorder(None, cgroup=tmp_path / "absent")
    with recorder.active(), recorder.stage("elevation"):
        pass
    (stage,) = recorder.run["stages"]
    assert stage["memory_end"]["cgroup"] == {}
    assert stage["anon_max_bytes"] is None
    assert stage["memory_end"]["maxrss_bytes"] > 0


def test_a_step_outside_a_rebuild_is_a_plain_call():
    @stage_timing.step
    def double(x, *, by=2):
        return x * by

    assert double(3, by=3) == 9
    assert double.__name__ == "double"


def test_run_behaves_as_subprocess_run():
    """`_run_command` relies on these: separate streams, CalledProcessError with
    both, TimeoutExpired."""
    script = "import sys; print('out'); print('err', file=sys.stderr)"
    done = stage_timing.run([sys.executable, "-c", script])
    assert (done.returncode, done.stdout, done.stderr) == (0, "out\n", "err\n")
    with pytest.raises(subprocess.CalledProcessError) as failed:
        stage_timing.run([sys.executable, "-c", script + "; sys.exit(3)"])
    assert failed.value.returncode == 3
    assert (failed.value.stdout, failed.value.stderr) == ("out\n", "err\n")
    with pytest.raises(subprocess.TimeoutExpired):
        stage_timing.run(["sleep", "5"], timeout=0.2)


def test_run_rebuild_writes_every_stage_and_keeps_the_failed_attempt(tmp_path):
    out = tmp_path / "reports" / stage_timing.TIMINGS_NAME

    def fail():
        raise ValueError("boom")

    handlers = {stage: (lambda: None) for stage in Stage}
    handlers[Stage.BUILD_TILES] = fail
    with pytest.raises(RebuildFailed):
        run_rebuild(handlers, timings_path=out, timings_label={"job_id": 1})
    first = json.loads(out.read_text())["runs"]
    assert [s["stage"] for s in first[-1]["stages"]][-1] == Stage.BUILD_TILES.value
    assert first[-1]["stages"][-1]["outcome"] == "failed"

    # A second attempt is added beside the first, not over it.
    out.write_text(json.dumps({"runs": [{**first[-1], "started_at": "earlier"}]}))
    report = run_rebuild(
        {stage: (lambda: None) for stage in Stage}, timings_path=out, timings_label={"job_id": 1}
    )
    assert report.succeeded
    runs = json.loads(out.read_text())["runs"]
    assert len(runs) == 2
    assert [s["stage"] for s in runs[-1]["stages"]] == [stage.value for stage in Stage]
    assert all(s["outcome"] == "completed" for s in runs[-1]["stages"])


def test_an_unwritable_timings_file_does_not_fail_the_rebuild(tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("")
    report = run_rebuild(
        {stage: (lambda: None) for stage in Stage}, timings_path=blocked / "x" / "t.json"
    )
    assert report.succeeded
