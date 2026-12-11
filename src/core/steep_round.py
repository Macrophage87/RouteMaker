"""A way round a very steep climb, for the ride types that avoid hills, at plan time.

Route-fitness review 2026-12-10, 03 finding 3: Cargo with passengers, no assist, Woodley Park
Metro to Meridian Hill Park, dropped down 19th St and climbed the 15th St cycle track at 11%
for 850 ft (258 m) with a level way along the ridge. Hill avoidance (`routing.choose_by_hills`)
only chooses among the router's own alternates, and the router's `use_hills` weighs the total
climb, not the pitch, so where no alternate misses the pitch nothing looks for one.

So, where the hills slider is well toward "avoid" (`applies`), with no rebuild:

- the route the plan chose is read, and its very steep climbs found as the map's markers find
  them (`routemaker.steep_grades`: past 8% for 100 m or more, the owner's figures of
  2026-10-26);
- the plan's own request is asked again with points along those climbs excluded
  (`exclude_locations`, as `core.winding_round` asks round a winding trail), up to ROUNDS
  times: a way round that climbs the same hill by the next street has its climbs excluded too;
- the new route is taken where it has fewer metres of very steep climb, scores better by more
  than `refine.IMPROVEMENT_EPS_S` on the search's own score (`refine.Analysis.score`, which
  holds the rider's hill price at their weight, assist and slider, so the way round must be
  worth its length), it sets off and arrives where the plan's route does (`same_ends`), and
  the level rounds' guard keeps it (`refine.level_round_kept`: no busier
  by the Traffic-wins rule, not past the ceiling, a loop's way back kept apart).

Round 6 (the r5 residual panel of 2026-12-11, Cargo findings 1 and 5, E-bike finding 2):

- a ride type warned of steep descents (`steep_grades.warned_directions`: Cargo, Tandem,
  E-bike, Novice) has its very steep descents of DESCENT_MIN_GRADE or more looked round too,
  at any hills setting (`directions_for`): a heavy or fast bike brakes hard on them;
- where a very steep climb follows a descent of about the same height (`DIP_GAP_M`,
  `DIP_SHARE`), the descent and the low stretch between them are excluded with the climb, so
  the router is asked to stay high rather than climb the next street up the same hill;
- where the stretch is in the first or last WALK_END_M of the trip, a way round that sets
  off or arrives up to WALK_END_M from the route's own end is taken as the same trip, with
  the walk between priced at a walking pace (`walk_price`); the answer's walk-in
  (`routing.walk_in`) then walks the rider the rest of the way.

Round 8 (the r7 panel of 2026-12-11, Cargo findings 1 and 2):

- every route a round refuses is on the answer with the test that refused it and both
  routes' figures (`refusal`, `info["refused"]`): two rounds of fixes were written without
  knowing which test refused;
- a way round with fewer very steep metres that loses on the score or as busier, and rides
  red junctions the plan's route does not, is asked once more with those left out too
  (`red_crossings.exclude_both`, the one helper the red pass's ice ask uses): the plan's
  route may have come from the router's alternates, so nothing in the round's ask kept the
  router off the red its own first route crosses (Wheaton to Rockville, dry);
- where a stretch within WALK_END_M of an end is still on the route, that end is asked once
  more as anywhere within WALK_END_M of the point (`walk_end_request`), the walk priced as
  above, and taken only where the walk does not itself climb the hill (`walk_is_gentle`);
- what is left is said to the rider (`info["left"]`, the app's route notes).

Round 9 (the r8 panel of 2026-12-11, Cargo 1: Meridian Hill's 850 ft (258 m) at 11% still
ridden with a way round of no very steep metre and no red, 364 ft shorter, refused on
"score", and with ice likely as "busier"):

- on Cargo Bike without assist (`pushes`) a very steep climb the rider cannot hold is priced
  as pushed in the round's comparison (`push_s`, `routemaker.hill_cost.push_extra_s`: the
  hill model's own pushing price, at the share of the pitch that is past the rider), on
  both routes by their own metres;
- "busier" is weighed against that price in place of the veto (`push_buys`): a way round
  may be busier by what the pushing it saves is worth, a metre of flat riding for a metre
  of LTS 3 at the worth rule's ratio (`refine.worth_ratio`);
- the walk-end ask keeps off the red junction the "steep_and_red" ask left out, whether or
  not that ask was taken (it rode back across the red and lost on the score every time);
- the route taken is on the answer with both routes' figures too (`info["took"]`).
"""

