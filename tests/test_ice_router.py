"""A plan for ice the search does not read asks the router to price its descents
(`core.ice_router`; the owner, 2026-12-06: "Why wouldn't we just put the penalties in with
all formats?")."""

from __future__ import annotations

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


def test_a_flatter_answer_is_taken_and_the_descent_was_the_line_sent():
    sent = []

    def ask(lines):
        sent.extend(lines)
        return _trip(FLAT, 260.0, lon=-77.04)

    trip, info = ice_router.reroute(_trip(STEEP, 200.0), ice_spots.LIKELY, (), ask, _read)
    assert info["taken"] and trip["summary"]["time"] == 260.0
    assert len(sent) == 1 and sent[0]["factor"] == ice_router.FACTORS[ice_spots.LIKELY]
    line = routing.decode_polyline6(sent[0]["shape"])
    # The line lies on the route's own shape, on its descent.
    assert all(abs(lon - -77.0365) < 1e-6 for lon, _lat in line)
    assert 38.9 + 8 * DEG < line[0][1] and line[-1][1] < 38.9 + 22 * DEG


def test_an_answer_that_costs_more_time_than_the_ice_is_not_taken():
    first = _trip(STEEP, 200.0)
    trip, info = ice_router.reroute(
        first, ice_spots.LIKELY, (), lambda _lines: _trip(FLAT, 5000.0), _read
    )
    assert trip is first and info["asked"] and not info["taken"]


def test_a_refusal_keeps_the_route():
    first = _trip(STEEP, 200.0)

    def ask(_lines):
        raise routing.RouterRefused(400, ice_router.EDGE_WALK_ERROR, "Failed to edge walk")

    trip, info = ice_router.reroute(first, ice_spots.EXPECTED, (), ask, _read)
    assert trip is first and info["refused"] == ice_router.EDGE_WALK_ERROR


def test_nothing_is_asked_without_ice_or_without_spots():
    def ask(_lines):
        raise AssertionError("asked")

    flat = _trip(FLAT, 200.0)
    assert ice_router.reroute(flat, ice_spots.LIKELY, (), ask, _read)[0] is flat
    steep = _trip(STEEP, 200.0)
    assert ice_router.reroute(steep, None, (), ask, _read)[0] is steep


def test_a_reported_spot_is_a_line_either_side_of_it():
    priced = winter_reports.Priced(-77.0365, 38.9 + 15 * DEG, 600.0, 3, 0)
    sent = []

    def ask(lines):
        sent.extend(lines)
        return _trip(FLAT, 300.0, lon=-77.05)

    trip, info = ice_router.reroute(_trip(FLAT, 200.0), ice_spots.LIKELY, (priced,), ask, _read)
    assert info["taken"] and len(sent) == 1
    line = routing.decode_polyline6(sent[0]["shape"])
    length = sum(haversine(Point(*a), Point(*b)) for a, b in zip(line, line[1:], strict=False))
    assert abs(length - 2 * ice_router.REPORT_HALF_M) < 2.0


def test_a_refused_set_is_asked_once_more_by_its_first_half():
    two = [0.0] * 5 + [-0.09] * 10 + [0.0] * 5 + [-0.09] * 6 + [0.0] * 5
    asks = []

    def ask(lines):
        asks.append(len(lines))
        if len(lines) > 1:
            raise routing.RouterRefused(400, ice_router.EDGE_WALK_ERROR, "Failed to edge walk")
        return _trip([0.0] * 31, 220.0, lon=-77.04)

    trip, info = ice_router.reroute(_trip(two, 200.0), ice_spots.LIKELY, (), ask, _read)
    assert asks == [2, 1] and info["taken"] and "refused" not in info
