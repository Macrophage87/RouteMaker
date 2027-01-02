"""The water and restrooms layer's build step (scripts/build_water_restrooms.py).

Run against a small made-up extract: which OSM features count, which are left
out, and the file the front end reads.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "build_water_restrooms.py"

spec = importlib.util.spec_from_file_location("build_water_restrooms", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["build_water_restrooms"] = mod
spec.loader.exec_module(mod)

IN = (-77.0, 38.9)


def _kind(tags: dict[str, str]) -> tuple[str | None, str | None] | None:
    a = mod.classify("n1", tags, *IN)
    return (a.water, a.toilet) if a else None


@pytest.mark.parametrize(
    "tags, kind",
    [
        ({"amenity": "drinking_water"}, ("p", None)),
        # Marked undrinkable: still a source, for a rider with a filter.
        ({"amenity": "drinking_water", "drinking_water": "no"}, ("n", None)),
        ({"amenity": "water_point"}, ("p", None)),
        ({"amenity": "water_point", "drinking_water": "no"}, ("n", None)),
        # A tap, well or spring is drinkable only when marked so.
        ({"man_made": "water_tap"}, ("n", None)),
        ({"man_made": "water_tap", "drinking_water": "yes"}, ("p", None)),
        ({"man_made": "water_well", "drinking_water": "no"}, ("n", None)),
        ({"natural": "spring"}, ("n", None)),
        ({"natural": "spring", "drinking_water": "yes"}, ("p", None)),
        ({"amenity": "fountain"}, None),
        ({"amenity": "fountain", "drinking_water": "yes"}, ("p", None)),
        ({"amenity": "restaurant", "drinking_water": "yes"}, None),
        # Restrooms by how they flush.
        ({"amenity": "toilets"}, (None, "u")),
        ({"amenity": "toilets", "toilets:disposal": "flush"}, (None, "f")),
        ({"amenity": "toilets", "toilets:disposal": "chemical"}, (None, "b")),
        ({"amenity": "toilets", "toilets:disposal": "pitlatrine"}, (None, "b")),
        ({"amenity": "toilets", "toilets:disposal": "composting"}, (None, "b")),
        ({"amenity": "toilets", "portable": "yes"}, (None, "b")),
        ({"amenity": "toilets", "toilets:disposal": "flush;chemical"}, (None, "f")),
        ({"amenity": "toilets", "drinking_water": "yes"}, ("p", "u")),
        ({"amenity": "toilets", "drinking_water": "no"}, (None, "u")),
        # Public only, in use only.
        ({"amenity": "toilets", "access": "public"}, (None, "u")),
        ({"amenity": "toilets", "access": "permissive"}, (None, "u")),
        ({"amenity": "toilets", "access": "customers"}, None),
        ({"amenity": "toilets", "access": "private"}, None),
        ({"amenity": "drinking_water", "access": "no"}, None),
        ({"natural": "spring", "access": "private"}, None),
        ({"amenity": "toilets", "disused": "yes"}, None),
        ({"disused:amenity": "toilets"}, None),
        ({"amenity": "toilets", "abandoned": "yes"}, None),
        # Every basic disposal value, and access values that are public.
        ({"amenity": "toilets", "toilets:disposal": "bucket"}, (None, "b")),
        ({"amenity": "toilets", "toilets:disposal": "dry_toilet"}, (None, "b")),
        ({"amenity": "toilets", "toilets:disposal": "incineration"}, (None, "b")),
        ({"amenity": "toilets", "toilets:disposal": "flush ; chemical"}, (None, "f")),
        ({"amenity": "toilets", "access": "yes"}, (None, "u")),
        ({"amenity": "toilets", "access": "designated"}, (None, "u")),
        # More water sources.
        ({"amenity": "shelter", "drinking_water": "yes"}, ("p", None)),
        ({"amenity": "shelter"}, None),
        ({"man_made": "water_well"}, ("n", None)),
        ({"man_made": "water_tap", "drinking_water": "no"}, ("n", None)),
        # Historic springs are landmarks, not sources, unless marked drinkable.
        ({"natural": "spring", "historic": "yes"}, None),
        ({"natural": "spring", "historic": "spring"}, None),
        ({"natural": "spring", "historic": "memorial", "drinking_water": "no"}, None),
        ({"natural": "spring", "ruins": "yes"}, None),
        ({"natural": "spring", "historic": "no"}, ("n", None)),
        ({"natural": "spring", "historic": "yes", "drinking_water": "yes"}, ("p", None)),
        ({"amenity": "drinking_water", "natural": "spring", "historic": "yes"}, ("p", None)),
        ({"amenity": "water_point", "natural": "spring", "historic": "yes"}, ("p", None)),
        # A historic fountain that still runs is drinking water.
        ({"amenity": "drinking_water", "historic": "yes"}, ("p", None)),
    ],
)
def test_what_counts(tags, kind):
    assert _kind(tags) == kind


def test_outside_the_coverage_box_is_dropped():
    assert mod.classify("n1", {"amenity": "toilets"}, -80.0, 38.9) is None


def test_settings_box_matches():
    text = (REPO / "src" / "config" / "settings.py").read_text()
    assert f"COVERAGE_BBOX = {mod.COVERAGE_BBOX}" in text


def test_details_kept_and_cleaned():
    a = mod.classify(
        "n1",
        {
            "amenity": "drinking_water",
            "name": "  Mile  4\nfountain ",
            "fee": "no",
            "wheelchair": "maybe",
            "opening_hours": "Apr-Oct",
            "seasonal": "summer",
            "bottle": "yes",
        },
        -77.0000049,
        38.9123456,
    )
    assert (a.lon, a.lat) == (-77.0, 38.91235)
    assert a.name == "Mile 4 fountain"
    assert a.fee == "no"
    assert a.wheelchair is None
    assert a.hours == "Apr-Oct"
    assert a.seasonal == "summer"
    assert a.bottle is True
    # A bottle filler is said of drinking water only.
    assert mod.classify("n1", {"man_made": "water_tap", "bottle": "yes"}, *IN).bottle is False
    assert mod.classify("n1", {"amenity": "toilets", "seasonal": "no"}, *IN).seasonal is None
    # Values outside the few the front end knows are dropped, not passed on.
    odd = mod.classify("n1", {"amenity": "toilets", "fee": "donation", "wheelchair": "bad"}, *IN)
    assert (odd.fee, odd.wheelchair) == (None, None)
    kept = mod.classify("n1", {"amenity": "toilets", "fee": "yes", "wheelchair": "limited"}, *IN)
    assert (kept.fee, kept.wheelchair) == ("yes", "limited")


def test_document_is_short_and_sorted():
    doc = mod.document(
        [
            mod.Amenity("w5", -77.1, 38.8, None, "f", name="Comfort station"),
            mod.Amenity("n20", -77.2, 38.7, "p", None, bottle=True),
            mod.Amenity("n3", -77.3, 38.6, "p", "b", fee="yes"),
            mod.Amenity("throne-a", -77.0, 38.9, None, "f", op="Throne"),
            mod.Amenity("n4", -77.4, 38.5, None, "u", op="Throne"),
        ]
    )
    assert doc["source"] == "OpenStreetMap contributors, ODbL 1.0"
    assert doc["also"].startswith("Throne units: throne-restrooms.json")
    # OSM nodes, then ways, by number; the Throne list's units last.
    assert doc["points"] == [
        {"id": "n3", "x": -77.3, "y": 38.6, "w": "p", "t": "b", "fee": "yes"},
        {"id": "n4", "x": -77.4, "y": 38.5, "t": "u", "op": "Throne"},
        {"id": "n20", "x": -77.2, "y": 38.7, "w": "p", "b": 1},
        {"id": "w5", "x": -77.1, "y": 38.8, "t": "f", "n": "Comfort station"},
        {"id": "throne-a", "x": -77.0, "y": 38.9, "t": "f", "op": "Throne"},
    ]


OSM = """<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6" generator="test">
 <node id="1" version="1" lat="38.90" lon="-77.00">
  <tag k="amenity" v="drinking_water"/>
 </node>
 <node id="2" version="1" lat="38.91" lon="-77.01">
  <tag k="amenity" v="toilets"/><tag k="access" v="customers"/>
 </node>
 <node id="3" version="1" lat="38.92" lon="-77.02"/>
 <node id="4" version="1" lat="38.92" lon="-77.00"/>
 <node id="5" version="1" lat="38.94" lon="-77.00"/>
 <node id="6" version="1" lat="38.94" lon="-77.02"/>
 <node id="7" version="1" lat="38.95" lon="-77.03">
  <tag k="amenity" v="bench"/>
 </node>
 <node id="8" version="1" lat="38.96" lon="-77.04">
  <tag k="natural" v="spring"/>
 </node>
 <node id="9" version="1" lat="38.93" lon="-77.01">
  <tag k="amenity" v="toilets"/><tag k="opening_hours" v="dawn-dusk"/><tag k="fee" v="no"/>
 </node>
 <node id="11" version="1" lat="38.97" lon="-77.05">
  <tag k="natural" v="spring"/><tag k="historic" v="yes"/><tag k="name" v="Old Spring"/>
 </node>
 <way id="10" version="1">
  <nd ref="3"/><nd ref="4"/><nd ref="5"/><nd ref="6"/><nd ref="3"/>
  <tag k="amenity" v="toilets"/><tag k="building" v="yes"/><tag k="name" v="Comfort station"/>
  <tag k="toilets:disposal" v="flush"/>
 </way>
