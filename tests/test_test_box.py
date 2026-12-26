"""scripts/cloud/test-box.sh and its SSM document, against a stand-in for AWS.

Nothing here reaches AWS. The fake `aws` keeps the box's state in a file and, for send-command, runs
the document's own shell lines with the parameters put in, against a stand-in box-test.sh.
"""

from __future__ import annotations

import json
import os
import pty
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TEST_BOX = REPO / "scripts" / "cloud" / "test-box.sh"
DOCUMENT = REPO / "scripts" / "cloud" / "ssm-test-box.json"
INSTANCE = "i-0123456789abcdef0"
ADDRESS = "https://spare.tail1234.ts.net/"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

FAKE_AWS = r"""#!/usr/bin/env python3
import json, os, pathlib, re, subprocess, sys
fake = pathlib.Path(os.environ["FAKE_DIR"])
a = sys.argv[1:]
with open(fake / "calls.log", "a") as log:
    log.write(" ".join(a) + "\n")
def opt(name): return a[a.index(name) + 1]
def fail(code):
    print(f"An error occurred ({code}) when calling X on i-0123456789abcdef0", file=sys.stderr)
    sys.exit(255 if (fake / "cli_1").exists() else 254)
state = fake / "state"
if "describe-instances" in a:
    if (fake / "denied").exists(): fail("UnauthorizedOperation")
    now = state.read_text().split()
    if len(now) > 1: state.write_text(" ".join(now[1:]))
    print(now[0])
elif "start-instances" in a:
    if (fake / "no_room").exists(): fail("InsufficientInstanceCapacity")
    state.write_text("pending running")
elif "stop-instances" in a:
    state.write_text("stopping stopped")
elif "send-command" in a:
    if (fake / "agent_late").exists():
        (fake / "agent_late").unlink(); fail("InvalidInstanceId")
    if (fake / "no_document").exists(): fail("InvalidDocument")
    if (fake / "agent_never").exists(): fail("InvalidInstanceId")
    doc = json.loads(pathlib.Path(os.environ["DOCUMENT"]).read_text())
    given = json.loads(opt("--parameters"))
    script = "\n".join(doc["mainSteps"][0]["inputs"]["runCommand"])
    for name, spec in doc["parameters"].items():
        value = given.pop(name, [spec.get("default")])[0]
        ok = (value in spec["allowedValues"] if "allowedValues" in spec
              else re.search(spec["allowedPattern"], value))
        if not ok: fail("InvalidParameters")
        script = script.replace("{{ %s }}" % name, value)
    if given: fail("InvalidParameters")
    script = script.replace("/home/ubuntu/RouteMaker/scripts/cloud/box-test.sh",
                            str(fake / "box-test.sh"))
    done = subprocess.run(["sh", "-c", script], capture_output=True, text=True,
                          env={**os.environ, "PATH": f"{fake}:" + os.environ["PATH"]})
    status = "Success" if done.returncode == 0 else "Failed"
    (fake / "answer").write_text(status + "\t" + done.stdout)
    if (fake / "answer_lost").exists():
        print("Read timeout on endpoint URL", file=sys.stderr); sys.exit(255)
    print("11111111-2222-3333-4444-555555555555")
elif "get-command-invocation" in a:
    seen = fake / "asked"
    if not seen.exists():
        seen.touch(); fail("InvocationDoesNotExist")
    print((fake / "answer").read_text())
"""

# The box: records what it was asked; what it says per action is FAKE_DIR/say-<action>.
FAKE_BOX = r"""
printf '<%s>' "$@" >>"$FAKE_DIR/box.log"; echo >>"$FAKE_DIR/box.log"
if [ "$1" = summary ] && [ -s "$FAKE_DIR/statuses" ]; then
  head -n1 "$FAKE_DIR/statuses"; sed -i 1d "$FAKE_DIR/statuses"; exit 0
fi
cat "$FAKE_DIR/say-$1" 2>/dev/null
[ "$1" != stop ] || [ -e "$FAKE_DIR/stays" ] || echo "stopping stopped" >"$FAKE_DIR/state"
[ ! -e "$FAKE_DIR/fails-$1" ]
"""


