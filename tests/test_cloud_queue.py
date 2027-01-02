"""Several cloud builds in a row: scripts/cloud/queue.sh at home, box-queue.sh on the box.

On the box: the real box-rebuild.sh and box-queue.sh over the fakes of test_cloud_scripts.py, with
nothing at home running. At home: queue.sh and launch.sh against tests/fakes/strict_aws.py, which
holds them to the launcher key's policy. Nothing reaches AWS.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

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
ID = "20260102T190000Z"
LIST_URL = f"{FOLDER}/queue-{ID}.txt"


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

    def s3(self, name: str) -> Path:
        return self.fake.bucket / "bucket/rebuild-checkpoints/transfer" / name

    def write(self, *options: str) -> None:
        """What queue.sh start writes, once."""
        lines = ["box=i-0aaaaaaaaaaaaaaaa", f"at={int(time.time())}"]
        for i, name in enumerate(self.names):
            lines.append(f"run {name} {'a' * 40} {options[i] if options else ''}")
        self.s3(f"queue-{ID}.txt").write_text("\n".join(lines) + "\n")

    def stop(self) -> None:
        self.s3(f"queue-{ID}.stop").write_text("stopped\n")

    def reason(self, name: str) -> str:
        path = self.s3(f"{name}/failed/REASON.txt")
        return path.read_text() if path.exists() else ""

    def sent(self) -> dict[str, bytes]:
        """Every object in the bucket."""
        found = self.fake.bucket.rglob("*")
        return {str(p): p.read_bytes() for p in found if p.is_file()}

    def take(self, **env: str) -> subprocess.CompletedProcess:
        """launch.sh's command on the box, up to its first box-rebuild.sh."""
        first = f"{FOLDER}/{self.names[0]}"
        marker = self.fake.dir / "launch-marker"
        if not marker.exists():
            marker.write_text(f"{int(time.time())} {first}\n")
        began = ["bash", str(BOX_QUEUE), "begin", LIST_URL, first]
        env = {**self.env, **env}
        return subprocess.run(began, env=env, timeout=30, capture_output=True, text=True)

    def begin(self, **env: str) -> None:
        took = self.take(**env)
        assert took.returncode == 0, took.stderr
        self.build(**env)

    def build(self, **env: str) -> None:
        """box-rebuild.sh as launch.sh runs it for the first run."""
        env = {**self.env, **env}
        with (self.home / "cloud-rebuild.log").open("a") as log:
            first = f"{FOLDER}/{self.names[0]}"
            subprocess.run(["bash", str(self.rebuild), first], env=env, stdout=log, stderr=log)

    def ended(self, **env: str) -> subprocess.CompletedProcess:
        """The first run has its result, and box-rebuild.sh says so."""
        out = self.s3(self.names[0]) / "out"
        out.mkdir()
        (out / "SHA256SUMS").write_text("x\n")
        ended = ["bash", str(self.queue_dir / "box-queue.sh"), "ended"]
        with (self.home / "cloud-rebuild.log").open("a") as log:
            return subprocess.run(
                [*ended, f"{FOLDER}/{self.names[0]}", "0"],
                env={**self.env, **env},
                stdout=log,
                stderr=log,
            )

    def lost_after_the_first(self) -> None:
        """A reclaim between two runs: the next step, started in the background, is gone."""
        nothing = self.fake.root / "bin" / "setsid"
        asked = self.fake.dir / "setsid-asked"  # it is started in the background
        nothing.write_text(f"#!/bin/sh\ntouch {asked}\n")
        nothing.chmod(0o755)
        assert self.take().returncode == 0
        assert self.ended(PATH=f"{nothing.parent}:{os.environ['PATH']}").returncode == 0
        self.until(asked.exists)
        nothing.unlink()
        assert "box-queue.sh next --from-boot" in boot_lines(self.fake)[0]

    def reclaimed_in(self, name: str) -> None:
        """A reclaim in the middle of that run's build."""
        self.until(lambda: self.lines("fired-runs.log")[-1:] == [name])
        self.until(lambda: "FROM procrastinate_jobs WHERE id" in self.fake.calls()[-4000:])
        # This test's own box only, by its folder: another test's may be running beside it.
        pattern = rf"bash {BOX} --build-dir {self.fake.root}/.*{FOLDER}/{name}$"
        found = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True)
        assert found.stdout.split()
        for pid in found.stdout.split():
            subprocess.run(["kill", "-TERM", pid], check=False)
        lock = self.home / "cloud-runs" / ".box-rebuild.lock"
        self.until(lambda: subprocess.run(["flock", "-n", str(lock), "true"]).returncode == 0)
        time.sleep(0.5)
        assert "--from-boot" in boot_lines(self.fake)[0] and name in boot_lines(self.fake)[0]
        assert "sudo poweroff" not in self.fake.calls(), "the shutdown is AWS's"

    def boot(self, **env: str) -> None:
        """The box starts again: the crontab's one line runs, as cron runs it."""
        (self.fake.dir / "powered_off").unlink(missing_ok=True)
        [line] = boot_lines(self.fake)
        command = line.removeprefix("@reboot ").removesuffix(" # rm-box-rebuild")
        subprocess.run(["sh", "-c", command], env={**self.env, **env}, cwd="/", timeout=60)

    def until(self, reached, limit: int = 50) -> None:
        end = time.monotonic() + limit
        while not reached():
            assert time.monotonic() < end, self.log()[-4000:]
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

    assert all(box.result(name) for name in box.names), box.log()[-3000:]
    assert box.lines("fired-runs.log") == list(box.names), "in order, each once"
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
    wrote = [x for x in order if "/queue-" in x]
    assert not wrote, "the box never writes the queue's own objects"


