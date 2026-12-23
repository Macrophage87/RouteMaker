"""Labeled traffic estimates for roads no agency counted (`pipeline.traffic_estimates`,
`routemaker.hpms`; Stephen, 2026-12-23), their fetch and install, and what the road panel says."""

import gzip
import json
import logging
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import segment_info as si
from pipeline import traffic_estimates as te
from routemaker import hpms

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import fetch_hpms  # noqa: E402
import install_reference_data  # noqa: E402

# A north-south degree is about 111 km, so 0.0001 is 11 m.
LAT = 40.0


def section(route="R1", at=0.0, aadt="1234", **more):
    x = -79.0 + at / 100
    return {
        "stateid": "42", "county_id": "3", "route_id": route, "begin_point": str(at),
        "end_point": str(at + 0.1), "routename": "MAIN ST", "f_system": "5", "facility_type": "2",
        "aadt": aadt, "aadt_d": "2021-01-01T00:00:00.000",
        "line": {"type": "LineString", "coordinates": [[x, LAT], [x + 0.001, LAT]]},
        **more,
    }  # fmt: skip


def way(osm_id, y=LAT, highway="tertiary", x0=-79.0, x1=-78.99, **tags):
    points = [(x0 + (x1 - x0) * i / 10, y) for i in range(11)]
    return SimpleNamespace(
        osm_id=osm_id, coordinates=points, tags={"highway": highway, **tags}, name=tags.get("name")
    )


def line(aadt=5000, y=LAT, functional=5, name=None, **more):
    row = {
        "id": f"h{aadt}-{y}", "state": 42, "aadt": aadt, "year": 2021, "class": functional,
        "name": name, "ref": None, "average": False,
        "coordinates": [[-79.0, y], [-78.99, y]], **more,
    }  # fmt: skip
    return te.feature(row)


# --- the HPMS file ---------------------------------------------------------------------------


def test_neighboring_sections_with_one_figure_join_and_others_do_not():
    rows = hpms.rows([section(at=0.1), section(at=0.0), section(at=0.2, aadt="900")])
    assert [(r["aadt"], len(r["coordinates"])) for r in rows] == [(1234, 3), (900, 2)]
    assert rows[0]["year"] == 2021 and rows[0]["name"] == "MAIN ST"
    assert len({r["id"] for r in rows}) == 2


def test_ramps_empty_figures_and_a_section_fetched_twice_are_left_out():
    assert hpms.rows([section(facility_type="4"), section(aadt=None), section(aadt="0")]) == []
    assert len(hpms.rows([section(), section()])) == 1


def test_an_area_average_is_marked():
    (local,) = hpms.rows([section(f_system="7")])
    assert local["average"] is True
    shared = hpms.rows([section(route=f"R{i}", aadt="506") for i in range(hpms.AVERAGE_ROADS)])
    assert all(r["average"] for r in shared)
    few = hpms.rows([section(route=f"R{i}", aadt="506") for i in range(hpms.AVERAGE_ROADS - 1)])
    round_ = hpms.rows([section(route=f"R{i}", aadt="1500") for i in range(9)])
    assert not any(r["average"] for r in few + round_)


def test_a_bare_route_number_is_no_street_name():
    names = [hpms._name(n) for n in ("0022", "SR", "AG7B ACACIA LN", "14TH ST", None)]
    assert names == [None, None, "AG7B ACACIA LN", "14TH ST", None]


# --- matching --------------------------------------------------------------------------------


def test_a_road_takes_the_line_along_it():
    found = te.lookup([way(1, name="Main Street")], [line(name="MAIN ST")], {1})
    assert found == {1: {"aadt": 5000, "source": "hpms", "year": 2021}}


def test_the_counted_road_keeps_its_line_from_the_street_beside_it():
    ways = [way(1, highway="primary"), way(2, y=LAT + 0.00012, highway="residential")]
    assert te.lookup(ways, [line(functional=4)], {2}) == {}


def test_a_cross_street_a_ramp_and_another_street_take_nothing():
    cross = way(1)
    cross.coordinates = [(-78.995, LAT - 0.002 + i * 0.0004) for i in range(11)]
    ways = [
        cross,
        way(2, highway="primary_link"),
        way(3, highway="service"),
        way(4, name="Oak Ave"),
    ]
    assert te.lookup(ways, [line(name="MAIN ST")], {1, 2, 3, 4}) == {}


@pytest.mark.parametrize(
    ("highway", "tags", "functional", "same"),
    [
        ("residential", {}, 1, False),
        ("trunk", {}, 2, True),
        ("residential", {}, 3, False),
        ("residential", {"name": "Main Street"}, 3, True),
        ("primary", {}, 7, False),
        ("tertiary", {}, 7, True),
        ("secondary", {}, 4, True),
    ],
)
def test_a_line_goes_only_to_the_same_sort_of_road(highway, tags, functional, same):
    found = line(functional=functional, name="MAIN ST")
    assert te.same_sort({"highway": highway, **tags}, found) is same


# --- the Census estimate ---------------------------------------------------------------------


def road(state="PA", **more):
    return te.Road(
        state, **{"highway": "tertiary", "urban": True, "homes": 500, "jobs": 100, **more}
    )


def test_an_estimate_is_the_median_and_range_of_like_roads():
    table = te.Table((road(), 1000 + 100 * i, f"s{i}", False) for i in range(21))
    assert table.estimate(road()) == {"aadt": 2000, "source": "census", "low": 1200, "high": 2800}


