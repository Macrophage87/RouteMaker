"""The beta's alerts (review OPS-1): scripts/beta/alert.sh, and the release agent's calls to it
(docs/BETA-RUNBOOK.md, "Alerts").

Run against stub curl, compose and smoke-test, so nothing here touches a server or the network.
The stub curl records the body it would post and, separately, whether the webhook address ever
reached its command line (it must not: it goes in on standard input).
"""

from __future__ import annotations

import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
ALERT = REPO / "scripts" / "beta" / "alert.sh"
HOOK = "https://discord.com/api/webhooks/123/secret-token"

STUB_CURL = """#!/bin/sh
# records each posted body (one JSON per line) and fails the test run if the address is an argument
for a in "$@"; do
  case "$a" in *secret-token*) echo LEAKED >> "$STUB_DIR/leaks" ;; esac
  case "$a" in @*) cat "${a#@}" >> "$STUB_DIR/posts"; echo >> "$STUB_DIR/posts" ;; esac
done
cat > "$STUB_DIR/config"
cat "$STUB_DIR/config" >> "$STUB_DIR/configs"
# STUB_FAIL_AFTER=N: the first N posts are taken, the rest refused (a partial failure)
if [ -n "${STUB_FAIL_AFTER:-}" ]; then
  n=$(cat "$STUB_DIR/count" 2>/dev/null || echo 0); echo $((n + 1)) > "$STUB_DIR/count"
  if [ "$n" -ge "$STUB_FAIL_AFTER" ]; then
    sed -i '$d' "$STUB_DIR/posts"; printf 500; exit 0
  fi
fi
printf '%s' "${STUB_CODE:-204}"
"""
STUB_SMOKE = """#!/bin/sh
if [ -f "$STUB_DIR/smoke-fails" ]; then cat "$STUB_DIR/smoke-fails"; exit 1; fi
echo "PASS  healthz (200)"
"""
STUB_COMPOSE = """#!/bin/sh
echo "$*" >> "$STUB_DIR/compose.log"
case "$*" in
  logs*) cat "$STUB_DIR/api-log" 2>/dev/null; exit 0 ;;
  *" ps "*) cat "$STUB_DIR/ps" 2>/dev/null; exit 0 ;;
  *"find /data/backups"*) cat "$STUB_DIR/backups" 2>/dev/null; exit 0 ;;
esac
if [ -f "$STUB_DIR/ops-fails" ]; then cat "$STUB_DIR/ops-fails"; exit 1; fi
echo "ok"
"""
STUB_DOCKER = """#!/bin/sh
case "$1" in
  inspect) case "$*" in
      *State.Pid*) cat "$STUB_DIR/inspect-oom" 2>/dev/null ;;
      *CgroupParent*) cat "$STUB_DIR/inspect-parent" 2>/dev/null ;;
      *) cat "$STUB_DIR/inspect" 2>/dev/null ;;
    esac ;;
  info) echo /var/lib/docker ;;
esac
"""
# Each folder is its own disk (mounted at the folder), unless STUB_DIR/df-mount names one mount
# for all; STUB_DIR/df-free is the free MiB, or STUB_DIR/df-free-at the free MiB of the one folder
# named in STUB_DIR/df-low-dir.
STUB_DF = """#!/bin/sh
free=$(cat "$STUB_DIR/df-free" 2>/dev/null || echo 50000)
[ "$2" = "$(cat "$STUB_DIR/df-low-dir" 2>/dev/null)" ] && free=$(cat "$STUB_DIR/df-free-at")
echo "Filesystem 1048576-blocks Used Available Capacity Mounted on"
echo "/dev/root 100000 50000 $free 50% $(cat "$STUB_DIR/df-mount" 2>/dev/null || echo "$2")"
"""


class Box:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.state = tmp / "state"
        self.state.mkdir()
        self.vars = self.state / "vars.sh"
        self.vars.write_text(
            f"export RM_STATE={self.state}\nexport RM_SRC={tmp}\nexport RM_PY={sys.executable}\n"
        )
        self.vars.chmod(0o600)
        (tmp / "meminfo").write_text("MemTotal: 9000000 kB\nMemAvailable: 2000000 kB\n")
        for name, text in (
            ("curl", STUB_CURL),
            ("smoke", STUB_SMOKE),
            ("compose", STUB_COMPOSE),
            ("docker", STUB_DOCKER),
            ("df", STUB_DF),
        ):
            (tmp / name).write_text(text)
            (tmp / name).chmod(0o755)

    def run(self, *args: str, stdin: str = "", **env: str) -> subprocess.CompletedProcess:
        full = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.tmp),
            "RM_VARS": str(self.vars),
            "CURL": str(self.tmp / "curl"),
            "RM_ALERT_SMOKE": str(self.tmp / "smoke"),
            "RM_ALERT_COMPOSE": str(self.tmp / "compose"),
            "RM_ALERT_DOCKER": str(self.tmp / "docker"),
            "RM_ALERT_DF": str(self.tmp / "df"),
            "RM_ALERT_MEMINFO": str(self.tmp / "meminfo"),
            "RM_ALERT_OPENSSL": str(self.tmp / "no-openssl"),
            "STUB_DIR": str(self.tmp),
            "TMPDIR": str(self.tmp),
            "RM_ALERT_CHUNK_SLEEP": "0",
            **env,
        }
        return subprocess.run(
            ["bash", str(ALERT), *args],
            input=stdin,
            capture_output=True,
            text=True,
            env=full,
            check=False,
        )

    def hook(self) -> None:
        done = self.run("set-webhook", stdin=HOOK + "\n")
        assert done.returncode == 0, done.stderr

    def bodies(self) -> list[dict]:
        path = self.tmp / "posts"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line]

    def posts(self) -> list[str]:
        """Posted texts without the leading @everyone tag (tag tests read bodies)."""
        return [body["content"].removeprefix("@everyone ") for body in self.bodies()]


@pytest.fixture
def box(tmp_path: Path) -> Box:
    if shutil.which("flock") is None or shutil.which("sha256sum") is None:
        pytest.skip("needs flock and sha256sum")
    return Box(tmp_path)


def test_without_a_webhook_nothing_is_posted_and_nothing_fails(box: Box) -> None:
    done = box.run("send", "deploy", "broken", "broken: a rollback failed")
    assert done.returncode == 0
    assert "no webhook set" in done.stdout
    assert box.posts() == []


def test_the_webhook_is_kept_private_and_never_an_argument(box: Box) -> None:
    box.hook()
    hook_file = box.state / "alert-webhook"
    assert oct(hook_file.stat().st_mode & 0o777) == "0o600"
    done = box.run("test")
    assert done.returncode == 0
    assert box.posts() == [
        "RouteMaker beta: test message from alert.sh test; alerts reach this channel"
    ]
    assert not (box.tmp / "leaks").exists()
    assert HOOK in (box.tmp / "config").read_text()
    assert HOOK not in done.stdout + done.stderr


def test_a_webhook_that_is_not_plain_https_is_refused(box: Box) -> None:
    done = box.run("set-webhook", stdin="http://example.org/hook\n")
    assert done.returncode == 2
    assert not (box.state / "alert-webhook").exists()


def test_the_same_problem_is_posted_once_and_a_new_one_again(box: Box) -> None:
    box.hook()
    box.run("send", "deploy", "held v0.2.0", "held: v0.2.0: needs data from home")
    box.run("send", "deploy", "held v0.2.0", "held: v0.2.0: needs data from home")
    assert len(box.posts()) == 1
    box.run("send", "deploy", "failed v0.3.0", "rolled-back: v0.3.0 failed")
    assert len(box.posts()) == 2


def test_clearing_posts_only_after_an_alert(box: Box) -> None:
    box.hook()
    box.run("clear", "deploy", "working again")
    assert box.posts() == []
    box.run("send", "deploy", "broken", "broken: x")
    box.run("clear", "deploy", "working again")
    assert box.posts()[-1] == "RouteMaker beta: working again"
    box.run("clear", "deploy", "working again")
    assert len(box.posts()) == 2


def test_a_failed_post_is_tried_again_next_time(box: Box) -> None:
    box.hook()
    box.run("send", "deploy", "broken", "broken: x", STUB_CODE="500")
    box.run("send", "deploy", "broken", "broken: x")
    assert len(box.posts()) == 2