@pytest.fixture
def cloud(tmp_path):
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "aws").write_text(FAKE_AWS)
    (fake / "sudo").write_text('#!/bin/sh\nshift 2\nexec "$@"\n')  # -iu ubuntu
    for name in ("aws", "sudo"):
        (fake / name).chmod(0o755)
    (fake / "box-test.sh").write_text(FAKE_BOX)
    (fake / "state").write_text("stopped")
    (fake / "say-start").write_text(
        f"Test 1 of 1: x ... PASS\nsite: {ADDRESS}\n"
        "off by 3:42 PM EST, sooner if unused. Map: cloud-x\nmissing: topo lines\n"
        f"box-test: PASSED. Log: s3://bucket/x\n"
    )
    env = {
        **os.environ,
        "FAKE_DIR": str(fake),
        "DOCUMENT": str(DOCUMENT),
        "CLOUD_AWS": str(fake / "aws"),
        "CLOUD_INSTANCE_ID": INSTANCE,
        "CLOUD_PROFILE": "",
        "CLOUD_RUNS": str(tmp_path / "runs"),
        "CLOUD_TEST_POLL_S": "0.01",
        "CLOUD_TEST_SIM_POLL_S": "0.01",
        "CLOUD_LAUNCH_BACKOFF_S": "0",
    }

    env.pop("SF_LOG", None)

    class Cloud:
        dir, logs = fake, tmp_path / "runs" / "test-box"

        def run(self, *args: str, **more: str):
            return subprocess.run(
                ["bash", str(TEST_BOX), *args],
                env={**env, **more},
                capture_output=True,
                text=True,
                timeout=60,
            )

        def calls(self) -> str:
            log = fake / "calls.log"
            return log.read_text() if log.exists() else ""

        def asked(self) -> list[str]:
            log = fake / "box.log"
            return log.read_text().splitlines() if log.exists() else []

    # The scripts count whole seconds: bash's arithmetic cannot add 0.01.
    env["CLOUD_TEST_POLL_S"] = "1"
    (fake / "sleep").write_text("#!/bin/sh\nexit 0\n")
    (fake / "sleep").chmod(0o755)
    env["PATH"] = f"{fake}:{env['PATH']}"
    c = Cloud()
    c.env = env
    return c


def test_start_starts_the_box_waits_for_its_agent_and_keeps_what_names_it_to_itself(cloud) -> None:
    (cloud.dir / "agent_late").touch()

    done = cloud.run("start", "--hours", "6", "cloud-20261223")

    assert done.returncode == 0, done.stdout + done.stderr
    assert cloud.asked() == ["<start><--hours><6><cloud-20261223>"]
    assert "start-instances" in cloud.calls() and "stop-instances" not in cloud.calls()
    assert "--region us-east-1" in cloud.calls()
    said = done.stdout + done.stderr
    assert "off by 3:42 PM EST" in said and "missing: topo lines" in said
    (log,) = cloud.logs.iterdir()
    assert done.stdout.splitlines()[-1] == f"test-box: PASSED. Log: {log}"
    for secret in (INSTANCE, ADDRESS, "tail1234", "bucket"):
        assert secret not in said


def test_the_address_is_shown_on_a_terminal(cloud) -> None:
    ours, theirs = pty.openpty()
    done = subprocess.run(
        ["bash", str(TEST_BOX), "start"], env=cloud.env, stdout=theirs, timeout=60
    )
    os.close(theirs)
    said = b""
    try:
        while part := os.read(ours, 4096):
            said += part
    except OSError:  # Linux's end of a terminal
        pass
    os.close(ours)
    assert done.returncode == 0 and f"site: {ADDRESS}" in said.decode()
    assert INSTANCE not in said.decode() and "test-box: PASSED. Log: " in said.decode()


def test_no_tailnet_name_or_address_gets_into_a_log_in_any_form(cloud) -> None:
    (cloud.dir / "fails-start").touch()
    (cloud.dir / "say-start").write_text(
        "no route to spare.tail1234.ts.net:443 at 100.101.102.103, fd7a:115c:a1e0::1\n"
        "bound (100.64.0.1), not 100.63.1.1 or 100.128.0.1 or 10.100.64.0\n"
    )
    done = cloud.run("start")
    said = done.stdout + done.stderr
    assert "no route to" in said
    for secret in ("tail1234", "ts.net", "100.101", "100.64.0.1", "fd7a"):
        assert secret not in said
    assert "not 100.63.1.1 or 100.128.0.1 or 10.100.64.0" in said


