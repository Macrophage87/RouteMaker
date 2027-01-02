"""Several cloud builds in a row: scripts/cloud/queue.sh at home, box-queue.sh on the box.

On the box: the real box-rebuild.sh and box-queue.sh over the fakes of test_cloud_scripts.py, with
nothing at home running. At home: queue.sh and launch.sh against tests/fakes/strict_aws.py, which
holds them to the launcher key's policy. Nothing reaches AWS.
"""

from __future__ import annotations

import os
import re
import subprocess
import time

import pytest
import test_cloud_rehearsal as rehearsal
from test_cloud_rehearsal import COMMIT, SPOT, world  # noqa: F401 (fixture)
from test_cloud_scripts import (  # noqa: F401 (fixtures)
    BOX,
    REPO,
    another_run,
    boot_lines,
    built_tiles,
    fake,
    home,
    send,
    spot_notice,
)

QUEUE = REPO / "scripts" / "cloud" / "queue.sh"
BOX_QUEUE = REPO / "scripts" / "cloud" / "box-queue.sh"
FOLDER = "s3://bucket/rebuild-checkpoints/transfer"


# --- on the box -----------------------------------------------------------------------------------


class Box:
    names = ("cloud-20261011", "cloud-b", "cloud-c")

    def __init__(self, fake, home) -> None:  # noqa: F811
        assert send(fake, home).returncode == 0
        for name in self.names[1:]:
            another_run(fake, name)
        self.fake = fake
        self.home = fake.root / "home"
        self.queue_dir = self.home / "cloud-runs" / ".queue"
        built_tiles(fake.root / "box" / "data")
        (fake.dir / "calls.log").unlink()
        # The box's own folders go to each box-rebuild.sh the queue starts.
        self.rebuild = fake.root / "bin" / "box-rebuild-here"
        self.rebuild.write_text(
            f'#!/bin/bash\necho "$*" >>"$FAKE_DIR/asked.log"\nexec bash {BOX} --build-dir '
            f'{fake.root / "box" / "build"} --data-root {fake.root / "box" / "data"} "$@"\n'
        )
        # How each run's job ends: by the run the queue has under way.
        fire = fake.dir / "on_fire"
        fire.write_text(
            f'#!/bin/bash\nrun=$(basename "$(cat {self.queue_dir / "running"})")\n'
            'echo "$run" >>"$FAKE_DIR/fired-runs.log"\n'
            'cat "$FAKE_DIR/job-$run" 2>/dev/null >"$FAKE_DIR/job_status" ||'
            ' echo succeeded >"$FAKE_DIR/job_status"\n'
        )
        fire.chmod(0o755)
        self.env = {
            **fake.env,
            "CLOUD_QUEUE_BOX": str(self.rebuild),
            "CLOUD_QUEUE_REPO": str(fake.root / "RouteMaker"),
            "CLOUD_POLL_S": "1",
        }

    def record(self) -> str:
        return (self.fake.bucket / "bucket/rebuild-checkpoints/transfer/queue.txt").read_text()

    def states(self) -> list[str]:
        return re.findall(r"^run=([a-z]+)\|", self.record(), re.M)

    def field(self, name: str) -> str:
        return re.search(rf"^{name}=(.*)$", self.record(), re.M)[1]

    def write(self, *options: str) -> None:
        lines = ["queue=20270102T190000Z", "box=i-0aaaaaaaaaaaaaaaa", "state=starting"]
        lines += ["updated=0", "why="]
        for i, name in enumerate(self.names):
            lines.append(f"run=queued|1|{name}|{'a' * 40}|{options[i] if options else ''}")
        path = self.fake.bucket / "bucket/rebuild-checkpoints/transfer/queue.txt"
        path.write_text("\n".join(lines) + "\n")

    def begin(self, **env: str) -> None:
        """What launch.sh's command does on the box: the queue taken, then the first run."""
        env = {**self.env, **env}
        first = f"{FOLDER}/{self.names[0]}"
        began = ["bash", str(BOX_QUEUE), "begin", f"{FOLDER}/queue.txt", first]
        subprocess.run(began, env=env, check=True, timeout=30, capture_output=True)
        with (self.home / "cloud-rebuild.log").open("a") as log:
            subprocess.run(["bash", str(self.rebuild), first], env=env, stdout=log, stderr=log)

    def boot(self, **env: str) -> None:
        """The box starts again: the crontab's one line runs, as cron runs it."""
        (self.fake.dir / "powered_off").unlink(missing_ok=True)
        [line] = boot_lines(self.fake)
        command = line.removeprefix("@reboot ").removesuffix(" # rm-box-rebuild")
        subprocess.run(["sh", "-c", command], env={**self.env, **env}, cwd="/", timeout=60)

    def until(self, reached, limit: int = 50) -> None:
        end = time.monotonic() + limit
        while not reached():
            assert time.monotonic() < end, self.log()[-4000:] + self.record()
            time.sleep(0.1)

    def until_off(self) -> None:
        self.until((self.fake.dir / "powered_off").exists)
        # the power-off is the last thing but each script's own exit
        time.sleep(0.5)

    def log(self) -> str:
        return (self.home / "cloud-rebuild.log").read_text()

    def lines(self, name: str) -> list[str]:
        path = self.fake.dir / name
        return path.read_text().splitlines() if path.exists() else []

    def result(self, name: str) -> bool:
        return (self.fake.in_bucket("in").parent.parent / name / "out" / "SHA256SUMS").exists()


