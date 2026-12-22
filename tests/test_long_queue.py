"""Long trips under load (Stephen, 2026-12-22): a trip past the alternates span waits its turn
(503 `long_queued`, Retry-After) while no routing slot is free beside its own or the long slot
is taken, short plans first; on an idle server nothing changes."""

from __future__ import annotations

import pytest
from django.http import JsonResponse
from django.test import override_settings
from test_route_api import hold_slots, other_connection, post, spanning  # noqa: F401

from core import api, ratelimit, routing

pytestmark = [pytest.mark.usefixtures("weekday_clock"), pytest.mark.django_db]

US = [-77.0063, 38.8973]
PENN = [-76.6158, 39.3074]
NEAR = [-77.0, 38.95]


@pytest.fixture
def no_route(monkeypatch):
    """Every plan that gets as far as the router stops there (422): the queue comes before."""
    planned: list = []

    def stop(*a, **k):
        planned.append(a)
        raise routing.NoRoute("stop", no_path=True)

    monkeypatch.setattr(routing, "plan", stop)
    return planned


def crowded(monkeypatch, value: bool) -> None:
    monkeypatch.setattr(ratelimit, "routing_crowded", lambda request=None: value)


def test_a_long_trip_waits_its_turn_while_the_pool_is_crowded(client, monkeypatch, no_route):
    crowded(monkeypatch, True)
    response = post(client, {"points": [US, PENN], "preset": "default"})
    assert response.status_code == 503
    assert response.json()["code"] == "long_queued"
    assert response["Retry-After"] == str(api.LONG_QUEUE_RETRY_S)
    assert no_route == []


def test_a_short_trip_is_never_queued(client, monkeypatch, no_route):
    crowded(monkeypatch, True)
    assert post(client, {"points": [US, NEAR], "preset": "default"}).status_code == 422


def test_a_ride_replan_is_never_queued(client, monkeypatch, no_route):
    crowded(monkeypatch, True)
    body = {"points": [US, PENN], "preset": "default", "ride_replan": True}
    assert post(client, body).status_code != 503


@pytest.mark.parametrize(
    ("extra", "body"),
    [
        ({}, {"quick": True}),
        ({"HTTP_X_GO_PLAN": "1"}, {}),
    ],
    ids=["go-first-route", "go-full-plan"],
)
def test_go_plans_are_never_queued(client, monkeypatch, no_route, extra, body):
    crowded(monkeypatch, True)
    response = post(client, {"points": [US, PENN], "preset": "default", **body}, **extra)
    assert response.status_code == 422


def test_a_long_trip_that_has_waited_long_enough_is_planned_however_crowded(
    client, monkeypatch, no_route
):
    crowded(monkeypatch, True)
    body = {"points": [US, PENN], "preset": "default"}
    waited = str(api.LONG_QUEUE_AGED_S - 5)
    assert post(client, body, HTTP_X_QUEUED_S=waited).status_code == 503
    aged = str(api.LONG_QUEUE_AGED_S)
    assert post(client, body, HTTP_X_QUEUED_S=aged).status_code == 422
    assert post(client, body, HTTP_X_QUEUED_S="nan").status_code == 503


def test_an_idle_server_plans_a_long_trip_at_once(client, monkeypatch, no_route):
    crowded(monkeypatch, False)
    assert post(client, {"points": [US, PENN], "preset": "default"}).status_code == 422
    assert len(no_route) == 1


def test_a_taken_long_slot_queues_a_long_ride_and_a_clients_own_stays_429(
    client, monkeypatch, no_route
):
    crowded(monkeypatch, False)
    long_slot_refused(monkeypatch, 503)
    # Points the test map covers, past the confirm span (as tests/test_longcalm_api.py).
    body = long_ride_body()
    assert routing.straight_span_m(body["points"]) > api.CONFIRM_SPAN_M
    response = post(client, body)
    assert response.status_code == 503 and response.json()["code"] == "long_queued"
    long_slot_refused(monkeypatch, 429)
    assert post(client, body).status_code == 429


def long_slot_refused(monkeypatch, status: int) -> None:
    real = ratelimit.acquire

    def acquire(request, limit, **kw):
        if limit.scope_id == ratelimit.LONG_ROUTING_IN_FLIGHT.scope_id:
            refusal = JsonResponse({"error": "busy"}, status=status)
            refusal["Retry-After"] = "2"
            return [], refusal
        return real(request, limit, **kw)

    monkeypatch.setattr(ratelimit, "acquire", acquire)


