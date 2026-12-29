"""The way round a red (very high stress) crossing on a plan the crossing search did not
cover (`core.red_crossings`), with the router and the route's reading replaced.

The owner, 2026-11-08, of a long Mount Vernon ride that crossed the GW Parkway at grade at
Tulane Dr with no signal, drawn red and not avoided: "It's taking people onto dangerous
intersections."

The routes here are real lines (encoded as the router encodes them) running east along
`BASE`'s latitude, so the pass can cut a stretch out of them and splice a way round in. A
red crossing is at the point `event(m)` gives, which is on the line.
"""

from __future__ import annotations

import dataclasses

import pytest
from test_refine import BASE, analysis, context, event

from core import dedodge, red_crossings, refine, routing
from routemaker import intersections as model

# A red crossing 20 km into a 40 km route, clear of both ends.
RED = event(20_000.0, cost_ft=3300.0)
# One step of the line, in `event`'s units (1e-5 degree of longitude a metre).
STEP = 500.0


def east(start: float, end: float, lat: float = BASE[1]) -> list[tuple[float, float]]:
    """A line east along `lat` from `start` to `end` (event metres), a vertex a STEP."""
    n = int(round((end - start) / STEP))
    return [(BASE[0] + (start + k * STEP) * 1e-5, lat) for k in range(n + 1)]


THROUGH = east(0.0, 40_000.0)


def trip_of_line(points, km: float, cost: float = 0.0, legs: int = 1) -> dict:
    """A trip along `points`, cut into `legs` equal legs."""
    if legs == 1:
        cuts = [points]
    else:
        size = (len(points) - 1) // legs
        cuts = [points[k * size : (k + 1) * size + 1] for k in range(legs - 1)]
        cuts.append(points[(legs - 1) * size :])
    return {
        "legs": [
            {
                "shape": dedodge.encode_polyline6(cut),
                "summary": {"length": km / legs, "time": 100.0 * km / legs, "cost": cost / legs},
            }
            for cut in cuts
        ],
        "summary": {"length": km, "time": 100.0 * km, "cost": cost},
    }


def round_leg(a, b, km: float, lat_off: float = 0.002) -> dict:
    """The router's leg from `a` to `b`, a little north of the line between them."""
    points = [a, (a[0], a[1] + lat_off), (b[0], b[1] + lat_off), b]
    leg = {"shape": dedodge.encode_polyline6(points), "summary": {"length": km}}
    return {"legs": [leg], "summary": {"length": km}}


def detoured(trip: dict) -> bool:
    return any(
        lat > BASE[1] + 1e-4
        for leg in trip["legs"]
        for _lon, lat in routing.decode_polyline6(leg["shape"])
    )


@pytest.fixture(autouse=True)
def asks_in_turn(settings):
    """The router's calls one after another, so a test can count them; the asks made ahead
    on the pool have a test of their own."""
    settings.ROUTER_PARALLEL_CALLS = 1


class Router:
    """The router (`answers`: called with each request, returns a trip or raises) and the
    reading of each route (`read`: called with the trip)."""

    def __init__(self, monkeypatch, read, answers) -> None:
        self.read = read
        self.answers = answers
        self.asked: list[dict] = []
        monkeypatch.setattr(refine, "analyse", lambda trip, ctx, deadline: self.read(trip))
        monkeypatch.setattr(routing, "_call", self.call)

    def call(self, variant, endpoint, payload, deadline):
        assert endpoint == "route"
        self.asked.append(payload)
        answer = self.answers(payload)
        if isinstance(answer, Exception):
            raise answer
        return {"trip": answer}


def window_answer(km: float = 4.4):
    """The router's way round for a window ask: from its first location to its last."""

    def answer(payload):
        if len(payload["locations"]) != 2 or payload["locations"][0].get("type") != "break":
            raise routing.RouterRefused(400, 442, "no path")
        a, b = payload["locations"]
        return round_leg((a["lon"], a["lat"]), (b["lon"], b["lat"]), km)

    return answer


def plain_through():
    return trip_of_line(THROUGH, 40.0)


ROUND_READ = analysis("round", tiers="1" * 401, cost_s=4100.0)
THROUGH_READ = analysis("through", tiers="1" * 400, events=[RED])


def readings(round_read=ROUND_READ, through_read=THROUGH_READ):
    return lambda trip: round_read if detoured(trip) else through_read


# --- What the pass asks for and takes -------------------------------------------------


def test_a_long_plans_red_crossing_is_ridden_round(monkeypatch):
    # Before #1054: a plan the crossing search skipped (past its span) kept the red crossing.
    # A plain plan is first asked whole, every red excluded, as #1054 did.
    ctx = context()
    ctx.request["exclude_locations"] = [{"lon": 1.0, "lat": 2.0}]
    whole_round = round_leg(THROUGH[0], THROUGH[-1], 43.0)
    router = Router(monkeypatch, readings(), lambda payload: whole_round)
    trip, info = red_crossings.settle(plain_through(), ctx, searched=False)
    assert detoured(trip)
    assert info["decision"] == "avoided" and info["avoided"] == 1
    assert info["reds"] == 1 and info["reds_after"] == 0
    (asked,) = router.asked
    # The request's own exclusions are kept (P1b), and the red's node is excluded with a
    # 3 m radius, not the 15 m that took out the sidepath beside it (J6).
    assert asked["exclude_locations"] == [
        {"lon": 1.0, "lat": 2.0},
        {"lon": RED.lon, "lat": RED.lat, "radius": refine.CROSSING_EXCLUDE_RADIUS_M},
    ]
    assert refine.CROSSING_EXCLUDE_RADIUS_M == 3
    assert "alternates" not in asked
    assert ctx.red_excludes == [
        {"lon": RED.lon, "lat": RED.lat, "radius": refine.CROSSING_EXCLUDE_RADIUS_M}
    ]


def test_a_red_with_no_way_round_no_longer_keeps_the_others(monkeypatch):
    # Before (S1): one ask with both reds excluded; the router found no route past the one
    # with no way round, and both reds stayed. After: that ask, then each red alone by its
    # own stretch, the worst first: the avoidable one is ridden round, the other kept.
    stuck = event(30_000.0, cost_ft=3200.0)
    worst = event(12_000.0, cost_ft=4000.0)
    both = analysis("through", tiers="1" * 400, events=[worst, stuck])
    one = analysis("round", tiers="1" * 401, cost_s=4100.0, events=[stuck])

    def answers(payload):
        excluded = {(e["lon"], e["lat"]) for e in payload["exclude_locations"]}
        if (stuck.lon, stuck.lat) in excluded:
            raise routing.RouterRefused(400, 442, "no path")
        return window_answer()(payload)

    router = Router(monkeypatch, lambda trip: one if detoured(trip) else both, answers)
    trip, info = red_crossings.settle(plain_through(), context(), searched=False)
    assert detoured(trip)
    assert info["decision"] == "avoided"
    assert info["avoided"] == 1 and info["no_way_round"] == 1 and info["reds_after"] == 1
    # The whole-plan ask first, then the worst red's own window (it is ridden round at once),
    # before any stretch ask.
    whole, first_window = router.asked[0], router.asked[1]
    assert len(whole["exclude_locations"]) == 2
    assert info["asked"] == 2 and info["unasked"] == 0
    assert {(e["lon"], e["lat"]) for e in first_window["exclude_locations"]} == {
        (worst.lon, worst.lat)
    }
    # The way round's ends are on the route, either side of the red, facing along it.
    a, b = first_window["locations"]
    assert a["lon"] < worst.lon < b["lon"] and a["type"] == b["type"] == "break"
    assert a["heading"] == b["heading"] == 90


