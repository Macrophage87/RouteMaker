"""Inside a National Park Service unit, the unpaved ways and the trails not designated for
bicycles close: federal law, 36 CFR 4.30 ("park roads and ... parking areas that are otherwise
open for motor vehicle use by the public", and routes designated for bicycles), not a choice
of ours. Shenandoah's own page: "Biking is not permitted on trails, grassy areas, or unpaved
roads, with the exception of Rapidan Fire Road". OSM rarely tags a park's fire roads
`bicycle=no`, so Skyland Fire Road up Bushytop and the Fork Mountain and Blakey Ridge fire roads
were open. `restricted_areas.nps_closures` closes them; the towpath, the Mount Vernon Trail, the
Rock Creek Trail and the Capital Crescent stay open by their real tags.
"""

from __future__ import annotations

import pytest

from pipeline import restricted_areas as ra
from pipeline import trail_closures as tc
from pipeline.extract import Way
from routemaker import short_links as sl


def square(west, south, side=0.05):
    ring = [(west, south), (west + side, south), (west + side, south + side), (west, south + side)]
    return ((west, south, west + side, south + side), [ring], [])


SHENANDOAH = ra.named_area(square(-78.40, 38.55), "Shenandoah National Park", "r1", "", nps=True)
CANAL = ra.named_area(
    square(-77.25, 38.95), "Chesapeake and Ohio Canal National Historical Park", "r2", "", nps=True
)
COUNTY_PARK = ra.named_area(square(-77.30, 39.25), "Little Bennett Regional Park", "w3", "")
PARKS = [SHENANDOAH, CANAL, COUNTY_PARK]


def inside(area):
    (west, south, _e, _n), _o, _i = area
    return [(west + 0.01, south + 0.02), (west + 0.03, south + 0.02)]


IN_SHENANDOAH = inside(SHENANDOAH)
IN_CANAL = inside(CANAL)
IN_COUNTY_PARK = inside(COUNTY_PARK)
OUTSIDE = [(-77.60, 39.60), (-77.59, 39.60)]


def judged(tags, coords=None, osm_id=1, **kwargs):
    found = ra.nps_closures([(osm_id, tags, coords or IN_SHENANDOAH)], PARKS, **kwargs)
    return found[0] if found else None


# --- which areas are NPS units ---------------------------------------------------------


@pytest.mark.parametrize(
    "tags",
    [
        {"boundary": "national_park", "operator": "National Park Service"},
        {"boundary": "protected_area", "protect_class": "5", "operator": "National Park Service"},
        {"boundary": "protected_area", "owner": "United States National Park Service"},
        {"boundary": "national_park", "operator": "US National Park Service"},
        {"boundary": "protected_area", "operator": "NPS"},
        {"boundary": "protected_area", "operator:wikidata": ra.NPS_WIKIDATA},
    ],
)
def test_an_nps_boundary_is_a_unit(tags):
    assert ra.area_kind(tags) == ra.PARK
    assert ra.nps_unit(tags)


@pytest.mark.parametrize(
    "tags",
    [
        # A county or state park, a national forest: not the Park Service's.
        {"boundary": "protected_area", "operator": "Montgomery Parks"},
        {"boundary": "protected_area", "operator": "Virginia Department of Conservation"},
        {"boundary": "protected_area", "operator": "USDA Forest Service"},
        {"boundary": "national_park", "name": "George Washington National Forest"},
        # A park the Service runs that OSM maps with no boundary tag (a DC circle park): the
        # curated grounds' rules are its (`routemaker.circleparks`).
        {"leisure": "park", "operator": "National Park Service"},
    ],
)
def test_other_areas_are_not_units(tags):
    assert not ra.nps_unit(tags)


# --- what closes ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "tags",
    [
        # Shenandoah's fire roads: a track, or a gated service road, no bicycle tag.
        {"highway": "track", "name": "Skyland Fire Road"},
        {"highway": "track", "name": "Fork Mountain Fire Road", "tracktype": "grade3"},
        {"highway": "service", "surface": "gravel", "motor_vehicle": "no"},
        {"highway": "track", "surface": "ground", "foot": "designated"},
        # Its unpaved trails, and a path, track or bridleway with no surface (err closed).
        {"highway": "path", "surface": "dirt", "name": "Appalachian Trail"},
        {"highway": "path"},
        {"highway": "footway", "surface": "ground"},
        {"highway": "bridleway"},
        # A bicycle value that does not designate it is no designation.
        {"highway": "path", "bicycle": "dismount"},
        {"highway": "path", "access": "yes"},
    ],
)
def test_a_trail_or_fire_road_in_a_park_closes(tags):
    m = judged(tags)
    assert m.closed and m.why == ra.WHY_NPS
    assert m.installation == "Shenandoah National Park"


def test_every_unpaved_road_in_shenandoah_closes():
    """Shenandoah's rule closes unpaved roads open to cars too
    (`NPS_PARK_RULES[...].closes_unpaved_roads`); elsewhere 4.30(a) leaves them open."""
    gravel_road = {"highway": "unclassified", "surface": "gravel"}
    m = judged(gravel_road)
    assert m.closed and m.why == ra.WHY_NPS_UNPAVED_ROAD
    m = judged(gravel_road, IN_CANAL)
    assert not m.closed and m.why == ra.WHY_NPS_PUBLIC_ROAD
    # A numbered public road of gravel, or a track tagged open to cars, is a park road too.
    assert not judged({"highway": "track", "ref": "SR 600", "surface": "gravel"}, IN_CANAL).closed
    assert not judged({"highway": "track", "motor_vehicle": "yes"}, IN_CANAL).closed
    # A gated one is no road open to the public's cars.
    m = judged({**gravel_road, "motor_vehicle": "no"}, IN_CANAL)
    assert m.closed and m.why == ra.WHY_NPS


def test_rapidan_fire_road_far_from_big_meadows_opens_only_if_tagged_for_bicycles():
    rapidan = {"highway": "track", "name": "Rapidan Fire Road", "surface": "gravel"}
    assert judged(rapidan).closed  # some 4 mi from the gate at Skyline Drive
    m = judged({**rapidan, "bicycle": "designated"})
    assert not m.closed and m.why == ra.WHY_NPS_TAGGED_OPEN