def test_a_failed_build_ends_the_queue_and_keeps_its_files(box) -> None:
    box.write()
    (box.fake.dir / "job-cloud-b").write_text("failed\n")
    box.begin()
    box.until_off()

    assert box.result(box.names[0]) and "step=wait" in box.reason("cloud-b"), box.log()[-3000:]
    assert box.lines("fired-runs.log") == ["cloud-20261011", "cloud-b"], "the third never began"
    assert not (box.home / "cloud-runs" / "cloud-c").exists()
    failed = box.home / "cloud-runs" / "cloud-b"
    assert list(failed.glob("rebuild-*.log.gz")) and (failed / "in" / "db.tar").exists()
    assert boot_lines(box.fake) == [] and not (box.queue_dir / "running").exists()
    again = box.take()
    assert again.returncode != 0 and "is over on this box" in again.stderr, "SSM's second try"


def test_a_build_that_does_not_fit_ends_the_queue_before_it_changes_anything(box) -> None:
    box.write("", "--disk-gb 900", "")
    box.begin()
    box.until_off()

    assert "step=preflight\nreason=nothing was changed: the box has" in box.reason("cloud-b")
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
    box.reclaimed_in("cloud-b")
    (box.fake.dir / "job_status").write_text("doing\nsucceeded\n")
    box.boot()
    box.until_off()
    assert box.result("cloud-c"), box.log()[-3000:]
    assert box.lines("fired-runs.log") == list(box.names), "the same job, not a second one"


def test_a_reclaim_between_two_runs_starts_the_next_one_at_the_boot(box) -> None:
    box.write()
    box.lost_after_the_first()
    box.boot()
    box.until_off()
    assert box.lines("fired-runs.log") == ["cloud-b", "cloud-c"], box.log()[-3000:]


@pytest.mark.parametrize("when", ["in a run", "between runs"])
def test_a_box_that_comes_back_to_a_stopped_queue_does_nothing_and_powers_off(box, when) -> None:
    """The spot box is reclaimed, the owner stops its queue and starts another on the on-demand
    box, and then AWS starts the old box again."""
    box.write()
    if when == "in a run":
        (box.fake.dir / f"job-{box.names[0]}").write_text("doing\n" * 300)
        runner = threading.Thread(target=box.begin)
        runner.start()
        box.reclaimed_in(box.names[0])
        runner.join()
    else:
        box.lost_after_the_first()
    box.stop()
    box.s3("queue-20260103T190000Z.txt").write_text("box=i-0bbbbbbbbbbbbbbbb\nat=1\n")
    before, fired = box.sent(), box.lines("fired-runs.log")
    assert "was stopped" in box.take().stderr, "nor does SSM's second try of the launch"
    box.boot()
    box.until_off()
    assert box.sent() == before, "nothing is written"
    assert box.lines("fired-runs.log") == fired and "cloud-b" not in fired
    assert boot_lines(box.fake) == []