from __future__ import annotations

import logging

from routemaker import hill_cost, steep_grades

from . import red_crossings, refine, routing

logger = logging.getLogger(__name__)

# The hills slider at or below which the round runs: where Cargo, Novice and Bikeshare's
# classic bike start (-60), and Group Ride (-50) and Tandem (-40). Our default, unmeasured (the
# reviewer's line). A Mass Ride is left out by the plan (`routing.plan`).
STRONG_AVOID = -40
# The rounds of it (a hill is often climbed as steeply by the next street over, so a way round
# not taken has its own climbs excluded in the next round), and the points one round excludes:
# our defaults, unmeasured.
ROUNDS = 3
POINTS_PER_ROUND = 30
# The clearance the round keeps from the route's ends and stops (metres), in place of the
# search's `refine.ENDPOINT_CLEARANCE_M` (500 m): a destination on a hill is the common case,
# and it can be reached from its other side (residual review 2026-12-10, A finding 4: an 11%
# climb over the last 258 m of Woodley Park to Meridian Hill was never asked round). The
# router must still be able to leave and arrive. Our default, unmeasured.
END_CLEARANCE_M = 50.0
# How far (metres) a way round's first and last points may sit from the original route's.
# Points excluded END_CLEARANCE_M from an end can move where the router snaps that end, and a
# way round that sets off or arrives somewhere else is not this trip's (the fix review of
# #1619). Our default, unmeasured.
SAME_END_M = 30.0
# A descent's grade from which the round looks round it, on a ride type warned of descents:
# above the 8% marker, as a descent is a smaller harm than a climb of the same grade (the
# r5 Cargo reviewer's figure, for the owner to confirm). Our default, unmeasured.
DESCENT_MIN_GRADE = 0.10
# A very steep climb that follows a descent ending at most DIP_GAP_M before it, which dropped
# at least DIP_SHARE of the climb's rise, climbs back height the route gave away: the descent
# and the low stretch are excluded with it (Woodley Park to Meridian Hill: 7% down 19th St,
# 1.2 km of T St, 11% up 15th St). Our defaults, unmeasured.
DIP_GAP_M = 1500.0
DIP_SHARE = 0.5
# How far (metres) a way round may set off or arrive from the route's own end where the
# stretch it goes round is within that distance of the end: about two city blocks, walked.
# Under `routing.WALK_IN_MAX_M`, so the answer's walk-in reaches the point. Our default,
# unmeasured.
WALK_END_M = 300.0


# The ride types whose very steep climbs are priced as pushed where the rider cannot hold them
# (`push_s`): Cargo Bike, with cargo or passengers, a heavy bike with one rider. Which ride
# types is our default, unmeasured; Tandem (two riders' power, which the hill model does not
# read) and the lighter types are left as they were.
PUSHED_PRESETS = frozenset({"cargo"})


def pushes(preset: str) -> bool:
    """Whether the ride type's very steep climbs are priced as pushed (PUSHED_PRESETS)."""
    return preset in PUSHED_PRESETS


def directions_for(preset: str, hills: int) -> frozenset[str]:
    """The directions a plan's very steep stretches are looked round in: climbs where the
    hills slider is well toward avoid (`applies`), descents on a ride type warned of them
    (`steep_grades.warned_directions`) at any hills setting; empty where neither."""
    found = set()
    if applies(hills):
        found.add(steep_grades.UP)
    if steep_grades.DOWN in steep_grades.warned_directions(preset):
        found.add(steep_grades.DOWN)
    return frozenset(found)


def applies(hills: int) -> bool:
    """Whether a plan at this hills setting looks for a way round a very steep climb."""
    return hills <= STRONG_AVOID