@pytest.fixture
def box(fake, home) -> Box:  # noqa: F811
    return Box(fake, home)


def test_three_builds_run_one_after_another_with_the_pc_off(box) -> None:
    keep = box.fake.root / "keep.py"
    keep.write_text("")
    box.env |= {"CLOUD_KEEP": str(keep), "CLOUD_SHIP_DATA": "/bin/true"}
    box.write("", "--beta --keep --deadline-hours 30", "--report-wait-min 5")
    box.begin()
    box.until_off()

    assert box.states() == ["done", "done", "done"], box.log()[-3000:]
    assert box.field("state") == "finished"
    assert box.lines("fired-runs.log") == list(box.names), "in order, each once"
    assert all(box.result(name) for name in box.names)
    order = box.lines("s3-order.log")
    uploaded = [
        next(i for i, x in enumerate(order) if f"{n}/out/SHA256SUMS" in x) for n in box.names
    ]
    assert uploaded == sorted(uploaded)
    calls = box.fake.calls()
    fires = [m.start() for m in re.finditer(r"run_rebuild_now --fresh", calls)]
    sends = [calls.index(f"{n}/out/SHA256SUMS --only-show-errors") for n in box.names]
    assert fires[1] > sends[0] and fires[2] > sends[1], "each result up before the next begins"
    # launch.sh's --beta is box-rebuild.sh's --beta-bundle; the checks alone come first
    asked = box.lines("asked.log")
    options = f"--beta-bundle --keep --deadline-hours 30 {FOLDER}/cloud-b"
    assert asked[1:3] == [f"--preflight-only {options}", options]
    assert f"sudo shutdown -P +{36 * 60} " in calls, "a dead-man power-off for each run"
    assert calls.count("sudo poweroff") == 1, "the box stays up between the runs"
    assert boot_lines(box.fake) == []
    assert (box.fake.dir / "launch-marker").read_text().split()[1] == f"{FOLDER}/cloud-c"


def test_a_failed_build_ends_the_queue_and_keeps_its_files(box) -> None:
    box.write()
    (box.fake.dir / "job-cloud-b").write_text("failed\n")
    box.begin()
    box.until_off()

    assert box.states() == ["done", "failed", "queued"], box.log()[-3000:]
    assert box.field("state") == "stopped" and box.field("why").startswith("cloud-b: ")
    assert box.lines("fired-runs.log") == ["cloud-20261011", "cloud-b"], "the third never began"
    assert not (box.home / "cloud-runs" / "cloud-c").exists()
    failed = box.home / "cloud-runs" / "cloud-b"
    assert list(failed.glob("rebuild-*.log.gz")) and (failed / "in" / "db.tar").exists()
    assert boot_lines(box.fake) == [] and not (box.queue_dir / "running").exists()


