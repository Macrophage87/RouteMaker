"""scripts/cloud/launch.sh: the one-command cloud rebuild, against a fake `aws`.

Nothing here reaches AWS. The fake `aws` answers the EC2, SSM and S3 calls the launcher
makes from small state files (the box's states in turn, the command's statuses in turn,
how many looks before the result appears) and records every call; send-inputs.sh and
import-result.sh are stand-ins that record their arguments (they have their own tests in
tests/test_cloud_scripts.py). What is asserted is the order of the steps, the regions each
call goes to, what ends a wait, and that a box the launcher started is stopped however it
ends, and never one it did not start.
"""

from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import time
from contextlib import suppress
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
LAUNCH = REPO / "scripts" / "cloud" / "launch.sh"
INSTANCE = "i-0123456789abcdef0"
COMMIT = "c" * 40
URL = "s3://bucket/rebuild-checkpoints/transfer/cloud-20261012"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

FAKE_AWS = r"""#!/usr/bin/env bash
# The permission probes (--dry-run) go to their own log: calls.log holds what was done.
case " $* " in
  *" --dry-run "*)
    printf 'aws %s\n' "$*" >>"$FAKE_DIR/dryrun.log"
    [ -e "$FAKE_DIR/signed_out" ] && exit 255
    for a in start stop; do
      case "$*" in *"ec2 $a-instances"*)
        if [ -e "$FAKE_DIR/${a}_denied" ]; then
          echo "An error occurred (UnauthorizedOperation) when calling ${a^}Instances" >&2
        else
          echo "An error occurred (DryRunOperation) when calling ${a^}Instances" >&2
        fi
        exit 254 ;;
      esac
    done
    exit 252 ;;
esac
printf 'aws %s\n' "$*" >>"$FAKE_DIR/calls.log"
args=()
while [ $# -gt 0 ]; do
  case "$1" in --profile | --region) shift 2 ;; *) args+=("$1"); shift ;; esac
done
set -- "${args[@]}"
# Like the real one, a --query the API's answer has no such path for is an error here.
query="" prev=""
for a in "$@"; do [ "$prev" = --query ] && query=$a; prev=$a; done
case "$query" in
  "" | "Reservations[0].Instances[0].State.Name" | "InstanceInformationList[0].PingStatus" | \
    "Command.CommandId" | "Status" | "[StandardOutputContent,StandardErrorContent]" | \
    "[Status,StandardOutputContent]" | "InstanceInitiatedShutdownBehavior.Value" | \
    "Metadata.sha256") ;;
  *) echo "fake aws: unknown --query $query" >&2; exit 252 ;;
esac
# The first line of a file, the last line kept for every later read. FAIL: signed out.
next() {
  [ -s "$1" ] || return 1
  line=$(head -n1 "$1")
  [ "$(wc -l <"$1")" -gt 1 ] && sed -i 1d "$1"
  [ "$line" != FAIL ] || exit 255
  echo "$line"
}
[ -e "$FAKE_DIR/signed_out" ] && exit 255
# signed_out_at: the sign-in runs out at the first look for a file of this name, for 60 calls.
if [ -e "$FAKE_DIR/signed_out_at" ]; then
  left=$(cat "$FAKE_DIR/signed_out_left" 2>/dev/null || echo 60)
  case "$left $*" in "60 "*"$(cat "$FAKE_DIR/signed_out_at")"* | [1-9]" "* | [1-5][0-9]" "*)
    echo $((left - 1)) >"$FAKE_DIR/signed_out_left"; exit 255 ;;
  esac
fi
case "$1 $2" in
  "ec2 describe-instances") next "$FAKE_DIR/states" ;;
  "ec2 describe-instance-attribute")
    [ ! -e "$FAKE_DIR/attribute_denied" ] || exit 254
    cat "$FAKE_DIR/shutdown_behavior" 2>/dev/null || echo stop ;;
  "ec2 start-instances")
    if [ -e "$FAKE_DIR/start_fails_once" ]; then rm "$FAKE_DIR/start_fails_once"; exit 254; fi
    [ ! -e "$FAKE_DIR/start_fails" ] || exit 254; echo started ;;
  "ec2 stop-instances") [ ! -e "$FAKE_DIR/stop_fails" ] || exit 255; echo stopping ;;
  "ssm describe-instance-information") next "$FAKE_DIR/ping" || echo Online ;;
  "ssm send-command")
    [ ! -e "$FAKE_DIR/send_denied" ] ||
      { echo "An error occurred (AccessDeniedException)" >&2; exit 254; }
    # The box's checks (box-rebuild.sh --preflight-only): their own command id.
    case "$*" in *"--comment RouteMaker box preflight"*)
      while [ $# -gt 0 ]; do
        [ "$1" = --parameters ] && printf '%s' "$2" >"$FAKE_DIR/preflight_params"; shift
      done
      echo 99999999-0000-0000-0000-preflight000; exit 0 ;;
    esac
    # the rebuild's command, not the small checks (attach check, job check)
    case "$*" in *"--comment RouteMaker rebuild"*)
      while [ $# -gt 0 ]; do
        [ "$1" = --parameters ] && printf '%s' "$2" >"$FAKE_DIR/params"; shift
      done ;;
    esac
    echo 11111111-2222-3333-4444-555555555555 ;;
  "ssm get-command-invocation")
    case "$*" in
      *preflight000*)
        if [ -e "$FAKE_DIR/preflight" ]; then cat "$FAKE_DIR/preflight"; else
          printf 'Success\tTest 1 of 1: room on the box ... PASS\n'
          printf 'BOX PREFLIGHT: ALL 1 PASSED\nbox-preflight-passed\n'
        fi ;;
      *"--query Status"*)
        next "$FAKE_DIR/invocation" || echo InProgress ;;
      # --attach's check that box-rebuild.sh holds its lock on the box.
      *"--query [Status,StandardOutputContent]"*)
        next "$FAKE_DIR/attach_check" || printf 'Success\tbox-rebuild-running-fired\n' ;;
      *) printf 'box-rebuild: rebuild job 7 ended failed\tsome stderr\n' ;;
    esac ;;
  "s3 ls")
    [ ! -e "$FAKE_DIR/s3_denied" ] || exit 255
    case "$3" in
      */failed/)
        [ -e "$FAKE_DIR/failed_log" ] || exit 1
        when=$(cat "$FAKE_DIR/failed_when" 2>/dev/null || echo "2026-10-16 10:00:00")
        echo "$when       2048 box-rebuild-20261016T100000Z.log.gz"
        echo "$when       4096 rebuild-20261016T100000Z.log.gz"
        exit 0 ;;
    esac
    # The box's notes step's last file (--notes): there after FAKE_DIR/notes_after looks
    # (none: at once).
    case "$3" in
      */notes/notes.done)
        n=$(cat "$FAKE_DIR/notes_after" 2>/dev/null || echo 0)
        echo $((n - 1)) >"$FAKE_DIR/notes_after"
        [ "$n" -le 0 ]; exit ;;
      # The beta's bundle, whose manifest the box sends last: the same with beta_after.
      */beta/MANIFEST.txt)
        n=$(cat "$FAKE_DIR/beta_after" 2>/dev/null || echo 0)
        echo $((n - 1)) >"$FAKE_DIR/beta_after"
        [ "$n" -le 0 ]; exit ;;
      # No queue (queue.sh) has the box.
      */queue-) exit 1 ;;
      # The kept copy's word (--keep), sent however the copy went: the same with kept_after.
      */kept.done)
        n=$(cat "$FAKE_DIR/kept_after" 2>/dev/null || echo 0)
        echo $((n - 1)) >"$FAKE_DIR/kept_after"
        [ "$n" -le 0 ]; exit ;;
    esac
    n=$(cat "$FAKE_DIR/result_after" 2>/dev/null || echo 99)
    echo $((n - 1)) >"$FAKE_DIR/result_after"
    [ "$n" -le 0 ] ;;
  "s3api head-object")
    # Each input as send-inputs.sh leaves it: its sha256 kept with it. FAKE_DIR/missing: the
    # one that has not arrived.
    key=""; while [ $# -gt 0 ]; do [ "$1" = --key ] && key=$2; shift; done
    name=${key##*/}
    # The network check: like the real launcher (no s3:ListBucket), S3 answers 403 (254).
    if [ "$name" = .s3-check ]; then [ ! -e "$FAKE_DIR/net_down" ] || exit 255; exit 254; fi
    [ "$(cat "$FAKE_DIR/missing" 2>/dev/null)" != "$name" ] || exit 254
    printf '%s\n' "$name" | sha256sum | cut -d' ' -f1 ;;
  "s3 cp")
    case "$3" in
      */failed/rebuild-*) gzip -c "$FAKE_DIR/failed_log" ;;
      */failed/REASON.txt) cat "$FAKE_DIR/reason" 2>/dev/null || exit 1 ;;
      */status.txt) cat "$FAKE_DIR/status" 2>/dev/null || exit 1 ;;
      */owner.txt) cat "$FAKE_DIR/owner" 2>/dev/null || exit 1 ;;
      */kept.done) cat "$FAKE_DIR/kept" 2>/dev/null || echo "kept 20270104T120000Z" ;;
      */out/SHA256SUMS) cat "$FAKE_DIR/out_sums" 2>/dev/null || exit 1 ;;
      */in/SHA256SUMS)
        [ ! -e "$FAKE_DIR/no_sums" ] || exit 1
        for f in db.tar extracts.tar MANIFEST.txt; do
          echo "$(printf '%s\n' "$f" | sha256sum | cut -d' ' -f1)  $f"
        done ;;
      *) cat "$FAKE_DIR/manifest" 2>/dev/null ;;
    esac ;;
  *) exit 1 ;;
esac
"""

FAKE_SCRIPT = r"""#!/usr/bin/env bash
region=${AWS_DEFAULT_REGION:-}
[ "${AWS_REGION:-}" = "$region" ] || region="AWS_REGION=${AWS_REGION:-} differs"
printf '%s region=%s %s\n' "$(basename "$0")" "$region" "$*" >>"$FAKE_DIR/calls.log"
[ ! -e "$FAKE_DIR/$(basename "$0").fails" ] || exit 1
# The real import-result.sh's last line after an install and its dry run.
if [ "$(basename "$0")" = import-result.sh ] && [ ! -e "$FAKE_DIR/import-silent" ]; then
  echo "import-result: installed. Nothing served has changed."
fi
"""


# git: the live checkout is on COMMIT (FAKE_DIR/head: another).
FAKE_GIT = r"""#!/usr/bin/env bash
case "$*" in
  *"rev-parse HEAD"*) cat "$FAKE_DIR/head" 2>/dev/null || echo "COMMIT" ;;
  *) exit 1 ;;
esac
""".replace("COMMIT", COMMIT)


# sudo: recorded apart from the AWS calls; FAKE_DIR/sudo_refused: the password is not given.
FAKE_SUDO = r"""#!/usr/bin/env bash
printf 'sudo %s\n' "$*" >>"$FAKE_DIR/sudo.log"
[ ! -e "$FAKE_DIR/sudo_refused" ]
"""


def signal_until_ended(proc: subprocess.Popen, sig: int) -> None:
    """bash now and then loses a Ctrl-C that lands as a command it ran ends (seen in CI,
    2026-12-24; 9 of 300 in a bare loop): pressed again, as a person would."""
    for _ in range(6):
        proc.send_signal(sig)
        with suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=5)
            return
    raise AssertionError(f"still running after signal {sig}")


