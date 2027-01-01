"""The beta's S3 copy of its nightly backups: scripts/beta/backup-s3.sh (docs/OPERATIONS.md, "The
S3 copy of beta backups").

Run against a fake worker that serves a local folder and a fake `aws` that keeps a bucket in a
folder and, like S3, refuses bytes that do not match the checksum sent with them.
"""

from __future__ import annotations

import fcntl
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "beta" / "backup-s3.sh"

# exec -T worker CMD...: runs CMD with /data/backups pointed at the test's folder. The file
# STUB_DIR/cut-off makes `cat` stop halfway, as when the worker restarts under the copy.
STUB_COMPOSE = """#!/bin/bash
[ ! -f "$STUB_DIR/worker-down" ] || exit 1
shift 3
args=("${@//\\/data\\/backups/$STUB_DIR/backups}")
if [ "$1" = cat ] && [ -f "$STUB_DIR/cut-off" ]; then head -c 5 "${args[1]}"; exit 0; fi
exec "${args[@]}"
"""
FAKE_AWS = """#!{python}
import base64, hashlib, os, pathlib, sys
stub = pathlib.Path(os.environ["STUB_DIR"])
bucket = stub / "bucket"
args = sys.argv[1:]
opt = {{a: b for a, b in zip(args, args[1:]) if a.startswith("--")}}
with (stub / "aws.log").open("a") as log:
    log.write(" ".join(args[:2]) + " " + opt.get("--key", "") + "\\n")
for name in ("AWS_ACCESS_KEY_ID", "AWS_PROFILE"):
    assert name not in os.environ, name
assert os.environ["AWS_CONFIG_FILE"] == os.environ["AWS_SHARED_CREDENTIALS_FILE"] == "/dev/null"
assert args[0] == "s3api" and opt["--bucket"] == "a-bucket" and opt["--region"] == "us-west-2"
if (stub / ("refuse-" + args[1])).exists():
    sys.exit("An error occurred (AccessDenied) when calling the operation")
if args[1] == "list-objects-v2":
    files = sorted(p for p in bucket.rglob("*") if p.is_file())
    keys = [p for p in files if str(p.relative_to(bucket)).startswith(opt["--prefix"])]
    print("\\n".join(f"{{p.relative_to(bucket)}}\\t{{p.stat().st_size}}" for p in keys) or "None")
elif args[1] == "put-object":
    body = pathlib.Path(opt["--body"]).read_bytes()
    if base64.b64encode(hashlib.sha256(body).digest()).decode() != opt["--checksum-sha256"]:
        sys.exit("An error occurred (BadDigest) when calling the PutObject operation")
    (bucket / opt["--key"]).write_bytes(body)
elif args[1] == "delete-object":
    (bucket / opt["--key"]).unlink()
else:
    sys.exit("not modelled")
"""


def dump_name(age: timedelta) -> str:
    return f"routemaker-{datetime.now(UTC) - age:%Y%m%dT%H%M%SZ}.dump.age"


