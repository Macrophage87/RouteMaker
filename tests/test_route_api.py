"""POST /api/route: signed-out route planning, per the shared API contract.

The router is replaced by a fake at the one function that touches the network
(`core.routing._transport`), so these tests see exactly what the API would have
sent to Valhalla and control exactly what comes back. The segment table is real
(a live schema from the `segment_schemas` fixture), because the stress join is
a PostGIS query and a stand-in would test nothing about it. The transport
itself is tested against a real local HTTP server at the bottom.
"""

from __future__ import annotations

import http.server
import json
import logging
import math
import socket
import threading
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from approx_points import approx_points
from django.conf import settings
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from test_ratelimit import in_one_window

from core import api, ferries, presets, refine, route_hazards, routing, segment_info
from core import junctions as core_junctions
from routemaker import calm, flow, ridetime

# A route test plans a weekday ride unless it says otherwise: the weekend router
# is chosen by the day the suite runs on (conftest `weekday_clock`).
pytestmark = pytest.mark.usefixtures("weekday_clock")


db = pytest.mark.django_db(transaction=True)

ROUTE_PATH = "/api/route"
CONTRACT_KEYS = {
    "preset",
    "variant",
    "dirt_trails",
    "dirt_closed",
    "geometry",
    "distance_m",
    "duration_s",
    "climb_m",
    "descent_m",
    "junction_delay_s",
    "turns_at_m",
    # Additive, the ride's arrival times (2026-10-26): where along the line the time falls.
    "time_marks",
    "stress_m",
    "unrated_m",
    "unread_m",
    "attribution",
    # Additive, PUBLIC-DIALS (tests/test_route_dials.py).
    "facility_m",
    "stress_adjustments",
    # Additive, NO-BIKE-PATHS: the trip points the planner moved (the Zoo's).
    "moved_points",
    # Additive, v0.41.0: the points asked beside a last-resort sidewalk or at a building's front.
    "fronted_points",
    # Additive, 2026-10-29: a stop or the end on a road not open to the public.
    "point_notes",
    # Additive, circle parks: the walk to an end the bike route cannot reach.
    "walk_in",
    "dials",
    "hills_seek",
    "dirt_seek",
    "hills_avoid",
    # Additive, FOLLOWUP-HILLS-TOLERATE (OWNER-DECISIONS 242).
    "hills_tolerate",
    "leg_ends",
    # Additive, v0.7.0 "Go riding fixes" item 5: the destination's side of the street.
    "arrival_side",
    # Additive, round-2 audit D17: each leg's end's side of the street, for a stop's cue.
    "leg_arrival_sides",
    # Additive, FOLLOWUP-ROUTE-COLOURS (OWNER-DECISIONS item 81).
    "stress_spans",
    # Additive, FOLLOWUP-ELEVATION-CHART (OWNER-DECISIONS 322, 323, 328, 333): the elevation
    # profile, and on a Mass Ride its riders a minute and major junctions.
    "profile",
    # Additive, FOLLOWUP-INTERSECTIONS (OWNER-DECISIONS items 163-172):
    # the stressful junctions, the calm search and the detour.
    "intersections",
    # Additive, OWNER-DECISIONS items 233 and 234: a Mass Ride's groups of signalized crossings.
    "intersection_groups",
    "junctions_debug",
    # Debug: where the request's time went, only when it asks (`debug_timing`).
    "timing",
    # Additive, FOLLOWUP-MASSRIDE-MAP part 3 (OWNER-DECISIONS 325-327): approved rider-marked
    # hazards along a Mass Ride; null on other ride types.
    "mass_hazards",
    "mass_capacity",
    "road_hazards",
    "ferries",
    # Additive, v0.12.3: the rustic roads, byways and named bike routes it rides.
    "scenic_roads",
    # The rated and unrated mountain-bike trails it rides (2026-11-07), for the ribbon and line.
    "trail_levels",
    # The blazed trails it rides (2026-12-24), for the band beside the line.
    "trail_blazes",
    "steep_grades",
    # Additive, 2026-12-06: a plan asked with `ice` lists its steep descents and bridges.
    "ice",
    "winter_reports",
    "calm_search",
    "detour",
    # Additive, ROUTE-DESCRIPTION (OWNER-DECISIONS item 220): the route in words.
    "description",
    # Additive, OWNER-DECISIONS item 226: the same with short stretches merged.
    "description_overview",
    # Additive, FOLLOWUP-LONG-CALM (OWNER-DECISIONS 262-265): the route's effort-equivalent
    # distance, and at the top of the stress slider the others to choose from.
    "effort_m",
    "rank",
    "candidates",
    # Additive, OWNER-DECISIONS 266: a loop's way back against its way out.
    "loop",
    # Additive, docs/MTB-TOPO-PLAN.md slice 6: null except on a Mountain Bike plan.
    "mtb",
    # Additive, Easy MTB trails (2026-11-08): null except with the switch on.
    "easy_mtb",
    # Additive, FOLLOWUP-DEDODGE (OWNER-DECISIONS 272): side-street dodges found and removed.
    "dodges",
    # Additive, the red-crossing pass (hunt S5, 2026-11-08): null where it did not run.
    "red_crossings",
    # Additive, hunt 4 P4-1 (2026-11-09): Group Ride's and Fast's winding-trail round.
    "winding",
    "bends",
    # Additive, route-fitness review 2026-12-10: the fit round (`core.fit_round`).
    "fit_round",
    # Additive, residual review 2026-12-10: the steep round, Novice's round past a busy
    # stretch that cannot be walked, and the ride's own graph where the plan fell back.
    "steep_round",
    "start_cut",
    # Additive, round 9: the pass the start's rule weighed, taken or not.
    "start_pass",
    # Additive, round 10: the same for the pass near the end.
    "end_pass",
    # Additive, round 10: the trip with its walk-ins beside the ride's own totals.
    "door_to_door",
    "novice_round",
    "graph_fallback_from",
    # Additive, residual review 2026-12-10: what Fast weighed beside its own route.
    "fast_direct",
    # Additive, barriers (backlog 2026-11-12 item 12): every barrier on the line, and Cargo's
    # and Tandem's round off the impassable ones (null on other ride types).
    "barriers",
    "barrier_round",
    # Additive, FOLLOWUP-BIKESHARE (OWNER-DECISIONS 243-245): null except on a Bikeshare plan.
    "bikeshare",
    # Additive, FOLLOWUP-ISECT-AVOID (OWNER-DECISIONS 307-310, 335): the Avoid-rated
    # junctions passed, the notice, what the plan did and the way round.
    "avoid_junctions",
    "avoid_notice",
    # Additive, FOLLOWUP-WORKZONES: null where work zones are not running.
    "work_zones",
    "avoid_search",
    "avoid_alternate",
    "closure_through",
    # Additive, TRANSIT-ASSIST (v0.6.0): null except on the two transit ride types.
    "transit",
    # Additive, v0.7.0 Novice and Nervous: null except on that ride type.
    "novice",
    # R8 (2026-12-11): Trailmaxxing's flag for a heavy-traffic road kept (`core.held_busy`).
    "held_busy",
    # Additive, v0.18.0 Run: null except on a Run (core/run_plan.py).
    "run",
    # Additive, v0.7.0 "Faster routing": true only on a first route asked for with `quick`.
    "provisional",
    # Additive, v0.8.2: true only on the match of an opened file's line sent as `follow`.
    "follows_file",
    "follows_exactly",
    "against_traffic",
    # Additive, v0.9.1: the legs drawn in Plan's manual mode; null on a route with none.
    "drawn_legs",
}
STRESS_KEYS = {"1", "2", "3", "4", "5", "unknown"}

LAT = 38.9
# Five vertices along one parallel, equally spaced, so every stretch between two
# of them has the same ground length.
VERTICES = [(-77.05, LAT), (-77.04, LAT), (-77.035, LAT), (-77.03, LAT), (-77.02, LAT)]


def encode_polyline6(coordinates) -> str:
    out = []
    prev_lat = prev_lon = 0
    for lon, lat in coordinates:
        for value, prev in ((round(lat * 1e6), prev_lat), (round(lon * 1e6), prev_lon)):
            delta = value - prev
            delta = ~(delta << 1) if delta < 0 else delta << 1
            while delta >= 0x20:
                out.append(chr((0x20 | (delta & 0x1F)) + 63))
                delta >>= 5
            out.append(chr(delta + 63))
        prev_lat, prev_lon = round(lat * 1e6), round(lon * 1e6)
    return "".join(out)


def route_answer(legs) -> dict:
    """A Valhalla /route body. `legs` is [(vertices, length_km, elevations)]."""
    return {
        "trip": {
            "legs": [
                {
                    "shape": encode_polyline6(vertices),
                    "summary": {"length": length_km, "time": 100.0 * length_km},
                    "elevation": elevations,
                    "elevation_interval": 30,
                }
                for vertices, length_km, elevations in legs
            ],
            "summary": {
                "length": sum(length for _v, length, _e in legs),
                "time": 100.0 * sum(length for _v, length, _e in legs),
            },
            "units": "kilometers",
        }
    }


def trace_answer(vertices, edges) -> dict:
    """A Valhalla /trace_attributes body. `edges` is [(way_id, begin, end, km)]."""
    return {
        "units": "kilometers",
        "shape": encode_polyline6(vertices),
        "edges": [
            {"way_id": way, "begin_shape_index": b, "end_shape_index": e, "length": km}
            for way, b, e, km in edges
        ],
    }


class FakeRouter:
    """Records every call; answers from `answers[endpoint]` (a body, a list of
    bodies consumed in order, an exception to raise, or a function of the
    request's payload - for calls the router pool may make in any order)."""

    def __init__(self, answers: dict) -> None:
        self.answers = answers
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url: str, payload: dict, timeout: float) -> dict:
        self.calls.append((url, payload))
        endpoint = url.rsplit("/", 1)[1]
        answer = self.answers[endpoint]
        if isinstance(answer, list):
            answer = answer.pop(0)
        elif callable(answer) and not isinstance(answer, Exception):
            answer = answer(payload)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def endpoints(self) -> list[str]:
        return [url.rsplit("/", 1)[1] for url, _ in self.calls]


# One leg over all five vertices: way 101 (one segment, tier 3), way 202 (two
# segments: tier 1 on its first half, tier 4 on its second), way 303 (no
# segment row at all).
STANDARD_EDGES = [(101, 0, 1, 0.9), (202, 1, 3, 0.8), (303, 3, 4, 0.5)]
STANDARD_EXPECTED = {"1": 400.0, "2": 0.0, "3": 900.0, "4": 400.0, "5": 0.0, "unknown": 500.0}


def standard_router() -> FakeRouter:
    return FakeRouter(
        {
            "route": route_answer([(VERTICES, 2.2, [10.0, 20.0, 15.0, 30.0])]),
            "trace_attributes": trace_answer(VERTICES, STANDARD_EDGES),
        }
    )


@pytest.fixture
def segments(segment_schemas):
    live, _staging = segment_schemas
    rows = [
        (101, 0, 3, VERTICES[0:2]),
        (202, 0, 1, VERTICES[1:3]),
        (202, 1, 4, VERTICES[2:4]),
    ]
    with connection.cursor() as cursor:
        for way, ordinal, tier, line in rows:
            wkt = "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in line) + ")"
            cursor.execute(
                f"INSERT INTO {live}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule) VALUES (%s, %s, ST_GeomFromText(%s, 4326), %s, 'test')",
                [way, ordinal, wkt, tier],
            )
    return live


@pytest.fixture
def router(monkeypatch, settings):
    # Router calls in turn here: a FakeRouter list answers in the order it is asked, and the
    # pool (core.parallel) would ask in any order. tests/test_faster_routing.py covers the pool.
    settings.ROUTER_PARALLEL_CALLS = 1

    def install(fake: FakeRouter) -> FakeRouter:
        monkeypatch.setattr(routing, "_transport", fake)
        return fake

    return install


def post(client, body, content_type: str = "application/json", **extra):
    data = body if isinstance(body, (str, bytes)) else json.dumps(body)
    return client.post(ROUTE_PATH, data=data, content_type=content_type, **extra)


def as_sent(options: dict, *, later: bool = False) -> dict:
    """A bicycle costing as a search for a way is sent it: a boarding's wait on it, and, `later`
    than a plan's first route that rode no ferry, none at all (tests/test_ferries.py)."""
    none = {"exclude_ferries": True} if later else {}
    return {"bicycle": {"ferry_cost": ferries.WAIT_S, **none, **options["bicycle"]}}


def goat_road_costing(speed_kmh: float | None = None) -> dict:
    """The costing of the hill seek's plain road route on a Mountain Goat plan
    (`routing._road_asker`): Road Bike's, at the plan's pace (the rider's `speed_kmh`, else
    Mountain Goat's own planning speed) and at least the plan's turn penalty."""
    own = presets.costing("mountain-goat")["bicycle"]
    road = presets.costing(presets.ROAD_BIKE)
    road["bicycle"]["cycling_speed"] = speed_kmh or presets.planning_speed_kmh({"bicycle": own})
    road["bicycle"]["maneuver_penalty"] = max(
        road["bicycle"]["maneuver_penalty"], own["maneuver_penalty"]
    )
    return road


def good_body(preset: str = "default") -> dict:
    # Rebalance Ride takes the start alone (Stephen, 2026-11-07).
    if preset == "rebalance":
        return {"points": [list(VERTICES[0])], "preset": preset}
    return {"points": [list(VERTICES[0]), list(VERTICES[-1])], "preset": preset}