def test_a_parking_areas_aisle_stays_open_gravel_or_not_but_in_shenandoah():
    """4.30(a) opens a parking area to bicycles, gravel or not; Shenandoah's own rule allows
    them "on all paved areas" only, so its gravel aisles close (PR 1699 review)."""
    aisle = {"highway": "service", "service": "parking_aisle", "surface": "gravel"}
    m = judged(aisle, IN_CANAL)
    assert not m.closed and m.why == ra.WHY_NPS_PARKING
    m = judged(aisle)
    assert m.closed and m.why == ra.WHY_NPS_UNPAVED_PARKING
    # Paved, it is never judged.
    assert judged({**aisle, "surface": "asphalt"}) is None


# --- what stays open --------------------------------------------------------------------

# Real OSM tags, as tests/test_singletrack.py and tests/test_facility.py carry them.
TOWPATH_ABOVE_LOCK_21 = {
    "highway": "path",
    "bicycle": "designated",
    "surface": "dirt",
    "mtb:scale:imba": "0",
    "name": "Chesapeake and Ohio Canal Towpath",
}
TOWPATH_BELOW_LOCK_21 = {
    "highway": "cycleway",
    "surface": "fine_gravel",
    "name": "Chesapeake and Ohio Canal Towpath",
}
CAPITAL_CRESCENT = {"highway": "cycleway", "surface": "compacted", "name": "Capital Crescent Trail"}
MOUNT_VERNON_TRAIL = {"highway": "cycleway", "name": "Mount Vernon Trail"}
ROCK_CREEK_TRAIL = {  # way 1355215830
    "highway": "cycleway",
    "name": "Rock Creek Trail",
    "bicycle": "designated",
    "foot": "designated",
}
ROCK_CREEK_TRAIL_MONTGOMERY = {  # way 851669430
    "highway": "cycleway",
    "surface": "paved",
    "smoothness": "good",
    "bicycle": "designated",
    "foot": "designated",
    "motor_vehicle": "no",
    "mtb:scale": "0",
}


@pytest.mark.parametrize(
    ("tags", "why"),
    [
        (TOWPATH_ABOVE_LOCK_21, ra.WHY_NPS_TAGGED_OPEN),
        (TOWPATH_BELOW_LOCK_21, ra.WHY_NPS_CYCLEWAY),
        (CAPITAL_CRESCENT, ra.WHY_NPS_CYCLEWAY),
    ],
)
def test_the_towpath_and_the_capital_crescent_stay_open(tags, why):
    m = judged(tags, IN_CANAL)
    assert not m.closed and m.why == why


@pytest.mark.parametrize(
    "tags", [MOUNT_VERNON_TRAIL, ROCK_CREEK_TRAIL, ROCK_CREEK_TRAIL_MONTGOMERY]
)
def test_paved_or_unsurfaced_cycleways_are_not_even_judged(tags):
    assert judged(tags, IN_CANAL) is None


def test_a_towpath_way_with_no_bicycle_tag_stays_open_on_its_bicycle_route():
    """The C&O towpath east of Seneca Creek, OSM way 68565884, is on U.S. Bicycle Route 50
    (tests/test_trail_routes.py): `highway=path surface=dirt` and nothing else."""
    tags = {"highway": "path", "surface": "dirt"}
    assert judged(tags, IN_CANAL).closed
    m = judged(tags, IN_CANAL, bicycle_routes={1})
    assert not m.closed and m.why == ra.WHY_NPS_ROUTE


@pytest.mark.parametrize("value", ["yes", "designated", "permissive"])
def test_a_bicycle_tag_opens_a_trail(value):
    m = judged({"highway": "path", "surface": "ground", "bicycle": value})
    assert not m.closed and m.why == ra.WHY_NPS_TAGGED_OPEN


@pytest.mark.parametrize("surface", [{"surface": "gravel"}, {}])
def test_bicycle_yes_does_not_open_a_park_road(surface):
    """Red Gate Fire Road: OSM's `bicycle=yes` on a fire road is no designation (4.30), and
    Shenandoah allows bikes on paved areas only. Designated still opens a road."""
    red_gate = {"highway": "track", "name": "Red Gate Fire Road", **surface}
    for value in ("yes", "permissive"):
        m = judged({**red_gate, "bicycle": value})
        assert m.closed and m.why == ra.WHY_NPS
    m = judged({**red_gate, "bicycle": "designated"})
    assert not m.closed and m.why == ra.WHY_NPS_TAGGED_OPEN


def straddling(inside_m, outside_m, lat=38.575, west=-78.40):
    """A way across a unit's west edge (Shenandoah's), from outside to its end `inside_m`
    inside."""
    per_deg = ra._length_m([(west, lat), (west + 0.01, lat)]) / 0.01
    return [(west - outside_m / per_deg, lat), (west + inside_m / per_deg, lat)]


FIRE_ROAD = {"highway": "track", "name": "Fork Mountain Fire Road", "surface": "gravel"}


def test_a_way_leading_into_a_park_is_judged_by_its_meters_inside():
    """Fork Mountain Fire Road lies mostly outside Shenandoah: a way under half inside with an
    end inside is judged at 100 m inside (`NPS_INSIDE_MIN_M`); it closes whole, as a way
    cannot be split."""
    m = judged(FIRE_ROAD, straddling(150, 350))
    assert m.closed and m.why == ra.WHY_NPS
    assert m.share == pytest.approx(0.3, abs=0.01)
    assert judged(FIRE_ROAD, straddling(60, 140)) is None
    assert judged(FIRE_ROAD, straddling(101, 899)).closed
    assert judged(FIRE_ROAD, straddling(99, 901)) is None
    # A public road mostly outside is the county's or the state's: not judged, even in
    # Shenandoah, whose rule closes every unpaved road.
    county_road = {"highway": "unclassified", "surface": "gravel"}
    assert judged(county_road, straddling(150, 350)) is None
    assert judged(county_road).closed


def test_a_way_that_only_clips_a_park_is_not_judged():
    """A long track with both ends outside, 150 m of it across a corner of the park (3%)."""
    lat, per_deg = 38.575, ra._length_m([(-78.40, 38.575), (-78.39, 38.575)]) / 0.01
    far = -78.40 - 2400 / per_deg
    clip = [(far, lat - 0.001), (-78.40 + 75 / per_deg, lat), (far, lat + 0.001)]
    assert ra._Shapes([SHENANDOAH]).share(clip)[0] == pytest.approx(0.03, abs=0.005)
    assert judged({**FIRE_ROAD, "bicycle": "yes"}, clip) is None
    assert judged(FIRE_ROAD, clip) is None


