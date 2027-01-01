"""Pennsylvania to Maine in five areas, each off until its map is built: the first is on, and the
other four go on together, in one build (the owner, 2026-12-31). Drawn by
scripts/areas/draw_north_outlines.py."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union
from test_area_virginia_wv_delmarva import HOME, _joined, area_file, outline_of
from test_area_virginia_wv_delmarva import JOINED as EARLIER

from core import closure_agent, transit
from core.api import RouteIn, coverage_geometry
from core.stress_changes import county_name
from pipeline import preflight, source
from routemaker import coverage, state_law

PARTS = (
    "pennsylvania-south-jersey",
    "northern-pennsylvania",
    "new-york-city",
    "new-england",
    "upstate-new-york",
)
INSIDE = {
    "pennsylvania-south-jersey": {
        "Philadelphia": (-75.1636, 39.9524),
        "Trenton NJ": (-74.7670, 40.2204),
        "Atlantic City NJ": (-74.4229, 39.3643),
        "Cape May NJ": (-74.9060, 38.9351),
        "Harrisburg": (-76.8844, 40.2644),
        "Gettysburg": (-77.2311, 39.8309),
        "Altoona": (-78.3947, 40.5187),
        "Johnstown": (-78.9220, 40.3267),
        "Erie": (-80.0851, 42.1292),
    },
    "northern-pennsylvania": {
        "Scranton": (-75.6624, 41.4090),
        "Allentown": (-75.4714, 40.6023),
        "State College": (-77.8600, 40.7934),
        "Phillipsburg NJ": (-75.1902, 40.6937),
        "Williamsport": (-77.0011, 41.2412),
        "Warren": (-79.1450, 41.8439),
        "Milford": (-74.8024, 41.3223),
    },
    "new-york-city": {
        "Manhattan": (-73.9857, 40.7484),
        "Staten Island": (-74.1502, 40.5795),
        "Montauk": (-71.9545, 41.0359),
        "Newark NJ": (-74.1724, 40.7357),
        "Toms River NJ": (-74.1979, 39.9537),
        "White Plains": (-73.7629, 41.0340),
        "Newton NJ": (-74.7527, 41.0581),
    },
    "new-england": {
        "Hartford": (-72.6734, 41.7658),
        "Providence": (-71.4128, 41.8240),
        "Boston": (-71.0589, 42.3601),
        "Nantucket": (-70.0995, 41.2835),
        "Block Island": (-71.5580, 41.1721),
        "Burlington VT": (-73.2121, 44.4759),
        "Concord NH": (-71.5376, 43.2081),
        "Portland ME": (-70.2568, 43.6591),
        "Fort Kent ME": (-68.5895, 47.2510),
        "Eastport ME": (-66.9890, 44.9062),
        "Poughkeepsie NY": (-73.9235, 41.7004),
        "Middletown NY": (-74.4229, 41.4459),
    },
    "upstate-new-york": {
        "Albany": (-73.7562, 42.6526),
        "Buffalo": (-78.8784, 42.8864),
        "Plattsburgh": (-73.4529, 44.6995),
        "Kingston": (-73.9974, 41.9270),
        "Jamestown": (-79.2353, 42.0970),
    },
}
# Towns on the far bank or the far side of the street, all inside or beside a box.
OUTSIDE = {
    "Niagara Falls ON": (-79.0849, 43.0896),
    "Fort Erie ON": (-78.9270, 42.9100),
    "Kingston ON": (-76.4860, 44.2312),
    "Cornwall ON": (-74.7285, 45.0213),
    "Stanstead QC": (-72.0980, 45.0160),
    "Edmundston NB": (-68.3251, 47.3737),
    "St. Stephen NB": (-67.2760, 45.1920),
    "Campobello Island NB": (-66.9400, 44.8800),
    "Conneaut OH": (-80.5542, 41.9476),
}


def test_each_place_is_in_its_areas_outline_alone_and_no_canadian_town_is_in_any() -> None:
    outlines = {name: outline_of(name) for name in (*EARLIER, *PARTS)}
    for name, places in INSIDE.items():
        for label, place in places.items():
            holding = [n for n, o in outlines.items() if o.contains(Point(*place))]
            assert holding == [name], label
            assert any(box(*b).contains(Point(*place)) for b in area_file(name)["boxes"]), label
    for label, place in OUTSIDE.items():
        assert not any(o.contains(Point(*place)) for o in outlines.values()), label


def test_each_part_fits_the_ones_before_it() -> None:
    """No overlap (the clip is even-odd), a shared edge with the ground before it, no hole in
    the boxes the app draws, and an outline inside the boxes, as the preflight asks."""
    names = list(EARLIER)
    for part in PARTS:
        before = unary_union([box(*HOME), *(outline_of(n) for n in names)])
        shape = outline_of(part)
        assert shape.is_valid
        assert shape.intersection(before).area < 1e-7, part
        assert shape.boundary.intersection(before.boundary).length > 1, part
        names.append(part)
        boxes = [box(*HOME), *(box(*b) for n in names for b in area_file(n)["boxes"])]
        ground = unary_union(boxes)
        assert ground.geom_type == "Polygon" and not ground.interiors, part
        own = unary_union([box(*b) for b in area_file(part)["boxes"]])
        assert own.buffer(preflight.BOX_SLACK_DEG).covers(shape), part


def test_a_part_without_one_before_it_is_refused(settings) -> None:
    """Its outline is cut along theirs, so a missing one leaves gaps at the joins."""
    for count in range(len(PARTS) + 1):
        _joined(settings, (*EARLIER, *PARTS[:count]))
        preflight.check_areas()
    _joined(settings, (*EARLIER, "pennsylvania-south-jersey", "new-england"))
    with pytest.raises(
        preflight.Refused,
        match="new-england goes on only after northern-pennsylvania, new-york-city:",
    ):
        preflight.check_areas()
    _joined(settings, ("virginia", "western-md-pittsburgh", "pennsylvania-south-jersey"))
    with pytest.raises(preflight.Refused, match="virginia-rest, west-virginia, maryland-delaware"):
        preflight.check_areas()
    _joined(settings, ("virginia", "maryland-delaware"))  # today's areas are as they were
    preflight.check_areas()


@pytest.mark.parametrize(
    "ends",
    [
        [(-74.96, 38.97), (-75.12, 38.783)],  # Cape May to Lewes
        [(-71.558, 41.172), (-71.516, 41.38)],  # Block Island to Point Judith
        [(-71.94, 41.05), (-71.88, 41.09), (-71.79, 41.09), (-71.60, 41.18)],  # Montauk to there
        [(-70.10, 41.285), (-70.28, 41.65)],  # Nantucket to Hyannis
        [(-71.04, 42.35), (-70.18, 42.05)],  # Boston to Provincetown
        [(-73.17, 41.17), (-73.07, 40.95)],  # Bridgeport to Port Jefferson
    ],
)
def test_a_ferrys_water_is_inside(ends) -> None:
    """The clip drops a way with no node inside, so a crossing in two ways would break."""
    ground = unary_union([box(*HOME), *(outline_of(n) for n in (*EARLIER, *PARTS))])
    assert ground.buffer(1e-5).covers(LineString(ends))


def test_the_parts_download_their_states_each_with_its_law() -> None:
    states = {s for part in PARTS for s in source.AREA_STATES[part]}
    assert states == {"PA", "NJ", "NY", "CT", "RI", "MA", "VT", "NH", "ME"}
    for part in PARTS:
        assert list(source.AREA_STATES[part]) == area_file(part)["states"]
    assert all(state_law.law(s) for s in states)
    assert "/new-hampshire/new-hampshire-latest" in "".join(source.geofabrik_extracts(PARTS))


def test_the_parts_are_served_only_by_name(settings) -> None:
    _joined(settings, ("virginia", "western-md-pittsburgh"))
    # Boxes already served reach over Johnstown; their outlines keep its roads out.
    for label, place in {k: v for d in INSIDE.values() for k, v in d.items()}.items():
        assert (coverage.area_of(*place) is None) == (label != "Johnstown"), label
    _joined(settings, (*EARLIER, *PARTS))
    for part, places in INSIDE.items():
        for label, place in places.items():
            assert coverage.joined_area_of(*place) == part, label


def test_a_release_before_the_new_map_shows_none_of_the_four(settings) -> None:
    """The app can ship first: RM_COVERAGE_AREAS, which the map's install changes, is what turns
    them on."""
    _joined(settings, (*EARLIER, PARTS[0]))
    for part in PARTS[1:]:
        for label, place in INSIDE[part].items():
            assert not coverage.inside(*place), label
            with pytest.raises(ValidationError, match="outside the area this map covers"):
                RouteIn(points=[[-75.1636, 39.9526], list(place)], preset="default")
        assert settings.JOINED_AREA_LABELS[part] not in coverage.area_names()
    off = {sid for sid, area in transit._areas_of().items() if area in PARTS[1:]}
    assert off <= transit.off_map()
    assert not [
        s.key for s in closure_agent.SOURCES if s.map_area in PARTS[1:] and closure_agent.served(s)
    ]


def test_counties_of_one_name_keep_their_states_apart() -> None:
    """The change report's counties: Orange is in New York, Vermont and Virginia."""
    named = [
        county_name({"NAMELSAD": "Orange County", "STATEFP": fips}) for fips in ("36", "50", "51")
    ]
    assert named == ["Orange County, NY", "Orange County, VT", "Orange County, VA"]


