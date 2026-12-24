"""The build's flat distances on a map from the North Carolina line to northern Maine
(`geo.area_projection`): one projection for the joined area, true at both ends."""

from __future__ import annotations

import math

import pytest

from pipeline.jurisdiction import _METRES_TO_DEGREES
from routemaker import facility, sidewalks
from routemaker.geo import EARTH_RADIUS_M, area_projection, haversine_lonlat

SOUTH, NORTH, WEST, EAST = 36.5, 47.5, -84.0, -67.0
LATS = [SOUTH + 0.5 * i for i in range(23)]
LONS = (WEST, -75.5, EAST)


@pytest.fixture
def tall(settings):
    settings.COVERAGE_JOINED = {"tall": {"boxes": ((WEST, SOUTH, EAST, NORTH),)}}


def offset(lon: float, lat: float, east: float, north: float) -> tuple[float, float]:
    """The point some metres east and north."""
    return (
        lon + math.degrees(east / (EARTH_RADIUS_M * math.cos(math.radians(lat)))),
        lat + math.degrees(north / EARTH_RADIUS_M),
    )


def test_distances_are_true_everywhere_and_in_every_direction(tall) -> None:
    xy = area_projection()
    for lat in LATS:
        for lon in LONS:
            for east, north in ((30, 0), (0, 30), (3000, 0), (0, 3000), (2000, 2000)):
                a, b = (lon, lat), offset(lon, lat, east, north)
                assert math.dist(xy(*a), xy(*b)) == pytest.approx(
                    haversine_lonlat(a, b), rel=0.003
                ), (lon, lat, east, north)


def test_angles_between_roads_are_true_everywhere(tall) -> None:
    xy = area_projection()
    for lat in LATS:
        for lon in LONS:
            x, y = xy(lon, lat)
            heading = {}
            for angle in (0, 45, 90, 135):
                turn = math.radians(angle)
                px, py = xy(*offset(lon, lat, 30 * math.sin(turn), 30 * math.cos(turn)))
                heading[angle] = math.degrees(math.atan2(px - x, py - y))
            for angle in (45, 90, 135):
                assert heading[angle] - heading[0] == pytest.approx(angle, abs=0.05), (lon, lat)


def test_no_seam_from_one_end_to_the_other(tall) -> None:
    """Steps of about 11 m up the map: each the same length to the projection's own error."""
    xy = area_projection()
    for lon in LONS:
        points = [xy(lon, SOUTH + i * 1e-4) for i in range(110_001)]
        steps = [math.dist(a, b) for a, b in zip(points, points[1:], strict=False)]
        assert max(steps) / min(steps) < 1.005


def test_florida_beside_the_tall_area_keeps_its_own_projection(tall, settings) -> None:
    florida = settings.SOUTHWEST_FLORIDA_BBOX
    settings.COVERAGE_AREAS = {
        "dc-baltimore": settings.COVERAGE_BBOX,
        "southwest-florida": florida,
    }
    cosine = math.cos(math.radians((florida[1] + florida[3]) / 2))
    x, y = area_projection()(-81.8, 26.3)
    assert x == math.radians(-81.8) * EARTH_RADIUS_M * cosine
    assert y == math.radians(26.3) * EARTH_RADIUS_M


@pytest.mark.parametrize(
    "names",
    [
        (),
        (
            "virginia",
            "western-md-pittsburgh",
            "virginia-rest",
            "west-virginia",
            "maryland-delaware",
        ),
    ],
)
def test_todays_map_is_projected_exactly_as_before(settings, names) -> None:
    from config.settings import _joined_area
    from routemaker import coverage

    settings.COVERAGE_JOINED = {name: _joined_area(name) for name in names}
    _west, south, _east, north = coverage.areas()[coverage.HOME]
    cosine = math.cos(math.radians((south + north) / 2))
    xy = area_projection()
    for lon, lat in ((-77.0365, 38.8977), (-80.2, 36.6), (-79.9, 41.1)):
        assert xy(lon, lat) == (
            math.radians(lon) * EARTH_RADIUS_M * cosine,
            math.radians(lat) * EARTH_RADIUS_M,
        )


@pytest.mark.parametrize("lat", [SOUTH + 0.1, 42.0, NORTH - 0.1])
def test_the_beside_tests_hold_their_metres_at_both_ends(tall, lat) -> None:
    """A north-south walk 29 m from a road is beside it (`BESIDE_M`, 30 m) and one at 31 m is
    not; a path 19 m from a street takes its name (`SIDE_STREET_M`, 20 m), one at 21 m not."""
    assert (sidewalks.BESIDE_M, facility.SIDE_STREET_M) == (30.0, 20.0)

    def line(east: float) -> list[tuple[float, float]]:
        return [offset(-70.0, lat, east, north) for north in (0, 200)]

    road = [(1, line(0))]
    assert sidewalks.beside([(2, line(29)), (3, line(31))], road) == {2}
    street = (1, {"highway": "residential", "name": "Main Street"}, line(0))
    track = {"highway": "cycleway"}
    found = facility.side_streets([street, (2, track, line(19)), (3, track, line(21))])
    assert set(found) == {2}


def test_the_boundary_prefilter_reaches_its_metres_in_northern_maine() -> None:
    """`route_crossings` first looks in degrees: too few of them would drop a true match."""
    degree_of_longitude = math.radians(1) * EARTH_RADIUS_M * math.cos(math.radians(NORTH))
    assert _METRES_TO_DEGREES * degree_of_longitude >= 1.0