@pytest.fixture
def fake(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (
        ("aws", FAKE_AWS),
        ("send-inputs.sh", FAKE_SCRIPT),
        ("import-result.sh", FAKE_SCRIPT),
        ("sudo", FAKE_SUDO),
        ("git", FAKE_GIT),
    ):
        path = bin_dir / name
        path.write_text(body)
        path.chmod(0o755)
    state = tmp_path / "fake"
    state.mkdir()
    (state / "manifest").write_text(f"run=cloud-20261012\ncommit={COMMIT}\n")
    # The check before sending, the check before starting, then starting
    (state / "states").write_text("stopped\nstopped\npending\nrunning\n")
    (state / "result_after").write_text("3")  # the check before the run, then two polls
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "FAKE_DIR": str(state),
        "CLOUD_AWS": str(bin_dir / "aws"),
        "CLOUD_SEND": str(bin_dir / "send-inputs.sh"),
        "CLOUD_IMPORT": str(bin_dir / "import-result.sh"),
        "CLOUD_SUDO": str(bin_dir / "sudo"),
        "CLOUD_GIT": str(bin_dir / "git"),
        "CLOUD_LAUNCH_BACKOFF_S": "0",
        "CLOUD_LAUNCH_CONFIRM_S": "0",
        "CLOUD_INSTANCE_ID": INSTANCE,
        "CLOUD_LAUNCH_POLL_S": "0",
        "CLOUD_LAUNCH_START_POLL_S": "0",
        "CLOUD_LAUNCH_START_WAIT_S": "5",
        "CLOUD_LAUNCH_RESUME_WAIT_S": "0",
        # Baked into the box's script: where the run marker goes on the "box".
        "CLOUD_LAUNCH_MARKER": str(tmp_path / "box-state" / "current"),
        # Baked in too: where the idle stop is installed on the "box".
        "CLOUD_LAUNCH_IDLE_ROOT": str(tmp_path / "box-root"),
    }
    for key in (
        "CLOUD_BUCKET",
        "CLOUD_PREFIX",
        "CLOUD_PROFILE",
        "CLOUD_BOX_REGION",
        "CLOUD_BUCKET_REGION",
        "CLOUD_LAUNCH_TIMEOUT_S",
        "CLOUD_BOX",
        "CLOUD_ONDEMAND_INSTANCE_ID",
    ):
        env.pop(key, None)

    class Fake:
        root = tmp_path
        dir = state
        bin = bin_dir
        environ = env

        def run(self, *args: str, **more: str):
            return subprocess.run(
                ["bash", str(LAUNCH), *args],
                env={**env, **more},
                cwd=tmp_path,
                capture_output=True,
                text=True,
                timeout=60,
            )

        def calls(self) -> list[str]:
            log = state / "calls.log"
            return log.read_text().splitlines() if log.exists() else []

        def called(self, text: str) -> list[str]:
            return [line for line in self.calls() if text in line]

        def box_scripts(self) -> tuple[str, str]:
            params = json.loads((state / "params").read_text())
            (command,) = params["commands"]
            b64 = re.fullmatch(
                r"echo ([A-Za-z0-9+/=]+) \| base64 -d >/tmp/rm-root.sh && bash /tmp/rm-root.sh",
                command,
            ).group(1)
            root = base64.b64decode(b64).decode()
            inner = re.search(r"^ubuntu_b64=([A-Za-z0-9+/=]+) ", root, re.M).group(1)
            return root, base64.b64decode(inner).decode()

    return Fake()


def position(calls: list[str], text: str) -> int:
    return next(i for i, line in enumerate(calls) if text in line)


def test_a_run_sends_starts_rebuilds_waits_stops_and_installs_without_swapping(fake) -> None:
    done = fake.run(URL)

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    order = [
        "ec2 describe-instances",
        "s3 ls " + URL + "/out/SHA256SUMS",
        "send-inputs.sh region=us-west-2 " + URL,
        "s3 cp " + URL + "/in/MANIFEST.txt -",
        "ec2 start-instances --instance-ids " + INSTANCE,
        "ssm describe-instance-information",
        "ssm send-command",
        "ec2 stop-instances --instance-ids " + INSTANCE,
        "import-result.sh region=us-west-2 " + URL,
    ]
    positions = [position(calls, step) for step in order]
    assert positions == sorted(positions), "\n".join(calls)
    assert not fake.called("--swap"), "staging only unless --swap"
    for line in calls:
        if line.startswith(("aws ec2", "aws ssm")) or " ec2 " in line or " ssm " in line:
            assert "--region us-east-1" in line, line
        if " s3 " in line:
            assert "--region us-west-2" in line, line
    assert len(fake.called("stop-instances")) == 1
    assert "terminate" not in "\n".join(calls)
    params = json.loads((fake.dir / "params").read_text())
    assert params["executionTimeout"] == [str(31 * 3600)]
    assert len((fake.dir / "params").read_text()) < 16_000, "the command stays small"
    assert "scripts/cloud/import-result.sh --swap " + URL in done.stdout


def test_fresh_is_passed_on_with_refire_and_refused_without_it(fake) -> None:
    assert fake.run(URL, "--refire", "--fresh").returncode == 0
    _root, ubuntu = fake.box_scripts()
    assert "box_args=(--refire --fresh )" in ubuntu

    refused = fake.run(URL, "--fresh")
    assert refused.returncode == 2 and "--fresh goes with --refire" in refused.stderr


def test_the_extras_are_off_unless_asked_for_and_passed_on_when_they_are(fake) -> None:
    """--contours and --photon go to box-rebuild.sh; without them nothing extra is built
    (and nothing is downloaded from GraphHopper: --photon is the owner's yes to that)."""
    assert fake.run(URL).returncode == 0
    _root, ubuntu = fake.box_scripts()
    assert "box_args=()" in ubuntu or "box_args=( )" in ubuntu, ubuntu
    assert "--contours" not in ubuntu and "--photon" not in ubuntu and "--census" not in ubuntu


def test_contours_and_photon_are_passed_to_the_box(fake) -> None:
    assert fake.run(URL, "--contours", "--photon", "--basemap", "--census").returncode == 0
    _root, ubuntu = fake.box_scripts()
    assert "box_args=(--contours --photon --basemap --census )" in ubuntu


def test_notes_go_to_the_box_with_the_boxs_federation_ids(fake) -> None:
    ids = {
        "CLOUD_NOTES_RULE_ID": "fdrl_box",
        "CLOUD_NOTES_ORG_ID": "00000000-0000-0000-0000-000000000001",
        "CLOUD_NOTES_WORKSPACE_ID": "wrkspc_1",
    }
    assert fake.run(URL, "--notes", **ids).returncode == 0
    _root, ubuntu = fake.box_scripts()
    assert (
        "box_args=(--notes --notes-rule fdrl_box --notes-org "
        "00000000-0000-0000-0000-000000000001 --notes-workspace wrkspc_1 )" in ubuntu
    ), ubuntu


NOTES_IDS = {"CLOUD_NOTES_RULE_ID": "fdrl_box", "CLOUD_NOTES_ORG_ID": "org-1"}


def test_with_notes_the_box_is_stopped_only_once_its_notes_are_done(fake) -> None:
    (fake.dir / "notes_after").write_text("3")

    done = fake.run(URL, "--notes", **NOTES_IDS)

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    looks = [i for i, line in enumerate(calls) if "/notes/notes.done" in line]
    assert len(looks) == 4, "three looks before it is there"
    assert looks[0] > position(calls, f"s3 ls {URL}/out/SHA256SUMS")
    assert looks[-1] < position(calls, "ec2 stop-instances") < position(calls, "import-result.sh")
    assert "the notes step has ended on the box" in done.stdout


def test_without_notes_nothing_waits_for_them(fake) -> None:
    assert fake.run(URL).returncode == 0
    assert not fake.called("/notes/")


def test_a_box_that_powers_off_before_notes_done_ends_the_notes_wait(fake) -> None:
    (fake.dir / "notes_after").write_text("99")
    # The checks, the start, the main wait's two looks, then off by itself.
    (fake.dir / "states").write_text(
        "stopped\nstopped\npending\nrunning\nrunning\nrunning\nstopped\n"
    )

    done = fake.run(URL, "--notes", **NOTES_IDS)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: the box is stopped with no notes.done" in done.stdout
    assert fake.called("import-result.sh")


def test_notes_that_take_too_long_are_a_warning_and_the_box_is_stopped(fake) -> None:
    (fake.dir / "notes_after").write_text("99")

    done = fake.run(URL, "--notes", CLOUD_LAUNCH_NOTES_WAIT_S="0", **NOTES_IDS)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: no notes.done after 0 minutes; stopping the box anyway" in done.stdout
    assert len(fake.called("stop-instances")) == 1 and fake.called("import-result.sh")


def test_with_beta_the_box_is_stopped_only_once_its_bundle_is_up(fake) -> None:
    """The box sends home's result first, then the beta's bundle (tens of GB)."""
    (fake.dir / "beta_after").write_text("3")

    done = fake.run(URL, "--beta")

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    looks = [i for i, line in enumerate(calls) if f"s3 ls {URL}/beta/MANIFEST.txt" in line]
    assert len(looks) == 4, "three looks before it is there"
    assert looks[-1] < position(calls, "ec2 stop-instances") < position(calls, "import-result.sh")
    assert f"on the beta server: scripts/cloud/import-result.sh --beta {URL}" in done.stdout


def test_an_attached_run_waits_for_the_betas_bundle_too(fake) -> None:
    (fake.dir / "states").write_text("running\n")
    (fake.dir / "beta_after").write_text("2")

    done = fake.run("--beta", "--attach", URL)

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    looks = [i for i, line in enumerate(calls) if "/beta/MANIFEST.txt" in line]
    assert len(looks) == 3 and looks[-1] < position(calls, "ec2 stop-instances")


def test_without_beta_nothing_waits_for_a_bundle(fake) -> None:
    assert fake.run(URL).returncode == 0
    assert not fake.called("/beta/")


@pytest.mark.parametrize("why", ["off", "ended", "time"])
def test_a_bundle_that_does_not_arrive_is_said_and_home_is_still_installed(fake, why) -> None:
    (fake.dir / "beta_after").write_text("99")
    more = {}
    if why == "off":
        (fake.dir / "states").write_text(
            "stopped\nstopped\npending\nrunning\nrunning\nrunning\nstopped\n"
        )
    elif why == "ended":
        (fake.dir / "invocation").write_text("InProgress\nInProgress\nSuccess\n")
    else:
        more["CLOUD_LAUNCH_NOTES_WAIT_S"] = "0"

    done = fake.run(URL, "--beta", **more)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: the beta's bundle did not arrive" in done.stdout
    assert "launch: and on the beta server" not in done.stdout, "there is nothing to import there"
    assert fake.called("import-result.sh")


def test_this_months_spend_seen_at_home_goes_to_the_box(fake) -> None:
    month = time.strftime("%Y-%m", time.gmtime())
    runs = fake.root / "cloud-runs"
    for run, line in (
        ("cloud-a", f"$0.50 this run, $4.25 spent in {month} (cap $20.00)"),
        ("cloud-b", f"$1.00 this run, $6.75 spent in {month} (cap $20.00)"),
        ("cloud-c", "$2.00 this run, $19.00 spent in 2001-01 (cap $20.00)"),
    ):
        (runs / run / "out" / "notes").mkdir(parents=True)
        (runs / run / "out" / "notes" / "notes-cost.txt").write_text(
            f"2026-12-01T00:00:00Z {line}\n"
        )

    assert fake.run(URL, "--notes", **NOTES_IDS).returncode == 0
    _root, ubuntu = fake.box_scripts()
    assert "--notes-spent-usd 6.75 )" in ubuntu, ubuntu


def test_no_spend_seen_at_home_passes_none(fake) -> None:
    assert fake.run(URL, "--notes", **NOTES_IDS).returncode == 0
    _root, ubuntu = fake.box_scripts()
    assert "--notes-spent-usd" not in ubuntu


def test_notes_without_the_rule_and_organization_ids_stop_before_anything_is_sent(fake) -> None:
    done = fake.run(URL, "--notes", CLOUD_NOTES_RULE_ID="fdrl_box")
    assert done.returncode == 2 and "--notes needs CLOUD_NOTES_RULE_ID and CLOUD_NOTES_ORG_ID" in (
        done.stderr
    )
    assert fake.calls() == [], "nothing asked of AWS, nothing sent"
    done = fake.run(URL, "--notes", CLOUD_NOTES_RULE_ID="fdrl box", CLOUD_NOTES_ORG_ID="o")
    assert done.returncode == 2 and "CLOUD_NOTES_RULE_ID is not an id" in done.stderr


def test_the_box_script_sets_up_once_checks_out_the_commit_and_runs_box_rebuild(fake) -> None:
    assert fake.run(URL, "--beta", "--refire").returncode == 0
    root, ubuntu = fake.box_scripts()

    assert "snap install aws-cli --classic" in root
    assert "sudo -iu ubuntu bash" in root
    assert f"commit={COMMIT}" in ubuntu and f"run_url={URL}" in ubuntu
    assert 'git clone --quiet "$repo_url" RouteMaker' in ubuntu
    assert "box_args=(--refire --beta-bundle )" in ubuntu
    assert "bucket_region=us-west-2" in ubuntu
    for script in (root, ubuntu):
        assert subprocess.run(["bash", "-n"], input=script, text=True).returncode == 0


