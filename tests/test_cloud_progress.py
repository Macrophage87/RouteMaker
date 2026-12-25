"""A cloud rebuild's progress, copied to RUN_URL/progress/ and picked up by another box.

box-rebuild.sh with its real box_progress.py, on two boxes (each its own home, data folder and
fake Docker) over one fake bucket: the fakes of tests/test_cloud_scripts.py. What the rebuild
writes is made by `rebuild_makes`, in the shape `pipeline.checkpoint` writes it. The staging
schema through a real pg_dump and pg_restore is tests/test_box_progress_postgis.py.
"""

from __future__ import annotations

import hashlib
import http.server
import importlib.util
import json
import os
import signal
import subprocess
import sys
import threading
import time

import pytest
import test_cloud_scripts as cloud
from test_cloud_scripts import BOX, BUILD, REPO, built_tiles, send

pytestmark = cloud.pytestmark
fake = cloud.fake
home = cloud.home

RUN = "cloud-20261011"
A, B = "i-0aaaaaaaaaaaaaaaa", "i-0bbbbbbbbbbbbbbbb"
TOKEN = "0123456789abcdef"

_spec = importlib.util.spec_from_file_location(
    "box_progress", REPO / "scripts" / "cloud" / "box_progress.py"
)
box_progress = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(box_progress)

# What a fired rebuild leaves, argv[1] its DATA_ROOT: the extracts are there already.
REBUILD_MAKES = f"""#!{sys.executable} -I
import hashlib, json, os, pathlib, sys
root = pathlib.Path(sys.argv[1])
here = pathlib.Path(__file__).parent
plan = json.loads((here / "on_fire.json").read_text())
# How the job was started: the files it finds, with their times.
(here / "found.json").write_text(json.dumps({{
    str(p.relative_to(root)): p.stat().st_mtime_ns
    for d in ("rebuild", "tiles", "extracts") for p in (root / d).rglob("*") if p.is_file()
}}))
schema = here / "staging_schema"
(here / "found_schema").write_text(schema.read_text() if schema.exists() else "")
def facts(path):
    s = path.stat()
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    return {{"size": s.st_size, "sha256": sha, "mtime_ns": s.st_mtime_ns}}
def write(relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path
if not plan["point"]:
    sys.exit()
common = {{"format": 1, "build_id": "{BUILD}", "job_id": 7, "run_key": "{RUN}",
          "written_at": "2026-10-11T10:00:00+00:00"}}
merged = write("extracts/merged.osm.pbf", "merged")
write("extracts/source.made-from.json", "{{}}")
write("rebuild/reports/coverage.json", "{{}}")
files = {{n: facts(write(n, n)) for n in plan["files"]}}
staging = None
if plan["staging"]:
    schema.write_text("rm:{TOKEN} 5 2 0\\n")
    staging = {{"schema": "staging", "segment_rows": 5, "border_crossing_rows": 2,
               "token": "{TOKEN}"}}
manifest = {{**common, "staging": staging, "files": files, "fingerprint": {{"inputs": {{
    "source_extract": facts(root / "extracts/source.osm.pbf"),
    "merged_extract": facts(merged)}}}}}}
for variant in plan["graphs"]:
    folder = f"tiles/{{variant}}/{BUILD}"
    outputs = {{n: facts(write(f"{{folder}}/{{n}}", t))
               for n, t in (("tiles.tar", variant + " graph"), ("timezones.sqlite", "tz"))}}
    write(f"{{folder}}/routemaker-graph.json", json.dumps({{**common, "outputs": outputs}}))
write(f"rebuild/checkpoint/{{plan['point']}}.json.part", json.dumps(manifest)).rename(
    root / f"rebuild/checkpoint/{{plan['point']}}.json")
"""