def test_a_build_that_does_not_fit_ends_the_queue_before_it_changes_anything(box) -> None:
    box.write("", "--disk-gb 900", "")
    box.begin()
    box.until_off()

    assert box.states() == ["done", "failed", "queued"], box.log()[-3000:]
    assert "nothing was changed: box-rebuild: the box has" in box.field("why")
    assert box.lines("asked.log")[-1].startswith("--preflight-only ")
    runs = box.home / "cloud-runs"
    assert not (runs / "cloud-b").exists(), "only its checks ran"
    assert (runs / "cloud-20261011" / "out" / "SHA256SUMS").exists(), "nothing was pruned for it"
    assert boot_lines(box.fake) == []


def test_runs_made_from_one_dump_clear_the_finished_ones_bulk(box) -> None:
    """The three have one read_at (send-inputs.sh --restamp): the finished run's result goes from
    the box before the next one fetches, and no dump goes."""
    box.write()
    box.begin()
    box.until_off()
    runs = box.home / "cloud-runs"
    assert not (runs / "cloud-b" / "out").exists() and (runs / "cloud-b" / "in" / "db.tar").exists()
    assert (runs / "cloud-c" / "out" / "SHA256SUMS").exists(), "the last one's stays to look at"


def test_a_reclaim_in_the_middle_goes_on_with_that_run_and_then_the_rest(box) -> None:
    box.write()
    (box.fake.dir / "job-cloud-b").write_text("doing\n" * 300)
    box.begin()
    box.until(lambda: box.lines("fired-runs.log")[-1:] == ["cloud-b"] and box.result(box.names[0]))
    box.until(lambda: "FROM procrastinate_jobs WHERE id" in box.fake.calls()[-4000:])
    out = subprocess.run(
        # This test's own box only, by its folder: another test's may be running beside it.
        ["pgrep", "-f", rf"bash {BOX} --build-dir {box.fake.root}/.*{FOLDER}/cloud-b$"],
        capture_output=True,
        text=True,
    )
    assert out.stdout.split()
    for pid in out.stdout.split():
        subprocess.run(["kill", "-TERM", pid], check=False)
    lock = box.home / "cloud-runs" / ".box-rebuild.lock"
    box.until(lambda: subprocess.run(["flock", "-n", str(lock), "true"]).returncode == 0)
    time.sleep(0.5)
    assert box.states() == ["done", "running", "queued"] and box.field("state") == "running"
    assert "--from-boot" in boot_lines(box.fake)[0] and "cloud-b" in boot_lines(box.fake)[0]
    assert "sudo poweroff" not in box.fake.calls()

    (box.fake.dir / "job_status").write_text("doing\nsucceeded\n")
    box.boot()
    box.until_off()
    assert box.states() == ["done", "done", "done"], box.log()[-3000:]
    assert box.lines("fired-runs.log") == list(box.names), "the same job, not a second one"


