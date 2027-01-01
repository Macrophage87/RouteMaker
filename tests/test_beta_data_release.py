"""scripts/beta/data-release.sh: a live map's open data download published as a GitHub release
(the owner, 2026-12-22: "map releases also should trigger data releases", "on github", "with a
link between the two"), against a stub compose (the export) and a stub curl (GitHub)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "beta" / "data-release.sh"
BUILD = "20261218T135804Z"
TOKEN = "github_pat_SECRET"

pytestmark = pytest.mark.skipif(not shutil.which("flock"), reason="needs flock")

# The export: writes what export_open_data writes into the folder mounted at /data/exports.
STUB_COMPOSE = """#!/bin/sh
echo "compose $*" >> "$STUB_LOG"
[ -n "${STUB_EXPORT_FAIL:-}" ] && exit "$STUB_EXPORT_FAIL"
out=""
while [ $# -gt 0 ]; do
  case "$1" in
    -v) case "$2" in *:/data/exports) out=${2%:/data/exports} ;; esac; shift 2 ;;
    *) shift ;;
  esac
done
d="$out/routemaker-data-2026-12-22"
mkdir -p "$d"
printf '# RouteMaker open data, 2026-12-22\\n\\nRatings for every road.\\n\\n' > "$d/README.md"
printf '## Files\\n\\n- the gpkg\\n\\n## Layers\\n\\nlots\\n' >> "$d/README.md"
for k in gpkg csv geojson; do echo "$k" > "$out/routemaker-data-2026-12-22-$k.zip"; done
for k in ${STUB_MORE_ZIPS:-}; do echo "$k" > "$out/routemaker-data-2026-12-22-$k.zip"; done
echo included > "$out/routemaker-data-2026-12-22-sources.csv"
echo sums > "$out/routemaker-data-2026-12-22-SHA256SUMS"
[ -n "${STUB_SWAP_DURING:-}" ] && ln -sfn "$STUB_SWAP_DURING" "$STUB_TILES/current"
exit 0
"""

# GitHub: a tag lookup answers 404 unless $STUB_EXISTING holds a release; a POST makes one.
STUB_CURL = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["STUB_LOG"], "a") as log:
    log.write("curl " + " ".join(args) + "\\n")
url = args[-1]
headers = [args[i + 1] for i, a in enumerate(args) if a == "-H"]
for h in headers:
    if h.startswith("@"):
        with open(os.environ["STUB_LOG"], "a") as log:
            log.write("headers " + open(h[1:]).read().replace("\\n", "|") + "\\n")
if "/releases/tags/" in url:
    existing = os.environ.get("STUB_EXISTING", "")
    if existing and url.endswith("/" + os.environ.get("STUB_EXISTING_TAG", "")):
        print(open(existing).read()); sys.exit(0)
    print('{"message": "Not Found"}'); sys.exit(22)
if url.endswith("/releases"):
    body = json.loads(args[args.index("-d") + 1])
    with open(os.environ["STUB_BODY"], "w") as f:
        json.dump(body, f)
    url = "https://github.com/x/y/releases/tag/" + body["tag_name"]
    print(json.dumps({"id": 42, "html_url": url, "assets": []}))
    sys.exit(0)
if "/releases/assets/" in url:
    print("{}"); sys.exit(0)
if "/assets?name=" in url:
    if os.environ.get("STUB_UPLOAD_FAIL") and url.endswith(os.environ["STUB_UPLOAD_FAIL"]):
        print('{"message": "boom"}'); sys.exit(22)
    import shutil
    shutil.copy(args[args.index("-T") + 1], os.environ["STUB_KEPT"])
    print("{}"); sys.exit(0)
sys.exit(3)
"""


