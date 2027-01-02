"""Location-dependent checks at places spread over the map: city, suburb and country, in DC,
Maryland, Virginia and West Virginia (the owner, 2026-11-04), and a few places outside it."""

from __future__ import annotations

import pytest
from places import INSIDE, OUTSIDE, params

from core import accounts, report_log, routing, street_photo, weather
from core.api import RouteIn
from routemaker import state_law


def test_the_places_cover_every_setting_and_state() -> None:
    settings_seen = {p["setting"] for p in INSIDE}
    states = {p["names"]["state"] for p in INSIDE}
    assert settings_seen == {"urban", "suburban", "rural"}
    assert {"District of Columbia", "Maryland", "Virginia", "West Virginia"} <= states
    for setting in settings_seen:
        assert sum(p["setting"] == setting for p in INSIDE) >= 4, setting


@pytest.mark.parametrize("place", params(INSIDE))
def test_a_place_inside_the_map_is_covered_everywhere_it_is_asked(place) -> None:
    lon, lat = place["lon"], place["lat"]
    assert accounts._inside(lon, lat)
    assert street_photo.in_area(lon, lat)
    assert weather.inside_coverage([[lon, lat, 0]]) == [[lon, lat, 0]]
    RouteIn(points=[[lon, lat], [lon + 0.01, lat + 0.01]], preset="default")


@pytest.mark.parametrize("place", params(OUTSIDE))
def test_a_place_outside_the_map_is_refused_everywhere_it_is_asked(place) -> None:
    lon, lat = place["lon"], place["lat"]
    assert not accounts._inside(lon, lat)
    assert not street_photo.in_area(lon, lat)
    assert weather.inside_coverage([[lon, lat, 0]]) == []
    with pytest.raises(ValueError, match="outside the area this map covers"):
        RouteIn(points=[[lon, lat], [lon + 0.01, lat + 0.01]], preset="default")


@pytest.mark.parametrize("place", params(INSIDE))
def test_the_district_s_own_rules_apply_in_the_district_only(place) -> None:
    """DC's boundary (the 311 log's and the stop-as-yield rule's) is right in and out of town."""
    lon, lat = place["lon"], place["lat"]
    assert report_log.in_dc(lon, lat) is place["dc"]
    assert routing.stop_as_yield(lon, lat) is place["dc"]


def test_every_state_that_lets_riders_yield_at_a_stop_sign_has_its_outline() -> None:
    yields = {code for code, law in state_law.STATE_LAW.items() if law.stop_as_yield}
    assert yields == {"DC", "DE", "SC"}
    assert len(routing._stop_as_yield_states()) == len(yields - {"DC"})


def test_a_stop_sign_is_a_yield_in_delaware_too() -> None:
    # Wilmington, Dover and Rehoboth Beach; then Elkton and Ocean City MD, and Philadelphia.
    for lon, lat in ((-75.5466, 39.7459), (-75.5244, 39.1582), (-75.0760, 38.7209)):
        assert routing.stop_as_yield(lon, lat), (lon, lat)
    for lon, lat in ((-75.8333, 39.6068), (-75.0849, 38.3365), (-75.1652, 39.9526)):
        assert not routing.stop_as_yield(lon, lat), (lon, lat)


def test_a_stop_sign_is_a_yield_in_south_carolina_but_not_beside_it() -> None:
    # Charleston, Columbia and Greenville; then Charlotte, Savannah, Augusta and Wilmington NC.
    for lon, lat in ((-79.9353, 32.7810), (-81.0348, 34.0007), (-82.3985, 34.8507)):
        assert routing.stop_as_yield(lon, lat), (lon, lat)
    for lon, lat in (
        (-80.8431, 35.2271),
        (-81.0912, 32.0767),
        (-81.9660, 33.4735),
        (-77.9447, 34.2257),
    ):
        assert not routing.stop_as_yield(lon, lat), (lon, lat)


@pytest.mark.parametrize("place", params(INSIDE))
def test_a_problem_report_goes_to_the_place_s_own_311(place) -> None:
    names = place["names"]
    found = report_log.jurisdiction(names["state"], names["county"], names["city"])
    assert found == place["report311"]
