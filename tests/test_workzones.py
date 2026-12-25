"""Work zones from the WZDx feeds, read for the planner (FOLLOWUP-WORKZONES, 341-349).

The fixture is hand-made in the WZDx v4.1 shape (tests/data/workzones): neither feed
could be reached from where this was written, so nothing here is agency data.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path

import pytest

from routemaker import park_alerts
from routemaker import workzones as wz

SAMPLE = Path(__file__).resolve().parent / "data" / "workzones" / "wzdx-v4-sample.geojson"
AT = datetime(2026, 10, 11, 14, 0, tzinfo=UTC)


def zones() -> dict[str, wz.Zone]:
    return {z.zone_id: z for z in wz.parse_feed(json.loads(SAMPLE.read_text()), "md")}


class TestTheFeed:
    def test_work_zones_with_a_line_are_read_and_nothing_else(self) -> None:
        assert sorted(zones()) == [
            "md-wz-closed-bikes",
            "md-wz-closed-unknown",
            "md-wz-flagger",
            "md-wz-lane",
            "md-wz-shoulder",
        ]

    def test_the_fields_the_planner_uses(self) -> None:
        zone = zones()["md-wz-closed-bikes"]
        assert zone.road == "Example Road northbound"
        assert zone.description.startswith("Bridge deck replacement")
        assert zone.start == datetime(2026, 10, 1, tzinfo=UTC)
        assert zone.end == datetime(2026, 12, 1, tzinfo=UTC)
        assert zone.line == ((-77.03, 38.95), (-77.03, 38.953))

    def test_a_multipoint_is_the_line_between_its_ends(self) -> None:
        assert zones()["md-wz-shoulder"].line == ((-77.05, 38.97), (-77.05, 38.973))

    def test_an_unknown_direction_is_not_said(self) -> None:
        assert zones()["md-wz-lane"].road == "Test Street"

    def test_something_that_is_not_a_feed_is_refused(self) -> None:
        with pytest.raises(ValueError):
            wz.parse_feed({"features": []}, "md")

    def test_a_zone_survives_the_round_trip_through_the_stored_copy(self) -> None:
        for zone in zones().values():
            assert wz.Zone.from_json(json.loads(json.dumps(zone.to_json()))) == zone


class TestTheReading:
    """342(3) and 342(4)."""

    def test_closed_to_bicycles_only_when_the_feed_says_so(self) -> None:
        z = zones()
        assert (z["md-wz-closed-bikes"].kind, z["md-wz-closed-bikes"].penalty_s) == (wz.CLOSED, 0)
        # Every lane closed, bicycles not mentioned: penalised, not excluded.
        assert z["md-wz-closed-unknown"].kind == wz.UNKNOWN
        assert z["md-wz-closed-unknown"].penalty_s == wz.UNKNOWN_PENALTY_S

    @pytest.mark.parametrize(
        ("properties", "penalty"),
        [
            (
                {
                    "vehicle_impact": "all-lanes-open",
                    "lanes": [{"type": "shoulder", "status": "closed"}],
                },
                60,
            ),
            ({"vehicle_impact": "all-lanes-open"}, 60),
            ({"vehicle_impact": "some-lanes-closed"}, 120),
            ({"vehicle_impact": "unknown"}, 120),
            ({}, 120),
            ({"vehicle_impact": "alternating-one-way"}, 180),
            ({"vehicle_impact": "flagging"}, 180),
            ({"lanes": [{"type": "general", "status": "alternating-flow"}]}, 180),
            ({"vehicle_impact": "some-lanes-closed-merge-left"}, 120),
        ],
    )
    def test_the_owners_penalties(self, properties, penalty) -> None:
        kind, seconds, why = wz.classify(properties)
        assert (kind, seconds) == (wz.PENALTY, penalty) and why

    def test_all_lanes_closed_with_a_bike_lane_still_open_is_not_closed_to_bicycles(self) -> None:
        kind, _, _ = wz.classify(
            {
                "vehicle_impact": "all-lanes-closed",
                "lanes": [
                    {"type": "general", "status": "closed"},
                    {"type": "bike-lane", "status": "open"},
                ],
            }
        )
        assert kind == wz.UNKNOWN

    def test_the_window(self) -> None:
        lane = zones()["md-wz-lane"]  # 2026-10-10 13:00 to 21:00 UTC
        assert wz.active(lane, datetime(2026, 10, 10, 15, tzinfo=UTC))
        assert not wz.active(lane, datetime(2026, 10, 10, 12, tzinfo=UTC))
        assert not wz.active(lane, datetime(2026, 10, 10, 21, tzinfo=UTC))
        # No end: in force until the feed says otherwise.
        assert wz.active(zones()["md-wz-shoulder"], datetime(2030, 1, 1, tzinfo=UTC))


# A route north along x = -77.0300 through the closed zone, and one along y = 38.9600
# through the unknown-access closure.
NORTH = [(-77.0300, 38.9450), (-77.0300, 38.9580)]
EAST = [(-77.0450, 38.9600), (-77.0300, 38.9600)]


class TestThePlan:
    def test_a_closure_is_excluded_as_a_strip_trimmed_at_both_ends(self) -> None:
        plan = wz.for_plan(zones().values(), AT, NORTH, {"md": "current"})
        assert [z.zone_id for z in plan.excluded] == ["md-wz-closed-bikes"]
        (ring,) = plan.exclude
        assert ring[0] == ring[-1]
        lats = [lat for _, lat in ring]
        # Trimmed 20 m (about 0.00018 degrees) from each end of 38.9500-38.9530.
        assert 38.9501 < min(lats) and max(lats) < 38.9529
        lons = [lon for lon, _ in ring]
        # About 6 m either side.
        assert max(lons) - min(lons) == pytest.approx(12 / 86_700, rel=0.1)

    def test_the_other_zones_are_passable(self) -> None:
        plan = wz.for_plan(zones().values(), AT, NORTH + EAST, {"md": "current"})
        assert {z.zone_id for z in plan.passable} == {
            "md-wz-closed-unknown",
            "md-wz-shoulder",
            "md-wz-flagger",
        }  # the lane closure's window is over at AT

    def test_only_the_part_of_a_closure_by_a_placed_point_is_left_in(self) -> None:
        """Hunt K3 (2026-11-08): the whole closure used to be warned of, not excluded, where any
        part of it lay within 50 m of a point, so a long closure by the start was ridden whole.
        Now only the part within `NEAR_POINT_M` of the point stays in (this test pinned the old
        all-or-nothing reading, and is changed for the new one): the rest either side of the
        start is left out, as two strips."""
        start_inside = [(-77.0300, 38.9515), (-77.0300, 38.9700)]
        plan = wz.for_plan(zones().values(), AT, start_inside, {"md": "current"})
        assert [z.zone_id for z in plan.excluded] == ["md-wz-closed-bikes"]
        assert plan.unexcluded == []
        south, north = plan.exclude
        assert plan.rings["md-wz-closed-bikes"] == [south, north]
        # 50 m (about 0.00045 degrees) either side of the start stays in.
        assert max(lat for _, lat in south) < 38.9515 - 0.0004
        assert min(lat for _, lat in north) > 38.9515 + 0.0004
        # The zone's own ends are still trimmed 20 m.
        assert 38.9501 < min(lat for _, lat in south) and max(lat for _, lat in north) < 38.9529

    def test_a_closure_wholly_by_a_placed_point_is_warned_of_not_excluded(self) -> None:
        short = wz.Zone("short", "md", wz.CLOSED, 0, ((-77.03, 38.9500), (-77.03, 38.9506)),
                        "Road", None, None, None)  # fmt: skip
        plan = wz.for_plan([short], AT, [(-77.0300, 38.9503), (-77.03, 38.97)], {"md": "current"})
        assert plan.exclude == [] and [z.zone_id for z in plan.unexcluded] == ["short"]

    def test_a_long_closure_with_its_end_by_the_start_is_left_out_beyond_it(self) -> None:
        """Hunt K3's case: a 1 mi (1.6 km) trail closure whose south end is about 130 ft (40 m)
        from the start. Before, it was not routed round at all ('rings 0')."""
        trail = wz.Zone("t", "reviewer", wz.CLOSED, 0, ((-77.03, 38.9500), (-77.03, 38.9644)),
                        "Trail", None, None, None)  # fmt: skip
        plan = wz.for_plan([trail], AT, [(-77.03, 38.94964), (-77.00, 38.96)], {"md": "current"})
        assert [z.zone_id for z in plan.excluded] == ["t"]
        (ring,) = plan.exclude
        lats = [lat for _, lat in ring]
        # Left out from about 50 m past the start to 20 m short of the far end.
        assert 38.94964 + 0.00044 < min(lats) < 38.9504 and 38.9640 < max(lats) < 38.9643

    def test_a_closure_far_from_the_ride_is_not_sent(self) -> None:
        plan = wz.for_plan(
            zones().values(), AT, [(-76.5, 39.3), (-76.49, 39.31)], {"md": "current"}
        )
        assert not plan.any

    def test_a_plan_that_reaches_further_looks_for_closures_as_far_out(self) -> None:
        """Audit 2026-11-05: a loop, a climb search or a Reach ring goes well past 5 km from the
        rider's points; the closures out there are left out of it too."""
        # 38.9500-38.9530: about 10 km north of a point at 38.86.
        far = [(-77.0300, 38.8600)]
        assert not wz.for_plan(zones().values(), AT, far, {"md": "current"}).excluded
        plan = wz.for_plan(zones().values(), AT, far, {"md": "current"}, reach_m=12_000)
        assert [z.zone_id for z in plan.excluded] == ["md-wz-closed-bikes"]
        # Never closer in than the closures' own margin.
        near = wz.for_plan(zones().values(), AT, NORTH, {"md": "current"}, reach_m=10)
        assert [z.zone_id for z in near.excluded] == ["md-wz-closed-bikes"]

    def test_with_the_wider_box_the_nearest_closures_still_win_the_routers_budget(self) -> None:
        """More closures in the box than the router's polygon budget holds: those nearest the
        rider's points are left out of the route, the far ones (only in the box because the plan
        reaches that far) are warned of instead, and the budget is never passed."""

        def closed(zone_id, lon, lat):
            line = ((lon, lat), (lon, lat + 0.003))
            return wz.Zone(zone_id, "md", wz.CLOSED, 0, line, "Road", None, None, None)

        near = [closed(f"near-{i}", -77.0300 + 0.0004 * (i + 1), 38.9500) for i in range(120)]
        far = closed("far", -77.0300, 39.0500)  # about 10 km north of the points
        plan = wz.for_plan([far, *near], AT, NORTH, {"md": "current"}, reach_m=15_000)
        used_m, used_vertices = wz.budget_used(plan.exclude)
        assert used_m <= wz.MAX_PERIMETER_M and used_vertices <= wz.MAX_VERTICES
        excluded = {z.zone_id for z in plan.excluded}
        assert "far" not in excluded and "far" in {z.zone_id for z in plan.unexcluded}
        # Nearest first: the excluded closures are the first ones out from the points.
        assert excluded == {f"near-{i}" for i in range(len(excluded))}
        assert 0 < len(excluded) < len(near)

    def test_how_far_a_way_of_a_given_length_can_go_from_its_points(self) -> None:
        start = (-77.03, 38.90)
        # A loop from one point reaches half its length.
        assert wz.detour_reach_m([start], 30_000) == pytest.approx(15_000)
        # Between two points 10 km apart, 15 km reaches the ellipse's half-width.
        east = (-77.03 + 10_000 / (111_195 * math.cos(math.radians(38.90))), 38.90)
        assert wz.detour_reach_m([start, east], 15_000) == pytest.approx(
            10_000 * math.sqrt(1.5**2 - 1) / 2, rel=1e-3
        )
        # No longer than the straight line: no slack.
        assert wz.detour_reach_m([start, east], 5_000) == 0.0

    def test_on_foot_only_a_closure_said_to_close_the_way_on_foot_is_routed_round(self) -> None:
        """Run, Walk and Walk + transit: a closure to traffic need not close the sidewalk."""
        north = ((-77.0300, 38.9500), (-77.0300, 38.9530))

        def closed(zone_id, on_foot):
            return wz.Zone(zone_id, "md", wz.CLOSED, 0, north, "Road", None, None, None,
                           on_foot=on_foot)  # fmt: skip

        lane = wz.Zone("dc-lane", "mpd", wz.LANE, 0, north, "Road", None, None, None)
        found = [closed("walkers-barred", True), closed("unsaid", None), closed("kept", False)]
        plan = wz.for_plan([*found, lane], AT, NORTH, {"md": "current"}, on_foot=True)
        assert [z.zone_id for z in plan.excluded] == ["walkers-barred"]
        assert [z.zone_id for z in plan.passable] == ["unsaid"]  # warned of on the route
        assert plan.lanes == [] and plan.on_foot
        unsaid = found[1]
        said = wz.effect_text(unsaid, wz.ON_ROUTE, None, on_foot=True)
        assert "does not say whether people on foot can pass" in said
        # A ride goes round all three, as before.
        ride = wz.for_plan([*found, lane], AT, NORTH, {"md": "current"})
        assert {z.zone_id for z in ride.excluded} == {"walkers-barred", "unsaid", "kept"}

    def test_a_closed_sidewalk_closes_the_way_on_foot(self) -> None:
        def event(lanes):
            return {
                "id": "x",
                "geometry": {"type": "LineString", "coordinates": [[-77.0, 38.9], [-77.0, 38.91]]},
                "properties": {"vehicle_impact": "all-lanes-closed", "lanes": lanes},
            }

        closed = wz.parse_feature(event([{"type": "sidewalk", "status": "closed"}]), "md")
        kept = wz.parse_feature(event([{"type": "sidewalk", "status": "open"}]), "md")
        unsaid = wz.parse_feature(event([{"type": "general", "status": "closed"}]), "md")
        assert (closed.on_foot, kept.on_foot, unsaid.on_foot) == (True, False, None)

    def test_the_routers_limits_are_kept(self) -> None:
        # 100 closures of about 330 m: more than the budget holds. (This test had 40, which fit,
        # and found some left out only because two were by a point placed: since hunt K3 such a
        # closure is left out beyond the point, so it now needs more than fit.)
        many = [
            wz.Zone(f"md-{n}", "md", wz.CLOSED, 0, line, None, None, None, None)
            for n in range(100)
            for line in [((-77.0 + n * 0.0004, 38.9), (-77.0 + n * 0.0004, 38.903))]
        ]
        plan = wz.for_plan(many, AT, [(-77.0, 38.9), (-76.96, 38.903)], {"md": "current"})
        perimeter, vertices = wz.budget_used(plan.exclude)
        assert vertices <= wz.MAX_VERTICES and perimeter <= wz.PERIMETER_BUDGET_M
        assert plan.excluded and plan.unexcluded
        assert len(plan.excluded) + len(plan.unexcluded) == 100


