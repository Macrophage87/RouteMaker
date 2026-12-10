# ruff: noqa: F811 (the route tests' fixtures, imported by name)
"""Following an opened file's line exactly (core.follow; POST /api/route `follow`).

Stephen 2026-10-17: "it's still not possible to add in a gpx identical route". With the file's
line sent, the plan's router call is a `/trace_route` of that line on the ride type's graph, and
the route is what it matched; gaps where the ride type cannot ride the line are joined by the
router's own route. The router is the fake of tests/test_route_api.py.
"""

from __future__ import annotations

import json

import pytest
from approx_points import approx_points
from test_route_api import (  # noqa: F401 (fixtures)
    LAT,
    VERTICES,
    FakeRouter,
    clock,
    encode_polyline6,
    post,
    route_answer,
    router,
    segments,
    trace_answer,
)

from core import api, follow, routing

pytestmark = pytest.mark.usefixtures("weekday_clock")
db = pytest.mark.django_db(transaction=True)

BBOX = (-78.0, 38.0, -76.0, 40.0)


def leg(vertices, km, heights=None, maneuvers=None) -> dict:
    out = {"shape": encode_polyline6(vertices), "summary": {"length": km, "time": 100.0 * km}}
    if heights is not None:
        out["elevation"] = heights
    if maneuvers is not None:
        out["maneuvers"] = maneuvers
    return out


def shape_of(leg_body: dict) -> list:
    return routing.decode_polyline6(leg_body["shape"])


class TestTheLine:
    def test_a_line_is_checked_and_decoded(self) -> None:
        encoded = encode_polyline6(VERTICES)
        assert follow.checked_line(encoded, BBOX) == approx_points(VERTICES)
        with pytest.raises(follow.LineProblem, match="fewer than two"):
            follow.checked_line(encode_polyline6(VERTICES[:1]), BBOX)
        with pytest.raises(follow.LineProblem, match="outside"):
            follow.checked_line(encode_polyline6([(-79.0, 38.9), (-77.0, 38.9)]), BBOX)
        with pytest.raises(follow.LineProblem, match="more than 5,000"):
            follow.checked_line(
                encode_polyline6([(-77.0 + i * 1e-6, 38.9) for i in range(5001)]), BBOX
            )
        with pytest.raises(follow.LineProblem, match="longer than 124 mi"):
            follow.checked_line(encode_polyline6([(-77.9, 38.1), (-76.1, 39.9)]), BBOX)
        with pytest.raises(follow.LineProblem, match="precision 6"):
            follow.checked_line("~", BBOX)

    def test_the_plans_points_split_the_line_in_order_never_at_its_ends(self) -> None:
        line = VERTICES
        points = [VERTICES[0], (-77.0351, 38.9001), (-77.0301, 38.9), VERTICES[-1]]
        split, indices = follow.split_line(line, points)
        # Off a vertex by more than SAME_M: a vertex is put on the line where the point lies.
        assert indices == [2, 4]
        assert split[2] == pytest.approx((-77.0351, 38.9))
        assert split[4] == pytest.approx((-77.0301, 38.9))
        assert len(split) == len(VERTICES) + 2
        # On a vertex, that vertex; one that would go back along the line, or sits on an end,
        # is left out.
        assert follow.split_line(line, [VERTICES[0], VERTICES[3], VERTICES[1], VERTICES[4]])[1] == [
            3
        ]
        assert follow.split_line(line, [VERTICES[0], VERTICES[0], VERTICES[4]])[1] == []
        assert follow.split_line(line, VERTICES[:1] + VERTICES[-1:]) == ([*VERTICES], [])

    def test_a_point_on_an_out_and_back_goes_on_its_first_pass(self) -> None:
        out = [(-77.05, LAT), (-77.04, LAT), (-77.03, LAT)]
        back = [(-77.04, LAT + 0.0001), (-77.05, LAT + 0.0001)]
        # Nearer the way back (about 4 m) than the way out (7 m), but on the way out first.
        point = (-77.045, LAT + 0.00006)
        split, indices = follow.split_line(out + back, [out[0], point, back[-1]])
        assert indices == [1] and split[1][1] == pytest.approx(LAT)

    def test_the_trace_request_is_the_plans_own_with_the_line_as_its_shape(self) -> None:
        plan_request = {
            "locations": [{"lon": 0, "lat": 0}],
            "costing": "bicycle",
            "costing_options": {"bicycle": {"use_roads": 0.2}},
            "elevation_interval": 30,
            "directions_type": "maneuvers",
            "alternates": 2,
            "exclude_polygons": [[[0, 0]]],
        }
        asked = follow.request_for(VERTICES, [VERTICES[0], VERTICES[2], VERTICES[-1]], plan_request)
        assert "locations" not in asked and "alternates" not in asked
        assert "exclude_polygons" not in asked
        assert asked["costing_options"] == {"bicycle": {"use_roads": 0.2}}
        assert asked["elevation_interval"] == 30 and asked["shape_match"] == "map_snap"
        assert asked["trace_options"] == {"search_radius": follow.SEARCH_RADIUS_M}
        assert [p.get("type") for p in asked["shape"]] == [None, None, "break_through", None, None]


