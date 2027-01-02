"""scripts/beta/zenodo_release.py: a data release copied to Zenodo for its DOI (the owner,
2026-12-31), against a small server standing in for GitHub and Zenodo."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "beta" / "zenodo_release.py"
BUILD, NEXT = "20261218T135804Z", "20270105T010203Z"
REPO = "https://github.com/Macrophage87/RouteMaker/releases/tag"
URL = f"{REPO}/data-2026-12-18"
BODY = (
    "- The map reaches Pittsburgh\n\n# RouteMaker open data, 2026-12-18\n\n"
    "Ratings for every road & trail.\n\n## Files\n\n- the gpkg\n"
)


class Web:
    """GitHub's one release and Zenodo's deposits, as their APIs answer."""

    def __init__(self) -> None:
        self.files = {"a-gpkg.zip": b"g" * 300_000, "a-SHA256SUMS": b"sums"}
        self.release_body, self.name = BODY, "RouteMaker data"
        self.deposits: dict[int, dict] = {}
        self.calls: list[tuple[str, str, str]] = []
        self.break_on = ""  # "METHOD path-part": answered with a 500
        self.spoil = False
        self.refuse = False
        self.breaks = 10**9  # how many times
        self.cut = 0  # downloads still to stop half-way
        web = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def handle_any(self):
                size = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(size)
                web.calls.append((self.command, self.path, self.headers.get("Authorization") or ""))
                code, answer = web.answer(self.command, self.path, body)
                raw = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
                self.send_response(code)
                half = web.cut > 0 and self.path.startswith("/download/")
                self.send_header("Content-Length", str(len(raw) if code != 204 else 0))
                self.end_headers()
                if code != 204:
                    self.wfile.write(raw[: len(raw) // 2] if half else raw)
                if half:
                    web.cut -= 1
                    self.close_connection = True

            do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = handle_any  # noqa: N815

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.at = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def release(self) -> dict:
        return {
            "id": 7,
            "name": self.name,
            "html_url": URL,
            "published_at": "2026-12-20T13:00:00Z",
            "body": self.release_body,
            "assets": [
                {
                    "name": name,
                    "size": len(data),
                    "state": "uploaded",
                    "digest": f"sha256:{hashlib.sha256(data).hexdigest()}",
                    "browser_download_url": f"{self.at}/download/{name}",
                }
                for name, data in self.files.items()
            ],
        }

    def new(self, files: dict) -> dict:
        number = 100 + len(self.deposits)
        self.deposits[number] = {"files": dict(files), "submitted": False, "metadata": {}}
        return self.shown(number)

    def shown(self, number: int) -> dict:
        deposit = self.deposits[number]
        links = {"bucket": f"{self.at}/z/files/{number}", "html": f"{self.at}/deposit/{number}"}
        out = {"id": number, "submitted": deposit["submitted"], "links": links}
        if deposit["submitted"]:
            out["doi"] = f"10.5281/zenodo.{number}"
        return out

    def answer(self, method: str, path: str, body: bytes):
        if self.break_on and re.fullmatch(self.break_on, f"{method} {path}"):
            self.breaks -= 1
            if self.breaks >= 0:
                return 500, {"message": "boom"}
        if path.startswith("/download/"):
            return 200, self.files[path.rsplit("/", 1)[1]]
        if path.startswith("/gh/"):
            if method == "PATCH":
                self.release_body = json.loads(body)["body"]
            return 200, self.release()
        if found := re.fullmatch(r"/z/files/(\d+)/(.+)", path):
            if self.refuse:
                return 403, {"message": "no"}
            self.deposits[int(found[1])]["files"][found[2]] = body
            digest = hashlib.md5(b"other" if self.spoil else body).hexdigest()
            return 201, {"checksum": f"md5:{digest}"}
        if path == "/z/deposit/depositions":
            return 201, self.new({})
        if path == "/z/deposit/depositions?size=1":
            return 200, []
        found = re.fullmatch(r"/z/deposit/depositions/(\d+)(/.*)?", path)
        number, rest = int(found[1]), found[2] or ""
        if number not in self.deposits:
            return 404, {"message": "gone"}
        deposit = self.deposits[number]
        if rest == "/actions/newversion":
            assert deposit["submitted"]
            draft = self.new(deposit["files"])
            draft_at = f"{self.at}/z/deposit/depositions/{draft['id']}"
            return 201, {"id": number, "links": {"latest_draft": draft_at}}
        if rest == "/files":
            return 200, [
                {"id": name, "filename": name, "checksum": hashlib.md5(data).hexdigest()}
                for name, data in deposit["files"].items()
            ]
        if rest.startswith("/files/"):
            assert method == "DELETE" and not deposit["submitted"]
            del deposit["files"][rest.removeprefix("/files/")]
            return 204, b""
        if rest == "/actions/publish":
            deposit["submitted"] = True
            return 202, self.shown(number)
        if method == "PUT":
            deposit["metadata"] = json.loads(body)["metadata"]
        return 200, self.shown(number)


class Box:
    def __init__(self, tmp: Path) -> None:
        self.web, self.state = Web(), tmp / "state"
        self.dir = self.state / "zenodo"
        self.dir.mkdir(parents=True)
        (self.dir / "token").write_text("ZTOKEN\n")
        (self.state / "github").mkdir()
        (self.state / "github" / "data-release-token").write_text("GTOKEN\n")

    def run(self, *args: str) -> subprocess.CompletedProcess:
        env = {
            "PATH": os.environ["PATH"],
            "RM_STATE": str(self.state),
            "RM_ZENODO_API": f"{self.web.at}/z",
            "RM_GITHUB_API": f"{self.web.at}/gh",
            "no_proxy": "127.0.0.1",
            "RM_ZENODO_WAITS": "0 0",
        }
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
            env=env,
            timeout=60,
        )

    def publish(self, build: str = BUILD, *more: str) -> subprocess.CompletedProcess:
        day = f"{build[:4]}-{build[4:6]}-{build[6:8]}"
        return self.run("publish", build, f"{REPO}/data-{day}", *more)

    def held(self, name: str) -> str:
        path = self.dir / name
        return path.read_text() if path.exists() else ""


@pytest.fixture
def box(tmp_path: Path):
    box = Box(tmp_path)
    yield box
    box.web.server.shutdown()
    box.web.server.server_close()


def test_a_release_is_copied_whole_published_under_odbl_and_its_doi_linked(box) -> None:
    done = box.publish()
    assert done.returncode == 0, done.stdout + done.stderr
    (deposit,) = box.web.deposits.values()
    assert deposit["submitted"] and deposit["files"] == box.web.files
    about = deposit["metadata"]
    names = [creator["name"] for creator in about["creators"]]
    assert names == ["Cieply, Stephen", "RouteMaker contributors"]
    assert about["license"] == "odbl-1.0" and about["upload_type"] == "dataset"
    assert about["title"] == "RouteMaker data, map of 2026-12-18" and about["version"] == BUILD
    assert "Ratings for every road &amp; trail." in about["description"]
    assert "Pittsburgh" not in about["description"] and URL in about["description"]
    assert "© OpenStreetMap contributors" in about["description"]
    assert "rating-models" not in about["description"]  # this one has none
    link = "https://doi.org/10.5281/zenodo.100"
    assert box.web.release_body == f"{BODY}\nDOI, to cite this release: {link}\n"
    assert box.held("published") == f"{BUILD} 100 10.5281/zenodo.100\n"
    assert not box.held("draft") and not box.held("failed")
    # Again: nothing is sent.
    box.web.calls.clear()
    assert box.publish().returncode == 0 and box.web.calls == []


def test_each_token_goes_only_to_its_own_service(box) -> None:
    done = box.publish()
    for _, path, token in box.web.calls:
        want = {"z": "Bearer ZTOKEN", "gh": "Bearer GTOKEN", "download": ""}
        assert token == want[path.split("/")[1]], path
    assert "TOKEN" not in done.stdout + done.stderr


def test_the_next_release_is_a_new_version_without_the_old_files(box) -> None:
    assert box.publish().returncode == 0
    box.web.files = {"b-gpkg.zip": b"new"}
    done = box.publish(NEXT)
    assert done.returncode == 0, done.stdout + done.stderr
    assert box.web.deposits[101]["files"] == {"b-gpkg.zip": b"new"}
    assert set(box.web.deposits[100]["files"]) == {"a-gpkg.zip", "a-SHA256SUMS"}
    assert box.held("published").splitlines()[1] == f"{NEXT} 101 10.5281/zenodo.101"


def test_a_run_that_stopped_part_way_carries_on_with_its_draft(box) -> None:
    box.web.break_on = "PUT /z/files/100/a-SHA256SUMS"
    done = box.publish()
    assert done.returncode == 1 and "a-SHA256SUMS answered 500" in done.stdout
    assert box.held("failed").startswith(f"{BUILD} ") and not box.held("published")
    box.web.break_on = ""
    box.web.calls.clear()
    done = box.publish()
    assert done.returncode == 0 and "already there: a-gpkg.zip" in done.stdout
    assert not any("a-gpkg.zip" in path for _, path, _ in box.web.calls)  # not sent again
    assert list(box.web.deposits) == [100] and box.web.deposits[100]["submitted"]
    assert box.web.deposits[100]["files"] == box.web.files
    assert not box.held("failed") and not box.held("copied")


def test_a_file_changed_on_github_since_is_sent_again(box) -> None:
    box.web.break_on = "PUT /z/files/100/a-SHA256SUMS"
    assert box.publish().returncode == 1
    box.web.break_on, box.web.files["a-gpkg.zip"] = "", b"newer"
    assert box.publish().returncode == 0
    assert box.web.deposits[100]["files"] == box.web.files


@pytest.mark.parametrize("how", ["refused", "cut"])
def test_a_dropped_connection_is_tried_again(box, how) -> None:
    if how == "cut":
        box.web.cut = 2
    else:
        box.web.break_on, box.web.breaks = "PUT /z/files/100/a-gpkg.zip", 2
    done = box.publish()
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.count("trying again") == 2
    assert box.web.deposits[100]["files"] == box.web.files


def test_a_token_zenodo_refuses_is_not_tried_again(box) -> None:
    box.web.refuse = True
    done = box.publish()
    assert done.returncode == 1 and "answered 403" in done.stdout
    assert "trying again" not in done.stdout


def test_published_but_not_recorded_is_recorded_and_never_published_twice(box) -> None:
    box.web.break_on = "PATCH .*"
    assert box.publish().returncode == 1
    assert box.web.deposits[100]["submitted"] and not box.held("published")
    box.web.break_on = ""
    box.web.calls.clear()
    assert box.publish().returncode == 0
    assert not any(path.endswith("/publish") for _, path, _ in box.web.calls)
    assert list(box.web.deposits) == [100]
    assert box.held("published") == f"{BUILD} 100 10.5281/zenodo.100\n"
    assert "10.5281/zenodo.100" in box.web.release_body


def test_a_copy_that_differs_is_never_published(box) -> None:
    box.web.spoil = True
    done = box.publish()
    assert done.returncode == 1 and "differs from GitHub's" in done.stdout
    assert not box.web.deposits[100]["submitted"]


def test_too_many_files_for_a_record_stops_before_zenodo(box) -> None:
    box.web.files = {f"{n}.zip": b"x" for n in range(101)}
    done = box.publish()
    assert done.returncode == 1 and "Zenodo takes 100 files" in done.stdout
    assert box.web.deposits == {}


def test_a_draft_is_filled_but_not_published_and_the_next_run_uses_it(box) -> None:
    done = box.publish(BUILD, "--draft")
    assert done.returncode == 0 and "/deposit/100" in done.stdout
    assert not box.web.deposits[100]["submitted"] and box.web.release_body == BODY
    assert box.publish().returncode == 0
    assert list(box.web.deposits) == [100]


def test_a_draft_deleted_on_zenodo_is_made_again(box) -> None:
    (box.dir / "draft").write_text(f"{BUILD} 55\n")
    assert box.publish().returncode == 0
    assert box.held("published").startswith(f"{BUILD} 100 ")


def test_check_says_whether_the_token_works(box) -> None:
    done = box.run("check")
    assert done.returncode == 0 and done.stdout.startswith("PASSED")
    box.web.break_on = "GET .*"
    done = box.run("check")
    assert done.returncode == 1 and done.stdout.startswith("FAILED")
    (box.dir / "token").unlink()
    assert "no Zenodo token" in box.run("check").stdout


def test_a_map_published_but_not_recorded_blocks_another_until_it_is_recorded(box) -> None:
    box.web.break_on = "PATCH .*"
    assert box.publish().returncode == 1
    box.web.break_on = ""
    done = box.publish(NEXT)
    assert done.returncode == 1 and f"{BUILD} is on Zenodo but not recorded" in done.stdout
    assert box.publish().returncode == 0 and box.publish(NEXT).returncode == 0
    assert [line.split()[:2] for line in box.held("published").splitlines()] == [
        [BUILD, "100"],
        [NEXT, "101"],
    ]


def test_an_older_map_never_becomes_the_newest_version(box) -> None:
    assert box.publish(NEXT).returncode == 0
    done = box.publish()
    assert done.returncode == 1 and "older map" in done.stdout
    assert list(box.web.deposits) == [100]


def test_only_that_maps_own_data_release_is_sent(box) -> None:
    for url in (f"{REPO}/v0.55.0", f"{REPO}/data-2026-12-19", URL.replace("Route", "Other")):
        done = box.run("publish", BUILD, url)
        assert done.returncode == 1 and "not the data release" in done.stdout
    box.web.name = "RouteMaker data, map of 2026-12-18 (20261218T010101Z)"
    done = box.publish()
    assert done.returncode == 1 and "is the data of 20261218T010101Z" in done.stdout
    assert box.web.deposits == {}


def test_a_stop_just_after_the_new_version_keeps_its_draft(box) -> None:
    assert box.publish().returncode == 0
    box.web.break_on = "GET /z/deposit/depositions/101"
    assert box.publish(NEXT).returncode == 1
    assert box.held("draft") == f"{NEXT} 101\n"
    box.web.break_on = ""
    assert box.publish(NEXT).returncode == 0
    assert list(box.web.deposits) == [100, 101]