def test_a_box_that_cannot_ask_for_the_stop_starts_nothing(box) -> None:
    box.write()
    box.lost_after_the_first()
    aws = box.fake.root / "bin" / "aws-down"
    aws.write_text("#!/bin/sh\nexit 255\n")
    aws.chmod(0o755)
    box.boot(CLOUD_AWS=str(aws), CLOUD_RETRY_S="0")
    box.until_off()
    assert box.lines("fired-runs.log") == []
    assert "next --from-boot" in boot_lines(box.fake)[0], "the next start asks again"


def test_a_boot_for_another_launch_leaves_the_box_to_it(box) -> None:
    box.write()
    box.lost_after_the_first()
    box.stop()
    (box.fake.dir / "launch-marker").write_text(f"9 {FOLDER}/cloud-other\n")
    box.boot()
    assert "leaving it to that" in box.log()
    assert not (box.fake.dir / "powered_off").exists() and box.lines("fired-runs.log") == []


def test_checks_that_fail_because_aws_takes_the_box_back_are_not_the_runs(
    box,
    spot_notice,  # noqa: F811
) -> None:
    box.write("", "--disk-gb 900", "")
    assert box.take().returncode == 0
    assert box.ended(CLOUD_IMDS=spot_notice).returncode == 0
    box.until(lambda: "starts when it returns" in box.log())
    time.sleep(0.5)
    assert not box.reason("cloud-b") and not (box.fake.dir / "powered_off").exists()
    assert "box-queue.sh next --from-boot" in boot_lines(box.fake)[0]


def test_a_stop_from_home_is_seen_at_the_next_turn(box) -> None:
    box.write()
    hook = box.fake.dir / "on_fire"
    hook.write_text(hook.read_text() + f"echo stopped >{box.s3(f'queue-{ID}.stop')}\n")
    box.begin()
    box.until_off()
    assert box.result(box.names[0]) and box.lines("fired-runs.log") == [box.names[0]]
    assert box.s3(f"queue-{ID}.stop").read_text() == "stopped\n", "nothing writes over it"


def test_a_run_built_meanwhile_on_the_other_box_is_skipped(box) -> None:
    box.write()
    (box.s3("cloud-b") / "out").mkdir()
    (box.s3("cloud-b") / "out" / "SHA256SUMS").write_text("the other box's\n")
    box.begin()
    box.until_off()
    assert box.lines("fired-runs.log") == [box.names[0], "cloud-c"], box.log()[-3000:]
    assert box.s3("cloud-b/out/SHA256SUMS").read_text() == "the other box's\n"


def test_a_run_under_way_on_the_other_box_stays_that_boxs(box) -> None:
    box.write()
    claim = f"box=i-0bbbbbbbbbbbbbbbb\nclaimed={int(time.time()) + 60}\n"
    box.s3("cloud-b/owner.txt").write_text(claim)
    box.begin()
    box.until_off()
    assert box.lines("fired-runs.log") == [box.names[0]], box.log()[-3000:]
    assert box.s3("cloud-b/owner.txt").read_text() == claim and not box.reason("cloud-b")
    assert boot_lines(box.fake) == []


def test_an_upload_that_fails_is_carried_on_by_the_next_start_and_never_built_again(box) -> None:
    """S3 takes no writes from the second run's build on, while it still reads."""
    box.write()
    hook = box.fake.dir / "on_fire"
    hook.write_text(hook.read_text() + f'[ "$run" != cloud-b ] || touch {box.fake.dir}/cp_fails\n')
    box.begin()
    box.until_off()
    fired = [box.names[0], "cloud-b"]
    assert box.lines("fired-runs.log") == fired and not box.result("cloud-b"), box.log()[-3000:]
    for _ in range(2):  # however often the box comes back, still without writes
        box.boot()
        box.until_off()
        assert box.lines("fired-runs.log") == fired
    (box.fake.dir / "cp_fails").unlink()
    box.boot()
    box.until_off()
    assert box.result("cloud-b") and box.lines("fired-runs.log") == [*fired, "cloud-c"]


