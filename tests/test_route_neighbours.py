"""Go's "More direct" and "Calmer" (the owner, 2026-10-16): the notches either side of the
rider's traffic setting (`presets.stress_notches`) and POST /api/route/neighbours, which plans
both as one request. The comparison with the rider's route and the words are the page's
(frontend lib/neighbours.ts)."""

from __future__ import annotations

import json

import pytest
from django.test import override_settings
from test_bikeshare_api import body as bikeshare_body
from test_bikeshare_api import world  # noqa: F401 - a fixture
from test_route_api import (  # noqa: F401 - fixtures
    VERTICES,
    hold_slots,
    our_advisory_locks,
    router,
    segments,
    standard_router,
)

from core import api, presets, ratelimit

pytestmark = pytest.mark.usefixtures("weekday_clock")
db = pytest.mark.django_db

PATH = "/api/route/neighbours"


class TestNotches:
    def test_default_goes_two_bands_more_direct_and_to_the_top_calmer(self) -> None:
        # The owner, 2026-10-19: "the main route, then the more direct route, and the
        # trailmaxxed route (use the highest setting, but pick one)".
        assert presets.stress_notches("default", 70) == (25, 100)

    def test_no_more_direct_is_planned_at_low_stress_from_default_or_the_other_way(self) -> None:
        assert presets.stress_notches("default", 70)[0] != presets.STRESS_TODAYS_TOP
        assert presets.stress_notches("bikeshare", 80)[0] != presets.STRESS_DEFAULT_AT

    def test_a_position_between_notches(self) -> None:
        assert presets.stress_notches("default", 55) == (25, 100)
        assert presets.stress_notches("default", 97) == (90, 100)

    def test_the_most_tolerant_end_has_no_more_direct(self) -> None:
        assert presets.stress_notches("default", 0) == (None, 100)
        assert presets.stress_notches("default", 10) == (None, 100)

    def test_the_calmest_end_has_no_calmer(self) -> None:
        assert presets.stress_notches("trailmaxxing", 100) == (90, None)
        assert presets.stress_notches("default", 100) == (90, None)

    def test_more_direct_steps_one_notch_off_the_calm_search(self) -> None:
        # Two from Default would skip it: the calm search's own steps are large already.
        assert presets.stress_notches("default", 90) == (70, 100)
        assert presets.stress_notches("default", 85) == (70, 100)

    def test_more_direct_takes_the_farthest_notch_where_fewer_than_two_are_left(self) -> None:
        assert presets.stress_notches("default", 25) == (10, 100)

    def test_novice_never_goes_more_direct_than_low_stress(self) -> None:
        assert presets.stress_notches(presets.NOVICE, 100) == (90, None)
        assert presets.stress_notches(presets.NOVICE, 90) == (80, 100)
        assert presets.stress_notches(presets.NOVICE, 80) == (None, 100)
        # A Novice rider who moved the slider lower is offered nothing more direct still.
        assert presets.stress_notches(presets.NOVICE, 40)[0] is None

    def test_fast_has_no_trailmaxxed(self) -> None:
        assert presets.stress_notches("fast", 10) == (None, None)
        assert presets.stress_notches("fast", 25) == (10, None)
        assert presets.stress_notches("fast", 70) == (25, None)

    @pytest.mark.parametrize(
        "name", ["mass-ride", "rebalance", "bike-transit", "bikeshare-transit"]
    )
    def test_multimodal_trips_and_a_locked_slider_have_no_notches(self, name) -> None:
        assert presets.stress_notches(name, presets.stress_start(name)) == (None, None)

    def test_plain_bikeshare_has_notches(self) -> None:
        # The owner, 21:21: "You can put it on bikeshare, but the multimodal trips will have
        # way too many options".
        assert presets.stress_notches("bikeshare", presets.BIKESHARE_STRESS) == (40, 100)

    def test_every_notch_is_a_slider_step_inside_the_slider(self) -> None:
        for notch in presets.STRESS_NOTCHES:
            assert presets.STRESS_MIN <= notch <= presets.STRESS_MAX
            assert notch % 5 == 0


def post(client, body: dict):
    return client.post(PATH, data=json.dumps(body), content_type="application/json")


def body_for(preset: str = "default", **extra) -> dict:
    return {"points": [list(VERTICES[0]), list(VERTICES[-1])], "preset": preset, **extra}


def use_roads_sent(fake) -> list[float]:
    return sorted(
        {
            payload["costing_options"]["bicycle"]["use_roads"]
            for url, payload in fake.calls
            if url.endswith("/route")
        }
    )