def test_watch_posts_a_failure_seen_twice_then_the_recovery(box: Box) -> None:
    box.hook()
    assert box.run("watch").returncode == 0
    assert box.posts() == []
    assert "exec -T worker ./manage.py check_operations" in (box.tmp / "compose.log").read_text()
    fails = "PASS  healthz (200)\nFAIL  a route: expected 200, got 502\n"
    (box.tmp / "smoke-fails").write_text(fails)
    box.run("watch")
    assert box.posts() == []  # once could be a router restarting
    box.run("watch")
    box.run("watch")
    posts = box.posts()
    assert len(posts) == 1
    assert "FAIL  a route: expected 200, got 502" in posts[0]
    assert "PASS" not in posts[0]
    (box.tmp / "smoke-fails").unlink()
    box.run("watch")
    assert box.posts()[-1] == "RouteMaker beta: working again: the local smoke tests pass"


def test_an_alert_tags_everyone_and_a_clear_does_not(box: Box) -> None:
    box.hook()
    (box.tmp / "ops-fails").write_text("stale: nightly_backup has no success\n")
    box.run("watch")
    box.run("watch")
    (box.tmp / "ops-fails").unlink()
    box.run("watch")
    alert, clear = box.bodies()
    assert alert["content"].startswith("@everyone RouteMaker beta: check_operations reports:")
    assert alert["allowed_mentions"] == {"parse": ["everyone"]}
    assert "@everyone" not in clear["content"] and clear["allowed_mentions"] == {"parse": []}


def test_an_operations_alert_tags_only_for_a_backup_at_risk(box: Box) -> None:
    """The first alert after v0.48.0 tagged everyone for old failed jobs and a pause."""
    box.hook()
    (box.tmp / "ops-fails").write_text(
        "paused: weekly_rebuild (WEEKLY_REBUILD_PAUSED; last paused tick none)\n"
        "failed job: 141106 refresh_dc_closures on maintenance after 1 attempts\n"
    )
    box.run("watch")
    box.run("watch")
    (box.tmp / "ops-fails").write_text(
        "wedged job: 142918 nightly_backup on maintenance has been running for 48214s\n"
    )
    box.run("watch")
    quiet, loud = box.bodies()
    assert quiet["content"] == (
        "RouteMaker beta: check_operations reports:\n"
        "failed job: 141106 refresh_dc_closures on maintenance after 1 attempts"
    )
    assert quiet["allowed_mentions"] == {"parse": []}
    assert loud["content"].startswith("@everyone RouteMaker beta: check_operations reports:")


@pytest.mark.parametrize(
    ("said", "tags"),
    [
        ('service "worker" is not running', True),
        (
            "Error response from daemon: Container 4f2a is restarting, wait until the container"
            " is running",
            True,
        ),
        ("Error response from daemon: container 4f2a is not running", True),
        ("Error response from daemon: No such exec instance", False),
        ('service "api" is not running', False),
        ("django.db.utils.OperationalError: connection refused", False),
    ],
)
def test_an_operations_alert_tags_for_a_stopped_worker(box: Box, said: str, tags: bool) -> None:
    """check_operations runs in the worker, so a stopped one gives Docker's error instead of
    `stale: worker_heartbeat`; it makes no backups either."""
    box.hook()
    (box.tmp / "ops-fails").write_text(said + "\n")
    box.run("watch")
    box.run("watch")
    (alert,) = box.bodies()
    assert alert["content"].endswith(f"check_operations reports:\n{said}")
    assert alert["content"].startswith("@everyone ") is tags


def test_routine_posts_do_not_tag(box: Box) -> None:
    box.hook()
    box.run("send", "scorecard", "a", "what moved tonight")
    box.run("send", "deploy", "waiting x", "waiting: for the backup")
    box.run("send", "deploy", "failed x", "failed: smoke tests")
    box.run("note", "deployed v1")
    quiet1, quiet2, loud, note = (b["content"] for b in box.bodies())
    assert not quiet1.startswith("@") and not quiet2.startswith("@") and not note.startswith("@")
    assert loud.startswith("@everyone ")


def test_the_alert_tag_can_be_a_user_or_none(box: Box) -> None:
    box.hook()
    (box.state / "alert-tag").write_text("<@31670787>\n")
    box.run("send", "disk", "a", "disk low")
    (box.state / "alert-tag").write_text("none\n")
    box.run("send", "cert", "b", "cert soon")
    user, untagged = box.bodies()
    assert user["content"] == "<@31670787> RouteMaker beta: disk low"
    assert user["allowed_mentions"] == {"parse": [], "users": ["31670787"]}
    assert untagged["content"] == "RouteMaker beta: cert soon"
    assert untagged["allowed_mentions"] == {"parse": []}


def test_watch_posts_what_check_operations_reports(box: Box) -> None:
    box.hook()
    (box.tmp / "ops-fails").write_text("stale: nightly_backup has no success\n")
    box.run("watch")
    box.run("watch")
    assert box.posts() == [
        "RouteMaker beta: check_operations reports:\nstale: nightly_backup has no success"
    ]


def test_a_transit_timetable_running_out_is_posted_untagged_and_weekly(box: Box) -> None:
    """It can stand for three weeks: not a daily @everyone, and not a check_operations failure."""
    box.hook()
    summary = "0 stale task(s), 0 wedged job(s), 0 failed job(s), transit timetables running out\n"
    line = "transit: LeeTran's timetable runs out on 2027-04-21, {} day(s) left\n"
    (box.tmp / "ops-fails").write_text(line.format(20) + summary)
    box.run("watch")
    (box.tmp / "ops-fails").write_text(line.format(19) + summary)
    box.run("watch")
    (post,) = box.bodies()
    assert post["content"] == f"RouteMaker beta: {line.format(20).strip()}"
    sent = box.state / "alerts" / "transit"
    for days, posts in ((2, 1), (8, 2)):
        os.utime(sent, (time.time() - days * 86400,) * 2)
        box.run("watch")
        assert len(box.posts()) == posts, days
    (box.tmp / "ops-fails").unlink()
    box.run("watch")
    assert box.posts()[-1] == "RouteMaker beta: no transit timetable is about to run out"


def test_a_missing_nightly_backup_is_posted_at_once_under_its_own_key(box: Box) -> None:
    box.hook()
    (box.tmp / "ops-fails").write_text(
        "no backup: no nightly_backup has succeeded since 2026-12-23 07:00 UTC\n"
        "0 stale task(s), 0 wedged job(s), 0 failed job(s), 0 volume(s) short of room for a "
        "rebuild, 1 nightly backup missing\n"
    )
    box.run("watch")
    posts = box.posts()
    assert len(posts) == 1 and posts[0].startswith(
        "RouteMaker beta: no backup: no nightly_backup has succeeded since 2026-12-23 07:00 UTC"
    ), posts
    box.run("watch")
    assert len(box.posts()) == 1  # once, and not as a check_operations failure too
    (box.tmp / "ops-fails").unlink()
    box.run("watch")
    assert box.posts()[-1] == "RouteMaker beta: the nightly backup has succeeded again"


def test_a_worker_that_cannot_run_the_check_clears_nothing(box: Box) -> None:
    box.hook()
    (box.tmp / "ops-fails").write_text(
        "no backup: no nightly_backup has succeeded since 2026-12-23 07:00 UTC\n"
        "0 stale task(s), 0 wedged job(s), 0 failed job(s), 1 nightly backup missing\n"
    )
    box.run("watch")
    (box.tmp / "ops-fails").write_text('service "worker" is not running\n')
    box.run("watch")
    box.run("watch")
    posts = box.posts()
    assert not any("succeeded again" in post for post in posts), posts
    assert "check_operations reports:" in posts[-1] and "is not running" in posts[-1], posts


def test_watch_reports_a_pc_backup_copy_that_has_stopped_then_its_return(box: Box) -> None:
    box.hook()
    box.run("watch")
    assert box.posts() == []  # no PC copy set up: nothing said
    mark = box.state / "pc-backup-pull"
    mark.write_text("routemaker-20261101T070000Z.dump.age\n")
    box.run("watch")
    assert box.posts() == []  # fresh
    old = mark.stat().st_mtime - 37 * 3600
    os.utime(mark, (old, old))
    box.run("watch")
    box.run("watch")
    posts = box.posts()
    assert len(posts) == 1, posts  # once, not at every check
    assert "the PC has not copied the beta's backups for over 36 h" in posts[0]
    assert "routemaker-20261101T070000Z.dump.age" in posts[0]
    mark.write_text("routemaker-20261103T070000Z.dump.age\n")
    box.run("watch")
    assert box.posts()[-1].startswith("RouteMaker beta: the PC is copying the beta's backups again")


