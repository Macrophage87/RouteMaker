"""Reach (Stephen, 2026-11-04): POST /api/reach, where a rider can be in 15, 30, 45 and 60 min.

The router is replaced at its one network function (`core.routing._transport`), as the
nearest-place tests do: what each isochrone call asks for (graph, costing, contours, reverse),
how several points combine, the calm layer, the places counted inside a ring and the refusals.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from test_coverage_areas import two_areas  # noqa: F401  (a fixture)
from test_route_api import FakeRouter, db  # noqa: F401  (db: the fixture the route tests use)

from core import presets, reach, routing
from routemaker import workzones as wz

pytestmark = pytest.mark.usefixtures("weekday_clock")

PATH = "/api/reach"

# Northwest DC, and a second point 0.02 degrees east (about a mile).
HERE = [-77.05, 38.90]
EAST = [-77.03, 38.90]


def square(lon: float, lat: float, half: float) -> dict:
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [lon - half, lat - half],
                [lon + half, lat - half],
                [lon + half, lat + half],
                [lon - half, lat + half],
                [lon - half, lat - half],
            ]
        ],
    }


def isochrone_answer(payload: dict) -> dict:
    """Squares about the location, 0.002 degrees across per minute of each contour."""
    location = payload["locations"][0]
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"contour": c["time"], "metric": "time"},
                "geometry": square(location["lon"], location["lat"], 0.001 * c["time"]),
            }
            for c in payload["contours"]
        ],
    }


@pytest.fixture
def router(monkeypatch):
    def install(fake: FakeRouter) -> FakeRouter:
        monkeypatch.setattr(routing, "_transport", fake)
        return fake

    return install


@pytest.fixture
def no_places(monkeypatch):
    monkeypatch.setattr(
        reach, "places", lambda: {"metro": [], "racks": [], "food": [], "sights": []}
    )


def post(client, body):
    return client.post(PATH, data=json.dumps(body), content_type="application/json")


def calls(fake: FakeRouter) -> list[dict]:
    return [payload for url, payload in fake.calls if url.endswith("/isochrone")]


@pytest.fixture
def fresh_zones():
    from core import workzones

    workzones.forget()
    yield
    workzones.forget()


def store_zones(zones) -> None:
    from core import workzones
    from core.models import BikeshareFeedCache

    BikeshareFeedCache.objects.create(
        key=workzones.KEY,
        payload={"feeds": {"md": {"read_at": datetime.now(UTC).isoformat(),
                                  "zones": [z.to_json() for z in zones]}}},
        fetched_at=datetime.now(UTC),
    )  # fmt: skip


def closed(zone_id, zone_line, on_foot=None) -> wz.Zone:
    until = datetime.now(UTC) + timedelta(days=30)
    return wz.Zone(zone_id, "md", wz.CLOSED, 0, tuple(zone_line), "Side Road", None, None, until,
                   on_foot=on_foot)  # fmt: skip


@pytest.mark.django_db
@pytest.mark.usefixtures("no_places")
class TestRings:
    def test_four_rings_15_to_60_minutes_by_default_smallest_first(self, client, router) -> None:
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        response = post(client, {"points": [HERE], "preset": "default"})
        assert response.status_code == 200, response.content
        body = response.json()
        assert body["minutes"] == [15, 30, 45, 60]
        (group,) = body["groups"]
        assert [r["minutes"] for r in group["rings"]] == [15, 30, 45, 60]
        areas = [r["area_sq_mi"] for r in group["rings"]]
        assert areas == sorted(areas) and areas[0] > 0
        assert group["rings"][0]["geometry"]["type"] == "Polygon"
        (payload,) = calls(fake)
        assert payload["contours"] == [{"time": 15}, {"time": 30}, {"time": 45}, {"time": 60}]
        assert payload["polygons"] is True
        assert "reverse" not in payload

    def test_rings_ride_the_ride_types_own_graph_and_traffic_setting(self, client, router) -> None:
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        post(client, {"points": [HERE], "preset": "default", "stress": 10})
        (payload,) = calls(fake)
        assert payload["costing"] == "bicycle"
        assert payload["costing_options"]["bicycle"]["use_roads"] == presets.use_roads_for(10)

    def test_a_lower_traffic_tolerance_asks_for_calmer_ways(self, client, router) -> None:
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        post(client, {"points": [HERE], "preset": "default", "stress": 10})
        post(client, {"points": [HERE], "preset": "default", "stress": 70})
        direct, calm = calls(fake)
        assert (
            calm["costing_options"]["bicycle"]["use_roads"]
            < direct["costing_options"]["bicycle"]["use_roads"]
        )

    def test_above_low_stress_the_rings_are_low_stresss_and_say_so(self, client, router) -> None:
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        body = post(client, {"points": [HERE], "preset": "default", "stress": 100}).json()
        assert body["stress_used"] == presets.STRESS_TODAYS_TOP
        (payload,) = calls(fake)
        assert payload["costing_options"]["bicycle"]["use_roads"] == 0

    @pytest.mark.parametrize(
        "preset",
        sorted(set(presets.PRESETS) - reach.NOT_YET - reach.ON_FOOT),
    )
    def test_every_bike_ride_type_has_rings(self, client, router, preset) -> None:
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        response = post(client, {"points": [HERE], "preset": preset})
        assert response.status_code == 200, response.content
        assert response.json()["preset"] == preset
        assert calls(fake)[0]["costing"] == "bicycle"

    def test_the_old_avoid_gravel_box_rides_as_a_plan_with_it_does(self, client, router) -> None:
        """A plan with the box ticked on a rider's own bike is planned as Road Bike; so are
        its rings. Elsewhere the box is dropped, as a plan drops it."""
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        ticked = post(client, {"points": [HERE], "preset": "default", "avoid_gravel": True})
        assert ticked.status_code == 200, ticked.content
        assert ticked.json()["preset"] == presets.ROAD_BIKE
        post(client, {"points": [HERE], "preset": presets.ROAD_BIKE})
        as_box, as_road_bike = calls(fake)
        assert as_box["costing_options"] == as_road_bike["costing_options"]
        novice = post(client, {"points": [HERE], "preset": "novice", "avoid_gravel": True})
        assert novice.status_code == 200 and novice.json()["preset"] == "novice"
        post(client, {"points": [HERE], "preset": "novice"})
        boxed, plain = calls(fake)[2:]
        assert boxed["costing_options"] == plain["costing_options"]

    def test_walk_and_run_go_on_foot(self, client, router) -> None:
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        post(client, {"points": [HERE], "preset": "walk"})
        post(client, {"points": [HERE], "preset": "run", "run_pace_kmh": 12.0})
        walk, run = calls(fake)
        assert walk["costing"] == "pedestrian" and run["costing"] == "pedestrian"
        assert run["costing_options"]["pedestrian"]["walking_speed"] == 12.0
        assert walk["costing_options"]["pedestrian"]["walking_speed"] < 6

    def test_bikeshare_rides_the_share_bike_as_its_plan_does(self, client, router) -> None:
        """Audit 2026-11-05: the classic's 13 km/h, Bikeshare's stress and the classic's hills,
        not Default's bike."""
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        body = post(client, {"points": [HERE], "preset": "bikeshare"}).json()
        assert body["preset"] == "bikeshare"
        (payload,) = calls(fake)
        bicycle = payload["costing_options"]["bicycle"]
        assert bicycle["cycling_speed"] == presets.BIKESHARE_CLASSIC_SPEED_KMH
        assert bicycle["use_roads"] == presets.use_roads_for(presets.BIKESHARE_STRESS)
        classic = presets.BIKESHARE_BIKES[presets.BIKE_CLASSIC]
        assert bicycle["use_hills"] == presets.use_hills_for(classic.hills)
        assert body["stress_used"] == min(presets.BIKESHARE_STRESS, reach.CALM_STRESS)

    def test_all_paved_and_fewer_turns_reach_the_rings(self, client, router) -> None:
        """Review 2026-12-02, R2: the rings are the ride's as the plan prices it."""
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        body = {"points": [HERE], "preset": "default", "paved": True, "fewer_turns": True}
        assert post(client, body).status_code == 200
        bicycle = calls(fake)[0]["costing_options"]["bicycle"]
        assert bicycle["avoid_bad_surfaces"] == presets.PAVED_SURFACE_AVOIDANCE
        assert bicycle["maneuver_penalty"] == presets.FEWER_TURNS_PENALTY_S
        assert post(client, {**body, "turn_cost_s": 45}).status_code == 200
        assert calls(fake)[-1]["costing_options"]["bicycle"]["maneuver_penalty"] == 45

    def test_bikeshare_with_assist_rides_the_share_e_bike(self, client, router) -> None:
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        response = post(client, {"points": [HERE], "preset": "bikeshare", "assist": True})
        assert response.status_code == 200, response.content
        (payload,) = calls(fake)
        bicycle = payload["costing_options"]["bicycle"]
        assert bicycle["cycling_speed"] == presets.BIKESHARE_EBIKE_SPEED_KMH
        ebike = presets.BIKESHARE_BIKES[presets.BIKE_EBIKE]
        assert bicycle["use_hills"] == presets.use_hills_for(ebike.hills)

    def test_a_run_ring_has_the_runs_own_settings(self, client, router) -> None:
        from core import run_plan

        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        post(client, {"points": [HERE], "preset": "run", "run_pace_kmh": 12.0, "hills": -50})
        (payload,) = calls(fake)
        pedestrian = payload["costing_options"]["pedestrian"]
        assert pedestrian["use_tracks"] == run_plan.USE_TRACKS
        assert pedestrian["use_living_streets"] == run_plan.USE_LIVING_STREETS
        assert pedestrian["use_hills"] == presets.use_hills_for(-50)
        night = post(client, {"points": [HERE], "preset": "run", "when": "night"}).json()
        assert night["preset"] == "run"
        assert calls(fake)[-1]["costing_options"]["pedestrian"]["use_lit"] == (
            run_plan.USE_LIT_AFTER_DARK
        )

    def test_a_run_ring_is_dark_by_the_sun_where_it_starts(
        self,
        client,
        router,
        monkeypatch,
        two_areas,  # noqa: F811
    ) -> None:
        # Still light in Naples at 5:45 pm on 23 December, dark in Washington.
        at = datetime(2026, 12, 23, 22, 45, tzinfo=UTC)
        monkeypatch.setattr(reach.work_zones, "ride_moment", lambda when, now=None: at)
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        for point in ([-81.7948, 26.1420], HERE):
            answer = post(client, {"points": [point], "preset": "run", "when": "weekday_offpeak"})
            assert answer.status_code == 200, answer.content
        naples, washington = (p["costing_options"]["pedestrian"] for p in calls(fake))
        assert "use_lit" not in naples and "use_lit" in washington

    def test_mountain_bike_rings_say_the_trail_level_is_not_held(self, client, router) -> None:
        router(FakeRouter({"isochrone": isochrone_answer}))
        mtb = post(client, {"points": [HERE], "preset": presets.MOUNTAIN_BIKE}).json()
        assert mtb["trail_level_applied"] is False
        assert (
            post(client, {"points": [HERE], "preset": "default"}).json()["trail_level_applied"]
            is None
        )

    def test_the_transit_ride_types_have_no_rings_yet(self, client, router) -> None:
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        response = post(client, {"points": [HERE], "preset": "bike-transit"})
        assert response.status_code in (400, 422)
        assert calls(fake) == []

    def test_to_is_the_routers_reverse_isochrone(self, client, router) -> None:
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        body = post(client, {"points": [HERE], "preset": "default", "direction": "to"}).json()
        assert body["direction"] == "to"
        assert calls(fake)[0]["reverse"] is True

    def test_minutes_are_held_to_5_to_60(self, client, router) -> None:
        router(FakeRouter({"isochrone": isochrone_answer}))
        assert post(
            client, {"points": [HERE], "preset": "default", "minutes": [90]}
        ).status_code in (
            400,
            422,
        )
        body = post(client, {"points": [HERE], "preset": "default", "minutes": [20, 10]}).json()
        assert body["minutes"] == [10, 20]

    def test_mass_rides_locked_slider_is_held(self, client, router) -> None:
        router(FakeRouter({"isochrone": isochrone_answer}))
        response = post(client, {"points": [HERE], "preset": "mass-ride", "stress": 90})
        assert response.status_code in (400, 422)


