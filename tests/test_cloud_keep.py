"""scripts/cloud/keep_map.py: a finished cloud build kept past the bucket's 14-day rule.

Against tests/fakes/strict_aws.py, under the two policies docs/OPERATIONS.md gives (the
launcher's key at home, the box's role), so a call either may not make fails here. The install
from the kept address is the real import-result.sh, home's and the beta's. Nothing reaches AWS.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_cloud_scripts import (  # noqa: F401 (fixtures)
    BOX,
    BUILD,
    COMMIT,
    IMPORT,
    beta,
    box,
    built_tiles,
    bundle_sha256,
    fake,
    home,
    result,
    send,
)

REPO = Path(__file__).resolve().parents[1]
KEEP = REPO / "scripts" / "cloud" / "keep_map.py"
STRICT = REPO / "tests" / "fakes" / "strict_aws.py"
RUN = "cloud-20270104"
URL = f"s3://bucket/rebuild-checkpoints/transfer/{RUN}"
KEPT = f"s3://bucket/kept-maps/{RUN}"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

_spec = importlib.util.spec_from_file_location("strict_aws", STRICT)
strict_aws = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(strict_aws)


def sums(folder: Path, *names: str) -> None:
    lines = [f"{hashlib.sha256((folder / n).read_bytes()).hexdigest()}  {n}\n" for n in names]
    (folder / "SHA256SUMS").write_text("".join(lines))


class Bucket:
    def __init__(self, state: Path) -> None:
        self.state = state
        strict_aws.make_world(state)
        self.env = {**os.environ, "STRICT_AWS_DIR": str(state), "CLOUD_AWS": str(STRICT)}
        for name in ("CLOUD_BUCKET", "CLOUD_PROFILE", "CLOUD_BUCKET_REGION", "STRICT_AWS_POLICY"):
            self.env.pop(name, None)

    def path(self, url: str) -> Path:
        return self.state / "s3" / url.removeprefix("s3://")

    def keep(self, *args: str, url: str = URL, **env: str) -> subprocess.CompletedProcess:
        given = args if "--list" in args else (*args, url)
        return subprocess.run(
            ["python3", "-I", str(KEEP), *given],
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=120,
        )

    def log(self, name: str) -> list[str]:
        path = self.state / name
        return path.read_text().splitlines() if path.exists() else []

    def files(self, url: str) -> set[str]:
        root = self.path(url)
        return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}

    def meta(self, url: str) -> dict:
        path = self.state / "s3meta" / (url.removeprefix("s3://") + ".json")
        return json.loads(path.read_text())


@pytest.fixture
def bucket(tmp_path) -> Bucket:
    """A finished run as box-rebuild.sh leaves it: in/, out/, beta/, notes/ and the rest."""
    b = Bucket(tmp_path / "aws")
    run = b.path(URL)
    for part in ("in", "out", "beta/basemap/fonts/Noto Sans", "notes", "progress", "failed"):
        (run / part).mkdir(parents=True)
    (run / "in" / "MANIFEST.txt").write_text(f"commit={COMMIT}\nareas=dc-baltimore,ohio\n")
    (run / "in" / "db.tar").write_text("dump")
    (run / "out" / "MANIFEST.txt").write_text(f"run={RUN}\ncommit={COMMIT}\nbuild={BUILD}\n")
    for name in ("tiles-standard.tar", "staging.dump", "after-build.tar", "reports.tar"):
        (run / "out" / name).write_text(name * 50)
    sums(run / "out", "tiles-standard.tar", "staging.dump", "after-build.tar", "MANIFEST.txt")
    font = "basemap/fonts/Noto Sans/0-255.pbf"
    (run / "beta" / font).write_text("font")
    (run / "beta" / "graph.tar").write_text("graph" * 99)
    (run / "beta" / "MANIFEST.txt").write_text(f"bundle_format=1\ntiles=standard={BUILD}\n")
    sums(run / "beta", font, "graph.tar")
    (run / "notes" / "noteless-notes.json").write_text("{}")
    sums(run / "notes", "noteless-notes.json")
    (run / "notes" / "notes.done").write_text("x")
    (run / "progress" / "PROGRESS.json").write_text("{}")
    (run / "failed" / "REASON.txt").write_text("an earlier try")
    (run / "status.txt").write_text("step=finished")
    return b


@pytest.mark.parametrize("who", ["", "**The role:**"], ids=["launcher-key", "box-role"])
def test_a_finished_map_is_kept_whole_without_its_inputs(bucket, who) -> None:
    done = bucket.keep(**({"STRICT_AWS_POLICY": who} if who else {}))

    assert done.returncode == 0, done.stdout + done.stderr
    assert "Test 3 of 3: " in done.stdout
    assert done.stdout.splitlines()[-1].startswith("keep-map: PASSED. ")
    source, kept = bucket.files(URL), bucket.files(KEPT)
    want = {n for n in source if n.startswith(("out/", "beta/", "notes/"))} | {"in/MANIFEST.txt"}
    assert kept == want | {"KEPT.txt"}
    for name in want:
        same = (
            bucket.path(f"{KEPT}/{name}").read_bytes() == bucket.path(f"{URL}/{name}").read_bytes()
        )
        assert same, name
        assert bucket.meta(f"{KEPT}/{name}")["StorageClass"] == "GLACIER_IR"
    copies = [line.rsplit(" ", 2)[0] for line in bucket.log("copies.log")]
    assert copies[-1].endswith("out/SHA256SUMS"), "an unfinished copy never looks finished"
    assert bucket.log("violations.log") == [] and bucket.log("unmodelled.log") == []
    facts = bucket.path(f"{KEPT}/KEPT.txt").read_text()
    assert f"build={BUILD}\n" in facts and "areas=dc-baltimore,ohio\n" in facts

    listed = bucket.keep("--list", CLOUD_BUCKET="bucket")
    assert listed.returncode == 0 and f"{KEPT}  build {BUILD}" in listed.stdout


def test_keeping_it_again_copies_nothing_and_still_checks(bucket) -> None:
    assert bucket.keep().returncode == 0
    before = bucket.log("copies.log")
    again = bucket.keep()
    assert again.returncode == 0, again.stdout + again.stderr
    assert bucket.log("copies.log") == before


def test_a_keep_cut_short_goes_on_with_what_is_missing(bucket) -> None:
    assert bucket.keep().returncode == 0
    for name in ("KEPT.txt", "out/SHA256SUMS", "beta/graph.tar"):
        bucket.path(f"{KEPT}/{name}").unlink()
    before = len(bucket.log("copies.log"))
    assert "UNFINISHED" in bucket.keep("--list", CLOUD_BUCKET="bucket").stdout
    assert bucket.keep().returncode == 0
    copied = sorted(
        line.split(" ")[0].split(f"{RUN}/")[1] for line in bucket.log("copies.log")[before:]
    )
    assert copied == ["beta/graph.tar", "out/SHA256SUMS"]


@pytest.mark.parametrize("name", ["out/staging.dump", "out/SHA256SUMS"])
def test_a_damaged_copy_is_made_once_more(bucket, name) -> None:
    (bucket.state / "damage_copies").write_text(json.dumps({name: 1}))
    done = bucket.keep()
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"copying {name} again: its checksum is " in done.stdout
    same = bucket.path(f"{KEPT}/{name}").read_bytes() == bucket.path(f"{URL}/{name}").read_bytes()
    assert same


def test_a_copy_damaged_every_time_fails_and_is_never_called_kept(bucket) -> None:
    (bucket.state / "damage_copies").write_text(json.dumps({"beta/graph.tar": 9}))
    done = bucket.keep()
    assert done.returncode == 1
    assert "the copy of beta/graph.tar is not the original" in done.stderr
    assert done.stderr.splitlines()[-1] == "keep-map: FAILED"
    kept = bucket.files(KEPT)
    assert (
        "KEPT.txt" not in kept and "out/SHA256SUMS" not in kept and "beta/MANIFEST.txt" not in kept
    )
    (bucket.state / "damage_copies").unlink()
    assert bucket.keep().returncode == 0


def test_an_object_over_5_gb_is_copied_in_parts_and_checked(bucket) -> None:
    with bucket.path(f"{URL}/out/tiles-standard.tar").open("r+b") as f:
        f.truncate(6 * 1024**3)
        f.seek(6 * 1024**3 - 3)
        f.write(b"end")
    done = bucket.keep()
    assert done.returncode == 0, done.stdout + done.stderr
    key = f"kept-maps/{RUN}/out/tiles-standard.tar"
    assert f"{key} {6 * 1024**3} parts" in bucket.log("copies.log")
    assert "6.0 GB, about $0.02 a month" in done.stdout


def test_a_large_source_without_a_checksum_is_not_called_kept(bucket) -> None:
    name = "out/tiles-standard.tar"
    bucket.path(f"{URL}/{name}").write_bytes(b"x" * (9 * 1024 * 1024))
    meta = bucket.state / "s3meta" / f"{URL.removeprefix('s3://')}/{name}.json"
    meta.parent.mkdir(parents=True)
    meta.write_text(json.dumps({"ETag": '"x"', "Metadata": {}, "no_checksum": True}))
    done = bucket.keep()
    assert done.returncode == 1 and "could not be checked" in done.stderr
    assert re.search(r"^Test 1 of 3: .* FAIL$", done.stdout, re.M)
    assert not bucket.files(KEPT), "found before anything was copied"


def test_an_expired_run_is_checked_against_its_own_list(bucket) -> None:
    assert bucket.keep().returncode == 0
    shutil.rmtree(bucket.path(f"{URL}/out"))
    done = bucket.keep()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "kept already" in done.stdout
    bucket.path(f"{KEPT}/beta/graph.tar").write_text("other")
    bad = bucket.keep()
    assert bad.returncode == 1 and "no longer matches its KEPT.txt: beta/graph.tar" in bad.stderr


def test_what_is_not_a_finished_map_is_refused_before_any_copy(bucket) -> None:
    bucket.path(f"{URL}/out/staging.dump").unlink()  # the 14-day rule has begun on it
    gone = bucket.keep()
    assert gone.returncode == 1 and "lacks out/staging.dump (1 of 1)" in gone.stderr
    bucket.path(f"{URL}/out/SHA256SUMS").unlink()
    unfinished = bucket.keep()
    assert unfinished.returncode == 1 and "no finished result; nothing to keep" in unfinished.stderr
    assert bucket.log("copies.log") == []
    assert bucket.keep(url=KEPT).returncode == 1


def test_another_build_kept_under_the_runs_name_is_never_overwritten(bucket) -> None:
    assert bucket.keep().returncode == 0
    before = bucket.log("copies.log")
    bucket.path(f"{URL}/out/MANIFEST.txt").write_text("build=20270105T000000Z\n")
    done = bucket.keep()
    assert done.returncode == 1 and f"holds build {BUILD}" in done.stderr
    assert bucket.log("copies.log") == before


def test_a_run_without_a_beta_bundle_is_kept_with_a_warning(bucket) -> None:
    bucket.path(f"{URL}/beta/MANIFEST.txt").unlink()
    done = bucket.keep()
    assert done.returncode == 0 and "WARNING: this run has no finished bundle" in done.stdout
    assert not [n for n in bucket.files(KEPT) if n.startswith("beta/")]


def test_check_copies_nothing(bucket) -> None:
    done = bucket.keep("--check")
    assert done.returncode == 0 and "nothing was copied" in done.stdout
    assert "Test 2 of 2" in done.stdout and bucket.log("copies.log") == []


def test_a_role_without_the_new_permissions_says_so_before_the_copies(bucket) -> None:
    done = bucket.keep(STRICT_AWS_POLICY="### Optional: starting it from the PC")
    assert done.returncode == 1 and "AccessDenied" in done.stderr
    assert bucket.log("copies.log") == []


# --- installed from the kept address ------------------------------------------------------------


def kept_from(fake) -> str:  # noqa: F811
    """The fake bucket's run, kept; its own folder then gone, as after 14 days."""
    state = fake.root / "strict"
    strict_aws.make_world(state)
    (state / "s3").symlink_to(fake.bucket)
    done = subprocess.run(
        ["python3", "-I", str(KEEP), fake.url],
        env={**fake.env, "STRICT_AWS_DIR": str(state), "CLOUD_AWS": str(STRICT)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    shutil.rmtree(fake.bucket / "bucket" / "rebuild-checkpoints")
    return "s3://bucket/kept-maps/cloud-20261011"


def test_home_installs_and_swaps_a_kept_map(fake, result) -> None:  # noqa: F811
    kept = kept_from(fake)
    live, data = result
    done = fake.run(IMPORT, "--live-dir", str(live), kept)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (data / "tiles" / "standard" / BUILD / "tiles.tar").is_file()
    swapped = fake.run(IMPORT, "--live-dir", str(live), "--swap", kept)
    assert swapped.returncode == 0, swapped.stdout + swapped.stderr
    assert "--confirm" in fake.calls()


def test_the_beta_installs_a_kept_map_with_the_go_given_before(fake, beta) -> None:  # noqa: F811
    out = fake.in_bucket("out")
    out.mkdir()
    (out / "MANIFEST.txt").write_text(f"build={BUILD}\n")
    sums(out, "MANIFEST.txt")
    bundle = fake.in_bucket("beta")
    (bundle / "SHA256SUMS").unlink()
    names = [str(p.relative_to(bundle)) for p in bundle.rglob("*") if p.is_file()]
    sums(bundle, *(n for n in names if n != "MANIFEST.txt"))
    go = fake.in_bucket("beta-go.txt")
    lines = [line for line in go.read_text().splitlines() if not line.startswith("bundle_sha256=")]
    go.write_text("\n".join([*lines, f"bundle_sha256={bundle_sha256(fake)}"]) + "\n")
    fake.url = kept_from(fake)
    done = beta.run()
    assert done.returncode == 0, done.stdout + done.stderr
    swapped = beta.run("--swap")
    assert swapped.returncode == 0, swapped.stdout + swapped.stderr


# --- the box's step ------------------------------------------------------------------------------


@pytest.mark.parametrize("fails", [False, True])
def test_the_box_keeps_the_map_only_when_asked_and_a_failure_is_a_warning(
    fake,  # noqa: F811
    home,  # noqa: F811
    fails,
) -> None:
    keep = fake.root / "bin" / "keep.py"
    keep.write_text(
        "import os, sys\n"
        "open(os.environ['FAKE_DIR'] + '/kept.log', 'a').write(sys.argv[1] + '\\n')\n"
        f"sys.exit({int(fails)})\n"
    )
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    done, _ = box(fake, "--keep", CLOUD_KEEP=str(keep))
    assert done.returncode == 0, done.stdout + done.stderr
    assert (fake.dir / "kept.log").read_text() == fake.url + "\n"
    word = fake.in_bucket("kept.done").read_text()
    assert word.startswith("not kept " if fails else "kept ")
    assert ("WARNING: the map was not kept" in done.stdout) == fails
    assert (fake.in_bucket("out") / "SHA256SUMS").exists() and "sudo poweroff" in fake.calls()


def test_the_box_keeps_nothing_unasked(fake, home) -> None:  # noqa: F811
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    done, _ = box(fake, CLOUD_KEEP="/nonexistent")
    assert done.returncode == 0 and "kept" not in done.stdout
    assert not fake.in_bucket("kept.done").exists() and BOX.exists()