@db
class TestAnswer:
    def test_a_route_carries_every_contract_field(self, client, segments, router) -> None:
        router(standard_router())
        response = post(client, good_body())
        assert response.status_code == 200
        body = response.json()
        assert set(body) == CONTRACT_KEYS
        assert set(body["stress_m"]) == STRESS_KEYS
        assert body["geometry"]["type"] == "LineString"
        assert body["preset"] == "default"
        assert body["variant"] == presets.variant_for_ride("default", routing.default_when())

    def test_the_time_marks_run_from_the_start_to_the_routes_whole_time(
        self, client, segments, router
    ) -> None:
        """The ride's arrival times (2026-10-26, "make sure intersection waits are considered
        too"): the marks go from the start to the end, the router's time and the junctions'
        waits together, never falling (`routemaker.time_marks`)."""
        router(standard_router())
        body = post(client, good_body()).json()
        marks = body["time_marks"]
        assert marks[0] == [0.0, 0.0] and marks[-1][0] == 1.0
        assert all(a[0] <= b[0] and a[1] <= b[1] for a, b in zip(marks, marks[1:], strict=False))
        assert marks[-1][1] == pytest.approx(body["duration_s"], abs=0.2)

    def test_a_known_hazard_ridden_is_marked_and_said(self, client, segments, router) -> None:
        """v0.10.0 (the owner, 2026-10-19: "You only need to show it if it's routed on"): a
        hazard on a way the route rides is in `road_hazards` and in the directions."""
        router(standard_router())
        with connection.cursor() as cursor:
            cursor.execute(f"UPDATE {segments}.segment SET hazard = 'rails' WHERE osm_way_id = 101")
        body = post(client, good_body()).json()
        assert [h["kinds"] for h in body["road_hazards"]] == [["rails"]]
        assert body["road_hazards"][0]["text"].startswith("Rails in the road on ")
        said = [e for e in body["description"] if e["kind"] == "hazard"]
        assert len(said) == 1 and said[0]["text"] == body["road_hazards"][0]["text"]

    def test_a_scenic_road_ridden_is_listed(self, client, segments, router) -> None:
        """v0.12.3 (the owner, 2026-10-25: "The goal would be for a new user to be able to
        make routes like this"): a rustic road the route rides is in `scenic_roads`."""
        router(standard_router())
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {segments}.segment SET scenic = 'Rustic Road (Montgomery County)'"
                " WHERE osm_way_id = 101"
            )
        body = post(client, good_body()).json()
        assert [s["designation"] for s in body["scenic_roads"]] == [
            "Rustic Road (Montgomery County)"
        ]
        assert body["scenic_roads"][0]["to_m"] > body["scenic_roads"][0]["from_m"]

    def test_a_plan_for_ice_says_its_level_and_lists_its_spots(
        self, client, segments, router
    ) -> None:
        """The owner, 2026-12-06: "the route is adjusted for possible ice", "That penalty will
        change by probability of winter weather": a plan asked with `ice` answers with the level
        it was planned at and the steep descents and bridges still on it."""
        router(standard_router())
        assert post(client, {**good_body(), "ice": "slight"}).json()["ice"]["level"] == "slight"
        body = post(client, {**good_body(), "ice": "likely"}).json()
        assert body["ice"]["level"] == "likely"
        assert isinstance(body["ice"]["spots"], list)
        assert all(spot["kind"] in ("descent", "bridge") for spot in body["ice"]["spots"])
        # Snow on the ground is priced from "likely" up (2026-12-10): the metres that paid it,
        # by who clears the way; null below that, and on Mountain Bike (fat bikes ride snow).
        assert set(body["ice"]["snow_m"]) == {"unpaved", "trail", "side"}
        assert post(client, {**good_body(), "ice": "possible"}).json()["ice"]["snow_m"] is None
        fat = post(client, {**good_body(), "ice": "likely", "preset": "mountain-bike"}).json()
        assert fat["ice"]["snow_m"] is None
        # The ride type's multiple of the snow price, by tire (2026-12-11): 2 on narrow tires.
        assert body["ice"]["snow_scale"] == 1.0 and fat["ice"]["snow_scale"] is None
        slicks = post(client, {**good_body(), "ice": "likely", "preset": "road-bike"}).json()
        assert slicks["ice"]["snow_scale"] == 2.0

    def test_a_plan_for_ice_the_search_does_not_read_asks_the_router_to_price_its_descents(
        self, client, segments, router, monkeypatch
    ) -> None:
        """The owner, 2026-12-06: "Why wouldn't we just put the penalties in with all
        formats?": past the search's span the router is asked again with the route's steep
        descent dearer (`refine.refine_ice`), and its flatter answer is the route."""
        steep = route_answer([(VERTICES, 2.2, [90.0, 80.0, 70.0, 60.0, 50.0, 40.0])])
        # Another line (a vertex nudged), so it is read as a route of its own.
        other = [VERTICES[0], VERTICES[1], (-77.035, LAT + 0.0002), VERTICES[3], VERTICES[4]]
        flat = route_answer([(other, 2.3, [10.0, 10.0, 10.0, 10.0])])
        fake = router(
            FakeRouter(
                {
                    "route": lambda payload: flat if "linear_cost_factors" in payload else steep,
                    "trace_attributes": trace_answer(VERTICES, STANDARD_EDGES),
                }
            )
        )
        monkeypatch.setattr(routing, "_refine_limit", lambda *_a, **_k: "span")
        body = post(client, {**good_body(), "ice": "likely"}).json()
        asked = [p for url, p in fake.calls if "linear_cost_factors" in p]
        assert len(asked) == 1 and "alternates" not in asked[0]
        assert all(line["factor"] > 1 and line["shape"] for line in asked[0]["linear_cost_factors"])
        assert body["distance_m"] == pytest.approx(2300.0)
        assert [s for s in body["ice"]["spots"] if s["kind"] == "descent"] == []

    def test_a_way_round_the_ice_that_is_not_worth_its_length_is_not_taken_nor_one_refused(
        self, client, segments, router, monkeypatch
    ) -> None:
        steep = route_answer([(VERTICES, 2.2, [90.0, 80.0, 70.0, 60.0, 50.0, 40.0])])
        other = [VERTICES[0], VERTICES[1], (-77.035, LAT + 0.0002), VERTICES[3], VERTICES[4]]
        far = route_answer([(other, 40.0, [10.0, 10.0, 10.0, 10.0])])
        monkeypatch.setattr(routing, "_refine_limit", lambda *_a, **_k: "span")
        for priced in (far, routing.RouterRefused(400, 233, "Failed to edge walk")):

            def answer(payload, priced=priced):
                changed = "linear_cost_factors" in payload or "exclude_locations" in payload
                return priced if changed else steep

            router(
                FakeRouter(
                    {
                        "route": answer,
                        "trace_attributes": trace_answer(VERTICES, STANDARD_EDGES),
                    }
                )
            )
            body = post(client, {**good_body(), "ice": "likely"}).json()
            assert body["distance_m"] == pytest.approx(2200.0)
            assert [s["kind"] for s in body["ice"]["spots"]] == ["descent"]

    def test_a_climb_search_planned_for_ice_keeps_its_climb(
        self, client, segments, router, monkeypatch
    ) -> None:
        """The review of PR #1548: the ice pass does not run on a climb search."""
        from core import refine

        def never(*_a, **_k):
            raise AssertionError("the ice pass ran on a climb search")

        monkeypatch.setattr(refine, "refine_ice", never)
        monkeypatch.setattr(routing, "_refine_limit", lambda *_a, **_k: "seeking")
        router(standard_router())
        assert post(client, {**good_body(), "ice": "likely"}).status_code == 200

    def test_a_mass_ride_planned_for_ice_is_warned_of_its_spots(
        self, client, segments, router
    ) -> None:
        """The owner, 2026-12-06: "mass rides should at least get warnings"."""
        steep = route_answer([(VERTICES, 2.2, [90.0, 80.0, 70.0, 60.0, 50.0, 40.0])])
        router(
            FakeRouter({"route": steep, "trace_attributes": trace_answer(VERTICES, STANDARD_EDGES)})
        )
        body = post(client, {**good_body("mass-ride"), "ice": "expected"}).json()
        assert body["ice"]["level"] == "expected"
        # Its own rules chose the route, not the ice: the card says "not adjusted" (2026-12-09).
        assert body["ice"]["applied"] is False
        assert [s["kind"] for s in body["ice"]["spots"]] == ["descent"]

    def test_a_mass_ride_prices_the_ice_where_it_has_routes_to_choose_from(
        self, client, segments, router
    ) -> None:
        """The all-types panel of 2026-12-10 (B6): a Mass Ride priced no ice at all. Its
        capacity choice among the router's routes now counts the plan's ice price, and the
        card says the route is adjusted."""
        steep = route_answer([(VERTICES, 2.2, [90.0, 80.0, 70.0, 60.0, 50.0, 40.0])])
        # Another line (a vertex nudged), so it is read as a route of its own.
        other = [VERTICES[0], VERTICES[1], (-77.035, LAT + 0.0002), VERTICES[3], VERTICES[4]]
        flat = route_answer([(other, 2.3, [10.0, 10.0, 10.0, 10.0])])
        router(
            FakeRouter(
                {
                    "route": {**steep, "alternates": [flat]},
                    "trace_attributes": trace_answer(VERTICES, STANDARD_EDGES),
                }
            )
        )
        body = post(client, {**good_body("mass-ride"), "ice": "expected"}).json()
        assert body["distance_m"] == pytest.approx(2300.0)
        assert body["ice"]["applied"] is True
        assert [s for s in body["ice"]["spots"] if s["kind"] == "descent"] == []

    def test_a_plan_not_asked_for_ice_has_none(self, client, segments, router) -> None:
        router(standard_router())
        assert post(client, good_body()).json()["ice"] is None

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_a_plan_for_ice_asks_the_router_for_other_routes(
        self, client, segments, router
    ) -> None:
        """The review of PR #1541: the Default ride asked the router for one route, so the ice
        price had nothing to choose between. Asked with `ice` it asks for alternatives; not
        asked, it does not."""
        fake = router(standard_router())
        post(client, good_body())
        assert all("alternates" not in p for _u, p in fake.calls)
        fake.calls.clear()
        post(client, {**good_body(), "ice": "likely"})
        assert any("alternates" in p for u, p in fake.calls if u.endswith("/route"))

    def test_riders_reports_on_the_route_read_a_level_and_are_listed_on_a_plan_for_ice(
        self, client, segments, router
    ) -> None:
        """The owner, 2026-12-06: "put a winter weather reporting tool on the route, current
        and historic data should be factored in"."""
        from core import winter_reports

        router(standard_router())
        first = post(client, good_body()).json()
        assert first["winter_reports"] is None
        line = first["geometry"]["coordinates"]
        lon, lat = line[len(line) // 2]
        winter_reports.record(lon, lat, 3)
        assert post(client, good_body()).json()["winter_reports"] == "likely"
        body = post(client, {**good_body(), "ice": "likely"}).json()
        reports = [s for s in body["ice"]["spots"] if s["kind"] == "report"]
        assert [(s["level"], s["days_ago"]) for s in reports] == [(3, 0)]

    def test_an_ice_level_the_api_does_not_know_is_refused(self, client, segments, router) -> None:
        router(standard_router())
        assert post(client, {**good_body(), "ice": "certain"}).status_code == 400

    def test_no_hazard_no_mark(self, client, segments, router) -> None:
        router(standard_router())
        body = post(client, good_body()).json()
        assert body["road_hazards"] == []
        assert body["scenic_roads"] == []
        assert not [e for e in body["description"] if e["kind"] == "hazard"]

    def test_the_destination_side_is_the_routers_destination_maneuver(
        self, client, segments, router
    ) -> None:
        """v0.7.0 "Go riding fixes" item 5: the route asks for maneuvers (no narrative), and the
        last leg's destination maneuver (type 5 right, 6 left) is `arrival_side`; with none,
        the destination's `side_of_street`; with neither, null."""
        fake = router(standard_router())
        fake.answers["route"]["trip"]["legs"][-1]["maneuvers"] = [{"type": 1}, {"type": 6}]
        body = post(client, good_body()).json()
        assert body["arrival_side"] == "left"
        route_calls = [p for url, p in fake.calls if url.endswith("/route")]
        assert route_calls and route_calls[0]["directions_type"] == "maneuvers"

        fake = router(standard_router())
        fake.answers["route"]["trip"]["locations"] = [{}, {"side_of_street": "right"}]
        assert post(client, good_body()).json()["arrival_side"] == "right"

        router(standard_router())
        assert post(client, good_body()).json()["arrival_side"] is None

    def test_the_arrival_side_reads_only_a_stated_side(self) -> None:
        assert routing.arrival_side_of({"legs": [{"maneuvers": [{"type": 5}]}]}) == "right"
        assert routing.arrival_side_of({"legs": [{"maneuvers": [{"type": 4}]}]}) is None
        assert routing.arrival_side_of({"legs": []}) is None
        assert routing.arrival_side_of({"locations": [{"side_of_street": "none"}]}) is None
        assert routing.arrival_side_of({"legs": "nonsense"}) is None

    def test_the_route_is_coloured_by_stretch_in_route_order(self, client, segments, router):
        """OWNER-DECISIONS item 81: "Could we also get a color on the route for
        what LTS it is?" Way 101 (tier 3), way 202's two segments (tier 1, then
        tier 4), way 303 with no segment row (unknown), in the order ridden."""
        router(standard_router())
        body = post(client, good_body()).json()
        assert body["stress_spans"] == [
            {
                "from_m": 0,
                "to_m": 900,
                "tier": 3,
                "facility": "none",
                "unpaved": None,
                "rough": None,
                "rpm": None,
                "outside_dc": None,
                "half": None,
                "sidewalk": None,
            },
            {
                "from_m": 900,
                "to_m": 1300,
                "tier": 1,
                "facility": "none",
                "unpaved": None,
                "rough": None,
                "rpm": None,
                "outside_dc": None,
                "half": None,
                "sidewalk": None,
            },
            {
                "from_m": 1300,
                "to_m": 1700,
                "tier": 4,
                "facility": "none",
                "unpaved": None,
                "rough": None,
                "rpm": None,
                "outside_dc": None,
                "half": None,
                "sidewalk": None,
            },
            {
                "from_m": 1700,
                "to_m": 2200,
                "tier": None,
                "facility": None,
                "unpaved": None,
                "rough": None,
                "rpm": None,
                "outside_dc": None,
                "half": None,
                "sidewalk": None,
            },
        ]
        # The sections agree with the totals.
        by_tier = {}
        for span in body["stress_spans"]:
            key = str(span["tier"]) if span["tier"] else "unknown"
            by_tier[key] = by_tier.get(key, 0) + span["to_m"] - span["from_m"]
        assert by_tier == {k: v for k, v in body["stress_m"].items() if v}

    def test_a_route_reversed_is_coloured_reversed(self, client, segments, router):
        """Route order, not table order: the same edges ridden the other way."""
        vertices = list(reversed(VERTICES))
        edges = [(303, 0, 1, 0.5), (202, 1, 3, 0.8), (101, 3, 4, 0.9)]
        router(
            FakeRouter(
                {
                    "route": route_answer([(vertices, 2.2, [1.0])]),
                    "trace_attributes": trace_answer(vertices, edges),
                }
            )
        )
        spans = post(client, good_body()).json()["stress_spans"]
        assert [s["tier"] for s in spans] == [None, 4, 1, 3]
        assert spans[-1]["to_m"] == 2200

    def test_the_geometry_is_lon_lat(self, client, segments, router) -> None:
        router(standard_router())
        coordinates = post(client, good_body()).json()["geometry"]["coordinates"]
        assert coordinates == [list(v) for v in VERTICES]

    def test_distance_and_duration_are_the_routers_in_metres_and_seconds(
        self, client, segments, router
    ) -> None:
        router(standard_router())
        body = post(client, good_body()).json()
        assert body["distance_m"] == pytest.approx(2200.0)
        assert body["duration_s"] == pytest.approx(220.0)

    def test_climb_and_descent_use_the_hysteresis_definition(
        self, client, segments, router
    ) -> None:
        """10 -> 20 -> 15 -> 30: gain 10 then 15 from the dip's bottom; the one
        descent, 5 m, clears the 3 m hysteresis."""
        router(standard_router())
        body = post(client, good_body()).json()
        assert body["climb_m"] == pytest.approx(25.0)
        assert body["descent_m"] == pytest.approx(5.0)

    def test_the_profile_is_the_routers_elevation_samples_with_grades_and_no_riders(
        self, client, segments, router
    ) -> None:
        """OWNER-DECISIONS 322, 323: the chart's data is the router's per-leg elevation
        (every ELEVATION_INTERVAL_M), where each sample is along the route, and the
        grade there. Off a Mass Ride there are no riders a minute or crossings."""
        router(standard_router())
        profile = post(client, good_body()).json()["profile"]
        assert profile["interval_m"] == routing.ELEVATION_INTERVAL_M
        assert profile["m"] == [0, 30, 60, 90]
        assert profile["elevation_m"] == [10.0, 20.0, 15.0, 30.0]
        assert len(profile["grade_pct"]) == 4
        # Read across the samples either side (here all four, 90 m): (30 - 10) / 90.
        assert profile["grade_pct"][1] == pytest.approx((30.0 - 10.0) / 90 * 100, abs=0.1)
        assert profile["riders_per_min"] is None
        assert profile["flow"] is None and profile["crossings"] is None

    def test_off_a_mass_ride_the_profile_has_the_rolling_stress_score(
        self, client, segments, router
    ) -> None:
        """OWNER-DECISIONS 460.12, 461d: calm miles per mile at each sample, priced at the
        ride's own slider position (here Default: the bands, read from representative roads, are
        2.01 and 11.26), and a Mass Ride has none (it keeps its riders chart)."""
        router(standard_router())
        profile = post(client, good_body()).json()["profile"]
        score = profile["calm"]
        assert len(score["ratio"]) == len(profile["m"])
        assert all(r is not None and r > 0 for r in score["ratio"])
        assert score["window_m"] == round(calm.WINDOW_M)
        assert score["bands"] == pytest.approx([2.01, 11.26], abs=0.02)
        assert score["junctions_counted"] is True and score["estimate"] is True
        assert score["rated_m"] > 0 and score["total_calm_m"] >= score["rated_m"] * 0.5
        mass = post(client, good_body("mass-ride")).json()["profile"]
        assert mass["calm"] is None

    def test_the_rolling_score_follows_the_slider(self, client, segments, router) -> None:
        """At the top of the slider the worth rule's exchange prices each tier (6, 11, 16)
        and the busiest calm road its own cost, so the bands are 3.6 and 8.5."""
        router(standard_router())
        profile = post(client, {**good_body(), "stress": 100}).json()["profile"]
        assert profile["calm"]["bands"] == [3.6, 8.5]
        # Test strength review, survivor 1: priced at the dial, not the preset's start.
        group = calm.Pricing(use_roads=presets.use_roads_for(40))
        at40 = post(client, {**good_body(), "stress": 40}).json()["profile"]["calm"]
        assert at40["bands"] == pytest.approx(list(calm.bands(group)), abs=0.01)

    def test_junctions_not_read_are_not_counted_in_the_score(
        self, client, segments, router, monkeypatch
    ) -> None:
        router(standard_router())
        monkeypatch.setattr(routing, "_events", lambda *_args: None)
        score = post(client, good_body()).json()["profile"]["calm"]
        assert score["junctions_counted"] is False and score["points"] == []

    def test_a_route_with_no_elevation_has_a_null_profile(self, client, segments, router) -> None:
        answers = standard_router()
        answers.answers["route"] = route_answer([(VERTICES, 2.2, [])])
        router(answers)
        response = post(client, good_body())
        assert response.status_code == 200
        assert response.json()["profile"] is None

    def test_a_mass_ride_has_riders_a_minute_that_a_climb_lowers(
        self, client, segments, router
    ) -> None:
        """OWNER-DECISIONS 328: the flow model is grade-adjusted. Level, a street whose
        Mass Ride width (`mass_usable_width_m`, the column the capacity map colours by) is
        6.7 m carries about 198 riders a minute; a 6% climb of 300 m carries fewer, and the
        climb's row says by how much. The column wins over the lanes' estimate (three lanes
        a direction here would be 298): the chart and the map agree (394, 404)."""
        heights = [10.0] * 6 + [10.0 + 1.8 * i for i in range(1, 11)] + [28.0] * 4
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {segments}.segment SET mass_usable_width_m = 6.7, road_lanes = 3"
            )
        answers = standard_router()
        answers.answers["route"] = route_answer([(VERTICES, 2.2, heights)])
        router(answers)
        response = post(client, good_body("mass-ride"))
        assert response.status_code == 200
        profile = response.json()["profile"]
        assert len(profile["riders_per_min"]) == len(profile["m"]) == len(heights)
        assert profile["riders_per_min"][0] == 198
        known = [r for r in profile["riders_per_min"] if r is not None]
        assert min(known) < 198
        assert profile["flow"]["narrowest_riders_per_min"] == min(known)
        assert profile["flow"]["typical_riders_per_min"] == 198
        assert profile["climbs"] and profile["climbs"][0]["capacity_drop_pct"] > 20
        assert profile["climbs"][0]["min_riders_per_min"] == min(known)
        assert isinstance(profile["crossings"], list)

    def test_a_mass_ride_whose_junctions_were_not_read_says_not_checked_end_to_end(
        self, client, segments, router, monkeypatch
    ) -> None:
        """Mutation re-review SHOULD-FIX 1: junctions not read (a failed or late read) reach
        the chart as `crossings: null`, never as `[]` ("none")."""
        router(standard_router())
        monkeypatch.setattr(routing, "_events", lambda *_args: None)
        profile = post(client, good_body("mass-ride")).json()["profile"]
        assert profile["crossings"] is None
        assert profile["crossings_complete"] is None

    def test_an_over_budget_mass_ride_says_its_junctions_were_not_checked(
        self, client, segments, router, monkeypatch, settings
    ) -> None:
        """Over budget the joins are skipped: the chart says "not checked"."""
        router(standard_router())
        clock = iter(range(0, 10_000, 30))
        monkeypatch.setattr(routing, "clock", lambda: float(next(clock)))
        # Each read of the clock moves it: the calls are made in turn (`core.parallel`).
        settings.ROUTER_PARALLEL_CALLS = 1
        response = post(client, good_body("mass-ride"))
        assert response.status_code == 200
        profile = response.json()["profile"]
        assert profile is not None and profile["crossings"] is None

    def test_a_mass_ride_whose_events_come_as_a_plain_list_lists_its_flagged_junctions(
        self, client, segments, router, monkeypatch
    ) -> None:
        """Events without majors beside them: the flagged ones stand in, said as possibly
        incomplete (correctness re-review R3, mutation re-review SHOULD-FIX 1)."""
        router(standard_router())
        full = post(client, good_body("mass-ride")).json()["profile"]
        assert full["crossings_complete"] is True
        original = routing._events
        monkeypatch.setattr(routing, "_events", lambda *args: list(original(*args) or []))
        profile = post(client, good_body("mass-ride")).json()["profile"]
        assert isinstance(profile["crossings"], list)
        assert profile["crossings"] == [c for c in full["crossings"] if c["kind"] == "flagged"]
        assert profile["crossings_complete"] is False

    def test_a_mass_ride_whose_majors_could_not_be_found_says_its_list_may_be_incomplete(
        self, client, segments, router, monkeypatch
    ) -> None:
        """Mutation r4 SHOULD-FIX 1 (CC02): `major_crossings` failing inside `plan()` keeps
        the flagged junctions, sent as `crossings_complete: false`, so the chart never says
        "No major intersections ahead" from a flagged-only list."""
        router(standard_router())
        full = post(client, good_body("mass-ride")).json()["profile"]
        assert full["crossings_complete"] is True

        def broken(*_args):
            raise RuntimeError("boom")

        monkeypatch.setattr(core_junctions, "major_crossings", broken)
        response = post(client, good_body("mass-ride"))
        assert response.status_code == 200
        profile = response.json()["profile"]
        assert isinstance(profile["crossings"], list)
        assert profile["crossings"] == [c for c in full["crossings"] if c["kind"] == "flagged"]
        assert profile["crossings_complete"] is False

    def test_on_an_older_table_a_mass_rides_width_comes_from_the_segments_lanes(
        self, client, segments, router, monkeypatch
    ) -> None:
        """Mutation review, finding 4: on a table built before `mass_usable_width_m`, the
        estimate's `road_lanes` reach the width end to end. Way 101 is a 2-lane one-way
        (6.7 m: 198 a minute; one lane a direction would be 99), way 202 a street of 2 lanes
        a direction, two-way: its own side only (OWNER-DECISIONS 406), 6.7 m, 198 (it was
        13.4 m, 396, before the rebuild bundle), and way 303 has no segment row (not known).
        Level all the way, so no grade factor."""
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {segments}.segment DROP COLUMN mass_usable_width_m")
        segment_info.forget_columns()
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {segments}.segment SET road_lanes = 2, road_oneway = true"
                " WHERE osm_way_id = 101"
            )
            cursor.execute(
                f"UPDATE {segments}.segment SET road_lanes = 2, road_oneway = false"
                " WHERE osm_way_id = 202"
            )
        answers = standard_router()
        answers.answers["route"] = route_answer([(VERTICES, 2.2, [10.0] * 75)])
        router(answers)
        response = post(client, good_body("mass-ride"))
        assert response.status_code == 200
        profile = response.json()["profile"]
        at = dict(zip(profile["m"], profile["riders_per_min"], strict=True))
        assert at[450] == 198
        assert at[1290] == 198
        assert at[2010] is None
        assert profile["unchecked"] == [] and profile["avoid"] == []

    def test_nothing_about_the_request_needs_or_makes_a_session(
        self, client, segments, router
    ) -> None:
        """Owner decision of 2026-09-26: planning works signed out, and a
        signed-out plan is not saved."""
        router(standard_router())
        response = post(client, good_body())
        assert response.status_code == 200
        assert settings.SESSION_COOKIE_NAME not in response.cookies

    def test_the_answer_carries_the_public_tier_attribution(self, client, segments, router) -> None:
        router(standard_router())
        credits = " | ".join(post(client, good_body()).json()["attribution"])
        assert "OpenStreetMap" in credits and "ODbL" in credits
        assert "CC BY 4.0" in credits
        assert "VDOT" in credits

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_multi_leg_geometry_is_one_line_with_no_repeated_joint(
        self, client, segments, router
    ) -> None:
        first, second = VERTICES[:3], VERTICES[2:]
        router(
            FakeRouter(
                {
                    "route": route_answer([(first, 1.0, [1.0]), (second, 1.0, [1.0])]),
                    "trace_attributes": [
                        trace_answer(first, [(101, 0, 2, 1.0)]),
                        trace_answer(second, [(303, 0, 2, 1.0)]),
                    ],
                }
            )
        )
        body = {"points": [list(VERTICES[0]), list(VERTICES[2]), list(VERTICES[4])]}
        answer = post(client, {**body, "preset": "default"}).json()
        assert answer["geometry"]["coordinates"] == [list(v) for v in VERTICES]

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_leg_ends_mark_where_each_leg_finishes_in_the_line(
        self, client, segments, router
    ) -> None:
        """The front end inserts a via dragged off the line into the leg that
        was grabbed; the leg boundaries are the router's, not a guess."""
        legs = [VERTICES[:2], VERTICES[1:4], VERTICES[3:]]
        router(
            FakeRouter(
                {
                    "route": route_answer([(leg, 1.0, [1.0]) for leg in legs]),
                    "trace_attributes": [trace_answer(leg, [(101, 0, 1, 1.0)]) for leg in legs],
                }
            )
        )
        body = {"points": [list(VERTICES[i]) for i in (0, 1, 3, 4)], "preset": "default"}
        answer = post(client, body).json()
        coordinates = answer["geometry"]["coordinates"]
        ends = answer["leg_ends"]
        assert len(ends) == len(body["points"]) - 1
        assert ends == sorted(ends)
        assert ends[-1] == len(coordinates) - 1
        for end, leg in zip(ends, legs, strict=True):
            assert coordinates[end] == list(leg[-1])

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_each_leg_says_its_ends_side_of_the_street(self, client, segments, router) -> None:
        """Round-2 audit D17: every rider point is a break, so every leg ends with its own
        destination maneuver; its side goes out one per leg as `leg_ends`, null where the
        router says none (type 4)."""
        legs = [VERTICES[:2], VERTICES[1:4], VERTICES[3:]]
        answer = route_answer([(leg, 1.0, [1.0]) for leg in legs])
        for leg, last in zip(answer["trip"]["legs"], (6, 4, 5), strict=True):
            leg["maneuvers"] = [{"type": 1}, {"type": last}]
        router(
            FakeRouter(
                {
                    "route": answer,
                    "trace_attributes": [trace_answer(leg, [(101, 0, 1, 1.0)]) for leg in legs],
                }
            )
        )
        body = {"points": [list(VERTICES[i]) for i in (0, 1, 3, 4)], "preset": "default"}
        answer = post(client, body).json()
        assert answer["leg_arrival_sides"] == ["left", None, "right"]
        assert len(answer["leg_arrival_sides"]) == len(answer["leg_ends"])
        assert answer["arrival_side"] == "right"
        assert routing.leg_arrival_side({"maneuvers": [{"type": 4}]}) is None
        assert routing.leg_arrival_side({}) is None
        assert routing.leg_arrival_side({"maneuvers": "nonsense"}) is None

    def test_a_one_leg_route_ends_its_leg_at_the_last_vertex(
        self, client, segments, router
    ) -> None:
        router(standard_router())
        answer = post(client, good_body()).json()
        assert answer["leg_ends"] == [len(answer["geometry"]["coordinates"]) - 1]