UP_ONLY = frozenset({steep_grades.UP})


def very_steep_climbs(
    trip: dict, directions: frozenset[str] = UP_ONLY
) -> list[steep_grades.Stretch]:
    """The very steep stretches the trip rides in `directions` (climbs by default), in the
    order ridden: a descent only from DESCENT_MIN_GRADE, by the shown whole percent."""
    found = steep_grades.stretches(routing.grade_profile(trip), directions)
    return [
        s
        for s in found
        if s.level == steep_grades.LEVEL_VERY_STEEP
        and (
            s.direction == steep_grades.UP or round(s.grade * 100) >= round(DESCENT_MIN_GRADE * 100)
        )
    ]


def climb_m(trip: dict, directions: frozenset[str] = UP_ONLY) -> float:
    """Metres of very steep stretch on the trip in `directions` (climb by default)."""
    return sum(s.length_m for s in very_steep_climbs(trip, directions))


def _ends(of: dict) -> tuple[tuple[float, float], tuple[float, float]]:
    legs = of["legs"]
    return (
        routing.decode_polyline6(legs[0]["shape"])[0],
        routing.decode_polyline6(legs[-1]["shape"])[-1],
    )


def same_ends(trip: dict, again: dict) -> bool:
    """Whether `again` sets off and arrives within SAME_END_M of where `trip` does."""
    return all(
        routing.haversine_lonlat(a, b) <= SAME_END_M
        for a, b in zip(_ends(trip), _ends(again), strict=True)
    )


def walked_ends(trip: dict, again: dict, stretches: list[steep_grades.Stretch]) -> float | None:
    """The metres `again`'s ends lie from `trip`'s, summed, where it is this trip's way round
    `stretches` with a short walk at an end: each end within SAME_END_M of `trip`'s, or
    within WALK_END_M where one of `stretches` lies within WALK_END_M of that end of `trip`.
    None where it is another trip."""
    length = float((trip.get("summary") or {}).get("length", 0.0)) * 1000.0
    near = (
        any(s.from_m <= WALK_END_M for s in stretches),
        any(s.to_m >= length - WALK_END_M for s in stretches),
    )
    walked = 0.0
    for (a, b), at_end in zip(zip(_ends(trip), _ends(again), strict=True), near, strict=True):
        gap = routing.haversine_lonlat(a, b)
        if gap <= SAME_END_M:
            continue
        if not at_end or gap > WALK_END_M:
            return None
        walked += gap
    return walked


def walk_price(walked_m: float, ctx: refine.Context) -> float:
    """What `walked_m` metres on foot add to a way round's score: the walk's time at the
    walk-in pace (`routing.WALK_IN_SPEED_KMH`) over the straight gap, as the score prices
    that time of quiet riding (`refine.Context.quiet_cost` a metre at the flat speed)."""
    if walked_m <= 0:
        return 0.0
    walk_ms = routing.WALK_IN_SPEED_KMH / 3.6
    return ctx.quiet_cost * walked_m * refine.flat_speed_ms(ctx.costing) / walk_ms


def push_s(of: dict, ctx: refine.Context, pushed: bool) -> float:
    """What the trip's very steep climbs cost pushed over what the score already charges
    them ridden, seconds of flat riding (`hill_cost.push_extra_s` of each, at the rider's
    weight, flat speed and hills slider): 0 on a ride type that is not priced as pushed
    (`pushes`), with an electric assist, and where the rider can hold every pitch."""
    if not pushed or ctx.assist_w > 0:
        return 0.0
    flat_ms = refine.flat_speed_ms(ctx.costing)
    return sum(
        hill_cost.push_extra_s(s.length_m, s.grade, ctx.mass_kg, flat_ms, ctx.hills)
        for s in very_steep_climbs(of)
    )


