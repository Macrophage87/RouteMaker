"""The hilliest loop of about a length (`core.hill_loop`), for Mountain Goat's Loop by distance.
The router is a stand-in: every way is its straight line over a made-up plain with cone hills, so
what a loop climbs can be checked against the hills it was given."""

from __future__ import annotations

import json
import math
import random

import pytest

from core import bike_loop, dedodge, hill_loop, hillseek, routing
from routemaker.geo import Point, haversine

START = (-77.0365, 38.8977)
MILE = bike_loop.METRES_PER_MILE
NORTH = 111_320.0
EAST = NORTH * math.cos(math.radians(START[1]))
RADIUS = 800.0


def at(x: float, y: float) -> tuple[float, float]:
    """The point `x` metres east and `y` north of the start."""
    return (START[0] + x / EAST, START[1] + y / NORTH)


def hill(name: str, x: float, y: float, height: float = 60.0, **more) -> hillseek.Climb:
    """A climb up the south side of the cone hill whose top is at (x, y)."""
    line = [at(x, y - RADIUS * (1 - k / 8)) for k in range(9)]
    return hillseek.Climb(name, "4", RADIUS, height, 100 * height / RADIUS, line, **more)


HILLS = [
    hill(f"h{k}", 4500 * math.sin(k * math.pi / 4), 4500 * math.cos(k * math.pi / 4))
    for k in range(8)
]


class Plain:
    """A /route over the plain: straight legs, `winds` times as long as they
    look. A leg to a point `zigzag` picks out has six turns in its directions."""

    def __init__(
        self, hills=HILLS, shut_refuses: bool = False, winds: float = 1.0, zigzag=None
    ) -> None:
        self.tops = [(c.summit, c.gain_m) for c in hills]
        self.shut_refuses = shut_refuses
        self.winds = winds
        self.zigzag = zigzag or (lambda p: False)
        self.payloads: list[dict] = []

    def height(self, p) -> float:
        return max(
            (
                gain * max(0.0, 1 - haversine(Point(*p), Point(*top)) / RADIUS)
                for top, gain in self.tops
            ),
            default=0.0,
        )

    def __call__(self, payload: dict, cap_s: float):
        self.payloads.append(payload)
        if self.shut_refuses and payload.get("exclude_locations"):
            raise routing.RouterRefused(400, 442, "no way")
        points = [(p["lon"], p["lat"]) for p in payload["locations"]]
        legs, total = [], 0.0
        for a, b in zip(points, points[1:], strict=False):
            metres = haversine(Point(*a), Point(*b)) * self.winds
            steps = max(1, round(metres / routing.ELEVATION_INTERVAL_M))
            line = [
                (a[0] + (b[0] - a[0]) * k / steps, a[1] + (b[1] - a[1]) * k / steps)
                for k in range(steps + 1)
            ]
            total += metres
            legs.append(
                {
                    "shape": dedodge.encode_polyline6(line),
                    "summary": {"length": metres / 1000.0},
                    "elevation": [self.height(p) for p in line],
                    "maneuvers": [{"type": 10}] * (6 if self.zigzag(b) else 0),
                }
            )
        return {"trip": {"legs": legs, "summary": {"length": total / 1000.0}}}, "standard"


def payload_of(points):
    return {"locations": [{"lon": lon, "lat": lat} for lon, lat in points]}


def find(ask, climbs, miles: float = 20, trace=None, count: int = 3):
    router = bike_loop.Router(routing.clock() + 30, ask, trace)
    return hill_loop.search(router, START, miles * MILE, payload_of, climbs, count)[1]