@db
class TestStressBreakdown:
    def test_each_tier_gets_the_metres_ridden_on_it(self, client, segments, router) -> None:
        router(standard_router())
        stress = post(client, good_body()).json()["stress_m"]
        assert stress == pytest.approx(STANDARD_EXPECTED, abs=0.2)

    def test_the_breakdown_accounts_for_the_whole_trace(self, client, segments, router) -> None:
        router(standard_router())
        stress = post(client, good_body()).json()["stress_m"]
        assert sum(stress.values()) == pytest.approx(1000 * sum(e[3] for e in STANDARD_EDGES))

    def test_an_out_and_back_counts_both_traversals(self, client, segments, router) -> None:
        """PLAN, Preprocessing pipeline: the join is per traversal instance, so
        riding a way twice reports twice its length."""
        there_and_back = [VERTICES[0], VERTICES[1], VERTICES[0]]
        router(
            FakeRouter(
                {
                    "route": route_answer([(there_and_back, 1.8, [1.0])]),
                    "trace_attributes": trace_answer(
                        there_and_back, [(101, 0, 1, 0.9), (101, 1, 2, 0.9)]
                    ),
                }
            )
        )
        body = {"points": [list(VERTICES[0]), list(VERTICES[1]), list(VERTICES[0])]}
        stress = post(client, {**body, "preset": "default"}).json()["stress_m"]
        assert stress["3"] == pytest.approx(1800.0, abs=0.2)

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_a_trace_the_router_refuses_to_edge_walk_falls_back_to_map_snap(
        self, client, segments, router
    ) -> None:
        fake = router(
            FakeRouter(
                {
                    "route": route_answer([(VERTICES, 2.2, [1.0])]),
                    "trace_attributes": [
                        routing.RouterRefused(400, 443, "no edge walk"),
                        trace_answer(VERTICES, STANDARD_EDGES),
                    ],
                }
            )
        )
        stress = post(client, good_body()).json()["stress_m"]
        matches = [
            (p["shape_match"], p.get("trace_options"))
            for url, p in fake.calls
            if url.endswith("trace_attributes")
        ]
        # Audit round 3, S29: the map snap looks 10 m round the router's own line, not 50;
        # and it matches every point of it, so no corner is cut over its crosswalks (2026-12-05).
        assert matches == [
            ("edge_walk", None),
            ("map_snap", {"search_radius": 10, "interpolation_distance": 0}),
        ]
        assert stress == pytest.approx(STANDARD_EXPECTED, abs=0.2)

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_a_close_map_snap_refused_is_asked_again_plainly(
        self, client, segments, router
    ) -> None:
        # Audit round 3, S29: a leg the 10 m snap cannot match keeps its stress by the
        # router's default radius, as before.
        fake = router(
            FakeRouter(
                {
                    "route": route_answer([(VERTICES, 2.2, [1.0])]),
                    "trace_attributes": [
                        routing.RouterRefused(400, 443, "no edge walk"),
                        routing.RouterRefused(400, 444, "no match within 10 m"),
                        trace_answer(VERTICES, STANDARD_EDGES),
                    ],
                }
            )
        )
        stress = post(client, good_body()).json()["stress_m"]
        matches = [
            (p["shape_match"], p.get("trace_options"))
            for url, p in fake.calls
            if url.endswith("trace_attributes")
        ]
        assert matches == [
            ("edge_walk", None),
            ("map_snap", {"search_radius": 10, "interpolation_distance": 0}),
            ("map_snap", {"interpolation_distance": 0}),
        ]
        assert stress == pytest.approx(STANDARD_EXPECTED, abs=0.2)

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_a_leg_that_cannot_be_traced_is_unknown_not_guessed(
        self, client, segments, router
    ) -> None:
        # Audit round 3, S29: three refusals now, the close map snap and the plain one.
        router(
            FakeRouter(
                {
                    "route": route_answer([(VERTICES, 2.2, [1.0])]),
                    "trace_attributes": [
                        routing.RouterRefused(400, 443, "no"),
                        routing.RouterRefused(400, 444, "no"),
                        routing.RouterRefused(400, 444, "no"),
                    ],
                }
            )
        )
        response = post(client, good_body())
        assert response.status_code == 200
        stress = response.json()["stress_m"]
        assert stress["unknown"] == pytest.approx(2200.0)
        assert sum(v for k, v in stress.items() if k != "unknown") == 0
        assert response.json()["stress_spans"] == [
            {
                "from_m": 0,
                "to_m": 2200,
                "tier": None,
                "facility": None,
                "unpaved": None,
                "rough": None,
                "rpm": None,
                "outside_dc": None,
                "half": None,
                "sidewalk": None,
            }
        ]
        # And the facility breakdown, which must sum to the same distance
        # (mutation review r1, RT15).
        facility = response.json()["facility_m"]
        assert facility["unknown"] == pytest.approx(2200.0)
        assert sum(v for k, v in facility.items() if k != "unknown") == 0
        # And it says so (review 2026-12-02, R1), not only as "unknown".
        assert response.json()["unrated_m"] == pytest.approx(2200.0)

    def test_a_leg_past_200_km_is_snapped_where_its_edge_walk_is_refused(
        self, client, segments, router
    ) -> None:
        """DC to Charlottesville on Gravel (2027-01-02): past 200 km a refused edge walk was not
        asked again as a snap, so one refused corner left all 245 km unrated."""
        line = [(-77.05, LAT), (-75.5, LAT), (-74.0, LAT)]  # about 264 km
        km = 264.0

        def trace(payload):
            if payload["shape_match"] == "edge_walk":
                raise routing.RouterRefused(400, 443, "no edge walk")
            asked = routing.decode_polyline6(payload["encoded_polyline"])
            length = routing._line_length_m(asked) / 1000.0
            return trace_answer(asked, [(101, 0, len(asked) - 1, length)])

        fake = router(
            FakeRouter({"route": route_answer([(line, km, [1.0, 1.0])]), "trace_attributes": trace})
        )
        response = post(client, good_body())
        assert response.status_code == 200
        asked = [p for url, p in fake.calls if url.endswith("trace_attributes")]
        assert [p["shape_match"] for p in asked][:2] == ["edge_walk", "map_snap"]
        assert response.json()["unrated_m"] == 0

    def test_a_spot_no_match_takes_leaves_its_own_miles_unrated(
        self, client, segments, router
    ) -> None:
        """A long leg is traced in windows: the rest of it keeps its stress."""
        line = [(-77.05, LAT), (-75.5, LAT), (-74.0, LAT)]  # about 264 km, three windows

        def trace(payload):
            asked = routing.decode_polyline6(payload["encoded_polyline"])
            if asked[0][0] < -75.5 < asked[-1][0]:
                raise routing.RouterRefused(400, 443, "no match")
            length = routing._line_length_m(asked) / 1000.0
            return trace_answer(asked, [(101, 0, len(asked) - 1, length)])

        router(
            FakeRouter(
                {"route": route_answer([(line, 264.0, [1.0, 1.0])]), "trace_attributes": trace}
            )
        )
        body = post(client, good_body()).json()
        assert body["unrated_m"] == pytest.approx(88_000.0, rel=0.02)
        assert body["unread_m"] == 0 and body["provisional"] is False
        assert body["stress_m"]["unknown"] == pytest.approx(body["unrated_m"], abs=1)
        rated = sum(v for k, v in body["stress_m"].items() if k != "unknown")
        assert rated == pytest.approx(176_000.0, rel=0.02)

    def test_a_leg_past_200_km_is_never_asked_the_plain_snap(
        self, client, segments, router
    ) -> None:
        """The 50 m snap of a long leg can take a router past its memory cap."""
        line = [(-77.05, LAT), (-75.5, LAT), (-74.0, LAT)]  # about 264 km
        refused = routing.RouterRefused(400, 443, "no match")
        answers = {"route": route_answer([(line, 264.0, [1.0, 1.0])]), "trace_attributes": refused}
        fake = router(FakeRouter(answers))
        response = post(client, good_body())
        radii = {
            p["trace_options"].get("search_radius")
            for url, p in fake.calls
            if url.endswith("trace_attributes") and p["shape_match"] == "map_snap"
        }
        assert radii == {10}
        assert response.json()["unrated_m"] == pytest.approx(264_000.0)
        # The router's refusal, not the clock: asking again would get the same.
        assert response.json()["unread_m"] == 0 and response.json()["provisional"] is False

    def test_a_traced_route_has_nothing_unrated(self, client, segments, router) -> None:
        router(standard_router())
        body = post(client, good_body()).json()
        assert body["unrated_m"] == 0
        assert body["unread_m"] == 0 and body["provisional"] is False


@db
class TestTheRoutersOwnAlternatives:
    """OWNER-DECISIONS 435: the calm search ranks the router's own alternatives."""

    def test_the_answer_says_what_the_search_did_with_them(self, client, segments, router) -> None:
        fake = router(standard_router())
        body = post(client, {**good_body("default"), "stress": 90}).json()
        asks = [p for url, p in fake.calls if url.endswith("/route") and "alternates" in p]
        assert [p["alternates"] for p in asks] == [refine.ROUTER_ALTERNATES]
        # The fake gives the first route again, which is no alternative.
        assert body["calm_search"]["alternates"] == {
            "given": 0,
            "ranked": 0,
            "taken": False,
            "limited": None,
            "refused": None,
        }

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_with_the_pool_on_the_ask_starts_beside_the_first_reading(
        self, client, segments, router, settings, monkeypatch
    ) -> None:
        """Routing audit S2: the plan starts the search's ask on the pool before the first
        route is read; it is still asked once, and its answer ranked."""
        fake = router(standard_router())
        settings.ROUTER_PARALLEL_CALLS = 3
        started = []
        real = refine.ask_alternates_early

        ways = []

        def spy(*args, **kwargs):
            ways.append(kwargs.get("beside_first", False))
            started.append(real(*args, **kwargs))
            return started[-1]

        monkeypatch.setattr(refine, "ask_alternates_early", spy)
        body = post(client, {**good_body("default"), "stress": 90}).json()
        asks = [p for url, p in fake.calls if url.endswith("/route") and "alternates" in p]
        assert [p["alternates"] for p in asks] == [refine.ROUTER_ALTERNATES]
        assert len(started) == 1 and started[0] is not None and started[0].future.done()
        assert body["calm_search"]["alternates"]["limited"] is None
        # With no target to test it starts before the first route, with a deadline no earlier
        # than the ask after it would have had (`beside_first`).
        assert ways == [True]

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_none_without_a_calm_search(self, client, segments, router) -> None:
        fake = router(standard_router())
        body = post(client, good_body("default")).json()
        assert (body.get("calm_search") or {}).get("alternates") is None
        assert all("alternates" not in p for _u, p in fake.calls)

    def test_the_plans_own_alternatives_are_not_asked_for_twice(
        self, client, segments, router
    ) -> None:
        """The hills slider's avoid half already asked for them with the same request."""
        fake = router(standard_router())
        body = post(client, {**good_body("group-ride"), "stress": 90}).json()
        asks = [p for url, p in fake.calls if url.endswith("/route") and "alternates" in p]
        assert len(asks) == 1
        assert body["calm_search"]["alternates"]["limited"] is None

    def test_nor_at_the_top_of_the_slider_within_the_target(self, client, segments, router) -> None:
        """A max-calm plan whose route is within its target (none is set here) searches
        from the plan's own request, so its alternatives are not asked for again."""
        fake = router(standard_router())
        body = post(client, {**good_body("default"), "stress": 100, "hills": -50}).json()
        asks = [p for url, p in fake.calls if url.endswith("/route") and "alternates" in p]
        assert len(asks) == 1
        assert body["calm_search"]["alternates"]["limited"] is None


class TestPlanAlternates:
    """Which of the plan's own routes the calm search ranks (`routing.plan_alternates`)."""

    TRIPS = [{"legs": [{"shape": "a"}]}, {"legs": [{"shape": "b"}]}]

    def test_the_plans_own_where_it_asked(self) -> None:
        assert routing.plan_alternates({"alternates": 3}, self.TRIPS, False, False) is self.TRIPS

    def test_none_again_where_its_ask_timed_out(self) -> None:
        assert routing.plan_alternates({"alternates": 3}, self.TRIPS, True, False) == []

    def test_the_search_asks_where_the_plan_did_not(self) -> None:
        assert routing.plan_alternates({}, self.TRIPS, False, False) is None

    def test_the_search_asks_where_the_target_fitting_asked_again(self) -> None:
        assert routing.plan_alternates({"alternates": 3}, self.TRIPS, False, True) is None
        assert routing.plan_alternates({"alternates": 3}, self.TRIPS, True, True) is None

    def test_the_answer_schema_carries_them(self) -> None:
        from core import api

        fields = api.AlternatesOut.model_fields
        assert set(fields) == {"given", "ranked", "taken", "limited", "refused"}
        assert fields["limited"].annotation == str | None
        # What the search says of a snow plan is kept in the answer (round 9, #1661).
        kept = api.CalmSearchOut(
            rate=1.0,
            rounds=0,
            excluded=0,
            limited=None,
            ice_rounds_taken=[{"was": {}, "took": {}}],
            alternates={
                "given": 1,
                "ranked": 1,
                "taken": False,
                "refused": [{"why": "ice_price", "kept": {}, "candidate": {}}],
            },
        ).model_dump()
        assert kept["ice_rounds_taken"] == [{"was": {}, "took": {}}]
        assert kept["alternates"]["refused"][0]["why"] == "ice_price"
        assert api.CalmSearchOut.model_fields["alternates"].annotation == api.AlternatesOut | None


@db
class TestWhatIsSentToTheRouter:
    @pytest.mark.parametrize(
        "name",
        sorted(
            set(presets.PRESETS)
            - {*presets.BIKESHARE_PRESETS, *presets.TRANSIT_PRESETS, presets.RUN}
        ),
    )
    def test_every_call_goes_to_the_presets_variant(self, name, client, segments, router) -> None:
        """PLAN, Stats source: the trace goes to the same variant and costing
        as the route that produced the shape."""
        with connection.cursor() as cursor:
            # A map that marks ATV trails (`routing._atv_marked`), away from the ride.
            cursor.execute(
                f"INSERT INTO {segments}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule, mtb_only, bike_access_reason) VALUES (909, 0, "
                "ST_GeomFromText('LINESTRING(-81.95 37.62, -81.94 37.62)', 4326), 2, 'test', "
                "true, 'atv')"
            )
        fake = router(standard_router())
        assert post(client, good_body(name)).status_code == 200
        base = settings.VALHALLA_UPSTREAMS[presets.variant_for_ride(name, routing.default_when())]
        preset = presets.PRESETS[name]
        middle = presets.costing(name, presets.stress_start(name), 0)
        if preset.hills < 0 and presets.maxcalm_for(preset.stress):
            # Novice and Nervous (v0.7.0): the avoid half's trip at the hills
            # middle, and then the top of the slider's asks, as Trailmaxxing's below.
            assert fake.endpoints()[:2] == ["route", "route"]
            assert fake.calls[1][1]["costing_options"] == as_sent(middle, later=True)
            assert set(fake.endpoints()[2:]) == {"trace_attributes", "route"}
        elif preset.hills < 0:
            # The avoid half asks for the same trip at the hills middle and
            # traces both, so a busier route gives way to the calmer one (the
            # owner, 2026-09-28: "Traffic wins").
            assert fake.endpoints()[:2] == ["route", "route"]
            assert set(fake.endpoints()[2:]) == {"trace_attributes"}
            assert fake.calls[1][1]["costing_options"] == as_sent(middle, later=True)
        elif name == "trailmaxxing":
            # The calm search asks for the router's own alternatives (OWNER-DECISIONS 435),
            # and the top of the slider offers other routes (265): once the route is traced
            # the router is asked for one more that avoids its roads, and the fake gives the
            # same route, which is no different, so the asking ends.
            assert fake.endpoints() == ["route", "trace_attributes", "route", "route"]
            assert "alternates" in fake.calls[2][1]
        elif name in ("road-bike", "gravel"):
            # Road Bike weighs its junction waits three times (the owner, 2026-11-02: "make
            # non-cycling time, such as waiting at lights carry an additional penalty (3x)"),
            # and Gravel twice (2026-11-20, pleasure and training rides), so they rank the
            # router's own alternatives at every stress (#895, `presets.wait_weight_for(...)
            # > 1`): once the route is traced, the search asks the router for them. Fast (1x
            # since 2026-11-20) asks for them in its own request (hills tolerated), Mountain Goat
            # seeks climbs and Mountain Bike plans its own way.
            assert presets.wait_weight_for(name) > 1.0
            assert fake.endpoints() == ["route", "trace_attributes", "route"]
            assert "alternates" in fake.calls[2][1]
        elif name == "fast":
            # Fast at its own position is planned a second time at the most direct end of the
            # slider (#1381, `routing._fast_direct`), each traced.
            assert fake.endpoints() == ["route", "trace_attributes", "route", "trace_attributes"]
            at_zero = presets.costing(name, presets.STRESS_MIN, 0)
            assert fake.calls[2][1]["costing_options"] == as_sent(at_zero)
        elif name == "mountain-goat":
            # The hill seek's plain road route (`routing.hill_seek`, round 3 review
            # 2026-12-10, C 4): the plan's own request once more at Road Bike's costing, on
            # the ride's own graph. The fake gives the same route, so it is not a candidate.
            assert fake.endpoints() == ["route", "route", "trace_attributes"]
            # At the plan's own pace (Mountain Goat's 20 km/h, none set by the rider), not
            # Road Bike's 25 (review of #1628).
            assert fake.calls[1][1]["costing_options"] == as_sent(goat_road_costing(), later=True)
            assert fake.calls[1][1]["costing_options"]["bicycle"]["cycling_speed"] == 20.0
        elif name == "mountain-bike":
            # The road round (`mtb.settle`, r7 panel 2026-12-11): this route rides 900 m of
            # LTS 3 in a long run and 400 m of LTS 4, so the router is asked once more with
            # that road excluded. The fake gives the same route, which is said.
            assert fake.endpoints() == ["route", "trace_attributes", "route"]
            assert fake.calls[2][1]["exclude_locations"] and "alternates" not in fake.calls[2][1]
        else:
            assert fake.endpoints() == ["route", "trace_attributes"]
        assert all(url.startswith(base + "/") for url, _ in fake.calls)
        # Novice and Nervous (v0.11.0, `core.novice_walks`) also asks on foot for the walk
        # past a short busy stretch; every other call is the ride type's own.
        on_foot = [p for _, p in fake.calls if p["costing"] == "pedestrian"]
        assert not on_foot or name == "novice"
        if name == "mountain-bike":
            # "ATV trails" off, the default (the owner, 2026-12-24): every path search keeps off
            # the trails shared with ATVs, a trace follows its line (`routing._atv_closed`).
            for url, p in fake.calls:
                bicycle = p["costing_options"]["bicycle"]
                assert bicycle.pop("exclude_tolls", False) is url.endswith("/route"), url
        for i, (url, p) in enumerate(fake.calls):
            # Every search for a way by bike counts a boarding's wait, and after the first, which
            # rode no ferry, none may come in; a trace has nothing to choose. Fast's direct plan
            # (the third call) is a plan of its own.
            if p["costing"] == "bicycle":
                bicycle, search = p["costing_options"]["bicycle"], url.endswith("/route")
                assert bicycle.pop("ferry_cost", None) == (ferries.WAIT_S if search else None)
                assert bicycle.pop("exclude_ferries", False) is (
                    search and i > 0 and (name, i) != ("fast", 2)
                )
        ridden = [p for _, p in fake.calls if p["costing"] != "pedestrian"]
        direct = presets.costing(name, presets.STRESS_MIN, 0) if name == "fast" else middle
        if name == "mountain-goat":
            direct = goat_road_costing()
        assert all(p["costing_options"] in (presets.costing(name), middle, direct) for p in ridden)
        assert fake.calls[0][1]["costing_options"] == presets.costing(name)
        assert all(p["costing"] == "bicycle" for p in ridden)

    def test_the_points_are_sent_in_order_as_lon_lat(self, client, segments, router) -> None:
        fake = router(standard_router())
        post(client, good_body())
        locations = fake.calls[0][1]["locations"]
        assert [(loc["lon"], loc["lat"]) for loc in locations] == [VERTICES[0], VERTICES[-1]]

    def test_each_stop_is_matched_to_every_way_near_it(self, client, segments, router) -> None:
        # Not the nearest way alone: a stop on a trail beside a ramp let the router reach
        # it only by the ramp (Stephen, 2026-10-11, the Fairfax County Parkway Trail).
        fake = router(standard_router())
        post(client, good_body())
        locations = fake.calls[0][1]["locations"]
        assert [loc["radius"] for loc in locations] == [routing.STOP_RADIUS_M] * 2
        assert 5 < routing.STOP_RADIUS_M <= 20

    def test_the_route_asks_for_elevation_and_an_invariant_planning_time(
        self, client, segments, router
    ) -> None:
        fake = router(standard_router())
        post(client, good_body())
        request = fake.calls[0][1]
        assert request["elevation_interval"] > 0
        assert request["date_time"]["type"] == 3
        assert request["date_time"]["value"] == routing.planning_time(when=routing.default_when())


def refused_before_the_router(client, router, body, **kwargs) -> dict:
    fake = router(standard_router())
    response = post(client, body, **kwargs)
    assert response.status_code == 400, response.content
    assert fake.calls == []
    # The contract's shape for every error, not Ninja's own {"detail": ...}.
    assert set(response.json()) == {"error"}
    assert response.json()["error"]
    return response.json()