@pytest.mark.django_db
@pytest.mark.usefixtures("no_places", "fresh_zones")
class TestClosures:
    def test_a_bike_ring_leaves_out_a_closure_as_far_as_it_reaches(self, client, router) -> None:
        """Audit 2026-11-05: a 60 minute ring at 18 km/h reaches about 18 km; a closure 12 km
        out (past the closures' own 5 km margin) is left out of it too."""
        far = [(-77.055, 39.008), (-77.045, 39.008)]
        store_zones([closed("md-far", far)])
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        post(client, {"points": [HERE], "preset": "default"})
        (payload,) = calls(fake)
        assert payload["exclude_polygons"] == [wz.polygon(closed("md-far", far))]
        # A 15 minute ring reaches about 4.5 km: the closure is not looked for.
        post(client, {"points": [HERE], "preset": "default", "minutes": [15]})
        assert "exclude_polygons" not in calls(fake)[-1]

    def test_walk_and_run_rings_go_round_a_closure_shut_on_foot(self, client, router) -> None:
        """As a Walk or a Run plan does (`workzones.foot_zones`); a closure whose source does not
        say it shuts the way on foot is not left out."""
        shut = [(-77.0455, 38.9010), (-77.0445, 38.9010)]
        unsaid = [(-77.0455, 38.8990), (-77.0445, 38.8990)]
        store_zones([closed("md-shut", shut, True), closed("md-unsaid", unsaid, None)])
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        post(client, {"points": [HERE], "preset": "walk", "minutes": [15]})
        post(client, {"points": [HERE], "preset": "run", "minutes": [15]})
        walk, run = calls(fake)
        ring = wz.polygon(closed("md-shut", shut, True))
        assert walk["exclude_polygons"] == [ring]
        assert run["exclude_polygons"] == [ring]


