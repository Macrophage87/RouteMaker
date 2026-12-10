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


def applies(hills: int) -> bool:
    """Whether a plan at this hills setting looks for a way round a very steep climb."""
    return hills <= STRONG_AVOID


def very_steep_climbs(trip: dict) -> list[steep_grades.Stretch]:
    """The very steep stretches the trip climbs, in the order ridden."""
    found = steep_grades.stretches(routing.grade_profile(trip), frozenset({steep_grades.UP}))
    return [s for s in found if s.level == steep_grades.LEVEL_VERY_STEEP]


def climb_m(trip: dict) -> float:
    """Metres of very steep climb on the trip."""
    return sum(s.length_m for s in very_steep_climbs(trip))


def same_ends(trip: dict, again: dict) -> bool:
    """Whether `again` sets off and arrives within SAME_END_M of where `trip` does."""

    def ends(of: dict) -> tuple[tuple[float, float], tuple[float, float]]:
        legs = of["legs"]
        return (
            routing.decode_polyline6(legs[0]["shape"])[0],
            routing.decode_polyline6(legs[-1]["shape"])[-1],
        )

    return all(
        routing.haversine_lonlat(a, b) <= SAME_END_M
        for a, b in zip(ends(trip), ends(again), strict=True)
    )


def exclusion_points(
    read: refine.Analysis, climbs: list[steep_grades.Stretch]
) -> list[tuple[float, float]]:
    """The middle of each traced edge on the climbs (the edge nearest a climb's middle where
    none is), END_CLEARANCE_M clear of the route's ends and stops; at most POINTS_PER_ROUND."""
    marks = refine._marks(read)
    out: list[tuple[float, float]] = []
    for climb in climbs:
        on = [m for m in marks if climb.from_m <= m[0] <= climb.to_m]
        if not on and marks:
            middle = (climb.from_m + climb.to_m) / 2
            on = [min(marks, key=lambda m: abs(m[0] - middle))]
        for at, lon, lat, _metres in on:
            if (lon, lat) in out or not refine._clear_of_ends(
                at, read.length_m, read.via_m, END_CLEARANCE_M
            ):
                continue
            out.append((lon, lat))
            if len(out) >= POINTS_PER_ROUND:
                return out
    return out


def settle(trip: dict, ctx: refine.Context, keeps=None) -> tuple[dict, dict]:
    """The route a hill-avoiding plan answers with a way round its very steep climbs looked
    for, and what was done (logged, and `steep_round` on the answer). `keeps`: as for the
    level rounds (`refine.level_round_keeps`), a further test a round's route must pass where
    `trip` is not the plan's own request answered."""
    info: dict = {"very_steep_m": 0.0, "rounds": 0, "taken": False, "limited": None}
    deadline = refine.late_deadline(ctx)
    best_trip = trip
    # The points asked out so far, and those the route taken was asked without.
    asked: list[dict] = []
    kept: list[dict] = []
    # From the trip's own elevations, before anything is asked: most routes have none.
    info["very_steep_m"] = round(climb_m(trip), 1)
    if not info["very_steep_m"]:
        return trip, info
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
            climbs = very_steep_climbs(look_trip)
            if not climbs:
                break
            routing.check_cancel(poll=False)
            more = [
                point
                for point in ({"lon": x, "lat": y} for x, y in exclusion_points(look, climbs))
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
            if not same_ends(trip, again):
                # The excluded points moved an end: not a way round for this trip, and
                # nothing to look round from.
                info["limited"] = info["limited"] or "no_way_round"
                break
            if (
                climb_m(again) < climb_m(best_trip)
                and found.score(ctx) < best.score(ctx) - refine.IMPROVEMENT_EPS_S
                and refine.level_round_kept(found, best, ctx)
                and (keeps is None or keeps(again))
            ):
                best, best_trip = found, again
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
        info["very_steep_m"] = round(climb_m(best_trip), 1)
        # The later ways round (the red pass, the Avoid-junction pass) keep off them too.
        ctx.level_excludes.extend(kept)
    return best_trip, info