def test_a_reclaim_between_two_runs_starts_the_next_one_at_the_boot(box) -> None:
    """The box is taken back once the first run is recorded, before the second has begun."""
    box.write()
    subprocess.run(
        ["bash", str(BOX_QUEUE), "begin", f"{FOLDER}/queue.txt", f"{FOLDER}/{box.names[0]}"],
        env=box.env,
        check=True,
    )
    nothing = box.fake.root / "bin" / "setsid"  # the background start is lost with the box
    nothing.write_text("#!/bin/sh\nexit 0\n")
    nothing.chmod(0o755)
    path = f"{nothing.parent}:{os.environ['PATH']}"
    done = subprocess.run(
        ["bash", str(box.queue_dir / "box-queue.sh"), "ended", f"{FOLDER}/{box.names[0]}", "0"],
        env={**box.env, "PATH": path},
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    nothing.unlink()
    [line] = boot_lines(box.fake)
    assert "box-queue.sh next --from-boot" in line
    box.boot()
    box.until_off()
    assert box.states() == ["done", "done", "done"], box.log()[-3000:]
    assert box.lines("fired-runs.log") == ["cloud-b", "cloud-c"]


def test_checks_that_fail_because_aws_takes_the_box_back_are_not_the_runs(
    box,
    spot_notice,  # noqa: F811
) -> None:
    box.write("", "--disk-gb 900", "")
    first = f"{FOLDER}/{box.names[0]}"
    for args in (["begin", f"{FOLDER}/queue.txt", first], ["ended", first, "0"]):
        with (box.home / "cloud-rebuild.log").open("a") as log:
            subprocess.run(
                ["bash", str(BOX_QUEUE), *args],
                env={**box.env, "CLOUD_IMDS": spot_notice},
                stdout=log,
                stderr=log,
                check=True,
            )
    box.until(lambda: "starts when it returns" in box.log())
    time.sleep(0.5)
    assert box.states() == ["done", "running", "queued"]
    assert "box-queue.sh next --from-boot" in boot_lines(box.fake)[0]


def test_a_stop_from_home_is_seen_at_the_next_turn(box) -> None:
    box.write()
    hook = box.fake.dir / "on_fire"
    record = box.fake.bucket / "bucket/rebuild-checkpoints/transfer/queue.txt"
    hook.write_text(
        hook.read_text()
        + f"sed -i 's/^state=.*/state=stopped/; s/^run=queued/run=canceled/' {record}\n"
    )
    box.begin()
    box.until_off()
    assert box.states() == ["done", "canceled", "canceled"]
    assert box.result(box.names[0]) and box.lines("fired-runs.log") == [box.names[0]]


def test_a_run_outside_any_queue_is_as_before(box) -> None:
    box.write()
    box.begin()
    box.until_off()
    (box.fake.dir / "powered_off").unlink()
    url = another_run(box.fake, "cloud-d")
    before = box.record()
    done = subprocess.run(["bash", str(box.rebuild), url], env=box.env, capture_output=True)
    assert done.returncode == 0
    assert box.record() == before and (box.fake.dir / "powered_off").exists()


# --- at home --------------------------------------------------------------------------------------

GIT = f"""#!/usr/bin/env bash
case "$*" in
  *rev-parse*) echo {COMMIT} ;;
  *"cat-file -e {"d" * 40}"*) exit 1 ;;
esac
exit 0
"""


class AtHome:
    def __init__(self, world) -> None:  # noqa: F811
        self.world = world
        (world.root / "bin" / "git").write_text(GIT)
        self.env = {**world.env, "CLOUD_BUCKET": "bucket"}

    def inputs(self, name: str, commit: str = COMMIT) -> None:
        folder = self.world.obj(f"{FOLDER}/{name}/in")
        folder.mkdir(parents=True)
        (folder / "MANIFEST.txt").write_text(f"run={name}\ncommit={commit}\n")
        (folder / "db.tar").write_text("dump")
        sums = subprocess.run(
            ["sha256sum", "MANIFEST.txt", "db.tar"], cwd=folder, capture_output=True, text=True
        )
        (folder / "SHA256SUMS").write_text(sums.stdout)

    def put(self, name: str, text: str = "x") -> None:
        path = self.world.obj(f"{FOLDER}/{name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def queue(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(QUEUE), *args],
            env={**self.env, **env},
            cwd=self.world.root,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def start(self, text: str, *args: str) -> subprocess.CompletedProcess:
        (self.world.root / "runs.txt").write_text(text)
        return self.queue("start", *args, "runs.txt")

    def record(self) -> str:
        return self.world.obj(f"{FOLDER}/queue.txt").read_text()


@pytest.fixture
def at_home(world) -> AtHome:  # noqa: F811
    here = AtHome(world)
    for name in ("run-a", "run-b", "run-c"):
        here.inputs(name)
    return here


LIST = "# the next states\nrun-a --beta --keep\n\nrun-b --beta  --disk-gb 200\nrun-c\n"


def test_start_checks_every_run_starts_the_first_and_leaves_the_box_to_it(at_home) -> None:
    at_home.world.set_box(rebuild_steps=500)
    done = at_home.start(LIST)

    assert done.returncode == 0, done.stdout + done.stderr
    for n in range(1, 6):
        assert re.search(rf"^Test {n} of 5: .* \.\.\. PASS$", done.stdout, re.M)
    assert "ALL 10 TESTS PASSED. You can walk away." in done.stdout
    assert re.match(r"queue: PASSED\. Log: ", done.stdout.splitlines()[-1])
    record = at_home.record()
    assert f"box={SPOT}\nstate=starting\n" in record
    assert re.search(rf"^run=queued\|\d+\|run-b\|{COMMIT}\|--beta --disk-gb 200$", record, re.M)
    state = at_home.world.state()
    assert state["instances"][SPOT]["state"] == "running", "never stopped by the PC"
    [rebuild] = [c for c in state["commands"].values() if c["kind"] == "rebuild"]
    script = rebuild["script"]
    assert f"queue={FOLDER}/queue.txt" in script
    assert script.index("box-queue.sh begin") < script.index('scripts/cloud/box-rebuild.sh "${')
    assert "box_args=(--beta-bundle --keep )" in script and f"run_url={FOLDER}/run-a" in script
    rehearsal.assert_clean(at_home.world)


def test_a_runs_line_may_set_the_worker_counts(at_home) -> None:
    at_home.world.set_box(rebuild_steps=500)
    counts = "--graph-parallelism 2 --conflation-workers 1 --extract-writers 1"
    done = at_home.start(f"run-a {counts}\nrun-b {counts}\n")

    assert done.returncode == 0, done.stdout + done.stderr
    assert re.search(rf"\|run-b\|{COMMIT}\|{counts}$", at_home.record(), re.M)
    commands = at_home.world.state()["commands"].values()
    [rebuild] = [c for c in commands if c["kind"] == "rebuild"]
    assert f"box_args=({counts} )" in rebuild["script"]


def test_check_writes_and_starts_nothing(at_home) -> None:
    done = at_home.start(LIST, "--check")
    assert done.returncode == 0 and "nothing was written or started" in done.stdout
    assert not at_home.world.obj(f"{FOLDER}/queue.txt").exists()
    assert "ec2 start-instances" not in at_home.world.ops()


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("# none\n", "lists no run"),
        ("run-a\nrun-a\n", "lists run-a twice"),
        ("run-a --notes\n", "a queue does not take --notes"),
        ("run-a --disk-gb lots\n", "--disk-gb does not take 'lots'"),
        ("run-a --extract-writers 0\n", "--extract-writers does not take '0'"),
        ("run-a --deadline-hours 47\n", "--deadline-hours does not take '47'"),
        ("run-a --fresh\n", "--fresh goes with --refire"),
        ("run-a\nrun-x\n", "send its inputs first"),
        ("run-a\nrun-old\n", "older than queues"),
        ("run-a\nrun-cut\n", "is not the file its SHA256SUMS names"),
        ("run-a\nrun-failed\n", "add --refire to its line"),
        ("run-a; rm x\n", "must be lowercase"),
    ],
)
def test_a_list_with_a_mistake_starts_nothing(at_home, text, said) -> None:
    at_home.inputs("run-old", commit="d" * 40)
    at_home.inputs("run-failed")
    at_home.put("run-failed/failed/REASON.txt")
    at_home.inputs("run-cut")
    meta = at_home.world.dir / "s3meta/bucket/rebuild-checkpoints/transfer/run-cut/in/db.tar.json"
    meta.parent.mkdir(parents=True)
    meta.write_text('{"ETag": "x", "Metadata": {"sha256": "another"}}')
    done = at_home.start(text)
    assert done.returncode != 0 and said in done.stderr, done.stdout + done.stderr
    assert "queue: FAILED" in done.stderr.splitlines()[-1]
    assert not at_home.world.obj(f"{FOLDER}/queue.txt").exists()
    assert "ec2 start-instances" not in at_home.world.ops()


