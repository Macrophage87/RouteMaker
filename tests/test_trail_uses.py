"""Trails a land manager lists for biking open where OSM is silent (`routemaker.trail_uses`,
`pipeline.trail_uses`; the owner, 2026-11-25: "Most of the trails that are advertised for
biking are closed for biking")."""

from __future__ import annotations

import json

from pipeline import trail_uses as matcher
from pipeline.extract import Way
from routemaker import trail_uses, trailaccess

# A straight tram road in a preserve, ~1 km east-west; the state's line 5 m north of it.
LINE = [(-81.640 + i * 0.001, 26.300) for i in range(11)]
STATE_LINE = [(x, y + 0.000045) for x, y in LINE]


def _record(kind: str, object_id: int = 7) -> dict:
    return {
        "attributes": {
            "OBJECTID": object_id,
            "SEGMENT_NAME": "Main Tram - West",
            "TYPE": kind,
            "MANAGING_SITE": "Corkscrew Regional Ecosystem Watershed",
        },
        "geometry": {"paths": [[list(p) for p in STATE_LINE]]},
    }


def _way(osm_id: int, tags: dict) -> Way:
    way = Way(osm_id=osm_id, tags=dict(tags), node_ids=list(range(len(LINE))))
    way.coordinates = list(LINE)
    way.located = list(range(len(LINE)))
    return way


def test_only_the_trails_listed_for_biking_are_kept() -> None:
    records = [_record("Hiking/Biking"), _record("Hiking", 8), _record("Paddling", 9)]
    document = {"features": records}
    rows, dropped = trail_uses.fl_ogt_rows(document)
    assert [(r["id"], r["uses"], r["name"]) for r in rows] == [
        ("fl-ogt-7-0", "Hiking/Biking", "Main Tram - West")
    ]
    assert dropped == 2
    geojson = {
        "features": [
            {
                "properties": {"OBJECTID": 3, "TYPE": "Multi-Use", "TRAIL_NAME": "Paved Loop"},
                "geometry": {"type": "LineString", "coordinates": [list(p) for p in STATE_LINE]},
            }
        ]
    }
    assert trail_uses.fl_ogt_rows(geojson)[0][0]["name"] == "Paved Loop"


def test_every_type_that_lists_biking_counts() -> None:
    for kind in (
        "Biking",
        "Hiking/Biking",
        "Hiking/Biking/Equestrian",
        "Biking/Equestrian",
        "Multi-Use",
    ):
        assert trail_uses.is_biking_type(kind), kind
    for kind in (
        "Hiking",
        "Equestrian",
        "Paddling",
        "Off-Highway Vehicle",
        "Hiking/Equestrian",
        "",
    ):
        assert not trail_uses.is_biking_type(kind), kind


def test_a_listing_opens_only_a_silent_public_trail() -> None:
    assert trail_uses.opens({"highway": "path", "foot": "yes", "surface": "grass"})
    assert trail_uses.opens({"highway": "track"})
    assert not trail_uses.opens({"highway": "path", "bicycle": "no"})  # OSM's own tag wins
    assert not trail_uses.opens({"highway": "path", "access": "private"})
    assert not trail_uses.opens({"highway": "residential"})


def test_the_trail_along_a_listed_line_is_opened_and_its_neighbours_are_not(tmp_path) -> None:
    rows, _ = trail_uses.fl_ogt_rows({"features": [_record("Hiking/Biking")]})
    path = tmp_path / matcher.FILE_NAME
    path.write_text(json.dumps(rows))
    features = matcher.load(path)
    tram = _way(1, {"highway": "path", "foot": "yes", "surface": "grass"})
    closed = _way(2, {"highway": "path", "bicycle": "no"})
    far = _way(3, {"highway": "path"})
    far.coordinates = [(x, y + 0.01) for x, y in LINE]  # a kilometre north
    opened = matcher.open_listed([tram, closed, far], features)
    assert opened == {1: trail_uses.FL_OGT_SOURCE}
    assert tram.tags["bicycle"] == "yes"
    assert closed.tags["bicycle"] == "no" and "bicycle" not in far.tags


def test_without_the_file_no_trail_is_opened(tmp_path) -> None:
    assert matcher.load(tmp_path / matcher.FILE_NAME) == ()
    assert matcher.open_listed([_way(1, {"highway": "path"})], ()) == {}