@db
class TestRefusedInput:
    """Each body is wrong for exactly one reason, and none reaches the router."""

    def test_one_point(self, client, router) -> None:
        assert "error" in refused_before_the_router(
            client, router, {"points": [list(VERTICES[0])], "preset": "default"}
        )

    @pytest.mark.parametrize("at", ["0001-01-01T00:00:00", "9999-12-31T23:59:00", "two years on"])
    def test_a_time_more_than_a_year_off(self, at, client, router) -> None:
        # Review api-5: near the year 1 or 9999 the time zone's conversion overflowed (500).
        if at == "two years on":
            at = (timezone.now() + timedelta(days=2 * 366)).isoformat()
        body = {**good_body(presets.BIKE_TRANSIT), "depart_at": at}
        assert "within a year" in refused_before_the_router(client, router, body)["error"]
        for path in ("/api/transit/closures", "/api/transit/station-times"):
            response = client.get(path, {"lon": -77.0, "lat": LAT, "at": at})
            assert response.status_code == 400, (path, response.content)
            assert "within a year" in response.json()["error"]

    @pytest.mark.parametrize("preset", [presets.BIKESHARE, "rebalance"])
    def test_a_start_time_on_bikeshare(self, preset, client, router) -> None:
        # Plan's start time (the owner, 2026-11-13): the docks are read as they are now.
        at = (timezone.now() + timedelta(days=1)).isoformat()
        body = {**good_body(preset), "depart_at": at}
        assert "docks as they are now" in refused_before_the_router(client, router, body)["error"]

    def test_more_than_max_points(self, client, router) -> None:
        points = [[-77.05 + i * 0.0001, LAT] for i in range(api.MAX_POINTS + 1)]
        refused_before_the_router(client, router, {"points": points, "preset": "default"})

    def test_max_points_are_accepted(self, client, segments, router) -> None:
        # Stephen, 2026-11-18: the old ceiling of 25 is gone; MAX_POINTS is the abuse guard.
        assert api.MAX_POINTS == 200
        router(standard_router())
        points = [[-77.05 + i * 0.0001, LAT] for i in range(api.MAX_POINTS)]
        body = {"points": points, "preset": "default"}
        assert len(json.dumps(body)) < api.MAX_BODY_BYTES
        assert post(client, body).status_code == 200

    @pytest.mark.parametrize(
        "point",
        [
            [settings.COVERAGE_BBOX[0] - 0.01, LAT],
            [-77.0, settings.COVERAGE_BBOX[1] - 0.01],
            [settings.COVERAGE_BBOX[2] + 0.01, LAT],
            [-77.0, settings.COVERAGE_BBOX[3] + 0.01],
        ],
        ids=["west", "south", "east", "north"],
    )
    def test_a_point_outside_the_coverage_box(self, point, client, router) -> None:
        refused_before_the_router(
            client, router, {"points": [list(VERTICES[0]), point], "preset": "default"}
        )

    @pytest.mark.parametrize("corner", ["south-west", "north-east"])
    def test_the_coverage_edges_are_inside(self, corner, client, segments, router) -> None:
        """Corner by corner, with a short hop inward, because corner to corner
        is longer than one request may be."""
        router(standard_router())
        west, south, east, north = settings.COVERAGE_BBOX
        if corner == "south-west":
            points = [[west, south], [west + 0.01, south + 0.01]]
        else:
            points = [[east, north], [east - 0.01, north - 0.01]]
        assert post(client, {"points": points, "preset": "default"}).status_code == 200

    def test_lat_lon_order_is_refused_not_misread(self, client, router) -> None:
        """[lat, lon] for a DC point is far outside the box in both axes."""
        refused_before_the_router(
            client, router, {"points": [[LAT, -77.05], [LAT, -77.02]], "preset": "default"}
        )

    def test_an_unknown_preset(self, client, router) -> None:
        refused_before_the_router(client, router, {**good_body(), "preset": "night"})

    def test_a_missing_preset(self, client, router) -> None:
        refused_before_the_router(client, router, {"points": good_body()["points"]})

    def test_a_point_with_three_numbers(self, client, router) -> None:
        points = [[*VERTICES[0], 10.0], list(VERTICES[-1])]
        refused_before_the_router(client, router, {"points": points, "preset": "default"})

    def test_not_a_number(self, client, router) -> None:
        """Python's json module reads NaN; it must not reach the router."""
        body = '{"points": [[NaN, 38.9], [-77.02, 38.9]], "preset": "default"}'
        refused_before_the_router(client, router, body)

    def test_an_unexpected_field(self, client, router) -> None:
        refused_before_the_router(client, router, {**good_body(), "save": True})

    def test_malformed_json(self, client, router) -> None:
        refused_before_the_router(client, router, '{"points": [[-77.05, 38.9], ')

    def test_a_body_that_is_not_an_object(self, client, router) -> None:
        refused_before_the_router(client, router, "[1, 2]")

    def test_an_oversized_body(self, client, router) -> None:
        from core.api import ROUTE_MAX_BODY_BYTES

        body = json.dumps(good_body()) + " " * ROUTE_MAX_BODY_BYTES
        refused_before_the_router(client, router, body)

    def test_a_body_that_is_not_json_typed(self, client, router) -> None:
        refused_before_the_router(
            client, router, json.dumps(good_body()), content_type="text/plain"
        )

    def test_a_refusal_names_the_problem_field(self, client, router) -> None:
        error = refused_before_the_router(client, router, {**good_body(), "preset": "x"})["error"]
        assert "preset" in error

    @pytest.mark.parametrize("problem", ["outside", "too-long"])
    def test_a_validators_own_sentence_comes_without_pydantics_prefix(
        self, problem, client, router
    ) -> None:
        """Follow-up to the front-end re-check: a 201 km plan read "Points:
        Value error, the route is too long ...". The API wrote that sentence
        itself; the field path and Pydantic's "Value error," are for a
        developer, and the rider saw them."""
        from core.api import MAX_SPAN_M

        if problem == "outside":
            west = settings.COVERAGE_BBOX[0]
            points = [list(VERTICES[0]), [west - 0.01, LAT]]
        else:
            points = bouncing(MAX_SPAN_M / 1000 + 1)
        error = refused_before_the_router(
            client, router, {"points": points, "preset": "default", "confirm_long": True}
        )["error"]
        assert "value error" not in error.lower(), error
        assert not error.startswith("points"), error
        assert ":" not in error.split(" ")[0], error


@db
class TestRouterOutcomes:
    def test_no_path_is_422(self, client, router) -> None:
        router(FakeRouter({"route": routing.RouterRefused(400, 442, "No path could be found")}))
        response = post(client, good_body())
        assert response.status_code == 422
        assert response.json()["error"]

    def test_a_no_trail_no_route_says_why(self, client, router) -> None:
        """PLAN, Routing model: a no-route result on the no-trail variant
        reports the disconnection rather than failing blankly."""
        router(FakeRouter({"route": routing.RouterRefused(400, 442, "No path could be found")}))
        standard = post(client, good_body("default")).json()["error"]
        router(FakeRouter({"route": routing.RouterRefused(400, 442, "No path could be found")}))
        no_trail = post(client, good_body("mass-ride")).json()["error"]
        assert no_trail != standard
        assert no_trail.startswith(standard)

    def test_a_trails_off_no_route_says_why(self, client, router) -> None:
        """The same on any ride with the "Keep to roads, not trails" switch on
        (OWNER-DECISIONS 463), which plans on the no-trail graph."""
        router(FakeRouter({"route": routing.RouterRefused(400, 442, "No path could be found")}))
        standard = post(client, good_body("default")).json()["error"]
        router(FakeRouter({"route": routing.RouterRefused(400, 442, "No path could be found")}))
        kept = post(client, {**good_body("default"), "trails_off": True}).json()["error"]
        router(FakeRouter({"route": routing.RouterRefused(400, 442, "No path could be found")}))
        mass = post(client, good_body("mass-ride")).json()["error"]
        assert kept != standard
        assert kept.startswith(standard)
        # Each in its own words (the correctness review, 5): a Mass Ride's names Mass
        # Ride, a trails-off ride's names the switch and not Mass Ride.
        assert "Mass Ride" in mass and "Keep to roads" not in mass
        assert "Keep to roads, not trails" in kept and "Mass Ride" not in kept
        assert "roadway-legal connection" in kept
        assert 'With "Keep to roads, not trails" on,' in kept
        router(FakeRouter({"route": routing.RouterRefused(400, 442, "No path could be found")}))
        both = post(client, {**good_body("mass-ride"), "trails_off": True}).json()["error"]
        assert both == mass

    def test_a_trails_off_refusal_without_no_path_is_the_plain_one(
        self, client, monkeypatch
    ) -> None:
        """Only a no-path refusal gets the roadway sentence (the trails-off mutation review)."""
        monkeypatch.setattr(
            routing,
            "plan",
            lambda *a, **k: (_ for _ in ()).throw(routing.NoRoute("stop", no_path=False)),
        )
        error = post(client, {**good_body("default"), "trails_off": True}).json()["error"]
        assert error == "No route joins these points on this preset."

    def test_both_no_path_codes_tell_the_crossing_story(self, client, router) -> None:
        """Valhalla answers 442 or 443 for no path, depending on where the
        search gave up; either can be the no-trail variant's missing crossing."""
        router(FakeRouter({"route": routing.RouterRefused(400, 442, "No path")}))
        explained = post(client, good_body("mass-ride")).json()["error"]
        router(FakeRouter({"route": routing.RouterRefused(400, 443, "No path")}))
        response = post(client, good_body("mass-ride"))
        assert response.status_code == 422
        assert response.json()["error"] == explained

    def test_no_legs_on_mass_ride_tells_no_crossing_story(self, client, router) -> None:
        """An empty answer is not the router saying there is no path."""
        router(FakeRouter({"route": routing.RouterRefused(400, 442, "No path")}))
        explained = post(client, good_body("mass-ride")).json()["error"]
        router(FakeRouter({"route": {"trip": {"legs": []}}}))
        response = post(client, good_body("mass-ride"))
        assert response.status_code == 422
        assert response.json()["error"] != explained

    @pytest.mark.parametrize("preset", ["default", "mass-ride"])
    @pytest.mark.parametrize("code", list(range(150, 160)))
    def test_a_router_limit_is_the_callers_too_long(self, code, preset, client, router) -> None:
        """154 is "Path distance exceeds the max distance limit": the request
        asked for too much, which is a 400 and not a missing crossing."""
        router(FakeRouter({"route": routing.RouterRefused(400, code, "exceeds a limit")}))
        response = post(client, good_body(preset))
        assert response.status_code == 400
        assert set(response.json()) == {"error"}
        assert "roadway" not in response.json()["error"]

    @pytest.mark.parametrize("code", [149, 160, 171, 999, None])
    def test_other_refusals_are_no_route_without_the_crossing_story(
        self, code, client, router
    ) -> None:
        """Only "no path" means the no-trail variant may have run out of
        crossings; no road near a point, or an unknown refusal, does not."""
        router(FakeRouter({"route": routing.RouterRefused(400, 442, "No path")}))
        explained = post(client, good_body("mass-ride")).json()["error"]
        router(FakeRouter({"route": routing.RouterRefused(400, code, "something else")}))
        response = post(client, good_body("mass-ride"))
        assert response.status_code == 422
        assert response.json()["error"] != explained
        assert explained.startswith(response.json()["error"])

    def test_an_answer_with_no_legs_is_no_route(self, client, router) -> None:
        router(FakeRouter({"route": {"trip": {"legs": []}}}))
        assert post(client, good_body()).status_code == 422

    def test_a_router_that_does_not_answer_is_502(self, client, router) -> None:
        router(FakeRouter({"route": routing.RouterUnavailable("connection refused")}))
        response = post(client, good_body())
        assert response.status_code == 502
        assert response.json()["error"]

    def test_a_router_that_fails_mid_trace_is_502(self, client, segments, router) -> None:
        router(
            FakeRouter(
                {
                    "route": route_answer([(VERTICES, 2.2, [1.0])]),
                    "trace_attributes": routing.RouterUnavailable("gone"),
                }
            )
        )
        assert post(client, good_body()).status_code == 502


@db
class TestRateLimit:
    def test_the_sixty_first_request_in_a_minute_is_429(self, client, segments, router) -> None:
        from core.ratelimit import ROUTING

        fake = router(standard_router())
        fake.answers["route"] = [fake.answers["route"]] * (2 * ROUTING.requests + 5)
        fake.answers["trace_attributes"] = [fake.answers["trace_attributes"]] * (
            2 * ROUTING.requests + 5
        )

        def attempt(n):
            headers = {"HTTP_X_FORWARDED_FOR": f"198.51.100.{7 + 100 * n}"}
            statuses = [
                post(client, good_body(), **headers).status_code for _ in range(ROUTING.requests)
            ]
            calls_before = len(fake.calls)
            return statuses, calls_before, post(client, good_body(), **headers)

        statuses, calls_before, refused = in_one_window(ROUTING.window_s, attempt)
        assert statuses == [200] * ROUTING.requests
        assert refused.status_code == 429
        assert 1 <= int(refused["Retry-After"]) <= ROUTING.window_s
        assert refused.json()["error"]
        assert len(fake.calls) == calls_before

        other = post(client, good_body(), HTTP_X_FORWARDED_FOR="198.51.100.8")
        assert other.status_code == 200

    def test_many_points_count_as_several_plans(self, client, segments, router) -> None:
        """Each leg is searched on its own, so a plan counts one per 25 points (Stephen,
        2026-11-18, lifting the 25-point ceiling): a client cannot fan one request out into
        hundreds of router calls sixty times a minute. A refusal counts nothing and calls
        no router."""
        from core.ratelimit import ROUTING

        assert [api.plan_cost([0] * n) for n in (1, 25, 26, 50, 51, 200)] == [1, 1, 2, 2, 3, 8]
        fake = router(standard_router())
        fake.answers["route"] = [fake.answers["route"]] * 10
        fake.answers["trace_attributes"] = [fake.answers["trace_attributes"]] * 400
        points = [[-77.05 + i * 0.0001, LAT] for i in range(api.MAX_POINTS)]
        cost = api.plan_cost(points)

        def attempt(n):
            headers = {"HTTP_X_FORWARDED_FOR": f"198.51.100.{11 + 100 * n}"}
            fits = ROUTING.requests // cost
            for _ in range(fits - 1):
                # Spent without planning: a body the schema refuses still counts one, so
                # spend the room the cheap way, leaving room for one plan of `cost` only.
                for _ in range(cost):
                    post(client, "{", **headers)
            answered = post(client, {"points": points, "preset": "default"}, **headers)
            calls_before = len(fake.calls)
            refused = post(client, {"points": points, "preset": "default"}, **headers)
            return answered.status_code, refused, calls_before

        status, refused, calls_before = in_one_window(ROUTING.window_s, attempt)
        assert status == 200
        assert refused.status_code == 429
        assert 1 <= int(refused["Retry-After"]) <= ROUTING.window_s
        assert len(fake.calls) == calls_before

    def test_a_refused_plan_of_many_points_counts_one(self, client, segments, router) -> None:
        """Its points are counted only once the refusals (too long, Mass Ride outside DC,
        confirm_long) have passed: a refused 200-point plan counts the decorator's one, not
        eight (the v0.28.0 release review)."""
        from core.ratelimit import ROUTING

        router(standard_router())
        # Zig-zags past CONFIRM_SPAN_M, under MAX_SPAN_M: a signed-out long ride, 409.
        points = [[-77.05 + (i % 2) * 0.01, LAT] for i in range(api.MAX_POINTS)]
        assert api.CONFIRM_SPAN_M < api.span_m(points) < api.MAX_SPAN_M
        assert api.plan_cost(points) > 1

        def attempt(n):
            headers = {"HTTP_X_FORWARDED_FOR": f"198.51.100.{12 + 100 * n}"}
            refused = post(client, {"points": points, "preset": "default"}, **headers)
            for _ in range(ROUTING.requests - 2):
                post(client, "{", **headers)
            return refused.status_code, post(client, good_body(), **headers).status_code

        assert in_one_window(ROUTING.window_s, attempt) == (409, 200)

    def test_malformed_json_spends_the_budget(self, client, router) -> None:
        """Otherwise a flood of bad bodies is free. Only a script can send a
        JSON-typed body, so counting it costs no visitor anything."""
        from core.ratelimit import ROUTING

        router(standard_router())

        def attempt(n):
            headers = {"HTTP_X_FORWARDED_FOR": f"198.51.100.{9 + 100 * n}"}
            for _ in range(ROUTING.requests):
                post(client, "{", **headers)
            return post(client, good_body(), **headers).status_code

        assert in_one_window(ROUTING.window_s, attempt) == 429

    def test_a_cross_site_simple_post_does_not_spend_the_budget(
        self, client, segments, router
    ) -> None:
        """A page on any site can make a visitor's browser send a text/plain or
        form POST here without a preflight. Counting those would let it spend
        the visitor's routing budget; they are refused before the count."""
        from core.ratelimit import ROUTING

        router(standard_router())
        headers = {"HTTP_X_FORWARDED_FOR": "198.51.100.10"}
        body = json.dumps(good_body())
        for content_type in ("text/plain", "application/x-www-form-urlencoded"):
            for _ in range(ROUTING.requests + 5):
                assert post(client, body, content_type=content_type, **headers).status_code == 400
        assert post(client, good_body(), **headers).status_code == 200

    def test_the_routing_limit_is_the_plans(self) -> None:
        """PLAN, Moderation and abuse limits: routing 60 per minute, and the
        unauthenticated paths 60 per minute per client address."""
        from core.ratelimit import ROUTING

        assert (ROUTING.requests, ROUTING.window_s) == (60, 60)


def test_the_route_is_in_the_openapi_schema(client) -> None:
    """PLAN, Backend: the front end's TypeScript types are generated from it."""
    schema = client.get("/api/openapi.json").json()
    operation = schema["paths"][ROUTE_PATH]["post"]
    assert {"200", "400", "422", "429", "500", "502", "503"} <= set(operation["responses"])
    assert settings.ADMIN_PATH.strip("/") not in json.dumps(schema)


def test_the_interactive_docs_are_not_served(client) -> None:
    """They load their script from a third-party CDN, which the planned
    Content-Security-Policy of `default-src 'self'` refuses."""
    assert client.get("/api/docs").status_code == 404


class TestPlanningTime:
    ZONE = ZoneInfo("America/New_York")

    @pytest.mark.parametrize(
        "now",
        [
            datetime(2026, 9, 26, 8, 59, tzinfo=ZONE),  # Saturday, before nine
            datetime(2026, 9, 26, 9, 0, tzinfo=ZONE),  # Saturday, at nine
            datetime(2026, 9, 27, 12, 0, tzinfo=ZONE),  # Sunday
            datetime(2026, 10, 2, 23, 30, tzinfo=ZONE),  # Friday night
            datetime(2026, 11, 1, 1, 30, tzinfo=ZONE),  # the autumn clock change
        ],
    )
    def test_it_is_the_next_saturday_at_nine_local(self, now) -> None:
        value = datetime.strptime(routing.planning_time(now), "%Y-%m-%dT%H:%M").replace(
            tzinfo=self.ZONE
        )
        assert value.weekday() == 5
        assert (value.hour, value.minute) == (9, 0)
        assert now < value <= now + timedelta(days=7)


class TestPolyline:
    def test_it_decodes_what_valhalla_encodes(self) -> None:
        line = [(-77.043400, 38.909700), (-77.0091, 38.8899), (-76.612, 39.29)]
        assert routing.decode_polyline6(encode_polyline6(line)) == approx_points(line)

    def test_the_empty_shape_is_no_points(self) -> None:
        assert routing.decode_polyline6("") == []


class _Handler(http.server.BaseHTTPRequestHandler):
    status = 200
    body = b"{}"

    def do_POST(self) -> None:  # noqa: N802 - the stdlib's name
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.send_response(self.status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *args) -> None:
        pass


@pytest.fixture
def server():
    started = []

    def start(status: int, body: bytes):
        handler = type("H", (_Handler,), {"status": status, "body": body})
        httpd = http.server.HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        started.append(httpd)
        return f"http://127.0.0.1:{httpd.server_port}/route"

    yield start
    for httpd in started:
        httpd.shutdown()


class TestTransport:
    def test_a_success_is_its_json(self, server) -> None:
        url = server(200, b'{"trip": {}}')
        assert routing._transport(url, {"a": 1}, 5) == {"trip": {}}

    def test_a_client_error_is_a_refusal_with_valhallas_code(self, server) -> None:
        url = server(400, b'{"error_code": 442, "error": "No path could be found"}')
        with pytest.raises(routing.RouterRefused) as refused:
            routing._transport(url, {}, 5)
        assert (refused.value.status, refused.value.code) == (400, 442)

    def test_a_server_error_is_unavailable(self, server) -> None:
        with pytest.raises(routing.RouterUnavailable):
            routing._transport(server(500, b"oops"), {}, 5)

    def test_a_body_that_is_not_json_is_unavailable(self, server) -> None:
        with pytest.raises(routing.RouterUnavailable):
            routing._transport(server(200, b"<html>"), {}, 5)

    def test_nobody_listening_is_unavailable(self) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with pytest.raises(routing.RouterUnavailable):
            routing._transport(f"http://127.0.0.1:{port}/route", {}, 5)

    def test_a_router_that_hangs_is_unavailable(self) -> None:
        with socket.socket() as silent:
            silent.bind(("127.0.0.1", 0))
            silent.listen()
            port = silent.getsockname()[1]
            with pytest.raises(routing.RouterUnavailable):
                routing._transport(f"http://127.0.0.1:{port}/route", {}, 0.5)


def test_climb_of_a_flat_profile_is_zero() -> None:
    assert routing.climb_and_descent([12.0] * 50) == (0.0, 0.0)


def test_missing_elevations_are_skipped_not_zeroed() -> None:
    """A null sample read as 0 m would add the whole height back as climb."""
    climb, descent = routing.climb_and_descent([100.0, None, 101.0, None, 100.0])
    assert (climb, descent) == (0.0, 0.0)
    assert not math.isnan(climb)


# --- Review round 1: the properties the first suite left unasserted -------------------

# Way 909 has two segments of different tiers, and one edge spans both, with
# the first stretch twice as long on the ground as the second.
UNEVEN = [(-77.05, LAT), (-77.03, LAT), (-77.02, LAT)]


@pytest.fixture
def uneven_way(segments):
    with connection.cursor() as cursor:
        for ordinal, tier, line in ((0, 2, UNEVEN[0:2]), (1, 3, UNEVEN[1:3])):
            wkt = "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in line) + ")"
            cursor.execute(
                f"INSERT INTO {segments}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule) VALUES (909, %s, ST_GeomFromText(%s, 4326), %s, 'test')",
                [ordinal, wkt, tier],
            )
    return segments


def one_edge_router(vertices, edges, length_km: float = 1.5) -> FakeRouter:
    return FakeRouter(
        {
            "route": route_answer([(vertices, length_km, [1.0])]),
            "trace_attributes": trace_answer(vertices, edges),
        }
    )


@db
class TestApportioning:
    def test_an_edge_over_two_segments_is_split_by_ground_length(
        self, client, uneven_way, router
    ) -> None:
        """PLAN, Stats source: "apportioning length where an edge spans several
        segments". The reported 1.5 km is shared 2:1, as the ground is."""
        router(one_edge_router(UNEVEN, [(909, 0, 2, 1.5)]))
        stress = post(client, good_body()).json()["stress_m"]
        assert stress["2"] == pytest.approx(1000.0, abs=0.5)
        assert stress["3"] == pytest.approx(500.0, abs=0.5)

    def test_an_edge_with_no_ground_length_keeps_its_length(self, client, segments, router) -> None:
        """Two shape vertices at one place: the edge's reported length still
        belongs to the route, on that place's segment."""
        vertices = [VERTICES[0], (-77.045, LAT), (-77.045, LAT)]
        router(one_edge_router(vertices, [(101, 0, 1, 0.4), (101, 1, 2, 0.2)], 0.6))
        stress = post(client, good_body()).json()["stress_m"]
        assert stress["3"] == pytest.approx(600.0, abs=0.5)

    def test_an_edge_on_a_single_vertex_keeps_its_length(self, client, segments, router) -> None:
        vertices = [VERTICES[0], (-77.045, LAT)]
        router(one_edge_router(vertices, [(101, 0, 1, 0.4), (101, 1, 1, 0.1)], 0.5))
        stress = post(client, good_body()).json()["stress_m"]
        assert stress["3"] == pytest.approx(500.0, abs=0.5)

    @pytest.mark.parametrize("begin, end", [(0, 2), (1, 0), (-1, 1)])
    def test_an_edge_outside_the_shape_is_skipped_not_guessed(
        self, begin, end, client, segments, router
    ) -> None:
        """Indices that do not describe a run of the returned shape - one past
        its end, reversed - are a response this module does not understand."""
        vertices = [VERTICES[0], (-77.045, LAT)]
        if begin < 0:
            edges = [(101, 0, 1, 0.4)]
        else:
            edges = [(101, 0, 1, 0.4), (202, begin, end, 0.3)]
        router(one_edge_router(vertices, edges, 0.7))
        response = post(client, good_body())
        assert response.status_code == 200
        assert sum(response.json()["stress_m"].values()) == pytest.approx(400.0, abs=0.5)