def test_the_address_is_printed_to_a_log_when_asked_for(cloud) -> None:
    done = cloud.run("--show-address", "start")
    assert done.returncode == 0 and f"site: {ADDRESS}" in done.stdout
    assert INSTANCE not in done.stdout + done.stderr


def test_a_box_it_started_for_nothing_stops_itself(cloud) -> None:
    (cloud.dir / "fails-start").touch()
    (cloud.dir / "say-start").write_text("Test 7 of 11: the database is this run's ... FAIL\n")

    done = cloud.run("start")

    assert done.returncode != 0 and "the database is this run's ... FAIL" in done.stdout
    assert cloud.asked()[-1] == "<stop>" and (cloud.dir / "state").read_text() == "stopped"
    assert "stop-instances" not in cloud.calls()

    # ...but not one that ran already
    (cloud.dir / "box.log").unlink()
    (cloud.dir / "calls.log").unlink()
    (cloud.dir / "state").write_text("running")
    assert cloud.run("start").returncode != 0
    assert "<stop>" not in cloud.asked() and "-instances --inst" not in cloud.calls().replace(
        "describe-instances", ""
    )


@pytest.mark.parametrize("trouble", ["agent_never", "not_set_up", "build", "says_nothing"])
def test_aws_is_not_told_to_stop_a_box_that_did_not_say_no_build_is_there(cloud, trouble) -> None:
    (cloud.dir / "stays").touch()
    (cloud.dir / "fails-start").touch()
    (cloud.dir / "fails-stop").touch()
    if trouble == "agent_never":
        (cloud.dir / "agent_never").touch()
    elif trouble == "not_set_up":
        (cloud.dir / "box-test.sh").unlink()
    elif trouble == "build":
        (cloud.dir / "say-stop").write_text("box-test: BUILD IN PROGRESS: box-rebuild.sh\n")

    done = cloud.run("start", CLOUD_TEST_START_WAIT_S="5")

    assert done.returncode != 0 and "stop-instances" not in cloud.calls()
    wanted = "a build is on the box" if trouble == "build" else "WARNING: the box is left on"
    assert wanted in done.stdout + done.stderr


def test_a_box_that_says_no_build_is_there_and_does_not_go_is_stopped_by_aws(cloud) -> None:
    (cloud.dir / "stays").touch()
    (cloud.dir / "fails-start").touch()
    (cloud.dir / "say-stop").write_text("Test 1 of 1: the session is over ... PASS\n")
    assert cloud.run("start").returncode != 0
    assert "stop-instances" in cloud.calls()


def test_a_command_with_no_answer_is_sent_once_and_what_it_began_goes_on(cloud) -> None:
    (cloud.dir / "answer_lost").touch()
    done = cloud.run("sim", "scorecard")
    assert done.returncode != 0 and "may have been asked or not" in done.stderr
    assert len(cloud.asked()) == 1 and "stop-instances" not in cloud.calls()


@pytest.mark.parametrize("action", ["start", "stop"])
def test_a_box_with_a_build_on_it_is_left_alone(cloud, action) -> None:
    (cloud.dir / "state").write_text("stopped" if action == "start" else "running")
    (cloud.dir / "stays").touch()
    (cloud.dir / f"fails-{action}").touch()
    (cloud.dir / f"say-{action}").write_text("box-test: BUILD IN PROGRESS: box-rebuild.sh\n")

    done = cloud.run(action)

    assert done.returncode != 0 and "build" in done.stdout + done.stderr
    assert "stop-instances" not in cloud.calls()


@pytest.mark.parametrize(
    ("trouble", "says"),
    [
        ("denied", "the key may not do this"),
        ("no_room", "no spot room"),
        ("no_document", "no SSM document RouteMaker-TestBox"),
    ],
)
@pytest.mark.parametrize("cli", [1, 2])
def test_aws_refusals_are_said_plainly(cloud, trouble, says, cli) -> None:
    """Version 1 of the CLI, what pip installs, exits 255 for a refusal as for no answer."""
    (cloud.dir / f"cli_{cli}").touch()
    (cloud.dir / trouble).touch()
    done = cloud.run("start")
    assert done.returncode != 0 and says in done.stderr
    assert "no answer from AWS" not in done.stderr
    assert INSTANCE not in done.stdout + done.stderr