class TestSearch:
    def test_the_loop_goes_over_the_hills_and_comes_back_near_the_length(self) -> None:
        rides = find(Plain(), HILLS)
        assert rides
        best = rides[0]
        assert best.line[0] == pytest.approx(START) and best.line[-1] == pytest.approx(START)
        assert 0.88 * 20 * MILE <= best.metres <= 1.05 * 20 * MILE
        # Each hill is climbed from its south, so six of the eight fit: about 60 m each.
        assert best.climb_m >= 6 * 55
        # No road ridden twice, but for a crossing.
        assert best.retrace_m <= 20

    def test_a_shorter_loop_rides_fewer_hills_and_stays_near_its_length(self) -> None:
        best = find(Plain(), HILLS, miles=9)[0]
        assert best.metres <= 1.05 * 9 * MILE
        assert 55 <= best.climb_m < 5 * 60

    def test_the_same_ask_gives_the_same_loop(self) -> None:
        lines = [[r.line for r in find(Plain(), HILLS)] for _ in range(2)]
        assert lines[0] == lines[1]

    def test_a_calm_hill_is_picked_over_a_slightly_higher_one_on_a_busy_road(self) -> None:
        calm, busy = hill("calm", -4000, 0, 60.0), hill("busy", 4000, 0, 70.0)

        def trace(parts, graph, cap_s):
            metres = hill_loop.metres_between
            out = {"1": 0.0, "4": 0.0}
            for part in parts:
                for a, b in zip(part, part[1:], strict=False):
                    out["4" if a[0] > START[0] + 1500 / EAST else "1"] += metres(a, b)
            return out

        # Room for one of the two.
        plain = Plain([calm, busy], winds=1.25)
        rides = find(plain, [calm, busy], miles=7, trace=trace)
        assert min(p[0] for p in rides[0].line) == pytest.approx(calm.summit[0], abs=1e-3)
        # Unread levels charge nothing: the higher one.
        rides = find(plain, [calm, busy], miles=7)
        assert max(p[0] for p in rides[0].line) == pytest.approx(busy.summit[0], abs=1e-3)

    def test_a_simple_way_up_is_picked_over_a_slightly_higher_one_with_many_turns(self) -> None:
        simple, fiddly = hill("simple", -4000, 0, 60.0), hill("fiddly", 4000, 0, 70.0)
        both = [simple, fiddly]
        # Room for one of the two.
        turning = Plain(both, winds=1.25, zigzag=lambda p: p[0] > START[0] + 1500 / EAST)
        best = find(turning, both, miles=7)[0]
        assert min(p[0] for p in best.line) == pytest.approx(simple.summit[0], abs=1e-3)
        assert best.turns == 0
        # With no turns either way, the higher one.
        best = find(Plain(both, winds=1.25), both, miles=7)[0]
        assert max(p[0] for p in best.line) == pytest.approx(fiddly.summit[0], abs=1e-3)

    def test_a_start_no_single_climb_is_worth_leaving_still_gets_its_loop(self) -> None:
        # Every way out and home has more turns than one hill earns; several hills earn them.
        paper = hill_loop.Paper(START, HILLS)
        for (a, b), metres in paper.straight.items():
            turns = 15.0 if hill_loop.HOME in (a, b) else 0.0
            paper.known[a, b] = hill_loop.Stretch([], metres, 0.0, turns=turns)
        loop = tuple(range(6))
        rng = random.Random(hill_loop.SEED)
        assert hill_loop.solve(paper, 20 * MILE, 3, rng) == []
        assert hill_loop.solve(paper, 20 * MILE, 3, rng, [loop])

    def test_a_loop_with_room_left_takes_a_climb_that_costs_a_little_more_than_it_earns(
        self, monkeypatch
    ) -> None:
        # Two climbs a mile or so apart; the way on to the second has more turns than it earns.
        paper = hill_loop.Paper(START, HILLS[:2])
        for (a, b), metres in paper.straight.items():
            turns = 25.0 if hill_loop.HOME not in (a, b) else 0.0
            paper.known[a, b] = hill_loop.Stretch([], metres, 0.0, turns=turns)

        def best(limit_m: float) -> set[int]:
            return set(hill_loop.solve(paper, limit_m, 1, random.Random(1))[0])

        assert best(20 * MILE) == {0, 1}
        monkeypatch.setattr(hill_loop, "SHORT_COST", 0.0)
        assert len(best(20 * MILE)) == 1

    def test_a_ride_is_charged_for_the_length_it_leaves(self) -> None:
        router = bike_loop.Router(routing.clock() + 30, Plain(), None)
        for left in (3000.0, -500.0):
            finder = hill_loop.Finder(router, START, 8000.0 + left, payload_of, [])
            ride = finder.whole([at(0, 4000)])
            assert ride.short_m == pytest.approx(max(left, 0.0), abs=50)
            given_up = hill_loop.RETRACE_COST * ride.retrace_m
            left_out = hill_loop.SHORT_COST * ride.short_m
            assert ride.score == pytest.approx(ride.climb_m - given_up - left_out)
            assert left < 0 or left_out > 50

    def test_no_climbs_and_a_router_that_answers_nothing_are_no_loops(self) -> None:
        assert find(Plain(), []) == []

        def down(payload, cap_s):
            raise routing.RouterUnavailable("down")

        assert find(down, HILLS) == []

    def test_a_loops_stress_is_read_as_one_line_and_leg_by_leg_where_that_fails(self) -> None:
        asked: list[int] = []

        def trace(parts, graph, cap_s):
            asked.append(len(parts))
            return {"1": 1.0}

        assert find(Plain(), HILLS, trace=trace)[0].stress == {"1": 1.0}
        assert set(asked) == {1}

        def legs_only(parts, graph, cap_s):
            return {"1": float(len(parts))} if len(parts) > 1 else None

        assert find(Plain(), HILLS, trace=legs_only)[0].stress["1"] > 1

    def test_a_stretchs_stress_is_read_only_when_asked_for(self) -> None:
        router = bike_loop.Router(routing.clock() + 30, Plain(), lambda *a: {"4": 100.0})
        finder = hill_loop.Finder(router, START, 20 * MILE, payload_of, HILLS)
        key = (hill_loop.HOME, 0)
        finder.learn([key])
        way = finder.paper.known[key]
        assert way.stress is None and way.unread
        quiet = way.worth
        finder.learn([], [key])
        assert way.stress == {"4": 100.0} and not way.unread
        assert way.worth == pytest.approx(quiet - hill_loop.VERY_BUSY_COST * 100)

    def test_a_loop_ridden_twice_over_is_offered_only_where_it_is_the_best(
        self, monkeypatch
    ) -> None:
        assert len(find(Plain(), HILLS, miles=9)) > 1
        monkeypatch.setattr(hill_loop, "retraced", lambda line: 5000.0)
        assert len(find(Plain(), HILLS, miles=9)) == 1

    def test_a_loop_too_much_ridden_twice_is_replaced_by_the_next(self, monkeypatch) -> None:
        real, rode = hill_loop.Finder.ridden, []

        def ridden(self, order):
            ride = real(self, order)
            rode.append(1)
            if ride and len(rode) in (2, 3):
                ride.retrace_m = 0.5 * ride.metres
            return ride

        monkeypatch.setattr(hill_loop.Finder, "ridden", ridden)
        find(Plain(), HILLS, miles=9)
        assert len(rode) > 3

    def test_a_ride_with_its_stress_unread_does_not_replace_one_with_it_read(self) -> None:
        router = bike_loop.Router(routing.clock() + 30, Plain(), None)
        finder = hill_loop.Finder(router, START, 5000.0, payload_of, HILLS[:1])
        finder.learn(hill_loop.keys_of([0]))
        line = [START, at(0, 100)]
        read = hill_loop.Ride([line], 5000, 10, 0, stress={"4": 10_000.0})
        unread = hill_loop.Ride([line], 5000, 10, 0)
        rides = iter([read, unread, None])
        finder.whole = lambda points: next(rides)
        assert finder.ridden([0]) is read

    def test_no_loop_is_ridden_whole_with_its_stress_unread(self, monkeypatch) -> None:
        monkeypatch.setattr(hill_loop, "READ_LOOPS", 0)
        real, unread = hill_loop.Finder.ridden, []

        def ridden(self, order):
            unread.extend(self.unread([order]))
            return real(self, order)

        monkeypatch.setattr(hill_loop.Finder, "ridden", ridden)
        assert find(Plain(), HILLS, trace=lambda *a: {"4": 100.0})
        assert unread == []

    def test_unread_stress_does_not_lose_the_loop(self) -> None:
        def broken(parts, graph, cap_s):
            raise routing.DeadlineExceeded("slow")

        assert find(Plain(), HILLS, trace=broken)[0].stress is None

    def test_a_call_that_failed_once_is_asked_again(self) -> None:
        plain, failed = Plain(), set()

        def flaky(payload, cap_s):
            key = json.dumps(payload["locations"])
            if len(payload["locations"]) == 2 and key not in failed:
                failed.add(key)
                raise routing.RouterUnavailable("busy")
            return plain(payload, cap_s)

        assert find(flaky, HILLS)[0].climb_m >= 5 * 55
        assert failed

    def test_a_cancelled_search_stops(self) -> None:
        def cancelled(payload, cap_s):
            raise routing.PlanCancelled("cancelled")

        with pytest.raises(routing.PlanCancelled):
            find(cancelled, HILLS)

    def test_out_of_time_it_asks_nothing(self) -> None:
        ask = Plain()
        router = bike_loop.Router(routing.clock() - 1, ask, None)
        assert hill_loop.search(router, START, 20 * MILE, payload_of, HILLS, 3)[1] == []

    def test_a_way_on_is_asked_with_both_climbs_closed_then_open_where_there_is_none(self) -> None:
        ask = Plain(shut_refuses=True)
        assert find(ask, HILLS)
        shut = [p for p in ask.payloads if "exclude_locations" in p]
        assert shut and len(shut) < len(ask.payloads)
        for payload in shut:
            assert len(payload["exclude_locations"]) <= 200
            assert len(payload["locations"]) == 2