def test_the_layer_surfaces_map_to_osm_words() -> None:
    assert trail_uses.fl_ogt_surface("Paved (Hard Surface)") == "paved"
    assert trail_uses.fl_ogt_surface("Asphalt") == "asphalt"
    assert trail_uses.fl_ogt_surface("Concrete") == "concrete"
    assert trail_uses.fl_ogt_surface("Boardwalk") == "wood"
    assert trail_uses.fl_ogt_surface("Metal") == "metal"
    # Soft surfaces set nothing yet: the access rules would make a bike-open trail
    # mountain-bike-only on them, which the owner has not decided.
    soft = ("Unpaved (Soft Surface)", "Earth/Native", "Gravel", "Sand")
    for unclear in (*soft, "Unknown", "Other", "Water", "Plastic", "Masonry", " ", None):
        assert trail_uses.fl_ogt_surface(unclear) is None, unclear
    record = _record("Hiking/Biking")
    record["attributes"]["SURFACE"] = "Boardwalk"
    unknown = _record("Biking", 8)
    unknown["attributes"]["SURFACE"] = "Unknown"
    rows, _ = trail_uses.fl_ogt_rows({"features": [record, unknown]})
    assert rows[0]["surface"] == "wood"
    assert "surface" not in rows[1]


def _surfaced(tmp_path, surface: str, ways: list) -> None:
    record = _record("Hiking/Biking")
    record["attributes"]["SURFACE"] = surface
    _install(tmp_path, [record], ways)


def _install(tmp_path, records: list, ways: list) -> None:
    rows, _ = trail_uses.fl_ogt_rows({"features": records})
    path = tmp_path / matcher.FILE_NAME
    path.write_text(json.dumps(rows))
    matcher.open_listed(ways, matcher.load(path))


def test_a_trail_osm_gives_no_surface_takes_the_records(tmp_path) -> None:
    # Lakes Regional Park's paths: footways already open to bicycles, with no surface.
    park = _way(1, {"highway": "footway", "bicycle": "yes"})
    silent = _way(2, {"highway": "path"})
    _surfaced(tmp_path, "Paved (Hard Surface)", [park, silent])
    assert park.tags == {"highway": "footway", "bicycle": "yes", "surface": "paved"}
    assert silent.tags == {"highway": "path", "bicycle": "yes", "surface": "paved"}


def test_a_paved_record_takes_a_park_path_off_the_mountain_bike_guess(tmp_path) -> None:
    # The land manager says it is paved, so the unsurfaced-wild-trail guess no longer holds.
    path = _way(1, {"highway": "path", "bicycle": "yes"})
    assert trailaccess.verdict(dict(path.tags), in_park=True) == trailaccess.MTB
    _surfaced(tmp_path, "Paved (Hard Surface)", [path])
    assert path.tags["surface"] == "paved"
    assert trailaccess.verdict(path.tags, in_park=True) is None


def test_a_soft_surface_record_sets_nothing(tmp_path) -> None:
    path = _way(1, {"highway": "path", "bicycle": "yes"})
    _surfaced(tmp_path, "Unpaved (Soft Surface)", [path])
    assert path.tags == {"highway": "path", "bicycle": "yes"}


def test_a_record_covering_under_half_the_way_gives_no_surface(tmp_path) -> None:
    # Three records along the one way, the paved one a third of it: the way is opened
    # (all three together cover it) but takes no surface.
    records = []
    for number, (start, stop, surface) in enumerate(
        ((0, 4, "Paved (Hard Surface)"), (4, 8, "Unknown"), (8, 11, "Unknown"))
    ):
        record = _record("Hiking/Biking", 20 + number)
        record["attributes"]["SURFACE"] = surface
        record["geometry"]["paths"] = [[list(p) for p in STATE_LINE[start:stop]]]
        records.append(record)
    silent = _way(1, {"highway": "path"})
    _install(tmp_path, records, [silent])
    assert silent.tags == {"highway": "path", "bicycle": "yes"}


def test_a_sidewalk_or_crossing_takes_no_surface(tmp_path) -> None:
    sidewalk = _way(1, {"highway": "footway", "footway": "sidewalk", "bicycle": "yes"})
    crossing = _way(2, {"highway": "footway", "footway": "crossing", "bicycle": "yes"})
    _surfaced(tmp_path, "Paved (Hard Surface)", [sidewalk, crossing])
    assert "surface" not in sidewalk.tags
    assert "surface" not in crossing.tags


def test_osm_s_own_surface_wins(tmp_path) -> None:
    tagged = _way(1, {"highway": "footway", "bicycle": "yes", "surface": "concrete"})
    _surfaced(tmp_path, "Asphalt", [tagged])
    assert tagged.tags["surface"] == "concrete"


def test_an_unknown_surface_sets_nothing(tmp_path) -> None:
    park = _way(1, {"highway": "footway", "bicycle": "yes"})
    _surfaced(tmp_path, "Unknown", [park])
    assert "surface" not in park.tags


def test_an_old_file_without_surfaces_still_loads(tmp_path) -> None:
    rows, _ = trail_uses.fl_ogt_rows({"features": [_record("Hiking/Biking")]})
    assert "surface" not in rows[0]
    path = tmp_path / matcher.FILE_NAME
    path.write_text(json.dumps(rows))
    assert matcher.load(path)[0].surface is None