def test_the_widest_window_is_tried_where_the_narrow_finds_no_way_round(monkeypatch):
    def answers(payload):
        a, b = payload["locations"]
        if b["lon"] - a["lon"] < 2 * red_crossings.WINDOWS_M[1] * 1e-5 * 0.9:
            raise routing.RouterRefused(400, 442, "no path")
        return window_answer()(payload)

    ctx = context()
    ctx.seek_climb = True  # not a plain plan: windows only
    router = Router(monkeypatch, readings(), answers)
    trip, info = red_crossings.settle(plain_through(), ctx, searched=False)
    assert detoured(trip) and info["avoided"] == 1
    # The narrow window facing the route and without headings, then the wide one.
    assert len(router.asked) == 3


def test_a_loop_has_its_reds_ridden_round_and_keeps_its_way_back(monkeypatch):
    # Before (R1, H4): `if not loop` skipped the pass, and a loop past about 15 km out had
    # no crossing search either. After: each red by its own stretch of the loop; the rest of
    # the route, the way back `make_loop` made among it, is untouched.
    out_and_back = trip_of_line(THROUGH, 40.0, legs=2)
    ctx = context()
    ctx.loop_overlap = 0.1
    out_red = event(10_000.0)
    loop_read = dataclasses.replace(THROUGH_READ, events=[out_red], via_m=[20_000.0])
    router = Router(monkeypatch, readings(through_read=loop_read), window_answer())
    trip, info = red_crossings.settle(out_and_back, ctx, searched=False, loop=True)
    assert info["decision"] == "avoided" and len(router.asked) == 1
    # Never the plan's own request, which would ask the way back again (266).
    assert router.asked[0]["locations"] != ctx.request["locations"]
    # The leg without the red is the loop's own, unchanged.
    assert trip["legs"][1] == out_and_back["legs"][1]
    assert detoured({"legs": [trip["legs"][0]]})


def long_calm_cut_plan():
    """A 40 km plan with no stops as `refine_long` answers it: two cut legs joined, the cut
    at 20.5 km (the search's own break, on the calm trail), a red 300 m before it."""
    near_cut = event(20_200.0, cost_ft=3300.0)
    cut_read = dataclasses.replace(THROUGH_READ, events=[near_cut], via_m=[20_500.0])
    legs = [east(0.0, 20_500.0), east(20_500.0, 40_000.0)]
    trip = {
        "legs": [
            {
                "shape": dedodge.encode_polyline6(cut),
                "summary": {"length": 20.0, "time": 2000.0, "cost": 0.0},
            }
            for cut in legs
        ],
        "summary": {"length": 40.0, "time": 4000.0, "cost": 0.0},
    }
    return trip, cut_read


def test_a_red_near_a_long_plans_cut_is_asked_round(monkeypatch):
    """Hunt 2, P2-1: the red is within ENDPOINT_CLEARANCE_M of a cut, not of a stop the
    rider placed. The leg searches cannot exclude it (it is at a leg's end), and before,
    this pass dropped it too ("reds": 0, nothing asked); the plan answered it."""
    trip, cut_read = long_calm_cut_plan()
    router = Router(monkeypatch, readings(through_read=cut_read), window_answer())
    refined = {"long": {"legs": 2, "stops": [2]}}
    out, info = red_crossings.settle(trip, context(), searched=False, refined=refined)
    assert info["reds"] == 1 and len(router.asked) >= 1
    assert info["decision"] == "avoided" and detoured(out)


def test_a_red_near_a_stop_the_rider_placed_is_asked_round(monkeypatch):
    """Routing hunt 4, J4-1: the same boundary as a stop of the rider's own (two legs of one
    each). Before, a red within ENDPOINT_CLEARANCE_M of it was left ("reds": 0)."""
    trip, cut_read = long_calm_cut_plan()
    router = Router(monkeypatch, readings(through_read=cut_read), window_answer())
    refined = {"long": {"legs": 2, "stops": [1, 1]}}
    out, info = red_crossings.settle(trip, context(), searched=False, refined=refined)
    assert info["reds"] == 1 and len(router.asked) >= 1
    assert info["decision"] == "avoided" and detoured(out)


def test_a_loops_way_round_onto_its_way_out_is_refused(monkeypatch):
    out_and_back = trip_of_line(THROUGH, 40.0, legs=2)
    ctx = context()
    ctx.loop_overlap = 0.1
    loop_read = dataclasses.replace(THROUGH_READ, events=[event(10_000.0)], via_m=[20_000.0])
    Router(monkeypatch, readings(through_read=loop_read), window_answer())
    monkeypatch.setattr(refine, "loop_refused", lambda read, ctx: True)
    trip, info = red_crossings.settle(out_and_back, ctx, searched=False, loop=True)
    assert trip is out_and_back and info["decision"] == "kept"


def test_a_climb_seeks_route_is_not_asked_again_from_its_bare_points(monkeypatch):
    # Before (P1): the way round was the plan's request, start and end only, and a flat
    # way round replaced the climb the hill seek chose. After: only the red's own stretch is
    # asked again, and a way round that gives up the climb is refused.
    ctx = context()
    ctx.seek_climb = True
    climb = dataclasses.replace(THROUGH_READ, climb_m=300.0)
    flat = dataclasses.replace(ROUND_READ, climb_m=100.0)
    router = Router(monkeypatch, readings(flat, climb), window_answer())
    trip, info = red_crossings.settle(plain_through(), ctx, searched=False)
    assert not detoured(trip) and info["decision"] == "kept"
    assert all(len(asked["locations"]) == 2 for asked in router.asked)
    assert all(asked["locations"][0].get("type") == "break" for asked in router.asked)


def test_mountain_bikes_level_exclusions_go_with_every_ask(monkeypatch):
    # Before (P1b): the ask dropped every exclusion the request had and Mountain Bike's
    # rounds had made, so the way round could be a trail above the rider's level.
    ctx = context()
    level = {"lon": -77.1, "lat": 38.95}
    ctx.level_excludes = [level]
    router = Router(monkeypatch, readings(), window_answer())
    red_crossings.settle(plain_through(), ctx, searched=False)
    assert router.asked and all(level in asked["exclude_locations"] for asked in router.asked)


def test_a_capped_trail_crossing_that_costs_a_red_is_asked_round(monkeypatch):
    # Before (J1): an unsignalised trail crossing of a fast arterial is drawn orange (item
    # 185) and the pass read only the colour. After: its red-level cost counts.
    capped = dataclasses.replace(
        RED, cost_ft=5280.0, severity=model.ORANGE, max_severity=model.ORANGE
    )
    through = analysis("through", tiers="1" * 400, events=[capped])
    router = Router(monkeypatch, readings(through_read=through), window_answer())
    trip, info = red_crossings.settle(plain_through(), context(), searched=False)
    assert info["reds"] == 1 and detoured(trip) and router.asked
    # An orange crossing that costs an orange is still not a red.
    plain_orange = dataclasses.replace(RED, cost_ft=1500.0, severity=model.ORANGE)
    assert red_crossings.reds_of(analysis("o", events=[plain_orange])) == []


