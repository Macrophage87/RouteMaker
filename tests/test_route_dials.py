"""POST /api/route's sliders, ride time and facility breakdown (PUBLIC-DIALS).

The owner, 2026-09-27: sliders for traffic stress and hilliness on every ride
type, three ride-time settings, the four facility classes, and Cargo Bike.
The router is the same fake as tests/test_route_api.py's; the segment table is
real, because the breakdown is a PostGIS join.
"""

from __future__ import annotations

import dataclasses
import json
import math
from datetime import UTC, datetime

import pytest
from django.conf import settings
from django.db import connection
from test_route_api import (
    VERTICES,
    FakeRouter,
    as_sent,
    clock,  # noqa: F401, F811 - a fixture, used by name
    goat_road_costing,
    good_body,
    post,
    route_answer,
    standard_router,
    timed,
    trace_answer,
)

from core import ferries, presets, refine, ride_figures, routing, segment_info
from routemaker import climbs, hill_cost, ridetime

# A route test plans a weekday ride unless it says otherwise: the weekend router
# is chosen by the day the suite runs on (conftest `weekday_clock`).
pytestmark = pytest.mark.usefixtures("weekday_clock")


db = pytest.mark.django_db

FACILITY_KEYS = {"path", "protected", "lane", "none", "unknown"}


@pytest.fixture
def router(monkeypatch):
    def install(fake: FakeRouter) -> FakeRouter:
        monkeypatch.setattr(routing, "_transport", fake)
        return fake

    return install


@pytest.fixture
def facility_segments(segment_schemas):
    """Way 101 a path; way 202 a painted lane, then a road closed to cars at weekends."""
    live, _staging = segment_schemas
    rows = [
        (101, 0, 1, VERTICES[0:2], "path", []),
        (202, 0, 3, VERTICES[1:3], "lane", []),
        (202, 1, 2, VERTICES[2:4], "none", ["weekend"]),
    ]
    with connection.cursor() as cursor:
        for way, ordinal, tier, line, facility, when in rows:
            wkt = "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in line) + ")"
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, facility, car_free_when) "
                "VALUES (%s, %s, ST_GeomFromText(%s, 4326), %s, 'test', %s, %s::text[])",
                [way, ordinal, wkt, tier, facility, when],
            )
    return live


def sent_options(fake: FakeRouter) -> dict:
    return fake.calls[0][1]["costing_options"]["bicycle"]


@db
class TestTheSlidersReachTheRouter:
    @pytest.mark.parametrize(
        "name",
        sorted(
            set(presets.PRESETS)
            - {*presets.BIKESHARE_PRESETS, *presets.TRANSIT_PRESETS, presets.RUN}
        ),
    )
    def test_absent_dials_are_the_presets_start(
        self, name, client, facility_segments, router, settings
    ):
        # Router calls in turn, so the first is the ride's own: on the pool, Fast's most direct
        # candidate (`routing._fast_ahead`) is asked beside it and can land first.
        settings.ROUTER_PARALLEL_CALLS = 1
        fake = router(standard_router())
        body = post(client, good_body(name)).json()
        start = presets.PRESETS[name]
        assert body["dials"]["stress"] == presets.stress_start(name)
        assert body["dials"]["hills"] == start.hills
        assert sent_options(fake)["use_roads"] == presets.use_roads_for(presets.stress_start(name))
        assert sent_options(fake)["use_hills"] == presets.use_hills_for(start.hills)

    @pytest.mark.parametrize(
        "name",
        sorted(
            set(presets.PRESETS)
            - {"mass-ride", *presets.BIKESHARE_PRESETS, *presets.TRANSIT_PRESETS, presets.RUN}
        ),
    )
    @pytest.mark.parametrize(("stress", "use_roads"), [(0, 1.0), (35, 0.55), (70, 0.1), (100, 0.0)])
    def test_stress_is_use_roads_run_backwards(
        self, name, stress, use_roads, client, facility_segments, router
    ):
        fake = router(standard_router())
        response = post(client, {**good_body(name), "stress": stress})
        assert response.status_code == 200
        # But the hill seek's plain road route, asked at Road Bike's own costing
        # (`routing.hill_seek`).
        road = presets.costing(presets.ROAD_BIKE)["bicycle"]["avoid_bad_surfaces"]
        own = [
            p
            for _, p in fake.calls
            if name != "mountain-goat"
            or p["costing_options"]["bicycle"]["avoid_bad_surfaces"] != road
        ]
        assert own and all(p["costing_options"]["bicycle"]["use_roads"] == use_roads for p in own)
        assert response.json()["dials"]["stress"] == stress

    @pytest.mark.parametrize(("hills", "use_hills"), [(-100, 0.0), (-50, 0.5), (0, 1.0)])
    def test_hills_below_the_detent_is_use_hills(
        self, hills, use_hills, client, facility_segments, router, settings
    ):
        # In turn: on the pool the middle's route is asked beside the first.
        settings.ROUTER_PARALLEL_CALLS = 1
        fake = router(standard_router())
        assert post(client, {**good_body(), "hills": hills}).status_code == 200
        assert sent_options(fake)["use_hills"] == use_hills
        # Below the detent the alternatives are weighed for sustained grades.
        assert ("alternates" in fake.calls[0][1]) == (hills < 0)

    def test_more_stress_never_means_more_use_roads(self):
        values = [presets.use_roads_for(s) for s in range(0, 101, 5)]
        assert values == sorted(values, reverse=True)
        values = [presets.use_hills_for(h) for h in range(-100, 1, 5)]
        assert values == sorted(values)

    def test_the_other_dials_are_the_presets(self, client, facility_segments, router, settings):
        # In turn: on the pool the middle's route is asked beside the first.
        settings.ROUTER_PARALLEL_CALLS = 1
        fake = router(standard_router())
        post(client, {**good_body("group-ride"), "stress": 10, "hills": -10})
        expected = presets.costing("group-ride", 10, -10)["bicycle"]
        assert sent_options(fake) == {**expected, "ferry_cost": ferries.WAIT_S}
        # The preset's own table is not retuned by a request.
        assert presets.PRESETS["group-ride"].costing_options["use_roads"] == presets.use_roads_for(
            40
        )

    def test_carrying_people_starts_the_stress_slider_higher(
        self, client, facility_segments, router
    ):
        fake = router(standard_router())
        body = post(client, {**good_body("cargo"), "carrying": "people"}).json()
        assert body["dials"]["carrying"] == "people"
        assert body["dials"]["stress"] == presets.CARGO_CARRYING_STRESS["people"]
        assert body["dials"]["stress"] > presets.CARGO_CARRYING_STRESS["cargo"]
        assert sent_options(fake)["use_roads"] < presets.use_roads_for(presets.DEFAULT_STRESS)
        # The slider still moves from there.
        router(standard_router())
        moved = post(client, {**good_body("cargo"), "carrying": "people", "stress": 20}).json()
        assert moved["dials"]["stress"] == 20

    def test_cargo_defaults_to_carrying_cargo(self, client, facility_segments, router):
        router(standard_router())
        assert post(client, good_body("cargo")).json()["dials"]["carrying"] == "cargo"
        router(standard_router())
        assert post(client, good_body("default")).json()["dials"]["carrying"] is None


@db
class TestRefusedDials:
    @pytest.mark.parametrize(
        "extra",
        [
            {"stress": 101},
            {"stress": -1},
            {"stress": 50.5},
            {"stress": "50"},
            {"stress": True},
            {"hills": 101},
            {"hills": -101},
            {"hills": None, "stress": [1]},
            {"when": "someday"},
            {"when": "Weekend"},
            {"carrying": "goats"},
            {"carrying": "people"},
            {"hills": "50"},
            {"hills": 20.0},
            {"hills": True},
        ],
    )
    def test_bad_dials_are_a_400_before_the_router(self, extra, client, facility_segments, router):
        fake = router(standard_router())
        response = post(client, {**good_body("default"), **extra})
        assert response.status_code == 400
        assert "error" in response.json()
        assert fake.calls == []

    @pytest.mark.parametrize("carrying", ["goats", "Cargo", "", 1])
    def test_a_load_cargo_bike_has_no_start_for_is_a_400(
        self, carrying, client, facility_segments, router
    ):
        """On the ride type that does carry, not only on one that does not:
        with the type loosened this reached `preset.carrying[...]` and was a
        500 (mutation review r1, A11)."""
        fake = router(standard_router())
        response = post(client, {**good_body("cargo"), "carrying": carrying})
        assert response.status_code == 400
        assert "error" in response.json()
        assert fake.calls == []

    def test_mass_ride_does_not_seek_climbs(self, client, facility_segments, router):
        fake = router(standard_router())
        response = post(client, {**good_body("mass-ride"), "hills": 1})
        assert response.status_code == 400
        assert fake.calls == []
        router(standard_router())
        assert post(client, {**good_body("mass-ride"), "hills": 0}).status_code == 200


@db
class TestRideTime:
    @pytest.mark.parametrize("when", ridetime.WHENS)
    def test_the_router_is_told_the_settings_time(self, when, client, facility_segments, router):
        fake = router(standard_router())
        body = post(client, {**good_body(), "when": when}).json()
        assert body["dials"]["when"] == when
        assert fake.calls[0][1]["date_time"] == {
            "type": 3,
            "value": routing.planning_time(when=when),
        }

    def test_absent_is_the_moment_the_plan_is_made(self, client, facility_segments, router):
        fake = router(standard_router())
        body = post(client, good_body()).json()
        assert body["dials"]["when"] == routing.default_when()
        assert fake.calls[0][1]["date_time"]["value"] == routing.planning_time(
            when=routing.default_when()
        )

    @pytest.mark.parametrize(
        ("now", "when", "told"),
        [
            # 08:30 in Washington on Tuesday 29 September: morning rush.
            (datetime(2026, 9, 29, 12, 30, tzinfo=UTC), "weekday_rush", "2026-10-06T08:00"),
            # 20:00 on Friday 2 October there, Saturday already in UTC: off-peak.
            (datetime(2026, 10, 3, 0, 0, tzinfo=UTC), "weekday_offpeak", "2026-10-06T12:00"),
            # 22:00 that Friday: night (OWNER-DECISIONS 469c), told the next Tuesday 22:00.
            (datetime(2026, 10, 3, 2, 0, tzinfo=UTC), "night", "2026-10-06T22:00"),
            # Saturday noon there.
            (datetime(2026, 10, 3, 16, 0, tzinfo=UTC), "weekend", "2026-10-10T09:00"),
        ],
    )
    def test_absent_is_the_setting_of_the_clock_in_washington(
        self, client, facility_segments, router, monkeypatch, now, when, told
    ):
        """Pinned to a clock, not to `default_when()` itself, which a test
        cannot fail against (mutation review r1, R9 and RT21)."""
        monkeypatch.setattr(routing.timezone, "now", lambda: now)
        fake = router(standard_router())
        body = post(client, good_body()).json()
        assert body["dials"]["when"] == when
        assert fake.calls[0][1]["date_time"]["value"] == told


@db
class TestFacilityBreakdown:
    def test_the_breakdown_sums_to_the_traced_length(self, client, facility_segments, router):
        router(standard_router())
        body = post(client, {**good_body(), "when": "weekday_rush"}).json()
        facility = body["facility_m"]
        assert set(facility) == FACILITY_KEYS
        assert sum(facility.values()) == pytest.approx(sum(body["stress_m"].values()))
        # Way 101: 900 m of path; way 202 400 m lane and 400 m street; 303 unknown.
        assert facility == pytest.approx(
            {"path": 900.0, "protected": 0.0, "lane": 400.0, "none": 400.0, "unknown": 500.0}
        )

    def test_a_weekend_closure_is_a_path_only_at_the_weekend(
        self, client, facility_segments, router
    ):
        router(standard_router())
        weekend = post(client, {**good_body(), "when": "weekend"}).json()["facility_m"]
        router(standard_router())
        offpeak = post(client, {**good_body(), "when": "weekday_offpeak"}).json()["facility_m"]
        assert weekend["path"] - offpeak["path"] == pytest.approx(400.0)
        assert offpeak["none"] - weekend["none"] == pytest.approx(400.0)

    def test_a_weekend_closure_is_tier_1_only_at_the_weekend(
        self, client, facility_segments, router
    ):
        """Way 202's second segment is tier 2 with cars on it and closed to
        them at the weekend, when it is what the weekend graph routes it as."""
        router(standard_router())
        weekend = post(client, {**good_body(), "when": "weekend"}).json()["stress_m"]
        router(standard_router())
        weekday = post(client, {**good_body(), "when": "weekday_rush"}).json()["stress_m"]
        assert weekend["1"] - weekday["1"] == pytest.approx(400.0)
        assert weekday["2"] - weekend["2"] == pytest.approx(400.0)
        assert sum(weekend.values()) == pytest.approx(sum(weekday.values()))

    def test_a_live_schema_without_the_columns_is_all_unknown(
        self, client, facility_segments, router, monkeypatch
    ):
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {facility_segments}.segment DROP COLUMN car_free_when")
            cursor.execute(f"ALTER TABLE {facility_segments}.segment DROP COLUMN facility")
        segment_info.forget_columns()
        router(standard_router())
        body = post(client, good_body()).json()
        assert body["facility_m"]["unknown"] == pytest.approx(sum(body["stress_m"].values()))
        assert body["stress_m"]["3"] == pytest.approx(400.0)


def _trip(vertices, length_km, elevations):
    return route_answer([(vertices, length_km, elevations)])["trip"]


FLAT = [10.0, 10.0, 10.0, 10.0]
HILLY = [10.0, 40.0, 10.0, 60.0]
STEEPEST = [10.0, 90.0, 10.0, 120.0]


def seeking_router(alternates) -> FakeRouter:
    return FakeRouter(
        {
            "route": {
                "trip": _trip(VERTICES, 2.0, FLAT),
                "alternates": [{"trip": _trip(VERTICES, km, elev)} for km, elev in alternates],
            },
            "trace_attributes": trace_answer(VERTICES, [(101, 0, 4, 2.0)]),
        }
    )


@db
class TestSeekingClimbs:
    def test_past_the_detent_the_router_is_asked_for_alternatives(
        self, client, facility_segments, router
    ):
        fake = router(seeking_router([(2.2, HILLY)]))
        body = post(client, {**good_body("mountain-goat"), "hills": 60}).json()
        request = fake.calls[0][1]
        assert request["alternates"] == routing.SEEK_ALTERNATES
        assert request["costing_options"]["bicycle"]["use_hills"] == 1.0
        assert body["hills_seek"]["candidates"] == 2
        assert body["hills_seek"]["chosen"] == 1
        assert body["hills_seek"]["extra_climb_m"] > 0
        assert body["distance_m"] == pytest.approx(2200.0)

    def test_the_budget_binds(self, client, facility_segments, router):
        # At 60 the budget is 1.3 times the direct route: 2.8 km is past it.
        router(seeking_router([(2.8, STEEPEST), (2.4, HILLY)]))
        body = post(client, {**good_body("mountain-goat"), "hills": 60}).json()
        assert body["hills_seek"]["chosen"] == 2
        router(seeking_router([(2.8, STEEPEST), (2.4, HILLY)]))
        body = post(client, {**good_body("mountain-goat"), "hills": 100}).json()
        assert body["hills_seek"]["chosen"] == 1

    def test_the_closures_are_looked_up_as_far_out_as_the_climb_search_can_go(
        self, client, facility_segments, router, monkeypatch
    ):
        """Audit 2026-11-05: a climb search may go half again the direct way, past the closures'
        own 5 km margin round the points on a long ride; they are looked up that far out."""
        from core import workzones

        reaches = []
        real = workzones.plan_zones

        def plan_zones(*args, **kwargs):
            reaches.append(kwargs.get("reach_m", 0.0))
            return real(*args, **kwargs)

        monkeypatch.setattr(workzones, "plan_zones", plan_zones)
        router(seeking_router([(2.2, HILLY)]))
        points = good_body("mountain-goat")["points"]
        post(client, {**good_body("mountain-goat"), "hills": 100})
        assert reaches[0] == pytest.approx(routing.zones_reach_m(points, True, 100, None))
        assert reaches[0] > 0
        # 30 km apart at the top of the slider: about 10 km either side of the line.
        a, b = [-77.2, 38.9], [-76.85, 38.9]
        straight = routing.haversine(routing.Point(*a), routing.Point(*b))
        reach = routing.zones_reach_m([a, b], True, 100, None)
        assert reach == pytest.approx(straight * math.sqrt(1.95**2 - 1) / 2, rel=1e-2)
        assert routing.zones_reach_m([a, b], False, 0, None) == 0.0
        # A plan sized to a target: up to its ceiling.
        assert routing.zones_reach_m([a, a], False, 0, 40_000) == pytest.approx(25_000)

    def test_the_extra_climb_is_over_the_direct_routes_own(self, client, facility_segments, router):
        """RT9: on a direct route that climbs too, what is reported is the
        difference, not the chosen route's whole climb."""
        direct, hilly = _trip(VERTICES, 2.0, HILLY), _trip(VERTICES, 2.2, STEEPEST)
        router(
            FakeRouter(
                {
                    "route": {"trip": direct, "alternates": [{"trip": hilly}]},
                    "trace_attributes": trace_answer(VERTICES, [(101, 0, 4, 2.0)]),
                }
            )
        )
        body = post(client, {**good_body("mountain-goat"), "hills": 100}).json()
        assert body["hills_seek"]["chosen"] == 1
        assert routing._climb_of(direct) > 0
        assert body["hills_seek"]["extra_climb_m"] == pytest.approx(
            routing._climb_of(hilly) - routing._climb_of(direct), abs=0.1
        )

    def test_on_a_plan_for_ice_a_climb_must_be_worth_the_icy_descent_it_brings(
        self, client, facility_segments, router
    ):
        """The all-types panel of 2026-12-10 (B6): Mountain Goat priced no ice at all. A
        candidate's ice price now counts with its waits, so a climb that comes down a long
        10% descent is chosen on a dry day and not when ice is expected, and the card says
        the route is adjusted."""
        up = [10.0 + 2.0 * i for i in range(41)]
        down = [up[-1] - 3.0 * i for i in range(1, 27)]
        router(seeking_router([(2.2, up + down)]))
        dry = post(client, {**good_body("mountain-goat"), "hills": 100}).json()
        assert dry["hills_seek"]["chosen"] == 1 and dry["ice"] is None
        router(seeking_router([(2.2, up + down)]))
        iced = post(client, {**good_body("mountain-goat"), "hills": 100, "ice": "expected"}).json()
        assert iced["hills_seek"]["chosen"] == 0
        assert iced["ice"]["applied"] is True

    def test_the_search_asks_for_every_alternative_the_routers_allow(self):
        """RT3: the routers' `max_alternates`, in every variant's config."""
        import json
        from pathlib import Path

        configs = sorted((Path(settings.BASE_DIR) / "valhalla").glob("valhalla-*.json"))
        assert len(configs) == 8
        for path in configs:
            limits = json.loads(path.read_text())["service_limits"]
            assert routing.SEEK_ALTERNATES == limits["max_alternates"], path.name

    def test_nothing_climbs_more_keeps_the_direct_route(self, client, facility_segments, router):
        router(seeking_router([(2.1, FLAT)]))
        body = post(client, {**good_body("mountain-goat"), "hills": 100}).json()
        assert body["hills_seek"]["chosen"] == 0
        assert body["hills_seek"]["extra_climb_m"] == 0

    def test_at_or_below_the_detent_there_is_no_search(self, client, facility_segments, router):
        router(standard_router())
        assert post(client, {**good_body("mountain-goat"), "hills": 0}).json()["hills_seek"] is None

    def test_a_via_point_seeks_leg_by_leg_without_alternatives(
        self, client, facility_segments, router
    ):
        """Residual panel 2026-12-11, Mountain Goat 1: a plan with a stop got no climb search
        at all. The router gives no alternatives past two points; the seek runs leg by leg."""
        fake = router(standard_router())
        points = [list(VERTICES[0]), list(VERTICES[2]), list(VERTICES[-1])]
        body = post(client, {"points": points, "preset": "mountain-goat", "hills": 50}).json()
        assert "alternates" not in fake.calls[0][1]
        assert body["hills_seek"]["limited"] is None
        assert body["hills_seek"]["climb_seek"] is not None
        assert body["hills_seek"]["chosen"] == 0

    def test_a_leg_of_a_plan_with_a_stop_gets_the_routers_alternatives(
        self, client, facility_segments, router
    ):
        """r7 panel 2026-12-11, Mountain Goat 2.2: the one-way's climb came from a router
        alternative, and the router gives alternatives between two points only, so the loop
        of the same pair climbed less than its one-way. Each leg sought is asked once for
        its alternatives, and each joins the candidates as the plan with that leg replaced."""
        whole = route_answer([(VERTICES[:3], 1.0, FLAT), (VERTICES[2:], 1.0, FLAT)])
        # Another way on from the stop, by a street to the north.
        north = [VERTICES[2], (VERTICES[3][0], VERTICES[3][1] + 0.003), VERTICES[-1]]
        hilly_leg = route_answer([(north, 1.1, _ramp(40.0, 800.0))])["trip"]

        class LegAlternates(FakeRouter):
            def __call__(self, url: str, payload: dict, timeout: float) -> dict:
                locations = payload.get("locations") or []
                if url.endswith("/route") and "alternates" in payload:
                    self.calls.append((url, payload))
                    assert len(locations) == 2
                    second = locations[0]["lon"] == pytest.approx(VERTICES[2][0])
                    leg = whole["trip"]["legs"][1 if second else 0]
                    return {
                        "trip": {"legs": [leg], "summary": leg["summary"]},
                        "alternates": [{"trip": hilly_leg}] if second else [],
                    }
                return super().__call__(url, payload, timeout)

        fake = router(
            LegAlternates(
                {"route": whole, "trace_attributes": trace_answer(VERTICES, [(101, 0, 4, 2.0)])}
            )
        )
        points = [list(VERTICES[0]), list(VERTICES[2]), list(VERTICES[-1])]
        body = post(client, {"points": points, "preset": "mountain-goat", "hills": 100}).json()
        asked = [payload for _url, payload in fake.calls if "alternates" in payload]
        # One call a leg, each between that leg's two points, the plan's own asked without.
        assert len(asked) == 2 and "alternates" not in fake.calls[0][1]
        assert all(p["type"] == "break" for one in asked for p in one["locations"])
        seek = body["hills_seek"]
        assert seek["climb_seek"]["alternates"] == {"asked": 2, "found": 1}
        assert seek["chosen"] == 1 and seek["worth"]["climb_m"] == pytest.approx(40.0)
        assert seek["worth"]["extra_m"] == pytest.approx(100.0)

    def test_a_plain_loop_seeks_leg_by_leg(self, client, facility_segments, router):
        """Residual panel 2026-12-11, Mountain Goat 1: Rosslyn to East Falls Church and back
        climbed less than the one-way, with no climb search (`limited: loop`)."""
        fake = router(standard_router())
        points = [list(VERTICES[0]), list(VERTICES[-1])]
        body = post(
            client, {"points": points, "preset": "mountain-goat", "hills": 50, "loop": True}
        ).json()
        assert "alternates" not in fake.calls[0][1]
        assert body["hills_seek"]["limited"] is None
        assert body["hills_seek"]["climb_seek"] is not None

    def test_a_loop_past_the_seeks_span_still_says_it_is_a_loop(self, facility_segments, router):
        """Review 2026-12-02, R4: where a loop is not sought, the reason given is the loop, not
        stops the rider did not add."""
        router(standard_router())
        points = [list(VERTICES[0]), list(VERTICES[-1])]
        body = routing.plan(
            points, "mountain-goat", long_ride=True, dials=routing.Dials(hills=50, loop=True)
        )
        assert body["hills_seek"]["limited"] == "loop"

    def test_a_long_ride_does_not_search(self, facility_segments, router):
        fake = router(standard_router())
        points = [list(VERTICES[0]), list(VERTICES[-1])]
        body = routing.plan(points, "mountain-goat", long_ride=True, dials=routing.Dials(hills=50))
        assert "alternates" not in fake.calls[0][1]
        assert body["hills_seek"]["limited"] == "long_ride"


@db
def test_a_span_past_the_search_limit_does_not_search(facility_segments, router):
    fake = router(standard_router())
    far = [[-77.05, 38.9], [-77.05 + 0.6, 38.9]]  # about 52 km of straight line
    assert (
        routing.haversine(routing.Point(*far[0]), routing.Point(*far[1])) > routing.SEEK_MAX_SPAN_M
    )
    body = routing.plan(far, "mountain-goat", dials=routing.Dials(hills=50))
    assert "alternates" not in fake.calls[0][1]
    assert body["hills_seek"]["limited"] == "long_ride"
    near = [[-77.05, 38.9], [-77.05 + 0.5, 38.9]]  # about 43 km
    fake = router(seeking_router([(2.2, HILLY)]))
    routing.plan(near, "mountain-goat", dials=routing.Dials(hills=50))
    assert fake.calls[0][1]["alternates"] == routing.SEEK_ALTERNATES


def test_choose_climb_prefers_the_first_on_a_tie():
    trips = [_trip(VERTICES, 2.0, HILLY), _trip(VERTICES, 2.0, HILLY)]
    assert routing.choose_climb(trips, 1.5) == 0


def _climb(line, busy: bool, climb_id: str = "c"):
    from core import hillseek

    length = sum(
        routing.haversine(routing.Point(*a), routing.Point(*b))
        for a, b in zip(line, line[1:], strict=False)
    )
    return hillseek.Climb(
        id=climb_id,
        category="4",
        length_m=length,
        gain_m=60.0,
        grade_pct=5.0,
        line=tuple(line),
        busy=busy,
    )


# Two ways from VERTICES[0] to VERTICES[-1]: one up a climb on a street 1,000 ft (333 m)
# north, one up a climb on a street 1,000 ft south.
_N = [
    VERTICES[0],
    (VERTICES[1][0], VERTICES[0][1] + 0.003),
    (VERTICES[3][0], VERTICES[0][1] + 0.003),
    VERTICES[-1],
]
_S = [
    VERTICES[0],
    (VERTICES[1][0], VERTICES[0][1] - 0.003),
    (VERTICES[3][0], VERTICES[0][1] - 0.003),
    VERTICES[-1],
]


class TestChooseClimb:
    """The owner, 2026-11-08 (hunts P3, V7): "Skip busy climbs if there's a better calm one,
    yes, unless intentionally chosen", and no doubling back to climb."""

    def trips(self, north_climb: float, south_climb: float) -> list[dict]:
        return [
            _trip(VERTICES, 3.0, FLAT),
            _trip(_N, 3.4, [10.0, 10.0 + north_climb, 10.0 + north_climb, 10.0]),
            _trip(_S, 3.4, [10.0, 10.0 + south_climb, 10.0 + south_climb, 10.0]),
        ]

    def climbs(self, north_busy=True, south_busy=False):
        return [
            _climb(_N[1:3], north_busy, "north"),
            _climb(_S[1:3], south_busy, "south"),
        ]

    def test_lts4_on_the_way_to_a_climb_gives_way_to_a_calm_climb_about_as_good(self):
        """r7 panel 2026-12-11, Mountain Goat 2.4: 208 m of Massachusetts Avenue at LTS 4
        ridden to reach a sought climb. The busy-climb guard read the climb's own roads only."""
        trips = self.trips(100.0, 90.0)
        prices = {0: (0.0, 0.0), 1: (0.0, 0.0), 2: (0.0, 0.0)}
        lts4 = {0: 30.0, 1: 238.0, 2: 30.0}
        said: dict = {}
        # No climb is busy in the file: the north route's own LTS 4 is what gives way.
        assert routing.choose_climb(trips, 1.5, prices=prices.get) == 1
        chosen = routing.choose_climb(trips, 1.5, prices=prices.get, lts4_m=lts4.get, said=said)
        assert chosen == 2
        assert said["approach"] == {"lts4_m": 208.0, "gave_way": True, "kept_lts4_m": 0.0}
        # A crossing's worth does not decide it.
        short = {**lts4, 1: 30.0 + routing.APPROACH_LTS4_M - 1.0}
        assert routing.choose_climb(trips, 1.5, prices=prices.get, lts4_m=short.get) == 1
        # A price, not a ban: with no calm climb about as good, the route stays, and says so.
        far = self.trips(100.0, 40.0)
        assert routing.choose_climb(far, 1.5, prices=prices.get, lts4_m=lts4.get, said=said) == 1
        assert said["approach"] == {"lts4_m": 208.0, "gave_way": False}
        # The calm one adds as much LTS 4 itself: no better, the best stays.
        both = {0: 30.0, 1: 238.0, 2: 238.0}
        assert routing.choose_climb(trips, 1.5, prices=prices.get, lts4_m=both.get) == 1

    def test_with_no_climbs_read_the_most_climbing_is_kept_as_before(self):
        assert routing.choose_climb(self.trips(100.0, 90.0), 1.5) == 1

    def test_a_busy_climb_gives_way_to_a_calm_one_that_climbs_about_as_well(self):
        # Before: the busy north climb, 100 m against 90 m.
        assert routing.choose_climb(self.trips(100.0, 90.0), 1.5, self.climbs(), []) == 2

    def test_a_calm_one_that_climbs_much_less_does_not_replace_it(self):
        assert routing.choose_climb(self.trips(100.0, 40.0), 1.5, self.climbs(), []) == 1

    def test_a_busy_climb_the_rider_chose_stays(self):
        # The plan's end on the north climb's top: "unless intentionally chosen".
        points = [list(VERTICES[0]), list(_N[2])]
        assert routing.choose_climb(self.trips(100.0, 90.0), 1.5, self.climbs(), points) == 1

    def test_a_start_at_a_busy_climbs_foot_does_not_choose_it(self):
        """Review of C2: the start on the north climb's foot turned the guard off. The start
        is not a choice ("its start is not enough"), so the calm south climb is kept."""
        foot = list(_N[1])
        points = [foot, list(VERTICES[-1])]
        assert routing.choose_climb(self.trips(100.0, 90.0), 1.5, self.climbs(), points) == 2
        # Nor the start again at a round trip's end.
        back = [foot, list(VERTICES[-1]), [foot[0] + 0.00001, foot[1]]]
        assert routing.choose_climb(self.trips(100.0, 90.0), 1.5, self.climbs(), back) == 2

    def test_a_busy_climb_outside_the_seeks_corridor_still_gives_way(self, monkeypatch):
        """Review of #1631: the hill seek's corridor is drawn at the plan's own circuity
        (about 2 here), so a busy climb a route rides can lie outside it. The guard's climbs
        are the file's within the budget too, so the busy north climb still gives way."""
        from types import SimpleNamespace

        from core import hillseek

        north, south = self.climbs()
        monkeypatch.setattr(hillseek, "load", lambda *a, **k: (north, south))
        sought = SimpleNamespace(near=[south], limited=None)  # the corridor missed the north
        points = [list(VERTICES[0]), list(VERTICES[-1])]
        trips = self.trips(100.0, 90.0)
        climbs = routing._guard_climbs(sought, points, routing._trip_length_m(trips[0]) * 1.5)
        assert sorted(c.id for c in climbs) == ["north", "south"]
        assert routing.choose_climb(trips, 1.5, climbs, points) == 2
        # The seek's corridor alone kept the busy climb.
        assert routing.choose_climb(trips, 1.5, sought.near, points) == 1
        # Without the seek, or where it found no climbs, the file's alone.
        assert len(routing._guard_climbs(None, points, 4500.0)) == 2
        none_found = SimpleNamespace(near=[], limited="no_climbs")
        assert len(routing._guard_climbs(none_found, points, 4500.0)) == 2

    def test_two_busy_climbs_keep_the_most_climbing(self):
        climbs = self.climbs(north_busy=True, south_busy=True)
        assert routing.choose_climb(self.trips(100.0, 90.0), 1.5, climbs, []) == 1

    def test_a_route_that_doubles_back_to_climb_is_not_chosen(self):
        """Hunt V7: a through point off the climb's line made a route up, down and up again,
        which climbs most; it rode 0.5 mi of the line three times."""
        trips = [
            _trip(VERTICES, 4.0, FLAT),
            _trip(THROUGH_THE_CLIMB, 5.5, HILLY),
            _trip(_N, 4.4, [10.0, 30.0, 30.0, 10.0]),
        ]
        assert routing.choose_climb(trips, 1.5) == 2


