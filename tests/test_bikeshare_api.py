"""POST /api/route with the Bikeshare ride type (FOLLOWUP-BIKESHARE, OWNER-DECISIONS 243-245).

Two fakes stand in for the outside: the routers (at `core.routing._transport`, answering
pedestrian and bicycle routes by straight lines) and the operator's feeds (the sampled
fixtures, through `core.gbfs.Gbfs`'s fetch). Nothing is fetched and nothing is saved.
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from test_bikeshare import DUPONT, UNION
from test_gbfs import Clock, FakeNetwork, feed_wall
from test_route_api import (
    CONTRACT_KEYS,
    db,
    encode_polyline6,
    post,
    route_answer,
    trace_answer,
)

from core import bikeshare, gbfs, no_parking, presets, routing, walk_turns
from routemaker.geo import Point, haversine

pytestmark = pytest.mark.usefixtures("weekday_clock")


class Routers:
    """Valhalla's /route for a pedestrian (straight, 1.2 times) and a bicycle (straight, 1.3)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url: str, payload: dict, timeout: float) -> dict:
        self.calls.append((url, payload))
        endpoint = url.rsplit("/", 1)[1]
        points = [(p["lon"], p["lat"]) for p in payload.get("locations", [])]
        if endpoint == "trace_attributes":
            shape = routing.decode_polyline6(payload["encoded_polyline"])
            return trace_answer(shape, [(1, 0, len(shape) - 1, 0.5)])
        assert endpoint == "route"
        km = haversine(Point(*points[0]), Point(*points[1])) / 1000
        if payload["costing"] == "pedestrian":
            return {
                "trip": {
                    "legs": [
                        {
                            "shape": encode_polyline6(points),
                            "summary": {"length": km * 1.2, "time": km * 1.2 * 3600 / 4.8},
                        }
                    ],
                    "summary": {"length": km * 1.2, "time": km * 1.2 * 3600 / 4.8},
                }
            }
        return route_answer([(points, km * 1.3, [10.0, 12.0])])

    def rides(self) -> list[tuple[str, dict]]:
        return [
            (u, p) for u, p in self.calls if p.get("costing") == "bicycle" and u.endswith("/route")
        ]

    def walks(self) -> list[tuple[str, dict]]:
        return [
            (u, p)
            for u, p in self.calls
            if p.get("costing") == "pedestrian" and u.endswith("/route")
        ]


@pytest.fixture
def world(monkeypatch, segment_schemas):
    routers = Routers()
    monkeypatch.setattr(routing, "_transport", routers)
    net = FakeNetwork()
    monkeypatch.setattr(gbfs, "client", gbfs.Gbfs(net, Clock(), wall=feed_wall))
    return routers, net


def body(bike: str | None = "classic", **extra) -> dict:
    out = {"points": [UNION, DUPONT], "preset": "bikeshare", **extra}
    # Rebalance Ride takes the start alone (Stephen, 2026-11-07).
    if out["preset"] == presets.REBALANCE and "points" not in extra:
        out["points"] = [UNION]
    if bike is not None:
        out["bike"] = bike
    return out


