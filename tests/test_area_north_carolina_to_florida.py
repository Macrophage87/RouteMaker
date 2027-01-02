"""North Carolina to Florida in three areas, each off until its map is built, and Southwest
Florida, which joins the home map with the last. Drawn by scripts/areas/draw_south_outlines.py."""

from __future__ import annotations

import json
import math

import pytest
from pydantic import ValidationError
from shapely.geometry import LineString, Point, box, shape
from shapely.ops import unary_union
from test_area_pennsylvania_to_maine import PARTS as NORTH
from test_area_virginia_wv_delmarva import AREAS, HOME, area_file, outline_of
from test_area_virginia_wv_delmarva import JOINED as EARLIER

from config import settings as configured
from core.api import RouteIn
from pipeline import preflight, source
from routemaker import coverage, state_law
from routemaker.geo import area_projection, haversine_lonlat

PARTS = ("carolinas", "georgia", "florida")
SWFL = "southwest-florida"
# The shortest list the preflight takes with all three (docs/OPERATIONS.md, "Joined areas: North
# Carolina to Florida").
TRIAL = ("dc-baltimore", "virginia", "virginia-rest", "carolinas", "georgia", SWFL, "florida")
TODAY = ("dc-baltimore", *EARLIER, "pennsylvania-south-jersey", SWFL)

INSIDE = {
    "carolinas": {
        "Raleigh": (-78.6382, 35.7796),
        "Charlotte": (-80.8431, 35.2271),
        "Asheville": (-82.5515, 35.5951),
        "Murphy NC": (-84.0344, 35.0876),
        "Kill Devil Hills": (-75.6713, 36.0307),
        "Hatteras": (-75.6900, 35.2193),
        "Ocracoke": (-75.9877, 35.1146),
        "Knotts Island": (-75.9260, 36.5160),
        "Bald Head Island": (-77.9980, 33.8640),
        "Columbia SC": (-81.0348, 34.0007),
        "Charleston SC": (-79.9311, 32.7765),
        "Greenville SC": (-82.3940, 34.8526),
        "Hilton Head SC": (-80.7526, 32.2163),
    },
    "georgia": {
        "Atlanta": (-84.3880, 33.7490),
        "Savannah": (-81.0998, 32.0809),
        "Brunswick": (-81.4915, 31.1499),
        "Columbus": (-84.9877, 32.4610),
        "Augusta, west side": (-82.0800, 33.4700),  # downtown is in the Carolinas' 2 km
        "Rossville": (-85.2860, 34.9830),
        "Sapelo Island": (-81.2640, 31.4270),
        "Cumberland Island": (-81.4500, 30.8500),
    },
    "florida": {
        "Miami": (-80.1918, 25.7617),
        "Key West": (-81.7800, 24.5551),
        "Pensacola": (-87.2169, 30.4213),
        "Jacksonville": (-81.6557, 30.3322),
        "Tallahassee": (-84.2807, 30.4383),
        "Orlando": (-81.3789, 28.5384),
        "Tampa": (-82.4572, 27.9506),
        "Mayport": (-81.4290, 30.3930),
    },
}
# Just over the line. The 2 km each outline runs past the state line takes in downtown Bristol TN
# (virginia-rest's) and downtown Phenix City AL, half a mile from Georgia, so those two are their
# far sides.
OUTSIDE = {
    "Chattanooga TN": (-85.3097, 35.0456),
    "Bristol TN, south side": (-82.2000, 36.5500),
    "Johnson City TN": (-82.3535, 36.3134),
    "Phenix City AL, west side": (-85.0500, 32.4700),
    "Dothan AL": (-85.3905, 31.2232),
    "Mobile AL": (-88.0399, 30.6954),
    "Nassau": (-77.3554, 25.0480),
}


def swfl_outline():
    return shape(json.loads((AREAS / f"{SWFL}-outline.geojson").read_text())["geometry"])


def outline(name: str):
    return swfl_outline() if name == SWFL else outline_of(name)


