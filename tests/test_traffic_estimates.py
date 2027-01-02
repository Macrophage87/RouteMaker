"""Labeled traffic estimates for roads no agency counted (`pipeline.traffic_estimates`,
`routemaker.hpms`; Stephen, 2026-12-23), their fetch and install, and what the road panel says."""

import gzip
import json
import logging
import re
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import junction_facts
from core import segment_info as si
from pipeline import conflation, forked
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
    rows = list(hpms.rows([section(at=0.1), section(at=0.0), section(at=0.2, aadt="900")]))
    assert [(r["aadt"], len(r["coordinates"])) for r in rows] == [(1234, 3), (900, 2)]
    assert rows[0]["year"] == 2021 and rows[0]["name"] == "MAIN ST"
    assert len({r["id"] for r in rows}) == 2


def test_ramps_empty_figures_and_a_section_fetched_twice_are_left_out():
    left = [section(facility_type="4"), section(aadt=None), section(aadt="0")]
    assert list(hpms.rows(left)) == []
    assert len(list(hpms.rows([section(), section()]))) == 1


def test_an_area_average_is_marked():
    (local,) = list(hpms.rows([section(f_system="7")]))
    assert local["average"] is True
    shared = list(
        hpms.rows([section(route=f"R{i}", aadt="506") for i in range(hpms.AVERAGE_ROADS)])
    )
    assert all(r["average"] for r in shared)
    few = list(
        hpms.rows([section(route=f"R{i}", aadt="506") for i in range(hpms.AVERAGE_ROADS - 1)])
    )
    round_ = list(hpms.rows([section(route=f"R{i}", aadt="1500") for i in range(9)]))
    assert not any(r["average"] for r in few + round_)


def test_a_route_number_is_no_street_name_and_ordinals_agree():
    names = [hpms._name(n) for n in ("0022", "SR", "AG7B ACACIA LN", "14TH ST", None)]
    assert names == [None, None, "AG7B ACACIA LN", "14TH ST", None]
    for route in (
        "STATE ROUTE 123",
        "US HWY 1",
        "PA 28 N",
        "SR-7",
        "COUNTY ROAD 5A",
        "NJ ROUTE 29",
    ):
        assert hpms._name(route) is None
    assert hpms._name("ROUTE 9 PIKE") == "ROUTE 9 PIKE"
    assert hpms._name("SEVENTH AV") == "7th AV"
    seventh = line(name=hpms._name("SEVENTH AV"))
    assert te.lookup([way(1, name="7th Avenue")], [seventh], {1})
    seventh = line(name=hpms._name("7TH AV"))
    assert te.lookup([way(1, name="Seventh Avenue")], [seventh], {1})
    route = line(name=hpms._name("STATE ROUTE 123"))
    assert te.lookup([way(1, name="Chain Bridge Road")], [route], {1})


def test_a_start_that_is_no_number_does_not_stop_the_install():
    rows = list(hpms.rows([section(begin_point="n/a"), section(at=0.1)]))
    assert sum(len(r["coordinates"]) for r in rows) >= 3


def test_one_states_rows_take_one_state():
    with pytest.raises(ValueError, match="two states"):
        list(hpms.rows([section(), section(at=0.1, stateid="54")]))


# --- matching --------------------------------------------------------------------------------


def test_a_road_takes_the_line_along_it():
    found = te.lookup([way(1, name="Main Street")], [line(name="MAIN ST")], {1})
    assert found == {1: {"aadt": 5000, "source": "hpms", "year": 2021}}


def test_the_counted_road_keeps_its_line_from_the_street_beside_it():
    ways = [way(1, highway="primary"), way(2, y=LAT + 0.00012, highway="residential")]
    assert te.lookup(ways, [line(functional=4)], {2}) == {}


def test_a_side_street_never_takes_the_second_line_of_the_road_beside_it():
    # Main Street's figure changes half way, so it takes one line and the other stays free.
    west = line(aadt=20000, functional=3, coordinates=[[-79.0, LAT], [-78.995, LAT]])
    east = line(aadt=24000, functional=4, coordinates=[[-78.995, LAT], [-78.99, LAT]])
    main = way(1, highway="primary", name="Main Street")
    side = way(2, y=LAT + 0.00012, highway="residential", x0=-78.995)
    assert te.lookup([main, side], [west, east], {2}) == {}