class TestDoublingBack:
    def test_a_way_back_down_the_climb_counts_as_ridden_twice(self) -> None:
        climb = HILLS[0]
        paper = hill_loop.Paper(START, [climb])
        up = hill_loop.Stretch(list(climb.line), climb.length_m, climb.gain_m)
        paper.add((0, 0), up)
        paper.add((0, hill_loop.HOME), hill_loop.Stretch([*reversed(climb.line), START], 4500, 0))
        keys = hill_loop.keys_of([0])
        assert keys == [(hill_loop.HOME, 0), (0, 0), (0, hill_loop.HOME)]
        assert paper.twice_m(keys) == pytest.approx(climb.length_m, rel=0.1)

    def test_a_climb_reached_only_by_riding_down_it_is_left_out(self) -> None:
        # 60 m of climbing, 800 m of it ridden down first: not worth it.
        climb = HILLS[0]
        paper = hill_loop.Paper(START, [climb])
        paper.add((0, 0), hill_loop.Stretch(list(climb.line), climb.length_m, climb.gain_m))
        paper.add((0, hill_loop.HOME), hill_loop.Stretch([climb.summit, at(3000, 0)], 5000, 0))
        down = [at(-3000, 0), *reversed(climb.line)]
        paper.add((hill_loop.HOME, 0), hill_loop.Stretch(down, 5000, 0))
        rng = random.Random(hill_loop.SEED)
        assert hill_loop.solve(paper, 20 * MILE, 3, rng) == []
        paper.add((hill_loop.HOME, 0), hill_loop.Stretch([at(-3000, 0), climb.foot], 5000, 0))
        paper._shared.clear()
        assert hill_loop.solve(paper, 20 * MILE, 3, rng) == [(0,)]

    def test_a_crossing_is_not_doubling_back(self) -> None:
        paper = hill_loop.Paper(START, HILLS[:2])
        paper.add((0, 0), hill_loop.Stretch([at(-500, 0), at(500, 0)], 1000, 10))
        paper.add((1, 1), hill_loop.Stretch([at(0, -500), at(0, 500)], 1000, 10))
        assert paper.twice_m([(0, 0), (1, 1)]) == 0