def test_the_splice_keeps_the_route_either_side_and_scales_the_summary():
    leg = trip_of_line(THROUGH, 40.0)["legs"][0]
    leg["elevation"] = [float(k) for k in range(1400)]
    shape = routing.decode_polyline6(leg["shape"])
    i, j = red_crossings.stretch(shape, RED, 2000.0)
    assert shape[i][0] < RED.lon < shape[j][0]
    sub = round_leg(shape[i], shape[j], 5.0)["legs"][0]
    new = red_crossings.splice_leg(leg, shape, i, j, sub, 30.0)
    points = routing.decode_polyline6(new["shape"])

    def rounded(line):
        return [(round(x, 6), round(y, 6)) for x, y in line]

    assert rounded(points[:i]) == rounded(shape[:i])
    assert rounded(points[-3:]) == rounded(shape[-3:])
    share = (j - i) / (len(shape) - 1)
    assert new["summary"]["length"] == pytest.approx(40.0 * (1 - share) + 5.0)
    # A way round whose ends are not the stretch's is no splice.
    off = round_leg((shape[i][0], shape[i][1] + 0.01), shape[j], 5.0)["legs"][0]
    assert red_crossings.splice_leg(leg, shape, i, j, off, 30.0) is None


# --- When it does nothing ---------------------------------------------------------------


def move(kind: int, begin: int, end: int, km: float, seconds: float) -> dict:
    return {
        "type": kind,
        "begin_shape_index": begin,
        "end_shape_index": end,
        "length": km,
        "time": seconds,
    }


def turning_leg(a, b, km: float) -> dict:
    """`round_leg`'s, with the router's directions: left, right, right, and off a last left."""
    leg = round_leg(a, b, km)["legs"][0]
    leg["summary"]["time"] = 100.0 * km
    leg["maneuvers"] = [
        move(1, 0, 1, 0.2, 20.0),
        move(10, 1, 2, km - 0.4, 100.0 * (km - 0.4)),
        move(10, 2, 3, 0.2, 20.0),
        move(4, 3, 3, 0.0, 0.0),
    ]
    return leg


def straight_leg() -> dict:
    """40 km straight on, with a turn half way along the line: at the red crossing."""
    leg = trip_of_line(THROUGH, 40.0)["legs"][0]
    leg["maneuvers"] = [
        move(1, 0, 10, 5.0, 500.0),
        move(10, 10, 80, 35.0, 3500.0),
        move(4, 80, 80, 0.0, 0.0),
    ]
    return leg


def check_moves(leg: dict) -> None:
    """The directions run along the whole of the leg's shape, and take its time."""
    moves, last = leg["maneuvers"], len(routing.decode_polyline6(leg["shape"])) - 1
    assert moves[0]["begin_shape_index"] == 0 and moves[-1]["end_shape_index"] == last
    for one, two in zip(moves, moves[1:], strict=False):
        assert one["end_shape_index"] == two["begin_shape_index"]
    assert sum(m["time"] for m in moves) == pytest.approx(leg["summary"]["time"], rel=1e-3)


def test_a_way_round_carries_its_own_directions():
    leg = straight_leg()
    shape = routing.decode_polyline6(leg["shape"])
    i, j = red_crossings.stretch(shape, RED, 2000.0)
    new = red_crossings.splice_leg(leg, shape, i, j, turning_leg(shape[i], shape[j], 5.0), 30.0)
    check_moves(new)
    # The turn at 5 km, left onto the way round, its two rights, and left again off it.
    assert [m["type"] for m in new["maneuvers"]] == [1, 10, 15, 10, 10, 15, 4]
    assert refine.turns_of({"legs": [new]}) == 5 and refine.turns_of({"legs": [leg]}) == 1


def test_a_cut_route_keeps_its_directions_and_joins_them_again():
    trip = {"legs": [straight_leg()], "summary": {"length": 40.0, "time": 4000.0}}
    leg = trip["legs"][0]
    shape = routing.decode_polyline6(leg["shape"])
    steps = [routing.haversine_lonlat(a, b) for a, b in zip(shape, shape[1:], strict=False)]
    along = [sum(steps[:k]) for k in range(len(shape))]
    pieces = [red_crossings._piece(leg, shape, along, a, b) for a, b in ((0, 40), (40, 80))]
    for piece in pieces:
        check_moves(piece)
    assert refine.turns_of({"legs": pieces}) == 1
    second = routing.decode_polyline6(pieces[1]["shape"])
    sub = turning_leg(second[10], second[20], 5.0)
    changed = [pieces[0], red_crossings.splice_leg(pieces[1], second, 10, 20, sub, 30.0)]
    check_moves(changed[1])
    (joined,) = red_crossings.join({"legs": changed}, [0, 0], trip, pieces)["legs"]
    check_moves(joined)
    assert [m["type"] for m in joined["maneuvers"]] == [1, 10, 15, 10, 10, 15, 4]


def test_a_plan_the_search_covered_is_left_alone(monkeypatch):
    router = Router(monkeypatch, readings(), window_answer())
    trip = plain_through()
    assert red_crossings.settle(trip, context(), searched=True) == (trip, None)
    assert router.asked == []


def test_a_mass_ride_keeps_its_crossings(monkeypatch):
    router = Router(monkeypatch, readings(), window_answer())
    trip = plain_through()
    assert red_crossings.settle(trip, context(group=True), searched=False) == (trip, None)
    assert router.asked == []


def test_no_red_crossing_asks_nothing(monkeypatch):
    router = Router(monkeypatch, lambda trip: analysis("through"), window_answer())
    trip = plain_through()
    out, info = red_crossings.settle(trip, context(), searched=False)
    assert out is trip and info["reds"] == 0 and router.asked == []


@pytest.mark.parametrize("at_m", [300.0, 39_700.0])
def test_a_red_crossing_near_the_start_or_the_end_is_asked_round(monkeypatch, at_m):
    """Routing hunt 4, J4-1: a red 300 m from the start (or the end), the arterial crossing
    nearest the rider's home, was never asked round, even where the way round cost nothing.
    Now it is, by a stretch clipped at the leg's end."""
    near = dataclasses.replace(THROUGH_READ, events=[event(at_m)])
    router = Router(monkeypatch, readings(through_read=near), window_answer())
    trip = plain_through()
    out, info = red_crossings.settle(trip, context(), searched=False)
    assert info["reds"] == 1 and info["decision"] == "avoided" and detoured(out)
    window = router.asked[-1]["locations"]
    ends = THROUGH[0] if at_m < 20_000.0 else THROUGH[-1]
    assert any((p["lon"], p["lat"]) == pytest.approx(ends) for p in window)


def test_a_red_at_a_cul_de_sacs_only_exit_is_dropped_and_the_next_tried(monkeypatch):
    """J4-1: a red near the start with no way round (the router finds no route without it)
    is left, and the next red is still ridden round."""
    near = event(300.0, cost_ft=4000.0)
    through = dataclasses.replace(THROUGH_READ, events=[near, RED])
    round_read = analysis("round", tiers="1" * 401, cost_s=4100.0, events=[near])
    window = window_answer()

    def answer(payload):
        if any(p["lon"] == near.lon for p in payload["exclude_locations"]):
            raise routing.RouterRefused(400, 442, "no path")
        return window(payload)

    Router(monkeypatch, readings(round_read, through), answer)
    out, info = red_crossings.settle(plain_through(), context(), searched=False)
    assert info["reds"] == 2 and info["no_way_round"] == 1
    assert info["decision"] == "avoided" and info["reds_after"] == 1 and detoured(out)