def test_status_never_starts_the_box(cloud) -> None:
    done = cloud.run("status")
    assert done.returncode == 0 and done.stdout == "box: stopped\n"
    assert cloud.asked() == [] and "start-instances" not in cloud.calls()


def test_sim_waits_for_the_simulation_and_prints_its_summary(cloud) -> None:
    (cloud.dir / "statuses").write_text("simulation: scorecard running since 5:00 PM UTC\n")
    (cloud.dir / "say-summary").write_text(
        "simulation: scorecard ended, exit 0; sent: cloud-x/sims/scorecard-1\n"
        "# Scorecard: cloud-x\n38 of 38\n"
    )

    done = cloud.run("sim", "scorecard", "--only", "mall,capitol-navy-yard")

    assert done.returncode == 0, done.stdout + done.stderr
    assert cloud.asked()[0] == "<sim><--detach><scorecard><--only><mall,capitol-navy-yard>"
    assert "38 of 38" in done.stdout and "test-box: PASSED" in done.stdout


def test_a_simulation_that_failed_fails_here_and_the_box_is_left_to_end_itself(cloud) -> None:
    (cloud.dir / "statuses").write_text(
        "simulation: scorecard ended, exit 1; sent: cloud-x/sims/scorecard-1\n"
    )
    done = cloud.run("sim", "scorecard")
    assert done.returncode != 0 and "did not end well" in done.stderr
    assert "stop-instances" not in cloud.calls()


def test_stop_lets_the_box_end_its_own_session(cloud) -> None:
    (cloud.dir / "state").write_text("running")
    done = cloud.run("stop")
    assert done.returncode == 0, done.stdout + done.stderr
    assert cloud.asked() == ["<stop>"] and "stop-instances" not in cloud.calls()


def test_a_box_that_ended_its_session_and_did_not_go_is_stopped_by_aws(cloud) -> None:
    (cloud.dir / "state").write_text("running")
    (cloud.dir / "stays").touch()
    (cloud.dir / "say-stop").write_text("Test 1 of 1: the session is over, and ... PASS\n")
    assert cloud.run("stop").returncode == 0
    assert "stop-instances" in cloud.calls()


def test_the_document_takes_the_listed_actions_and_nothing_a_shell_could_read() -> None:
    spec = json.loads(DOCUMENT.read_text())["parameters"]
    assert spec["Action"]["allowedValues"] == ["start", "status", "sim", "summary", "stop"]
    good = {
        "Hours": ["1", "4", "12"],
        "Run": ["", "cloud-20261223"],
        "Sim": ["", "calm-routes"],
        "SimArgs": ["", "--only mall,dupont --budget-min 45", "--a=b/c:d"],
    }
    bad = {"Hours": ["0", "13", "", "4;"], "Run": ["-x", "../x", "a b"], "Sim": ["-x", "a/b", "A"]}
    for name in ("Hours", "Run", "Sim", "SimArgs"):
        pattern = spec[name]["allowedPattern"]
        assert pattern.startswith("^") and pattern.endswith("$")
        for value in good[name]:
            assert re.search(pattern, value), (name, value)
        for value in [*bad.get(name, []), *(f"a{c}b" for c in "'\"`$;|&<>(){}\\*?~#!\n\t")]:
            assert not re.search(pattern, value), (name, value)


@pytest.mark.parametrize(
    "script",
    [TEST_BOX, REPO / "scripts/cloud/box-test.sh", *(REPO / "scripts/cloud/sims").glob("*.sh")],
    ids=lambda p: p.name,
)
def test_each_script_parses_and_shellcheck_is_clean_when_available(script: Path) -> None:
    assert subprocess.run(["bash", "-n", str(script)]).returncode == 0
    if shutil.which("shellcheck"):
        done = subprocess.run(
            ["shellcheck", "-x", "--severity=warning", str(script)],
            cwd=REPO,
            capture_output=True,
            text=True,
        )
        assert done.returncode == 0, done.stdout