def busier_m(found: refine.Analysis, best: refine.Analysis, ctx: refine.Context) -> float:
    """How much busier a way round is than the route kept, metres of LTS 3, as the level
    rounds' guard counts a route (`refine.level_round_sides`' first side, read of each: the
    rated exposure, a plan's snow, each Avoid-rated and red junction at its cost). The whole
    difference, with none of that guard's allowance: it is a price here, not a test."""

    def of(read: refine.Analysis) -> float:
        return refine.level_round_sides(read, read, ctx)[0]

    return of(found) - of(best)


def push_buys(saved_s: float, busier: float, ctx: refine.Context) -> bool:
    """Whether the pushing a way round saves (`saved_s`, seconds of flat riding) is worth
    the busier road it rides (`busier_m`): the seconds as flat metres at the rider's speed,
    against the worth rule's metres for each metre of LTS 3 (`refine.worth_ratio`: one for
    one below the top of the slider). No number of its own."""
    if saved_s <= 0:
        return False
    return saved_s * refine.flat_speed_ms(ctx.costing) >= refine.worth_ratio(ctx) * busier


def _height_at(profile: list[tuple[float, float | None]], m: float) -> float | None:
    """The profile's height at `m` metres along (the nearest sample with one)."""
    known = [(abs(at - m), h) for at, h in profile if h is not None]
    return min(known)[1] if known else None


def dip_before(trip: dict, climb: steep_grades.Stretch) -> tuple[float, float] | None:
    """Where a very steep climb climbs back height the route gave away just before it:
    (from, to) metres along, from the start of the last steep descent ending DIP_GAP_M or
    less before the climb to the climb's top, where that descent's start is at least
    DIP_SHARE of the climb's rise above the low point; None where there is none."""
    if climb.direction != steep_grades.UP:
        return None
    profile = routing.grade_profile(trip)
    downs = [
        s
        for s in steep_grades.stretches(profile, frozenset({steep_grades.DOWN}))
        if s.to_m <= climb.from_m and climb.from_m - s.to_m <= DIP_GAP_M
    ]
    if not downs:
        return None
    down = downs[-1]
    top, low, high = (_height_at(profile, m) for m in (down.from_m, climb.from_m, climb.to_m))
    if top is None or low is None or high is None or high <= low:
        return None
    if top - low < DIP_SHARE * (high - low):
        return None
    return down.from_m, climb.to_m


def exclusion_points(
    read: refine.Analysis,
    climbs: list[steep_grades.Stretch],
    dips: list[tuple[float, float] | None] | None = None,
) -> list[tuple[float, float]]:
    """The middle of each traced edge on the climbs (the edge nearest a climb's middle where
    none is), END_CLEARANCE_M clear of the route's ends and stops; at most POINTS_PER_ROUND.
    `dips`: for each climb, where given, the wider stretch to exclude in its place
    (`dip_before`): the climb's own edges first, then the dip's."""
    marks = refine._marks(read)
    out: list[tuple[float, float]] = []
    for index, climb in enumerate(climbs):
        on = [m for m in marks if climb.from_m <= m[0] <= climb.to_m]
        if not on and marks:
            middle = (climb.from_m + climb.to_m) / 2
            on = [min(marks, key=lambda m: abs(m[0] - middle))]
        dip = dips[index] if dips and index < len(dips) else None
        if dip is not None:
            on += [m for m in marks if dip[0] <= m[0] < climb.from_m]
        for at, lon, lat, _metres in on:
            if (lon, lat) in out or not refine._clear_of_ends(
                at, read.length_m, read.via_m, END_CLEARANCE_M
            ):
                continue
            out.append((lon, lat))
            if len(out) >= POINTS_PER_ROUND:
                return out
    return out


def figures(
    read: refine.Analysis, of: dict, ctx: refine.Context, directions, walk_m=0.0, pushed=False
) -> dict:
    """A route's figures as a refusal gives them (`refusal`), so a retest can read why.
    `score_s` is the search's own score; `push_s` what its very steep climbs cost pushed
    over that (`push_s`, seconds of flat riding, which the comparison adds at
    `refine.QUIET_COST_FACTOR`)."""
    return {
        "push_s": round(push_s(of, ctx, pushed), 1),
        "length_m": round(read.length_m, 1),
        "very_steep_m": round(climb_m(of, directions), 1),
        "lts3_m": round(read.lts3_m, 1),
        "lts4_m": round(read.lts4_m, 1),
        "reds": refine.red_count(read),
        "score_s": round(read.score(ctx), 1),
        "walk_m": round(walk_m, 1),
    }


