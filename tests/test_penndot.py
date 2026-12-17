"""PennDOT's road layers for the Western Maryland and Pittsburgh area.

Read from a small sample of the real layers (tests/data/penndot, downtown Pittsburgh), so a
field PennDOT renames or a code read wrongly fails here: the parse
(`agency_roads.parse_penndot`, `penndot_count`), the install (`--penndot`, `--volume ...
--volume-source penndot`) read back with the production loader, and what the overlay writes
onto a way.
"""

from __future__ import annotations

import json
import subprocess
import sys

from rebuild_fixtures import REPO

from pipeline.conflation import RoadFeature, overlay_road_facts, road_facts_by_way
from pipeline.run import ReferenceData
from routemaker import agency_roads as A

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
    2 is a two-way road, its count both directions (I-279's carriageways, two lanes each)."""
    carriageway = A.parse_penndot(record("roadwaysegments", ST_RT_NO="0279", FAC_TYPE="1"))
    assert carriageway.agency == A.PENNDOT_AGENCY
    assert A.lanes_per_direction(carriageway) == carriageway.lanes["total"] // 2
    assert "composite" not in carriageway.lanes
    two_way = next(
        A.parse_penndot(r)
        for r in records("roadwaysegments")
        if r["FAC_TYPE"] == "2" and r["LANE_CNT"] == 2
    )
    assert two_way.lanes == {"total": 2, "composite": 2}
    assert A.lanes_per_direction(two_way) == 1


def test_segment_surfaces_follow_the_data_dictionary() -> None:
    by_code = {r["SURF_TYPE"]: A.parse_penndot(r).surface for r in records("roadwaysegments")}
    assert by_code["61"] == "asphalt"
    assert by_code["71"] == "concrete"
    assert by_code.get("98") is None  # a bridge deck says nothing of the road
    assert A.PENNDOT_SURFACES["40"] == "gravel"


def test_admin_records_give_the_posted_speed_and_class() -> None:
    speeds = [A.parse_penndot(r) for r in records("roadwayadmin")]
    assert {facts.agency for facts in speeds} == {A.PENNDOT_AGENCY}
    assert {facts.speed_mph["posted"] for facts in speeds} <= {20, 25, 30, 35, 40, 45, 50, 55}
    interstate = A.parse_penndot(record("roadwayadmin", FHWA_FUNC_CLS="1"))
    assert interstate.functional_class == "1"


def test_a_shoulder_record_is_one_side_s_paved_width() -> None:
    wide = A.parse_penndot(record("roadwayshoulder", ST_RT_NO="0579", SHLD_PAVE_WIDTH=10))
    assert wide.shoulder_width_ft == 10
    none = A.parse_penndot(record("roadwayshoulder", SHLD_TYPE="CU"))
    assert none.shoulder_width_ft == 0


def test_a_local_road_gives_its_surface_and_name_only() -> None:
    street = A.parse_penndot(record("pennsylvanialocalroads", LR_NAME="CASSATT"))
    assert street.agency == A.PENNDOT_LOCAL_AGENCY
    assert (street.name, street.surface) == ("CASSATT STREET", "asphalt")
    assert not street.speed_mph and not street.lanes
    assert A.parse_penndot(record("pennsylvanialocalroads", LR_NAME="ISABELLA")).surface == "bricks"
    # Mostly asphalt with a stretch of brick: the most miles win.
    mixed = record("pennsylvanialocalroads", LR_NAME="PROTECTORY", BITUMINOUS_MILES=0.11)
    assert A.parse_penndot(mixed).surface == "asphalt"
    assert A.parse_penndot({"LR_NAME": "X", "BITUMINOUS_MILES": None}) is None


def test_a_carriageway_count_is_taken_both_ways() -> None:
    both = record("roadwaytraffic", DIR_IND="B")
    assert A.penndot_count(both) == (both["CUR_AADT"], both["BASE_ADT_YR"])
    north = record("roadwaytraffic", DIR_IND="N")
    assert A.penndot_count(north)[0] == 2 * north["CUR_AADT"]
    assert A.penndot_count({"CUR_AADT": 0}) is None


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
    assert any(b.facts.shoulder_width_ft for b in blocks)
    assert any(b.facts.surface == "concrete" for b in blocks)
    # Each file contests a way's probes on its own, and each side of the shoulders too.
    shoulder_layers = {b.layer for b in blocks if b.facts.shoulder_width_ft is not None}
    assert shoulder_layers == {"penndot-3-L", "penndot-3-R"}
    assert all(b.layer and b.layer.startswith("penndot-") for b in blocks)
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
    """The posted speed wins over OSM's, as VDOT's does; the narrower side's shoulder
    and the surface fill only what OSM leaves unsaid."""
    speed = A.RoadFacts(A.PENNDOT_AGENCY, speed_mph={"posted": 45})
    left = A.RoadFacts(A.PENNDOT_AGENCY, shoulder_width_ft=8)
    right = A.RoadFacts(A.PENNDOT_AGENCY, shoulder_width_ft=4)
    paved = A.RoadFacts(A.PENNDOT_AGENCY, surface="asphalt", lanes={"total": 2, "composite": 2})
    road = _Way(1, {"highway": "secondary", "maxspeed": "35 mph"}, LINE)
    result = _overlay(road, speed, left, right, paved)
    assert result.tags["maxspeed"] == "45 mph"
    assert (result.tags["shoulder"], result.tags["shoulder:width"]) == ("yes", "1.2")
    assert result.tags["surface"] == "asphalt"
    assert result.sources["shoulder"] == result.sources["surface"] == A.PENNDOT_AGENCY
    mapped = _Way(2, {"highway": "secondary", "shoulder": "no", "surface": "concrete"}, LINE)
    kept = _overlay(mapped, left, paved)
    assert (kept.tags["shoulder"], kept.tags["surface"]) == ("no", "concrete")
    assert "shoulder" not in kept.sources and "surface" not in kept.sources
    curb = _overlay(
        _Way(3, {"highway": "primary"}, LINE), A.RoadFacts(A.PENNDOT_AGENCY, shoulder_width_ft=0)
    )
    assert curb.tags["shoulder"] == "no"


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
