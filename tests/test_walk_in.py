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


# The r5 residual panel of 2026-12-11, Cargo 4: Fells Point to Druid Hill Park ended its ride
# 114 m from the point, then walked 668 m back along the trail just ridden to end 79 m from it.
NEAR_END = [-77.0436, 38.9086]  # about 110 m past the ride's end


def walk_router(monkeypatch, length_km: float, ends_at=None, time_s: float = 255.0):
    calls: list[dict] = []

    def fake_call(variant, action, payload, _deadline):
        calls.append(payload)
        shape = [(p["lon"], p["lat"]) for p in payload["locations"]]
        if ends_at is not None:
            shape[-1] = tuple(ends_at)
        return {
            "trip": {
                "legs": [
                    {
                        "shape": encode_polyline6(shape),
                        "summary": {"length": length_km, "time": time_s},
                    }
                ]
            }
        }

    monkeypatch.setattr(routing, "_call", fake_call)
    return calls


def test_a_walk_many_times_the_gap_is_left_out(monkeypatch) -> None:
    walk_router(monkeypatch, 0.668)
    assert routing.walk_in(RIDE[0], NEAR_END, RIDE, deadline()) is None
    # Up to three times the gap plus 100 m it is offered.
    walk_router(monkeypatch, 0.4)
    assert routing.walk_in(RIDE[0], NEAR_END, RIDE, deadline())["end"] is not None


def test_a_walk_that_ends_little_nearer_the_point_is_left_out(monkeypatch) -> None:
    # The walk's own end lies 79 m from the point, against the ride's 110 m.
    short_of = [-77.0436, 38.9093]
    walk_router(monkeypatch, 0.2, ends_at=short_of)
    assert routing.walk_in(RIDE[0], NEAR_END, RIDE, deadline()) is None