def test_a_missed_pc_copy_can_be_left_unposted(box: Box) -> None:
    box.hook()
    mark = box.state / "pc-backup-pull"
    mark.write_text("routemaker-20261101T070000Z.dump.age\n")
    old = time.time() - 37 * 3600
    os.utime(mark, (old, old))
    box.run("watch", RM_ALERT_PC_PULL="0")
    assert box.posts() == []


def test_watch_reports_an_s3_copy_that_has_stopped_then_its_return(box: Box) -> None:
    box.hook()
    mark = box.state / "s3-backup"
    mark.write_text("routemaker-20261101T070000Z.dump.age\n")
    old = time.time() - 37 * 3600
    os.utime(mark, (old, old))
    box.run("watch")
    assert box.posts() == []  # no bucket named: nothing said
    (box.state / "s3-backup-error").write_text("cannot list the bucket: AccessDenied\n")
    box.run("watch", RM_BACKUP_BUCKET="a-bucket")
    box.run("watch", RM_BACKUP_BUCKET="a-bucket")
    (post,) = box.posts()  # once, not at every check
    assert "no backup in S3 from the last 36 h" in post
    assert "routemaker-20261101T070000Z.dump.age" in post and "AccessDenied" in post
    mark.write_text("routemaker-20261103T070000Z.dump.age\n")
    box.run("watch", RM_BACKUP_BUCKET="a-bucket")
    assert "the S3 copy of the backups works again" in box.posts()[-1]


def test_an_s3_job_that_keeps_failing_is_reported_though_the_copy_is_fresh(box: Box) -> None:
    box.hook()
    (box.state / "s3-backup").write_text("routemaker-20261101T070000Z.dump.age\n")
    (box.state / "s3-backup-error").write_text("could not delete an old copy\n")
    failing = box.state / "s3-backup-failing"
    failing.touch()
    box.run("watch", RM_BACKUP_BUCKET="a-bucket")
    assert box.posts() == []  # one bad hour is not news
    old = time.time() - 13 * 3600
    os.utime(failing, (old, old))
    box.run("watch", RM_BACKUP_BUCKET="a-bucket")
    (post,) = box.posts()
    assert "failed for over 12 h: could not delete an old copy" in post


def test_an_s3_copy_that_never_worked_is_reported_too(box: Box) -> None:
    box.hook()
    box.run("watch", RM_BACKUP_BUCKET="a-bucket")
    assert box.posts() == []  # 36 h to make the first one
    since = box.state / "alerts" / "s3-backup-since"
    old = time.time() - 37 * 3600
    os.utime(since, (old, old))
    box.run("watch", RM_BACKUP_BUCKET="a-bucket")
    (post,) = box.posts()
    assert "newest: none yet" in post


def test_a_single_failure_that_clears_is_never_posted(box: Box) -> None:
    box.hook()
    (box.tmp / "smoke-fails").write_text("FAIL  healthz: expected 200, got 502\n")
    box.run("watch")
    (box.tmp / "smoke-fails").unlink()
    box.run("watch")
    (box.tmp / "smoke-fails").write_text("FAIL  healthz: expected 200, got 502\n")
    box.run("watch")
    assert box.posts() == []


def test_watch_stands_aside_while_a_deploy_pass_holds_the_lock(box: Box) -> None:
    box.hook()
    (box.tmp / "smoke-fails").write_text("FAIL  healthz: expected 200, got 502\n")
    cd = box.state / "cd"
    cd.mkdir()
    lock = cd / "lock"
    lock.touch()
    holder = subprocess.Popen(["flock", str(lock), "sleep", "30"])
    try:
        for _ in range(50):
            if subprocess.run(["flock", "-n", str(lock), "true"], check=False).returncode:
                break
        for _ in range(3):
            assert "deploy pass is running" in box.run("watch", RM_ALERT_LOCK_WAIT_S="0").stdout
    finally:
        holder.kill()
        holder.wait()
    assert box.posts() == []


def test_watch_waits_out_a_short_hold_of_the_lock(box: Box) -> None:
    """The router check holds it for seconds: skipping for that left beta unchecked for up to
    an hour and a half (2026-12-24)."""
    cd = box.state / "cd"
    cd.mkdir()
    (cd / "lock").touch()
    release = box.tmp / "release"
    holder = _hold_lock(cd / "lock", release)
    timer = threading.Timer(1.5, release.touch)
    timer.start()
    try:
        done = box.run("watch")
    finally:
        timer.join()
        holder.wait(timeout=30)
    assert "skipped" not in done.stdout
    events = (box.state / "alerts" / "events").read_text().split()
    assert "watch" in events and "watch-waited" in events and "watch-skipped" not in events


def test_a_mistyped_lock_wait_does_not_stop_the_checks(box: Box) -> None:
    (box.state / "cd").mkdir()
    (box.state / "cd" / "lock").touch()
    assert "skipped" not in box.run("watch", RM_ALERT_LOCK_WAIT_S="60s").stdout


def test_a_long_message_is_cut_to_what_discord_takes(box: Box) -> None:
    box.hook()
    box.run("note", "x" * 5000)
    assert len(box.posts()[0]) <= 2000


def test_a_report_whose_numbers_change_is_still_the_same_failure(box: Box) -> None:
    """check_operations says "running for 610s", then "620s": one failure, posted once."""
    box.hook()
    for seconds in (600, 610, 620, 630):
        (box.tmp / "ops-fails").write_text(
            f"job 12 has been running for {seconds}s, past its budget\n7.5 GiB free\n"
        )
        box.run("watch")
    posts = box.posts()
    assert len(posts) == 1
    assert "running for 610s" in posts[0]


RELEASE_HOOK = "https://discord.com/api/webhooks/456/release-token"


def release_hook(box: Box) -> None:
    done = box.run("set-release-webhook", stdin=RELEASE_HOOK + "\n")
    assert done.returncode == 0, done.stderr


def configs(box: Box) -> list[str]:
    path = box.tmp / "configs"
    return [line for line in path.read_text().splitlines() if line] if path.exists() else []


def test_release_notes_without_their_webhook_post_nothing(box: Box) -> None:
    box.hook()
    notes = box.tmp / "v0.9.1.md"
    notes.write_text("**Fixed**\n- a thing\n")
    done = box.run("release-notes", "v0.9.1", str(notes))
    assert done.returncode == 0
    assert "no release webhook set" in done.stdout
    assert box.posts() == []


def test_release_notes_go_to_their_own_channel_once_per_tag(box: Box) -> None:
    box.hook()
    release_hook(box)
    assert oct((box.state / "release-webhook").stat().st_mode & 0o777) == "0o600"
    notes = box.tmp / "v0.9.1.md"
    notes.write_text("**Fixed**\n- Planning no longer sticks at keyboard height.\n")
    assert box.run("release-notes", "v0.9.1", str(notes)).returncode == 0
    assert box.posts() == [
        "**RouteMaker v0.9.1 is on beta**\n\n"
        "**Fixed**\n- Planning no longer sticks at keyboard height."
    ]
    assert configs(box) == [f'url = "{RELEASE_HOOK}"']
    box.run("release-notes", "v0.9.1", str(notes))
    assert len(box.posts()) == 1
    assert not (box.tmp / "leaks").exists()
    # The alerts channel keeps its own webhook.
    box.run("test")
    assert configs(box)[-1] == f'url = "{HOOK}"'


def test_a_hand_stored_release_webhook_is_read_as_is(box: Box) -> None:
    """The owner may write $RM_STATE/release-webhook himself (umask 077); a CR is dropped."""
    (box.state / "release-webhook").write_text(RELEASE_HOOK + "\r\n")
    assert box.run("release-test").returncode == 0
    assert configs(box) == [f'url = "{RELEASE_HOOK}"']
    assert box.posts() == ["RouteMaker: test message; release notes reach this channel"]


def test_a_tag_without_notes_posts_its_title(box: Box) -> None:
    release_hook(box)
    box.run("release-notes", "v0.9.2", str(box.tmp / "missing.md"))
    assert box.posts() == ["**RouteMaker v0.9.2 is on beta**"]


def test_long_release_notes_are_split_at_line_ends(box: Box) -> None:
    release_hook(box)
    lines = [f"- change number {n} " + "x" * 80 for n in range(60)]
    notes = box.tmp / "v1.0.0.md"
    notes.write_text("\n".join(lines) + "\n")
    box.run("release-notes", "v1.0.0", str(notes))
    posts = box.posts()
    assert len(posts) > 1
    assert all(len(p) <= 2000 for p in posts)
    body = "\n".join(posts).splitlines()
    assert [line for line in body if line.startswith("- ")] == lines