def test_the_box_script_runs_with_its_one_time_setup(fake) -> None:
    """Run the two scripts as the box would, with stand-ins for snap, sudo and git."""
    assert fake.run(URL).returncode == 0
    root, _ = fake.box_scripts()
    box_bin = fake.root / "box-bin"
    box_bin.mkdir()
    log = fake.dir / "box.log"
    stubs = {
        # The install puts an `aws` beside it, whose `s3 ls` finds a result when $RESULT is set.
        "snap": (
            'echo "snap $*" >>"$LOG"\n'
            'printf \'#!/usr/bin/env bash\\necho "aws $*" >>"$LOG"\\n[ -n "$RESULT" ]\\n\' '
            '>"$(dirname "$0")/aws"; chmod +x "$(dirname "$0")/aws"'
        ),
        "shutdown": 'echo "shutdown $*" >>"$LOG"',
        "systemctl": 'echo "systemctl $*" >>"$LOG.systemctl"',
        # sudo -iu ubuntu CMD...: the command, as "ubuntu", in its home
        "sudo": 'echo "sudo $*" >>"$LOG"; shift 2; cd "$HOME"; exec "$@"',
        "git": (
            'echo "git $*" >>"$LOG"\n'
            'if [ "$1" = clone ]; then mkdir -p "$4/.git" "$4/scripts/cloud"; '
            'printf \'#!/bin/sh\\necho "box-rebuild $*" >>"$LOG"\\necho rebuilt\\n\' '
            '>"$4/scripts/cloud/box-rebuild.sh"; chmod +x "$4/scripts/cloud/box-rebuild.sh"; fi'
        ),
    }
    for name, body in stubs.items():
        (box_bin / name).write_text("#!/usr/bin/env bash\n" + body + "\n")
        (box_bin / name).chmod(0o755)
    # Only the stand-ins and the basic tools: no aws, so the one-time install runs.
    tools = fake.root / "tools"
    tools.mkdir()
    (fake.root / "ubuntu").mkdir()
    for tool in "bash base64 mktemp chmod tail cat mkdir dirname cut rm mv gzip".split():
        found = shutil.which(tool, path="/usr/bin:/bin") or shutil.which(tool)
        if found:
            (tools / tool).symlink_to(found)
    box_env = {"PATH": f"{box_bin}:{tools}", "HOME": str(fake.root / "ubuntu"), "LOG": str(log)}

    def on_the_box(**more: str):
        return subprocess.run(
            ["bash"],
            input=root,
            env={**box_env, **more},
            capture_output=True,
            text=True,
            timeout=30,
        )

    done = on_the_box(RESULT="")
    assert done.returncode == 0, done.stdout + done.stderr
    steps = log.read_text().splitlines()
    assert steps[0] == f"shutdown -P +{31 * 60} RouteMaker launch: the command's time is up"
    assert steps[1] == "snap install aws-cli --classic"
    assert steps[2].startswith("sudo -iu ubuntu bash /tmp/routemaker-launch.")
    assert steps[3] == f"aws s3 ls {URL}/out/SHA256SUMS"
    assert any(s.startswith("git clone --quiet https://github.com/") for s in steps)
    assert f"git checkout --quiet --detach {COMMIT}" in steps
    assert steps[-1] == f"box-rebuild {URL}"
    assert "box-rebuild.sh exited 0" in done.stdout and "rebuilt" in done.stdout
    # The idle stop, put in place first, watching the runs' folder for inputs arriving.
    assert "could not install the idle stop" not in done.stdout
    box_root = fake.root / "box-root"
    assert (box_root / "usr/local/sbin/routemaker-idle-stop").read_text() == (
        LAUNCH.parent / "box-idle-stop.sh"
    ).read_text()
    assert (box_root / "etc/routemaker/idle-stop.watch").read_text() == (
        "WATCH=s3://bucket/rebuild-checkpoints/transfer\nREGION=us-west-2\n"
    )
    assert "enable --now routemaker-idle-stop.timer" in Path(f"{log}.systemctl").read_text()
    # needrestart lists, never restarts: an unattended upgrade restarted the run's jobs.
    assert "could not keep needrestart" not in done.stdout
    assert (
        "$nrconf{restart} = 'l';\n"
        in (box_root / "etc/needrestart/conf.d/50-routemaker.conf").read_text()
    )
    marker = fake.root / "box-state" / "current"
    launched, named = marker.read_text().split()
    assert named == URL and launched.isdigit()

    # SSM running the command again after a restart: the result is there, so nothing runs.
    log.write_text("")
    again = on_the_box(RESULT="1")
    assert again.returncode == 0, again.stdout + again.stderr
    assert "already has its result" in again.stdout
    steps = log.read_text().splitlines()
    assert "snap install aws-cli --classic" not in steps, "installed the first time"
    assert not [s for s in steps if s.startswith(("git ", "box-rebuild"))]

    # A newer launch (another run) owns the box: this older command, run again, does
    # nothing, and leaves the newer launch's marker as it is.
    other = "s3://bucket/rebuild-checkpoints/transfer/cloud-20261019"
    marker.write_text(f"{int(launched) + 3600} {other}\n")
    log.write_text("")
    older = on_the_box(RESULT="")
    assert older.returncode == 0, older.stdout + older.stderr
    assert "a newer launch" in older.stdout
    assert log.read_text() == "", "not even the power-off is scheduled"
    assert marker.read_text() == f"{int(launched) + 3600} {other}\n"

    # The ubuntu half checks the marker too: one naming another run means nothing to do.
    _, ubuntu = fake.box_scripts()
    marker.write_text(f"{launched} {other}\n")
    log.write_text("")
    for name in ("aws",):
        (box_bin / name).write_text('#!/usr/bin/env bash\necho "aws $*" >>"$LOG"\nexit 1\n')
    half = subprocess.run(
        ["bash"], input=ubuntu, env={**box_env}, capture_output=True, text=True, timeout=30
    )
    assert half.returncode == 0, half.stdout + half.stderr
    assert f"the box is on {other}, not {URL}" in half.stdout
    assert log.read_text() == "", "no clone, no box-rebuild.sh, no power-off at its end"


def test_swap_installs_then_swaps(fake) -> None:
    assert fake.run(URL, "--swap", "--profile", "home").returncode == 0
    imports = fake.called("import-result.sh")
    assert imports == [
        f"import-result.sh region=us-west-2 --profile home {URL}",
        f"import-result.sh region=us-west-2 --profile home --swap {URL}",
    ]
    assert all("--profile home" in line for line in fake.called("aws "))


def test_the_run_url_is_made_from_bucket_prefix_and_run(fake) -> None:
    done = fake.run(
        "--bucket",
        "my-bucket",
        "--prefix",
        "/x/y/",
        "--run",
        "cloud-test",
        CLOUD_BOX_REGION="eu-west-1",
        CLOUD_BUCKET_REGION="eu-central-1",
    )
    assert done.returncode == 0, done.stderr
    assert fake.called("send-inputs.sh region=eu-central-1 s3://my-bucket/x/y/cloud-test")
    assert all("--region eu-west-1" in line for line in fake.called(" ec2 "))


def test_a_failed_command_says_so_shows_the_box_and_stops_it(fake) -> None:
    (fake.dir / "invocation").write_text("InProgress\nFailed\n")
    (fake.dir / "result_after").write_text("99")

    done = fake.run(URL)

    assert done.returncode == 1
    assert "ended Failed" in done.stderr
    assert "box | box-rebuild: rebuild job 7 ended failed" in done.stderr
    assert "--no-send" in done.stderr
    assert len(fake.called("stop-instances")) == 1
    assert not fake.called("import-result.sh")
    assert "no log reached" in done.stderr


def test_a_failed_rebuild_names_its_uploaded_log_and_shows_its_end(fake) -> None:
    """The log is in RUN_URL/failed/, read from home without starting the box again."""
    (fake.dir / "states").write_text("stopped\nstopped\nrunning\nrunning\nstopped\n")
    (fake.dir / "result_after").write_text("99")
    (fake.dir / "failed_log").write_text("step one\nTraceback: valhalla_build_tiles died\n")

    done = fake.run(URL, "--keep-resuming", "0")

    assert done.returncode == 1
    assert f"{URL}/failed/rebuild-20261016T100000Z.log.gz" in done.stderr
    assert "log | Traceback: valhalla_build_tiles died" in done.stderr
    assert len(fake.called("stop-instances")) == 1


def test_a_box_that_stops_with_no_result_ends_the_wait_and_is_stopped_once_more(fake) -> None:
    """A spot reclaim stops the box too; a stop of ours keeps the request from restarting it."""
    (fake.dir / "states").write_text("stopped\nstopped\nrunning\nrunning\nstopped\n")
    (fake.dir / "result_after").write_text("99")

    done = fake.run(URL, "--keep-resuming", "0")

    assert done.returncode == 1
    assert "stopped with no result" in done.stderr
    assert f"scripts/cloud/launch.sh --no-send {URL}" in done.stderr
    assert f"scripts/cloud/launch.sh --no-send --refire {URL}" in done.stderr
    assert len(fake.called("stop-instances")) == 1
    assert not fake.called("import-result.sh")


def test_keep_resuming_carries_a_reclaimed_run_on_by_itself(fake) -> None:
    """A spot reclaim (box stopped, no result, no failure log) is carried on, never refired."""
    # Run 1: checks, start, up, then the box stops (a reclaim). Run 2: stopped, start, up.
    (fake.dir / "states").write_text(
        "stopped\nstopped\nrunning\nrunning\nstopped\nstopped\nstopped\nstopped\nrunning\nrunning\n"
    )
    (fake.dir / "result_after").write_text("5")

    done = fake.run(URL, "--keep-resuming", "3", "--beta", CLOUD_LAUNCH_RESUME_WAIT_S="0")

    assert done.returncode == 0, done.stderr
    assert "--keep-resuming: carrying the run on" in done.stdout
    assert "2 more tries after that" in done.stdout
    assert len(fake.called("send-inputs.sh")) == 1, "the inputs are sent once"
    assert len(fake.called("start-instances")) == 2
    root, ubuntu = fake.box_scripts()
    assert "--beta-bundle" in ubuntu, "--beta is kept"
    assert "--refire" not in ubuntu, "the interrupted job resumes; a refire would be refused"
    assert len(fake.called("import-result.sh")) == 1


def test_a_box_aws_did_not_start_is_still_refired_on_the_next_try(fake) -> None:
    """--refire --fresh holds until the box has been given the run; a reclaim after that
    resumes the job it fired."""
    (fake.dir / "start_fails_once").touch()
    (fake.dir / "states").write_text(
        "stopped\nstopped\nstopped\nstopped\nrunning\nrunning\n"
        "stopped\nstopped\nstopped\nrunning\nrunning\n"
    )
    (fake.dir / "result_after").write_text("99")

    done = fake.run(URL, "--refire", "--fresh", "--keep-resuming", "1")

    assert done.returncode == 1
    assert len(fake.called("start-instances")) == 2
    assert "box_args=(--refire --fresh )" in fake.box_scripts()[1]
    assert f"scripts/cloud/launch.sh --no-send {URL}" in done.stderr, "sent: it is not refired"


def test_try_again_after_no_start_keeps_the_refire(fake) -> None:
    (fake.dir / "start_fails").touch()

    done = fake.run(URL, "--refire", "--fresh", "--keep-resuming", "0")

    assert done.returncode == 1
    assert (
        f"Try again later: scripts/cloud/launch.sh --no-send --refire --fresh {URL}" in done.stderr
    )


def test_a_spot_run_resumes_itself_after_a_reclaim_without_being_told(fake) -> None:
    """The owner's rule: a reclaimed spot box resumes itself; --keep-resuming 0 opts out."""
    (fake.dir / "states").write_text(
        "stopped\nstopped\nrunning\nrunning\nstopped\nstopped\nstopped\nstopped\nrunning\nrunning\n"
    )
    (fake.dir / "result_after").write_text("5")

    done = fake.run(URL)

    assert done.returncode == 0, done.stderr
    assert "--keep-resuming: carrying the run on" in done.stdout
    assert "19 more tries after that" in done.stdout
    assert len(fake.called("start-instances")) == 2
    assert len(fake.called("import-result.sh")) == 1


def test_keep_resuming_leaves_a_failed_rebuild_for_a_person(fake) -> None:
    (fake.dir / "states").write_text("stopped\nstopped\nrunning\nrunning\nstopped\n")
    (fake.dir / "result_after").write_text("99")
    (fake.dir / "failed_log").write_text("Traceback: valhalla_build_tiles died\n")
    # A minute ahead: the log is written after the launch began (written "now", it could fall
    # in the second before and read as an older run's).
    ahead = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() + 60))
    (fake.dir / "failed_when").write_text(ahead + "\n")

    done = fake.run(URL, "--keep-resuming", "3", CLOUD_LAUNCH_RESUME_WAIT_S="0")

    assert done.returncode == 1
    assert "a failed rebuild, not a reclaim; not carrying on" in done.stdout
    assert len(fake.called("start-instances")) == 1


@pytest.mark.parametrize(
    ("box", "claimed", "starts"),
    [
        ("i-0bbbbbbbbbbbbbbbb", 99999999999, 1),
        ("i-0bbbbbbbbbbbbbbbb", 1, 2),
        (None, 99999999999, 2),
    ],
    ids=["another-box-has-it", "an-older-claim", "its-own"],
)
def test_keep_resuming_leaves_a_run_that_moved_to_another_box(fake, box, claimed, starts) -> None:
    (fake.dir / "states").write_text(
        "stopped\nstopped\nrunning\nrunning\nstopped\nstopped\nstopped\nstopped\nrunning\nrunning\n"
    )
    (fake.dir / "result_after").write_text("5" if starts == 2 else "99")
    (fake.dir / "owner").write_text(f"box={box or INSTANCE}\nclaimed={claimed}\n")

    done = fake.run(URL, "--keep-resuming", "3", CLOUD_LAUNCH_RESUME_WAIT_S="0")

    assert len(fake.called("start-instances")) == starts, done.stdout + done.stderr
    assert (done.returncode == 0) is (starts == 2)
    assert ("the run is on another box now" in done.stdout) is (starts == 1)