def long_ride_body(**extra) -> dict:
    a, b = spanning(100)
    points = [a, b, [b[0] + 0.6 * (a[0] - b[0]), b[1] + 0.6 * (a[1] - b[1])]]
    return {"points": points, "preset": "default", "confirm_long": True, **extra}


def test_a_ride_replan_is_not_queued_for_the_long_slot(client, monkeypatch, no_route):
    crowded(monkeypatch, False)
    long_slot_refused(monkeypatch, 503)
    response = post(client, long_ride_body(ride_replan=True))
    assert response.status_code == 503 and response.json().get("code") != "long_queued"


def test_a_trip_waiting_for_the_long_slot_is_not_charged_its_points(client, monkeypatch, no_route):
    crowded(monkeypatch, False)
    long_slot_refused(monkeypatch, 503)
    charged: list = []
    monkeypatch.setattr(api, "_charge_points", lambda request, body: charged.append(1))
    assert post(client, long_ride_body()).json()["code"] == "long_queued"
    assert charged == []


class TestCrowded:
    @override_settings(ROUTING_CONCURRENCY=2)
    def test_one_slot_free_beside_the_plans_own_is_not_crowded(self) -> None:
        limit = ratelimit.ROUTING_IN_FLIGHT
        other = hold_slots([(limit.total_class, 0)])
        try:
            assert not ratelimit.routing_crowded()
        finally:
            other.close()

    @override_settings(ROUTING_CONCURRENCY=2)
    def test_every_slot_taken_is_crowded(self) -> None:
        limit = ratelimit.ROUTING_IN_FLIGHT
        other = hold_slots([(limit.total_class, 0), (limit.total_class, 1)])
        try:
            assert ratelimit.routing_crowded()
        finally:
            other.close()

    @override_settings(ROUTING_CONCURRENCY=2)
    def test_the_calmer_look_counts_free_since_it_gives_way(self) -> None:
        limit = ratelimit.ROUTING_IN_FLIGHT
        look = ratelimit.CALMER_LATER_IN_FLIGHT
        other = hold_slots(
            [
                (limit.total_class, 0),
                (limit.total_class, 1),
                (ratelimit._client_class(look), ratelimit.SITE_WIDE),
            ]
        )
        try:
            assert not ratelimit.routing_crowded()
        finally:
            other.close()

    @override_settings(ROUTING_CONCURRENCY=1)
    def test_never_on_a_pool_of_one(self) -> None:
        other = hold_slots([(ratelimit.ROUTING_IN_FLIGHT.total_class, 0)])
        try:
            assert not ratelimit.routing_crowded()
        finally:
            other.close()

    @override_settings(ROUTING_CONCURRENCY=2)
    def test_the_route_options_count_free(self) -> None:
        limit = ratelimit.ROUTING_IN_FLIGHT
        options = ratelimit.NEIGHBOURS_IN_FLIGHT
        other = hold_slots(
            [
                (limit.total_class, 0),
                (limit.total_class, 1),
                (ratelimit._client_class(options), 12345),
            ]
        )
        try:
            assert not ratelimit.routing_crowded()
        finally:
            other.close()

    @override_settings(ROUTING_CONCURRENCY=2)
    def test_the_replaced_plans_slot_counts_free_while_it_holds_it(self) -> None:
        from django.test import RequestFactory

        limit = ratelimit.ROUTING_IN_FLIGHT
        request = RequestFactory().post("/api/route")
        client = ratelimit._client_lock_id(ratelimit.client_key(ratelimit.client_address(request)))
        own = ratelimit._client_class(limit)
        slots = [(limit.total_class, 0), (limit.total_class, 1), (own, client)]
        other = hold_slots(slots)
        try:
            request.replaces_plan = True
            # Its own plan alone: no other plan of the client's to count free.
            assert ratelimit.routing_crowded(request)
        finally:
            other.close()
        other = hold_slots([*slots, (own + 1, client)])
        try:
            assert ratelimit.routing_crowded()
            assert not ratelimit.routing_crowded(request)
            request.replaces_plan = False
            assert ratelimit.routing_crowded(request)
        finally:
            other.close()
