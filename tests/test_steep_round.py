"""A way round a very steep climb for the ride types that avoid hills (`core.steep_round`;
route-fitness review 2026-12-10, 03 finding 3: Cargo with passengers, Woodley Park to Meridian
Hill Park, climbed 15th St at 11% with a level way along the ridge), with the router and the
route's reading faked."""

from __future__ import annotations

import dataclasses

from test_refine import BASE, context, event

from core import dedodge, presets, red_crossings, refine, routing, steep_round
from routemaker import effort, hill_cost

STEP_M = float(routing.ELEVATION_INTERVAL_M)


# Where every faked trip ends, whatever its length: about 2.6 km east of BASE.
END = (BASE[0] + 0.03, BASE[1])


def trip(name: str, grades: list[float], end: tuple[float, float] = END) -> dict:
    """A trip of one leg, BASE to `end`, whose elevation rises `grades[i]` over each 30 m
    sample gap; `name` is its key in the faked readings."""
    heights = [50.0]
    for grade in grades:
        heights.append(heights[-1] + grade * STEP_M)
    return {
        "legs": [
            {
                "name": name,
                "shape": dedodge.encode_polyline6([BASE, end]),
                "elevation": heights,
                "summary": {"length": len(grades) * STEP_M / 1e3},
            }
        ],
        "summary": {"length": len(grades) * STEP_M / 1e3},
    }


# 1.2 km flat, 270 m at 11%, 1.2 km flat; and the level way, 300 m longer.
STEEP = trip("steep", [0.0] * 40 + [0.11] * 9 + [0.0] * 40)
LEVEL = trip("level", [0.01] * 99)
OTHER_HILL = trip("other", [0.0] * 30 + [0.11] * 9 + [0.0] * 55)