@db
class TestMultiLegStress:
    def test_every_legs_stress_is_counted_and_a_failed_leg_is_its_own_length(
        self, client, segments, router
    ) -> None:
        first, second = VERTICES[:2], VERTICES[3:]
        router(
            FakeRouter(
                {
                    "route": route_answer([(first, 0.9, [1.0]), (second, 1.0, [1.0])]),
                    # By the leg asked about: the pool traces the legs in any order.
                    "trace_attributes": lambda payload: (
                        trace_answer(first, [(101, 0, 1, 0.9)])
                        if payload["encoded_polyline"] == encode_polyline6(first)
                        else routing.RouterRefused(400, 443, "no")
                    ),
                }
            )
        )
        points = [list(VERTICES[0]), list(VERTICES[1]), list(VERTICES[4])]
        stress = post(client, {"points": points, "preset": "default"}).json()["stress_m"]
        assert stress["3"] == pytest.approx(900.0, abs=0.5)
        assert stress["unknown"] == pytest.approx(1000.0, abs=0.5)

    def test_two_traced_legs_both_count(self, client, segments, router) -> None:
        first, second = VERTICES[:2], VERTICES[1:3]
        router(
            FakeRouter(
                {
                    "route": route_answer([(first, 0.9, [1.0]), (second, 0.4, [1.0])]),
                    "trace_attributes": lambda payload: (
                        trace_answer(first, [(101, 0, 1, 0.9)])
                        if payload["encoded_polyline"] == encode_polyline6(first)
                        else trace_answer(second, [(202, 0, 1, 0.4)])
                    ),
                }
            )
        )
        points = [list(VERTICES[0]), list(VERTICES[1]), list(VERTICES[2])]
        stress = post(client, {"points": points, "preset": "default"}).json()["stress_m"]
        assert stress["3"] == pytest.approx(900.0, abs=0.5)
        assert stress["1"] == pytest.approx(400.0, abs=0.5)


@db
class TestTheTraceRequest:
    def test_it_asks_for_what_the_join_reads(self, client, segments, router) -> None:
        """The fake answers whatever it is asked, so the request itself is what
        holds the join's inputs: the way id, the lengths and the shape."""
        fake = router(standard_router())
        post(client, good_body())
        trace = [p for url, p in fake.calls if url.endswith("trace_attributes")][0]
        assert trace["filters"]["action"] == "include"
        assert {
            "edge.way_id",
            "edge.length",
            "edge.begin_shape_index",
            "edge.end_shape_index",
            "shape",
        } <= set(trace["filters"]["attributes"])

    def test_every_point_is_a_break(self, client, segments, router) -> None:
        """Break locations are what make one leg per point, which the per-leg
        trace and the elevation profile depend on."""
        fake = router(standard_router())
        post(client, good_body())
        assert {loc["type"] for loc in fake.calls[0][1]["locations"]} == {"break"}

    @pytest.mark.parametrize(
        "name",
        sorted(set(presets.PRESETS) - {*presets.BIKESHARE_PRESETS, *presets.TRANSIT_PRESETS}),
    )
    def test_the_answer_names_the_variant_that_routed_it(
        self, name, client, segments, router
    ) -> None:
        router(standard_router())
        body = post(client, good_body(name)).json()
        assert body["variant"] == presets.variant_for_ride(name, routing.default_when())
        assert body["preset"] == name


class Clock:
    """A monotonic clock the fake router can move."""

    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch, settings):
    fake = Clock()
    monkeypatch.setattr(routing, "time", fake)
    # A fake clock advanced by each call (`timed`) models the calls one after another:
    # the router calls run in turn, not on the pool (`core.parallel`, v0.7.0).
    settings.ROUTER_PARALLEL_CALLS = 1
    return fake


def timed(clock, fake, durations):
    """`fake`, with each call taking `durations[endpoint]` seconds on `clock`
    (a number, or a list consumed in order). A call longer than its timeout
    moves the clock by the timeout and raises RouterUnavailable, as a socket
    timeout does. The timeouts given are kept in `.timeouts`."""

    def call(url, payload, timeout):
        call.timeouts.append(timeout)
        took = durations.get(url.rsplit("/", 1)[1], 0.0)
        if isinstance(took, list):
            took = took.pop(0)
        if took > timeout:
            clock.now += timeout
            raise routing.RouterUnavailable("timed out")
        clock.now += took
        return fake(url, payload, timeout)

    call.timeouts = []
    return call


def arrives_late(monkeypatch, clock, seconds: float) -> None:
    """The request spends `seconds` in the per-minute count, before any
    routing starts, as a loaded host or a swapped-out worker makes it."""
    from core import ratelimit

    real = ratelimit.hit

    def slow_hit(limit, client):
        clock.now += seconds
        return real(limit, client)

    monkeypatch.setattr(ratelimit, "hit", slow_hit)


# The routers' window: what is left of a budget once the answer's share is kept back.
WINDOW_S = routing.PLAN_BUDGET_S - routing.ANSWER_RESERVE_S
LONG_WINDOW_S = routing.LONG_PLAN_BUDGET_S - routing.ANSWER_RESERVE_S


@db
class TestTimeBudget:
    def test_every_call_has_a_finite_timeout_under_gunicorns(
        self, client, segments, router
    ) -> None:
        timeouts = []
        fake = standard_router()

        def recording(url, payload, timeout):
            timeouts.append(timeout)
            return fake(url, payload, timeout)

        router(recording)
        assert post(client, good_body()).status_code == 200
        assert timeouts
        assert all(timeout is not None and 0 < timeout < 60 for timeout in timeouts)

    def test_the_budget_is_under_gunicorns_timeout(self) -> None:
        assert 0 < routing.PLAN_BUDGET_S < 60
        assert 0 < routing.ROUTER_TIMEOUT_S <= WINDOW_S

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_a_late_call_gets_only_what_is_left(self, client, segments, router, clock) -> None:
        call = router(timed(clock, standard_router(), {"route": WINDOW_S - 5}))
        assert post(client, good_body()).status_code == 200
        assert call.timeouts[0] == routing.ROUTER_TIMEOUT_S
        assert call.timeouts[1] == pytest.approx(5.0)

    @pytest.mark.parametrize("long_ride", [False, True])
    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_the_budget_starts_when_the_request_arrives(
        self, long_ride, client, segments, router, clock, monkeypatch
    ) -> None:
        """Review round 3: the clock started inside the planner, so time spent
        before it - the count, the slots, a worker swapped out - came on top of
        the budget and ate into gunicorn's margin."""
        arrives_late(monkeypatch, clock, 10)
        call = router(timed(clock, long_router(), {}))
        body = long_body(160, confirm_long=True) if long_ride else good_body()
        assert post(client, body).status_code == 200
        window = LONG_WINDOW_S if long_ride else WINDOW_S
        assert call.timeouts[0] == pytest.approx(window - 10)

    @pytest.mark.parametrize("long_ride", [False, True])
    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_the_budget_counts_time_spent_in_djangos_middleware(
        self, long_ride, client, segments, router, clock, monkeypatch
    ) -> None:
        """API re-check should-fix 1: the budget was stamped at the view
        wrapper, after the middleware (a signed-in request's session read
        among them), and one request took 41.34 s by gunicorn's clock against
        a 40 s budget. The stamp is now taken by the first middleware."""
        from core.middleware import SessionEpochMiddleware

        real = SessionEpochMiddleware.__call__

        def slow(self, request):
            clock.now += 10
            return real(self, request)

        monkeypatch.setattr(SessionEpochMiddleware, "__call__", slow)
        call = router(timed(clock, long_router(), {}))
        body = long_body(160, confirm_long=True) if long_ride else good_body()
        assert post(client, body).status_code == 200
        window = LONG_WINDOW_S if long_ride else WINDOW_S
        assert call.timeouts[0] == pytest.approx(window - 10)

    def test_the_request_clock_is_the_first_middleware(self) -> None:
        assert settings.MIDDLEWARE[0] == "core.middleware.RequestClockMiddleware"

    @pytest.mark.parametrize("long_ride", [False, True])
    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_no_router_call_runs_into_the_answers_reserve(
        self, long_ride, client, segments, router, clock
    ) -> None:
        """However the router behaves, the last call ends where the window
        ends, leaving the reserve for the stress join and the answer."""
        start = clock.now
        took = (LONG_WINDOW_S if long_ride else WINDOW_S) - 3
        router(timed(clock, long_router(), {"route": took, "trace_attributes": 1000.0}))
        body = long_body(160, confirm_long=True) if long_ride else good_body()
        assert post(client, body).status_code == 200
        budget = routing.LONG_PLAN_BUDGET_S if long_ride else routing.PLAN_BUDGET_S
        assert clock.now - start == pytest.approx(budget - routing.ANSWER_RESERVE_S)

    def test_an_ordinary_route_may_take_longer_than_twenty_seconds(
        self, client, segments, router, clock
    ) -> None:
        """Review round 3 (spec): a Mass Ride loop of 169 km spanning 141 km -
        no long ride - took 20.8 s and 23.5 s on /route with the host loaded,
        and a fixed 20 s per call made it a 502 with most of the budget left."""
        router(timed(clock, standard_router(), {"route": 25.0}))
        # At the hills middle, so no alternatives are asked for: a request for
        # them has ALTERNATES_TIMEOUT_S (tests/test_route_dials.py).
        assert post(client, {**good_body("mass-ride"), "hills": 0}).status_code == 200

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_a_route_that_ends_the_budget_is_503_with_retry_after(
        self, client, segments, router, clock
    ) -> None:
        call = router(timed(clock, standard_router(), {"route": 1000.0}))
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(routing, "ROUTER_TIMEOUT_S", routing.PLAN_BUDGET_S + 10)
            response = post(client, good_body())
        assert response.status_code == 503
        assert int(response["Retry-After"]) >= 1
        assert set(response.json()) == {"error"}
        assert len(call.timeouts) == 1, "no call is started once the budget is gone"

    def test_a_plan_past_its_budget_skips_the_joins_and_says_how_long_each_phase_took(
        self, client, segments, router, clock, caplog, monkeypatch
    ) -> None:
        """Correctness review, 2026-09-28: one request took 49 s and nothing
        after the router calls was bounded. Past the budget and the answer's own
        time the joins are skipped (stress unknown) and a warning names each phase."""
        monkeypatch.setattr(routing, "ANSWER_READS_S", 0)
        fake = standard_router()
        # An adjustment on the route, so a join run past the budget would show.
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {segments}.segment SET stress_adjustment_id = 'a-stretch' "
                "WHERE osm_way_id = 101"
            )

        def slow_trace(url, payload, timeout):
            if url.endswith("/trace_attributes"):
                clock.now += routing.PLAN_BUDGET_S + 1
            return fake(url, payload, timeout)

        router(slow_trace)
        with caplog.at_level("WARNING", logger="core.routing"):
            response = post(client, {**good_body(), "hills": 0})
        assert response.status_code == 200
        body = response.json()
        assert body["stress_m"]["unknown"] == pytest.approx(body["distance_m"], rel=0.01)
        assert body["stress_adjustments"] == []
        # And the route is one unknown section, as its totals are.
        assert body["stress_spans"] == [
            {
                "from_m": 0,
                "to_m": 2200,
                "tier": None,
                "facility": None,
                "unpaved": None,
                "rough": None,
                "rpm": None,
                "outside_dc": None,
                "half": None,
                "sidewalk": None,
            }
        ]
        assert any("past its" in r.message and "trace" in r.message for r in caplog.records)
        # Residual review 2026-12-10, R2: an answer not read for want of time says so, and is
        # not a finished plan (the page asks once more for it).
        assert body["unread_m"] == pytest.approx(body["distance_m"], rel=0.01)
        assert body["unrated_m"] == body["unread_m"]
        assert body["provisional"] is True

    def test_a_route_answered_as_the_budget_ends_is_kept(
        self, client, segments, router, clock
    ) -> None:
        """A route found is not thrown away for want of time to trace it: its
        stress is unknown, and no trace is started."""
        fake = standard_router()

        def answers_late(url, payload, timeout):
            clock.now += WINDOW_S + 1
            return fake(url, payload, timeout)

        router(answers_late)
        response = post(client, good_body())
        assert response.status_code == 200
        stress = response.json()["stress_m"]
        assert stress["unknown"] == pytest.approx(2200.0)
        assert sum(stress.values()) == pytest.approx(2200.0)
        assert fake.endpoints() == ["route"]
        # Said as unread, and not as a finished plan (residual review 2026-12-10, R2).
        assert response.json()["unread_m"] == pytest.approx(2200.0)
        assert response.json()["provisional"] is True

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_legs_left_untraced_by_the_budget_are_unknown(
        self, client, segments, router, clock
    ) -> None:
        """The first leg traced in time keeps its tiers; the leg whose trace
        ran out of time and every leg after it count as unknown, untried."""
        legs = [VERTICES[:2], VERTICES[1:3], VERTICES[2:4]]
        fake = FakeRouter(
            {
                "route": route_answer(
                    [(legs[0], 0.9, [1.0]), (legs[1], 0.4, [1.0]), (legs[2], 0.6, [1.0])]
                ),
                "trace_attributes": [
                    trace_answer(legs[0], [(101, 0, 1, 0.9)]),
                    trace_answer(legs[1], [(202, 0, 1, 0.4)]),
                    trace_answer(legs[2], [(202, 0, 1, 0.6)]),
                ],
            }
        )
        call = router(timed(clock, fake, {"route": 1.0, "trace_attributes": [1.0, 1000.0, 1.0]}))
        points = [list(VERTICES[0]), list(VERTICES[1]), list(VERTICES[2]), list(VERTICES[3])]
        response = post(client, {"points": points, "preset": "default"})
        assert response.status_code == 200
        stress = response.json()["stress_m"]
        assert stress["3"] == pytest.approx(900.0, abs=0.5)
        assert stress["unknown"] == pytest.approx(1000.0, abs=0.5)
        assert len(call.timeouts) == 3, "the third leg is not tried"

    def test_a_timeout_inside_the_budget_is_still_502(
        self, client, segments, router, clock
    ) -> None:
        def hangs(url, payload, timeout):
            clock.now += 1
            raise routing.RouterUnavailable("refused")

        router(hangs)
        assert post(client, good_body()).status_code == 502

    def test_the_figures(self) -> None:
        """Written as numbers, because every other test here reads them from the
        module. An ordinary call may take nearly the whole window (35 of 37 s),
        because a loaded /route for a 169 km loop took 23.5 s; the answer keeps
        3 s for the stress join and the serialisation."""
        assert (routing.ROUTER_TIMEOUT_S, routing.PLAN_BUDGET_S) == (35, 40)
        assert routing.ANSWER_RESERVE_S == 3

    def test_gunicorns_timeout_leaves_ten_seconds_past_the_longest_budget(self) -> None:
        """The whole request is inside its budget, and the entrypoint's default
        GUNICORN_TIMEOUT must stay at least ten seconds past the longest one."""
        import re
        from pathlib import Path

        entrypoint = Path(settings.BASE_DIR) / "docker" / "api-entrypoint.sh"
        found = re.search(r"--timeout \"\$\{GUNICORN_TIMEOUT:-(\d+)\}\"", entrypoint.read_text())
        assert found is not None
        assert routing.LONGEST_PLAN_BUDGET_S + 10 <= int(found.group(1))


@db
class TestLongRideTime:
    """A confirmed long ride has more time than an ordinary plan. Measured on
    the real routers with the host loaded: a cold single-leg /route for
    Culpeper to Baltimore (150.4 km of straight line, 183 km routed) took
    43.9 s, the same request warm 9.5 s; the old 20 s per call made the first
    a 502."""

    def test_a_long_rides_router_call_may_take_the_long_timeout(
        self, client, segments, router, clock
    ) -> None:
        call = router(timed(clock, long_router(), {}))
        assert post(client, long_body(160, confirm_long=True)).status_code == 200
        assert call.timeouts[0] == routing.LONG_ROUTER_TIMEOUT_S
        assert routing.LONG_ROUTER_TIMEOUT_S > routing.ROUTER_TIMEOUT_S

    def test_a_signed_in_long_ride_has_the_long_timeout_too(
        self, client, segments, router, monkeypatch, clock
    ) -> None:
        from core.models import User

        call = router(timed(clock, long_router(), {}))
        sign_in(client, monkeypatch, User.objects.create(discord_user_id=4405))
        assert post(client, long_body(160)).status_code == 200
        assert call.timeouts[0] == routing.LONG_ROUTER_TIMEOUT_S

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_an_ordinary_plan_keeps_the_ordinary_timeout(
        self, client, segments, router, clock
    ) -> None:
        call = router(timed(clock, long_router(), {}))
        assert post(client, good_body()).status_code == 200
        assert call.timeouts[0] == routing.ROUTER_TIMEOUT_S

    def test_a_cold_long_leg_is_planned_and_traced(self, client, segments, router, clock) -> None:
        """The measured cold Culpeper-Baltimore /route, 43.9 s, fits."""
        router(timed(clock, long_router(), {"route": 43.9, "trace_attributes": 1.0}))
        response = post(client, long_body(160, confirm_long=True))
        assert response.status_code == 200
        assert response.json()["stress_m"]["3"] > 0, "and it is traced"

    @pytest.mark.parametrize(("took", "status"), [("ordinary", 200), ("long", 503)])
    def test_a_long_ride_has_the_long_budget(
        self, took, status, client, segments, router, clock
    ) -> None:
        """Past the ordinary budget a long ride is still planned; past its own
        it is the same 503 as any other."""
        seconds = routing.PLAN_BUDGET_S + 1 if took == "ordinary" else 1000.0
        router(timed(clock, long_router(), {"route": seconds}))
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(routing, "LONG_ROUTER_TIMEOUT_S", routing.LONG_PLAN_BUDGET_S + 10)
            response = post(client, long_body(160, confirm_long=True))
        assert response.status_code == status
        if status == 503:
            assert int(response["Retry-After"]) >= 1

    @pytest.mark.parametrize("long_ride", [False, True])
    def test_only_a_long_ride_that_ran_out_of_time_says_so_in_its_code(
        self, long_ride, client, segments, router, clock
    ) -> None:
        """Front-end re-check note: the planner resent a 503 with Retry-After
        up to three times, so one long ride past its budget held the long slot
        for minutes. A long ride's 503 carries its own code, which the planner
        shows at once instead of resending; an ordinary one is unchanged."""
        router(timed(clock, long_router(), {"route": 1000.0}))
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(routing, "ROUTER_TIMEOUT_S", routing.PLAN_BUDGET_S + 10)
            patch.setattr(routing, "LONG_ROUTER_TIMEOUT_S", routing.LONG_PLAN_BUDGET_S + 10)
            response = post(client, long_body(160, confirm_long=True) if long_ride else good_body())
        assert response.status_code == 503
        assert int(response["Retry-After"]) >= 1
        assert response.json()["error"]
        if long_ride:
            assert set(response.json()) == {"error", "code"}
            assert response.json()["code"] == "long_ride_timed_out"
        else:
            assert set(response.json()) == {"error"}

    def test_a_long_ride_refused_for_a_busy_slot_has_no_timed_out_code(
        self, client, segments, router, monkeypatch
    ) -> None:
        """The long slot being taken is a wait worth resending after; only a
        budget run out is not."""
        from core import ratelimit

        router(long_router())
        real = ratelimit.acquire

        def long_slot_taken(request, limit):
            if limit is ratelimit.LONG_ROUTING_IN_FLIGHT:
                return [], ratelimit._busy(503, 5, limit.deployment_busy)
            return real(request, limit)

        monkeypatch.setattr(ratelimit, "acquire", long_slot_taken)
        response = post(client, long_body(160, confirm_long=True))
        assert response.status_code == 503
        # Waits its turn (Stephen, 2026-12-22): resent after its Retry-After, never timed out.
        assert response.json()["code"] == "long_queued"

    def test_a_late_long_call_gets_what_is_left_of_the_long_budget(
        self, client, segments, router, clock
    ) -> None:
        """Review round 3 (mutation, N92/N93): the long-budget mirror of
        test_a_late_call_gets_only_what_is_left."""
        call = router(timed(clock, long_router(), {"route": LONG_WINDOW_S - 5}))
        assert post(client, long_body(160, confirm_long=True)).status_code == 200
        assert call.timeouts[0] == routing.LONG_ROUTER_TIMEOUT_S
        assert call.timeouts[1] == pytest.approx(5.0)

    def test_the_long_figures(self) -> None:
        """Written as numbers; the owner's answer of 2026-09-26 is 50 s for a
        confirmed long ride. One call may take most of it."""
        assert (routing.LONG_ROUTER_TIMEOUT_S, routing.LONG_PLAN_BUDGET_S) == (45, 50)
        assert routing.LONG_ROUTER_TIMEOUT_S <= LONG_WINDOW_S


def spanning(km: float) -> list[list[float]]:
    """Two points on one parallel about `km` apart, inside the box."""
    import math as _m

    from routemaker.geo import EARTH_RADIUS_M

    degrees = km * 1000 / (EARTH_RADIUS_M * _m.cos(_m.radians(LAT))) * 180 / _m.pi
    return [[-77.9, LAT], [-77.9 + degrees, LAT]]


def bouncing(km: float) -> list[list[float]]:
    """Points bouncing along one parallel so the span is `km`, in legs of at
    most 100 km, which is how a span past the width of the box is built."""
    import math as _m

    legs = max(1, _m.ceil(km / 100))
    a, b = spanning(km / legs)
    return [a if i % 2 == 0 else b for i in range(legs + 1)]


def long_router() -> FakeRouter:
    fake = standard_router()
    fake.answers["route"] = [fake.answers["route"]] * 10
    fake.answers["trace_attributes"] = [fake.answers["trace_attributes"]] * 10
    return fake