# The r5 panel, E-bike 4: Venice to Payne Park passed 255 m from the park, then rode 1.8 km
# more round to reach it.
def _leg(points: list, seconds: float) -> dict:
    from routemaker.geo import Point, haversine

    metres = sum(haversine(Point(*a), Point(*b)) for a, b in zip(points, points[1:], strict=False))
    return {
        "shape": encode_polyline6(points),
        "summary": {"length": metres / 1000.0, "time": seconds, "cost": seconds},
        "elevation": [10.0] * (int(metres // routing.ELEVATION_INTERVAL_M) + 1),
        "maneuvers": [
            {"type": 1, "begin_shape_index": 0, "end_shape_index": 2},
            {"type": 10, "begin_shape_index": 2, "end_shape_index": len(points) - 1},
            {"type": 4, "begin_shape_index": len(points) - 1, "end_shape_index": len(points) - 1},
        ],
    }


PASS_POINT = [-77.0300, 38.9000]
LOOPED = [
    [-77.0400, 38.9020],
    [-77.0350, 38.9010],
    PASS_POINT,
    [-77.0250, 38.9000],
    [-77.0250, 38.8950],
    [-77.0300, 38.8950],
    [-77.0300, 38.8985],
]
PARK = [-77.0300, 38.8980]  # 220 m south of the pass, where the ride ends after its loop


def test_a_route_that_rides_round_to_its_end_stops_at_the_pass(monkeypatch) -> None:
    calls = walk_router(monkeypatch, 0.25, time_s=190.0)
    trip = {"legs": [_leg(LOOPED, 600.0)], "summary": {"length": 3.0, "time": 600.0}}
    passed = routing.pass_walk_end(trip, PARK, deadline())
    assert passed is not None and len(calls) == 1
    got, walk = passed
    leg = got["legs"][0]
    assert routing.decode_polyline6(leg["shape"])[-1] == tuple(PASS_POINT)
    assert leg["summary"]["length"] < trip["legs"][0]["summary"]["length"] / 2
    assert leg["maneuvers"][-1]["type"] == 4 and leg["maneuvers"][-1]["begin_shape_index"] == 2
    assert got["summary"]["time"] < 600.0
    # The answer's walk-in then walks from the pass to the park.
    line = [list(p) for p in routing.decode_polyline6(leg["shape"])]
    assert routing.walk_in(None, PARK, line, deadline())["end"] is not None


def test_the_pass_walk_is_answered_without_asking_again(monkeypatch) -> None:
    # The ride is cut at the pass for the walk found there: the walk-in carries that walk,
    # with no second ask, even when the plan's time has since run out.
    calls = walk_router(monkeypatch, 0.25, time_s=190.0)
    trip = {"legs": [_leg(LOOPED, 600.0)], "summary": {"length": 3.0, "time": 600.0}}
    got, walk = routing.pass_walk_end(trip, PARK, deadline())
    line = [list(p) for p in routing.decode_polyline6(got["legs"][0]["shape"])]
    spent = routing.Deadline(routing.clock() - 1.0, 5.0)
    answered = routing.walk_in(None, PARK, line, spent, end_walk=walk)
    assert answered["end"]["distance_m"] == walk["distance_m"]
    assert answered["end"]["to"] == "your destination"
    assert len(calls) == 1


def test_the_ride_is_kept_where_walking_in_is_slower(monkeypatch) -> None:
    walk_router(monkeypatch, 0.25, time_s=900.0)
    trip = {"legs": [_leg(LOOPED, 600.0)], "summary": {"length": 3.0, "time": 600.0}}
    assert routing.pass_walk_end(trip, PARK, deadline()) is None


def test_a_route_that_arrives_directly_asks_no_walk(monkeypatch) -> None:
    calls = walk_router(monkeypatch, 0.25)
    straight = [[-77.0400, 38.9020], [-77.0350, 38.9000], [-77.0300, 38.8985]]
    trip = {"legs": [_leg(straight, 300.0)], "summary": {"length": 1.0, "time": 300.0}}
    assert routing.pass_walk_end(trip, PARK, deadline()) is None
    assert calls == []


# Round 10 (the r9 panel, Cargo 2): the end's pass says what it weighed and why it kept the
# ride.
def test_the_end_pass_says_its_figures_and_why_it_kept_the_ride(monkeypatch) -> None:
    trip = {"legs": [_leg(LOOPED, 600.0)], "summary": {"length": 3.0, "time": 600.0}}
    walk_router(monkeypatch, 0.25, time_s=190.0)
    said: dict = {}
    assert routing.pass_walk_end(trip, PARK, deadline(), said=said) is not None
    assert said["refused"] is None and said["gap_m"] == 222 and said["walk_s"] == 190.0
    assert said["walk_m"] == 250 and said["cut_m"] > 1000 and said["ride_s"] > 190.0
    walk_router(monkeypatch, 0.25, time_s=900.0)
    said = {}
    assert routing.pass_walk_end(trip, PARK, deadline(), said=said) is None
    assert said["refused"] == "slower" and said["walk_s"] == 900.0
    monkeypatch.setattr(routing, "walk_leg", lambda *a, **k: None)
    said = {}
    assert routing.pass_walk_end(trip, PARK, deadline(), said=said) is None
    assert said["refused"] == "no_walk" and "walk_s" not in said


@pytest.mark.django_db
@pytest.mark.usefixtures("weekday_clock", "segments")
def test_a_plan_cut_at_the_pass_keeps_its_effort_and_counts_the_walk(client, monkeypatch) -> None:
    # The r9 panel, Cargo 2: the three plans the pass rule cut answered `effort_m` and
    # `detour` null, and a time that left the walk out.
    from test_route_api import LAT, VERTICES, post, route_answer, standard_router

    point = [VERTICES[3][0], LAT + 0.002]  # about 220 m north of the line's fourth vertex
    fake = standard_router()
    ride = fake.answers["route"]

    def route(payload):
        if payload.get("costing") != "pedestrian":
            return ride
        walk = route_answer([([VERTICES[3], tuple(point)], 0.25, [])])
        walk["trip"]["legs"][0]["summary"]["time"] = 40.0
        return walk

    fake.answers["route"] = route
    monkeypatch.setattr(routing, "_transport", fake)
    measured: list[float] = []
    monkeypatch.setattr(
        routing, "_detour", lambda route_m, *args, **kwargs: measured.append(route_m)
    )
    answer = post(client, {"points": [list(VERTICES[0]), point], "preset": "default"})
    assert answer.status_code == 200, answer.content
    body = answer.json()
    assert body["end_pass"]["refused"] is None and body["end_pass"]["walk_m"] == 250
    assert body["walk_in"]["end"]["distance_m"] == 250.0
    # The ride stops at the pass; its effort is still read, from its own profile.
    assert body["distance_m"] < 2200.0 and body["effort_m"] is not None
    assert body["effort_m"] >= body["distance_m"]
    # The detour is measured on the ride and the walk together.
    assert measured == [pytest.approx(body["distance_m"] + 250.0, abs=0.2)]
    assert body["door_to_door"] == {
        "distance_m": pytest.approx(body["distance_m"] + 250.0),
        "duration_s": pytest.approx(body["duration_s"] + 40.0),
        "walk_m": 250.0,
        "walk_s": 40.0,
    }


def cut_plan(client, monkeypatch, use: str | None = None, **ride) -> dict:
    """The answer of a plan whose end is cut at the pass above: the router's trace of the ride
    as cut ends there too. `use`: every edge's."""
    from test_route_api import (
        LAT,
        STANDARD_EDGES,
        VERTICES,
        post,
        route_answer,
        standard_router,
        trace_answer,
    )

    point = [VERTICES[3][0], LAT + 0.002]
    fake = standard_router()
    whole = fake.answers["route"]
    walk = route_answer([([VERTICES[3], tuple(point)], 0.25, [])])
    walk["trip"]["legs"][0]["summary"]["time"] = 40.0

    def trace(payload):
        shape = routing.decode_polyline6(payload["encoded_polyline"])
        last = len(shape) - 1
        answer = trace_answer(VERTICES[: last + 1], [e for e in STANDARD_EDGES if e[2] <= last])
        for edge in answer["edges"] if use else []:
            edge["use"] = use
        return answer

    fake.answers["route"] = lambda p: walk if p.get("costing") == "pedestrian" else whole
    fake.answers["trace_attributes"] = trace
    monkeypatch.setattr(routing, "_transport", fake)
    monkeypatch.setattr(routing, "_is_promoted", lambda variant: True)
    answer = post(client, {"points": [list(VERTICES[0]), point], **ride})
    assert answer.status_code == 200, answer.content
    body = answer.json()
    assert body["end_pass"]["refused"] is None
    return body


@pytest.mark.django_db
@pytest.mark.usefixtures("weekday_clock", "segments")
def test_the_door_to_door_time_has_the_sidewalks_slower_pace(client, monkeypatch) -> None:
    body = cut_plan(client, monkeypatch, use="sidewalk", preset="default")
    assert body["door_to_door"]["duration_s"] == pytest.approx(body["duration_s"] + 40.0)


@pytest.mark.django_db
@pytest.mark.usefixtures("weekday_clock", "segments")
@pytest.mark.parametrize(
    ("ride", "field", "figure"),
    [
        ({"preset": "mountain-bike"}, "mtb", "over_level_m"),
        ({"preset": "default", "easy_mtb": True}, "easy_mtb", "harder_m"),
    ],
)
def test_a_trail_past_the_cut_is_not_in_the_trail_figures(
    client, monkeypatch, ride, field, figure
) -> None:
    # Way 303, past the pass, is a level 4 trail the ride no longer reaches.
    monkeypatch.setattr(routing.mtb, "way_traits", lambda ways: {303: (True, 4, True)})
    monkeypatch.setattr(routing.easy_mtb, "way_levels", lambda ways: {303: 4})
    body = cut_plan(client, monkeypatch, **ride)
    assert body[field][figure] == 0.0


@pytest.mark.django_db
@pytest.mark.usefixtures("weekday_clock", "segments")
@pytest.mark.parametrize(
    ("ride", "field"),
    [
        ({"preset": "mountain-bike"}, "mtb"),
        ({"preset": "default", "easy_mtb": True}, "easy_mtb"),
    ],
)
def test_a_cut_ride_still_says_its_trail_search_ran_out_of_time(
    client, monkeypatch, ride, field
) -> None:
    """The answer cache reads it (`route_cache.keepable`): the next ask searches again."""
    module = getattr(routing, field)
    settle = module.settle

    def out_of_time(*args, **kwargs):
        trip, info = settle(*args, **kwargs)
        return trip, {**info, "limited": "time"}

    monkeypatch.setattr(module, "settle", out_of_time)
    body = cut_plan(client, monkeypatch, **ride)
    assert body[field]["limited"] == "time"


# The R7 panel, E-bike 3: King St Metro to Rosslyn began on a one-way service road whose exit
# turns away from the trip, rode about 500 m out and back with a U-turn in a 10 m stub, and
# came back past the start. The end's rule (`pass_walk_end`), at the start.
STATION = [-77.0300, 38.8980]  # 220 m south of the pass, where the ride begins its loop
OUT_AND_BACK = list(reversed(LOOPED))


def test_a_route_that_rides_away_and_back_past_its_start_begins_at_the_pass(monkeypatch) -> None:
    calls = walk_router(monkeypatch, 0.25, time_s=190.0)
    trip = {"legs": [_leg(OUT_AND_BACK, 600.0)], "summary": {"length": 3.0, "time": 600.0}}
    begun = routing.pass_walk_start(trip, STATION, deadline())
    assert begun is not None and len(calls) == 1
    got, walk, said = begun
    leg = got["legs"][0]
    shape = routing.decode_polyline6(leg["shape"])
    assert shape[0] == tuple(PASS_POINT) and shape[-1] == tuple(OUT_AND_BACK[-1])
    assert leg["summary"]["length"] < trip["legs"][0]["summary"]["length"] / 2
    assert got["summary"]["time"] < 600.0
    # Its maneuvers and elevations begin at the pass too.
    assert leg["maneuvers"][0]["begin_shape_index"] == 0
    assert leg["maneuvers"][-1]["end_shape_index"] == len(shape) - 1
    assert len(leg["elevation"]) < len(trip["legs"][0]["elevation"])
    # The walk is from the start asked to the pass, and the figures that decided are said.
    asked = calls[0]["locations"]
    assert (asked[0]["lon"], asked[0]["lat"]) == tuple(STATION)
    assert (asked[1]["lon"], asked[1]["lat"]) == tuple(PASS_POINT)
    assert said["gap_m"] == pytest.approx(222, abs=3) and said["walk_s"] == 190.0
    assert said["ride_s"] > said["walk_s"] and said["cut_m"] > 3 * said["gap_m"]
    # The answer's walk-in carries that walk, with no second ask.
    line = [list(p) for p in shape]
    spent = routing.Deadline(routing.clock() - 1.0, 5.0)
    answered = routing.walk_in(STATION, None, line, spent, start_walk=walk)
    assert answered["start"]["distance_m"] == walk["distance_m"]
    assert answered["start"]["to"] == "the route" and len(calls) == 1


def test_the_start_is_kept_where_walking_to_the_pass_is_slower(monkeypatch) -> None:
    walk_router(monkeypatch, 0.25, time_s=900.0)
    trip = {"legs": [_leg(OUT_AND_BACK, 600.0)], "summary": {"length": 3.0, "time": 600.0}}
    assert routing.pass_walk_start(trip, STATION, deadline()) is None


def test_a_route_that_leaves_its_start_directly_asks_no_walk(monkeypatch) -> None:
    calls = walk_router(monkeypatch, 0.25)
    straight = [[-77.0300, 38.8985], [-77.0350, 38.9000], [-77.0400, 38.9020]]
    trip = {"legs": [_leg(straight, 300.0)], "summary": {"length": 1.0, "time": 300.0}}
    assert routing.pass_walk_start(trip, STATION, deadline()) is None
    # A quick ride round a bend: the straight line on foot is already no quicker, so the
    # router is not asked at all.
    quick = {"legs": [_leg(OUT_AND_BACK, 120.0)], "summary": {"length": 3.0, "time": 120.0}}
    assert routing.pass_walk_start(quick, STATION, deadline()) is None
    assert calls == []


class TestTheRideTheStartsWalkReplacesIsTimedAsRidden:
    """Round 9 (the r8 panel of 2026-12-11, E-bike: King St Metro to Rosslyn unchanged,
    `start_cut` null and nothing on the answer to say why). The ride the walk replaces was
    timed as its share of the leg's time by length, so an out-and-back with a U-turn in a
    driveway counted as open riding at the trip's average speed."""

    def leg(self, seconds: float = 600.0) -> dict:
        leg = _leg(OUT_AND_BACK, seconds)
        last = len(OUT_AND_BACK) - 1
        # Right out of the station, a U-turn at the far corner, and on past the start: the
        # router's own times put most of the leg's ten minutes on the stretch before the pass.
        leg["maneuvers"] = [
            {"type": 1, "begin_shape_index": 0, "end_shape_index": 1, "time": 60.0},
            {"type": 10, "begin_shape_index": 1, "end_shape_index": 2, "time": 150.0},
            {"type": 13, "begin_shape_index": 2, "end_shape_index": 4, "time": 270.0},
            {"type": 8, "begin_shape_index": 4, "end_shape_index": last, "time": 120.0},
            {"type": 4, "begin_shape_index": last, "end_shape_index": last, "time": 0.0},
        ]
        return leg

    def test_by_its_own_maneuvers(self) -> None:
        leg = self.leg()
        shape = routing.decode_polyline6(leg["shape"])
        along = [0.0]
        for a, b in zip(shape, shape[1:], strict=False):
            along.append(along[-1] + routing.haversine_lonlat(a, b))
        k = shape.index(tuple(PASS_POINT))
        assert k == 4
        by_share = 600.0 * along[k] / along[-1]
        # The maneuvers up to the pass, whatever share of the length they are.
        assert routing._head_s(leg, k, along) == pytest.approx(480.0)
        assert by_share == pytest.approx(402, abs=2)
        # A pass inside a maneuver takes its share of that maneuver.
        assert routing._head_s(leg, 3, along) == pytest.approx(
            210.0 + 270.0 * (along[3] - along[2]) / (along[4] - along[2])
        )
        # No maneuver times: the leg's time by length, as before.
        assert routing._head_s(_leg(OUT_AND_BACK, 600.0), k, along) == pytest.approx(by_share)

    def test_a_walk_quicker_than_the_stretch_as_ridden_is_taken(self, monkeypatch) -> None:
        trip = {"legs": [self.leg()], "summary": {"length": 3.0, "time": 600.0}}
        # 450 s on foot: slower than the leg's time by length (402 s), quicker than the
        # stretch as the router timed it (480 s).
        walk_router(monkeypatch, 0.25, time_s=450.0)
        begun = routing.pass_walk_start(trip, STATION, deadline())
        assert begun is not None and begun[2]["ride_s"] == 480.0
        # 500 s on foot: slower than that, and the answer can say why and by how much.
        walk_router(monkeypatch, 0.25, time_s=500.0)
        said: dict = {}
        assert routing.pass_walk_start(trip, STATION, deadline(), said=said) is None
        assert said["refused"] == "slower" and said["ride_s"] == 480.0
        assert said["walk_s"] == 500.0 and said["walk_m"] == 250 and said["gap_m"] > 200

    def test_a_walk_slower_than_the_ride_is_never_taken_for_the_rides_turn_charge(
        self, monkeypatch
    ) -> None:
        """Round 10 (the r9 panel, Group Ride: Vienna to Reston began with a 389 m walk of
        316.6 s in place of a ride the router timed well under that, because round 9 added
        the plan's 30 s turn charge, a ranking price, for each turn of the ride). A walk is
        seconds, so it is weighed against the ride's seconds: 500 s on foot loses to a 480 s
        ride whatever its turns (a right and a U-turn here, 4 x 30 s by round 9's count)."""
        trip = {"legs": [self.leg()], "summary": {"length": 3.0, "time": 600.0}}
        walk_router(monkeypatch, 0.25, time_s=500.0)
        said: dict = {}
        assert routing.pass_walk_start(trip, STATION, deadline(), said=said) is None
        assert said == {**said, "refused": "slower", "ride_s": 480.0, "walk_s": 500.0}
        with pytest.raises(TypeError):
            routing.pass_walk_start(trip, STATION, deadline(), turn_s=30.0)

    def test_a_pass_with_no_way_on_foot_says_so(self, monkeypatch) -> None:
        def refuse(*_args):
            raise routing.RouterRefused(400, 442, "no path")

        monkeypatch.setattr(routing, "_call", refuse)
        trip = {"legs": [self.leg()], "summary": {"length": 3.0, "time": 600.0}}
        said: dict = {}
        assert routing.pass_walk_start(trip, STATION, deadline(), said=said) is None
        assert said["refused"] == "no_walk" and "walk_s" not in said

    def test_a_route_that_never_comes_back_says_nothing(self, monkeypatch) -> None:
        walk_router(monkeypatch, 0.25)
        straight = [[-77.0300, 38.8985], [-77.0350, 38.9000], [-77.0400, 38.9020]]
        trip = {"legs": [_leg(straight, 300.0)], "summary": {"length": 1.0, "time": 300.0}}
        said: dict = {}
        assert routing.pass_walk_start(trip, STATION, deadline(), said=said) is None
        assert said == {}