@db
class TestBikeshareAnswer:
    def test_a_plan_carries_the_contract_fields_and_the_bikeshare_object(
        self, client, world
    ) -> None:
        response = post(client, body())
        assert response.status_code == 200, response.content
        data = response.json()
        assert set(data) == CONTRACT_KEYS
        assert data["preset"] == "bikeshare"
        plan = data["bikeshare"]
        assert set(plan) == {
            "bike",
            "rebalance",
            "ending",
            "start",
            "end",
            "walk_start",
            "walk_end",
            "ride_m",
            "ride_s",
            "walk_m",
            "walk_s",
            "dock_s",
            "total_s",
            "availability",
            "endings",
            "pricing",
            "pricing_note",
            "steps",
            "summary",
            "notes",
            "note_kinds",
            "walk_instead",
            "options",
            "credit",
            "counts_published",
            "operator",
            "later",
            "trip_total_s",
            "later_note",
        }
        assert plan["later"] == [] and plan["trip_total_s"] is None and plan["later_note"] is None
        assert plan["start"]["name"] == "Columbus Circle / Union Station"
        assert plan["walk_start"]["geometry"]["type"] == "LineString"
        assert plan["steps"][0]["text"].endswith("take a classic bike (12 available).")

    def test_a_plan_offers_its_route_options_ready_to_show(self, client, world) -> None:
        """The Go screen's options (the owner, 2026-10-11): pick-up and drop-off pairs, best
        first, the first being the plan itself, each with its words and the ids to ask again."""
        plan = post(client, body()).json()["bikeshare"]
        options = plan["options"]
        assert 1 <= len(options) <= 3
        first = options[0]
        assert first["chosen"] and first["rank"] == 1 and not first["estimated"]
        assert first["pickup_station"] == plan["start"]["station_id"]
        assert first["dropoff_station"] == plan["end"]["station_id"]
        assert first["total_s"] == plan["total_s"]
        for option in options:
            assert option["text"].startswith("Pick up ")
            assert option["pickup"]["way_text"] in option["text"]
            assert "ebikes_available" in option["pickup"]
        costs = [o["cost_m"] for o in options]
        assert costs == sorted(costs)

    @pytest.mark.parametrize("preset", ["bikeshare", "rebalance"])
    def test_a_share_bike_ride_is_planned_for_ice_when_asked(self, client, world, preset) -> None:
        """The owner, 2026-12-06: "Why not bikeshare? People still ride in winter." """
        data = post(client, body(preset=preset, ice="likely")).json()
        assert data["ice"]["level"] == "likely" and isinstance(data["ice"]["spots"], list)
        assert post(client, body(preset=preset)).json()["ice"] is None

    def test_an_ordinary_route_has_a_null_bikeshare(self, client, world) -> None:
        response = post(client, {"points": [UNION, DUPONT], "preset": "default"})
        assert response.status_code == 200
        assert response.json()["bikeshare"] is None
        assert gbfs.CREDIT not in response.json()["attribution"]

    def test_the_ride_leg_is_planned_between_the_docks_not_the_points(self, client, world) -> None:
        routers, _ = world
        data = post(client, body()).json()
        _url, ride = routers.rides()[0]
        locations = [[p["lon"], p["lat"]] for p in ride["locations"]]
        assert locations[0] == [
            data["bikeshare"]["start"]["lon"],
            data["bikeshare"]["start"]["lat"],
        ]
        assert locations[1] == [data["bikeshare"]["end"]["lon"], data["bikeshare"]["end"]["lat"]]
        assert locations[0] != UNION and locations[1] != DUPONT

    def test_the_walks_use_pedestrian_costing_on_the_standard_graph(self, client, world) -> None:
        routers, _ = world
        post(client, body())
        assert routers.walks()
        for url, payload in routers.walks():
            assert url.startswith(routing.settings.VALHALLA_UPSTREAMS["standard"])
            assert (
                payload["costing_options"]["pedestrian"]["walking_speed"]
                == bikeshare.WALK_SPEED_KMH
            )
            # The turns come with the walk, for turn-by-turn on foot (2026-11-02); no narrative.
            assert payload["directions_type"] == "maneuvers"
            # Stairs are walked as the router walks them unless the rider avoids them.
            assert "step_penalty" not in payload["costing_options"]["pedestrian"]

    def test_avoid_stairs_keeps_every_walk_off_flights_of_steps(self, client, world) -> None:
        routers, _ = world
        post(client, body(avoid_stairs=True))
        assert routers.walks()
        for _url, payload in routers.walks():
            pedestrian = payload["costing_options"]["pedestrian"]
            assert pedestrian["step_penalty"] == walk_turns.STEP_FREE_PENALTY_S
            assert pedestrian["walking_speed"] == bikeshare.WALK_SPEED_KMH

    # Rebalance Ride's ride leg is Bikeshare's (the review of PR #110): each guard runs for both.
    @pytest.mark.parametrize("preset", sorted(presets.BIKESHARE_PRESETS))
    def test_a_classic_is_hill_averse_heavy_and_slow(self, client, world, preset) -> None:
        routers, _ = world
        response = post(client, body("classic", preset=preset))
        assert response.status_code == 200, response.content
        data = response.json()
        assert data["preset"] == preset
        url, ride = routers.rides()[0]
        options = ride["costing_options"]["bicycle"]
        assert url.startswith(routing.settings.VALHALLA_UPSTREAMS["standard"])
        assert options["cycling_speed"] == presets.BIKESHARE_CLASSIC_SPEED_KMH == 13.0
        assert options["use_hills"] == 0.4  # hills -60
        assert data["dials"]["hills"] == -60 and data["dials"]["assist"] is False
        assert data["dials"]["stress"] == presets.BIKESHARE_STRESS == 80  # calm by default

    @pytest.mark.parametrize("preset", sorted(presets.BIKESHARE_PRESETS))
    def test_an_ebike_barely_minds_hills_and_rides_assisted_on_the_ebike_graph(
        self, client, world, preset
    ) -> None:
        routers, _ = world
        response = post(client, body("ebike", preset=preset))
        assert response.status_code == 200, response.content
        data = response.json()
        assert data["preset"] == preset
        url, ride = routers.rides()[0]
        options = ride["costing_options"]["bicycle"]
        assert url.startswith(routing.settings.VALHALLA_UPSTREAMS["ebike"])
        assert options["cycling_speed"] == presets.BIKESHARE_EBIKE_SPEED_KMH == 20.0
        assert options["use_hills"] == 0.8  # hills -20
        assert data["dials"]["hills"] == -20 and data["dials"]["assist"] is True
        assert data["bikeshare"]["bike"] == "ebike"

    @pytest.mark.parametrize(("stress", "use_roads"), [(0, 1.0), (35, 0.55), (70, 0.1), (100, 0.0)])
    @pytest.mark.parametrize("bike", ["classic", "ebike"])
    @pytest.mark.parametrize("preset", sorted(presets.BIKESHARE_PRESETS))
    def test_the_traffic_slider_moves_the_ride_leg(
        self, client, world, preset, bike, stress, use_roads
    ) -> None:
        routers, _ = world
        response = post(client, body(bike, preset=preset, stress=stress))
        assert response.status_code == 200, response.content
        assert routers.rides()[0][1]["costing_options"]["bicycle"]["use_roads"] == use_roads

    def test_the_bike_defaults_to_classic(self, client, world) -> None:
        data = post(client, body(None)).json()
        assert data["bikeshare"]["bike"] == "classic"

    def test_the_riders_sliders_still_apply_to_the_ride_leg(self, client, world) -> None:
        routers, _ = world
        data = post(client, body("ebike", stress=95, hills=-90)).json()
        assert data["dials"]["stress"] == 95 and data["dials"]["hills"] == -90

    def test_keep_to_roads_applies_to_the_ride_leg(self, client, world) -> None:
        """OWNER-DECISIONS 463b: one switch on every ride type, Bikeshare's too."""
        assert post(client, body("classic", trails_off=True)).json()["dials"]["trails_off"] is True
        assert post(client, body("classic")).json()["dials"]["trails_off"] is False

    def test_the_credit_is_in_the_plan_and_the_route_attribution(self, client, world) -> None:
        data = post(client, body()).json()
        assert data["bikeshare"]["credit"] == gbfs.CREDIT
        assert data["attribution"][-1] == gbfs.CREDIT

    def test_the_credit_names_the_operator_only_as_a_plain_source_note(self) -> None:
        assert gbfs.CREDIT == "Capital Bikeshare"
        # The operator is named nowhere else in what a rider is shown: the rest of the words say
        # "Bikeshare" or "the operator".
        for source in (Path(bikeshare.__file__).read_text(),):
            assert "Capital" not in source.replace("Capital Bikeshare Data", "")

    def test_a_plan_sets_no_cookie_and_sends_the_feeds_nothing_of_the_visitor(
        self, client, world
    ) -> None:
        _, net = world
        response = post(
            client, body(), HTTP_X_FORWARDED_FOR="203.0.113.9", HTTP_USER_AGENT="secret-agent"
        )
        assert response.status_code == 200
        assert not response.cookies
        assert net.calls and all("?" not in url for url in net.calls)
        assert set(net.calls) <= set(net.by_url) | {gbfs.DISCOVERY_URL}

    def test_the_operator_is_asked_once_for_many_plans(self, client, world) -> None:
        _, net = world
        for _ in range(3):
            assert post(client, body()).status_code == 200
        assert gbfs.client.refreshes == 1 and len(net.calls) == 6