def test_a_cul_de_sac_red_does_not_spend_the_asks_the_mid_route_reds_need(monkeypatch):
    """J4-1 review: an unavoidable red 300 m from the start, the worst on the route, and five
    mid-route reds. The whole-plan ask leaves the red near the start out, so it still clears
    the five together, and the red near the start is asked after them by the narrow window
    only. Before, the whole-plan ask excluded it too and found no route, and four of the six
    asks went on it: every red was kept and the plan said cut short ("asks")."""
    near = event(300.0, cost_ft=4500.0)
    mids = [event(m) for m in (8_000.0, 14_000.0, 20_000.0, 26_000.0, 32_000.0)]

    def read(trip):
        points = [p for leg in trip["legs"] for p in routing.decode_polyline6(leg["shape"])]
        north = [
            (a[0], b[0])
            for a, b in zip(points, points[1:], strict=False)
            if min(a[1], b[1]) > BASE[1] + 1e-4
        ]
        left = [e for e in mids if not any(lo <= e.lon <= hi for lo, hi in north)]
        tiers = "1" * (401 if north else 400)
        return analysis("x", tiers=tiers, cost_s=4100.0 if north else 4000.0, events=[near, *left])

    window = window_answer()

    def answer(payload):
        if any(p["lon"] == near.lon for p in payload["exclude_locations"]):
            raise routing.RouterRefused(400, 442, "no path")
        if payload["locations"][0].get("type") != "break":
            # The whole plan: along the line past `near`, then round every mid-route red.
            way = round_leg(THROUGH[2], THROUGH[-1], 40.1)["legs"][0]
            points = [*THROUGH[:2], *routing.decode_polyline6(way["shape"])]
            leg = {"shape": dedodge.encode_polyline6(points), "summary": {"length": 40.1}}
            return {"legs": [leg], "summary": {"length": 40.1}}
        return window(payload)

    router = Router(monkeypatch, read, answer)
    out, info = red_crossings.settle(plain_through(), context(), searched=False)
    assert info["reds"] == 6 and info["decision"] == "avoided" and info["avoided"] == 5
    assert info["reds_after"] == 1 and info["no_way_round"] == 1
    assert info["limited"] is None and info["asks"] == 3 <= red_crossings.MAX_ASKS
    whole = router.asked[0]["exclude_locations"]
    assert len(whole) == 5 and all(p["lon"] != near.lon for p in whole)
    assert detoured(out)


def test_a_way_round_onto_a_busy_road_is_refused(monkeypatch):
    # The way round trades the crossing for 2 km of LTS 4: the Traffic-wins guard keeps it.
    busy = analysis("round", tiers="1" * 200 + "4" * 200, cost_s=4000.0)
    Router(monkeypatch, readings(busy), window_answer())
    trip, info = red_crossings.settle(plain_through(), context(), searched=False)
    assert not detoured(trip)
    assert info["decision"] == "kept" and info["reds_after"] == 1


def test_a_way_round_with_as_many_reds_is_refused(monkeypatch):
    other = analysis("round", tiers="1" * 401, events=[event(25_000.0)])
    Router(monkeypatch, readings(other), window_answer())
    trip, info = red_crossings.settle(plain_through(), context(), searched=False)
    assert not detoured(trip) and info["decision"] == "kept"


@pytest.mark.parametrize(
    "failure, limited",
    [
        (routing.RouterRefused(400, 442, "no path"), "no_route"),
        (routing.DeadlineExceeded(), "time"),
        (routing.RouterUnavailable("down"), "time"),
    ],
)
def test_the_router_failing_keeps_the_route(monkeypatch, failure, limited):
    Router(monkeypatch, readings(), lambda payload: failure)
    trip = plain_through()
    out, info = red_crossings.settle(trip, context(), searched=False)
    assert out is trip and info["limited"] == limited


def test_no_time_left_asks_nothing(monkeypatch):
    router = Router(monkeypatch, readings(), window_answer())
    ctx = context()
    ctx.deadline = routing.Deadline(routing.clock() + refine.REFINE_TRACE_RESERVE_S + 1, 30)
    trip, info = red_crossings.settle(plain_through(), ctx, searched=False)
    assert info["limited"] == "time" and router.asked == []


def test_after_a_search_on_ice_a_pass_out_of_time_leaves_the_answer_as_before(monkeypatch):
    """The pass runs after a search on a plan for ice (`held_steep`), where the search has
    often spent the clock. Out of time there, before it starts or with nothing changed, it
    answers as it did before it ran after a search (None), not `limited: "time"`, which
    would stop the answer being kept (`route_cache.RED_CUT_SHORT`)."""
    router = Router(monkeypatch, readings(), window_answer())
    ctx = context()
    ctx.ice, ctx.ice_hold_steep = 1.0, True
    ctx.deadline = routing.Deadline(routing.clock() + refine.REFINE_TRACE_RESERVE_S + 1, 30)
    trip = plain_through()
    assert red_crossings.settle(trip, ctx, searched=True) == (trip, None)
    assert router.asked == []
    Router(monkeypatch, readings(), lambda payload: routing.DeadlineExceeded())
    ctx = context()
    ctx.ice, ctx.ice_hold_steep = 1.0, True
    assert red_crossings.settle(trip, ctx, searched=True) == (trip, None)
    # Unsearched, the pass says it was cut short, as ever.
    assert red_crossings.settle(trip, ctx, searched=False)[1]["limited"] == "time"


def test_the_asks_are_bounded(monkeypatch):
    many = [event(4_000.0 + 3_000.0 * k, cost_ft=3300.0 + k) for k in range(10)]
    router = Router(
        monkeypatch,
        lambda trip: analysis("through", tiers="1" * 400, events=many),
        lambda payload: routing.RouterRefused(400, 442, "no path"),
    )
    trip, info = red_crossings.settle(plain_through(), context(), searched=False)
    assert len(router.asked) == red_crossings.MAX_ASKS and info["limited"] == "asks"


def test_a_way_round_past_the_ceiling_is_refused_below_the_top(monkeypatch):
    # The search's own rounds refuse a route past the ceiling at every rate: so does this.
    ctx = context(ceiling_m=40_050.0)
    Router(monkeypatch, readings(), window_answer())
    trip, info = red_crossings.settle(plain_through(), ctx, searched=False)
    assert not detoured(trip) and info["decision"] == "kept"


def test_a_swap_restates_the_searchs_figures(monkeypatch):
    Router(monkeypatch, readings(), window_answer())
    refined = {"extra_distance_m": 100.0, "exposure_after_m": 999.0, "lts4_m_after": 50.0}
    red_crossings.settle(plain_through(), context(), searched=False, refined=refined)
    assert refined == {"extra_distance_m": 200.0, "exposure_after_m": 0.0, "lts4_m_after": 0.0}


def test_a_route_mountain_bikes_choice_swapped_in_is_not_counted_as_searched():
    # Before (S4): the flag read the search's figures alone, so a router alternative
    # `mtb.settle` answered in place of the searched route was never asked round its reds.
    searched = {"rounds": 2, "limited": None}
    assert routing.searched_route(searched)
    assert not routing.searched_route(searched, replaced=True)
    assert not routing.searched_route({"rounds": 0, "limited": None})
    assert not routing.searched_route({"rounds": 3, "limited": "time"})
    assert not routing.searched_route(None)