def test_the_box_is_told_when_the_run_was_asked_for(fake) -> None:
    before = int(time.time())
    assert fake.run(URL).returncode == 0
    ubuntu = fake.box_scripts()[1]
    claim = int(re.search(r" claim=(\d+)", ubuntu).group(1))
    assert before <= claim <= time.time()
    assert "CLOUD_LAUNCHED=$claim scripts/cloud/box-rebuild.sh" in ubuntu


def test_keep_resuming_carries_on_where_the_command_fails_as_the_box_stops(fake) -> None:
    """A reclaim often shows first as the command failing (exit 143); an old log is not ours."""
    (fake.dir / "states").write_text(
        "stopped\nstopped\nrunning\nrunning\nstopping\nstopped\nstopped\nrunning\nrunning\n"
    )
    (fake.dir / "invocation").write_text("InProgress\nFailed\nInProgress\n")
    (fake.dir / "result_after").write_text("6")
    (fake.dir / "failed_log").write_text("a failure someone read last week\n")

    done = fake.run(URL, "--keep-resuming", "1", CLOUD_LAUNCH_RESUME_WAIT_S="0")

    assert done.returncode == 0, done.stderr
    assert "the rebuild command ended Failed and the box is stopping" in done.stdout
    assert len(fake.called("start-instances")) == 2
    assert len(fake.called("import-result.sh")) == 1


def test_keep_resuming_takes_the_box_aws_restarted_and_stops_it_at_the_end(fake) -> None:
    """The persistent spot request may start the box again during the wait."""
    (fake.dir / "states").write_text(
        "stopped\nstopped\nrunning\nrunning\nstopped\nrunning\nrunning\nrunning\n"
    )
    (fake.dir / "result_after").write_text("5")

    done = fake.run(URL, "--keep-resuming", "1", CLOUD_LAUNCH_RESUME_WAIT_S="0")

    assert done.returncode == 0, done.stderr
    assert "AWS restarted it after the reclaim" in done.stdout
    assert len(fake.called("start-instances")) == 1, "the restarted box is not started again"
    # once after the reclaim, once after the result
    assert len(fake.called("stop-instances")) == 2


def test_keep_resuming_gives_up_after_its_tries(fake) -> None:
    (fake.dir / "states").write_text("stopped\n")
    (fake.dir / "start_fails").touch()

    done = fake.run(URL, "--keep-resuming", "2", CLOUD_LAUNCH_RESUME_WAIT_S="0")

    assert done.returncode == 1
    assert "AWS did not start" in done.stderr
    assert len(fake.called("start-instances")) == 3, "the first try and two more"
    assert len(fake.called("send-inputs.sh")) == 1


def test_keep_resuming_is_refused_on_the_on_demand_box(fake) -> None:
    done = fake.run(
        URL,
        "--box",
        "on-demand",
        "--on-demand-instance-id",
        "i-0fedcba9876543210",
        "--keep-resuming",
        "2",
    )

    assert done.returncode == 2
    assert "is for the spot box" in done.stderr
    assert not fake.calls()


@pytest.mark.parametrize(
    ("args", "file"),
    [(("--beta",), "beta/MANIFEST.txt"), (("--notes",), "notes/notes.done")],
)
def test_a_sign_in_that_runs_out_after_the_result_is_reported(fake, args, file) -> None:
    (fake.dir / "signed_out_at").write_text(file)

    done = fake.run(URL, *args, **NOTES_IDS)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "AWS calls are failing" in done.stdout
    assert "aws login --remote" in done.stdout
    assert fake.called("import-result.sh")


def test_a_sign_in_that_runs_out_while_waiting_is_reported_and_waited_through(fake) -> None:
    (fake.dir / "invocation").write_text("FAIL\nFAIL\nFAIL\nInProgress\n")
    (fake.dir / "result_after").write_text("6")

    done = fake.run(URL)

    assert done.returncode == 0, done.stderr
    assert done.stdout.count("AWS calls are failing") == 1
    assert "aws login --remote" in done.stdout
    assert fake.called("import-result.sh")


def test_a_run_that_already_has_a_result_is_refused_before_anything(fake) -> None:
    (fake.dir / "result_after").write_text("0")

    done = fake.run(URL)

    assert done.returncode == 2 and "already has a result" in done.stderr
    assert not fake.called("send-inputs.sh") and not fake.called("start-instances")


def test_a_running_box_is_refused_and_left_alone(fake) -> None:
    (fake.dir / "states").write_text("running\n")

    done = fake.run(URL)

    assert done.returncode == 2 and "--use-running" in done.stderr
    assert not fake.called("send-inputs.sh"), "refused before the sudo prompt and the upload"
    assert not fake.called("send-command") and not fake.called("stop-instances")


def test_use_running_uses_the_box_and_leaves_it_running(fake) -> None:
    (fake.dir / "states").write_text("running\n")

    done = fake.run(URL, "--use-running")

    assert done.returncode == 0, done.stderr
    assert fake.called("send-command")
    assert not fake.called("start-instances") and not fake.called("stop-instances")


def test_a_failed_send_starts_nothing(fake) -> None:
    (fake.dir / "send-inputs.sh.fails").touch()

    done = fake.run(URL)

    assert done.returncode == 1 and "send-inputs.sh failed" in done.stderr
    assert not fake.called("start-instances")


def test_no_send_carries_on_the_inputs_already_sent(fake) -> None:
    done = fake.run(URL, "--no-send", "--allow-dirty")

    assert done.returncode == 0, done.stderr
    assert not fake.called("send-inputs.sh")
    assert fake.called("send-command")


def test_no_send_takes_areas_only_when_they_are_the_sent_runs(fake) -> None:
    (fake.dir / "manifest").write_text(
        f"run=cloud-20261012\ncommit={COMMIT}\nareas=dc-baltimore,virginia-rest\n"
    )

    other = fake.run(URL, "--no-send", "--areas", "dc-baltimore,west-virginia")

    assert other.returncode == 2
    assert "were sent for dc-baltimore,virginia-rest" in other.stderr
    assert not fake.called("start-instances")


def test_no_send_with_the_sent_runs_areas_carries_on(fake) -> None:
    (fake.dir / "manifest").write_text(
        f"run=cloud-20261012\ncommit={COMMIT}\nareas=dc-baltimore,virginia-rest\n"
    )

    done = fake.run(URL, "--no-send", "--areas", "dc-baltimore,virginia-rest")

    assert done.returncode == 0, done.stderr


def test_attach_refuses_areas(fake) -> None:
    done = fake.run("--attach", URL, "--areas", "dc-baltimore,virginia-rest")

    assert done.returncode == 2 and "--areas goes with a send" in done.stderr


def test_no_manifest_is_refused_before_the_box_starts(fake) -> None:
    (fake.dir / "manifest").unlink()

    done = fake.run(URL, "--no-send")

    assert done.returncode == 2 and "MANIFEST.txt" in done.stderr
    assert not fake.called("start-instances")


def test_a_start_aws_refuses_is_reported(fake) -> None:
    (fake.dir / "start_fails").touch()

    done = fake.run(URL, "--keep-resuming", "0")

    assert done.returncode == 1 and "did not start" in done.stderr
    assert not fake.called("send-command")


def test_waiting_too_long_gives_up_and_stops_the_box(fake) -> None:
    (fake.dir / "result_after").write_text("99")

    done = fake.run(URL, CLOUD_LAUNCH_TIMEOUT_S="0")

    assert done.returncode == 1 and "no result after" in done.stderr
    assert len(fake.called("stop-instances")) == 1


def test_a_failed_import_is_reported_after_the_box_is_stopped(fake) -> None:
    (fake.dir / "import-result.sh.fails").touch()

    done = fake.run(URL, "--swap")

    assert done.returncode == 1 and "import-result.sh failed" in done.stderr
    calls = fake.calls()
    assert position(calls, "stop-instances") < position(calls, "import-result.sh")
    assert len(fake.called("import-result.sh")) == 1, "no swap after a failed install"


def test_installed_as_staging_is_said_only_when_the_install_ran(fake) -> None:
    done = fake.run(URL)
    assert done.returncode == 0, done.stderr
    assert "done: installed as staging" in done.stdout


def test_an_import_step_that_installed_nothing_is_not_called_installed(fake) -> None:
    # cloud-20261016b: the import step switched off, and still "done: installed as staging".
    (fake.dir / "import-silent").touch()
    done = fake.run(URL)
    assert done.returncode == 0, done.stderr
    assert "done: installed as staging" not in done.stdout
    assert "did not install the result here" in done.stdout


def test_the_resume_hint_names_the_run_even_with_the_default_name(fake) -> None:
    (fake.dir / "invocation").write_text("Failed\n")
    (fake.dir / "result_after").write_text("99")

    done = fake.run("--bucket", "my-bucket", "--profile", "home", "--beta")

    assert done.returncode == 1
    url = re.search(r"run (cloud-\d{8}) at (s3://\S+);", done.stdout).group(2)
    assert url.startswith("s3://my-bucket/rebuild-checkpoints/transfer/cloud-")
    assert f"scripts/cloud/launch.sh --no-send --profile home --beta {url}" in done.stderr
    assert f"--refire {url}" in done.stderr


def test_the_resume_hint_keeps_the_options_given(fake) -> None:
    (fake.dir / "invocation").write_text("Failed\n")
    (fake.dir / "result_after").write_text("99")
    live = fake.root / "my live"

    done = fake.run(
        "--instance-id", "i-0fedcba9876543210", "--box-region", "eu-west-1",
        "--bucket-region", "eu-central-1", "--bucket", "my-bucket", "--prefix", "p",
        "--run", "cloud-test", "--live-dir", str(live), "--repo-url",
        "https://example.org/fork.git", "--timeout-hours", "12", "--swap", "--refire",
    )  # fmt: skip

    assert done.returncode == 1
    hint = (
        "scripts/cloud/launch.sh --no-send --instance-id i-0fedcba9876543210"
        " --box-region eu-west-1 --bucket-region eu-central-1"
        f" --live-dir '{live}' --repo-url https://example.org/fork.git"
        " --timeout-hours 12 --swap s3://my-bucket/p/cloud-test"
    )
    assert hint in done.stderr, done.stderr
    assert hint.replace(" s3://", " --refire s3://") in done.stderr


def test_a_reclaimed_box_it_did_not_start_is_not_stopped(fake) -> None:
    (fake.dir / "states").write_text("running\nrunning\nrunning\nstopped\n")
    (fake.dir / "result_after").write_text("99")

    done = fake.run(URL, "--keep-resuming", "0", "--use-running")

    assert done.returncode == 1 and "stopped with no result" in done.stderr
    assert not fake.called("stop-instances")


def test_success_with_no_result_is_a_failure_with_the_resume_hint(fake) -> None:
    (fake.dir / "invocation").write_text("InProgress\nSuccess\n")
    (fake.dir / "result_after").write_text("99")

    done = fake.run(URL)

    assert done.returncode == 1 and "has no SHA256SUMS" in done.stderr
    assert f"--no-send {URL}" in done.stderr
    assert len(fake.called("stop-instances")) == 1
    assert not fake.called("import-result.sh")


def test_a_box_still_stopping_at_launch_is_waited_for_then_started(fake) -> None:
    (fake.dir / "states").write_text("stopping\nstopping\nstopping\nstopped\npending\nrunning\n")

    done = fake.run(URL)

    assert done.returncode == 0, done.stderr
    assert "waiting for it to stop" in done.stdout
    calls = fake.calls()
    assert position(calls, "send-inputs.sh") < position(calls, "start-instances")
    assert len(fake.called("start-instances")) == 1


def test_a_box_that_cannot_be_described_fails_before_anything_is_sent(fake) -> None:
    (fake.dir / "states").write_text("FAIL\n")

    done = fake.run(URL)

    assert done.returncode == 2 and "cannot describe" in done.stderr
    assert "aws login --remote" in done.stderr
    assert not fake.called("send-inputs.sh") and not fake.called("start-instances")


def test_a_bucket_that_cannot_be_read_fails_before_anything_is_sent(fake) -> None:
    (fake.dir / "s3_denied").touch()

    done = fake.run(URL)

    assert done.returncode == 2 and "cannot read" in done.stderr
    assert not fake.called("send-inputs.sh") and not fake.called("start-instances")


def test_the_child_scripts_get_both_region_variables(fake) -> None:
    done = fake.run(URL, AWS_REGION="eu-west-3")

    assert done.returncode == 0, done.stderr
    assert fake.called("send-inputs.sh region=us-west-2 ")
    assert fake.called("import-result.sh region=us-west-2 ")