def test_a_failed_release_post_is_tried_again(box: Box) -> None:
    release_hook(box)
    box.run("release-notes", "v0.9.3", STUB_CODE="500")
    assert box.run("release-notes", "v0.9.3").returncode == 0
    assert len(box.posts()) == 2
    box.run("release-notes", "v0.9.3")
    assert len(box.posts()) == 2


def test_release_notes_refuse_a_tag_that_is_not_a_version(box: Box) -> None:
    release_hook(box)
    assert box.run("release-notes", "../../etc").returncode == 2
    assert box.posts() == []


def test_release_notes_keep_any_text_and_never_mention(box: Box) -> None:
    release_hook(box)
    text = "Quotes \"x\" and 'y', a back\\slash, a\ttab, café 🚲, and @everyone <@&123>"
    notes = box.tmp / "v0.9.4.md"
    notes.write_text(text + "\n", encoding="utf-8")
    box.run("release-notes", "v0.9.4", str(notes))
    (body,) = box.bodies()
    assert body["content"] == "**RouteMaker v0.9.4 is on beta**\n\n" + text
    assert body["allowed_mentions"] == {"parse": []}


def test_a_line_longer_than_a_message_is_cut_by_characters(box: Box) -> None:
    release_hook(box)
    line = "é🚲" * 2000  # 4,000 characters, each more than one byte
    notes = box.tmp / "v0.9.5.md"
    notes.write_text(line + "\n", encoding="utf-8")
    assert box.run("release-notes", "v0.9.5", str(notes)).returncode == 0
    posts = box.posts()
    assert len(posts) == 4  # the title, then three pieces of the line
    assert all(len(p) <= 1900 for p in posts)
    assert "".join(posts[1:]) == line


def test_a_bad_release_address_is_not_recorded_as_posted(box: Box) -> None:
    (box.state / "release-webhook").write_text("http://example.org/hook\n")
    done = box.run("release-notes", "v0.9.6")
    assert done.returncode == 0
    assert box.posts() == []
    posted = box.state / "alerts" / "release-posted"
    assert not posted.exists() or "v0.9.6" not in posted.read_text()


def test_a_partly_posted_release_resumes_where_it_stopped(box: Box) -> None:
    release_hook(box)
    lines = [f"- change number {n} " + "x" * 80 for n in range(40)]  # three messages
    notes = box.tmp / "v0.9.7.md"
    notes.write_text("\n".join(lines) + "\n")
    done = box.run("release-notes", "v0.9.7", str(notes), STUB_FAIL_AFTER="2")
    assert done.returncode == 1
    assert len(box.posts()) == 2
    assert (box.state / "alerts" / "release-posted").read_text() == "v0.9.7:2\n"
    assert box.run("release-notes", "v0.9.7", str(notes)).returncode == 0
    posts = box.posts()
    assert len(posts) == 3
    assert [line for line in "\n".join(posts).splitlines() if line.startswith("- ")] == lines
    assert (box.state / "alerts" / "release-posted").read_text() == "v0.9.7\n"


def test_no_alerts_webhook_still_counts_as_done_for_the_owners_channel(box: Box) -> None:
    """post_to's "not sent" is the release channel's to see; the owner's checks behave as before."""
    done = box.run("note", "deployed v0.9.0")
    assert done.returncode == 0


# --- the off-host uptime check (alert.sh heartbeat; Healthchecks.io, the owner 2026-10-29) ---

PING = "https://hc-ping.example/0b1c2d3e-placeholder"
STUB_HEALTH_CURL = """#!/bin/sh
# the api's /healthz answers from $STUB_DIR/healthz (absent: refused); a ping records its config
for a in "$@"; do
  case "$a" in *placeholder*) echo LEAKED >> "$STUB_DIR/leaks" ;; esac
  case "$a" in
    */healthz) echo "$*" >> "$STUB_DIR/health-calls"
      [ -f "$STUB_DIR/healthz" ] || exit 7
      cat "$STUB_DIR/healthz"; exit 0 ;;
  esac
done
cat >> "$STUB_DIR/pings"
printf '%s' "${STUB_CODE:-200}"
"""


def heartbeat_box(box: Box, env_lines: str, watched_s_ago: int | None = 60) -> None:
    (box.tmp / "hc-curl").write_text(STUB_HEALTH_CURL)
    (box.tmp / "hc-curl").chmod(0o755)
    (box.tmp / ".env").write_text(env_lines)
    if watched_s_ago is not None:
        (box.state / "alerts").mkdir(exist_ok=True)
        (box.state / "alerts" / "events").write_text(
            f"{int(time.time()) - watched_s_ago} watch 1\n"
        )


def pings(box: Box) -> str:
    path = box.tmp / "pings"
    return path.read_text() if path.exists() else ""


def beat(box: Box) -> subprocess.CompletedProcess:
    done = box.run("heartbeat", CURL=str(box.tmp / "hc-curl"))
    assert done.returncode == 0, done.stderr
    return done


def test_the_heartbeat_pings_while_the_api_is_healthy(box: Box) -> None:
    heartbeat_box(
        box, f"RM_BETA_HOST=beta.example\nBETA_API_PORT=8099\nHEALTHCHECK_PING_URL='{PING}'\n"
    )
    (box.tmp / "healthz").write_text("ok\n")
    done = beat(box)
    assert pings(box) == f'url = "{PING}"\n', done.stdout
    calls = (box.tmp / "health-calls").read_text()
    assert "http://127.0.0.1:8099/healthz" in calls and "Host: beta.example" in calls
    assert not (box.tmp / "leaks").exists(), "the ping address reached curl's command line"


@pytest.mark.parametrize("answer", [None, "degraded\n"])
def test_the_heartbeat_stays_silent_while_the_api_is_down(box: Box, answer: str | None) -> None:
    heartbeat_box(box, f"RM_BETA_HOST=beta.example\nHEALTHCHECK_PING_URL={PING}\n")
    if answer is not None:
        (box.tmp / "healthz").write_text(answer)
    done = beat(box)
    assert pings(box) == ""
    assert "not pinged" in done.stdout


@pytest.mark.parametrize("watched_s_ago", [None, 31 * 60])
def test_the_heartbeat_stops_when_the_watch_has_not_finished_lately(
    box: Box, watched_s_ago: int | None
) -> None:
    heartbeat_box(box, f"RM_BETA_HOST=beta.example\nHEALTHCHECK_PING_URL={PING}\n", watched_s_ago)
    (box.tmp / "healthz").write_text("ok\n")
    done = beat(box)
    assert pings(box) == ""
    assert "no watch has finished in 30 minutes" in done.stdout


def test_a_watch_run_is_what_keeps_the_heartbeat_pinging(box: Box) -> None:
    heartbeat_box(box, f"RM_BETA_HOST=beta.example\nHEALTHCHECK_PING_URL={PING}\n", None)
    (box.tmp / "healthz").write_text("ok\n")
    assert box.run("watch").returncode == 0
    beat(box)
    assert pings(box) == f'url = "{PING}"\n'


def _events(box: Box, **minutes_ago: int) -> None:
    """The events file: each kind (watch, watch_skipped) noted that many minutes ago."""
    (box.state / "alerts").mkdir(exist_ok=True)
    (box.state / "alerts" / "events").write_text(
        "".join(
            f"{int(time.time()) - ago * 60} {kind.replace('_', '-')} 1\n"
            for kind, ago in sorted(minutes_ago.items(), key=lambda item: -item[1])
        )
    )


def test_a_long_install_keeps_the_heartbeat_pinging(box: Box) -> None:
    """v0.50.0's 49-minute install was mailed as a 50-minute outage (2026-12-25)."""
    heartbeat_box(box, f"RM_BETA_HOST=beta.example\nHEALTHCHECK_PING_URL={PING}\n", 50 * 60)
    (box.tmp / "healthz").write_text("ok\n")
    beat(box)
    assert pings(box) == "", "nothing says a deploy is why no watch finished"
    lock, release = box.state / "cd" / "lock", box.tmp / "release"
    lock.parent.mkdir(exist_ok=True)
    lock.write_text("")
    holder = _hold_lock(lock, release)
    try:
        stood_aside = box.run("watch", RM_ALERT_LOCK_WAIT_S="0")
        assert "a deploy pass is running; skipped" in stood_aside.stdout
        beat(box)
    finally:
        release.touch()
        holder.wait(timeout=30)
    assert pings(box) == f'url = "{PING}"\n'
    # the api going down during the install still stops the pings
    (box.tmp / "healthz").unlink()
    assert "did not answer ok; not pinged" in beat(box).stdout
    assert pings(box) == f'url = "{PING}"\n'