</osm>
"""


SQUARE = ((-77.02, 38.92), (-77.0, 38.92), (-77.0, 38.94), (-77.02, 38.94))


def _building(tags: dict[str, str]):
    return mod.Element("w10", tags, -77.01, 38.93, SQUARE)


def test_a_node_inside_a_restroom_building_merges_into_it():
    building = _building({"amenity": "toilets", "building": "yes", "name": "Comfort station"})
    node = mod.Element(
        "n5",
        {
            "amenity": "toilets",
            "toilets:disposal": "flush",
            "opening_hours": "06:00-22:00",
            "wheelchair": "yes",
            "fee": "no",
        },
        -77.005,
        38.935,
    )
    (merged,) = mod.merge_restrooms([node], [building])
    assert (merged.osm, merged.lon, merged.lat) == ("w10", -77.01, 38.93)
    a = mod.classify(merged.osm, merged.tags, merged.lon, merged.lat)
    assert (a.toilet, a.name, a.hours, a.wheelchair, a.fee) == (
        "f",
        "Comfort station",
        "06:00-22:00",
        "yes",
        "no",
    )


def test_the_richer_element_wins_a_conflict():
    rich = _building({"building": "toilets", "name": "Boathouse", "fee": "yes", "wheelchair": "no"})
    poor = mod.Element("n5", {"amenity": "toilets", "fee": "no"}, -77.01, 38.93)
    (merged,) = mod.merge_restrooms([poor], [rich])
    assert merged.tags["fee"] == "yes" and merged.tags["amenity"] == "toilets"
    # On a tie the node, mapped as the restroom itself, wins.
    tie = _building({"amenity": "toilets", "fee": "yes"})
    (merged,) = mod.merge_restrooms([poor], [tie])
    assert merged.tags["fee"] == "no"


def test_several_nodes_in_one_building_are_one_place():
    building = _building({"building": "toilets"})
    nodes = [
        mod.Element("n5", {"amenity": "toilets", "male": "yes"}, -77.015, 38.93),
        mod.Element("n6", {"amenity": "toilets", "female": "yes"}, -77.005, 38.93),
    ]
    (merged,) = mod.merge_restrooms(nodes, [building])
    assert merged.osm == "w10" and merged.tags["male"] == merged.tags["female"] == "yes"


def test_a_node_outside_the_building_stays_its_own_place():
    building = _building({"amenity": "toilets", "building": "yes"})
    node = mod.Element("n5", {"amenity": "toilets"}, -77.03, 38.93)
    assert [e.osm for e in mod.merge_restrooms([node], [building])] == ["w10", "n5"]
    # A bare building=toilets with nothing inside says nothing of public use.
    bare = _building({"building": "toilets"})
    assert [e.osm for e in mod.merge_restrooms([node], [bare])] == ["n5"]


def test_a_building_that_is_not_public_is_left_out_with_what_is_inside():
    building = _building({"amenity": "toilets", "access": "customers"})
    node = mod.Element("n5", {"amenity": "toilets", "access": "yes"}, -77.01, 38.93)
    assert mod.merge_restrooms([node], [building]) == []


def test_a_private_node_inside_a_public_building_is_left_out_alone():
    building = _building({"amenity": "toilets", "name": "Comfort station"})
    staff = mod.Element("n5", {"amenity": "toilets", "access": "private"}, -77.01, 38.93)
    merged = mod.merge_restrooms([staff], [building])
    assert [e.osm for e in merged] == ["w10"]
    assert merged[0].tags.get("access") is None
    # A bare building=toilets whose only node is private shows nothing.
    bare = _building({"building": "toilets"})
    assert mod.merge_restrooms([staff], [bare]) == []


def test_a_node_in_the_box_but_outside_a_concave_building_is_not_merged():
    # An L: the square with its north-east quarter cut away.
    ell = (
        (-77.02, 38.92),
        (-77.0, 38.92),
        (-77.0, 38.93),
        (-77.01, 38.93),
        (-77.01, 38.94),
        (-77.02, 38.94),
    )
    building = mod.Element("w10", {"amenity": "toilets"}, -77.013, 38.928, ell)
    notch = mod.Element("n5", {"amenity": "toilets"}, -77.005, 38.935)
    assert [e.osm for e in mod.merge_restrooms([notch], [building])] == ["w10", "n5"]
    inner = mod.Element("n6", {"amenity": "toilets"}, -77.015, 38.925)
    assert [e.osm for e in mod.merge_restrooms([inner], [building])] == ["w10"]


def test_reads_an_extract_and_writes_the_file(tmp_path):
    pytest.importorskip("osmium")
    src = tmp_path / "tiny.osm"
    src.write_text(OSM)
    out = tmp_path / "out" / "water-restrooms.json"
    empty = tmp_path / "throne.json"
    empty.write_text('{"units": []}')
    assert mod.main(["--pbf", str(src), "--out", str(out), "--throne", str(empty)]) == 0
    text = out.read_text()
    doc = json.loads(text)
    assert doc["points"] == [
        {"id": "n1", "x": -77.0, "y": 38.9, "w": "p"},
        {"id": "n8", "x": -77.04, "y": 38.96, "w": "n"},
        # The building's mean corner, its first node counted once.
        # Node 9 inside it is merged: one restroom, with the node's details.
        {
            "id": "w10",
            "x": -77.01,
            "y": 38.93,
            "t": "f",
            "n": "Comfort station",
            "fee": "no",
            "h": "dawn-dusk",
        },
    ]
    assert text.count("\n") == 5  # one point per line


def test_bundled_file_is_well_formed(monkeypatch):
    # The committed file is built for every served area (the 2026-12-11 Virginia build).
    monkeypatch.setenv(
        "RM_COVERAGE_AREAS",
        "dc-baltimore,virginia,western-md-pittsburgh,southwest-florida,"
        "virginia-rest,west-virginia,maryland-delaware,pennsylvania-south-jersey,"
        "northern-pennsylvania,new-york-city,new-england,upstate-new-york",
    )
    doc = json.loads(mod.OUT.read_text())
    assert doc["source"] == "OpenStreetMap contributors, ODbL 1.0"
    west, south, east, north = mod.COVERAGE_BBOX
    ids = [p["id"] for p in doc["points"]]
    assert len(ids) == len(set(ids))
    for p in doc["points"]:
        assert p.get("w") in (None, "p", "n") and p.get("t") in (None, "f", "b", "u")
        # Water, a restroom, a bike repair stand (its kit letters) or a bike shop.
        assert "w" in p or "t" in p or "rs" in p or p.get("bs") == 1
        assert set(p.get("rs", "")) <= set("ptc")
        if p.get("bs"):
            assert p["n"].strip() and "w" not in p and "t" not in p
        assert mod.in_coverage(p["x"], p["y"])
        assert p.get("op") in (None, "Throne")
        if p["id"].startswith("throne-"):
            assert p["op"] == "Throne" and p["t"] == "f"


# --- Where the public cannot walk in (owner request, 2026-10-11) ------------


@pytest.mark.parametrize(
    "tags, kind",
    [
        ({"aeroway": "aerodrome"}, "airport"),
        ({"aeroway": "terminal", "building": "yes"}, "airport"),
        ({"aeroway": "apron"}, None),
        ({"aeroway": "heliport"}, None),
        ({"landuse": "military"}, "military"),
        ({"military": "base"}, "military"),
        ({"military": "airfield"}, "military"),
        ({"military": "barracks"}, "military"),
        # A danger area is often open water or public land by a range.
        ({"military": "danger_area"}, None),
        ({"military": "no"}, None),
        # An old fort or battery that is a park now.
        ({"military": "bunker", "historic": "fort"}, None),
        ({"landuse": "military", "historic": "yes"}, "military"),
        ({"amenity": "prison"}, "prison"),
        ({"leisure": "park"}, None),
        ({"amenity": "toilets"}, None),
    ],
)
def test_secured_kind(tags, kind):
    assert mod.secured_kind(tags) == kind


def test_inside_a_secured_area_is_left_out_but_not_in_its_hole():
    square = ((-77.1, 38.8), (-77.0, 38.8), (-77.0, 38.9), (-77.1, 38.9))
    hole = ((-77.06, 38.84), (-77.04, 38.84), (-77.04, 38.86), (-77.06, 38.86))
    area = mod.SecuredArea("airport", square, (hole,))
    inside = mod.Element("n1", {"amenity": "toilets"}, -77.09, 38.81)
    in_hole = mod.Element("n2", {"amenity": "toilets"}, -77.05, 38.85)
    outside = mod.Element("n3", {"amenity": "toilets"}, -77.2, 38.85)
    kept, left_out = mod.leave_out_secured([inside, in_hole, outside], [area])
    assert [e.osm for e in kept] == ["n2", "n3"]
    assert left_out == {"airport": 1}
    # No secured areas: everything stays.
    assert mod.leave_out_secured([inside], []) == ([inside], {})


SECURED_OSM = """<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6" generator="test">
 <node id="1" version="1" lat="38.80" lon="-77.10"/>
 <node id="2" version="1" lat="38.80" lon="-77.00"/>
 <node id="3" version="1" lat="38.90" lon="-77.00"/>
 <node id="4" version="1" lat="38.90" lon="-77.10"/>
 <node id="5" version="1" lat="38.84" lon="-77.06"/>
 <node id="6" version="1" lat="38.84" lon="-77.04"/>
 <node id="7" version="1" lat="38.86" lon="-77.04"/>
 <node id="8" version="1" lat="38.86" lon="-77.06"/>
 <node id="11" version="1" lat="39.00" lon="-76.80"/>
 <node id="12" version="1" lat="39.00" lon="-76.70"/>
 <node id="13" version="1" lat="39.10" lon="-76.70"/>
 <node id="14" version="1" lat="39.10" lon="-76.80"/>
 <node id="21" version="1" lat="38.60" lon="-76.80"/>
 <node id="22" version="1" lat="38.60" lon="-76.70"/>
 <node id="23" version="1" lat="38.70" lon="-76.70"/>
 <node id="24" version="1" lat="38.70" lon="-76.80"/>
 <node id="31" version="1" lat="39.30" lon="-76.80"/>
 <node id="32" version="1" lat="39.30" lon="-76.70"/>
 <node id="33" version="1" lat="39.40" lon="-76.70"/>
 <node id="34" version="1" lat="39.40" lon="-76.80"/>
 <node id="101" version="1" lat="38.81" lon="-77.09">
  <tag k="amenity" v="toilets"/><tag k="access" v="yes"/>
 </node>
 <node id="102" version="1" lat="38.85" lon="-77.05">
  <tag k="amenity" v="toilets"/>
 </node>
 <node id="103" version="1" lat="39.05" lon="-76.75">
  <tag k="amenity" v="toilets"/>
 </node>
 <node id="104" version="1" lat="38.65" lon="-76.75">
  <tag k="amenity" v="drinking_water"/>
 </node>
 <node id="105" version="1" lat="39.35" lon="-76.75">
  <tag k="amenity" v="toilets"/>
 </node>
 <node id="106" version="1" lat="38.95" lon="-77.20">
  <tag k="amenity" v="toilets"/>
 </node>
 <way id="1001" version="1">
  <nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="4"/><nd ref="1"/>
 </way>
 <way id="1002" version="1">
  <nd ref="5"/><nd ref="6"/><nd ref="7"/><nd ref="8"/><nd ref="5"/>
 </way>
 <relation id="5001" version="1">
  <member type="way" ref="1001" role="outer"/>
  <member type="way" ref="1002" role="inner"/>
  <tag k="type" v="multipolygon"/><tag k="aeroway" v="aerodrome"/><tag k="name" v="Test Airport"/>
 </relation>
 <way id="2001" version="1">
  <nd ref="11"/><nd ref="12"/><nd ref="13"/><nd ref="14"/><nd ref="11"/>
  <tag k="landuse" v="military"/>
 </way>
 <way id="2002" version="1">
  <nd ref="21"/><nd ref="22"/><nd ref="23"/><nd ref="24"/><nd ref="21"/>
  <tag k="amenity" v="prison"/>
 </way>
 <way id="2003" version="1">
  <nd ref="31"/><nd ref="32"/><nd ref="33"/><nd ref="34"/><nd ref="31"/>
  <tag k="military" v="danger_area"/>
 </way>