@db
class TestBikeshareDegrades:
    def test_with_the_availability_feed_down_the_plan_says_availability_is_unknown(
        self, client, monkeypatch, segment_schemas
    ) -> None:
        monkeypatch.setattr(routing, "_transport", Routers())
        monkeypatch.setattr(
            gbfs, "client", gbfs.Gbfs(FakeNetwork(fail={"station_status"}), Clock(), wall=feed_wall)
        )
        data = post(client, body()).json()
        plan = data["bikeshare"]
        assert plan["availability"] == "unknown"
        assert (
            plan["start"]["availability"] == "unknown" and plan["start"]["bikes_available"] is None
        )
        assert any("unknown" in n for n in plan["notes"])
        kinds = dict(zip(plan["notes"], plan["note_kinds"], strict=True))
        assert [k for n, k in kinds.items() if "unknown" in n] == ["counts"]

    def test_with_no_station_list_it_is_a_503_with_its_own_code(
        self, client, monkeypatch, segment_schemas
    ) -> None:
        routers = Routers()
        monkeypatch.setattr(routing, "_transport", routers)
        net = FakeNetwork()
        net.down = True
        monkeypatch.setattr(gbfs, "client", gbfs.Gbfs(net, Clock(), wall=feed_wall))
        response = post(client, body())
        assert response.status_code == 503
        assert response.json()["code"] == "bikeshare_unavailable"
        assert response["Retry-After"]
        assert routers.calls == []  # nothing is routed without docks

    def test_no_dock_in_reach_is_a_422_with_its_own_code(self, client, world) -> None:
        response = post(client, {"points": [[-77.2, 39.0], [-77.19, 39.0]], "preset": "bikeshare"})
        assert response.status_code == 422
        assert response.json()["code"] == "no_bikeshare"
        assert "No dock within" in response.json()["error"]

    def test_an_ebike_asking_to_end_outside_a_dock_in_a_no_parking_zone_ends_at_a_dock(
        self, client, world
    ) -> None:
        data = post(client, body("ebike", ending="outside_dock")).json()
        plan = data["bikeshare"]
        assert plan["ending"] == "dock"
        outside = next(e for e in plan["endings"] if e["kind"] == "outside_dock")
        assert not outside["offered"] and outside["reason"] == "no_parking_zone"