# A snapped line round a plain corner, as the router draws it: a vertex at every node, the
# crosswalks' nodes on the road 7 m either side of the junction among them. South along one
# street, then west along the other (synthetic: 1e-5 degrees is about 1.1 m north-south and
# 0.87 m east-west at this latitude).
CORNER = (-77.0, LAT)
SOUTH_ALONG = [(-77.0, LAT + 0.0011), (-77.0, LAT + 0.0005), (-77.0, LAT + 0.000063), CORNER]
WEST_ALONG = [(-77.00008, LAT), (-77.0006, LAT), (-77.0012, LAT)]
ROUND_THE_CORNER = SOUTH_ALONG + WEST_ALONG


class TestCorners:
    """An owner report on an opened file: "There are also several phantom LTS4 unnamed
    roads", red pieces and a "Right, then left, then right" at two plain corners. The matcher
    left each corner's vertex unmatched (within 10 m of the crosswalk's node before it) and
    joined the two crosswalk nodes by the shortest path, the crosswalks round the corner."""

    def test_the_vertex_just_before_a_corner_goes_so_the_corner_itself_is_matched(self) -> None:
        line, keep = follow.clear_corners(ROUND_THE_CORNER, [])
        # The crosswalk's node 7 m before the corner goes; the corner, the vertices further
        # back and the ends stay. The one 7 m after it stays: the corner is matched by then.
        assert line == [*SOUTH_ALONG[:2], CORNER, *WEST_ALONG]
        assert keep == []
        # Nothing between the corner and the vertex before it is near the matcher's skip.
        assert follow.haversine(follow.Point(*line[1]), follow.Point(*CORNER)) > (
            follow.MATCH_SKIP_M
        )

    def test_a_corner_vertex_doubled_or_with_a_stray_beside_it_is_still_a_corner(self) -> None:
        # Review of #878: a matched shape can repeat a vertex where two pieces join.
        doubled = [*SOUTH_ALONG, CORNER, *WEST_ALONG]
        line, _ = follow.clear_corners(doubled, [])
        assert line == [*SOUTH_ALONG[:2], CORNER, CORNER, *WEST_ALONG]
        stray = [*SOUTH_ALONG[:3], (-77.0, LAT + 0.000004), CORNER, *WEST_ALONG]
        line, _ = follow.clear_corners(stray, [])
        assert SOUTH_ALONG[2] not in line and CORNER in line

    def test_only_the_stretch_up_to_12_m_before_a_corner_is_cleared(self) -> None:
        # Vertices 11 m and 14 m before the corner: the first is inside the cleared stretch
        # (and the matcher's 10 m skip, with a margin), the second a real shape point.
        at_14, at_11 = (-77.0, LAT + 0.000126), (-77.0, LAT + 0.000099)
        here = follow.Point(*CORNER)
        assert 13.5 < follow.haversine(follow.Point(*at_14), here) < 14.5
        assert 10.5 < follow.haversine(follow.Point(*at_11), here) < 11.5
        line, _ = follow.clear_corners([SOUTH_ALONG[0], at_14, at_11, CORNER, *WEST_ALONG], [])
        assert line == [SOUTH_ALONG[0], at_14, CORNER, *WEST_ALONG]

    def test_a_doubled_corner_heading_north_then_east_keeps_both_copies(self) -> None:
        # North then east, so a zero-length step (read as north) cannot make either copy a
        # 180-degree "corner" by accident: each is a corner only by looking past the other.
        north_along = [(-77.0, LAT - 0.0011), (-77.0, LAT - 0.0005), (-77.0, LAT - 0.000063)]
        east_along = [(-76.99992, LAT), (-76.9994, LAT), (-76.9988, LAT)]
        doubled = [*north_along, CORNER, CORNER, *east_along]
        line, _ = follow.clear_corners(doubled, [])
        assert line == [*north_along[:2], CORNER, CORNER, *east_along]

    def test_a_straight_line_and_a_gentle_bend_are_left_as_they_are(self) -> None:
        assert follow.clear_corners(SOUTH_ALONG, [1]) == (SOUTH_ALONG, [1])
        # A bend of about 20 degrees is not a corner.
        bend = [(-77.0, LAT + 0.001), (-77.0, LAT + 0.00006), CORNER, (-77.00046, LAT - 0.001)]
        assert follow.clear_corners(bend, []) == (bend, [])

    def test_a_plans_point_before_a_corner_stays_and_its_index_moves_with_the_line(self) -> None:
        # The plan's point at the crosswalk's node stays (a leg ends there); the vertex
        # before it is outside the cleared stretch anyway.
        line, keep = follow.clear_corners(ROUND_THE_CORNER, [2, 5])
        assert line == ROUND_THE_CORNER and keep == [2, 5]
        # A point further on keeps its vertex, at its new index once the crosswalk node goes.
        line, keep = follow.clear_corners(ROUND_THE_CORNER, [5])
        assert keep == [4] and line[4] == WEST_ALONG[1]

    def test_the_trace_asks_for_the_corner_and_not_the_vertex_before_it(self) -> None:
        points = [ROUND_THE_CORNER[0], WEST_ALONG[1], ROUND_THE_CORNER[-1]]
        asked = follow.request_for(ROUND_THE_CORNER, points, {"costing_options": {}})
        shape = [(p["lon"], p["lat"]) for p in asked["shape"]]
        assert shape == [*SOUTH_ALONG[:2], CORNER, *WEST_ALONG]
        assert [p.get("type") for p in asked["shape"]] == [
            None,
            None,
            None,
            None,
            "break_through",
            None,
        ]