def _arc(radius_m: float, length_m: float, step_m: float = 10.0) -> list[tuple[float, float]]:
    """A road on a curve of `radius_m`, a point every `step_m`, as (lon, lat) near DC."""
    lat0, lon0 = 38.95, -77.0
    k = math.pi / 180 * 6_371_008.8
    points = []
    for n in range(int(length_m // step_m) + 1):
        angle = n * step_m / radius_m
        x, y = radius_m * math.sin(angle), radius_m * (1 - math.cos(angle))
        points.append((lon0 + x / (k * math.cos(math.radians(lat0))), lat0 + y / k))
    return points


def _inside(point, ring) -> bool:
    """Even-odd point in polygon, on (lon, lat)."""
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:], strict=False):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


class TestTheStripCoversTheRoad:
    """Audit 2026-10-29 (P2): thinned to 5 points, the strip round a closed road on a long
    curve drifted off the road, and the blocks in the middle of the curve stayed routable.
    Every point of the trimmed road must lie inside its strip, so every cross street meets
    it."""

    def covered(self, line, trim_m: float = wz.TRIM_M) -> list[tuple[float, float]]:
        ring = wz.line_ring(line, trim_m)
        lat0 = line[0][1]
        trimmed = wz._trim([wz._xy(lon, lat, lat0) for lon, lat in line], trim_m)
        missed = [
            p
            for p in wz._samples(trimmed, 5.0)[1:-1]
            if not _inside(wz._lonlat(p[0], p[1], lat0), ring)
        ]
        assert len(ring) <= 2 * wz.MAX_LINE_POINTS + 1
        return missed

    @pytest.mark.parametrize(("radius", "length"), [(800, 1257), (1500, 1571), (200, 600)])
    def test_a_curved_closure_is_covered_along_its_length(self, radius, length) -> None:
        assert self.covered(_arc(radius, length)) == []

    def test_a_long_winding_closure_is_widened_to_stay_on_the_road(self) -> None:
        # A reviewer closure can be 6.2 mi (10 km) long: a winding one has too many bends
        # for the points allowed, so its strip is wider, never off the road.
        lat0, lon0 = 38.95, -77.0
        k = math.pi / 180 * 6_371_008.8
        line = [
            (
                lon0 + x / (k * math.cos(math.radians(lat0))),
                lat0 + 40 * math.sin(2 * math.pi * x / 1_000) / k,
            )
            for x in range(0, 10_001, 10)
        ]
        assert self.covered(line) == []
        ring = wz.line_ring(line, wz.TRIM_M)
        lats = [lat for _lon, lat in ring]
        # Wider than 6 m either side, but not by more than the road's own swing.
        assert 80 / 111_000 < max(lats) - min(lats) < 130 / 111_000

    def test_a_straight_closure_keeps_its_two_points(self) -> None:
        ring = wz.line_ring([(-77.03, 38.950), (-77.03, 38.951), (-77.03, 38.953)], wz.TRIM_M)
        assert len(ring) == 5

    def test_a_sharp_turn_keeps_its_full_width(self) -> None:
        corner = [(-77.03, 38.950), (-77.03, 38.952), (-77.0275, 38.952)]
        assert self.covered(corner) == []
        ring = wz.line_ring(corner)
        lat0 = corner[0][1]
        bx, by = wz._xy(-77.03, 38.952, lat0)
        # 5.5 m out from each leg, just short of the bend, is inside: the corner is mitred,
        # not cut across (that left about 4.2 m there).
        for x, y in ((bx - 5.5, by - 1.0), (bx + 1.0, by + 5.5)):
            assert _inside(wz._lonlat(x, y, lat0), ring)


