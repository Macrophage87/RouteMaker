"""Inside a federally designated Wilderness every trail and track closes to bicycles: federal
law, 16 U.S.C. 1133(c) ("no other form of mechanical transport"), 36 CFR 261.18 in national
forests, 36 CFR 4.30 in parks, 50 CFR 35.5 in refuges. National forest wilderness trails mostly
carry no bicycle tag, and Ramseys Draft Trail says `bicycle=yes`, so they were open.
`restricted_areas.wilderness_closures` closes them, and leaves alone the roads and trails that
run along a boundary.
"""

from __future__ import annotations

import json

import pytest

from pipeline import restricted_areas as ra
from pipeline import trail_closures as tc
from pipeline.extract import Way

M = 1 / 111_320  # a metre of latitude, in degrees
SOUTH, NORTH, WEST, EAST = 38.30, 38.32, -79.32, -79.30
SQUARE = [(WEST, SOUTH), (EAST, SOUTH), (EAST, NORTH), (WEST, NORTH), (WEST, SOUTH)]
HOLE = [(-79.312, 38.308), (-79.308, 38.308), (-79.308, 38.312), (-79.312, 38.312)]


def feature(name="Test Wilderness", agency="FS", rings=None):
    return {
        "type": "Feature",
        "properties": {"id": "w1", "name": name, "agency": agency, "url": ""},
        "geometry": {"type": "Polygon", "coordinates": rings or [SQUARE, [*HOLE, HOLE[0]]]},
    }


@pytest.fixture
def areas(tmp_path):
    def read(*features):
        path = tmp_path / "wilderness.geojson"
        path.write_text(json.dumps({"type": "FeatureCollection", "features": list(features)}))
        return ra.wilderness_areas(path)

    return read


def along(lat, west=WEST, east=EAST):
    return [(west, lat), (east, lat)]


WITHIN = along(SOUTH + 0.004)
PATH = {"highway": "path"}


def judged(areas, tags, coords=WITHIN, **kwargs):
    found = ra.wilderness_closures([(1, tags, coords)], areas, **kwargs)
    return found[0] if found else None


# --- what is judged ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "tags",
    [
        PATH,
        {"highway": "path", "surface": "asphalt"},
        {"highway": "footway"},
        {"highway": "bridleway"},
        {"highway": "cycleway"},
        {"highway": "steps"},
        {"highway": "pedestrian"},
        {"highway": "track"},
        # The law beats the tag: Ramseys Draft Trail, way 401016367.
        {"highway": "path", "bicycle": "yes"},
        {"highway": "path", "bicycle": "designated"},
        {"highway": "service", "motor_vehicle": "no"},
    ],
)
def test_a_trail_or_track_inside_closes(areas, tags):
    way = judged(areas(feature()), tags)
    assert way.closed and way.installation == "Test Wilderness"
    assert "16 U.S.C. 1133(c)" in way.why and "36 CFR 261.18" in way.why


@pytest.mark.parametrize(
    "tags",
    [
        # A road that may be open to cars: the boundaries are drawn round these.
        {"highway": "unclassified", "surface": "gravel"},
        {"highway": "residential"},
        {"highway": "tertiary"},
        {"highway": "service"},
        {"highway": "service", "service": "driveway"},
        # Its own tags already close it: the tag rules'.
        {"highway": "path", "bicycle": "no"},
        {"highway": "track", "access": "private"},
        {"waterway": "stream"},
    ],
)
def test_ways_the_rule_does_not_judge(areas, tags):
    assert judged(areas(feature()), tags) is None


@pytest.mark.parametrize(
    ("agency", "rule"), [("FS", "36 CFR 261.18"), ("NPS", "36 CFR 4.30"), ("FWS", "50 CFR 35.5")]
)
def test_the_reason_names_the_agencys_own_rule(areas, agency, rule):
    assert rule in judged(areas(feature(agency=agency)), PATH).why


# --- inside: half the length, more than the margin in -------------------------------------


def test_a_trail_along_the_boundary_stays_open(areas):
    held = areas(feature())
    edge = ra.WILDERNESS_MARGIN_M
    assert judged(held, PATH, along(SOUTH + (edge - 5) * M)) is None
    assert judged(held, PATH, along(SOUTH + (edge + 5) * M)).closed