class Machine:
    """One cloud box: its own disk, database and crontab; the bucket is shared."""

    def __init__(self, fake, name: str, box_id: str) -> None:
        self.fake, self.id = fake, box_id
        self.root = fake.root / name
        self.dir = self.root / "fake"
        self.home = self.root / "home"
        for folder in (self.dir, self.home):
            folder.mkdir(parents=True)
        (self.dir / "meminfo").write_text(f"MemTotal:       {64 * 1024 * 1024} kB\n")
        self.data = self.root / "data"
        self.env = {
            **fake.env,
            "HOME": str(self.home),
            "FAKE_DIR": str(self.dir),
            "CLOUD_MEMINFO": str(self.dir / "meminfo"),
            "CLOUD_SHUTDOWN_SCHEDULED": str(self.dir / "shutdown-scheduled"),
            "CLOUD_LAUNCH_MARKER": str(self.dir / "launch-marker"),
            "CLOUD_BOX_ID": box_id,
            "CLOUD_POLL_S": "1",
            "CLOUD_PROGRESS_S": "0",
        }
        self.argv = ["bash", str(BOX), "--build-dir", str(self.root / "build")]
        self.argv += ["--data-root", str(self.data)]
        built_tiles(self.data)

    def rebuild_makes(self, point="classification", *, graphs=(), files=(), staging=True) -> None:
        plan = {"point": point, "graphs": list(graphs), "files": list(files), "staging": staging}
        (self.dir / "on_fire.json").write_text(json.dumps(plan))
        script = self.dir / "on_fire"
        script.write_text(REBUILD_MAKES)
        script.chmod(0o755)

    def status(self, *lines: str) -> None:
        (self.dir / "job_status").write_text("".join(f"{line}\n" for line in lines))

    def boots(self) -> None:
        (self.dir / "powered_off").unlink(missing_ok=True)

    def run(self, *extra: str, **env: str):
        return subprocess.run(
            [*self.argv, *extra, self.fake.url],
            env={**self.env, **env},
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=90,
        )

    def finishes(self, *extra: str, **env: str) -> str:
        self.status("doing", "succeeded")
        done = self.run(*extra, **env)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout + done.stderr

    def reclaimed(self, when, *extra: str, code: int = 143) -> str:
        """Runs until `when()` is true, then AWS shuts the box down; its output."""
        self.status(*["doing"] * 500)
        log = self.root / "run.log"
        with open(log, "w") as out:
            proc = subprocess.Popen(
                [*self.argv, *extra, self.fake.url],
                env=self.env,
                cwd=self.root,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                until(when, lambda: log.read_text())
                os.killpg(proc.pid, signal.SIGTERM)  # a shutdown ends every process
                assert proc.wait(timeout=30) == code, log.read_text()
            finally:
                proc.kill()
        return log.read_text()

    def calls(self) -> str:
        log = self.dir / "calls.log"
        return log.read_text() if log.exists() else ""

    def fired(self) -> list[str]:
        log = self.dir / "fired.log"
        return log.read_text().splitlines() if log.exists() else []

    def found(self) -> dict[str, int]:
        return json.loads((self.dir / "found.json").read_text())

    def boot_lines(self) -> list[str]:
        return cloud.boot_lines(self)


def until(when, log=lambda: "") -> None:
    for _ in range(400):
        if when():
            return
        time.sleep(0.1)
    raise AssertionError("never happened\n" + log())


@pytest.fixture
def boxes(fake, home):
    (home[1] / "extracts" / "source.osm.pbf").write_text("source")
    assert send(fake, home).returncode == 0
    first = Machine(fake, "first", A)
    first.rebuild_makes()
    second = Machine(fake, "second", B)
    second.rebuild_makes(None)
    return first, second


def progress(fake) -> dict | None:
    path = fake.in_bucket("progress/PROGRESS.json")
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def copied(fake, *graphs: str, point: str = "classification.json"):
    def there() -> bool:
        now = progress(fake)
        if not now or now["save_point"]["name"] != point:
            return False
        return set(graphs) <= set(now["graphs"])

    return there


def owner(fake) -> str:
    return fake.in_bucket("owner.txt").read_text().splitlines()[0]


def is_fresh(machine: Machine) -> bool:
    [fired] = machine.fired()
    return "--fresh" in fired and f"--run-key {RUN}" in fired


# --- a run moves to another box --------------------------------------------------------------


def test_another_box_picks_the_run_up_and_the_first_one_stands_down(fake, boxes) -> None:
    first, second = boxes
    first.rebuild_makes(
        graphs=("standard", "offroad"), files=("rebuild/checkpoint/segments/rows.bin",)
    )
    first.reclaimed(copied(fake, "standard", "offroad"))
    assert owner(fake) == f"box={A}"
    assert len(first.boot_lines()) == 1

    out = second.finishes()

    assert "progress of this run that this box does not hold" in out
    assert "picked up classification.json" in out
    [fired] = second.fired()
    assert "--fresh" not in fired and f"--run-key {RUN}" in fired
    # Every file the rebuild's fingerprints measure, with its own time to the nanosecond.
    found = second.found()
    for relative in (
        "extracts/source.osm.pbf",
        "extracts/merged.osm.pbf",
        "extracts/source.made-from.json",
        "rebuild/checkpoint/classification.json",
        "rebuild/checkpoint/segments/rows.bin",
        f"tiles/standard/{BUILD}/tiles.tar",
        f"tiles/standard/{BUILD}/routemaker-graph.json",
        f"tiles/offroad/{BUILD}/timezones.sqlite",
    ):
        path = first.data / relative
        if path.exists():  # the source extract is unpacked on each box
            assert found[relative] == path.stat().st_mtime_ns, relative
    assert "rebuild/reports/coverage.json" in found
    assert (second.dir / "found_schema").read_text() == f"rm:{TOKEN} 5 2 0\n"
    assert owner(fake) == f"box={B}"
    assert not fake.in_bucket("progress").exists() or not list(
        fake.in_bucket("progress").rglob("*.*")
    ), "nothing is left to carry on once the result is up"

    # AWS starts the first box again by itself: its @reboot line runs.
    first.boots()
    before = sorted(p.relative_to(fake.bucket) for p in fake.bucket.rglob("*"))
    stale = first.run("--from-boot")
    assert stale.returncode == 3, stale.stdout + stale.stderr
    assert f"on another box now ({B})" in stale.stdout + stale.stderr
    assert first.boot_lines() == []
    assert (first.dir / "powered_off").exists()
    assert sorted(p.relative_to(fake.bucket) for p in fake.bucket.rglob("*")) == before


def test_shared_bytes_are_sent_once(fake, boxes) -> None:
    first, _ = boxes
    first.rebuild_makes(graphs=("standard", "offroad"))
    first.reclaimed(copied(fake, "standard", "offroad"))
    tz = hashlib.sha256(b"tz").hexdigest()
    assert first.calls().count(f"/progress/files/{tz} --only-show-errors") == 1
    named = {entry["sha256"] for _, entry in box_progress.all_files(progress(fake))}
    assert {p.name for p in fake.in_bucket("progress/files").iterdir()} == named


def test_reclaimed_before_any_save_point_the_other_box_starts_fresh(fake, boxes) -> None:
    first, second = boxes
    first.rebuild_makes(None)
    first.reclaimed(lambda: "docker compose exec" in first.calls() and first.fired())
    out = second.finishes()
    assert is_fresh(second)
    assert "progress of this run that this box" not in out


@pytest.mark.parametrize("staging", [True, False], ids=["with-staging", "files-only"])
def test_a_save_point_of_any_name_moves(fake, boxes, staging) -> None:
    first, second = boxes
    first.rebuild_makes("facilities", files=("rebuild/checkpoint/f/a.bin",), staging=staging)
    first.reclaimed(copied(fake, point="facilities.json"))
    second.finishes()
    assert "--fresh" not in second.fired()[0]
    assert "rebuild/checkpoint/f/a.bin" in second.found()
    assert bool((second.dir / "found_schema").read_text()) is staging


def test_a_box_reclaimed_while_it_restores_restores_again(fake, boxes) -> None:
    first, second = boxes
    first.reclaimed(copied(fake))
    (second.dir / "progress_restore_hangs").touch()
    second.reclaimed(lambda: "/cloud-in/progress.dump" in second.calls())
    assert second.fired() == []
    (second.dir / "progress_restore_hangs").unlink()

    second.finishes("--from-boot")

    [fired] = second.fired()
    assert "--fresh" not in fired
    assert "rebuild/checkpoint/classification.json" in second.found()


def test_a_fire_that_failed_after_the_restore_still_resumes(fake, boxes) -> None:
    first, second = boxes
    first.reclaimed(copied(fake))
    (second.dir / "rebuild_now_fails").touch()
    assert second.run().returncode == 1
    (second.dir / "rebuild_now_fails").unlink()
    second.boots()

    second.finishes()

    assert len(second.fired()) == 2
    assert not any("--fresh" in line for line in second.fired())


# --- what does not check out -------------------------------------------------------------------


def test_a_half_uploaded_progress_is_ignored(fake, boxes) -> None:
    first, second = boxes
    first.reclaimed(copied(fake))
    fake.in_bucket("progress/PROGRESS.json").unlink()
    second.finishes()
    assert is_fresh(second)
    assert "rebuild/checkpoint/classification.json" not in second.found()


def spoil(fake, entry: dict) -> None:
    path = fake.in_bucket(f"progress/files/{entry['sha256']}")
    path.write_bytes(b"x" * path.stat().st_size)


@pytest.mark.parametrize("what", ["file", "dump", "missing", "json", "format"])
def test_progress_that_does_not_check_out_starts_fresh_in_one_line(fake, boxes, what) -> None:
    """ "missing": S3 answers that a file PROGRESS.json names is not there (a 404), which no
    wait brings back."""
    first, second = boxes
    first.reclaimed(copied(fake))
    now = progress(fake)
    if what == "file":
        spoil(fake, now["files"]["extracts/merged.osm.pbf"])
    elif what == "dump":
        spoil(fake, now["dump"])
    elif what == "missing":
        sha = now["files"]["extracts/merged.osm.pbf"]["sha256"]
        fake.in_bucket(f"progress/files/{sha}").unlink()
    else:
        text = "{" if what == "json" else json.dumps({**now, "format": 99})
        fake.in_bucket("progress/PROGRESS.json").write_text(text)
    out = second.finishes()
    assert is_fresh(second)
    said = "starting fresh: the progress in the bucket"
    assert len([line for line in out.splitlines() if said in line]) == 1, out
    assert "rebuild/checkpoint/classification.json" not in second.found()
    assert (second.dir / "found_schema").read_text() == ""


TROUBLE = {
    "progress_fails": "no network",  # PROGRESS.json itself cannot be read
    "files_fail": "no network",
    "graph_fails": "no network",
    "disk": "GB free",
    "progress_restore_fails": "pg_restore",
    "progress_sql_fails": "the database did not answer",
}


@pytest.mark.parametrize("what", TROUBLE)
@pytest.mark.parametrize("boot", [(), ("--from-boot",)], ids=["launched", "from-boot"])
def test_trouble_that_may_pass_stops_before_the_fire_and_keeps_the_progress(
    fake, boxes, what, boot
) -> None:
    """Starting fresh would copy an empty run's progress over hours of work."""
    first, second = boxes
    first.rebuild_makes(graphs=("standard",))
    first.reclaimed(copied(fake, "standard"))
    before = progress(fake)
    entry = before["files"]["extracts/merged.osm.pbf"]
    if what == "graph_fails":
        entry = before["graphs"]["standard"]["files"][f"tiles/standard/{BUILD}/tiles.tar"]
    trouble = second.dir / {"files_fail": "s3_fails", "graph_fails": "s3_fails"}.get(what, what)
    trouble.write_text(entry["sha256"])
    env = {"CLOUD_PROGRESS_FLOOR_GB": "1000000"} if what == "disk" else {}
    if boot:
        give_to(fake, B, int(time.time()))

    done = second.run(*boot, **env)

    out = done.stdout + done.stderr
    assert done.returncode == 2, out
    assert "the progress in the bucket could not be picked up" in out and TROUBLE[what] in out
    assert second.fired() == [] and progress(fake) == before
    reason = fake.in_bucket("failed/REASON.txt").read_text()
    assert "step=progress" in reason and "--refire --fresh" in reason
    # Nobody is watching a takeover: it does not idle until the dead-man power-off.
    assert (second.dir / "powered_off").exists() and second.boot_lines() == []

    trouble.unlink()
    second.boots()
    second.finishes()
    assert "--fresh" not in second.fired()[0]
    assert f"tiles/standard/{BUILD}/routemaker-graph.json" in second.found()


def test_a_graph_that_does_not_check_out_is_only_built_again(fake, boxes) -> None:
    first, second = boxes
    first.rebuild_makes(graphs=("standard", "offroad"))
    first.reclaimed(copied(fake, "standard", "offroad"))
    graph = progress(fake)["graphs"]["offroad"]["files"]
    spoil(fake, graph[f"tiles/offroad/{BUILD}/tiles.tar"])
    out = second.finishes()
    assert "--fresh" not in second.fired()[0]
    assert "the offroad graph is built again" in out
    assert f"tiles/standard/{BUILD}/routemaker-graph.json" in second.found()
    assert f"tiles/offroad/{BUILD}/routemaker-graph.json" not in second.found()


# --- the copy never costs the build ------------------------------------------------------------


@pytest.mark.parametrize("what", ["progress_fails", "progress_dump_fails"])
def test_a_copy_that_fails_is_one_warning_and_the_build_goes_on(fake, boxes, what) -> None:
    first, _ = boxes
    (first.dir / what).touch()
    first.status(*["doing"] * 8, "succeeded")
    done = first.run()
    assert done.returncode == 0, done.stdout + done.stderr
    out = done.stdout + done.stderr
    assert out.count("WARNING: progress not copied to the bucket") == 1, out
    assert progress(fake) is None
    assert fake.in_bucket("out/SHA256SUMS").exists()


def test_a_copy_that_failed_is_tried_again(fake, boxes) -> None:
    first, _ = boxes
    (first.dir / "progress_fails").touch()

    def fixed() -> bool:
        if "upload failed" in log().lower():
            (first.dir / "progress_fails").unlink(missing_ok=True)
        return copied(fake)()

    def log() -> str:
        path = next(first.home.rglob("push.log"), None)
        return path.read_text() if path else ""

    assert "progress kept in the bucket" in first.reclaimed(
        lambda: fixed() and "progress kept" in (first.root / "run.log").read_text()
    )


# --- one box at a time -------------------------------------------------------------------------


def give_to(fake, box: str, when: int) -> None:
    fake.in_bucket("owner.txt").write_text(f"box={box}\nclaimed={when}\n")


def test_a_running_box_that_lost_the_run_stands_down(fake, boxes) -> None:
    first, _ = boxes
    first.status(*["doing"] * 500)
    proc = subprocess.Popen(
        [*first.argv, fake.url],
        env=first.env,
        cwd=first.root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        until(copied(fake))
        give_to(fake, B, int(time.time()) + 5)
        assert proc.wait(timeout=60) == 3
    finally:
        proc.kill()
    assert first.boot_lines() == []
    assert (first.dir / "powered_off").exists()
    assert not fake.in_bucket("out").exists() and not fake.in_bucket("failed").exists()


def test_a_box_that_lost_the_run_does_not_upload_over_it(fake, boxes) -> None:
    first, _ = boxes
    first.rebuild_makes(None)
    script = first.dir / "on_fire"
    script.write_text(
        f"#!/bin/sh\nprintf 'box={B}\\nclaimed=99999999999\\n' >'{fake.in_bucket('owner.txt')}'\n"
    )
    first.status("succeeded")
    done = first.run(CLOUD_PROGRESS_S="3600")
    assert done.returncode == 3, done.stdout + done.stderr
    assert not fake.in_bucket("out/SHA256SUMS").exists()


def test_a_command_run_again_after_a_restart_does_not_take_the_run_back(fake, boxes) -> None:
    first, _ = boxes
    give_to(fake, B, 2000)
    done = first.run(CLOUD_LAUNCHED="1000")  # SSM ran the first launch's command again
    assert done.returncode == 3
    assert owner(fake) == f"box={B}" and first.fired() == []


def test_a_later_command_moves_the_run_back_with_the_newer_progress(fake, boxes) -> None:
    first, second = boxes
    first.reclaimed(copied(fake))
    second.rebuild_makes(graphs=("standard",))
    second.reclaimed(copied(fake, "standard"))
    assert progress(fake)["box"] == B

    first.boots()
    first.rebuild_makes(None)
    out = first.finishes()

    assert "progress of this run that this box does not hold" in out
    assert owner(fake) == f"box={A}"
    assert "--fresh" not in first.fired()[-1]
    assert f"tiles/standard/{BUILD}/routemaker-graph.json" in first.found()


def test_a_box_that_comes_back_carries_its_own_run_on(fake, boxes) -> None:
    first, _ = boxes
    first.reclaimed(copied(fake))
    out = first.finishes("--from-boot")
    assert len(first.fired()) == 1
    assert "/cloud-in/progress.dump" not in first.calls()
    assert "does not hold" not in out


@pytest.fixture
def metadata():
    """`metadata(ID)`: the address of an instance metadata service that says so."""
    servers = []

    def serve(instance: str) -> str:
        class Imds(http.server.BaseHTTPRequestHandler):
            def do_PUT(self):  # noqa: N802
                self.answer(b"token")

            def do_GET(self):  # noqa: N802
                if self.path.endswith("/meta-data/instance-id"):
                    self.answer(instance.encode())
                else:
                    self.send_error(404)

            def answer(self, body: bytes) -> None:
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Imds)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield serve
    for server in servers:
        server.shutdown()


def by_metadata(machine: Machine, address: str) -> None:
    del machine.env["CLOUD_BOX_ID"]
    machine.env.update(CLOUD_IMDS=address, no_proxy="127.0.0.1", NO_PROXY="127.0.0.1")


def test_a_box_whose_metadata_answers_late_keeps_the_run_it_claimed(fake, boxes, metadata) -> None:
    first, _ = boxes
    by_metadata(first, "http://127.0.0.1:9")  # nothing answers there
    first.reclaimed(copied(fake))
    claimed = owner(fake)
    assert claimed.startswith("box=box-")

    first.env["CLOUD_IMDS"] = metadata(A)
    first.finishes("--from-boot")

    assert owner(fake) == claimed
    assert len(first.fired()) == 1


def test_a_box_is_named_by_its_instance_id_and_keeps_it_when_metadata_is_silent(
    fake, boxes, metadata
) -> None:
    first, _ = boxes
    by_metadata(first, metadata(A))
    first.reclaimed(copied(fake))
    assert owner(fake) == f"box={A}"
    first.env["CLOUD_IMDS"] = "http://127.0.0.1:9"
    first.finishes("--from-boot")
    assert owner(fake) == f"box={A}"


def test_a_disk_copied_to_another_instance_does_not_pass_for_the_first(
    fake, boxes, metadata
) -> None:
    first, _ = boxes
    by_metadata(first, metadata(A))
    first.reclaimed(copied(fake))
    first.env["CLOUD_IMDS"] = metadata(B)
    done = first.run("--from-boot")
    assert done.returncode == 3, done.stdout + done.stderr
    assert owner(fake) == f"box={A}"


@pytest.mark.parametrize("text", ["", "box=\n", "<html>no</html>\n"])
def test_an_owner_that_cannot_be_read_is_not_another_box(fake, boxes, text) -> None:
    first, _ = boxes
    first.reclaimed(copied(fake))
    fake.in_bucket("owner.txt").write_text(text)
    out = first.finishes("--from-boot")
    assert "cannot read" in out and "on another box now" not in out
    assert len(first.fired()) == 1


def test_a_claim_that_could_not_be_written_down_is_not_sent(tmp_path) -> None:
    """A full disk: an empty owner.txt in the bucket would name nobody."""
    script = BOX.read_text()
    function = script[script.index("claim_run() {") :]
    function = function[: function.index("\n}\n") + 3]
    (tmp_path / "claim.txt").symlink_to("/dev/full")
    aws = tmp_path / "aws"
    aws.write_text(f"#!/bin/sh\ntouch {tmp_path}/sent\n")
    aws.chmod(0o755)
    done = subprocess.run(
        ["bash", "-c", f'note() {{ echo "$*"; }}; {function} claim_run 1'],
        env={**os.environ, "tmp": str(tmp_path), "box_id": A, "AWS": str(aws), "url": "s3://b/r"},
        capture_output=True,
        text=True,
    )
    assert "WARNING: could not write s3://b/r/owner.txt" in done.stdout
    assert not (tmp_path / "sent").exists()


# --- the Census setting file, which a save point lists ------------------------------------------


@pytest.fixture
def census_boxes(fake, boxes):
    """Two boxes on a --census run whose save point lists the setting file, and
    `--census`'s downloads failing (a warning: the runs go on)."""
    for box in boxes:
        box.env["CLOUD_CURL"] = "false"
        (box.dir / "census_fails").touch()  # the fake rebuild leaves the file on_fire made
    first, _ = boxes
    first.rebuild_makes("facilities", files=("rebuild/setting.json",), staging=False)
    first.reclaimed(copied(fake, point="facilities.json"), "--census")
    return boxes


def test_a_refire_keeps_the_setting_file_its_save_point_lists(census_boxes) -> None:
    first, _ = census_boxes
    first.rebuild_makes(None)
    first.finishes("--census", "--refire")
    assert "--fresh" not in first.fired()[-1]
    assert "rebuild/setting.json" in first.found()


def test_a_takeover_whose_fire_failed_keeps_the_setting_file(census_boxes) -> None:
    _, second = census_boxes
    (second.dir / "rebuild_now_fails").touch()
    assert second.run("--census").returncode == 1
    (second.dir / "rebuild_now_fails").unlink()
    second.boots()
    second.finishes("--census")
    assert "--fresh" not in second.fired()[-1]
    assert "rebuild/setting.json" in second.found()


def test_a_fresh_fire_finds_no_earlier_setting_file(census_boxes) -> None:
    first, _ = census_boxes
    first.rebuild_makes(None)
    first.finishes("--census", "--refire", "--fresh")
    assert "rebuild/setting.json" not in first.found()


def test_a_takeover_finds_no_other_runs_setting_file(fake, boxes) -> None:
    first, second = boxes
    for box in boxes:
        box.env["CLOUD_CURL"] = "false"
        (box.dir / "census_fails").touch()
    first.reclaimed(copied(fake), "--census")  # a save point made without one
    stale = second.data / "rebuild" / "setting.json"
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text("another run's")
    second.finishes("--census")
    assert "--fresh" not in second.fired()[-1]
    assert "rebuild/setting.json" not in second.found()


def test_refire_fresh_clears_the_progress(fake, boxes) -> None:
    first, _ = boxes
    first.reclaimed(copied(fake))
    first.rebuild_makes(None)
    first.reclaimed(lambda: len(first.fired()) == 2, "--refire", "--fresh")
    assert "--fresh" in first.fired()[-1]
    assert progress(fake) is None


# --- box_progress.py by itself -----------------------------------------------------------------


@pytest.fixture
def pushed(fake, tmp_path, monkeypatch):
    """A DATA_ROOT with a save point, and `push()` on it."""
    machine = Machine(fake, "one", A)
    for name in ("extracts", "rebuild", "elevation"):
        (machine.data / name).mkdir(parents=True, exist_ok=True)
    (machine.data / "extracts/source.osm.pbf").write_text("source")
    machine.rebuild_makes()
    subprocess.run([machine.dir / "on_fire", machine.data], check=True)
    for key, value in machine.env.items():
        monkeypatch.setenv(key, value)
    (tmp_path / "scratch").mkdir()
    # As box-rebuild.sh unpacks it: whole-second times.
    (machine.data / "elevation" / "N38W077.hgt").write_text("sent from home")
    os.utime(machine.data / "elevation" / "N38W077.hgt", (1_700_000_000, 1_700_000_000))
    subprocess.run(
        ["tar", "-C", machine.data, "-cf", tmp_path / "elevation.tar", "elevation"], check=True
    )
    (machine.root / "build").mkdir()

    def push(action="push", *flags: str, **more: str) -> int:
        options = {
            "run-url": fake.url,
            "data-root": machine.data,
            "record": tmp_path / "record.json",
            "box": A,
            "aws": machine.env["CLOUD_AWS"],
            "docker": machine.env["CLOUD_DOCKER"],
            "build-dir": machine.root / "build",
            "scratch": tmp_path / "scratch",
            "elevation-tar": fake.root / "elevation.tar",
            "min-free": 0,
            "retry-s": 0,
            **{k.replace("_", "-"): v for k, v in more.items()},
        }
        return box_progress.main([action, *flags, *(f"--{k}={v}" for k, v in options.items())])

    return machine, push


def test_a_save_point_replaced_while_it_is_copied_is_not_published(
    fake, pushed, monkeypatch
) -> None:
    machine, push = pushed
    real = box_progress.Box.put
    point = machine.data / "rebuild/checkpoint/classification.json"

    def replaced(self, path, key):
        real(self, path, key)
        if point.exists():
            data = json.loads(point.read_text())
            point.unlink()
            point.with_name("later.json").write_text(json.dumps({**data, "job_id": 8}))

    monkeypatch.setattr(box_progress.Box, "put", replaced)
    assert push() == 0
    assert progress(fake) is None
    assert push() == box_progress.SENT
    assert progress(fake)["save_point"]["name"] == "later.json"


def test_a_file_that_is_not_the_one_its_manifest_records_is_not_sent(fake, pushed) -> None:
    machine, push = pushed
    (machine.data / "extracts/merged.osm.pbf").write_text("newer")
    assert push() == 0
    assert progress(fake) is None


def test_only_the_segments_schema_is_sent_again_and_only_after_a_later_step(fake, pushed) -> None:
    machine, push = pushed

    def step_done(steps: int) -> None:
        (machine.dir / "staging_schema").write_text(f"rm:{TOKEN} 5 2 {steps}\n")

    assert push() == box_progress.SENT
    step_done(1)
    assert push(dump_every_s="0") == 0, "no step works on the schema after the classification"
    (machine.data / "rebuild/checkpoint/classification.json").unlink()
    machine.rebuild_makes("segments")
    subprocess.run([machine.dir / "on_fire", machine.data], check=True)
    assert push() == box_progress.SENT
    first = progress(fake)
    assert push(dump_every_s="0") == 0
    step_done(2)
    assert push(dump_every_s="3600") == 0
    assert push(dump_every_s="0") == box_progress.SENT
    now = progress(fake)
    assert now["dump"] != first["dump"] and now["save_point"] == first["save_point"]
    assert not fake.in_bucket(f"progress/files/{first['dump']['sha256']}").exists()


def test_only_elevation_the_rebuild_fetched_is_sent(fake, pushed) -> None:
    machine, push = pushed
    (machine.data / "elevation" / "N39W078.hgt").write_text("fetched here")
    assert push() == box_progress.SENT
    others = progress(fake)["others"]
    assert [name for name in others if name.startswith("elevation/")] == ["elevation/N39W078.hgt"]


def test_a_schema_of_another_build_is_not_sent(fake, pushed) -> None:
    machine, push = pushed
    (machine.dir / "staging_schema").write_text("rm:other 5 2 0\n")
    assert push() == 0
    assert progress(fake) is None


def test_a_full_disk_is_said_and_nothing_is_dumped(fake, pushed, capsys) -> None:
    _, push = pushed
    assert push(min_free=str(1 << 60)) == 1
    assert "too little for a dump" in capsys.readouterr().out


def test_a_boxs_own_progress_never_replaces_what_it_holds(fake, pushed, capsys) -> None:
    """Killed between PROGRESS.json and its own record of it, a box finds progress in the bucket
    newer than its record: its own, older than its disk."""
    machine, push = pushed
    assert push() == box_progress.SENT
    path = fake.in_bucket("progress/PROGRESS.json")
    now = json.loads(path.read_text())
    path.write_text(json.dumps({**now, "newest_ns": now["newest_ns"] + 10**9}))

    def peek(*flags: str) -> str:
        capsys.readouterr()
        assert push("peek", *flags) == 0
        return capsys.readouterr().out.strip()

    assert peek("--holds") == "keep"
    assert peek() == "take", "a box that has not fired holds nothing"
    path.write_text(json.dumps({**json.loads(path.read_text()), "box": B}))
    assert peek("--holds") == "take", "another box went further"
    path.write_text(json.dumps({**json.loads(path.read_text()), "box": A}))
    (machine.data / "rebuild/checkpoint/classification.json").unlink()
    assert peek("--holds") == "take", "its own copy is gone"


def test_paths_outside_data_root_are_refused() -> None:
    for path in ("/etc/passwd", "../x", "rebuild/../../x", "", None):
        with pytest.raises(box_progress.Problem):
            box_progress.inside(path)