def test_a_finished_run_the_box_cannot_write_down_powers_it_off(box) -> None:
    box.write()
    assert box.take().returncode == 0
    (box.queue_dir / "done").mkdir()
    box.build()
    box.until_off()
    assert box.result(box.names[0]) and box.lines("fired-runs.log") == [box.names[0]]


def test_a_finished_run_whose_result_s3_lacks_is_not_built_again(box) -> None:
    box.write()
    assert box.take().returncode == 0
    (box.queue_dir / "done").write_text(f"{box.names[0]}\n")
    with (box.home / "cloud-rebuild.log").open("a") as log:
        subprocess.run(["bash", str(BOX_QUEUE), "next"], env=box.env, stdout=log, stderr=log)
    assert "it is not built again" in box.log() and box.lines("fired-runs.log") == []
    assert (box.fake.dir / "powered_off").exists() and boot_lines(box.fake) == []


@pytest.mark.parametrize("how", ["the copy of a run dies", "no list"])
def test_the_box_is_off_however_the_queue_step_ends(box, how) -> None:
    box.write()
    assert box.take().returncode == 0
    if how == "no list":
        (box.queue_dir / "list.txt").unlink()
    else:
        box.rebuild.write_text(
            '#!/bin/bash\ncase "$*" in *--preflight-only*) exit 0 ;; *) exit 2 ;; esac\n'
        )
    subprocess.run(["bash", str(BOX_QUEUE), "next"], env=box.env, capture_output=True)
    assert (box.fake.dir / "powered_off").exists() and box.lines("fired-runs.log") == []


def test_a_plain_launch_of_a_queues_run_starts_nothing_after_it(box) -> None:
    """Its upload failed, the queue ended, and the owner launched that run alone: that launch
    stops the box when the run is done, so the queue must not put the next run under it."""
    box.write()
    assert box.take().returncode == 0
    (box.fake.dir / "launch-marker").write_text(f"9 {FOLDER}/{box.names[0]}\n")
    assert box.ended().returncode == 1
    time.sleep(1)
    assert box.lines("fired-runs.log") == [] and boot_lines(box.fake) == []


def test_the_queue_step_leaves_a_box_on_that_another_launch_has(box) -> None:
    box.write()
    assert box.take().returncode == 0
    (box.queue_dir / "list.txt").unlink()
    (box.fake.dir / "launch-marker").write_text(f"9 {FOLDER}/cloud-other\n")
    said = subprocess.run(
        ["bash", str(BOX_QUEUE), "next"], env=box.env, capture_output=True, text=True
    )
    assert "leaving it on" in said.stdout and not (box.fake.dir / "powered_off").exists()


def test_a_queue_whose_list_has_expired_is_over(box) -> None:
    """S3 drops the list after 14 days, and its stop after that."""
    box.write()
    box.lost_after_the_first()
    box.s3(f"queue-{ID}.txt").unlink()
    box.boot()
    box.until_off()
    assert box.lines("fired-runs.log") == [] and boot_lines(box.fake) == []


def beta_waits(box) -> Path:
    """The first run as a failed upload of its beta bundle leaves it: home's result is up."""
    box.write("--beta", "", "")
    (box.s3(box.names[0]) / "out").mkdir()
    box.s3(f"{box.names[0]}/out/SHA256SUMS").write_text("x\n")
    box.s3(f"{box.names[0]}/status.txt").write_text("2026 run=x step=upload disk=9%\n")
    here = box.home / "cloud-runs" / box.names[0]
    for part in ("state", "in", "out", "beta"):
        (here / part).mkdir(parents=True, exist_ok=True)
    shutil.copy(box.s3(f"{box.names[0]}/in/MANIFEST.txt"), here / "in" / "MANIFEST.txt")
    (here / "beta" / "graph.tar").write_text("the only one")
    for step in ("fetch", "fire", "wait", "beta", "export", "map-sent"):
        (here / "state" / f"{step}.done").write_text("x\n")
    return here


def test_the_queue_does_not_go_on_over_a_beta_bundle_only_the_box_has(box) -> None:
    here = beta_waits(box)
    assert box.take().returncode == 0
    with (box.home / "cloud-rebuild.log").open("a") as log:
        subprocess.run(["bash", str(BOX_QUEUE), "next"], env=box.env, stdout=log, stderr=log)
    assert "not its beta bundle; nothing is started over it" in box.log()
    assert box.lines("asked.log") == [] and (box.fake.dir / "powered_off").exists()
    assert (here / "beta" / "graph.tar").exists()


