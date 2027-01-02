"""A rehearsal of a whole cloud launch, offline, against a strict fake of AWS.

scripts/cloud/launch.sh runs end to end with the real send-inputs.sh, against
tests/fakes/strict_aws.py: a fake `aws` that refuses what AWS refuses (the launcher key's IAM
policy as docs/OPERATIONS.md gives it, the 100-character SSM comment, S3's 5 MiB smallest
part, instances in their own region). Home's database, git and sudo are stand-ins, and so is
import-result.sh (it has its own tests). Last night's launch failed on a call the key could
not make, an over-long comment and a resumed upload: each is a case here.

Every run is checked for the owner's format too: numbered tests first, one
"ALL Y TESTS PASSED. You can walk away." after the last of them, and a last line that says
PASSED or FAILED and names the log.

Nothing here reaches AWS. The account, bucket and instance ids are placeholders.
"""

from __future__ import annotations

import importlib.util
import json
import os
import queue
import re
import shlex
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
LAUNCH = REPO / "scripts" / "cloud" / "launch.sh"
STRICT = REPO / "tests" / "fakes" / "strict_aws.py"
SPOT = "i-0aaaaaaaaaaaaaaaa"
ONDEMAND = "i-0bbbbbbbbbbbbbbbb"
OTHER = "i-0ccccccccccccccc0"
COMMIT = "c" * 40
URL = "s3://bucket/rebuild-checkpoints/transfer/cloud-20261223-rehearsal"
MIB = 1024 * 1024

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("python3") is None, reason="needs bash"
)

_spec = importlib.util.spec_from_file_location("strict_aws", STRICT)
strict_aws = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(strict_aws)

# --- home's stand-ins --------------------------------------------------------------------------

FAKE_GIT = f"""#!/usr/bin/env bash
case "$*" in
  *rev-parse*) echo {COMMIT} ;;
  *"branch -r --contains"*) echo "  origin/main" ;;
esac
exit 0
"""

# psql through compose: no live map yet, and a ratings fingerprint.
FAKE_DOCKER = r"""#!/usr/bin/env bash
case "$*" in
  *to_regclass*) echo f ;;
  *psql*) echo fingerprint-1 ;;
esac
exit 0
"""

FAKE_SHIP_DB = r"""#!/usr/bin/env bash
while [ $# -gt 0 ]; do [ "$1" = --stage ] && stage=$2; shift; done
mkdir -p "$stage/db" && echo "stripped dump" >"$stage/db/routemaker.dump"
"""

# sudo: -v and -n -v answer yes; anything else runs unprivileged.
FAKE_SUDO = r"""#!/usr/bin/env bash
printf 'sudo %s\n' "$*" >>"$HOME/sudo.log"
while [ $# -gt 0 ]; do case "$1" in -v | -n) shift ;; -*) shift ;; *) break ;; esac; done
[ $# -eq 0 ] || exec "$@"
"""

FAKE_IMPORT = r"""#!/usr/bin/env bash
printf 'import-result.sh %s\n' "$*" >>"$HOME/import.log"
echo "import-result: installed. Nothing served has changed."
"""