def test_a_stop_when_signed_out_still_tries_and_says_so(fake) -> None:
    (fake.dir / "states").write_text("stopped\nstopped\nrunning\nFAIL\n")
    (fake.dir / "result_after").write_text("99")
    (fake.dir / "stop_fails").touch()

    done = fake.run(URL, CLOUD_LAUNCH_TIMEOUT_S="0")

    assert done.returncode == 1 and "no result after" in done.stderr
    assert len(fake.called("stop-instances")) == 1, "tried even with the state unknown"
    assert "could not stop" in done.stdout and "console" in done.stdout


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM], ids=["INT", "TERM"])
def test_an_interrupted_wait_stops_the_box(fake, sig) -> None:
    """Before box-rebuild.sh is seen running on the box, a signal stops the box."""
    (fake.dir / "result_after").write_text("9999")
    (fake.dir / "attach_check").write_text("Success\tbox-rebuild-idle\n")
    proc = subprocess.Popen(
        ["bash", str(LAUNCH), URL],
        env={**fake.environ, "CLOUD_LAUNCH_POLL_S": "1"},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        for _ in range(100):
            if fake.called("get-command-invocation"):
                break
            time.sleep(0.1)
        signal_until_ended(proc, sig)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode != 0
    assert len(fake.called("stop-instances")) == 1


def test_attach_only_waits_for_the_run_on_the_box_then_stops_it_and_installs(fake) -> None:
    (fake.dir / "states").write_text("running\n")

    done = fake.run("--attach", URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert not fake.called("send-inputs.sh") and not fake.called("start-instances")
    # Only the check that box-rebuild.sh runs (review round 2, S4): no rebuild is sent.
    (check,) = fake.called("send-command")
    assert "RouteMaker attach check" in check and "box-rebuild.lock" in check
    # read from /proc/locks: taking the lock, even for a moment, could stop a starting rebuild
    assert "/proc/locks" in check and "flock" not in check
    assert "rm-root.sh" not in check
    calls = fake.calls()
    assert position(calls, "stop-instances") < position(calls, "import-result.sh")
    assert len(fake.called("stop-instances")) == 1


def test_attach_to_a_box_that_is_not_running_is_refused(fake) -> None:
    (fake.dir / "states").write_text("stopped\n")

    done = fake.run("--attach", URL)

    assert done.returncode == 2 and "nothing to attach to" in done.stderr
    assert "--no-send" in done.stderr and URL in done.stderr
    assert not fake.called("start-instances") and not fake.called("stop-instances")


def test_attach_refuses_when_box_rebuild_is_not_running(fake) -> None:
    """Review round 2, S4: a running box whose box-rebuild.sh holds no lock has nothing to wait
    for; the launcher says so and leaves the box alone."""
    (fake.dir / "states").write_text("running\n")
    (fake.dir / "attach_check").write_text("Success\tbox-rebuild-idle\n")

    done = fake.run("--attach", URL)

    assert done.returncode == 2, done.stdout + done.stderr
    assert "box-rebuild.sh is not running" in done.stderr and "--no-send" in done.stderr
    assert not fake.called("stop-instances") and not fake.called("import-result.sh")


def test_attach_refuses_when_the_box_cannot_be_asked(fake) -> None:
    (fake.dir / "states").write_text("running\n")
    (fake.dir / "attach_check").write_text("Failed\t\n")

    done = fake.run("--attach", URL)

    assert done.returncode == 2 and "could not ask the box" in done.stderr
    assert not fake.called("stop-instances")


def test_an_attached_wait_that_times_out_says_it_leaves_the_box(fake) -> None:
    (fake.dir / "states").write_text("running\n")
    (fake.dir / "result_after").write_text("9999")

    done = fake.run("--attach", URL, CLOUD_LAUNCH_TIMEOUT_S="0")

    assert done.returncode == 1, done.stdout + done.stderr
    assert "left running" in done.stderr and "stopping the box" not in done.stderr
    assert not fake.called("stop-instances")


def test_an_interrupted_attach_leaves_the_rebuild_running(fake) -> None:
    (fake.dir / "states").write_text("running\n")
    (fake.dir / "result_after").write_text("9999")
    proc = subprocess.Popen(
        ["bash", str(LAUNCH), "--attach", URL],
        env={**fake.environ, "CLOUD_LAUNCH_POLL_S": "1"},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        # Wait for the launcher's own polling (its describe-instances calls come after its INT
        # trap is set). A SIGINT sent before the trap meets bash's default, which lets a script
        # waiting on a child that exits normally carry on, so the run would wait forever.
        deadline = time.monotonic() + 60
        while len(fake.called("describe-instances")) < 2:
            assert proc.poll() is None, proc.communicate()
            assert time.monotonic() < deadline, "the launcher never started polling"
            time.sleep(0.1)
        signal_until_ended(proc, signal.SIGINT)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode != 0
    assert not fake.called("stop-instances"), "the box is still rebuilding"


def test_dry_run_prints_the_calls_and_runs_none(fake) -> None:
    done = fake.run(URL, "--dry-run", "--swap", "--beta")

    assert done.returncode == 0, done.stderr
    assert fake.calls() == [], "nothing is run"
    out = done.stdout
    for call in (
        f"aws --region us-east-1 ec2 start-instances --instance-ids {INSTANCE}",
        "ssm send-command",
        "AWS-RunShellScript",
        f"s3 ls {URL}/out/SHA256SUMS",
        f"aws --region us-east-1 ec2 stop-instances --instance-ids {INSTANCE}",
        f"import-result.sh --swap {URL}",
        "snap install aws-cli --classic",
        "box_args=(--beta-bundle )",
    ):
        assert call in out, call


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--instance-id", "box1", URL], "--instance-id must look like"),
        (["--box-region", "useast", URL], "region name"),
        ([], "--bucket"),
        (["s3://bucket/x/Cloud_Run"], "lowercase"),
        (["--timeout-hours", "48", URL], "--timeout-hours"),
    ],
)
def test_bad_options_are_refused(fake, args, message) -> None:
    done = fake.run(*args)

    assert done.returncode == 2 and message in done.stderr
    assert fake.calls() == []


def test_without_an_instance_it_is_refused(fake) -> None:
    done = fake.run(URL, CLOUD_INSTANCE_ID="")

    assert done.returncode == 2 and "--instance-id" in done.stderr


def test_the_launcher_names_no_account_instance_or_bucket() -> None:
    text = LAUNCH.read_text().replace("i-0123456789abcdef0", "i-<example>")  # AWS's own example
    assert not re.search(r"\b\d{12}\b", text), "no account id"
    assert not re.search(r"\bi-[0-9a-f]{17}\b", text), "no real instance id"


def test_the_launcher_parses_and_shellcheck_is_clean_when_available() -> None:
    assert subprocess.run(["bash", "-n", str(LAUNCH)]).returncode == 0
    if shutil.which("shellcheck"):
        done = subprocess.run(
            ["shellcheck", "--severity=warning", str(LAUNCH)], capture_output=True, text=True
        )
        assert done.returncode == 0, done.stdout


ONDEMAND = "i-0aaaaaaaaaaaaaaaa"


def test_box_on_demand_runs_on_the_on_demand_box(fake) -> None:
    done = fake.run(URL, "--box", "on-demand", CLOUD_ONDEMAND_INSTANCE_ID=ONDEMAND)

    assert done.returncode == 0, done.stdout + done.stderr
    assert f"the on-demand box {ONDEMAND}" in done.stdout
    assert fake.called("start-instances --instance-ids " + ONDEMAND)
    assert fake.called("send-command --instance-ids " + ONDEMAND)
    assert fake.called("stop-instances --instance-ids " + ONDEMAND)
    assert not any(INSTANCE in line for line in fake.calls()), "the spot box is not touched"


def test_box_on_demand_with_no_on_demand_box_is_refused_before_anything(fake) -> None:
    done = fake.run(URL, "--box", "on-demand")

    assert done.returncode == 2
    assert "no on-demand box" in done.stderr
    assert fake.calls() == []


def test_box_takes_only_spot_or_on_demand(fake) -> None:
    done = fake.run(URL, "--box", "ondemand", "--on-demand-instance-id", ONDEMAND)

    assert done.returncode == 2
    assert "--box is spot or on-demand" in done.stderr
    assert fake.calls() == []


def test_a_spot_box_that_stops_offers_the_on_demand_box(fake) -> None:
    (fake.dir / "states").write_text("stopped\nstopped\nrunning\nrunning\nstopped\n")
    (fake.dir / "result_after").write_text("99")

    done = fake.run(URL, "--keep-resuming", "0", "--on-demand-instance-id", ONDEMAND)

    assert done.returncode == 1
    assert "or a spot reclaim" in done.stderr
    assert (
        "scripts/cloud/launch.sh --no-send"
        f" --on-demand-instance-id {ONDEMAND} --box on-demand {URL}" in done.stderr
    )


def test_an_on_demand_box_that_stops_keeps_its_box_in_the_resume_hint(fake) -> None:
    (fake.dir / "states").write_text("stopped\nstopped\nrunning\nrunning\nstopped\n")
    (fake.dir / "result_after").write_text("99")

    done = fake.run(URL, "--box", "on-demand", "--on-demand-instance-id", ONDEMAND)

    assert done.returncode == 1
    assert "spot reclaim" not in done.stderr and "on the on-demand box" not in done.stderr
    assert (
        "scripts/cloud/launch.sh --no-send"
        f" --box on-demand --on-demand-instance-id {ONDEMAND} {URL}" in done.stderr
    )


def test_cloud_box_from_the_environment_picks_the_on_demand_box(fake) -> None:
    done = fake.run(URL, CLOUD_BOX="on-demand", CLOUD_ONDEMAND_INSTANCE_ID=ONDEMAND)

    assert done.returncode == 0, done.stdout + done.stderr
    assert fake.called("start-instances --instance-ids " + ONDEMAND)


@pytest.mark.parametrize("ondemand", ["i-bad", INSTANCE])
def test_a_wrong_on_demand_box_is_refused_before_anything(fake, ondemand) -> None:
    done = fake.run(URL, "--on-demand-instance-id", ondemand)

    assert done.returncode == 2
    assert fake.calls() == []


def test_a_spot_box_that_cannot_start_offers_the_on_demand_box(fake) -> None:
    (fake.dir / "start_fails").touch()

    done = fake.run(URL, "--keep-resuming", "0", "--on-demand-instance-id", ONDEMAND)

    assert done.returncode == 1
    assert "no spot room" in done.stderr
    assert "--box on-demand" in done.stderr and "stands down by itself" in done.stderr


def test_a_box_already_running_names_attach_first(fake) -> None:
    """A spot box that resumed itself carries the run on: the way back is --attach, not a stop."""
    (fake.dir / "states").write_text("running\n")

    done = fake.run(URL, "--no-send")

    assert done.returncode == 2
    assert f"follow it with: scripts/cloud/launch.sh --attach {URL}" in done.stderr
    assert done.stderr.index("--attach") < done.stderr.index("stop it")
    assert not fake.called("stop-instances")


def test_a_run_prints_numbered_checks_then_passed_and_its_log(fake) -> None:
    """The owner's format: Test N of Y lines first, sudo among them, PASSED and the log last."""
    done = fake.run(URL)

    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    tests = [line for line in lines if line.startswith("Test ")]
    assert [t.split(":")[0] for t in tests] == [f"Test {n} of 10" for n in range(1, 11)]
    assert all(t.endswith(" ... PASS") for t in tests)
    assert "stops it, never terminates it" in tests[3] and "S3 answers" in tests[4]
    assert "sudo" in tests[5]
    assert "may start and stop the box" in tests[6] and "this checkout's commit" in tests[7]
    assert "--preflight-only" in tests[8] and "fired it" in tests[9]
    # the walk-away line comes right after the last test, never before it
    assert lines[lines.index(tests[9]) + 1] == "ALL 10 TESTS PASSED. You can walk away."
    log = fake.root / "cloud-runs" / "cloud-20261012" / "logs"
    (path,) = log.iterdir()
    assert lines[-1] == f"launch: PASSED. Log: {path}"
    assert "Test 10 of 10" in path.read_text() and "launch: PASSED" in path.read_text()
    # the box's own output is in the log, not on the screen
    assert "BOX PREFLIGHT: ALL 1 PASSED" in path.read_text()
    assert "BOX PREFLIGHT" not in done.stdout
    # sudo is asked before anything is sent; the inputs and the install then find it fresh
    assert (fake.dir / "sudo.log").read_text().startswith("sudo -v\n")
    assert lines.index(tests[5]) < next(i for i, x in enumerate(lines) if "sending the inputs" in x)


def test_sudo_not_given_stops_before_anything_is_sent(fake) -> None:
    (fake.dir / "sudo_refused").touch()

    done = fake.run(URL)

    assert done.returncode == 2
    assert (
        "Test 6 of 10: sudo, for the inputs now and the install at the end ... FAIL" in done.stderr
    )
    assert done.stderr.rstrip().splitlines()[-1].startswith("launch: FAILED. Log: ")
    assert not fake.called("send-inputs.sh") and not fake.called("start-instances")


def test_a_failed_check_is_named_by_its_number(fake) -> None:
    (fake.dir / "states").write_text("running\n")

    done = fake.run(URL)

    assert "Test 1 of 10: the box i-0123456789abcdef0 answers" in done.stdout
    assert "Test 2 of 10: the box is free for this run (running) ... FAIL" in done.stderr
    assert "launch: FAILED" in done.stderr


# --- 2026-12-22: a sturdier launch -------------------------------------------------------


def test_the_box_starts_only_after_every_input_has_arrived(fake) -> None:
    done = fake.run(URL)

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    heads = [
        i for i, line in enumerate(calls) if "s3api head-object" in line and ".s3-check" not in line
    ]
    assert len(heads) == 3, "each file SHA256SUMS names"
    assert position(calls, "send-inputs.sh") < heads[0]
    assert heads[-1] < position(calls, "ec2 start-instances")
    assert "every input has arrived" in done.stdout


@pytest.mark.parametrize("gap", ["missing", "no_sums"])
def test_inputs_that_have_not_all_arrived_never_start_the_box(fake, gap) -> None:
    if gap == "missing":
        (fake.dir / "missing").write_text("extracts.tar")
    else:
        (fake.dir / "no_sums").touch()

    done = fake.run(URL, "--no-send")

    assert done.returncode == 1
    assert "not every input has arrived" in done.stderr and "The box was not started" in done.stderr
    assert ("extracts.tar is not in" if gap == "missing" else "no SHA256SUMS") in done.stderr
    assert not fake.called("start-instances") and not fake.called("send-command")
    assert done.stderr.rstrip().splitlines()[-1].startswith("launch: FAILED. Log: ")


def test_an_upload_that_fails_for_good_leaves_no_box_running(fake) -> None:
    (fake.dir / "send-inputs.sh.fails").touch()

    done = fake.run(URL)

    assert done.returncode == 1
    assert "send-inputs.sh failed; the box was not started" in done.stderr
    assert not fake.called("start-instances") and not fake.called("send-command")
    assert done.stderr.rstrip().splitlines()[-1].startswith("launch: FAILED. Log: ")
    assert "walk away" not in done.stdout


def test_a_send_that_stops_names_the_same_launch_to_carry_it_on(fake) -> None:
    """2026-12-22: the PC restarted mid-send. The line printed before the send, run again,
    carries it on (send-inputs.sh keeps the dump and sends only what S3 lacks)."""
    (fake.dir / "send-inputs.sh.fails").touch()

    done = fake.run("--bucket", "my-bucket", "--profile", "home", "--beta")

    assert done.returncode == 1
    url = re.search(r"run (cloud-\d{8}) at (s3://\S+);", done.stdout).group(2)
    line = f"scripts/cloud/launch.sh --profile home --beta {url}"
    assert f"If this stops (a PC restart), carry on with: {line}" in done.stdout
    assert f"the box was not started. Carry on with: {line}" in done.stderr
    assert not fake.called("start-instances")


def test_areas_go_to_the_send_and_stay_in_the_carry_on_line(fake) -> None:
    """--areas names a trial's areas without editing the live .env; a stopped send carries on
    with the same areas."""
    (fake.dir / "send-inputs.sh.fails").touch()

    done = fake.run("--bucket", "my-bucket", "--areas", "dc-baltimore,virginia-rest")

    assert done.returncode == 1
    (sent,) = fake.called("send-inputs.sh")
    assert "--areas dc-baltimore,virginia-rest" in sent
    url = re.search(r"run (cloud-\d{8}) at (s3://\S+);", done.stdout).group(2)
    line = f"scripts/cloud/launch.sh --areas dc-baltimore,virginia-rest {url}"
    assert f"the box was not started. Carry on with: {line}" in done.stderr


def test_a_network_that_does_not_answer_stops_before_anything_is_sent(fake) -> None:
    (fake.dir / "net_down").touch()

    done = fake.run(URL)

    assert done.returncode == 2
    assert "Test 5 of 10: S3 answers three times in a row ... FAIL" in done.stderr
    assert not fake.called("send-inputs.sh") and not fake.called("start-instances")


def test_a_box_that_would_terminate_on_power_off_is_refused(fake) -> None:
    (fake.dir / "shutdown_behavior").write_text("terminate\n")

    done = fake.run(URL)

    assert done.returncode == 2
    assert "Test 4 of 10: the box's own power-off stops it, never terminates it ... FAIL" in (
        done.stderr
    )
    assert "shutdown behavior is 'terminate'" in done.stderr
    assert not fake.called("send-inputs.sh") and not fake.called("start-instances")


def test_a_shutdown_behavior_it_cannot_read_is_skipped_not_failed(fake) -> None:
    (fake.dir / "attribute_denied").touch()

    done = fake.run(URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "Test 4 of 10: the box's own power-off stops it, never terminates it ... SKIPPED" in (
        done.stdout
    )


def test_walk_away_is_said_only_once_the_job_runs_on_the_box(fake) -> None:
    done = fake.run(URL)

    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    (walk,) = [i for i, line in enumerate(lines) if "You can walk away" in line]
    assert lines[walk] == "ALL 10 TESTS PASSED. You can walk away."
    assert "the rebuild carries on" in lines[walk + 1] and f"--attach {URL}" in lines[walk + 1]
    sent = next(i for i, line in enumerate(lines) if "waiting for the rebuild to start" in line)
    assert sent < walk
    assert all("walk away" not in line for line in lines if line.startswith("Test "))
    assert len(fake.called("--comment RouteMaker job check")) == 1
    assert position(fake.calls(), "--comment RouteMaker rebuild") < position(
        fake.calls(), "--comment RouteMaker job check"
    )


@pytest.mark.parametrize("seen", ["box-rebuild-idle", "box-rebuild-running"])
def test_no_walk_away_until_the_job_is_seen_fired(fake, seen) -> None:
    """Holding its lock is not enough: box-rebuild.sh checks the disk, the inputs and the
    checkout before the fire, and any of them can still fail."""
    (fake.dir / "attach_check").write_text(f"Success\t{seen}\n")
    (fake.dir / "result_after").write_text("20")

    done = fake.run(URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "walk away" not in done.stdout
    assert "ALL 10 TESTS PASSED." in done.stdout.splitlines()
    assert len(fake.called("--comment RouteMaker job check")) > 15, "asked again until the end"


def test_the_job_seen_fired_late_says_walk_away_then(fake) -> None:
    (fake.dir / "attach_check").write_text(
        "Success\tbox-rebuild-running\nSuccess\tbox-rebuild-running\n"
        "Success\tbox-rebuild-running-fired\n"
    )
    (fake.dir / "result_after").write_text("8")

    done = fake.run(URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.count("You can walk away") == 1
    assert len(fake.called("--comment RouteMaker job check")) == 3


def test_the_network_check_needs_no_bucket_listing(fake) -> None:
    """2026-12-22: the launcher's key has no s3:ListBucket, so S3 answers 403. That is an
    answer, not a dropped connection: the launch goes on."""
    done = fake.run(URL)

    assert "S3 answers three times in a row ... PASS" in done.stdout + done.stderr
    assert fake.called("in/.s3-check")
    assert not [c for c in fake.calls() if c.endswith(f"s3 ls {URL}/")]


# --- 2026-12-23: build hardening (fail fast, before the box does any work) ----------------


def walk_away_then_signal(fake, sig, said="You can walk away") -> subprocess.Popen:
    (fake.dir / "result_after").write_text("9999")
    proc = subprocess.Popen(
        ["bash", str(LAUNCH), URL],
        env={**fake.environ, "CLOUD_LAUNCH_POLL_S": "1"},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    logs = fake.root / "cloud-runs" / "cloud-20261012" / "logs"
    try:
        for _ in range(300):
            if any(said in p.read_text() for p in logs.glob("launch-*.log")):
                break
            time.sleep(0.1)
        else:
            raise AssertionError("never handed off")
        signal_until_ended(proc, sig)
    finally:
        if proc.poll() is None:
            proc.kill()
    return proc


@pytest.mark.parametrize(
    "sig", [signal.SIGHUP, signal.SIGINT, signal.SIGTERM], ids=["HUP", "INT", "TERM"]
)
def test_a_closed_window_after_the_hand_off_leaves_the_box_running(fake, sig) -> None:
    proc = walk_away_then_signal(fake, sig)

    assert proc.returncode != 0
    assert not fake.called("stop-instances"), "the box carries the rebuild on"
    assert f"follow it with: scripts/cloud/launch.sh --attach {URL}" in proc.stderr.read()


def test_a_closed_window_before_the_fire_leaves_a_box_that_has_the_run(fake) -> None:
    """box-rebuild.sh holds its lock, the job is not fired yet: the box carries on, and walking
    away is not said."""
    (fake.dir / "attach_check").write_text("Success\tbox-rebuild-running\n")

    proc = walk_away_then_signal(fake, signal.SIGHUP, "the box has the run now")

    assert not fake.called("stop-instances")
    assert "walk away" not in proc.stdout.read()


def test_a_key_that_may_not_start_the_box_fails_before_anything_is_sent(fake) -> None:
    (fake.dir / "start_denied").touch()

    done = fake.run(URL)

    assert done.returncode == 2
    assert (
        f"Test 7 of 10: the sign-in may start and stop the box {INSTANCE} ... FAIL" in done.stderr
    )
    assert "ec2:StartInstances" in done.stderr
    assert not fake.called("send-inputs.sh") and not fake.called("start-instances")


def test_a_key_that_may_not_stop_the_box_fails_too(fake) -> None:
    (fake.dir / "stop_denied").touch()

    done = fake.run(URL, "--no-send")

    assert done.returncode == 2 and "ec2:StopInstances" in done.stderr
    assert not fake.called("start-instances")
    probes = (fake.dir / "dryrun.log").read_text()
    assert f"ec2 start-instances --dry-run --instance-ids {INSTANCE}" in probes


def test_inputs_of_another_commit_are_refused_before_the_box_starts(fake) -> None:
    (fake.dir / "head").write_text("d" * 40 + "\n")

    done = fake.run(URL, "--no-send")

    assert done.returncode == 2
    assert "Test 8 of 10: the inputs build this checkout's commit ... FAIL" in done.stderr
    assert f"--allow-commit {COMMIT}" in done.stderr
    assert not fake.called("start-instances") and not fake.called("send-command")


def test_allow_commit_builds_it_and_allow_sha_mismatch_goes_to_the_import(fake) -> None:
    (fake.dir / "head").write_text("d" * 40 + "\n")

    done = fake.run(URL, "--no-send", "--allow-commit", COMMIT, "--allow-sha-mismatch")

    assert done.returncode == 0, done.stdout + done.stderr
    (imp,) = fake.called("import-result.sh")
    assert "--allow-sha-mismatch" in imp


def test_the_import_gets_no_allow_sha_mismatch_unless_asked(fake) -> None:
    done = fake.run(URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert not fake.called("--allow-sha-mismatch")


@pytest.mark.parametrize(
    "args, message",
    [
        (["--allow-commit", "abc123"], "whole 40-character commit"),
        (["--allow-commit", "c" * 40], "goes with --no-send"),
        (["--rebuild-memory", "lots"], "--rebuild-memory must look like 44G"),
        (["--contours-memory", "2g"], "--contours-memory must look like 12G, or be auto"),
        (["--contours-memory", "1G"], "--contours-memory must be at least 2G"),
        (["--contours-memory", "2047M"], "--contours-memory must be at least 2G"),
        (["--graph-parallelism", "0"], "--graph-parallelism must be a whole number from 1"),
        (["--conflation-workers", "two"], "--conflation-workers must be a whole number from 1"),
        (["--extract-writers", "100"], "--extract-writers must be a whole number from 1"),
        (["--deadline-hours", "30"], "under --timeout-hours (30)"),
        (["--deadline-hours", "0"], "under --timeout-hours"),
    ],
)
def test_bad_hardening_options_are_refused(fake, args, message) -> None:
    done = fake.run(*args, URL)

    assert done.returncode == 2 and message in done.stderr
    assert not fake.calls()


def test_a_manifest_with_windows_line_ends_is_refused_at_once(fake) -> None:
    (fake.dir / "manifest").write_text(f"run=cloud-20261012\r\ncommit={COMMIT}\r\n")

    done = fake.run(URL, "--no-send")

    assert done.returncode == 2 and "Unix line ends" in done.stderr
    assert not fake.called("start-instances")


def test_contours_memory_goes_to_the_box(fake) -> None:
    done = fake.run("--contours", "--contours-memory", "12G", URL)

    assert done.returncode == 0, done.stdout + done.stderr
    _, ubuntu = fake.box_scripts()
    assert "box_args=(--contours --contours-memory 12G )" in ubuntu


def test_rebuild_memory_and_deadline_go_to_the_box_and_its_checks(fake) -> None:
    done = fake.run("--rebuild-memory", "36G", "--deadline-hours", "20", URL)

    assert done.returncode == 0, done.stdout + done.stderr
    _, ubuntu = fake.box_scripts()
    assert "box_args=(--rebuild-memory 36G --deadline-hours 20 )" in ubuntu
    params = json.loads((fake.dir / "preflight_params").read_text())
    b64 = re.search(r"echo ([A-Za-z0-9+/=]+) \|", params["commands"][0]).group(1)
    root = base64.b64decode(b64).decode()
    inner = base64.b64decode(re.search(r"^ubuntu_b64=([A-Za-z0-9+/=]+)$", root, re.M).group(1))
    assert "box_args=(--rebuild-memory 36G --deadline-hours 20 )" in inner.decode()
    assert "box-rebuild.sh --preflight-only" in inner.decode()


def test_the_resume_hint_keeps_rebuild_memory_and_deadline(fake) -> None:
    (fake.dir / "invocation").write_text("Failed\n")

    done = fake.run("--rebuild-memory", "36G", "--deadline-hours", "20", URL)

    assert done.returncode == 1
    assert f"scripts/cloud/launch.sh --no-send --rebuild-memory 36G --deadline-hours 20 {URL}" in (
        done.stderr
    )


WORKERS = ("--graph-parallelism", "3", "--conflation-workers", "1", "--extract-writers", "1")


def test_the_worker_counts_go_to_the_box(fake) -> None:
    done = fake.run(*WORKERS, URL)

    assert done.returncode == 0, done.stdout + done.stderr
    _, ubuntu = fake.box_scripts()
    assert f"box_args=({' '.join(WORKERS)} )" in ubuntu


def test_the_resume_hint_keeps_the_worker_counts(fake) -> None:
    (fake.dir / "invocation").write_text("Failed\n")
    done = fake.run(*WORKERS, URL)
    assert done.returncode == 1
    assert f"scripts/cloud/launch.sh --no-send {' '.join(WORKERS)} {URL}" in done.stderr


def test_the_box_preflight_runs_before_the_rebuild_and_a_failure_stops_the_box(fake) -> None:
    (fake.dir / "preflight").write_text(
        "Failed\tTest 1 of 2: room on the box's disk for this run ... PASS\n"
        "Test 2 of 2: the run's state matches MANIFEST.txt ... FAIL: state is commit abc\n"
        "box-rebuild: the state is from another commit\nbox-preflight-failed: exit 2\n"
    )

    done = fake.run(URL)

    assert done.returncode == 2
    assert "Test 9 of 10: the box's own checks (box-rebuild.sh --preflight-only) ... FAIL" in (
        done.stderr
    )
    assert "the run's state matches MANIFEST.txt ... FAIL: state is commit abc" in done.stderr
    assert "box-rebuild: the state is from another commit. Nothing was started" in done.stderr
    assert not fake.called("--comment RouteMaker rebuild")
    assert len(fake.called("stop-instances")) == 1, "the box it started is stopped"
    assert "You can walk away" not in done.stdout


def test_the_box_preflight_comes_after_the_box_is_up_and_before_the_rebuild(fake) -> None:
    done = fake.run(URL)

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    order = [
        "ec2 start-instances",
        "--comment RouteMaker box preflight cloud-20261012",
        "--comment RouteMaker rebuild cloud-20261012",
    ]
    positions = [position(calls, step) for step in order]
    assert positions == sorted(positions), "\n".join(calls)


def test_a_commit_without_the_box_preflight_skips_it(fake) -> None:
    (fake.dir / "preflight").write_text("Success\tbox-preflight-unsupported\n")

    done = fake.run(URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "Test 9 of 10: the box's own checks (box-rebuild.sh --preflight-only) ... SKIPPED" in (
        done.stdout
    )


def test_a_box_carrying_this_run_on_after_a_reclaim_skips_its_preflight(fake) -> None:
    """The @reboot copy of this run holds the lock: the rebuild's command waits for it."""
    (fake.dir / "preflight").write_text("Success\tbox-preflight-carrying\n")

    done = fake.run(URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert (
        "--preflight-only) ... SKIPPED (this run's own box-rebuild.sh carries it on" in done.stdout
    )
    assert fake.called("--comment RouteMaker rebuild")


def test_a_box_where_box_rebuild_already_runs_fails_its_preflight(fake) -> None:
    (fake.dir / "preflight").write_text("Failed\tbox-preflight-busy\n")

    done = fake.run(URL)

    assert done.returncode == 2 and "already runs on the box" in done.stderr
    assert not fake.called("--comment RouteMaker rebuild")


def test_a_key_that_may_not_send_commands_fails_at_the_box_preflight(fake) -> None:
    (fake.dir / "send_denied").touch()

    done = fake.run(URL)

    assert done.returncode == 2 and "ssm:SendCommand" in done.stderr
    assert len(fake.called("stop-instances")) == 1


def test_every_ssm_comment_fits_awss_limit(fake) -> None:
    run = "r" + "x" * 62
    url = f"s3://bucket/rebuild-checkpoints/transfer/{run}"
    (fake.dir / "manifest").write_text(f"run={run}\ncommit={COMMIT}\n")

    done = fake.run(url, "--census", "--beta")

    assert done.returncode == 0, done.stdout + done.stderr
    comments = [
        re.search(r"--comment (.*?) --parameters", c).group(1) for c in fake.called("--comment")
    ]
    assert comments and all(len(c) <= 100 for c in comments), comments


def test_a_dropped_answer_is_asked_again_not_failed(fake) -> None:
    """Exit 255 is no answer (the Wi-Fi): asked again. The box starts all the same."""
    (fake.dir / "states").write_text("FAIL\nstopped\nFAIL\nstopped\npending\nrunning\n")

    done = fake.run(URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "no answer from AWS (try 1 of 4)" in done.stderr
    assert len(fake.called("start-instances")) == 1


def test_a_refusal_is_aws_answer_and_not_asked_again(fake) -> None:
    (fake.dir / "start_fails").touch()

    done = fake.run(URL, "--box", "spot", "--keep-resuming", "0")

    assert done.returncode == 1
    assert len(fake.called("start-instances")) == 1
    assert "no answer from AWS" not in done.stderr


def test_a_no_send_run_never_offers_a_send(fake) -> None:
    (fake.dir / "no_sums").touch()

    done = fake.run(URL, "--no-send")

    assert done.returncode == 1
    assert f"scripts/cloud/launch.sh --no-send {URL}" in done.stderr
    assert f"scripts/cloud/launch.sh {URL}" not in done.stderr


def test_a_no_send_run_with_no_manifest_offers_itself_again(fake) -> None:
    (fake.dir / "manifest").unlink()

    done = fake.run(URL, "--no-send")

    assert done.returncode == 2
    assert f"Then: scripts/cloud/launch.sh --no-send {URL}" in done.stderr


def test_attach_says_walk_away_and_shows_the_boxs_status(fake) -> None:
    (fake.dir / "states").write_text("running\n")
    (fake.dir / "status").write_text("20261223T0400Z wait: job 7 doing, 2h10m\n")

    done = fake.run("--attach", URL)

    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    walk = lines.index("ALL 3 TESTS PASSED. You can walk away.")
    assert any(line.startswith("Test 3 of 3") for line in lines[:walk])
    assert "the box's last status: 20261223T0400Z wait: job 7 doing" in done.stdout


def test_a_failed_rebuild_shows_the_boxs_reason(fake) -> None:
    (fake.dir / "invocation").write_text("Failed\n")
    (fake.dir / "reason").write_text("wait: the rebuild container was killed for memory (OOM)\n")

    done = fake.run(URL)

    assert done.returncode == 1
    assert (
        "the box says why: wait: the rebuild container was killed for memory (OOM)" in done.stderr
    )


# --- send-inputs.sh --restamp and its lock -------------------------------------------------

SEND = REPO / "scripts" / "cloud" / "send-inputs.sh"
OLD_COMMIT = "a" * 40

# S3 as a folder: FAKE_S3/<bucket>/<key>, and <key>.sha256 for its sha256 metadata. Only the
# calls the restamp makes; every call is recorded.
FAKE_S3_AWS = r"""#!/usr/bin/env bash
printf 'aws %s\n' "$*" >>"$FAKE_DIR/calls.log"
[ "$1" = --profile ] && shift 2
path() { local u=${1#s3://}; echo "$FAKE_S3/$u"; }
case "$1 $2" in
  "s3 cp")
    src=$3 dst=$4 meta=""
    shift 4
    while [ $# -gt 0 ]; do [ "$1" = --metadata ] && meta=${2#sha256=}; shift; done
    case "$src" in s3://*) from=$(path "$src"); [ -f "$from" ] || exit 1 ;; *) from=$src ;; esac
    case "$dst" in
      s3://*)
        to=$(path "$dst"); mkdir -p "$(dirname "$to")"; cp "$from" "$to"
        if [ -n "$meta" ]; then echo "$meta" >"$to.sha256"; else rm -f "$to.sha256"; fi ;;
      -) cat "$from" ;;
      *) cp "$from" "$dst" ;;
    esac ;;
  "s3api head-object")
    b="" k=""
    while [ $# -gt 0 ]; do
      case "$1" in --bucket) b=$2 ;; --key) k=$2 ;; esac; shift
    done
    f="$FAKE_S3/$b/$k"
    # FAKE_DIR/drop_heads: that many looks at the new run's files get no answer (the Wi-Fi)
    n=$(cat "$FAKE_DIR/drop_heads" 2>/dev/null || echo 0)
    case "$k" in *cloud-20261223-map*)
      [ "$n" -le 0 ] || { echo $((n - 1)) >"$FAKE_DIR/drop_heads"; exit 255; } ;;
    esac
    [ -f "$f" ] || exit 254
    printf '%s\t%s\n' "$(stat -c %s "$f")" "$(cat "$f.sha256" 2>/dev/null || echo None)" ;;
  *) exit 1 ;;
esac
"""

FAKE_SEND_GIT = r"""#!/usr/bin/env bash
while [ "$1" = -c ] || [ "$1" = -C ]; do shift 2; done
case "$1" in
  rev-parse) cat "$FAKE_DIR/head" ;;
  status) ;;
  branch) echo "  origin/main" ;;
  cat-file) [ ! -e "$FAKE_DIR/no_old_commit" ] ;;
  diff) cat "$FAKE_DIR/changed" 2>/dev/null; true ;;
  *) exit 1 ;;
esac
"""


@pytest.fixture
def s3(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("aws", FAKE_S3_AWS), ("git", FAKE_SEND_GIT)):
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    state = tmp_path / "fake"
    state.mkdir()
    (state / "head").write_text(COMMIT + "\n")
    live = tmp_path / "live"
    (live / "data").mkdir(parents=True)
    (live / ".env").write_text(
        f"DATA_ROOT={live / 'data'}\nRM_COVERAGE_AREAS=dc-baltimore,pittsburgh\n"
    )
    bucket = tmp_path / "s3" / "bucket"
    old = bucket / "rebuild-checkpoints" / "transfer" / "cloud-20261222-map" / "in"
    old.mkdir(parents=True)
    sums = []
    for name in ("db.tar", "reference.tar", "elevation.tar", "extracts.tar"):
        (old / name).write_text(f"the {name} of the old run\n")
        digest = hashlib.sha256((old / name).read_bytes()).hexdigest()
        (old / f"{name}.sha256").write_text(digest + "\n")
        sums.append(f"{digest}  {name}")
    (old / "MANIFEST.txt").write_text(
        f"run=cloud-20261222-map\ncommit={OLD_COMMIT}\nbackup=db.tar\nread_at=20261222T030000Z\n"
        "areas=dc-baltimore,pittsburgh\nratings=abc123\ncreated=20261222T040000Z\n"
    )
    sums.append(f"{hashlib.sha256((old / 'MANIFEST.txt').read_bytes()).hexdigest()}  MANIFEST.txt")
    (old / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "FAKE_DIR": str(state),
        "FAKE_S3": str(tmp_path / "s3"),
        "CLOUD_AWS": str(bin_dir / "aws"),
        "CLOUD_GIT": str(bin_dir / "git"),
        "CLOUD_SEND_BACKOFF_S": "0",
        "CLOUD_SEND_TRIES": "2",
    }

    class S3:
        root = tmp_path
        dir = state
        old_in = old
        new_in = bucket / "rebuild-checkpoints" / "transfer" / "cloud-20261223-map" / "in"

        def run(self, *args: str):
            return subprocess.run(
                ["bash", str(SEND), "--live-dir", str(live), *args],
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )

        def calls(self) -> list[str]:
            log = state / "calls.log"
            return log.read_text().splitlines() if log.exists() else []

        def copies_in_s3(self) -> list[str]:
            return [
                c
                for c in self.calls()
                if c.startswith("aws s3 cp s3://") and c.split()[4].startswith("s3://")
            ]

    return S3()


NEW_URL = "s3://bucket/rebuild-checkpoints/transfer/cloud-20261223-map"


def test_restamp_copies_an_old_runs_inputs_with_this_commit_inside_s3(s3) -> None:
    done = s3.run("--restamp", "cloud-20261222-map", NEW_URL)

    assert done.returncode == 0, done.stdout + done.stderr
    tests = [line for line in done.stdout.splitlines() if line.startswith("Test ")]
    assert [t.split(":")[0] for t in tests] == [f"Test {n} of 4" for n in range(1, 5)]
    assert all(t.endswith("PASS") for t in tests)
    manifest = (s3.new_in / "MANIFEST.txt").read_text().splitlines()
    assert f"commit={COMMIT}" in manifest and "run=cloud-20261223-map" in manifest
    assert "read_at=20261222T030000Z" in manifest and "ratings=abc123" in manifest
    assert manifest[-1] == "restamped_from=cloud-20261222-map"
    # SHA256SUMS fits every file, and the box's check (sha256sum -c) passes on the copy
    check = subprocess.run(
        ["sha256sum", "--strict", "-c", "SHA256SUMS"], cwd=s3.new_in, capture_output=True, text=True
    )
    assert check.returncode == 0, check.stdout + check.stderr
    for name in ("db.tar", "MANIFEST.txt", "SHA256SUMS"):
        assert (s3.new_in / f"{name}.sha256").exists(), "kept with its sha256, as a send does"
    # S3 to S3 (nothing from home but the two small files), SHA256SUMS last
    copies = s3.copies_in_s3()
    assert len(copies) == 4 and all("--copy-props none" in c for c in copies)
    puts = [c for c in s3.calls() if c.startswith("aws s3 cp /") and NEW_URL in c]
    assert [p.split()[3].rsplit("/", 1)[1] for p in puts] == ["MANIFEST.txt", "SHA256SUMS"]
    assert "sudo" not in done.stdout


def test_restamp_again_carries_on_and_copies_nothing_twice(s3) -> None:
    assert s3.run("--restamp", "cloud-20261222-map", NEW_URL).returncode == 0
    before = len(s3.calls())

    done = s3.run("--restamp", "cloud-20261222-map", NEW_URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "holds these inputs already; nothing copied" in done.stdout
    assert len(s3.copies_in_s3()) == 4, "none since the first"
    assert len(s3.calls()) > before


def test_restamp_is_refused_when_a_migration_changed(s3) -> None:
    (s3.dir / "changed").write_text("src/core/migrations/0042_new.py\n")

    done = s3.run("--restamp", "cloud-20261222-map", NEW_URL)

    assert done.returncode == 2
    assert (
        "nothing that shapes the dump changed since run cloud-20261222-map's commit ... FAIL"
        in (done.stderr)
    )
    assert (
        "src/core/migrations/0042_new.py" in done.stderr and "send the inputs again" in done.stderr
    )
    assert not s3.new_in.exists()


def test_restamp_is_refused_for_an_old_run_that_was_never_all_sent(s3) -> None:
    (s3.old_in / "extracts.tar").unlink()

    done = s3.run("--restamp", "cloud-20261222-map", NEW_URL)

    assert done.returncode == 2 and "extracts.tar is not there" in done.stderr
    assert not s3.new_in.exists()


def test_restamp_is_refused_for_other_areas(s3) -> None:
    text = (
        (s3.old_in / "MANIFEST.txt")
        .read_text()
        .replace("areas=dc-baltimore,pittsburgh", "areas=dc-baltimore")
    )
    (s3.old_in / "MANIFEST.txt").write_text(text)
    sums = (s3.old_in / "SHA256SUMS").read_text().splitlines()
    sums[-1] = f"{hashlib.sha256(text.encode()).hexdigest()}  MANIFEST.txt"
    (s3.old_in / "SHA256SUMS").write_text("\n".join(sums) + "\n")

    done = s3.run("--restamp", "cloud-20261222-map", NEW_URL)

    assert done.returncode == 2 and "other areas" in done.stderr


def test_restamp_is_refused_when_areas_name_others_than_the_old_runs(s3) -> None:
    done = s3.run("--areas", "dc-baltimore", "--restamp", "cloud-20261222-map", NEW_URL)

    assert done.returncode == 2 and "other areas" in done.stderr
    assert not s3.new_in.exists()


def test_restamp_takes_new_areas_only_with_their_reference_folder(s3) -> None:
    """A trial of areas the PC has no room for: an old dump, a reference folder made elsewhere."""
    text = "the reference folder of the new states"
    tar = s3.root / "s3" / "bucket" / "trial" / "reference.tar"
    tar.parent.mkdir()
    tar.write_text(text)
    good = hashlib.sha256(text.encode()).hexdigest()
    new = ("--areas", "dc-baltimore,west-virginia", "--restamp", "cloud-20261222-map")
    (s3.root / "live" / "src" / "config" / "areas").mkdir(parents=True)
    (s3.root / "live" / "src" / "config" / "areas" / "west-virginia.json").touch()
    assert "was dumped for other areas" in s3.run(*new, NEW_URL).stderr
    ref = ("--reference-tar", "s3://bucket/trial/reference.tar", "--reference-sha256")
    refused = s3.run(*new, *ref[:2], NEW_URL)
    assert refused.returncode == 2 and "its sha256" in refused.stderr

    done = s3.run(*new, *ref, good, NEW_URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert (s3.new_in / "reference.tar").read_text() == text
    assert (s3.new_in / "db.tar").read_text() == "the db.tar of the old run\n"
    check = subprocess.run(["sha256sum", "--strict", "-c", "SHA256SUMS"], cwd=s3.new_in)
    assert check.returncode == 0
    manifest = (s3.new_in / "MANIFEST.txt").read_text().splitlines()
    areas = [line for line in manifest if line.startswith("areas=")]
    assert areas == ["areas=dc-baltimore,west-virginia"]


def test_restamp_is_refused_onto_a_run_with_other_inputs(s3) -> None:
    s3.new_in.mkdir(parents=True)
    (s3.new_in / "SHA256SUMS").write_text("0" * 64 + "  db.tar\n")

    done = s3.run("--restamp", "cloud-20261222-map", NEW_URL)

    assert done.returncode == 2 and "has other inputs already" in done.stderr


def test_restamp_without_the_old_commit_here_asks_for_a_fetch(s3) -> None:
    (s3.dir / "no_old_commit").touch()

    done = s3.run("--restamp", "cloud-20261222-map", NEW_URL)

    assert done.returncode == 2 and "git fetch first" in done.stderr


def test_a_second_send_of_the_same_run_is_refused_at_once(s3) -> None:
    lock = s3.root / "cloud-runs" / "cloud-20261223-map" / ".send-inputs.lock"
    lock.parent.mkdir(parents=True)
    with open(lock, "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        done = s3.run("--restamp", "cloud-20261222-map", NEW_URL)

    assert done.returncode == 2 and "another send-inputs.sh is sending run cloud-20261223-map" in (
        done.stderr
    )
    assert not s3.calls()


def test_send_inputs_parses_and_shellcheck_is_clean_when_available() -> None:
    assert subprocess.run(["bash", "-n", str(SEND)]).returncode == 0
    if shutil.which("shellcheck"):
        done = subprocess.run(
            ["shellcheck", "--severity=warning", str(SEND)], capture_output=True, text=True
        )
        assert done.returncode == 0, done.stdout


def test_a_look_at_s3_with_no_answer_is_asked_again(s3) -> None:
    """2026-12-22's send died at "did not arrive" when one look after the upload got no answer."""
    (s3.dir / "drop_heads").write_text("1")

    done = s3.run("--restamp", "cloud-20261222-map", NEW_URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "no answer from S3 (try 1 of 2)" in done.stdout


BIG = ("--places-limit-min", "240", "--report-wait-min", "90", "--disk-gb", "260")
RATE = ("--rate-areas", "west-virginia,maryland-delaware")


def test_a_big_runs_limits_go_to_the_box_and_stay_in_the_carry_on_command(fake) -> None:
    (fake.dir / "invocation").write_text("Failed\n")

    done = fake.run(*BIG, *RATE, "--no-import", URL)

    assert done.returncode == 1
    _, ubuntu = fake.box_scripts()
    assert f"box_args=({' '.join(BIG + RATE)} )" in ubuntu.replace("\\,", ",")
    line = f"scripts/cloud/launch.sh --no-send {' '.join(BIG + RATE)} --no-import {URL}"
    assert line in done.stderr, "a pasted carry-on must not import on this PC either"


@pytest.mark.parametrize("option", BIG[::2])
def test_a_limit_must_be_a_whole_number(fake, option) -> None:
    done = fake.run(option, "lots", URL)

    assert done.returncode == 2 and f"{option} must be a whole number" in done.stderr
    assert not fake.calls()


def test_no_import_leaves_the_result_in_the_bucket(fake) -> None:
    done = fake.run("--no-import", URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert not fake.called("import-result.sh")
    assert fake.called("ec2 stop-instances"), "the box is still stopped"
    assert f"done: the result stays at {URL}/out/" in done.stdout


def test_with_keep_the_box_is_stopped_only_once_the_map_is_kept(fake) -> None:
    (fake.dir / "kept_after").write_text("2")

    done = fake.run("--keep", URL)

    assert done.returncode == 0, done.stdout + done.stderr
    _root, ubuntu = fake.box_scripts()
    assert "box_args=(--keep )" in ubuntu
    calls = fake.calls()
    looks = [i for i, line in enumerate(calls) if f"s3 ls {URL}/kept.done" in line]
    assert len(looks) == 3 and looks[-1] < position(calls, "ec2 stop-instances")
    assert "Z the map is kept (scripts/cloud/keep_map.py --list)" in done.stdout


@pytest.mark.parametrize("why", ["not copied", "off", "time"])
def test_a_map_that_was_not_kept_is_a_warning_and_is_installed(fake, why) -> None:
    more = {}
    if why == "not copied":
        (fake.dir / "kept").write_text("not kept 20270104T120000Z\n")
    else:
        (fake.dir / "kept_after").write_text("99")
    if why == "off":
        (fake.dir / "states").write_text(
            "stopped\nstopped\npending\nrunning\nrunning\nrunning\nstopped\n"
        )
    elif why == "time":
        more["CLOUD_LAUNCH_NOTES_WAIT_S"] = "0"

    done = fake.run("--keep", URL, **more)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: the map is not kept past the bucket's 14 days" in done.stdout
    assert f"python3 scripts/cloud/keep_map.py {URL}" in done.stdout
    assert fake.called("import-result.sh")


def test_nothing_is_kept_unless_asked(fake) -> None:
    assert fake.run(URL).returncode == 0
    _root, ubuntu = fake.box_scripts()
    assert "--keep" not in ubuntu and not fake.called("kept.done")


@pytest.mark.parametrize("args", [(), ("--no-send",), ("--no-send", "--no-import", "--attach")])
def test_queued_is_only_for_a_run_sent_before_and_not_installed(fake, args) -> None:
    done = fake.run("--queued", f"{URL}.txt", *args, URL)
    assert done.returncode == 2 and "--queued goes with" in done.stderr
    assert not fake.calls()


TO_RATE = (
    "ways-to-rate.jsonl.gz",
    "other-roads.jsonl.gz",
    "groups-to-rate.jsonl.gz",
    "to-rate-summary.json",
    "junctions-to-rate.jsonl.gz",
    "junction-nodes.tsv",
)


@pytest.mark.parametrize("missing", [(), TO_RATE[:1], TO_RATE])
def test_the_files_to_rate_that_did_not_come_are_named_at_home(fake, missing) -> None:
    sent = [name for name in ("staging.dump", *TO_RATE) if name not in missing]
    (fake.dir / "out_sums").write_text("".join(f"{'0' * 64}  {name}\n" for name in sent))

    done = fake.run(*RATE, "--no-import", URL)

    assert done.returncode == 0, done.stdout + done.stderr
    warned = [line for line in done.stdout.splitlines() if "WARNING" in line]
    assert len(warned) == bool(missing)
    if missing:
        assert f"no {' '.join(missing)} in {URL}/out/" in warned[0]
        assert "done, but without all the files to rate" in done.stdout
    else:
        assert f"done: the result stays at {URL}/out/" in done.stdout


def test_a_list_of_files_that_cannot_be_read_is_not_taken_as_all_there(fake) -> None:
    done = fake.run(*RATE, "--no-import", URL)

    assert done.returncode == 0, done.stdout + done.stderr
    assert f"WARNING: could not read {URL}/out/SHA256SUMS" in done.stdout


def test_nothing_sent_or_installed_asks_for_no_sudo(fake) -> None:
    (fake.dir / "sudo_refused").touch()

    done = fake.run("--no-send", "--no-import", URL)

    assert done.returncode == 0, done.stdout + done.stderr


def test_no_import_is_refused_with_a_swap(fake) -> None:
    done = fake.run("--no-import", "--swap", URL)

    assert done.returncode == 2 and "--no-import" in done.stderr
    assert not fake.calls()


def test_packed_graphs_are_asked_of_the_box_only_with_the_betas_bundle(fake) -> None:
    done = fake.run(URL, "--pack-graphs")
    assert done.returncode != 0 and "--pack-graphs goes with --beta" in done.stderr
    assert fake.calls() == []
    done = fake.run(URL, "--dry-run", "--beta", "--pack-graphs")
    assert done.returncode == 0, done.stderr
    assert "box_args=(--beta-bundle --pack-graphs )" in done.stdout