def test_the_wilderness_file_covers_the_parts(settings) -> None:
    _joined(settings, (*EARLIER, *PARTS))
    preflight.check_wilderness()


@pytest.mark.parametrize(
    "outside",
    [
        (-75.4714, 40.6023),  # Allentown
        (-75.3705, 40.6259),  # Bethlehem
        (-77.8600, 40.7934),  # State College
        (-77.7780, 40.9135),  # Bellefonte
    ],
)
def test_a_town_the_map_has_no_roads_for_is_refused(settings, outside) -> None:
    """In a box of the area, outside its outline: planned from the nearest road miles away
    until 2026-12-27."""
    _joined(settings, (*EARLIER, "pennsylvania-south-jersey"))
    city_hall = [-75.1636, 39.9526]
    assert coverage.area_of(*outside) == coverage.HOME
    for points in ([list(outside), city_hall], [city_hall, list(outside)]):
        with pytest.raises(ValidationError, match="outside the area this map covers"):
            RouteIn(points=points, preset="default")
    RouteIn(points=[city_hall, [-76.8844, 40.2644]], preset="default")  # Harrisburg
    hop = RouteIn(points=[city_hall, city_hall], preset="novice", novice_hop=[list(outside)] * 2)
    assert hop.novice_hop is None
    geometry = coverage_geometry()
    assert geometry["type"] == "MultiPolygon"
    drawn = unary_union([Polygon(rings[0]) for rings in geometry["coordinates"]])
    assert not drawn.covers(Point(*outside)) and drawn.covers(Point(*city_hall))


def test_every_place_and_ferry_is_inside_once_its_part_is_on(settings) -> None:
    _joined(settings, (*EARLIER, *PARTS))
    assert all(coverage.inside(*p) for places in INSIDE.values() for p in places.values())
    assert coverage.inside(-75.03, 38.86)  # the Cape May ferry, on the water
    assert coverage.inside(-75.25, 39.2)  # Delaware Bay, between the outlines