@db
class TestBikeshareStops:
    """Stops on Bikeshare (Stephen, 2026-11-03: "Each stop starts a new trip"; v0.22.0): the
    bike is returned at each stop, and each trip after it is planned on its own."""

    def test_a_trip_with_a_stop_is_its_first_trip_and_lists_the_one_after(
        self, client, world
    ) -> None:
        stop = [-77.0365, 38.8977]
        data = post(client, body(points=[UNION, stop, DUPONT])).json()
        first = post(client, body(points=[UNION, stop])).json()
        plan = data["bikeshare"]
        # The body is the first trip's: to the stop, its line and its walks.
        assert data["geometry"] == first["geometry"]
        assert plan["walk_end"] == first["bikeshare"]["walk_end"]
        assert plan["total_s"] == first["bikeshare"]["total_s"]
        # The trip after the stop, as planned on its own from there.
        alone = post(client, body(points=[stop, DUPONT])).json()["bikeshare"]
        [later] = plan["later"]
        assert later["stop"] == 1
        # Asked again from a stop already reached, its stops go on from the trip's count.
        again = post(client, body(points=[UNION, stop, DUPONT], stops_done=1)).json()["bikeshare"]
        assert [trip["stop"] for trip in again["later"]] == [2]
        assert later["start"] == alone["start"] and later["end"] == alone["end"]
        assert later["steps"] == alone["steps"] and later["total_s"] == alone["total_s"]
        assert plan["trip_total_s"] == round(plan["total_s"] + alone["total_s"], 1)

    def test_a_chosen_pick_up_is_the_starts_and_a_chosen_drop_off_the_ends(
        self, client, world
    ) -> None:
        stop = [-77.0365, 38.8977]
        start_pick = post(client, body()).json()["bikeshare"]["options"][-1]["pickup_station"]
        end_drop = post(client, body(points=[stop, DUPONT])).json()["bikeshare"]["options"][-1][
            "dropoff_station"
        ]
        asked = body(
            points=[UNION, stop, DUPONT], pickup_station=start_pick, dropoff_station=end_drop
        )
        plan = post(client, asked).json()["bikeshare"]
        assert plan["start"]["station_id"] == start_pick
        assert plan["later"][0]["end"]["station_id"] == end_drop
        # The first trip's own pairs are not offered for the whole trip.
        assert plan["options"] == []

    # Clear of DC's no-parking zones, and in one (geodata/no-parking-dc.json), each by docks.
    CLEAR = [-77.0412, 38.9120]

    def outside(self, client, stop: list[float], dest: list[float], **extra) -> dict:
        asked = body(points=[UNION, stop, dest], bike="ebike", ending="outside_dock", **extra)
        response = post(client, asked)
        assert response.status_code == 200, response.content
        return response.json()["bikeshare"]

    @pytest.mark.parametrize("stop_barred", [False, True])
    def test_the_bike_is_left_outside_a_dock_at_the_destination_alone(
        self, client, world, monkeypatch, stop_barred
    ) -> None:
        """The destination decides, never the stop, where the bike goes back to a dock."""
        stop, dest = [-77.0365, 38.8977], self.CLEAR
        monkeypatch.setattr(
            no_parking, "in_zone", lambda lon, lat: stop_barred and [lon, lat] == stop
        )
        plan = self.outside(client, stop, dest)
        assert plan["end"]["kind"] == "dock"
        assert plan["later"][0]["end"]["kind"] == "outside_dock"
        assert "leave the e-bike there, outside a dock" in plan["later"][0]["steps"][-1]["text"]
        assert plan["ending"] == "outside_dock"
        dock, out = plan["endings"]
        assert (dock["chosen"], out["chosen"], out["offered"]) == (False, True, True)
        # Its fee and what to know are said once, for the last trip.
        assert plan["note_kinds"].count("outside") == 1
        assert plan["notes"][plan["note_kinds"].index("outside")] == out["text"]

    def test_a_destination_that_bars_it_is_said_and_every_trip_ends_at_a_dock(
        self, client, world, monkeypatch
    ) -> None:
        stop, dest = [-77.0365, 38.8977], self.CLEAR
        monkeypatch.setattr(no_parking, "in_zone", lambda lon, lat: [lon, lat] == dest)
        plan = self.outside(client, stop, dest)
        assert {plan["end"]["kind"], plan["later"][0]["end"]["kind"]} == {"dock"}
        assert plan["ending"] == "dock"
        said = "Your destination is in a no-parking area for e-bikes, so end at a dock."
        assert plan["notes"][plan["note_kinds"].index("outside")] == said
        assert [e["offered"] for e in plan["endings"]] == [True, False]

    def test_the_choice_is_not_offered_while_the_last_trip_is_not_planned(
        self, client, world, monkeypatch
    ) -> None:
        stop = [-77.0365, 38.8977]
        planned = bikeshare.plan

        def none_from_the_stop(start, end, *args, **kwargs):
            if list(start) == stop:
                raise bikeshare.NoBikeshare("no bike near there")
            return planned(start, end, *args, **kwargs)

        monkeypatch.setattr(bikeshare, "plan", none_from_the_stop)
        plan = self.outside(client, stop, self.CLEAR)
        assert [e["kind"] for e in plan["endings"]] == ["dock"] and plan["later_note"]

    def test_a_later_trip_not_planned_now_never_refuses_the_first(
        self, client, world, monkeypatch
    ) -> None:
        stop = [-77.0365, 38.8977]
        planned = bikeshare.plan

        def none_from_the_stop(start, end, *args, **kwargs):
            if list(start) == stop:
                raise bikeshare.NoBikeshare("no bike near there")
            return planned(start, end, *args, **kwargs)

        monkeypatch.setattr(bikeshare, "plan", none_from_the_stop)
        response = post(client, body(points=[UNION, stop, DUPONT]))
        assert response.status_code == 200, response.content
        plan = response.json()["bikeshare"]
        assert plan["later"] == []
        assert plan["trip_total_s"] is None
        assert "trip from stop 1 could not be planned just now" in plan["later_note"]

    def test_the_way_round_an_avoid_junction_keeps_the_later_trips(
        self, client, world, monkeypatch
    ) -> None:
        stop = [-77.0365, 38.8977]
        planned = bikeshare.plan

        def with_a_way_round(start, end, *args, **kwargs):
            found = planned(start, end, *args, **kwargs)
            if list(start) == UNION:
                around = {
                    **copy.deepcopy(found),
                    "extra_distance_m": 120.0,
                    "extra_duration_s": 30.0,
                }
                found["avoid_alternate"] = around
            return found

        monkeypatch.setattr(bikeshare, "plan", with_a_way_round)
        data = post(client, body(points=[UNION, stop, DUPONT])).json()
        plan, around = data["bikeshare"], data["avoid_alternate"]["bikeshare"]
        assert len(plan["later"]) == 1
        assert around["later"] == plan["later"] and around["later_note"] is None
        assert around["options"] == []
        assert around["trip_total_s"] == round(around["total_s"] + plan["later"][0]["total_s"], 1)

    def test_a_trip_with_stops_has_no_route_options_of_the_whole(self, client, world) -> None:
        stop = [-77.0365, 38.8977]
        response = client.post(
            "/api/route/neighbours",
            data=body(points=[UNION, stop, DUPONT]),
            content_type="application/json",
        )
        assert response.status_code == 200, response.content
        assert response.json()["options"] == []