class TestJoining:
    def test_the_routers_way_across_a_gap_keeps_the_ride_types_rules(self, monkeypatch) -> None:
        calls = []
        two_pieces = {
            "trip": {"legs": [leg(VERTICES[0:2], 0.9)]},
            "alternates": [{"trip": {"legs": [leg(VERTICES[2:5], 1.3)]}}],
        }

        def fake(variant, endpoint, payload, deadline):
            calls.append((endpoint, payload))
            if endpoint == "trace_route":
                return two_pieces
            if endpoint == "route":
                return {"trip": {"legs": [leg(VERTICES[1:3], 0.4)]}}
            return {"edges": []}

        monkeypatch.setattr(routing, "_call", fake)
        asked = follow.request_for(
            VERTICES,
            VERTICES[:1] + VERTICES[-1:],
            {"costing_options": {"bicycle": dict(follow.IGNORED)}},
        )
        answer = routing._followed("standard", asked, routing.Deadline(1e12, 10))
        route = [p for endpoint, p in calls if endpoint == "route"]
        assert len(route) == 1 and route[0]["costing_options"] == {"bicycle": {}}
        assert "shape" not in route[0] and len(route[0]["locations"]) == 2
        assert answer["against_traffic"] == []
        assert routing._trip_line(answer["trip"]) == approx_points(VERTICES)

    def test_legs_merge_with_their_shared_vertex_once(self) -> None:
        a = leg(VERTICES[0:2], 0.9, [10.0, 11.0], [{"type": 1}, {"type": 4}])
        b = leg(VERTICES[1:3], 0.4, [11.0, 12.0], [{"type": 1, "begin_shape_index": 0}])
        merged = follow.merge_legs(a, b, 30)
        assert shape_of(merged) == approx_points(VERTICES[0:3])
        assert merged["summary"]["length"] == pytest.approx(1.3)
        assert merged["elevation"] == [10.0, 11.0, 12.0]
        # The first leg's arrival goes; the second's manoeuvres move along the joined shape.
        assert merged["maneuvers"] == [{"type": 1}]
        # The second leg's turns come after the first's, along the joined shape; its start
        # is not said again mid-route.
        b["maneuvers"] = [{"type": 1}, {"type": 10, "begin_shape_index": 0}, {"type": 4}]
        assert follow.merge_legs(a, b, 30)["maneuvers"] == [
            {"type": 1},
            {"type": 10, "begin_shape_index": 1},
            {"type": 4},
        ]
        # A leg with no heights gets none for its length.
        plain = follow.merge_legs(
            leg(VERTICES[0:2], 0.06, [1.0, 2.0, 3.0]), leg(VERTICES[1:3], 0.06), 30
        )
        assert plain["elevation"] == [1.0, 2.0, 3.0, None, None]

    def test_a_break_in_the_match_is_joined_by_the_routers_route(self) -> None:
        answer = {
            "trip": {"legs": [leg(VERTICES[0:2], 0.9)], "summary": {"length": 0.9}},
            "alternates": [{"trip": {"legs": [leg(VERTICES[2:5], 1.3)]}}],
        }
        asked = []

        def route_between(a, b):
            asked.append((a, b))
            return leg([a, b], 0.4)

        trip = follow.joined(answer, VERTICES, route_between, 30)["trip"]
        assert asked == [(pytest.approx(VERTICES[1]), pytest.approx(VERTICES[2]))]
        assert len(trip["legs"]) == 1
        assert shape_of(trip["legs"][0]) == approx_points(VERTICES)
        assert trip["summary"]["length"] == pytest.approx(2.6)

    def test_a_break_with_no_route_across_is_a_refusal(self) -> None:
        answer = {
            "trip": {"legs": [leg(VERTICES[0:2], 0.9)]},
            "alternates": [{"trip": {"legs": [leg(VERTICES[2:5], 1.3)]}}],
        }
        with pytest.raises(routing.RouterRefused):
            follow.joined(answer, VERTICES, lambda a, b: None, 30)

    def test_too_many_breaks_are_planned_instead(self) -> None:
        pieces = [
            {"trip": {"legs": [leg([(-77.05 + i * 1e-3, LAT), (-77.0495 + i * 1e-3, LAT)], 0.05)]}}
            for i in range(follow.MAX_BRIDGES + 2)
        ]
        answer = {"trip": pieces[0]["trip"], "alternates": pieces[1:]}
        with pytest.raises(routing.RouterRefused):
            follow.joined(answer, VERTICES, lambda a, b: leg([a, b], 0.05), 30)

    def test_a_match_short_of_the_files_ends_is_joined_to_them(self) -> None:
        answer = {"trip": {"legs": [leg(VERTICES[1:4], 0.8)]}}
        trip = follow.joined(answer, VERTICES, lambda a, b: leg([a, b], 0.9), 30)["trip"]
        assert shape_of(trip["legs"][0]) == approx_points(VERTICES)
        # Where no route reaches an end, the match is kept as it is.
        trip = follow.joined(answer, VERTICES, lambda a, b: None, 30)["trip"]
        assert shape_of(trip["legs"][0]) == approx_points(VERTICES[1:4])


