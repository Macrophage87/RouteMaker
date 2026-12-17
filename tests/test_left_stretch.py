# ruff: noqa: F811 (the route tests' fixtures, imported by name)
"""A ride's automatic re-route plans on from the street the rider turned onto, not back round to
the stretch of the planned line they just left (the owner, 2026-12-16: "people will make turns
due to current conditions, like a right turn at a red light or pedestrian traffic in a spot. It
shouldn't just try putting back on the route.")."""

from __future__ import annotations

import json
import math

import pytest
from test_route_api import (  # noqa: F401 (fixtures)
    VERTICES,
    good_body,
    post,
    router,
    segments,
    standard_router,
)

from core import routing
from core import workzones as core_zones
from routemaker import workzones as wz

LAT = 38.9
M_LAT = 1 / 111_195
M_LON = 1 / (111_195 * math.cos(math.radians(LAT)))
START = (-77.03, LAT)
# The planned line ran north through the rider's corner; the rider turned east off it there.
LEFT = ((-77.03, LAT - 20 * M_LAT), (-77.03, LAT + 250 * M_LAT))
RIDER = (-77.03 + 20 * M_LON, LAT)


def body(coordinates, distance_m: float) -> dict:
    return {"geometry": {"coordinates": [list(c) for c in coordinates]}, "distance_m": distance_m}


# Round the block and back up the stretch left, and on east from the street turned onto.
BACK = body([RIDER, (-77.03 + 100 * M_LON, LAT), (-77.03 + 100 * M_LON, LAT + 100 * M_LAT),
             (-77.03, LAT + 100 * M_LAT), (-77.03, LAT + 400 * M_LAT)], 2000.0)  # fmt: skip
ON = body([RIDER, (-77.03 + 400 * M_LON, LAT), (-77.03 + 400 * M_LON, LAT + 400 * M_LAT)], 2100.0)


@pytest.fixture(autouse=True)
def _no_crossings(monkeypatch):
    monkeypatch.setattr(core_zones, "crossings", lambda lines, schema=None: [() for _ in lines])


class TestRidesLeft:
    def test_a_route_back_up_the_stretch_rides_it(self) -> None:
        assert core_zones.rides_left(BACK["geometry"]["coordinates"], LEFT, [RIDER])

    def test_a_route_on_from_the_new_street_does_not(self) -> None:
        assert not core_zones.rides_left(ON["geometry"]["coordinates"], LEFT, [RIDER])

    def test_crossing_the_stretch_is_not_riding_it(self) -> None:
        across = [
            (-77.03 - 200 * M_LON, LAT + 150 * M_LAT),
            (-77.03 + 200 * M_LON, LAT + 150 * M_LAT),
        ]
        assert not core_zones.rides_left(across, LEFT, [RIDER])

    def test_the_corner_by_the_rider_is_not_riding_it(self) -> None:
        # A U-turn back to the corner and the way the rider came: by the rider only.
        corner = [RIDER, (-77.03, LAT), (-77.03, LAT - 20 * M_LAT)]
        assert not core_zones.rides_left(corner, LEFT, [RIDER])


class TestLeftRings:
    def test_the_riders_corner_stays_open(self) -> None:
        rings = core_zones.left_rings(LEFT, [RIDER])
        assert rings
        lats = [lat for ring in rings for _, lat in ring]
        # Nothing within NEAR_POINT_M of the rider, 20 m from the corner: the street they are
        # on keeps its edge.
        assert min(lats) > LAT + 40 * M_LAT
        assert max(lats) < LAT + 231 * M_LAT  # trimmed at its far end

    def test_a_stretch_of_one_point_leaves_nothing_out(self) -> None:
        assert core_zones.left_rings(LEFT[:1], [RIDER]) == []


