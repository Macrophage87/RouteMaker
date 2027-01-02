"""Which climbs are hiking trails (`routemaker.hiking_climbs`; the owner, 2027-01-02). The tags
are the real ways', read from OpenStreetMap on 2027-01-01."""

from __future__ import annotations

import pytest

from routemaker.hiking_climbs import is_hike, unridden
from routemaker.trailaccess import WayRoutes

HIKES = {
    "Moat Mountain Trail": {
        "highway": "path",
        "bicycle": "yes",
        "foot": "designated",
        "mtb:scale": "5",
        "mtb:scale:imba": "4",
        "surface": "dirt",
    },
    "Welch-Dickey Loop": {"highway": "footway", "bicycle": "yes", "foot": "yes"},
    "Equinox Summit Trail": {"highway": "path"},
}
RIDES = {
    "Maple Springs Trail": {"highway": "path", "bicycle": "designated", "surface": "unpaved"},
    "rated singletrack": {"highway": "path", "mtb:scale:imba": "2", "surface": "ground"},
    "crushed stone": {"highway": "path", "surface": "fine_gravel"},
    "paved path": {"highway": "path", "surface": "asphalt"},
    "motorcycle trail": {"highway": "path", "motorcycle": "yes"},
    "forest road": {"highway": "track"},
    "cycleway": {"highway": "cycleway"},
    "road": {"highway": "residential"},
    "sidewalk": {"highway": "footway", "footway": "sidewalk"},
}


@pytest.mark.parametrize("name", HIKES)
def test_a_trail_with_no_sign_of_bikes_is_unridden(name):
    assert unridden(HIKES[name], WayRoutes(hiking=True))


@pytest.mark.parametrize("name", RIDES)
def test_a_way_bikes_ride_is_not(name):
    assert not unridden(RIDES[name])


def test_a_bicycle_or_mountain_bike_route_is_a_sign():
    timber_ridge = {"highway": "path", "bicycle": "yes", "foot": "yes", "surface": "dirt"}
    assert unridden(timber_ridge)
    assert not unridden(timber_ridge, WayRoutes(bicycle_networks=frozenset({"rcn"})))
    assert not unridden(timber_ridge, WayRoutes(mtb=True))


def test_only_a_steep_climb_mostly_on_such_trails_is_a_hike():
    assert is_hike(11.9, 1.0)
    assert is_hike(10.0, 0.51)
    assert not is_hike(9.9, 1.0)
    assert not is_hike(20.0, 0.5)