class TestAgainstTraffic:
    def test_stretches_against_one_way_traffic_are_said_by_street(self) -> None:
        def edge(name, km, allowed, forward):
            return {
                "names": [name] if name else [],
                "length": km,
                "traversability": allowed,
                "forward": forward,
            }

        edges = [
            edge("Row 0", 0.2, "both", False),
            edge("Row 2", 0.1, "forward", False),
            edge("Row 2", 0.2, "forward", False),
            edge("Row 4", 0.3, "backward", False),
            edge("Col 1", 0.1, "backward", True),
            edge(None, 0.01, "forward", False),
        ]
        asked = []

        def trace_attributes(payload):
            asked.append(payload)
            return {"edges": edges}

        said = follow.against_traffic(VERTICES, trace_attributes, {"bicycle": follow.IGNORED})
        assert said == [
            {"name": "Row 2", "distance_m": 300.0},
            {"name": "Col 1", "distance_m": 100.0},
        ]
        assert asked[0]["costing_options"] == {"bicycle": follow.IGNORED}

    def test_a_walk_refused_is_snapped_and_a_router_gone_says_nothing(self) -> None:
        answers = [routing.RouterRefused(400, 443, "no walk"), {"edges": []}]

        def refusing(payload):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        assert follow.against_traffic(VERTICES, refusing, {}) == []

        def gone(payload):
            raise routing.RouterUnavailable("down")

        assert follow.against_traffic(VERTICES, gone, {}) is None

        def late(payload):
            raise routing.DeadlineExceeded("no time left")

        assert follow.against_traffic(VERTICES, late, {}) is None

    def test_the_ignored_rules_are_taken_out_for_the_routers_own_way(self) -> None:
        options = {"bicycle": {"use_roads": 0.2, **follow.EXACT}}
        assert follow.without_ignored(options) == {"bicycle": {"use_roads": 0.2}}
        assert follow.is_exact(options) and not follow.is_exact({"bicycle": {"use_roads": 0.2}})