class TestPlanOnward:
    @pytest.fixture
    def planned(self, monkeypatch):
        asked: list[routing.Dials] = []

        def install(onward):
            def fake_plan(points, preset_name, dials=None, **_):
                asked.append(dials)
                if not dials.left:
                    return BACK
                if isinstance(onward, Exception):
                    raise onward
                return onward

            monkeypatch.setattr(routing, "plan", fake_plan)
            return asked

        return install

    def onward(self, **kw):
        dials = routing.Dials(left=LEFT, ride_replan=True, **kw)
        return routing.plan_onward([list(RIDER), [-77.02, 38.91]], "default", dials=dials)

    def test_the_route_back_is_planned_again_without_the_stretch(self, planned) -> None:
        asked = planned(ON)
        assert self.onward() is ON
        assert [d.left for d in asked] == [(), LEFT]

    def test_the_route_back_is_kept_where_it_saves_half_a_mile(self, planned) -> None:
        planned(body(ON["geometry"]["coordinates"], 2000.0 + routing.UTURN_SAVING_M))
        assert self.onward() is BACK

    def test_after_two_u_turns_the_way_on_is_kept_whatever_going_back_saves(self, planned) -> None:
        far = body(ON["geometry"]["coordinates"], 2000.0 + 10 * routing.UTURN_SAVING_M)
        planned(far)
        assert self.onward(heading=90.0, ahead_only=True) is far

    @pytest.mark.parametrize("error", [routing.NoRoute("none"), routing.DeadlineExceeded("late")])
    def test_no_other_route_keeps_the_route_back(self, planned, error) -> None:
        planned(error)
        assert self.onward() is BACK

    def test_a_route_clear_of_the_stretch_is_planned_once(self, monkeypatch) -> None:
        asked = []
        monkeypatch.setattr(routing, "plan", lambda *a, dials=None, **k: asked.append(dials) or ON)
        assert self.onward() is ON
        assert [d.left for d in asked] == [()]

    def test_no_stretch_is_planned_once(self, monkeypatch) -> None:
        asked = []
        monkeypatch.setattr(
            routing, "plan", lambda *a, dials=None, **k: asked.append(dials) or BACK
        )
        dials = routing.Dials(ride_replan=True)
        assert routing.plan_onward([list(RIDER), [-77.02, 38.91]], "default", dials=dials) is BACK
        assert len(asked) == 1


db = pytest.mark.django_db


@db
@pytest.mark.usefixtures("weekday_clock")
class TestThroughTheApi:
    # The fake router's route runs east along VERTICES from the start: its first 250 m is the
    # stretch left.
    STRETCH = [list(VERTICES[0]), [VERTICES[0][0] + 0.003, LAT]]

    def test_the_stretch_is_left_out_of_the_second_plan_but_not_by_the_rider(
        self, client, segments, router, monkeypatch
    ) -> None:
        fake = standard_router()
        sent: list[dict] = []

        def transport(url, payload, timeout):
            sent.append({"url": url, **json.loads(json.dumps(payload))})
            return fake(url, payload, timeout)

        router(fake)
        monkeypatch.setattr(routing, "_transport", transport)
        response = post(client, {**good_body(), "ride_replan": True, "left_line": self.STRETCH})
        assert response.status_code == 200, response.content
        routes = [p for p in sent if p["url"].endswith("/route")]
        assert not routes[0].get("exclude_polygons")
        rings = [r for p in routes for r in p.get("exclude_polygons") or []]
        assert rings, "the stretch was never left out"
        start = VERTICES[0]
        nearest = min(math.dist(((lon - start[0]) / M_LON, (lat - start[1]) / M_LAT), (0, 0))
                      for ring in rings for lon, lat in ring)  # fmt: skip
        assert nearest > wz.NEAR_POINT_M - 1

    def test_the_stretch_is_read_on_a_ride_re_plan_only(
        self, client, segments, router, monkeypatch
    ) -> None:
        router(standard_router())
        seen: list[routing.Dials] = []
        real = routing.plan_onward

        def spy(points, preset_name, dials=None, **kw):
            seen.append(dials)
            return real(points, preset_name, dials=dials, **kw)

        monkeypatch.setattr(routing, "plan_onward", spy)
        assert post(client, {**good_body(), "left_line": self.STRETCH}).status_code == 200
        assert seen[-1].left == ()
        assert (
            post(
                client, {**good_body(), "ride_replan": True, "left_line": self.STRETCH}
            ).status_code
            == 200
        )
        assert seen[-1].left == tuple(tuple(p) for p in self.STRETCH)

    def test_a_stretch_past_fifty_points_is_refused(self, client, router) -> None:
        fake = router(standard_router())
        line = [[-77.03, LAT + i * 1e-5] for i in range(51)]
        assert (
            post(client, {**good_body(), "ride_replan": True, "left_line": line}).status_code == 400
        )
        assert fake.calls == []