def test_an_implausible_figure_on_a_main_road_is_not_read():
    assert te.lookup([way(1, highway="primary")], [line(aadt=40)], {1}) == {}
    assert te.lookup([way(1)], [line(aadt=40)], {1})[1]["aadt"] == 40


def test_both_carriageways_take_the_roads_figure_and_marylands_is_marked():
    ways = [
        way(1, highway="primary", name="Main Street", oneway="yes"),
        way(2, y=LAT + 0.00014, highway="primary", name="Main Street", oneway="yes"),
    ]
    ways[1].coordinates.reverse()
    found = te.lookup(ways, [line(name="MAIN ST", state=te.MARYLAND_FIPS)], {1, 2})
    assert set(found) == {1, 2}
    assert all(row["maryland"] is True for row in found.values())


def test_matching_by_tile_answers_as_matching_at_once_does(monkeypatch):
    # Roads and lines on and across the tiles' edges.
    ways, rows = [], []
    for i in range(40):
        x, y = -79.3 + i * 0.03, LAT + (i % 7) * 0.003 - 0.01
        ways.append(way(i, y=y, x0=x, x1=x + 0.02, name=f"{i + 1}th Street"))
        rows.append(line(aadt=1000 + i, coordinates=[[x, y], [x + 0.02, y]], id=f"h{i}"))
    at_once = te.lookup(ways, rows, set(range(40)))
    raw = [
        json.dumps(
            {"id": r.feature_id, "aadt": r.aadt, "year": r.year, "class": r.functional_class}
            | {"coordinates": r.coordinates}
        ).encode()
        for r in rows
    ]
    assert len(at_once) == 40
    assert te.lookup_by_tile(ways, raw, set(range(40))) == at_once
    assert te.lookup_by_tile([], raw, set()) == te.lookup_by_tile(ways, [], {1}) == {}
    # And on forked workers, in the same order, whatever a tile's roads are held as.
    serial = te.lookup_by_tile(ways, raw, set(range(40)))
    monkeypatch.setattr(forked, "available_cores", lambda: 8)
    monkeypatch.setattr(conflation, "WORKERS", 3)
    assert repr(te.lookup_by_tile(ways, raw, set(range(40)))) == repr(serial)


@pytest.mark.parametrize(
    "tags",
    [
        {"motor_vehicle": "no"},
        {"access": "private"},
        {"motor_vehicle": "private;delivery"},
        {"access": "no", "bicycle": "yes"},
        {"vehicle": "permit"},
    ],
)
def test_a_road_closed_to_the_publics_cars_gets_no_estimate(tags, tmp_path):
    counted = [way(i, y=LAT + i / 100, name=f"Street {i}") for i in range(30)]
    ways = [*counted, way(50, **tags), way(51, y=41.0), way(52, y=41.1)]
    stress = {
        w.osm_id: SimpleNamespace(volume_aadt=1000 + w.osm_id if w.osm_id < 30 else None)
        for w in ways
    }
    stress[51].rule = "closed to motor traffic (agency)"
    with gzip.open(tmp_path / hpms.FILE_NAME, "wt") as out:
        out.write(json.dumps({"id": "h", "aadt": 900, "class": 5, "coordinates": [
            [-79.0, LAT], [-78.99, LAT]]}) + "\n")  # fmt: skip
    found = te.make(ways, stress, {}, frozenset(), {}, tmp_path / hpms.FILE_NAME)
    assert set(found) == {52}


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
        ("residential", {}, 4, False),
        ("residential", {"name": "Main Street"}, 4, True),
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
    # One street cut into many ways is one road, whatever its counts.
    for counts in ([1000] * 99, range(1000, 1099)):
        table = te.Table((road(), count, "one", False) for count in counts)
        assert table.estimate(road()) is None
    unnamed = [way(i, x0=-79.0 + i / 1000, x1=-78.999 + i / 1000) for i in range(9)]
    assert len({te.street_of(w, "PA") for w in unnamed}) == 1
    # Another class or a country road never borrows a town collector's.
    table = te.Table((road(), 1000 + i, f"s{i}", False) for i in range(50))
    assert table.estimate(road(highway="residential")) is None
    assert table.estimate(road(urban=False)) is None