def _profile_trip(length_km: float, heights: list[float], turns: int = 0) -> dict:
    """A trip of `length_km` with `heights` every 30 m from its start, then level."""
    trip = _trip(VERTICES, length_km, heights)
    trip["legs"][0]["maneuvers"] = [{"type": 10}] * turns
    return trip


def _ramp(gain_m: float, length_m: float) -> list[float]:
    """Heights every 30 m up an even climb of `gain_m` over `length_m`, from 10 m."""
    steps = round(length_m / 30)
    return [10.0 + gain_m * i / steps for i in range(steps + 1)]


class TestWhatAClimbIsWorth:
    """Route fitness review 2026-12-10 (04, finding 2): Mountain Goat took 2.2 mi more, 21
    more turns, 10 more minutes of waits and 0.9 mi of LTS 4 for 132 ft that was no climb."""

    def test_humps_are_not_sustained_climbing(self):
        # Ten 5 m humps climb 50 m in all and none is a climb; one 5% ramp of 40 m is.
        humps = [10.0, 15.0] * 10
        assert routing.sustained_climb_m(_profile_trip(3.0, humps)) == 0.0
        assert routing.sustained_climb_m(_profile_trip(3.0, _ramp(40.0, 800.0))) == 40.0
        # A long false flat at 1.5% is not one either.
        assert routing.sustained_climb_m(_profile_trip(3.0, _ramp(30.0, 2000.0))) == 0.0

    def test_more_total_climb_in_humps_is_not_chosen(self):
        trips = [_profile_trip(3.0, FLAT), _profile_trip(3.4, [10.0, 15.0] * 10)]
        assert routing.choose_climb(trips, 1.5) == 0

    def test_a_climb_under_the_floor_for_its_extra_distance_is_not_chosen(self):
        # 40 m (131 ft) of real climb: worth 0.4 km more (15 m a km asks 6 m), not 3 km more
        # (45 m).
        near = [_profile_trip(7.0, FLAT), _profile_trip(7.4, _ramp(40.0, 800.0))]
        far = [_profile_trip(7.0, FLAT), _profile_trip(10.0, _ramp(40.0, 800.0))]
        assert routing.choose_climb(near, 1.5) == 1
        assert routing.choose_climb(far, 1.5) == 0

    def test_a_hill_ridden_up_and_back_down_earns_its_detour(self):
        """Residual review 2026-12-10 (C 5): both Mountain Goat trips kept the direct route,
        and the re-test had no trip where a climb was chosen. At 150 ft a mile a detour that
        was nothing but a 5% hill, up and back down, could not earn its length (2.5% of it
        against the 2.84% asked), so no hill off the line was ever worth riding to."""
        # A 5% hill of 1 km, 50 m (164 ft), from its foot on the line: 2 km more.
        hill = [_profile_trip(8.0, FLAT), _profile_trip(10.0, _ramp(50.0, 1000.0))]
        said: dict = {}
        assert routing.choose_climb(hill, 1.5, said=said) == 1
        assert said == {
            "climb_m": 50.0, "sustained_m": 50.0, "extra_m": 2000.0, "why": None,
            "needs_m": 30.0, "parts": {"length_m": 2000.0, "turns_m": 0.0},
        }  # fmt: skip
        # The floor is half the grade a climb is listed from: a 3% hill breaks even at best.
        assert routing.CLIMB_PER_EXTRA_M == pytest.approx(0.015)
        gentle = [_profile_trip(8.0, FLAT), _profile_trip(10.1, _ramp(30.0, 1000.0))]
        assert routing.choose_climb(gentle, 1.5) == 0
        # And the same 5% hill a mile off the line each way (5.2 km more) is not worth it.
        off = [_profile_trip(12.0, FLAT), _profile_trip(17.2, _ramp(50.0, 1000.0))]
        assert routing.choose_climb(off, 1.5, said=said) == 0
        assert (said["climb_m"], said["extra_m"], said["why"]) == (50.0, 5200.0, "not_worth")

    def test_the_answer_says_why_the_direct_route_was_kept(self):
        said: dict = {}
        flat = [_profile_trip(5.0, FLAT), _profile_trip(5.4, FLAT)]
        assert routing.choose_climb(flat, 1.5, said=said) == 0
        assert said == {
            "climb_m": 0.0, "sustained_m": 0.0, "extra_m": 400.0, "why": "no_climb",
            "needs_m": 6.0, "parts": {"length_m": 400.0, "turns_m": 0.0},
        }  # fmt: skip
        long = [_profile_trip(5.0, FLAT), _profile_trip(9.0, _ramp(80.0, 1000.0))]
        assert routing.choose_climb(long, 1.5, said=said) == 0
        # And which test passed the candidate over (round 3 review 2026-12-10, C 4).
        assert said == {"why": "no_candidate", "dropped": {"over_budget": 1}}
        # A flat candidate comes nearest, beside a climb too far off the line: the climb was
        # there and not worth it, not "no climb" (the fix review of #1620).
        both = [
            _profile_trip(12.0, FLAT),
            _profile_trip(12.4, FLAT),
            _profile_trip(17.2, _ramp(50.0, 1000.0)),
        ]
        assert routing.choose_climb(both, 1.5, said=said) == 0
        assert (said["climb_m"], said["extra_m"], said["why"]) == (0.0, 400.0, "not_worth")
        worth = [_profile_trip(5.0, FLAT), _profile_trip(5.4, _ramp(40.0, 800.0))]
        assert routing.choose_climb(worth, 1.5, prices=lambda i: None, said=said) == 0
        assert said == {"why": "unread"}
        # The waits and busy road read are in the extra riding it says.
        read = {0: (0.0, 0.0), 1: (500.0, 600.0)}
        assert routing.choose_climb(worth, 1.5, prices=read.get, said=said) == 0
        assert (said["climb_m"], said["extra_m"], said["why"]) == (40.0, 3900.0, "not_worth")
        assert said["parts"] == {
            "length_m": 400.0, "turns_m": 0.0, "busy_m": 500.0, "wait_m": 3000.0,
        }  # fmt: skip

    def test_only_the_climbing_over_the_direct_routes_counts(self):
        trips = [
            _profile_trip(5.0, _ramp(40.0, 800.0)),
            _profile_trip(6.0, _ramp(50.0, 900.0)),
        ]
        assert routing.choose_climb(trips, 1.5) == 0

    def test_extra_turns_are_charged(self):
        # 0.4 km more for 40 m clears the floor; 40 more turns (15 s each at 5 m/s: 3 km
        # of riding) do not.
        trips = [_profile_trip(5.0, FLAT), _profile_trip(5.4, _ramp(40.0, 800.0), turns=40)]
        assert routing.choose_climb(trips, 1.5) == 0
        assert routing.choose_climb(trips, 1.5, turn_s=0.0) == 1

    def test_extra_waits_and_busy_road_are_charged(self):
        trips = [_profile_trip(5.0, FLAT), _profile_trip(5.4, _ramp(40.0, 800.0))]
        asked: list[int] = []

        def prices(read):
            def price(index: int):
                asked.append(index)
                return read[index]

            return price

        # No busier, no more waiting: chosen.
        assert (
            routing.choose_climb(trips, 1.5, prices=prices({0: (0.0, 60.0), 1: (0.0, 60.0)})) == 1
        )
        # Ten more minutes at junctions (3 km of riding at 5 m/s).
        assert (
            routing.choose_climb(trips, 1.5, prices=prices({0: (0.0, 0.0), 1: (0.0, 600.0)})) == 0
        )
        # 3 km more of LTS 3, or 1.5 km of LTS 4 (weighed twice by the plan).
        assert (
            routing.choose_climb(trips, 1.5, prices=prices({0: (0.0, 0.0), 1: (3000.0, 0.0)})) == 0
        )
        # A candidate that cannot be read is not chosen; nor any where the direct cannot.
        assert routing.choose_climb(trips, 1.5, prices=prices({0: (0.0, 0.0), 1: None})) == 0
        assert routing.choose_climb(trips, 1.5, prices=prices({0: None, 1: (0.0, 0.0)})) == 0

    def test_on_ice_less_ice_than_the_direct_route_is_a_credit(self):
        """The residual panel of 2026-12-11 (r5, Mountain Goat 4): only a candidate's excess
        ice over the direct route counted, so the climb with less snow got no credit. The ice
        is a third figure, counted signed (`_plan`'s `seek_price`)."""
        trips = [_profile_trip(5.0, FLAT), _profile_trip(5.4, _ramp(40.0, 800.0))]
        # Ten more minutes at junctions, as above: not chosen...
        waits = {0: (0.0, 0.0, 0.0), 1: (0.0, 600.0, 0.0)}
        assert routing.choose_climb(trips, 1.5, prices=waits.get) == 0
        # ...unless the direct route's snow costs as much more.
        snowy = {0: (0.0, 0.0, 600.0), 1: (0.0, 600.0, 0.0)}
        assert routing.choose_climb(trips, 1.5, prices=snowy.get) == 1
        # More ice on the climb is charged as before.
        icier = {0: (0.0, 0.0, 0.0), 1: (0.0, 0.0, 600.0)}
        assert routing.choose_climb(trips, 1.5, prices=icier.get) == 0

    def test_nothing_is_read_where_nothing_is_worth_its_length(self):
        trips = [_profile_trip(7.0, FLAT), _profile_trip(10.0, _ramp(40.0, 800.0))]
        asked: list[int] = []
        assert routing.choose_climb(trips, 1.5, prices=lambda i: asked.append(i)) == 0
        assert asked == []

    def test_the_first_reviews_trip_is_still_refused(self):
        """Fells Point to Druid Hill Park: 14.7 m of sustained climb for 591 m more and 6.3
        more minutes of waits (review 04, finding 2; residual C 5) is still not worth it."""
        trips = [_profile_trip(8.8, FLAT), _profile_trip(9.391, _ramp(14.7, 300.0))]
        read = {0: (0.0, 0.0), 1: (0.0, 378.0)}
        assert routing.choose_climb(trips, 1.5, prices=read.get) == 0

    def test_rollers_longer_than_a_kick_earn_half_and_humps_nothing(self):
        """r7 panel 2026-12-11, Mountain Goat 2.1: Bethesda to Poolesville by road gains 360 m
        more than the towpath and 217 m counted, the rollers earning nothing."""
        # An 8 m rise over 300 m (2.7%): under a sustained climb's 12 m at 3%.
        roller = _ramp(8.0, 300.0)
        assert routing.sustained_climb_m(_profile_trip(3.0, roller)) == 0.0
        assert routing.climb_credit_m(_profile_trip(3.0, roller)) == pytest.approx(
            routing.ROLLER_WEIGHT * 8.0
        )
        # A sustained climb in full, as before; a hump shorter than a kick and a 1.5% false
        # flat still nothing.
        assert routing.climb_credit_m(_profile_trip(3.0, _ramp(40.0, 800.0))) == 40.0
        assert routing.climb_credit_m(_profile_trip(3.0, [10.0, 15.0] * 10)) == 0.0
        assert routing.climb_credit_m(_profile_trip(3.0, _ramp(30.0, 2000.0))) == 0.0
        # Five such rollers, each after a descent: 20 m of credit for 1 km more riding (15 m
        # asked) is chosen, where sustained climbing alone kept the flat route.
        rolling: list[float] = []
        for _ in range(5):
            rolling += roller + roller[-2::-1][:-1]
        trips = [_profile_trip(8.0, FLAT), _profile_trip(9.0, rolling)]
        said: dict = {}
        assert routing.choose_climb(trips, 1.5, said=said) == 1
        assert said["climb_m"] == pytest.approx(20.0) and said["sustained_m"] == 0.0

    def _rolling(self, count: int) -> list[float]:
        """`count` rollers of 8 m over 300 m (2.7%), each after its descent: half credit."""
        roller = _ramp(8.0, 300.0)
        out: list[float] = []
        for _ in range(count):
            out += roller + roller[-2::-1][:-1]
        return out

    def test_the_roller_credit_does_not_buy_lts4(self):
        """r8 panel 2026-12-11, Mountain Goat 1: Dupont to Silver Spring took 208 m of
        Massachusetts Avenue (305 m more LTS 4 than the direct route) for 109.1 m of credit of
        which 33.9 m was sustained; Bethesda to Poolesville on ice 407 m of Darnestown Road."""
        # Ten rollers: 40 m of credit, none sustained, for 1 km more riding (15 m asked).
        trips = [_profile_trip(8.0, FLAT), _profile_trip(9.0, self._rolling(10))]
        prices = {0: (0.0, 0.0), 1: (0.0, 0.0)}
        # With no LTS 4 added, the rollers earn the route, as round 8 had it.
        calm = {0: 30.0, 1: 30.0 + routing.APPROACH_LTS4_M - 1.0}
        said: dict = {}
        assert routing.choose_climb(trips, 1.5, prices=prices.get, lts4_m=calm.get, said=said) == 1
        assert "forfeited" not in said
        # With 305 m more LTS 4 they do not: the direct route stays, and the answer says why.
        busy = {0: 200.0, 1: 505.0}
        assert routing.choose_climb(trips, 1.5, prices=prices.get, lts4_m=busy.get, said=said) == 0
        assert said["forfeited"] == [{"lts4_m": 305.0, "roller_m": 40.0, "net_m": -15.0}]
        assert said["why"] == "not_worth"

    def test_a_sustained_climb_still_earns_a_route_that_adds_lts4(self):
        """A price, not a ban: what a route with more LTS 4 climbs for real still counts
        (Rosslyn's loop, 72 m more LTS 4 for 164 m sustained, r8 panel, stays)."""
        climb = _ramp(40.0, 800.0)
        down = [h + 32.0 for h in _ramp(8.0, 300.0)[-2::-1]]
        rollers = [h + 32.0 for h in self._rolling(2)[1:]]
        trips = [_profile_trip(8.0, FLAT), _profile_trip(9.0, climb + down + rollers)]
        prices = {0: (0.0, 0.0), 1: (0.0, 0.0)}
        busy = {0: 0.0, 1: 72.0}
        said: dict = {}
        assert routing.choose_climb(trips, 1.5, prices=prices.get, lts4_m=busy.get, said=said) == 1
        # 40 m sustained and 8 m for two rollers credited; the 8 m came off, 40 m earn 1 km.
        assert said["climb_m"] == pytest.approx(48.0) and said["sustained_m"] == 40.0
        assert said["forfeited"] == [{"lts4_m": 72.0, "roller_m": 8.0, "net_m": 25.0}]
        assert said["approach"] == {"lts4_m": 72.0, "gave_way": False}

    def test_a_calm_route_is_held_to_the_busy_ones_sustained_climbing(self):
        """The guard's 0.8 share reads the best route's climbing without the rollers it gave
        up, so a calm route with a real climb can take its place."""
        down = [h + 32.0 for h in _ramp(8.0, 300.0)[-2::-1]]
        mixed = _ramp(40.0, 800.0) + down + [h + 32.0 for h in self._rolling(5)[1:]]
        trips = [
            _profile_trip(8.0, FLAT),
            # 40 m sustained and 20 m of roller credit, 305 m more LTS 4.
            _profile_trip(9.0, mixed),
            # 35 m sustained, calm: under 0.8 of 60 m, over 0.8 of 40 m. 500 m longer.
            _profile_trip(9.5, _ramp(35.0, 700.0)),
        ]
        prices = {0: (0.0, 0.0), 1: (0.0, 0.0), 2: (0.0, 0.0)}
        lts4 = {0: 0.0, 1: 305.0, 2: 0.0}
        said: dict = {}
        assert routing.choose_climb(trips, 1.5, prices=prices.get, said=said) == 1
        assert routing.choose_climb(trips, 1.5, prices=prices.get, lts4_m=lts4.get, said=said) == 2
        assert said["approach"] == {"lts4_m": 305.0, "gave_way": True, "kept_lts4_m": 0.0}

    def test_the_answer_says_the_climbing_the_extra_riding_must_earn(self):
        """r8 panel 2026-12-11, Mountain Goat 3: g05 lost by 0.4 m (122.5 m against the 122.9 m
        its 8,190 m of extra riding asked) and the answer gave only the first two figures."""
        trips = [_profile_trip(12.0, FLAT), _profile_trip(17.2, _ramp(50.0, 1000.0))]
        said: dict = {}
        assert routing.choose_climb(trips, 1.5, said=said) == 0
        assert (said["climb_m"], said["extra_m"], said["needs_m"]) == (50.0, 5200.0, 78.0)

    def test_the_answer_says_what_the_extra_riding_is_made_of(self):
        """Mountain Goat 2.1: testers could not see what a climb was charged for."""
        trips = [_profile_trip(5.0, FLAT), _profile_trip(5.4, _ramp(40.0, 800.0), turns=2)]
        said: dict = {}
        read = {0: (0.0, 0.0, 0.0), 1: (300.0, 60.0, -20.0)}
        routing.choose_climb(trips, 1.5, prices=read.get, said=said, turn_s=15.0)
        assert said["parts"] == {
            "length_m": 400.0, "turns_m": 150.0, "busy_m": 300.0, "wait_m": 300.0,
            "ice_m": -100.0,
        }  # fmt: skip
        assert said["extra_m"] == pytest.approx(sum(said["parts"].values()))

    def test_the_better_of_two_worthwhile_climbs_is_the_one_worth_more(self):
        trips = [
            _profile_trip(5.0, FLAT),
            _profile_trip(5.4, _ramp(40.0, 800.0)),
            # 20 m more climb for 2 km more riding: worth less.
            _profile_trip(7.4, _ramp(60.0, 1200.0)),
        ]
        assert routing.choose_climb(trips, 1.5) == 1


@pytest.mark.parametrize("hills", [1, 50, 100])
def test_the_distance_budget_grows_with_the_slider(hills):
    assert presets.seek_distance_ratio(hills) > presets.seek_distance_ratio(hills - 1)
    assert presets.seek_distance_ratio(100) == pytest.approx(1.5)
    assert presets.seek_distance_ratio(0) == 1.0


# The hill seek's climb (FOLLOWUP-HILL-SEEK, 205): up from VERTICES[3] west to
# VERTICES[1], so the direct route along VERTICES rides it down, not up.
UPHILL_WEST = [VERTICES[3], VERTICES[2], VERTICES[1]]
# A route through it: east to its foot, up it west, and on east to the end, back over the
# climb (it rides 0.5 mi of it three times). Before the owner's 2026-11-08 rule it was the
# route chosen; it doubles back to climb, and is not now (hunt V7).
THROUGH_THE_CLIMB = [VERTICES[0], VERTICES[3], VERTICES[2], VERTICES[1], VERTICES[4]]
# The route through it by streets either side: east along a street 1,000 ft (333 m) north
# to above its foot, down to it, up it west, then south and east along a street 1,000 ft
# south to the end. It rides nothing twice.
_NORTH, _SOUTH = VERTICES[0][1] + 0.003, VERTICES[0][1] - 0.003
ROUND_THE_CLIMB = [
    VERTICES[0],
    (VERTICES[0][0], _NORTH),
    (VERTICES[3][0], _NORTH),
    VERTICES[3],
    VERTICES[2],
    VERTICES[1],
    (VERTICES[1][0], _SOUTH),
    (VERTICES[4][0], _SOUTH),
    VERTICES[4],
]


class HillSeekRouter(FakeRouter):
    """The seeking router, answering a request through `through` points with
    `through`: the route up the climb."""

    def __init__(self, answers: dict, through: dict) -> None:
        super().__init__(answers)
        self.through = through

    def __call__(self, url: str, payload: dict, timeout: float) -> dict:
        locations = payload.get("locations") or []
        if url.endswith("/route") and any(p.get("type") == "through" for p in locations):
            self.calls.append((url, payload))
            return self.through
        return super().__call__(url, payload, timeout)

    def through_calls(self) -> list[dict]:
        return [
            payload
            for url, payload in self.calls
            if any(p.get("type") == "through" for p in payload.get("locations") or [])
        ]


@db
class TestHillSeek:
    """The plan with the hill seek (`core.hillseek`, FOLLOWUP-HILL-SEEK, 205): a route
    through a climb near the line joins the router's own and the climb search picks
    among them; the climbs ridden are named. The climbs file is one made here."""

    @pytest.fixture
    def climbs_file(self, tmp_path, monkeypatch):
        from core import hillseek

        length = sum(
            routing.haversine(routing.Point(*a), routing.Point(*b))
            for a, b in zip(UPHILL_WEST, UPHILL_WEST[1:], strict=False)
        )
        path = tmp_path / "climbs.json"
        row = {
            "id": "uphillwest",
            "c": "4",
            "l": round(length),
            "r": 90,
            "g": round(9000 / length, 1),
            "x": UPHILL_WEST[-1][0],
            "y": UPHILL_WEST[-1][1],
            "line": [list(p) for p in UPHILL_WEST],
        }
        path.write_text(json.dumps({"version": 1, "climbs": [row]}))
        monkeypatch.setattr(hillseek, "CLIMBS_FILE", path)
        return path

    def seeking(self, through=ROUND_THE_CLIMB) -> HillSeekRouter:
        # A direct route long enough that the climb is inside HEADROOM of the budget at 100
        # (1.5x), the way to its foot and on from its summit at the route's own circuity
        # (about 2.3 times the 2.6 km of straight line).
        return HillSeekRouter(
            {
                "route": {"trip": _trip(VERTICES, 6.0, FLAT)},
                "trace_attributes": trace_answer(VERTICES, [(101, 0, 4, 2.0)]),
            },
            {"trip": _trip(through, 5.5, HILLY)},
        )

    @pytest.fixture
    def roomy(self, monkeypatch):
        """This file's climb runs back toward the start (up it west on a ride east), so its
        estimate is past `hillseek.HEADROOM` of the budget even at 100 and the seek would not
        ask for it (residual panel 2026-12-11, Mountain Goat 2: tested in test_hillseek.py).
        Here the asking and the choice are tested, with the headroom at the whole budget."""
        from core import hillseek

        monkeypatch.setattr(hillseek, "HEADROOM", 1.0)

    @pytest.mark.usefixtures("roomy")
    def test_a_route_that_doubles_back_to_climb_is_not_chosen(
        self, client, facility_segments, router, climbs_file
    ):
        """Hunt V7 (the owner, 2026-11-08): the route that climbs most by riding the climb
        against its way and back again is found and not kept."""
        router(self.seeking(THROUGH_THE_CLIMB))
        body = post(client, {**good_body("mountain-goat"), "hills": 100}).json()
        seek = body["hills_seek"]
        # Dropped as it came in, so the seek could ask the next climb in its place (residual
        # panel 2026-12-11, Mountain Goat 2); the answer still says which test passed it over.
        assert seek["climb_seek"]["found"] == 0 and seek["candidates"] == 1
        assert seek["climb_seek"]["dropped"] == {"retrace": 1}
        assert seek["chosen"] == 0
        assert seek["climbs"] == []
        assert seek["worth"] == {"why": "no_candidate"}

    def test_the_plain_road_route_is_weighed_as_the_routes_through_climbs_are(
        self, client, facility_segments, router, tmp_path, monkeypatch
    ):
        """Round 3 review 2026-12-10, C 4: Bethesda to Poolesville kept 766 ft on the towpath
        where Road Bike climbs 1,750 ft; no climb near the trail made a route that passed.
        The plain road route (Road Bike's costing, no through point) is one more candidate,
        kept where its climbing earns its extra riding."""
        from core import hillseek

        monkeypatch.setattr(hillseek, "CLIMBS_FILE", tmp_path / "missing.json")
        road_costing = as_sent(goat_road_costing(), later=True)

        class RoadRouter(FakeRouter):
            def __call__(self, url: str, payload: dict, timeout: float) -> dict:
                if url.endswith("/route") and payload["costing_options"] == road_costing:
                    self.calls.append((url, payload))
                    return {"trip": _trip(ROUND_THE_CLIMB, 5.5, HILLY)}
                return super().__call__(url, payload, timeout)

        answers = {
            "route": {"trip": _trip(VERTICES, 4.0, FLAT)},
            "trace_attributes": trace_answer(VERTICES, [(101, 0, 4, 2.0)]),
        }
        fake = router(RoadRouter(answers))
        body = post(client, {**good_body("mountain-goat"), "hills": 100}).json()
        asked = [p for _, p in fake.calls if p.get("costing_options") == road_costing]
        assert len(asked) == 1 and "alternates" not in asked[0]
        assert all(p["type"] == "break" for p in asked[0]["locations"])
        seek = body["hills_seek"]
        assert seek["climb_seek"]["road"] == "found" and seek["climb_seek"]["asked"] == 0
        assert (seek["candidates"], seek["chosen"]) == (2, 1)
        assert seek["worth"]["why"] is None and seek["worth"]["road"] is True
        # At the plan's pace, no rider speed set: Mountain Goat's 20 km/h, not Road Bike's 25
        # (review of #1628), and Road Bike's turn penalty, the larger of the two.
        assert asked[0]["costing_options"]["bicycle"]["cycling_speed"] == 20.0
        assert asked[0]["costing_options"]["bicycle"]["maneuver_penalty"] == 30
        assert body["distance_m"] == pytest.approx(5500.0)

    @pytest.mark.usefixtures("roomy")
    def test_the_route_through_the_climb_is_chosen_and_named(
        self, client, facility_segments, router, climbs_file
    ):
        fake = router(self.seeking())
        body = post(client, {**good_body("mountain-goat"), "hills": 100}).json()
        (asked,) = fake.through_calls()
        assert "alternates" not in asked
        assert asked["locations"][0]["type"] == "break"
        assert asked["locations"][-1]["type"] == "break"
        middle = asked["locations"][1:-1]
        assert len(middle) >= 2 and {p["type"] for p in middle} == {"through"}
        # Uphill: from near the climb's foot (east) to near its summit (west).
        assert [p["lon"] for p in middle] == sorted((p["lon"] for p in middle), reverse=True)
        seek = body["hills_seek"]
        assert seek["candidates"] == 2
        assert seek["chosen"] == 1
        assert seek["climb_seek"] == {
            "near": 1, "asked": 1, "found": 1, "limited": None, "dropped": {},
            # The plain road route was asked for too, and is the router's own here.
            "road": "same",
            # A two-point plan: its own request has the router's alternatives.
            "alternates": None,
        }  # fmt: skip
        (named,) = seek["climbs"]
        assert named["id"] == "uphillwest"
        assert named["category"] == "4"
        assert named["sought"] is True
        assert named["text"].startswith("Category 4 climb, 0.5 miles (0.9 km) at ")
        assert named["text"].endswith("295 ft (90 m) gained")
        assert body["distance_m"] == pytest.approx(5500.0)
        climbs_said = [e for e in body["description"] if e["kind"] == "climb"]
        assert len(climbs_said) == 1
        assert climbs_said[0]["text"].startswith("At ")
        assert named["text"] in climbs_said[0]["text"]
        assert climbs_said[0]["from_m"] < climbs_said[0]["to_m"]

    def test_past_the_budget_it_is_not_asked_for(
        self, client, facility_segments, router, climbs_file
    ):
        fake = router(self.seeking())
        body = post(client, {**good_body("mountain-goat"), "hills": 10}).json()
        assert fake.through_calls() == []
        assert body["hills_seek"]["climb_seek"]["near"] == 0
        assert body["hills_seek"]["chosen"] == 0
        assert body["hills_seek"]["climbs"] == []

    def test_without_the_climbs_file_it_is_the_routers_own(
        self, client, facility_segments, router, tmp_path, monkeypatch
    ):
        from core import hillseek

        monkeypatch.setattr(hillseek, "CLIMBS_FILE", tmp_path / "missing.json")
        fake = router(self.seeking())
        body = post(client, {**good_body("mountain-goat"), "hills": 100}).json()
        assert fake.through_calls() == []
        seek = body["hills_seek"]
        assert seek["climb_seek"]["limited"] == "no_climbs"
        assert seek["candidates"] == 1
        assert seek["chosen"] == 0
        assert not any(e["kind"] == "climb" for e in body["description"])

    def test_a_climb_that_turns_back_is_not_asked_for(
        self, client, facility_segments, router, climbs_file
    ):
        """Residual panel 2026-12-11, Mountain Goat 2: a climb whose estimate is past
        HEADROOM of the budget (this one runs back toward the start) is not asked for, and the
        answer says why."""
        fake = router(self.seeking())
        body = post(client, {**good_body("mountain-goat"), "hills": 100}).json()
        assert fake.through_calls() == []
        assert body["hills_seek"]["climb_seek"]["dropped"] == {"headroom": 1}

    def test_a_via_point_seeks_leg_by_leg(self, client, facility_segments, router, climbs_file):
        """Residual panel 2026-12-11, Mountain Goat 1: a plan with a stop is sought leg by
        leg, not left unsought (`limited: two_points`)."""
        router(self.seeking())
        points = [list(VERTICES[0]), list(VERTICES[2]), list(VERTICES[-1])]
        body = post(client, {"points": points, "preset": "mountain-goat", "hills": 100}).json()
        assert body["hills_seek"]["limited"] is None
        assert body["hills_seek"]["climb_seek"] is not None

    def test_a_round_trip_does_not_seek(self, client, facility_segments, router, climbs_file):
        """Start and end on one place: the corridor is a circle and a route through a
        climb an out-and-back, so the seek is not run."""
        fake = router(self.seeking())
        points = [list(VERTICES[2]), [VERTICES[2][0] + 0.0001, VERTICES[2][1]]]
        body = post(client, {"points": points, "preset": "mountain-goat", "hills": 100}).json()
        assert fake.through_calls() == []
        assert body["hills_seek"]["climb_seek"] is None

    def test_fine_with_hills_does_not_seek(self, client, facility_segments, router, climbs_file):
        fake = router(self.seeking())
        body = post(client, {**good_body("default"), "hills": 100}).json()
        assert fake.through_calls() == []
        assert body["hills_seek"] is None


# The dirt seek's run (`core.dirtseek`): a way 1,000 ft (333 m) north of the line, from above
# VERTICES[1] east to above VERTICES[3], and the route through it.
DIRT_WAY = 909
DIRT_RUN = [(VERTICES[1][0], _NORTH), (VERTICES[2][0], _NORTH), (VERTICES[3][0], _NORTH)]
THROUGH_THE_DIRT = [VERTICES[0], DIRT_RUN[0], DIRT_RUN[-1], VERTICES[4]]


class DirtRouter(HillSeekRouter):
    """The seeking router, whose trace of the route through the dirt rides the dirt way."""

    def __init__(self, rides_it: bool = True, loop: bool = False, approach: int = 101) -> None:
        self.approach = approach
        back = [(VERTICES[::-1], 4.0, FLAT)] if loop else []
        super().__init__(
            {
                "route": route_answer([(VERTICES, 4.0, FLAT), *back]),
                "trace_attributes": trace_answer(VERTICES, [(101, 0, 4, 4.0)]),
            },
            route_answer([(THROUGH_THE_DIRT, 4.6, FLAT), *back]),
        )
        self.rides_it = rides_it

    def __call__(self, url: str, payload: dict, timeout: float) -> dict:
        from test_route_api import encode_polyline6

        if (
            self.rides_it
            and url.endswith("/trace_attributes")
            and payload.get("encoded_polyline") == encode_polyline6(THROUGH_THE_DIRT)
        ):
            self.calls.append((url, payload))
            return trace_answer(
                THROUGH_THE_DIRT, [(self.approach, 0, 1, 1.0), (DIRT_WAY, 1, 3, 3.6)]
            )
        return super().__call__(url, payload, timeout)