def refusal(
    again: dict,
    found: refine.Analysis,
    walk_s: float,
    best_trip: dict,
    best: refine.Analysis,
    best_walk: float,
    ctx: refine.Context,
    keeps,
    directions: frozenset[str],
    pushed: bool = False,
    searched: tuple[dict, refine.Analysis] | None = None,
) -> str | None:
    """Which test refuses a way round (`again`, read as `found`, its walked ends priced
    `walk_s`) in place of the route kept so far; None where it is taken. In the order they
    are made: `not_fewer` (no fewer very steep metres), `score` (not better on the search's
    own score by `refine.IMPROVEMENT_EPS_S`, the walk priced, and with `pushed` each route's
    pushed pitches, `push_s`), `busier`, `ceiling` or `loop` (`refine.level_round_refusal`;
    not `busier` where the pushing saved is worth it, `push_buys`), `keeps` (the plan's
    further test, `refine.level_round_keeps`).

    `searched`: the route `keeps` reads the way round against (the plan's route as the round
    was given it) and its reading. `keeps` makes the same guard against that route, so its
    "busier" is priced against the pushing saved too (`guard`): else the veto stood, as
    "keeps", on every plan whose route was not the plan's own request answered (a stop's
    fewer repeats, a loop's way back, the calm search's detour). `keeps` is that guard
    and nothing else (`refine.level_round_keeps`), so where the guard read here against the
    searched route is "busier" and bought, its refusal is taken to be that one."""
    if climb_m(again, directions) >= climb_m(best_trip, directions):
        return "not_fewer"
    mine, theirs = push_s(again, ctx, pushed), push_s(best_trip, ctx, pushed)
    if (
        found.score(ctx) + walk_s + refine.QUIET_COST_FACTOR * mine
        >= best.score(ctx)
        + best_walk
        + refine.QUIET_COST_FACTOR * theirs
        - refine.IMPROVEMENT_EPS_S
    ):
        return "score"
    held, _bought = guard(found, mine, best, theirs, ctx)
    if held is not None:
        return held
    if keeps is not None and not keeps(again):
        if searched is None:
            return "keeps"
        # Refused by the further test: taken all the same only where that test's own
        # refusal is "busier" and the pushing saved over the searched route buys it.
        held, bought = guard(found, mine, searched[1], push_s(searched[0], ctx, pushed), ctx)
        if held is not None or not bought:
            return "keeps"
    return None


def guard(
    found: refine.Analysis,
    found_push_s: float,
    against: refine.Analysis,
    against_push_s: float,
    ctx: refine.Context,
) -> tuple[str | None, bool]:
    """The level rounds' guard (`refine.level_round_refusal`) between a way round and the
    route it would replace, with "busier" a price where pushing is saved (`push_buys`, each
    route's `push_s` given): what refuses the way round (`busier`, `ceiling`, `loop`, or
    None), and whether a "busier" was bought by the pushing saved. Bought, the rest of the
    guard still reads the route."""
    held = refine.level_round_refusal(found, against, ctx)
    if held != "busier" or not push_buys(
        against_push_s - found_push_s, busier_m(found, against, ctx), ctx
    ):
        return held, False
    if refine.too_long(found.length_m, ctx, found) and not refine.too_long(
        against.length_m, ctx, against
    ):
        return "ceiling", True
    return ("loop" if refine.loop_refused(found, ctx) else None), True


def near_ends(trip: dict, stretches: list[steep_grades.Stretch]) -> tuple[bool, bool]:
    """Whether one of `stretches` lies within WALK_END_M of the trip's start, and of its end."""
    length = float((trip.get("summary") or {}).get("length", 0.0)) * 1000.0
    return (
        any(s.from_m <= WALK_END_M for s in stretches),
        any(s.to_m >= length - WALK_END_M for s in stretches),
    )


