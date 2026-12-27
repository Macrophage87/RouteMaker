"""Installing the agency street layers, and loading what was installed.

The script is run as an operator would run it, on layers shaped as
`scripts/fetch_agency_layer.py` stores them; the result is read back with the
production loader (`ReferenceData.load_road_blocks`) and conflated, so a field
the installer writes and the loader cannot read fails here.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from types import SimpleNamespace

import pytest
from rebuild_fixtures import REPO

from pipeline.conflation import conflate_blocks, road_facts_by_way
from pipeline.run import ReferenceData
from routemaker import agency_roads as A

SCRIPT = REPO / "scripts" / "install_reference_data.py"

K_STREET = [[-77.0560, 38.9025], [-77.0540, 38.9025]]
CHARLES = [[-76.6150, 39.2900], [-76.6150, 39.2920]]
ROYAL = [[-77.0420, 38.8040], [-77.0420, 38.8060]]


def collection(features: list[dict]) -> str:
    return json.dumps({"type": "FeatureCollection", "features": features})


def dc_feature(object_id: int, geometry: dict, **properties) -> dict:
    record = {
        "OBJECTID": object_id,
        "ROUTENAME": "K ST NW",
        "TOTALTRAVELLANESINBOUND": 1,
        "TOTALTRAVELLANESOUTBOUND": 1,
        "TOTALTRAVELLANES": 2,
        "TOTALPARKINGLANES": 0,
        "SPEEDLIMITS_OB": 25,
        "SUMMARYDIRECTION": "BD",
    }
    record.update(properties)
    return {"type": "Feature", "id": object_id, "geometry": geometry, "properties": record}


def line(coordinates) -> dict:
    return {"type": "LineString", "coordinates": coordinates}


def baltimore_feature(object_id: int, geometry: dict, **properties) -> dict:
    record = {
        "OBJECTID": object_id,
        "feanme": "CHARLES",
        "featype": "ST",
        "subtype": "STRPRD",
        "feat_status": "A",
        "drivable": "Y",
        "speed": 25,
    }
    record.update(properties)
    return {"type": "Feature", "geometry": geometry, "properties": record}


def alexandria_feature(object_id: int, geometry: dict, **properties) -> dict:
    record = {
        "OBJECTID": object_id,
        "FULL_NAME": "S ROYAL ST",
        "SPEED_LIMIT": 20,
        "ONEWAY": "BOTH",
        "MTFCC": "LOCAL NEIGHBORHOOD ROAD, RURAL ROAD, CITY STREET",
        "SEG_TYPE": "OTHER CENTERLINE",
        "SEG_EXIST": "Y",
        "LANES": None,
    }
    record.update(properties)
    return {"type": "Feature", "geometry": geometry, "properties": record}


def install(tmp_path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--data-root", str(tmp_path / "data"), *args],
        capture_output=True,
        text=True,
    )


@pytest.fixture
def layers(tmp_path):
    dc = tmp_path / "dc.geojson"
    dc.write_text(
        collection(
            [
                dc_feature(1, line(K_STREET), BLOCKKEY="9182b2fe27e4fc6eb77a0fd342c58f75"),
                # A block carrying nothing the classifier reads is not stored.
                dc_feature(
                    2,
                    line([[-77.0, 38.9], [-77.001, 38.9]]),
                    TOTALTRAVELLANES=0,
                    TOTALTRAVELLANESINBOUND=0,
                    TOTALTRAVELLANESOUTBOUND=0,
                    TOTALPARKINGLANES=None,
                    SPEEDLIMITS_OB=None,
                    SUMMARYDIRECTION=None,
                ),
            ]
        )
    )
    balt = tmp_path / "balt.geojson"
    balt.write_text(
        collection(
            [
                baltimore_feature(1, line(CHARLES)),
                baltimore_feature(2, line(CHARLES), feat_status="P"),
                baltimore_feature(3, line(CHARLES), drivable="N"),
                baltimore_feature(4, line(CHARLES), speed=1),
                baltimore_feature(
                    5,
                    {"type": "MultiLineString", "coordinates": [CHARLES, K_STREET]},
                    oneway="FT",
                ),
            ]
        )
    )
    return dc, balt


def test_the_installer_writes_the_blocks_the_loader_reads(tmp_path, layers) -> None:
    dc, balt = layers
    done = install(tmp_path, "--roadway-block", str(dc), "--baltimore-centerline", str(balt))
    assert "street blocks" in done.stdout
    path = tmp_path / "data" / "reference" / "roadway.json"
    blocks = ReferenceData.load_road_blocks(path)
    ids = {block.feature_id for block in blocks}
    # DC block 1, Baltimore 1 (speed), 5 twice (one-way, two parts); the rest dropped.
    assert ids == {"dc-1-0", "baltimore-1-0", "baltimore-5-0", "baltimore-5-1"}
    by_id = {block.feature_id: block for block in blocks}
    assert by_id["dc-1-0"].facts == A.parse_dc_roadway_block(layers_properties(dc, 1))
    assert by_id["dc-1-0"].facts.parking_lanes == 0, "no parking is recorded, not omitted"
    # The layer's own key, which the owner's block corrections name it by.
    assert by_id["dc-1-0"].facts.block_key == "9182b2fe27e4fc6eb77a0fd342c58f75"
    assert by_id["baltimore-5-1"].facts.way == "one"
    assert by_id["baltimore-1-0"].facts.speed_mph == {"centerline": 25}


def layers_properties(path, object_id: int) -> dict:
    for feature in json.loads(path.read_text())["features"]:
        if feature["properties"]["OBJECTID"] == object_id:
            return feature["properties"]
    raise AssertionError(object_id)


def test_what_is_installed_conflates_onto_a_way_along_it(tmp_path, layers) -> None:
    dc, balt = layers
    install(tmp_path, "--roadway-block", str(dc))
    blocks = ReferenceData.load_road_blocks(tmp_path / "data" / "reference" / "roadway.json")
    way = (7, [(-77.0558, 38.90252), (-77.0542, 38.90252)], False)
    result = conflate_blocks([way], blocks, {7: "K Street Northwest"})
    assert [share.feature_id for share in result.matched[7]] == ["dc-1-0"]


def test_without_a_street_flag_no_file_is_written(tmp_path) -> None:
    install(tmp_path)
    assert not (tmp_path / "data" / "reference" / "roadway.json").exists()


def test_one_layer_alone_is_installed(tmp_path, layers) -> None:
    _dc, balt = layers
    install(tmp_path, "--baltimore-centerline", str(balt))
    blocks = ReferenceData.load_road_blocks(tmp_path / "data" / "reference" / "roadway.json")
    assert {block.facts.agency for block in blocks} == {A.BALTIMORE_AGENCY}


def test_alexandria_transport_streets_installs_its_speeds(tmp_path) -> None:
    """PLAN.md item 183: the city's posted speed, CC0 from its OpenData portal since
    2026-10-16, installs like the other street layers; a record with no speed, an
    interstate and an alley are not stored."""
    alx = tmp_path / "datasets" / "alexandria-transport-streets" / "layer.geojson"
    alx.parent.mkdir(parents=True)
    alx.write_text(
        collection(
            [
                alexandria_feature(1, line(ROYAL)),
                alexandria_feature(2, line(ROYAL), SPEED_LIMIT=None),
                alexandria_feature(3, line(ROYAL), MTFCC="INTERSTATE HIGHWAY", SPEED_LIMIT=55),
                alexandria_feature(4, line(ROYAL), MTFCC="ALLEY"),
            ]
        )
    )
    done = install(tmp_path, "--alexandria-streets", str(alx))
    assert done.returncode == 1, done.stderr  # only the other required files are missing
    blocks = ReferenceData.load_road_blocks(tmp_path / "data" / "reference" / "roadway.json")
    assert [block.feature_id for block in blocks] == ["alexandria-1-0"]
    facts = blocks[0].facts
    assert facts.agency == A.ALEXANDRIA_AGENCY
    assert facts.speed_mph == {"posted": 20}
    assert facts.way is None, "the city's one-way record is not read"


def test_two_blocks_with_one_object_id_are_refused(tmp_path) -> None:
    dc = tmp_path / "dc.geojson"
    dc.write_text(collection([dc_feature(1, line(K_STREET)), dc_feature(1, line(K_STREET))]))
    done = install(tmp_path, "--roadway-block", str(dc))
    assert done.returncode == 2
    assert "share an id" in done.stderr


def test_the_loader_warns_and_returns_nothing_where_no_blocks_are_installed(
    tmp_path, caplog
) -> None:
    with caplog.at_level(logging.WARNING, logger="pipeline.run"):
        blocks = ReferenceData.load_road_blocks(tmp_path / "roadway.json")
    assert blocks == ()
    assert "roadway.json is absent" in caplog.text


def test_an_internal_only_layer_is_refused_and_nothing_is_written(tmp_path, layers) -> None:
    """OWNER-DECISIONS 155: Arlington's layer is internal comparison only (as
    Alexandria's Transport Streets was until 2026-10-16). Review r1 found them kept out
    only because their field names differ; the installer now refuses anything under
    internal-only/, whichever flag names it."""
    dc, _balt = layers
    hidden = tmp_path / "internal-only" / "arlington-bike-comfort-index" / "layer.geojson"
    hidden.parent.mkdir(parents=True)
    hidden.write_text(dc.read_text())
    for flag in ("--roadway-block", "--baltimore-centerline", "--alexandria-streets"):
        done = install(tmp_path, flag, str(hidden))
        assert done.returncode == 2, flag
        assert "internal comparison only" in done.stderr
        assert not (tmp_path / "data" / "reference" / "roadway.json").exists()
        # Refused before anything is written (review r2: the crossings fixture
        # was installed first).
        assert not (tmp_path / "data" / "reference").exists(), flag


def test_an_internal_only_volume_layer_is_refused_before_anything_is_written(
    tmp_path, layers
) -> None:
    """M34 of review r3: `--volume` goes through the same refusal as the street
    layers, before the reference directory is made."""
    dc, _balt = layers
    hidden = tmp_path / "internal-only" / "arlington-bci" / "counts.geojson"
    hidden.parent.mkdir(parents=True)
    hidden.write_text(dc.read_text())
    done = install(
        tmp_path, "--volume", str(hidden), "--volume-source", "ddot", "--volume-year", "2024"
    )
    assert done.returncode == 2
    assert "internal comparison only" in done.stderr
    assert not (tmp_path / "data" / "reference").exists()


# Two carriageways of a divided route about 60 m apart near Richmond, each one straight
# 5.5 km segment (its middle is cells away from both ends), and one route inventoried in
# its prime direction only.
I95_NB = [[-77.4300, 37.5000], [-77.4300, 37.5500]]
I95_SB = [[-77.4307, 37.5000], [-77.4307, 37.5500]]
US29_NB = [[-78.4700, 38.0800], [-78.4700, 38.0900]]


def vdot_lanes_feature(object_id: int, geometry: dict, **properties) -> dict:
    record = {"OBJECTID": object_id, "RTE_NM": "R-VA   IS00095NB", "FACILITY": 4}
    record.update(properties)
    return {"type": "Feature", "geometry": geometry, "properties": record}


def test_vdot_layers_install_speeds_and_lanes_by_carriageway(tmp_path) -> None:
    """VDOT's posted speeds and lane inventory: a divided route recorded in both
    directions counts each carriageway's own lanes; one recorded in its prime direction
    only counts both ways; a school zone and a ramp are not stored."""
    speed = tmp_path / "vdot-speed.geojson"
    speed.write_text(
        collection(
            [
                {
                    "type": "Feature",
                    "geometry": line(US29_NB),
                    "properties": {
                        "OBJECTID": 1,
                        "CAR_SPEED_LIMIT": 55,
                        "SPEEDZONE_TYPE_DSC": "Conventional",
                        "ROUTE_COMMON_NAME": "US-29N",
                    },
                },
                {
                    "type": "Feature",
                    "geometry": line(US29_NB),
                    "properties": {
                        "OBJECTID": 2,
                        "CAR_SPEED_LIMIT": 25,
                        "SPEEDZONE_TYPE_DSC": "Variable School",
                        "ROUTE_COMMON_NAME": "US-29N",
                    },
                },
            ]
        )
    )
    lanes = tmp_path / "vdot-lanes.geojson"
    lanes.write_text(
        collection(
            [
                vdot_lanes_feature(1, line(I95_NB), NUMBEROFLANE=3),
                vdot_lanes_feature(2, line(I95_SB), NUMBEROFLANE=3, RTE_NM="R-VA   IS00095SB"),
                vdot_lanes_feature(3, line(US29_NB), NUMBEROFLANE=4, RTE_NM="R-VA   US00029NB"),
                vdot_lanes_feature(4, line(US29_NB), NUMBEROFLANE=0, RTE_NM="R-VA   US00029SB"),
                vdot_lanes_feature(5, line(I95_NB), NUMBEROFLANE=1, FACILITY=1),
            ]
        )
    )
    # The same records in a second box's file (a record touching both boxes) install once.
    install(
        tmp_path,
        *("--vdot-speed", str(speed), "--vdot-lanes", str(lanes), "--vdot-lanes", str(lanes)),
    )
    blocks = ReferenceData.load_road_blocks(tmp_path / "data" / "reference" / "roadway.json")
    by_id = {block.feature_id: block.facts for block in blocks}
    assert set(by_id) == {
        "vdot-speed-1-1-0",
        "vdot-lanes-1-1-0",
        "vdot-lanes-1-2-0",
        "vdot-lanes-1-3-0",
    }
    assert {facts.agency for facts in by_id.values()} == {A.VDOT_AGENCY}
    assert by_id["vdot-speed-1-1-0"].speed_mph == {"posted": 55}
    assert A.lanes_per_direction(by_id["vdot-lanes-1-1-0"]) == 3
    assert A.lanes_per_direction(by_id["vdot-lanes-1-2-0"]) == 3
    assert A.lanes_per_direction(by_id["vdot-lanes-1-3-0"]) == 2


def test_the_florida_counties_install_in_contests_of_their_own(tmp_path) -> None:
    """A county line drawn on the state's leaves the state's record its share of the way, and
    a road only the county records takes the county's speed."""
    road = [[-81.7900, 26.4500], [-81.7900, 26.4540]]
    far = [[-81.7800, 26.4500], [-81.7800, 26.4540]]

    def lee(object_id, name, coordinates, speed):
        properties = {"OBJECTID": object_id, "Full_St_Name": name, "SpeedLimit": speed}
        properties |= {"SPEED_DISPATCH": speed, "RoadClass": "H"}
        return {"type": "Feature", "geometry": line(coordinates), "properties": properties}

    state = {"FID": 1, "ROADWAY": "12000597", "ROAD_SIDE": "C", "SPEED": 45}
    fdot = tmp_path / "fdot-max-speed.geojson"
    fdot.write_text(collection([{"type": "Feature", "geometry": line(road), "properties": state}]))
    county = tmp_path / "lee-road-centerlines.geojson"
    county.write_text(
        collection(
            [
                lee(1, "THREE OAKS PARKWAY", road, 40),
                lee(2, "VIA COCONUT POINT", far, 35),
                lee(3, "ELSEWHERE LANE", far, 25),
            ]
        )
    )
    done = install(tmp_path, "--fdot", fdot, "--fl-county", county)
    blocks = ReferenceData.load_road_blocks(tmp_path / "data" / "reference" / "roadway.json")
    assert len(blocks) == 3, done.stderr
    assert {b.layer for b in blocks if b.facts.agency == A.LEE_AGENCY} == {A.LEE_AGENCY}

    def way(osm_id, name, coordinates):
        tags = {"highway": "secondary", "name": name}
        return SimpleNamespace(
            osm_id=osm_id, name=name, tags=tags, coordinates=[tuple(c) for c in coordinates]
        )

    ways = [
        way(1, "Three Oaks Parkway", road),
        way(2, "Via Coconut Point", far),
        way(3, None, far),
    ]
    facts, _ = road_facts_by_way(ways, [(w.osm_id, w.coordinates, False) for w in ways], blocks)
    read = {w.osm_id: A.overlay(w.tags, facts[w.osm_id]) for w in ways if w.osm_id in facts}
    # An unnamed way takes no county record.
    assert {i: (o.tags["maxspeed"], o.sources["maxspeed"]) for i, o in read.items()} == {
        1: ("45 mph", A.FDOT_AGENCY),
        2: ("35 mph", A.LEE_AGENCY),
    }