def test_a_way_leading_in_still_opens_by_its_designation():
    m = judged({**FIRE_ROAD, "bicycle": "designated"}, straddling(150, 850))
    assert not m.closed and m.why == ra.WHY_NPS_TAGGED_OPEN


def test_a_gated_road_leading_in_closes():
    """Its gate keeps the public's cars off, so it is no public road (`nps_public_road`)."""
    gated = {"highway": "unclassified", "surface": "gravel", "motor_vehicle": "no"}
    m = judged(gated, straddling(150, 850, 38.975, -77.25))
    assert m.closed and m.why == ra.WHY_NPS
    # access=no keeps a bicycle off already: the tag rules' (`track_closed_by_tags`).
    assert ra.track_closed_by_tags({**gated, "access": "no"})


def test_the_100_m_rule_holds_in_any_unit():
    m = judged(FIRE_ROAD, straddling(150, 850, 38.975, -77.25))
    assert m.closed and m.installation == CANAL.name
    assert judged(FIRE_ROAD, straddling(60, 140, 38.975, -77.25)) is None


def test_an_ncr_not_public_road_leading_in_is_judged():
    """The OSM tags show a public road, but the NCR data says the public may not drive it."""
    county_road = {"highway": "unclassified", "surface": "gravel"}
    coords = straddling(150, 850, 38.975, -77.25)
    assert judged(county_road, coords) is None
    m = judged(county_road, coords, ncr={1: ra.NCR_NOT_PUBLIC})
    assert m.closed and m.why == ra.WHY_NPS_NCR_NOT_PUBLIC


def test_an_override_reopens_one():
    m = judged({"highway": "path", "bicycle": "yes"}, reopened={1})
    assert not m.closed and m.why == ra.WHY_OVERRIDE


@pytest.mark.parametrize(
    "tags",
    [
        # Paved park roads (Skyline Drive), and roads of unknown surface: not judged.
        {"highway": "secondary", "name": "Skyline Drive", "surface": "asphalt"},
        {"highway": "unclassified"},
        {"highway": "service"},
        # Paved stays untouched whatever its class (the owner, 2026-12-13): paved paths,
        # footways, tracks and bridleways, sidewalks, a plaza.
        {"highway": "path", "surface": "asphalt"},
        {"highway": "path", "surface": "concrete", "name": "Appalachian Trail"},
        {"highway": "footway", "surface": "asphalt"},
        {"highway": "track", "surface": "paved", "tracktype": "grade1"},
        {"highway": "bridleway", "surface": "paving_stones"},
        {"highway": "pedestrian", "surface": "paving_stones"},
        # A footway or pedestrian way with no surface: mostly sidewalks, left as they are.
        {"highway": "footway"},
        {"highway": "footway", "footway": "sidewalk"},
        {"highway": "pedestrian"},
        # A crosswalk is ridden on the road's own surface.
        {"highway": "footway", "footway": "crossing"},
        # The tag rules close these already.
        {"highway": "path", "bicycle": "no"},
        {"highway": "track", "access": "private"},
        {"highway": "track", "access": "no"},
        # Not a way a bicycle could use.
        {"waterway": "stream"},
        {"highway": "motorway", "surface": "gravel"},
    ],
)
def test_ways_the_rule_does_not_judge(tags):
    assert judged(tags) is None


def test_only_nps_units_count():
    assert judged({"highway": "path"}, IN_COUNTY_PARK) is None
    assert judged({"highway": "path"}, OUTSIDE) is None
    assert ra.nps_closures([(1, {"highway": "path"}, IN_SHENANDOAH)], [COUNTY_PARK]) == []


def test_a_way_an_area_rule_judged_is_skipped():
    assert judged({"highway": "path"}, skip={1}) is None


def test_the_report_and_the_summary_name_the_unit():
    found = ra.nps_closures(
        [
            (7, {"highway": "track", "name": "Skyland Fire Road"}, IN_SHENANDOAH),
            (8, TOWPATH_BELOW_LOCK_21, IN_CANAL),
        ],
        PARKS,
    )
    csv = ra.military_report_csv(found, "unit")
    assert csv.splitlines()[0].startswith("way_id,unit,")
    assert "Shenandoah National Park" in csv and ",closed," in csv and ",open," in csv
    assert "surface=fine_gravel" in csv
    summary = ra.nps_summary(found)
    assert summary[0][:2] == ("Shenandoah National Park", 1)
    assert summary[1][0] == "Chesapeake and Ohio Canal National Historical Park"
    assert summary[1][3] == 1


# --- how the rebuild carries the reason ---------------------------------------------------


def test_the_nps_reason_comes_after_the_area_rules_and_before_the_track_rule():
    assert tc.ORDER[:8] == (
        ra.MILITARY_NO_BICYCLE,
        ra.SECURED_NO_BICYCLE,
        ra.WORKS_NO_BICYCLE,
        ra.GOLF_NO_BICYCLE,
        ra.NPS_NO_BICYCLE,
        ra.WILDERNESS_NO_BICYCLE,
        ra.STATE_WILDERNESS_NO_BICYCLE,
        ra.TRACK_NO_BICYCLE,
    )
    assert ra.NPS_NO_BICYCLE == "nps_unpaved"
    assert ra.NPS_NO_BICYCLE not in tc.OFFROAD_KEEPS
    assert not tc.mtb_graph_keeps(ra.NPS_NO_BICYCLE, 1, {1})
    ways = [
        Way(osm_id=i, tags={"highway": "path"}, node_ids=[1, 2], coordinates=IN_SHENANDOAH)
        for i in (1, 2, 3)
    ]
    nobike = tc.closures(ways, {}, [], golf={1}, nps={1, 2})
    assert nobike.reasons[1] == ra.GOLF_NO_BICYCLE
    assert nobike.reasons[2] == ra.NPS_NO_BICYCLE


