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
"""

from __future__ import annotations

import logging

from routemaker import steep_grades

from . import refine, routing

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


def settle(
    trip: dict, ctx: refine.Context, keeps=None, directions: frozenset[str] = UP_ONLY
) -> tuple[dict, dict]:
    """The route a hill-avoiding plan answers with a way round its very steep climbs looked
    for, and what was done (logged, and `steep_round` on the answer). `keeps`: as for the
    level rounds (`refine.level_round_keeps`), a further test a round's route must pass where
    `trip` is not the plan's own request answered. `directions`: the very steep stretches
    looked round (`directions_for`); climbs by default."""
    info: dict = {"very_steep_m": 0.0, "rounds": 0, "taken": False, "limited": None}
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
        base = {k: v for k, v in ctx.request.items() if k != "alternates"}
        # The route whose climbs the next round excludes: the best so far, or a way round that
        # was not taken because it climbs the same hill by the next street.
        look, look_trip = best, trip
        for _round in range(ROUNDS):
            climbs = very_steep_climbs(look_trip, directions)
            if not climbs:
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
                break
            info["rounds"] += 1
            asked.extend(more)
            excludes = [
                *(base.get("exclude_locations") or []),
                *(ctx.level_excludes or []),
                *asked,
            ]
            try:
                answer, _timed_out = routing._route(
                    ctx.variant, {**base, "exclude_locations": excludes}, deadline
                )
            except routing.RouterRefused:
                info["limited"] = info["limited"] or "no_way_round"
                break
            again = answer.get("trip") or {}
            found = refine.analyse(again, ctx, deadline) if again.get("legs") else None
            if found is None:
                info["limited"] = info["limited"] or "untraced"
                break
            walked = walked_ends(trip, again, own_stretches)
            if walked is None:
                # The excluded points moved an end, and not to a short walk from a stretch
                # near it: not a way round for this trip, and nothing to look round from.
                info["limited"] = info["limited"] or "no_way_round"
                break
            walk_s = walk_price(walked, ctx)
            if (
                climb_m(again, directions) < climb_m(best_trip, directions)
                and found.score(ctx) + walk_s
                < best.score(ctx) + best_walk - refine.IMPROVEMENT_EPS_S
                and refine.level_round_kept(found, best, ctx)
                and (keeps is None or keeps(again))
            ):
                best, best_trip, best_walk = found, again, walk_s
                kept = list(asked)
                info["taken"] = True
                info["limited"] = None
            elif not info["taken"]:
                info["limited"] = "no_way_round"
            look, look_trip = found, again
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
    return best_trip, info