def test_on_ice_a_way_round_held_for_its_steep_descent_is_asked_again_without_it(monkeypatch):
    """The residual panel of 2026-12-11 (r5, Cargo 2): Wheaton to Rockville with passengers
    and ice "likely" kept an unsignalled crossing of 35 mph Randolph Road. The only way round
    it the search had rode an 11% descent, so the 8% hold refused it, and the red pass did
    not run after a search. On a plan for ice it now runs, and a way round held only for its
    very steep descent is asked once more with that descent left out too (`held_steep`)."""
    from routemaker import ice_spots

    # Priced, since round 8, not refused outright: its 240 m at 11% cost it the swap.
    steep = dataclasses.replace(
        ROUND_READ,
        very_steep_m=240.0,
        ice_m=60_000.0,
        ice_found=[ice_spots.Spot(ice_spots.DESCENT, 10_000.0, 10_240.0, 0.11, True)],
    )
    gentle = ROUND_READ

    def read(trip):
        lats = [lat for leg in trip["legs"] for _lon, lat in routing.decode_polyline6(leg["shape"])]
        if max(lats) > BASE[1] + 0.003:
            return gentle
        return steep if max(lats) > BASE[1] + 1e-4 else THROUGH_READ

    def answer(payload):
        a, b = payload["locations"][0], payload["locations"][-1]
        steeps = [p for p in payload["exclude_locations"] if "radius" not in p]
        return round_leg(
            (a["lon"], a["lat"]), (b["lon"], b["lat"]), 40.1, 0.004 if steeps else 0.002
        )

    ctx = context()
    ctx.ice, ctx.ice_hold_steep = 1.0, True
    router = Router(monkeypatch, read, answer)
    trip, info = red_crossings.settle(plain_through(), ctx, searched=True)
    assert info["decision"] == "avoided" and info["reds_after"] == 0
    assert info["ice_steep_round"] == "taken"
    first, second = router.asked
    assert [p for p in second["exclude_locations"] if p not in first["exclude_locations"]] == [
        {"lon": pytest.approx(BASE[0] + 10_150.0 * 1e-5, abs=1e-3), "lat": BASE[1]}
    ]
    # Not on a dry plan the search covered, as before; and on Mountain Bike (no hold) the
    # price alone decides: nothing is asked again without the descent.
    assert red_crossings.settle(plain_through(), context(), searched=True)[1] is None
    ctx = context()
    ctx.ice = 1.0
    router = Router(monkeypatch, read, answer)
    _trip, info = red_crossings.settle(plain_through(), ctx, searched=False)
    assert info["avoided"] == 0 and "ice_steep_round" not in info
    assert not any("radius" not in p for ask in router.asked for p in ask["exclude_locations"])


# --- Orange crossings, and a long route's budget (the owner, 2026-12-16) ----------------
#
# DC to Richmond on Default, 195 mi: "The line is very calm, but there's a lot of high stress
# intersections. Make sure it's also considering that." Past the search's span only the reds
# were asked round, six asks at most; the oranges (LTS 3 crossings) never.

# An orange crossing (from `intersections.ORANGE_MIN_FT`, under `RED_MIN_FT`).
ORANGE = event(24_000.0, cost_ft=2500.0)
# A route about as long as DC to Richmond, in a reading's 100 m pieces.
LONG_PIECES = 3140


def test_an_orange_crossing_is_ridden_round_where_no_search_ran(monkeypatch):
    # Before: `reds_of` alone, so the orange was never asked round.
    assert refine.avoidance_severity(ORANGE) == model.ORANGE
    through = analysis("through", tiers="1" * 400, events=[ORANGE])
    router = Router(monkeypatch, readings(ROUND_READ, through), window_answer())
    trip, info = red_crossings.settle(plain_through(), context(), searched=False)
    assert detoured(trip)
    assert info["decision"] == "avoided" and info["avoided"] == 1
    assert info["reds"] == 0 and info["busy"] == 1 and info["asked"] == 1
    assert info["unasked"] == 0 and info["limited"] is None
    # By its own window, with it excluded; not added to the reds ridden round.
    (asked,) = router.asked
    assert asked["locations"][0]["type"] == "break"
    assert {(e["lon"], e["lat"]) for e in asked["exclude_locations"]} == {(ORANGE.lon, ORANGE.lat)}


def test_an_orange_way_round_is_held_to_the_same_rules(monkeypatch):
    # It brings a red: refused. Busier by the Traffic-wins guard: refused.
    through = analysis("through", tiers="1" * 400, events=[ORANGE])
    for worse in (
        analysis("round", tiers="1" * 401, events=[event(25_000.0)]),
        analysis("round", tiers="1" * 200 + "4" * 200, cost_s=4000.0),
    ):
        Router(monkeypatch, readings(worse, through), window_answer())
        trip, info = red_crossings.settle(plain_through(), context(), searched=False)
        assert not detoured(trip) and info["decision"] == "kept"


def test_the_reds_are_asked_before_the_oranges(monkeypatch):
    # The orange costs more than nothing but less than either red; the reds go first, the worst
    # first, then the orange.
    reds = [event(10_000.0, cost_ft=3300.0), event(30_000.0, cost_ft=4000.0)]
    # Read as 100 km, for asks enough (`asks_for`) to try each.
    through = analysis("through", tiers="1" * 1000, events=[ORANGE, *reds])
    # Each way round reads as the route (not taken): two asks a crossing, the two windows, each
    # red alone before any stretch ask (none is left: one orange alone).
    router = Router(monkeypatch, lambda trip: through, window_answer())
    ctx = context()
    ctx.seek_climb = True  # no whole-plan ask
    _trip, info = red_crossings.settle(plain_through(), ctx, searched=False)
    order = []
    for ask in router.asked:
        (point,) = ask["exclude_locations"]
        if point["lon"] not in order:
            order.append(point["lon"])
    assert order == [reds[1].lon, reds[0].lon, ORANGE.lon]
    assert info["busy"] == 3 and info["no_way_round"] == 3 and info["unasked"] == 0


def test_a_long_route_has_asks_and_time_for_its_length():
    # Up to 60 km of route the pass has MAX_ASKS, as before; DC to Richmond (314 km) 32.
    assert red_crossings.asks_for(40_000.0) == red_crossings.MAX_ASKS == 6
    assert red_crossings.asks_for(60_000.0) == red_crossings.MAX_ASKS
    assert red_crossings.asks_for(314_000.0) == 32
    assert red_crossings.asks_for(2_000_000.0) == red_crossings.MAX_ASKS_LONG == 40
    assert refine.red_reserve_s(40_000.0) == refine.LONG_RED_RESERVE_S == 8.0
    assert refine.red_reserve_s(314_000.0) == pytest.approx(25.12)
    assert refine.red_reserve_s(2_000_000.0) == refine.RED_PASS_MAX_S == 30.0
    # Its most time, with the answer's reserves, is well inside the shortest long budget, and
    # the server's timeout is unchanged.
    assert (
        refine.RED_PASS_MAX_S + refine.REFINE_TRACE_RESERVE_S + routing.ANSWER_RESERVE_S
        < routing.LONG_PLAN_BUDGET_S
    )
    assert routing.LONGEST_PLAN_BUDGET_S == 90


def test_a_long_route_asks_past_six_and_says_what_it_left(monkeypatch):
    oranges = [event(2_000.0 + 1_000.0 * k, cost_ft=2000.0 + k) for k in range(30)]
    long_read = analysis("through", tiers="1" * LONG_PIECES, events=oranges)
    router = Router(
        monkeypatch, lambda trip: long_read, lambda payload: routing.RouterRefused(400, 442, "x")
    )
    ctx = context()
    ctx.seek_climb = True
    _trip, info = red_crossings.settle(plain_through(), ctx, searched=False)
    # The stretch's two asks, then four a crossing (facing the route, then without headings,
    # on the narrow window and the wide one): 32 in all, not 6.
    assert len(router.asked) == red_crossings.asks_for(314_000.0) == 32
    assert info["limited"] == "asks" and info["busy"] == 30
    # Every one was asked round, together on its stretch, though most not alone after it.
    assert info["asked"] == 30 and info["unasked"] == 0