@pytest.mark.parametrize(
    ("events", "pinged"),
    [
        # the install has ended and the next watch has not finished yet
        ({"watch": 60, "watch_skipped": 9}, True),
        # a lock stuck for hours: the watch still stands aside, past the bound
        ({"watch": 121, "watch_skipped": 1}, False),
        # the watch's timer stopped, or no watch finishes, since a deploy's last skip
        ({"watch": 60, "watch_skipped": 31}, False),
        # no watch ever finished
        ({"watch_skipped": 1}, False),
    ],
)
def test_a_skipped_watch_excuses_the_heartbeat_only_briefly(
    box: Box, events: dict[str, int], pinged: bool
) -> None:
    heartbeat_box(box, f"RM_BETA_HOST=beta.example\nHEALTHCHECK_PING_URL={PING}\n", None)
    _events(box, **events)
    (box.tmp / "healthz").write_text("ok\n")
    done = beat(box)
    assert (pings(box) != "") is pinged, done.stdout


def test_without_a_ping_address_the_heartbeat_does_nothing(box: Box) -> None:
    heartbeat_box(
        box, "RM_BETA_HOST=beta.example\n#HEALTHCHECK_PING_URL=https://hc-ping.example/x\n"
    )
    (box.tmp / "healthz").write_text("ok\n")
    done = beat(box)
    assert pings(box) == "" and not (box.tmp / "health-calls").exists()
    assert "no HEALTHCHECK_PING_URL" in done.stdout


def test_a_ping_address_that_is_not_plain_https_is_not_used(box: Box) -> None:
    heartbeat_box(box, "RM_BETA_HOST=beta.example\nHEALTHCHECK_PING_URL=http://hc-ping.example/x\n")
    (box.tmp / "healthz").write_text("ok\n")
    done = beat(box)
    assert pings(box) == ""
    assert "not a plain https://" in done.stderr


def test_install_writes_the_heartbeat_timer_beside_the_checks(box: Box) -> None:
    if os.geteuid() == 0:
        pytest.skip("install refuses root")
    config = box.tmp / "config"
    done = box.run("install", "--no-enable", XDG_CONFIG_HOME=str(config))
    assert done.returncode == 0, done.stderr
    units = config / "systemd" / "user"
    timer = (units / "routemaker-beta-heartbeat.timer").read_text()
    assert "OnUnitActiveSec=5min" in timer
    assert 'alert.sh" heartbeat' in (units / "routemaker-beta-heartbeat.service").read_text()
    assert (units / "routemaker-beta-alert.timer").exists()
    assert "no HEALTHCHECK_PING_URL" in done.stdout
    # The daily post at noon UTC, and the scorecard at a fixed UTC hour away from the backup.
    assert "OnCalendar=*-*-* 12:00:00 UTC" in (units / "routemaker-beta-daily.timer").read_text()
    assert 'alert.sh" daily' in (units / "routemaker-beta-daily.service").read_text()
    # Its own copy of the script, so a rollback to a release without it keeps deleting old copies.
    s3 = box.state / "cd" / "bin" / "backup-s3.sh"
    assert s3.exists()
    assert f'ExecStart="{s3}"' in (units / "routemaker-beta-backup-s3.service").read_text()
    assert "OnCalendar=*-*-* *:35:00 UTC" in (units / "routemaker-beta-backup-s3.timer").read_text()
    assert (
        "OnCalendar=*-*-* 05:15:00 UTC" in (units / "routemaker-beta-scorecard.timer").read_text()
    )


# scripts/route_scorecard.py as alert.sh calls it: `nightly` writes a run (and swaps a map in
# the middle when asked), `findings` prints what the test put there.
STUB_SCORECARD = """import os, sys, pathlib, time
stub = pathlib.Path(os.environ["STUB_DIR"])
args = sys.argv[1:]
(stub / "scorecard.log").open("a").write(" ".join(args) + "\\n")
if args[0] == "nightly" and (stub / "crash").exists():
    sys.exit("Traceback: something broke")
if args[0] == "nightly":
    folder = pathlib.Path(args[args.index("--dir") + 1])
    n = len(list(folder.glob("run-*"))) + 1
    (folder / f"run-2026111{n}T0800Z.json").write_text("{}")
    if (stub / "swap").exists():
        link = stub / "data" / "tiles" / "standard" / "current"
        link.unlink()
        link.symlink_to("build-2")
elif args[0] == "findings":
    f = stub / "findings"
    if f.exists():
        sys.stdout.write(f.read_text())
"""


def scorecard_box(box: Box) -> dict:
    (box.tmp / "scripts").mkdir(exist_ok=True)
    (box.tmp / "scripts" / "route_scorecard.py").write_text(STUB_SCORECARD)
    tiles = box.tmp / "data" / "tiles" / "standard"
    tiles.mkdir(parents=True)
    (tiles / "current").symlink_to("build-1")
    return {"RM_BETA_HOST": "beta.test", "RM_SCORECARD_DATA_ROOT": str(box.tmp / "data")}


def test_the_scorecard_posts_what_moved_once_and_nothing_when_nothing_moved(box: Box) -> None:
    box.hook()
    env = scorecard_box(box)
    done = box.run("scorecard", **env)
    assert done.returncode == 0, done.stderr
    assert "nothing moved" in done.stdout
    assert box.posts() == []
    log = (box.tmp / "scorecard.log").read_text()
    assert "nightly --base-url http://127.0.0.1:8087 --host beta.test --dir" in log

    found = "route scorecard 20261112T0800Z: 1 changes\nmall · default · base: miles 2.00 -> 3.00"
    (box.tmp / "findings").write_text("20261112T0800Z\n" + found + "\n")
    box.run("scorecard", **env)
    box.run("scorecard", **env)
    assert box.posts() == ["RouteMaker beta: " + found]
    (box.tmp / "findings").write_text("20261113T0800Z\n" + found + "\n")
    box.run("scorecard", **env)
    assert len(box.posts()) == 2


def test_a_scorecard_run_that_saw_a_map_swap_is_kept_as_mixed_and_says_nothing(box: Box) -> None:
    box.hook()
    env = scorecard_box(box)
    (box.tmp / "findings").write_text("20261111T0800Z\nsomething moved\n")
    (box.tmp / "swap").write_text("")
    done = box.run("scorecard", **env)
    assert "kept as mixed" in done.stdout
    assert box.posts() == []
    kept = sorted(p.name for p in (box.state / "scorecard").iterdir())
    assert kept == ["run-20261111T0800Z.mixed.json"]
    assert "findings" not in (box.tmp / "scorecard.log").read_text()


def _hold_lock(lock: Path, release: Path) -> subprocess.Popen[bytes]:
    """Start a child that holds ``lock`` until ``release`` exists; return once it holds it."""
    wait_for_release = 'while [ ! -e "$1" ]; do sleep 0.05; done'
    command = ["flock", str(lock), "sh", "-c", wait_for_release, "sh", str(release)]
    holder = subprocess.Popen(command)
    deadline = time.monotonic() + 30
    try:
        while subprocess.run(["flock", "-n", str(lock), "true"]).returncode == 0:
            assert holder.poll() is None, "the lock holder exited before taking the lock"
            assert time.monotonic() < deadline, "the lock holder never took the lock"
            time.sleep(0.05)
    except BaseException:
        holder.kill()
        holder.wait()
        raise
    return holder