def test_the_same_list_again_leaves_out_what_is_done(at_home) -> None:
    at_home.world.set_box(rebuild_steps=500)
    at_home.put("run-a/out/SHA256SUMS")
    at_home.put("run-b/failed/REASON.txt")
    done = at_home.start("run-a\nrun-b --refire\nrun-c\n")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "SKIPPED (it has its result already; left out)" in done.stdout
    assert re.findall(r"^run=queued\|\d+\|(\S+?)\|", at_home.record(), re.M) == ["run-b", "run-c"]


def test_a_first_run_that_cannot_start_ends_the_queue(at_home) -> None:
    at_home.world.set_box(preflight_ok=False, preflight_stdout="Test 1 of 1: room ... FAIL\n")
    done = at_home.start(LIST)
    assert done.returncode != 0 and "nothing runs" in done.stdout
    assert "state=stopped" in at_home.record() and "run=queued" not in at_home.record()
    assert at_home.world.state()["instances"][SPOT]["state"] in ("stopping", "stopped")


def under_way(at_home, state: str = "running") -> None:
    at_home.put(
        "queue.txt",
        f"queue=20270102T190000Z\nbox={SPOT}\nstate={state}\nupdated=1798934400\n"
        "why=run-b: no room\n"
        f"run=done|1798930800|run-a|{COMMIT}|--beta\n"
        f"run={'running' if state == 'running' else 'failed'}|1798934400|run-b|{COMMIT}|\n"
        f"run=queued|1798930000|run-c|{COMMIT}|\n",
    )