class TestTheClosuresKeptOnALongRide:
    def test_a_dozen_closures_on_curved_roads_near_a_ride_are_all_routed_round(self) -> None:
        """Each closure is a quarter circle of 800 m radius (about 1.26 km of road), whose ring
        keeps the curve: a dozen of them along a ride are all left out of the route, not
        warned of as "may be closed"."""

        def curve(n: int) -> tuple[tuple[float, float], ...]:
            lon0, lat0, radius = -77.10 + n * 0.02, 38.90, 800.0
            m_lat = math.pi / 180 * 6_371_008.8
            m_lon = m_lat * math.cos(math.radians(lat0))
            return tuple(
                (
                    lon0 + radius * math.cos(a) / m_lon,
                    lat0 + radius * math.sin(a) / m_lat,
                )
                for a in (math.radians(90 * i / 40) for i in range(41))
            )

        curved = [
            wz.Zone(f"md-curve-{n}", "md", wz.CLOSED, 0, curve(n), None, None, None, None)
            for n in range(12)
        ]
        assert all(len(wz.polygon(z)) > 15 for z in curved)
        plan = wz.for_plan(curved, AT, [(-77.12, 38.89), (-76.86, 38.91)], {"md": "current"})
        assert not plan.unexcluded
        assert len(plan.excluded) == 12

    def test_closures_by_the_start_and_end_come_before_one_off_the_way(self) -> None:
        # DC to Baltimore: one closure by each end, on the way; one by the middle of the
        # stops' box but 4 km off the line between them.
        points = [(-77.03, 38.90), (-76.61, 39.29)]

        def closure(name, lon, lat):
            return wz.Zone(name, "md", wz.CLOSED, 0, ((lon, lat), (lon, lat + 0.003)), None,
                           None, None, None)  # fmt: skip

        start = closure("start", -77.02, 38.91)
        end = closure("end", -76.62, 39.28)
        aside = closure("aside", -76.86, 39.06)
        rings, fitted, left = wz.fit_polygons([aside, start, end], points, 0.0,
                                              wz.MAX_VERTICES - 6)  # fmt: skip
        assert [z.zone_id for z in fitted] == ["start"]
        rings, fitted, left = wz.fit_polygons([aside, start, end], points)
        assert [z.zone_id for z in fitted] == ["start", "end", "aside"]
        # A single point still ranks as before.
        rings, fitted, left = wz.fit_polygons([aside, start, end], (-76.86, 39.06))
        assert fitted[0].zone_id == "aside"


