#!/usr/bin/env python3
"""A strict fake `aws` for the cloud scripts' tests: it enforces what AWS enforces.

The other fakes (tests/test_cloud_launch.py, tests/test_cloud_scripts.py) answer what the
scripts' authors believed AWS does. This one refuses what AWS refuses, so a call that would
fail for real fails here too, offline, in CI:

- the launcher key's IAM policy, read from the JSON block under "The IAM user's permissions"
  in docs/OPERATIONS.md (a call the policy does not allow is AccessDenied /
  UnauthorizedOperation, exit 254), with its placeholders (<account>, <instance-id>,
  <on-demand-instance-id>, <bucket>) taken from the world below;
- instance scope: EC2 and SSM calls reach only the world's instances, in their own region;
- SSM: a --comment of 100 characters at most, --parameters as JSON;
- S3: keys of 1,024 bytes at most; multipart parts numbered 1 to 10000, at most 5 GiB, each
  at least 5 MiB except the last, listed in order at the finish, with the ETag and SHA-256
  S3 gave them; a part's --checksum-sha256 checked on arrival;
- S3 to S3 copies (`s3 cp`, `s3 sync`): CopyObject takes 5 GiB at most, so the two high-level
  commands copy a larger object in parts (each logged in copies.log), which needs
  s3:AbortMultipartUpload too; each object keeps its storage class and a CRC64NVME (a stand-in
  sum here) of the bytes stored, which HeadObject gives only with --checksum-mode ENABLED.
  STATE/damage_copies (JSON, {the key's end: how many times}) changes a byte of a copy;
- EC2 --dry-run: DryRunOperation when allowed, UnauthorizedOperation when not (both 254);
- the network: STATE/offline makes every call exit 255 ("Could not connect"), as a dropped
  Wi-Fi does; STATE/drop_after_parts=N drops it after N more upload-part calls.

A call it does not model exits 252 with "strict-aws: not modelled" (and is logged in
unmodelled.log): extend the fake rather than loosen a test. Every call is logged in calls.log
(one JSON list per line) and every refusal in violations.log.

The world is STATE/world.json (write it with make_world): the bucket and its region, the
instances (id, region, state, shutdown behaviour), the account, and how the box behaves
(how many polls a rebuild takes, whether it fails, what its preflight prints). S3 lives in
STATE/s3/<bucket>/<key>, each object's metadata beside it in STATE/s3meta/.

The box is simulated, not run: a SendCommand's script is decoded (base64 and gzip, as
launch.sh sends it) and recognised as the rebuild (box-rebuild.sh), its preflight
(--preflight-only) or a check of box-rebuild.sh's lock (.box-rebuild.lock), which is run for
real with bash against the box's files kept in STATE/box/<instance>/ (the lock, a proc/locks
that holds it while a rebuild runs, the run's state/fire.done once its job is fired); any other
command succeeds with no output. A rebuild advances one step per call made while its box
runs; at its end it uploads RUN_URL/out/SHA256SUMS (or, failing, RUN_URL/failed/) and powers
the box off, as box-rebuild.sh does. On each step it writes RUN_URL/status.txt.

STRICT_AWS_POLICY names the heading in OPERATIONS.md whose policy applies, in place of the
launcher's: "**The role:**" for what the box itself runs.

Exit codes as the AWS CLI v2's: 254 a service error, 255 no connection, 252 a usage error,
1 an `s3` command that failed (cp, rm) or listed nothing (ls). STATE is $STRICT_AWS_DIR.
"""

from __future__ import annotations

import base64
import fcntl
import fnmatch
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OPERATIONS = REPO / "docs" / "OPERATIONS.md"
MIN_PART = 5 * 1024 * 1024
MAX_PART = 5 * 1024**3
FLAGS = {
    "--dry-run",
    "--no-dry-run",
    "--only-show-errors",
    "--recursive",
    "--no-cli-pager",
    "--quiet",
    "--no-paginate",
    "--debug",
    "--human-readable",
    "--summarize",
    "--no-progress",
}


# --- the world ------------------------------------------------------------------------------


def make_world(
    state: Path,
    *,
    bucket: str = "bucket",
    bucket_region: str = "us-west-2",
    account: str = "000000000000",
    instances: dict | None = None,
    policy_instances: dict | None = None,
    box: dict | None = None,
) -> Path:
    """Write STATE/world.json. instances: {id: {"region", "state", "shutdown"}};
    policy_instances: the ids the policy's <instance-id> and <on-demand-instance-id> stand for
    (default: the instances given, in order); box: rebuild_steps (6), rebuild ("success" or
    "fail"), preflight_ok (True: box-rebuild.sh --preflight-only exits 0), preflight_stdout
    (its output), start_error (an EC2 error code start-instances answers)."""
    state.mkdir(parents=True, exist_ok=True)
    instances = instances or {"i-0aaaaaaaaaaaaaaaa": {}}
    for spec in instances.values():
        spec.setdefault("region", "us-east-1")
        spec.setdefault("state", "stopped")
        spec.setdefault("shutdown", "stop")
    if policy_instances is None:
        ids = list(instances)
        policy_instances = {"instance-id": ids[0]}
        if len(ids) > 1:
            policy_instances["on-demand-instance-id"] = ids[1]
    world = {
        "bucket": bucket,
        "bucket_region": bucket_region,
        "account": account,
        "instances": instances,
        "policy_vars": {"account": account, "bucket": bucket, **policy_instances},
        "box": {"rebuild_steps": 6, "rebuild": "success", **(box or {})},
        "commands": {},
    }
    path = state / "world.json"
    path.write_text(json.dumps(world, indent=1))
    return path