@db
class TestEndpoint:
    def test_plans_both_notches_as_one_request(self, client, segments, router) -> None:  # noqa: F811
        fake = router(standard_router())
        response = post(client, body_for(stress=70))
        assert response.status_code == 200
        answer = response.json()
        assert answer["stress"] == 70
        assert [(o["kind"], o["stress"]) for o in answer["options"]] == [
            ("direct", 25),
            ("calmer", 100),
        ]
        for option in answer["options"]:
            assert option["route"]["geometry"]["type"] == "LineString"
            # A route alone: no routes to choose from looked for, never a first route.
            assert option["route"]["candidates"] is None
            assert option["route"]["provisional"] is False
        assert use_roads_sent(fake) == [presets.use_roads_for(100), presets.use_roads_for(25)]

    def test_the_riders_own_setting_is_not_planned_again(self, client, segments, router) -> None:  # noqa: F811
        fake = router(standard_router())
        post(client, body_for(stress=70))
        assert presets.use_roads_for(70) not in use_roads_sent(fake)

    def test_an_end_of_the_slider_has_one_option(self, client, segments, router) -> None:  # noqa: F811
        router(standard_router())
        answer = post(client, body_for(stress=0)).json()
        assert [(o["kind"], o["stress"]) for o in answer["options"]] == [("calmer", 100)]

    @pytest.mark.parametrize("preset", ["mass-ride", "bike-transit"])
    def test_no_options_and_no_router_call_where_none_are_offered(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        preset,
    ) -> None:
        fake = router(standard_router())
        response = post(client, body_for(preset))
        assert response.status_code == 200
        assert response.json()["options"] == []
        assert fake.calls == []

    def test_a_notch_that_fails_is_left_out(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        monkeypatch,
    ) -> None:
        router(standard_router())
        planned = api._planned

        def failing(body, *args):
            if body.stress == 100:
                raise RuntimeError("router down")
            return planned(body, *args)

        monkeypatch.setattr(api, "_planned", failing)
        answer = post(client, body_for(stress=70)).json()
        assert [o["kind"] for o in answer["options"]] == ["direct"]


def maneuver_and_surface_sent(fake) -> set[tuple[float, float, float]]:
    """(use_roads, maneuver_penalty, avoid_bad_surfaces) of each route ask."""
    return {
        (
            payload["costing_options"]["bicycle"]["use_roads"],
            payload["costing_options"]["bicycle"]["maneuver_penalty"],
            payload["costing_options"]["bicycle"]["avoid_bad_surfaces"],
        )
        for url, payload in fake.calls
        if url.endswith("/route")
    }