def test_no_later_run_deletes_a_beta_bundle_that_was_not_sent(box) -> None:
    here = beta_waits(box)
    url = f"{FOLDER}/cloud-b"
    args = ["bash", str(box.rebuild), url]
    done = subprocess.run(args, env=box.env, capture_output=True, text=True)
    assert done.returncode != 0 and "its beta bundle is not). To keep it" in done.stderr
    assert (here / "beta" / "graph.tar").exists() and box.lines("fired-runs.log") == []
    assert (box.fake.root / "box" / "data" / "tiles" / "standard").exists(), "it links to these"
    (here / "state" / "upload.done").write_text("x\n")
    done = subprocess.run(args, env=box.env, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    assert not (here / "beta").exists(), "sent: its bulk goes as before"


def test_a_run_outside_any_queue_is_as_before(box) -> None:
    box.write()
    box.begin()
    box.until_off()
    (box.fake.dir / "powered_off").unlink()
    url = another_run(box.fake, "cloud-d")
    before = box.s3(f"queue-{ID}.txt").read_text()
    done = subprocess.run(["bash", str(box.rebuild), url], env=box.env, capture_output=True)
    assert done.returncode == 0
    assert (
        box.s3(f"queue-{ID}.txt").read_text() == before and (box.fake.dir / "powered_off").exists()
    )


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

    def lists(self) -> list[str]:
        """The queues' own objects, oldest first."""
        folder = self.world.obj(FOLDER)
        return sorted(p.name for p in folder.glob("queue-*")) if folder.exists() else []

    def record(self) -> str:
        [*_, last] = [name for name in self.lists() if name.endswith(".txt")]
        return self.world.obj(f"{FOLDER}/{last}").read_text()

    def box_is(self, state: str, why: str = "") -> None:
        w = self.world.state()
        w["instances"][SPOT] |= {"state": state, "why_stopped": why}
        (self.world.dir / "world.json").write_text(json.dumps(w))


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
    assert re.match(rf"box={SPOT}\nat=\d+\nrun run-a {COMMIT} --beta --keep\n", record)
    assert re.search(rf"^run run-b {COMMIT} --beta --disk-gb 200$", record, re.M)
    state = at_home.world.state()
    assert state["instances"][SPOT]["state"] == "running", "never stopped by the PC"
    [rebuild] = [c for c in state["commands"].values() if c["kind"] == "rebuild"]
    script = rebuild["script"]
    assert re.search(rf"^queue={FOLDER}/queue-\w+\.txt$", script, re.M)
    assert script.index("box-queue.sh begin") < script.index('scripts/cloud/box-rebuild.sh "${')
    assert "box_args=(--beta-bundle --keep )" in script and f"run_url={FOLDER}/run-a" in script
    rehearsal.assert_clean(at_home.world)


def test_a_runs_line_may_set_the_worker_counts(at_home) -> None:
    at_home.world.set_box(rebuild_steps=500)
    counts = "--graph-parallelism 2 --conflation-workers 1 --extract-writers 1"
    done = at_home.start(f"run-a {counts}\nrun-b {counts}\n")

    assert done.returncode == 0, done.stdout + done.stderr
    assert re.search(rf"^run run-b {COMMIT} {counts}$", at_home.record(), re.M)
    commands = at_home.world.state()["commands"].values()
    [rebuild] = [c for c in commands if c["kind"] == "rebuild"]
    assert f"box_args=({counts} )" in rebuild["script"]


def test_check_writes_and_starts_nothing(at_home) -> None:
    done = at_home.start(LIST, "--check")
    assert done.returncode == 0 and "nothing was written or started" in done.stdout
    assert at_home.lists() == []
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
        ("run-a\nrun-sent --refire\n", "take --refire off its line"),
        ("run-a\nrun-other\n", "its finished build is on the box i-0ffffffffffffffff"),
        ("run-a\nrun-beta --beta\n", "Start that box"),
        ("run-a; rm x\n", "must be lowercase"),
    ],
)
def test_a_list_with_a_mistake_starts_nothing(at_home, text, said) -> None:
    at_home.inputs("run-old", commit="d" * 40)
    at_home.inputs("run-failed")
    at_home.put("run-failed/failed/REASON.txt", "step=wait\nreason=x\n")
    for name, box in (("run-sent", SPOT), ("run-other", "i-0ffffffffffffffff")):
        at_home.inputs(name)
        at_home.put(f"{name}/failed/REASON.txt", "step=upload\nreason=x\n")
        at_home.put(f"{name}/owner.txt", f"box={box}\nclaimed=1\n")
    at_home.inputs("run-beta")
    at_home.put("run-beta/out/SHA256SUMS")
    at_home.put("run-beta/status.txt", "2026 run=run-beta step=upload disk=61%\n")
    at_home.inputs("run-cut")
    meta = at_home.world.dir / "s3meta/bucket/rebuild-checkpoints/transfer/run-cut/in/db.tar.json"
    meta.parent.mkdir(parents=True)
    meta.write_text('{"ETag": "x", "Metadata": {"sha256": "another"}}')
    done = at_home.start(text)
    assert done.returncode != 0 and said in done.stderr, done.stdout + done.stderr
    assert "queue: FAILED" in done.stderr.splitlines()[-1]
    assert at_home.lists() == []
    assert "ec2 start-instances" not in at_home.world.ops()