class TestAlong:
    def test_a_zone_the_route_runs_along_is_found_with_its_metres(self) -> None:
        (passage,) = wz.along(NORTH, [zones()["md-wz-closed-bikes"]])
        # The zone starts about 556 m up the route, and is trimmed 20 m at each end.
        assert 560 < passage.from_m < 590 and 860 < passage.to_m < 890

    def test_a_street_the_route_only_crosses_is_not_along_it(self) -> None:
        assert wz.along(EAST, [zones()["md-wz-closed-bikes"]]) == []
        crossing = [(-77.0320, 38.9515), (-77.0280, 38.9515)]
        assert wz.along(crossing, [zones()["md-wz-closed-bikes"]]) == []

    # A trail 4 mi (6.4 km) long, north along x = -77.03, and the metres of a latitude degree.
    TRAIL = wz.Zone("t", "reviewer", wz.CLOSED, 0, ((-77.03, 38.90), (-77.03, 38.958)),
                    "Trail", None, None, None)  # fmt: skip
    M = 1 / 111_195

    def test_a_long_closure_ridden_in_part_is_found_where_it_is_ridden(self) -> None:
        """Under 60% of it, as when the destination is halfway along a closed trail."""
        for ridden_m in (150, 2_000, 3_500):
            turn = 38.91 + ridden_m * self.M
            route = [(-77.05, 38.91), (-77.03, 38.91), (-77.03, turn), (-77.01, turn)]
            (passage,) = wz.along(route, [self.TRAIL])
            assert passage.to_m - passage.from_m == pytest.approx(ridden_m, abs=60)

    def test_a_closure_ridden_in_two_stretches_is_two_passages(self) -> None:
        """Not one from the first metre to the last, over the miles ridden elsewhere."""
        m = self.M
        for ridden_m in (300, 1_700):  # under and over 60% of it in all
            left, back = 38.92 + ridden_m * m, 38.92 + 2_000 * m
            route = [(-77.05, 38.92), (-77.03, 38.92), (-77.03, left), (-77.06, left),
                     (-77.06, back), (-77.03, back), (-77.03, back + ridden_m * m),
                     (-77.05, back + ridden_m * m)]  # fmt: skip
            found = wz.along(route, [self.TRAIL])
            assert [round(p.to_m - p.from_m) for p in found] == [
                pytest.approx(ridden_m, abs=60)
            ] * 2, found
            # Ridden out and back is one stretch, not many.
            there = [(-77.03, 38.92), (-77.03, left)]
            assert len(wz.along([*there, (-77.03, 38.92)], [self.TRAIL])) == 1

    def test_a_long_closure_crossed_met_or_ridden_a_few_metres_is_not_ridden(self) -> None:
        end = 38.958
        for route in (
            # Straight across, and at a slant.
            [(-77.05, 38.92), (-77.01, 38.92)],
            [(-77.035, 38.915), (-77.025, 38.925)],
            # A jog of 60 m along it between two offset streets.
            [(-77.05, 38.92), (-77.03, 38.92), (-77.03, 38.92 + 60 * self.M),
             (-77.01, 38.92 + 60 * self.M)],
            # Up to its far end and off, touching it, and on from its end the way it runs.
            [(-77.05, end), (-77.03, end), (-77.01, end)],
            [(-77.03, end), (-77.03, end + 0.02)],
            # Crossed again and again, 1 mi apart: no one stretch of it is ridden.
            [(-77.05, 38.91), (-77.02, 38.91), (-77.02, 38.925), (-77.05, 38.925),
             (-77.05, 38.94), (-77.02, 38.94)],
        ):  # fmt: skip
            assert wz.along(route, [self.TRAIL]) == [], route

    def test_the_trail_beside_a_long_closed_one_is_not_it(self) -> None:
        """The Capital Crescent Trail, 30 to 50 ft from the C&O towpath for about 1 mi."""
        towpath = [
            wz.Zone(f"t{n}", "nps", wz.CLOSED, 0, tuple(map(tuple, line)), "Towpath",
                    None, None, None)
            for n, line in enumerate(park_alerts.trail_lines("choh", 0, 6))
        ]  # fmt: skip
        assert towpath
        assert wz.along(_reference_route("trail-bethesda-loop.gpx"), towpath) == []

    def test_a_crossing_far_off_does_not_stretch_the_part_ridden(self) -> None:
        route = [(-77.05, 38.91), (-77.03, 38.91), (-77.03, 38.92), (-77.01, 38.92),
                 (-77.01, 38.94), (-77.05, 38.94)]  # fmt: skip
        (passage,) = wz.along(route, [self.TRAIL])
        assert passage.to_m - passage.from_m == pytest.approx(0.01 * 111_195, abs=60)