</osm>
"""


def test_an_extract_leaves_out_airports_bases_and_prisons(tmp_path, capsys):
    pytest.importorskip("osmium")
    src = tmp_path / "secured.osm"
    src.write_text(SECURED_OSM)
    found, left_out = mod.read_extract(src)
    # 101 is in the airport relation (even marked access=yes: airside);
    # 102 is in the relation's hole; 103 on the base; 104 (water) in the prison;
    # 105 in a danger area, which stays; 106 is outside everything.
    assert sorted(a.osm for a in found) == ["n102", "n105", "n106"]
    assert left_out == {"airport": 1, "military": 1, "prison": 1}
    empty = tmp_path / "throne.json"
    empty.write_text('{"units": []}')
    out = tmp_path / "out.json"
    assert mod.main(["--pbf", str(src), "--out", str(out), "--throne", str(empty)]) == 0
    assert (
        "left out inside airports, military sites and prisons: 3 (airport 1, military 1, prison 1)"
        in capsys.readouterr().out
    )


# --- Not on private land (the owner, 2026-12-25) -----------------------------


@pytest.mark.parametrize(
    "tags, kind",
    [
        ({"leisure": "golf_course"}, "golf"),
        ({"leisure": "golf_course", "access": "customers"}, "golf"),
        ({"leisure": "golf_course", "access": "private"}, "private"),
        ({"leisure": "golf_course", "access": "yes"}, None),
        ({"leisure": "golf_course", "operator:type": "government"}, None),
        ({"leisure": "park", "access": "residents"}, "private"),
        ({"landuse": "residential", "residential": "gated"}, "gated"),
        ({"landuse": "residential"}, None),
        ({"leisure": "summer_camp"}, "camp"),
        ({"leisure": "nature_reserve", "owner": "Boy Scouts of America"}, "camp"),
        ({"tourism": "camp_site", "operator": "BCMSR"}, "camp"),
        # A name alone says nothing of who runs it.
        ({"leisure": "park", "name": "Scout Lake Park"}, None),
        ({"leisure": "park"}, None),
        # Paying visitors, and who may park (many trailheads): not private land.
        ({"tourism": "camp_site", "access": "customers"}, None),
        ({"amenity": "parking", "access": "private"}, None),
        # A closed loop of private road is not the ground inside it.
        ({"highway": "residential", "access": "private"}, None),
        ({"amenity": "toilets", "access": "private"}, None),
    ],
)
def test_private_kind(tags, kind):
    assert mod.private_kind(tags) == kind


@pytest.mark.parametrize(
    "tags, public",
    [
        ({"leisure": "park"}, True),
        ({"leisure": "park", "access": "private"}, False),
        ({"leisure": "nature_reserve", "operator:type": "public"}, True),
        ({"boundary": "protected_area", "operator:type": "government"}, True),
        # A reserve can hold private land: Rookery Bay's holds a club's course.
        ({"boundary": "protected_area", "leisure": "nature_reserve"}, False),
        ({"landuse": "residential"}, False),
    ],
)
def test_a_park_around_a_golf_course_makes_it_public(tags, public):
    assert mod.shows_public_golf(tags) is public


def _square(kind, west, south, size=0.1):
    e, n = west + size, south + size
    return mod.SecuredArea(kind, ((west, south), (e, south), (e, n), (west, n)))


def test_private_land_leaves_out_what_does_not_say_it_is_public():
    def at(osm, lon, **tags):
        return mod.Element(osm, tags, lon, 38.85)

    toilet = {"amenity": "toilets"}
    elements = [
        at("n1", -77.05, **toilet),
        at("n2", -77.05, amenity="drinking_water"),
        at("n3", -77.05, amenity="bicycle_repair_station"),
        at("n4", -77.05, **toilet, access="yes"),
        at("n5", -77.05, shop="bicycle", name="Club Bikes"),
        at("n6", -76.85, **toilet),  # a golf course in a park
        at("n7", -76.65, **toilet),  # a members' camp in a park
        at("n8", -76.45, **toilet),  # nothing around it
    ]
    private = [
        _square("golf", -77.1, 38.8),
        _square("golf", -76.9, 38.8),
        _square("private", -76.7, 38.8),
    ]
    parks = [_square("public park", -76.95, 38.75, 0.2), _square("park", -76.72, 38.75, 0.2)]
    kept, left_out = mod.leave_out_private(elements, private, parks)
    assert [e.osm for e in kept] == ["n4", "n5", "n6", "n8"]
    assert left_out == {"golf": 3, "private": 1}


def test_an_extract_reads_the_ground_around_a_golf_course_and_other_private_areas(tmp_path):
    pytest.importorskip("osmium")
    src = tmp_path / "grounds.osm"

    def read(base: str, prison: str, around: str = "") -> list[str]:
        text = SECURED_OSM.replace('<tag k="landuse" v="military"/>', base)
        text = text.replace('<tag k="amenity" v="prison"/>', prison)
        src.write_text(text.replace("</osm>", around + "</osm>"))
        return sorted(a.osm for a in mod.read_extract(src)[0])

    golf = '<tag k="leisure" v="golf_course"/>'
    park = (
        '<way id="3001" version="1"><nd ref="11"/><nd ref="12"/><nd ref="13"/><nd ref="14"/>'
        '<nd ref="11"/><tag k="leisure" v="park"/></way>'
    )
    members = '<tag k="access" v="private"/>'
    gated = '<tag k="landuse" v="residential"/><tag k="residential" v="gated"/>'
    scouts = '<tag k="tourism" v="camp_site"/><tag k="operator" v="Boy Scouts of America"/>'
    reserve = '<tag k="boundary" v="protected_area"/><tag k="owner" v="Girl Scouts"/>'
    # n103 is on the first ground, n104 on the second.
    assert read(golf, members) == ["n102", "n105", "n106"]
    assert read(golf, gated, park) == ["n102", "n103", "n105", "n106"]
    assert read(scouts, reserve) == ["n102", "n105", "n106"]


@pytest.mark.parametrize(
    "tags, kind",
    [
        ({"tourism": "theme_park"}, "ticket"),
        ({"tourism": "zoo", "fee": "yes"}, "ticket"),
        ({"garden:type": "botanical", "fee": "yes"}, "ticket"),
        # Mount Vernon: restrooms outside the gate, at the end of its trail.
        ({"tourism": "attraction", "fee": "yes", "boundary": "protected_area"}, None),
        ({"leisure": "park", "fee": "yes"}, None),
        ({"tourism": "museum"}, None),
        ({"leisure": "water_park"}, "ticket"),
        ({"leisure": "garden", "fee": "yes"}, "ticket"),
        ({"leisure": "nature_reserve", "tourism": "attraction", "fee": "yes"}, None),
        ({"highway": "rest_area"}, "motorway"),
        ({"highway": "services"}, "motorway"),
        ({"amenity": "hospital"}, "closed"),
        ({"tourism": "hotel"}, "closed"),
        ({"leisure": "stadium"}, "closed"),
        ({"amenity": "place_of_worship"}, "closed"),
        ({"landuse": "construction"}, "closed"),
        ({"leisure": "pitch", "access": "permit"}, "closed"),
        # Prince William Forest Park's campgrounds: the park around them keeps them.
        ({"tourism": "camp_site", "access": "permit"}, "guests"),
        ({"tourism": "camp_site", "access": "customers", "operator:type": "public"}, None),
        ({"tourism": "zoo", "operator:type": "government"}, None),
        ({"amenity": "college"}, "campus"),
        ({"amenity": "school"}, "closed"),
        ({"landuse": "industrial"}, "closed"),
        ({"leisure": "sports_centre", "access": "customers"}, "closed"),
        ({"tourism": "picnic_site", "access": "permit"}, None),
        ({"amenity": "parking", "access": "customers"}, None),
        ({"highway": "service", "access": "customers"}, None),
        ({"tourism": "camp_site"}, "guests"),
        ({"tourism": "camp_site", "fee": "no"}, None),
        ({"tourism": "camp_site", "operator": "U.S. Army Corps of Engineers"}, None),
        ({"leisure": "marina"}, "guests"),
        ({"amenity": "university"}, "campus"),
        ({"amenity": "library"}, None),
        ({"amenity": "restaurant"}, None),
    ],
)
def test_stop_kind(tags, kind):
    """The owner, 2026-12-25: "if it's not something that you'd be likely able to just stop and
    use on a ride, hide it"."""
    assert mod.stop_kind(tags) == kind