@db
class TestDirtSeek:
    """The plan with the dirt seek (`core.dirtseek`; the route-fitness review of 2026-12-10,
    04-1 and 04-5): Gravel asks for a route through the gravel near the line and keeps it for
    its unpaved share; Mountain Bike asks for one through the trail up to the rider's level
    and ranks it by its own rules. Without dirt, or a router that rides it, the plan is as
    before."""

    @pytest.fixture
    def gravel(self, facility_segments):
        wkt = "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in DIRT_RUN) + ")"
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {facility_segments}.segment (osm_way_id, ordinal, geometry, "
                "stress_tier, stress_rule, facility, is_unpaved) "
                "VALUES (%s, 0, ST_GeomFromText(%s, 4326), 1, 'test', 'path', true)",
                [DIRT_WAY, wkt],
            )
        return facility_segments

    @pytest.fixture
    def singletrack(self, gravel):
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {gravel}.segment SET mtb_only = true, mtb_level = 2, "
                "is_trail_class = true WHERE osm_way_id = %s",
                [DIRT_WAY],
            )
        return gravel

    def test_gravel_takes_the_route_through_the_gravel(self, client, gravel, router):
        fake = router(DirtRouter())
        body = post(client, good_body("gravel")).json()
        (asked,) = fake.through_calls()
        middle = asked["locations"][1:-1]
        assert len(middle) >= 2 and {p["type"] for p in middle} == {"through"}
        # Along the run in riding order, west to east.
        assert [p["lon"] for p in middle] == sorted(p["lon"] for p in middle)
        assert body["dirt_seek"] == {
            "kind": "gravel",
            "ratio": 1.25,
            "near": 1,
            "asked": 1,
            "found": 1,
            "limited": None,
            "dropped": {},
            "chosen": True,
            "why": None,
            "unpaved_m": 3600.0,
            "own_unpaved_m": 0.0,
            "routes": None,
        }
        assert body["distance_m"] == pytest.approx(4600.0)

    def test_a_route_that_rides_no_more_gravel_is_not_kept(self, client, gravel, router):
        """The off-road router not serving, say: the points snap to another way."""
        router(DirtRouter(rides_it=False))
        body = post(client, good_body("gravel")).json()
        assert body["dirt_seek"]["found"] == 1 and body["dirt_seek"]["chosen"] is False
        # The answer says why the router's own was kept (round 3 review, C 1).
        assert body["dirt_seek"]["why"] == "not_more"
        assert body["distance_m"] == pytest.approx(4000.0)

    def test_gravel_reached_by_a_busier_road_is_not_kept(self, client, gravel, router):
        """Never a busier route for its gravel: the router's own rides way 101 (tier 1), the
        one through the gravel reaches it by way 202 (tier 3)."""
        router(DirtRouter(approach=202))
        seek = post(client, good_body("gravel")).json()
        assert seek["dirt_seek"]["found"] == 1 and seek["dirt_seek"]["chosen"] is False
        assert seek["dirt_seek"]["unpaved_m"] == seek["dirt_seek"]["own_unpaved_m"] == 0.0
        assert seek["dirt_seek"]["why"] == "busier"
        assert seek["distance_m"] == pytest.approx(4000.0)

    def test_no_gravel_near_asks_nothing(self, client, facility_segments, router):
        fake = router(DirtRouter())
        body = post(client, good_body("gravel")).json()
        assert fake.through_calls() == []
        assert body["dirt_seek"]["near"] == 0 and body["dirt_seek"]["chosen"] is False

    def test_a_table_that_cannot_be_read_plans_as_before(self, client, gravel, router, monkeypatch):
        from django.db import DatabaseError

        from core import dirtseek

        def broken(*args, **kwargs):
            raise DatabaseError("no such table")

        monkeypatch.setattr(dirtseek, "segments", broken)
        fake = router(DirtRouter())
        body = post(client, good_body("gravel")).json()
        assert fake.through_calls() == []
        assert body["dirt_seek"]["limited"] == "no_table"
        assert body["distance_m"] == pytest.approx(4000.0)

    # Round 3 review 2026-12-10, C 1 and 2.
    @pytest.mark.parametrize(("name", "index"), [
        ("gravel", "segment_gravel_geom_idx"), ("mountain-bike", "segment_ride_geom_idx"),
    ])  # fmt: skip
    def test_without_its_index_the_seek_reads_and_asks_nothing(
        self, name, index, client, singletrack, router, monkeypatch
    ):
        """The live table promoted before the index: the read would walk the whole
        geometry index (2 to 2.5 s for no route), so the plan makes neither it nor a call."""
        from core import dirtseek

        with connection.cursor() as cursor:
            cursor.execute(f"DROP INDEX {singletrack}.{index}")

        def never(*args, **kwargs):
            raise AssertionError("the table is not read without the index")

        monkeypatch.setattr(dirtseek, "segments", never)
        fake = router(DirtRouter())
        body = post(client, good_body(name)).json()
        assert fake.through_calls() == []
        seek = body["dirt_seek"]
        assert seek["limited"] == "no_index" and (seek["near"], seek["asked"]) == (0, 0)
        assert body["distance_m"] == pytest.approx(4000.0)
        # The seek was not made: the answer is not kept for the day (review of #1628).
        from core import route_cache

        assert not route_cache.keepable(body, body["variant"], 0)
        assert route_cache.keepable(
            {**body, "dirt_seek": {**seek, "limited": None}}, body["variant"], 0
        )

    def test_a_route_past_the_budget_is_dropped_and_counted(self, client, gravel, router):
        class LongWayRound(DirtRouter):
            def __init__(self) -> None:
                super().__init__()
                # Through the dirt, and 5.2 km against the router's own 4.0: past 1.25 times.
                self.through = route_answer([(THROUGH_THE_DIRT, 5.2, FLAT)])

        fake = router(LongWayRound())
        seek = post(client, good_body("gravel")).json()["dirt_seek"]
        # Asked once more through the run cut back (residual panel 2026-12-11, Mountain Bike
        # 1), and that route, here the same, dropped too; never cut twice.
        assert (seek["asked"], seek["found"], seek["chosen"]) == (2, 0, False)
        assert seek["dropped"] == {"over_budget": 2} and seek["why"] is None
        first, cut = fake.through_calls()

        def through(payload) -> list:
            return [(p["lon"], p["lat"]) for p in payload["locations"] if p["type"] == "through"]

        assert through(cut) != through(first)
        # The cut run starts where the run does and stops short of its far end.
        assert max(lon for lon, _lat in through(cut)) < max(lon for lon, _lat in through(first))

    def test_a_route_that_does_not_ride_its_run_is_missed(self, client, singletrack, router):
        """r7 panel 2026-12-11, Mountain Bike 2.1: a route "found" was kept whether or not it
        rode the run it was asked through, and one a few metres shorter by its weights was
        then chosen with no more singletrack (Wakefield: 30 m). It is `missed`, by its line."""

        class Misses(DirtRouter):
            def __init__(self) -> None:
                super().__init__()
                # The router's own way again, a little longer: nowhere near the run.
                self.through = route_answer([(VERTICES, 4.1, FLAT)])

        router(Misses())
        body = post(client, good_body("mountain-bike")).json()
        seek = body["dirt_seek"]
        assert (seek["asked"], seek["found"], seek["chosen"]) == (1, 0, False)
        assert seek["dropped"] == {"missed": 1}
        assert body["distance_m"] == pytest.approx(4000.0)

    def test_a_route_that_doubles_back_is_dropped_and_counted(self, client, gravel, router):
        class OutAndBack(DirtRouter):
            def __init__(self) -> None:
                super().__init__()
                line = [VERTICES[0], DIRT_RUN[0], DIRT_RUN[-1], DIRT_RUN[0], VERTICES[4]]
                self.through = route_answer([(line, 4.9, FLAT)])

        router(OutAndBack())
        seek = post(client, good_body("gravel")).json()["dirt_seek"]
        assert (seek["asked"], seek["found"]) == (1, 0)
        assert seek["dropped"] == {"retrace": 1}

    def test_a_trail_run_may_share_its_way_in_and_out(
        self, client, singletrack, router, monkeypatch
    ):
        """Residual panel 2026-12-11, Mountain Bike 1: in a stacked-loop park the way in and out
        of a loop is shared for more than the 50 m slack. A trail run may ride back over its
        way DIRT_RETRACE_SHARE of its length more (here made large enough for the whole run,
        which this route rides twice); Gravel keeps the slack alone (the test above)."""
        assert routing.DIRT_RETRACE_SHARE == 0.1
        monkeypatch.setattr(routing, "DIRT_RETRACE_SHARE", 2.0)

        class OutAndBack(DirtRouter):
            def __init__(self) -> None:
                super().__init__()
                line = [VERTICES[0], DIRT_RUN[0], DIRT_RUN[-1], DIRT_RUN[0], VERTICES[4]]
                self.through = route_answer([(line, 4.9, FLAT)])

        router(OutAndBack())
        seek = post(client, good_body("mountain-bike")).json()["dirt_seek"]
        assert seek["found"] == 1 and "retrace" not in seek["dropped"]

    @pytest.mark.parametrize("name", ["default", "fast", "mountain-goat"])
    def test_other_ride_types_do_not_seek(self, name, client, gravel, router):
        fake = router(DirtRouter())
        body = post(client, good_body(name)).json()
        assert fake.through_calls() == [] and body["dirt_seek"] is None

    def test_a_gravel_loop_seeks_on_its_way_out(self, client, gravel, router):
        fake = router(DirtRouter(loop=True))
        body = post(client, {**good_body("gravel"), "loop": True}).json()
        # The way out's ask (the way back is asked too, beside it: the next test).
        (asked,) = [c for c in fake.through_calls() if c["locations"][1]["type"] == "through"]
        kinds = [p["type"] for p in asked["locations"]]
        # The start, the run's points, the far point, and the start again.
        assert kinds[0] == "break" and set(kinds[1:-2]) == {"through"}
        assert kinds[-2].startswith("break") and kinds[-1] == "break"
        assert body["dirt_seek"]["chosen"] is True
        # The way out through the gravel, and a way back.
        assert body["distance_m"] == pytest.approx(8600.0)

    def test_mountain_bike_takes_the_route_through_the_trail(self, client, singletrack, router):
        fake = router(DirtRouter())
        body = post(client, good_body("mountain-bike")).json()
        assert len(fake.through_calls()) == 1
        seek = body["dirt_seek"]
        assert seek["kind"] == "trail" and seek["ratio"] == 1.5 and seek["chosen"] is True
        assert body["mtb"]["singletrack_m"] == pytest.approx(3600.0)
        assert body["distance_m"] == pytest.approx(4600.0)
        # Each route's figures as the ranking read them, the router's own first (r7 panel
        # 2026-12-11, Mountain Bike 2.1: "found, not_better" could not say what decided).
        own, found = seek["routes"]
        assert (own["own"], own["kept"], own["singletrack_m"]) == (True, False, 0.0)
        assert (found["own"], found["kept"], found["singletrack_m"]) == (False, True, 3600.0)
        assert own["ranked_m"] == pytest.approx(4000.0)
        assert found["ranked_m"] == pytest.approx(1000.0 + 0.4 * 3600.0)

    def test_mountain_bike_seeks_its_trail_on_a_plan_for_ice(self, client, singletrack, router):
        """Residual panel 2026-12-11, Mountain Bike 7: the trail seek was off on a plan for ice,
        though Mountain Bike pays no snow price (the fat-bike rule). Gravel's stays off: dirt
        is not plowed."""
        fake = router(DirtRouter())
        body = post(client, {**good_body("mountain-bike"), "ice": "likely"}).json()
        assert len(fake.through_calls()) >= 1
        assert body["dirt_seek"]["kind"] == "trail" and body["dirt_seek"]["asked"] >= 1
        # The seek's route kept was weighed with its ice, and the answer says so (r7 panel
        # 2026-12-11, Mountain Bike 2.8: `ice.applied` false on a seek route kept).
        assert body["dirt_seek"]["chosen"] is True
        assert all("ice_m" in row for row in body["dirt_seek"]["routes"])
        assert body["ice"]["applied"] is True

    def test_gravel_does_not_seek_on_a_plan_for_ice(self, client, gravel, router):
        fake = router(DirtRouter())
        body = post(client, {**good_body("gravel"), "ice": "likely"}).json()
        assert fake.through_calls() == [] and body["dirt_seek"] is None

    def test_a_loop_seeks_on_its_way_back_too(self, client, gravel, router):
        """Residual panel 2026-12-11, Mountain Bike 1: on a loop the seek read the way out only.
        The way back is sought too: its run's points go between the far point and the start."""
        fake = router(DirtRouter(loop=True))
        post(client, {**good_body("gravel"), "loop": True})

        def leg_of_through(payload) -> set[int]:
            leg, out = -1, set()
            for p in payload["locations"]:
                if p["type"] == "through":
                    out.add(leg)
                else:
                    leg += 1
            return out

        legs = [leg_of_through(payload) for payload in fake.through_calls()]
        assert {0} in legs and {1} in legs

    def test_a_loops_way_back_the_seek_chose_is_not_asked_again(
        self, client, singletrack, router, monkeypatch
    ):
        """r8 panel 2026-12-11, Mountain Bike 2: Wakefield's loop kept the seek's route (1,906 m
        of singletrack on the way back) and answered 30 m: the loop was not marked as one
        whose way back is settled, so `refine.fewer_repeats` asked the way back again and kept
        it by stress and length, which count no trail."""
        from test_route_api import encode_polyline6

        from core import refine

        back_through = THROUGH_THE_DIRT[::-1]

        class WayBack(DirtRouter):
            def __call__(self, url: str, payload: dict, timeout: float) -> dict:
                locations = payload.get("locations") or []
                kinds = [p.get("type") for p in locations]
                if url.endswith("/route") and "through" in kinds:
                    self.calls.append((url, payload))
                    far = next(i for i, kind in enumerate(kinds) if i and kind != "through")
                    if "through" in kinds[far:]:
                        # The way back's ask: back through the trail.
                        return route_answer([(VERTICES, 4.0, FLAT), (back_through, 4.6, FLAT)])
                    return self.answers["route"]
                if url.endswith("/trace_attributes") and payload.get(
                    "encoded_polyline"
                ) == encode_polyline6(back_through):
                    self.calls.append((url, payload))
                    return trace_answer(back_through, [(DIRT_WAY, 0, 2, 3.6), (101, 2, 3, 1.0)])
                return super().__call__(url, payload, timeout)

        seen: list = []
        real = refine.fewer_repeats

        def spy(trip, ctx):
            seen.append(ctx.loop_overlap)
            return real(trip, ctx)

        monkeypatch.setattr(refine, "fewer_repeats", spy)
        router(WayBack(loop=True))
        body = post(client, {**good_body("mountain-bike"), "loop": True}).json()
        assert body["dirt_seek"]["chosen"] is True
        # The loop is one whose way back is settled (what it shares with the way out), so
        # the way back is not asked again, and the answer rides the seek's singletrack.
        assert seen and seen[0] is not None
        assert body["mtb"]["singletrack_m"] == pytest.approx(3600.0)
        assert body["distance_m"] == pytest.approx(8600.0)

    def test_a_trail_above_the_riders_level_is_not_sought(self, client, singletrack, router):
        fake = router(DirtRouter())
        body = post(client, {**good_body("mountain-bike"), "mtb_level": 1}).json()
        assert fake.through_calls() == []
        assert body["dirt_seek"]["near"] == 0

    def test_gravel_does_not_seek_the_mountain_bike_class(self, client, singletrack, router):
        fake = router(DirtRouter())
        body = post(client, good_body("gravel")).json()
        assert fake.through_calls() == [] and body["dirt_seek"]["near"] == 0


@db
class TestTheWeekendGraph:
    """The owner's "Build the weekend graph" (2026-09-27)."""

    @pytest.mark.parametrize(
        "name",
        sorted(
            set(presets.PRESETS)
            - {*presets.BIKESHARE_PRESETS, *presets.TRANSIT_PRESETS, presets.RUN}
        ),
    )
    def test_a_weekend_ride_on_the_standard_graph_takes_its_twin(
        self, name, client, facility_segments, router, settings
    ):
        settings.ROUTER_PARALLEL_CALLS = 1  # the weekend plan beside in turn, on this thread
        fake = router(standard_router())
        body = post(client, {**good_body(name), "when": "weekend"}).json()
        # The standard graph's twin, and Road Bike's (the owner, 2026-11-08, "New weekend graph").
        twins = {"standard": "weekend", "paved": "paved-weekend"}
        expected = twins.get(presets.PRESETS[name].variant, presets.PRESETS[name].variant)
        if name in presets.OFFROAD_PRESETS:
            expected = "offroad"
        if expected == "ebike" or name == "gravel":
            # Both graphs give the same route here, but the weekend graph reads way 202's
            # stretch closed to cars as calm, where the e-bike graph reads it as LTS 2: with
            # LTS 2 as a tiebreak on every ride (#1290), the weekend reading ranks above, which
            # is what planning an e-bike ride twice on a weekend is for. Gravel too since it
            # starts at Default's traffic position (2026-11-20), as E-bike does.
            expected = "weekend"
        # Otherwise a tie keeps the ride's own.
        assert body["variant"] == expected
        own = "offroad" if name in presets.OFFROAD_PRESETS else presets.PRESETS[name].variant
        bases = {settings.VALHALLA_UPSTREAMS[twins.get(own, own)]}
        if presets.weekend_too(name, "weekend"):
            # Gravel, Mountain Goat and Mountain Bike plan on the weekend graph too, as the
            # fixture's weekend closure (way 202) is in reach (`routing._plan_twice`).
            bases.add(settings.VALHALLA_UPSTREAMS["weekend"])
            assert any(
                url.startswith(settings.VALHALLA_UPSTREAMS["weekend"]) for url, _ in fake.calls
            )
        assert all(any(url.startswith(base + "/") for base in bases) for url, _ in fake.calls)

    @pytest.mark.parametrize("when", ["weekday_rush", "weekday_offpeak"])
    def test_a_weekday_ride_stays_on_the_standard_graph(
        self, when, client, facility_segments, router
    ):
        fake = router(standard_router())
        body = post(client, {**good_body(), "when": when}).json()
        assert body["variant"] == "standard"
        assert all("valhalla-weekend" not in url for url, _ in fake.calls)

    def test_a_weekend_router_that_does_not_answer_falls_back_to_standard(
        self, client, facility_segments, router
    ):
        standard = standard_router()

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["weekend"]):
                raise routing.RouterUnavailable("connection refused")
            return standard(url, payload, timeout)

        router(transport)
        response = post(client, {**good_body(), "when": "weekend"})
        assert response.status_code == 200
        assert response.json()["variant"] == "standard"
        assert all(
            url.startswith(settings.VALHALLA_UPSTREAMS["standard"]) for url, _ in standard.calls
        )

    def test_a_weekend_router_with_no_tiles_falls_back_to_standard(
        self, client, facility_segments, router
    ):
        """OPS review, 2026-09-28: after a rollback withdrew the weekend graph,
        or before its first promotion, the router is up on an empty directory
        and answers 171 "No suitable edges near location"."""
        standard = standard_router()
        weekend_calls = []

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["weekend"]):
                weekend_calls.append(url)
                raise routing.RouterRefused(400, 171, "No suitable edges near location")
            return standard(url, payload, timeout)

        router(transport)
        response = post(client, {**good_body(), "when": "weekend"})
        assert response.status_code == 200
        assert response.json()["variant"] == "standard"
        assert len(weekend_calls) == 1
        post(client, {**good_body(), "when": "weekend"})
        assert len(weekend_calls) == 1, "remembered as down for a minute"

    def test_a_point_neither_graph_can_place_is_still_no_route(
        self, client, facility_segments, router
    ):
        weekend_calls = []

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["weekend"]):
                weekend_calls.append(url)
            raise routing.RouterRefused(400, 171, "No suitable edges near location")

        router(transport)
        response = post(client, {**good_body(), "when": "weekend"})
        assert response.status_code != 200
        assert "error" in response.json()
        assert routing._weekend_failed_at is None, "a real refusal is not a missing graph"
        post(client, {**good_body(), "when": "weekend"})
        assert len(weekend_calls) == 2, "so the weekend graph is asked again"

    def test_a_real_no_path_on_the_weekend_graph_is_not_masked(
        self, client, facility_segments, router
    ):
        """442 (no path) is the graph's answer, not a missing graph: reported,
        and the standard graph is not asked in its place."""
        calls = []

        def transport(url, payload, timeout):
            calls.append(url)
            raise routing.RouterRefused(400, 442, "No path could be found for input")

        router(transport)
        response = post(client, {**good_body(), "when": "weekend"})
        assert response.status_code != 200
        assert all(url.startswith(settings.VALHALLA_UPSTREAMS["weekend"]) for url in calls)

    def test_no_weekend_settings_row_plans_on_standard(
        self, client, facility_segments, router, weekend_rows_read
    ):
        """A deployment before its first four-graph promotion, or after a
        rollback withdrew the weekend graph, has no weekend row."""
        from core.models import ValhallaUpstream

        ValhallaUpstream.objects.filter(variant="weekend").delete()
        fake = router(standard_router())
        body = post(client, {**good_body(), "when": "weekend"}).json()
        assert body["variant"] == "standard"
        assert all(url.startswith(settings.VALHALLA_UPSTREAMS["standard"]) for url, _ in fake.calls)
        # A row naming no build is no promotion either.
        ValhallaUpstream.objects.create(variant="weekend", url="http://valhalla-weekend:8002")
        fake = router(standard_router())
        assert post(client, {**good_body(), "when": "weekend"}).json()["variant"] == "standard"
        # And once a weekend build is promoted, its row sends the ride there.
        ValhallaUpstream.objects.filter(variant="weekend").update(build_id="20260917T080000Z")
        fake = router(standard_router())
        assert post(client, {**good_body(), "when": "weekend"}).json()["variant"] == "weekend"

    def test_a_failed_weekend_router_is_not_asked_again_for_a_minute(
        self, client, facility_segments, router, monkeypatch
    ):
        """Between the deploy and `up -d valhalla-weekend`, or with the weekend
        router hung, every weekend ride paid the failure (2.5-35 s). It is
        remembered for WEEKEND_FAILURE_TTL_S."""
        weekend_calls = []
        standard = standard_router()

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["weekend"]):
                weekend_calls.append(timeout)
                raise routing.RouterUnavailable("connection refused")
            return standard(url, payload, timeout)

        now = [1000.0]
        monkeypatch.setattr(routing, "clock", lambda: now[0])
        router(transport)
        assert post(client, {**good_body(), "when": "weekend"}).json()["variant"] == "standard"
        assert len(weekend_calls) == 1
        assert weekend_calls[0] <= routing.WEEKEND_TIMEOUT_S, "a hung one is cut short"
        now[0] += routing.WEEKEND_FAILURE_TTL_S - 1
        assert post(client, {**good_body(), "when": "weekend"}).json()["variant"] == "standard"
        assert len(weekend_calls) == 1, "not asked again inside the minute"
        now[0] += 2
        post(client, {**good_body(), "when": "weekend"})
        assert len(weekend_calls) == 2, "and asked again after it"

    def test_a_standard_router_that_does_not_answer_is_still_a_502(
        self, client, facility_segments, router
    ):
        def transport(url, payload, timeout):
            raise routing.RouterUnavailable("down")

        router(transport)
        assert post(client, {**good_body(), "when": "weekday_rush"}).status_code == 502
        assert post(client, {**good_body(), "when": "weekend"}).status_code == 502


@db
class TestMassRideStress:
    """The owner's "Lock at 0 (Recommended)" for Mass Ride's stress slider."""

    def test_mass_ride_refuses_any_stress_above_zero(self, client, facility_segments, router):
        fake = router(standard_router())
        assert post(client, {**good_body("mass-ride"), "stress": 1}).status_code == 400
        assert fake.calls == []
        router(standard_router())
        assert post(client, {**good_body("mass-ride"), "stress": 0}).status_code == 200

    def test_only_mass_ride_is_locked(self):
        assert {n for n, p in presets.PRESETS.items() if p.stress_max < presets.STRESS_MAX} == {
            "mass-ride"
        }


@db
class TestCargoAssist:
    def test_assist_takes_the_ebike_graph_and_a_faster_pace(
        self, client, facility_segments, router
    ):
        fake = router(standard_router())
        body = post(client, {**good_body("cargo"), "assist": True, "when": "weekend"}).json()
        assert body["variant"] == "ebike"
        assert body["dials"]["assist"] is True
        options = sent_options(fake)
        assert options["cycling_speed"] > presets.CARGO_PLANNING_SPEED_KMH
        # On the e-bike graph, and on the weekend graph too near the fixture's weekend
        # closure (the owner, round 3, 2026-11-08, of weekend e-bike rides: "Yes").
        bases = {settings.VALHALLA_UPSTREAMS[v] for v in ("ebike", "weekend")}
        assert all(any(url.startswith(base + "/") for base in bases) for url, _ in fake.calls)
        assert any(url.startswith(settings.VALHALLA_UPSTREAMS["weekend"]) for url, _ in fake.calls)

    def test_assist_keeps_cargos_hill_averse_start(
        self, client, facility_segments, router, settings
    ):
        # In turn: on the pool the middle's route is asked beside the first.
        settings.ROUTER_PARALLEL_CALLS = 1
        fake = router(standard_router())
        body = post(client, {**good_body("cargo"), "assist": True}).json()
        assert body["dials"]["hills"] == presets.CARGO_HILLS
        assert sent_options(fake)["use_hills"] == presets.use_hills_for(presets.CARGO_HILLS)

    def test_without_assist_cargo_is_unchanged(self, client, facility_segments, router):
        fake = router(standard_router())
        body = post(client, {**good_body("cargo"), "when": "weekday_rush"}).json()
        assert body["variant"] == "standard"
        assert body["dials"]["assist"] is False
        assert sent_options(fake)["cycling_speed"] == presets.CARGO_PLANNING_SPEED_KMH

    @pytest.mark.parametrize("extra", [{"assist": 1}, {"assist": "yes"}])
    def test_assist_must_be_a_boolean(self, extra, client, facility_segments, router):
        router(standard_router())
        assert post(client, {**good_body("cargo"), **extra}).status_code == 400

    def test_assist_is_cargo_only(self, client, facility_segments, router):
        fake = router(standard_router())
        assert post(client, {**good_body("default"), "assist": True}).status_code == 400
        assert fake.calls == []


@db
def test_legal_but_avoid_is_its_own_key_and_the_sum_is_the_distance(
    client, facility_segments, router
):
    """Way 303 had no segment row; as tier 5 its 500 m are "5", not "unknown"."""
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {facility_segments}.segment (osm_way_id, ordinal, geometry, stress_tier, "
            "stress_rule, facility) VALUES (303, 0, ST_GeomFromText(%s, 4326), 5, 'test', 'none')",
            ["LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in VERTICES[3:5]) + ")"],
        )
    router(standard_router())
    stress = post(client, {**good_body(), "when": "weekday_rush"}).json()["stress_m"]
    assert stress["5"] == pytest.approx(500.0)
    assert stress["unknown"] == pytest.approx(0.0)
    assert sum(stress.values()) == pytest.approx(2200.0)


@pytest.mark.parametrize("name", sorted(presets.PRESETS))
def test_every_preset_charges_entering_a_legal_but_avoid_way(name):
    """The alley penalty is how tier 5 reaches every preset, Mass Ride at
    use_roads 1.0 included (core.presets.AVOID_ENTRY_PENALTY_S), and
    destination-only ways keep Valhalla's own penalty: none is sent."""
    options = presets.costing(name)["bicycle"]
    assert options["alley_penalty"] == presets.AVOID_ENTRY_PENALTY_S
    assert presets.AVOID_ENTRY_PENALTY_S >= 15 * 60
    assert "destination_only_penalty" not in options
    assert "service_penalty" not in options


WHY = ("direction", "category", "public_note", "display")


@db
class TestTheStressAdjustmentsARouteUses:
    """The owner, 2026-09-27: "Only provide the warnings if the route goes over
    the road." The answer names the adjustments the traced route rides over,
    with the why only where the segment table carries it."""

    def mark(self, live, way, ordinal, **columns) -> None:
        sets = ", ".join(f"{name} = %s" for name in columns)
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {live}.segment SET {sets} WHERE osm_way_id = %s AND ordinal = %s",
                [*columns.values(), way, ordinal],
            )

    def test_a_route_over_no_adjustment_has_none(self, client, facility_segments, router):
        router(standard_router())
        assert post(client, good_body()).json()["stress_adjustments"] == []

    def test_a_public_approved_adjustment_carries_its_note(self, client, facility_segments, router):
        self.mark(
            facility_segments,
            202,
            0,
            stress_adjustment_id="a-stretch",
            stress_computed_tier=2,
            stress_adjustment_direction="up",
            stress_adjustment_category="sightlines",
            stress_adjustment_note="Off-ramp traffic merges in at a blind corner.",
            stress_adjustment_display="route_only",
        )
        router(standard_router())
        (used,) = post(client, good_body()).json()["stress_adjustments"]
        assert used == {
            "adjustment_id": "a-stretch",
            "tier": 3,
            "adjusted": True,
            "length_m": pytest.approx(used["length_m"]),
            "direction": "up",
            "category": "sightlines",
            "public_note": "Off-ramp traffic merges in at a blind corner.",
            "display": "route_only",
        }
        assert used["length_m"] > 0

    def test_a_hidden_adjustment_is_only_adjusted(self, client, facility_segments, router):
        self.mark(facility_segments, 101, 0, stress_adjustment_id="quiet-one")
        self.mark(facility_segments, 202, 1, stress_adjustment_id="quiet-two")
        router(standard_router())
        used = post(client, good_body()).json()["stress_adjustments"]
        assert [u["adjustment_id"] for u in used] == ["quiet-one", "quiet-two"], "route order"
        for entry in used:
            assert entry["adjusted"] is True
            assert all(entry[key] is None for key in WHY), "no why for a hidden one"

    def test_a_live_schema_without_the_columns_has_none(
        self, client, facility_segments, router, monkeypatch
    ):
        with connection.cursor() as cursor:
            cursor.execute(
                f"ALTER TABLE {facility_segments}.segment DROP COLUMN stress_adjustment_display"
            )
        segment_info.forget_columns()
        router(standard_router())
        assert post(client, good_body()).json()["stress_adjustments"] == []


@db
def test_a_mass_ride_counts_bike_lanes_as_none(client, facility_segments, router):
    """Mass Ride rides the roadway (the owner: "Even protected bike lanes
    aren't used."), so way 202's painted lane is "none" in its breakdown, and
    the path stays a path."""
    router(standard_router())
    ordinary = post(client, {**good_body("default"), "when": "weekday_rush"}).json()["facility_m"]
    router(standard_router())
    body = post(client, {**good_body("mass-ride"), "when": "weekday_rush"}).json()
    assert body["variant"] == "no-trail"
    mass = body["facility_m"]
    assert ordinary["lane"] > 0
    assert mass["lane"] == 0 and mass["protected"] == 0
    assert mass["none"] == pytest.approx(
        ordinary["none"] + ordinary["lane"] + ordinary["protected"]
    )
    assert mass["path"] == pytest.approx(ordinary["path"])
    # And a protected lane the same way.
    with connection.cursor() as cursor:
        cursor.execute(
            f"UPDATE {facility_segments}.segment SET facility = 'protected' "
            "WHERE osm_way_id = 202 AND ordinal = 0"
        )
    router(standard_router())
    ordinary = post(client, {**good_body("default"), "when": "weekday_rush"}).json()["facility_m"]
    router(standard_router())
    mass = post(client, {**good_body("mass-ride"), "when": "weekday_rush"}).json()["facility_m"]
    assert ordinary["protected"] > 0
    assert mass["protected"] == 0