def _along_every_segment(coordinates, zones):
    """`along` as it was before audit round 3, S27: each zone's box tested against every
    segment of the route. The grid must give exactly what this gives."""
    if len(coordinates) < 2:
        return []
    lat0 = coordinates[0][1]
    route = [wz._xy(c[0], c[1], lat0) for c in coordinates]
    cumulative = [0.0]
    for a, b in zip(route, route[1:], strict=False):
        cumulative.append(cumulative[-1] + math.dist(a, b))
    xs = [p[0] for p in route]
    ys = [p[1] for p in route]
    box = (min(xs) - 100, min(ys) - 100, max(xs) + 100, max(ys) + 100)
    found = []
    for zone in zones:
        points = [wz._xy(lon, lat, lat0) for lon, lat in zone.line]
        zx = [x for x, _ in points]
        zy = [y for _, y in points]
        if max(zx) < box[0] or min(zx) > box[2] or max(zy) < box[1] or min(zy) > box[3]:
            continue
        if wz._length(points) < 1.0:
            continue
        samples = wz._samples(wz._trim(points, wz.TRIM_M))
        near_box = (
            min(zx) - wz.ALONG_M,
            min(zy) - wz.ALONG_M,
            max(zx) + wz.ALONG_M,
            max(zy) + wz.ALONG_M,
        )
        nearby = [
            i
            for i in range(len(route) - 1)
            if min(xs[i], xs[i + 1]) <= near_box[2]
            and max(xs[i], xs[i + 1]) >= near_box[0]
            and min(ys[i], ys[i + 1]) <= near_box[3]
            and max(ys[i], ys[i + 1]) >= near_box[1]
        ]
        if not nearby:
            continue
        met = []
        for s in samples:
            best, at = math.inf, 0.0
            for i in nearby:
                a, b = route[i], route[i + 1]
                d = wz._to_segment(s, a, b)
                if d < best - 0.01:
                    seg = math.dist(a, b)
                    t = (
                        0.0
                        if seg == 0
                        else max(
                            0.0,
                            min(
                                1.0,
                                ((s[0] - a[0]) * (b[0] - a[0]) + (s[1] - a[1]) * (b[1] - a[1]))
                                / seg**2,
                            ),
                        )
                    )
                    best, at = d, cumulative[i] + t * seg
            met.append((best, at))
        near = [at for off, at in met if off <= wz.ALONG_M]
        if len(near) < wz.ALONG_SHARE * len(samples):
            near = wz._ridden(samples, met, wz.ALONG_M)
        found += [wz.Passage(zone, start, end) for start, end in wz._stretches(near)]
    return sorted(found, key=lambda p: (p.from_m, p.zone.zone_id))