@pytest.mark.parametrize(
    "ground, tags, park, shown",
    [
        ("ticket", {}, False, False),
        # Anyone inside the gate, not anyone passing.
        ("ticket", {"access": "yes"}, False, False),
        ("motorway", {"access": "yes"}, False, False),
        # A reserve does not make a golf course public; only a "public park" does.
        ("golf", {}, True, False),
        ("campus", {"room": "12"}, False, False),
        ("closed", {}, True, False),
        ("closed", {"access": "yes"}, False, True),
        ("guests", {}, False, False),
        ("guests", {}, True, True),
        ("campus", {}, False, True),
        ("campus", {"level": "2"}, False, False),
        ("campus", {"indoor": "yes", "access": "yes"}, False, True),
    ],
)
def test_where_a_rider_could_not_just_stop(ground, tags, park, shown):
    e = mod.Element("n1", {"amenity": "toilets", **tags}, -77.05, 38.85)
    parks = [_square("park", -77.1, 38.8)] if park else []
    kept, left_out = mod.leave_out_private([e], [_square(ground, -77.1, 38.8)], parks)
    assert bool(kept) is shown
    assert left_out == ({} if shown else {ground: 1})


def test_a_repair_stand_at_a_school_stays():
    stand = mod.Element("n1", {"amenity": "bicycle_repair_station"}, -77.05, 38.85)
    assert mod.leave_out_private([stand], [_square("closed", -77.1, 38.8)], [])[0] == [stand]