class Box:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.state, self.src, self.data = tmp / "state", tmp / "src", tmp / "data"
        (self.src / "scripts" / "beta").mkdir(parents=True)
        (self.src / "frontend" / "src" / "amenity-data").mkdir(parents=True)
        (self.src / "frontend" / "src" / "amenity-data" / "bike-parking.json").write_text("{}\n")
        shutil.copytree(REPO / "scripts" / "rating_model", self.src / "scripts" / "rating_model")
        shutil.copy(REPO / "LICENSE", self.src / "LICENSE")
        self.kept = tmp / "kept"
        self.kept.mkdir()
        compose = self.src / "scripts" / "beta" / "beta-compose.sh"
        compose.write_text(STUB_COMPOSE)
        compose.chmod(0o755)
        self.tiles = self.data / "tiles" / "standard"
        (self.tiles / BUILD).mkdir(parents=True)
        (self.tiles / "current").symlink_to(BUILD)
        (self.state / "github").mkdir(parents=True)
        (self.state / "github" / "data-release-token").write_text(TOKEN + "\n")
        self.vars = tmp / "vars.sh"
        self.vars.write_text(
            f"RM_STATE={self.state}\nRM_SRC={self.src}\nRM_DATA={self.data}\n"
            "RM_DATA_RELEASE_MIN_GB=0\n"
        )
        self.bin = tmp / "bin"
        self.bin.mkdir()
        (self.bin / "curl").write_text(STUB_CURL)
        (self.bin / "curl").chmod(0o755)
        self.notes = tmp / "notes.md"
        self.notes.write_text(
            "RouteMaker map, December 18, 2026\n- The map reaches Pittsburgh\n"
            "![A picture](images/x.png)\n"
        )
        self.log = tmp / "calls.log"
        self.body = tmp / "body.json"

    def run(self, stdout=subprocess.PIPE, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(SCRIPT), BUILD, str(self.notes), "v0.46.0"],
            stdout=stdout,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
            env={
                "PATH": f"{self.bin}:{os.environ['PATH']}",
                "HOME": str(self.tmp),
                "RM_VARS": str(self.vars),
                "STUB_LOG": str(self.log),
                "STUB_BODY": str(self.body),
                "STUB_TILES": str(self.tiles),
                "STUB_KEPT": str(self.kept),
                **env,
            },
        )

    def calls(self) -> str:
        return self.log.read_text() if self.log.exists() else ""

    def released(self) -> str:
        path = self.state / "data-release" / "released"
        return path.read_text() if path.exists() else ""


@pytest.fixture
def box(tmp_path: Path) -> Box:
    return Box(tmp_path)


def test_it_exports_makes_the_release_with_the_notes_and_uploads_the_five_files(box) -> None:
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    calls = box.calls()
    # The small one-shot container, never a second api (the beta's memory budget).
    assert " migrate ./manage.py export_open_data --out /data/exports" in calls
    assert " api " not in calls
    assert "--no-arlington --date 2026-12-18" in calls
    body = json.loads(box.body.read_text())
    assert body["tag_name"] == "data-2026-12-18" and body["target_commitish"] == "main"
    assert body["make_latest"] == "true" and BUILD in body["name"]
    text = body["body"]
    assert text.startswith("- The map reaches Pittsburgh")  # the title line and picture left out
    assert "![" not in text
    link = f"https://github.com/Macrophage87/RouteMaker/blob/v0.46.0/docs/releases/maps/{BUILD}.md"
    assert f"Map notes: {link}" in text
    assert "## Files" in text and "Ratings for every road." in text and "## Layers" not in text
    uploads = [line for line in calls.splitlines() if "/assets?name=" in line]
    names = sorted(line.rsplit("name=", 1)[1] for line in uploads)
    assert names == [
        "routemaker-data-2026-12-22-SHA256SUMS",
        "routemaker-data-2026-12-22-csv.zip",
        "routemaker-data-2026-12-22-geojson.zip",
        "routemaker-data-2026-12-22-gpkg.zip",
        "routemaker-data-2026-12-22-sources.csv",
        "routemaker-rating-models-2026-12-18.zip",
    ]
    assert "`rating-models` zip" in text
    assert box.released() == f"{BUILD} https://github.com/x/y/releases/tag/data-2026-12-18\n"
    assert not (box.data / "exports" / BUILD).exists()  # on GitHub now
    # Run again: published already, nothing sent.
    box.log.unlink()
    assert box.run().returncode == 0 and "curl" not in box.calls()


def test_every_areas_zips_go_out(box) -> None:
    done = box.run(STUB_MORE_ZIPS="area-1-gpkg area-2-gpkg")
    assert done.returncode == 0, done.stdout
    kept = {path.name for path in box.kept.iterdir()}
    assert {f"routemaker-data-2026-12-22-area-{n}-gpkg.zip" for n in (1, 2)} <= kept