def test_status_says_what_is_done_running_and_queued(at_home) -> None:
    assert at_home.queue("status").stdout == "No queue.\n"
    under_way(at_home)
    at_home.put("run-b/status.txt", "run=run-b step=wait disk=61%\n")
    done = at_home.queue("status")
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    assert "WAITING: the box is stopped" in lines[0]
    assert re.match(r"1 of 3  done +run-a \(--beta\) .* Result: s3://", lines[1])
    assert re.match(r"2 of 3  RUNNING +run-b since ", lines[2]) and "step=wait" in lines[3]
    assert re.match(r"3 of 3  queued +run-c$", lines[4])
    under_way(at_home, "stopped")
    done = at_home.queue("status")
    assert "STOPPED: run-b: no room" in done.stdout and "2 of 3  FAILED" in done.stdout
    rehearsal.assert_clean(at_home.world)


def test_stop_cancels_what_has_not_begun(at_home) -> None:
    under_way(at_home)
    done = at_home.queue("stop")
    assert done.returncode == 0 and done.stdout.splitlines()[-1] == "queue: PASSED"
    assert (
        "state=stopped" in at_home.record() and "run=canceled|1798930000|run-c|" in at_home.record()
    )
    assert "run=running|1798934400|run-b|" in at_home.record()
    again = at_home.queue("stop")
    assert again.returncode != 0 and "no queue is under way" in again.stderr


def test_while_a_queue_is_under_way_nothing_else_takes_the_box(at_home) -> None:
    under_way(at_home)
    second = at_home.start("run-c\n")
    assert second.returncode != 0 and "End it first with queue.sh stop" in second.stderr
    at_home.inputs("run-d")
    launched = at_home.world.launch("--no-send", "--no-import", f"{FOLDER}/run-d")
    assert launched.returncode != 0 and "working through a queue" in launched.stderr
    attached = at_home.world.launch("--no-import", "--attach", f"{FOLDER}/run-b")
    assert attached.returncode != 0 and "working through a queue" in attached.stderr
    assert "ec2 start-instances" not in at_home.world.ops()
    assert "ec2 stop-instances" not in at_home.world.ops()
