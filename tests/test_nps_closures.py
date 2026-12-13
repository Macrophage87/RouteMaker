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
        # Its trails, paved or not.
        {"highway": "path", "surface": "dirt", "name": "Appalachian Trail"},
        {"highway": "path"},
        {"highway": "footway", "surface": "asphalt"},
        {"highway": "footway", "footway": "sidewalk"},
        {"highway": "bridleway"},
        {"highway": "pedestrian", "surface": "paving_stones"},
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
    """Shenandoah's rule closes unpaved roads open to cars too (`NPS_NO_UNPAVED_ROADS`);
    elsewhere 4.30(a) leaves them open."""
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


def test_rapidan_fire_road_stays_open_only_if_tagged_for_bicycles():
    rapidan = {"highway": "track", "name": "Rapidan Fire Road", "surface": "gravel"}
    assert judged(rapidan).closed
    m = judged({**rapidan, "bicycle": "yes"})
    assert not m.closed and m.why == ra.WHY_NPS_TAGGED_OPEN


def test_a_parking_areas_aisle_stays_open_gravel_or_not():
    aisle = {"highway": "service", "service": "parking_aisle", "surface": "gravel"}
    m = judged(aisle)
    assert not m.closed and m.why == ra.WHY_NPS_PARKING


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
    assert tc.ORDER[:6] == (
        ra.MILITARY_NO_BICYCLE,
        ra.SECURED_NO_BICYCLE,
        ra.WORKS_NO_BICYCLE,
        ra.GOLF_NO_BICYCLE,
        ra.NPS_NO_BICYCLE,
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