def test_too_few_like_roads_make_no_estimate():
    table = te.Table((road(), 1000 + i, f"s{i}", False) for i in range(te.MIN_ROADS - 1))
    assert table.estimate(road()) is None
    # One street cut into many ways is one road.
    assert te.Table((road(), 1000, "one", False) for _ in range(99)).estimate(road()) is None
    # Another class or a country road never borrows a town collector's.
    table = te.Table((road(), 1000 + i, f"s{i}", False) for i in range(50))
    assert table.estimate(road(highway="residential")) is None
    assert table.estimate(road(urban=False)) is None


def test_a_looser_kind_answers_and_marylands_counts_are_marked():
    table = te.Table((road("MD"), 1000 + i, f"s{i}", True) for i in range(50))
    assert table.estimate(road("WV"))["maryland"] is True
    own = [(road("VA"), 3000 + i, f"v{i}", False) for i in range(50)]
    table = te.Table([*own, *((road("MD"), 1000 + i, f"s{i}", True) for i in range(50))])
    assert "maryland" not in table.estimate(road("VA"))


def test_make_leaves_counted_roads_and_paths_alone_and_warns_without_the_file(tmp_path, caplog):
    ways = [way(i, y=LAT + i / 100, name=f"Street {i}") for i in range(30)]
    ways += [way(100, highway="footway"), way(101, highway="service"), way(102, y=41.0)]
    stress = {
        w.osm_id: SimpleNamespace(
            volume_aadt=1000 + w.osm_id if w.osm_id < 30 else None, volume_source="penndot"
        )
        for w in ways
    }
    with caplog.at_level(logging.WARNING):
        found = te.make(ways, stress, {}, frozenset(), {}, tmp_path / hpms.FILE_NAME)
    assert set(found) == {102} and found[102]["source"] == "census"
    assert "is absent" in caplog.text


# --- fetch and install -----------------------------------------------------------------------


@pytest.fixture
def service():
    """data.transportation.gov stood in for: five sections, `short` of them held back."""
    state = SimpleNamespace(short=0, seen=[])
    sections = [section(at=i / 10) for i in range(5)]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urllib.parse.urlparse(self.path)
            query = dict(urllib.parse.parse_qsl(path.query))
            state.seen.append((query, dict(self.headers)))
            if path.path.startswith("/api/views/"):
                body = {"name": "HPMS", "licenseId": "USGOV_WORKS", "license": {"name": "Public"}}
            elif query["$select"].startswith("count"):
                body = [{"n": "5"}]
            else:
                start = int(query["$offset"])
                body = sections[: 5 - state.short][start : start + int(query["$limit"])]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state.url = f"http://127.0.0.1:{server.server_port}"
    yield state
    server.shutdown()


def fetch(service, out):
    return fetch_hpms.main(
        ["--state", "PA", "--bbox=-80,39,-79,41", "--out-dir", str(out), "--base", service.url]
        + ["--page", "2"]
    )


def test_the_fetch_pages_records_its_source_and_runs_once(service, tmp_path):
    assert fetch(service, tmp_path) == 0
    folder = tmp_path / "hpms-pa"
    with gzip.open(folder / "hpms-pa.jsonl.gz", "rt") as f:
        assert len(f.readlines()) == 5
    readme = (folder / "README.md").read_text()
    assert "USGOV_WORKS" in readme and "sha256" in readme and "5 stored" in readme
    assert "stateid='42'" in service.seen[1][0]["$where"]
    assert "POLYGON" in service.seen[1][0]["$where"]
    assert fetch(service, tmp_path) == 2


def test_a_short_download_is_refused(service, tmp_path):
    service.short = 1
    assert fetch(service, tmp_path) == 3
    assert not (tmp_path / "hpms-pa" / "hpms-pa.jsonl.gz").exists()


def test_the_installer_writes_what_the_rebuild_reads(service, tmp_path):
    fetch(service, tmp_path)
    source = tmp_path / "hpms-pa" / "hpms-pa.jsonl.gz"
    install_reference_data.main(["--data-root", str(tmp_path / "data"), "--hpms", str(source)])
    (found,) = te.load(tmp_path / "data" / "reference" / hpms.FILE_NAME)
    assert (found.aadt, found.name, found.functional_class) == (1234, "MAIN ST", 5)


# --- the road panel --------------------------------------------------------------------------


def panel(**estimate):
    row = {"stress_rule": "", "stress_assumed": ["maxspeed"], "is_trail_class": False}
    row["volume_estimate"] = json.dumps(estimate) if estimate else None
    return row


def traffic(row):
    return next(f for f in si.road_facts(row) if f["id"] == "traffic")


def test_the_panel_says_the_estimate_and_that_it_is_one():
    row = panel(aadt=1200, low=400, high=3000, source="census")
    found = traffic(row)
    assert found["value"] == "Not counted; about 1,200 vehicles a day (usually 400 to 3,000)"
    assert found["kind"] == si.ESTIMATED and found["source"] == "Census data and similar roads"
    found = traffic(panel(aadt=506, source="hpms", year=2024, average=True))
    assert found["value"].endswith("(may be an area average)")
    assert found["source"] == "Federal highway data, 2024"
    assert "many roads" in found["detail"]


def test_an_estimate_adds_nothing_to_the_evidence():
    with_, without = panel(aadt=1200, source="hpms"), panel()
    assert si.evidence_grade(with_) == si.evidence_grade(without) == si.INFERRED
    assert si.evidence_of(si.road_facts(with_)) == si.evidence_of(si.road_facts(without))
    assert si.plain_sentence(si.road_facts(with_)) == si.plain_sentence(si.road_facts(without))


def test_a_count_hides_the_estimate_and_an_older_table_has_none():
    row = panel(aadt=1200, source="hpms") | {"volume_aadt": 800, "volume_source": "vdot"}
    assert "1,200" not in traffic(row)["value"]
    old = panel()
    del old["volume_estimate"]
    assert traffic(old)["value"] == "Not counted"