def test_a_short_nps_link_to_a_trail_is_walked_never_ridden():
    """A short walkway from a street to the Mount Vernon Trail joins them, walked: a bicycle
    walked is a pedestrian. Between two streets it stays closed."""
    from test_short_links import STREET, as_ways, connector, placed

    paved = {"highway": "path", "surface": "asphalt"}
    reasons = {2: ra.NPS_NO_BICYCLE}
    found = sl.links(
        connector(paved), reasons, tc.SHORT_LINK_REOPENS, trail_only=tc.SHORT_LINK_TRAIL_ONLY
    )
    assert found == {2: False}, "short_links itself would ride it"
    result = tc.TrailClosures(reasons=dict(reasons))
    tc.add_short_links(result, as_ways(connector(paved)))
    assert result.reasons == {}
    assert result.short_links == {2: True}
    assert result.walk_bike == {2}
    road = placed(1, dict(STREET), [(-300.0, 0.0), (0.0, 0.0), (300.0, 0.0)])
    between_streets = [road, *connector(paved)[1:]]
    assert (
        sl.links(
            between_streets, reasons, tc.SHORT_LINK_REOPENS, trail_only=tc.SHORT_LINK_TRAIL_ONLY
        )
        == {}
    )


def test_the_road_panel_names_the_reason_and_cites_the_rule():
    from core import segment_info
    from pipeline import climb_layer
    from routemaker import bike_bans, facility

    assert facility.bike_access_reason({"highway": "path"}, no_bicycle="nps_unpaved") == (
        "nps_unpaved"
    )
    is_open, words = segment_info.ACCESS_WORDS["nps_unpaved"]
    assert not is_open
    assert "National Park Service" in words and "36 CFR 4.30" in words
    assert "36 CFR 4.30" in segment_info.ACCESS_SHORT["nps_unpaved"]
    bicycle, rows = segment_info.access_rows({"bike_access_reason": "nps_unpaved"}, False)
    assert bicycle is False
    assert rows[0]["value"] == words
    assert "36 CFR 4.30" in rows[0]["source"]
    # The climbs and intervals files drop it: only open reasons pass their filter.
    assert "nps_unpaved" not in climb_layer.open_access_reasons()
    # Not on the District's Review list twice: the rebuild's nps-closures.csv lists it.
    assert bike_bans.reason({"highway": "path"}, "nps_unpaved", False) is None


# --- the NPS National Capital Region's road data (`pipeline.nps_roads`) -------------------


@pytest.mark.parametrize(
    ("open_to_public", "status", "verdict"),
    [
        ("Yes", "Existing", ra.NCR_PUBLIC),
        ("Yes", "Temporarily Closed", ra.NCR_NOT_PUBLIC),
        ("Yes", "Decommissioned", ra.NCR_NOT_PUBLIC),
        ("No", "Existing", ra.NCR_NOT_PUBLIC),
        ("Authorized Vehicles Only", "Existing", ra.NCR_NOT_PUBLIC),
        ("No Public Vehicles | Yes Pedestrians and Bicycles", "Existing", ra.NCR_BIKES),
        ("Unknown", "Existing", None),
        ("Other", "Existing", None),
        (None, None, None),
    ],
)
def test_what_an_ncr_line_says(open_to_public, status, verdict):
    from pipeline import nps_roads

    assert nps_roads.verdict(open_to_public, status) == verdict


GRAVEL_ROAD = {"highway": "unclassified", "surface": "gravel"}
GATED_GRAVEL = {"highway": "service", "surface": "gravel", "motor_vehicle": "no"}


def test_ncr_open_to_public_opens_a_road_osm_shows_gated():
    m = judged(GATED_GRAVEL, IN_CANAL)
    assert m.closed and m.why == ra.WHY_NPS
    m = judged(GATED_GRAVEL, IN_CANAL, ncr={1: ra.NCR_PUBLIC})
    assert not m.closed and m.why == ra.WHY_NPS_NCR_PUBLIC
    assert ra.nps_open_kind(m.why) == "NCR public"


def test_ncr_not_public_closes_a_road_osm_shows_open():
    assert not judged(GRAVEL_ROAD, IN_CANAL).closed
    m = judged(GRAVEL_ROAD, IN_CANAL, ncr={1: ra.NCR_NOT_PUBLIC})
    assert m.closed and m.why == ra.WHY_NPS_NCR_NOT_PUBLIC
    # Unless something designates it for bicycles.
    assert not judged(
        {**GRAVEL_ROAD, "bicycle": "designated"}, IN_CANAL, ncr={1: ra.NCR_NOT_PUBLIC}
    ).closed
    assert not judged(GRAVEL_ROAD, IN_CANAL, ncr={1: ra.NCR_NOT_PUBLIC}, bicycle_routes={1}).closed


def test_ncr_pedestrians_and_bicycles_opens_as_designated():
    m = judged({"highway": "track", "surface": "dirt"}, IN_CANAL, ncr={1: ra.NCR_BIKES})
    assert not m.closed and m.why == ra.WHY_NPS_NCR_BIKES
    assert ra.nps_designated([m]) == {1}


def test_ncr_unknown_falls_back_to_the_osm_tags():
    # No entry (Unknown, Other, blank, or no line matched): the tags decide.
    assert not judged(GRAVEL_ROAD, IN_CANAL, ncr={}).closed
    assert judged(GATED_GRAVEL, IN_CANAL, ncr={2: ra.NCR_PUBLIC}).closed


def _line(*points):
    return [list(p) for p in points]


def test_ncr_lines_match_a_way_along_them_only():
    from pipeline import nps_roads

    roads = nps_roads.from_rows(
        [
            # Along the way, about 5 m north of it.
            {
                "id": "a",
                "open": "Yes",
                "status": "Existing",
                "coordinates": _line((-77.2410, 38.97005), (-77.2290, 38.97005)),
            },
            # Across it.
            {
                "id": "b",
                "open": "No",
                "status": "Existing",
                "coordinates": _line((-77.2200, 38.9650), (-77.2200, 38.9750)),
            },
            # Along it but 45 m off.
            {
                "id": "c",
                "open": "No",
                "status": "Existing",
                "coordinates": _line((-77.2410, 38.9704), (-77.2290, 38.9704)),
            },
        ]
    )
    along = [(-77.2400, 38.9700), (-77.2300, 38.9700)]
    across = [(-77.2205, 38.9700), (-77.2195, 38.9700)]
    elsewhere = [(-77.1000, 38.9000), (-77.0900, 38.9000)]
    found = nps_roads.match([(1, along), (2, across), (3, elsewhere)], roads)
    assert found == {1: ra.NCR_PUBLIC}