# --- the policy -----------------------------------------------------------------------------


LAUNCHER = "**The IAM user's permissions**"


def launcher_policy(text: str | None = None, heading: str = LAUNCHER) -> dict:
    """The launcher's IAM policy: the first ```json block after "The IAM user's permissions" (or
    after another heading, for another signed-in identity)."""
    text = OPERATIONS.read_text() if text is None else text
    at = text.find(heading)
    if at < 0:
        raise LookupError(f"docs/OPERATIONS.md has no {heading.strip('*:')!r}")
    m = re.search(r"```json\n(.*?)```", text[at:], re.S)
    if not m:
        raise LookupError(f"no ```json block after {heading.strip('*:')!r}")
    return json.loads(m.group(1))


def _listify(v):
    return v if isinstance(v, list) else [v]


def allowed(policy: dict, action: str, resource: str, context: dict, pvars: dict) -> bool:
    """Whether an Allow statement covers this action on this resource (no Deny is modelled:
    the policy has none). Conditions: StringLike and StringEquals; a key the request lacks
    fails its condition, as in IAM."""
    for st in policy["Statement"]:
        if st.get("Effect") != "Allow":
            continue
        if not any(fnmatch.fnmatchcase(action.lower(), a.lower()) for a in _listify(st["Action"])):
            continue
        res = []
        for r in _listify(st["Resource"]):
            for name in re.findall(r"<([a-z-]+)>", r):
                if name not in pvars:
                    raise LookupError(f"the policy's <{name}> has no value in the fake's world")
                r = r.replace(f"<{name}>", pvars[name])
            res.append(r)
        if not any(fnmatch.fnmatchcase(resource, r) for r in res):
            continue
        ok = True
        for op, conds in st.get("Condition", {}).items():
            for key, want in conds.items():
                got = context.get(key)
                if got is None or op not in ("StringLike", "StringEquals"):
                    ok = False
                    continue
                match = fnmatch.fnmatchcase if op == "StringLike" else (lambda a, b: a == b)
                ok = ok and any(match(got, w) for w in _listify(want))
        if ok:
            return True
    return False


def crc_of(path: Path) -> str:
    """A stand-in for S3's CRC64NVME of the stored bytes. Past 64 MiB (a test's sparse file) only
    the size, the start and the end are read."""
    size = path.stat().st_size
    h = hashlib.blake2b(str(size).encode(), digest_size=8)
    with open(path, "rb") as f:
        if size <= 64 * 1024 * 1024:
            h.update(f.read())
        else:
            h.update(f.read(1024 * 1024))
            f.seek(-1024 * 1024, os.SEEK_END)
            h.update(f.read())
    return base64.b64encode(h.digest()).decode()


# --- answers --------------------------------------------------------------------------------


class Exit(Exception):
    def __init__(self, code: int, message: str = "", out: str = ""):
        super().__init__(message)
        self.code, self.message, self.out = code, message, out


def query(data, expr: str | None):
    """The --query subset the scripts use: a.b[0].c paths, [x, y] multiselects, a.b[0].[x, y]."""
    if not expr:
        return data
    expr = expr.strip()
    if expr.endswith("]") and ".[" in expr:
        path, _, many = expr.partition(".[")
        return query(query(data, path), "[" + many)
    if expr.startswith("[") and expr.endswith("]") and "," in expr:
        return [query(data, part) for part in expr[1:-1].split(",")]
    for seg in expr.split("."):
        m = re.fullmatch(r"([A-Za-z0-9_]*)((?:\[\d+\])*)", seg)
        if not m:
            raise Exit(252, f"strict-aws: --query {expr} is not modelled")
        if m.group(1):
            data = data.get(m.group(1)) if isinstance(data, dict) else None
        for idx in re.findall(r"\[(\d+)\]", m.group(2)):
            data = data[int(idx)] if isinstance(data, list) and int(idx) < len(data) else None
    return data


def render(data, output: str | None) -> str:
    if data is None and output != "text":
        return ""
    if output == "text":
        if isinstance(data, list):
            return "\t".join("None" if v is None else str(v) for v in data) + "\n"
        return ("None" if data is None else str(data)) + "\n"
    return json.dumps(data, indent=4) + "\n"


def client_error(code: str, op: str, message: str) -> Exit:
    return Exit(254, f"An error occurred ({code}) when calling the {op} operation: {message}")


# --- the call -------------------------------------------------------------------------------