@pytest.fixture
def world(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (
        ("git", FAKE_GIT),
        ("docker", FAKE_DOCKER),
        ("ship-db", FAKE_SHIP_DB),
        ("sudo", FAKE_SUDO),
        ("import-result.sh", FAKE_IMPORT),
    ):
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    aws_dir = tmp_path / "aws"
    strict_aws.make_world(
        aws_dir,
        instances={SPOT: {}, ONDEMAND: {}, OTHER: {}},
        policy_instances={"instance-id": SPOT, "on-demand-instance-id": ONDEMAND},
    )
    home = tmp_path / "home"
    home.mkdir()
    live = tmp_path / "live"
    live.mkdir()
    data = tmp_path / "data"
    (live / ".env").write_text(f"DATA_ROOT={data}\nPGUSER=routemaker\n")
    for part in ("reference", "elevation", "extracts"):
        (data / part).mkdir(parents=True)
    ref = data / "reference"
    (ref / "agency-lts.json").write_text(
        '[{"agency": "moco"}, {"agency": "ddot"}, {"agency": "mdot-sha"}]'
    )
    (ref / "scenic.json").write_text('[{"source":"moco-rustic"},{"source":"md-byways"}]')
    (ref / "bikeshare-trips.json").write_text('{"stations":[],"pairs":[],"days":1}')
    # Big enough for three 5 MiB parts (the last one short), so it goes up in parts.
    (data / "elevation" / "tiles.bin").write_bytes(os.urandom(11 * MIB))
    (data / "extracts" / "area.osm.pbf").write_bytes(b"pbf")
    env = {
        **os.environ,
        "HOME": str(home),
        "STRICT_AWS_DIR": str(aws_dir),
        "CLOUD_AWS": str(STRICT),
        "CLOUD_GIT": str(bin_dir / "git"),
        "CLOUD_DOCKER": str(bin_dir / "docker"),
        "CLOUD_SHIP_DATA": str(bin_dir / "ship-db"),
        "CLOUD_SUDO": str(bin_dir / "sudo"),
        "CLOUD_IMPORT": str(bin_dir / "import-result.sh"),
        "CLOUD_INSTANCE_ID": SPOT,
        "CLOUD_ONDEMAND_INSTANCE_ID": ONDEMAND,
        "CLOUD_SEND_PART_BYTES": str(5 * MIB),
        "CLOUD_SEND_TRIES": "2",
        "CLOUD_SEND_BACKOFF_S": "0",
        "CLOUD_LAUNCH_POLL_S": "0",
        "CLOUD_LAUNCH_START_POLL_S": "0",
        "CLOUD_LAUNCH_START_WAIT_S": "5",
        "CLOUD_LAUNCH_RESUME_WAIT_S": "0",
        "CLOUD_LAUNCH_TRIES": "2",
        "CLOUD_LAUNCH_BACKOFF_S": "0",
        "CLOUD_LAUNCH_PREFLIGHT_WAIT_S": "5",
        "CLOUD_LAUNCH_CONFIRM_S": "0",
        "CLOUD_LAUNCH_MARKER": str(tmp_path / "box" / "current"),
        "CLOUD_LAUNCH_IDLE_ROOT": str(tmp_path / "box" / "root"),
    }
    for key in (
        "CLOUD_BUCKET",
        "CLOUD_PREFIX",
        "CLOUD_PROFILE",
        "CLOUD_BOX",
        "CLOUD_BOX_REGION",
        "CLOUD_BUCKET_REGION",
        "CLOUD_LAUNCH_TIMEOUT_S",
        "CLOUD_RUNS",
        "SF_LOG",
        "AWS_REGION",
        "AWS_DEFAULT_REGION",
        "AWS_PROFILE",
    ):
        env.pop(key, None)

    class World:
        root = tmp_path
        dir = aws_dir

        def __init__(self) -> None:
            self.env = env
            self.live = live

        def launch(self, *args: str, timeout: int = 180) -> subprocess.CompletedProcess:
            return subprocess.run(
                ["bash", str(LAUNCH), "--live-dir", str(live), *args],
                env=env,
                cwd=tmp_path,
                capture_output=True,
                text=True,
                timeout=timeout,
            )

        def aws(self, *args: str) -> subprocess.CompletedProcess:
            return subprocess.run([str(STRICT), *args], env=env, capture_output=True, timeout=30)

        def state(self) -> dict:
            return json.loads((aws_dir / "world.json").read_text())

        def set_box(self, **box) -> None:
            w = self.state()
            w["box"].update(box)
            (aws_dir / "world.json").write_text(json.dumps(w))

        def log(self, name: str) -> str:
            path = aws_dir / name
            return path.read_text() if path.exists() else ""

        def calls(self) -> list[list[str]]:
            return [json.loads(line) for line in self.log("calls.log").splitlines()]

        def ops(self) -> list[str]:
            return [strict_aws.operation(argv) for argv in self.calls()]

        def obj(self, url: str) -> Path:
            return aws_dir / "s3" / url[len("s3://") :]

    return World()


# --- the owner's format --------------------------------------------------------------------------

TEST_LINE = re.compile(r"^Test (\d+) of (\d+): .+ \.\.\. (PASS|FAIL|SKIPPED \(.+\))$")


def numbered_lines(done: subprocess.CompletedProcess) -> list[tuple[int, int, str]]:
    lines = done.stdout.splitlines() + done.stderr.splitlines()
    return [(int(m[1]), int(m[2]), m[3]) for m in map(TEST_LINE.match, lines) if m]


def format_problems(done: subprocess.CompletedProcess) -> list[str]:
    """What breaks the owner's format. Each script's numbered tests (launch.sh's, then those of
    send-inputs.sh, which it runs) are numbered 1..n with one total and no gap, with at most one
    FAIL, the last; all Y of them when the run passed. The last line says PASSED (stdout) or
    FAILED (stderr) and names a log that exists."""
    problems = []
    seen = numbered_lines(done)
    if not seen:
        return ["no numbered tests"]
    # One run of tests per script, told apart by their totals (a FAIL is on stderr, read after
    # stdout here, so it joins the run it continues).
    runs: list[list[tuple[int, int, str]]] = []
    for line in seen:
        n, y, _ = line
        open_run = next((r for r in runs if r[-1][1] == y and r[-1][0] == n - 1), None)
        if open_run is None:
            runs.append([line])
        else:
            open_run.append(line)
    for run in runs:
        numbers = [n for n, _, _ in run]
        if numbers != list(range(1, len(run) + 1)):
            problems.append(f"tests not numbered 1..n in order: {numbers}")
        totals = {y for _, y, _ in run}
        if len(totals) != 1:
            problems.append(f"more than one total: {sorted(totals)}")
        fails = [n for n, _, r in run if r == "FAIL"]
        if fails and fails != [run[-1][0]]:
            problems.append(f"a FAIL that is not the last test: {fails}")
        if done.returncode == 0 and (fails or len(run) != max(totals)):
            problems.append(f"a passed run ran {len(run)} of {max(totals)} tests")
    stream = done.stdout if done.returncode == 0 else done.stderr
    last = stream.rstrip("\n").splitlines()[-1] if stream.strip() else ""
    word = "PASSED" if done.returncode == 0 else "FAILED"
    m = re.fullmatch(rf"launch: {word}\. Log: (\S+)", last)
    if not m:
        problems.append(f"last line is not 'launch: {word}. Log: ...': {last!r}")
    elif not Path(m[1]).is_file():
        problems.append(f"the log {m[1]} is not there")
    return problems


def walk_away_problems(done: subprocess.CompletedProcess) -> list[str]:
    """'ALL Y TESTS PASSED. You can walk away.' once, after the last numbered test, Y its total."""
    out = done.stdout.splitlines()
    seen = [n for n in numbered_lines(done)]
    firsts = [i for i, (n, _, _) in enumerate(seen) if n == 1]
    y = seen[firsts[0]][1] if seen else 0  # launch.sh's own total
    want = f"ALL {y} TESTS PASSED. You can walk away."
    at = [i for i, line in enumerate(out) if line == want]
    if len(at) != 1:
        return [f"{want!r} printed {len(at)} times"]
    last_test = max(i for i, line in enumerate(out) if TEST_LINE.match(line))
    if at[0] < last_test:
        return [f"{want!r} comes before the last numbered test"]
    if any("walk away" in line.lower() for i, line in enumerate(out) if i != at[0]):
        return ["another line also says walk away"]
    return []


def assert_clean(world) -> None:
    assert world.log("violations.log") == "", world.log("violations.log")
    assert world.log("unmodelled.log") == "", world.log("unmodelled.log")


# --- the fake itself: it refuses what AWS refuses -------------------------------------------------


def test_the_policy_is_read_from_operations_md() -> None:
    policy = strict_aws.launcher_policy()
    actions = {a for st in policy["Statement"] for a in strict_aws._listify(st["Action"])}
    assert {"ec2:StartInstances", "ssm:SendCommand", "s3:PutObject", "s3:ListBucket"} <= actions


def test_the_policy_must_be_there_to_be_read() -> None:
    with pytest.raises(LookupError):
        strict_aws.launcher_policy("# no policy here\n")


def test_an_ssm_comment_over_100_characters_is_refused(world) -> None:
    world.aws("ec2", "start-instances", "--region", "us-east-1", "--instance-ids", SPOT)
    world.aws("ec2", "describe-instances", "--region", "us-east-1", "--instance-ids", SPOT)
    base = [
        "ssm",
        "send-command",
        "--region",
        "us-east-1",
        "--instance-ids",
        SPOT,
        "--document-name",
        "AWS-RunShellScript",
        "--parameters",
        '{"commands":["true"]}',
    ]
    assert world.aws(*base, "--comment", "x" * 100).returncode == 0
    refused = world.aws(*base, "--comment", "x" * 101)
    assert refused.returncode == 254
    assert b"ValidationException" in refused.stderr
    assert "ValidationException" in world.log("violations.log")


def test_calls_outside_the_keys_policy_are_refused(world) -> None:
    assert (
        world.aws("s3api", "head-bucket", "--bucket", "bucket", "--region", "us-west-2").returncode
        == 254
    )
    assert world.aws("s3", "ls", "s3://bucket/", "--region", "us-west-2").returncode == 254
    assert world.aws("s3", "ls", "s3://bucket/other/", "--region", "us-west-2").returncode == 254
    # Under rebuild-checkpoints/ a listing is allowed: an empty one is exit 1, as the CLI's.
    assert world.aws("s3", "ls", URL + "/in/", "--region", "us-west-2").returncode == 1
    assert world.aws("s3", "cp", "-", "s3://bucket/elsewhere/x").returncode == 1
    assert "AccessDenied" in world.log("violations.log")


def test_ec2_dry_run_says_whether_the_key_may_start_and_stop_the_box(world) -> None:
    for op in ("start-instances", "stop-instances"):
        ok = world.aws("ec2", op, "--dry-run", "--region", "us-east-1", "--instance-ids", ONDEMAND)
        assert ok.returncode == 254 and b"DryRunOperation" in ok.stderr
        no = world.aws("ec2", op, "--dry-run", "--region", "us-east-1", "--instance-ids", OTHER)
        assert no.returncode == 254 and b"UnauthorizedOperation" in no.stderr
    elsewhere = world.aws("ec2", "start-instances", "--region", "us-west-2", "--instance-ids", SPOT)
    assert b"InvalidInstanceID.NotFound" in elsewhere.stderr
    assert world.state()["instances"][SPOT]["state"] == "stopped"


def _multipart(world, sizes: list[int]) -> subprocess.CompletedProcess:
    key = "rebuild-checkpoints/transfer/x/in/big.tar"
    common = ["--bucket", "bucket", "--key", key, "--region", "us-west-2"]
    uid = (
        world.aws(
            "s3api", "create-multipart-upload", *common, "--query", "UploadId", "--output", "text"
        )
        .stdout.decode()
        .strip()
    )
    parts = []
    for n, size in enumerate(sizes, 1):
        body = world.root / f"part{n}"
        body.write_bytes(b"x" * size)
        etag = world.aws(
            "s3api",
            "upload-part",
            *common,
            "--upload-id",
            uid,
            "--part-number",
            str(n),
            "--body",
            str(body),
            "--query",
            "ETag",
            "--output",
            "text",
        )
        parts.append({"PartNumber": n, "ETag": etag.stdout.decode().strip()})
    spec = world.root / "parts.json"
    spec.write_text(json.dumps({"Parts": parts}))
    return world.aws(
        "s3api",
        "complete-multipart-upload",
        *common,
        "--upload-id",
        uid,
        "--multipart-upload",
        f"file://{spec}",
    )


def test_a_multipart_part_under_5_mib_but_the_last_is_refused_at_the_finish(world) -> None:
    small = _multipart(world, [4096, 4096, 10])
    assert small.returncode == 254 and b"EntityTooSmall" in small.stderr
    assert _multipart(world, [5 * MIB, 10]).returncode == 0


def test_a_copy_inside_the_bucket_needs_copy_props_none(world) -> None:
    src, dst = URL + "/in/a", URL + "-2/in/a"
    put = subprocess.run(
        [str(STRICT), "s3", "cp", "-", src], input=b"a", env=world.env, capture_output=True
    )
    assert put.returncode == 0
    assert world.aws("s3", "cp", src, dst).returncode == 1
    assert "GetObjectTagging" in world.log("violations.log")
    assert world.aws("s3", "cp", src, dst, "--copy-props", "none").returncode == 0
    assert world.obj(dst).read_text() == "a"


def test_an_offline_call_has_no_answer(world) -> None:
    (world.dir / "offline").touch()
    gone = world.aws("ec2", "describe-instances", "--region", "us-east-1", "--instance-ids", SPOT)
    assert gone.returncode == 255 and b"Could not connect" in gone.stderr


# --- the launch, end to end -----------------------------------------------------------------------


def test_a_launch_runs_end_to_end_within_the_keys_policy(world) -> None:
    done = world.launch(URL)
    assert done.returncode == 0, done.stderr[-3000:]
    assert format_problems(done) == []
    assert_clean(world)
    # The inputs arrived whole, the big one in parts; the result came back; the box is stopped.
    stage = Path(world.env["HOME"]) / "cloud-runs" / "cloud-20261223-rehearsal" / "in"
    for name in (
        "db.tar",
        "reference.tar",
        "elevation.tar",
        "extracts.tar",
        "MANIFEST.txt",
        "SHA256SUMS",
    ):
        assert world.obj(f"{URL}/in/{name}").read_bytes() == (stage / name).read_bytes(), name
    assert "elevation.tar 3" in world.log("parts.log")
    assert world.obj(f"{URL}/out/SHA256SUMS").is_file()
    assert world.state()["instances"][SPOT]["state"] in ("stopped", "stopping")
    assert "import-result.sh" in (Path(world.env["HOME"]) / "import.log").read_text()


def test_the_longest_run_name_with_every_box_option_stays_within_ssms_limits(world) -> None:
    long_url = "s3://bucket/rebuild-checkpoints/transfer/cloud-20261223-map-" + "x" * 44
    done = world.launch("--census", "--beta", "--contours", "--box", "on-demand", long_url)
    assert done.returncode == 0, done.stderr[-3000:]
    assert_clean(world)
    sizes = world.log("ssm-sizes.log")
    assert max(int(n) for n in re.findall(r"comment_len=(\d+)", sizes)) <= 100
    assert world.state()["instances"][SPOT]["state"] == "stopped"  # the spot box untouched
    assert all(SPOT not in " ".join(c) for c in world.calls() if "start-instances" in c)


def test_a_wifi_drop_mid_upload_fails_before_the_box_and_the_printed_command_resumes(world) -> None:
    (world.dir / "drop_after_parts").write_text("1")  # the Wi-Fi drops after one part arrives
    first = world.launch(URL)
    assert first.returncode != 0
    assert format_problems(first) == []
    assert "rebuild" not in [c["kind"] for c in world.state()["commands"].values()]
    assert world.state()["instances"][SPOT]["state"] in ("stopped", "stopping")
    m = re.search(r"Carry on with: (scripts/cloud/launch\.sh .+)$", first.stderr, re.M)
    assert m, first.stderr[-3000:]
    assert "--no-send" not in m[1]
    sent_before = world.log("parts.log").splitlines()
    assert [line.split()[1] for line in sent_before if "elevation.tar" in line] == ["1"]

    (world.dir / "offline").unlink()  # the Wi-Fi is back: run what it printed
    args = shlex.split(m[1])[1:]
    again = subprocess.run(
        ["bash", str(LAUNCH), *args],
        env=world.env,
        cwd=world.root,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert again.returncode == 0, again.stderr[-3000:]
    assert format_problems(again) == []
    assert_clean(world)
    parts = [
        line.split()[1] for line in world.log("parts.log").splitlines() if "elevation.tar" in line
    ]
    assert parts == ["1", "2", "3"], "a part was sent twice, or one is missing"
    stage = Path(world.env["HOME"]) / "cloud-runs" / "cloud-20261223-rehearsal" / "in"
    assert (
        world.obj(f"{URL}/in/elevation.tar").read_bytes() == (stage / "elevation.tar").read_bytes()
    )
    assert world.obj(f"{URL}/out/SHA256SUMS").is_file()


def test_a_failed_rebuild_ends_failed_with_the_box_stopped(world) -> None:
    world.set_box(rebuild="fail")
    done = world.launch("--keep-resuming", "0", URL)
    assert done.returncode != 0
    assert format_problems(done) == []
    assert_clean(world)
    assert world.state()["instances"][SPOT]["state"] in ("stopped", "stopping")
    assert "--refire" in done.stderr


def test_walk_away_is_said_once_after_the_last_numbered_test(world) -> None:
    done = world.launch(URL)
    assert done.returncode == 0, done.stderr[-3000:]
    assert walk_away_problems(done) == []


def test_the_box_preflight_runs_before_the_rebuild_is_fired(world) -> None:
    done = world.launch(URL)
    assert done.returncode == 0, done.stderr[-3000:]
    kinds = [c["kind"] for c in world.state()["commands"].values()]
    assert "preflight" in kinds and kinds.index("preflight") < kinds.index("rebuild")


def test_a_failing_box_preflight_is_a_numbered_fail_and_nothing_is_fired(world) -> None:
    world.set_box(
        preflight_ok=False,
        preflight_stdout="Test 1 of 1: room on the box ... FAIL: 96% projected, 80% allowed\n",
    )
    done = world.launch("--keep-resuming", "0", URL)
    assert done.returncode != 0
    assert format_problems(done) == []
    assert "FAIL" in [r for _, _, r in numbered_lines(done)]
    assert "rebuild" not in [c["kind"] for c in world.state()["commands"].values()]
    assert world.state()["instances"][SPOT]["state"] in ("stopped", "stopping")


def test_a_box_the_key_may_not_start_fails_a_numbered_test_before_any_upload(world) -> None:
    w = world.state()
    w["policy_vars"]["instance-id"] = OTHER  # the policy names another box
    (world.dir / "world.json").write_text(json.dumps(w))
    done = world.launch("--keep-resuming", "0", URL)
    assert done.returncode != 0
    assert format_problems(done) == []
    assert "FAIL" in [r for _, _, r in numbered_lines(done)]
    assert not {"s3api upload-part", "s3api create-multipart-upload"} & set(world.ops())
    copies = [argv for argv in world.calls() if strict_aws.operation(argv) == "s3 cp"]
    assert all("-" in argv for argv in copies), "only reads to the screen (the queue's record)"


def test_closing_the_window_after_the_hand_off_leaves_the_box_running(world) -> None:
    world.set_box(rebuild_steps=10**9)  # the rebuild runs on
    proc = subprocess.Popen(
        ["bash", str(LAUNCH), "--live-dir", str(world.live), URL],
        env=world.env,
        cwd=world.root,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        start_new_session=True,
    )
    lines: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: [lines.put(x) for x in proc.stdout], daemon=True).start()
    deadline = time.monotonic() + 120
    try:
        while True:
            line = lines.get(timeout=max(0.1, deadline - time.monotonic()))
            if "walk away" in line.lower():
                break
        # The window closes: the launcher is hung up on (only it, so whether its output's tee
        # dies first, a race in a real window too, does not decide the test).
        os.kill(proc.pid, signal.SIGHUP)
        proc.wait(timeout=60)
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
    assert world.state()["instances"][SPOT]["state"] == "running"
    stops = [c for c in world.calls() if "stop-instances" in c and "--dry-run" not in c]
    assert stops == [], "the launcher stopped the box after the hand-off"


def test_a_restamp_copies_an_old_runs_inputs_inside_the_bucket_within_the_keys_policy(
    world,
) -> None:
    """send-inputs.sh --restamp (launch.sh --no-send then builds it): a copy inside S3 with
    --copy-props none, which the launcher's key may make, and a new MANIFEST and SHA256SUMS."""
    assert world.launch(URL).returncode == 0
    new = URL + "-again"
    done = subprocess.run(
        ["bash", str(REPO / "scripts" / "cloud" / "send-inputs.sh"), "--live-dir", str(world.live),
         "--restamp", "cloud-20261223-rehearsal", new],
        env=world.env, cwd=world.root, capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    assert_clean(world)
    assert world.obj(f"{new}/in/db.tar").read_bytes() == world.obj(f"{URL}/in/db.tar").read_bytes()
    manifest = world.obj(f"{new}/in/MANIFEST.txt").read_text()
    assert "run=cloud-20261223-rehearsal-again" in manifest
    assert "restamped_from=cloud-20261223-rehearsal" in manifest
    assert any("--copy-props" in c for c in world.calls())