def test_ncr_rows_are_installed_from_the_layer_as_fetched():
    from pipeline import nps_roads

    layer = {
        "features": [
            {
                "properties": {
                    "OBJECTID": 7,
                    "OPENTOPUBLIC": "Yes",
                    "RDSTATUS": "Existing",
                    "RDSURFACE": "Gravel",
                    "RDNAME": "Sandy Landing Road",
                    "UNITCODE": "CHOH",
                },
                "geometry": {
                    "type": "MultiLineString",
                    "coordinates": [[[-77.1, 39.0], [-77.2, 39.1]], [[-77.3, 39.2]]],
                },
            },
            {"properties": {"OBJECTID": 8}, "geometry": None},
        ]
    }
    rows = nps_roads.rows(layer)
    assert [r["id"] for r in rows] == ["nps-ncr-roads-7-0"]
    assert rows[0]["open"] == "Yes" and rows[0]["unit"] == "CHOH"
    roads = nps_roads.from_rows(rows)
    assert roads.verdicts == {"nps-ncr-roads-7-0": ra.NCR_PUBLIC}


def test_without_the_ncr_file_the_build_warns_and_reads_the_tags(tmp_path, caplog):
    from pipeline import nps_roads

    with caplog.at_level("WARNING"):
        roads = nps_roads.load(tmp_path / nps_roads.FILE_NAME)
    assert "is absent" in caplog.text and "--nps-ncr-roads" in caplog.text
    assert roads.features == ()
    assert nps_roads.match([(1, IN_CANAL)], roads) == {}
    assert not judged(GRAVEL_ROAD, IN_CANAL, ncr=nps_roads.match([(1, IN_CANAL)], roads)).closed


# --- each park's own rule (`NPS_PARK_RULES`) ----------------------------------------------

BIG_MEADOWS = ra.named_area(
    square(-78.47, 38.45, 0.1), "Shenandoah National Park", "r9", "", nps=True
)
GATE = (-78.4398, 38.5169)
RAPIDAN = {"highway": "track", "name": "Rapidan Fire Road", "surface": "unpaved"}


def at_big_meadows(tags, coords):
    found = ra.nps_closures([(1, tags, coords)], [BIG_MEADOWS])
    return found[0] if found else None


def test_every_rule_names_its_source_and_the_date_it_was_checked():
    assert set(ra.NPS_PARK_RULES) == {
        "shenandoah national park",
        "everglades national park",
        "big cypress national preserve",
        "great smoky mountains national park",
        "cape lookout national seashore",
        "cumberland island national seashore",
        "chickamauga and chattanooga national military park",
    }
    for key, rule in ra.NPS_PARK_RULES.items():
        assert rule.name.lower() == key
        assert rule.url.startswith("https://www.nps.gov/")
        assert rule.checked in ("2026-12-13", "2027-01-02")
        assert rule.kind in ("park", "preserve")
    assert ra.NPS_PARK_RULES["big cypress national preserve"].kind == "preserve"
    assert ra.NPS_PARK_RULES["shenandoah national park"].closes_unpaved_roads


def test_rapidan_fire_road_opens_within_a_mile_of_skyline_drive_only():
    first_mile = at_big_meadows(RAPIDAN, [GATE, (-78.4350, 38.5140), (-78.4300, 38.5120)])
    assert not first_mile.closed
    assert first_mile.why.startswith(ra.WHY_NPS_PARK_ROUTE)
    assert "nps.gov/shen" in first_mile.why and "2026-12-13" in first_mile.why
    assert ra.nps_open_kind(first_mile.why) == "park table"
    # OSM's way 1546028539 runs from the drive to about 1.05 mi off: it cannot be split, so
    # it stays closed (err closed).
    past_the_mile = at_big_meadows(RAPIDAN, [GATE, (-78.4300, 38.5120), (-78.4239, 38.5083)])
    assert past_the_mile.closed and past_the_mile.why == ra.WHY_NPS
    # Its lower end, by Camp Hoover, OSM names "Rapidan Road".
    lower = at_big_meadows(
        {"highway": "track", "name": "Rapidan Road", "surface": "unpaved"},
        [(-78.4105, 38.4920), (-78.4064, 38.4882)],
    )
    assert lower.closed
    # A way OSM already closes is the tag rules', not this rule's to open.
    assert at_big_meadows({**RAPIDAN, "bicycle": "no"}, [GATE, (-78.4300, 38.5120)]) is None


def test_skyland_fire_road_closes():
    m = at_big_meadows(
        {"highway": "track", "name": "Skyland Fire Road", "tracktype": "grade3"},
        [GATE, (-78.4350, 38.5140)],
    )
    assert m.closed and m.why == ra.WHY_NPS


def test_a_rapidan_way_in_another_park_is_not_shenandoahs():
    m = judged(RAPIDAN, [(-77.24, 38.97), (-77.239, 38.97)])
    assert m.closed


EVERGLADES = ra.named_area(square(-80.80, 25.70), "Everglades National Park", "r10", "", nps=True)
BIG_CYPRESS = ra.named_area(
    square(-81.10, 25.90), "Big Cypress National Preserve", "r11", "", nps=True
)
IN_EVERGLADES = inside(EVERGLADES)
IN_BIG_CYPRESS = inside(BIG_CYPRESS)
FLORIDA = [EVERGLADES, BIG_CYPRESS, SHENANDOAH]


def in_florida(tags, coords, **kwargs):
    found = ra.nps_closures([(1, tags, coords)], FLORIDA, **kwargs)
    return found[0] if found else None


@pytest.mark.parametrize(
    "name",
    [
        "Old Ingraham Highway",
        "Shark Valley Tram Road",
        "Snake Bight Trail",
        "Rowdy Bend Trail",
        "Long Pine Key Nature Trail",
    ],
)
def test_an_everglades_named_route_opens(name):
    m = in_florida({"highway": "track", "name": name, "surface": "unpaved"}, IN_EVERGLADES)
    assert not m.closed and m.why.startswith(ra.WHY_NPS_PARK_ROUTE)
    assert "nps.gov/ever" in m.why
    # The same name elsewhere is no Everglades route.
    assert judged({"highway": "track", "name": name, "surface": "unpaved"}, IN_CANAL).closed
    # And an unnamed trail in the Everglades closes.
    assert in_florida({"highway": "path"}, IN_EVERGLADES).closed