class Call:
    def __init__(self, argv: list[str], state: Path):
        self.argv, self.state = argv, state
        self.opts: dict[str, str] = {}
        self.flags: set[str] = set()
        self.pos: list[str] = []
        self.excludes: list[str] = []
        i = 0
        while i < len(argv):
            a = argv[i]
            if a in FLAGS:
                self.flags.add(a)
            elif a.startswith("--"):
                if i + 1 >= len(argv):
                    raise Exit(252, f"aws: error: argument {a}: expected one argument")
                self.opts[a] = argv[i + 1]
                if a == "--exclude":
                    self.excludes.append(argv[i + 1])
                i += 1
            else:
                self.pos.append(a)
            i += 1
        if len(self.pos) < 2:
            raise Exit(252, "aws: error: the following arguments are required: command, operation")
        self.svc, self.op, self.args = self.pos[0], self.pos[1], self.pos[2:]
        self.region = (
            self.opts.get("--region")
            or os.environ.get("AWS_REGION")
            or os.environ.get("AWS_DEFAULT_REGION")
        )
        self.world = json.loads((state / "world.json").read_text())
        self.policy = launcher_policy(heading=os.environ.get("STRICT_AWS_POLICY", LAUNCHER))

    # ---- helpers
    def save(self) -> None:
        (self.state / "world.json").write_text(json.dumps(self.world, indent=1))

    def log(self, name: str, line: str) -> None:
        with open(self.state / name, "a") as f:
            f.write(line.rstrip("\n") + "\n")

    def deny(self, code: str, op: str, message: str) -> Exit:
        self.log("violations.log", f"{code}: {self.svc} {self.op}: {message}")
        return client_error(code, op, message)

    def need(self, action: str, resource: str, op: str, **context) -> None:
        if not allowed(self.policy, action, resource, context, self.world["policy_vars"]):
            raise self.deny(
                "AccessDenied",
                op,
                f"the launcher key is not authorized to perform {action} on {resource}"
                + (f" with {context}" if context else ""),
            )

    def out(self, data) -> str:
        return render(query(data, self.opts.get("--query")), self.opts.get("--output"))

    def online(self) -> None:
        if (self.state / "offline").exists():
            raise Exit(
                255, "Could not connect to the endpoint URL: the network is down (strict-aws)"
            )

    # ---- dispatch
    def run(self) -> str:
        self.log("calls.log", json.dumps(self.argv))
        self.online()
        self.tick()
        name = f"{self.svc}_{self.op}".replace("-", "_")
        handler = getattr(self, name, None)
        if handler is None:
            self.log("unmodelled.log", f"{self.svc} {self.op}")
            raise Exit(
                252,
                f"strict-aws: `aws {self.svc} {self.op}` is not modelled; "
                "extend tests/fakes/strict_aws.py",
            )
        return handler()

    # ---- the box's own time: a rebuild advances one step per call while its box runs
    def tick(self) -> None:
        for cmd in self.world["commands"].values():
            if cmd["kind"] != "rebuild" or cmd["status"] != "InProgress":
                continue
            box = self.world["instances"][cmd["instance"]]
            if box["state"] != "running":
                cmd["status"] = "Failed"  # the box stopped under it (a reclaim, a stop)
                continue
            cmd["step"] += 1
            steps = self.world["box"]["rebuild_steps"]
            run_url = cmd["run_url"]
            if run_url:
                self.put_object(
                    run_url + "/status.txt",
                    f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} "
                    f"step {cmd['step']} of {steps}: rebuilding\n".encode(),
                )
            if cmd["step"] < steps:
                continue
            if self.world["box"]["rebuild"] == "success":
                cmd["status"] = "Success"
                if run_url:
                    self.put_object(run_url + "/out/result.tar", b"result")
                    digest = hashlib.sha256(b"result").hexdigest()
                    self.put_object(run_url + "/out/SHA256SUMS", f"{digest}  result.tar\n".encode())
            else:
                cmd["status"] = "Failed"
                cmd["stdout"] = "box-rebuild: the rebuild failed (strict-aws)\n"
                if run_url:
                    self.put_object(
                        run_url + "/failed/REASON.txt", b"rebuild: the job failed (strict-aws)\n"
                    )
                    self.put_object(
                        run_url + "/failed/rebuild-20261223T000000Z.log.gz",
                        gzip.compress(b"the job failed\n"),
                    )
            box["state"] = "stopped"  # box-rebuild.sh powers the box off at its end
        self.save()
        self.sync_box_files()

    def sync_box_files(self) -> None:
        """The files on each box that tell what box-rebuild.sh is doing: its lock
        (~ubuntu/cloud-runs/.box-rebuild.lock) held in proc/locks while a rebuild runs, and
        ~ubuntu/cloud-runs/<run>/state/fire.done once its job is fired (its first step)."""
        for iid in self.world["instances"]:
            root = self.state / "box" / iid
            runs = root / "home" / "ubuntu" / "cloud-runs"
            runs.mkdir(parents=True, exist_ok=True)
            (root / "proc").mkdir(exist_ok=True)
            lock = runs / ".box-rebuild.lock"
            held = ""
            for cmd in self.world["commands"].values():
                if cmd["instance"] != iid or cmd["kind"] != "rebuild":
                    continue
                lock.touch()
                if cmd["status"] == "InProgress":
                    held = f"1: FLOCK  ADVISORY  WRITE 4242 00:2a:{lock.stat().st_ino} 0 EOF\n"
                if cmd["step"] >= 1 and cmd["run_url"]:
                    fired = runs / cmd["run_url"].rsplit("/", 1)[1] / "state"
                    fired.mkdir(parents=True, exist_ok=True)
                    (fired / "fire.done").touch()
            (root / "proc" / "locks").write_text(held)

    # ---- EC2
    def instance(self, op: str, iid: str) -> dict:
        box = self.world["instances"].get(iid)
        if box is None or box["region"] != self.region:
            raise client_error(
                "InvalidInstanceID.NotFound", op, f"The instance ID '{iid}' does not exist"
            )
        return box

    def instance_arn(self, iid: str) -> str:
        return f"arn:aws:ec2:{self.region}:{self.world['account']}:instance/{iid}"

    def ec2_describe_instances(self) -> str:
        self.need("ec2:DescribeInstances", "*", "DescribeInstances")
        shown = []
        for iid in self.opts.get("--instance-ids", "").split():
            box = self.instance("DescribeInstances", iid)
            one = {"InstanceId": iid, "State": {"Name": box["state"]}}
            if box.get("why_stopped") and box["state"] == "stopped":
                one["StateReason"] = {"Code": box["why_stopped"]}
            shown.append({"Instances": [one]})
            # the next look sees it a step on
            box["state"] = {"pending": "running", "stopping": "stopped"}.get(
                box["state"], box["state"]
            )
        self.save()
        return self.out({"Reservations": shown})

    def ec2_describe_instance_attribute(self) -> str:
        iid = self.opts.get("--instance-id", "")
        box = self.instance("DescribeInstanceAttribute", iid)
        self.need(
            "ec2:DescribeInstanceAttribute", self.instance_arn(iid), "DescribeInstanceAttribute"
        )
        attr = self.opts.get("--attribute")
        if attr != "instanceInitiatedShutdownBehavior":
            raise Exit(252, f"strict-aws: --attribute {attr} is not modelled")
        return self.out(
            {"InstanceId": iid, "InstanceInitiatedShutdownBehavior": {"Value": box["shutdown"]}}
        )

    def _start_stop(self, op: str, action: str, to: str) -> str:
        ids = self.opts.get("--instance-ids", "").split()
        for iid in ids:
            self.instance(op, iid)
            if not allowed(
                self.policy, action, self.instance_arn(iid), {}, self.world["policy_vars"]
            ):
                raise self.deny(
                    "UnauthorizedOperation",
                    op,
                    f"You are not authorized to perform this operation ({action} on {iid})",
                )
        if "--dry-run" in self.flags:
            raise client_error(
                "DryRunOperation", op, "Request would have succeeded, but DryRun flag is set."
            )
        changes = []
        for iid in ids:
            box = self.world["instances"][iid]
            before = box["state"]
            if to == "pending":
                err = self.world["box"].get("start_error")
                if err:
                    raise client_error(err, op, "strict-aws: the world refuses the start")
                if before in ("stopped",):
                    box["state"] = "pending"
                elif before == "stopping":
                    raise client_error(
                        "IncorrectInstanceState",
                        op,
                        f"The instance '{iid}' is not in a state from which it can be started.",
                    )
            else:
                if before in ("pending", "running"):
                    box["state"] = "stopping"
            changes.append(
                {
                    "InstanceId": iid,
                    "PreviousState": {"Name": before},
                    "CurrentState": {"Name": box["state"]},
                }
            )
        self.save()
        key = "StartingInstances" if to == "pending" else "StoppingInstances"
        return self.out({key: changes})

    def ec2_start_instances(self) -> str:
        return self._start_stop("StartInstances", "ec2:StartInstances", "pending")

    def ec2_stop_instances(self) -> str:
        return self._start_stop("StopInstances", "ec2:StopInstances", "stopping")

    # ---- SSM
    def ssm_describe_instance_information(self) -> str:
        self.need("ssm:DescribeInstanceInformation", "*", "DescribeInstanceInformation")
        m = re.fullmatch(r"Key=InstanceIds,Values=(\S+)", self.opts.get("--filters", ""))
        info = []
        if m:
            box = self.world["instances"].get(m.group(1))
            if box and box["region"] == self.region:
                info.append(
                    {
                        "InstanceId": m.group(1),
                        "PingStatus": "Online" if box["state"] == "running" else "ConnectionLost",
                    }
                )
        return self.out({"InstanceInformationList": info})

    def ssm_send_command(self) -> str:
        op = "SendCommand"
        comment = self.opts.get("--comment", "")
        if len(comment) > 100:
            raise self.deny(
                "ValidationException",
                op,
                f"1 validation error detected: Value '{comment}' at 'comment' failed to satisfy "
                f"constraint: Member must have length less than or equal to 100 ({len(comment)})",
            )
        doc = self.opts.get("--document-name", "")
        ids = self.opts.get("--instance-ids", "").split()
        if len(ids) != 1:
            raise Exit(252, "strict-aws: one --instance-ids only is modelled")
        iid = ids[0]
        self.need("ssm:SendCommand", self.instance_arn(iid), op)
        self.need("ssm:SendCommand", f"arn:aws:ssm:{self.region}::document/{doc}", op)
        box = self.instance(op, iid)
        if box["state"] != "running":
            raise client_error(
                "InvalidInstanceId", op, "Instances not in a valid state for account"
            )
        try:
            params = json.loads(self.opts.get("--parameters", ""))
        except ValueError:
            raise Exit(
                252, "strict-aws: --parameters must be JSON (the shorthand is not modelled)"
            ) from None
        text = "\n".join(params.get("commands", []))
        self.log(
            "ssm-sizes.log",
            f"comment_len={len(comment)} params_bytes={len(self.opts['--parameters'].encode())}",
        )
        script = decoded(text)
        cid = str(uuid.uuid4())
        cmd = {
            "instance": iid,
            "comment": comment,
            "status": "Success",
            "stdout": "",
            "stderr": "",
            "script": script,
        }
        if "--preflight-only" in script:
            b = self.world["box"]
            ok = b.get("preflight_ok", True)
            out = b.get(
                "preflight_stdout",
                "Test 1 of 1: the box can make this build ... PASS\nBOX PREFLIGHT: ALL 1 PASSED\n",
            )
            if "box-preflight-passed" in script:  # launch.sh's wrapper says how it ended, last
                out += "box-preflight-passed\n" if ok else "box-preflight-failed: exit 1\n"
            cmd.update(kind="preflight", status="Success" if ok else "Failed", stdout=out)
        elif "box-rebuild.sh" in script and re.search(r"run_url=s3://", script):
            m = re.search(r"run_url=(s3://\S+)", script)
            cmd.update(kind="rebuild", status="InProgress", step=0, run_url=m.group(1))
        elif ".box-rebuild.lock" in text and text == script:
            # A plain check of box-rebuild.sh's lock (the idle stop's script, inside the
            # rebuild's, names the lock too): run for real, against the box's files.
            self.sync_box_files()
            root = self.state / "box" / iid
            check = text.replace("/home/ubuntu", f"{root}/home/ubuntu").replace(
                "/proc/locks", f"{root}/proc/locks"
            )
            done = subprocess.run(["bash", "-c", check], capture_output=True, text=True, timeout=20)
            cmd.update(
                kind="lock-check",
                status="Success" if done.returncode == 0 else "Failed",
                stdout=done.stdout,
                stderr=done.stderr,
            )
        else:
            cmd.update(kind="other")
        self.world["commands"][cid] = cmd
        self.save()
        return self.out({"Command": {"CommandId": cid, "Comment": comment, "DocumentName": doc}})

    def ssm_get_command_invocation(self) -> str:
        self.need("ssm:GetCommandInvocation", "*", "GetCommandInvocation")
        cmd = self.world["commands"].get(self.opts.get("--command-id", ""))
        if cmd is None or cmd["instance"] != self.opts.get("--instance-id"):
            raise client_error("InvocationDoesNotExist", "GetCommandInvocation", "")
        return self.out(
            {
                "Status": cmd["status"],
                "StandardOutputContent": cmd["stdout"],
                "StandardErrorContent": cmd["stderr"],
                "ResponseCode": 0 if cmd["status"] == "Success" else -1,
            }
        )

    # ---- S3: objects as files
    def split(self, url: str) -> tuple[str, str]:
        if not url.startswith("s3://"):
            raise Exit(252, f"strict-aws: not an s3:// URL: {url}")
        bucket, _, key = url[5:].partition("/")
        if len(key.encode()) > 1024:
            raise self.deny("KeyTooLongError", "PutObject", "Your key is too long")
        return bucket, key

    def obj(self, bucket: str, key: str) -> Path:
        if bucket != self.world["bucket"]:
            raise client_error("NoSuchBucket", "HeadObject", "The specified bucket does not exist")
        return self.state / "s3" / bucket / key

    def meta(self, bucket: str, key: str) -> Path:
        return self.state / "s3meta" / bucket / (key + ".json")

    def put_object(self, url: str, data: bytes, metadata: dict | None = None) -> None:
        bucket, key = url[5:].split("/", 1)
        path, meta = self.obj(bucket, key), self.meta(bucket, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        meta.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        meta.write_text(
            json.dumps(
                {
                    "Metadata": metadata or {},
                    "ETag": '"' + hashlib.md5(data).hexdigest() + '"',
                    "when": time.time(),
                }
            )
        )

    def keys(self, bucket: str) -> list[str]:
        root = self.state / "s3" / bucket
        return (
            sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
            if root.exists()
            else []
        )

    def head(self, bucket: str, key: str, op: str = "HeadObject") -> dict:
        self.need("s3:GetObject", f"arn:aws:s3:::{bucket}/{key}", op)
        path = self.obj(bucket, key)
        if not path.is_file():
            listable = allowed(
                self.policy,
                "s3:ListBucket",
                f"arn:aws:s3:::{bucket}",
                {"s3:prefix": key},
                self.world["policy_vars"],
            )
            raise client_error(
                "404" if listable else "403", op, "Not Found" if listable else "Forbidden"
            )
        meta = self.meta(bucket, key)  # none for an object a test wrote itself
        m = json.loads(meta.read_text()) if meta.exists() else {"ETag": '"x"', "Metadata": {}}
        shown = {"ContentLength": path.stat().st_size, "ETag": m["ETag"], "Metadata": m["Metadata"]}
        when = time.gmtime(path.stat().st_mtime)
        shown["LastModified"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", when)
        if m.get("StorageClass"):
            shown["StorageClass"] = m["StorageClass"]
        if self.opts.get("--checksum-mode") == "ENABLED" and not m.get("no_checksum"):
            shown |= {"ChecksumCRC64NVME": crc_of(path), "ChecksumType": "FULL_OBJECT"}
        return shown

    def metadata_opt(self) -> dict:
        raw = self.opts.get("--metadata")
        if not raw:
            return {}
        if raw.startswith("{"):
            return json.loads(raw)
        return dict(kv.split("=", 1) for kv in raw.split(","))

    def s3_ls(self) -> str:
        url = self.args[0] if self.args else ""
        bucket, prefix = self.split(url)
        if bucket != self.world["bucket"]:
            raise client_error(
                "NoSuchBucket", "ListObjectsV2", "The specified bucket does not exist"
            )
        self.need(
            "s3:ListBucket", f"arn:aws:s3:::{bucket}", "ListObjectsV2", **{"s3:prefix": prefix}
        )
        lines, dirs = [], set()
        for key in self.keys(bucket):
            if not key.startswith(prefix):
                continue
            path = self.obj(bucket, key)
            when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(path.stat().st_mtime))
            if "--recursive" in self.flags:
                lines.append(f"{when} {path.stat().st_size:>10} {key}")
                continue
            base = prefix[: prefix.rfind("/") + 1]
            rest = key[len(base) :]
            if "/" in rest:
                d = rest.split("/", 1)[0] + "/"
                if d not in dirs:
                    dirs.add(d)
                    lines.append(f"{'PRE':>30} {d}")
            else:
                lines.append(f"{when} {path.stat().st_size:>10} {rest}")
        if not lines:
            raise Exit(1)
        return "\n".join(lines) + "\n"

    def s3_cp(self) -> str:
        if "--recursive" in self.flags or len(self.args) != 2:
            raise Exit(252, "strict-aws: only a one-file `s3 cp SRC DST` is modelled")
        src, dst = self.args
        try:
            if src.startswith("s3://") and dst.startswith("s3://"):
                self.copy_object(src, dst)
                return ""
            if src.startswith("s3://"):
                bucket, key = self.split(src)
                self.head(bucket, key, "GetObject")
                data = self.obj(bucket, key).read_bytes()
                if dst == "-":
                    sys.stdout.buffer.write(data)
                    return ""
                Path(dst).write_bytes(data)
                return ""
            bucket, key = self.split(dst)
            self.need("s3:PutObject", f"arn:aws:s3:::{bucket}/{key}", "PutObject")
            data = sys.stdin.buffer.read() if src == "-" else Path(src).read_bytes()
            self.put_object(dst, data, self.metadata_opt())
            return ""
        except Exit as e:
            if e.code == 254:
                raise Exit(1, f"fatal error: {e.message}") from None
            raise

    def copy_object(self, src: str, dst: str) -> None:
        """One object copied inside S3, as `s3 cp` and `s3 sync` do it."""
        (sb, sk), (db, dk) = self.split(src), self.split(dst)
        if self.opts.get("--copy-props", "default") != "none":
            # The CLI reads the source's tags and metadata to copy them: actions the
            # launcher's key does not have.
            self.need("s3:GetObjectTagging", f"arn:aws:s3:::{sb}/{sk}", "GetObjectTagging")
        self.head(sb, sk)
        self.need("s3:PutObject", f"arn:aws:s3:::{db}/{dk}", "CopyObject")
        source, path, meta = self.obj(sb, sk), self.obj(db, dk), self.meta(db, dk)
        size = source.stat().st_size
        if size > MAX_PART:  # more than one CopyObject takes: in parts
            self.need("s3:AbortMultipartUpload", f"arn:aws:s3:::{db}/{dk}", "AbortMultipartUpload")
        self.log("copies.log", f"{dk} {size} {'parts' if size > MAX_PART else 'one'}")
        path.parent.mkdir(parents=True, exist_ok=True)
        meta.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["cp", "--sparse=always", str(source), str(path)], check=True)
        damage = self.state / "damage_copies"
        if damage.exists():
            left = json.loads(damage.read_text())
            for end, times in left.items():
                if dk.endswith(end) and times > 0:
                    left[end] = times - 1
                    with open(path, "r+b") as f:
                        first = f.read(1)
                        f.seek(0)
                        f.write(bytes([first[0] ^ 1]))
            damage.write_text(json.dumps(left))
        # --copy-props none copies no metadata (unverified for a small object: a guess)
        facts = {"Metadata": self.metadata_opt(), "ETag": f'"{crc_of(path)}"', "when": time.time()}
        if self.opts.get("--storage-class"):
            facts["StorageClass"] = self.opts["--storage-class"]
        meta.write_text(json.dumps(facts))

    def s3_sync(self) -> str:
        """S3 to S3 only: what the target lacks, has at another size, or older than the source."""
        src, dst = (u.rstrip("/") + "/" for u in self.args)
        (sb, sp), (db, dp) = self.split(src), self.split(dst)
        for bucket, prefix in ((sb, sp), (db, dp)):
            self.need(
                "s3:ListBucket", f"arn:aws:s3:::{bucket}", "ListObjectsV2", **{"s3:prefix": prefix}
            )
        try:
            for key in self.keys(sb):
                name = key[len(sp) :]
                if not key.startswith(sp) or any(
                    fnmatch.fnmatchcase(name, pattern) for pattern in self.excludes
                ):
                    continue
                ours, copy = self.obj(sb, key).stat(), self.obj(db, dp + name)
                if copy.exists() and copy.stat().st_size == ours.st_size:
                    if copy.stat().st_mtime >= ours.st_mtime:
                        continue
                self.copy_object(f"s3://{sb}/{key}", f"s3://{db}/{dp}{name}")
        except Exit as e:
            if e.code == 254:
                raise Exit(1, f"copy failed: {e.message}") from None
            raise
        return ""

    def s3_rm(self) -> str:
        bucket, key = self.split(self.args[0])
        try:
            if "--recursive" in self.flags:
                self.need(
                    "s3:ListBucket", f"arn:aws:s3:::{bucket}", "ListObjectsV2", **{"s3:prefix": key}
                )
                targets = [k for k in self.keys(bucket) if k.startswith(key)]
            else:
                targets = [key]
            for k in targets:
                self.need("s3:DeleteObject", f"arn:aws:s3:::{bucket}/{k}", "DeleteObject")
                self.obj(bucket, k).unlink(missing_ok=True)
                self.meta(bucket, k).unlink(missing_ok=True)
        except Exit as e:
            if e.code == 254:
                raise Exit(1, f"delete failed: {e.message}") from None
            raise
        return ""

    # ---- s3api
    def bk(self) -> tuple[str, str]:
        bucket, key = self.opts.get("--bucket", ""), self.opts.get("--key", "")
        if len(key.encode()) > 1024:
            raise self.deny("KeyTooLongError", self.op, "Your key is too long")
        return bucket, key

    def s3api_head_object(self) -> str:
        return self.out(self.head(*self.bk()))

    def s3api_head_bucket(self) -> str:
        bucket = self.opts.get("--bucket", "")
        self.need("s3:ListBucket", f"arn:aws:s3:::{bucket}", "HeadBucket")
        return ""

    def s3api_put_object(self) -> str:
        bucket, key = self.bk()
        self.need("s3:PutObject", f"arn:aws:s3:::{bucket}/{key}", "PutObject")
        body = self.opts.get("--body")
        self.obj(bucket, key)
        self.put_object(
            f"s3://{bucket}/{key}", Path(body).read_bytes() if body else b"", self.metadata_opt()
        )
        return self.out({"ETag": json.loads(self.meta(bucket, key).read_text())["ETag"]})

    def s3api_delete_object(self) -> str:
        bucket, key = self.bk()
        self.need("s3:DeleteObject", f"arn:aws:s3:::{bucket}/{key}", "DeleteObject")
        self.obj(bucket, key).unlink(missing_ok=True)
        self.meta(bucket, key).unlink(missing_ok=True)
        return ""

    def upload_dir(self, op: str) -> Path:
        u = self.state / "mpu" / self.opts.get("--upload-id", "none")
        if not u.is_dir():
            raise client_error("NoSuchUpload", op, "The specified upload does not exist.")
        return u

    def s3api_create_multipart_upload(self) -> str:
        bucket, key = self.bk()
        self.need("s3:PutObject", f"arn:aws:s3:::{bucket}/{key}", "CreateMultipartUpload")
        self.obj(bucket, key)
        uid = uuid.uuid4().hex
        u = self.state / "mpu" / uid
        u.mkdir(parents=True)
        (u / "info.json").write_text(
            json.dumps(
                {
                    "bucket": bucket,
                    "key": key,
                    "metadata": self.metadata_opt(),
                    "checksum": self.opts.get("--checksum-algorithm"),
                }
            )
        )
        return self.out({"Bucket": bucket, "Key": key, "UploadId": uid})

    def s3api_upload_part(self) -> str:
        bucket, key = self.bk()
        self.need("s3:PutObject", f"arn:aws:s3:::{bucket}/{key}", "UploadPart")
        u = self.upload_dir("UploadPart")
        n = int(self.opts.get("--part-number", "0"))
        if not 1 <= n <= 10000:
            raise self.deny(
                "InvalidArgument",
                "UploadPart",
                f"Part number must be an integer between 1 and 10000, inclusive ({n})",
            )
        data = Path(self.opts["--body"]).read_bytes()
        if len(data) > MAX_PART:
            raise self.deny(
                "EntityTooLarge",
                "UploadPart",
                "Your proposed upload exceeds the maximum allowed size",
            )
        sha = base64.b64encode(hashlib.sha256(data).digest()).decode()
        if self.opts.get("--checksum-sha256", sha) != sha:
            raise client_error(
                "BadDigest",
                "UploadPart",
                "The SHA256 you specified did not match the calculated checksum.",
            )
        (u / f"part-{n}").write_bytes(data)
        etag = '"' + hashlib.md5(data).hexdigest() + '"'
        self.log("parts.log", f"{key} {n} {len(data)}")
        drop = self.state / "drop_after_parts"
        if drop.exists():
            left = int(drop.read_text()) - 1
            drop.write_text(str(left))
            if left <= 0:
                drop.unlink()
                (self.state / "offline").touch()  # the Wi-Fi drops after this part arrives
        return self.out({"ETag": etag, "ChecksumSHA256": sha})

    def s3api_complete_multipart_upload(self) -> str:
        bucket, key = self.bk()
        self.need("s3:PutObject", f"arn:aws:s3:::{bucket}/{key}", "CompleteMultipartUpload")
        u = self.upload_dir("CompleteMultipartUpload")
        spec = self.opts.get("--multipart-upload", "")
        if spec.startswith("file://"):
            spec = Path(spec[7:]).read_text()
        parts = json.loads(spec)["Parts"]
        numbers = [p["PartNumber"] for p in parts]
        if not parts or numbers != sorted(set(numbers)):
            raise self.deny(
                "InvalidPartOrder",
                "CompleteMultipartUpload",
                f"The list of parts was not in ascending order: {numbers}",
            )
        data = b""
        for i, p in enumerate(parts):
            f = u / f"part-{p['PartNumber']}"
            if not f.exists():
                raise self.deny(
                    "InvalidPart",
                    "CompleteMultipartUpload",
                    f"part {p['PartNumber']} was never uploaded",
                )
            body = f.read_bytes()
            if p.get("ETag") != '"' + hashlib.md5(body).hexdigest() + '"':
                raise self.deny(
                    "InvalidPart",
                    "CompleteMultipartUpload",
                    f"part {p['PartNumber']}'s ETag is not S3's",
                )
            if (
                "ChecksumSHA256" in p
                and p["ChecksumSHA256"] != base64.b64encode(hashlib.sha256(body).digest()).decode()
            ):
                raise self.deny(
                    "InvalidPart",
                    "CompleteMultipartUpload",
                    f"part {p['PartNumber']}'s checksum is not S3's",
                )
            if i < len(parts) - 1 and len(body) < MIN_PART:
                raise self.deny(
                    "EntityTooSmall",
                    "CompleteMultipartUpload",
                    f"part {p['PartNumber']} is {len(body)} bytes; "
                    "every part but the last must be at least 5 MiB",
                )
            data += body
        info = json.loads((u / "info.json").read_text())
        self.put_object(f"s3://{bucket}/{key}", data, info["metadata"])
        for f in u.iterdir():
            f.unlink()
        u.rmdir()
        return self.out({"Bucket": bucket, "Key": key})

    def s3api_abort_multipart_upload(self) -> str:
        bucket, key = self.bk()
        self.need("s3:AbortMultipartUpload", f"arn:aws:s3:::{bucket}/{key}", "AbortMultipartUpload")
        u = self.upload_dir("AbortMultipartUpload")
        for f in u.iterdir():
            f.unlink()
        u.rmdir()
        return ""

    def s3api_list_parts(self) -> str:
        bucket, key = self.bk()
        self.need("s3:ListMultipartUploadParts", f"arn:aws:s3:::{bucket}/{key}", "ListParts")
        raise Exit(252, "strict-aws: list-parts is not modelled past its permission")

    def s3api_list_multipart_uploads(self) -> str:
        bucket = self.opts.get("--bucket", "")
        self.need("s3:ListBucketMultipartUploads", f"arn:aws:s3:::{bucket}", "ListMultipartUploads")
        raise Exit(252, "strict-aws: list-multipart-uploads is not modelled past its permission")

    def s3api_list_objects_v2(self) -> str:
        bucket = self.opts.get("--bucket", "")
        prefix = self.opts.get("--prefix")
        self.need(
            "s3:ListBucket",
            f"arn:aws:s3:::{bucket}",
            "ListObjectsV2",
            **({"s3:prefix": prefix} if prefix is not None else {}),
        )
        found = [
            {"Key": k, "Size": self.obj(bucket, k).stat().st_size}
            for k in self.keys(bucket)
            if k.startswith(prefix or "")
        ]
        return self.out({"Contents": found, "KeyCount": len(found)})

    # ---- STS: GetCallerIdentity needs no permission
    def sts_get_caller_identity(self) -> str:
        return self.out(
            {
                "Account": self.world["account"],
                "Arn": f"arn:aws:iam::{self.world['account']}:user/routemaker-launcher",
            }
        )


