"""A plan for ice the search does not read asks the router to price its descents
(`core.ice_router`; the owner, 2026-12-06: "Why wouldn't we just put the penalties in with
all formats?")."""

from __future__ import annotations

import pytest

from core import ice_router, routing
from core.dedodge import encode_polyline6
from routemaker import ice_spots, winter_reports
from routemaker.geo import Point, haversine

STEP_M = 30.0
# A line due north from the Ellipse, about 30 m a point.
DEG = STEP_M / 111_320.0


def _trip(grades, time_s, lon=-77.0365):
    height, heights = 100.0, [100.0]
    for grade in grades:
        height += grade * STEP_M
        heights.append(height)
    coords = [(lon, 38.9 + i * DEG) for i in range(len(grades) + 1)]
    return {
        "legs": [
            {
                "elevation": heights,
                "shape": encode_polyline6(coords),
                "summary": {"length": STEP_M * len(grades) / 1000.0},
            }
        ],
        "summary": {"time": time_s},
    }


def _read(trip):
    return (
        routing.grade_profile(trip),
        [p for leg in trip["legs"] for p in routing.decode_polyline6(leg["shape"])],
    )


STEEP = [0.0] * 10 + [-0.09] * 10 + [0.0] * 10
FLAT = [0.0] * 30


def test_cut_takes_the_part_between_two_distances():
    coords = [(-77.0, 38.9 + i * DEG) for i in range(11)]
    part = ice_router.cut(coords, 45.0, 135.0)
    length = sum(haversine(Point(*a), Point(*b)) for a, b in zip(part, part[1:], strict=False))
    assert abs(length - 90.0) < 1.0
    assert ice_router.cut(coords, 500.0, 600.0) == []


def test_each_descent_is_a_line_on_the_routes_own_shape_with_the_levels_factor():
    trip = _trip(STEEP, 200.0)
    profile, coords = _read(trip)
    found = ice_spots.descents(profile)
    factor = ice_router.factor(ice_spots.scale(ice_spots.LIKELY))
    sent = ice_router.lines(coords, found, factor, encode_polyline6)
    assert len(sent) == 1 and sent[0]["factor"] == 3.0
    line = routing.decode_polyline6(sent[0]["shape"])
    assert all(abs(lon - -77.0365) < 1e-6 for lon, _lat in line)
    assert 38.9 + 8 * DEG < line[0][1] and line[-1][1] < 38.9 + 22 * DEG


def test_the_factor_grows_with_how_likely_the_ice_is_and_is_nothing_without_it():
    factors = [
        ice_router.factor(ice_spots.scale(level))
        for level in (None, "possible", "likely", "expected")
    ]
    assert factors == [1.0, 2.0, 3.0, 5.0]


def test_a_reported_spot_is_a_line_either_side_of_it_and_a_bridge_is_not_sent():
    priced = winter_reports.Priced(-77.0365, 38.9 + 15 * DEG, 600.0, 3, 0)
    _profile, coords = _read(_trip(FLAT, 200.0))
    found = ice_spots.reported(coords, (priced,)) + [ice_spots.Spot(ice_spots.BRIDGE, 100.0, 300.0)]
    sent = ice_router.lines(coords, found, 3.0, encode_polyline6)
    assert len(sent) == 1
    line = routing.decode_polyline6(sent[0]["shape"])
    length = sum(haversine(Point(*a), Point(*b)) for a, b in zip(line, line[1:], strict=False))
    assert abs(length - 2 * ice_router.REPORT_HALF_M) < 2.0


def test_an_answer_that_still_rides_a_line_pays_the_ice_once_not_twice():
    """Review 2026-12-06: the router's cost already carried the line's factor, and the
    search priced the ice again."""
    coords = [(-77.0365, 38.9 + i * DEG) for i in range(11)]  # 300 m north
    sent = [coords[2:6]]  # 90 m of it sent at factor 3
    assert ice_router.ridden_m(coords, sent) == pytest.approx(90.0, abs=2.0)
    assert ice_router.ridden_m(coords, [[(-77.03, 38.9), (-77.03, 38.91)]]) == 0.0
    trip = {
        "legs": [{"shape": encode_polyline6(coords)}],
        "summary": {"time": 60.0, "cost": 600.0},
    }
    plain = ice_router.without_factors(trip, sent, 3.0, 1.0)
    assert plain["summary"]["cost"] == pytest.approx(600.0 - 2 * 90.0, abs=5.0)
    assert trip["summary"]["cost"] == 600.0, "the answer itself is left as it was"
    assert ice_router.without_factors(trip, [], 3.0, 1.0) is trip
    # Never dearer than the router said, where its cost was below its time.
    cheap = {**trip, "summary": {"time": 60.0, "cost": 50.0}}
    assert ice_router.without_factors(cheap, sent, 3.0, 1.0)["summary"]["cost"] == 50.0


def test_a_long_rides_shape_is_matched_to_its_lines_quickly():
    """Review of PR #1554: every step against every line took 7 s on a long ride."""
    import time

    coords = [(-77.0365 + (i // 1000) * 0.01, 38.9 + (i % 1000) * DEG) for i in range(20_000)]
    sent = [[(-76.5 + k * 0.001, 39.5 + j * DEG) for j in range(40)] for k in range(20)]
    started = time.perf_counter()
    assert ice_router.ridden_m(coords, sent) == 0.0
    assert time.perf_counter() - started < 1.0