@db
class TestLengthCap:
    def test_just_under_the_confirm_span_is_routed(self, client, segments, router) -> None:
        from core.api import CONFIRM_SPAN_M

        router(standard_router())
        body = {"points": spanning(CONFIRM_SPAN_M / 1000 - 0.5), "preset": "default"}
        assert post(client, body).status_code == 200

    def test_past_the_ceiling_is_too_long_however_it_is_asked(self, client, router) -> None:
        from core.api import MAX_SPAN_M

        body = {"points": bouncing(MAX_SPAN_M / 1000 + 1), "preset": "default"}
        refused_before_the_router(client, router, {**body, "confirm_long": True})

    def test_just_under_the_ceiling_is_planned_when_confirmed(
        self, client, segments, router
    ) -> None:
        from core.api import MAX_SPAN_M

        router(long_router())
        body = {"points": bouncing(MAX_SPAN_M / 1000 - 1), "preset": "default"}
        assert post(client, {**body, "confirm_long": True}).status_code == 200

    def test_the_confirm_span_is_150_km(self, client, segments, router) -> None:
        """In kilometres written out, so a change to the constant fails here."""
        router(long_router())
        assert post(client, {"points": spanning(149.5), "preset": "default"}).status_code == 200
        assert post(client, {"points": spanning(150.5), "preset": "default"}).status_code == 409

    def test_the_ceiling_is_200_km(self, client, segments, router) -> None:
        """The owner's answer of 2026-09-26: "200 km"."""
        router(long_router())
        under = {"points": bouncing(199.5), "preset": "default", "confirm_long": True}
        over = {"points": bouncing(200.5), "preset": "default", "confirm_long": True}
        assert post(client, under).status_code == 200
        assert post(client, over).status_code == 400

    def test_too_long_names_the_ceiling_it_is_held_to(self, client, router, monkeypatch) -> None:
        """The rider is told the limit, and the figure is MAX_SPAN_M's: moved
        to 180 km, the sentence says 180 km."""
        from core import api

        for ceiling_m in (api.MAX_SPAN_M, 180_000):
            monkeypatch.setattr(api, "MAX_SPAN_M", ceiling_m)
            body = {"points": bouncing(ceiling_m / 1000 + 1), "preset": "default"}
            error = refused_before_the_router(client, router, {**body, "confirm_long": True})
            assert f"{ceiling_m // 1000} km" in error["error"], error
            assert "too long" in error["error"]

    def test_a_routers_own_limit_does_not_claim_the_straight_line_ceiling(
        self, client, router
    ) -> None:
        """The router refusing a request well under 200 km is not "longer than
        200 km in straight lines"."""
        router(FakeRouter({"route": routing.RouterRefused(400, 154, "exceeds a limit")}))
        error = post(client, good_body()).json()["error"]
        assert "too long" in error
        assert "km" not in error

    def test_the_span_is_the_sum_of_legs(self, client, router) -> None:
        """Short hops that zig-zag add up: each leg is under the confirm span,
        and together they are past the ceiling."""
        from core.api import CONFIRM_SPAN_M, MAX_SPAN_M

        a, b = spanning(CONFIRM_SPAN_M / 1000 / 2)
        legs = int(MAX_SPAN_M / (CONFIRM_SPAN_M / 2)) + 1
        points = [a if i % 2 == 0 else b for i in range(legs + 1)]
        refused_before_the_router(
            client, router, {"points": points, "preset": "default", "confirm_long": True}
        )


def long_body(km: float = 160.0, **extra) -> dict:
    return {"points": bouncing(km), "preset": "default", **extra}


@db
class TestLongRide:
    """Owner decision of 2026-09-26: "Maybe ask to confirm that a long ride is
    intended so it won't mess with processing time", then "Actually do that with
    anonymous visitors only"."""

    def test_a_signed_out_long_ride_is_asked_to_confirm_without_routing(
        self, client, router
    ) -> None:
        fake = router(long_router())
        response = post(client, long_body(160))
        assert response.status_code == 409
        body = response.json()
        assert set(body) == {"error", "code", "span_km"}
        assert body["code"] == "confirm_long"
        assert body["span_km"] == 160
        assert body["error"]
        # US customary first, metric in brackets (OWNER-DECISIONS 85).
        assert body["error"].startswith(
            "This is a long ride, about 99 mi (160 km) in straight lines. "
        )
        assert fake.calls == []

    def test_the_span_is_reported_rounded_to_a_kilometre(self, client, router) -> None:
        router(long_router())
        assert post(client, long_body(187.4)).json()["span_km"] == 187

    def test_a_confirmed_long_ride_is_planned(self, client, segments, router) -> None:
        fake = router(long_router())
        response = post(client, long_body(160, confirm_long=True))
        assert response.status_code == 200
        assert "route" in fake.endpoints()

    def test_confirm_false_is_no_confirmation(self, client, router) -> None:
        router(long_router())
        assert post(client, long_body(160, confirm_long=False)).status_code == 409

    @pytest.mark.parametrize("value", ["true", 1, "yes", None])
    def test_only_a_json_true_confirms(self, value, client, router) -> None:
        refused_before_the_router(client, router, long_body(160, confirm_long=value))

    def test_a_short_ride_needs_no_confirmation_either_way(self, client, segments, router) -> None:
        router(long_router())
        assert post(client, good_body()).status_code == 200
        assert post(client, {**good_body(), "confirm_long": True}).status_code == 200

    def test_a_signed_in_long_ride_is_planned_without_asking(
        self, client, segments, router, monkeypatch
    ) -> None:
        from core.models import User

        router(long_router())
        sign_in(client, monkeypatch, User.objects.create(discord_user_id=4401))
        assert post(client, long_body(160)).status_code == 200

    def test_a_signed_in_ride_past_the_ceiling_is_still_too_long(
        self, client, router, monkeypatch
    ) -> None:
        from core.api import MAX_SPAN_M
        from core.models import User

        sign_in(client, monkeypatch, User.objects.create(discord_user_id=4402))
        refused_before_the_router(client, router, long_body(MAX_SPAN_M / 1000 + 1))

    def test_a_banned_account_is_asked_like_anyone_signed_out(
        self, client, router, monkeypatch
    ) -> None:
        from core.models import User

        router(long_router())
        user = User.objects.create(discord_user_id=4403)
        sign_in(client, monkeypatch, user)
        user.is_banned = True
        user.save()
        assert post(client, long_body(160)).status_code == 409

    @pytest.mark.parametrize(
        ("authenticated", "active", "expected"),
        [(True, True, True), (True, False, False), (False, True, False)],
    )
    def test_signed_in_means_an_account_in_standing(self, authenticated, active, expected) -> None:
        """The epoch middleware signs a banned or deleted account out before
        the view runs; the view checks standing too, so it does not rest on
        the middleware being installed and in order."""
        from types import SimpleNamespace

        from core.api import signed_in

        user = SimpleNamespace(is_authenticated=authenticated, is_active=active)
        assert signed_in(SimpleNamespace(user=user)) is expected

    def test_a_forged_session_cookie_is_signed_out(self, client, router) -> None:
        router(long_router())
        client.cookies[settings.SESSION_COOKIE_NAME] = "forged0123456789abcdefghijklmnop"
        assert post(client, long_body(160)).status_code == 409

    def test_the_figures_are_the_contracts(self) -> None:
        """Written as numbers, because every other test here reads them from
        the module and so moves with them."""
        from core.api import CONFIRM_SPAN_M, MAX_SPAN_M

        assert (CONFIRM_SPAN_M, MAX_SPAN_M) == (150_000, 200_000)

    def test_the_409_is_in_the_schema(self, client) -> None:
        operation = client.get("/api/openapi.json").json()["paths"][ROUTE_PATH]["post"]
        assert "409" in operation["responses"]


def sign_in(client, monkeypatch, user):
    """Through the real Discord flow, so the epoch middleware finds its row."""
    from django.urls import reverse

    from core.auth_views import STATE_SESSION_KEY

    monkeypatch.setattr(
        "core.auth_views.exchange_code",
        lambda code: (user.discord_user_id, "identify"),
        raising=False,
    )
    client.get(reverse("login"))
    state = client.session[STATE_SESSION_KEY]["state"]
    response = client.get(reverse("login-callback"), {"state": state, "code": "abc"})
    assert response.status_code == 302
    return client


@db
class TestUnexpectedErrors:
    @pytest.mark.parametrize("debug", [False, True])
    def test_an_unexpected_error_is_a_fixed_500(
        self, debug, client, segments, router, core_log
    ) -> None:
        """DJANGO_DEBUG=1 is the documented posture of a local stack on :80,
        and Django's debug page would hand a stranger the SQL and the paths.
        The traceback goes to the log instead, where the operator reads it."""

        def breaks(url, payload, timeout):
            raise RuntimeError("SELECT secret FROM somewhere /home/operator")

        router(breaks)
        with override_settings(DEBUG=debug):
            response = post(client, good_body())
        assert response.status_code == 500
        assert set(response.json()) == {"error"}
        assert b"secret" not in response.content
        assert b"Traceback" not in response.content
        assert_logged_with_traceback(core_log, RuntimeError)


@pytest.fixture
def core_log(caplog):
    """caplog, also fed by the `core` loggers, which do not propagate to root."""
    logger = logging.getLogger("core")
    logger.addHandler(caplog.handler)
    try:
        yield caplog
    finally:
        logger.removeHandler(caplog.handler)


def assert_logged_with_traceback(caplog, kind) -> None:
    logged = [r for r in caplog.records if r.name == "core.api" and r.levelname == "ERROR"]
    assert logged, "the failure is not in the log"
    assert any(r.exc_info and r.exc_info[0] is kind for r in logged)


@db
class TestContentType:
    @pytest.mark.parametrize(
        "content_type", ["application/json; charset=utf-8", "Application/JSON", " application/json"]
    )
    def test_the_json_type_is_accepted_however_it_is_written(
        self, content_type, client, segments, router
    ) -> None:
        router(standard_router())
        response = post(client, json.dumps(good_body()), content_type=content_type)
        assert response.status_code == 200

    def test_a_body_of_exactly_the_limit_is_accepted(self, client, segments, router) -> None:
        from core.api import ROUTE_MAX_BODY_BYTES

        router(standard_router())
        body = json.dumps(good_body())
        body += " " * (ROUTE_MAX_BODY_BYTES - len(body.encode()))
        assert len(body.encode()) == ROUTE_MAX_BODY_BYTES
        assert post(client, body).status_code == 200

    def test_one_byte_over_the_limit_is_refused(self, client, router) -> None:
        # POST /api/route's limit, which leaves room for a line to follow (`RouteIn.follow`).
        from core.api import ROUTE_MAX_BODY_BYTES

        body = json.dumps(good_body())
        body += " " * (ROUTE_MAX_BODY_BYTES + 1 - len(body.encode()))
        refused_before_the_router(client, router, body)


def other_connection():
    """A database connection of its own, as another worker's, in autocommit."""
    import psycopg2

    db_settings = connection.settings_dict
    other = psycopg2.connect(
        dbname=db_settings["NAME"],
        user=db_settings["USER"],
        password=db_settings["PASSWORD"],
        host=db_settings["HOST"],
        port=db_settings["PORT"],
    )
    other.autocommit = True
    return other


def hold_slots(pairs):
    """Take advisory locks on a connection of its own, as another worker would."""
    other = other_connection()
    with other.cursor() as cursor:
        for pair in pairs:
            cursor.execute("SELECT pg_advisory_lock(%s, %s)", list(pair))
    return _Holder(other)


class _Holder:
    """The other worker's connection. Its close() lets the locks go before it hangs up: a
    closed connection's locks are freed only when its server process exits, a moment after
    close() returns, so a request sent straight after could still find every slot taken."""

    def __init__(self, conn) -> None:
        self._conn = conn

    def close(self) -> None:
        try:
            with self._conn.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock_all()")
        finally:
            self._conn.close()


def our_advisory_locks() -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()"
        )
        return cursor.fetchone()[0]


@db
class TestInFlight:
    """Routing takes a slot for as long as it runs, so a burst of long routes -
    each inside the per-minute count - cannot take every gunicorn worker."""

    def client_slots(self, address: str):
        from core import ratelimit

        limit = ratelimit.ROUTING_IN_FLIGHT
        key = ratelimit._client_lock_id(ratelimit.client_key(address))
        return [
            (ratelimit._LOCK_CLASS_CLIENT + limit.scope_id * 64 + slot, key)
            for slot in range(limit.per_client)
        ]

    def deployment_slots(self):
        from core import ratelimit

        limit = ratelimit.ROUTING_IN_FLIGHT
        return [(ratelimit._LOCK_CLASS_TOTAL + limit.scope_id, s) for s in range(limit.total)]

    def test_a_client_with_its_slots_taken_is_429(self, client, segments, router) -> None:
        router(standard_router())
        other = hold_slots(self.client_slots("198.51.100.20"))
        try:
            refused = post(client, good_body(), HTTP_X_FORWARDED_FOR="198.51.100.20")
            allowed = post(client, good_body(), HTTP_X_FORWARDED_FOR="198.51.100.21")
        finally:
            other.close()
        assert refused.status_code == 429
        assert int(refused["Retry-After"]) >= 1
        assert set(refused.json()) == {"error"}
        assert allowed.status_code == 200

    @override_settings(ROUTING_CONCURRENCY=6)
    def test_one_slot_of_the_clients_is_enough(self, client, segments, router) -> None:
        router(standard_router())
        other = hold_slots(self.client_slots("198.51.100.22")[:-1])
        try:
            response = post(client, good_body(), HTTP_X_FORWARDED_FOR="198.51.100.22")
        finally:
            other.close()
        assert response.status_code == 200

    def test_a_deployment_with_every_slot_taken_is_503(self, client, segments, router) -> None:
        fake = router(standard_router())
        other = hold_slots(self.deployment_slots())
        try:
            refused = post(client, good_body())
        finally:
            other.close()
        assert refused.status_code == 503
        assert int(refused["Retry-After"]) >= 1
        assert fake.calls == []
        assert post(client, good_body()).status_code == 200

    def test_the_slots_are_released_after_the_request(self, client, segments, router) -> None:
        router(standard_router())
        assert post(client, good_body()).status_code == 200
        assert our_advisory_locks() == 0

    def test_the_slots_are_released_after_a_failure(self, client, segments, router) -> None:
        def breaks(url, payload, timeout):
            raise RuntimeError("boom")

        router(breaks)
        assert post(client, good_body()).status_code == 500
        assert our_advisory_locks() == 0

    def test_the_slot_figures_are_the_agreed_ones(self) -> None:
        """Two per client, the second only while two of the api's slots would
        stay free after it. Written as numbers, because every other test here
        reads them from the module and so moves with them."""
        from core import ratelimit

        assert ratelimit.ROUTING_IN_FLIGHT.per_client == 2
        assert ratelimit.ROOM_FOR_OTHERS == 2

    def long_slots(self, address: str | None = None):
        from core import ratelimit

        limit = ratelimit.LONG_ROUTING_IN_FLIGHT
        if address is None:
            return [(ratelimit._LOCK_CLASS_TOTAL + limit.scope_id, s) for s in range(limit.total)]
        key = ratelimit._client_lock_id(ratelimit.client_key(address))
        return [(ratelimit._LOCK_CLASS_CLIENT + limit.scope_id * 64, key)]

    @pytest.mark.usefixtures("everyday_at_the_middle")
    def test_a_second_long_ride_in_the_deployment_is_503(self, client, segments, router) -> None:
        fake = router(long_router())
        other = hold_slots(self.long_slots())
        try:
            refused = post(client, long_body(160, confirm_long=True))
            short = post(client, good_body())
        finally:
            other.close()
        assert refused.status_code == 503
        assert int(refused["Retry-After"]) >= 1
        assert refused.json()["code"] == "long_queued"
        assert short.status_code == 200, "an ordinary plan is not held up by a long one"
        assert fake.endpoints() == ["route", "trace_attributes"]

    def test_a_second_long_ride_from_one_client_is_429(self, client, segments, router) -> None:
        router(long_router())
        other = hold_slots(self.long_slots("198.51.100.40"))
        try:
            refused = post(
                client, long_body(160, confirm_long=True), HTTP_X_FORWARDED_FOR="198.51.100.40"
            )
            elsewhere = post(
                client, long_body(160, confirm_long=True), HTTP_X_FORWARDED_FOR="198.51.100.41"
            )
        finally:
            other.close()
        assert refused.status_code == 429
        assert "long ride" in refused.json()["error"]
        assert elsewhere.status_code == 200

    def test_a_signed_in_long_ride_takes_the_long_slot_too(
        self, client, segments, router, monkeypatch
    ) -> None:
        from core.models import User

        router(long_router())
        sign_in(client, monkeypatch, User.objects.create(discord_user_id=4404))
        other = hold_slots(self.long_slots())
        try:
            assert post(client, long_body(160)).status_code == 503
        finally:
            other.close()

    @override_settings(ROUTING_CONCURRENCY=3)
    def test_a_long_ride_is_not_held_up_by_ordinary_ones(self, client, segments, router) -> None:
        """The long slots are a separate pool: ordinary routes holding some of the ordinary
        slots leave the long slot free, while one slot stays free beside its own."""
        router(long_router())
        other = hold_slots(self.deployment_slots()[:-2])
        try:
            response = post(client, long_body(160, confirm_long=True))
        finally:
            other.close()
        assert response.status_code == 200

    @override_settings(ROUTING_CONCURRENCY=3)
    def test_a_long_ride_waits_its_turn_for_the_last_ordinary_slot(
        self, client, segments, router
    ) -> None:
        """Stephen, 2026-12-22: under load short plans come first, so a long ride that would
        take the last slot is told to come back (503 `long_queued`) and plans nothing."""
        fake = router(long_router())
        other = hold_slots(self.deployment_slots()[:-1])
        try:
            response = post(client, long_body(160, confirm_long=True))
        finally:
            other.close()
        assert response.status_code == 503 and response.json()["code"] == "long_queued"
        assert fake.endpoints() == []

    def test_the_long_slots_are_released(self, client, segments, router) -> None:
        router(long_router())
        assert post(client, long_body(160, confirm_long=True)).status_code == 200
        assert our_advisory_locks() == 0

    def test_a_long_ride_counts_once_against_the_budget(self, client, segments, router) -> None:
        from core.models import RateLimitWindow

        router(long_router())
        post(client, long_body(160, confirm_long=True), HTTP_X_FORWARDED_FOR="198.51.100.42")
        assert list(RateLimitWindow.objects.values_list("hits", flat=True)) == [1]

    def test_one_long_ride_at_a_time(self) -> None:
        from core import ratelimit

        assert ratelimit.LONG_ROUTING_IN_FLIGHT.per_client == 1
        assert ratelimit.LONG_ROUTING_IN_FLIGHT.total == 1

    @override_settings(ROUTING_CONCURRENCY=3)
    def test_a_second_route_is_refused_when_the_pool_is_nearly_full(
        self, client, segments, router
    ) -> None:
        """Review round 2: on the default pool of three, one address holding two
        routes and another holding one fill it. A client's second slot must
        leave room for others, so filling the pool takes three addresses."""
        router(standard_router())
        # The client's first route, in flight: a client slot and a deployment slot.
        other = hold_slots(self.client_slots("198.51.100.50")[:1] + self.deployment_slots()[:1])
        try:
            response = post(client, good_body(), HTTP_X_FORWARDED_FOR="198.51.100.50")
        finally:
            other.close()
        assert response.status_code == 429
        assert our_advisory_locks() == 0, "a refused request holds nothing"

    @override_settings(ROUTING_CONCURRENCY=3)
    def test_filling_the_default_pool_takes_three_addresses(self, client, segments, router) -> None:
        """Two addresses each holding a route leave the third slot to a new
        address, not to a second route from either of them."""
        router(standard_router())

        holders = []
        try:
            for address in ("198.51.100.60", "198.51.100.61"):
                holders.append(
                    hold_slots(
                        self.client_slots(address)[:1] + [self.deployment_slots()[len(holders)]]
                    )
                )
            third_from_a_holder = post(client, good_body(), HTTP_X_FORWARDED_FOR="198.51.100.60")
            third_from_a_new_address = post(
                client, good_body(), HTTP_X_FORWARDED_FOR="198.51.100.62"
            )
        finally:
            for other in holders:
                other.close()
        assert third_from_a_holder.status_code == 429
        assert third_from_a_new_address.status_code == 200

    @pytest.mark.parametrize("total", [4, 6])
    def test_a_second_route_is_granted_while_the_pool_is_roomy(
        self, total, client, segments, router
    ) -> None:
        """On a pool of four, a second route leaves exactly two free: enough."""
        router(standard_router())
        with override_settings(ROUTING_CONCURRENCY=total):
            other = hold_slots(self.client_slots("198.51.100.51")[:1] + self.deployment_slots()[:1])
            try:
                response = post(client, good_body(), HTTP_X_FORWARDED_FOR="198.51.100.51")
                left = our_advisory_locks()
            finally:
                other.close()
        assert response.status_code == 200
        assert left == 0, "the second slot is released like the first (review round 3, N54)"

    @override_settings(ROUTING_CONCURRENCY=4)
    def test_locks_in_another_database_do_not_count(self, client, segments, router) -> None:
        """Review round 3: advisory locks are per database, and so is taking a
        slot, but pg_locks shows the whole server's. Another database's locks
        in the same classes - a second deployment, a parallel test run - must
        not make this pool look fuller than it is."""
        import psycopg2

        from core import ratelimit

        router(standard_router())
        db_settings = connection.settings_dict
        elsewhere = psycopg2.connect(
            dbname="postgres",
            user=db_settings["USER"],
            password=db_settings["PASSWORD"],
            host=db_settings["HOST"],
            port=db_settings["PORT"],
        )
        elsewhere.autocommit = True
        limit = ratelimit.ROUTING_IN_FLIGHT
        try:
            with elsewhere.cursor() as cursor:
                for slot in range(limit.total):
                    cursor.execute(
                        "SELECT pg_advisory_lock(%s, %s)",
                        [ratelimit._LOCK_CLASS_TOTAL + limit.scope_id, slot],
                    )
            # Here, the client's first route and one of four deployment slots:
            # a second route leaves two free, which is room enough.
            other = hold_slots(self.client_slots("198.51.100.71")[:1] + self.deployment_slots()[:1])
            try:
                response = post(client, good_body(), HTTP_X_FORWARDED_FOR="198.51.100.71")
            finally:
                other.close()
        finally:
            elsewhere.close()
        assert response.status_code == 200

    @pytest.mark.parametrize(
        ("workers", "slots"), [(None, 3), (1, 1), (2, 1), (3, 1), (5, 1), (7, 3), (9, 5)]
    )
    def test_the_pool_is_the_workers_less_two_and_never_empty(self, workers, slots) -> None:
        """The worker count less two and less the geocoding slots (2), so the
        two pools together leave two workers free; an empty pool would refuse
        every route with 503, so a small count still gets one slot and leaves
        fewer free."""
        from config.settings import routing_concurrency

        assert routing_concurrency(None if workers is None else str(workers)) == slots

    def test_the_setting_is_read_from_the_environment(self, monkeypatch) -> None:
        """The settings module run afresh with WEB_CONCURRENCY set, since the
        suite's own environment usually leaves it unset."""
        import runpy

        import config.settings as module

        monkeypatch.setenv("WEB_CONCURRENCY", "9")
        assert runpy.run_path(module.__file__)["ROUTING_CONCURRENCY"] == 5

    @pytest.mark.parametrize(("total", "held", "status"), [(1, 1, 503), (4, 3, 200)])
    def test_the_pool_follows_the_setting(
        self, total, held, status, client, segments, router
    ) -> None:
        """Not only at the default: the entrypoint gives cores*2+1 workers
        when WEB_CONCURRENCY is unset, so the pool is whatever that makes it."""
        from core import ratelimit

        router(standard_router())
        limit = ratelimit.ROUTING_IN_FLIGHT
        with override_settings(ROUTING_CONCURRENCY=total):
            other = hold_slots(
                [(ratelimit._LOCK_CLASS_TOTAL + limit.scope_id, s) for s in range(held)]
            )
            try:
                assert post(client, good_body()).status_code == status
            finally:
                other.close()

    @override_settings(LONG_ROUTING_CONCURRENCY=2)
    def test_the_long_pool_follows_its_setting(self, client, segments, router) -> None:
        router(long_router())
        other = hold_slots(self.long_slots()[:1])
        try:
            assert post(client, long_body(160, confirm_long=True)).status_code == 200
        finally:
            other.close()

    def test_the_count_comes_before_the_slots(self, client, segments, router) -> None:
        """A request refused for want of a slot has still spent its count, so
        retrying into a busy pool is not free."""
        from core.models import RateLimitWindow

        router(standard_router())
        other = hold_slots(self.deployment_slots())
        try:
            statuses = [
                post(client, good_body(), HTTP_X_FORWARDED_FOR="198.51.100.45").status_code
                for _ in range(3)
            ]
        finally:
            other.close()
        assert statuses == [503] * 3
        assert list(RateLimitWindow.objects.values_list("hits", flat=True)) == [3]

    def test_the_content_type_comes_before_the_slots(self, client, router) -> None:
        """A cross-site text/plain POST is refused before it can take a slot."""
        router(standard_router())
        other = hold_slots(self.deployment_slots())
        try:
            response = post(client, json.dumps(good_body()), content_type="text/plain")
        finally:
            other.close()
        assert response.status_code == 400

    def test_the_confirmation_comes_before_the_long_slot(self, client, router) -> None:
        """An unconfirmed long ride is asked to confirm even while the long
        slot is busy: asking costs nothing, and the 409 is the useful answer."""
        router(long_router())
        other = hold_slots(self.long_slots())
        try:
            assert post(client, long_body(160)).status_code == 409
        finally:
            other.close()

    def test_a_request_holds_its_slots_while_it_runs(self, client, segments, router) -> None:
        """In autocommit a transaction-scoped lock would end with its own
        statement: the request must still hold both slots when the router is
        asked."""
        fake = standard_router()
        seen = []

        def watching(url, payload, timeout):
            seen.append(our_advisory_locks())
            return fake(url, payload, timeout)

        router(watching)
        assert post(client, good_body()).status_code == 200
        assert seen and all(n == 2 for n in seen), seen

    def test_a_long_ride_holds_both_pools_while_it_runs(self, client, segments, router) -> None:
        fake = long_router()
        seen = []

        def watching(url, payload, timeout):
            seen.append(our_advisory_locks())
            return fake(url, payload, timeout)

        router(watching)
        assert post(client, long_body(160, confirm_long=True)).status_code == 200
        assert seen and all(n == 4 for n in seen), seen
        assert our_advisory_locks() == 0

    def test_a_503_leaves_no_slot_behind(self, client, segments, router) -> None:
        router(standard_router())
        other = hold_slots(self.deployment_slots())
        try:
            assert post(client, good_body()).status_code == 503
            assert our_advisory_locks() == 0
        finally:
            other.close()

    def test_a_refused_long_ride_leaves_no_slot_behind(self, client, segments, router) -> None:
        router(long_router())
        other = hold_slots(self.long_slots() + self.long_slots("198.51.100.43"))
        try:
            assert post(client, long_body(160, confirm_long=True)).status_code == 503
            assert our_advisory_locks() == 0
        finally:
            other.close()
        other = hold_slots(self.long_slots("198.51.100.44"))
        try:
            response = post(
                client, long_body(160, confirm_long=True), HTTP_X_FORWARDED_FOR="198.51.100.44"
            )
            assert response.status_code == 429
            assert our_advisory_locks() == 0
        finally:
            other.close()

    def test_a_long_ride_that_fails_releases_its_slots(self, client, segments, router) -> None:
        def breaks(url, payload, timeout):
            raise RuntimeError("boom")

        router(breaks)
        assert post(client, long_body(160, confirm_long=True)).status_code == 500
        assert our_advisory_locks() == 0

    def test_a_view_that_raises_still_releases(self) -> None:
        """The decorator is for other views too (the stress tiles). On a plain
        Django view nothing turns the exception into a response first."""
        from django.test import RequestFactory

        from core import ratelimit

        @ratelimit.in_flight_limited(ratelimit.ROUTING_IN_FLIGHT)
        def boom(request):
            raise RuntimeError("boom")

        with pytest.raises(RuntimeError):
            boom(RequestFactory().post("/x", REMOTE_ADDR="203.0.113.9"))
        assert our_advisory_locks() == 0

    def test_a_failure_while_taking_slots_holds_nothing(self, monkeypatch) -> None:
        """The deployment slot is taken before the client's; a database error
        between the two must not leave the first held on a pooled connection."""
        from django.db.utils import OperationalError
        from django.test import RequestFactory

        from core import ratelimit

        real = ratelimit._try
        calls = []

        def second_fails(cursor, pair):
            calls.append(pair)
            if len(calls) > 1:
                raise OperationalError("server closed the connection unexpectedly")
            return real(cursor, pair)

        monkeypatch.setattr(ratelimit, "_try", second_fails)
        with pytest.raises(OperationalError):
            ratelimit.acquire(
                RequestFactory().post("/x", REMOTE_ADDR="203.0.113.9"),
                ratelimit.ROUTING_IN_FLIGHT,
            )
        assert len(calls) == 2
        assert our_advisory_locks() == 0

    def test_a_release_whose_close_fails_too_does_not_raise(self, monkeypatch) -> None:
        """Django drops a connection whose close failed, so the locks go with
        it; the request that was planned is still answered."""
        from django.db.utils import InterfaceError

        from core import ratelimit

        def fails():
            raise InterfaceError("connection already closed")

        monkeypatch.setattr(connection, "cursor", fails)
        monkeypatch.setattr(connection, "close", fails)
        ratelimit.release([(ratelimit._LOCK_CLASS_TOTAL + 9, 0)])

    def test_a_release_that_fails_does_not_fail_the_request(self, monkeypatch, core_log) -> None:
        """A route that was planned is answered even if a release fails; the
        failure is logged, the other slots are still released, and the
        connection is closed, which ends any lock it still held."""
        from django.db.utils import InterfaceError

        from core import ratelimit

        pairs = [(ratelimit._LOCK_CLASS_TOTAL + 9, 0), (ratelimit._LOCK_CLASS_TOTAL + 9, 1)]
        with connection.cursor() as cursor:
            for pair in pairs:
                cursor.execute("SELECT pg_advisory_lock(%s, %s)", list(pair))
            cursor.execute("SELECT pg_backend_pid()")
            backend = cursor.fetchone()[0]
        real_cursor = connection.cursor
        attempts = []

        def first_fails():
            attempts.append(1)
            if len(attempts) == 1:
                raise InterfaceError("connection already closed")
            return real_cursor()

        monkeypatch.setattr(connection, "cursor", first_fails)
        ratelimit.release(pairs)
        monkeypatch.undo()
        assert any(
            r.name == "core.ratelimit" and r.levelname == "WARNING" for r in core_log.records
        )
        assert our_advisory_locks() == 0
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM pg_stat_activity WHERE pid = %s", [backend])
            assert cursor.fetchone()[0] == 0, "the connection that failed is closed"