def operation(argv: list[str]) -> str:
    """'svc op' of a logged call."""
    pos, i = [], 0
    while i < len(argv):
        if argv[i].startswith("--"):
            i += 1 if argv[i] in FLAGS else 2
            continue
        pos.append(argv[i])
        i += 1
    return " ".join(pos[:2])


def decoded(text: str, depth: int = 0) -> str:
    """The command's text with every base64 (and gzip) blob in it decoded, recursively: what
    the box would run."""
    out = [text]
    if depth > 3:
        return text
    for blob in re.findall(r"[A-Za-z0-9+/]{64,}={0,2}", text):
        try:
            raw = base64.b64decode(blob, validate=True)
        except ValueError:
            continue
        if raw[:2] == b"\x1f\x8b":
            try:
                raw = gzip.decompress(raw)
            except OSError:
                continue
        try:
            out.append(decoded(raw.decode(), depth + 1))
        except UnicodeDecodeError:
            continue
    return "\n".join(out)


def main(argv: list[str]) -> int:
    state = Path(os.environ["STRICT_AWS_DIR"])
    with open(state / ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            out = Call(argv, state).run()
        except Exit as e:
            if e.out:
                sys.stdout.write(e.out)
            if e.message:
                print(e.message, file=sys.stderr)
            return e.code
    sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