def test_an_extract_reads_schools_and_campgrounds(tmp_path):
    pytest.importorskip("osmium")
    src = tmp_path / "stop.osm"
    park = (
        '<way id="3001" version="1"><nd ref="11"/><nd ref="12"/><nd ref="13"/><nd ref="14"/>'
        '<nd ref="11"/><tag k="boundary" v="national_park"/></way></osm>'
    )
    text = SECURED_OSM.replace('k="landuse" v="military"', 'k="tourism" v="camp_site"').replace(
        'k="amenity" v="prison"', 'k="amenity" v="school"'
    )
    src.write_text(text)
    assert mod.read_extract(src)[1] == {"airport": 1, "guests": 1, "closed": 1}
    src.write_text(text.replace("</osm>", park))
    assert mod.read_extract(src)[1] == {"airport": 1, "closed": 1}


def test_an_extract_leaves_out_a_golf_courses_restrooms(tmp_path, capsys):
    pytest.importorskip("osmium")
    src = tmp_path / "golf.osm"
    # The base is a golf course now, and the prison a park with nothing private in it.
    src.write_text(
        SECURED_OSM.replace('k="landuse" v="military"', 'k="leisure" v="golf_course"').replace(
            'k="amenity" v="prison"', 'k="leisure" v="park"'
        )
    )
    found, left_out = mod.read_extract(src)
    assert sorted(a.osm for a in found) == ["n102", "n104", "n105", "n106"]
    assert left_out == {"airport": 1, "golf": 1}
    empty = tmp_path / "throne.json"
    empty.write_text('{"units": []}')
    out = tmp_path / "out.json"
    assert mod.main(["--pbf", str(src), "--out", str(out), "--throne", str(empty)]) == 0
    assert "left out on private land: 1 (golf 1)" in capsys.readouterr().out