def test_the_estimate_says_whether_homes_and_jobs_were_used():
    counted = [(road(homes=20_000, jobs=30_000), 1000 + 100 * i, f"s{i}", False) for i in range(21)]
    table = te.Table(counted)
    assert table.estimate(road(homes=20_000, jobs=30_000))["source"] == "census"
    assert table.estimate(road(homes=1, jobs=1))["source"] == "roads"
    none = te.Table((road(homes=None, jobs=None), 1000, f"s{i}", False) for i in range(21))
    # And no range where its two ends are one number.
    assert none.estimate(road(homes=None, jobs=None)) == {"aadt": 1000, "source": "roads"}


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
    assert set(found) == {102} and found[102]["source"] == "roads"
    assert "is absent" in caplog.text


# --- fetch and install -----------------------------------------------------------------------


@pytest.fixture
def service():
    """data.transportation.gov stood in for: five sections, `short` of them held back. By
    county: the first four in county 3, the last with no county_id (as the service leaves it
    out), none in county 1. `extra` adds to the count only, `no_group` refuses the county
    list, `stray` answers county 1 with a county 3 section."""
    state = SimpleNamespace(short=0, extra=0, seen=[], no_group=False, stray=False)
    sections = [section(at=i / 10) for i in range(5)]
    loose = {k: v for k, v in sections[4].items() if k != "county_id"}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urllib.parse.urlparse(self.path)
            query = dict(urllib.parse.parse_qsl(path.query))
            state.seen.append((query, dict(self.headers)))
            if path.path.startswith("/api/views/"):
                body = {"name": "HPMS", "licenseId": "USGOV_WORKS", "license": {"name": "Public"}}
            elif "$group" in query:
                if state.no_group:
                    self.send_response(500)
                    self.end_headers()
                    return
                body = [{"county_id": "3", "n": "4"}, {"county_id": "1", "n": "0"}, {"n": "1"}]
            elif query["$select"].startswith("count"):
                body = [{"n": str(5 + state.extra)}]
            elif "county_id is null" in query["$where"]:
                body = [loose]
            elif county := re.search(r"county_id='(\d+)'", query["$where"]):
                body = sections[:4] if county[1] == "3" else []
                if state.stray and county[1] == "1":
                    body.append(sections[0])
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


def fetch_by_county(service, out):
    return fetch_hpms.main(
        ["--state", "PA", "--out-dir", str(out), "--base", service.url, "--by-county"]
    )


def test_by_county_asks_each_county_and_no_county_without_an_order(service, tmp_path):
    """Pennsylvania's ordered pages timed out on every try (2026-12-24); one unordered
    request per county did not."""
    assert fetch_by_county(service, tmp_path) == 0
    with gzip.open(tmp_path / "hpms-pa" / "hpms-pa.jsonl.gz", "rt") as f:
        rows = [json.loads(line) for line in f]
    assert len(rows) == 5 and sum("county_id" not in r for r in rows) == 1
    queries = [q for q, _ in service.seen if "$where" in q]
    assert not any("$order" in q or "$offset" in q for q in queries)
    wheres = [q["$where"] for q in queries]
    assert all(w.startswith("stateid='42' and aadt > 0") for w in wheres)
    asked = [w.removeprefix("stateid='42' and aadt > 0") for w in wheres[2:]]
    assert sorted(asked) == [" and county_id is null", " and county_id='1'", " and county_id='3'"]
    assert all(q["$limit"] == str(fetch_hpms.COUNTY_LIMIT) for q in queries[2:])
    assert "one request per county" in (tmp_path / "hpms-pa" / "README.md").read_text()


def test_by_county_falls_back_to_odd_codes_when_the_counties_are_not_listed(
    service, tmp_path, monkeypatch
):
    monkeypatch.setattr(fetch_hpms.time, "sleep", lambda _: None)
    service.no_group = True
    assert fetch_by_county(service, tmp_path) == 0
    asked = [q["$where"] for q, _ in service.seen if "county_id=" in q.get("$where", "")]
    assert len(asked) == len(fetch_hpms.ODD_COUNTIES) == 100
    assert any(w.endswith(" and county_id='133'") for w in asked)