@pytest.mark.django_db
@pytest.mark.usefixtures("no_places")
class TestSeveralPoints:
    def test_any_is_one_set_of_rings_covering_both(self, client, router) -> None:
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        # 5 min squares are 0.01 degrees across, 0.02 apart: the union is twice one.
        one = post(client, {"points": [HERE], "preset": "default", "minutes": [5]}).json()
        both = post(client, {"points": [HERE, EAST], "preset": "default", "minutes": [5]}).json()
        assert len(calls(fake)) == 3
        (group,) = both["groups"]
        assert group["point"] is None
        assert group["rings"][0]["area_sq_mi"] == pytest.approx(
            2 * one["groups"][0]["rings"][0]["area_sq_mi"], rel=0.02
        )

    def test_all_is_where_every_point_reaches(self, client, router) -> None:
        router(FakeRouter({"isochrone": isochrone_answer}))
        body = post(client, {"points": [HERE, EAST], "preset": "default", "combine": "all"}).json()
        rings = body["groups"][0]["rings"]
        # 15 min squares are 0.03 degrees across, 0.02 apart: they overlap; and 5 min ones not.
        assert rings[0]["area_sq_mi"] > 0
        smaller = post(
            client,
            {"points": [HERE, EAST], "preset": "default", "combine": "all", "minutes": [5]},
        ).json()
        assert smaller["groups"][0]["rings"][0]["geometry"] is None
        assert smaller["groups"][0]["rings"][0]["area_sq_mi"] == 0

    def test_each_is_a_set_of_rings_per_point(self, client, router) -> None:
        router(FakeRouter({"isochrone": isochrone_answer}))
        body = post(client, {"points": [HERE, EAST], "preset": "default", "combine": "each"}).json()
        assert [g["point"] for g in body["groups"]] == [0, 1]

    def test_at_most_five_points(self, client, router) -> None:
        router(FakeRouter({"isochrone": isochrone_answer}))
        response = post(client, {"points": [HERE] * 6, "preset": "default"})
        assert response.status_code in (400, 422)

    def test_a_point_off_the_map_is_left_out_and_named(self, client, router) -> None:
        def answer(payload):
            if payload["locations"][0]["lon"] == EAST[0]:
                return routing.RouterRefused(400, 171, "No suitable edges near location")
            return isochrone_answer(payload)

        router(FakeRouter({"isochrone": answer}))
        body = post(client, {"points": [HERE, EAST], "preset": "default"}).json()
        assert body["unplaced"] == [1]
        assert len(body["groups"]) == 1

    def test_no_point_on_the_map_is_a_sentence_to_say(self, client, router) -> None:
        router(FakeRouter({"isochrone": routing.RouterRefused(400, 171, "No suitable edges")}))
        response = post(client, {"points": [HERE], "preset": "default"})
        assert response.status_code == 422
        assert "ride type" in response.json()["error"]