def test_the_passs_own_time_spent_is_said_as_its_asks_and_the_first_six_are_not_held(
    monkeypatch,
):
    # The pass's own time (`refine.red_reserve_s`) is over at once: the first MAX_ASKS asks are
    # made all the same, and then it stops. Before (the PR #1739 review), said `time`, which
    # `route_cache.RED_CUT_SHORT` never keeps: a long plan planned again up to 90 s each time.
    from core import route_cache

    oranges = [event(2_000.0 + 1_000.0 * k, cost_ft=2000.0) for k in range(10)]
    red = event(20_500.0, cost_ft=3300.0)
    for crossings in ([red, *oranges], [event(2_000.0 + 1_000.0 * k) for k in range(10)]):
        long_read = analysis("through", tiers="1" * LONG_PIECES, events=crossings)
        monkeypatch.setattr(refine, "red_reserve_s", lambda length_m: 0.0)
        refused = routing.RouterRefused(400, 442, "x")
        router = Router(monkeypatch, lambda trip, r=long_read: r, lambda payload, e=refused: e)
        ctx = context()
        ctx.seek_climb = True
        _trip, info = red_crossings.settle(plain_through(), ctx, searched=False)
        assert len(router.asked) == red_crossings.MAX_ASKS
        assert info["limited"] == "asks" not in route_cache.RED_CUT_SHORT
        assert info["busy"] == len(crossings) and info["unasked"] == len(crossings) - info["asked"]
        assert "until" not in info and "max_asks" not in info and "asked_keys" not in info


@pytest.mark.parametrize(
    "failure, limited",
    [
        (routing.DeadlineExceeded(), "time_orange"),
        (routing.RouterUnavailable("down"), "time"),
    ],
)
def test_out_of_the_plans_time_with_only_oranges_left_the_answer_may_still_be_kept(
    monkeypatch, failure, limited
):
    # The plan's clock runs out on the first orange's own ask, every red asked round before
    # it: kept (`route_cache.RED_CUT_SHORT`), as an answer that never asked an orange was.
    # Not where the router was down.
    from core import route_cache

    oranges = [event(2_000.0 + 1_000.0 * k, cost_ft=2000.0) for k in range(10)]
    red = event(20_500.0, cost_ft=3300.0)
    long_read = analysis("through", tiers="1" * LONG_PIECES, events=[red, *oranges])

    def answers(payload):
        points = payload["exclude_locations"]
        if len(points) == 1 and points[0]["lon"] != red.lon:
            return failure
        return routing.RouterRefused(400, 442, "x")

    Router(monkeypatch, lambda trip: long_read, answers)
    ctx = context()
    ctx.seek_climb = True
    _trip, info = red_crossings.settle(plain_through(), ctx, searched=False)
    assert info["limited"] == limited
    assert ("time_orange" in route_cache.RED_CUT_SHORT) is False
    assert info["busy"] == 11 and info["asked"] == 11 and info["unasked"] == 0
    # A red left untried when the clock ran out: cut short, as ever.
    Router(monkeypatch, lambda trip: long_read, lambda payload: routing.DeadlineExceeded())
    _trip, info = red_crossings.settle(plain_through(), ctx, searched=False)
    assert info["limited"] == "time" and info["asked"] == 0 and info["unasked"] == 11


def test_a_searched_plan_is_untouched_by_the_oranges(monkeypatch):
    # The whole search ran: nothing asked, as before. On ice after a search, the reds alone.
    through = analysis("through", tiers="1" * 400, events=[ORANGE])
    router = Router(monkeypatch, readings(ROUND_READ, through), window_answer())
    trip = plain_through()
    assert red_crossings.settle(trip, context(), searched=True) == (trip, None)
    ctx = context()
    ctx.ice, ctx.ice_hold_steep = 1.0, True
    out, info = red_crossings.settle(trip, ctx, searched=True)
    assert out is trip and info["busy"] == 0 and router.asked == []


# --- Every busy crossing weighed on a long route: stretch by stretch (the owner, 2026-12-16) --
#
# "People don't want to have horrible crossings just because they are riding far." DC to
# Richmond, 314 km and 57 crossings at stress 3 or more: asked one by one, two to four asks a
# crossing, the pass reached about 5 of them. Now each stretch of about STRETCH_M is asked
# again once with every busy crossing on it left out.


def test_one_stretch_ask_rides_round_several_busy_crossings_at_once(monkeypatch):
    crossings = [
        event(12_000.0, cost_ft=2500.0),
        event(20_000.0, cost_ft=2600.0),
        event(28_000.0, cost_ft=2700.0),
    ]
    through = analysis("through", tiers="1" * 400, events=crossings)
    router = Router(monkeypatch, readings(ROUND_READ, through), window_answer())
    ctx = context()
    ctx.seek_climb = True  # no whole-plan ask
    trip, info = red_crossings.settle(plain_through(), ctx, searched=False)
    (asked,) = router.asked
    assert {(e["lon"], e["lat"]) for e in asked["exclude_locations"]} == {
        (e.lon, e.lat) for e in crossings
    }
    assert asked["locations"][0]["type"] == "break"
    assert detoured(trip) and info["decision"] == "avoided" and info["avoided"] == 3
    assert info["busy"] == info["asked"] == 3 and info["unasked"] == 0
    # Kept out of the passes after it.
    assert ctx.red_excludes == []
    assert ctx.busy_excludes == [red_crossings.exclusion(e) for e in reversed(crossings)]


@pytest.mark.parametrize("why", ["no_route", "busier"])
def test_a_stretch_not_ridden_round_falls_back_to_each_crossings_own_window(monkeypatch, why):
    crossings = [event(12_000.0, cost_ft=2500.0), event(28_000.0, cost_ft=2600.0)]
    through = analysis("through", tiers="1" * 400, events=crossings)
    one = analysis("round", tiers="1" * 401, cost_s=4100.0, events=[crossings[0]])
    busier = analysis("round", tiers="1" * 200 + "4" * 200, cost_s=4000.0)

    def whole_stretch(payload):
        a, b = payload["locations"]
        return (a["lon"], b["lon"]) == pytest.approx((THROUGH[0][0], THROUGH[-1][0]))

    def answers(payload):
        if whole_stretch(payload):
            if why == "no_route":
                raise routing.RouterRefused(400, 442, "no path")
            a, b = payload["locations"]
            return round_leg((a["lon"], a["lat"]), (b["lon"], b["lat"]), 41.0, lat_off=0.004)
        return window_answer()(payload)

    def read(trip):
        lats = [lat for leg in trip["legs"] for _lon, lat in routing.decode_polyline6(leg["shape"])]
        if max(lats) > BASE[1] + 0.003:
            return busier
        return one if max(lats) > BASE[1] + 1e-4 else through

    router = Router(monkeypatch, read, answers)
    ctx = context()
    ctx.seek_climb = True
    trip, info = red_crossings.settle(plain_through(), ctx, searched=False)
    stretch_asks = 2 if why == "no_route" else 1
    assert all(whole_stretch(a) for a in router.asked[:stretch_asks])
    assert all(len(a["exclude_locations"]) == 2 for a in router.asked[:stretch_asks])
    # Then the worst crossing by its own window, ridden round; the other has none.
    (point,) = router.asked[stretch_asks]["exclude_locations"]
    assert point["lon"] == crossings[1].lon
    assert detoured(trip) and info["avoided"] == 1 and info["no_way_round"] == 1
    assert len(router.asked) <= red_crossings.MAX_ASKS