def test_the_same_list_again_leaves_out_what_is_done(at_home) -> None:
    at_home.world.set_box(rebuild_steps=500)
    at_home.put("run-a/out/SHA256SUMS")
    at_home.put("run-b/failed/REASON.txt", "step=wait\nreason=x\n")
    done = at_home.start("run-a\nrun-b --refire\nrun-c\n")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "SKIPPED (it has its result already; left out)" in done.stdout
    assert re.findall(r"^run (\S+)", at_home.record(), re.M) == ["run-b", "run-c"]


@pytest.mark.parametrize("step", ["upload", "preflight"])
def test_a_run_that_was_built_or_never_begun_needs_no_refire(at_home, step) -> None:
    """A finished map whose upload failed is only uploaded: --refire would build it again."""
    at_home.world.set_box(rebuild_steps=500)
    at_home.put("run-a/failed/REASON.txt", f"step={step}\nreason=x\n")
    at_home.put("run-a/owner.txt", f"box={SPOT}\nclaimed=1\n")
    done = at_home.start("run-a --beta\nrun-b\n")
    assert done.returncode == 0, done.stdout + done.stderr
    [rebuild] = [c for c in at_home.world.state()["commands"].values() if c["kind"] == "rebuild"]
    assert "box_args=(--beta-bundle )" in rebuild["script"]


def test_a_beta_bundle_the_run_went_on_without_does_not_hold_the_queue(at_home) -> None:
    at_home.put("run-a/out/SHA256SUMS")
    at_home.put("run-a/status.txt", "2026 run=run-a step=finished disk=61%\n")
    done = at_home.start("run-a --beta\nrun-b\n", "--check")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "SKIPPED (it has its result already; left out)" in done.stdout


def test_a_first_run_that_cannot_start_ends_the_queue(at_home) -> None:
    at_home.world.set_box(preflight_ok=False, preflight_stdout="Test 1 of 1: room ... FAIL\n")
    done = at_home.start(LIST)
    assert done.returncode != 0 and "nothing runs" in done.stdout
    [stop, text] = at_home.lists()
    assert stop.replace(".stop", ".txt") == text
    assert at_home.world.state()["instances"][SPOT]["state"] in ("stopping", "stopped")


def under_way(at_home, state: str = "running", why: str = "") -> None:
    """run-a done, run-b begun, run-c not."""
    at_home.put(
        f"queue-{ID}.txt",
        f"box={SPOT}\nat=1767380400\nrun run-a {COMMIT} --beta\nrun run-b {COMMIT} \n"
        f"run run-c {COMMIT} \n",
    )
    at_home.put("run-a/out/SHA256SUMS")
    at_home.put("run-a/beta/MANIFEST.txt")
    at_home.put("run-b/status.txt", "2026 run=run-b step=wait disk=61%\n")
    at_home.box_is(state, why)


