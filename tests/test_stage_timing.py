"""The rebuild's per-stage timings (`pipeline.stage_timing`): observation only."""

from __future__ import annotations

import json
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

    with recorder.active(), recorder.stage("classify_stress"):
        assert outer() == 6
        stage_timing.run([sys.executable, "-c", "b = bytearray(60_000_000); b[-1] = 1"])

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
    assert stage["steps"]["outer"]["calls"] == 1
    assert stage["steps"]["outer > inner"]["calls"] == 2
    (child,) = stage["commands"]
    assert child["command"] == "python3" or child["command"].startswith("python")
    assert child["exit"] == 0
    # The child's own peak, from its wait4 rusage: at least the 60 MB it allocated.
    assert child["maxrss_bytes"] >= 60_000_000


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