def walk_end_request(request: dict, near: tuple[bool, bool]) -> dict:
    """`request` with the end a very steep stretch is near (`near_ends`) matched to every way
    within WALK_END_M of the point, the router taking the one its route costs least to
    (Valhalla's location `radius`, as `routing.STOP_RADIUS_M` is read): the ask for a route
    that stops a short walk from the point, by another side of the hill. Stops between keep
    their own match."""
    locations = [dict(place) for place in request.get("locations") or []]
    if len(locations) >= 2:
        for index, at in ((0, near[0]), (-1, near[1])):
            if at:
                locations[index]["radius"] = int(WALK_END_M)
    return {**request, "locations": locations}


def _end_heights(of: dict) -> tuple[float | None, float | None]:
    """The trip's heights where it sets off and where it arrives; None where not sampled."""
    profile = routing.grade_profile(of)
    known = [h for _at, h in profile if h is not None]
    return (known[0], known[-1]) if known else (None, None)


def walk_is_gentle(trip: dict, again: dict) -> bool:
    """Whether the walk a way round leaves at its ends is not itself the climb: at each end
    `again` moved, the walk (from the point to where the ride sets off, or from where it
    arrives to the point) rises no more than a grade of `steep_grades.STEEP` (5%, the line
    the map marks a grade from) over the gap between them. So a route that stops at the foot
    of an 11% street and leaves the rider to push a loaded bike up it is not a way round;
    one that arrives level with the point, or above it and walks down, is. No new number.
    True where the heights are not known (the walk is still priced)."""
    ends = zip(_ends(trip), _ends(again), strict=True)
    heights = zip(_end_heights(trip), _end_heights(again), strict=True)
    for index, ((a, b), (mine, theirs)) in enumerate(zip(ends, heights, strict=True)):
        gap = routing.haversine_lonlat(a, b)
        if gap <= SAME_END_M or mine is None or theirs is None:
            continue
        # Setting off, the walk goes from the point up to the ride; arriving, from the ride.
        rise = theirs - mine if index == 0 else mine - theirs
        if rise > steep_grades.STEEP * gap:
            return False
    return True


def left_of(trip: dict, directions: frozenset[str]) -> dict | None:
    """The steepest very steep stretch still on the route, for the rider's note: its metres,
    its steepest grade as a whole percent and its direction; None where there is none."""
    found = very_steep_climbs(trip, directions)
    if not found:
        return None
    worst = max(found, key=lambda s: (round(s.grade * 100), s.length_m))
    return {
        "from_m": round(worst.from_m),
        "to_m": round(worst.to_m),
        "direction": worst.direction,
        "grade_pct": round(worst.grade * 100),
    }