def read_of(found: dict, hill_m: float, cost_s: float, lts4_m: float = 0.0) -> refine.Analysis:
    """The trip read: an edge every 90 m east of BASE, the rider's hill price `hill_m`."""
    length = float(found["summary"]["length"]) * 1000.0
    count = int(length // 90)
    marks = [(45.0 + 90.0 * i, BASE[0] + 1e-3 * (i + 1), BASE[1], 90.0) for i in range(count)]
    return refine.Analysis(
        length_m=length,
        cost_s=cost_s,
        exposure_m=lts4_m * 2,
        climb_m=0.0,
        pieces=[],
        classes=[],
        events=[],
        marks=marks,
        hill_m=hill_m,
        lts4_m=lts4_m,
    )


class Fake:
    def __init__(self, monkeypatch, readings: dict, answers: list) -> None:
        self.asked: list[dict] = []
        self.answers = list(answers)
        monkeypatch.setattr(
            refine,
            "analyse",
            lambda trip, ctx, deadline, with_events=True: readings[trip["legs"][0]["name"]],
        )
        monkeypatch.setattr(routing, "_call", self.call)

    def call(self, variant, endpoint, payload, deadline):
        assert endpoint == "route"
        self.asked.append(payload)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return {"trip": answer}


READINGS = {
    # The pitch costs this rider about 2 km of flat riding; the level way 300 m more road.
    "steep": read_of(STEEP, hill_m=2000.0, cost_s=1000.0),
    "level": read_of(LEVEL, hill_m=300.0, cost_s=1100.0),
    "other": read_of(OTHER_HILL, hill_m=2000.0, cost_s=1050.0),
    "busy": read_of(LEVEL, hill_m=300.0, cost_s=1100.0, lts4_m=900.0),
}


def core(info: dict) -> dict:
    """The round's four first figures, as they were before round 8 added the rest."""
    return {k: info[k] for k in ("very_steep_m", "rounds", "taken", "limited")}


def test_it_runs_where_the_hills_slider_is_well_toward_avoid() -> None:
    assert steep_round.applies(-60) and steep_round.applies(-40) and steep_round.applies(-100)
    assert not steep_round.applies(-20) and not steep_round.applies(0)
    assert not steep_round.applies(50)
    # Cargo, Tandem, Group Ride, Novice and Bikeshare's classic bike start there; Default and
    # E-bike do not.
    for name in ("cargo", "tandem", "group-ride", presets.NOVICE):
        assert steep_round.applies(presets.PRESETS[name].hills), name
    assert steep_round.applies(presets.BIKESHARE_BIKES["classic"].hills)
    assert not steep_round.applies(presets.PRESETS["default"].hills)
    assert not steep_round.applies(presets.BIKESHARE_BIKES["ebike"].hills)


def test_the_very_steep_climb_is_found_as_the_maps_marker_finds_it() -> None:
    (climb,) = steep_round.very_steep_climbs(STEEP)
    assert climb.direction == "up" and climb.level == "very_steep"
    assert 1100.0 <= climb.from_m <= 1300.0 and 1400.0 <= climb.to_m <= 1600.0
    assert steep_round.very_steep_climbs(LEVEL) == []
    # A descent that steep is not a climb.
    assert steep_round.very_steep_climbs(trip("down", [0.0] * 20 + [-0.11] * 9 + [0.0] * 20)) == []


def test_the_level_way_round_is_taken_where_the_riders_hill_price_says_so(monkeypatch) -> None:
    fake = Fake(monkeypatch, READINGS, [LEVEL])
    ctx = context()
    assert READINGS["steep"].cost_s < READINGS["level"].cost_s  # the router's own choice
    answered, info = steep_round.settle(STEEP, ctx)
    assert answered is LEVEL
    assert core(info) == {"very_steep_m": 0.0, "rounds": 1, "taken": True, "limited": None}
    assert info["refused"] == [] and info["left"] is None
    (payload,) = fake.asked
    assert "alternates" not in payload
    excluded = payload["exclude_locations"]
    # Points on the climb only (edges 1,200 to 1,470 m along), kept out of the later rounds.
    assert excluded and all(
        BASE[0] + 1e-3 * 13 <= x["lon"] <= BASE[0] + 1e-3 * 18 for x in excluded
    )
    assert ctx.level_excludes == excluded


def test_no_very_steep_climb_asks_nothing(monkeypatch) -> None:
    fake = Fake(monkeypatch, READINGS, [])
    # Not even the route's reading (a trace on a plan the search did not read).
    monkeypatch.setattr(refine, "analyse", lambda *a, **k: 1 / 0)
    answered, info = steep_round.settle(LEVEL, context())
    assert answered is LEVEL and not fake.asked
    assert core(info) == {"very_steep_m": 0.0, "rounds": 0, "taken": False, "limited": None}


def test_the_same_hill_by_the_next_street_is_asked_round_once_more(monkeypatch) -> None:
    # The first way round climbs the same pitch a block over: no fewer steep metres, so not
    # taken; the next round keeps off both streets and finds the level way.
    fake = Fake(monkeypatch, READINGS, [OTHER_HILL, LEVEL])
    ctx = context()
    answered, info = steep_round.settle(STEEP, ctx)
    assert answered is LEVEL and len(fake.asked) == 2
    assert core(info) == {"very_steep_m": 0.0, "rounds": 2, "taken": True, "limited": None}
    # The first way round is on the answer with the test that refused it (round 8).
    (refused,) = info["refused"]
    assert refused["ask"] == "steep" and refused["reason"] == "not_fewer"
    assert refused["kept"]["very_steep_m"] == refused["way_round"]["very_steep_m"] == 270.0
    first, second = (p["exclude_locations"] for p in fake.asked)
    assert second[: len(first)] == first and len(second) > len(first)
    assert ctx.level_excludes == second


def test_a_hill_with_no_level_way_round_keeps_the_route(monkeypatch) -> None:
    fake = Fake(monkeypatch, READINGS, [OTHER_HILL, STEEP, OTHER_HILL])
    ctx = context()
    answered, info = steep_round.settle(STEEP, ctx)
    assert answered is STEEP and 1 <= len(fake.asked) <= steep_round.ROUNDS
    assert info["taken"] is False and info["limited"] == "no_way_round"
    assert info["very_steep_m"] > 200.0 and ctx.level_excludes == []


def test_a_way_round_onto_a_busy_road_is_refused(monkeypatch) -> None:
    busy = trip("busy", [0.01] * 99)
    Fake(monkeypatch, READINGS, [busy])
    answered, info = steep_round.settle(STEEP, context())
    assert answered is STEEP and info["taken"] is False
    # Said with both routes' figures (the r7 panel, Cargo 1: "the answer does not say").
    (refused,) = info["refused"]
    assert refused["reason"] == "busier"
    assert refused["kept"]["lts4_m"] == 0.0 and refused["way_round"]["lts4_m"] == 900.0
    assert refused["way_round"]["very_steep_m"] == 0.0 < refused["kept"]["very_steep_m"]
    # And the stretch left on the route is there for the rider's note.
    assert info["left"] == {"from_m": 1200, "to_m": 1470, "direction": "up", "grade_pct": 11}


def test_a_way_round_not_worth_its_length_is_refused(monkeypatch) -> None:
    readings = {**READINGS, "level": read_of(LEVEL, hill_m=300.0, cost_s=5000.0)}
    Fake(monkeypatch, readings, [LEVEL])
    ctx = context()
    answered, info = steep_round.settle(STEEP, ctx)
    assert answered is STEEP and info["taken"] is False
    (refused,) = info["refused"]
    assert refused["reason"] == "score"
    assert refused["way_round"]["score_s"] > refused["kept"]["score_s"]


def test_the_guard_and_the_router_can_each_keep_the_route(monkeypatch) -> None:
    Fake(monkeypatch, READINGS, [LEVEL])
    answered, info = steep_round.settle(STEEP, context(), keeps=lambda again: False)
    assert answered is STEEP and [r["reason"] for r in info["refused"]] == ["keeps"]
    Fake(monkeypatch, READINGS, [routing.RouterRefused(400, 442, "no route")])
    answered, info = steep_round.settle(STEEP, context())
    assert answered is STEEP and info["limited"] == "no_way_round"
    Fake(monkeypatch, READINGS, [routing.DeadlineExceeded("late")])
    answered, info = steep_round.settle(STEEP, context())
    assert answered is STEEP and info["limited"] == "time"
    # Anything else that goes wrong leaves the plan its route.
    Fake(monkeypatch, READINGS, [ValueError("broken")])
    answered, info = steep_round.settle(STEEP, context())
    assert answered is STEEP and info["limited"] == "error"


def test_a_climb_at_the_very_end_of_the_trip_is_asked_round(monkeypatch) -> None:
    # Residual review A, finding 4: Woodley Park to Meridian Hill climbed 11% over its last
    # 258 m, inside the search's 500 m clearance of an end, so the round asked nothing. A
    # destination can be reached from its other side: the round keeps 50 m clear only.
    at_end = trip("at_end", [0.0] * 80 + [0.11] * 9)
    readings = {**READINGS, "at_end": read_of(at_end, hill_m=2000.0, cost_s=1000.0)}
    fake = Fake(monkeypatch, readings, [LEVEL])
    answered, info = steep_round.settle(at_end, context())
    assert answered is LEVEL and info["taken"] and info["rounds"] == 1
    (payload,) = fake.asked
    length = at_end["summary"]["length"] * 1000.0
    marks = {(m[1], m[2]): m[0] for m in readings["at_end"].marks}
    along = [marks[(x["lon"], x["lat"])] for x in payload["exclude_locations"]]
    # Points on the climb, none within END_CLEARANCE_M of the end.
    assert along and min(along) > length - 400.0
    assert max(along) <= length - steep_round.END_CLEARANCE_M
    assert steep_round.END_CLEARANCE_M < refine.ENDPOINT_CLEARANCE_M


def test_a_way_round_that_ends_somewhere_else_is_refused(monkeypatch) -> None:
    # The fix review of #1619: points excluded 50 m from the door can move where the router
    # snaps it. The level route that arrives 90 m short is another trip's, however it scores.
    elsewhere = trip("level", [0.01] * 99, end=(END[0] - 1e-3, END[1]))
    fake = Fake(monkeypatch, READINGS, [elsewhere, LEVEL])
    ctx = context()
    answered, info = steep_round.settle(STEEP, ctx)
    assert answered is STEEP and len(fake.asked) == 1
    assert info["taken"] is False and info["limited"] == "no_way_round"
    assert ctx.level_excludes == []
    assert [r["reason"] for r in info["refused"]] == ["ends"]
    assert info["refused"][0]["way_round"]["walk_m"] == 0.0
    # Within SAME_END_M (the router's own snap of the same door) it is the same trip.
    near = trip("level", [0.01] * 99, end=(END[0] - 1e-4, END[1]))
    Fake(monkeypatch, READINGS, [near])
    answered, info = steep_round.settle(STEEP, context())
    assert answered is near and info["taken"] is True
    assert steep_round.same_ends(STEEP, near) and not steep_round.same_ends(STEEP, elsewhere)


# The r5 residual panel of 2026-12-11 (Cargo 1 and 5, E-bike 2).
DOWNHILL = trip("down", [0.0] * 40 + [-0.12] * 9 + [0.0] * 40)
GENTLE_DOWN = trip("level", [-0.01] * 99)


def test_descents_are_looked_round_on_the_ride_types_warned_of_them() -> None:
    down = steep_round.directions_for("ebike", presets.PRESETS["ebike"].hills)
    assert down == frozenset({"down"})
    assert steep_round.directions_for("cargo", -60) == frozenset({"up", "down"})
    assert steep_round.directions_for("default", 0) == frozenset()
    assert steep_round.directions_for("group-ride", -50) == frozenset({"up"})
    (found,) = steep_round.very_steep_climbs(DOWNHILL, down)
    assert found.direction == "down" and found.grade >= 0.10
    # Climbs only by default; a descent under DESCENT_MIN_GRADE is not asked round.
    assert steep_round.very_steep_climbs(DOWNHILL) == []
    nine = trip("nine", [0.0] * 40 + [-0.09] * 9 + [0.0] * 40)
    assert steep_round.very_steep_climbs(nine, down) == []


def test_an_e_bikes_12_percent_descent_is_asked_round(monkeypatch) -> None:
    readings = {
        **READINGS,
        "down": read_of(DOWNHILL, hill_m=0.0, cost_s=1000.0),
        "level": read_of(GENTLE_DOWN, hill_m=0.0, cost_s=900.0),
    }
    fake = Fake(monkeypatch, readings, [GENTLE_DOWN])
    down = frozenset({"down"})
    answered, info = steep_round.settle(DOWNHILL, context(), directions=down)
    assert answered is GENTLE_DOWN and info["taken"] and len(fake.asked) == 1
    # Not looked for where the plan asks for climbs only.
    Fake(monkeypatch, readings, [])
    answered, info = steep_round.settle(DOWNHILL, context())
    assert answered is DOWNHILL and info["very_steep_m"] == 0.0


# Down 7% for 450 m, 900 m low, then 11% up for 270 m: the height given away climbed back
# (Woodley Park to Meridian Hill: 36 m down, 43 m up).
DIP = trip("dip", [0.0] * 20 + [-0.07] * 15 + [0.0] * 30 + [0.11] * 9 + [0.0] * 20)


def test_a_climb_after_a_dip_excludes_the_dip_too(monkeypatch) -> None:
    (climb,) = steep_round.very_steep_climbs(DIP)
    dip = steep_round.dip_before(DIP, climb)
    assert dip is not None and dip[0] < 700.0 and dip[1] == climb.to_m
    # A short dip, well under half the climb's height, is not the height it climbs back.
    small = trip("small", [0.0] * 20 + [-0.07] * 5 + [0.0] * 30 + [0.11] * 9 + [0.0] * 20)
    assert steep_round.dip_before(small, steep_round.very_steep_climbs(small)[0]) is None
    readings = {**READINGS, "dip": read_of(DIP, hill_m=2000.0, cost_s=1000.0)}
    fake = Fake(monkeypatch, readings, [LEVEL])
    steep_round.settle(DIP, context())
    marks = {(m[1], m[2]): m[0] for m in readings["dip"].marks}
    along = [marks[(x["lon"], x["lat"])] for x in fake.asked[0]["exclude_locations"]]
    # The low street between is kept out with the climb.
    assert min(along) < climb.from_m - 500.0
    # A climb with no descent before it has no dip.
    (alone,) = steep_round.very_steep_climbs(STEEP)
    assert steep_round.dip_before(STEEP, alone) is None


def test_a_way_round_may_end_a_short_walk_from_a_point_on_a_hill(monkeypatch) -> None:
    # The pitch is the trip's last 270 m: a way round arriving 90 m off at the top is this
    # trip's, its walk priced at a walking pace; one arriving 90 m off a mid-trip pitch is not.
    at_end = trip("at_end", [0.0] * 80 + [0.11] * 9)
    top = trip("level", [0.01] * 99, end=(END[0] - 1e-3, END[1]))
    climbs = steep_round.very_steep_climbs(at_end)
    walked = steep_round.walked_ends(at_end, top, climbs)
    assert walked is not None and 60.0 < walked < steep_round.WALK_END_M
    assert steep_round.walked_ends(STEEP, top, steep_round.very_steep_climbs(STEEP)) is None
    far = trip("level", [0.01] * 99, end=(END[0] - 5e-3, END[1]))
    assert steep_round.walked_ends(at_end, far, climbs) is None
    readings = {**READINGS, "at_end": read_of(at_end, hill_m=2000.0, cost_s=1000.0)}
    Fake(monkeypatch, readings, [top])
    ctx = context()
    answered, info = steep_round.settle(at_end, ctx)
    assert answered is top and info["taken"]
    assert steep_round.walk_price(walked, ctx) > 0.0
    # A way round that saves less than its walk costs is not taken: this one scores 70
    # better as ridden, and its 90 m walk costs about 160 more.
    dear = {**readings, "level": read_of(top, hill_m=300.0, cost_s=1780.0)}
    assert dear["level"].score(ctx) < dear["at_end"].score(ctx) - refine.IMPROVEMENT_EPS_S
    assert dear["level"].score(ctx) + steep_round.walk_price(walked, ctx) > dear["at_end"].score(
        ctx
    )
    Fake(monkeypatch, dear, [top, top])
    answered, info = steep_round.settle(at_end, context())
    assert answered is at_end and not info["taken"]
    assert [(r["ask"], r["reason"]) for r in info["refused"]] == [
        ("steep", "score"),
        ("walk_end", "score"),
    ]
    assert 60.0 < info["refused"][0]["way_round"]["walk_m"] < steep_round.WALK_END_M


# Round 8 (the r7 panel of 2026-12-11, Cargo 1 and 2).


def two_ends(ctx: refine.Context) -> refine.Context:
    """`ctx` with a request from BASE to END, as a plan's is."""
    ctx.request = {
        **ctx.request,
        "locations": [
            {"lon": BASE[0], "lat": BASE[1], "radius": routing.STOP_RADIUS_M},
            {"lon": END[0], "lat": END[1], "radius": routing.STOP_RADIUS_M},
        ],
    }
    return ctx


def test_a_way_round_that_lost_to_a_red_junction_is_asked_again_without_it(monkeypatch) -> None:
    # Cargo 2, Wheaton to Rockville, dry: the plan's route came from the router's alternates,
    # so the round's ask got the router's own first route back, level but across an
    # unsignalled arterial. It lost on the score and the round said "no way round"; the
    # level route that misses the crossing too was never asked for.
    red = event(600.0, 4500.0)
    crossing = trip("crossing", [0.01] * 99)
    readings = {
        **READINGS,
        "crossing": dataclasses.replace(
            read_of(crossing, hill_m=300.0, cost_s=1100.0), events=[red]
        ),
    }
    ctx = context()
    assert readings["crossing"].score(ctx) > readings["steep"].score(ctx)
    fake = Fake(monkeypatch, readings, [crossing, LEVEL])
    answered, info = steep_round.settle(STEEP, ctx)
    assert answered is LEVEL and info["taken"] and info["also_red"] == "taken"
    first, second = (p["exclude_locations"] for p in fake.asked)
    # The same steep points, and the red as the red pass excludes one.
    assert second == [*first, red_crossings.exclusion(red)]
    assert [(r["ask"], r["reason"]) for r in info["refused"]] == [("steep", "score")]
    assert info["refused"][0]["way_round"]["reds"] == 1
    # Kept out of the later passes' asks with the steep points.
    assert ctx.level_excludes == second
    # Asked once a plan: a second such way round is refused as before.
    fake = Fake(monkeypatch, readings, [crossing, crossing, LEVEL])
    answered, info = steep_round.settle(STEEP, context())
    assert answered is STEEP and len(fake.asked) == 2 and info["also_red"] == "asked"
    # The red stays out of the round after it (round 8 review): the route taken without the
    # red still has a shorter pitch, and the ask round that one does not ride back across
    # the red.
    shorter = trip("shorter", [0.0] * 20 + [0.11] * 7 + [0.0] * 68)
    more = {**readings, "shorter": read_of(shorter, hill_m=1200.0, cost_s=1050.0)}
    ctx = context()
    fake = Fake(monkeypatch, more, [crossing, shorter, LEVEL])
    answered, info = steep_round.settle(STEEP, ctx)
    assert info["also_red"] == "taken" and info["rounds"] == 2, info
    assert answered is LEVEL
    third = fake.asked[2]["exclude_locations"]
    assert red_crossings.exclusion(red) in third and ctx.level_excludes == third


def test_one_helper_excludes_a_red_and_a_very_steep_descent_both() -> None:
    red, other = event(600.0, 4500.0), event(900.0, 4500.0)
    kept = dataclasses.replace(read_of(STEEP, 0.0, 0.0), events=[other])
    way = dataclasses.replace(read_of(LEVEL, 0.0, 0.0), events=[red, other])
    # Only the red the way round brought; a dry reading has no ice spots to add.
    assert red_crossings.exclude_both(way, kept) == [red_crossings.exclusion(red)]
    assert red_crossings.exclude_both(way, kept, reds=False) == []
    assert red_crossings.exclude_both(kept, way) == []


def test_a_hill_at_the_end_with_no_way_round_is_asked_to_a_short_walk_away(monkeypatch) -> None:
    # Cargo 1, Woodley Park to Meridian Hill: 258 m at 11% to the end, the rounds asking for
    # the same point every time. The end is asked once as anywhere within WALK_END_M.
    at_end = trip("at_end", [0.0] * 80 + [0.11] * 9)
    top_height = at_end["legs"][0]["elevation"][-1]
    # Arrives 90 m off, level with the point: a rise of 1% all the way, to the same height.
    rise = (top_height - 50.0) / 99 / STEP_M
    top = trip("level", [rise] * 99, end=(END[0] - 1e-3, END[1]))
    assert abs(top["legs"][0]["elevation"][-1] - top_height) < 0.5
    readings = {
        **READINGS,
        "at_end": read_of(at_end, hill_m=2000.0, cost_s=1000.0),
        "level": read_of(top, hill_m=300.0, cost_s=1100.0),
    }
    # The same hill by the next street, twice, leaves the rounds nothing more to exclude.
    fake = Fake(monkeypatch, readings, [OTHER_HILL, OTHER_HILL, top])
    ctx = two_ends(context())
    answered, info = steep_round.settle(at_end, ctx)
    assert answered is top and info["taken"] and info["walk_end"] == "taken"
    start, end = fake.asked[-1]["locations"]
    assert end["radius"] == steep_round.WALK_END_M and start["radius"] == routing.STOP_RADIUS_M
    # Every ask before it kept the point's own match.
    assert all(p["locations"][-1]["radius"] == routing.STOP_RADIUS_M for p in fake.asked[:-1])
    assert len(fake.asked) <= steep_round.ROUNDS + 2


def test_a_walk_that_is_the_hill_itself_is_no_way_round(monkeypatch) -> None:
    # The router's cheapest way to "within 300 m" may be to stop at the foot of the pitch:
    # 90 m short and 10 m below the point is the same climb, pushed.
    at_end = trip("at_end", [0.0] * 80 + [0.11] * 9)
    foot = trip("foot", [0.0] * 86, end=(END[0] - 1e-3, END[1]))
    above = trip("above", [0.0] * 40 + [0.03] * 40 + [0.0] * 6, end=(END[0] - 1e-3, END[1]))
    assert steep_round.walk_is_gentle(at_end, at_end)
    assert not steep_round.walk_is_gentle(at_end, foot)
    # Arriving above the point and walking down is a way round (36 m up against 29.7 m).
    assert steep_round.walk_is_gentle(at_end, above)
    readings = {
        **READINGS,
        "at_end": read_of(at_end, hill_m=2000.0, cost_s=1000.0),
        "foot": read_of(foot, hill_m=0.0, cost_s=900.0),
    }
    Fake(monkeypatch, readings, [routing.RouterRefused(400, 442, "no route"), foot])
    answered, info = steep_round.settle(at_end, two_ends(context()))
    assert answered is at_end and info["walk_end"] == "asked"
    assert [(r["ask"], r["reason"]) for r in info["refused"]] == [("walk_end", "walk_climbs")]
    assert info["left"]["grade_pct"] == 11 and info["left"]["direction"] == "up"


def test_a_hill_in_the_middle_of_the_trip_never_moves_an_end(monkeypatch) -> None:
    fake = Fake(monkeypatch, READINGS, [OTHER_HILL, STEEP, OTHER_HILL])
    answered, info = steep_round.settle(STEEP, two_ends(context()))
    assert answered is STEEP and info["walk_end"] is None
    assert all(p["locations"][-1]["radius"] == routing.STOP_RADIUS_M for p in fake.asked)


# Round 9 (the r8 panel of 2026-12-11, Cargo 1).


def cargo(ctx: refine.Context) -> refine.Context:
    """`ctx` as Cargo with passengers plans: its weight, speed and hills slider."""
    ctx.mass_kg = effort.PASSENGERS_MASS_KG
    ctx.hills = presets.PRESETS["cargo"].hills
    ctx.costing = {"bicycle": {"cycling_speed": 14.0}}
    ctx.quiet_cost = refine.quiet_cost_per_m(ctx.costing)
    return ctx


def test_a_pitch_a_cargo_bike_is_pushed_up_is_priced_as_pushed() -> None:
    assert steep_round.pushes("cargo")
    assert not any(steep_round.pushes(name) for name in ("tandem", "default", presets.NOVICE))
    ctx = cargo(context())
    # 270 m at 11%: past what the slider's rider holds at 120 kg, so pushed outright.
    assert hill_cost.push_share(270.0, 0.11, ctx.mass_kg, ctx.hills) == 1.0
    pushed = steep_round.push_s(STEEP, ctx, True)
    # The hill model's push (its time and WALK_PENALTY a second) less the pitch ridden.
    assert 1100.0 < pushed < 1500.0
    assert steep_round.push_s(LEVEL, ctx, True) == 0.0
    # Not on a ride type that is not priced as pushed, nor with a motor.
    assert steep_round.push_s(STEEP, ctx, False) == 0.0
    ctx.assist_w = hill_cost.ASSIST_W
    assert steep_round.push_s(STEEP, ctx, True) == 0.0
    # The standard rider at the slider's detent rides it: nothing added.
    assert steep_round.push_s(STEEP, context(), True) == 0.0


def test_the_push_share_has_no_step_and_never_falls_with_the_grade() -> None:
    hills = presets.PRESETS["cargo"].hills
    shares = [hill_cost.push_share(258.0, g / 1000.0, 120.0, hills) for g in range(60, 160, 5)]
    assert shares == sorted(shares) and shares[0] == 0.0 and shares[-1] == 1.0
    assert any(0.0 < share < 1.0 for share in shares)
    # A lighter rider pushes less of the same pitch, a shorter pitch is held on W'.
    assert hill_cost.push_share(258.0, 0.11, 90.0, hills) < 1.0
    assert hill_cost.push_share(100.0, 0.09, 120.0, hills) == 0.0
    flat_ms = 14.0 / 3.6
    assert hill_cost.push_extra_s(258.0, 0.11, 120.0, flat_ms, 0) == 0.0
    # Meridian Hill, 258 m at 11%: about 21 minutes over its ridden price; 176 m about 12.
    assert 1200.0 < hill_cost.push_extra_s(258.0, 0.11, 120.0, flat_ms, hills) < 1350.0
    assert 700.0 < hill_cost.push_extra_s(176.0, 0.11, 120.0, flat_ms, hills) < 800.0


def test_a_cargo_bikes_level_way_round_wins_where_the_pitch_is_pushed(monkeypatch) -> None:
    # Meridian Hill: the way round with no very steep metre scored 6% worse on the search's
    # score (6,997.7 against 6,591.9) and the 11% pitch stayed.
    readings = {
        **READINGS,
        "steep": read_of(STEEP, hill_m=300.0, cost_s=1000.0),
        "level": read_of(LEVEL, hill_m=300.0, cost_s=1400.0),
    }
    ctx = cargo(context())
    assert readings["level"].score(ctx) > readings["steep"].score(ctx)
    Fake(monkeypatch, readings, [LEVEL])
    answered, info = steep_round.settle(STEEP, ctx)
    assert answered is STEEP and info["refused"][0]["reason"] == "score"
    assert info["refused"][0]["kept"]["push_s"] == 0.0 and info["took"] is None
    Fake(monkeypatch, readings, [LEVEL])
    answered, info = steep_round.settle(STEEP, cargo(context()), pushed=True)
    assert answered is LEVEL and info["taken"] and info["refused"] == []
    # What was taken, and on which figures, is on the answer.
    took = info["took"]
    assert took["ask"] == "steep"
    assert took["replaced"]["push_s"] > 1100.0 and took["taken"]["push_s"] == 0.0
    assert took["taken"]["score_s"] > took["replaced"]["score_s"]
    # A way round far worse than the push is still refused on the score: a price, no rule.
    far = {**readings, "level": read_of(LEVEL, hill_m=300.0, cost_s=1000.0 + 2.2 * 1600.0)}
    Fake(monkeypatch, far, [LEVEL])
    answered, info = steep_round.settle(STEEP, cargo(context()), pushed=True)
    assert answered is STEEP and info["refused"][0]["reason"] == "score"


def test_busier_is_weighed_against_the_pushing_saved(monkeypatch) -> None:
    # Meridian Hill with ice likely: the way round scored better and was refused "busier"
    # for 690 m more LTS 3. 600 m of LTS 4 more (1,200 m of exposure) is under the 5 km of
    # flat riding the pushing is worth; 3 km of it (6,000 m) is not.
    for lts4_m, taken in ((600.0, True), (3000.0, False)):
        readings = {
            **READINGS,
            "steep": read_of(STEEP, hill_m=300.0, cost_s=1000.0),
            "busy": read_of(LEVEL, hill_m=300.0, cost_s=900.0, lts4_m=lts4_m),
        }
        busy = trip("busy", [0.01] * 99)
        Fake(monkeypatch, readings, [busy])
        answered, info = steep_round.settle(STEEP, cargo(context()), pushed=True)
        assert (answered is busy) is taken, lts4_m
        if not taken:
            (refused,) = info["refused"]
            assert refused["reason"] == "busier"
            # The two figures weighed are on the answer.
            assert refused["busier_m"] == 6000.0 and 4500.0 < refused["push_saved_m"] < 6000.0
        # Without the push price the veto stands, as on every other ride type.
        Fake(monkeypatch, readings, [busy])
        answered, info = steep_round.settle(STEEP, cargo(context()))
        assert answered is STEEP and info["refused"][0]["reason"] == "busier"
        assert "busier_m" in info["refused"][0]


def test_the_plans_further_test_prices_busier_the_same(monkeypatch) -> None:
    # Where the plan's route is not its own request answered (a stop's fewer repeats, a
    # loop's way back), the further test (`refine.level_round_keeps`) makes the same
    # "busier" guard against that route: it is weighed against the pushing saved too, else
    # the veto stood under the name "keeps".
    for lts4_m, taken in ((600.0, True), (3000.0, False)):
        readings = {
            **READINGS,
            "steep": read_of(STEEP, hill_m=300.0, cost_s=1000.0),
            "busy": read_of(LEVEL, hill_m=300.0, cost_s=900.0, lts4_m=lts4_m),
        }
        busy = trip("busy", [0.01] * 99)
        Fake(monkeypatch, readings, [busy])
        ctx = cargo(context())
        answered, info = steep_round.settle(
            STEEP, ctx, keeps=refine.level_round_keeps(STEEP, ctx), pushed=True
        )
        assert (answered is busy) is taken, (lts4_m, info["refused"])
        # Not priced as pushed, the further test refuses as before.
        Fake(monkeypatch, readings, [busy])
        ctx = cargo(context())
        answered, info = steep_round.settle(STEEP, ctx, keeps=refine.level_round_keeps(STEEP, ctx))
        assert answered is STEEP


def test_the_walk_end_ask_keeps_off_the_red_the_round_left_out(monkeypatch) -> None:
    # Meridian Hill: the "steep_and_red" ask was refused, so its red exclusion was dropped
    # and the walk-end ask rode back across the red (the same 2,934 m route, reds 1).
    red = event(600.0, 4500.0)
    at_end = trip("at_end", [0.0] * 80 + [0.11] * 9)
    crossing = trip("crossing", [0.01] * 99)
    top_height = at_end["legs"][0]["elevation"][-1]
    rise = (top_height - 50.0) / 99 / STEP_M
    top = trip("level", [rise] * 99, end=(END[0] - 1e-3, END[1]))
    readings = {
        **READINGS,
        "at_end": read_of(at_end, hill_m=2000.0, cost_s=1000.0),
        "crossing": dataclasses.replace(
            read_of(crossing, hill_m=300.0, cost_s=1100.0), events=[red]
        ),
        "level": read_of(top, hill_m=300.0, cost_s=1100.0),
    }
    # The way round crosses a red; asked without it the same hill comes back by the next
    # street (refused), and again when that street is looked round (round 10); then the end
    # is asked a short walk away.
    fake = Fake(monkeypatch, readings, [crossing, OTHER_HILL, OTHER_HILL, top])
    ctx = two_ends(context())
    answered, info = steep_round.settle(at_end, ctx)
    assert info["also_red"] == "asked" and info["walk_end"] == "taken" and answered is top
    walk_ask = fake.asked[-1]
    assert walk_ask["locations"][-1]["radius"] == steep_round.WALK_END_M
    assert red_crossings.exclusion(red) in walk_ask["exclude_locations"]
    # And out of the later passes' asks, with the steep points.
    assert red_crossings.exclusion(red) in ctx.level_excludes
    assert len(fake.asked) <= steep_round.ROUNDS + 2


# Round 10 (the r9 panel of 2026-12-11, Cargo 1).


def test_a_refused_way_round_without_the_red_that_still_climbs_is_looked_round(monkeypatch):
    # Carrying cargo, Woodley Park to Meridian Hill: the first way round was level but
    # crossed a red (refused on the score); asked without the red, the router climbed the
    # same hill by the next street (refused). The next round then looked at the first way
    # round, which has no very steep stretch, and the round stopped after one ask: the
    # level route with no red that the passenger plans take was never asked for.
    red = event(600.0, 4500.0)
    crossing = trip("crossing", [0.01] * 99)
    readings = {
        **READINGS,
        "crossing": dataclasses.replace(
            read_of(crossing, hill_m=300.0, cost_s=1100.0), events=[red]
        ),
    }
    ctx = context()
    fake = Fake(monkeypatch, readings, [crossing, OTHER_HILL, LEVEL])
    answered, info = steep_round.settle(STEEP, ctx)
    assert answered is LEVEL and info["taken"], info
    assert info["rounds"] == 2 and info["also_red"] == "asked"
    assert info["looked_round"] == "steep_and_red" and info["stopped"] == "taken"
    assert [(r["ask"], r["reason"]) for r in info["refused"]] == [
        ("steep", "score"),
        ("steep_and_red", "not_fewer"),
    ]
    first, second, third = (p["exclude_locations"] for p in fake.asked)
    # The third ask keeps the red out as the second had it, and leaves out the next
    # street's own climb too.
    assert third[: len(second)] == second and len(third) > len(second)
    assert red_crossings.exclusion(red) in third
    assert ctx.level_excludes == third
    assert info["took"]["ask"] == "steep"
    # Inside the budget the round always had.
    assert len(fake.asked) <= steep_round.ROUNDS + 2


def test_the_round_says_why_it_stopped(monkeypatch) -> None:
    # A refused way round with no very steep stretch leaves nothing to look round.
    Fake(monkeypatch, READINGS, [trip("busy", [0.01] * 99)])
    _answered, info = steep_round.settle(STEEP, context())
    assert not info["taken"] and info["stopped"] == "last_ask_has_none"
    # The router has no other way.
    Fake(monkeypatch, READINGS, [routing.RouterRefused(400, 442, "no route")])
    _answered, info = steep_round.settle(STEEP, context())
    assert info["stopped"] == "no_way_round"