class TestWrongWay:
    EDGES = [
        {
            "names": ["Row 0"],
            "length": 0.2,
            "traversability": "both",
            "forward": True,
            "begin_shape_index": 0,
            "end_shape_index": 1,
        },
        {
            "names": ["Row 2"],
            "length": 0.3,
            "traversability": "forward",
            "forward": False,
            "begin_shape_index": 1,
            "end_shape_index": 3,
        },
        {
            "names": ["Row 4"],
            "length": 0.2,
            "traversability": "forward",
            "forward": True,
            "begin_shape_index": 3,
            "end_shape_index": 4,
        },
    ]
    # VERTICES' points matched to those edges: the middle three ride Row 2 the wrong way.
    MATCHED = [{"edge_index": i} for i in (0, 1, 1, 1, 2)]

    @classmethod
    def matched(cls, payload: dict) -> dict:
        """The router's answer to `payload`, as an include filter gives it: the match's line
        only where "shape" is asked for (audit R3: it was not, so no stretch had points)."""
        answer = {"edges": cls.EDGES, "matched_points": cls.MATCHED}
        if "shape" in payload["filters"]["attributes"]:
            answer["shape"] = encode_polyline6(VERTICES)
        return answer

    def test_points_against_one_way_traffic_are_left_out_but_never_a_plans_point(self) -> None:
        asked = []

        def trace_attributes(payload):
            asked.append(payload)
            return self.matched(payload)

        dropped, stretches = follow.wrong_way(
            VERTICES, {0, 2, 4}, trace_attributes, {"bicycle": {"use_roads": 0.2}}
        )
        assert dropped == {1, 3}
        # Each stretch has the middle of its edges, for `gone_round`.
        at = [pytest.approx(VERTICES[2])]
        assert stretches == [{"name": "Row 2", "distance_m": 300.0, "at": at}]
        # Matched as ridden to find them, with the ride type's own options beside.
        assert asked[0]["costing_options"] == {"bicycle": {"use_roads": 0.2, **follow.IGNORED}}
        assert asked[0]["shape_match"] == "map_snap"

    def test_none_against_traffic_leaves_the_line_and_a_refusal_says_nothing(self) -> None:
        def fine(payload):
            return {"edges": self.EDGES[:1], "matched_points": [{"edge_index": 0}] * 5}

        assert follow.wrong_way(VERTICES, set(), fine, {}) == (set(), [])

        def refused(payload):
            raise routing.RouterRefused(400, 442, "no match")

        assert follow.wrong_way(VERTICES, set(), refused, {}) is None

        # A router that does not answer is raised: the trace after it would wait on it again.
        def gone(payload):
            raise routing.RouterUnavailable("down")

        with pytest.raises(routing.RouterUnavailable):
            follow.wrong_way(VERTICES, set(), gone, {})

    def test_a_stretch_the_route_runs_beside_is_a_divided_road_not_a_wrong_way(self) -> None:
        stretch = [{"name": "Row 2", "distance_m": 300.0, "at": [(-77.0, 38.9)]}]
        # The route on the other carriageway, about 20 m away: not said.
        assert follow.gone_round(stretch, [(-77.001, 38.90018), (-76.999, 38.90018)]) == []
        # The route a block away: said, without its points.
        said = follow.gone_round(stretch, [(-77.001, 38.901), (-76.999, 38.901)])
        assert said == [{"name": "Row 2", "distance_m": 300.0}]

    def followed(self, monkeypatch, routed) -> tuple[dict, list]:
        """`routing._followed` of VERTICES by default, the router's route being `routed`."""
        calls = []

        def fake(variant, endpoint, payload, deadline):
            calls.append((endpoint, payload))
            if endpoint == "trace_attributes":
                return self.matched(payload)
            return {"trip": {"legs": [leg(routed, 1.0)]}}

        monkeypatch.setattr(routing, "_call", fake)
        asked = follow.request_for(VERTICES, VERTICES[:1] + VERTICES[-1:], {"costing_options": {}})
        return routing._followed("standard", asked, routing.Deadline(1e12, 10)), calls

    def test_by_default_the_router_goes_round_the_stretches_the_file_rides_wrong_way(
        self, monkeypatch
    ) -> None:
        # The router's way round is a block north (about 110 m): the stretch is said.
        north = [(lon, lat + 0.001) for lon, lat in VERTICES]
        answer, calls = self.followed(monkeypatch, north)
        traced = [p for endpoint, p in calls if endpoint == "trace_route"]
        assert [(p["lon"], p["lat"]) for p in traced[0]["shape"]] == [VERTICES[0], VERTICES[4]]
        assert answer["against_traffic"] == [{"name": "Row 2", "distance_m": 300.0}]

    def test_by_default_a_route_beside_the_stretch_is_a_divided_road_not_said(
        self, monkeypatch
    ) -> None:
        # Audit R3: the route on the other carriageway, about 20 m south of the file's GPS.
        beside = [(lon, lat - 0.00018) for lon, lat in VERTICES]
        answer, _ = self.followed(monkeypatch, beside)
        assert answer["against_traffic"] == []

    def test_in_the_manual_mode_the_file_is_followed_as_ridden(self, monkeypatch) -> None:
        calls = []

        def fake(variant, endpoint, payload, deadline):
            calls.append((endpoint, payload))
            if endpoint == "trace_attributes":
                return {"edges": self.EDGES}
            return {"trip": {"legs": [leg(VERTICES, 1.0)]}}

        monkeypatch.setattr(routing, "_call", fake)
        asked = follow.request_for(
            VERTICES, VERTICES[:1] + VERTICES[-1:], {"costing_options": {"bicycle": follow.EXACT}}
        )
        answer = routing._followed("standard", asked, routing.Deadline(1e12, 10))
        traced = [p for endpoint, p in calls if endpoint == "trace_route"]
        assert len(traced[0]["shape"]) == len(VERTICES)
        assert answer["against_traffic"] == [{"name": "Row 2", "distance_m": 300.0}]