def long_reader(crossings, km: float):
    """The reading of a route along the line, cut or not: its stops where its legs end."""

    def read(trip):
        ends = [routing.decode_polyline6(leg["shape"])[-1][0] for leg in trip["legs"][:-1]]
        made = analysis("through", tiers="1" * int(km * 10), events=crossings)
        return dataclasses.replace(made, via_m=[(lon - BASE[0]) / 1e-5 for lon in ends])

    return read


def test_the_stretches_are_asked_the_costliest_first(monkeypatch):
    trip = trip_of_line(east(0.0, 130_000.0), 112.0)
    cut, _owners, _pieces = red_crossings.cut(trip, analysis("x", events=[]))
    ends = [(routing.decode_polyline6(leg["shape"])[-1][0] - BASE[0]) / 1e-5 for leg in cut["legs"]]
    assert len(ends) == red_crossings.stretch_count(112_000.0) == 4
    starts = [0.0, *ends[:-1]]
    costs = [2000.0, 2600.0, 3000.0, 2200.0]
    crossings = [
        event((a + b) / 2 + d, cost_ft=c)
        for a, b, c in zip(starts, ends, costs, strict=True)
        for d in (-3000.0, 3000.0)
    ]
    refused = routing.RouterRefused(400, 442, "no path")
    # Read in the line's own units (`event`'s), 130 km.
    router = Router(monkeypatch, long_reader(crossings, 130.0), lambda payload: refused)
    ctx = context()
    ctx.seek_climb = True
    out, info = red_crossings.settle(trip, ctx, searched=False)
    order = []
    for ask in router.asked:
        points = ask["exclude_locations"]
        if len(points) == 2:
            at = sum(1 for end in ends if (points[0]["lon"] - BASE[0]) / 1e-5 > end)
            if at not in order:
                order.append(at)
    assert order == [2, 1, 3, 0]
    # Each stretch was asked from its own ends; nothing taken, the trip answered as it was.
    assert out is trip and info["asked"] == info["busy"] == 8


def test_a_cut_route_is_joined_again_as_it_was_or_with_its_way_round():
    trip = trip_of_line(east(0.0, 130_000.0), 112.0)
    trip["legs"][0]["elevation"] = [float(k) for k in range(3800)]
    cut, owners, pieces = red_crossings.cut(trip, analysis("x", events=[]))
    assert owners == [0, 0, 0, 0] and cut["summary"] == trip["summary"]
    assert sum(p["summary"]["length"] for p in pieces) == pytest.approx(112.0)
    assert red_crossings.join(cut, owners, trip, pieces) is trip
    shape = routing.decode_polyline6(pieces[1]["shape"])
    sub = round_leg(shape[0], shape[-1], 30.0)["legs"][0]
    new = red_crossings.splice_leg(pieces[1], shape, 0, len(shape) - 1, sub, 30.0)
    changed = refine._splice(cut, 1, {"legs": [new], "summary": new["summary"]})
    joined = red_crossings.join(changed, owners, trip, pieces)
    (leg,) = joined["legs"]
    assert detoured(joined) and leg["summary"]["length"] == pytest.approx(
        112.0 - pieces[1]["summary"]["length"] + 30.0
    )
    points = routing.decode_polyline6(leg["shape"])
    assert points[0] == pytest.approx(trip_points(trip)[0])
    assert points[-1] == pytest.approx(trip_points(trip)[-1])


def trip_points(trip):
    return [p for leg in trip["legs"] for p in routing.decode_polyline6(leg["shape"])]


def test_a_314_km_routes_stretches_fit_its_asks_and_time():
    # DC to Richmond on Default: 12 stretches, each with its two asks (facing the route and
    # without), inside the 32 asks; its time, 25 s, about 2 s a stretch (a window route and a
    # reading with one stretch traced again), with the answer's reserves inside the long
    # plan's 50 s; the server's timeouts unchanged.
    stretches = red_crossings.stretch_count(314_000.0)
    assert stretches == 12
    assert 2 * stretches <= red_crossings.asks_for(314_000.0) == 32
    assert refine.red_reserve_s(314_000.0) / stretches >= 2.0
    assert (
        refine.red_reserve_s(314_000.0) + refine.REFINE_TRACE_RESERVE_S + routing.ANSWER_RESERVE_S
        < routing.LONG_PLAN_BUDGET_S
    )
    assert routing.LONG_PLAN_BUDGET_S == 50 and routing.LONGEST_PLAN_BUDGET_S == 90


def test_an_orange_ridden_round_is_kept_out_of_the_dodge_passs_main_road(monkeypatch):
    # Before (the PR #1739 review): only the reds went in `red_excludes`, so the dodge pass's
    # main-road stretch could put an orange ridden round back.
    from types import SimpleNamespace

    through = analysis("through", tiers="1" * 400, events=[ORANGE])
    Router(monkeypatch, readings(ROUND_READ, through), window_answer())
    ctx = context()
    trip, _info = red_crossings.settle(plain_through(), ctx, searched=False)
    assert detoured(trip)
    assert ctx.busy_excludes == [red_crossings.exclusion(ORANGE)] and ctx.red_excludes == []
    edge = SimpleNamespace(end=0, begin=2, heading_out=90.0, heading_in=90.0)
    dodge = SimpleNamespace(before=SimpleNamespace(last=edge), after=SimpleNamespace(first=edge))
    request = dedodge._request(ctx, dodge, THROUGH, [(1.0, 2.0)])
    assert red_crossings.exclusion(ORANGE) in request["exclude_locations"]


def test_what_it_asked_and_left_never_outnumber_the_busy_crossings_it_read(monkeypatch):
    # The whole-plan ask takes a way round the red that rides three oranges the route did not:
    # each is counted as read (`busy`), and asked once the stretch's ask came back.
    new = [event(m, cost_ft=2000.0 + m / 1000.0) for m in (10_000.0, 16_000.0, 30_000.0)]
    round_read = analysis("round", tiers="1" * 401, cost_s=4100.0, events=new)
    whole_round = round_leg(THROUGH[0], THROUGH[-1], 43.0)

    def answers(payload):
        if payload["locations"][0].get("type") != "break":
            return whole_round
        raise routing.RouterRefused(400, 442, "no path")

    Router(monkeypatch, readings(round_read), answers)
    trip, info = red_crossings.settle(plain_through(), context(), searched=False)
    assert detoured(trip) and info["decision"] == "avoided"
    assert info["busy"] == 4 and info["asked"] == 4 and info["unasked"] == 0
    assert info["asked"] + info["unasked"] <= info["busy"]


def test_a_short_loop_asks_its_oranges_round_within_six_asks(monkeypatch):
    out_and_back = trip_of_line(THROUGH, 40.0, legs=2)
    ctx = context()
    ctx.loop_overlap = 0.1
    busy = [event(m, cost_ft=2500.0 + m / 100.0) for m in (5_000.0, 10_000.0, 15_000.0)]
    loop_read = dataclasses.replace(THROUGH_READ, events=busy, via_m=[20_000.0])
    router = Router(monkeypatch, readings(through_read=loop_read), window_answer())
    trip, info = red_crossings.settle(out_and_back, ctx, searched=False, loop=True)
    assert len(router.asked) <= red_crossings.MAX_ASKS
    assert info["asked"] == 3 and info["avoided"] == 3 and info["unasked"] == 0
    # The way back, the loop's other leg, as `make_loop` made it.
    assert trip["legs"][1] == out_and_back["legs"][1]