@pytest.mark.parametrize("name", ["Fire Prairie Trail", "Bear Island Grade", "Nobles Grade"])
def test_big_cypress_named_routes_open(name):
    m = in_florida({"highway": "track", "name": name}, IN_BIG_CYPRESS)
    assert not m.closed and ra.nps_open_kind(m.why) == "park table"


@pytest.mark.parametrize(
    ("tags", "kwargs"),
    [
        ({"highway": "track", "atv": "designated"}, {}),
        ({"highway": "track", "ohv": "yes"}, {}),
        ({"highway": "track", "4wd_only": "permissive"}, {}),
        ({"highway": "track", "motor_vehicle": "designated"}, {}),
        ({"highway": "track", "name": "Turner River ORV Trail"}, {}),
        ({"highway": "track", "name": "Concho Billy Grade"}, {}),
        ({"highway": "track"}, {"orv_routes": {1}}),
    ],
)
def test_big_cypress_designated_orv_trails_open(tags, kwargs):
    """The owner, 2026-12-13: "Yes, those are ORV trails. Keep in mind that national preserves
    are more lenient for usage than national parks." The preserve's page lists its designated
    ORV trails for bicycles."""
    m = in_florida(tags, IN_BIG_CYPRESS, **kwargs)
    assert not m.closed and m.why.startswith(ra.WHY_NPS_PRESERVE_ORV)
    assert ra.nps_open_kind(m.why) == "preserve ORV"
    assert ra.nps_designated([m]) == {1}
    # Not in a park: an ORV tag designates nothing for bicycles in Shenandoah.
    assert judged(tags, IN_SHENANDOAH, **kwargs).closed


def test_a_big_cypress_track_that_is_no_orv_trail_closes():
    assert in_florida({"highway": "track", "name": "Gator Hook"}, IN_BIG_CYPRESS).closed
    assert in_florida({"highway": "path", "atv": "no"}, IN_BIG_CYPRESS).closed


# --- the owner's answers, 2026-12-13 -----------------------------------------------------


def test_big_cypress_unnamed_tracks_open_as_orv_trails():
    m = in_florida({"highway": "track"}, IN_BIG_CYPRESS)
    assert not m.closed and m.why.startswith(ra.WHY_NPS_PRESERVE_TRACK)
    assert "2026-12-13" in m.why
    assert ra.nps_open_kind(m.why) == "preserve ORV track"
    assert ra.nps_designated([m]) == {1}
    rule = ra.NPS_PARK_RULES["big cypress national preserve"]
    assert rule.unnamed_tracks and rule.unnamed_tracks_checked == "2026-12-13"
    # Not an unnamed path, and not a track elsewhere.
    assert in_florida({"highway": "path"}, IN_BIG_CYPRESS).closed
    assert in_florida({"highway": "track"}, IN_EVERGLADES).closed
    assert judged({"highway": "track"}, IN_SHENANDOAH).closed


def test_big_cypress_named_tracks_stay_as_the_rule_leaves_them():
    # A named track that is no levee (the L-28 Interceptor opens as an SFWMD levee, below).
    m = in_florida({"highway": "track", "name": "Cypress Tower Road"}, IN_BIG_CYPRESS)
    assert m.closed and m.why == ra.WHY_NPS


@pytest.mark.parametrize(
    ("tags", "kwargs"),
    [
        ({"highway": "track", "name": "Blue Trail"}, {}),
        ({"highway": "path", "name": "Yellow Trail", "surface": "sand"}, {}),
        ({"highway": "track", "name": "Red Trail"}, {}),
        ({"highway": "track", "name": "Florida National Scenic Trail"}, {}),
        # An unnamed track in the Florida Trail's hiking relation.
        ({"highway": "track"}, {"hiking_names": {1: {"Florida Trail"}}}),
        ({"highway": "track", "atv": "designated"}, {"hiking_names": {1: {"Florida Trail"}}}),
    ],
)
def test_the_florida_trail_stays_closed_in_big_cypress(tags, kwargs):
    m = in_florida(tags, IN_BIG_CYPRESS, **kwargs)
    assert m.closed, m.why


def in_park(name, box, tags, coords):
    """The NPS rule's row for one way in the park `name`."""
    found = ra.nps_closures([(1, tags, coords)], [ra.named_area(box, name, "r9", "", nps=True)])
    return found[0]


@pytest.mark.parametrize(
    ("park", "corner", "tags", "opens"),
    [
        # Seasonal roads stay open to bicycles; the Smokies' other trails do not open.
        (
            "Great Smoky Mountains National Park",
            (-83.20, 35.50),
            {"highway": "service", "name": "Heintooga Ridge Road", "surface": "gravel"},
            True,
        ),
        (
            "Great Smoky Mountains National Park",
            (-83.32, 35.48),
            {"highway": "path", "name": "Oconaluftee River Trail"},
            True,
        ),
        (
            "Great Smoky Mountains National Park",
            (-83.43, 35.47),
            {"highway": "track", "name": "Deep Creek Trail", "bicycle": "yes"},
            True,
        ),
        (
            "Great Smoky Mountains National Park",
            (-83.43, 35.47),
            {"highway": "path", "name": "Noland Divide Trail"},
            False,
        ),
        # Core Banks: the sand routes open to off-road vehicles.
        (
            "Cape Lookout National Seashore",
            (-76.40, 34.75),
            {"highway": "track", "surface": "sand", "4wd_only": "yes"},
            True,
        ),
        (
            "Cape Lookout National Seashore",
            (-76.40, 34.75),
            {"highway": "track", "surface": "sand", "name": "Back Road"},
            True,
        ),
        (
            "Cape Lookout National Seashore",
            (-76.40, 34.75),
            {"highway": "track", "surface": "sand", "name": "Ramp"},
            True,
        ),
        (
            "Cape Lookout National Seashore",
            (-76.40, 34.75),
            {"highway": "path", "surface": "sand"},
            False,
        ),
        (
            "Kennesaw Mountain National Battlefield Park",
            (-84.59, 33.95),
            {"highway": "track", "surface": "gravel"},
            False,
        ),
        # Cumberland Island: its sand roads, and no trail.
        (
            "Cumberland Island National Seashore",
            (-81.46, 30.80),
            {"highway": "track", "name": "Stafford Beach Road"},
            True,
        ),
        (
            "Cumberland Island National Seashore",
            (-81.43, 30.90),
            {"highway": "track", "name": "Stafford Beach Road"},
            False,
        ),
        (
            "Cumberland Island National Seashore",
            (-81.44, 30.90),
            {"highway": "track", "name": "Grand Avenue"},
            True,
        ),
        (
            "Cumberland Island National Seashore",
            (-81.46, 30.80),
            {"highway": "path", "name": "Parallel Trail", "surface": "ground"},
            False,
        ),
        (
            "Chickamauga and Chattanooga National Military Park",
            (-85.25, 34.91),
            {"highway": "track", "name": "Dyer Service Road"},
            True,
        ),
        (
            "Chickamauga and Chattanooga National Military Park",
            (-85.25, 34.91),
            {"highway": "path", "name": "Yellow Trail", "surface": "dirt"},
            False,
        ),
    ],
)
def test_the_southeastern_parks_open_what_they_designate(park, corner, tags, opens):
    lon, lat = corner
    row = in_park(
        park,
        square(lon - 0.05, lat - 0.05, 0.1),
        tags,
        [(lon, lat), (lon + 0.002, lat), (lon + 0.004, lat)],
    )
    assert row.closed is not opens, row.why
    if opens:
        assert "2027-01-02" in row.why