def test_the_rating_models_go_out_as_they_are_in_the_checkout_with_their_checksum(box) -> None:
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    name = "routemaker-rating-models-2026-12-18"
    model = REPO / "scripts" / "rating_model"
    files = {str(f.relative_to(model)): f for f in model.rglob("*")} | {"LICENSE": REPO / "LICENSE"}
    with zipfile.ZipFile(box.kept / f"{name}.zip") as z:
        assert sorted(z.namelist()) == [
            f"{name}/{n}"
            for n in (
                "LICENSE",
                "README.md",
                "features.py",
                "models/junctions.json.xz",
                "models/paths.json.xz",
                "models/streets.json.xz",
                "rating_model.py",
            )
        ]
        for n in z.namelist():
            assert z.read(n) == files[n.removeprefix(f"{name}/")].read_bytes()
    digest = hashlib.sha256((box.kept / f"{name}.zip").read_bytes()).hexdigest()
    sums = (box.kept / "routemaker-data-2026-12-22-SHA256SUMS").read_text()
    assert sums == f"sums\n{digest}  {name}.zip\n"


def test_missing_models_stop_the_release_before_github(box) -> None:
    (box.src / "scripts" / "rating_model" / "models" / "streets.json.xz").unlink()
    done = box.run()
    assert done.returncode == 1 and "could not zip the rating models" in done.stdout
    assert "/releases" not in box.calls()


def test_a_spot_fixed_copy_of_the_map_is_that_map(box) -> None:
    (box.tiles / "current").unlink()
    (box.tiles / "current").symlink_to(f"{BUILD}-1")  # manage.py spot_fix_routers
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert box.released().startswith(f"{BUILD} ")


def test_the_token_is_sent_in_a_header_file_and_never_on_a_command_line(box) -> None:
    done = box.run()
    assert done.returncode == 0, done.stdout + done.stderr
    calls = box.calls().splitlines()
    assert any(line.startswith("headers ") and TOKEN in line for line in calls)
    assert not any(TOKEN in line for line in calls if not line.startswith("headers "))
    assert TOKEN not in done.stdout + done.stderr
    assert not list((box.state / "data-release").glob("hdr.*"))  # removed


def test_a_map_swapped_during_the_export_publishes_nothing(box) -> None:
    (box.tiles / "20261230T000000Z").mkdir()
    done = box.run(STUB_SWAP_DURING="20261230T000000Z")
    assert done.returncode == 1
    assert "the map changed during the export" in done.stdout
    assert "/releases" not in box.calls() and box.released() == ""
    assert (box.state / "data-release" / "failed").read_text().startswith(f"{BUILD} ")


def test_a_map_no_longer_served_or_a_failed_export_is_a_failure(box) -> None:
    (box.tiles / "current").unlink()
    (box.tiles / "current").symlink_to("other")
    assert box.run().returncode == 1 and "compose" not in box.calls()
    (box.tiles / "current").unlink()
    (box.tiles / "current").symlink_to(BUILD)
    done = box.run(STUB_EXPORT_FAIL="1")
    assert done.returncode == 1 and "export_open_data failed" in done.stdout
    done = box.run(STUB_EXPORT_FAIL="137")
    assert done.returncode == 1 and "out of memory" in done.stdout
    assert "/releases" not in box.calls()


def test_a_release_left_part_way_has_its_files_replaced(box) -> None:
    existing = box.tmp / "existing.json"
    existing.write_text(
        json.dumps(
            {
                "id": 7,
                "html_url": "https://github.com/x/y/releases/tag/data-2026-12-18",
                "name": f"RouteMaker data, map of 2026-12-18 ({BUILD})",
                "assets": [{"id": 99, "name": "routemaker-data-2026-12-22-gpkg.zip"}],
            }
        )
    )
    done = box.run(STUB_EXISTING=str(existing), STUB_EXISTING_TAG="data-2026-12-18")
    assert done.returncode == 0, done.stdout + done.stderr
    calls = box.calls()
    assert not box.body.exists()  # no second release
    lines = calls.splitlines()
    deleted = [n for n, line in enumerate(lines) if "/releases/assets/99" in line]
    uploads = [n for n, line in enumerate(lines) if "/releases/7/assets?name=" in line]
    assert len(deleted) == 1 and "-X DELETE" in lines[deleted[0]]
    assert len(uploads) == 6 and deleted[0] < uploads[0]
    assert all(" -T " in lines[n] for n in uploads)  # streamed, never read into memory