class Beta:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.state = tmp / "state"
        self.backups = tmp / "backups"
        self.bucket = tmp / "bucket" / "beta"
        for folder in (self.state, self.backups, self.bucket):
            folder.mkdir(parents=True)
        self.vars = self.state / "vars.sh"
        self.vars.write_text(
            f"export RM_STATE={self.state} RM_SRC={tmp} RM_PY={sys.executable}\n"
            "export RM_BACKUP_BUCKET=a-bucket RM_BACKUP_REGION=us-west-2\n"
        )
        (tmp / "compose").write_text(STUB_COMPOSE)
        (tmp / "aws").write_text(FAKE_AWS.format(python=sys.executable))
        (tmp / "df").write_text('#!/bin/sh\necho head\necho "d 1 1 ${STUB_FREE:-90000} 1% /"\n')
        for name in ("compose", "aws", "df"):
            (tmp / name).chmod(0o755)

    def backup(self, age: timedelta, text: str = "encrypted bytes") -> str:
        name = dump_name(age)
        (self.backups / name).write_text(text)
        return name

    def copy(self, age: timedelta) -> str:
        name = dump_name(age)
        (self.bucket / name).write_text("old copy")
        return name

    def run(self, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(SCRIPT)],
            capture_output=True,
            text=True,
            check=False,
            env={
                "PATH": os.environ["PATH"],
                "HOME": str(self.tmp),
                "RM_VARS": str(self.vars),
                "RM_S3_AWS": str(self.tmp / "aws"),
                "RM_ALERT_COMPOSE": str(self.tmp / "compose"),
                "RM_ALERT_DF": str(self.tmp / "df"),
                "STUB_DIR": str(self.tmp),
                # An expired sign-in or a stray key on the server must not win over its role.
                "AWS_ACCESS_KEY_ID": "stale",
                "AWS_PROFILE": "stale",
                **env,
            },
        )

    def in_s3(self) -> set[str]:
        return {path.name for path in self.bucket.iterdir()}

    def calls(self, operation: str) -> int:
        return (self.tmp / "aws.log").read_text().count(f"s3api {operation} ")

    def error(self) -> str:
        path = self.state / "s3-backup-error"
        return path.read_text() if path.exists() else ""


@pytest.fixture
def beta(tmp_path: Path) -> Beta:
    return Beta(tmp_path)