@pytest.mark.parametrize(
    ("state", "why", "said", "second"),
    [
        ("running", "", "running", "RUNNING"),
        ("stopped", "Server.SpotInstanceShutdown", "goes on by itself when", "unfinished"),
        ("stopped", "Client.InstanceInitiatedShutdown", "Nothing goes on by itself", "unfinished"),
        ("stopped", "Client.UserInitiatedShutdown", "Nothing goes on by itself", "unfinished"),
    ],
)
def test_status_says_what_is_done_running_and_queued(at_home, state, why, said, second) -> None:
    assert at_home.queue("status").stdout == "No queue.\n"
    under_way(at_home, state, why)
    done = at_home.queue("status")
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    assert said in lines[0]
    assert ("by itself when" in lines[0]) == why.startswith("Server.Spot")
    assert re.match(r"1 of 3  done +run-a \(--beta\) Result: s3://", lines[1])
    assert re.match(rf"2 of 3  {second} +run-b$", lines[2]) and "step=wait" in lines[3]
    assert re.match(r"3 of 3  queued +run-c$", lines[4])
    rehearsal.assert_clean(at_home.world)


@pytest.mark.parametrize("step", ["wait", "upload"])
def test_status_says_why_a_queue_ended(at_home, step) -> None:
    under_way(at_home, "stopped", "Client.InstanceInitiatedShutdown")
    at_home.put("run-b/failed/REASON.txt", f"step={step}\nreason=no room\n")
    at_home.put("run-b/owner.txt", f"box={SPOT}\nclaimed=1\n")
    said = at_home.queue("status").stdout
    assert "STOPPED at run-b" in said and "2 of 3  FAILED" in said and "3 of 3  not started" in said
    assert ("reason=no room" in said) == (step == "wait")
    assert ("it uploads it by itself" in said) == (step == "upload")
    path = at_home.world.obj(f"{FOLDER}/run-b/failed/REASON.txt")
    os.utime(path, (1, 1))  # an earlier queue's
    assert "FAILED" not in at_home.queue("status").stdout


def test_stop_is_its_own_object_and_the_list_stays_as_it_was(at_home) -> None:
    under_way(at_home)
    before = at_home.record()
    done = at_home.queue("stop")
    assert done.returncode == 0 and done.stdout.splitlines()[-1] == "queue: PASSED"
    assert at_home.lists() == [f"queue-{ID}.stop", f"queue-{ID}.txt"]
    assert at_home.record() == before
    assert "STOPPED from home" in done.stdout and "3 of 3  not started" in done.stdout
    again = at_home.queue("stop")
    assert again.returncode != 0 and "no queue is under way" in again.stderr


def test_a_new_queue_ends_a_failed_one_for_good(at_home) -> None:
    """Its box may come back later, and its runs are the new queue's."""
    under_way(at_home, "stopped", "Client.InstanceInitiatedShutdown")
    at_home.put("run-b/failed/REASON.txt", "step=wait\nreason=x\n")
    at_home.world.set_box(rebuild_steps=500)
    done = at_home.start("run-b --refire\nrun-c\n")
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"queue-{ID}.stop" in at_home.lists() and len(at_home.lists()) == 3


def test_while_a_queue_is_under_way_nothing_else_takes_the_box(at_home) -> None:
    under_way(at_home, "stopped", "Server.SpotInstanceShutdown")
    second = at_home.start("run-c\n")
    assert second.returncode != 0 and "End it first with queue.sh stop" in second.stderr
    at_home.inputs("run-d")
    launched = at_home.world.launch("--no-send", "--no-import", f"{FOLDER}/run-d")
    assert launched.returncode != 0 and "working through a queue" in launched.stderr
    attached = at_home.world.launch("--no-import", "--attach", f"{FOLDER}/run-b")
    assert attached.returncode != 0 and "working through a queue" in attached.stderr
    assert "ec2 start-instances" not in at_home.world.ops()
    assert "ec2 stop-instances" not in at_home.world.ops()
    assert at_home.queue("busy", SPOT).returncode == 0
    assert at_home.queue("busy", "i-0ffffffffffffffff").returncode == 1
    assert at_home.queue("stop").returncode == 0
    assert at_home.queue("busy", SPOT).returncode == 1
