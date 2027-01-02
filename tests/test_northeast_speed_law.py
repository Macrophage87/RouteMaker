"""The northeastern and southeastern states' speed laws and the cities with a law of their own (map
growth, 2026-12-24 and 2027-01-02): figures as read on each legislature's site (docs/SOURCES.md)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from shapely.geometry import shape

from pipeline import chunks, states
from routemaker import state_law
from routemaker.stress import classify, quiet_residential_applies, statutory_default_mph

# {state: (town, elsewhere, elsewhere on a divided road, residential, minor, major)}
FIGURES = {
    "NJ": (25, 50, 50, 25, 25, 35),
    "NY": (30, 55, 55, 25, 30, 35),
    "CT": (30, 55, 55, 25, 30, 35),
    "RI": (25, 50, 50, 25, 25, 35),
    "MA": (30, 40, 50, 30, 30, 35),
    "VT": (30, 50, 50, 25, 30, 35),
    "NH": (30, 55, 55, 30, 30, 35),
    "ME": (25, 45, 45, 25, 25, 35),
    "NC": (35, 55, 55, 25, 35, 35),
    "SC": (30, 55, 55, 30, 30, 35),
    "GA": (30, 55, 55, 30, 30, 35),
    "FL": (30, 55, 55, 30, 30, 35),
}


@pytest.mark.parametrize("state", FIGURES)
def test_each_states_figures(state) -> None:
    town, other, other_divided, residential, minor, major = FIGURES[state]
    assert statutory_default_mph({}, state, urban=True, divided=False) == town
    assert statutory_default_mph({}, state, urban=False, divided=False) == other
    assert statutory_default_mph({}, state, urban=False, divided=True) == other_divided
    table = state_law.law(state).urban_default_mph
    assert (table["residential"], table["tertiary"], table["primary"]) == (
        residential,
        minor,
        major,
    )
    assert state_law.law(state).source
    assert not quiet_residential_applies(state), "the owner's call"


RURAL_ROADS = [
    {"highway": highway, **surface, **lanes}
    for highway in ("residential", "unclassified", "tertiary", "secondary", "track")
    for surface in ({}, {"surface": "gravel"}, {"surface": "dirt"})
    for lanes in ({}, {"lanes": "1"})
]


@pytest.mark.parametrize("state", FIGURES)
def test_a_default_speed_raises_no_rural_road(state) -> None:
    """The owner, 2026-10-13: "We shouldn't overrate sparsely used rural roads". A gravel or
    quiet country road rates as the same road does in Maryland and West Virginia."""
    for tags in RURAL_ROADS:
        for aadt in (None, 200):
            here = classify(tags, aadt=aadt, urban=False, jurisdiction=state)
            for today in ("MD", "WV"):
                there = classify(tags, aadt=aadt, urban=False, jurisdiction=today)
                assert (here.tier, here.half, here.rule) == (there.tier, there.half, there.rule)


def test_the_state_codes_are_every_state_and_the_district() -> None:
    assert state_law.US_STATE_CODES == set(chunks.STATE_FIPS) - {"PR"}
    assert set(state_law.STATE_LAW) <= state_law.US_STATE_CODES


def test_unpaved_roads_and_sidewalks_in_the_southeast() -> None:
    gravel = {"highway": "unclassified", "surface": "gravel"}
    for state, mph in (("NC", 55), ("SC", 40), ("GA", 35), ("FL", 55)):
        assert statutory_default_mph(gravel, state, urban=False, divided=False) == mph, state
    barred = {"NC": False, "SC": False, "SC-CHS": True, "GA": True, "FL": False}
    assert {code: state_law.law(code).no_riding_sidewalks for code in barred} == barred


# --- Cities ---------------------------------------------------------------------------------


def _way(way_id, lon, lat):
    return SimpleNamespace(osm_id=way_id, coordinates=[(lon, lat)] * 3)


def test_every_city_has_a_state_and_an_outline() -> None:
    features = json.loads(states.PLACE_OUTLINES.read_text())["features"]
    assert {f["properties"]["code"] for f in features} == set(state_law.PLACE_LAW)
    for code, law in state_law.PLACE_LAW.items():
        assert law.place_in in state_law.STATE_LAW and code.startswith(f"{law.place_in}-")
        assert not law.quiet_residential
    assert all(shape(f["geometry"]).is_valid for f in features)


def test_ways_are_placed_in_their_city_among_its_own_states_ways() -> None:
    ways = [
        _way(1, -73.985, 40.748),  # Midtown Manhattan
        _way(2, -73.9969, 40.7058),  # the Brooklyn Bridge, over the river
        _way(3, -73.898, 40.931),  # Yonkers
        _way(4, -74.0776, 40.7282),  # Jersey City
        _way(5, -71.0589, 42.3601),  # Boston
        _way(6, -71.1097, 42.3736),  # Cambridge
        _way(7, -73.985, 40.748),  # placed in New Jersey, on the line
        _way(8, -75.1635, 39.9526),  # Philadelphia
        _way(9, -75.2587, 39.9612),  # Upper Darby
        _way(10, -76.6122, 39.2904),  # Baltimore
        _way(11, -76.6019, 39.4015),  # Towson
        _way(12, -79.9353, 32.7810),  # King Street, Charleston
        _way(13, -79.9748, 32.8546),  # North Charleston
        _way(14, -79.8626, 32.7941),  # Mount Pleasant
    ]
    state_of = {
        1: "NY",
        2: "NY",
        3: "NY",
        4: "NJ",
        5: "MA",
        6: "MA",
        7: "NJ",
        8: "PA",
        9: "PA",
        10: "MD",
        11: "MD",
        12: "SC",
        13: "SC",
        14: "SC",
    }
    assert states.way_places(ways, state_of) == {
        1: "NY-NYC",
        2: "NY-NYC",
        5: "MA-BOS",
        8: "PA-PHL",
        10: "MD-BAL",
        12: "SC-CHS",
    }


def test_a_map_with_neither_state_reads_no_outline(tmp_path) -> None:
    ways = [_way(1, -77.03, 38.9)]
    assert states.way_places(ways, {1: "DC"}, tmp_path / "absent.geojson") == {}


def test_an_unposted_new_york_city_street_reads_25_whatever_its_class() -> None:
    for highway in ("residential", "tertiary", "secondary", "primary", "trunk"):
        tags = {"highway": highway}
        city = classify(tags, urban=True, jurisdiction="NY-NYC")
        posted = classify({**tags, "maxspeed": "25 mph"}, urban=True, jurisdiction="NY-NYC")
        assert (city.tier, city.default_speed_mph) == (posted.tier, 25.0), highway
        # A tag naming the state as the limit's basis leaves the street the city's.
        named = {**tags, "maxspeed:type": "US-NY:urban"}
        assert classify(named, urban=True, jurisdiction="NY-NYC").default_speed_mph == 25.0
    signed = classify({"highway": "primary", "maxspeed": "40 mph"}, jurisdiction="NY-NYC")
    assert signed.default_speed_mph is None, "a posted limit outranks the city's default"


@pytest.mark.parametrize("city", state_law.PLACE_LAW)
def test_a_citys_default_raises_no_driveway_alley_or_track(city) -> None:
    for tags in (
        {"highway": "service"},
        {"highway": "service", "service": "alley"},
        {"highway": "living_street"},
        {"highway": "track", "surface": "gravel"},
    ):
        here = classify(tags, urban=True, jurisdiction=city)
        state = classify(tags, urban=True, jurisdiction=state_law.PLACE_LAW[city].place_in)
        assert (here.tier, here.half) == (state.tier, state.half), tags


@pytest.mark.parametrize("highway", ["residential", "tertiary", "primary", "trunk", "service"])
@pytest.mark.parametrize("city", ["PA-PHL", "MD-BAL", "SC-CHS"])
def test_a_city_with_only_a_sidewalk_ban_reads_its_states_speeds(city, highway) -> None:
    tags = {"highway": highway}
    assert classify(tags, urban=True, jurisdiction=city) == classify(
        tags, urban=True, jurisdiction=city[:2]
    )


def test_an_unposted_boston_street_reads_25_but_a_trunk_road_does_not() -> None:
    for highway in ("residential", "tertiary", "secondary", "primary"):
        tags = {"highway": highway}
        city = classify(tags, urban=True, jurisdiction="MA-BOS")
        assert city.tier == classify({**tags, "maxspeed": "25 mph"}, urban=True).tier, highway
    trunk = {"highway": "trunk"}
    assert (
        classify(trunk, urban=True, jurisdiction="MA-BOS").rule
        == classify(trunk, urban=True, jurisdiction="MA").rule
    )