def _reference_route(name: str) -> list[tuple[float, float]]:
    import re

    text = (
        Path(__file__).resolve().parent.parent / "fixtures" / "reference-routes" / name
    ).read_text()
    return [
        (float(lon), float(lat))
        for lat, lon in re.findall(r'<trkpt lat="([-0-9.]+)" lon="([-0-9.]+)"', text)
    ]


@pytest.mark.parametrize(
    "name",
    [
        "2026-04-dcbp.gpx",
        "group-crit-mass-jan.gpx",
        "trail-bethesda-loop.gpx",
        "rural-group-tnl.gpx",
    ],
)
def test_along_on_the_grid_finds_exactly_what_every_segment_found(name: str) -> None:
    """Audit round 3, S27(a): `along` looks only at the route's segments in the grid cells round
    each zone. On the reference routes, with zones laid along them, beside them, across them
    and away from them, it finds the same passages, metre for metre, in the same order."""
    import random

    route = _reference_route(name)
    assert len(route) > 50
    rng = random.Random(name)
    found_zones = list(zones().values())
    for n in range(300):
        i = rng.randrange(len(route) - 1)
        j = min(len(route) - 1, i + rng.randrange(1, 30))
        # Along the route (offset a little, up to past ALONG_M), across it, or anywhere near.
        dx, dy = rng.uniform(-0.0004, 0.0004), rng.uniform(-0.0004, 0.0004)
        kind = n % 3
        if kind == 0:
            line = tuple((lon + dx, lat + dy) for lon, lat in route[i : j + 1])
        elif kind == 1:
            lon, lat = route[i]
            line = ((lon - 0.002, lat + dy), (lon + 0.002, lat - dy))
        else:
            lon, lat = route[i]
            line = ((lon + dx * 20, lat + dy * 20), (lon + dx * 25, lat - dy * 25))
        found_zones.append(wz.Zone(f"z{n}", "dc", wz.CLOSED, 0.0, line, None, None, None, None))
    fast = wz.along(route, found_zones)
    assert fast == _along_every_segment(route, found_zones)
    assert len(fast) > 20, "the zones laid along the route are found"