def test_the_rest_of_deep_creek_trail_keeps_its_own_closure():
    area = ra.named_area(
        square(-83.48, 35.42, 0.1), "Great Smoky Mountains National Park", "r9", "", nps=True
    )
    tags = {"highway": "track", "name": "Deep Creek Trail", "surface": "ground", "bicycle": "no"}
    assert ra.nps_closures([(1, tags, [(-83.43, 35.47), (-83.43, 35.48)])], [area]) == []


def test_prince_william_forest_is_a_unit_by_name():
    tags = {"boundary": "national_park", "protect_class": "2", "name": "Prince William Forest Park"}
    assert ra.nps_unit(tags)
    assert not ra.nps_unit({**tags, "name": "Prince William County Park"})
    for name in (
        "Chickamauga and Chattanooga National Military Park",
        "Andersonville National Historic Site",
        "Fort Frederica National Monument",
    ):
        assert ra.nps_unit({"boundary": "protected_area", "name": name}), name


def test_harriet_tubman_is_left_out_until_its_outline_is_checked():
    tags = {
        "boundary": "protected_area",
        "owner": "National Park Service",
        "name": "Harriet Tubman Underground Railroad National Historical Park",
    }
    assert not ra.nps_unit(tags)
    assert ra.nps_unit({**tags, "name": "Monocacy National Battlefield"})


@pytest.mark.parametrize(
    "name",
    [
        "Pinelands National Reserve",
        "Upper Delaware Scenic and Recreational River",
        "Timucuan Ecological & Historic Preserve",
    ],
)
def test_an_outline_of_mostly_other_peoples_land_is_neither_park_service_nor_public(name):
    tags = {"boundary": "protected_area", "operator": "National Park Service", "name": name}
    assert not ra.nps_unit(tags)
    assert not ra.public_land(tags)
    forest = {"boundary": "protected_area", "name": "Wharton State Forest"}
    assert ra.public_land(forest) and not ra.nps_unit(forest)


def test_hiking_route_names_are_read_from_relations():
    from types import SimpleNamespace

    from pipeline import route_relations

    def relation(tags, ways):
        return SimpleNamespace(tags=tags, members=[SimpleNamespace(type="w", ref=w) for w in ways])

    handler = route_relations.RouteRelations()
    handler.relation(relation({"type": "route", "route": "hiking", "name": "Florida Trail"}, [5]))
    handler.relation(relation({"type": "route", "route": "atv"}, [6]))
    routes = route_relations.routes_of(handler)
    assert routes[5].hiking_names == frozenset({"Florida Trail"})
    assert routes[6].orv and not routes[6].hiking


@pytest.mark.parametrize(
    "tags",
    [
        {"highway": "track", "name": "L-28 Interceptor", "ref": "L-28 Interceptor"},
        {"highway": "track", "name": "L-28"},
        {"highway": "track", "name": "Tamiami Levee"},
        {"highway": "track", "operator": "South Florida Water Management District"},
        {"highway": "path", "owner": "SFWMD"},
        {"highway": "track", "man_made": "dyke"},
        {"highway": "track", "embankment": "levee"},
    ],
)
def test_sfwmd_levees_open_in_big_cypress_and_everglades(tags):
    """The owner, 2026-12-13: "Cyclists can follow the levees built and maintained by the
    South Florida Water Management District and used by the Florida Trail"."""
    for where in (IN_BIG_CYPRESS, IN_EVERGLADES):
        m = in_florida(tags, where)
        assert not m.closed and m.why.startswith(ra.WHY_NPS_SFWMD_LEVEE)
        assert ra.SFWMD_LEVEE_SOURCE in m.why and "2026-12-13" in m.why
        assert ra.nps_open_kind(m.why) == "SFWMD levee"
    # Only the Florida parks' table opens them.
    assert judged(tags, IN_CANAL).closed


def test_the_florida_trail_opens_on_a_levee_and_stays_closed_off_it():
    trail = {1: {"Florida Trail"}}
    on_levee = in_florida(
        {"highway": "track", "name": "L-28 Interceptor"}, IN_BIG_CYPRESS, hiking_names=trail
    )
    assert not on_levee.closed
    footpath = in_florida(
        {"highway": "path", "surface": "dirt"}, IN_BIG_CYPRESS, hiking_names=trail
    )
    assert footpath.closed


# --- the PR 1699 review ---------------------------------------------------------------------