class TestCrosswalkCorners:
    """Stephen 2026-11-04, "There are still phantom red intersections": a followed line that
    itself goes round a four-way stop's corner on its crosswalks (up one street, across the
    crosswalk a few metres past the junction, down the crosswalk over the other street) was
    followed onto them, a red LTS 4 "Cross the road" piece. By default it is put back on the
    road at the junction."""

    # North up a street to the junction J, on 6 m past it to a crosswalk's node C, across that
    # crosswalk to the corner K, across the other street's crosswalk to its node T 7 m west of
    # J, then west along that street.
    S0, S1 = (-77.0, 38.899), (-77.0, 38.8995)
    J, C = (-77.0, 38.9), (-77.0, 38.900054)
    K, T = (-77.00008, 38.900063), (-77.00008, 38.9)
    W1, W2 = (-77.0005, 38.9), (-77.001, 38.9)
    LINE = [S0, S1, J, C, K, T, W1, W2]
    EDGES = [
        {"use": "road", "length": 0.111, "begin_shape_index": 0, "end_shape_index": 2},
        {"use": "road", "length": 0.006, "begin_shape_index": 2, "end_shape_index": 3},
        {
            "use": "pedestrian_crossing",
            "length": 0.007,
            "begin_shape_index": 3,
            "end_shape_index": 4,
        },
        {
            "use": "pedestrian_crossing",
            "length": 0.007,
            "begin_shape_index": 4,
            "end_shape_index": 5,
        },
        {"use": "road", "length": 0.086, "begin_shape_index": 5, "end_shape_index": 7},
    ]
    MATCHED = [{"edge_index": i} for i in (0, 0, 0, 1, 2, 3, 4, 4)]

    def ridden(self, edges=None) -> dict:
        return {
            "edges": self.EDGES if edges is None else edges,
            "matched_points": self.MATCHED,
            "shape": encode_polyline6(self.LINE),
        }

    def test_the_crosswalks_round_the_corner_are_cut_from_the_junction(self) -> None:
        cuts = follow.crosswalk_cuts(self.ridden(), {0, 7})
        assert len(cuts) == 1
        cut = cuts[0]
        # The 6 m of road past the junction goes with the crosswalks: the way back starts at J.
        assert (cut["after"], cut["before"]) == (2, 6)
        assert cut["a"] == pytest.approx(self.J)
        assert cut["b"] == pytest.approx(self.T)
        assert cut["metres"] == pytest.approx(20.0)

    def test_a_plans_point_on_the_crosswalks_or_crosswalks_onto_a_path_are_kept(self) -> None:
        assert follow.crosswalk_cuts(self.ridden(), {0, 4, 7}) == []
        onto_path = [*self.EDGES[:4], {**self.EDGES[4], "use": "cycleway"}]
        assert follow.crosswalk_cuts(self.ridden(onto_path), {0, 7}) == []

    def followed(self, monkeypatch, exact=False, way=None) -> tuple[list, list]:
        """`routing._followed` of LINE, the router's way round being `way` (J to T by
        default): the shape traced and the endpoints called."""
        calls = []

        def fake(variant, endpoint, payload, deadline):
            calls.append((endpoint, payload))
            if endpoint == "trace_attributes":
                return self.ridden()
            if endpoint == "route":
                return {"trip": {"legs": [leg(way or [self.J, self.T], 0.007)]}}
            return {"trip": {"legs": [leg(self.LINE, 0.2)]}}

        monkeypatch.setattr(routing, "_call", fake)
        shape = [{"lon": lon, "lat": lat} for lon, lat in self.LINE]
        options = {"bicycle": follow.EXACT} if exact else {"bicycle": {}}
        asked = {"shape": shape, "costing_options": options, "shape_match": "map_snap"}
        routing._followed("standard", asked, routing.Deadline(1e12, 10))
        traced = next(p for endpoint, p in calls if endpoint == "trace_route")
        return [(p["lon"], p["lat"]) for p in traced["shape"]], calls

    def test_by_default_the_line_turns_at_the_junction_on_the_road(self, monkeypatch) -> None:
        traced, calls = self.followed(monkeypatch)
        assert traced == approx_points([self.S0, self.S1, self.J, self.T, self.W1, self.W2])
        # Matched as ridden once, asking what each way is, and the router's way asked once.
        attributes = [p for endpoint, p in calls if endpoint == "trace_attributes"]
        assert len(attributes) == 1
        assert "edge.use" in attributes[0]["filters"]["attributes"]
        assert [endpoint for endpoint, _ in calls].count("route") == 1

    def test_a_way_round_much_longer_than_the_crosswalks_leaves_the_line(self, monkeypatch) -> None:
        # Round the block, about 220 m: not the same corner, so the line stays as it is.
        block = [self.J, (-77.0, 38.901), (-77.001, 38.901), (-77.001, 38.9), self.T]
        traced, _ = self.followed(monkeypatch, way=block)
        assert traced == approx_points(self.LINE)

    def shape(self, vias=()) -> list[dict]:
        out = [{"lon": lon, "lat": lat} for lon, lat in self.LINE]
        for i in vias:
            out[i]["type"] = routing.VIA_LOCATION_TYPE
        return out

    def way(self, points):
        return lambda a, b: leg(points, 0.007) if points is not None else None

    def test_the_junction_stays_when_the_point_on_it_is_left_out_as_wrong_way(self) -> None:
        # Review: J, the cut's anchor, dropped by `wrong_way` took the way's own J with it,
        # and the line cut the corner straight from S1 to T.
        cuts = follow.crosswalk_cuts(self.ridden(), {0, 7})
        out = follow.uncut(self.shape(), cuts, self.way([self.J, self.T]), dropped={2})
        assert [(p["lon"], p["lat"]) for p in out] == approx_points(
            [self.S0, self.S1, self.J, self.T, self.W1, self.W2]
        )

    def test_a_plans_point_outside_the_cut_keeps_its_place(self) -> None:
        cuts = follow.crosswalk_cuts(self.ridden(), {0, 1, 7})
        out = follow.uncut(self.shape(vias=(1, 6)), cuts, self.way([self.J, self.T]))
        assert [i for i, p in enumerate(out) if p.get("type")] == [1, 4]
        assert (out[4]["lon"], out[4]["lat"]) == pytest.approx(self.W1)

    def test_crosswalks_back_to_where_they_left_are_cut_out_and_a_refusal_leaves_them(
        self,
    ) -> None:
        loop = {"after": 2, "before": 6, "a": self.J, "b": self.J, "metres": 20.0}
        out = follow.uncut(self.shape(), [loop], self.way(None))
        assert [(p["lon"], p["lat"]) for p in out] == approx_points(
            [self.S0, self.S1, self.J, self.W1, self.W2]
        )
        cuts = follow.crosswalk_cuts(self.ridden(), {0, 7})
        assert follow.uncut(self.shape(), cuts, self.way(None)) is None

    def test_in_the_manual_mode_the_crosswalks_are_followed_as_ridden(self, monkeypatch) -> None:
        traced, calls = self.followed(monkeypatch, exact=True)
        assert traced == approx_points(self.LINE)
        assert "route" not in [endpoint for endpoint, _ in calls]