def test_along_looks_only_at_the_segments_round_each_zone(monkeypatch) -> None:
    """Audit round 3, S27(a): the route is put on the grid once per call, and each zone near it
    is box-tested against the segments in its cells, not every segment of the line."""
    route = _reference_route("rural-group-tnl.gpx")
    built, looked = [], []
    real_init, real_segments = wz.RouteGrid.__init__, wz.RouteGrid.segments

    def init(self, coordinates):
        built.append(len(coordinates))
        real_init(self, coordinates)

    def segments(self, *box):
        found = real_segments(self, *box)
        looked.append(len(found))
        return found

    monkeypatch.setattr(wz.RouteGrid, "__init__", init)
    monkeypatch.setattr(wz.RouteGrid, "segments", segments)
    middle = route[len(route) // 2 : len(route) // 2 + 10]
    zone_list = [
        wz.Zone(f"z{n}", "dc", wz.CLOSED, 0.0, tuple(middle), None, None, None, None)
        for n in range(3)
    ]
    assert len(wz.along(route, zone_list)) == 3
    assert built == [len(route)]
    assert len(looked) == 3 and all(0 < n < (len(route) - 1) / 4 for n in looked), looked


class TestTheWords:
    def test_one_short_line_said_and_the_source_in_small_print(self) -> None:
        # The owner, 2026-10-17: "the statement is way too verbose. We can cite our sources
        # without all that extra noise." No ": " either, which Ride would cut at.
        zone = zones()["md-wz-closed-unknown"]
        text = wz.heads_up(zone)
        assert text == "Sample Avenue eastbound has every lane closed ahead; bike access unclear."
        assert wz.heads_up(zones()["md-wz-closed-bikes"]).endswith(" marked closed ahead.")
        assert (
            wz.citation(zone) == "Source: Maryland DOT SHA work zones (WZDx, CC0), until Nov 30."
        )  # 00:00 UTC, in Eastern time

    def test_where_the_detour_leaves_the_standard_way(self) -> None:
        zone = zones()["md-wz-closed-bikes"]
        assert wz.split_words(zone) == f"Going around a closure on {zone.road}."
        assert wz.split_words(None) == "Going around a closed road."

    @staticmethod
    def unnamed(description, on_foot=None):
        return wz.Zone(
            "reviewer-1", "reviewer", wz.CLOSED, 0, (), None, description, None, None,
            on_foot=on_foot,
        )  # fmt: skip

    def test_a_closure_with_no_road_is_named_by_the_street_its_description_begins_with(self):
        zone = self.unnamed("Elm Avenue NW closed: a market at Oak Circle")
        assert wz.heads_up(zone) == "Elm Avenue NW marked closed ahead."
        assert wz.split_words(zone) == "Going around a closure on Elm Avenue NW."
        block = self.unnamed("Elm Ave NW, Oak Circle to Q St: closed to traffic")
        assert wz.said_road(block) == "Elm Ave NW"

    def test_a_street_named_further_in_is_not_taken_for_it(self):
        for said in ("Closed between Oak Street and Elm Avenue", "Market at Oak Street", None):
            assert wz.said_road(self.unnamed(said)) is None
            assert wz.heads_up(self.unnamed(said)) == "The road marked closed ahead."

    def test_a_closed_road_the_route_runs_on_says_to_walk_through(self):
        zone = self.unnamed("Elm Avenue closed")
        walk = "Elm Avenue marked closed ahead. Walk through or choose another way."
        assert wz.on_it_words(zone) == walk
        # Not to someone on foot, nor where it is closed on foot too.
        closed = "Elm Avenue marked closed ahead."
        assert wz.on_it_words(zone, on_foot=True) == closed
        shut = self.unnamed("Elm Avenue closed", True)
        assert wz.on_it_words(shut) == wz.on_it_words(shut, on_foot=True) == closed

    def test_a_description_s_own_words_are_not_a_street(self):
        for said in (
            "Emergency Road work at Elm Street",
            "Full Closure Main Street",
            "Northbound Connecticut Avenue closed",
            "Elm Road Work",
        ):
            assert wz.said_road(self.unnamed(said)) is None, said
        assert wz.said_road(self.unnamed("West Street closed")) == "West Street"

    def test_a_closure_is_red_and_a_penalty_orange(self) -> None:
        z = zones()
        assert wz.severity(z["md-wz-closed-bikes"]) == "red"
        assert wz.severity(z["md-wz-closed-unknown"]) == "red"
        assert wz.severity(z["md-wz-shoulder"]) == "orange"


def test_the_map_s_nearness_matches_measuring_every_segment_and_is_quick() -> None:
    """core.workzones._RouteIndex (the MCP tester, 2026-10-19): a 100 mi loop's map pass took
    the plan past the web server's 60 s. The index gives the same distance for every zone within
    the map's reach, and inf only for zones beyond it."""
    import random
    import time as clock

    from core import workzones as site
    from routemaker import workzones as zrules

    rng = random.Random(7)
    # A loop round DC: about 100 mi of line in 20 m steps' worth of vertices.
    loop = [
        (
            -77.03 + 0.12 * math.cos(t / 4000 * 2 * math.pi),
            38.9 + 0.1 * math.sin(t / 4000 * 2 * math.pi),
        )
        for t in range(4001)
    ]
    zones = []
    for n in range(600):
        lon, lat = -77.03 + rng.uniform(-0.16, 0.16), 38.9 + rng.uniform(-0.14, 0.14)
        line = ((lon, lat), (lon + rng.uniform(-0.003, 0.003), lat + rng.uniform(-0.003, 0.003)))
        zones.append(zrules.Zone(f"z{n}", "dc", zrules.CLOSED, 0.0, line, None, None, None, None))

    def every_segment(zone):
        lat0 = zone.line[0][1]
        route = [zrules._xy(c[0], c[1], lat0) for c in loop]
        return min(zrules._distance_to_line(zrules._xy(x, y, lat0), route) for x, y in zone.line)

    started = clock.monotonic()
    index = site._RouteIndex(loop, site.MAP_NEAR_M)
    fast = [index.near(zone) for zone in zones]
    took = clock.monotonic() - started
    for zone, near in zip(zones, fast, strict=True):
        slow = every_segment(zone)
        if slow <= site.MAP_NEAR_M:
            assert near == pytest.approx(slow), zone.zone_id
        else:
            assert near > site.MAP_NEAR_M, zone.zone_id
    assert took < 2.0, took