def serve(settings, names) -> None:
    """RM_COVERAGE_AREAS with these names."""
    settings.COVERAGE_AREAS, settings.COVERAGE_JOINED = configured._areas_named(names)


def test_each_place_is_in_its_areas_outline_alone_and_the_neighbours_are_in_none() -> None:
    outlines = {n: outline(n) for n in (*EARLIER, *NORTH, *PARTS, SWFL)}
    for name, places in INSIDE.items():
        for label, place in places.items():
            assert [n for n, o in outlines.items() if o.contains(Point(*place))] == [name], label
            assert any(box(*b).contains(Point(*place)) for b in area_file(name)["boxes"]), label
    for label, place in OUTSIDE.items():
        assert not any(o.contains(Point(*place)) for o in outlines.values()), label


def test_each_part_fits_the_ones_before_it() -> None:
    """No overlap (the clip is even-odd), a shared edge with the ground before it, no hole in the
    boxes the app draws, and an outline inside its own boxes, as the preflight asks."""
    names = ["virginia", "virginia-rest"]
    for part in PARTS:
        before = unary_union([box(*HOME), *(outline(n) for n in (*names, SWFL))])
        own = outline(part)
        assert own.is_valid and len(own.geoms) == 1
        assert own.intersection(before).area < 1e-7, part
        assert own.boundary.intersection(before.boundary).length > 1, part
        boxes = unary_union([box(*b) for b in area_file(part)["boxes"]])
        assert boxes.buffer(preflight.BOX_SLACK_DEG).covers(own), part
        names.append(part)
    ground = [box(*HOME), box(*configured.SOUTHWEST_FLORIDA_BBOX)]
    ground += [box(*b) for n in names for b in area_file(n)["boxes"]]
    whole = unary_union(ground)
    assert whole.geom_type == "Polygon" and not whole.interiors


def test_florida_and_the_southwest_share_their_whole_edge() -> None:
    """The southwest keeps its box; Florida is cut around it."""
    southwest = swfl_outline()
    assert southwest.symmetric_difference(box(*configured.SOUTHWEST_FLORIDA_BBOX)).area < 1e-7
    both = unary_union([southwest, outline("florida")])
    assert both.geom_type == "Polygon" and not both.interiors


def test_the_shortest_list_passes_and_a_missing_neighbour_is_refused(settings) -> None:
    serve(settings, TRIAL)
    preflight.check_areas()
    for left_out in TRIAL[1:-1]:
        serve(settings, [n for n in TRIAL if n != left_out])
        with pytest.raises(preflight.Refused, match=left_out):
            preflight.check_areas()
    for count in (4, 5):  # the Carolinas alone, then with Georgia
        serve(settings, TRIAL[:count])
        preflight.check_areas()
    serve(settings, ("dc-baltimore", *EARLIER, *NORTH, *PARTS, SWFL))
    preflight.check_areas()


@pytest.mark.parametrize(
    "ends",
    [
        [(-75.702, 35.208), (-75.75, 35.215), (-75.77, 35.19)],  # Hatteras to Ocracoke
        [(-76.310, 35.018), (-75.988, 35.116)],  # Cedar Island to Ocracoke
        [(-76.229, 35.388), (-75.988, 35.116)],  # Swan Quarter to Ocracoke
        [(-76.013, 36.450), (-75.915, 36.480)],  # Currituck to Knotts Island
        [(-77.948, 33.960), (-77.941, 33.962)],  # Southport to Fort Fisher
        [(-76.814, 34.938), (-76.806, 34.966)],  # Cherry Branch to Minnesott Beach
        [(-76.749, 35.377), (-76.741, 35.402)],  # Aurora to Bayview
        [(-78.009, 33.917), (-78.000, 33.870)],  # Southport to Bald Head Island
        [(-81.439, 30.394), (-81.433, 30.398)],  # the St. Johns River, at Mayport
        [(-81.363, 31.453), (-81.285, 31.418)],  # Meridian to Sapelo Island
        [(-81.548, 30.722), (-81.472, 30.765)],  # St. Marys to Cumberland Island
        [(-82.44, 24.63), (-81.81, 24.56)],  # the Dry Tortugas side of Key West
        [(-80.39, 25.18), (-81.09, 24.71), (-81.78, 24.56)],  # the Keys
    ],
)
def test_a_ferrys_water_is_inside(ends) -> None:
    """The clip drops a way with no node inside, so a crossing in two ways would break."""
    ground = unary_union([box(*HOME), *(outline(n) for n in (*EARLIER, *PARTS, SWFL))])
    assert ground.buffer(1e-5).covers(LineString(ends))