def settle(
    trip: dict,
    ctx: refine.Context,
    keeps=None,
    directions: frozenset[str] = UP_ONLY,
    pushed: bool = False,
) -> tuple[dict, dict]:
    """The route a hill-avoiding plan answers with a way round its very steep climbs looked
    for, and what was done (logged, and `steep_round` on the answer). `keeps`: as for the
    level rounds (`refine.level_round_keeps`), a further test a round's route must pass where
    `trip` is not the plan's own request answered. `directions`: the very steep stretches
    looked round (`directions_for`); climbs by default. `pushed`: the ride type's very steep
    climbs are priced as pushed where the rider cannot hold them (`pushes`, `push_s`).

    `info["refused"]`: each route asked for and not taken, with the test that refused it
    (`refusal`, or `ends` where it set off or arrived somewhere else, `walk_climbs` where
    the walk it left was the hill) and both routes' figures; on `busier`, `busier_m` and
    `push_saved_m` too, the two figures that were weighed (`push_buys`). `info["took"]`: the
    ask taken last, with the figures of the route it replaced and its own. `info["also_red"]`,
    `info["walk_end"]`: "asked" or "taken" where the second ask of each kind was made (once
    a plan each, inside the late deadline, so at most ROUNDS + 2 router calls). `info["left"]`:
    the steepest very steep stretch still on the route answered (`left_of`).

    Round 10 (the r9 panel, Cargo 1: carrying cargo, Woodley Park to Meridian Hill, the round
    stopped after one ask). Where the "steep_and_red" ask is refused and its route still
    climbs a very steep stretch, the next round looks round that route, the red junction kept
    out as that ask had it: until then the next round looked at the first way round, which
    has no very steep stretch, found nothing to exclude and stopped, so the way round the
    passenger plans take was never asked. No router call is added: the rounds were already
    allowed (ROUNDS). `info["looked_round"]`: "steep_and_red" where that happened.
    `info["stopped"]`: why the rounds ended before ROUNDS (`taken`, `last_ask_has_none`,
    `no_new_point`, `ends`, the ask's own `no_way_round` or `untraced`); null where all
    ROUNDS were asked."""
    info: dict = {
        "very_steep_m": 0.0,
        "rounds": 0,
        "taken": False,
        "limited": None,
        "refused": [],
        "also_red": None,
        "walk_end": None,
        "left": None,
        "took": None,
        "stopped": None,
        "looked_round": None,
    }
    deadline = refine.late_deadline(ctx)
    best_trip = trip
    # The points asked out so far, and those the route taken was asked without.
    asked: list[dict] = []
    kept: list[dict] = []
    # From the trip's own elevations, before anything is asked: most routes have none.
    info["very_steep_m"] = round(climb_m(trip, directions), 1)
    if not info["very_steep_m"]:
        return trip, info
    # The plan's own stretches: a way round may end a short walk from the route's end only
    # where one of them is near that end (`walked_ends`).
    own_stretches = very_steep_climbs(trip, directions)
    # What the way round taken walks at its ends, priced into its score (`walk_price`).
    best_walk = 0.0
    try:
        best = refine.analyse(trip, ctx, deadline)
        if best is None:
            info["limited"] = "untraced"
            return trip, info
        # The route the plan's further test (`keeps`) reads a way round against.
        searched = (trip, best)
        base = {k: v for k, v in ctx.request.items() if k != "alternates"}

        def ask(request: dict, more: list[dict]):
            """One ask without `asked` and `more`: the trip and its reading, or (None, why)."""
            excludes = [
                *(base.get("exclude_locations") or []),
                *(ctx.level_excludes or []),
                *asked,
                *more,
            ]
            try:
                answer, _timed_out = routing._route(
                    ctx.variant, {**request, "exclude_locations": excludes}, deadline
                )
            except routing.RouterRefused:
                return None, "no_way_round"
            again = answer.get("trip") or {}
            found = refine.analyse(again, ctx, deadline) if again.get("legs") else None
            return (again, found) if found is not None else (None, "untraced")

        def judge(again: dict, found: refine.Analysis, how: str, gentle: bool = False) -> bool:
            """Takes `again` where no test refuses it; a refusal goes on the answer."""
            nonlocal best, best_trip, best_walk, kept
            walked = walked_ends(trip, again, own_stretches)
            walk_s = walk_price(walked or 0.0, ctx)
            if walked is None:
                why = "ends"
            elif gentle and not walk_is_gentle(trip, again):
                why = "walk_climbs"
            else:
                why = refusal(
                    again,
                    found,
                    walk_s,
                    best_trip,
                    best,
                    best_walk,
                    ctx,
                    keeps,
                    directions,
                    pushed,
                    searched,
                )
            sides = {
                "kept": figures(best, best_trip, ctx, directions, pushed=pushed),
                "way_round": figures(found, again, ctx, directions, walked or 0.0, pushed),
            }
            if why is not None:
                weighed = {}
                if why == "busier":
                    saved = sides["kept"]["push_s"] - sides["way_round"]["push_s"]
                    weighed = {
                        "busier_m": round(busier_m(found, best, ctx), 1),
                        "push_saved_m": round(saved * refine.flat_speed_ms(ctx.costing), 1),
                    }
                info["refused"].append({"ask": how, "reason": why, **sides, **weighed})
                return False
            info["took"] = {"ask": how, "replaced": sides["kept"], "taken": sides["way_round"]}
            best, best_trip, best_walk = found, again, walk_s
            kept = list(asked)
            info["taken"] = True
            info["limited"] = None
            return True

        # The route whose climbs the next round excludes: the best so far, or a way round that
        # was not taken because it climbs the same hill by the next street.
        look, look_trip = best, trip
        # The red junctions the "steep_and_red" ask left out, kept out of the walk-end ask
        # too where that ask was not taken (where it was, they are in `asked`).
        red_out: list[dict] = []
        for _round in range(ROUNDS):
            climbs = very_steep_climbs(look_trip, directions)
            if not climbs:
                # Nothing more to look round: the route asked last has no very steep
                # stretch (taken, or refused on another test: `refused` says which).
                info["stopped"] = "taken" if info["taken"] else "last_ask_has_none"
                break
            routing.check_cancel(poll=False)
            dips = [dip_before(look_trip, climb) for climb in climbs]
            more = [
                point
                for point in ({"lon": x, "lat": y} for x, y in exclusion_points(look, climbs, dips))
                if point not in asked
            ]
            if not more:
                info["limited"] = info["limited"] or "no_way_round"
                info["stopped"] = "no_new_point"
                break
            info["rounds"] += 1
            asked.extend(more)
            again, found = ask(base, [])
            if again is None:
                info["limited"] = info["limited"] or found
                info["stopped"] = found
                break
            if walked_ends(trip, again, own_stretches) is None:
                # The excluded points moved an end, and not to a short walk from a stretch
                # near it: not a way round for this trip, and nothing to look round from.
                judge(again, found, "steep")
                info["limited"] = info["limited"] or "no_way_round"
                info["stopped"] = "ends"
                break
            if not judge(again, found, "steep"):
                if not info["taken"]:
                    info["limited"] = "no_way_round"
                # Refused on the score or as busier with a red junction the kept route does
                # not ride: once more with that left out too (`red_crossings.exclude_both`).
                why = info["refused"][-1]["reason"]
                both = (
                    red_crossings.exclude_both(found, best, descents=False)
                    if info["also_red"] is None and why in ("score", "busier")
                    else []
                )
                if both:
                    info["also_red"] = "asked"
                    second, second_read = ask(base, both)
                    if second is not None and judge(second, second_read, "steep_and_red"):
                        info["also_red"] = "taken"
                        # Kept out of the later asks too, as the steep points are (else
                        # the next round's ask rides back across that red).
                        asked.extend(both)
                        kept = list(asked)
                        again, found = second, second_read
                    else:
                        red_out = both
                        if second is not None and very_steep_climbs(second, directions):
                            # Refused, and it still climbs: the way round without the red
                            # is the route that climbs the hill by the next street, so the
                            # next round looks round it, with the red kept out as that ask
                            # had it (round 10: the round stopped here after one ask).
                            asked.extend(both)
                            again, found = second, second_read
                            info["looked_round"] = "steep_and_red"
            look, look_trip = found, again
        # A stretch near an end still on the route: that end asked once as anywhere within a
        # short walk of the point (`walk_end_request`).
        near = near_ends(trip, own_stretches)
        if any(near) and not info["taken"]:
            routing.check_cancel(poll=False)
            info["walk_end"] = "asked"
            again, found = ask(walk_end_request(base, near), red_out)
            if again is not None and judge(again, found, "walk_end", gentle=True):
                info["walk_end"] = "taken"
                # Kept out of the later passes' asks with the steep points.
                kept = [*asked, *red_out]
    except routing.PlanCancelled:
        # A newer plan replaced this one: the plan ends here.
        raise
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["limited"] = "time"
    except Exception:  # noqa: BLE001 - a plan is answered without the round
        logger.warning("the steep round could not run", exc_info=True)
        info["limited"] = "error"
    if info["taken"]:
        info["very_steep_m"] = round(climb_m(best_trip, directions), 1)
        # The later ways round (the red pass, the Avoid-junction pass) keep off them too.
        ctx.level_excludes.extend(kept)
    info["left"] = left_of(best_trip, directions)
    return best_trip, info