# --- Throne smart restrooms (owner request, 2026-10-11) ----------------------


def _unit(uid="throne-x", status="open", lon=-77.0, lat=38.9, **extra):
    u = {
        "id": uid,
        "name": "Throne, Test Plaza",
        "lat": lat,
        "lon": lon,
        "jurisdiction": "DC",
        "status": status,
        "sources": [{"url": "https://example.org/a", "read": "2026-10-11"}],
    }
    u.update(extra)
    return u


M_LAT = 1 / 111_320  # one metre north, in degrees


def test_a_unit_far_from_osm_restrooms_is_added_as_a_free_accessible_flush_restroom():
    points, added, matched = mod.merge_throne([], [_unit()])
    assert (added, matched) == (1, 0)
    (p,) = points
    assert (p.osm, p.toilet, p.fee, p.wheelchair, p.op, p.name) == (
        "throne-x",
        "f",
        "no",
        "yes",
        "Throne",
        "Throne, Test Plaza",
    )


def test_a_unit_within_50_ft_of_an_osm_restroom_is_that_restroom():
    osm = mod.Amenity("n7", -77.0, 38.9 + 14 * M_LAT, None, "u", name="Plaza toilet")
    points, added, matched = mod.merge_throne([osm], [_unit()])
    assert (added, matched) == (0, 1)
    assert points == [
        mod.Amenity(
            "n7",
            -77.0,
            38.9 + 14 * M_LAT,
            None,
            "u",
            name="Plaza toilet",
            op="Throne",
            throne_unit="throne-x",
        )
    ]
    # Just past 50 ft (15 m): a separate restroom, so both show.
    far = mod.Amenity("n7", -77.0, 38.9 + 16 * M_LAT, None, "u")
    points, added, matched = mod.merge_throne([far], [_unit()])
    assert (added, matched) == (1, 0) and [p.osm for p in points] == ["n7", "throne-x"]
    # Water alone is not a restroom to match.
    tap = mod.Amenity("n8", -77.0, 38.9, "p", None)
    assert mod.merge_throne([tap], [_unit()])[1] == 1


def test_an_osm_restroom_tagged_as_a_throne_matches_from_further():
    tagged = mod.classify(
        "n9", {"amenity": "toilets", "operator": "Throne Labs"}, -77.0, 38.9 + 120 * M_LAT
    )
    assert tagged.op == "Throne"
    points, added, matched = mod.merge_throne([tagged], [_unit()])
    assert (added, matched) == (0, 1) and points[0].osm == "n9"
    # Up to 1,000 ft (300 m): the list's positions are street addresses.
    assert mod.merge_throne([replace_lat(tagged, 38.9 + 290 * M_LAT)], [_unit()])[1:] == (0, 1)
    beyond = replace_lat(tagged, 38.9 + 310 * M_LAT)
    assert mod.merge_throne([beyond], [_unit()])[1:] == (1, 0)


def replace_lat(a, lat):
    import dataclasses

    return dataclasses.replace(a, lat=lat)


def test_only_open_units_are_added_and_a_rerun_is_the_same():
    units = [
        _unit("throne-a"),
        _unit("throne-b", "unverified", lon=-77.1),
        _unit("throne-c", "opens soon", lon=-77.2),
    ]
    once, added, _ = mod.merge_throne([], units)
    assert added == 1 and [p.osm for p in once] == ["throne-a"]
    twice, added, _ = mod.merge_throne(once, units)
    assert twice == once and added == 1


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "x-1"},
        {"status": "closed"},
        {"name": ""},
        {"jurisdiction": ""},
        {"lat": "38.9"},
        {"sources": []},
        {"sources": [{"url": "https://example.org"}]},
        {"sources": [{"read": "2026-10-11"}]},
    ],
)
def test_the_list_is_checked(tmp_path, bad):
    path = tmp_path / "throne.json"
    path.write_text(json.dumps({"units": [_unit(**bad)]}))
    with pytest.raises(ValueError):
        mod.load_throne(path)
    path.write_text(json.dumps({"units": [_unit(), _unit()]}))
    with pytest.raises(ValueError, match="unique"):
        mod.load_throne(path)


def test_the_bundled_list_is_valid_sourced_and_in_the_box():
    units = mod.load_throne(mod.THRONE_LIST)
    west, south, east, north = mod.COVERAGE_BBOX
    for u in units:
        assert west <= u["lon"] <= east and south <= u["lat"] <= north, u["id"]
        assert u.get("placement"), u["id"]
        for s in u["sources"]:
            assert s.get("by") or s["url"].startswith("https://"), u["id"]
            assert "google" not in s.get("url", "").lower(), u["id"]
    # DC, Maryland and Virginia all have units (the owner: "They are in Maryland and Virginia too").
    assert {u["jurisdiction"][:2] for u in units} == {"DC", "MD", "VA"}


def test_the_bundled_file_has_every_open_unit():
    doc = json.loads(mod.OUT.read_text())
    throne = [p for p in doc["points"] if p.get("op") == "Throne"]
    open_units = [u for u in mod.load_throne(mod.THRONE_LIST) if u["status"] == "open"]
    # The list is DC's, Maryland's and Virginia's; farther north a Throne comes only from OSM.
    north = [p for p in throne if p["y"] > 39.72]
    assert len(throne) - len(north) == len(open_units)
    assert all(p["id"][0] in "nw" and p["id"][1:].isdigit() and "tu" not in p for p in north)
    shut = {u["id"] for u in mod.load_throne(mod.THRONE_LIST) if u["status"] != "open"}
    assert not shut & {p["id"] for p in doc["points"]}