def test_the_parts_download_their_states() -> None:
    assert {p: source.AREA_STATES[p] for p in PARTS} == {
        "carolinas": ("NC", "SC"),
        "georgia": ("GA",),
        "florida": ("FL",),
    }
    for part in PARTS:
        assert list(source.AREA_STATES[part]) == area_file(part)["states"]
    urls = "".join(source.geofabrik_extracts(PARTS))
    for state in ("north-carolina", "south-carolina", "georgia", "florida"):
        assert f"/north-america/us/{state}-latest.osm.pbf" in urls or f"/{state}/" in urls, state


def test_the_parts_states_have_their_laws() -> None:
    assert all(state_law.law(s) for part in PARTS for s in source.AREA_STATES[part])


def test_todays_map_shows_none_of_them(settings) -> None:
    serve(settings, TODAY)
    for places in INSIDE.values():
        for label, place in places.items():
            if coverage.joined_area_of(*place) is None:
                assert not coverage.inside(*place), label
    for place in INSIDE["florida"].values():
        with pytest.raises(ValidationError, match="outside the area this map covers"):
            RouteIn(points=[[-81.795, 26.142], list(place)], preset="default")
    names = coverage.area_names()
    assert not any(configured.JOINED_AREA_LABELS[p] in names for p in PARTS)


def test_southwest_florida_is_an_island_until_florida_is_on(settings) -> None:
    naples, washington = (-81.795, 26.142), (-77.0365, 38.8977)
    serve(settings, TODAY)
    assert coverage.area_of(*naples) == SWFL
    assert not coverage.one_area([naples, washington])
    serve(settings, [n for n in TRIAL if n != "florida"])
    assert coverage.area_of(*naples) == SWFL


def test_southwest_florida_is_part_of_the_home_map_with_florida(settings) -> None:
    serve(settings, TRIAL)
    trip = [(-77.0365, 38.8977), (-81.795, 26.142), (-80.1918, 25.7617)]
    assert {coverage.area_of(*p) for p in trip} == {coverage.HOME}
    assert coverage.one_area(trip)
    assert coverage.joined_area_of(-81.795, 26.142) == SWFL
    assert SWFL not in settings.COVERAGE_AREAS
    for part, places in INSIDE.items():
        for label, place in places.items():
            assert coverage.joined_area_of(*place) == part, label
    RouteIn(points=[[-81.795, 26.142], [-80.1918, 25.7617]], preset="default")


def test_the_wilderness_file_covers_the_parts(settings) -> None:
    serve(settings, TRIAL)
    preflight.check_wilderness()


def test_lengths_hold_from_the_keys_to_maryland(settings) -> None:
    """The build's one flat projection, with the trial list's areas on."""
    serve(settings, TRIAL)
    xy = area_projection()
    for lon in (-87.6, -81.4, -75.3):
        for lat in (24.5, 28.0, 32.0, 36.0, 39.7):
            for b in ((lon + 0.01, lat), (lon, lat + 0.01), (lon + 0.01, lat + 0.01)):
                assert math.dist(xy(lon, lat), xy(*b)) == pytest.approx(
                    haversine_lonlat((lon, lat), b), rel=0.005
                ), (lon, lat, b)