@db
class TestFewerTurnsAndAllPaved:
    """The backlog's "fewer turns" item (2026-11-12): named options at the rider's own setting,
    asked for with `options`, planned in the order asked."""

    def test_the_two_are_the_riders_own_setting_with_one_choice_on(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        fake = router(standard_router())
        answer = post(client, body_for(stress=70, options=["fewer_turns", "paved"])).json()
        assert [(o["kind"], o["stress"]) for o in answer["options"]] == [
            ("fewer_turns", 70),
            ("paved", 70),
        ]
        dials = [o["route"]["dials"] for o in answer["options"]]
        assert [(d["fewer_turns"], d["paved"]) for d in dials] == [(True, False), (False, True)]
        own = presets.costing("default", 70)["bicycle"]
        sent = maneuver_and_surface_sent(fake)
        assert (
            presets.use_roads_for(70),
            presets.FEWER_TURNS_PENALTY_S,
            own["avoid_bad_surfaces"],
        ) in sent
        assert (
            presets.use_roads_for(70),
            own["maneuver_penalty"],
            presets.PAVED_SURFACE_AVOIDANCE,
        ) in sent

    def test_planned_in_the_order_asked_and_none_asked_twice(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        router(standard_router())
        asked = ["paved", "direct", "paved", "fewer_turns"]
        answer = post(client, body_for(stress=70, options=asked)).json()
        assert [o["kind"] for o in answer["options"]] == ["paved", "direct", "fewer_turns"]

    def test_not_offered_where_the_body_already_has_it_nor_paved_on_road_bike(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        router(standard_router())
        options = ["fewer_turns", "paved"]
        answer = post(client, body_for(stress=70, options=options, fewer_turns=True)).json()
        assert [o["kind"] for o in answer["options"]] == ["paved"]
        # Nor where the rider's Turns are at that price; below it, the option is in their place.
        asked = body_for(stress=70, options=["fewer_turns"], turn_cost_s=30)
        assert post(client, asked).json()["options"] == []
        answer = post(client, {**asked, "turn_cost_s": 0}).json()
        dials = answer["options"][0]["route"]["dials"]
        assert (dials["fewer_turns"], dials["turn_cost_s"]) == (True, None)
        # Road Bike: never paved (it is), and it already charges a turn Fewer turns' price.
        answer = post(client, body_for("road-bike", options=options)).json()
        assert answer["options"] == []
        answer = post(client, body_for("gravel", options=options)).json()
        assert [o["kind"] for o in answer["options"]] == ["fewer_turns", "paved"]

    def test_less_waiting_is_the_riders_own_setting_with_waits_weighed_the_most(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        # The owner, 2026-12-16: "less stop time" as an option for Go.
        router(standard_router())
        answer = post(client, body_for(stress=70, options=["less_waiting"])).json()
        assert [(o["kind"], o["stress"]) for o in answer["options"]] == [("less_waiting", 70)]
        dials = answer["options"][0]["route"]["dials"]
        assert dials["wait_weight"] == presets.MAX_WAIT_WEIGHT
        assert (dials["fewer_turns"], dials["paved"]) == (False, False)
        # Not where the rider's waits already weigh the most, nor on a transit ride type.
        most = body_for(stress=70, options=["less_waiting"], wait_weight=presets.MAX_WAIT_WEIGHT)
        assert post(client, most).json()["options"] == []
        transit = body_for("bike-transit", options=["less_waiting"])
        assert post(client, transit).json()["options"] == []

    def test_without_options_it_is_go_as_before(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        router(standard_router())
        answer = post(client, body_for(stress=70)).json()
        assert [o["kind"] for o in answer["options"]] == ["direct", "calmer"]

    def test_fewer_turns_is_not_planned_where_the_ride_type_already_charges_that_much(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        router(standard_router())
        answer = post(client, body_for("group-ride", options=["fewer_turns", "paved"])).json()
        assert [o["kind"] for o in answer["options"]] == ["paved"]

    def test_each_plan_past_two_is_counted_and_left_out_uncounted_where_there_is_no_room(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        from core.models import RateLimitWindow

        router(standard_router())
        four = ["direct", "calmer", "fewer_turns", "paved"]
        answer = post(client, body_for(stress=70, options=four)).json()
        assert [o["kind"] for o in answer["options"]] == four
        assert list(RateLimitWindow.objects.values_list("hits", flat=True)) == [4]
        # No room left for the extra two: Go's two are planned, the request is not refused,
        # and the two refused are never counted (`ratelimit.take`), so the next plan has
        # its room (the v0.26.0 release review: `hit` counted them anyway).
        RateLimitWindow.objects.update(hits=ratelimit.ROUTING.requests - 2)
        answer = post(client, body_for(stress=70, options=four)).json()
        assert [o["kind"] for o in answer["options"]] == ["direct", "calmer"]
        assert list(RateLimitWindow.objects.values_list("hits", flat=True)) == [
            ratelimit.ROUTING.requests
        ]

    def test_less_waiting_asked_last_is_the_one_left_out_uncounted_without_room_for_it(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        """Go asks for all five in order of want: with room for two plans past Go's two and
        not three, Less waiting, asked last, is the one left out, and nothing is counted for it
        (the 2026-12-17 review)."""
        from core.models import RateLimitWindow

        router(standard_router())
        five = ["direct", "calmer", "fewer_turns", "paved", "less_waiting"]
        post(client, body_for(stress=70))
        RateLimitWindow.objects.update(hits=ratelimit.ROUTING.requests - 4)
        answer = post(client, body_for(stress=70, options=five)).json()
        assert [o["kind"] for o in answer["options"]] == five[:4]
        assert list(RateLimitWindow.objects.values_list("hits", flat=True)) == [
            ratelimit.ROUTING.requests
        ]

    def test_a_plan_of_many_points_with_no_room_has_no_option(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        """Past 25 points one option costs more than the decorator's two: where there is no
        room for more, none is planned, so Neighbours is no cheap way past the many-point
        charge (the v0.28.0 release review)."""
        from core.models import RateLimitWindow

        fake = router(standard_router())
        fake.answers["route"] = [fake.answers["route"]] * 10
        fake.answers["trace_attributes"] = [fake.answers["trace_attributes"]] * 200
        (lon0, lat0), (lon1, lat1) = VERTICES[0], VERTICES[-1]
        points = [[lon0 + (lon1 - lon0) * i / 50, lat0 + (lat1 - lat0) * i / 50] for i in range(51)]
        assert api.plan_cost(points) > api.NEIGHBOURS_COST
        post(client, body_for(stress=70))
        RateLimitWindow.objects.update(hits=ratelimit.ROUTING.requests - 2)
        answer = post(client, {**body_for(stress=70), "points": points}).json()
        assert answer["options"] == []
        assert list(RateLimitWindow.objects.values_list("hits", flat=True)) == [
            ratelimit.ROUTING.requests
        ]

    @pytest.mark.parametrize("preset", sorted(presets.TRANSIT_PRESETS))
    def test_none_on_a_transit_ride_type(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
        preset,
    ) -> None:
        router(standard_router())
        named = ["fewer_turns", "paved"]
        answer = post(client, body_for(preset, options=named)).json()
        assert answer["options"] == []

    def test_an_unknown_option_is_refused(self, client, segments) -> None:  # noqa: F811
        assert post(client, body_for(options=["flatter"])).status_code == 400


@db
class TestBikeshare:
    def test_options_keep_the_riders_docks_and_vary_only_the_ride(self, client, world) -> None:  # noqa: F811
        own = client.post(
            "/api/route", data=json.dumps(bikeshare_body()), content_type="application/json"
        ).json()["bikeshare"]
        docks = {
            "pickup_station": own["start"]["station_id"],
            "dropoff_station": own["end"]["station_id"],
        }
        response = post(client, bikeshare_body(**docks))
        assert response.status_code == 200, response.content
        options = response.json()["options"]
        assert [(o["kind"], o["stress"]) for o in options] == [("direct", 40), ("calmer", 100)]
        for option in options:
            plan = option["route"]["bikeshare"]
            assert plan["start"]["station_id"] == docks["pickup_station"]
            assert plan["end"]["station_id"] == docks["dropoff_station"]

    def test_options_walk_to_the_docks_step_free_where_the_rider_avoids_stairs(
        self,
        client,
        world,  # noqa: F811
    ) -> None:
        """Review of v0.18.0 (S2): Avoid stairs (#887) reaches the options' walks too."""
        from core import walk_turns

        routers, _ = world
        own = client.post(
            "/api/route", data=json.dumps(bikeshare_body()), content_type="application/json"
        ).json()["bikeshare"]
        docks = {
            "pickup_station": own["start"]["station_id"],
            "dropoff_station": own["end"]["station_id"],
        }
        for avoid in (True, False):
            routers.calls.clear()
            response = post(client, bikeshare_body(**docks, avoid_stairs=avoid))
            assert response.status_code == 200, response.content
            assert response.json()["options"]
            walks = [p for _u, p in routers.calls if p["costing"] == "pedestrian"]
            assert walks, avoid
            steps = [p["costing_options"].get("pedestrian", {}).get("step_penalty") for p in walks]
            assert steps == [walk_turns.STEP_FREE_PENALTY_S if avoid else None] * len(walks)

    def test_no_options_without_the_riders_docks(self, client, world) -> None:  # noqa: F811
        routers, _ = world
        response = post(client, bikeshare_body())
        assert response.status_code == 200
        assert response.json()["options"] == []
        assert routers.calls == []


def test_it_is_limited_by_routing_count_and_its_own_slots() -> None:
    limits = [
        d.limits
        for _prefix, routes in api.api._routers
        for path, view in routes.path_operations.items()
        if path == "/route/neighbours"
        for op in view.operations
        for d in getattr(op, "_run_decorators", [])
        if getattr(d, "limits", None) is not None
    ]
    assert sorted(map(repr, limits)) == sorted(
        map(repr, [ratelimit.ROUTING, ratelimit.NEIGHBOURS_IN_FLIGHT])
    )
    # Routing's own deployment slots, with clients of its own and room left for plans.
    neighbours = ratelimit.NEIGHBOURS_IN_FLIGHT
    assert neighbours.total_class == ratelimit.ROUTING_IN_FLIGHT.total_class
    assert neighbours.per_client == 1
    assert neighbours.leave_free == ratelimit.ROOM_FOR_OTHERS


def routing_slots(total: int):
    return [(ratelimit.ROUTING_IN_FLIGHT.total_class, s) for s in range(total)]


def neighbours_client_slot(address: str):
    key = ratelimit._client_lock_id(ratelimit.client_key(address))
    return (ratelimit._LOCK_CLASS_CLIENT + ratelimit.NEIGHBOURS_IN_FLIGHT.scope_id * 64, key)


@db
class TestNeverInTheWay:
    def test_it_counts_as_two_routing_requests(self, client, segments, router) -> None:  # noqa: F811
        from core.models import RateLimitWindow

        router(standard_router())
        post(client, body_for(stress=70))
        assert list(RateLimitWindow.objects.values_list("scope", "hits")) == [
            (ratelimit.ROUTING.scope, api.NEIGHBOURS_COST)
        ]

    @override_settings(ROUTING_CONCURRENCY=3)
    def test_a_plan_while_the_options_hold_their_slot_is_planned(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        """The review's blocker: on the default pool of three, a rider's re-plan or ride
        re-route sent while their options compute is answered, not refused."""
        router(standard_router())
        address = "198.51.100.70"
        # The options in flight: their client slot and routing's last slot, as they take it.
        other = hold_slots([neighbours_client_slot(address), routing_slots(3)[-1]])
        try:
            response = client.post(
                "/api/route",
                data=json.dumps(body_for(stress=70)),
                content_type="application/json",
                HTTP_X_FORWARDED_FOR=address,
            )
        finally:
            other.close()
        assert response.status_code == 200

    @override_settings(ROUTING_CONCURRENCY=3)
    def test_refused_at_once_while_any_plan_runs_on_the_default_pool(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        fake = router(standard_router())
        other = hold_slots(routing_slots(3)[:1])
        try:
            response = post(client, body_for(stress=70))
        finally:
            other.close()
        assert response.status_code == 503
        assert int(response["Retry-After"]) >= 1
        assert fake.calls == []
        assert our_advisory_locks() == 0, "a refused request holds nothing"

    @override_settings(ROUTING_CONCURRENCY=2)
    def test_planned_on_betas_pool_of_two_while_idle(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        """Beta's 6 workers give routing two slots: the options leave one free beside
        theirs and are planned (the owner, 2026-10-26: never any option but the default)."""
        router(standard_router())
        response = post(client, body_for(stress=70))
        assert response.status_code == 200
        assert response.json()["options"]
        assert our_advisory_locks() == 0

    @override_settings(ROUTING_CONCURRENCY=2)
    def test_a_plan_while_the_options_hold_their_slot_is_planned_on_betas_pool(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        """The review's blocker on beta's pool of two: the rider's own re-plan or ride
        re-route sent while their options compute takes the slot left beside them."""
        router(standard_router())
        address = "198.51.100.72"
        other = hold_slots([neighbours_client_slot(address), routing_slots(2)[-1]])
        try:
            response = client.post(
                "/api/route",
                data=json.dumps(body_for(stress=70)),
                content_type="application/json",
                HTTP_X_FORWARDED_FOR=address,
            )
        finally:
            other.close()
        assert response.status_code == 200

    @override_settings(ROUTING_CONCURRENCY=2)
    def test_refused_on_betas_pool_of_two_while_a_plan_runs(
        self,
        client,
        segments,  # noqa: F811
        router,  # noqa: F811
    ) -> None:
        fake = router(standard_router())
        other = hold_slots(routing_slots(2)[:1])
        try:
            response = post(client, body_for(stress=70))
        finally:
            other.close()
        assert response.status_code == 503
        assert fake.calls == []
        assert our_advisory_locks() == 0, "a refused request holds nothing"

    @override_settings(ROUTING_CONCURRENCY=1)
    def test_never_takes_a_pool_of_one(self, client, segments, router) -> None:  # noqa: F811
        fake = router(standard_router())
        assert post(client, body_for(stress=70)).status_code == 503
        assert fake.calls == []

    @override_settings(ROUTING_CONCURRENCY=3)
    def test_one_at_a_time_per_client(self, client, segments, router) -> None:  # noqa: F811
        router(standard_router())
        address = "198.51.100.71"
        other = hold_slots([neighbours_client_slot(address)])
        try:
            response = client.post(
                PATH,
                data=json.dumps(body_for(stress=70)),
                content_type="application/json",
                HTTP_X_FORWARDED_FOR=address,
            )
        finally:
            other.close()
        assert response.status_code == 429

    def test_the_slots_are_released(self, client, segments, router) -> None:  # noqa: F811
        router(standard_router())
        assert post(client, body_for(stress=70)).status_code == 200
        assert our_advisory_locks() == 0