@db
def test_a_trails_off_ride_keeps_its_bike_lanes_in_the_breakdown(client, facility_segments, router):
    """The lanes-as-none relabel is Mass Ride's (it takes the roadway), not the
    no-trail graph's: a Default ride with "Keep to roads, not trails" on still
    rides way 202's painted lane, and its breakdown says so (the trails-off
    correctness review, 3)."""
    router(standard_router())
    ordinary = post(client, {**good_body("default"), "when": "weekday_rush"}).json()["facility_m"]
    router(standard_router())
    body = post(client, {**good_body("default"), "when": "weekday_rush", "trails_off": True}).json()
    assert body["variant"] == "no-trail"
    assert ordinary["lane"] > 0
    assert body["facility_m"]["lane"] == pytest.approx(ordinary["lane"])
    assert "lane" in [s["facility"] for s in body["stress_spans"]]


class _NoAnalyses(dict):
    def get(self, *a, **k):
        return None


class _ContextWithoutAnalyses(refine.Context):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.analyses = _NoAnalyses()


@db
def test_a_trails_off_ride_keeps_its_bike_lanes_when_the_breakdown_is_classified_again(
    client, facility_segments, router, monkeypatch
):
    """The same when the refine analysis is not reused and the breakdown is
    classified from the trace (routing's fallback): lanes stay lanes on a
    roads-only ride and are none only on Mass Ride (the trails-off mutation review)."""
    monkeypatch.setattr(refine, "Context", _ContextWithoutAnalyses)
    router(standard_router())
    ordinary = post(client, {**good_body("default"), "when": "weekday_rush"}).json()["facility_m"]
    router(standard_router())
    body = post(client, {**good_body("default"), "when": "weekday_rush", "trails_off": True}).json()
    assert body["variant"] == "no-trail"
    assert ordinary["lane"] > 0
    assert body["facility_m"]["lane"] == pytest.approx(ordinary["lane"])
    router(standard_router())
    mass = post(client, {**good_body("mass-ride"), "when": "weekday_rush"}).json()["facility_m"]
    assert mass["lane"] == 0


# --- The avoid half: sustained climbs and descents (the owner, 2026-09-28) ----


def ramp_profile(segments, step=30.0):
    """Elevations every `step` metres for [(length_m, grade)] ridden in order."""
    heights, e = [100.0], 100.0
    for length, grade in segments:
        for _ in range(int(length // step)):
            e += grade * step
            heights.append(e)
    return heights


# 1.5 km at 9%: a sustained climb; the same rise as a 120 m kick then flat.
LONG_STEEP = ramp_profile([(1500, 0.09)])
KICK_THEN_FLAT = ramp_profile([(120, 0.10), (1380, 0.0)])
LONG_STEEP_DOWN = ramp_profile([(1500, -0.09)])
GENTLE_DOWN = ramp_profile([(1500, -0.02)])


def with_climb_charge(trip: dict, use_hills: float) -> dict:
    """`trip` with the router cost (`summary.cost`) the live router gives it on a quiet
    street at a Hybrid's 11.2 mph (18 km/h): its metres at the quiet cost, plus the climbing
    charge it adds at `use_hills` (`climbs.router_climb_m`)."""
    charge_m = climbs.router_climb_m(routing.grade_profile(trip), use_hills)
    metres = trip["summary"]["length"] * 1000.0
    trip["summary"]["cost"] = QUIET_HYBRID * (metres + charge_m)
    return trip


def avoid_router(first, alternates) -> FakeRouter:
    def route(payload):
        use_hills = payload["costing_options"]["bicycle"].get("use_hills", 1.0)
        return {
            "trip": with_climb_charge(_trip(VERTICES, *first), use_hills),
            "alternates": [
                {"trip": with_climb_charge(_trip(VERTICES, km, elev), use_hills)}
                for km, elev in alternates
            ],
        }

    return FakeRouter(
        {"route": route, "trace_attributes": trace_answer(VERTICES, [(101, 0, 4, 2.0)])}
    )


@db
class TestAvoidingSustainedGrades:
    def test_a_long_steep_climb_loses_to_a_longer_kick(self, client, facility_segments, router):
        # The router's own route climbs 1.5 km at 9%; the alternative is 20% longer
        # (40 s at the fake's 100 s a km) and climbs only a 120 m kick.
        router(avoid_router((2.0, LONG_STEEP), [(2.4, KICK_THEN_FLAT)]))
        body = post(client, {**good_body(), "hills": -60}).json()
        assert body["hills_avoid"]["chosen"] == 1
        # The kick still costs its time; the long climb far more.
        assert 0 < body["hills_avoid"]["grade_cost_s"] < 500
        assert body["hills_avoid"]["direct_grade_cost_s"] > 500
        assert body["hills_avoid"]["weight"] == 0.6
        assert body["distance_m"] == pytest.approx(2400.0)

    def test_a_short_kick_is_kept(self, client, facility_segments, router):
        # At -30 (an LT1 grade of 5.9%) a 120 m kick at 10% costs less than 400 m more riding.
        router(avoid_router((2.0, KICK_THEN_FLAT), [(2.4, ramp_profile([(1500, 0.0)]))]))
        assert post(client, {**good_body(), "hills": -30}).json()["hills_avoid"]["chosen"] == 0

    def test_a_steep_descent_is_avoided_by_cargo_and_kept_by_fast(
        self, client, facility_segments, router
    ):
        routes = ((2.0, LONG_STEEP_DOWN), [(2.3, GENTLE_DOWN)])
        router(avoid_router(*routes))
        cargo = post(client, {**good_body("cargo"), "hills": -60}).json()["hills_avoid"]
        assert (cargo["chosen"], cargo["brake_grade"]) == (1, 0.03)
        router(avoid_router(*routes))
        fast = post(client, {**good_body("fast"), "hills": -60}).json()["hills_avoid"]
        assert (fast["chosen"], fast["brake_grade"]) == (0, None)

    def test_the_slider_scales_it(self, client, facility_segments, router):
        # 4 km longer: more than the 9% climb costs at -5 (an LT1 grade of 7.9%), less than
        # at -100 (1%; `hill_cost.lt1_grade_for`).
        routes = ((2.0, LONG_STEEP), [(6.0, KICK_THEN_FLAT)])
        router(avoid_router(*routes))
        assert post(client, {**good_body(), "hills": -5}).json()["hills_avoid"]["chosen"] == 0
        router(avoid_router(*routes))
        assert post(client, {**good_body(), "hills": -100}).json()["hills_avoid"]["chosen"] == 1

    def test_the_middle_is_untouched(self, client, facility_segments, router):
        fake = router(avoid_router((2.0, LONG_STEEP), [(2.4, KICK_THEN_FLAT)]))
        body = post(client, {**good_body(), "hills": 0}).json()
        assert body["hills_avoid"] is None
        assert "alternates" not in fake.calls[0][1]
        assert body["distance_m"] == pytest.approx(2000.0)

    def test_a_via_point_keeps_the_router_route_and_says_why(
        self, client, facility_segments, router
    ):
        fake = router(standard_router())
        points = [list(VERTICES[0]), list(VERTICES[2]), list(VERTICES[-1])]
        body = post(client, {"points": points, "preset": "default", "hills": -50}).json()
        assert "alternates" not in fake.calls[0][1]
        assert body["hills_avoid"]["limited"] == "two_points"
        assert body["hills_avoid"]["chosen"] == 0


def test_every_preset_states_a_brake_grade():
    """Proposed per ride type for the owner to confirm (the owner, 2026-09-28:
    "Depends on ride type"); Cargo's is the owner's 2-3%."""
    assert set(presets.BRAKE_GRADES) == set(presets.PRESETS)
    assert presets.PRESETS["cargo"].brake_grade == 0.03
    graded = [g for g in presets.BRAKE_GRADES.values() if g is not None]
    assert min(graded) == presets.PRESETS["cargo"].brake_grade
    assert presets.PRESETS["default"].brake_grade > presets.PRESETS["cargo"].brake_grade


def test_grade_profile_splits_legs():
    trip = route_answer([(VERTICES, 0.09, [1.0, 2.0, 3.0, 4.0]), (VERTICES, 0.09, [4.0, 5.0])])[
        "trip"
    ]
    profile = routing.grade_profile(trip)
    assert profile[:4] == [(0.0, 1.0), (30.0, 2.0), (60.0, 3.0), (90.0, 4.0)]
    assert profile[4][1] is None
    assert profile[5] == (90.0, 4.0)


def test_grade_profile_puts_a_legs_last_sample_at_its_end():
    # T3-7: a 100 m leg samples at 0, 30, 60, 90 and its end, not at 120 m.
    trip = {"legs": [{"summary": {"length": 0.1}, "elevation": [0.0, 3.0, 6.0, 9.0, 10.0]}]}
    profile = routing.grade_profile(trip)
    assert profile[4] == (100.0, 10.0)
    assert profile[5] == (100.0, None)


def _price(hills=-100, use_hills=None, brake_grade=0.06):
    """The Default rider's `routing.HillPrice` at a hills slider position."""
    return routing.HillPrice(
        mass_kg=90.0,
        flat_ms=18.0 / 3.6,
        hills=hills,
        use_hills=presets.use_hills_for(hills) if use_hills is None else use_hills,
        descent_weight=max(-hills, 0) / 100,
        brake_grade=brake_grade,
    )


def test_choose_by_hills_keeps_the_router_route_on_a_tie():
    trips = [_trip(VERTICES, 2.0, LONG_STEEP), _trip(VERTICES, 2.0, LONG_STEEP)]
    assert routing.choose_by_hills(trips, _price(), QUIET_HYBRID) == 0


# --- The avoid half ranks by the router's cost (correctness review, 2026-09-28) ---


def _costed(vertices, km, elevations, cost):
    trip = _trip(vertices, km, elevations)
    trip["summary"]["cost"] = cost
    return trip


def test_a_faster_but_busier_alternate_is_not_taken():
    """Mass Ride at -95 took the Frederick Douglass roadway: faster (1072 s
    against 1693 s) but dearer by the router's own cost (4346 against 4111),
    with the same sustained-grade cost. Ranked by cost, the router's own
    route stays."""
    flat = [10.0, 10.0, 10.0, 10.0]
    own = _costed(VERTICES, 3.0, flat, 4111.0)
    own["summary"]["time"] = 1693.0
    douglass = _costed(VERTICES, 2.5, flat, 4346.0)
    douglass["summary"]["time"] = 1072.0
    assert (
        routing.choose_by_hills([own, douglass], _price(-95, brake_grade=0.04), QUIET_HYBRID) == 0
    )


def test_a_dearer_alternate_still_wins_on_a_long_climb_it_avoids():
    own = with_climb_charge(_trip(VERTICES, 2.0, LONG_STEEP), 0.0)
    gentle = with_climb_charge(_trip(VERTICES, 2.4, KICK_THEN_FLAT), 0.0)
    gentle["summary"]["cost"] = max(gentle["summary"]["cost"], own["summary"]["cost"]) + 100.0
    assert routing.choose_by_hills([own, gentle], _price(-100), QUIET_HYBRID) == 1


def test_a_trip_without_a_cost_falls_back_to_its_time():
    trip = _trip(VERTICES, 2.0, [10.0, 10.0])
    assert routing._router_cost(trip) == trip["summary"]["time"]


@db
class TestAlternatesInsideTheBudget:
    """OPS review, 2026-09-28: a request for alternatives could run past the
    per-call limit and turn a ride the plain request answers into a 502."""

    def test_a_slow_request_for_alternatives_is_asked_again_without(
        self, client, facility_segments, router, settings
    ):
        # In turn: on the pool the middle's route is asked beside the first.
        settings.ROUTER_PARALLEL_CALLS = 1
        plain = standard_router()
        calls = []

        def transport(url, payload, timeout):
            calls.append((payload.get("alternates"), timeout))
            if url.endswith("/route") and "alternates" in payload:
                raise routing.RouterUnavailable("timed out")
            return plain(url, payload, timeout)

        router(transport)
        body = post(client, {**good_body(), "hills": -60}).json()
        assert calls[0] == (routing.SEEK_ALTERNATES, routing.ALTERNATES_TIMEOUT_S)
        assert calls[1][0] is None, "asked again without alternatives"
        assert body["hills_avoid"]["limited"] == "timed_out"
        assert body["distance_m"] == pytest.approx(2200.0)

    def test_the_seek_half_says_so_too(self, client, facility_segments, router):
        plain = standard_router()

        def transport(url, payload, timeout):
            if url.endswith("/route") and "alternates" in payload:
                raise routing.RouterUnavailable("timed out")
            return plain(url, payload, timeout)

        router(transport)
        body = post(client, {**good_body("mountain-goat"), "hills": 60}).json()
        assert body["hills_seek"]["limited"] == "timed_out"

    def test_the_avoid_half_stops_at_a_shorter_span(self, facility_segments, router):
        mid = [[-77.05, 38.9], [-77.05 + 0.35, 38.9]]  # about 30 km
        assert (
            routing.AVOID_MAX_SPAN_M
            < routing.haversine(routing.Point(*mid[0]), routing.Point(*mid[1]))
            < routing.SEEK_MAX_SPAN_M
        )
        fake = router(standard_router())
        body = routing.plan(mid, "default", dials=routing.Dials(hills=-50))
        assert "alternates" not in fake.calls[0][1]
        assert body["hills_avoid"]["limited"] == "long_ride"
        fake = router(seeking_router([(2.2, HILLY)]))
        routing.plan(mid, "mountain-goat", dials=routing.Dials(hills=50))
        assert fake.calls[0][1]["alternates"] == routing.SEEK_ALTERNATES


@db
class TestTheAvoidHalfNeverTradesCalmForBusy:
    """Correctness review, 2026-09-28: the hills slider never trades calm
    roads for busy ones. An alternative that wins on sustained grades is
    traced and kept only if it is no busier than the router's own route."""

    def router_with(self, own_way, alternate_way):
        own = _trip(VERTICES, 2.0, LONG_STEEP)
        alternate = _trip(list(reversed(VERTICES)), 2.4, KICK_THEN_FLAT)
        alternate_shape = alternate["legs"][0]["shape"]

        def transport(url, payload, timeout):
            if url.endswith("/route"):
                return {"trip": own, "alternates": [{"trip": alternate}]}
            way = alternate_way if payload["encoded_polyline"] == alternate_shape else own_way
            return trace_answer(VERTICES, [(way, 0, 4, 2.0)])

        return transport

    def test_a_busier_alternative_is_not_taken(self, client, facility_segments, router):
        # The router's own route on way 101 (tier 1), the gentler one on 202 (tiers 3 and 2).
        router(self.router_with(101, 202))
        assert post(client, {**good_body(), "hills": -60}).json()["hills_avoid"]["chosen"] == 0

    def test_a_calmer_alternative_is_taken(self, client, facility_segments, router):
        router(self.router_with(202, 101))
        assert post(client, {**good_body(), "hills": -60}).json()["hills_avoid"]["chosen"] == 1


# --- The right half: "fine with hills" (FOLLOWUP-HILLS-TOLERATE, OWNER-DECISIONS 242) --

# 2 km at 11%: 220 m of climbing, past the detent's LT1 grade (8%) and under the far end's.
STEADY_11PCT = ramp_profile([(2000, 0.11)])
QUIET_HYBRID = refine.QUIET_COST_FACTOR * 3.6 / 18.0


def _costed(vertices, length_km, elevations, cost_s):
    """A trip whose router cost (`summary.cost`) is given, as a real router's carries the
    climbing charge on top of its time."""
    trip = _trip(vertices, length_km, elevations)
    trip["summary"]["cost"] = cost_s
    return trip


def test_a_climb_under_the_lt1_grade_costs_only_its_time():
    """The owner, 2026-10-23: "Below LT1 you can basically downshift and chill, so it's
    essentially the same as a slightly longer flat piece". A 2 km climb at 4%, under the
    detent's 8% LT1 grade, costs its extra time and nothing more; the router's own charge
    for it is taken off."""
    hilly = _trip(VERTICES, 2.0, ramp_profile([(2000, 0.04)]))
    profile = routing.grade_profile(hilly)
    time_s, penalty_s = hill_cost.profile_cost_s(profile, 90.0, 5.0, 0)
    assert penalty_s == 0 and time_s > 0
    charge_m = climbs.router_climb_m(profile, 1.0)
    assert routing.hill_s(hilly, _price(0), QUIET_HYBRID) == pytest.approx(
        QUIET_HYBRID * (time_s * 5.0 - charge_m)
    )


def test_the_slider_sets_the_lt1_grade():
    """The owner, 2026-10-23: "You can use the slider standards for the levels ... or 1-15".
    The slider sets the LT1 grade, 1% at full avoid to 15% at the far end, so the same 8%
    climb costs less the further right the slider is, and next to nothing past its time at 100."""
    assert hill_cost.lt1_grade_for(-100) == pytest.approx(0.01)
    assert hill_cost.lt1_grade_for(0) == pytest.approx(0.08)
    assert hill_cost.lt1_grade_for(100) == pytest.approx(0.15)
    steep = _trip(VERTICES, 2.0, ramp_profile([(2000, 0.08)]))
    cost = {
        h: routing.hill_s(steep, _price(h, use_hills=1.0), QUIET_HYBRID) for h in (-100, 0, 100)
    }
    assert cost[-100] > cost[0] > cost[100]
    assert hill_cost.profile_cost_s(routing.grade_profile(steep), 90.0, 5.0, 100)[1] < 1.0


def test_between_endurance_pace_and_ftp_the_penalty_grows_exponentially():
    """ "start at a small penalty at 65% which grows until FTP, with a sharp increase after",
    "Exponential growth curve": past the casual endurance pace (the slider's grade is LT1,
    75% of FTP) the penalty per second is exponential in the share of FTP past the pace,
    0 at 65%, 1 at FTP."""
    lt1 = hill_cost.lt1_grade_for(0)
    pace = hill_cost.endurance_power_w(lt1, 90.0, 5.0)
    ftp = hill_cost.lt1_power_w(lt1, 90.0) / 0.75
    assert pace == pytest.approx(ftp * 0.65)
    rate = hill_cost.steepness_rate
    assert rate(0.0) == 0 and rate(-0.1) == 0
    assert rate(0.05) == pytest.approx(0.06, abs=0.01), "small just past 65%"
    assert rate(0.35) == pytest.approx(1.0), "one second a second at FTP"
    assert (rate(0.55) - rate(0.35)) / (rate(0.35) - rate(0.15)) == pytest.approx(math.e), (
        "e-fold per 20% of FTP"
    )
    # The owner's approved table: 0.08, 0.33, 0.66 and 1 s a second at 70, 80, 90 and 100%.
    for past, approved in [(0.05, 0.08), (0.15, 0.33), (0.25, 0.66), (0.35, 1.0)]:
        assert rate(past) == pytest.approx(approved, abs=0.15)
    seconds = 1000.0 / hill_cost.V_MIN_MS
    need = hill_cost.power_needed_w(lt1, 90.0)
    # On a climb long enough that W' adds nothing, the rate is the table's.
    _t, penalty_s = hill_cost.window_cost_s(1000.0, lt1, 90.0, 5.0, lt1, math.inf)
    assert penalty_s == pytest.approx(seconds * rate((need - pace) / ftp))
    assert hill_cost.window_cost_s(1000.0, 0.02, 90.0, 5.0, lt1)[1] == 0, "under the pace"


def test_a_short_kick_costs_far_less_than_a_long_climb_at_the_same_grade():
    """A climb is weighed as the sustained effort it equals over its length (W_PRIME_S): the
    owner, "10% can be done for 100m of riding, people would just sprint before it", and
    "more long term stamina than short term". At 3% easy (the 2026-10-23 PC check that gave
    0.75 mi and Reno Rd to save 3 m of climb), a 1,000 ft (300 m) pitch at 6% costs about a
    minute, where it cost a quarter of an hour, and a 2 mi (3 km) climb still costs its full
    rate."""
    hills = -71
    assert hill_cost.lt1_grade_for(hills) == pytest.approx(0.03, abs=0.001)

    def ramp(run_m, grade):
        n = int(run_m // 30)
        return [(i * run_m / n, i * run_m / n * grade) for i in range(n + 1)]

    kick = hill_cost.profile_cost_s(ramp(300.0, 0.06), 90.0, 5.0, hills)[1]
    assert 30.0 < kick < 120.0
    lt1 = hill_cost.lt1_grade_for(hills)
    unscaled = hill_cost.window_cost_s(300.0, 0.06, 90.0, 5.0, lt1, math.inf)[1]
    # (Since routing hunt 4, T4-1, the kick costs at least what its 18 m (60 ft) of rise
    # costs at a gentler grade, which lasts longer and gets less of W'.)
    assert kick < unscaled / 8, "a quarter of an hour before W'"
    long_s = hill_cost.profile_cost_s(ramp(3000.0, 0.06), 90.0, 5.0, hills)[1]
    sustained = hill_cost.window_cost_s(3000.0, 0.06, 90.0, 5.0, lt1, math.inf)[1]
    assert long_s > 0.6 * sustained
    # The windows of one climb share its length: ten 300 m pieces of the long ramp are not
    # ten kicks.
    assert long_s > 50 * kick
    # Elevation noise does not split a climb into kicks: a 0.3 m dip every 600 m leaves the
    # 3 km climb whole. A real descent between two kicks keeps them apart.
    noisy = []
    for step in range(5):
        base = step * 900.0, step * 600.0 * 0.06 - step * 0.3
        noisy += [(base[0] + x, base[1] + y) for x, y in ramp(600.0, 0.06)]
        noisy += [(base[0] + 600.0 + x, base[1] + 36.0 - 0.001 * x) for x, _ in ramp(300.0, 0.0)][
            1:
        ]
    noisy_s = hill_cost.profile_cost_s(noisy, 90.0, 5.0, hills)[1]
    assert noisy_s == pytest.approx(long_s, rel=0.05)
    apart = ramp(300.0, 0.06) + [(300.0 + x, 18.0 - 0.03 * x) for x, _ in ramp(600.0, 0.0)][1:]
    apart += [(900.0 + x, y) for x, y in ramp(300.0, 0.06)][1:]
    assert hill_cost.profile_cost_s(apart, 90.0, 5.0, hills)[1] == pytest.approx(2 * kick, rel=0.1)
    # Nor does a via point (`grade_profile`'s gap between legs).
    gapped = ramp(3000.0, 0.06)
    gapped = gapped[:51] + [(gapped[50][0] + 1.0, None)] + gapped[51:]
    gapped_s = hill_cost.profile_cost_s(gapped, 90.0, 5.0, hills)[1]
    assert gapped_s == pytest.approx(long_s, rel=0.05)


def test_pushing_the_bike_up_is_a_last_resort():
    """The owner, 2026-10-23: "if you are having to push a bike up a hill it's going to be a
    last resort". Where riding would cost more than pushing, the climb is pushed: its time
    plus WALK_PENALTY a second pushed, which caps the curve on a grade far past the rider."""
    lt1 = hill_cost.lt1_grade_for(-60)

    def pushed(grade):
        push_s = 1000.0 / hill_cost.push_ms(grade)
        return (push_s - 1000.0 / 5.0, push_s * hill_cost.WALK_PENALTY)

    # Pushed: the pushing time, and at least WALK_PENALTY a second pushed (more where the
    # same rise pushed up a gentler grade would cost more, routing hunt 4, T4-1).
    for grade in (0.10, 0.15):
        time_s, penalty_s = hill_cost.window_cost_s(1000.0, grade, 90.0, 5.0, lt1)
        assert time_s == pytest.approx(pushed(grade)[0])
        assert penalty_s >= pushed(grade)[1] - 1e-6
    assert sum(pushed(0.10)) > 60 * 60, "an hour and more for 0.6 mi (1 km) pushed"
    # "pushing a bike up a steep hill is still pretty challenging. 2.5 mph is probably fast":
    # slower the steeper it is.
    assert hill_cost.push_ms(0.15) < hill_cost.push_ms(0.06) < hill_cost.WALK_MS
    ridden = hill_cost.window_cost_s(1000.0, 0.06, 90.0, 5.0, lt1)
    assert 0 < sum(ridden) < sum(pushed(0.06))
    # At the detent 14% is still ridden, dearly.
    assert sum(hill_cost.window_cost_s(1000.0, 0.14, 90.0, 5.0, 0.08)) < sum(pushed(0.14))


def test_weight_changes_the_climbing_time_only_and_the_slider_the_penalty():
    """The owner, 2026-10-23: "Weight should only really affect the extra time component, as
    heavily loaded touring bikes tend to have good climbing gears. Penalty is by slider." """
    lt1 = hill_cost.lt1_grade_for(0)
    light_t, light_p = hill_cost.window_cost_s(1000.0, 0.09, 90.0, 5.0, lt1)
    heavy_t, heavy_p = hill_cost.window_cost_s(1000.0, 0.09, 130.0, 5.0, lt1)
    assert heavy_t > light_t
    assert heavy_p == light_p > 0
    # A loaded bike crawls in low gears, but no slower than pushing it.
    walk_s = 1000.0 / hill_cost.push_ms(0.05) - 1000.0 / 5.0
    assert hill_cost.window_cost_s(1000.0, 0.05, 300.0, 5.0, lt1)[0] <= walk_s


def test_a_steeper_window_never_costs_less_at_any_weight():
    """A rider lighter or heavier than the standard one is timed at the standard rider's
    power; held at V_MIN_MS, that power rises with the grade, and a light rider used to climb
    8% faster than 7%. Over every weight and slider position the cost only rises."""
    for hills in (hill_cost.HILLS_MIN, -50, 0, 50, hill_cost.HILLS_MAX):
        lt1 = hill_cost.lt1_grade_for(hills)
        for mass in (25.0, 30.0, 48.0, 70.0, 90.0, 100.0, 130.0, 200.0, 450.0, 700.0):
            costs = [
                sum(hill_cost.window_cost_s(300.0, step / 1000, mass, 5.0, lt1))
                for step in range(1, 301)
            ]
            drops = [i for i in range(1, len(costs)) if costs[i] < costs[i - 1] - 1e-9]
            assert not drops, (hills, mass, [(i + 1) / 1000 for i in drops[:3]])


def test_the_same_rise_never_costs_less_up_a_steeper_grade():
    """Routing hunt 4, T4-1: at full avoid a pushed climb cost its time, which hardly grows
    with the grade, so 91 m (300 ft) of rise cost 10,000 s at 5% and 4,800 s at 15%, and
    'avoid hills' took a 15% wall over a 3-6% climb. For a fixed rise, a steeper climb now
    never costs less (time plus penalty), at every slider position, flat speed and
    assist, for the standard rider and lighter ones. (A heavier rider's own climbing time per
    metre of rise can still fall with the grade; the penalty's floor is the standard
    rider's, as the penalty is.)"""

    def ramp(rise_m, grade):
        run = rise_m / grade
        n = max(1, int(run // 30))
        return [(i * run / n, i * run / n * grade) for i in range(n + 1)]

    grades = [step / 1000 for step in range(10, 251, 10)]
    for rise_m in (15.0, 91.4):
        for flat_ms in (13.0 / 3.6, 5.0, 24.0 / 3.6):
            for mass, assist_w in ((60.0, 0.0), (85.0, 0.0), (90.0, 0.0), (108.0, 250.0)):
                for hills in range(hill_cost.HILLS_MIN, hill_cost.HILLS_MAX + 1, 20):
                    costs = [
                        sum(
                            hill_cost.profile_cost_s(
                                ramp(rise_m, grade), mass, flat_ms, hills, assist_w
                            )
                        )
                        for grade in grades
                    ]
                    drops = [
                        (grades[i - 1], grades[i])
                        for i in range(1, len(costs))
                        if costs[i] < costs[i - 1] * (1 - 1e-9)
                    ]
                    assert not drops, (rise_m, flat_ms, mass, hills, drops[:3])
    # One window, its own climb or one long enough that W' adds nothing.
    for hills in (-100, -60, -30, 0):
        lt1 = hill_cost.lt1_grade_for(hills)
        for climb_s in (None, math.inf):
            costs = [
                sum(hill_cost.window_cost_s(30.0 / g, g, 85.0, 5.0, lt1, climb_s)) for g in grades
            ]
            assert all(b >= a * (1 - 1e-9) for a, b in zip(costs, costs[1:], strict=False))
    # The finding's own numbers: 85 kg at 5 m/s, 91 m up at full avoid.
    at = {g: sum(hill_cost.profile_cost_s(ramp(91.4, g), 85.0, 5.0, -100)) for g in (0.05, 0.15)}
    assert at[0.15] >= at[0.05]


def test_fine_with_hills_takes_the_shorter_route_only_where_it_is_quick_enough():
    """A 2 km climb at 11% against flat routes: at "fine with hills" (LT1 15%) it costs its
    time alone and beats a flat route 2.6 km longer, not one 0.4 km longer; at the detent
    (LT1 8%) its steepness penalty keeps even the longer flat one."""
    flat_long = _costed(VERTICES, 4.6, [10.0] * 80, 4600.0 * QUIET_HYBRID)
    flat_short = _costed(VERTICES, 2.4, [10.0] * 80, 2400.0 * QUIET_HYBRID)
    steep = with_climb_charge(_trip(VERTICES, 2.0, STEADY_11PCT), 1.0)
    top = _price(100, use_hills=1.0)
    assert routing.choose_by_hills([flat_long, steep], top, QUIET_HYBRID) == 1
    assert routing.choose_by_hills([flat_short, steep], top, QUIET_HYBRID) == 0
    assert routing.choose_by_hills([flat_long, steep], _price(0), QUIET_HYBRID) == 0


@db
class TestFineWithHills:
    """The right half of the hills slider on every ride type but Mountain Goat."""

    def router_with(self, own_way=101, alternate_way=101):
        # A long flat route, and a short one up 2 km at 11% that the router charged for
        # its climbing as the live router does at the detent.
        own = _costed(VERTICES, 4.6, [10.0] * 80, 4600.0 * QUIET_HYBRID)
        alternate = _trip(list(reversed(VERTICES)), 2.0, STEADY_11PCT)
        alternate["summary"]["cost"] = QUIET_HYBRID * (
            2000.0 + climbs.router_climb_m(routing.grade_profile(alternate), 1.0)
        )
        alternate_shape = alternate["legs"][0]["shape"]
        calls = []

        def transport(url, payload, timeout):
            calls.append((url, payload))
            if url.endswith("/route"):
                return {"trip": own, "alternates": [{"trip": alternate}]}
            way = alternate_way if payload["encoded_polyline"] == alternate_shape else own_way
            return trace_answer(VERTICES, [(way, 0, 4, 2.0)])

        return transport, calls

    def test_the_more_direct_route_wins_at_the_top(self, client, facility_segments, router):
        transport, calls = self.router_with()
        router(transport)
        body = post(client, {**good_body(), "hills": 100}).json()
        first = calls[0][1]
        assert first["alternates"] == routing.SEEK_ALTERNATES
        assert first["costing_options"]["bicycle"]["use_hills"] == 1.0
        assert body["hills_seek"] is None and body["hills_avoid"] is None
        tolerate = body["hills_tolerate"]
        assert tolerate["candidates"] == 2 and tolerate["chosen"] == 1
        assert tolerate["weight"] == 1.0
        assert tolerate["discount_s"] > 0
        assert tolerate["extra_climb_m"] > 0
        assert tolerate["extra_distance_m"] == pytest.approx(-2600.0)

    def test_a_little_tolerance_keeps_the_routers_route(self, client, facility_segments, router):
        transport, _calls = self.router_with()
        router(transport)
        body = post(client, {**good_body(), "hills": 20}).json()
        assert body["hills_tolerate"]["chosen"] == 0
        assert body["hills_tolerate"]["weight"] == 0.2

    def test_never_a_busier_route(self, client, facility_segments, router):
        # The router's own route on way 101 (tier 1), the direct one on 202 (tiers 3 and 2).
        transport, _calls = self.router_with(101, 202)
        router(transport)
        assert post(client, {**good_body(), "hills": 100}).json()["hills_tolerate"]["chosen"] == 0

    def test_mountain_goat_still_seeks(self, client, facility_segments, router):
        router(seeking_router([(2.2, HILLY)]))
        body = post(client, {**good_body("mountain-goat"), "hills": 60}).json()
        assert body["hills_tolerate"] is None
        assert body["hills_seek"]["chosen"] == 1

    def test_ebike_starts_fine_with_hills(self, client, facility_segments, router):
        transport, _calls = self.router_with()
        router(transport)
        body = post(client, good_body("ebike")).json()
        assert body["dials"]["hills"] == presets.EBIKE_HILLS > 0
        assert body["hills_tolerate"]["weight"] == presets.EBIKE_HILLS / 100

    def test_a_via_point_says_why(self, client, facility_segments, router):
        fake = router(standard_router())
        points = [list(VERTICES[0]), list(VERTICES[2]), list(VERTICES[-1])]
        body = post(client, {"points": points, "preset": "default", "hills": 50}).json()
        assert "alternates" not in fake.calls[0][1]
        assert body["hills_tolerate"]["limited"] == "two_points"
        assert body["hills_tolerate"]["chosen"] == 0

    def test_it_stops_at_the_avoid_halfs_span(self, facility_segments, router):
        mid = [[-77.05, 38.9], [-77.05 + 0.35, 38.9]]  # about 30 km
        fake = router(standard_router())
        body = routing.plan(mid, "default", dials=routing.Dials(hills=50))
        assert "alternates" not in fake.calls[0][1]
        assert body["hills_tolerate"]["limited"] == "long_ride"


def test_the_calm_search_swaps_the_routers_climbing_charge_for_the_riders():
    """`refine.Analysis.score` takes the router's climbing charge off and adds the rider's
    (`hill_m`), so the calm search ranks as the choice did."""
    read = refine.Analysis(
        length_m=2000.0,
        cost_s=600.0,
        exposure_m=0.0,
        climb_m=100.0,
        pieces=[],
        classes=[],
        events=None,
        router_climb_m=1300.0,
        hill_m=2000.0,
    )
    ctx = type("Ctx", (), {})()
    ctx.rate, ctx.weight, ctx.quiet_cost, ctx.wait_weight = 0.0, 1.0, 0.44, 1.0
    ctx.bend_weight = 0.0
    ctx.maxcalm = False
    assert read.score(ctx) == pytest.approx(600.0 + 0.44 * (2000.0 - 1300.0))


@db
class TestTrafficWinsOverHills:
    """The owner, 2026-09-28 (item 61): "Traffic wins (Recommended)". Hill
    avoidance never makes a route busier than the same trip at the middle of
    the hills slider."""

    def router_with(self, avoid_way, middle_way, middle_fails=False):
        avoid = _trip(VERTICES, 2.0, KICK_THEN_FLAT)
        middle = _trip(list(reversed(VERTICES)), 2.2, LONG_STEEP)
        middle_shape = middle["legs"][0]["shape"]
        calls = []

        def transport(url, payload, timeout):
            if url.endswith("/route"):
                if payload["costing"] == "pedestrian":
                    raise routing.RouterRefused(400, 442, "no walk-in in this test")
                use_hills = payload["costing_options"]["bicycle"]["use_hills"]
                calls.append(
                    (use_hills, "alternates" in payload, timeout, "exclude_locations" in payload)
                )
                if use_hills == 1.0:
                    if middle_fails:
                        raise routing.RouterUnavailable("timed out")
                    return {"trip": middle}
                return {"trip": avoid}
            way = middle_way if payload["encoded_polyline"] == middle_shape else avoid_way
            return trace_answer(VERTICES, [(way, 0, 4, 2.0)])

        return transport, calls

    def test_a_busier_hill_avoiding_route_gives_way_to_the_middle(
        self, client, facility_segments, router
    ):
        # The hill-avoiding route on way 202 (tiers 3 and 2), the middle on 101 (tier 1).
        transport, calls = self.router_with(202, 101)
        router(transport)
        body = post(client, {**good_body(), "hills": -60}).json()
        assert body["hills_avoid"]["kept_middle"] is True
        assert body["distance_m"] == pytest.approx(2200.0), "the middle's route"
        # The middle's own ask: the plan's request at the middle, no alternatives and nothing
        # excluded (the calm search's asks after it are at the middle too: hunt P4, below).
        middle_call = [c for c in calls if c[0] == 1.0 and not c[1] and not c[3]]
        assert len(middle_call) == 1
        assert middle_call[0][1] is False, "one /route, without alternatives"
        assert middle_call[0][2] <= routing.ALTERNATES_TIMEOUT_S

    def test_with_the_middle_kept_the_search_asks_at_the_middle_too(
        self, client, facility_segments, router, settings
    ):
        """Hunt P4: the search's candidates were routed at the plan's hill-avoiding
        `use_hills` and scored as if routed at the middle's (the trace costing's), so each
        paid the router's climb charge the route kept did not. Every ask after the middle's
        is at the middle's now; before it, only the plan's own ask was at 0.4."""
        # In turn: on the pool the middle's route is asked beside the first.
        settings.ROUTER_PARALLEL_CALLS = 1
        transport, calls = self.router_with(202, 101)
        router(transport)
        # At 90 the calm search runs (rate above 0) and ranks the router's alternatives,
        # which it now asks for itself.
        body = post(client, {**good_body(), "hills": -60, "stress": 90}).json()
        assert body["hills_avoid"]["kept_middle"] is True
        first_middle = next(i for i, c in enumerate(calls) if c[0] == 1.0 and not c[1] and not c[3])
        later = calls[first_middle + 1 :]
        assert later, "the search asked the router for something"
        assert {c[0] for c in later} == {1.0}

    @pytest.mark.parametrize("own,middle", [(202, 101), (101, 202)])
    def test_the_middle_asked_beside_the_first_route_changes_no_answer(
        self, client, facility_segments, router, settings, own, middle
    ):
        """On the pool the middle's route is asked for beside the first (`_ask_middle_early`):
        once, and the plan answers as it does with the calls in turn."""
        found = []
        for at_once in (1, 3):
            settings.ROUTER_PARALLEL_CALLS = at_once
            transport, calls = self.router_with(own, middle)
            router(transport)
            body = post(client, {**good_body(), "hills": -60}).json()
            asked = sorted(c[:2] for c in calls if c[0] == 1.0 and not c[1])
            found.append((body["geometry"], body["hills_avoid"], asked))
        assert found[0] == found[1]

    def test_with_the_avoiding_route_kept_the_search_asks_as_the_plan_did(
        self, client, facility_segments, router
    ):
        transport, calls = self.router_with(101, 202)
        router(transport)
        body = post(client, {**good_body(), "hills": -60, "stress": 90}).json()
        assert body["hills_avoid"]["kept_middle"] is False
        searched = [c for c in calls if c[1] or c[3]]
        assert all(c[0] != 1.0 for c in searched)

    def test_a_calmer_hill_avoiding_route_is_kept(self, client, facility_segments, router):
        transport, _calls = self.router_with(101, 202)
        router(transport)
        body = post(client, {**good_body(), "hills": -60}).json()
        assert body["hills_avoid"]["kept_middle"] is False
        assert body["distance_m"] == pytest.approx(2000.0)

    def test_an_equally_busy_one_is_kept(self, client, facility_segments, router):
        transport, _calls = self.router_with(202, 202)
        router(transport)
        assert (
            post(client, {**good_body(), "hills": -60}).json()["hills_avoid"]["kept_middle"]
            is False
        )

    def test_a_middle_call_that_fails_keeps_the_answer(self, client, facility_segments, router):
        transport, _calls = self.router_with(202, 101, middle_fails=True)
        router(transport)
        response = post(client, {**good_body(), "hills": -60})
        assert response.status_code == 200
        assert response.json()["hills_avoid"]["kept_middle"] is False
        assert response.json()["distance_m"] == pytest.approx(2000.0)

    def test_it_applies_where_no_alternatives_were_asked_for(
        self, client, facility_segments, router
    ):
        """A via point: the router's own hill-avoiding route, still no busier."""
        transport, _calls = self.router_with(202, 101)
        router(transport)
        points = [list(VERTICES[0]), list(VERTICES[2]), list(VERTICES[-1])]
        body = post(client, {"points": points, "preset": "default", "hills": -50}).json()
        assert body["hills_avoid"]["limited"] == "two_points"
        assert body["hills_avoid"]["kept_middle"] is True

    def test_a_slow_first_route_leaves_the_answers_traces_their_time(
        self,
        client,
        facility_segments,
        router,
        clock,  # noqa: F811
    ):
        """Correctness review, round 3 (S1): a 3-point Cargo ride whose first
        route took 21 s and whose middle call hung was answered at 37 s with
        every metre "unknown". The middle call now gets what is left less the
        traces' reserve, and the answer is traced."""
        transport, calls = self.router_with(202, 101)
        slow = timed(clock, transport, {"route": [21.0, 100.0]})
        router(slow)
        points = [list(VERTICES[0]), list(VERTICES[2]), list(VERTICES[-1])]
        started = clock.now
        body = post(client, {"points": points, "preset": "cargo", "hills": -60}).json()
        assert body["hills_avoid"]["kept_middle"] is False
        assert body["stress_m"]["unknown"] == 0
        assert body["facility_m"]["unknown"] == 0
        middle_timeout = slow.timeouts[1]
        budget_end = started + routing.PLAN_BUDGET_S - routing.ANSWER_RESERVE_S
        assert middle_timeout <= budget_end - routing.MIDDLE_TRACE_RESERVE_S - (started + 21.0)
        assert clock.now - started < routing.PLAN_BUDGET_S

    def test_with_too_little_time_left_the_middle_is_not_asked(
        self,
        client,
        facility_segments,
        router,
        clock,  # noqa: F811
    ):
        transport, calls = self.router_with(202, 101)
        router(timed(clock, transport, {"route": [27.0]}))
        points = [list(VERTICES[0]), list(VERTICES[2]), list(VERTICES[-1])]
        body = post(client, {"points": points, "preset": "cargo", "hills": -60}).json()
        assert [c for c in calls if c[0] == 1.0] == [], "no middle call"
        assert body["hills_avoid"]["kept_middle"] is False
        assert body["stress_m"]["unknown"] == 0

    @pytest.mark.parametrize(("avoid_way", "middle_way"), [(202, 101), (101, 202)])
    def test_the_answers_route_is_traced_once(
        self, avoid_way, middle_way, client, facility_segments, router
    ):
        """The check traced both routes; the one answered is not traced again."""
        transport, _calls = self.router_with(avoid_way, middle_way)
        traced = []

        def counting(url, payload, timeout):
            if url.endswith("/trace_attributes"):
                traced.append(payload["encoded_polyline"])
            return transport(url, payload, timeout)

        router(counting)
        post(client, {**good_body(), "hills": -60})
        assert len(traced) == 2
        assert len(set(traced)) == 2

    def test_a_chosen_alternative_is_traced_once_too(self, client, facility_segments, router):
        """The re-check of 152261f (P12): with an alternative chosen, the
        router's own route and the alternative are traced by calmer_or_own,
        the middle by the traffic-wins check, and the alternative answered
        reuses its trace - three traces, not four."""
        own = _trip(VERTICES, 2.0, LONG_STEEP)
        alternative = _trip(list(reversed(VERTICES)), 2.4, KICK_THEN_FLAT)
        traced = []

        def transport(url, payload, timeout):
            if url.endswith("/route"):
                if payload["costing"] == "pedestrian":
                    raise routing.RouterRefused(400, 442, "no walk-in in this test")
                if payload["costing_options"]["bicycle"]["use_hills"] == 1.0:
                    return {"trip": own}
                return {"trip": own, "alternates": [{"trip": alternative}]}
            use_hills = payload["costing_options"]["bicycle"]["use_hills"]
            traced.append((payload["encoded_polyline"], use_hills))
            return trace_answer(VERTICES, [(101, 0, 4, 2.0)])

        router(transport)
        body = post(client, {**good_body(), "hills": -60}).json()
        assert body["hills_avoid"]["chosen"] == 1
        assert body["hills_avoid"]["kept_middle"] is False
        assert len(traced) == 3
        assert len(set(traced)) == 3, "each route once, under the costing it was routed with"

    def test_nothing_is_asked_at_the_middle_or_above(self, client, facility_segments, router):
        for hills in (0, 60):
            transport, calls = self.router_with(202, 101)
            router(transport)
            post(client, {**good_body(), "hills": hills})
            assert len(calls) == 1, "one /route, and no second call for the middle"


# --- Correctness review, round 2 (S1, S2) -------------------------------------


def test_a_hung_weekend_router_costs_at_most_its_limit_then_standard_has_the_rest():
    """The weekend router's limit and the standard graph's share after it both
    fit the budget the routers have (R17)."""
    routers_s = routing.PLAN_BUDGET_S - routing.ANSWER_RESERVE_S
    assert routing.WEEKEND_TIMEOUT_S <= routing.ALTERNATES_TIMEOUT_S
    assert routing.WEEKEND_TIMEOUT_S + routing.ALTERNATES_TIMEOUT_S <= routers_s


@db
def test_a_hung_weekend_router_is_asked_once_on_a_ride_with_alternatives(
    client, facility_segments, router
):
    """Round 2, S1: a request for alternatives the weekend router did not
    answer was asked again there without them - 15 s and 15 s more."""
    standard = standard_router()
    weekend_calls = []

    def transport(url, payload, timeout):
        if url.startswith(settings.VALHALLA_UPSTREAMS["weekend"]):
            weekend_calls.append(("alternates" in payload, timeout))
            raise routing.RouterUnavailable("timed out")
        return standard(url, payload, timeout)

    router(transport)
    body = post(client, {**good_body(), "when": "weekend", "hills": -50}).json()
    assert body["variant"] == "standard"
    assert weekend_calls == [(True, routing.WEEKEND_TIMEOUT_S)]


def classified_as(monkeypatch, *readings: dict) -> None:
    """Each trip traced in turn (one leg each) is one piece per entry of its reading, metres
    by stress key; "3.5" is a half step above LTS 3."""
    pending = iter(readings)
    keys: dict[int, str] = {}

    def pieces(trace, shape=None):
        out = []
        for key, metres in next(pending).items():
            keys[len(keys)] = key
            out.append(routing.Piece(len(keys) - 1, 0.0, 0.0, metres))
        return out

    def classify(pieces, when, roadway_only=False):
        return [
            routing.PieceClass(keys[p.way_id][0], "none", half=keys[p.way_id].endswith(".5"))
            for p in pieces
        ]

    monkeypatch.setattr(routing, "pieces_of_trace", pieces)
    monkeypatch.setattr(routing, "classify", classify)


def test_exposure_weights_lts_4_twice_and_tier_5_three_times(monkeypatch):
    """R2, R3: the exposure the guards compare is LTS 3 + 2 x LTS 4 + 3 x tier 5
    (and the LTS 4 and Avoid metres, for the hold)."""
    monkeypatch.setattr(routing, "trace_leg", lambda *args: {"edges": []})
    classified_as(monkeypatch, {"1": 1000.0, "2": 1000.0, "3": 100.0, "4": 10.0, "5": 1.0})
    trip = _trip(VERTICES, 2.0, FLAT)
    deadline = routing.Deadline(routing.clock() + 30, 10)
    assert routing._exposure("standard", {}, trip, "weekday_rush", deadline) == (123.0, 11.0)


def test_exposure_counts_a_half_step_at_its_midpoint_as_the_calm_search_does(monkeypatch):
    # Review RL-7: a 3.5 road read as a plain 3 in the hills guards.
    monkeypatch.setattr(routing, "trace_leg", lambda *args: {"edges": []})
    classified_as(monkeypatch, {"3": 100.0, "3.5": 100.0})
    trip = _trip(VERTICES, 2.0, FLAT)
    deadline = routing.Deadline(routing.clock() + 30, 10)
    # 100 x 1, and 100 at the midpoint of LTS 3 and 4 (1.5); half of the 3.5 is LTS 4.
    assert routing._exposure("standard", {}, trip, "weekday_rush", deadline) == (250.0, 50.0)


def test_an_untraceable_leg_has_no_exposure_at_all(monkeypatch):
    """R7: a leg that cannot be traced makes the whole trip's exposure None -
    not the exposure of the legs that could be, which would make it look calm."""
    calls = []

    def trace(variant, costing, shape, deadline, length_m=None):
        calls.append(shape)
        return None if len(calls) == 1 else {"edges": []}

    monkeypatch.setattr(routing, "trace_leg", trace)
    trip = route_answer([(VERTICES, 1.0, FLAT), (VERTICES, 1.0, FLAT)])["trip"]
    deadline = routing.Deadline(routing.clock() + 30, 10)
    assert routing._exposure("standard", {}, trip, "weekday_rush", deadline) is None


class TestTheCalmerOrOwnFallbacks:
    """R5, R6: a trace that cannot be made, or runs out of time, keeps the
    router's own route - and never raises."""

    trips = [_trip(VERTICES, 2.0, LONG_STEEP), _trip(VERTICES, 2.4, KICK_THEN_FLAT)]
    deadline = routing.Deadline(1e12, 10)

    def test_an_untraceable_own_route_keeps_it(self, monkeypatch):
        exposures = iter([None, (5.0, 0.0)])
        monkeypatch.setattr(routing, "_exposure", lambda *args: next(exposures))
        assert routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline) == 0

    def test_an_untraceable_alternative_is_not_taken(self, monkeypatch):
        exposures = iter([(5.0, 0.0), None])
        monkeypatch.setattr(routing, "_exposure", lambda *args: next(exposures))
        assert routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline) == 0

    @pytest.mark.parametrize(
        "failure", [routing.RouterUnavailable("down"), routing.DeadlineExceeded("no time")]
    )
    def test_a_trace_that_fails_keeps_the_router_route(self, monkeypatch, failure):
        def fail(*args):
            raise failure

        monkeypatch.setattr(routing, "_exposure", fail)
        assert routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline) == 0

    def test_a_calmer_alternative_is_taken(self, monkeypatch):
        exposures = iter([(5.0, 0.0), (4.0, 0.0)])
        monkeypatch.setattr(routing, "_exposure", lambda *args: next(exposures))
        assert routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline) == 1


AVERSE = presets.EXPOSURE_STRESS_AVERSE


class TestTheHillsChoiceUsesThePlansExposure:
    """GATE-corr SF1: the hills slider's choice of an alternate, and the middle
    check, weigh the plan's own Exposure and never take more LTS 4 and Avoid than the
    router's own route on a ride that holds it (OWNER-DECISIONS 250)."""

    trips = [_trip(VERTICES, 2.0, LONG_STEEP), _trip(VERTICES, 2.4, KICK_THEN_FLAT)]
    deadline = routing.Deadline(1e12, 10)

    def stress(self, monkeypatch, own, alternative):
        """Each trip's metres by tier: `own` for the first traced, then `alternative`."""
        monkeypatch.setattr(routing, "_trace", lambda *args: {"edges": []})
        classified_as(monkeypatch, own, alternative)

    def test_the_exposure_is_the_plans_weights_and_the_lts4_metres(self, monkeypatch):
        self.stress(monkeypatch, {"3": 100.0, "4": 10.0, "5": 1.0}, {})
        trip = _trip(VERTICES, 2.0, FLAT)
        got = routing._exposure("standard", {}, trip, "w", self.deadline, None, AVERSE)
        assert got == (100.0 + 80.0 + 16.0, 11.0)

    def test_an_alternate_with_more_lts4_is_not_taken_though_its_standard_exposure_is_less(
        self, monkeypatch
    ):
        # At 1/2/3 the alternate (300 m of LTS 3, 0 of LTS 4) is calmer than the
        # own route (0 of LTS 3, 200 of LTS 4)? 300 < 400: yes. At 1/8/16 it is
        # 300 against 1,600; calmer still. The hold is the point: give the alternate
        # 150 m of LTS 4 against the own route's 100, with less LTS 3.
        own = {"3": 900.0, "4": 100.0}
        alternative = {"3": 0.0, "4": 150.0}
        self.stress(monkeypatch, own, alternative)
        standard = routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline, {})
        assert standard == 1, "at 1/2/3: 1,100 against 300"
        self.stress(monkeypatch, own, alternative)
        held = routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline, {}, AVERSE)
        assert held == 0, "150 m of LTS 4 against 100 m: the hold refuses, whatever the weights"

    def test_the_lts2_tiebreak_never_vetoes_an_equal_route(self, monkeypatch):
        """Review of #1290: the gates compare strictly, so LTS 2's tiebreak share would refuse
        a hill-avoiding route equal at LTS 3 and up for 1 m more of LTS 2. They leave it out
        (`presets.gate_exposure`); a ride that weighs LTS 2 for itself keeps it."""
        own = {"2": 100.0, "3": 50.0}
        alternative = {"2": 101.0, "3": 50.0}
        self.stress(monkeypatch, own, alternative)
        assert presets.EXPOSURE_STANDARD.lts2 == presets.LTS2_TIEBREAK
        got = routing.calmer_or_own(
            self.trips, 1, "standard", {}, "w", self.deadline, {}, presets.EXPOSURE_STANDARD
        )
        assert got == 1
        self.stress(monkeypatch, own, alternative)
        weighs = presets.EXPOSURE_NOT_IN_CONTROL
        assert (
            routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline, {}, weighs)
            == 0
        )

    def test_the_gate_weights_drop_only_the_tiebreak_share(self):
        assert presets.gate_exposure(presets.EXPOSURE_STANDARD).lts2 == 0.0
        assert presets.gate_exposure(presets.EXPOSURE_STRESS_AVERSE).lts2 == 0.0
        assert (
            presets.gate_exposure(presets.EXPOSURE_NOT_IN_CONTROL)
            == presets.EXPOSURE_NOT_IN_CONTROL
        )

    def test_without_the_hold_the_plans_weights_still_decide(self, monkeypatch):
        weighted = presets.Exposure(lts3=1.0, lts4=8.0, avoid=16.0, hold_lts4=False)
        # LTS 3 900 against LTS 4 150 at 8: 900 against 1,200.
        self.stress(monkeypatch, {"3": 900.0}, {"4": 150.0})
        assert (
            routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline, {}, weighted)
            == 0
        )
        self.stress(monkeypatch, {"3": 900.0}, {"4": 150.0})
        assert routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline, {}) == 1, (
            "at 1/2/3 it is 900 against 300"
        )

    def test_an_alternate_with_no_more_lts4_is_taken_on_a_ride_that_holds_it(self, monkeypatch):
        self.stress(monkeypatch, {"3": 900.0, "4": 100.0}, {"3": 200.0, "4": 100.0})
        assert (
            routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline, {}, AVERSE)
            == 1
        )

    def test_the_hold_has_a_metre_of_slack(self, monkeypatch):
        # The own route's 900 m of LTS 3 keep it the busier by the weights either way.
        own = {"3": 900.0, "4": 100.0}
        self.stress(monkeypatch, own, {"4": 101.0})
        assert (
            routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline, {}, AVERSE)
            == 1
        )
        self.stress(monkeypatch, own, {"4": 101.5})
        assert (
            routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline, {}, AVERSE)
            == 0
        )

    def test_the_own_routes_exposure_is_weighed_as_the_alternates_is(self, monkeypatch):
        """Both routes are weighed by the plan's weights, not only the alternate: 100 m of
        LTS 4 is 800 at 1/8/16 (and 200 at 1/2/3), against 700 m of LTS 3."""
        self.stress(monkeypatch, {"4": 100.0}, {"3": 700.0})
        assert (
            routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline, {}, AVERSE)
            == 1
        )
        self.stress(monkeypatch, {"4": 100.0}, {"3": 700.0})
        assert routing.calmer_or_own(self.trips, 1, "standard", {}, "w", self.deadline, {}) == 0

    def test_the_middle_routes_exposure_is_weighed_by_the_plans_weights(self, monkeypatch):
        weighted = presets.Exposure(lts3=1.0, lts4=8.0, avoid=16.0, hold_lts4=False)
        middle = _trip(list(reversed(VERTICES)), 2.2, LONG_STEEP)
        trip = _trip(VERTICES, 2.0, KICK_THEN_FLAT)
        monkeypatch.setattr(routing, "_call", lambda *a: {"trip": middle})
        deadline = routing.Deadline(routing.clock() + 37, routing.ROUTER_TIMEOUT_S)
        # The hill-avoiding route has 300 m of LTS 3 (300); the middle's 60 m of LTS 4 is 480
        # at 1/8/16 and 120 at 1/2/3: the plan's weights keep the hill-avoiding route.
        self.stress(monkeypatch, {"3": 300.0}, {"4": 60.0})
        kept = routing.no_busier_than_middle(
            trip, {"alternates": 3}, "standard", {}, {}, "w", deadline, None, weighted
        )
        assert kept == (trip, False)
        self.stress(monkeypatch, {"3": 300.0}, {"4": 60.0})
        kept = routing.no_busier_than_middle(
            trip, {"alternates": 3}, "standard", {}, {}, "w", deadline, None
        )
        assert kept == (middle, True), "at 1/2/3 the middle is calmer"

    def test_the_middle_route_with_more_lts4_is_not_swapped_in(self, monkeypatch):
        middle = _trip(list(reversed(VERTICES)), 2.2, LONG_STEEP)
        trip = _trip(VERTICES, 2.0, KICK_THEN_FLAT)
        monkeypatch.setattr(routing, "_call", lambda *a: {"trip": middle})
        deadline = routing.Deadline(routing.clock() + 37, routing.ROUTER_TIMEOUT_S)
        # The hill-avoiding route: 600 m of LTS 3 and 50 of LTS 4. The middle's: 0 of
        # LTS 3 and 120 of LTS 4: calmer by 1/8/16, with more LTS 4.
        self.stress(monkeypatch, {"3": 600.0, "4": 50.0}, {"4": 120.0})
        kept = routing.no_busier_than_middle(
            trip, {"alternates": 3}, "standard", {}, {}, "w", deadline, None, AVERSE
        )
        assert kept == (trip, False)
        self.stress(monkeypatch, {"3": 600.0, "4": 50.0}, {"4": 40.0})
        kept = routing.no_busier_than_middle(
            trip, {"alternates": 3}, "standard", {}, {}, "w", deadline, None, AVERSE
        )
        assert kept == (middle, True)

    def test_the_plan_passes_its_exposure_to_both(self, monkeypatch):
        seen = []
        monkeypatch.setattr(routing, "calmer_or_own", lambda *a, **k: seen.append(("own", a)) or 0)
        weighed = presets.EXPOSURE_NOT_IN_CONTROL
        assert presets.exposure_for("trailmaxxing") is weighed
        assert presets.exposure_for("cargo", presets.CARRYING_PEOPLE) is weighed
        assert presets.exposure_for("default") is presets.EXPOSURE_STANDARD


