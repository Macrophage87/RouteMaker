"""The places to see build step (scripts/build_places.py).

Run against a small made-up extract: which OSM places count, in which
category, what is kept of each, and the file the front end reads.
"""

from __future__ import annotations

import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "build_places.py"

spec = importlib.util.spec_from_file_location("build_places", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["build_places"] = mod
spec.loader.exec_module(mod)

IN = (-77.0, 38.9)


def _cat(tags: dict[str, str]) -> str | None:
    p = mod.classify("n1", {"name": "X", **tags}, *IN)
    return p.category if p else None


@pytest.mark.parametrize(
    "tags, category",
    [
        ({"tourism": "museum"}, "museum"),
        ({"tourism": "gallery"}, "museum"),
        ({"historic": "monument"}, "historic"),
        ({"historic": "memorial", "memorial": "statue"}, "historic"),
        ({"historic": "fort"}, "historic"),
        ({"historic": "battlefield"}, "historic"),
        ({"historic": "building", "tourism": "attraction"}, "historic"),
        ({"man_made": "lighthouse"}, "lighthouse"),
        ({"leisure": "garden"}, "garden"),
        ({"leisure": "garden", "garden:type": "botanical"}, "garden"),
        ({"leisure": "park", "garden:type": "arboretum"}, "garden"),
        ({"tourism": "viewpoint"}, "viewpoint"),
        ({"amenity": "marketplace"}, "market"),
        ({"shop": "farm"}, "market"),
        ({"tourism": "zoo"}, "zoo"),
        ({"tourism": "aquarium"}, "zoo"),
        ({"amenity": "nature_centre"}, "zoo"),
        ({"waterway": "waterfall"}, "nature"),
        ({"natural": "peak"}, "nature"),
        ({"highway": "path", "bridge": "covered"}, "bridge"),
        ({"man_made": "bridge", "historic": "yes"}, "bridge"),
        ({"craft": "brewery", "amenity": "pub"}, "drink"),
        ({"craft": "winery", "tasting": "yes"}, "drink"),
        ({"craft": "cider", "tourism": "attraction"}, "drink"),
        ({"shop": "wine", "craft": "winery"}, "drink"),
    ],
)
def test_each_category(tags, category):
    assert _cat(tags) == category


@pytest.mark.parametrize(
    "tags",
    [
        {"historic": "memorial", "memorial": "plaque"},
        {"historic": "memorial", "memorial": "bench"},
        {"historic": "memorial", "memorial": "ghost_bike"},  # its own file
        {  # on the map already, with DC's other stones
            "historic": "monument",
            "name": "Southwest No. 4 Boundary Marker of the Original District of Columbia",
        },
        {"historic": "building"},  # not an attraction
        {"leisure": "garden", "garden:type": "residential"},
        {"leisure": "garden", "garden:type": "community"},
        {"leisure": "garden", "access": "private"},
        {"tourism": "museum", "access": "no"},
        {"tourism": "museum", "disused": "yes"},
        {"man_made": "bridge"},  # nothing notable
        {"craft": "brewery"},  # production only: unclear public access is closed
        {"shop": "wine"},  # a wine shop, not a winery
        {"tourism": "hotel"},
    ],
)
def test_left_out(tags):
    assert _cat(tags) is None


def test_a_name_is_needed():
    assert mod.classify("n1", {"tourism": "viewpoint"}, *IN) is None
    assert mod.classify("n1", {"tourism": "viewpoint", "name": "  "}, *IN) is None


def test_outside_the_box_is_dropped():
    assert mod.classify("n1", {"tourism": "museum", "name": "Far"}, -80.0, 38.9) is None


def test_details_kept():
    p = mod.classify(
        "n1",
        {
            "tourism": "museum",
            "name": "  Rail   Museum ",
            "opening_hours": "We-Su 10:00-16:00",
            "contact:website": "https://rail.example",
        },
        *IN,
    )
    assert (p.name, p.hours, p.website) == (
        "Rail Museum",
        "We-Su 10:00-16:00",
        "https://rail.example",
    )


def test_a_covered_bridge_is_marked_and_named_as_the_bridge():
    """v0.8.0's Scenic layer draws the covered bridges by name (the owner, 2026-10-16: "How
    about including covered bridges")."""
    tags = {"highway": "tertiary", "bridge": "covered", "name": "Roddy Road"}
    p = mod.classify("w1", {**tags, "bridge:name": "Roddy Road Covered Bridge"}, *IN)
    assert (p.category, p.name, p.covered) == ("bridge", "Roddy Road Covered Bridge", True)
    assert mod.document([p])["points"][0]["cv"] == 1
    plain = mod.classify("w2", tags, *IN)
    assert (plain.name, plain.covered) == ("Roddy Road", True)
    notable = mod.classify("w3", {"man_made": "bridge", "historic": "yes", "name": "B"}, *IN)
    assert notable.covered is False and "cv" not in mod.document([notable])["points"][0]


@pytest.mark.parametrize(
    "mapped, person",
    [
        ("Alice Example", "Alice Example"),
        ('Ann "Annie" Example', 'Ann "Annie" Example'),
        ("Ghost Bike Memorial for Alice Example", "Alice Example"),
        ("Ghost bike in memory of Alice Example", "Alice Example"),
        ("Alice Example Ghost Bike", "Alice Example"),
        ("Alice Example's Ghost Bike Memorial", "Alice Example"),
        ("Alice Example (ghost bike)", "Alice Example"),
        ("Alice Example Memorial", "Alice Example"),
        ("Forrest White", "Forrest White"),
        ("Ghost Bike Memorial", None),
        ("Ghost Bike", None),
        ("White Bike", None),
        ("Dead cyclist Intersection", None),
        ("Memorial to an unknown cyclist", None),
        ("  ", None),
        (None, None),
    ],
)
def test_the_person_a_ghost_bike_names(mapped, person):
    assert mod.person_of(mapped) == person


@pytest.mark.parametrize(
    "tags, person",
    [
        ({"subject": 'Alice "Al" Example'}, 'Alice "Al" Example'),
        (
            {"description": "Ghost bike in memory of Alice Example, 33, hit on a day."},
            "Alice Example",
        ),
        ({"description": "Ghost bike in memory of Dr. Al Example, 53"}, "Dr. Al Example"),
        ({"name": "Ghost Bike", "description": "Ghost bike for Alice Example"}, "Alice Example"),
        ({"description": "Ghost bike memorial for an unidentified cyclist killed here."}, None),
        ({"description": "Alice Example rode here"}, None),
        ({"inscription": "A loved one was killed here."}, None),
    ],
)
def test_the_person_is_read_from_the_other_tags_when_no_name_is_mapped(tags, person):
    assert mod.person_on(tags) == person


def test_a_ghost_bike_keeps_its_place_and_the_persons_name_only():
    """The owner, 2026-12-26: "Don't drop the ghost bikes, but they should be something other than
    siteseeing", "Put the person's name if known"."""
    tags = {
        "historic": "memorial",
        "memorial": "ghost_bike",
        "name": "Alice Example",
        "description": "Ghost bike in memory of Someone Else, 40",
        "start_date": "2020-01-01",
        "website": "https://news.example/crash",
    }
    named = mod.ghost_bike("n2", tags, *IN)
    unnamed = mod.ghost_bike("n1", {"memorial": "ghost_bike"}, *IN)
    assert mod.ghost_bikes_document([named, unnamed])["points"] == [
        {"id": "n1", "x": -77.0, "y": 38.9},
        {"id": "n2", "x": -77.0, "y": 38.9, "n": "Alice Example"},
    ]
    assert mod.ghost_bike("n3", {**tags, "access": "private"}, *IN) is None
    assert mod.ghost_bike("n4", tags, -90.0, 38.9) is None
    assert mod.ghost_bike("n5", {"historic": "memorial", "memorial": "statue"}, *IN) is None


def test_a_peak_needs_wikis_and_a_waterfall_does_not():
    def nature(osm, **tags):
        return mod.classify(osm, {"name": "X", **tags}, *IN)

    places = [
        nature("n1", natural="peak"),
        nature("n2", natural="peak"),
        nature("n3", waterway="waterfall"),
        nature("n4", natural="peak", tourism="viewpoint"),
    ]
    kept, low = mod.with_wikis(places, lambda p: {"n1": mod.PEAK_WIKIS}.get(p.osm, 0))
    assert ([p.osm for p in kept], low) == (["n1", "n3", "n4"], 1)
    assert [p.get("s") for p in mod.document(kept)["points"]] == [mod.PEAK_WIKIS, None, None]


def test_the_wikidata_item_is_read_from_the_tag():
    def item(value):
        return mod.classify("n1", {"tourism": "museum", "name": "X", "wikidata": value}, *IN)

    assert item("Q12;Q34").wikidata == "Q12"
    assert item("http://example").wikidata is None


def _answer(counts):
    return {
        "results": {
            "bindings": [
                {
                    "i": {"value": f"http://www.wikidata.org/entity/{q}"},
                    "n": {"value": str(n)},
                }
                for q, n in counts.items()
            ]
        }
    }


def test_wikidata_is_asked_in_batches_and_an_incomplete_answer_stops_the_build(monkeypatch):
    monkeypatch.setattr(mod, "WIKIDATA_BATCH", 2)
    asked = []

    def ask(query):
        asked.append(query)
        return _answer({q: 7 for q in ("Q1", "Q2", "Q3") if f"wd:{q} " in query})

    assert mod.fetch_wikis(["Q3", "Q1", "Q2", "Q1"], ask) == {"Q1": 7, "Q2": 7, "Q3": 7}
    assert len(asked) == 2
    with pytest.raises(ValueError, match="nothing written"):
        mod.fetch_wikis(["Q1", "Q9"], ask)


def test_a_place_mapped_twice_is_one():
    node = mod.Place("n5", -77.0, 38.9, "museum", "Rail Museum")
    way = mod.Place("w6", -77.0002, 38.9001, "museum", "rail museum", hours="Sa 10:00-16:00")
    far = mod.Place("n7", -77.0, 38.95, "museum", "Rail Museum")
    out = {p.osm: p for p in mod.merge_duplicates([node, way, far])}
    assert set(out) == {"w6", "n7"}


OSM = """<?xml version='1.0' encoding='UTF-8'?>
<osm version="0.6" generator="test">
 <node id="1" version="1" lat="38.90" lon="-77.00">
  <tag k="man_made" v="lighthouse"/><tag k="name" v="Point Light"/>
 </node>
 <node id="2" version="1" lat="38.91" lon="-77.00">
  <tag k="tourism" v="viewpoint"/>
 </node>
 <node id="3" version="1" lat="38.92" lon="-77.02"/>
 <node id="4" version="1" lat="38.92" lon="-77.00"/>
 <node id="5" version="1" lat="38.94" lon="-77.00"/>
 <node id="6" version="1" lat="38.94" lon="-77.02"/>
 <node id="7" version="1" lat="38.95" lon="-77.05">
  <tag k="tourism" v="museum"/><tag k="name" v="Base Museum"/>
 </node>
 <node id="8" version="1" lat="38.90" lon="-77.03">
  <tag k="historic" v="memorial"/><tag k="memorial" v="ghost_bike"/>
  <tag k="name" v="Alice Example"/>
 </node>
 <node id="9" version="1" lat="38.91" lon="-77.03">
  <tag k="historic" v="memorial"/><tag k="memorial" v="ghost_bike"/>
 </node>
 <node id="15" version="1" lat="38.92" lon="-77.03">
  <tag k="natural" v="peak"/><tag k="name" v="Small Knob"/>
 </node>
 <node id="11" version="1" lat="38.94" lon="-77.06"/>
 <node id="12" version="1" lat="38.94" lon="-77.04"/>
 <node id="13" version="1" lat="38.96" lon="-77.04"/>
 <node id="14" version="1" lat="38.96" lon="-77.06"/>
 <way id="10" version="1">
  <nd ref="3"/><nd ref="4"/><nd ref="5"/><nd ref="6"/><nd ref="3"/>
  <tag k="leisure" v="garden"/><tag k="name" v="Rose Garden"/>
  <tag k="opening_hours" v="dawn-dusk"/>
 </way>
 <way id="20" version="1">
  <nd ref="11"/><nd ref="12"/><nd ref="13"/><nd ref="14"/><nd ref="11"/>
  <tag k="landuse" v="military"/>
 </way>
</osm>
"""


def test_reads_an_extract_and_writes_the_file(tmp_path, capsys, monkeypatch):
    pytest.importorskip("osmium")
    found = {"id": "ghost-a", "status": "standing", "osm": "n9", "name": "Bob Example"}
    monkeypatch.setattr(mod.ghost_bikes, "load", lambda: [found])
    said = {"d": "It has lit the point since 1850.", "s": "osm"}
    texts = {"n1": {"n": "Point Light", **said}, "w10": {"n": "Old Garden", **said}}
    monkeypatch.setattr(mod.place_descriptions, "load", lambda: texts)
    src = tmp_path / "tiny.osm"
    src.write_text(OSM)
    out = tmp_path / "places.json"
    assert mod.main(["--pbf", str(src), "--out", str(out)]) == 0
    text = out.read_text()
    doc = json.loads(text)
    assert doc["source"] == "OpenStreetMap contributors, ODbL 1.0"
    # n2 is unnamed; n7 is inside the base.
    assert doc["points"] == [
        {
            "id": "n1",
            "x": -77.0,
            "y": 38.9,
            "k": "lighthouse",
            "n": "Point Light",
            "d": "It has lit the point since 1850.",
        },
        {"id": "w10", "x": -77.01, "y": 38.93, "k": "garden", "n": "Rose Garden", "h": "dawn-dusk"},
    ]
    said = capsys.readouterr().out
    assert json.loads((tmp_path / "ghost-bikes.json").read_text())["points"] == [
        {"id": "n8", "x": -77.03, "y": 38.9, "n": "Alice Example"},
        {"id": "n9", "x": -77.03, "y": 38.91, "n": "Bob Example"},
    ]
    assert "2 ghost bikes, 2 with the person's name (2 in the extract)" in said
    assert "1 with a description; 1 in place-descriptions.json for no place of that name" in said
    assert "2 places (lighthouses 1, gardens and arboretums 1)" in said
    assert "left out inside airports, military sites and prisons: 1 (military 1)" in said


def test_the_counts_are_kept_until_wikidata_is_asked_again(tmp_path, monkeypatch):
    pytest.importorskip("osmium")
    src = tmp_path / "tiny.osm"
    src.write_text(OSM.replace('v="Point Light"/>', 'v="Point Light"/><tag k="wikidata" v="Q5"/>'))
    out = tmp_path / "places.json"
    out.write_text(json.dumps({"points": [{"id": "n1", "s": 4}, {"id": "n15", "s": 3}]}))

    def counts():
        return {p["id"]: p.get("s") for p in json.loads(out.read_text())["points"]}

    mod.main(["--pbf", str(src), "--out", str(out)])
    assert counts() == {"n1": 4, "n15": 3, "w10": None}
    monkeypatch.setattr(
        mod, "_ask_wikidata", lambda q: _answer({"Q5": 9}) if "sitelinks" in q else _rows()
    )
    mod.main(["--pbf", str(src), "--out", str(out), "--wikidata"])
    assert counts() == {"n1": 9, "w10": None}


def _rows(*rows):
    return {"results": {"bindings": [{k: {"value": v} for k, v in r.items()} for r in rows]}}


def test_a_title_stands_for_its_name_but_never_a_town():
    assert mod.name_key("The Freeman Store & Musée") == "freeman store and musee"
    assert "christ church" in mod.title_keys("Christ Church (Alexandria, Virginia)")
    assert "salem church" in mod.title_keys("Salem Church, Fredericksburg")
    assert mod.title_keys("Fort Hunt, Virginia") == set()


def _museum(osm, name, lon=-77.0, **more):
    return mod.Place(osm, lon, 38.9, "museum", name, **more)


def test_articles_come_from_the_item_then_the_tag_then_an_equal_name_nearby():
    places = [
        _museum("n1", "Tagged", wikidata="Q1"),
        _museum("n2", "By title", article="Real one"),
        _museum("n3", "Dead title", article="Gone"),
        _museum("n4", "Rail Museum"),
        _museum("n5", "Rail Museum", lon=-77.02),
        _museum("n6", "Statue"),
        _museum("n7", "Twin"),
        _museum("n8", "No article", wikidata="Q8"),
    ]

    def ask(query):
        if "wd:Q1 " in query:
            return _rows({"w": "http://www.wikidata.org/entity/Q1", "t": "First (museum)"})
        if '"Real one"@en' in query:
            return _rows({"t": "Real one"})
        assert "wikibase:box" in query and "Point(-77.510 " in query or "Point(-77.010 " in query
        return _rows(
            {"t": "Rail Museum", "at": "Point(-77.004 38.9)"},
            # 260 m off: near enough for the whole name, not for part of a title.
            {"t": "Statue (Fairbanks)", "at": "Point(-77.003 38.9)"},
            {"t": "Twin", "at": "Point(-77.0 38.9)"},
            {"t": "Twin (Ohio)", "at": "Point(-77.0 38.9)"},
            {"t": "No article", "at": "Point(-77.0 38.9)"},
        )

    assert mod.find_articles(places, ask) == {
        "n1": "First (museum)",
        "n2": "Real one",
        "n4": "Rail Museum",
    }


def test_a_place_has_its_town():
    towns = [
        mod.Town("Village", -77.001, 38.9),
        mod.Town("Big City", -77.05, 38.9, city=True),
        mod.Town("Hamlet", -78.0, 38.9),
    ]
    places = [
        _museum("n1", "Site", website="https://example.org", town="Tagged"),
        _museum("n2", "Article", town="Tagged"),
        _museum("n3", "Addressed", town="Tagged"),
        _museum("n4", "Near the city"),
        _museum("n5", "Far out", lon=-78.01),
        _museum("n6", "In DC", town="Washington"),
    ]
    points = mod.document(mod.with_links(places, {"n2": "Article"}, towns))["points"]
    assert [(p.get("w"), p.get("c")) for p in points] == [
        (None, "Tagged"),
        ("Article", "Tagged"),
        (None, "Tagged"),
        (None, "Big City"),
        (None, "Hamlet"),
        (None, "Washington DC"),
    ]


@pytest.mark.parametrize(
    ("tags", "kind"),
    [
        ({"waterway": "waterfall"}, None),
        ({"natural": "peak"}, "peak"),
        ({"tourism": "museum"}, None),
        ({"tourism": "gallery"}, "gallery"),
        ({"amenity": "marketplace", "shop": "farm"}, None),
        ({"shop": "farm"}, "farm"),
        ({"leisure": "garden", "garden:type": "botanical"}, "botanical"),
        ({"historic": "memorial"}, "memorial"),
        ({"historic": "monument", "memorial": "war_memorial"}, "war"),
        ({"historic": "memorial", "memorial": "statue"}, "statue"),
        ({"historic": "ruins"}, "ruins"),
        ({"historic": "castle"}, None),
        ({"tourism": "viewpoint"}, None),
    ],
)
def test_what_a_place_is(tags, kind):
    assert mod.classify("n1", {"name": "X", **tags}, *IN).kind == kind


def test_the_other_washingtons_name_their_state():
    places = [
        mod.Place("n1", -78.25, 38.76, "viewpoint", "Overlook", town="Washington"),
        mod.Place("n2", -80.24, 40.17, "museum", "Museum", town="Washington"),
    ]
    towns = [p.town for p in mod.with_links(places, {}, [])]
    assert towns == ["Washington, Virginia", "Washington, Pennsylvania"]


def test_a_merged_place_keeps_its_own_kind():
    museum = _museum("n1", "Same", hours="24/7")
    gallery = _museum("n2", "Same", kind="gallery")
    (kept,) = mod.merge_duplicates([museum, gallery])
    assert (kept.osm, kept.kind) == ("n1", None)


def test_a_url_tag_is_a_website_and_the_town_and_the_article_are_read():
    tags = {"tourism": "museum", "name": "X", "url": "https://example.org"}
    p = mod.classify("n1", {**tags, "addr:city": "Luray", "wikipedia": "en:A_b#c"}, *IN)
    assert (p.website, p.town, p.article) == ("https://example.org", "Luray", "A b")
    assert mod.classify("n1", {**tags, "wikipedia": "fr:Musée"}, *IN).article is None


def test_a_website_someone_else_took_over_is_left_out():
    tags = {"tourism": "museum", "name": "X", "website": "https://www.honfleurgallery.com/art"}
    assert mod.classify("n1", tags, *IN).website is None


def test_the_extracts_towns_are_read(tmp_path, capsys):
    pytest.importorskip("osmium")
    src = tmp_path / "tiny.osm"
    town = (
        '<node id="900" version="1" lat="38.9" lon="-77.2">'
        '<tag k="place" v="town"/><tag k="name" v="Vienna"/></node>'
    )
    src.write_text(OSM.replace(' <node id="1"', f' {town}\n <node id="1"', 1))
    out = tmp_path / "places.json"
    mod.main(["--pbf", str(src), "--out", str(out)])
    points = json.loads(out.read_text())["points"]
    assert points and all(p["c"] == "Vienna" for p in points)
    assert "with a web search only" in capsys.readouterr().out


# A U-shaped garden (a horseshoe round a pond): box -77.020..-77.000 x 38.900..38.910 with the
# notch -77.016..-77.004 x 38.902..38.910 cut out of its top.
U_RING = [(-77.020, 38.900), (-77.000, 38.900), (-77.000, 38.910), (-77.004, 38.910),
          (-77.004, 38.902), (-77.016, 38.902), (-77.016, 38.910), (-77.020, 38.910)]  # fmt: skip


def _in_notch(lon, lat):
    return -77.016 < lon < -77.004 and 38.902 < lat < 38.910


def _inside(lon, lat, ring):
    return mod._ring_distance(lon, lat, [ring]) > 0


def test_a_u_shaped_area_sits_inside_itself():
    """The 2026-11-08 hunt (G4): the vertex mean of this garden, (-77.01, 38.9055), is in the
    notch, outside the garden; "Places to see" sent the router to the pond."""
    mean = (sum(x for x, _ in U_RING) / len(U_RING), sum(y for _, y in U_RING) / len(U_RING))
    assert _in_notch(*mean)  # what the build did before
    lon, lat = mod.representative_point([[U_RING]])
    assert not _in_notch(lon, lat) and _inside(lon, lat, U_RING)


def test_a_relation_sits_in_its_largest_part_and_never_in_a_hole():
    small = [(-77.10, 38.80), (-77.099, 38.80), (-77.099, 38.801), (-77.10, 38.801)]
    big = [(-77.00, 38.90), (-76.98, 38.90), (-76.98, 38.92), (-77.00, 38.92)]
    hole = [(-76.995, 38.905), (-76.985, 38.905), (-76.985, 38.915), (-76.995, 38.915)]
    lon, lat = mod.representative_point([[small], [big, hole]])
    assert _inside(lon, lat, big) and not _inside(lon, lat, hole)


def test_a_square_area_still_sits_at_its_middle():
    square = [(-77.02, 38.92), (-77.00, 38.92), (-77.00, 38.94), (-77.02, 38.94)]
    lon, lat = mod.representative_point([[square]])
    assert (lon, lat) == pytest.approx((-77.01, 38.93), abs=2e-5)


def test_an_open_way_sits_halfway_along_it():
    assert mod.middle_of_line([(0.0, 0.0), (1.0, 0.0), (1.0, 3.0)]) == pytest.approx((1.0, 1.0))


def test_an_extracted_u_shaped_garden_is_inside_it(tmp_path):
    pytest.importorskip("osmium")
    nodes = "".join(
        f'<node id="{i + 1}" version="1" lat="{y}" lon="{x}"/>' for i, (x, y) in enumerate(U_RING)
    )
    refs = "".join(f'<nd ref="{i + 1}"/>' for i in range(len(U_RING))) + '<nd ref="1"/>'
    src = tmp_path / "u.osm"
    src.write_text(
        f'<?xml version="1.0"?><osm version="0.6">{nodes}<way id="10" version="1">{refs}'
        '<tag k="leisure" v="garden"/><tag k="name" v="U Garden"/></way></osm>'
    )
    out = tmp_path / "places.json"
    mod.main(["--pbf", str(src), "--out", str(out)])
    (p,) = json.loads(out.read_text())["points"]
    assert not _in_notch(p["x"], p["y"]) and _inside(p["x"], p["y"], U_RING)


def test_bundled_file_is_well_formed(monkeypatch):
    # The committed file is built for every served area (the 2026-12-11 Virginia build).
    monkeypatch.setenv(
        "RM_COVERAGE_AREAS",
        "dc-baltimore,virginia,western-md-pittsburgh,southwest-florida,"
        "virginia-rest,west-virginia,maryland-delaware,pennsylvania-south-jersey,"
        "northern-pennsylvania,new-york-city,new-england,upstate-new-york",
    )
    doc = json.loads(mod.OUT.read_text())
    assert doc["source"] == mod.SOURCE
    west, south, east, north = mod.COVERAGE_BBOX
    seen = set()
    for p in doc["points"]:
        assert p["id"][0] in "nwr" and p["id"][1:].isdigit() and p["id"] not in seen
        seen.add(p["id"])
        assert mod.water.in_coverage(p["x"], p["y"])
        assert p["k"] in mod.CATEGORIES and p["n"].strip()
        assert set(p) <= {"id", "x", "y", "k", "n", "t", "h", "web", "cv", "s", "w", "c", "d"}
        assert p["c"] and p.get("t", "fort") in mod.KINDS
        assert p.get("s", 1) >= 1
    # Known the world over; without the counts the map cannot tell what to show first.
    assert max(p.get("s", 0) for p in doc["points"] if p["n"] == "Washington Monument") > 20


def test_bundled_ghost_bikes_are_well_formed(monkeypatch):
    # OSM's own come with a new area's map, before that area is searched for more.
    areas = [*mod.ghost_bikes.searched(), "pennsylvania-south-jersey"]
    monkeypatch.setenv("RM_COVERAGE_AREAS", ",".join(dict.fromkeys(areas)))
    points = json.loads(mod.OUT.with_name(mod.GHOST_BIKES_NAME).read_text())["points"]
    assert points and len({p["id"] for p in points}) == len(points)
    sights = {p["id"] for p in json.loads(mod.OUT.read_text())["points"]}
    for p in points:
        assert set(p) <= {"id", "x", "y", "q", "g", "n", "a", "l"} and p["id"] not in sights
        assert mod.water.in_coverage(p["x"], p["y"])
        assert "n" not in p or mod.person_of(p["n"]) == p["n"]


def test_a_dropped_wikidata_connection_is_asked_again(monkeypatch):
    waits: list[int] = []
    tries = iter([TimeoutError("slow"), ConnectionResetError("dropped"), io.BytesIO(b'{"ok": 1}')])

    def answer(*_args, **_kwargs):
        got = next(tries)
        if isinstance(got, Exception):
            raise got
        return got

    monkeypatch.setattr(mod.urllib.request, "urlopen", answer)
    monkeypatch.setattr(mod.time, "sleep", waits.append)
    assert mod._ask_wikidata("q") == {"ok": 1}
    assert waits == [10, 30]