def test_an_ncr_public_road_never_opens_the_trail_beside_it():
    """A path along Beach Drive lies within the match distance of the road's line: the road's
    "open to public" is not the path's (PR 1699 review)."""
    from pipeline import nps_roads

    road_line = {
        "id": "beach",
        "open": "Yes",
        "status": "Existing",
        # About 8 m north of the path.
        "coordinates": _line((-77.2410, 38.97007), (-77.2290, 38.97007)),
    }
    roads = nps_roads.from_rows([road_line])
    along = [(-77.2400, 38.9700), (-77.2300, 38.9700)]
    path = {"highway": "path", "surface": "dirt"}
    ncr = nps_roads.match([(1, along)], roads)
    assert ncr == {1: ra.NCR_PUBLIC}
    m = judged(path, along, ncr=ncr)
    assert m.closed and m.why == ra.WHY_NPS
    for highway in ("bridleway", "footway", "pedestrian"):
        m = judged({"highway": highway, "surface": "dirt"}, along, ncr=ncr)
        assert m.closed, highway
    # The road itself, or a service road or track, still opens.
    for tags in (GATED_GRAVEL, {"highway": "track", "surface": "dirt"}):
        assert not judged(tags, along, ncr=ncr).closed
    # "Yes Pedestrians and Bicycles" and "not public" read as before on a trail.
    assert not judged(path, along, ncr={1: ra.NCR_BIKES}).closed
    assert judged(path, along, ncr={1: ra.NCR_NOT_PUBLIC}).why == ra.WHY_NPS_NCR_NOT_PUBLIC


def test_a_grade1_track_with_no_surface_is_paved_and_not_judged():
    assert judged({"highway": "track", "tracktype": "grade1"}) is None
    assert judged({"highway": "track", "tracktype": "grade1", "surface": "gravel"}).closed
    assert judged({"highway": "track", "tracktype": "grade2"}).closed
    assert judged({"highway": "track"}).closed


WILDERNESS = ra.named_area(
    square(-78.48, 38.44, 0.12), "Shenandoah Wilderness", "r20", "", nps=True
)


def test_an_overlapping_wilderness_does_not_hide_shenandoahs_rule():
    """ "Shenandoah Wilderness" is its own unit over much of the park; whichever holds more of
    a way, Shenandoah's table applies to it (PR 1699 review)."""
    areas = [WILDERNESS, BIG_MEADOWS]
    # Wholly in both; the wilderness, larger, is listed first.
    gravel_road = {"highway": "unclassified", "surface": "gravel"}
    coords = [(GATE[0] - 0.005, GATE[1] - 0.005), (GATE[0] - 0.01, GATE[1] - 0.01)]
    [m] = ra.nps_closures([(1, gravel_road, coords)], areas)
    assert m.closed and m.why == ra.WHY_NPS_UNPAVED_ROAD
    # The Rapidan's first mile still opens by the park's table.
    near = [GATE, (GATE[0] - 0.004, GATE[1] - 0.004)]
    [m] = ra.nps_closures([(1, RAPIDAN, near)], areas)
    assert not m.closed and m.why.startswith(ra.WHY_NPS_PARK_ROUTE)
    # Mostly in the wilderness alone, partly in the park: the park's rule still applies.
    edge = [(-78.475, 38.47), (-78.465, 38.47)]  # 0.005 deg in the wilderness only, 0.005 in both
    [m] = ra.nps_closures([(1, gravel_road, edge)], areas)
    assert m.closed and m.why == ra.WHY_NPS_UNPAVED_ROAD


APPALACHIAN = ra.named_area(
    square(-77.80, 39.30), "Appalachian National Scenic Trail", "r11347424", "", nps=True
)
IN_AT = inside(APPALACHIAN)


def test_the_appalachian_trail_corridor_judges_only_the_trail():
    """The corridor crosses state park and national forest land the owner said must not be
    affected: only the trail itself is the Service's there (PR 1699 review)."""
    parks = [APPALACHIAN, SHENANDOAH]
    fire_road = {"highway": "track", "surface": "gravel", "name": "Gathland Fire Road"}
    assert ra.nps_closures([(1, fire_road, IN_AT)], parks) == []
    assert ra.nps_closures([(1, {"highway": "path"}, IN_AT)], parks) == []
    [m] = ra.nps_closures([(1, {"highway": "path", "name": "Appalachian Trail"}, IN_AT)], parks)
    assert m.closed and m.installation == "Appalachian National Scenic Trail"
    [m] = ra.nps_closures(
        [(1, {"highway": "path"}, IN_AT)], parks, hiking_names={1: {"Appalachian Trail"}}
    )
    assert m.closed
    # Inside another unit the corridor changes nothing: Shenandoah's rule judges every way.
    both = [
        APPALACHIAN,
        SHENANDOAH,
        ra.named_area(
            square(-78.40, 38.55), "Appalachian National Scenic Trail", "r2b", "", nps=True
        ),
    ]
    [m] = ra.nps_closures([(1, fire_road, IN_SHENANDOAH)], both)
    assert m.closed and m.installation == "Shenandoah National Park"


def test_the_rebuild_refuses_without_the_ncr_file_unless_allowed(tmp_path):
    import inspect
    import json

    from config import procrastinate
    from pipeline import nps_roads
    from pipeline.run import ReferenceData, ReferenceDataMissing

    for name, body in (("urban-areas.json", []), ("crossings.json", []), ("volume.json", [])):
        (tmp_path / name).write_text(json.dumps(body))
    with pytest.raises(ReferenceDataMissing, match="RM_ALLOW_NO_NCR=1"):
        ReferenceData.load(tmp_path, require_ncr_roads=True)
    # Not required (RM_ALLOW_NO_NCR, or a test's own rows): a warning only.
    assert ReferenceData.load(tmp_path).ncr_roads.features == ()
    (tmp_path / nps_roads.FILE_NAME).write_text("[]")
    assert ReferenceData.load(tmp_path, require_ncr_roads=True).ncr_roads.features == ()
    source = inspect.getsource(procrastinate)
    assert "require_ncr_roads=not settings.REBUILD_ALLOW_NO_NCR" in source


def test_the_help_text_names_both_levee_parks_and_when_a_road_stays_open():
    import re
    from pathlib import Path

    page = Path(__file__).resolve().parent.parent / "frontend" / "public" / "about" / "routing.html"
    text = " ".join(re.sub(r"<[^>]+>", " ", page.read_text(encoding="utf-8")).split())
    assert "In both Everglades and Big Cypress, the South Florida Water Management" in text
    assert "the road's own map tags must show it open to cars. Otherwise it closes." in text
    assert "unpaved road open to cars stays open" not in text
