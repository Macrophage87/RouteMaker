"""PennDOT's road layers for the Western Maryland and Pittsburgh area.

Read from made-up records in the layers' own fields and codes (tests/data/penndot), so a code
read wrongly fails here: the parse
(`agency_roads.parse_penndot`, `penndot_count`), the install (`--penndot`, `--volume ...
--volume-source penndot`) read back with the production loader, and what the overlay writes
onto a way.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys

from rebuild_fixtures import REPO

from pipeline.conflation import RoadFeature, overlay_road_facts, road_facts_by_way
from pipeline.run import ReferenceData
from routemaker import agency_roads as A
from routemaker.tags import has_shoulder, shoulder_width_m

DATA = REPO / "tests" / "data" / "penndot"
SCRIPT = REPO / "scripts" / "install_reference_data.py"
LAYERS = ("roadwaysegments", "roadwayadmin", "roadwayshoulder", "pennsylvanialocalroads")


def records(layer: str) -> list[dict]:
    collection = json.loads((DATA / f"penndot-{layer}.geojson").read_text())
    return [feature["properties"] for feature in collection["features"]]


def record(layer: str, **match) -> dict:
    return next(r for r in records(layer) if all(r.get(k) == v for k, v in match.items()))


def test_each_layer_is_told_apart_by_its_fields() -> None:
    for layer, kind in zip(LAYERS, ("segments", "admin", "shoulder", "local"), strict=True):
        assert {A.penndot_layer(r) for r in records(layer)} == {kind}
    assert {A.penndot_layer(r) for r in records("roadwaytraffic")} == {None}


def test_segment_lanes_are_read_by_one_way_or_two_way_record() -> None:
    """`FAC_TYPE` 1 is one carriageway (or a one-way street), its count that direction's;
    2 is a two-way road, its count both directions."""
    one = record("roadwaysegments", ST_RT_NO="0079", SEG_NO="0007")
    assert (one["FAC_TYPE"], one["DIR_IND"], one["LANE_CNT"]) == ("1", "S", 2)
    carriageway = A.parse_penndot(one)
    assert carriageway.agency == A.PENNDOT_AGENCY
    assert A.lanes_per_direction(carriageway) == 2
    # Two-way streets: two lanes in all, one each way; four, two.
    first = record("roadwaysegments", STREET_NAME="FIRST ST")
    assert (first["FAC_TYPE"], first["LANE_CNT"]) == ("2", 2)
    assert A.lanes_per_direction(A.parse_penndot(first)) == 1
    second = record("roadwaysegments", STREET_NAME="SECOND AV", SEG_NO="0030")
    assert (second["FAC_TYPE"], second["LANE_CNT"]) == ("2", 4)
    assert A.lanes_per_direction(A.parse_penndot(second)) == 2


def test_a_short_wider_segment_does_not_widen_the_whole_way() -> None:
    """PA 66 at Johnetta Road (OSM way 12080211), 2026-12-28: one of its 15 segments has three
    lanes, and the way was read as two lanes each way for all 7.8 mi [12.5 km]."""

    def way(*counts, shares=None):
        facts = [A.parse_penndot({"FAC_TYPE": "2", "LANE_CNT": n}) for n in counts]
        blocks = [(str(i), f, True) for i, f in enumerate(facts)]
        return A.aggregate(blocks, osm_forward=None, shares=shares)

    short = way(3, 2, 2, shares=[0.07, 0.5, 0.43])
    assert (short.lanes_per_direction, short.lanes_forward, short.lanes_backward) == (1, 1, 1)
    tags = A.overlay({"highway": "primary", "lanes": "2"}, short).tags
    assert (tags["lanes:forward"], tags["lanes:backward"]) == ("1", "1")
    assert A.composite_lanes(short) == 2
    # A quarter of the way or more has them: the wider count stands.
    assert way(4, 2, shares=[0.25, 0.75]).lanes_per_direction == 2
    # So does a shorter one OSM maps too.
    facts = [A.parse_penndot({"FAC_TYPE": "2", "LANE_CNT": n}) for n in (4, 2)]
    blocks = [(str(i), f, True) for i, f in enumerate(facts)]
    assert A.aggregate(blocks, shares=[0.2, 0.8], osm_lanes=4).lanes_per_direction == 2
    # A one-way record beside them is not a whole-road count, and is left as it was.
    one = A.parse_penndot({"FAC_TYPE": "1", "LANE_CNT": 2})
    two = A.parse_penndot({"FAC_TYPE": "2", "LANE_CNT": 2})
    mixed = A.aggregate([("a", one, True), ("b", two, True)], shares=[0.1, 0.9])
    assert mixed.lanes_per_direction == 2


def test_segment_surfaces_follow_the_data_dictionary() -> None:
    def surface(street: str) -> str | None:
        return A.parse_penndot(record("roadwaysegments", STREET_NAME=street)).surface

    assert surface("FIRST ST") == "asphalt"  # 61, bituminous pavement
    assert surface("THIRD ST") == "concrete"  # 71
    assert surface("FOURTH ST") == "bricks"  # 80, brick or block
    assert surface("EXAMPLE PY") is None  # 98, a bridge deck says nothing of the road


def test_admin_records_give_the_posted_speed_and_class() -> None:
    speeds = [A.parse_penndot(r) for r in records("roadwayadmin")]
    assert {facts.agency for facts in speeds} == {A.PENNDOT_AGENCY}
    assert {facts.speed_mph["posted"] for facts in speeds} <= {20, 25, 30, 35, 40, 45, 50, 55}
    interstate = A.parse_penndot(record("roadwayadmin", FHWA_FUNC_CLS="1"))
    assert interstate.functional_class == "1"


def test_a_shoulder_record_is_one_side_s_paved_width() -> None:
    left = record("roadwayshoulder", ST_RT_NO="0100", SEG_BGN="0002", SHLD_SIDE_IND="L")
    right = record("roadwayshoulder", ST_RT_NO="0100", SEG_BGN="0002", SHLD_SIDE_IND="R")
    assert A.parse_penndot(left).shoulder_ft == {"left": 0}
    assert A.parse_penndot(right).shoulder_ft == {"right": 10}


def test_a_local_road_gives_its_surface_and_name_only() -> None:
    street = A.parse_penndot(record("pennsylvanialocalroads", LR_NAME="ELM"))
    assert street.agency == A.PENNDOT_LOCAL_AGENCY
    assert (street.name, street.surface) == ("ELM STREET", "asphalt")
    assert not street.speed_mph and not street.lanes
    assert A.parse_penndot(record("pennsylvanialocalroads", LR_NAME="OAK")).surface == "bricks"
    # Mostly asphalt with a stretch of brick: the most miles win.
    mixed = record("pennsylvanialocalroads", LR_NAME="PINE", BITUMINOUS_MILES=0.11)
    assert A.parse_penndot(mixed).surface == "asphalt"
    assert A.parse_penndot({"LR_NAME": "X", "BITUMINOUS_MILES": None}) is None


def test_a_carriageway_count_is_taken_both_ways() -> None:
    both = record("roadwaytraffic", DIR_IND="B")
    assert A.penndot_count(both) == (both["CUR_AADT"], both["BASE_ADT_YR"])
    # One carriageway of a divided road: 30,000 its own way, 60,000 both.
    carriageway = record("roadwaytraffic", ST_RT_NO="0079", DIR_IND="W")
    assert A.penndot_count(carriageway) == (60000, 2026)
    assert A.penndot_count({"CUR_AADT": 0}) is None


def test_a_ramp_count_is_the_ramp_s_own() -> None:
    """A ramp (route 8078, `DIR_IND` N) is one-way, not one carriageway of a divided road."""
    ramp = record("roadwaytraffic", ST_RT_NO="8078", DIR_IND="N")
    assert A.penndot_count(ramp) == (5000, 2022)


def install(tmp_path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--data-root", str(tmp_path / "data"), *args],
        capture_output=True,
        text=True,
    )


def test_the_layers_install_and_load(tmp_path) -> None:
    """Every layer installs into `roadway.json` and loads back; a file given twice (a
    record in two boxes' files) installs once; the traffic layer installs as counts."""
    street = [
        arg for layer in LAYERS for arg in ("--penndot", str(DATA / f"penndot-{layer}.geojson"))
    ]
    run = install(
        tmp_path,
        *street,
        *("--penndot", str(DATA / "penndot-roadwayadmin.geojson")),
        *("--volume", str(DATA / "penndot-roadwaytraffic.geojson")),
        *("--volume-source", "penndot", "--aadt-property", "CUR_AADT"),
    )
    reference = tmp_path / "data" / "reference"
    assert (reference / "roadway.json").exists(), run.stderr
    blocks = ReferenceData.load_road_blocks(reference / "roadway.json")
    assert {b.facts.agency for b in blocks} == {A.PENNDOT_AGENCY, A.PENNDOT_LOCAL_AGENCY}
    assert len({b.feature_id for b in blocks}) == len(blocks)
    assert not any(b.feature_id.startswith("penndot-5-") for b in blocks)
    assert any(b.facts.speed_mph for b in blocks)
    assert any(b.facts.shoulder_ft for b in blocks)
    assert any(b.facts.surface == "concrete" for b in blocks)
    # Each layer contests a way's probes on its own, whatever file it came in, and each side
    # of the shoulders too.
    assert {b.layer for b in blocks} == {
        "penndot-segments",
        "penndot-admin",
        "penndot-shoulder-left",
        "penndot-shoulder-right",
        "penndot-local",
    }
    counts = json.loads((reference / "volume.json").read_text())
    assert counts and {row["agency"] for row in counts} == {"penndot"}
    assert {row["source"] for row in counts} == {"state"}
    assert all(row["year"] and row["year"] >= 2010 for row in counts)


class _Way:
    def __init__(self, osm_id: int, tags: dict, coordinates) -> None:
        self.osm_id, self.tags, self.coordinates = osm_id, tags, coordinates
        self.name = tags.get("name")


LINE = [(-80.0, 40.44), (-80.0, 40.443)]  # about 330 m


def _overlay(way: _Way, *facts: A.RoadFacts):
    """Each record a layer of its own, drawn on one line, as PennDOT's are installed."""
    blocks = [RoadFeature(f"b{n}", LINE, f, layer=f"penndot-{n}") for n, f in enumerate(facts)]
    found, _ = road_facts_by_way([way], [(way.osm_id, way.coordinates, False)], blocks)
    return overlay_road_facts([way], found).get(way.osm_id)


def test_a_state_road_takes_the_speed_and_fills_shoulder_and_surface() -> None:
    """The posted speed wins over OSM's, as VDOT's does; the shoulders, each side, and
    the surface fill only what OSM leaves unsaid. A two-way road reads the narrower side."""
    speed = A.RoadFacts(A.PENNDOT_AGENCY, speed_mph={"posted": 45})
    left = A.RoadFacts(A.PENNDOT_AGENCY, shoulder_ft={"left": 8})
    right = A.RoadFacts(A.PENNDOT_AGENCY, shoulder_ft={"right": 4})
    paved = A.RoadFacts(A.PENNDOT_AGENCY, surface="asphalt", lanes={"total": 2, "composite": 2})
    road = _Way(1, {"highway": "secondary", "maxspeed": "35 mph"}, LINE)
    result = _overlay(road, speed, left, right, paved)
    assert result.tags["maxspeed"] == "45 mph"
    assert result.tags["shoulder:left:width"] == "2.4"
    assert result.tags["shoulder:right:width"] == "1.2"
    assert shoulder_width_m(result.tags) == 1.2
    assert result.tags["surface"] == "asphalt"
    assert result.sources["shoulder"] == result.sources["surface"] == A.PENNDOT_AGENCY
    mapped = _Way(2, {"highway": "secondary", "shoulder": "no", "surface": "concrete"}, LINE)
    kept = _overlay(mapped, left, paved)
    assert (kept.tags["shoulder"], kept.tags["surface"]) == ("no", "concrete")
    assert "shoulder" not in kept.sources and "surface" not in kept.sources
    curb = _overlay(
        _Way(3, {"highway": "primary"}, LINE),
        A.RoadFacts(A.PENNDOT_AGENCY, shoulder_ft={"left": 0}),
        A.RoadFacts(A.PENNDOT_AGENCY, shoulder_ft={"right": 0}),
    )
    assert curb.tags["shoulder:left"] == curb.tags["shoulder:right"] == "no"
    assert has_shoulder(curb.tags) is False


def test_a_carriageway_keeps_its_right_shoulder() -> None:
    """One carriageway of a divided road, no shoulder on the median side and ten feet on
    the right: a one-way way reads the wider side, 3.0 m, not none."""
    carriageway = _Way(7, {"highway": "primary", "oneway": "yes"}, LINE)
    result = _overlay(
        carriageway,
        A.RoadFacts(A.PENNDOT_AGENCY, shoulder_ft={"left": 0}),
        A.RoadFacts(A.PENNDOT_AGENCY, shoulder_ft={"right": 10}),
    )
    assert shoulder_width_m(result.tags) == 3.0
    # Drawn the other way along the record's line, the sides swap with it.
    reverse = _Way(8, {"highway": "primary", "oneway": "yes"}, LINE[::-1])
    flipped = _overlay(
        reverse,
        A.RoadFacts(A.PENNDOT_AGENCY, shoulder_ft={"left": 0}),
        A.RoadFacts(A.PENNDOT_AGENCY, shoulder_ft={"right": 10}),
    )
    assert (flipped.tags["shoulder:right"], flipped.tags["shoulder:left:width"]) == ("no", "3.0")


def test_records_on_one_line_reach_the_way_only_from_layers_of_their_own() -> None:
    """In one contest the record nearest each probe takes it, so of two drawn on one line
    the way would read one; installed as layers of their own, it reads both."""
    speed = A.RoadFacts(A.PENNDOT_AGENCY, speed_mph={"posted": 45})
    lanes = A.RoadFacts(A.PENNDOT_AGENCY, lanes={"total": 4, "composite": 4})
    road = _Way(6, {"highway": "primary"}, LINE)
    entries = [(6, LINE, False)]
    one = [RoadFeature("a", LINE, speed), RoadFeature("b", LINE, lanes)]
    found, _ = road_facts_by_way([road], entries, one)
    assert len(found[6].blocks) == 1
    apart = [RoadFeature("a", LINE, speed, "speed"), RoadFeature("b", LINE, lanes, "lanes")]
    found, _ = road_facts_by_way([road], entries, apart)
    assert (found[6].speed_mph, found[6].lanes_per_direction) == (45, 2)


def test_a_state_record_stays_off_a_side_street_and_a_local_one_reaches_it() -> None:
    speed = A.RoadFacts(A.PENNDOT_AGENCY, speed_mph={"posted": 45})
    street = _Way(4, {"highway": "residential", "name": "Bertha Street"}, LINE)
    assert _overlay(street, speed) is None
    gravel = A.RoadFacts(A.PENNDOT_LOCAL_AGENCY, name="BERTHA STREET", surface="gravel")
    assert _overlay(street, gravel).tags["surface"] == "gravel"
    # Another street's local record does not reach it, nor a freeway beside it.
    other = A.RoadFacts(A.PENNDOT_LOCAL_AGENCY, name="CLIFF STREET", surface="gravel")
    assert _overlay(street, other) is None
    freeway = _Way(5, {"highway": "motorway", "name": "Penn Lincoln Parkway"}, LINE)
    assert _overlay(freeway, other) is None


def test_an_unnamed_way_takes_no_local_record() -> None:
    gravel = A.RoadFacts(A.PENNDOT_LOCAL_AGENCY, name="BERTHA STREET", surface="gravel")
    for highway in ("residential", "unclassified"):
        assert _overlay(_Way(9, {"highway": highway}, LINE), gravel) is None, highway


def test_a_way_named_only_by_street_types_takes_its_own_local_record() -> None:
    """A "Street Road" has no identifying word, so the names neither agree nor disagree."""
    street_road = _Way(10, {"highway": "unclassified", "name": "Street Road"}, LINE)
    own = A.RoadFacts(A.PENNDOT_LOCAL_AGENCY, name="STREET RD", surface="gravel")
    assert _overlay(street_road, own).tags["surface"] == "gravel"
    for name in ("AVENUE ROAD", None):
        other = A.RoadFacts(A.PENNDOT_LOCAL_AGENCY, name=name, surface="gravel")
        assert _overlay(street_road, other) is None, name


def test_a_divided_road_s_count_is_its_two_carriageways_added() -> None:
    """Made up after PA 228 east of Mars Crider Road, where PennDOT gives the eastbound
    carriageway the station's whole count and the westbound about 300, so each taken twice
    read double and tiny. The two carriageways' counts are added instead, each side the
    road's; where they are split evenly that is what twice one of them was. Two-way records
    stand as they are."""
    spec = importlib.util.spec_from_file_location("install_reference_data", SCRIPT)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    path = DATA / "penndot-roadwaytraffic-mars.geojson"
    rows = script.volume_rows(path, "penndot", None, "CUR_AADT")
    properties = {p["OBJECTID"]: p for p in records("roadwaytraffic-mars")}

    def count(route: str, segment: str, direction: str) -> int:
        (row,) = [
            row
            for row in rows
            if (p := properties[int(row["id"].split("-")[-2])])["ST_RT_NO"] == route
            and p["SEG_BGN"] == segment
            and p["DIR_IND"] == direction
        ]
        return row["aadt"]

    assert (count("0500", "0130", "E"), count("0500", "0131", "W")) == (16390, 16390)
    # Beside two eastbound records, half each: their counts weighted by how much each runs beside.
    assert count("0500", "0151", "W") == 16500
    assert (count("0500", "0127", "E"), count("0500", "0127", "W")) == (9300, 9300)
    assert (count("1500", "0010", "B"), count("1500", "0050", "B")) == (1200, 700)
    # Without the other carriageway beside it a record is still taken twice.
    assert A.penndot_count({"CUR_AADT": 302, "DIR_IND": "W", "ST_RT_NO": "0228"}) == (604, None)
    assert A.penndot_count({"CUR_AADT": 302, "DIR_IND": "W"}, 16162.0) == (16464, None)