@pytest.mark.parametrize("whole_busier", [False, True])
def test_a_cut_routes_way_round_is_kept_only_where_the_joined_route_takes_it(
    monkeypatch, whole_busier
):
    trip = trip_of_line(east(0.0, 130_000.0), 112.0)
    crossings = [event(m, cost_ft=2500.0) for m in (10_000.0, 20_000.0)]
    through = long_reader(crossings, 130.0)
    busier = analysis("round", tiers="1" * 650 + "4" * 650)

    def read(trip):
        if not detoured(trip):
            return through(trip)
        if len(trip["legs"]) == 1:
            # The joined route, read once.
            return busier if whole_busier else dataclasses.replace(through(trip), events=[])
        return dataclasses.replace(through(trip), events=[])

    Router(monkeypatch, read, window_answer())
    ctx = context()
    ctx.seek_climb = True
    out, info = red_crossings.settle(trip, ctx, searched=False)
    assert len(out["legs"]) == 1
    if whole_busier:
        assert out is trip and info["decision"] == "kept" and info["avoided"] == 0
        assert ctx.busy_excludes == []
    else:
        assert detoured(out) and info["decision"] == "avoided" and info["avoided"] == 2
        assert len(ctx.busy_excludes) == 2 and info["unasked"] == 0


@pytest.mark.parametrize(
    "failure", [routing.DeadlineExceeded(), routing.RouterUnavailable("down")], ids=["time", "down"]
)
def test_a_cut_routes_ways_round_are_kept_where_the_joined_reading_runs_out_of_time(
    monkeypatch, failure
):
    # Before (the PR #1739 review): the joined route not read in time undid every stretch's
    # way round, and the asks stopped early to leave time for that reading. Its line is the
    # cut route's, each way round taken already: kept, read as cut.
    trip = trip_of_line(east(0.0, 130_000.0), 112.0)
    crossings = [event(m, cost_ft=2500.0) for m in (10_000.0, 20_000.0)]
    through = long_reader(crossings, 130.0)

    def read(trip):
        if not detoured(trip):
            return through(trip)
        if len(trip["legs"]) == 1:
            raise failure
        return dataclasses.replace(through(trip), events=[])

    Router(monkeypatch, read, window_answer())
    ctx = context()
    ctx.seek_climb = True
    out, info = red_crossings.settle(trip, ctx, searched=False)
    assert len(out["legs"]) == 1 and detoured(out)
    assert info["decision"] == "avoided" and info["avoided"] == 2
    assert len(ctx.busy_excludes) == 2 and info["unasked"] == 0
    # No red was left: the answer may be kept, unless the router was down.
    down = isinstance(failure, routing.RouterUnavailable)
    assert info["limited"] == ("time" if down else "time_orange")


def test_a_joined_route_weighed_past_the_clock_is_kept_not_raised(monkeypatch):
    # Before (the PR #1739 final check): `takes` on the joined route (Novice's walk check)
    # ran outside the pass's guard, so the clock running out there raised into the plan.
    trip = trip_of_line(east(0.0, 130_000.0), 112.0)
    crossings = [event(m, cost_ft=2500.0) for m in (10_000.0, 20_000.0)]
    through = long_reader(crossings, 130.0)

    def read(trip):
        if not detoured(trip):
            return through(trip)
        return dataclasses.replace(through(trip), events=[])

    Router(monkeypatch, read, window_answer())
    real_takes = red_crossings.takes
    calls = {"n": 0}

    def counting(read, before, ctx, loop, trips, *args, **kwargs):
        calls["n"] += 1
        if len(trips[0]["legs"]) == 1 and detoured(trips[0]):
            raise routing.DeadlineExceeded()
        return real_takes(read, before, ctx, loop, trips, *args, **kwargs)

    monkeypatch.setattr(red_crossings, "takes", counting)
    ctx = context()
    ctx.seek_climb = True
    out, info = red_crossings.settle(trip, ctx, searched=False)
    assert calls["n"] > 0 and len(out["legs"]) == 1 and detoured(out)
    assert info["limited"] == "time_orange" and info["avoided"] == 2


def test_a_lone_red_is_asked_before_the_orange_stretches_spend_the_asks(monkeypatch):
    # Before (the PR #1739 review): the stretches were asked first, so three stretches of
    # oranges with no way round (two asks each) spent six asks and the red alone on the
    # fourth stretch was never asked.
    trip = trip_of_line(east(0.0, 130_000.0), 112.0)
    cut, _owners, _pieces = red_crossings.cut(trip, analysis("x", events=[]))
    ends = [(routing.decode_polyline6(leg["shape"])[-1][0] - BASE[0]) / 1e-5 for leg in cut["legs"]]
    starts = [0.0, *ends[:-1]]
    oranges = [
        event((a + b) / 2 + d, cost_ft=3000.0)
        for a, b in zip(starts[:3], ends[:3], strict=True)
        for d in (-3000.0, 3000.0)
    ]
    red = event((starts[3] + ends[3]) / 2, cost_ft=3300.0)
    refused = routing.RouterRefused(400, 442, "no path")
    router = Router(monkeypatch, long_reader([red, *oranges], 130.0), lambda payload: refused)
    monkeypatch.setattr(red_crossings, "asks_for", lambda length_m: red_crossings.MAX_ASKS)
    ctx = context()
    ctx.seek_climb = True
    _out, info = red_crossings.settle(trip, ctx, searched=False)
    assert router.asked[0]["exclude_locations"] == [red_crossings.exclusion(red)]
    assert len(router.asked) == red_crossings.MAX_ASKS and info["limited"] == "asks"


@pytest.mark.parametrize("taken", [False, True])
def test_the_asks_made_ahead_change_no_route_and_no_figure(monkeypatch, settings, taken):
    """On the pool the asks that follow are made while one is read: the same route, the same
    figures and the same exclusions as one after another, and every ask it read is one the
    pass would have made."""
    crossings = [event(m, cost_ft=3300.0 - m / 1000) for m in (10_000.0, 20_000.0, 30_000.0)]

    def read(trip):
        lats = {}
        for leg in trip["legs"]:
            for lon, lat in routing.decode_polyline6(leg["shape"]):
                lats[round(lon, 4)] = max(lat, lats.get(round(lon, 4), 0.0))
        left = [c for c in crossings if round(c.lon, 4) in lats]
        if len(left) == len(crossings) or not taken:
            return analysis("through", tiers="1" * 400, events=crossings)
        return analysis("round", tiers="1" * 401, cost_s=4100.0, events=left)

    def run(calls):
        settings.ROUTER_PARALLEL_CALLS = calls
        ctx = context()
        trip = trip_of_line(THROUGH, 40.0, legs=2)
        router = Router(monkeypatch, read, window_answer())
        found, info = red_crossings.settle(trip, ctx, searched=False)
        return found, info, ctx.red_excludes, router.asked

    one = run(1)
    ahead = run(3)
    assert ahead[:3] == one[:3]
    assert (one[1]["avoided"] > 0) == taken, one[1]
    assert all(asked in ahead[3] for asked in one[3])
