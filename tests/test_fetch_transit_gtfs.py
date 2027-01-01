"""scripts/fetch_transit_gtfs.py: a bad download never replaces the last good zip, and the
README keeps the rows of the feeds not fetched this time (review pipeline-2, TB-12)."""

from __future__ import annotations

import http.server
import importlib.util
import io
import sys
import threading
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _module():
    spec = importlib.util.spec_from_file_location(
        "fetch_transit_gtfs", REPO / "scripts" / "fetch_transit_gtfs.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


fetch_gtfs = _module()


def a_zip(*names: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name in names:
            archive.writestr(name, "x\n")
    return out.getvalue()


GOOD = a_zip(*sorted(fetch_gtfs.REQUIRED))


def test_a_good_zip_is_written_and_described(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(fetch_gtfs, "fetch", lambda url, headers: GOOD)

    assert fetch_gtfs.main(["--out-dir", str(tmp_path), "--only", "marc"]) == 0

    assert (tmp_path / "marc-gtfs.zip").read_bytes() == GOOD
    assert not list(tmp_path.glob("*.part"))
    assert "`marc-gtfs.zip`" in (tmp_path / "README.md").read_text()


def test_a_zip_that_holds_its_files_in_a_folder_is_taken(tmp_path, monkeypatch) -> None:
    folded = a_zip(*(f"siferry-gtfs_2026.1/{name}" for name in sorted(fetch_gtfs.REQUIRED)))
    monkeypatch.setattr(fetch_gtfs, "fetch", lambda url, headers: folded)

    assert fetch_gtfs.main(["--out-dir", str(tmp_path), "--only", "marc"]) == 0


def test_an_error_page_or_an_incomplete_zip_keeps_the_last_good_copy(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(fetch_gtfs, "fetch", lambda url, headers: GOOD)
    fetch_gtfs.main(["--out-dir", str(tmp_path), "--only", "marc", "--only", "vre"])
    before = (tmp_path / "README.md").read_text()

    for body in (b"<html>503 Service Unavailable</html>", a_zip("stops.txt")):
        monkeypatch.setattr(fetch_gtfs, "fetch", lambda url, headers, body=body: body)
        assert fetch_gtfs.main(["--out-dir", str(tmp_path), "--only", "marc"]) == 3
        assert (tmp_path / "marc-gtfs.zip").read_bytes() == GOOD
        assert not list(tmp_path.glob("*.part"))
        assert (tmp_path / "README.md").read_text() == before, "both rows are kept"


def test_a_feed_saved_by_hand_is_never_asked_for(tmp_path, monkeypatch, capsys) -> None:
    def asked(url, headers):
        raise AssertionError(url)

    monkeypatch.setattr(fetch_gtfs, "fetch", asked)
    mine = tmp_path / "njt-bus-gtfs.zip"
    mine.write_bytes(GOOD)

    only = ["--only", "njt-rail", "--only", "njt-river-line", "--only", "njt-bus"]
    assert fetch_gtfs.main(["--out-dir", str(tmp_path), *only]) == 0

    assert mine.read_bytes() == GOOD, "the owner's file is left as it is"
    assert capsys.readouterr().out.count("saved by hand, never fetched") == 2


def test_the_readme_keeps_the_rows_of_feeds_not_fetched_this_time(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(fetch_gtfs, "fetch", lambda url, headers: GOOD)
    fetch_gtfs.main(["--out-dir", str(tmp_path), "--only", "vre"])
    vre = next(line for line in (tmp_path / "README.md").read_text().splitlines() if "vre-" in line)

    fetch_gtfs.main(["--out-dir", str(tmp_path), "--only", "marc"])

    readme = (tmp_path / "README.md").read_text()
    assert vre in readme and "`marc-gtfs.zip`" in readme
    assert readme.index("marc-gtfs") < readme.index("vre-gtfs"), "in systems.json's order"


def test_a_refused_request_says_its_status_and_is_not_asked_again(monkeypatch) -> None:
    import urllib.error

    asked, slept = [], []

    def refuse(code):
        def opened(request, timeout):
            asked.append(request.full_url)
            raise urllib.error.HTTPError(request.full_url, code, "no", {}, None)

        return opened

    monkeypatch.setattr(fetch_gtfs.time, "sleep", slept.append)
    monkeypatch.setattr(fetch_gtfs.urllib.request, "urlopen", refuse(401))
    with pytest.raises(RuntimeError, match=r"HTTP 401$"):
        fetch_gtfs.fetch("https://example.test/feed.zip", {})
    assert len(asked) == 1 and slept == []

    # A server error is worth asking again, and still says its status.
    asked.clear()
    monkeypatch.setattr(fetch_gtfs.urllib.request, "urlopen", refuse(503))
    with pytest.raises(RuntimeError, match=r"HTTP 503$"):
        fetch_gtfs.fetch("https://example.test/feed.zip", {})
    assert len(asked) == fetch_gtfs.RETRIES and slept == [5, 10]


@pytest.fixture
def two_hosts(monkeypatch):
    """Two addresses here: the first sends /away to the second and /near to itself. Answers the
    first's address and the headers each request that was answered came with."""
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    seen, servers = [], []

    class Host(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            to = {"/away": servers[-1], "/near": servers[0]}.get(self.path)
            if to is None:
                seen.append(dict(self.headers))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(GOOD)
                return
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{to.server_port}/feed.zip")
            self.end_headers()

        def log_message(self, *args):
            pass

    for _host in range(2):
        servers.append(http.server.ThreadingHTTPServer(("127.0.0.1", 0), Host))
        threading.Thread(target=servers[-1].serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{servers[0].server_port}", seen
    for server in servers:
        server.shutdown()
        server.server_close()


def test_a_key_never_follows_a_redirect_to_another_host(two_hosts) -> None:
    host, seen = two_hosts
    with pytest.raises(RuntimeError, match="a redirect to another host was refused"):
        fetch_gtfs.fetch(f"{host}/away", {"api_key": "not-a-real-key"})
    assert seen == []
    assert fetch_gtfs.fetch(f"{host}/near", {"api_key": "not-a-real-key"}) == GOOD
    assert fetch_gtfs.fetch(f"{host}/away", {}) == GOOD, "a feed with no key goes where it is sent"


def test_a_download_over_the_limit_is_refused(two_hosts, monkeypatch) -> None:
    host, _seen = two_hosts
    monkeypatch.setattr(fetch_gtfs, "MAX_BYTES", len(GOOD) - 1)
    with pytest.raises(RuntimeError, match="it is over"):
        fetch_gtfs.fetch(f"{host}/feed.zip", {})