def test_a_trail_mostly_outside_stays_open_whole(areas):
    held = areas(feature())
    lat = SOUTH + 0.004
    assert judged(held, PATH, along(lat, WEST - 0.03, EAST)) is None
    assert judged(held, PATH, along(lat, WEST - 0.01, EAST)).closed
    assert judged(held, PATH, along(lat, WEST - 0.03, WEST - 0.02)) is None


def test_a_hole_is_outside(areas):
    assert judged(areas(feature()), PATH, along(38.310, -79.3115, -79.3085)) is None
    # And its edge has the margin too.
    beside = along(38.308 - 10 * M, -79.3115, -79.3085)
    assert judged(areas(feature()), PATH, beside) is None


# --- what still opens a way ---------------------------------------------------------------


def test_only_an_override_or_the_park_itself_opens_one(areas):
    held = areas(feature(agency="NPS"))
    tagged = {"highway": "path", "bicycle": "yes"}
    assert judged(held, tagged, reopened={1}).why == ra.WHY_OVERRIDE
    # An override that wrote no permission reopens nothing.
    assert judged(held, PATH, reopened={1}).closed
    assert judged(held, PATH, park_opened={1}).why == ra.WHY_WILDERNESS_PARK
    assert judged(held, PATH, skip={1}) is None


def nps_way(way_id, why, status=ra.OPEN):
    return ra.MilitaryWay(way_id, "Everglades National Park", "path", "", 1.0, status, why)


def test_the_parks_own_word_counts_and_osms_does_not():
    kept = [
        f"{ra.WHY_NPS_PARK_ROUTE}: Everglades' listed bike routes (url, checked 2026-12-13)",
        f"{ra.WHY_NPS_PRESERVE_ORV} (Big Cypress)",
        f"{ra.WHY_NPS_PRESERVE_TRACK} (owner)",
        f"{ra.WHY_NPS_SFWMD_LEVEE} (source)",
        ra.WHY_NPS_NCR_PUBLIC,
        ra.WHY_NPS_NCR_BIKES,
    ]
    judged_again = [
        ra.WHY_NPS_TAGGED_OPEN,
        ra.WHY_NPS_CYCLEWAY,
        ra.WHY_NPS_ROUTE,
        ra.WHY_NPS_PUBLIC_ROAD,
        ra.WHY_OVERRIDE,
    ]
    found = [nps_way(i, why) for i, why in enumerate([*kept, *judged_again])]
    found.append(nps_way(99, ra.WHY_NPS, ra.CLOSED))
    assert ra.wilderness_park_opened(found) == set(range(len(kept)))
    kinds = {kind for kind, _ in ra.NPS_OPEN_KINDS}
    assert ra.WILDERNESS_PARK_KINDS <= kinds


# --- the file -----------------------------------------------------------------------------


def test_a_missing_or_empty_file_fails_loudly(areas, tmp_path):
    with pytest.raises(FileNotFoundError):
        ra.wilderness_areas(tmp_path / "nowhere.geojson")
    with pytest.raises(ValueError, match="no wilderness area"):
        areas()
    assert ra.wilderness_closures([(1, PATH, WITHIN)], []) == []


def test_the_committed_file_holds_the_areas_by_name():
    held = {area.name: area for area in ra.wilderness_areas()}
    assert {"Ramseys Draft Wilderness", "Shenandoah Wilderness", "James River Face Wilderness"} <= (
        set(held)
    )
    assert {area.agency for area in held.values()} == {
        *ra.WILDERNESS_AGENCY_RULE,
        "NYSDEC",
    }
    # Ramseys Draft itself, up the valley; and the picnic area's highway, US 250, south of it.
    draft = [(-79.3405, 38.3150), (-79.3390, 38.3250)]
    way = judged(list(held.values()), {"highway": "path", "bicycle": "yes"}, draft)
    assert way.closed and way.installation == "Ramseys Draft Wilderness"
    assert judged(list(held.values()), PATH, along(38.25, -79.35, -79.34)) is None


# --- the reason, on every graph and in the panel ------------------------------------------


def test_the_reason_closes_every_graph_and_no_short_link_lifts_it():
    reason = ra.WILDERNESS_NO_BICYCLE
    assert reason == "wilderness"
    assert reason not in tc.OFFROAD_KEEPS and not tc.mtb_graph_keeps(reason, 1, {1})
    # Its rules bar possessing a bicycle, so not even walked.
    assert reason not in tc.SHORT_LINK_REOPENS
    ways = [
        Way(osm_id=i, tags={"highway": "track"}, node_ids=[1, 2], coordinates=WITHIN)
        for i in (1, 2, 3)
    ]
    found = tc.closures(ways, {}, [], nps={1}, wilderness={1, 2}, tracks={2, 3}).reasons
    assert found == {1: ra.NPS_NO_BICYCLE, 2: reason, 3: ra.TRACK_NO_BICYCLE}