def test_the_scorecard_waits_for_the_lock_and_skips_a_long_deploy(box: Box) -> None:
    env = scorecard_box(box)
    cd = box.state / "cd"
    cd.mkdir()
    lock = cd / "lock"
    lock.write_text("")
    log = box.tmp / "scorecard.log"
    # A watch pass holding the lock: the scorecard waits for it, then runs.
    release = box.tmp / "release-1"
    holder = _hold_lock(lock, release)
    result: list[subprocess.CompletedProcess] = []

    def run_scorecard() -> None:
        result.append(box.run("scorecard", RM_SCORECARD_LOCK_WAIT_S="30", **env))

    runner = threading.Thread(target=run_scorecard)
    try:
        runner.start()
        runner.join(1.5)
        # Still waiting while the lock is held, and nothing planned yet.
        assert runner.is_alive(), "the scorecard did not wait for the lock"
        assert not log.exists()
        release.write_text("")
        runner.join(30)
        assert not runner.is_alive()
    finally:
        release.write_text("")
        holder.kill()
        holder.wait()
        runner.join(30)
    assert result and result[0].returncode == 0
    assert "nightly" in log.read_text()
    # A deploy holding it past the wait: the night is skipped.
    log.unlink()
    release = box.tmp / "release-2"
    holder = _hold_lock(lock, release)
    try:
        done = box.run("scorecard", RM_SCORECARD_LOCK_WAIT_S="1", **env)
        assert holder.poll() is None, "the lock was let go during the wait"
    finally:
        release.write_text("")
        holder.kill()
        holder.wait()
    assert "scorecard skipped tonight" in done.stdout
    assert not log.exists()


def test_a_scorecard_run_that_fails_is_posted_once_a_day(box: Box) -> None:
    box.hook()
    env = scorecard_box(box)
    (box.tmp / "crash").write_text("")
    box.run("scorecard", **env)
    box.run("scorecard", **env)
    (only,) = box.posts()
    assert "the nightly route scorecard did not run" in only


# --- what a tester sees (backlog 2026-11-12, "Ready for a dozen testers") ---------------------


def test_watch_plans_on_the_trail_graphs_unless_switched_off(box: Box) -> None:
    (box.tmp / "smoke").write_text('#!/bin/sh\necho "$*" >> "$STUB_DIR/smoke.log"\n')
    box.run("watch")
    box.run("watch", RM_ALERT_TRAILS="0")
    assert (box.tmp / "smoke.log").read_text().splitlines() == ["--local --trails", "--local"]


def log_line(path: str, status: int, micros: int, agent: str = "Mozilla/5.0") -> str:
    return f'[12/Nov/2026:20:00:00 +0000] "POST {path}" {status} 120 {micros} "{agent}"\n'


def test_server_errors_in_the_api_log_are_posted_then_cleared(box: Box) -> None:
    box.hook()
    (box.tmp / "api-log").write_text(log_line("/api/route", 500, 1000) * 2)
    box.run("watch")
    assert box.posts() == []  # two is under our default of three
    three = log_line("/api/route", 500, 1000) * 2 + log_line("/api/geocode", 502, 9)
    (box.tmp / "api-log").write_text(three)
    box.run("watch")
    posts = box.posts()
    assert len(posts) == 1
    assert "3 requests with a server error" in posts[0]
    assert "POST /api/route 500" in posts[0]
    assert "--since 10m api" in (box.tmp / "compose.log").read_text()
    (box.tmp / "api-log").write_text(log_line("/api/route", 200, 1000))
    box.run("watch")
    assert "server errors are back under" in box.posts()[-1]


def test_slow_route_plans_are_posted(box: Box) -> None:
    box.hook()
    lines = log_line("/api/route", 200, 31_000_000) * 3
    lines += log_line("/tiles/stress/:zxy", 200, 60_000_000) * 5
    (box.tmp / "api-log").write_text(lines)
    box.run("watch")
    posts = box.posts()
    assert len(posts) == 1
    assert "3 route plans took over 30 s" in posts[0]


def test_the_scorecards_own_slow_plans_are_not_posted(box: Box) -> None:
    """2026-12-27: the nightly scorecard's long trips were reported as riders waiting. The agent
    is the one scripts/route_scorecard.py sends."""
    agent = "routemaker-scorecard"
    assert f'"User-Agent": "{agent}"' in (REPO / "scripts" / "route_scorecard.py").read_text()
    box.hook()
    scorecard = log_line("/api/route", 200, 40_000_000, agent) * 5
    riders = log_line("/api/route", 200, 31_000_000)
    (box.tmp / "api-log").write_text(scorecard + riders * 2)
    box.run("watch")
    assert box.posts() == []
    (box.tmp / "api-log").write_text(scorecard + riders * 3)
    box.run("watch")
    assert "3 route plans took over 30 s" in box.posts()[0]
    # Its server errors still count: a broken planner is broken for riders too.
    (box.tmp / "api-log").write_text(log_line("/api/route", 500, 1000, agent) * 3)
    box.run("watch")
    assert any("3 requests with a server error" in post for post in box.posts())


def test_a_restart_or_memory_kill_is_posted_once(box: Box) -> None:
    box.hook()
    (box.tmp / "ps").write_text("abc123\ndef456\n")
    (box.tmp / "inspect").write_text("/beta-api-1 0 false\n/beta-photon-1 2 false\n")
    box.run("watch")
    assert box.posts() == []  # the first check only records the counts
    (box.tmp / "inspect").write_text("/beta-api-1 1 true\n/beta-photon-1 2 false\n")
    box.run("watch")
    posts = box.posts()
    assert len(posts) == 1
    assert "beta-api-1 restarted 1 time(s), killed for memory" in posts[0]
    assert "photon" not in posts[0]
    box.run("watch")
    assert len(box.posts()) == 1
    # a deploy recreates containers and their counts start again: no alert
    (box.tmp / "inspect").write_text("/beta-api-1 0 false\n/beta-photon-1 0 false\n")
    box.run("watch")
    assert len(box.posts()) == 1


def test_low_memory_and_disk_are_posted_when_seen_twice(box: Box) -> None:
    box.hook()
    (box.tmp / "meminfo").write_text("MemAvailable: 200000 kB\n")
    (box.tmp / "df-free").write_text("1500")
    box.run("watch")
    assert box.posts() == []
    box.run("watch")
    posts = box.posts()
    assert any("only 195 MiB of memory available" in p for p in posts)
    short = "short of disk: / (1500 MiB free) /var/lib/docker (1500 MiB free)"
    assert any(short in p for p in posts)
    (box.tmp / "meminfo").write_text("MemAvailable: 2000000 kB\n")
    (box.tmp / "df-free").write_text("50000")
    box.run("watch")
    assert any("memory is back" in p for p in box.posts())
    assert any("enough disk again" in p for p in box.posts())


def test_a_full_data_or_state_folder_is_posted(box: Box) -> None:
    """DATA_ROOT (postgres, tiles, backups) and RM_STATE may be their own disk."""
    box.hook()
    (box.tmp / ".env").write_text("DATA_ROOT=/data/routemaker\n")
    (box.tmp / "df-low-dir").write_text("/data/routemaker")
    (box.tmp / "df-free-at").write_text("900")
    box.run("watch")
    box.run("watch")
    assert any("short of disk: /data/routemaker (900 MiB free)" in p for p in box.posts())
    (box.tmp / "df-low-dir").write_text(str(box.state))
    box.run("watch")
    box.run("watch")
    assert any(f"short of disk: {box.state} (900 MiB free)" in p for p in box.posts())


def test_a_disk_shared_by_several_folders_is_named_once(box: Box) -> None:
    box.hook()
    (box.tmp / ".env").write_text("DATA_ROOT=/data/routemaker\n")
    (box.tmp / "df-mount").write_text("/")
    (box.tmp / "df-free").write_text("1500")
    box.run("watch")
    box.run("watch")
    assert any("short of disk: / (1500 MiB free) (under 2048" in p for p in box.posts())


def test_the_public_address_and_its_certificate(box: Box) -> None:
    box.hook()
    (box.tmp / ".env").write_text("RM_BETA_HOST=beta.example.org\n")
    # the stub curl answers 204 with no body: not the api's "ok"
    box.run("watch")
    box.run("watch")
    assert any("the public address does not answer" in p and "HTTP 204" in p for p in box.posts())
    openssl = box.tmp / "openssl"
    openssl.write_text(
        "#!/bin/sh\n"
        'case "$1" in x509) '
        "echo \"notAfter=$(date -u -d '+5 days' '+%b %d %H:%M:%S %Y GMT')\";; esac\n"
    )
    openssl.chmod(0o755)
    box.run("watch", RM_ALERT_OPENSSL=str(openssl))
    assert any("certificate ends in" in p for p in box.posts())
    for post in box.posts():
        assert "beta.example.org" not in post  # the address stays out of Discord


def status_of(box: Box) -> dict | None:
    path = box.tmp / "data" / "status" / "status.json"
    return json.loads(path.read_text()) if path.exists() else None