class TestTransportEdges:
    def test_a_client_error_that_is_not_json_is_still_a_refusal(self, server) -> None:
        url = server(404, b"<html>not here</html>")
        with pytest.raises(routing.RouterRefused) as refused:
            routing._transport(url, {}, 5)
        assert (refused.value.status, refused.value.code) == (404, None)


def test_the_attribution_names_dc_open_data_its_licence_and_the_change() -> None:
    """CC BY 4.0 section 3(a)(1)(B): an adaptation says it was modified and links the
    licence. One brief credit covers the District's layers (DDOT's volume and CBD, the
    Capitol grounds, the Roadway Block: OWNER-DECISIONS 306), docs/SOURCES.md each."""
    dc = [line for line in routing.ATTRIBUTION if "DC Open Data" in line]
    assert len(dc) == 1
    assert "CC BY 4.0" in dc[0] and "adapted" in dc[0]
    assert "creativecommons.org/licenses/by/4.0" in dc[0]
    assert any("USGS" in line for line in routing.ATTRIBUTION)
    assert not any("courtesy" in line for line in routing.ATTRIBUTION)
    sources = (Path(__file__).resolve().parents[1] / "docs" / "SOURCES.md").read_text()
    for layer in (
        "2024 Traffic Volume",
        "DDOT Central Business District",
        "Architect of the Capitol",
        "Roadway Block",
    ):
        assert layer in sources


def test_the_attribution_credits_the_agency_street_layers_as_their_licences_ask() -> None:
    """DC's Roadway Block is CC BY 4.0 (OWNER-DECISIONS 151): named, adapted, with the
    licence linked, and it supplies traffic counts where no count layer reached a street.
    Baltimore's layers are open by city code and carry the owner's credit line
    (OWNER-DECISIONS 159). Montgomery County Planning is credited in the same change as
    the Avoid rows derived from its layer (OWNER-DECISIONS 181), in the words its
    licence asks for: "attribution to the Montgomery County Planning Department"."""
    assert "DC Open Data (CC BY 4.0, adapted)" in " ".join(routing.ATTRIBUTION)
    baltimore = [line for line in routing.ATTRIBUTION if "Baltimore" in line]
    assert baltimore == ["Open Baltimore"]
    montgomery = [line for line in routing.ATTRIBUTION if "Montgomery" in line]
    assert montgomery == ["Montgomery County Planning Department"]


@db
@pytest.mark.parametrize("debug", [False, True])
def test_a_failure_in_the_limits_is_a_fixed_500_too(debug, client, monkeypatch, core_log) -> None:
    """The limits run around Ninja's own handling, so a database that fails
    inside them - the first thing a request touches - must not reach Django's
    debug page either."""
    from core import ratelimit

    def breaks(limit, client_id):
        raise RuntimeError("could not connect to server at /var/run/postgresql secret")

    monkeypatch.setattr(ratelimit, "hit", breaks)
    with override_settings(DEBUG=debug):
        response = post(client, good_body())
    assert response.status_code == 500
    assert set(response.json()) == {"error"}
    assert b"secret" not in response.content
    assert_logged_with_traceback(core_log, RuntimeError)


@db
def test_a_piece_is_placed_at_its_middle_not_its_end(client, segments, router) -> None:
    """One stretch, two segments of one way meeting just past its middle: the
    piece belongs to the segment its middle lies on, not the one at its end."""
    a, b = (-77.05, LAT), (-77.04, LAT)
    boundary = (-77.0448, LAT)
    with connection.cursor() as cursor:
        for ordinal, tier, line in ((0, 2, (a, boundary)), (1, 4, (boundary, b))):
            wkt = "LINESTRING(" + ", ".join(f"{lon} {lat}" for lon, lat in line) + ")"
            cursor.execute(
                f"INSERT INTO {segments}.segment (osm_way_id, ordinal, geometry, stress_tier, "
                "stress_rule) VALUES (808, %s, ST_GeomFromText(%s, 4326), %s, 'test')",
                [ordinal, wkt, tier],
            )
    router(one_edge_router([a, b], [(808, 0, 1, 0.9)], 0.9))
    stress = post(client, good_body()).json()["stress_m"]
    assert stress["2"] == pytest.approx(900.0, abs=0.5)


@db
@pytest.mark.usefixtures("everyday_at_the_middle")
def test_every_failed_leg_adds_its_length(client, segments, router) -> None:
    legs = [VERTICES[:2], VERTICES[1:3], VERTICES[2:4]]
    router(
        FakeRouter(
            {
                "route": route_answer(
                    [(legs[0], 0.9, [1.0]), (legs[1], 0.4, [1.0]), (legs[2], 0.6, [1.0])]
                ),
                # Each failed leg is refused three times (audit round 3, S29): its edge
                # walk, its close map snap and its plain map snap.
                "trace_attributes": [
                    trace_answer(legs[0], [(101, 0, 1, 0.9)]),
                    *[routing.RouterRefused(400, 443, "no")] * 6,
                ],
            }
        )
    )
    points = [list(VERTICES[0]), list(VERTICES[1]), list(VERTICES[2]), list(VERTICES[3])]
    stress = post(client, {"points": points, "preset": "default"}).json()["stress_m"]
    assert stress["3"] == pytest.approx(900.0, abs=0.5)
    assert stress["unknown"] == pytest.approx(1000.0, abs=0.5)


def test_a_trace_in_miles_is_converted() -> None:
    trace = trace_answer([VERTICES[0], VERTICES[1]], [(101, 0, 1, 1.0)])
    trace["units"] = "miles"
    assert sum(p.metres for p in routing.pieces_of_trace(trace)) == pytest.approx(1609.344)


def test_the_refusals_name_miles_first_and_kilometres_in_brackets() -> None:
    """OWNER-DECISIONS 85: US customary first in every sentence a rider reads."""
    from core.api import MAX_SPAN_M, too_long

    assert MAX_SPAN_M == 200_000
    assert too_long().startswith("the route is longer than 124 mi (200 km) in straight lines")


@db
class TestSurfaceOfPieces:
    """OWNER-DECISIONS 280 (review SF5): `classify` reads the segment's surface
    beside its tier and facility, still a pair to every reader that unpacks it."""

    def test_classify_carries_is_unpaved(self, segments) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {segments}.segment SET is_unpaved = (ordinal = 1) WHERE osm_way_id = 202"
            )
            cursor.execute(
                f"UPDATE {segments}.segment SET is_unpaved = NULL WHERE osm_way_id = 101"
            )
        pieces = [
            routing.Piece(101, -77.045, LAT, 100.0),
            routing.Piece(202, -77.0375, LAT, 100.0),
            routing.Piece(202, -77.025, LAT, 100.0),
        ]
        classes = routing.classify(pieces, "weekday_offpeak")
        assert [c.unpaved for c in classes] == [None, False, True]
        assert [c[0] for c in classes] == ["3", "1", "4"] and all(len(c) == 2 for c in classes)
        tier, facility = classes[2]
        assert tier == "4" and classes[2] == (tier, facility)

    def test_classify_carries_is_rough_and_the_sections_split_gravel_from_dirt(
        self, segments
    ) -> None:
        """The owner, 2026-10-21: "Maybe make natural surface trails brown and gravel grey?"
        An unpaved section says whether it is rough (brown) or not (gravel grey)."""
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {segments}.segment SET is_unpaved = true WHERE osm_way_id = 202"
            )
            cursor.execute(
                f"UPDATE {segments}.segment SET is_rough = (ordinal = 1) WHERE osm_way_id = 202"
            )
        pieces = [
            routing.Piece(202, -77.0375, LAT, 100.0),
            routing.Piece(202, -77.025, LAT, 100.0),
        ]
        classes = routing.classify(pieces, "weekday_offpeak")
        assert [c.unpaved for c in classes] == [True, True]
        assert [c.rough for c in classes] == [False, True]
        stretches = [
            (p.metres, *c, c.unpaved, c.rpm, False, c.half, c.rough)
            for p, c in zip(pieces, classes, strict=True)
        ]
        spans = routing.stress_spans(stretches)
        assert [(s["unpaved"], s.get("rough")) for s in spans] == [(True, False), (True, True)]
        # A paved section carries no roughness, and an older stretch with none is unknown.
        paved = routing.stress_spans([(100.0, "2", "none", False)])
        assert "rough" not in paved[0]
        assert routing.stress_spans([(100.0, "2", "none", True)])[0]["rough"] is None

    def test_classify_carries_sidewalk_and_the_sections_split_at_it(self, segments) -> None:
        """The owner, 2026-12-10: "Sidewalks on paths still show up as red. Let's make it clear
        that this is a sidewalk, not a stressful road", then "Maybe make it grey with dashes, so
        it looks like concrete?". A last-resort sidewalk with no override row is a section of its
        own that says `sidewalk`; one an override row rates is not, nor is a road."""
        from routemaker import sidewalks

        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {segments}.segment SET stress_rule = %s, stress_tier = 4"
                " WHERE osm_way_id = 202",
                [sidewalks.LAST_RESORT_RULE],
            )
        pieces = [
            routing.Piece(101, -77.045, LAT, 100.0),
            routing.Piece(202, -77.0375, LAT, 100.0),
            routing.Piece(202, -77.025, LAT, 100.0),
        ]
        classes = routing.classify(pieces, "weekday_offpeak")
        assert [c.sidewalk for c in classes] == [False, True, True]
        stretches = [
            (p.metres, *c, c.unpaved, c.rpm, False, c.half, c.rough, c.sidewalk)
            for p, c in zip(pieces, classes, strict=True)
        ]
        spans = routing.stress_spans(stretches)
        assert [(s["tier"], s.get("sidewalk")) for s in spans] == [(3, None), (4, True)]
        # A road at the sidewalk's level beside it is still a road: the sections split.
        split = routing.stress_spans(
            [
                (100.0, "4", "none", False, None, False, False, None, False),
                (100.0, "4", "none", False, None, False, False, None, True),
            ]
        )
        assert [s.get("sidewalk") for s in split] == [None, True]
        # Avoid is never split off as a sidewalk: it keeps its own look.
        avoid = routing.stress_spans([(100.0, "5", "none", False, None, False, False, None, True)])
        assert avoid[0]["tier"] == 5 and "sidewalk" not in avoid[0]

    def test_a_sidewalk_an_override_rates_is_not_drawn_as_one(self, segments) -> None:
        from routemaker import sidewalks

        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {segments}.segment SET stress_rule = %s, stress_adjustment_id = 'r1'"
                " WHERE osm_way_id = 202",
                [sidewalks.LAST_RESORT_RULE],
            )
        classes = routing.classify([routing.Piece(202, -77.0375, LAT, 100.0)], "weekday_offpeak")
        assert classes[0].sidewalk is False

    def test_the_no_trail_graph_keeps_the_surface(self, segments) -> None:
        """Mutation review X31: a ride on the no-trail variant (Group Ride, trails off)
        still says which pieces are unpaved."""
        with connection.cursor() as cursor:
            cursor.execute(f"UPDATE {segments}.segment SET is_unpaved = true")
        pieces = [routing.Piece(101, -77.045, LAT, 100.0), routing.Piece(202, -77.0375, LAT, 100.0)]
        classes = routing.classify(pieces, "weekday_offpeak", roadway_only=True)
        assert [c.unpaved for c in classes] == [True, True]

    def test_a_piece_class_pickles_with_its_surface(self) -> None:
        import pickle

        again = pickle.loads(pickle.dumps(routing.PieceClass("2", "path", True)))
        assert again == ("2", "path") and again.unpaved is True

    def test_the_route_description_says_unpaved(self, client, segments, router) -> None:
        router(standard_router())
        plain = post(client, good_body()).json()["description"]
        assert plain and all(e["surface"] is None for e in plain)
        with connection.cursor() as cursor:
            cursor.execute(f"UPDATE {segments}.segment SET is_unpaved = true")
        described = post(client, good_body()).json()["description"]
        # Every stretch on a segment; the trace's last piece matches none.
        stretches = [e for e in described if e["kind"] == "stretch" and e["tier"] is not None]
        assert stretches and all(
            e["surface"] == "unpaved" and e["text"].endswith(", unpaved.") for e in stretches
        ), [(e["surface"], e["text"]) for e in stretches]


@db
class TestHazardsInTheStressQuery:
    """Audit S16: the stress query reads each piece's hazard kinds beside its class, so
    neither the calm search's reading nor the answer asks the same nearest-segment search
    again only for them."""

    PIECES = [
        routing.Piece(101, -77.045, LAT, 100.0),
        routing.Piece(202, -77.0375, LAT, 100.0),
        routing.Piece(202, -77.025, LAT, 100.0),
    ]

    @staticmethod
    def rails_on_the_last(segments) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {segments}.segment SET hazard = 'rails' "
                "WHERE osm_way_id = 202 AND ordinal = 1"
            )
        segment_info.forget_columns()

    def test_classify_reads_the_kinds_as_their_own_query_does(self, segments) -> None:
        self.rails_on_the_last(segments)
        classes = routing.classify(self.PIECES, "weekday_offpeak")
        assert classes.hazards == [(), (), ("rails",)]
        assert classes.hazards == route_hazards.kinds_of(self.PIECES)
        assert [c[0] for c in classes] == ["3", "1", "4"]
        assert routing.hazards_read(classes, self.PIECES) == classes.hazards
        assert routing.hazards_read(list(classes), self.PIECES) is None

    def test_a_table_without_the_column_reads_none_and_still_classifies(self, segments) -> None:
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {segments}.segment DROP COLUMN hazard")
        segment_info.forget_columns()
        classes = routing.classify(self.PIECES, "weekday_offpeak")
        assert classes.hazards is None and [c[0] for c in classes] == ["3", "1", "4"]

    def test_a_bad_value_loses_the_hazards_never_the_reading(self, segments, monkeypatch) -> None:
        self.rails_on_the_last(segments)

        def broken(value):
            raise ValueError("bad hazard")

        monkeypatch.setattr(route_hazards.hazards, "decode", broken)
        classes = routing.classify(self.PIECES, "weekday_offpeak")
        assert classes.hazards == [(), (), ()] and [c[0] for c in classes] == ["3", "1", "4"]

    def test_the_answer_says_the_hazard_without_a_query_of_its_own(
        self, client, segments, router, monkeypatch
    ) -> None:
        self.rails_on_the_last(segments)
        asked = []
        real = route_hazards.kinds_of

        def kinds_of(pieces):
            asked.append(len(pieces))
            return real(pieces)

        monkeypatch.setattr(route_hazards, "kinds_of", kinds_of)
        router(standard_router())
        found = post(client, good_body()).json()["road_hazards"]
        assert [h["kinds"] for h in found] == [["rails"]]
        assert asked == []