@pytest.mark.parametrize("how", ["stray", "limit"])
def test_by_county_refuses_a_wrong_county_or_a_full_answer(how, service, tmp_path, monkeypatch):
    if how == "stray":
        service.stray = True
    else:
        monkeypatch.setattr(fetch_hpms, "COUNTY_LIMIT", 2)
    assert fetch_by_county(service, tmp_path) == 3
    assert not (tmp_path / "hpms-pa" / "hpms-pa.jsonl.gz").exists()


def test_by_county_refuses_a_total_short_of_the_count(service, tmp_path):
    service.extra = 1  # a section in a county the list left out
    assert fetch_by_county(service, tmp_path) == 3
    assert not (tmp_path / "hpms-pa" / "hpms-pa.jsonl.gz").exists()


def test_the_installer_writes_what_the_rebuild_reads(service, tmp_path):
    fetch(service, tmp_path)
    source = tmp_path / "hpms-pa" / "hpms-pa.jsonl.gz"
    install_reference_data.main(["--data-root", str(tmp_path / "data"), "--hpms", str(source)])
    (raw,) = te.lines_of(tmp_path / "data" / "reference" / hpms.FILE_NAME)
    found = te.feature(json.loads(raw))
    assert (found.aadt, found.name, found.functional_class) == (1234, "MAIN ST", 5)


def test_the_installer_takes_several_states_and_says_each(tmp_path, capsys):
    flags = []
    for name, state, route in (("pa", "42", "A"), ("pa-2", "42", "B"), ("wv", "54", "A")):
        path = tmp_path / f"{name}.jsonl.gz"
        with gzip.open(path, "wt") as out:
            out.write(json.dumps(section(route=route, stateid=state)) + "\n")
        flags += ["--hpms", str(path)]
    install_reference_data.main(["--data-root", str(tmp_path / "data"), *flags])
    rows = [json.loads(r) for r in te.lines_of(tmp_path / "data" / "reference" / hpms.FILE_NAME)]
    assert sorted(r["state"] for r in rows) == [42, 42, 54]
    assert len({r["id"] for r in rows}) == 3
    said = capsys.readouterr().out
    assert "HPMS state 42: 2 lines" in said and "HPMS state 54: 1 lines" in said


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
    assert found["value"] == "Not counted; about 1,200 a day (usually 400 to 3,000)"
    assert found["kind"] == si.ESTIMATED and found["source"] == "Census data and similar roads"
    assert traffic(panel(aadt=1200, source="roads"))["source"] == "Similar counted roads"
    found = traffic(panel(aadt=506, source="hpms", year=2024, average=True))
    assert found["value"].endswith("(may be an area average)")
    assert found["source"] == "Federal highway data, 2024"
    assert "many roads" in found["detail"]


def test_an_estimate_adds_nothing_to_the_evidence():
    with_, without = panel(aadt=1200, source="hpms"), panel()
    assert si.evidence_grade(with_) == si.evidence_grade(without) == si.INFERRED
    assert si.evidence_of(si.road_facts(with_)) == si.evidence_of(si.road_facts(without))


def test_the_junction_panel_leaves_the_estimate_out_of_what_its_rating_rests_on():
    row = panel(aadt=1200, source="hpms") | {"stress_tier": 2, "osm_way_id": 1}
    (found,) = [f for f in junction_facts._road(row, "Main")["facts"] if f["id"] == "traffic"]
    assert found["value"] == "Not counted"


def test_a_count_hides_the_estimate_and_an_older_table_has_none():
    row = panel(aadt=1200, source="hpms") | {"volume_aadt": 800, "volume_source": "vdot"}
    assert "1,200" not in traffic(row)["value"]
    old = panel()
    del old["volume_estimate"]
    assert traffic(old)["value"] == "Not counted"


def test_a_road_open_to_cars_by_name_gets_an_estimate() -> None:
    # US 60 in Huntington WV; the control is the same road with no tag that lets cars in.
    from types import SimpleNamespace

    from pipeline.traffic_estimates import public

    shut = {"highway": "primary", "access": "no", "bicycle": "yes"}
    assert public(SimpleNamespace(tags={**shut, "motor_vehicle": "yes"}))
    assert not public(SimpleNamespace(tags=shut))