@db
class TestBikeshareValidation:
    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"points": [UNION]}, "at least 2"),
            (
                {
                    "points": [
                        UNION,
                        [-77.02, 38.9],
                        [-77.03, 38.9],
                        [-77.035, 38.9],
                        [-77.04, 38.9],
                        DUPONT,
                    ]
                },
                "at most 3 stops",
            ),
            (
                {"points": [UNION, [-77.02, 38.9], DUPONT], "via_points": [1]},
                "none of them vias",
            ),
            ({"bike": "tandem"}, "bike"),
            ({"ending": "anywhere"}, "ending"),
            (
                {"bike": "classic", "ending": "outside_dock"},
                "only an e-bike can end outside a dock",
            ),
            ({"assist": True}, "assist applies to the Cargo ride type"),
            ({"loop": True}, "does not plan loops"),
            ({"carrying": "cargo"}, "carrying applies to the Cargo ride type"),
        ],
    )
    def test_what_bikeshare_will_not_take(self, client, world, changes, message) -> None:
        response = post(client, {**body(), **changes})
        assert response.status_code == 400, response.content
        assert message in response.json()["error"]

    @pytest.mark.parametrize("preset", ["default", "ebike", "cargo", "mass-ride"])
    def test_bike_and_ending_belong_to_bikeshare_only(self, client, world, preset) -> None:
        for extra in ({"bike": "classic"}, {"ending": "dock"}):
            response = post(client, {"points": [UNION, DUPONT], "preset": preset, **extra})
            assert response.status_code == 400
            assert "apply to Bikeshare and Rebalance Ride only" in response.json()["error"]

    def test_the_schema_describes_the_bikeshare_answer(self, client) -> None:
        schema = client.get("/api/openapi.json").json()
        assert "BikesharePlanOut" in schema["components"]["schemas"]
        assert "BikeshareOptionOut" in schema["components"]["schemas"]
        route_in = schema["components"]["schemas"]["RouteIn"]["properties"]
        assert "bike" in route_in and "ending" in route_in
        assert "bikeshare" in schema["components"]["schemas"]["RouteOut"]["properties"]