@db
class TestScenicAndAdjustmentsInTheStressQuery:
    """Audit S17: the stress query also reads each piece's scenic designations and stress
    adjustment, so the answer asks neither nearest-segment search again; the adjustments'
    totals are rebuilt in Python by their own query's rules, and those queries stay the
    fallback."""

    PIECES = [
        routing.Piece(101, -77.045, LAT, 100.0),
        routing.Piece(202, -77.0375, LAT, 40.0),
        routing.Piece(202, -77.025, LAT, 25.0),
        # No segment of its way: left out of the adjustments, as their inner join does.
        routing.Piece(999, -77.03, LAT, 60.0),
        routing.Piece(101, -77.045, LAT, 10.5),
        routing.Piece(202, -77.0375, LAT, 2.25),
    ]

    @staticmethod
    def marked(segments) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {segments}.segment SET scenic = ' Rustic Road (Montgomery County) ',"
                " stress_adjustment_id = 'a-stretch', stress_adjustment_direction = 'up',"
                " stress_adjustment_category = 'sightlines',"
                " stress_adjustment_note = 'Off-ramp traffic merges in at a blind corner.',"
                " stress_adjustment_display = 'route_only',"
                " car_free_when = ARRAY['weekend'] WHERE osm_way_id = 101"
            )
            cursor.execute(
                f"UPDATE {segments}.segment SET stress_adjustment_id = 'quiet-one'"
                " WHERE osm_way_id = 202 AND ordinal = 0"
            )
            cursor.execute(
                f"UPDATE {segments}.segment SET scenic = '' WHERE osm_way_id = 202 AND ordinal = 1"
            )
        segment_info.forget_columns()

    def test_classify_reads_them_as_their_own_queries_do(self, segments) -> None:
        from core import route_scenic

        self.marked(segments)
        # A ride time the road is closed to cars in: rated 1, but the adjustment keeps the
        # table's own tier, as its query groups by.
        classes = routing.classify(self.PIECES, "weekend")
        assert [c[0] for c in classes][:2] == ["1", "1"]
        designations = routing.scenic_read(classes, self.PIECES)
        assert designations == route_scenic.designations_of(self.PIECES)
        assert designations == ["Rustic Road (Montgomery County)", None, None, None] + [
            "Rustic Road (Montgomery County)",
            None,
        ]
        read = routing.adjustments_read(classes, self.PIECES)
        assert read == routing.adjustments_used(self.PIECES)
        assert [(a["adjustment_id"], a["tier"], a["length_m"]) for a in read] == [
            ("a-stretch", 3, 110.5),
            ("quiet-one", 1, 42.2),
        ]
        # The long text is kept once, not once a piece.
        assert classes.adjustments[0] is classes.adjustments[4]

    def test_a_timed_closure_reads_as_a_path_only_on_the_graph_that_opens_it(
        self, segments
    ) -> None:
        # Hunt X1 (2026-11-08): the route read a weekend closure as a tier 1 path on every
        # graph, though only the weekend graph prices it so. Before: "1" on E-bike too.
        self.marked(segments)
        token = routing._routed_graph.set("ebike")
        try:
            assert routing.classify(self.PIECES[:1], "weekend")[0][0] == "3"
            routing._routed_graph.set("weekend")
            assert routing.classify(self.PIECES[:1], "weekend")[0][0] == "1"
            # The weekend router down: the plan fell back to the standard graph.
            routing._routed_graph.set("standard")
            assert routing.classify(self.PIECES[:1], "weekend")[0][0] == "3"
        finally:
            routing._routed_graph.reset(token)

    def test_a_table_without_the_columns_reads_none_and_still_classifies(self, segments) -> None:
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {segments}.segment DROP COLUMN scenic")
            cursor.execute(f"ALTER TABLE {segments}.segment DROP COLUMN stress_adjustment_note")
        segment_info.forget_columns()
        classes = routing.classify(self.PIECES[:3], "weekday_offpeak")
        assert [c[0] for c in classes] == ["3", "1", "4"]
        assert classes.scenic is None and classes.adjustments is None
        assert routing.scenic_read(classes, self.PIECES[:3]) is None
        assert routing.adjustments_read(classes, self.PIECES[:3]) is None
        assert routing.adjustments_read(list(classes), self.PIECES[:3]) is None

    @staticmethod
    def counted(monkeypatch) -> list:
        from core import route_scenic

        asked: list = []
        real_scenic = route_scenic.designations_of
        real_adjustments = routing.adjustments_used

        def designations_of(pieces):
            asked.append("scenic")
            return real_scenic(pieces)

        def adjustments_used(pieces):
            asked.append("adjustments")
            return real_adjustments(pieces)

        monkeypatch.setattr(route_scenic, "designations_of", designations_of)
        monkeypatch.setattr(routing, "adjustments_used", adjustments_used)
        return asked

    def test_the_answer_says_them_without_queries_of_their_own(
        self, client, segments, router, monkeypatch
    ) -> None:
        self.marked(segments)
        router(standard_router())
        expected = post(client, good_body()).json()
        asked = self.counted(monkeypatch)
        router(standard_router())
        body = post(client, good_body()).json()
        assert asked == []
        assert [s["designation"] for s in body["scenic_roads"]] == [
            "Rustic Road (Montgomery County)"
        ]
        assert [a["adjustment_id"] for a in body["stress_adjustments"]] == [
            "a-stretch",
            "quiet-one",
        ]
        assert body["scenic_roads"] == expected["scenic_roads"]
        assert body["stress_adjustments"] == expected["stress_adjustments"]

    def test_a_reading_without_them_falls_back_to_their_own_queries(
        self, client, segments, router, monkeypatch
    ) -> None:
        self.marked(segments)
        router(standard_router())
        expected = post(client, good_body()).json()
        real = routing._read_stress

        def older(pieces, when, schema):
            rows, hazards, _side = real(pieces, when, schema)
            return rows, hazards

        monkeypatch.setattr(routing, "_read_stress", older)
        asked = self.counted(monkeypatch)
        router(standard_router())
        body = post(client, good_body()).json()
        assert sorted(set(asked)) == ["adjustments", "scenic"]
        assert body["scenic_roads"] == expected["scenic_roads"]
        assert body["stress_adjustments"] == expected["stress_adjustments"]


@db
class TestTraceReadOncePerPlan:
    """Audit S19: a plan cuts each trace into pieces once and finds its junctions once
    (`routing.trace_reading`); the calm search's reading and the answer share them."""

    @pytest.mark.parametrize(
        "body",
        [
            # The calm search's reading, then the answer.
            {**good_body(), "stress": 100},
            # The hill guards' readings, then the answer.
            {**good_body("novice"), "hills": 0},
            good_body("mass-ride"),
        ],
    )
    def test_each_trace_is_cut_once_and_the_answer_is_the_same(
        self, client, segments, router, monkeypatch, body
    ) -> None:
        router(standard_router())
        before = post(client, body).json()
        cut: dict[int, int] = {}
        real_pieces = routing.pieces_of_trace

        def pieces(trace, *shape):
            cut[id(trace)] = cut.get(id(trace), 0) + 1
            return real_pieces(trace, *shape)

        monkeypatch.setattr(routing, "pieces_of_trace", pieces)
        router(standard_router())
        after = post(client, body).json()
        assert cut and set(cut.values()) == {1}, cut
        assert after.keys() == before.keys()
        for key in ("stress_m", "stress_spans", "description", "intersections", "road_hazards"):
            assert after.get(key) == before.get(key), key


@db
class TestStressReadOncePerPlan:
    """Audit S18: a plan reads each trip's stress once (`routing._stress_memo`): the
    trip a hill-avoiding plan keeps is read by `calmer_or_own`, `no_busier_than_middle` and
    the calm search's reading, each the same search with the same answer."""

    PIECES = TestHazardsInTheStressQuery.PIECES

    @staticmethod
    def counted(monkeypatch) -> list:
        reads: list = []
        real = routing._read_stress

        def read(pieces, when, schema):
            reads.append(when)
            return real(pieces, when, schema)

        monkeypatch.setattr(routing, "_read_stress", read)
        return reads

    @staticmethod
    def in_a_plan(fn):
        """`fn()` with a plan's memo, as `routing.plan` sets it."""
        import contextvars

        def run():
            routing._stress_memo.set({})
            return fn()

        return contextvars.copy_context().run(run)

    def test_a_trip_is_read_once_and_each_reader_gets_its_own_classes(
        self, segments, monkeypatch
    ) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {segments}.segment SET facility = 'lane' WHERE osm_way_id = 101"
            )
            cursor.execute(f"UPDATE {segments}.segment SET hazard = 'rails' WHERE osm_way_id = 202")
        segment_info.forget_columns()
        reads = self.counted(monkeypatch)
        outside = routing.classify(self.PIECES, "weekday_offpeak")

        def twice():
            first = routing.classify(self.PIECES, "weekday_offpeak")
            again = routing.classify(self.PIECES, "weekday_offpeak")
            # The lanes-as-roadway remap is made after the lookup: one reading serves both.
            roadway = routing.classify(self.PIECES, "weekday_offpeak", roadway_only=True)
            return first, again, roadway

        first, again, roadway = self.in_a_plan(twice)
        assert reads == ["weekday_offpeak", "weekday_offpeak"], "once outside, once in the plan"
        assert first == again == outside and first is not again
        assert [c.unpaved for c in first] == [c.unpaved for c in outside]
        assert first.hazards == again.hazards == outside.hazards == [(), ("rails",), ("rails",)]
        assert first.hazards is not again.hazards
        assert [c[1] for c in first] == ["lane", "none", "none"]
        assert [c[1] for c in roadway] == ["none", "none", "none"]

    def test_another_ride_time_or_other_pieces_is_read_again(self, segments, monkeypatch) -> None:
        reads = self.counted(monkeypatch)

        def each():
            routing.classify(self.PIECES, "weekday_offpeak")
            routing.classify(self.PIECES, "weekend")
            routing.classify(self.PIECES[:2], "weekday_offpeak")
            moved = [routing.Piece(101, -77.046, LAT, 100.0), *self.PIECES[1:]]
            routing.classify(moved, "weekday_offpeak")

        self.in_a_plan(each)
        assert len(reads) == 4

    def test_a_reading_cut_short_is_not_remembered(self, segments, monkeypatch) -> None:
        reads = self.counted(monkeypatch)
        real = routing._read_stress

        def late_once(pieces, when, schema):
            if len(reads) == 0:
                reads.append("late")
                raise routing.DeadlineExceeded("a segment table read ran past 10 ms")
            return real(pieces, when, schema)

        monkeypatch.setattr(routing, "_read_stress", late_once)

        def twice():
            with pytest.raises(routing.DeadlineExceeded):
                routing.classify(self.PIECES, "weekday_offpeak")
            return routing.classify(self.PIECES, "weekday_offpeak")

        assert [c[0] for c in self.in_a_plan(twice)] == ["3", "1", "4"]
        assert reads == ["late", "weekday_offpeak"]

    def test_outside_a_plan_nothing_is_remembered(self, segments, monkeypatch) -> None:
        reads = self.counted(monkeypatch)
        routing.classify(self.PIECES, "weekday_offpeak")
        routing.classify(self.PIECES, "weekday_offpeak")
        assert len(reads) == 2 and routing._stress_memo.get() is None

    def test_the_memo_keeps_the_most_recent_and_is_dropped_as_the_plan_ends(
        self, monkeypatch
    ) -> None:
        monkeypatch.setattr(routing, "_read_stress", lambda pieces, when, schema: ([], None))
        seen = []

        def rounds(*args):
            for i in range(routing.STRESS_MEMO_TRIPS + 2):
                routing.classify([routing.Piece(i, -77.0, LAT, 10.0)], "weekday_offpeak")
            memo = routing._stress_memo.get()
            seen.append((memo, len(memo)))
            return {"ok": True}

        monkeypatch.setattr(routing, "_plan_rounds", rounds)
        assert routing.plan([[-77.0, LAT], [-77.01, LAT]], "default") == {"ok": True}
        ((memo, size),) = seen
        assert size == routing.STRESS_MEMO_TRIPS and memo == {}
        assert routing._stress_memo.get() is None


@db
class TestPieceReadOncePerPlan:
    """The speed-up (#892, `routing._piece_memo`): a plan reads each piece of the segment
    table once, whichever of its trips the piece is in. Review of v0.18.0 (S1): a trip whose
    pieces another trip already read is classified exactly as it is read alone, its hazards,
    scenic designations and stress adjustments too, and a piece read at one ride time is
    read again at another."""

    # Trip A, and trip B sharing its pieces: the same points on ways 202 and 101 (the metres
    # need not match: a piece is its way and point), and one piece of its own.
    A = [
        routing.Piece(101, -77.045, LAT, 100.0),
        routing.Piece(202, -77.0375, LAT, 40.0),
        routing.Piece(202, -77.025, LAT, 25.0),
    ]
    B = [
        routing.Piece(202, -77.0375, LAT, 40.0),
        routing.Piece(202, -77.025, LAT, 25.0),
        routing.Piece(999, -77.03, LAT, 60.0),
        routing.Piece(101, -77.045, LAT, 10.5),
    ]

    @staticmethod
    def marked(segments) -> None:
        """A scenic way and two adjustments (`TestScenicAndAdjustmentsInTheStressQuery`), and
        rails on way 202's second segment; way 101 is closed to cars at weekends."""
        TestScenicAndAdjustmentsInTheStressQuery.marked(segments)
        TestHazardsInTheStressQuery.rails_on_the_last(segments)

    @staticmethod
    def asked(monkeypatch) -> list[int]:
        """How many pieces each of the segment table's reads asks for."""
        import contextlib

        counts: list[int] = []
        real = routing.plan_cursor

        class Counted:
            def __init__(self, cursor) -> None:
                self.cursor = cursor

            def execute(self, query, params=None):
                counts.append(len(params[-1]))
                return self.cursor.execute(query, params)

            def __getattr__(self, name):
                return getattr(self.cursor, name)

        @contextlib.contextmanager
        def counted(*args, **kwargs):
            with real(*args, **kwargs) as cursor:
                yield Counted(cursor)

        monkeypatch.setattr(routing, "plan_cursor", counted)
        return counts

    @staticmethod
    def with_memo(fn):
        """`fn()` with a plan's piece memo, as `routing.plan` sets it."""
        import contextvars

        def run():
            routing._piece_memo.set({})
            return fn()

        return contextvars.copy_context().run(run)

    @staticmethod
    def read(classes, pieces) -> tuple:
        return (
            list(classes),
            [(c.unpaved, c.lanes, c.oneway) for c in classes],
            classes.hazards,
            routing.scenic_read(classes, pieces),
            routing.adjustments_read(classes, pieces),
        )

    def test_a_trip_sharing_pieces_read_already_is_classified_as_it_is_alone(
        self, segments, monkeypatch
    ) -> None:
        self.marked(segments)
        alone = [
            self.read(routing.classify(pieces, "weekday_offpeak"), pieces)
            for pieces in (self.A, self.B)
        ]
        # What is being compared: B has the rails, the scenic way and both adjustments on the
        # pieces A read first.
        hazards, scenic, adjustments = alone[1][2], alone[1][3], alone[1][4]
        assert hazards == [(), ("rails",), (), ()]
        assert scenic == [None, None, None, "Rustic Road (Montgomery County)"]
        assert [a["adjustment_id"] for a in adjustments] == ["quiet-one", "a-stretch"]
        asked = self.asked(monkeypatch)

        def both():
            return [
                self.read(routing.classify(pieces, "weekday_offpeak"), pieces)
                for pieces in (self.A, self.B)
            ]

        assert self.with_memo(both) == alone
        # The shared pieces are asked for once: B's read asks for its own piece only.
        assert asked == [3, 1]

    def test_a_piece_read_at_one_ride_time_is_read_again_at_another(
        self, segments, monkeypatch
    ) -> None:
        self.marked(segments)
        whens = ("weekday_offpeak", "weekend")
        alone = [[c[0] for c in routing.classify(self.A, when)] for when in whens]
        # Way 101 is closed to cars at weekends: a path there, rated 1.
        assert alone == [["3", "1", "4"], ["1", "1", "4"]]
        asked = self.asked(monkeypatch)

        def each():
            return [
                [c[0] for c in routing.classify(self.A, when)]
                for when in ("weekday_offpeak", "weekend", "weekday_offpeak")
            ]

        assert self.with_memo(each) == [*alone, alone[0]]
        assert asked == [3, 3]


@db
class TestMassRideCapacitySections:
    """The Mass Ride's route line is coloured by carrying capacity, riders a minute
    (OWNER-DECISIONS 325-327, 387): the API's sections carry `rpm` from the segment
    table's `mass_usable_width_m`, for a Mass Ride only and only where the table has it."""

    @staticmethod
    def capacities(segments, by_way: dict[int, int | None]) -> None:
        with connection.cursor() as cursor:
            for way, rpm in by_way.items():
                cursor.execute(
                    f"UPDATE {segments}.segment SET mass_usable_width_m = %s WHERE osm_way_id = %s",
                    [None if rpm is None else rpm / flow.level_riders_per_min(1.0), way],
                )

    def test_a_mass_ride_carries_the_capacity_and_ends_a_section_where_the_band_does(
        self, client, segments, router
    ) -> None:
        self.capacities(segments, {101: 50, 202: 250})
        router(standard_router())
        spans = post(client, good_body("mass-ride")).json()["stress_spans"]
        # The trace's last piece matches no segment: unknown, with no figure.
        assert [(s["tier"], s["rpm"]) for s in spans] == [(3, 50), (1, 250), (4, 250), (None, None)]

    def test_a_mass_ride_checks_the_district_once_a_piece(
        self, client, segments, router, monkeypatch
    ) -> None:
        # Audit S20: the sections and the flow chart read one check of each piece.
        checked = []
        real = routing._outside_dc

        def outside(piece):
            checked.append(piece)
            return real(piece)

        monkeypatch.setattr(routing, "_outside_dc", outside)
        self.capacities(segments, {101: 50, 202: 250})
        router(standard_router())
        body = post(client, good_body("mass-ride")).json()
        assert body["stress_spans"] and checked
        assert len(checked) == len({id(piece) for piece in checked}), "each piece once"

    def test_another_ride_type_carries_none(self, client, segments, router) -> None:
        self.capacities(segments, {101: 50, 202: 250})
        router(standard_router())
        spans = post(client, good_body("default")).json()["stress_spans"]
        assert spans and all(s["rpm"] is None for s in spans)

    def test_a_table_without_the_column_draws_a_mass_ride_by_stress_as_before(
        self, client, segments, router, monkeypatch
    ) -> None:
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {segments}.segment DROP COLUMN mass_usable_width_m")
        segment_info.forget_columns()
        router(standard_router())
        response = post(client, good_body("mass-ride"))
        assert response.status_code == 200
        spans = response.json()["stress_spans"]
        assert spans and all(s["rpm"] is None for s in spans)
        assert [s["tier"] for s in spans][:1] == [3], "still the stress sections"

    def test_a_piece_class_carries_the_capacity_and_still_pickles(self) -> None:
        import pickle

        width = 120 / flow.level_riders_per_min(1.0)
        again = pickle.loads(pickle.dumps(routing.PieceClass("2", "path", True, width_m=width)))
        assert again == ("2", "path") and again.unpaved is True and again.rpm == 120
        assert again.width_m == pytest.approx(width)
        assert routing.PieceClass("2", "path").rpm is None
        assert routing.PieceClass("2", "path").width_m is None

    def test_classify_reads_the_capacity(self, segments) -> None:
        self.capacities(segments, {101: 50, 202: None})
        pieces = [routing.Piece(101, -77.045, LAT, 100.0), routing.Piece(202, -77.0375, LAT, 100.0)]
        segment_info.forget_columns()
        classes = routing.classify(pieces, "weekday_offpeak")
        assert [c.rpm for c in classes] == [50, None]
        assert all(len(c) == 2 for c in classes)


@db
class TestStartTime:
    """Plan's day and start time (backlog after v0.26.0, item 1; the owner, 2026-11-13: "Plan
    only"): a bike plan takes `depart_at`, plans at that moment's ride time where the rider
    chose none, and matches its closures at it."""

    def saturday_morning(self) -> datetime:
        local = timezone.now().astimezone(ZoneInfo("America/New_York"))
        days = (5 - local.weekday()) % 7 or 7
        return (local + timedelta(days=days)).replace(hour=10, minute=0, second=0, microsecond=0)

    def other_kind_of_day(self) -> tuple[datetime, str]:
        """A start whose ride time differs from now's: Saturday morning from a weekday, else a
        Wednesday at 11 PM (night on any day, holiday or not)."""
        local = timezone.now().astimezone(ZoneInfo("America/New_York"))
        if ridetime.when_at(local) != "weekend":
            return self.saturday_morning(), "weekend"
        days = (2 - local.weekday()) % 7 or 7
        at = (local + timedelta(days=days)).replace(hour=23, minute=0, second=0, microsecond=0)
        return at, "night"

    def test_a_bike_plan_takes_a_start_time(self, client, segments, router) -> None:
        router(standard_router())
        at, expected = self.other_kind_of_day()
        response = post(client, {**good_body(), "depart_at": at.isoformat()})
        assert response.status_code == 200, response.content
        assert response.json()["dials"]["when"] == expected

    def test_the_riders_own_when_stands(self, client, segments, router) -> None:
        router(standard_router())
        at = self.saturday_morning()
        body = {**good_body(), "depart_at": at.isoformat(), "when": "night"}
        response = post(client, body)
        assert response.status_code == 200, response.content
        assert response.json()["dials"]["when"] == "night"

    def test_the_closures_are_matched_at_the_start(self) -> None:
        from core import api

        at = self.saturday_morning()
        body = api.RouteIn(**{**good_body(), "depart_at": at.replace(tzinfo=None).isoformat()})
        dials = api._bike_dials(body)
        # A time with no offset is Washington's.
        assert dials.zones_at == at
        assert dials.when == "weekend"
        assert api._bike_dials(api.RouteIn(**good_body())).zones_at is None