def test_riders_see_updating_during_a_deploy_and_nothing_after(box: Box) -> None:
    (box.tmp / "data" / "status").mkdir(parents=True)
    env = {"RM_DATA": str(box.tmp / "data")}
    assert box.run("status", "updating", **env).returncode == 0
    assert status_of(box) == {"state": "updating"}
    path = box.tmp / "data" / "status" / "status.json"
    assert oct(path.stat().st_mode & 0o777) == "0o644"  # nginx reads it
    assert box.run("status", "done", **env).returncode == 0
    assert status_of(box) is None  # all well: no file, the app's 404


def test_riders_see_what_is_down_once_it_is_seen_twice(box: Box) -> None:
    (box.tmp / "data" / "status").mkdir(parents=True)
    env = {"RM_DATA": str(box.tmp / "data")}
    (box.tmp / "smoke-fails").write_text(
        "FAIL  a mountain-bike route is planned on the mtb graph: no match\n"
        "FAIL  place search finds Union Station: no match\n"
    )
    box.run("watch", **env)
    assert status_of(box) is None  # once could be a router restarting
    box.run("watch", **env)
    assert status_of(box) == {"state": "degraded", "parts": ["trails", "search"]}
    # a deploy's "updating" wins while it lasts
    box.run("status", "updating", **env)
    assert status_of(box) == {"state": "updating"}
    box.run("status", "done", **env)
    assert status_of(box)["state"] == "degraded"
    (box.tmp / "smoke-fails").unlink()
    box.run("watch", **env)
    assert status_of(box) is None


def test_no_status_directory_writes_nothing(box: Box) -> None:
    assert box.run("status", "updating", RM_DATA=str(box.tmp / "data")).returncode == 0
    assert not (box.tmp / "data").exists()


def test_restarts_in_back_to_back_checks_are_each_posted(box: Box) -> None:
    """The review of #1197: the alert's own record must not overwrite the counts it compares."""
    box.hook()
    (box.tmp / "ps").write_text("abc123\n")
    inspect = box.tmp / "inspect"
    for count in range(4):
        inspect.write_text(f"/beta-api-1 {count} true\n")
        box.run("watch")
    assert len([p for p in box.posts() if "beta-api-1 restarted" in p]) == 3


def test_the_planners_busy_503_is_not_a_server_error(box: Box) -> None:
    box.hook()
    (box.tmp / "api-log").write_text(log_line("/api/route", 503, 1000) * 6)
    box.run("watch")
    assert not any("server error" in p for p in box.posts())


def test_riders_see_the_fault_even_when_discord_refuses_the_alert(box: Box) -> None:
    (box.tmp / "data" / "status").mkdir(parents=True)
    env = {"RM_DATA": str(box.tmp / "data")}
    box.hook()
    (box.tmp / "smoke-fails").write_text("FAIL  place search finds Union Station: no match\n")
    box.run("watch", STUB_CODE="500", **env)
    box.run("watch", STUB_CODE="500", **env)
    assert status_of(box) == {"state": "degraded", "parts": ["search"]}


# --- Kills inside a container (cgroup oom_kill; the beta's api and worker, 2026-12-21 to 23) ---

WORKER_ID = "a1" * 32
API_ID = "0c" * 32


def cgroup_box(box: Box, counts: dict[str, int], v1: bool = False) -> dict:
    """Containers as compose and docker list them, each with a /proc/PID/cgroup line and an
    oom_kill count where the systemd driver puts them (cgroup v2), or under memory/ (v1)."""
    ids = {"worker": (WORKER_ID, 401), "api": (API_ID, 402)}
    (box.tmp / "ps").write_text("".join(f"{cid[:12]}\n" for cid, _ in ids.values()))
    (box.tmp / "inspect-oom").write_text(
        "".join(f"{cid} {pid} {svc}\n" for svc, (cid, pid) in ids.items())
    )
    for svc, (cid, pid) in ids.items():
        proc = box.tmp / "proc" / str(pid)
        proc.mkdir(parents=True, exist_ok=True)
        scope = f"/system.slice/docker-{cid}.scope"
        if v1:
            (proc / "cgroup").write_text(f"4:memory:/docker/{cid}\n1:name=systemd:{scope}\n")
            folder = box.tmp / "cg" / "memory" / "docker" / cid
            name, text = "memory.oom_control", "oom_kill_disable 0\nunder_oom 0\noom_kill {n}\n"
        else:
            (proc / "cgroup").write_text(f"0::{scope}\n")
            folder = box.tmp / "cg" / scope.lstrip("/")
            name, text = "memory.events", "low 0\nhigh 0\nmax 9\noom 3\noom_kill {n}\n"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text.format(n=counts.get(svc, 0)))
    return {"RM_ALERT_PROC": str(box.tmp / "proc"), "RM_ALERT_CGROUP_ROOT": str(box.tmp / "cg")}


@pytest.mark.parametrize("v1", [False, True])
def test_a_worker_killed_for_memory_inside_its_container_is_posted_at_once(
    box: Box, v1: bool
) -> None:
    box.hook()
    env = cgroup_box(box, {"worker": 15, "api": 17}, v1)
    box.run("watch", **env)
    assert box.posts() == []  # the first check only records the counts
    env = cgroup_box(box, {"worker": 16, "api": 17}, v1)
    box.run("watch", **env)
    posts = box.posts()
    assert len(posts) == 1 and "worker: 1 kill(s) for memory" in posts[0], posts
    box.run("watch", **env)
    assert len(box.posts()) == 1


ROUTER_SLICE = "system-rmrouters.slice"


def test_a_router_killed_in_its_own_container_is_counted_inside_the_slice(box: Box) -> None:
    env = cgroup_box(box, {"api": 1})
    scope = f"/system.slice/{ROUTER_SLICE}/docker-{API_ID}.scope"
    (box.tmp / "inspect-oom").write_text(f"{API_ID} 402 valhalla-standard\n")
    (box.tmp / "proc" / "402" / "cgroup").write_text(f"0::{scope}\n")
    folder = box.tmp / "cg" / scope.lstrip("/")
    folder.mkdir(parents=True)
    for n in (4, 6):
        (folder / "memory.events").write_text(f"oom 9\noom_kill {n}\noom_group_kill 0\n")
        box.run("watch", **env)
    assert "oom-valhalla-standard 2" in (box.state / "alerts" / "events").read_text()


def test_the_routers_running_out_of_their_shared_limit_is_told_from_one_routers_own(
    box: Box,
) -> None:
    box.hook()
    env = cgroup_box(box, {})
    folder = box.tmp / "cg" / "system.slice" / ROUTER_SLICE
    folder.mkdir(parents=True)

    def counts(local: int, below: int) -> None:
        # memory.events adds up what is below it; only the .local file is the slice's own limit.
        (folder / "memory.events").write_text(f"oom {below}\noom_kill {below}\n")
        (folder / "memory.events.local").write_text(f"max 9\noom {local}\noom_kill 0\n")

    counts(2, 5)
    box.run("watch", **env)  # the first check only records
    counts(2, 6)  # a router at its own cap
    box.run("watch", **env)
    assert box.posts() == []
    counts(5, 9)
    box.run("watch", **env)
    box.run("watch", **env)
    (post,) = box.posts()
    assert "ran out of their shared 5 GiB" in post
    assert not box.bodies()[0]["content"].startswith("@everyone")  # the restart's post tags
    counts(1, 1)  # a reboot starts the count again
    box.run("watch", **env)
    assert len(box.posts()) == 2
    box.run("daily", **env)
    assert "the routers' shared 5 GiB ran out in 2 check(s)" in box.posts()[-1]


def test_routers_on_larger_caps_without_their_limit_are_posted(box: Box) -> None:
    box.hook()
    env = cgroup_box(box, {})
    check = box.tmp / "router-limit"
    check.write_text('#!/bin/sh\necho "not in force: REASON"\nexit 1\n')
    check.chmod(0o755)
    env["RM_ALERT_ROUTER_LIMIT"] = str(check)
    (box.tmp / "inspect-parent").write_text("\n\n")  # no router depends on it
    box.run("watch", **env)
    box.run("watch", **env)
    assert box.posts() == []
    (box.tmp / "inspect-parent").write_text(f"\n{ROUTER_SLICE}\n")
    box.run("watch", **env)
    box.run("watch", **env)
    (post,) = box.posts()
    assert "shared limit is not in force" in post and "REASON" in post
    check.write_text("#!/bin/sh\nexit 0\n")
    box.run("watch", **env)
    assert len(box.posts()) == 2