@pytest.mark.django_db
@pytest.mark.usefixtures("no_places")
class TestCalm:
    def test_calm_is_the_same_rings_at_low_stress(self, client, router) -> None:
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        body = post(
            client, {"points": [HERE], "preset": "default", "stress": 40, "calm": True}
        ).json()
        assert body["calm"]["stress"] == presets.STRESS_TODAYS_TOP
        own, calm = calls(fake)
        assert calm["costing_options"]["bicycle"]["use_roads"] == 0
        assert own["costing_options"]["bicycle"]["use_roads"] > 0

    def test_no_calm_layer_where_it_would_say_nothing(self, client, router) -> None:
        fake = router(FakeRouter({"isochrone": isochrone_answer}))
        for body in (
            {"points": [HERE], "preset": "default", "stress": 90, "calm": True},
            {"points": [HERE], "preset": "mass-ride", "calm": True},
            {"points": [HERE], "preset": "walk", "calm": True},
            {"points": [HERE, EAST], "preset": "default", "combine": "each", "calm": True},
        ):
            assert post(client, body).json()["calm"] is None, body
        assert len(calls(fake)) == 1 + 1 + 1 + 2

    def test_the_answer_says_whether_calm_streets_can_show_anything(self, client, router) -> None:
        """The page hides Calm streets where it would draw nothing, so it is never a dead box."""
        router(FakeRouter({"isochrone": isochrone_answer}))
        for body, offered in (
            ({"points": [HERE], "preset": "default", "stress": 40, "calm": False}, True),
            ({"points": [HERE], "preset": "default", "stress": 90, "calm": True}, False),
            ({"points": [HERE], "preset": "mass-ride", "calm": True}, False),
            ({"points": [HERE], "preset": "walk", "calm": True}, False),
        ):
            assert post(client, body).json()["calm_offered"] is offered, body


