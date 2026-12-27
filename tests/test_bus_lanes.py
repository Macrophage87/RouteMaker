"""DDOT's bus lanes as facts for the road panel and the raters (`pipeline.bus_lanes`; the owner,
2026-12-21: DDOT records H St NW's shared bus-bike lane in its bus lanes data, and where an
agency's data and OSM disagree the rater gets both, labeled by source). A small synthetic
layer; nothing is fetched."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from core import segment_info as si
from pipeline import bus_lanes

# A toy H St NW running east-west, as `scripts/fetch_agency_layer.py` stores the layer's
# features (its own field names), and a record with no line.
LAYER = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {
                "FID": 1,
                "Corridor": "H St NW",
                "Extents": "Penn Ave NW to 13th St NW",
                "Hours": "7 am - 7 pm; Mon - Saturday",
            },
            "geometry": {"type": "LineString", "coordinates": [[-77.040, 38.9], [-77.030, 38.9]]},
        },
        {
            "type": "Feature",
            "properties": {"FID": 2, "Corridor": "16th St NW", "Extents": "K St to M St NW"},
            "geometry": {
                "type": "MultiLineString",
                "coordinates": [
                    [[-77.0365, 38.9027], [-77.0365, 38.9056]],
                    [[-77.0365, 38.9096], [-77.0365, 38.9120]],
                ],
            },
        },
        {"type": "Feature", "properties": {"FID": 3, "Corridor": "I St NW"}, "geometry": None},
    ],
}


def way(osm_id: int, name: str, coordinates, **tags):
    return SimpleNamespace(
        osm_id=osm_id,
        tags={"highway": "secondary", "name": name, **tags},
        coordinates=coordinates,
    )


def features():
    return [bus_lanes.feature(row) for row in bus_lanes.rows_from_layer(LAYER)]


def test_the_layer_installs_one_row_a_line_with_ddots_own_words():
    rows = bus_lanes.rows_from_layer(LAYER)
    assert [row["id"] for row in rows] == ["bus-lane-1", "bus-lane-2-0", "bus-lane-2-1"]
    assert rows[0] == {
        "id": "bus-lane-1",
        "corridor": "H St NW",
        "extents": "Penn Ave NW to 13th St NW",
        "hours": "7 am - 7 pm; Mon - Saturday",
        "coordinates": [[-77.040, 38.9], [-77.030, 38.9]],
    }
    # A record without hours keeps none rather than a guess.
    assert rows[1]["hours"] is None


def test_an_incomplete_record_is_refused():
    with pytest.raises(bus_lanes.BusLanesInvalid):
        bus_lanes.feature({"id": "x", "coordinates": [[0, 0], [1, 1]]})


def test_load_reads_the_installed_file_and_warns_when_absent(tmp_path, caplog):
    assert bus_lanes.load(tmp_path / bus_lanes.FILE_NAME) == ()
    assert "--ddot-bus-lanes" in caplog.text
    path = tmp_path / bus_lanes.FILE_NAME
    path.write_text(json.dumps(bus_lanes.rows_from_layer(LAYER)))
    loaded = bus_lanes.load(path)
    assert [f.facts.name for f in loaded] == ["H St NW", "16th St NW", "16th St NW"]
    assert loaded[0].hours == "7 am - 7 pm; Mon - Saturday"


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        ({"cycleway:both": "share_busway"}, bus_lanes.OSM_SHARED),
        ({"cycleway:right": "share_busway", "busway:right": "lane"}, bus_lanes.OSM_SHARED),
        ({"busway:left": "lane"}, bus_lanes.OSM_BUS),
        ({"lanes:bus": "1"}, bus_lanes.OSM_BUS),
        ({"bus:lanes:forward": "|designated"}, bus_lanes.OSM_BUS),
        ({"cycleway:both": "lane"}, bus_lanes.OSM_NONE),
        ({}, bus_lanes.OSM_NONE),
    ],
)
def test_what_osm_maps(tags, expected):
    assert bus_lanes.osm_bus_lane(tags) == expected


def test_a_street_along_the_record_takes_it_and_a_cross_street_does_not():
    ways = [
        # H St NW along the record; OSM maps no bus lane.
        way(10, "H Street Northwest", [(-77.039, 38.9), (-77.035, 38.9)]),
        # H St NW along the record; OSM maps the shared bus-bike lane.
        way(
            11,
            "H Street Northwest",
            [(-77.035, 38.9), (-77.031, 38.9)],
            **{"cycleway:both": "share_busway"},
        ),
        # A cross street through it, and a parallel street of another name on the same line.
        way(12, "14th Street Northwest", [(-77.032, 38.899), (-77.032, 38.901)]),
        way(13, "G Street Northwest", [(-77.039, 38.9), (-77.035, 38.9)]),
        # A sidewalk named for the street.
        way(14, "H Street Northwest", [(-77.039, 38.9), (-77.035, 38.9)], highway="footway"),
        # Far away.
        way(15, "H Street Northwest", [(-76.9, 38.8), (-76.89, 38.8)]),
    ]
    found = bus_lanes.match(ways, features())
    assert set(found) == {10, 11}
    assert found[10] == {
        "lanes": [
            {
                "corridor": "H St NW",
                "extents": "Penn Ave NW to 13th St NW",
                "hours": "7 am - 7 pm; Mon - Saturday",
                "direction": None,
            }
        ],
        "bikes": "yes",
        "osm": "none",
    }
    assert found[11]["osm"] == "shared"
    assert bus_lanes.match(ways, []) == {}


RECORD = {
    "lanes": [
        {
            "corridor": "H St NW",
            "extents": "Penn Ave NW to 13th St NW",
            "hours": "7 am - 7 pm; Mon - Saturday",
            "direction": None,
        }
    ],
    "bikes": "yes",
    "osm": "none",
}


def road(**columns) -> dict:
    return {
        "osm_way_id": 1,
        "stress_tier": 3,
        "stress_rule": "painted lane, 25 mph",
        "stress_assumed": json.dumps([]),
        "volume_source": None,
        "volume_aadt": None,
        "volume_year": None,
        "is_trail_class": False,
        "facility": "none",
        "attr_sources": json.dumps({"bike": "dc-roadway-block", "bike_none": "dc-roadway-block"}),
        "bike_space": None,
        **columns,
    }


def test_the_panel_and_the_raters_get_both_records_where_they_disagree():
    row = road(ddot_bus_lane=json.dumps(RECORD))
    rows = si.bus_lane_rows(row)
    assert rows == [
        {
            "label": "Bus lane",
            "value": "Bikes allowed, 7 am–7 pm, Mon–Saturday, Penn Ave NW to 13th St NW",
            "source": "DDOT bus lanes",
        },
        {"label": "Bus lane", "value": "None mapped", "source": "OpenStreetMap"},
    ]
    # The Riding section (the raters' facts, `stress_review._facts_of`) carries both, beside
    # DDOT's bike lane record.
    riding = si.riding_rows(row)
    assert rows[0] in riding and rows[1] in riding
    # The panel's facts: labeled by source, and never an input to the level.
    facts = {f["id"]: f for f in si.road_facts(row)}
    assert facts["bus_lane"]["source"] == "DDOT bus lanes"
    assert facts["bus_lane_osm"]["source"] == "OpenStreetMap"
    assert facts["bus_lane"]["input"] is False and facts["bus_lane_osm"]["input"] is False
    assert bus_lanes.RULE_URL in facts["bus_lane"]["detail"]
    assert facts["facility"]["value"] == "None"


def test_the_rater_reads_the_source_beside_each_line():
    from core import rerate_agent

    lines = [rerate_agent.fact_words(r) for r in si.bus_lane_rows(road(ddot_bus_lane=RECORD))]
    assert lines == [
        "Bus lane: Bikes allowed, 7 am–7 pm, Mon–Saturday, Penn Ave NW to 13th St NW "
        "(DDOT bus lanes)",
        "Bus lane: None mapped (OpenStreetMap)",
    ]


def test_where_osm_agrees_only_ddots_line_is_shown():
    agreed = road(ddot_bus_lane={**RECORD, "osm": "shared"})
    assert [r["source"] for r in si.bus_lane_rows(agreed)] == ["DDOT bus lanes"]
    bus_only = road(ddot_bus_lane={**RECORD, "osm": "bus"})
    assert si.bus_lane_rows(bus_only)[1]["value"] == "Not marked as shared with bikes"


def test_no_record_and_an_older_table_show_nothing():
    assert si.bus_lane_rows(road()) == []
    assert si.bus_lane_rows(road(ddot_bus_lane=None)) == []
    assert "bus_lane" not in {f["id"] for f in si.road_facts(road())}


def test_the_record_does_not_move_the_evidence_score():
    plain = si.evidence_of(si.road_facts(road()))
    with_lane = si.evidence_of(si.road_facts(road(ddot_bus_lane=RECORD)))
    assert plain == with_lane


# -- Direction: M St SE's lane is "Westbound only: 7 am - 9:30 am; 4 pm - 6:30 pm" ------------

M_ST = {
    "id": "bus-lane-12",
    "corridor": "M Street SE",
    "extents": "Half St to 10th St SE",
    "hours": "Westbound only: 7 am - 9:30 am; 4 pm - 6:30 pm",
    # Digitized west to east, as a record may be: the direction is in the words, not the line.
    "coordinates": [[-77.010, 38.877], [-76.995, 38.877]],
}
WESTBOUND = {
    "corridor": "M Street SE",
    "extents": "Half St to 10th St SE",
    "hours": "7 am - 9:30 am; 4 pm - 6:30 pm",
    "direction": "westbound",
}
EAST = [(-77.008, 38.877), (-77.002, 38.877)]


def m_street(osm_id, coordinates, **tags):
    return way(osm_id, "M Street Southeast", coordinates, **tags)


def test_a_westbound_only_lane_is_not_given_to_an_eastbound_one_way_piece():
    shared = {"cycleway:right": "share_busway", "busway:right": "lane"}
    found = bus_lanes.match(
        [
            m_street(20, EAST, oneway="yes", **shared),
            # The same piece mapped against its line: still eastbound.
            m_street(21, EAST[::-1], oneway="-1", **shared),
            # Eastbound, and OSM maps no bus lane either: nothing to show.
            m_street(22, EAST, oneway="yes"),
        ],
        [bus_lanes.feature(M_ST)],
    )
    assert set(found) == {20, 21}
    assert found[20] == {
        "lanes": [],
        "elsewhere": ["westbound"],
        "bikes": "yes",
        "osm": "shared",
    }
    # DDOT gives no lane here; OSM's line still shows, so the disagreement is visible.
    rows = si.bus_lane_rows(road(ddot_bus_lane=found[20]))
    assert rows == [
        {
            "label": "Bus lane",
            "value": "None this way; DDOT's lane on this street runs westbound only",
            "source": "DDOT bus lanes",
        },
        {"label": "Bus lane", "value": "Shared with bikes", "source": "OpenStreetMap"},
    ]


def test_a_westbound_only_lane_is_given_to_a_westbound_piece():
    westbound = [
        m_street(30, EAST[::-1], oneway="yes"),
        m_street(31, EAST, oneway="-1"),
    ]
    found = bus_lanes.match(westbound, [bus_lanes.feature(M_ST)])
    assert found[30] == {"lanes": [WESTBOUND], "bikes": "yes", "osm": "none"}
    assert found[31] == found[30]
    from core import rerate_agent

    lines = [rerate_agent.fact_words(r) for r in si.bus_lane_rows(road(ddot_bus_lane=found[30]))]
    assert lines[0] == (
        "Bus lane: Bikes allowed, westbound only, 7–9:30 am and 4–6:30 pm, "
        "Half St to 10th St SE (DDOT bus lanes)"
    )


def test_a_two_way_way_says_which_direction_the_lane_runs():
    found = bus_lanes.match([m_street(40, EAST)], [bus_lanes.feature(M_ST)])
    assert found[40]["lanes"] == [WESTBOUND]
    assert si.bus_lane_rows(road(ddot_bus_lane=found[40]))[0]["value"].startswith(
        "Bikes allowed, westbound only, "
    )


def test_each_direction_takes_its_own_hours_and_extents():
    sixteenth = {
        "id": "bus-lane-7",
        "corridor": "16th St NW",
        "extents": "Southbound: Arkansas Ave to U St NW; Northbound: P St to U St and Irving St "
        "to Arkansas Ave NW",
        "hours": "Southbound: 7 am - 9:30 am; Northbound: 3:30 pm - 7 pm; Mon - Fri",
        "coordinates": [[-77.0365, 38.915], [-77.0365, 38.935]],
    }
    north = [(-77.0365, 38.92), (-77.0365, 38.93)]
    found = bus_lanes.match(
        [
            way(50, "16th Street Northwest", north),
            way(51, "16th Street Northwest", north[::-1], oneway="yes"),
        ],
        [bus_lanes.feature(sixteenth)],
    )
    lanes = [(lane["direction"], lane["hours"], lane["extents"]) for lane in found[50]["lanes"]]
    assert lanes == [
        ("southbound", "7 am - 9:30 am; Mon - Fri", "Arkansas Ave to U St NW"),
        ("northbound", "3:30 pm - 7 pm; Mon - Fri", sixteenth["extents"].split(": ")[-1]),
    ]
    assert si.bus_lane_rows(road(ddot_bus_lane=found[50]))[0]["value"] == (
        "Bikes allowed; southbound, 7–9:30 am, Mon–Fri, Arkansas Ave to U St NW; northbound, "
        "3:30–7 pm, Mon–Fri, P St to U St and Irving St to Arkansas Ave NW"
    )
    assert [lane["direction"] for lane in found[51]["lanes"]] == ["southbound"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (None, []),
        ("7 am - 7 pm; Mon - Saturday", [(None, "7 am - 7 pm; Mon - Saturday")]),
        (
            "Westbound only: 7 am - 9:30 am; 4 pm - 6:30 pm",
            [("westbound", "7 am - 9:30 am; 4 pm - 6:30 pm")],
        ),
        (
            "Westbound: 7 am - 9:30 am; Eastbound: 4 pm - 6:30 pm",
            [("westbound", "7 am - 9:30 am"), ("eastbound", "4 pm - 6:30 pm")],
        ),
    ],
)
def test_ddots_free_text_by_direction(text, expected):
    assert bus_lanes.by_direction(text) == expected


@pytest.mark.parametrize(
    ("hours", "expected"),
    [
        ("7 am - 9:30 am; 4 pm - 6:30 pm", "7–9:30 am and 4–6:30 pm"),
        ("7 am - 7 pm; Mon - Saturday", "7 am–7 pm, Mon–Saturday"),
        ("24 hours/ 7 days", "24 hours/ 7 days"),
    ],
)
def test_the_hours_read_plainly(hours, expected):
    assert bus_lanes.pretty_hours(hours) == expected


def test_a_street_of_the_same_name_in_another_quadrant_does_not_take_the_lane():
    found = bus_lanes.match(
        [
            way(60, "M Street Northwest", EAST[::-1], oneway="yes"),
            way(61, "M Street", EAST[::-1], oneway="yes"),
        ],
        [bus_lanes.feature(M_ST)],
    )
    # No quadrant on the way's name: nothing contradicts it.
    assert set(found) == {61}
    assert bus_lanes.same_street("H Street Northwest", "H St NW")
    assert not bus_lanes.same_street("H Street Northeast", "H St NW")


def test_the_installer_writes_what_the_rebuild_loads(tmp_path, capsys):
    import importlib.util
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts" / "install_reference_data.py"
    spec = importlib.util.spec_from_file_location("install_reference_data_bus_lanes", script)
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    layer = tmp_path / "bus-lanes.geojson"
    layer.write_text(json.dumps(LAYER))
    installer.main(["--data-root", str(tmp_path), "--ddot-bus-lanes", str(layer)])
    assert "3 bus lane records" in capsys.readouterr().out
    loaded = bus_lanes.load(tmp_path / "reference" / bus_lanes.FILE_NAME)
    assert [f.feature_id for f in loaded] == ["bus-lane-1", "bus-lane-2-0", "bus-lane-2-1"]