def test_a_container_without_a_readable_count_is_passed_over(box: Box) -> None:
    box.hook()
    env = cgroup_box(box, {"worker": 1})
    env["RM_ALERT_CGROUP_ROOT"] = str(box.tmp / "nowhere")
    assert box.run("watch", **env).returncode == 0
    assert box.run("watch", **env).returncode == 0
    assert box.posts() == []


GUNICORN_KILL = (
    "[2026-12-23 08:03:40 +0000] [1] [ERROR] "
    "Worker (pid:9) was sent SIGKILL! Perhaps out of memory?\n"
)
GUNICORN_TIMEOUT = "[2026-12-23 08:03:40 +0000] [1] [CRITICAL] WORKER TIMEOUT (pid:11)\n"


def test_api_worker_kills_are_posted_at_three_in_an_hour_then_cleared(box: Box) -> None:
    box.hook()
    env = cgroup_box(box, {"api": 17})
    box.run("watch", **env)
    # One memory kill seen twice (the count and gunicorn's line) is one, with one timeout: two.
    env = cgroup_box(box, {"api": 18})
    (box.tmp / "api-log").write_text(GUNICORN_KILL + GUNICORN_TIMEOUT)
    box.run("watch", **env)
    assert box.posts() == []
    (box.tmp / "api-log").write_text(GUNICORN_KILL)
    box.run("watch", **env)
    posts = box.posts()
    assert len(posts) == 1 and "lost 3 gunicorn workers in the last hour" in posts[0], posts
    # An hour on, the kills have aged out of the count.
    events = box.state / "alerts" / "events"
    old = int(time.time()) - 3700
    events.write_text(
        "".join(f"{old} {line.split(' ', 1)[1]}" for line in events.read_text().splitlines(True))
    )
    (box.tmp / "api-log").write_text("")
    box.run("watch", **env)
    assert "holding up again" in box.posts()[-1]


# --- The daily post -------------------------------------------------------------------------


def daily_box(box: Box, events: str, backup_age_h: float | None) -> dict:
    (box.state / "alerts").mkdir(exist_ok=True)
    now = int(time.time())
    (box.state / "alerts" / "events").write_text(events.format(now=now, old=now - 90000))
    # As the worker's `find -printf '%T@ %s %f'` lists them (the folder is closed to the host user).
    if backup_age_h is not None:
        (box.tmp / "backups").write_text(
            f"{now - backup_age_h * 3600:.4f} {3 * 1048576} routemaker-20261223T070012Z.dump.age\n"
            f"{now - 90000}.5 1 routemaker-20261222T070010Z.dump.age\n"
        )
    return {}


def test_the_daily_post_says_all_is_well_in_a_few_lines(box: Box) -> None:
    box.hook()
    env = daily_box(box, "".join("{now} watch 1\n" for _ in range(130)) + "{old} oom-api 9\n", 5)
    assert box.run("daily", **env).returncode == 0
    (post,) = box.posts()
    assert post.startswith("RouteMaker beta: daily, last 24 h: OK\n"), post
    assert box.bodies()[0]["content"] == post  # untagged
    assert "memory kills: none; api workers lost: 0 killed, 0 timed out" in post
    assert "backup: routemaker-20261223T070012Z.dump.age, 5 h old, 3 MB" in post
    assert "disk free: / 48 GiB" in post and "watch: 130 runs" in post
    assert len(post.splitlines()) <= 6


def test_the_daily_post_flags_kills_a_missing_backup_and_a_quiet_watch(box: Box) -> None:
    box.hook()
    events = (
        "{now} watch 1\n{now} watch-skipped 1\n{now} oom-worker 2\n{now} oom-api 3\n"
        "{now} api-kill 4\n{now} api-timeout 1\n"
    )
    env = daily_box(box, events, None)
    box.run("daily", **env)
    (post,) = box.posts()
    assert "ATTENTION" in post.splitlines()[0]
    assert "oom-" not in post and "worker 2" in post and "api 3" in post
    assert "api workers lost: 4 killed, 1 timed out" in post
    assert "backup: none found" in post and "watch: 1 runs" in post


def test_the_daily_post_says_whether_the_backup_is_in_s3(box: Box) -> None:
    box.hook()
    env = daily_box(box, "{now} watch 1\n" * 130, 5)
    (box.state / "s3-backup").write_text("routemaker-20261223T070012Z.dump.age\n")
    box.run("daily", RM_BACKUP_BUCKET="a-bucket", **env)
    assert "3 MB, copied to S3" in box.posts()[-1] and "24 h: OK" in box.posts()[-1]
    (box.state / "s3-backup-failing").touch()
    box.run("daily", RM_BACKUP_BUCKET="a-bucket", **env)
    assert "the S3 job is failing" in box.posts()[-1] and "ATTENTION" in box.posts()[-1]
    (box.state / "s3-backup").write_text("routemaker-20261222T070010Z.dump.age\n")
    box.run("daily", RM_BACKUP_BUCKET="a-bucket", **env)
    assert "NOT in S3" in box.posts()[-1] and "ATTENTION" in box.posts()[-1]


BOT_TOKEN = "bot-secret-token"


def bot(box: Box, channel: str = "4242") -> None:
    (box.state / "discord").mkdir(exist_ok=True)
    (box.state / "discord" / "bot-token").write_text(BOT_TOKEN + "\n")
    if channel:
        (box.state / "discord" / "health-channel").write_text(channel + "\n")


def test_the_bot_posts_to_its_channel_with_the_token_only_on_stdin(box: Box) -> None:
    box.hook()
    bot(box)
    assert box.run("note", "hello").returncode == 0
    assert box.posts() == ["RouteMaker beta: hello"]
    config = configs(box)
    assert 'url = "https://discord.com/api/v10/channels/4242/messages"' in config
    assert f'header = "Authorization: Bot {BOT_TOKEN}"' in config
    assert not (box.tmp / "leaks").exists()


def test_a_refused_bot_post_falls_back_to_the_webhook(box: Box) -> None:
    box.hook()
    bot(box)
    done = box.run("note", "hello", STUB_FAIL_AFTER="0")
    assert "Discord (the bot) answered HTTP 500" in done.stderr
    assert "the webhook answered HTTP 500" in done.stderr
    assert BOT_TOKEN not in done.stdout + done.stderr


def test_the_bot_finds_its_channel_by_name_once(box: Box) -> None:
    seen: list[str] = []

    class Fake(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            # Discord answers 403 (error 1010) to urllib's own name.
            assert self.headers["User-Agent"].startswith("DiscordBot (")
            seen.append(self.headers["Authorization"])
            if self.path == "/users/@me/guilds":
                body = [{"id": "7"}]
            else:
                body = [
                    {"id": "1", "type": 0, "name": "closure-feed"},
                    {"id": "99", "type": 0, "name": "health-summary"},
                    {"id": "2", "type": 2, "name": "health-summary"},
                ]
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args: object) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        box.hook()
        bot(box, channel="")
        api = f"http://127.0.0.1:{server.server_port}"
        assert box.run("note", "one", RM_DISCORD_API=api).returncode == 0
        assert box.run("note", "two", RM_DISCORD_API=api).returncode == 0
    finally:
        server.shutdown()
    assert (box.state / "discord" / "health-channel").read_text().strip() == "99"
    assert seen == [f"Bot {BOT_TOKEN}"] * 2  # guilds + channels, the first time only
    assert f'url = "{api}/channels/99/messages"' in configs(box)


def test_junk_in_the_channel_file_or_token_posts_by_webhook(box: Box) -> None:
    box.hook()
    bot(box, channel="12ab34")
    done = box.run("note", "one")
    assert "does not hold a channel id" in done.stderr
    assert all("/channels/" not in c for c in configs(box))
    bot(box)
    (box.state / "discord" / "bot-token").write_text('tok" -o "/tmp/x\n')
    done = box.run("note", "two")
    assert "does not hold a plain token" in done.stderr
    assert all("Authorization" not in c for c in configs(box))
    assert box.posts() == ["RouteMaker beta: one", "RouteMaker beta: two"]


def test_a_failed_channel_search_waits_an_hour(box: Box) -> None:
    box.hook()
    bot(box, channel="")
    api = "http://127.0.0.1:9"  # nothing listens
    first = box.run("note", "one", RM_DISCORD_API=api)
    assert "could not list its channels" in first.stderr and BOT_TOKEN not in first.stderr
    assert (box.state / "discord" / "health-channel.tried").exists()
    second = box.run("note", "two", RM_DISCORD_API=api)
    assert "could not list" not in second.stderr
    assert box.posts() == ["RouteMaker beta: one", "RouteMaker beta: two"]