def test_another_maps_release_that_day_takes_the_build_as_its_tag(box) -> None:
    existing = box.tmp / "existing.json"
    existing.write_text(json.dumps({"id": 7, "html_url": "u", "name": "map 20261218T010101Z"}))
    done = box.run(STUB_EXISTING=str(existing), STUB_EXISTING_TAG="data-2026-12-18")
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads(box.body.read_text())["tag_name"] == f"data-{BUILD}"


def test_a_failed_upload_is_recorded_for_the_next_try(box) -> None:
    done = box.run(STUB_UPLOAD_FAIL="csv.zip")
    assert done.returncode == 1 and "the next try replaces the files" in done.stdout
    assert box.released() == ""
    assert (box.state / "data-release" / "failed").exists()


def test_an_older_map_after_a_rollback_is_not_the_latest_release(box) -> None:
    released = box.state / "data-release" / "released"
    released.parent.mkdir(parents=True, exist_ok=True)
    released.write_text("20261225T141750Z https://x/y\n")
    assert box.run().returncode == 0
    assert json.loads(box.body.read_text())["make_latest"] == "false"


def test_its_output_stays_in_the_log_it_trims(box) -> None:
    # The agent opens the log for it (`>>`): the trim must not put another file in its place.
    log = box.state / "data-release" / "log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(f"old {n}\n" for n in range(2100)))
    with log.open("a") as out:
        done = box.run(stdout=out)
    assert done.returncode == 0
    lines = log.read_text().splitlines()
    assert lines[0] == "old 100" and any("published: https://" in line for line in lines[-3:])


def test_no_token_is_a_failure_before_anything_runs(box) -> None:
    (box.state / "github" / "data-release-token").unlink()
    done = box.run()
    assert done.returncode == 1 and "no token" in done.stdout
    assert box.calls() == ""


def test_an_unexpected_exit_still_leaves_the_failed_record(box) -> None:
    # A README the release text cannot read: no fail() call, set -e stops the script.
    broken = box.tmp / "broken-python"
    broken.write_text("#!/bin/sh\nexit 9\n")
    broken.chmod(0o755)
    done = box.run(RM_PY=str(broken))
    assert done.returncode != 0
    assert (box.state / "data-release" / "failed").read_text().startswith(f"{BUILD} ")
    assert box.released() == ""


def test_an_export_folder_it_cannot_make_is_named(box) -> None:
    # As on the beta, 2026-12-27: $RM_DATA is root's and the log said only "Permission denied".
    # A file in the folder's place fails the same way for every user, root included.
    (box.data / "exports").write_text("")
    done = box.run()
    assert done.returncode == 1
    assert f"cannot make or write {box.data}/exports; make it once with sudo" in done.stdout
    assert (box.state / "data-release" / "failed").read_text().startswith(f"{BUILD} ")
    assert box.calls() == ""


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes anywhere")
def test_an_export_folder_of_another_user_is_named(box) -> None:
    (box.data / "exports").mkdir(mode=0o555)
    done = box.run()
    assert done.returncode == 1 and "cannot make or write" in done.stdout
    assert box.calls() == ""


def test_a_run_stopped_from_outside_is_a_failure_and_leaves_no_token_behind(box) -> None:
    # 2026-12-29: systemd ended the run with the pass that started it, and nothing said so.
    left = box.state / "data-release" / "hdr.abc123"
    left.parent.mkdir()
    left.write_text(f"Authorization: Bearer {TOKEN}\n")
    compose = box.src / "scripts" / "beta" / "beta-compose.sh"
    compose.write_text("#!/bin/sh\nkill -TERM $PPID\n")
    done = box.run()
    assert done.returncode == 143 and "FAILED: stopped by a signal" in done.stdout
    assert (box.state / "data-release" / "failed").read_text().startswith(f"{BUILD} ")
    assert list((box.state / "data-release").glob("hdr.*")) == []