class TestNearby:
    def near(self, climbs, **more) -> list[str]:
        return [c.id for c in hill_loop.nearby(climbs, START, 20 * MILE, **more)]

    def test_busy_climbs_and_mountain_bike_trails_are_left_out(self) -> None:
        climbs = [
            hill("calm", 3000, 0),
            hill("busy", 0, 3000, busy=True),
            hill("mtb", -3000, 0, surface="m", unpaved=True),
        ]
        assert self.near(climbs) == ["calm"]

    def test_the_riders_settings_leave_out_gravel_and_trails(self) -> None:
        climbs = [
            hill("road", 3000, 0),
            hill("gravel", 0, 3000, surface="g", unpaved=True),
            hill("path", -3000, 0, surface="p"),
        ]
        assert set(self.near(climbs)) == {"road", "gravel", "path"}
        assert set(self.near(climbs, paved=True)) == {"road", "path"}
        assert set(self.near(climbs, roads_only=True)) == {"road", "gravel"}

    def test_one_hill_is_ridden_once_and_a_far_one_not_at_all(self) -> None:
        climbs = [hill("a", 3000, 0), hill("b", 3010, 20), hill("far", 30_000, 0)]
        assert len(self.near(climbs)) == 1


@pytest.mark.django_db
class TestEndpoint:
    @pytest.fixture
    def ask(self, monkeypatch):
        ask = Plain()
        monkeypatch.setattr(bike_loop.stoporder, "_ask", lambda v, e, p, d: ask(p, 1.0))
        monkeypatch.setattr(bike_loop.stoporder, "ride_exclusions", lambda *a, **k: [])
        monkeypatch.setattr(routing, "trace_leg", lambda *a, **k: None)
        monkeypatch.setattr(hillseek, "load", lambda *a: HILLS)
        return ask

    def shapes(self, client, **more) -> list[dict]:
        body = {
            "start": list(START),
            "target_distance_m": 20 * MILE,
            "preset": "mountain-goat",
            **more,
        }
        answer = client.post(
            "/api/route/loop-shapes", data=json.dumps(body), content_type="application/json"
        )
        assert answer.status_code == 200, answer.content
        return answer.json()["shapes"]

    def test_mountain_goat_gets_hilly_loops_to_plan_through_their_climbs(self, client, ask) -> None:
        best = self.shapes(client)[0]
        assert best["near_target"] is True
        assert best["climb_m"] >= 6 * 55
        assert best["points"][0] == best["points"][-1] == [round(v, 6) for v in START]
        assert best["via_points"] == list(range(1, len(best["points"]) - 1))
        assert len(best["via_points"]) >= 6
        # The turns are charged for, so the router is asked to list them.
        assert {p["directions_type"] for p in ask.payloads} == {"maneuvers"}

    def test_other_rides_and_no_hills_asked_for_get_triangles(self, client, ask) -> None:
        for more in ({"preset": "default"}, {"hills": 0}):
            assert self.shapes(client, **more)[0]["via_points"] == [1, 2]

    def test_flat_ground_or_no_climbs_file_gets_triangles(self, client, ask, monkeypatch) -> None:
        for climbs in ([], None):
            monkeypatch.setattr(hillseek, "load", lambda *a, climbs=climbs: climbs)
            assert self.shapes(client)[0]["via_points"] == [1, 2]

    def test_a_hill_search_that_runs_out_leaves_time_for_triangles(
        self, client, ask, monkeypatch
    ) -> None:
        monkeypatch.setattr(bike_loop, "HILLS_BUDGET_S", 0.0)
        assert self.shapes(client)[0]["via_points"] == [1, 2]

    def test_a_router_down_is_503(self, client, ask, monkeypatch) -> None:
        def down(*a):
            raise routing.RouterUnavailable("down")

        monkeypatch.setattr(bike_loop.stoporder, "_ask", down)
        body = {"start": list(START), "target_distance_m": 32_000, "preset": "mountain-goat"}
        answer = client.post(
            "/api/route/loop-shapes", data=json.dumps(body), content_type="application/json"
        )
        assert answer.status_code == 503