class TestNoBusierThanMiddleFallbacks:
    """Correctness review, round 3 (S2: X2, X3, X4, X8): every way the check
    can fail keeps the hill-avoiding route and never raises."""

    trip = _trip(VERTICES, 2.0, KICK_THEN_FLAT)
    middle = _trip(list(reversed(VERTICES)), 2.2, LONG_STEEP)

    def check(self, monkeypatch, answer, exposures=None, variant="standard", deadline=None):
        seen = {"exposures": 0, "limits": [], "trace_deadlines": []}

        def call(variant_, endpoint, payload, deadline_):
            seen["limits"].append(deadline_.per_call_s)
            if isinstance(answer, Exception):
                raise answer
            return answer

        values = iter(exposures or [])

        def exposure(*args):
            seen["exposures"] += 1
            seen["trace_deadlines"].append(args[4].at)
            return next(values)

        monkeypatch.setattr(routing, "_call", call)
        monkeypatch.setattr(routing, "_exposure", exposure)
        deadline = deadline or routing.Deadline(routing.clock() + 37, routing.ROUTER_TIMEOUT_S)
        result = routing.no_busier_than_middle(
            self.trip, {"alternates": 3}, variant, {}, {}, "weekday_rush", deadline
        )
        return result, seen

    @pytest.mark.parametrize(
        "exposures", [[None, (5.0, 0.0)], [(5.0, 0.0), None]], ids=["own", "middle"]
    )
    def test_an_untraceable_route_keeps_the_answer(self, monkeypatch, exposures):
        (trip, kept), _seen = self.check(monkeypatch, {"trip": self.middle}, exposures)
        assert (trip, kept) == (self.trip, False)

    def test_a_refused_middle_call_keeps_the_answer(self, monkeypatch):
        refused = routing.RouterRefused(400, 442, "No path could be found")
        (trip, kept), seen = self.check(monkeypatch, refused)
        assert (trip, kept) == (self.trip, False)
        assert seen["exposures"] == 0

    def test_a_middle_with_no_legs_keeps_the_answer(self, monkeypatch):
        (trip, kept), seen = self.check(monkeypatch, {"trip": {"legs": []}})
        assert (trip, kept) == (self.trip, False)
        assert seen["exposures"] == 0, "a legless middle is not measured, so never taken"

    def test_a_busier_answer_gives_way(self, monkeypatch):
        (trip, kept), _seen = self.check(
            monkeypatch, {"trip": self.middle}, [(9.0, 0.0), (5.0, 0.0)]
        )
        assert (trip, kept) == (self.middle, True)

    def test_the_middle_call_is_held_to_the_alternates_limit(self, monkeypatch):
        _result, seen = self.check(monkeypatch, {"trip": self.middle}, [(5.0, 0.0), (5.0, 0.0)])
        assert seen["limits"] == [routing.ALTERNATES_TIMEOUT_S]

    def test_on_the_weekend_graph_to_the_weekend_limit(self, monkeypatch):
        _result, seen = self.check(
            monkeypatch, {"trip": self.middle}, [(5.0, 0.0), (5.0, 0.0)], "weekend"
        )
        assert seen["limits"] == [routing.WEEKEND_TIMEOUT_S]

    def test_it_leaves_the_traces_reserve(self, monkeypatch):
        left = routing.MIDDLE_TRACE_RESERVE_S + 6.0
        deadline = routing.Deadline(routing.clock() + left, routing.ROUTER_TIMEOUT_S)
        _result, seen = self.check(
            monkeypatch, {"trip": self.middle}, [(5.0, 0.0), (5.0, 0.0)], deadline=deadline
        )
        assert seen["limits"] == [pytest.approx(6.0, abs=0.5)]
        # Both routes' traces are inside the same step, not the whole budget.
        assert seen["trace_deadlines"] == [deadline.at - routing.MIDDLE_TRACE_RESERVE_S] * 2

    def test_with_less_than_its_minimum_left_it_is_not_asked(self, monkeypatch):
        left = routing.MIDDLE_TRACE_RESERVE_S + routing.MIDDLE_MIN_S - 1.0
        deadline = routing.Deadline(routing.clock() + left, routing.ROUTER_TIMEOUT_S)
        (trip, kept), seen = self.check(monkeypatch, {"trip": self.middle}, deadline=deadline)
        assert (trip, kept) == (self.trip, False)
        assert seen["limits"] == []