@pytest.mark.django_db
def test_places_inside_each_ring_are_counted(client, router, monkeypatch) -> None:
    near = (HERE[0] + 0.005, HERE[1], "Near")
    far = (HERE[0] + 0.04, HERE[1], "Far")
    away = (HERE[0] + 1, HERE[1], "Away")
    monkeypatch.setattr(
        reach,
        "places",
        lambda: {"metro": [far, near, away], "racks": [near], "food": [], "sights": [far]},
    )
    router(FakeRouter({"isochrone": isochrone_answer}))
    body = post(client, {"points": [HERE], "preset": "default", "minutes": [15, 60]}).json()
    small, large = body["groups"][0]["rings"]
    assert small["places"] == {"metro": 1, "racks": 1, "food": 0, "sights": 0}
    assert large["places"] == {"metro": 2, "racks": 1, "food": 0, "sights": 1}
    assert body["groups"][0]["metro_stations"] == ["Near", "Far"]


def test_the_place_files_are_read() -> None:
    reach.places.cache_clear()
    found = reach.places()
    assert len(found["metro"]) > 50
    assert all(len(found[kind]) > 100 for kind in ("racks", "food", "sights"))


def test_area_is_in_ground_units() -> None:
    from django.contrib.gis.geos import GEOSGeometry

    # 0.01 degrees square at 38.9 N: 1,113 m x 866 m of ground, about 0.372 sq mi.
    geom = GEOSGeometry(json.dumps(square(-77.0, 38.9, 0.005)), srid=4326)
    assert reach.area_sq_m(geom) / reach.SQ_M_PER_SQ_MI == pytest.approx(0.372, rel=0.01)


def test_a_ring_that_crosses_itself_is_fixed_to_areas_only(caplog) -> None:
    """Valhalla's simplifying can cross a ring over itself. Before: the fixed shape could be a
    collection with lines in it, which the overlap and the GeoJSON could not take (a 500), and
    asking `.valid` first logged GEOS's reason with a coordinate of the rider's place in it."""
    import logging

    caplog.set_level(logging.DEBUG)
    bowtie = {
        "type": "Polygon",
        "coordinates": [
            [[-77.0, 38.9], [-76.99, 38.91], [-76.99, 38.9], [-77.0, 38.91], [-77.0, 38.9]]
        ],
    }
    answer = {"features": [{"geometry": bowtie, "properties": {"contour": 15}}]}
    (ring,) = reach._rings_from(answer, [15])
    assert ring.geom_type in ("Polygon", "MultiPolygon") and ring.valid and not ring.empty
    assert "38.9" not in caplog.text and "-77" not in caplog.text