def test_the_newest_encrypted_backup_is_copied_once(beta: Beta) -> None:
    beta.backup(timedelta(days=1, hours=1))
    name = beta.backup(timedelta(hours=1))
    (beta.backups / "pre-update-20261228T010000Z.dump").write_text("plain")
    done = beta.run()
    assert done.returncode == 0, done.stderr
    assert beta.in_s3() == {name}  # never the plain copy
    assert (beta.bucket / name).read_text() == "encrypted bytes"
    mark = beta.state / "s3-backup"
    assert mark.read_text() == name + "\n"
    made = datetime.strptime(name[11:27], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    assert mark.stat().st_mtime == made.timestamp()  # the backup's own time, not the upload's
    assert not (beta.state / "s3-upload").exists()  # no copy left on the server's disk
    assert beta.run().returncode == 0
    assert beta.calls("put-object") == 1


def test_copies_leave_s3_after_six_days(beta: Beta) -> None:
    gone = beta.copy(timedelta(days=6, minutes=5))
    kept = beta.copy(timedelta(days=5, hours=22))
    (beta.bucket / "something-else").write_text("not a backup")
    name = beta.backup(timedelta(hours=1))
    assert beta.run().returncode == 0
    assert beta.in_s3() == {kept, name, "something-else"}
    assert gone not in beta.in_s3()


def test_the_newest_copy_stays_when_backups_have_stopped(beta: Beta) -> None:
    old = beta.backup(timedelta(days=9))
    older = beta.copy(timedelta(days=10))
    assert beta.run().returncode == 0
    assert beta.in_s3() == {old} and older != old


def test_a_cut_off_copy_never_reaches_s3_and_the_next_pass_mends_it(beta: Beta) -> None:
    kept = beta.copy(timedelta(days=8))
    name = beta.backup(timedelta(hours=1))
    (beta.tmp / "cut-off").touch()
    done = beta.run()
    assert done.returncode == 1 and "cut off" in beta.error()
    assert beta.calls("put-object") == 0
    assert beta.in_s3() == {kept}  # nothing old goes before a new one is there
    assert not (beta.state / "s3-backup").exists()
    (beta.tmp / "cut-off").unlink()
    assert beta.run().returncode == 0
    assert beta.in_s3() == {name} and beta.error() == ""
    assert not (beta.state / "s3-backup-failing").exists()


@pytest.mark.parametrize(
    ("operation", "says"),
    [
        ("list-objects-v2", "cannot list the bucket"),
        ("put-object", "was refused"),
        ("delete-object", "could not delete"),
    ],
)
def test_a_refusal_by_s3_is_a_failed_pass_with_its_reason(
    beta: Beta, operation: str, says: str
) -> None:
    beta.copy(timedelta(days=8))
    beta.copy(timedelta(days=2))
    beta.backup(timedelta(hours=1))
    (beta.tmp / f"refuse-{operation}").touch()
    assert beta.run().returncode == 1
    assert says in beta.error() and "AccessDenied" in beta.error()


def test_a_refused_delete_does_not_stop_the_upload(beta: Beta) -> None:
    beta.copy(timedelta(days=8))
    name = beta.backup(timedelta(hours=1))
    (beta.tmp / "refuse-delete-object").touch()
    assert beta.run().returncode == 1
    assert name in beta.in_s3() and (beta.state / "s3-backup").read_text() == name + "\n"
    assert (beta.state / "s3-backup-failing").exists()


def test_a_worker_that_is_down_does_not_stop_the_deleting(beta: Beta) -> None:
    beta.copy(timedelta(days=8))
    kept = beta.copy(timedelta(days=7))  # the newest there
    (beta.tmp / "worker-down").touch()
    assert beta.run().returncode == 1
    assert beta.in_s3() == {kept} and "worker is down" in beta.error()


def test_a_short_disk_stops_the_copy_not_the_deleting(beta: Beta) -> None:
    beta.copy(timedelta(days=8))
    kept = beta.copy(timedelta(days=2))
    beta.backup(timedelta(hours=1))
    assert beta.run(STUB_FREE="2500").returncode == 1
    assert "not enough disk" in beta.error() and beta.in_s3() == {kept}


def test_an_older_backup_never_replaces_a_newer_copy(beta: Beta) -> None:
    beta.backup(timedelta(days=9))
    kept = beta.copy(timedelta(days=7))
    assert beta.run().returncode == 0
    assert beta.in_s3() == {kept}
    assert (beta.state / "s3-backup").read_text() == kept + "\n"


def test_a_copy_of_another_size_is_sent_again(beta: Beta) -> None:
    name = beta.backup(timedelta(hours=1))
    (beta.bucket / name).write_text("half")
    assert beta.run().returncode == 0
    assert (beta.bucket / name).read_text() == "encrypted bytes"


def test_a_name_that_is_no_date_is_passed_over(beta: Beta) -> None:
    odd = "routemaker-20201399T000000Z.dump.age"
    (beta.bucket / odd).write_text("x")
    beta.copy(timedelta(days=8))
    name = beta.backup(timedelta(hours=1))
    assert beta.run().returncode == 0
    assert beta.in_s3() == {odd, name}


def test_two_passes_never_run_at_once(beta: Beta) -> None:
    beta.backup(timedelta(hours=1))
    with (beta.state / "s3-backup.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        done = beta.run()
    assert done.returncode == 0 and "another pass" in done.stdout
    assert beta.in_s3() == set()


@pytest.mark.parametrize("line", ["", "RM_BACKUP_BUCKET=a-bucket", "RM_BACKUP_REGION=us-west-2"])
def test_without_both_settings_it_does_nothing(beta: Beta, line: str) -> None:
    beta.vars.write_text(f"export RM_STATE={beta.state} RM_SRC={beta.tmp} {line}\n")
    beta.backup(timedelta(hours=1))
    assert beta.run().returncode == 0
    assert not (beta.tmp / "aws.log").exists() and beta.error() == ""


def nights(beta: Beta, count: int = 7) -> list[str]:
    """That many nightly backups on the server, newest first, and the older ones in S3 too."""
    names = [beta.backup(timedelta(days=n, hours=1)) for n in range(count)]
    for name in names[1:6]:  # S3 keeps six days
        (beta.bucket / name).write_text("encrypted bytes")
    return names


def on_the_server(beta: Beta) -> set[str]:
    return {path.name for path in beta.backups.iterdir()}


def test_every_backup_stays_on_the_server_by_default(beta: Beta) -> None:
    names = nights(beta)
    for setting in ({}, {"RM_BACKUP_LOCAL_KEEP": "7"}):
        done = beta.run(**setting)
        assert done.returncode == 0, done.stderr
        assert on_the_server(beta) == set(names) and "on the server" not in done.stdout


def test_fewer_stay_on_the_server_once_s3_has_the_rest(beta: Beta) -> None:
    names = nights(beta)
    plain = beta.backups / "pre-update-20261228T010000Z.dump"
    plain.write_text("plain")
    done = beta.run(RM_BACKUP_LOCAL_KEEP="3")
    assert done.returncode == 0, done.stderr
    # The seventh is past S3's six days: not confirmed there, so it waits for its own age limit.
    assert on_the_server(beta) == {*names[:3], names[6], plain.name}
    assert f"{names[6]} is not in S3; it stays" in done.stdout
    assert beta.in_s3() == set(names[:6])
    assert beta.run(RM_BACKUP_LOCAL_KEEP="3").returncode == 0
    assert on_the_server(beta) == {*names[:3], names[6], plain.name}


def test_a_backup_s3_does_not_hold_whole_stays_on_the_server(beta: Beta) -> None:
    names = nights(beta, 6)
    (beta.bucket / names[4]).write_text("cut off")
    (beta.bucket / names[5]).unlink()
    assert beta.run(RM_BACKUP_LOCAL_KEEP="3").returncode == 0
    assert on_the_server(beta) == {*names[:3], names[4], names[5]}


def test_a_copy_this_pass_deletes_from_s3_is_not_counted_as_there(beta: Beta) -> None:
    names = nights(beta, 7)
    (beta.bucket / names[6]).write_text("encrypted bytes")  # over six days: pruned this pass
    done = beta.run(RM_BACKUP_LOCAL_KEEP="3")
    assert done.returncode == 0 and f"deleted {names[6]} (over 6 days old)" in done.stdout
    assert names[6] in on_the_server(beta)


def test_no_backup_goes_while_the_s3_copies_are_old(beta: Beta) -> None:
    names = [beta.backup(timedelta(days=n, hours=14)) for n in range(1, 6)]
    for name in names:
        (beta.bucket / name).write_text("encrypted bytes")
    done = beta.run(RM_BACKUP_LOCAL_KEEP="3")
    assert done.returncode == 0 and "over 36 hours old" in done.stdout
    assert on_the_server(beta) == set(names)


def test_no_backup_goes_when_s3_is_off_or_the_pass_fails(beta: Beta) -> None:
    names = nights(beta)
    off = beta.vars.read_text()
    beta.vars.write_text(off.replace("RM_BACKUP_BUCKET=a-bucket", "RM_BACKUP_BUCKET="))
    assert beta.run(RM_BACKUP_LOCAL_KEEP="3").returncode == 0
    assert on_the_server(beta) == set(names)
    beta.vars.write_text(off)
    for operation in ("list-objects-v2", "put-object"):
        refuse = beta.tmp / f"refuse-{operation}"
        refuse.touch()
        assert beta.run(RM_BACKUP_LOCAL_KEEP="3").returncode == 1
        refuse.unlink()
        assert on_the_server(beta) == set(names)


@pytest.mark.parametrize("odd", ["0", "2", "8", "three", "3; rm"])
def test_an_odd_number_to_keep_deletes_nothing_and_is_reported(beta: Beta, odd: str) -> None:
    names = nights(beta)
    assert beta.run(RM_BACKUP_LOCAL_KEEP=odd).returncode == 1
    assert "from 3 to 7" in beta.error()
    assert on_the_server(beta) == set(names) and (beta.state / "s3-backup").exists()