def test_throne_only_refreshes_the_units_and_keeps_the_osm_points(tmp_path):
    out = tmp_path / "w.json"
    mod.write_document(
        mod.document(
            [
                mod.Amenity("n1", -77.3, 38.6, "p", None),
                mod.Amenity("n2", -77.0, 38.9 + 5 * M_LAT, None, "f", op="Throne"),
                mod.Amenity("throne-old", -77.2, 38.7, None, "f", op="Throne"),
            ]
        ),
        out,
    )
    units = tmp_path / "throne.json"
    units.write_text(json.dumps({"units": [_unit("throne-near"), _unit("throne-new", lon=-76.5)]}))
    assert mod.main(["--throne-only", "--out", str(out), "--throne", str(units)]) == 0
    doc = json.loads(out.read_text())
    assert doc["points"] == [
        {"id": "n1", "x": -77.3, "y": 38.6, "w": "p"},
        {"id": "n2", "x": -77.0, "y": 38.9 + 5 * M_LAT, "t": "f", "op": "Throne"},
        {
            "id": "throne-new",
            "x": -76.5,
            "y": 38.9,
            "t": "f",
            "n": "Throne, Test Plaza",
            "fee": "no",
            "wc": "yes",
            "op": "Throne",
            "ap": 1,
        },
    ]
    with pytest.raises(SystemExit):
        mod.main(["--out", str(out)])
    with pytest.raises(SystemExit):
        mod.main(["--throne-only", "--pbf", "x.pbf", "--out", str(out)])


def test_an_osm_restroom_stands_for_one_unit_at_most():
    tagged = mod.Amenity("n9", -77.0, 38.9 + 50 * M_LAT, None, "u", op="Throne")
    units = [_unit("throne-a"), _unit("throne-b", lat=38.9 + 100 * M_LAT)]
    points, added, matched = mod.merge_throne([tagged], units)
    assert (added, matched) == (1, 1)
    assert sorted(p.osm for p in points) == ["n9", "throne-b"]


def test_an_added_unit_is_approximate_unless_the_list_says_exact():
    (p,) = mod.merge_throne([], [_unit()])[0]
    assert p.approx and mod.document([p])["points"][0]["ap"] == 1
    (p,) = mod.merge_throne([], [_unit(exact=True)])[0]
    assert not p.approx and "ap" not in mod.document([p])["points"][0]
    # A unit matched to an OSM restroom takes the OSM point's place, not approximate.
    osm = mod.Amenity("n7", -77.0, 38.9, None, "u")
    (hit,) = mod.merge_throne([osm], [_unit()])[0]
    assert not hit.approx and hit.throne_unit == "throne-x"


def test_throne_only_keeps_osm_throne_tags_and_every_field(tmp_path):
    out = tmp_path / "w.json"
    native = mod.Amenity(
        "n3", -76.9, 39.0, None, "f", name="Throne", fee="no", wheelchair="yes", op="Throne"
    )
    rich = mod.Amenity(
        "n4",
        -77.3,
        38.6,
        "p",
        "b",
        name="Pavilion",
        fee="yes",
        wheelchair="limited",
        hours="Mo-Su 06:00-22:00",
        seasonal="summer",
        bottle=True,
    )
    listed = mod.Amenity("n5", -77.0, 38.9, None, "u")
    units = tmp_path / "throne.json"
    units.write_text(json.dumps({"units": [_unit()]}))
    first, _, _ = mod.merge_throne([native, rich, listed], mod.load_throne(units))
    mod.write_document(mod.document(first), out)
    doc = json.loads(out.read_text())
    assert {p["id"]: p.get("tu") for p in doc["points"]} == {
        "n3": None,
        "n4": None,
        "n5": "throne-x",
    }
    # The unit leaves the list: the list's mark goes; the OSM-tagged Throne and
    # every other field stay.
    units.write_text(json.dumps({"units": []}))
    assert mod.main(["--throne-only", "--out", str(out), "--throne", str(units)]) == 0
    assert json.loads(out.read_text())["points"] == [
        {
            "id": "n3",
            "x": -76.9,
            "y": 39.0,
            "t": "f",
            "n": "Throne",
            "fee": "no",
            "wc": "yes",
            "op": "Throne",
        },
        {
            "id": "n4",
            "x": -77.3,
            "y": 38.6,
            "w": "p",
            "t": "b",
            "n": "Pavilion",
            "fee": "yes",
            "wc": "limited",
            "h": "Mo-Su 06:00-22:00",
            "s": "summer",
            "b": 1,
        },
        {"id": "n5", "x": -77.0, "y": 38.9, "t": "u"},
    ]


# --- Bike repair stands and bike shops (v0.7.0, owner 2026-10-14) -----------


def test_a_repair_stand_keeps_its_kit():
    a = mod.classify(
        "n1",
        {
            "amenity": "bicycle_repair_station",
            "service:bicycle:pump": "yes",
            "service:bicycle:tools": "yes",
            "service:bicycle:chain_tool": "no",
            "fee": "no",
            "opening_hours": "24/7",
        },
        *IN,
    )
    assert (a.repair, a.water, a.toilet, a.fee, a.hours) == ("pt", None, None, "no", "24/7")
    bare = mod.classify("n2", {"amenity": "bicycle_repair_station"}, *IN)
    assert bare.repair == ""


@pytest.mark.parametrize(
    "tags",
    [
        # Unclear or closed access is closed (the water rule); a stand for customers is not public.
        {"amenity": "bicycle_repair_station", "access": "private"},
        {"amenity": "bicycle_repair_station", "access": "customers"},
        {"amenity": "bicycle_repair_station", "disused": "yes"},
        {"disused:amenity": "bicycle_repair_station"},
    ],
)
def test_a_repair_stand_that_is_not_public_is_left_out(tags):
    assert mod.classify("n1", tags, *IN) is None


