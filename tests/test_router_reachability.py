"""The router's reachability walk is asked only where a route starts, stops or ends."""

import pytest

from core import beside_roads, ferries, routing


@pytest.fixture
def sent(monkeypatch):
    calls = []

    def transport(url, payload, timeout):
        calls.append(payload)
        return []

    monkeypatch.setattr(routing, "_transport", transport)
    return calls


def test_a_routes_exclusions_are_not_walked_and_its_points_are(sent):
    payload = {
        "locations": [{"lon": -77.0, "lat": 38.9}, {"lon": -77.1, "lat": 38.9}],
        "exclude_locations": [{"lon": -77.05, "lat": 38.9, "radius": 3}],
        "costing": "bicycle",
    }
    routing._call("standard", "route", payload, routing.Deadline(routing.clock() + 5, 5))
    assert sent[0]["exclude_locations"] == [
        {"lon": -77.05, "lat": 38.9, "radius": 3, "minimum_reachability": 0}
    ]
    assert sent[0]["locations"] == payload["locations"]
    assert "minimum_reachability" not in payload["exclude_locations"][0]


def test_a_route_with_no_exclusions_is_sent_as_it_is(sent):
    payload = {"locations": [{"lon": -77.0, "lat": 38.9}], "costing": "bicycle"}
    routing._call("standard", "route", payload, routing.Deadline(routing.clock() + 5, 5))
    # A boarding's wait is on every search by bike (tests/test_ferries.py).
    wait = {"costing_options": {"bicycle": {"ferry_cost": ferries.WAIT_S}}}
    assert sent == [{**payload, **wait}]


def test_the_roads_beside_are_not_walked(sent):
    beside_roads._locate([(-77.0, 38.9)], 1.0)
    assert sent[0]["locations"][0]["minimum_reachability"] == 0
