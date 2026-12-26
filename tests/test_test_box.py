"""scripts/cloud/test-box.sh, its SSM document and aws_lite.py, against a stand-in for AWS.

Nothing here reaches AWS. The fake `aws` keeps the box's state in a file and, for send-command, runs
the document's own shell lines with the parameters put in, against a stand-in box-test.sh.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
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
    sys.exit(254)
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
if [ "$1" = status ] && [ -s "$FAKE_DIR/statuses" ]; then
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
        f"Test 1 of 1: x ... PASS\nsession: ready, run cloud-x\nsite: {ADDRESS}\nbase map: yes\n"
        f"box-test: PASSED. Log: s3://bucket/x\n"
    )
    env = {
        **os.environ,
        "FAKE_DIR": str(fake),
        "DOCUMENT": str(DOCUMENT),
        "CLOUD_AWS": str(fake / "aws"),
        "CLOUD_INSTANCE_ID": INSTANCE,
        "CLOUD_PROFILE": "",
        "CLOUD_TEST_POLL_S": "0.01",
        "CLOUD_TEST_SIM_POLL_S": "0.01",
        "CLOUD_LAUNCH_BACKOFF_S": "0",
    }

    class Cloud:
        dir = fake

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
    return Cloud()


def test_start_starts_the_box_waits_for_its_agent_and_keeps_what_names_it_to_itself(cloud) -> None:
    (cloud.dir / "agent_late").touch()

    done = cloud.run("start", "--hours", "6", "cloud-20261223")

    assert done.returncode == 0, done.stdout + done.stderr
    assert cloud.asked() == ["<start><--hours><6><cloud-20261223>"]
    assert "start-instances" in cloud.calls() and "stop-instances" not in cloud.calls()
    assert "--region us-east-1" in cloud.calls()
    said = done.stdout + done.stderr
    assert "base map: yes" in said and "test-box: PASSED" in said
    for secret in (INSTANCE, ADDRESS, "tail1234", "bucket"):
        assert secret not in said


def test_the_address_is_printed_only_when_asked_for(cloud) -> None:
    done = cloud.run("--show-address", "start")
    assert done.returncode == 0 and f"site: {ADDRESS}" in done.stdout
    assert INSTANCE not in done.stdout + done.stderr


def test_a_box_it_started_for_nothing_is_stopped_again(cloud) -> None:
    (cloud.dir / "fails-start").touch()
    (cloud.dir / "say-start").write_text("Test 7 of 11: the database is this run's ... FAIL\n")

    done = cloud.run("start")

    assert done.returncode != 0 and "the database is this run's ... FAIL" in done.stdout
    assert "stop-instances" in cloud.calls()

    # ...but not one that ran already
    (cloud.dir / "calls.log").unlink()
    (cloud.dir / "state").write_text("running")
    assert cloud.run("start").returncode != 0
    assert "stop-instances" not in cloud.calls() and "start-instances" not in cloud.calls()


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
def test_aws_refusals_are_said_plainly(cloud, trouble, says) -> None:
    (cloud.dir / trouble).touch()
    done = cloud.run("start")
    assert done.returncode != 0 and says in done.stderr
    assert INSTANCE not in done.stdout + done.stderr


def test_status_never_starts_the_box(cloud) -> None:
    done = cloud.run("status")
    assert done.returncode == 0 and done.stdout == "box: stopped\n"
    assert cloud.asked() == [] and "start-instances" not in cloud.calls()


def test_sim_waits_for_the_simulation_and_prints_its_summary(cloud) -> None:
    (cloud.dir / "statuses").write_text(
        "simulation: scorecard running since 5:00 PM UTC\n"
        "simulation: scorecard ended, exit 0; sent: cloud-x/sims/scorecard-1\n"
    )
    (cloud.dir / "say-summary").write_text("# Scorecard: cloud-x\n38 of 38\n")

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


def test_what_aws_lite_signs_is_aws_s_own_published_example() -> None:
    """AWS's worked example of Signature Version 4 (docs.aws.amazon.com, General Reference,
    "Examples of how to derive a signing key"): the key and the date are the page's."""
    sys.path.insert(0, str(REPO / "scripts" / "cloud"))
    import aws_lite

    k = b"AWS4wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY"
    for part in ("20120215", "us-east-1", "iam", "aws4_request"):
        k = aws_lite._hmac(k, part)
    assert k.hex() == "f4780e2d9f65fa895f9c67b32ce1baf0b0d8a43505a000a1a9e090d414db404d"


def test_aws_lite_signs_as_botocore_does() -> None:
    auth = pytest.importorskip("botocore.auth")
    from botocore.awsrequest import AWSRequest
    from botocore.credentials import Credentials

    sys.path.insert(0, str(REPO / "scripts" / "cloud"))
    import aws_lite

    for words, opts in (
        (["ec2", "describe-instances"], {"instance-ids": INSTANCE}),
        (
            ["ssm", "send-command"],
            {
                "instance-ids": INSTANCE,
                "document-name": "RouteMaker-TestBox",
                "comment": "RouteMaker test box",
                "parameters": '{"Action": ["status"]}',
            },
        ),
        (["ssm", "get-command-invocation"], {"instance-id": INSTANCE, "command-id": "c"}),
    ):
        for token in (None, "a-token"):
            service, body, headers = aws_lite.request(words, opts)
            host = f"{service}.us-east-1.amazonaws.com"
            theirs = AWSRequest("POST", f"https://{host}/", headers=dict(headers), data=body)
            auth.SigV4Auth(
                Credentials("AKIDEXAMPLE", "secret/key", token), service, "us-east-1"
            ).add_auth(theirs)
            stamp = theirs.headers["X-Amz-Date"]
            ours = aws_lite.signed_headers(
                host=host,
                region="us-east-1",
                service=service,
                body=body,
                headers=headers,
                key="AKIDEXAMPLE",
                secret="secret/key",
                token=token,
                now=dt.datetime.strptime(stamp, "%Y%m%dT%H%M%SZ"),
            )
            assert ours["authorization"] == theirs.headers["Authorization"]


def test_aws_lite_reads_the_answers_and_hides_the_errors_words() -> None:
    sys.path.insert(0, str(REPO / "scripts" / "cloud"))
    import aws_lite

    xml = "<r><instanceState><code>80</code><name>stopped</name></instanceState></r>"
    assert aws_lite.answer(["ec2", "describe-instances"], xml) == "stopped"
    got = json.dumps({"Status": "Success", "StandardOutputContent": "a\nb"})
    assert aws_lite.answer(["ssm", "get-command-invocation"], got) == "Success\ta\nb"
    # No key and no CLI: it says so, and asks nobody.
    done = subprocess.run(
        [
            sys.executable,
            "-I",
            str(REPO / "scripts/cloud/aws_lite.py"),
            *("--region", "us-east-1", "ec2", "describe-instances", "--instance-ids", INSTANCE),
        ],
        env={"PATH": os.environ["PATH"]},
        capture_output=True,
        text=True,
    )
    assert done.returncode == 253 and "no AWS key" in done.stderr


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