def test_a_bike_shop_needs_a_name_and_takes_customers():
    shop = mod.classify(
        "n1",
        {
            "shop": "bicycle",
            "name": "Spokes  Etc",
            "opening_hours": "Mo-Sa 10:00-19:00",
            "website": "https://spokes.example",
            "access": "customers",
        },
        *IN,
    )
    assert shop.shop and shop.name == "Spokes Etc" and shop.website == "https://spokes.example"
    assert shop.water is None and shop.toilet is None and shop.repair is None
    assert mod.classify("n2", {"shop": "bicycle"}, *IN) is None
    assert mod.classify("n3", {"shop": "bicycle", "name": "X", "access": "private"}, *IN) is None
    assert mod.classify("n4", {"shop": "bicycle", "name": "X", "disused": "yes"}, *IN) is None
    assert mod.classify("n5", {"shop": "bicycle", "brand": "Trek"}, *IN).name == "Trek"


def test_a_shop_mapped_twice_is_one():
    node = mod.Amenity("n5", -77.0, 38.9, None, None, name="Bike Lane", shop=True)
    way = mod.Amenity(
        "w6", -77.0002, 38.9001, None, None, name="bike lane", hours="Mo 10:00-18:00", shop=True
    )
    other = mod.Amenity("n7", -77.0, 38.95, None, None, name="Bike Lane", shop=True)
    out = {a.osm: a for a in mod.merge_shops([node, way, other])}
    assert set(out) == {"w6", "n7"} and out["w6"].hours == "Mo 10:00-18:00"


REPAIR_OSM = """<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6" generator="test">
 <node id="1" version="1" lat="38.90" lon="-77.00">
  <tag k="amenity" v="bicycle_repair_station"/><tag k="service:bicycle:pump" v="yes"/>
 </node>
 <node id="2" version="1" lat="38.91" lon="-77.00">
  <tag k="shop" v="bicycle"/><tag k="name" v="Corner Cycles"/>
  <tag k="opening_hours" v="Tu-Su 10:00-18:00"/><tag k="website" v="https://cc.example"/>
 </node>
 <node id="3" version="1" lat="38.92" lon="-77.00">
  <tag k="amenity" v="bicycle_repair_station"/><tag k="access" v="private"/>
 </node>
</osm>
"""


def test_an_extract_gives_stands_and_shops(tmp_path, capsys):
    pytest.importorskip("osmium")
    src = tmp_path / "tiny.osm"
    src.write_text(REPAIR_OSM)
    out = tmp_path / "water-restrooms.json"
    empty = tmp_path / "throne.json"
    empty.write_text('{"units": []}')
    assert mod.main(["--pbf", str(src), "--out", str(out), "--throne", str(empty)]) == 0
    assert json.loads(out.read_text())["points"] == [
        {"id": "n1", "x": -77.0, "y": 38.9, "rs": "p"},
        {
            "id": "n2",
            "x": -77.0,
            "y": 38.91,
            "n": "Corner Cycles",
            "h": "Tu-Su 10:00-18:00",
            "bs": 1,
            "web": "https://cc.example",
        },
    ]
    assert "bike repair stands 1; bike shops 1" in capsys.readouterr().out


def test_throne_only_keeps_stands_and_shops(tmp_path):
    out = tmp_path / "water-restrooms.json"
    doc = mod.document(
        [
            mod.Amenity("n1", -77.0, 38.9, None, None, repair="ptc", fee="no"),
            mod.Amenity(
                "n2", -77.0, 38.91, None, None, name="S", shop=True, website="https://s.example"
            ),
        ]
    )
    mod.write_document(doc, out)
    empty = tmp_path / "throne.json"
    empty.write_text('{"units": []}')
    assert mod.main(["--throne-only", "--out", str(out), "--throne", str(empty)]) == 0
    assert json.loads(out.read_text())["points"] == doc["points"]


def test_the_layers_keep_florida_only_with_its_area(monkeypatch) -> None:
    """Southwest Florida's box (the owner, 2026-11-23) is kept only when RM_COVERAGE_AREAS
    names it, and is the setting's."""
    from django.conf import settings

    assert mod.SOUTHWEST_FLORIDA_BBOX == tuple(settings.SOUTHWEST_FLORIDA_BBOX)
    monkeypatch.delenv("RM_COVERAGE_AREAS", raising=False)
    assert not mod.in_coverage(-81.7787, 26.3398)
    assert mod.in_coverage(-77.0365, 38.8977)
    monkeypatch.setenv("RM_COVERAGE_AREAS", "dc-baltimore,southwest-florida")
    assert mod.in_coverage(-81.7787, 26.3398)
    assert not mod.in_coverage(-81.6557, 30.3322)


def _a(osm, lon, lat, water=None, toilet=None, **kw):
    return mod.Amenity(osm=osm, lon=lon, lat=lat, water=water, toilet=toilet, **kw)


def test_a_fountain_beside_a_restroom_is_that_restroom():
    # The owner, 2026-11-27: a park restroom hidden on the map by the fountain mapped
    # a few feet away. About 7 m apart (Vienna Town Green): one place, with the drop.
    restroom = _a("n2389966910", -77.26423, 38.90311, toilet="u")
    fountain = _a("n6113568034", -77.26425, 38.90317, water="p", bottle=True)
    out, folded = mod.merge_fountains([restroom, fountain])
    assert folded == 1
    assert out == [_a("n2389966910", -77.26423, 38.90311, water="p", toilet="u", bottle=True)]


def test_fountain_folding_leaves_what_is_not_one_stop():
    restroom = _a("w1", -77.0, 39.0, toilet="f", name="Park restroom")
    far = _a("n2", -77.0, 39.0002, water="p")  # about 22 m: its own place
    untreated = _a("n3", -77.00005, 39.0, water="n")  # filter it first: not the restroom's water
    stand = _a("n4", -77.00005, 39.00005, water="p", repair="p")
    summer = _a("n6", -77.00002, 39.00002, water="p", seasonal="summer")
    daytime = _a("n7", -77.00002, 38.99998, water="p", hours="09:00-17:00")
    approx = _a("throne-x", -77.1, 39.1, toilet="f", approx=True)
    by_approx = _a("n5", -77.1, 39.10005, water="p")
    pts = [restroom, far, untreated, stand, summer, daytime, approx, by_approx]
    out, folded = mod.merge_fountains(pts)
    assert (out, folded) == (pts, 0)


def test_a_fountain_goes_to_the_nearest_restroom_only():
    a = _a("w1", -77.0, 39.0, toilet="f")
    b = _a("w2", -77.0001, 39.0, toilet="b")
    fountain = _a("n3", -77.00002, 39.0, water="p")
    out, folded = mod.merge_fountains([a, b, fountain])
    assert folded == 1
    assert out == [replace(a, water="p"), b]