@db
class TestRoadBike:
    """Stephen, 2026-11-02: the Avoid gravel box became the Road Bike ride type, on its own
    graph (`Variant.PAVED`), and an old request with the box ticked plans as Road Bike on a
    rider's own bike."""

    def test_road_bike_plans_on_the_road_bike_graph_as_a_road_bicycle(
        self, client, facility_segments, router
    ):
        fake = router(standard_router())
        body = post(client, good_body("road-bike")).json()
        assert body["preset"] == "road-bike"
        assert body["variant"] == "paved"
        assert body["dials"]["avoid_gravel"] is True
        assert fake.calls[0][0].startswith(settings.VALHALLA_UPSTREAMS["paved"])
        options = fake.calls[0][1]["costing_options"]["bicycle"]
        assert options["bicycle_type"] == "Road"
        assert options["avoid_bad_surfaces"] == presets.ROAD_BIKE_SURFACES

    def test_unmapped_surface_words_that_fail_never_cost_the_answer(
        self, client, facility_segments, router, monkeypatch
    ):
        """Road Bike's "surface not mapped" words (r5 panel, Road Bike 6) are added after
        the description; where that fails, the plan is answered all the same, as it is where
        the description itself fails (`describe_route`)."""
        from core import fit_round

        def broken(*_args, **_kwargs):
            raise KeyError("from_m")

        monkeypatch.setattr(fit_round, "say_unmapped", broken)
        router(standard_router())
        response = post(client, good_body("road-bike"))
        assert response.status_code == 200
        assert response.json()["preset"] == "road-bike"

    @pytest.mark.parametrize(("name", "weight"), [("road-bike", 3.0), ("default", 1.0)])
    def test_the_search_weighs_road_bikes_waits_three_times(
        self, name, weight, client, facility_segments, router, monkeypatch
    ):
        """The owner, 2026-11-02: "For the road cycling version, make non-cycling time, such
        as waiting at lights carry an additional penalty (3x)"."""
        seen = []

        class Seen(refine.Context):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                seen.append(self)

        monkeypatch.setattr(refine, "Context", Seen)
        router(standard_router())
        assert post(client, good_body(name)).status_code == 200
        assert seen and {ctx.wait_weight for ctx in seen} == {weight}
        # At its own stress (40, below the calm search's rate) Road Bike still ranks the
        # router's alternatives, where a route with fewer lights comes from.
        # Everyday reads them only for a much faster way (Stephen, 2026-12-27).
        assert {ctx.rank_alternates for ctx in seen} == {True}
        assert {ctx.faster_way for ctx in seen} == {name == "default"}

    @pytest.mark.parametrize(
        ("dials", "asks"),
        [
            ({"hills": -29}, True),
            ({"hills": 0}, True),
            ({"hills": -60}, False),
            ({"paved": True}, False),
            ({"fewer_turns": True}, False),
            ({"turn_cost_s": 5}, True),
            ({"turn_cost_s": 45}, False),
            ({"sharp_turn_weight": 1}, True),
            ({"sharp_turn_weight": 5}, False),
            ({"bend_weight": 0}, True),
            ({"bend_weight": 2}, False),
        ],
    )
    def test_everyday_looks_for_a_much_faster_way_unless_the_rider_asked_otherwise(
        self, client, facility_segments, router, monkeypatch, dials, asks
    ):
        seen = []

        class Seen(refine.Context):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                seen.append(self)

        monkeypatch.setattr(refine, "Context", Seen)
        router(standard_router())
        assert post(client, good_body("default") | dials).status_code == 200
        assert {ctx.faster_way for ctx in seen} == {asks}

    @pytest.mark.parametrize("seconds", [0, 45])
    def test_the_riders_turns_reach_the_router_the_ranking_and_the_answer(
        self, client, facility_segments, router, monkeypatch, seconds
    ):
        seen = []

        class Seen(refine.Context):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                seen.append(self)

        monkeypatch.setattr(refine, "Context", Seen)
        valhalla = router(standard_router())
        body = good_body("default") | {"turn_cost_s": seconds, "fewer_turns": True}
        answer = post(client, body)
        assert answer.status_code == 200
        assert answer.json()["dials"]["turn_cost_s"] == seconds
        assert {(ctx.turn_cost_s, ctx.turn_scale) for ctx in seen} == {(seconds, seconds / 15)}
        asked = [sent for url, sent in valhalla.calls if url.endswith("/route")]
        assert asked and {
            sent["costing_options"]["bicycle"]["maneuver_penalty"] for sent in asked
        } == {seconds}

    @pytest.mark.parametrize("weight", [0, 2.5])
    def test_the_riders_bends_reach_the_ranking_and_the_answer(
        self, client, facility_segments, router, monkeypatch, weight
    ):
        seen = []

        class Seen(refine.Context):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                seen.append(self)

        monkeypatch.setattr(refine, "Context", Seen)
        router(standard_router())
        answer = post(client, good_body("default") | {"bend_weight": weight})
        assert answer.status_code == 200
        assert answer.json()["dials"]["bend_weight"] == weight
        # The round runs, and the answer says so, only where the rider weighs them.
        assert (answer.json()["bends"] is not None) == (weight > 0)
        assert {ctx.bend_weight for ctx in seen} == {weight}

    def test_bends_out_of_range_are_refused(self, client):
        for weight in (-1, 6):
            body = good_body("default") | {"bend_weight": weight}
            assert post(client, body).status_code == 400

    def test_no_ride_type_weighs_bends_unasked_and_then_none_are_read(
        self, client, facility_segments, router, monkeypatch
    ):
        def read(*_a, **_k):
            raise AssertionError("bends were read")

        monkeypatch.setattr(refine, "weigh_bends", read)
        router(standard_router())
        for name in ("default", "road-bike", "trailmaxxing"):
            assert post(client, good_body(name)).status_code == 200

    def test_turns_out_of_range_are_refused(self, client):
        for seconds in (-5, 61):
            body = good_body("default") | {"turn_cost_s": seconds}
            assert post(client, body).status_code == 400

    @pytest.mark.parametrize(
        ("name", "long"), [("cargo", True), ("tandem", True), ("default", False)]
    )
    def test_the_search_is_told_a_long_bike_and_the_sliders_red_price(
        self, name, long, client, facility_segments, router, monkeypatch
    ):
        """Stephen, 2026-12-11: long bikes take no median-refuge credit where no signal holds
        the road ("probably don't give it"), and a red junction is priced by the slider
        ("around the 20-30 min mark when you want to go calm")."""
        seen = []

        class Seen(refine.Context):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                seen.append(self)

        monkeypatch.setattr(refine, "Context", Seen)
        router(standard_router())
        response = post(client, good_body(name))
        assert response.status_code == 200
        stress = response.json()["dials"]["stress"]
        assert seen and {ctx.long_bike for ctx in seen} == {long}
        assert {ctx.red_detour_s for ctx in seen} == {refine.red_detour_s_for(stress)}

    def test_the_held_busy_note_is_trailmaxxings_alone(self, client, facility_segments, router):
        """`core.held_busy`: on the fixture's calm route there is nothing to flag (null), and
        no other ride type is given the note."""
        router(standard_router())
        for name in ("trailmaxxing", "default", "novice"):
            response = post(client, good_body(name))
            assert response.status_code == 200
            assert response.json()["held_busy"] is None, name

    @pytest.mark.parametrize(
        ("name", "asked", "weight"),
        [
            ("default", 4.0, 4.0),
            ("road-bike", 2.0, 3.0),
            ("gravel", None, 2.0),
            ("group-ride", None, 2.0),
            ("cargo", None, 2.0),
            ("default", 10.0, 5.0),
        ],
    )
    def test_a_request_can_raise_the_wait_weight(
        self, name, asked, weight, client, facility_segments, router, monkeypatch
    ):
        """The owner, 2026-11-20: "let the MCP server increase those penalties more". The
        request's `wait_weight` raises the ride type's own, never lowers it, and counts at most
        `presets.MAX_WAIT_WEIGHT`; the answer's dials say the weight used."""
        seen = []

        class Seen(refine.Context):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                seen.append(self)

        monkeypatch.setattr(refine, "Context", Seen)
        router(standard_router())
        body = good_body(name)
        if asked is not None:
            body["wait_weight"] = asked
        answer = post(client, body)
        assert answer.status_code == 200
        assert seen and {ctx.wait_weight for ctx in seen} == {weight}
        assert answer.json()["dials"]["wait_weight"] == weight
        # Above 1 the router's own alternatives are ranked at any stress.
        assert {ctx.rank_alternates for ctx in seen} == {True}

    @pytest.mark.parametrize("asked", [0.5, 11.0, "lots"])
    def test_a_wait_weight_out_of_range_is_refused(self, asked, client, facility_segments, router):
        router(standard_router())
        body = {**good_body("default"), "wait_weight": asked}
        assert post(client, body).status_code == 400

    @pytest.mark.parametrize(
        ("name", "asked", "weight"),
        [
            ("default", None, 1.0),
            ("road-bike", None, 3.0),
            ("cargo", None, 2.0),
            ("road-bike", 0.0, 0.0),
            ("default", 4.0, 4.0),
        ],
    )
    def test_the_riders_sharp_turn_weight(
        self, name, asked, weight, client, facility_segments, router, monkeypatch
    ):
        """The owner, 2026-11-20: "I find sharp turns pretty fun, but I hate standing at
        lights". `sharp_turn_weight` sets the ride's own (any way, 0 to 5), apart from the
        wait weight; the answer's dials say the weight used."""
        seen = []

        class Seen(refine.Context):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                seen.append(self)

        monkeypatch.setattr(refine, "Context", Seen)
        router(standard_router())
        body = good_body(name)
        if asked is not None:
            body["sharp_turn_weight"] = asked
        answer = post(client, body)
        assert answer.status_code == 200
        assert seen and {ctx.sharp_weight for ctx in seen} == {weight}
        assert {ctx.wait_weight for ctx in seen} == {presets.wait_weight_for(name)}
        assert answer.json()["dials"]["sharp_turn_weight"] == weight

    @pytest.mark.parametrize("asked", [-1.0, 5.5, "lots"])
    def test_a_sharp_turn_weight_out_of_range_is_refused(
        self, asked, client, facility_segments, router
    ):
        router(standard_router())
        body = {**good_body("default"), "sharp_turn_weight": asked}
        assert post(client, body).status_code == 400

    def test_a_router_that_does_not_answer_falls_back_to_the_standard_map_and_says_which(
        self, client, facility_segments, router
    ):
        """The page tells the rider the paved-only map is not available from the answer's
        `variant` (frontend/src/lib/roadBike.ts; the v0.18.0 release review)."""
        standard = standard_router()

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["paved"]):
                raise routing.RouterUnavailable("connection refused")
            return standard(url, payload, timeout)

        router(transport)
        body = post(client, good_body("road-bike")).json()
        assert body["preset"] == "road-bike" and body["variant"] == "standard"
        assert routing._paved_down()

    def test_a_road_bike_router_outage_is_remembered_against_its_own_graph(
        self, client, facility_segments, router
    ):
        """Review of v0.18.0 (S7): a road-bike router that does not answer is remembered as
        down (so the next Road Bike plan does not wait on it again), and against the paved
        graph alone: the weekend graph is not marked down, so weekend rides keep theirs."""
        standard = standard_router()
        paved_calls = []

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["paved"]):
                paved_calls.append(url)
                raise routing.RouterUnavailable("connection refused")
            return standard(url, payload, timeout)

        router(transport)
        first = post(client, good_body("road-bike")).json()
        assert first["variant"] == "standard"
        assert len(paved_calls) == 1
        second = post(client, good_body("road-bike")).json()
        assert second["preset"] == "road-bike" and second["variant"] == "standard"
        assert len(paved_calls) == 1, "remembered as down for a minute"
        assert routing._weekend_failed_at is None
        assert not routing._weekend_down()
        assert routing._offroad_failed_at is None and routing._mtb_failed_at is None

    def test_a_road_bike_map_not_yet_promoted_plans_on_standard(
        self, client, facility_segments, router, monkeypatch
    ):
        monkeypatch.setattr(routing, "_paved_is_promoted", lambda: False)
        fake = router(standard_router())
        body = post(client, good_body("road-bike")).json()
        assert body["variant"] == "standard"
        base = settings.VALHALLA_UPSTREAMS["paved"]
        assert all(not url.startswith(base) for url, _ in fake.calls)

    # Road Bike's weekend graph (the owner, 2026-11-08: "Road bikes absolutely use those
    # parkways on the weekends. It's probably their most common destination."; "New weekend
    # graph"): a weekend ride plans on it, and falls back to the paved graph, not the standard.

    def test_a_weekend_road_bike_ride_plans_on_its_weekend_graph(
        self, client, facility_segments, router
    ):
        fake = router(standard_router())
        body = post(client, {**good_body("road-bike"), "when": "weekend"}).json()
        assert body["variant"] == "paved-weekend"
        base = settings.VALHALLA_UPSTREAMS["paved-weekend"]
        assert fake.calls and all(url.startswith(base + "/") for url, _ in fake.calls)
        weekday = post(client, {**good_body("road-bike"), "when": "weekday_offpeak"}).json()
        assert weekday["variant"] == "paved"

    def test_a_weekend_router_that_does_not_answer_falls_back_to_the_paved_graph(
        self, client, facility_segments, router
    ):
        standard = standard_router()
        weekend_calls = []
        others = []

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["paved-weekend"]):
                weekend_calls.append(url)
                raise routing.RouterUnavailable("connection refused")
            others.append(url)
            return standard(url, payload, timeout)

        router(transport)
        body = post(client, {**good_body("road-bike"), "when": "weekend"}).json()
        assert body["preset"] == "road-bike" and body["variant"] == "paved"
        assert body["dials"]["when"] == "weekend", "what the page's notice reads"
        assert len(weekend_calls) == 1
        assert routing._paved_weekend_down() and not routing._paved_down()
        paved = settings.VALHALLA_UPSTREAMS["paved"]
        assert others and all(url.startswith(paved + "/") for url in others)
        again = post(client, {**good_body("road-bike"), "when": "weekend"}).json()
        assert again["variant"] == "paved"
        # The answer names the ride's own graph where the plan was not made on it (residual
        # review A, finding 5), on the failing call and once the graph is known down.
        assert body["graph_fallback_from"] == again["graph_fallback_from"] == "paved-weekend"
        assert len(weekend_calls) == 1, "remembered as down for a minute"

    def test_a_weekend_map_not_yet_promoted_plans_on_the_paved_graph(
        self, client, facility_segments, router, monkeypatch
    ):
        monkeypatch.setattr(routing, "_paved_weekend_is_promoted", lambda: False)
        fake = router(standard_router())
        body = post(client, {**good_body("road-bike"), "when": "weekend"}).json()
        assert body["variant"] == "paved"
        base = settings.VALHALLA_UPSTREAMS["paved-weekend"]
        assert all(not url.startswith(base) for url, _ in fake.calls)

    def test_with_both_road_bike_maps_not_served_it_plans_on_standard(
        self, client, facility_segments, router, monkeypatch
    ):
        monkeypatch.setattr(routing, "_paved_weekend_is_promoted", lambda: False)
        monkeypatch.setattr(routing, "_paved_is_promoted", lambda: False)
        router(standard_router())
        body = post(client, {**good_body("road-bike"), "when": "weekend"}).json()
        assert body["variant"] == "standard"

    def test_a_weekend_router_with_no_tiles_falls_back_to_the_paved_graph(
        self, client, facility_segments, router
    ):
        """As the weekend graph's 171 (OPS review, 2026-09-28): asked of the paved graph, and
        remembered as down only once that answers."""
        standard = standard_router()

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["paved-weekend"]):
                raise routing.RouterRefused(400, 171, "No suitable edges near location")
            return standard(url, payload, timeout)

        router(transport)
        body = post(client, {**good_body("road-bike"), "when": "weekend"}).json()
        assert body["variant"] == "paved"
        assert routing._paved_weekend_down() and not routing._paved_down()

    def test_both_road_bike_routers_down_falls_back_to_standard(
        self, client, facility_segments, router
    ):
        standard = standard_router()

        def transport(url, payload, timeout):
            if url.startswith(
                (
                    settings.VALHALLA_UPSTREAMS["paved-weekend"],
                    settings.VALHALLA_UPSTREAMS["paved"],
                )
            ):
                raise routing.RouterUnavailable("connection refused")
            return standard(url, payload, timeout)

        router(transport)
        body = post(client, {**good_body("road-bike"), "when": "weekend"}).json()
        assert body["variant"] == "standard"
        assert routing._paved_weekend_down() and routing._paved_down()
        assert routing._weekend_failed_at is None

    @pytest.mark.parametrize("paved_state", ["down", "unpromoted"])
    def test_a_weekend_router_failing_mid_request_skips_a_paved_graph_not_served(
        self, paved_state, client, facility_segments, router, monkeypatch
    ):
        """Review of "Road Bike's weekend graph": the fallback after the weekend router fails
        passes over a paved graph already known down or not promoted, rather than asking it and
        waiting out its timeout again."""
        if paved_state == "down":
            routing._mark_twin("paved", False)
        else:
            monkeypatch.setattr(routing, "_paved_is_promoted", lambda: False)
        standard = standard_router()
        paved_calls = []

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["paved-weekend"]):
                raise routing.RouterUnavailable("timed out")
            if url.startswith(settings.VALHALLA_UPSTREAMS["paved"] + "/"):
                paved_calls.append(url)
                raise routing.RouterUnavailable("timed out")
            return standard(url, payload, timeout)

        router(transport)
        body = post(client, {**good_body("road-bike"), "when": "weekend"}).json()
        assert body["variant"] == "standard"
        assert paved_calls == []
        assert body["graph_fallback_from"] == "paved-weekend"
        assert routing._paved_weekend_down()

    def test_off_by_default_and_echoed(self, client, facility_segments, router):
        fake = router(standard_router())
        body = post(client, good_body("cargo")).json()
        assert body["dials"]["avoid_gravel"] is False
        sent = fake.calls[0][1]["costing_options"]["bicycle"]["avoid_bad_surfaces"]
        assert sent == presets.costing("cargo")["bicycle"]["avoid_bad_surfaces"]

    @pytest.mark.parametrize("name", sorted(presets.AVOID_GRAVEL_BECOMES))
    def test_the_old_box_on_a_riders_own_bike_plans_as_road_bike(
        self, name, client, facility_segments, router
    ):
        fake = router(standard_router())
        body = post(client, {**good_body(name), "avoid_gravel": True}).json()
        assert body["preset"] == "road-bike"
        assert body["variant"] == "paved"
        assert fake.calls[0][0].startswith(settings.VALHALLA_UPSTREAMS["paved"])

    @pytest.mark.parametrize("name", ["novice", "trailmaxxing"])
    def test_the_old_box_on_a_calm_ride_type_keeps_the_ride_type(
        self, name, client, facility_segments, router
    ):
        """An old link or saved plan on Novice and Nervous or Trailmaxxing keeps its calm start
        and Novice's protections and pace, not Road Bike's "Balanced" start at 15.5 mph."""
        fake = router(standard_router())
        body = post(client, {**good_body(name), "avoid_gravel": True}).json()
        assert body["preset"] == name
        assert body["dials"]["stress"] == presets.PRESETS[name].stress
        assert body["variant"] != "paved"
        sent = fake.calls[0][1]["costing_options"]["bicycle"]
        own = presets.costing(name)["bicycle"]
        assert sent["bicycle_type"] == own["bicycle_type"]
        assert sent.get("cycling_speed") == own.get("cycling_speed")

    @pytest.mark.parametrize("name", ["cargo", "mass-ride", "group-ride", "ebike"])
    def test_elsewhere_the_old_box_is_dropped(self, name, client, facility_segments, router):
        fake = router(standard_router())
        body = post(client, {**good_body(name), "avoid_gravel": True}).json()
        assert body["preset"] == name
        assert body["dials"]["avoid_gravel"] is False
        assert body["variant"] != "paved"
        sent = fake.calls[0][1]["costing_options"]["bicycle"]
        assert sent["bicycle_type"] == presets.costing(name)["bicycle"]["bicycle_type"]

    def test_only_a_boolean(self, client, facility_segments, router):
        fake = router(standard_router())
        assert post(client, {**good_body(), "avoid_gravel": "yes"}).status_code == 400
        assert fake.calls == []


@db
class TestTrailsOff:
    """OWNER-DECISIONS 463 (and the 2026-09-26 "Every type, roadways ok"): the
    "Keep to roads, not trails" switch (463b) plans on the no-trail graph, on
    every ride type, e-bike rides included with no lock (463a)."""

    def test_off_by_default_and_echoed(self, client, facility_segments, router):
        fake = router(standard_router())
        body = post(client, good_body("default")).json()
        assert body["dials"]["trails_off"] is False
        assert body["variant"] != "no-trail"
        assert fake.calls[0][0].startswith(settings.VALHALLA_UPSTREAMS[body["variant"]])

    @pytest.mark.parametrize(
        "name",
        [
            "default",
            "trailmaxxing",
            "group-ride",
            "fast",
            "cargo",
            "ebike",
            "gravel",
            "mountain-goat",
        ],
    )
    def test_on_it_routes_on_the_no_trail_graph(self, name, client, facility_segments, router):
        fake = router(standard_router())
        body = post(client, {**good_body(name), "trails_off": True}).json()
        assert body["variant"] == "no-trail"
        assert body["dials"]["trails_off"] is True
        assert fake.calls[0][0].startswith(settings.VALHALLA_UPSTREAMS["no-trail"])

    def test_mass_ride_is_always_trails_off_whatever_is_sent(
        self, client, facility_segments, router
    ):
        router(standard_router())
        for sent in ({}, {"trails_off": False}, {"trails_off": True}):
            body = post(client, {**good_body("mass-ride"), **sent}).json()
            assert body["variant"] == "no-trail"
            assert body["dials"]["trails_off"] is True

    def test_on_a_weekend_it_still_takes_the_no_trail_graph(
        self, client, facility_segments, router
    ):
        router(standard_router())
        body = post(client, {**good_body("default"), "trails_off": True, "when": "weekend"}).json()
        assert body["variant"] == "no-trail"

    def test_electric_assist_with_trails_off_keeps_its_pace_on_the_no_trail_graph(
        self, client, facility_segments, router
    ):
        """463a: "Most ebikes are allowed on multiuse trails" - no lock, and
        the no-trail graph, not the e-bike graph."""
        fake = router(standard_router())
        body = post(client, {**good_body("cargo"), "trails_off": True, "assist": True}).json()
        assert body["variant"] == "no-trail"
        assert body["dials"]["assist"] is True
        assert body["dials"]["trails_off"] is True
        assert fake.calls[0][0].startswith(settings.VALHALLA_UPSTREAMS["no-trail"])

    def test_the_e_bike_ride_type_with_trails_off_is_not_locked(
        self, client, facility_segments, router
    ):
        """463a: the E-bike ride type's own graph is the e-bike graph; with
        the switch on it takes the no-trail graph, and the switch is honoured."""
        router(standard_router())
        off = post(client, good_body("ebike")).json()
        assert off["variant"] == "ebike"
        assert off["dials"]["trails_off"] is False
        on = post(client, {**good_body("ebike"), "trails_off": True}).json()
        assert on["variant"] == "no-trail"
        assert on["dials"]["trails_off"] is True

    def test_only_a_boolean(self, client, facility_segments, router):
        fake = router(standard_router())
        assert post(client, {**good_body(), "trails_off": "yes"}).status_code == 400
        assert fake.calls == []


# --- The route's coloured sections (FOLLOWUP-ROUTE-COLOURS, item 81) ---------


class TestStressSpans:
    """routing.stress_spans: the sections the route line is drawn in."""

    def test_adjacent_equal_stretches_are_one_section(self):
        spans = routing.stress_spans(
            [(100.0, "2", "none"), (150.0, "2", "none"), (50.0, "3", "lane")]
        )
        assert spans == [
            {"from_m": 0, "to_m": 250, "tier": 2, "facility": "none", "unpaved": None},
            {"from_m": 250, "to_m": 300, "tier": 3, "facility": "lane", "unpaved": None},
        ]

    def test_the_same_tier_on_another_facility_is_another_section(self):
        spans = routing.stress_spans([(100.0, "1", "path"), (100.0, "1", "none")])
        assert [(s["tier"], s["facility"]) for s in spans] == [(1, "path"), (1, "none")]

    def test_a_short_section_is_folded_into_the_one_before(self):
        spans = routing.stress_spans(
            [(100.0, "2", "none"), (9.9, "4", "none"), (100.0, "3", "none")]
        )
        assert spans == [
            {"from_m": 0, "to_m": 110, "tier": 2, "facility": "none", "unpaved": None},
            {"from_m": 110, "to_m": 210, "tier": 3, "facility": "none", "unpaved": None},
        ]

    def test_ten_metres_is_a_section(self):
        spans = routing.stress_spans(
            [(100.0, "2", "none"), (routing.MIN_SPAN_M, "4", "none"), (100.0, "3", "none")]
        )
        assert [s["tier"] for s in spans] == [2, 4, 3]

    def test_many_short_pieces_of_one_class_are_one_section(self):
        """A trace cuts its edges at every shape vertex: 50 m of LTS 4 made of
        ten 5 m pieces is a section, not ten short ones folded away."""
        stretches = [(100.0, "2", "none"), *[(5.0, "4", "none")] * 10, (100.0, "2", "none")]
        assert [s["tier"] for s in routing.stress_spans(stretches)] == [2, 4, 2]

    def test_a_short_crossing_between_two_equal_sections_leaves_one(self):
        spans = routing.stress_spans(
            [(200.0, "1", "path"), (6.0, "3", "none"), (300.0, "1", "path")]
        )
        assert spans == [{"from_m": 0, "to_m": 506, "tier": 1, "facility": "path", "unpaved": None}]

    def test_a_short_first_section_takes_the_next_ones_class(self):
        spans = routing.stress_spans([(4.0, "4", "none"), (3.0, "3", "none"), (100.0, "1", "path")])
        assert spans == [{"from_m": 0, "to_m": 107, "tier": 1, "facility": "path", "unpaved": None}]

    def test_unknown_is_null_and_tier_5_is_5(self):
        spans = routing.stress_spans([(100.0, "unknown", "unknown"), (100.0, "5", "none")])
        assert spans == [
            {"from_m": 0, "to_m": 100, "tier": None, "facility": None, "unpaved": None},
            {"from_m": 100, "to_m": 200, "tier": 5, "facility": "none", "unpaved": None},
        ]

    def test_empty_and_zero_length_stretches(self):
        assert routing.stress_spans([]) == []
        assert routing.stress_spans([(0.0, "1", "none"), (50.0, "2", "none")]) == [
            {"from_m": 0, "to_m": 50, "tier": 2, "facility": "none", "unpaved": None}
        ]

    def test_sections_meet_end_to_end_in_whole_metres(self):
        stretches = [(33.3, str(1 + i % 4), "none") for i in range(30)]
        spans = routing.stress_spans(stretches)
        assert spans[0]["from_m"] == 0
        assert spans[-1]["to_m"] == round(sum(m for m, _t, _f in stretches))
        for a, b in zip(spans, spans[1:], strict=False):
            assert a["to_m"] == b["from_m"]
            assert isinstance(a["to_m"], int)

    def test_a_long_ride_stays_compact(self):
        """10,000 pieces alternating every 5 m between two classes fold away."""
        stretches = [(5.0, "1" if i % 2 else "2", "none") for i in range(10_000)]
        assert len(routing.stress_spans(stretches)) == 1

    def test_a_change_of_surface_is_another_section(self):
        """OWNER-DECISIONS 302: the route line draws unpaved sections in the brown ramp."""
        spans = routing.stress_spans(
            [(100.0, "1", "path", False), (150.0, "1", "path", True), (50.0, "1", "path", True)]
        )
        assert spans == [
            {"from_m": 0, "to_m": 100, "tier": 1, "facility": "path", "unpaved": False},
            {
                "from_m": 100,
                "to_m": 300,
                "tier": 1,
                "facility": "path",
                "unpaved": True,
                "rough": None,
            },
        ]

    def test_a_short_unpaved_piece_is_folded_into_the_one_before(self):
        spans = routing.stress_spans(
            [(100.0, "2", "none", False), (5.0, "2", "none", True), (100.0, "2", "none", False)]
        )
        assert spans == [
            {"from_m": 0, "to_m": 205, "tier": 2, "facility": "none", "unpaved": False}
        ]


@db
class TestStressSpansThroughThePlan:
    def test_a_car_free_road_is_a_path_section_at_the_weekend_only(
        self, client, facility_segments, router
    ):
        """Way 202's second segment is closed to cars at weekends
        (facility_segments): a tier-1 path then, a tier-2 street otherwise."""
        router(standard_router())
        weekend = post(client, {**good_body(), "when": "weekend"}).json()["stress_spans"]
        router(standard_router())
        weekday = post(client, {**good_body(), "when": "weekday_rush"}).json()["stress_spans"]
        assert (1, "path") in [(s["tier"], s["facility"]) for s in weekend]
        assert [(s["tier"], s["facility"]) for s in weekday] == [
            (1, "path"),
            (3, "lane"),
            (2, "none"),
            (None, None),
        ]

    def test_a_mass_ride_counts_its_lanes_as_the_roadway(self, client, facility_segments, router):
        """On the no-trail variant a lane is "none", in the sections as in the totals."""
        router(standard_router())
        spans = post(client, {**good_body("mass-ride"), "when": "weekday_rush"}).json()[
            "stress_spans"
        ]
        assert "lane" not in [s["facility"] for s in spans]

    def test_an_untraced_leg_is_one_unknown_section_between_the_traced_ones(
        self, client, facility_segments, router
    ):
        legs = [(VERTICES, 2.2, FLAT), (list(reversed(VERTICES)), 1.0, FLAT)]
        trace = trace_answer(VERTICES, [(101, 0, 4, 2.2)])
        calls = []

        first_shape = route_answer(legs)["trip"]["legs"][0]["shape"]

        def transport(url, payload, timeout):
            if url.endswith("/route"):
                return route_answer(legs)
            calls.append(payload["encoded_polyline"])
            # By the leg asked about, not the order: the router pool traces legs in any order.
            if payload["encoded_polyline"] != first_shape:
                raise routing.RouterRefused(400, 444, "no")
            return trace

        router(transport)
        points = [list(VERTICES[0]), list(VERTICES[-1]), list(VERTICES[0])]
        body = post(client, {"points": points, "preset": "default", "when": "weekday_rush"}).json()
        spans = body["stress_spans"]
        assert spans[0] == {
            "from_m": 0,
            "to_m": 2200,
            "tier": 1,
            "facility": "path",
            "unpaved": None,
            "rough": None,
            "rpm": None,
            "outside_dc": None,
            "half": None,
            "sidewalk": None,
        }
        assert spans[-1] == {
            "from_m": 2200,
            "to_m": 3200,
            "tier": None,
            "facility": None,
            "unpaved": None,
            "rough": None,
            "rpm": None,
            "outside_dc": None,
            "half": None,
            "sidewalk": None,
        }


