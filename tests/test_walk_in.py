"""The walk to a route end the bike route cannot reach (owner 2026-10-17: "we should let
them route there, but switch to walk mode. You're almost always able to portage your
bike.")."""

from __future__ import annotations

import pytest
from test_route_api import segments  # noqa: F401 - the live segment table, a fixture

from core import routing
from core.dedodge import encode_polyline6

RIDE = [[-77.0440, 38.9100], [-77.0436, 38.9096]]
# The MLK Memorial's plaza, about 1,100 ft (340 m) from where a ride along the line ends.
ASKED_END = [-77.0436, 38.9066]


def deadline() -> routing.Deadline:
    return routing.Deadline(routing.clock() + 30, 10)


@pytest.fixture
def router(monkeypatch):
    calls: list[dict] = []

    def install(length_km: float = 0.34):
        def fake_call(variant, action, payload, _deadline):
            calls.append({"variant": variant, "action": action, "payload": payload})
            shape = [(p["lon"], p["lat"]) for p in payload["locations"]]
            return {
                "trip": {
                    "legs": [
                        {
                            "shape": encode_polyline6(shape),
                            "summary": {"length": length_km, "time": 255.0},
                        }
                    ]
                }
            }

        monkeypatch.setattr(routing, "_call", fake_call)
        return calls

    return install


def test_an_end_near_the_ride_needs_no_walk(router) -> None:
    calls = router()
    assert routing.walk_in(RIDE[0], RIDE[-1], RIDE, deadline()) is None
    assert calls == []


def test_an_end_the_ride_stops_short_of_gets_a_walk_on_foot(router) -> None:
    calls = router()
    walk = routing.walk_in(RIDE[0], ASKED_END, RIDE, deadline())
    assert walk["start"] is None
    end = walk["end"]
    assert end["to"] == "your destination"
    assert end["distance_m"] == 340.0
    assert end["geometry"]["coordinates"][0] == RIDE[-1]
    assert end["geometry"]["coordinates"][-1] == ASKED_END
    assert calls[0]["payload"]["costing"] == "pedestrian"
    assert calls[0]["variant"] == routing.Variant.STANDARD.value


def test_a_start_off_the_ride_walks_to_the_route(router) -> None:
    router()
    walk = routing.walk_in(ASKED_END, None, list(reversed(RIDE)), deadline())
    assert walk["end"] is None
    assert walk["start"]["to"] == "the route"
    assert walk["start"]["geometry"]["coordinates"][0] == ASKED_END


def test_a_walk_longer_than_the_most_is_left_out(router) -> None:
    router(length_km=routing.WALK_IN_MAX_M / 1000 + 0.1)
    assert routing.walk_in(RIDE[0], ASKED_END, RIDE, deadline()) is None


def test_a_point_the_planner_moved_gets_no_walk(router) -> None:
    calls = router()
    assert routing.walk_in(None, None, RIDE, deadline()) is None
    assert calls == []


def test_a_walk_the_router_refuses_is_left_out(monkeypatch) -> None:
    def refuse(*_args):
        raise routing.RouterRefused(400, 442, "No path could be found for input")

    monkeypatch.setattr(routing, "_call", refuse)
    assert routing.walk_in(RIDE[0], ASKED_END, RIDE, deadline()) is None


def test_no_walk_is_asked_once_the_time_is_spent(router) -> None:
    calls = router()
    spent = routing.Deadline(routing.clock(), 10)
    assert routing.walk_in(RIDE[0], ASKED_END, RIDE, spent) is None
    assert calls == []


def test_a_route_offered_beside_with_the_same_ends_keeps_the_walk() -> None:
    walk = {"start": None, "end": {"distance_m": 340.0}}
    answer = {"geometry": {"coordinates": RIDE}, "walk_in": walk}
    beside = {"geometry": {"coordinates": [RIDE[0], [-77.0450, 38.9098], RIDE[-1]]}}
    elsewhere = {"geometry": {"coordinates": [RIDE[0], [-77.0400, 38.9050]]}}
    assert routing.walk_in_for(beside, answer) is walk
    assert routing.walk_in_for(elsewhere, answer) is None
    assert routing.walk_in_for(beside, {**answer, "walk_in": None}) is None


# Review 2026-12-02, R9: a walk-in, and a Novice walk past a busy stretch, were routed with no
# closures, so a route that went round a closed trail drew its walk through it, unwarned.
CLOSED = [[-77.0438, 38.9080], [-77.0430, 38.9080], [-77.0430, 38.9085], [-77.0438, 38.9080]]
MARKED = [[-77.0445, 38.9070], [-77.0441, 38.9070], [-77.0441, 38.9072], [-77.0445, 38.9070]]