def test_the_road_panel_names_the_law():
    from core import segment_info
    from pipeline import climb_layer
    from routemaker import bike_bans

    is_open, words = segment_info.ACCESS_WORDS["wilderness"]
    assert not is_open and "Wilderness Act" in words
    bicycle, rows = segment_info.access_rows({"bike_access_reason": "wilderness"}, False)
    assert bicycle is False and rows[0]["value"] == words
    assert "16 U.S.C. 1133(c)" in rows[0]["source"]
    assert "Wilderness Connect" in rows[0]["source"]
    assert "Wilderness" in segment_info.ACCESS_SHORT["wilderness"]
    assert "wilderness" not in climb_layer.open_access_reasons()
    assert bike_bans.reason(PATH, "wilderness", False) is None


# --- New York's own: 6 NYCRR 196.7, the Catskill Park State Land Master Plan ------------------


def new_york(**more):
    made = feature(name="High Peaks Wilderness", agency="NYSDEC")
    made["properties"] |= {"rule": "6 NYCRR 196.7", **more}
    return made


def test_new_yorks_wilderness_closes_under_its_own_reason(areas):
    held = areas(new_york())
    way = judged(held, {"highway": "track", "bicycle": "designated"})
    assert way.closed and "6 NYCRR 196.7" in way.why and "1133" not in way.why
    federal = ra.wilderness_closures([(2, PATH, WITHIN)], areas(feature()))
    assert ra.state_wilderness_closed([way, *federal]) == {1}
    ways = [Way(osm_id=i, tags=PATH, node_ids=[1, 2], coordinates=WITHIN) for i in (1, 2)]
    reasons = tc.closures(ways, {}, [], wilderness={1, 2}, state_wilderness={1}).reasons
    assert reasons == {1: ra.STATE_WILDERNESS_NO_BICYCLE, 2: ra.WILDERNESS_NO_BICYCLE}
    assert ra.STATE_WILDERNESS_NO_BICYCLE not in tc.SHORT_LINK_REOPENS


def test_a_primitive_area_closes_its_trails_and_leaves_its_roads(areas):
    held = areas(new_york(trails_only=True))
    assert judged(held, PATH).closed
    assert judged(held, {"highway": "track"}) is None
    allowed = judged(held, {"highway": "path", "bicycle": "designated"})
    assert allowed.why == ra.WHY_STATE_DESIGNATED and not allowed.closed
    assert judged(held, {"highway": "path", "bicycle": "yes"}).closed


def test_the_truck_trails_the_st_regis_plan_opens_stay_open(areas):
    """DEC's 2006 plan, p. 83: the Fish Pond and St. Regis Pond Truck Trails, by way id. Another
    trail tagged `bicycle=yes` there stays closed, and a tag that closes one of them still does."""
    held = areas(new_york(trails_only=True))
    tags = {"highway": "path", "bicycle": "yes"}
    ids = (1227046412, 1227055145, 1328262677, 1049195472, 1227055199)
    found = {m.way_id: m for m in ra.wilderness_closures([(i, tags, WITHIN) for i in ids], held)}
    assert [i for i in ids if found[i].closed] == [1227055199]
    assert found[1049195472].why == ra.WHY_STATE_OPENED and "p. 83" in ra.WHY_STATE_OPENED
    shut = {"highway": "path", "bicycle": "no"}
    assert ra.wilderness_closures([(1049195472, shut, WITHIN)], held) == []


CORRIDORS = [(-74.07883, 42.11156), (-74.16767, 42.12573), (-74.25773, 42.16496)]


def test_the_catskills_bicycle_corridors_stay_open():
    """Mid-corridor on the Overlook Turnpike, Mink Hollow and Diamond Notch: gaps in the shapes."""
    held = ra.wilderness_areas()
    names = {a.name for a in held}
    assert {"High Peaks Wilderness", "Slide Mountain Wilderness", "Saint Regis Canoe Area"} <= names
    for lon, lat in CORRIDORS:
        assert judged(held, PATH, [(lon, lat), (lon, lat + 5 * M)]) is None
    assert judged(held, PATH, [(-74.386, 41.999), (-74.386, 42.001)]).installation == (
        "Slide Mountain Wilderness"
    )