@db
class TestTheOffroadGraph:
    """Gravel and Mountain Goat ride the off-road graph, where the mountain-bike
    class is open (OWNER-DECISIONS 291(2)); it falls back to the standard graph
    as the weekend one does."""

    @pytest.mark.parametrize("name", ["gravel", "mountain-goat"])
    @pytest.mark.parametrize("when", ["weekday_offpeak", "weekend"])
    def test_these_rides_take_the_offroad_graph_at_any_time(
        self, name, when, client, facility_segments, router, monkeypatch
    ):
        # Far from any weekend closure: the off-road graph alone, at the weekend too (a ride
        # near one is planned on the weekend graph as well: `TestWeekendPlannedTwice`).
        monkeypatch.setattr(routing, "weekend_closure_near", lambda points: False)
        fake = router(standard_router())
        body = post(client, {**good_body(name), "when": when}).json()
        assert body["variant"] == "offroad"
        base = settings.VALHALLA_UPSTREAMS["offroad"]
        assert all(url.startswith(base + "/") for url, _ in fake.calls)

    @pytest.mark.parametrize("name", ["gravel", "mountain-goat"])
    def test_mountain_bike_trails_are_timed_at_mountain_bike_pace(
        self, name, client, facility_segments, router, monkeypatch
    ):
        """Hunt 4 M4-5 (Schaeffer Farms: Gravel timed the same 1.78 mi of singletrack at
        about 7.8 mph, Easy MTB at 6 mph). The owner, 2026-11-09: "That really differs a lot
        by terrain, but use a reasonable default for all." Mountain Bike's pace on
        `mtb_only` metres is Claude's default, not measured."""
        monkeypatch.setattr(routing, "weekend_closure_near", lambda points: False)
        router(standard_router())
        plain = post(client, {**good_body(name), "when": "weekday_offpeak"}).json()
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {facility_segments}.segment SET mtb_only = true, "
                "is_trail_class = true, is_unpaved = true WHERE osm_way_id = 101"
            )
        router(standard_router())
        dirt = post(client, {**good_body(name), "when": "weekday_offpeak"}).json()
        assert plain["variant"] == dirt["variant"] == "offroad"
        assert dirt["distance_m"] == plain["distance_m"]
        assert dirt["duration_s"] > plain["duration_s"]

    def test_other_rides_never_do(self, client, facility_segments, router):
        fake = router(standard_router())
        body = post(client, {**good_body("default"), "when": "weekday_offpeak"}).json()
        assert body["variant"] == "standard"
        assert all("offroad" not in url for url, _ in fake.calls)

    def test_an_offroad_router_that_does_not_answer_falls_back_to_standard(
        self, client, facility_segments, router
    ):
        standard = standard_router()

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["offroad"]):
                raise routing.RouterUnavailable("connection refused")
            return standard(url, payload, timeout)

        router(transport)
        response = post(client, {**good_body("gravel"), "when": "weekday_offpeak"})
        assert response.status_code == 200
        assert response.json()["variant"] == "standard"
        assert routing._offroad_down()

    def test_one_offroad_timeout_falls_back_for_that_plan_alone(
        self, client, facility_segments, router
    ):
        # R5 panel 2026-12-11, Gravel finding 1: one slow off-road call marked the graph down
        # for a minute, and 4 of 15 Gravel plans went to the standard map.
        standard = standard_router()
        slow = {"left": 1}

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["offroad"]) and slow["left"]:
                slow["left"] -= 1
                raise routing.RouterTimedOut("timed out")
            return standard(url, payload, timeout)

        router(transport)
        body = {**good_body("gravel"), "when": "weekday_offpeak"}
        first = post(client, body).json()
        assert first["variant"] == "standard" and first["graph_fallback_from"] == "offroad"
        assert not routing._offroad_down()
        # The next plan asks the off-road router again, and it answers.
        again = post(client, {**body, "points": [[-77.0365, 38.8977], [-77.0101, 38.8899]]})
        assert again.json()["variant"] == "offroad"
        assert again.json()["graph_fallback_from"] is None

    def test_offroad_timeouts_in_a_row_mark_it_down(self, client, facility_segments, router):
        standard = standard_router()

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["offroad"]):
                raise routing.RouterTimedOut("timed out")
            return standard(url, payload, timeout)

        router(transport)
        body = {**good_body("gravel"), "when": "weekday_offpeak"}
        for _ in range(routing.TWIN_TIMEOUTS_TO_MARK - 1):
            assert post(client, body).json()["variant"] == "standard"
            assert not routing._offroad_down()
        assert post(client, {**body, "stress": 55}).json()["variant"] == "standard"
        assert routing._offroad_down()

    def test_a_timeout_is_told_from_a_router_not_reached(self, monkeypatch):
        import urllib.error
        import urllib.request

        def slow(request, timeout):
            raise urllib.error.URLError(TimeoutError("timed out"))

        def refused(request, timeout):
            raise urllib.error.URLError(ConnectionRefusedError(111, "refused"))

        monkeypatch.setattr(urllib.request, "urlopen", slow)
        with pytest.raises(routing.RouterTimedOut):
            routing._transport("http://router/route", {}, 1.0)
        monkeypatch.setattr(urllib.request, "urlopen", refused)
        with pytest.raises(routing.RouterUnavailable) as caught:
            routing._transport("http://router/route", {}, 1.0)
        assert not isinstance(caught.value, routing.RouterTimedOut)

    def test_an_offroad_graph_not_yet_promoted_plans_on_standard(
        self, client, facility_segments, router, monkeypatch
    ):
        monkeypatch.setattr(routing, "_offroad_is_promoted", lambda: False)
        fake = router(standard_router())
        body = post(client, {**good_body("mountain-goat"), "when": "weekday_offpeak"}).json()
        assert body["variant"] == "standard"
        assert all("offroad" not in url for url, _ in fake.calls)


@db
class TestEasyMtbTrails:
    """The owner, 2026-11-08: "allow trailmaxxing to use MTB trails too", opt in, "And
    default"; "Steer on Gravel's graph". Off by default; on, the ride takes the off-road graph
    and is steered off the trails rated 2 or harder (`core.easy_mtb`)."""

    def test_off_by_default(self, client, facility_segments, router):
        router(standard_router())
        body = post(client, {**good_body("default"), "when": "weekday_offpeak"}).json()
        assert body["variant"] == "standard"
        assert body["dials"]["easy_mtb"] is False and body["easy_mtb"] is None

    def test_the_answer_says_the_trail_levels_asked(self, client, facility_segments, router):
        """The GPX file carries them from the answer (lib/gpxText.ts), so it opens as planned."""
        for asked in ({"mtb_level": 4, "mtb_preferred": 3}, {"mtb_level": 0}, {}):
            router(standard_router())
            dials = post(client, {**good_body("mountain-bike"), **asked}).json()["dials"]
            assert dials["mtb_level"] == asked.get("mtb_level")
            assert dials["mtb_preferred"] == asked.get("mtb_preferred")

    @pytest.mark.parametrize("name", ["default", "trailmaxxing"])
    def test_on_it_rides_the_offroad_graph(self, name, client, facility_segments, router):
        fake = router(standard_router())
        body = post(client, {**good_body(name), "when": "weekday_offpeak", "easy_mtb": True}).json()
        assert body["variant"] == "offroad"
        assert body["dials"]["easy_mtb"] is True
        base = settings.VALHALLA_UPSTREAMS["offroad"]
        assert all(url.startswith(base + "/") for url, _ in fake.calls)
        # Its own costing: the calm ranking and the stress rules are the ride type's.
        own = presets.costing(name)["bicycle"]
        assert sent_options(fake)["bicycle_type"] == own["bicycle_type"]
        assert body["easy_mtb"] == {
            "max_level": 1,
            "rounds": 0,
            "harder_m": 0.0,
            "limited": None,
        }

    @pytest.mark.parametrize(
        ("tags", "harder"), [('{"mtb:scale": "S2"}', True), ('{"mtb:scale": "1"}', False)]
    )
    def test_a_harder_trail_it_cannot_leave_is_said(
        self, tags, harder, client, facility_segments, router
    ):
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {facility_segments}.segment SET mtb_only = true, "
                "is_trail_class = true, is_unpaved = true, trail_tags = %s::jsonb "
                "WHERE osm_way_id = 101",
                [tags],
            )
        router(standard_router())
        body = post(client, {**good_body("default"), "easy_mtb": True}).json()
        info = body["easy_mtb"]
        if harder:
            assert info["harder_m"] > 0 and info["limited"] == "no_way_round"
        else:
            assert info["harder_m"] == 0 and info["limited"] is None

    def test_dirt_trails_are_timed_at_mountain_bike_pace(self, client, facility_segments, router):
        """The owner, round 3, 2026-11-08, asked whether Easy MTB trails should be timed at
        Mountain Bike's 6 mph, as Mountain Bike times the same trails: "Yes"."""
        router(standard_router())
        plain = post(client, {**good_body("default"), "easy_mtb": True}).json()
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {facility_segments}.segment SET mtb_only = true, "
                "is_trail_class = true, is_unpaved = true WHERE osm_way_id = 101"
            )
        router(standard_router())
        dirt = post(client, {**good_body("default"), "easy_mtb": True}).json()
        assert dirt["distance_m"] == plain["distance_m"]
        assert dirt["duration_s"] > plain["duration_s"]

    @pytest.mark.parametrize("name", ["road-bike", "ebike", "mountain-bike"])
    def test_other_ride_types_are_refused(self, name, client, facility_segments, router):
        fake = router(standard_router())
        assert post(client, {**good_body(name), "easy_mtb": True}).status_code == 400
        assert fake.calls == []

    @pytest.mark.parametrize("searched", [False, True])
    def test_a_searched_route_holds_the_rounds_to_the_guard(
        self, searched, client, facility_segments, router, monkeypatch
    ):
        # The third routing hunt, C3-1: the rounds re-ask the plan's own request, so a route
        # the search (or a loop's way back, or the fit) put in its place is held to
        # `refine.level_round_keeps`; the router's own route is not.
        from core import easy_mtb

        router(standard_router())
        ran = []
        real_refine = refine.refine

        def search(trip, ctx):
            ran.append(True)
            found, refined = real_refine(trip, ctx)
            return (dict(found) if searched else found), refined

        monkeypatch.setattr(refine, "refine", search)
        seen = []
        real_settle = easy_mtb.settle

        def settle(*args, keeps=None, **kwargs):
            seen.append(keeps)
            return real_settle(*args, keeps=keeps, **kwargs)

        monkeypatch.setattr(easy_mtb, "settle", settle)
        post(client, {**good_body("default"), "when": "weekday_offpeak", "easy_mtb": True})
        assert ran and len(seen) == 1
        assert (seen[0] is not None) is searched

    def test_trails_off_wins(self, client, facility_segments, router):
        router(standard_router())
        body = post(client, {**good_body("default"), "easy_mtb": True, "trails_off": True}).json()
        assert body["variant"] == "no-trail"
        assert body["dials"]["easy_mtb"] is False and body["easy_mtb"] is None

    def test_an_offroad_router_that_does_not_answer_falls_back_and_says_so(
        self, client, facility_segments, router
    ):
        standard = standard_router()

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["offroad"]):
                raise routing.RouterUnavailable("connection refused")
            return standard(url, payload, timeout)

        router(transport)
        body = post(
            client, {**good_body("trailmaxxing"), "when": "weekday_offpeak", "easy_mtb": True}
        ).json()
        assert body["variant"] == "standard"
        assert body["easy_mtb"]["limited"] == "no_offroad_graph"

    def test_cargo_with_assist_says_the_assist_not_a_missing_map(
        self, client, facility_segments, router
    ):
        """Review 2026-12-02, R3: electric assist takes the e-bike graph, where no
        mountain-bike trail is open; the answer names that, not the off-road map."""
        router(standard_router())
        body = post(
            client,
            {
                **good_body("cargo"),
                "when": "weekday_offpeak",
                "assist": True,
                "easy_mtb": True,
            },
        ).json()
        assert body["variant"] == "ebike"
        assert body["easy_mtb"]["limited"] == "electric_assist"


@db
class TestWindingTrails:
    """Hunt 4 P4-1. Asked "Should Group Ride and Fast pay for winding trails the way Road Bike
    does?", the owner, 2026-11-09: "yes". Their plans read the route's winding trails at LTS 3
    and ask the router once more without them (`core.winding_round`); the answer says what it
    did (`winding`)."""

    @pytest.mark.parametrize("name", ["group-ride", "fast", "road-bike"])
    def test_group_ride_fast_and_road_bike_run_the_round(
        self, name, client, facility_segments, router, monkeypatch
    ):
        """Road Bike too since the route-fitness review of 2026-12-10 (01, finding 6): its
        graph's LTS 3 and the half step more at plan time."""
        from core import winding_round

        router(standard_router())
        seen = []
        real_settle = winding_round.settle

        def settle(trip, ctx, keeps=None, paths=False, unpaved=False, road_bike=False):
            assert road_bike is (name == "road-bike")
            seen.append((ctx.variant, paths, unpaved))
            return real_settle(
                trip, ctx, keeps=keeps, paths=paths, unpaved=unpaved, road_bike=road_bike
            )

        monkeypatch.setattr(winding_round, "settle", settle)
        body = post(client, {**good_body(name), "when": "weekend"}).json()
        assert seen and seen[-1][0] == body["variant"]
        # Group Ride's path rule (route fitness review 2026-12-10): shared paths and unpaved
        # ways are priced on Group Ride, not on Fast.
        assert seen[-1][1:] == ((True, True) if name == "group-ride" else (False, False))
        # The fake route rides no winding trail: nothing asked, and the answer says so.
        assert body["winding"] == {
            "winding_m": 0.0,
            "asked": False,
            "taken": False,
            "limited": None,
            "refused": None,
            "lts4_added_m": None,
            "roads": None,
            "asks": None,
        }

    @pytest.mark.parametrize("name", ["default", "trailmaxxing", "cargo"])
    def test_other_ride_types_do_not(self, name, client, facility_segments, router, monkeypatch):
        from core import winding_round

        router(standard_router())
        seen = []
        monkeypatch.setattr(winding_round, "settle", lambda *a, **k: seen.append(a))
        body = post(client, {**good_body(name), "when": "weekend"}).json()
        assert seen == [] and body["winding"] is None

    def test_a_first_route_skips_it(self, client, facility_segments, router, monkeypatch):
        """A quick plan answers the router's first good route alone; the full plan after it
        runs the round."""
        from core import winding_round

        router(standard_router())
        seen = []
        monkeypatch.setattr(winding_round, "settle", lambda *a, **k: seen.append(a))
        body = post(client, {**good_body("group-ride"), "quick": True}).json()
        assert seen == [] and body["winding"] is None

    def test_trails_off_skips_it(self, client, facility_segments, router):
        router(standard_router())
        body = post(client, {**good_body("group-ride"), "trails_off": True}).json()
        assert body["variant"] == "no-trail" and body["winding"] is None


@db
class TestFitRound:
    """Route-fitness review 2026-12-10 (`core.fit_round`): the plan runs the round with the
    ride type's rules and the answer says what it did."""

    @pytest.mark.parametrize(
        ("name", "unknown_surface", "rough"),
        [("default", False, True), ("road-bike", True, False), ("gravel", False, False)],
    )
    def test_a_plan_runs_it_with_its_ride_types_rules(
        self, name, unknown_surface, rough, client, facility_segments, router, monkeypatch
    ):
        from core import fit_round

        router(standard_router())
        seen = []
        real_settle = fit_round.settle

        def settle(trip, ctx, rules, keeps=None):
            seen.append(rules)
            return real_settle(trip, ctx, rules, keeps=keeps)

        monkeypatch.setattr(fit_round, "settle", settle)
        body = post(client, good_body(name)).json()
        # Road Bike pays for every known unpaved metre in place of the rough rule.
        assert seen == [fit_round.Rules(True, unknown_surface, rough, unpaved=unknown_surface)]
        # Planned on the ride type's own graph (the fake serves each): no fallback to name.
        assert body["graph_fallback_from"] is None
        # The fake route rides nothing the round prices: nothing asked.
        assert body["fit_round"] == {
            "through_m": 0.0,
            "unknown_surface_m": 0.0,
            "rough_m": 0.0,
            "unpaved_m": 0.0,
            "asked": 0,
            "taken": [],
            "limited": None,
            "refused": {},
            "refused_routes": {},
            "taken_routes": {},
            "drive_closed": None,
        }

    def test_a_kept_dirt_seek_route_is_not_asked_again(
        self, client, facility_segments, router, monkeypatch
    ):
        """v0.37.0 release review (correctness): the round asks the plan's own request again,
        which lacks the dirt seek's through-points, so a kept gravel route would be traded back
        for the paved one. As with a climb seek, the round leaves the seek's choice alone."""
        from core import fit_round, hillseek, steep_round

        router(standard_router())
        sought = []

        def seek(kind, trips, *args, **kwargs):
            sought.append(kind)
            return hillseek.Seek(trips=[dict(trips[0])])

        def choose(kind, trips, own, candidates, *args, **kwargs):
            return list(candidates)[0], {"chosen": True}

        rounds = []
        monkeypatch.setattr(routing, "dirt_seek", seek)
        monkeypatch.setattr(routing, "dirt_choice", choose)
        monkeypatch.setattr(fit_round, "settle", lambda *a, **k: rounds.append("fit"))
        monkeypatch.setattr(steep_round, "settle", lambda *a, **k: rounds.append("steep"))
        body = post(client, {**good_body("gravel"), "hills": -100}).json()
        assert sought == ["gravel"]
        assert body["dirt_seek"]["chosen"] is True
        assert rounds == []
        assert body["fit_round"] is None

    def test_the_steep_stretch_said_to_the_rider_is_read_on_the_route_answered(
        self, client, facility_segments, router, monkeypatch
    ):
        """Round 8 review: `steep_round.left` is said in the route's notes, and the red pass,
        the dodge pass and the later rounds run after the steep round, so it is read again on
        the route answered. Here the round names a stretch the answered route does not ride."""
        from core import steep_round

        router(standard_router())
        stale = {"from_m": 100, "to_m": 400, "direction": "up", "grade_pct": 11}

        info = {"very_steep_m": 300.0, "rounds": 1, "taken": False, "limited": None}

        priced_pushed = []

        def settle(trip, ctx, keeps=None, directions=None, pushed=False):
            priced_pushed.append(pushed)
            return trip, {**info, "left": stale}

        monkeypatch.setattr(steep_round, "settle", settle)
        body = post(client, good_body("cargo")).json()
        assert body["steep_round"]["very_steep_m"] == 300.0
        assert body["steep_grades"] == [] and body["steep_round"]["left"] is None
        # Round 9: Cargo Bike's very steep climbs are priced as pushed; Tandem's are not.
        post(client, good_body("tandem"))
        assert priced_pushed == [True, False]

    def test_a_first_route_skips_it(self, client, facility_segments, router, monkeypatch):
        from core import fit_round

        router(standard_router())
        seen = []
        monkeypatch.setattr(fit_round, "settle", lambda *a, **k: seen.append(a))
        body = post(client, {**good_body("default"), "quick": True}).json()
        assert seen == [] and body["fit_round"] is None

    def test_a_climb_seek_holds_its_candidates_instead(
        self, client, facility_segments, router, monkeypatch
    ):
        from core import fit_round

        router(standard_router())
        seen = []
        monkeypatch.setattr(fit_round, "settle", lambda *a, **k: seen.append(a))
        body = post(client, good_body("mountain-goat")).json()
        assert seen == [] and body["fit_round"] is None


@db
class TestMountainBike:
    """docs/MTB-TOPO-PLAN.md, slice 6: the Mountain Bike ride type rides its own graph, holds
    the rider's hardest trail level on the router's routes, and says what it could not hold."""

    def test_it_rides_its_own_graph_and_reads_the_route(
        self, client, facility_segments, router, monkeypatch
    ):
        # No weekend closure in reach: its own graph alone (`TestWeekendPlannedTwice`).
        monkeypatch.setattr(routing, "weekend_closure_near", lambda points: False)
        fake = router(standard_router())
        body = post(client, {**good_body("mountain-bike"), "when": "weekend"}).json()
        assert body["variant"] == "mtb"
        base = settings.VALHALLA_UPSTREAMS["mtb"]
        assert all(url.startswith(base + "/") for url, _ in fake.calls)
        # Two points: the router's own alternatives are asked for, to rank by the trail rules.
        assert fake.calls[0][1].get("alternates") == routing.SEEK_ALTERNATES
        mtb = body["mtb"]
        assert mtb["max_level"] == 2 and mtb["limited"] is None
        assert mtb["preferred_level"] == 2
        assert mtb["over_level_m"] == 0
        assert mtb["trail_weight"] == 0.5 and mtb["singletrack_speed_kmh"] == 10.0

    def test_a_harder_trail_with_no_way_round_is_answered_and_said(
        self, client, facility_segments, router
    ):
        """The owner's rule is a preference held as hard as the router allows: a route that
        cannot avoid a harder trail is answered with how much of it, not refused."""
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {facility_segments}.segment SET mtb_only = true, mtb_level = 3, "
                "is_trail_class = true, is_unpaved = true WHERE osm_way_id = 101"
            )
        router(standard_router())
        body = post(client, good_body("mountain-bike")).json()
        mtb = body["mtb"]
        assert mtb["over_level_m"] > 0
        assert mtb["singletrack_m"] == mtb["over_level_m"] == mtb["trail_m"]
        # At level 3 the same trail is within the choice.
        held = post(client, {**good_body("mountain-bike"), "mtb_level": 3}).json()["mtb"]
        assert held["max_level"] == 3 and held["over_level_m"] == 0
        # Within the hardest level but above the preferred one (2): priced, and said.
        assert held["preferred_level"] == 2 and held["harder_m"] == held["singletrack_m"]
        at = post(
            client, {**good_body("mountain-bike"), "mtb_level": 3, "mtb_preferred": 3}
        ).json()["mtb"]
        assert at["preferred_level"] == 3 and at["harder_m"] == 0 and at["easier_m"] == 0
        # The time counts the singletrack at about 6 mph (10 km/h), never faster than the router.
        assert held["router_duration_s"] is not None
        assert body["duration_s"] >= held["router_duration_s"]

    def test_the_way_round_an_avoid_junction_says_its_own_harder_trail(
        self, client, facility_segments, router, monkeypatch
    ):
        """A route offered beside the answer (here the way round an Avoid-rated junction;
        the search's candidates alike) carries its own reading, so a harder trail on it is
        said when the rider shows it (review of #84)."""
        import copy

        from test_avoid_junctions import add_row

        from core import avoid_junctions

        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {facility_segments}.segment SET mtb_only = true, mtb_level = 3, "
                "is_trail_class = true, is_unpaved = true WHERE osm_way_id = 101"
            )
        add_row()

        def offered(trip, *args, **kwargs):
            info = {"passed": 1, "penalty_s": 0, "decision": "kept", "alternate": None}
            return trip, {**info, "avoided": 0}, copy.deepcopy(trip)

        monkeypatch.setattr(avoid_junctions, "settle", offered)
        router(standard_router())
        body = post(client, good_body("mountain-bike")).json()
        around = body["avoid_alternate"]["mtb"]
        assert around["max_level"] == 2 and around["over_level_m"] > 0
        assert around["router_duration_s"] is not None
        assert body["avoid_alternate"]["duration_s"] >= around["router_duration_s"]

    def test_a_later_pass_that_changes_the_route_has_it_read_again(
        self, client, facility_segments, router, monkeypatch
    ):
        """The Avoid pass runs after the level is held; where it takes a different route, the
        answer's reading (and its warning) is of the route answered, not the one replaced."""
        import copy

        from test_avoid_junctions import add_row

        from core import avoid_junctions

        add_row()

        def avoided(trip, *args, **kwargs):
            # The way round rides a level-3 trail the settled route did not.
            with connection.cursor() as cursor:
                cursor.execute(
                    f"UPDATE {facility_segments}.segment SET mtb_only = true, mtb_level = 3, "
                    "is_trail_class = true, is_unpaved = true WHERE osm_way_id = 101"
                )
            info = {"passed": 1, "penalty_s": 0, "decision": "avoided", "alternate": None}
            return copy.deepcopy(trip), {**info, "avoided": 1}, None

        monkeypatch.setattr(avoid_junctions, "settle", avoided)
        router(standard_router())
        mtb = post(client, good_body("mountain-bike")).json()["mtb"]
        assert mtb["over_level_m"] > 0
        assert mtb["limited"] == "no_way_round"

    @pytest.mark.parametrize("level", [-1, 5, "2", 2.5])
    def test_a_level_out_of_range_is_refused(self, client, facility_segments, router, level):
        router(standard_router())
        assert post(client, {**good_body("mountain-bike"), "mtb_level": level}).status_code == 400

    def test_a_level_on_another_ride_type_is_refused(self, client, facility_segments, router):
        router(standard_router())
        response = post(client, {**good_body("mountain-goat"), "mtb_level": 2})
        assert response.status_code == 400
        response = post(client, {**good_body("mountain-goat"), "mtb_preferred": 2})
        assert response.status_code == 400

    def test_the_preferred_level_flips_the_choice_between_two_routes(
        self, client, facility_segments, router
    ):
        """The second pass: two routes of equal length, one on a level-2 trail (way 101), one
        on a level-3 trail (way 202). Preferring 2 takes the first, preferring 3 the second
        (0.4 against 0.45 of a road metre each way), with the hardest at 3 for both."""
        with connection.cursor() as cursor:
            for way, level in ((101, 2), (202, 3)):
                cursor.execute(
                    f"UPDATE {facility_segments}.segment SET mtb_only = true, mtb_level = %s, "
                    "is_trail_class = true, is_unpaved = true WHERE osm_way_id = %s",
                    [level, way],
                )
        other = [(lon, lat + 0.002) for lon, lat in VERTICES]
        first, second = (route_answer([(v, 2.0, FLAT)])["trip"] for v in (VERTICES, other))
        traces = {
            first["legs"][0]["shape"]: trace_answer(VERTICES, [(101, 0, 4, 2.0)]),
            second["legs"][0]["shape"]: trace_answer(other, [(202, 0, 4, 2.0)]),
        }

        def transport(url, payload, timeout):
            if url.endswith("/route"):
                return {"trip": first, "alternates": [{"trip": second}]}
            return traces[payload["encoded_polyline"]]

        router(transport)
        body = {**good_body("mountain-bike"), "mtb_level": 3}
        two = post(client, {**body, "mtb_preferred": 2}).json()
        three = post(client, {**body, "mtb_preferred": 3}).json()
        assert two["mtb"]["candidates"] == three["mtb"]["candidates"] == 2
        # Each answer rides its preferred level's trail: nothing easier or harder than it.
        assert two["mtb"]["preferred_level"] == 2 and three["mtb"]["preferred_level"] == 3
        for answer in (two, three):
            assert answer["mtb"]["easier_m"] == answer["mtb"]["harder_m"] == 0
            assert answer["mtb"]["singletrack_m"] > 0
        assert two["geometry"] != three["geometry"]

    @pytest.mark.parametrize("level", [0, 5, "2", 2.5])
    def test_a_preferred_level_out_of_range_is_refused(
        self, client, facility_segments, router, level
    ):
        router(standard_router())
        body = {**good_body("mountain-bike"), "mtb_preferred": level}
        assert post(client, body).status_code == 400

    def test_a_preferred_level_above_the_hardest_is_held_to_it(
        self, client, facility_segments, router
    ):
        """Preferred never exceeds the hardest: clamped, and the answer says what was used."""
        router(standard_router())
        body = {**good_body("mountain-bike"), "mtb_level": 2, "mtb_preferred": 4}
        mtb = post(client, body).json()["mtb"]
        assert mtb["max_level"] == 2 and mtb["preferred_level"] == 2

    def test_an_old_request_with_only_the_level_prefers_min_2(
        self, client, facility_segments, router
    ):
        router(standard_router())
        low = post(client, {**good_body("mountain-bike"), "mtb_level": 1}).json()["mtb"]
        assert low["preferred_level"] == 1
        high = post(client, {**good_body("mountain-bike"), "mtb_level": 4}).json()["mtb"]
        assert high["preferred_level"] == 2

    def test_other_ride_types_say_nothing_of_it(self, client, facility_segments, router):
        router(standard_router())
        assert post(client, good_body("mountain-goat")).json().get("mtb") is None

    def test_a_router_that_does_not_answer_falls_back_and_says_so(
        self, client, facility_segments, router
    ):
        standard = standard_router()

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["mtb"]):
                raise routing.RouterUnavailable("connection refused")
            return standard(url, payload, timeout)

        router(transport)
        response = post(client, {**good_body("mountain-bike"), "mtb_level": 3})
        assert response.status_code == 200
        body = response.json()
        assert body["variant"] == "standard"
        assert body["mtb"]["max_level"] == 3
        assert body["mtb"]["preferred_level"] == 2
        assert body["mtb"]["limited"] == "no_mtb_graph"
        assert routing._mtb_down()

    def test_a_graph_not_yet_promoted_plans_on_standard(
        self, client, facility_segments, router, monkeypatch
    ):
        monkeypatch.setattr(routing, "_mtb_is_promoted", lambda: False)
        fake = router(standard_router())
        body = post(client, good_body("mountain-bike")).json()
        assert body["variant"] == "standard"
        assert body["mtb"]["limited"] == "no_mtb_graph"
        base = settings.VALHALLA_UPSTREAMS["mtb"]
        assert all(not url.startswith(base) for url, _ in fake.calls)

    def test_trails_off_is_the_riders_choice_not_a_missing_graph(
        self, client, facility_segments, router
    ):
        router(standard_router())
        body = post(client, {**good_body("mountain-bike"), "trails_off": True}).json()
        assert body["variant"] == "no-trail"
        assert body.get("mtb") is None


@db
class TestRiderSpeed:
    """Settings' Riding speed (the owner, 2026-10-27: "Some people who ride much faster than the
    defaults would like to be able to override the speed as an advanced feature")."""

    def test_the_riders_speed_times_the_route(self, client, facility_segments, router):
        fake = router(standard_router())
        assert post(client, {**good_body("default"), "cycling_speed_kmh": 32.2}).status_code == 200
        assert sent_options(fake)["cycling_speed"] == 32.2

    def test_absent_the_ride_types_own_pace(self, client, facility_segments, router):
        fake = router(standard_router())
        assert post(client, good_body("cargo")).status_code == 200
        assert sent_options(fake)["cycling_speed"] == presets.CARGO_PLANNING_SPEED_KMH

    def test_mass_ride_keeps_its_speed_band(self, client, facility_segments, router):
        fake = router(standard_router())
        body = {**good_body("mass-ride"), "cycling_speed_kmh": 32.2}
        assert post(client, body).status_code == 200
        assert sent_options(fake)["cycling_speed"] == presets.MASS_RIDE_PLANNING_SPEED_KMH

    @pytest.mark.parametrize("value", [7.9, 50.1, "fast", True])
    def test_a_speed_outside_the_picker_is_refused(self, value, client, facility_segments, router):
        fake = router(standard_router())
        response = post(client, {**good_body("default"), "cycling_speed_kmh": value})
        assert response.status_code == 400
        assert fake.calls == []


class TestRiderSpeedRule:
    def test_own_bikes_take_the_riders_speed(self):
        assert presets.rider_speed("default", 30.0) == 30.0
        assert presets.rider_speed(presets.BIKE_TRANSIT, 30.0) == 30.0

    def test_not_mass_ride_nor_a_share_bike(self):
        for name in ("mass-ride", presets.BIKESHARE, presets.REBALANCE, presets.BIKESHARE_TRANSIT):
            assert presets.rider_speed(name, 30.0) is None

    def test_none_is_the_ride_types_own(self):
        assert presets.rider_speed("default", None) is None


@db
class TestRiderSpeedOnAShareBike:
    def test_a_share_bike_keeps_its_own_pace(self, client, facility_segments, router, monkeypatch):
        """The rider's speed is not a share bike's: Bikeshare's ride keeps the bike's pace."""
        assert presets.rider_speed(presets.BIKESHARE, 32.2) is None
        from core import api

        seen = []
        real = routing.Dials

        def spy(*args, **kwargs):
            made = real(*args, **kwargs)
            seen.append(made)
            return made

        monkeypatch.setattr(api.routing, "Dials", spy)
        router(standard_router())
        post(client, {**good_body(presets.BIKESHARE), "cycling_speed_kmh": 32.2})
        assert seen and all(d.cycling_speed_kmh is None for d in seen)


# --- Electric assist and the hills price (hunt finding E2, 2026-11-08) ---------------------