def follow_body(preset: str = "mass-ride", **extra) -> dict:
    return {
        "points": [list(VERTICES[0]), list(VERTICES[2]), list(VERTICES[-1])],
        "preset": preset,
        "follow": encode_polyline6(VERTICES),
        **extra,
    }


def traced_router() -> FakeRouter:
    two_legs = route_answer(
        [(VERTICES[0:3], 1.3, [10.0, 20.0]), (VERTICES[2:5], 0.9, [20.0, 30.0])]
    )
    return FakeRouter(
        {
            "trace_route": two_legs,
            "route": route_answer([(VERTICES, 2.2, [10.0, 20.0, 15.0, 30.0])]),
            "trace_attributes": lambda payload: trace_answer(
                routing.decode_polyline6(payload["encoded_polyline"]),
                [(101, 0, len(routing.decode_polyline6(payload["encoded_polyline"])) - 1, 1.0)],
            ),
        }
    )


@db
class TestFollowedRoute:
    def test_the_route_is_the_trace_of_the_line_split_at_the_points(
        self, client, segments, router
    ) -> None:
        fake = router(traced_router())
        response = post(client, follow_body())
        assert response.status_code == 200, response.content
        body = response.json()
        assert body["follows_file"] is True and body["provisional"] is False
        assert "route" not in fake.endpoints()
        traced = [p for url, p in fake.calls if url.endswith("/trace_route")]
        assert len(traced) == 1
        assert [p.get("type") for p in traced[0]["shape"]] == [
            None,
            None,
            "break_through",
            None,
            None,
        ]
        assert body["leg_ends"] == [2, 4]
        # By default the ride type's rules hold; the manual mode is asked for on its own.
        assert "ignore_oneways" not in traced[0]["costing_options"]["bicycle"]
        assert body["against_traffic"] == [] and body["follows_exactly"] is False
        assert body["geometry"]["coordinates"] == [[lon, lat] for lon, lat in VERTICES]
        # Nothing searched beside it: no detour check, calm search or candidates.
        assert body["detour"] is None and body["calm_search"] is None and body["candidates"] is None

    def test_the_manual_mode_follows_the_file_rules_or_not(self, client, segments, router) -> None:
        fake = router(traced_router())
        body = post(client, follow_body(follow_exact=True)).json()
        traced = [p for url, p in fake.calls if url.endswith("/trace_route")]
        assert {k: traced[0]["costing_options"]["bicycle"][k] for k in follow.EXACT} == follow.EXACT
        assert body["follows_file"] is True and body["follows_exactly"] is True
        # Without a line it is nothing.
        router(traced_router())
        plain = post(client, {**follow_body(follow_exact=True), "follow": None}).json()
        assert plain["follows_exactly"] is False

    def test_a_first_route_is_not_asked_for_a_followed_line(self, client, segments, router) -> None:
        router(traced_router())
        body = post(client, follow_body("default", quick=True)).json()
        assert body["follows_file"] is True and body["provisional"] is False

    def test_a_followed_line_left_unread_by_the_clock_is_not_asked_again(
        self, client, segments, router, clock
    ) -> None:
        # The page's second ask of a provisional answer does not carry the line (`follow`),
        # so a followed file is never provisional, unread or not (the fix review of #1623).
        fake = traced_router()

        def matched_late(url, payload, timeout):
            if url.endswith("/trace_route"):
                clock.now += routing.PLAN_BUDGET_S - routing.ANSWER_RESERVE_S + 1
            return fake(url, payload, timeout)

        router(matched_late)
        response = post(client, follow_body())
        assert response.status_code == 200, response.content
        body = response.json()
        assert body["follows_file"] is True
        assert body["unread_m"] > 0
        assert body["provisional"] is False

    def test_a_line_that_matches_nothing_is_planned_through_the_points(
        self, client, segments, router
    ) -> None:
        fake = router(traced_router())
        fake.answers["trace_route"] = routing.RouterRefused(400, 443, "no match")
        body = post(client, follow_body()).json()
        assert body["follows_file"] is False
        assert fake.endpoints().count("route") >= 1

    def test_without_a_line_the_plan_is_as_before(self, client, segments, router) -> None:
        fake = router(traced_router())
        body = post(client, {k: v for k, v in follow_body().items() if k != "follow"}).json()
        assert body["follows_file"] is False
        assert "trace_route" not in fake.endpoints()

    def test_text_that_is_no_line_is_refused(self, client, segments, router) -> None:
        router(traced_router())
        response = post(client, follow_body(follow="~~~"))
        assert response.status_code == 400
        assert "precision 6" in json.dumps(response.json())

    def test_a_line_that_cannot_be_followed_is_planned_through_the_points(
        self, client, segments, router
    ) -> None:
        """Review: a ride over 124 mi (or partly outside the area) is still planned, as it
        always was, rather than refused."""
        fake = router(traced_router())
        far = encode_polyline6([VERTICES[0], (-79.5, 38.9), VERTICES[-1]])
        response = post(client, follow_body(follow=far))
        assert response.status_code == 200
        assert response.json()["follows_file"] is False
        assert "trace_route" not in fake.endpoints()

    def test_a_loop_asked_for_is_planned_not_followed(self, client, segments, router) -> None:
        fake = router(traced_router())
        body = post(client, follow_body("default", loop=True)).json()
        assert body["follows_file"] is False
        assert "trace_route" not in fake.endpoints()

    def test_the_body_may_be_large_enough_for_a_whole_line(self, client, segments, router) -> None:
        router(traced_router())
        # A zigzag of about 11 m: wide enough that the whole line is past the plain body limit
        # (16 KB since #1340).
        line = [(-77.05 + i * 2e-5, 38.9 + (i % 7) * 1e-4) for i in range(follow.MAX_POINTS)]
        body = json.dumps(follow_body(follow=encode_polyline6(line)))
        assert len(body.encode()) > api.MAX_BODY_BYTES
        assert post(client, body).status_code == 200
