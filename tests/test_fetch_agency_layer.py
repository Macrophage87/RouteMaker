"""The agency-layer downloader: paging, the record it writes, and the one-download rule.

A local server stands in for the ArcGIS service, so what is checked is what the
script asks for and what it writes down: every page fetched, the features stored
unedited, the licence text verbatim, the digest of the file, and a refusal to
fetch the same layer twice (the owner approves each download once).
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest
from rebuild_fixtures import REPO

SCRIPT = REPO / "scripts" / "fetch_agency_layer.py"
ITEM = "0123456789abcdef0123456789abcdef"
LICENCE_HTML = (
    '<DIV><P>This work is licensed under a <A href="x">'
    "Creative Commons Attribution 4.0 International License</A>.</P></DIV>"
)

FEATURES = [
    {
        "type": "Feature",
        "id": n,
        "properties": {"OBJECTID": n, "NAME": f"BLOCK {n}"},
        "geometry": {
            "type": "LineString",
            "coordinates": [[-77.0, 38.9], [-77.0 + n / 1000, 38.9]],
        },
    }
    for n in range(1, 6)
]


class Service(BaseHTTPRequestHandler):
    """Five features, served two to a page, on a layer at /layer."""

    queries: list[dict] = []
    counts: list[dict] = []
    fail_count = False

    def log_message(self, *args) -> None:  # silence
        pass

    def reply(self, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == f"/items/{ITEM}":
            return self.reply(
                {
                    "title": "Test Layer",
                    "licenseInfo": LICENCE_HTML,
                    "accessInformation": "Test Agency",
                    "modified": 1_790_000_000_000,
                }
            )
        if url.path == "/info/iteminfo":
            # A service's own item info, as DC GIS's PCI service gives it: a title,
            # a credit and an empty licence (read 2026-10-11).
            return self.reply(
                {"title": "PavementConditionIndex", "licenseInfo": "", "accessInformation": "DDOT"}
            )
        if url.path == "/layer":
            return self.reply({"maxRecordCount": 2})
        if url.path == "/layer/query":
            if query.get("returnCountOnly"):
                Service.counts.append({k: v for k, v in query.items() if k == "geometry"})
                return self.reply({"count": len(FEATURES) + (1 if self.fail_count else 0)})
            Service.queries.append(query)
            start = int(query["resultOffset"])
            size = int(query["resultRecordCount"])
            return self.reply(
                {"type": "FeatureCollection", "features": FEATURES[start : start + size]}
            )
        self.send_response(404)
        self.end_headers()


@pytest.fixture
def service():
    Service.queries = []
    Service.counts = []
    Service.fail_count = False
    server = HTTPServer(("127.0.0.1", 0), Service)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def fetch(base: str, out_dir, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--slug",
            "test-layer",
            "--item",
            ITEM,
            "--layer",
            f"{base}/layer",
            "--item-base",
            f"{base}/items",
            "--out-dir",
            str(out_dir),
            "--credit",
            "Test Agency, CC BY 4.0",
            *extra,
        ],
        capture_output=True,
        text=True,
    )


def test_every_page_is_fetched_and_the_features_stored_unedited(service, tmp_path) -> None:
    done = fetch(service, tmp_path)
    assert done.returncode == 0, done.stderr
    stored = json.loads((tmp_path / "test-layer" / "test-layer.geojson").read_text())
    assert stored["features"] == FEATURES
    # Three pages of at most two, ordered by the id so the pages do not overlap.
    assert [(q["resultOffset"], q["resultRecordCount"]) for q in Service.queries] == [
        ("0", "2"),
        ("2", "2"),
        ("4", "2"),
    ]
    assert {q["orderByFields"] for q in Service.queries} == {"OBJECTID"}
    assert {q["outSR"] for q in Service.queries} == {"4326"}
    # Positions as (x, y): WVDOH's layers otherwise come down as (x, y, z, m).
    assert {(q["returnZ"], q["returnM"]) for q in Service.queries} == {("false", "false")}
    assert {q["f"] for q in Service.queries} == {"geojson"}


def test_the_readme_records_the_source_licence_time_and_digest(service, tmp_path) -> None:
    fetch(service, tmp_path)
    path = tmp_path / "test-layer" / "test-layer.geojson"
    readme = (tmp_path / "test-layer" / "README.md").read_text()
    assert hashlib.sha256(path.read_bytes()).hexdigest() in readme
    assert f"{path.stat().st_size:,} bytes" in readme
    assert f"{service}/layer" in readme
    assert f"`{ITEM}`" in readme
    assert "5 stored; the service reported 5 (3 pages)" in readme
    assert "Test Agency, CC BY 4.0" in readme
    # The licence as plain text, and the HTML it came from.
    assert (
        "> This work is licensed under a Creative Commons Attribution 4.0 International License."
        in readme
    )
    assert LICENCE_HTML in readme
    assert re.search(r"Retrieved \(UTC\) \| \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", readme)
    assert "modified 2026-09-21" in readme  # the item's own date, from its metadata


def test_a_layer_already_downloaded_is_not_downloaded_again(service, tmp_path) -> None:
    fetch(service, tmp_path)
    queries = len(Service.queries)
    again = fetch(service, tmp_path)
    assert again.returncode == 2
    assert "already downloaded once" in again.stderr
    assert len(Service.queries) == queries, "the second run asked the service for nothing"


def test_a_count_that_does_not_match_what_was_stored_is_a_failure(service, tmp_path) -> None:
    """The service reports a count and the pages must add up to it; a short
    download is not recorded as a complete one."""
    Service.fail_count = True
    done = fetch(service, tmp_path)
    assert done.returncode == 3
    # Review pipeline-8: not stored under the real name, so a rerun is not refused.
    layer = tmp_path / "test-layer"
    assert not (layer / "test-layer.geojson").exists() and (layer / "test-layer.part").exists()
    assert not (layer / "README.md").exists()
    Service.fail_count = False
    assert fetch(service, tmp_path).returncode == 0


def test_a_where_clause_is_passed_to_the_service(service, tmp_path) -> None:
    fetch(service, tmp_path, "--where", "mainSpur <> 'Future Alignment'")
    assert {q["where"] for q in Service.queries} == {"mainSpur <> 'Future Alignment'"}
    readme = (tmp_path / "test-layer" / "README.md").read_text()
    assert "where=mainSpur <> 'Future Alignment'" in readme


def test_an_item_with_no_licence_text_says_so() -> None:
    sys.path.insert(0, str(REPO / "scripts"))
    import fetch_agency_layer

    assert fetch_agency_layer.strip_html(None) == ""
    assert fetch_agency_layer.strip_html("") == ""
    assert (
        fetch_agency_layer.strip_html("<span style='x'>You can &quot;copy&quot;   it</span>")
        == 'You can "copy" it'
    )


def test_a_layer_with_no_item_records_the_services_info_and_no_licence(service, tmp_path) -> None:
    """DDOT's Pavement Condition Index (DC-PCI) is on DC GIS's own server with no
    ArcGIS Online item and no licence text. It is fetched all the same, and the
    README says plainly that the licence must be confirmed before it ships."""
    done = subprocess.run(
        [
            sys.executable, str(SCRIPT), "--slug", "test-layer", "--layer", f"{service}/layer",
            "--out-dir", str(tmp_path), "--credit", "DDOT / DC GIS",
        ],
        capture_output=True,
        text=True,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    stored = json.loads((tmp_path / "test-layer" / "test-layer.geojson").read_text())
    assert stored["features"] == FEATURES
    readme = (tmp_path / "test-layer" / "README.md").read_text()
    assert readme.startswith("# PavementConditionIndex")
    assert "none: the layer is on the agency's own server" in readme
    assert "the licence must be confirmed with the publisher" in readme
    assert "| Credit (item `accessInformation`) | DDOT |" in readme


def test_a_box_keeps_the_count_and_every_page_to_the_region(service, tmp_path) -> None:
    """A statewide layer (MDOT SHA's AADT, FOLLOWUP-MDOT-AADT) is fetched for the
    coverage box only: the count and every page carry the same envelope, so the
    pages still add up to the count, and the README says the file is clipped."""
    done = fetch(service, tmp_path, "--bbox=-78.0,38.2,-76.02,39.72")
    assert done.returncode == 0, done.stderr
    assert Service.counts == [{"geometry": "-78.0,38.2,-76.02,39.72"}]
    assert {q["geometry"] for q in Service.queries} == {"-78.0,38.2,-76.02,39.72"}
    assert {q["geometryType"] for q in Service.queries} == {"esriGeometryEnvelope"}
    assert {q["inSR"] for q in Service.queries} == {"4326"}
    assert {q["spatialRel"] for q in Service.queries} == {"esriSpatialRelIntersects"}
    readme = (tmp_path / "test-layer" / "README.md").read_text()
    assert "features touching the box (-78.0, 38.2, -76.02, 39.72)" in readme


@pytest.mark.parametrize("box", ["-76,38,-78,39", "1,2,3", "a,b,c,d", "-78,39,-76,38"])
def test_a_box_that_is_not_one_is_refused(service, tmp_path, box) -> None:
    done = fetch(service, tmp_path, f"--bbox={box}")
    assert done.returncode == 2
    assert "--bbox" in done.stderr
    assert not Service.queries