def test_an_e_bike_prices_a_climb_below_a_plain_bike():
    """presets.py: "the motor takes the climb". Before 2026-11-08 the climb was timed at the
    rider's own power and its time taken off at the e-bike's faster flat speed, so the E-bike
    ride type priced 1 km at 6% at 957 m of flat against a plain bike's 783 m, and a share
    e-bike at 2.5 times the classic's time. With the motor's watts (`hill_cost.ASSIST_W`)
    beside the rider's, the time part shrinks, and the slider's penalty with it (2027-01-01)."""
    climb = [(float(i * 30), i * 30 * 0.06) for i in range(int(1000 / 30) + 1)]
    plain = hill_cost.hill_cost_m(climb, 90.0, 16.0 / 3.6, 0)
    unassisted = hill_cost.hill_cost_m(climb, 90.0, 24.0 / 3.6, presets.EBIKE_HILLS)
    assisted = hill_cost.hill_cost_m(
        climb, 90.0, 24.0 / 3.6, presets.EBIKE_HILLS, hill_cost.ASSIST_W
    )
    assert unassisted > plain  # the old price
    assert assisted < plain / 4
    classic_t, _ = hill_cost.profile_cost_s(climb, 100.0, 13.0 / 3.6, -60)
    share_t, share_p = hill_cost.profile_cost_s(climb, 108.0, 20.0 / 3.6, -20, hill_cost.ASSIST_W)
    assert share_t * 20.0 < classic_t * 13.0  # the time part, as metres of flat
    assert 0 < share_p < hill_cost.profile_cost_s(climb, 108.0, 20.0 / 3.6, -20)[1]


def test_assist_never_makes_a_climb_cost_more():
    for grade in (0.02, 0.05, 0.08, 0.12, 0.18):
        climb = [(float(i * 30), i * 30 * grade) for i in range(int(900 / 30) + 1)]
        for hills in (-100, -20, 0, 50):
            without = hill_cost.hill_cost_m(climb, 108.0, 20.0 / 3.6, hills)
            assert hill_cost.hill_cost_m(climb, 108.0, 20.0 / 3.6, hills, 250.0) <= without


@pytest.mark.parametrize("carrying", ["cargo", "people"])
def test_a_motor_never_makes_a_cargo_climb_count_for_more_flat_miles(carrying):
    """Cargo's 8% counted 8.2 flat miles with assist and 7.4 without, and 12% was pushed with a
    motor that rides it at 9 mph (Stephen, 2027-01-01: "yes, do so")."""
    plain = ride_figures.figures("cargo", routing.Dials(carrying=carrying))
    motor = ride_figures.figures("cargo", routing.Dials(carrying=carrying, assist=True))
    for without, with_motor in zip(plain["climb"], motor["climb"], strict=True):
        assert with_motor <= without
    assert motor["mph"] / motor["climb_time"][12] > 7  # ridden, not pushed at 1.5 mph
    # A steep grade still counts past its time (Stephen, 2026-09-27: "The assist doesn't cancel
    # out the hill in many cases").
    assert motor["climb"][8] > 2 * motor["climb_time"][8]


def test_a_climb_past_the_rider_and_the_motor_is_still_pushed():
    lt1 = hill_cost.lt1_grade_for(-60)
    pushed = hill_cost.window_cost_s(300.0, 0.30, 120.0, 5.0, lt1, None, hill_cost.ASSIST_W)
    assert pushed == hill_cost.window_cost_s(300.0, 0.30, 120.0, 5.0, lt1)
    assert pushed[0] == pytest.approx(300.0 / hill_cost.push_ms(0.30) - 60.0)


def test_the_e_bike_ride_and_assisted_rides_price_climbs_with_the_motor():
    assert routing.assist_watts_for("ebike", False) == hill_cost.ASSIST_W
    assert routing.assist_watts_for("bikeshare", True) == hill_cost.ASSIST_W
    assert routing.assist_watts_for("cargo", True) == hill_cost.ASSIST_W
    assert routing.assist_watts_for("default", False) == 0.0
    hilly = _trip(VERTICES, 2.0, ramp_profile([(2000, 0.06)]))
    plain = routing.rider_hill_s(hilly, _price(0), QUIET_HYBRID)
    assisted = routing.rider_hill_s(
        hilly, dataclasses.replace(_price(0), assist_w=hill_cost.ASSIST_W), QUIET_HYBRID
    )
    assert assisted < plain


# --- the weekend plan beside a ride's own (the owner, 2026-11-08: "We can do the plan twice.") ---


def _bases(fake) -> set[str]:
    """The graphs a fake router was asked on, by name."""
    by_url = {url: name for name, url in settings.VALHALLA_UPSTREAMS.items()}
    return {by_url[url.rsplit("/", 1)[0]] for url, _ in fake.calls}


def _route_calls(fake, graph: str) -> int:
    base = settings.VALHALLA_UPSTREAMS[graph]
    return sum(1 for url, _ in fake.calls if url == base + "/route")


WEEKEND_TWICE = [
    ("gravel", {}, "offroad"),
    ("mountain-goat", {}, "offroad"),
    ("mountain-bike", {}, "mtb"),
    ("default", {"easy_mtb": True}, "offroad"),
    ("trailmaxxing", {"easy_mtb": True}, "offroad"),
]


@db
class TestWeekendPlannedTwice:
    """A weekend Gravel, Mountain Goat, Mountain Bike or Easy MTB trails ride near a road closed
    to cars at the weekend is planned on its own graph and on the weekend graph, and the better
    route kept by the ride type's own ranking (`routing._plan_twice`)."""

    @pytest.fixture(autouse=True)
    def _in_turn(self, settings):
        # The weekend plan after the ride's own, on this thread: a pool thread has its own
        # database connection, which does not see a test's rows.
        settings.ROUTER_PARALLEL_CALLS = 1

    @pytest.mark.parametrize(("name", "extra", "own"), WEEKEND_TWICE)
    @pytest.mark.parametrize("weekend_better", [False, True])
    def test_both_graphs_are_asked_and_the_better_by_ranking_kept(
        self, name, extra, own, weekend_better, client, facility_segments, router, monkeypatch
    ):
        weighed = []

        def wins(weekend, ours):
            weighed.append((weekend, ours))
            return weekend_better

        monkeypatch.setattr(routing, "_weekend_wins", wins)
        fake = router(standard_router())
        body = post(client, {**good_body(name), "when": "weekend", **extra}).json()
        assert _bases(fake) == {own, "weekend"}
        assert _route_calls(fake, own) >= 1
        assert _route_calls(fake, "weekend") >= 1
        # The answer's graph is the winner's.
        assert body["variant"] == ("weekend" if weekend_better else own)
        # Each plan's final route was read for the ranking: the calm search's reading, and
        # Mountain Bike's own on a Mountain Bike ride, the harder trail on Easy MTB trails.
        [(weekend, ours)] = weighed
        for ranking in (weekend, ours):
            assert ranking is not None
            assert ranking.analysis is not None
            assert (ranking.mtb is not None) is (name == "mountain-bike")
            assert (ranking.harder_m is not None) is bool(extra.get("easy_mtb"))
        if weekend_better and name == "mountain-bike":
            # Read by its trail rules on the weekend graph too, never "no mountain-bike graph".
            assert body["mtb"]["limited"] != "no_mtb_graph"
        if weekend_better and extra.get("easy_mtb"):
            assert body["easy_mtb"]["limited"] != "no_offroad_graph"

    def test_with_the_real_ranking_a_tie_keeps_the_rides_own(
        self, client, facility_segments, router
    ):
        fake = router(standard_router())
        # Gravel at 40, where it started until 2026-11-20: at its own 70 the weekend reading
        # of the car-free stretch ranks above (the LTS 2 tiebreak, as E-bike's above).
        body = post(client, {**good_body("gravel"), "when": "weekend", "stress": 40}).json()
        assert _bases(fake) == {"offroad", "weekend"}
        assert body["variant"] == "offroad"

    @pytest.mark.parametrize(("name", "extra", "own"), WEEKEND_TWICE)
    @pytest.mark.parametrize("when", ["weekday_offpeak", "weekday_rush", "night"])
    def test_a_weekday_ride_asks_its_own_graph_once(
        self, name, extra, own, when, client, facility_segments, router
    ):
        fake = router(standard_router())
        body = post(client, {**good_body(name), "when": when, **extra}).json()
        # One plan: on its own graph alone (Trailmaxxing's calm search asks it more than once).
        assert _bases(fake) == {own}
        assert body["variant"] == own

    @pytest.mark.parametrize("name", ["gravel", "mountain-goat", "mountain-bike", "default"])
    def test_trails_off_asks_only_the_no_trail_graph(self, name, client, facility_segments, router):
        fake = router(standard_router())
        body = post(client, {**good_body(name), "when": "weekend", "trails_off": True}).json()
        assert _bases(fake) == {"no-trail"}
        assert body["variant"] == "no-trail"

    def test_a_weekend_ride_far_from_any_car_free_way_asks_once(
        self, client, facility_segments, router
    ):
        with connection.cursor() as cursor:
            cursor.execute(f"UPDATE {facility_segments}.segment SET car_free_when = '{{}}'")
        fake = router(standard_router())
        body = post(client, {**good_body("mountain-bike"), "when": "weekend"}).json()
        assert _bases(fake) == {"mtb"}
        assert _route_calls(fake, "mtb") == 1
        assert body["variant"] == "mtb"

    @pytest.mark.parametrize("failure", ["down", "no_tiles"])
    def test_a_weekend_router_that_fails_leaves_the_rides_own_graph(
        self, failure, client, facility_segments, router
    ):
        standard = standard_router()
        weekend_calls = []

        def transport(url, payload, timeout):
            if url.startswith(settings.VALHALLA_UPSTREAMS["weekend"]):
                weekend_calls.append(url)
                if failure == "down":
                    raise routing.RouterUnavailable("connection refused")
                raise routing.RouterRefused(400, 171, "No suitable edges near location")
            return standard(url, payload, timeout)

        router(transport)
        response = post(client, {**good_body("gravel"), "when": "weekend"})
        assert response.status_code == 200
        assert response.json()["variant"] == "offroad"
        assert weekend_calls
        assert routing._weekend_down()
        # Remembered as down: the next weekend ride is not planned on it at all.
        weekend_calls.clear()
        again = post(client, {**good_body("gravel"), "when": "weekend"}).json()
        assert again["variant"] == "offroad"
        assert not weekend_calls

    def test_a_weekend_graph_not_promoted_is_not_asked(
        self, client, facility_segments, router, monkeypatch
    ):
        monkeypatch.setattr(routing, "_weekend_is_promoted", lambda: False)
        fake = router(standard_router())
        body = post(client, {**good_body("mountain-bike"), "when": "weekend"}).json()
        assert _bases(fake) == {"mtb"}
        assert body["variant"] == "mtb"

    def test_a_weekend_winner_is_kept_in_the_answer_cache(self) -> None:
        from core import route_cache

        assert presets.weekend_too("gravel", "weekend")
        assert route_cache.keepable({"variant": "weekend"}, "weekend", 0)

    def test_an_answer_made_while_the_weekend_router_is_down_is_not_kept(
        self, facility_segments, router
    ):
        from core import timing

        routing._weekend_failed_at = routing.clock()
        recorder = timing.Timings()
        token = timing.start(recorder)
        try:
            router(standard_router())
            body = routing.plan(
                [list(VERTICES[0]), list(VERTICES[-1])],
                "gravel",
                dials=routing.Dials(when="weekend"),
            )
        finally:
            timing.stop(token)
        assert body["variant"] == "offroad"
        assert recorder.failures >= 1, "counted as skipped, so the answer is not kept"


@db
class TestWeekendClosureNear:
    """Whether a road closed to cars at the weekend is in reach of the ride's points (the
    owner, 2026-11-08: "In most cases, weekend closures aren't going to matter for MTB, is
    there a way to check?")."""

    # Beach Drive NW in Rock Creek Park, about where it runs past Peirce Mill.
    BEACH_DRIVE = [(-77.0520, 38.9400), (-77.0505, 38.9440)]

    @pytest.fixture
    def beach_drive(self, segment_schemas):
        live, _staging = segment_schemas
        wkt = "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in self.BEACH_DRIVE) + ")"
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, facility, car_free_when) "
                "VALUES (435217294, 0, ST_GeomFromText(%s, 4326), 2, 'test', 'none', "
                "ARRAY['weekend'])",
                [wkt],
            )
        return live

    def test_a_ride_near_beach_drive_is(self, beach_drive):
        # Tenleytown to Mount Pleasant, across the park.
        assert routing.weekend_closure_near([[-77.0790, 38.9480], [-77.0370, 38.9300]])
        # Both ends west of the park, within the buffer of it.
        assert routing.weekend_closure_near([[-77.0700, 38.9420], [-77.0720, 38.9500]])

    def test_a_ride_far_from_it_is_not(self, beach_drive):
        # Baltimore's Inner Harbor to Patterson Park.
        assert not routing.weekend_closure_near([[-76.6100, 39.2860], [-76.5800, 39.2900]])
        # Bethesda, past the buffer from the park.
        assert not routing.weekend_closure_near([[-77.1300, 38.9800], [-77.1200, 38.9900]])

    def test_a_road_closed_only_at_other_times_does_not_count(self, beach_drive):
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {beach_drive}.segment SET car_free_when = ARRAY['weekday_rush']"
            )
        assert not routing.weekend_closure_near([[-77.0790, 38.9480], [-77.0370, 38.9300]])

    def test_a_ride_near_beach_drive_asks_both_graphs_and_one_far_asks_once(
        self, beach_drive, client, router, settings
    ):
        settings.ROUTER_PARALLEL_CALLS = 1
        rock_creek = {"points": [[-77.0700, 38.9420], [-77.0720, 38.9500]], "when": "weekend"}
        # (The fake's route lies away from these points, so the walks in to it are asked of
        # the standard graph: `walk_in`.)
        fake = router(standard_router())
        post(client, {**rock_creek, "preset": "mountain-bike"})
        assert _bases(fake) - {"standard"} == {"mtb", "weekend"}
        bethesda = {"points": [[-77.1300, 38.9800], [-77.1200, 38.9900]], "when": "weekend"}
        fake = router(standard_router())
        post(client, {**bethesda, "preset": "mountain-bike"})
        assert _bases(fake) - {"standard"} == {"mtb"}


class TestWeekendWins:
    """The comparison is the ride type's own ranking, never stress alone."""

    @staticmethod
    def ranking(**fields):
        base = {"analysis": None, "ctx": None, "mtb": None, "harder_m": None}
        return routing._Ranking(**{**base, **fields})

    def test_mountain_bike_ranks_by_its_trail_rules(self, monkeypatch):
        from routemaker import mtbmode

        monkeypatch.setattr(refine, "better", lambda *a: pytest.fail("not the calm score"))
        trail = mtbmode.Stretch(2000.0, 1, True, True, 1)
        road = mtbmode.Stretch(2000.0, 1, False, False, None)
        on_trail = mtbmode.read([trail], 2, 2)
        on_road = mtbmode.read([road], 2, 2)
        # The car-free parkway, as calm as the trail, does not beat the trail Mountain Bike
        # prefers; the trail does beat it.
        bike = {"mtb_ride": True, "analysis": "a", "ctx": "c"}
        assert not routing._weekend_wins(
            self.ranking(mtb=on_road, **bike), self.ranking(mtb=on_trail, **bike)
        )
        assert routing._weekend_wins(
            self.ranking(mtb=on_trail, **bike), self.ranking(mtb=on_road, **bike)
        )
        # Either route not read by the trail rules (its own graph down, a leg untraced): the
        # ride's own stands, never the calm score in their place.
        assert not routing._weekend_wins(self.ranking(mtb=on_trail, **bike), self.ranking(**bike))
        assert not routing._weekend_wins(self.ranking(**bike), self.ranking(mtb=on_road, **bike))

    def test_easy_mtb_holds_the_harder_trails_off_first(self, monkeypatch):
        monkeypatch.setattr(refine, "better", lambda *a: pytest.fail("held off first"))
        easy = {"easy_ride": True, "analysis": "a", "ctx": "c"}
        assert routing._weekend_wins(
            self.ranking(harder_m=0.0, **easy), self.ranking(harder_m=500.0, **easy)
        )
        assert not routing._weekend_wins(
            self.ranking(harder_m=500.0, **easy), self.ranking(harder_m=0.0, **easy)
        )
        # Either side's harder trail not read: the ride's own stands.
        assert not routing._weekend_wins(self.ranking(harder_m=0.0, **easy), self.ranking(**easy))
        assert not routing._weekend_wins(self.ranking(**easy), self.ranking(harder_m=0.0, **easy))

    def test_an_easy_mtb_tie_on_harder_trail_goes_to_the_calm_score(self, monkeypatch):
        monkeypatch.setattr(refine, "better", lambda a, b, ctx: a == "w")
        easy = {"easy_ride": True, "ctx": "c"}
        assert routing._weekend_wins(
            self.ranking(harder_m=0.0, analysis="w", **easy),
            self.ranking(harder_m=0.5, analysis="o", **easy),
        )

    @staticmethod
    def _fake_plans(
        monkeypatch, weekend_failures=0, own_variant="offroad", hold=None, own_extra=None
    ):
        """`_plan_alone` faked: the own plan answers `own_variant`, the weekend plan records
        `weekend_failures` failed calls on the recorder it runs under."""
        from core import timing

        def plan_alone(points, preset, long_ride, started, dials, quick, candidates, slot=None):
            if dials.graph == "weekend":
                if hold is not None:
                    hold.wait(5)
                for _ in range(weekend_failures):
                    timing.record_call(0.0, True)
            if slot is not None:
                slot["ranking"] = dials.graph or "own"
            if dials.graph:
                return {"variant": dials.graph, "mtb": None, "easy_mtb": {"limited": None}}
            return {"variant": own_variant, **(own_extra or {})}

        monkeypatch.setattr(routing, "_weekend_too", lambda *a: True)
        monkeypatch.setattr(routing, "_plan_alone", plan_alone)

    @staticmethod
    def _planned(dials=None) -> tuple[dict, int]:
        from core import timing

        recorder = timing.Timings()
        token = timing.start(recorder)
        try:
            body = routing.plan(
                [[-77.05, 38.9], [-77.02, 38.9]],
                "gravel",
                dials=dials or routing.Dials(when="weekend"),
            )
        finally:
            timing.stop(token)
        return body, recorder.failures

    @pytest.mark.parametrize("size", [1, 3])
    @pytest.mark.parametrize("weekend_wins", [True, False])
    def test_only_the_answered_plans_failures_keep_it_out_of_the_cache(
        self, size, weekend_wins, settings, monkeypatch
    ):
        settings.ROUTER_PARALLEL_CALLS = size
        self._fake_plans(monkeypatch, weekend_failures=2)
        monkeypatch.setattr(routing, "_weekend_wins", lambda w, o: weekend_wins)
        body, failures = self._planned()
        if weekend_wins:
            # A weekend route cut short: answered, not kept (`route_cache.keepable`).
            assert body["variant"] == "weekend"
            assert failures >= 1
        else:
            # The ride's own route won cleanly: the weekend plan's failures are not its own.
            assert body["variant"] == "offroad"
            assert failures == 0

    def test_a_clean_weekend_winner_is_kept(self, settings, monkeypatch):
        settings.ROUTER_PARALLEL_CALLS = 1
        self._fake_plans(monkeypatch)
        monkeypatch.setattr(routing, "_weekend_wins", lambda w, o: True)
        body, failures = self._planned()
        assert body["variant"] == "weekend"
        assert failures == 0

    def test_a_weekend_winner_over_the_own_routers_fallback_is_not_kept(
        self, settings, monkeypatch
    ):
        """The off-road router down: the own plan fell back to the standard graph, and a
        weekend route that beat it is answered but not kept while the outage lasts."""
        settings.ROUTER_PARALLEL_CALLS = 1
        self._fake_plans(monkeypatch, own_variant="standard")
        monkeypatch.setattr(routing, "_weekend_wins", lambda w, o: True)
        body, failures = self._planned()
        assert body["variant"] == "weekend"
        assert failures >= 1
        # Where the off-road graph is not promoted, standard is the ride's graph by design.
        monkeypatch.setattr(routing, "_offroad_is_promoted", lambda: False)
        body, failures = self._planned()
        assert body["variant"] == "weekend"
        assert failures == 0

    def test_a_weekend_route_over_a_down_router_still_says_the_trails_were_not_there(
        self, settings, monkeypatch
    ):
        """The ride's own router down, its plan on the standard graph: the weekend route is
        answered, and the rider is still told the trails' graph was not there (release
        review, 2026-11-09: a Saturday Mountain Bike ride had no trails and no notice)."""
        settings.ROUTER_PARALLEL_CALLS = 1
        own_extra = {
            "mtb": {"max_level": 3, "limited": "no_mtb_graph"},
            "easy_mtb": {"max_level": 1, "limited": "no_offroad_graph"},
        }
        self._fake_plans(monkeypatch, own_variant="standard", own_extra=own_extra)
        body, _ = self._planned()
        assert body["variant"] == "weekend"
        # No reading of its own on the weekend answer: the own plan's whole, max_level and all.
        assert body["mtb"] == {"max_level": 3, "limited": "no_mtb_graph"}
        assert body["easy_mtb"] == {"limited": "no_offroad_graph"}

    def test_a_weekend_route_over_the_standard_graph_by_design_adds_no_notice(
        self, settings, monkeypatch
    ):
        settings.ROUTER_PARALLEL_CALLS = 1
        self._fake_plans(monkeypatch, own_variant="standard", own_extra={"mtb": None})
        body, _ = self._planned()
        assert body["variant"] == "weekend"
        assert body["mtb"] is None and body["easy_mtb"] == {"limited": None}

    def test_a_weekend_plan_not_done_in_the_rides_budget_is_dropped(self, settings, monkeypatch):
        import threading
        import time

        settings.ROUTER_PARALLEL_CALLS = 3
        hold = threading.Event()
        self._fake_plans(monkeypatch, hold=hold)
        monkeypatch.setattr(routing, "_weekend_wins", lambda w, o: True)
        monkeypatch.setattr(routing, "PLAN_BUDGET_S", 0.3)
        monkeypatch.setattr(routing, "LONG_PLAN_BUDGET_S", 30)
        began = time.monotonic()
        try:
            body, failures = self._planned()
        finally:
            hold.set()
        # Waited for the ordinary ride's budget, not the long ride's.
        assert time.monotonic() - began < 5
        assert body["variant"] == "offroad"
        assert failures == 0

    def test_otherwise_the_calm_searchs_comparison_in_the_rides_own_context(self, monkeypatch):
        asked = []

        def better(a, b, ctx):
            asked.append((a, b, ctx))
            return True

        monkeypatch.setattr(refine, "better", better)
        weekend = self.ranking(analysis="w", ctx="weekend ctx", harder_m=0.5)
        own = self.ranking(analysis="o", ctx="own ctx", harder_m=0.0)
        assert routing._weekend_wins(weekend, own)
        assert asked == [("w", "o", "own ctx")]

    @pytest.mark.parametrize("size", [1, 3])
    def test_with_the_pool_on_the_weekend_plan_runs_on_it_beside_the_rides_own(
        self, size, settings, monkeypatch
    ):
        from core import parallel

        settings.ROUTER_PARALLEL_CALLS = size
        ran = []

        def plan_alone(points, preset, long_ride, started, dials, quick, candidates, slot=None):
            ran.append((dials.graph, parallel.inside()))
            if slot is not None:
                slot["ranking"] = dials.graph or "own"
            return {"variant": dials.graph or "offroad"}

        monkeypatch.setattr(routing, "_weekend_too", lambda *a: True)
        monkeypatch.setattr(routing, "_plan_alone", plan_alone)
        monkeypatch.setattr(routing, "_weekend_wins", lambda w, o: (w, o) == ("weekend", "own"))
        body = routing.plan([[-77.05, 38.9], [-77.02, 38.9]], "gravel")
        assert body["variant"] == "weekend"
        assert sorted(ran, key=str) == sorted([(None, False), ("weekend", size > 1)], key=str), (
            "on the pool where it is on, else after the ride's own on this thread"
        )

    def test_a_route_that_cannot_be_read_keeps_the_rides_own(self):
        assert not routing._weekend_wins(None, self.ranking(analysis="o", ctx="c"))
        assert not routing._weekend_wins(self.ranking(analysis="w", ctx="c"), None)
        assert not routing._weekend_wins(self.ranking(), self.ranking(analysis="o", ctx="c"))


@db
class TestHunt3PlanTwice:
    """Hunt 3 (planner): the answer cache for weekend Road Bike, and the weekend plan beside a
    ride's own."""

    def test_a_weekend_road_bike_answer_on_the_paved_graph_is_kept(
        self, client, facility_segments, router, settings, monkeypatch
    ):
        """P3-1: while paved-weekend is not promoted the ride's graph is the paved one by
        design, and its answer is kept as any other."""
        from core import route_cache

        settings.ROUTE_CACHE_TTL_S = route_cache.TTL_S
        route_cache.clear()
        monkeypatch.setattr(routing, "_paved_weekend_is_promoted", lambda: False)
        router(standard_router())
        body = post(client, {**good_body("road-bike"), "when": "weekend"}).json()
        assert body["variant"] == "paved"
        assert route_cache.size() == 1
        route_cache.clear()

    @staticmethod
    def _planned(dials=None, points=None) -> tuple[dict, int]:
        from core import timing

        recorder = timing.Timings()
        token = timing.start(recorder)
        try:
            body = routing.plan(
                points or [[-77.05, 38.9], [-77.02, 38.9]],
                "gravel",
                dials=dials or routing.Dials(when="weekend"),
            )
        finally:
            timing.stop(token)
        return body, recorder.failures

    @pytest.mark.parametrize("promoted", [True, False])
    def test_a_standard_graph_fallback_takes_the_weekend_route(
        self, promoted, settings, monkeypatch
    ):
        """P3-4: the own router down (or not promoted), its plan on the standard graph: the
        weekend route, the same graph with the car-free roads open, is answered, though the
        ranking could not read the fallback's trails; not kept while the router is down."""
        settings.ROUTER_PARALLEL_CALLS = 1

        def plan_alone(points, preset, long_ride, started, dials, quick, candidates, slot=None):
            if slot is not None:
                slot["ranking"] = dials.graph or "own"
            return {"variant": dials.graph or "standard"}

        monkeypatch.setattr(routing, "_weekend_too", lambda *a: True)
        monkeypatch.setattr(routing, "_plan_alone", plan_alone)
        monkeypatch.setattr(routing, "_weekend_wins", lambda w, o: False)
        monkeypatch.setattr(routing, "_offroad_is_promoted", lambda: promoted)
        body, failures = self._planned()
        assert body["variant"] == "weekend"
        assert (failures >= 1) is promoted

    def test_a_pending_weekend_plan_is_cancelled_whatever_the_own_plan_raises(
        self, settings, monkeypatch
    ):
        """P3-5."""
        from concurrent.futures import Future

        from core import parallel

        settings.ROUTER_PARALLEL_CALLS = 3
        pending = Future()
        monkeypatch.setattr(parallel, "submit", lambda *a: pending)

        def plan_alone(*a, **k):
            raise KeyError("a programming error")

        monkeypatch.setattr(routing, "_weekend_too", lambda *a: True)
        monkeypatch.setattr(routing, "_plan_alone", plan_alone)
        with pytest.raises(KeyError):
            self._planned()
        assert pending.cancelled()

    def test_the_weekend_plan_is_waited_for_a_bounded_time_after_the_own(
        self, settings, monkeypatch
    ):
        """P3-6: once the own route is ready, the weekend plan gets at most
        WEEKEND_WAIT_AFTER_OWN_S (or the own plan's time) more, not the whole budget."""
        import threading
        import time

        settings.ROUTER_PARALLEL_CALLS = 3
        hold = threading.Event()

        def plan_alone(points, preset, long_ride, started, dials, quick, candidates, slot=None):
            if dials.graph == "weekend":
                hold.wait(10)
            if slot is not None:
                slot["ranking"] = dials.graph or "own"
            return {"variant": dials.graph or "offroad"}

        monkeypatch.setattr(routing, "_weekend_too", lambda *a: True)
        monkeypatch.setattr(routing, "_plan_alone", plan_alone)
        monkeypatch.setattr(routing, "_weekend_wins", lambda w, o: True)
        monkeypatch.setattr(routing, "PLAN_BUDGET_S", 30)
        monkeypatch.setattr(routing, "WEEKEND_WAIT_AFTER_OWN_S", 0.3)
        began = time.monotonic()
        try:
            body, failures = self._planned()
        finally:
            hold.set()
        assert time.monotonic() - began < 5
        assert body["variant"] == "offroad"
        assert failures == 0

    def test_a_closure_round_the_own_route_alone_still_plans_twice(
        self, client, facility_segments, router, settings, monkeypatch
    ):
        """Hunt 3 (C3-6, T3-8): no closure round the points, one round the ride's own route
        (a loop, a target ride): the weekend plan is made after it."""
        settings.ROUTER_PARALLEL_CALLS = 1
        seen = []

        def near(points, *a):
            seen.append(len(points))
            # The rider's two points: none near; the route's line: one near.
            return len(points) > 2

        monkeypatch.setattr(routing, "weekend_closure_near", near)
        fake = router(standard_router())
        body = post(client, {**good_body("gravel"), "when": "weekend"}).json()
        assert _bases(fake) == {"offroad", "weekend"}
        assert body["variant"] in ("offroad", "weekend")
        assert seen[0] == 2 and any(n > 2 for n in seen[1:])
        # And none round the route either: planned once.
        monkeypatch.setattr(routing, "weekend_closure_near", lambda *a: False)
        fake = router(standard_router())
        post(client, {**good_body("gravel"), "when": "weekend"})
        assert _bases(fake) == {"offroad"}

    @pytest.mark.parametrize(
        ("points", "touched"),
        [
            # The start on a dirt trail.
            ([VERTICES[0], VERTICES[-1]], (frozenset({7}), frozenset())),
            # A loop's end, back at its start, on one.
            ([VERTICES[0], VERTICES[-1], VERTICES[0]], (frozenset(), frozenset(), frozenset({7}))),
        ],
    )
    def test_the_weekend_plan_is_given_up_where_the_start_is_on_a_dirt_trail(
        self, points, touched, facility_segments, router
    ):
        """PL3-6: the ride's own graph opens the trail the rider starts on; the weekend graph
        would snap the start to another way, so its plan is given up."""
        fake = router(standard_router())
        dials = routing.Dials(when="weekend", graph="weekend", trail_touched=touched)
        with pytest.raises(routing._GraphLeft):
            routing.plan([list(p) for p in points], "gravel", dials=dials)
        assert not fake.calls

    @pytest.mark.parametrize("won", ["weekend", "offroad"])
    def test_a_re_plans_way_ahead_is_planned_on_the_graph_that_won(self, won, monkeypatch):
        """P3-7: the second plan of a U-turn re-plan is made once, on the winner's graph."""
        asked = []

        def plan(points, preset, dials=None, **kw):
            asked.append(dials.graph)
            return {"variant": won, "distance_m": 1000.0}

        monkeypatch.setattr(routing, "plan", plan)
        monkeypatch.setattr(routing, "sets_off_back", lambda answer, heading: len(asked) == 1)
        routing._plan_onward(
            [[-77.05, 38.9], [-77.02, 38.9]],
            "gravel",
            dials=routing.Dials(when="weekend", heading=90.0, ride_replan=True),
        )
        assert asked == [None, won]
        # A first route from a fallback graph leaves the second plan as it was.
        asked.clear()
        won = "standard"
        routing._plan_onward(
            [[-77.05, 38.9], [-77.02, 38.9]],
            "gravel",
            dials=routing.Dials(when="weekend", heading=90.0, ride_replan=True),
        )
        assert asked == [None, None]