def test_a_walk_goes_round_the_plans_closures_on_foot(router) -> None:
    calls = router()
    routing.walk_in(RIDE[0], ASKED_END, RIDE, deadline(), lambda: ([CLOSED, MARKED], [MARKED]))
    assert calls[0]["payload"]["exclude_polygons"] == [CLOSED, MARKED]


def test_a_walk_with_no_way_round_keeps_only_the_riders_marked_roads(monkeypatch) -> None:
    asked: list[dict] = []

    def call(variant, action, payload, _deadline):
        asked.append(payload)
        if len(asked) == 1:
            raise routing.RouterRefused(400, 442, "No path could be found for input")
        shape = [(p["lon"], p["lat"]) for p in payload["locations"]]
        leg = {"shape": encode_polyline6(shape), "summary": {"length": 0.34, "time": 255.0}}
        return {"trip": {"legs": [leg]}}

    monkeypatch.setattr(routing, "_call", call)
    walk = routing.walk_in(
        RIDE[0], ASKED_END, RIDE, deadline(), lambda: ([CLOSED, MARKED], [MARKED])
    )
    assert walk["end"]["distance_m"] == 340.0
    assert [p.get("exclude_polygons") for p in asked] == [[CLOSED, MARKED], [MARKED]]


def test_a_walk_round_the_closures_that_runs_out_of_its_call_is_asked_again(monkeypatch) -> None:
    """Review of the R9 fix: a slow call with the closures is retried as a refusal is."""
    asked: list[dict] = []

    def call(variant, action, payload, _deadline):
        asked.append(payload)
        if len(asked) == 1:
            raise routing.DeadlineExceeded()
        shape = [(p["lon"], p["lat"]) for p in payload["locations"]]
        leg = {"shape": encode_polyline6(shape), "summary": {"length": 0.34, "time": 255.0}}
        return {"trip": {"legs": [leg]}}

    monkeypatch.setattr(routing, "_call", call)
    walk = routing.walk_in(
        RIDE[0], ASKED_END, RIDE, deadline(), lambda: ([CLOSED, MARKED], [MARKED])
    )
    assert walk["end"]["distance_m"] == 340.0
    assert [p.get("exclude_polygons") for p in asked] == [[CLOSED, MARKED], [MARKED]]


def test_a_cancelled_walk_is_not_asked_again(monkeypatch) -> None:
    asked: list[dict] = []

    def call(variant, action, payload, _deadline):
        asked.append(payload)
        raise routing.PlanCancelled("replaced")

    monkeypatch.setattr(routing, "_call", call)
    closures = lambda: ([CLOSED, MARKED], [MARKED])  # noqa: E731
    assert routing.walk_in(RIDE[0], ASKED_END, RIDE, deadline(), closures) is None
    assert len(asked) == 1


def test_the_plans_closures_on_foot_are_read_once_and_only_when_a_walk_is_asked(
    monkeypatch,
) -> None:
    from types import SimpleNamespace

    read: list = []

    def foot_zones(points, when, **kwargs):
        read.append((points, when, kwargs))
        assert kwargs["blocked_lines"] == ((tuple(RIDE[0]), tuple(RIDE[1])),)
        return SimpleNamespace(blocked=[MARKED]), [CLOSED, MARKED]

    monkeypatch.setattr(routing.work_zones, "foot_zones", foot_zones)
    dials = routing.Dials(blocked=((tuple(RIDE[0]), tuple(RIDE[1])),))
    closures = routing.foot_closures([RIDE[0], ASKED_END], "weekday_offpeak", dials)
    assert read == []
    assert closures() == ([CLOSED, MARKED], [MARKED])
    assert closures() == ([CLOSED, MARKED], [MARKED])
    assert len(read) == 1


@pytest.mark.django_db
@pytest.mark.usefixtures("weekday_clock", "segments")
def test_a_plans_walk_in_leaves_out_its_closures_on_foot(client, monkeypatch) -> None:
    from types import SimpleNamespace

    from test_route_api import LAT, VERTICES, post, standard_router

    monkeypatch.setattr(
        routing.work_zones,
        "foot_zones",
        lambda points, when, **kwargs: (SimpleNamespace(blocked=[]), [CLOSED]),
    )
    fake = standard_router()
    monkeypatch.setattr(routing, "_transport", fake)
    off_the_end = [VERTICES[-1][0], LAT + 0.003]  # about 1,100 ft (330 m) off the ride's end
    body = {"points": [list(VERTICES[0]), off_the_end], "preset": "default"}
    assert post(client, body).status_code == 200
    walks = [p for _url, p in fake.calls if p.get("costing") == "pedestrian"]
    assert walks and all(p["exclude_polygons"] == [CLOSED] for p in walks)
