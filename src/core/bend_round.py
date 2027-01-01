"""A way round a route's sharpest bends, where the rider weighs them ("Sharp bends",
`routing.Dials.bend_weight`; Stephen, 2027-01-01).

The router prices no bend, so the ranking alone could only choose among routes it happened to
find. Where a route loses enough time slowing (ASK_FROM_S), the plan's own request is asked once
more with its worst bends excluded (`exclude_locations`), as the winding-trail round asks round a
winding trail (`core.winding_round`, whose point count and clearance it uses). That round's own
loop is not used: it prices whole ways at an LTS level, and a bend is a place with a time.

Traffic comes first: the way round must score better with its bends counted, and may not add
LTS 3, 4 or Avoid, a harder junction or a private drive, nor fail the level rounds' guard
(`refine.level_round_refusal`).
"""

from __future__ import annotations

import logging

from routemaker.geo import Point, haversine

from . import fit_round, refine, routing
from .winding_round import CLEARANCE_M, POINTS_PER_ROUND

logger = logging.getLogger(__name__)

# The least a route's bends must count for, in the rider's weighed seconds, to be worth a router
# call, and the least one bend must lose to be asked round. Our defaults, not measured.
ASK_FROM_S = 10.0
BEND_FROM_S = 0.5


def exclusion_points(found: list[refine.Bend], points: list) -> list[tuple[float, float]]:
    """The bends losing most, worst first, clear of the plan's own points by CLEARANCE_M."""
    worst = sorted((b for b in found if b.lost_s >= BEND_FROM_S), key=lambda b: -b.lost_s)
    return [
        (b.lon, b.lat)
        for b in worst
        if all(haversine(Point(b.lon, b.lat), Point(p[0], p[1])) >= CLEARANCE_M for p in points)
    ][:POINTS_PER_ROUND]


def refusal(found: refine.Analysis, read: refine.Analysis, ctx: refine.Context) -> str | None:
    """Why the way round does not replace the plan's route, or None where it does."""
    # The bends are priced here, not in `score`: only behind the traffic tests below.
    gain = read.score(ctx) - found.score(ctx)
    gain += refine.QUIET_COST_FACTOR * (refine.bend_s(read, ctx) - refine.bend_s(found, ctx))
    if gain <= refine.IMPROVEMENT_EPS_S:
        return "score"
    # Real LTS 4, 4.5 and Avoid, to a trace's rounding: none is taken on for a bend.
    if found.real_lts4_m > read.real_lts4_m + refine.LTS4_SLACK_M:
        return "lts4"
    if found.avoid_m > read.avoid_m + refine.LTS4_SLACK_M:
        return "avoid"
    # LTS 3 and up, and the junctions drawn orange or red. The level rounds' guard below allows a
    # little more of them; a bend is not worth any. LTS 2 is calm, and weighs in the score.
    busy_m = found.lts3_m + found.orange_m + found.top_m
    if found.top_m > read.top_m + refine.LTS4_SLACK_M or (
        busy_m > read.lts3_m + read.orange_m + read.top_m + refine.LTS4_SLACK_M
    ):
        return "busier"
    # At the calmest setting the search's own order decides, not the score.
    if ctx.maxcalm and refine.calmer(read, found, ctx):
        return "busier"
    if fit_round.brings_drive(found, read, ctx):
        return "through"
    return refine.level_round_refusal(found, read, ctx)


def settle(trip: dict, ctx: refine.Context, keeps=None) -> tuple[dict, dict]:
    """The route answered, and what was done (`bends` on the answer): the seconds the route
    loses slowing for bends, whether the router was asked round them, and why its route was
    not taken (`refused`; `searched` where `keeps`, `refine.level_round_keeps`, refused it)."""
    info: dict = {
        "lost_s": None, "asked": False, "taken": False, "refused": None, "limited": None,
    }  # fmt: skip
    deadline = refine.late_deadline(ctx)
    try:
        read = refine.analyse(trip, ctx, deadline)
        if read is None:
            info["limited"] = "untraced"
            return trip, info
        info["lost_s"] = round(read.bend_lost_s, 1)
        if refine.bend_s(read, ctx) < ASK_FROM_S:
            return trip, info
        more = [{"lon": x, "lat": y} for x, y in exclusion_points(read.bends, ctx.points)]
        if not more:
            return trip, info
        base = {k: v for k, v in ctx.request.items() if k != "alternates"}
        excludes = [*(base.get("exclude_locations") or []), *(ctx.level_excludes or []), *more]
        info["asked"] = True
        answer, _timed_out = routing._route(
            ctx.variant, {**base, "exclude_locations": excludes}, deadline
        )
        again = answer.get("trip") or {}
        found = refine.analyse(again, ctx, deadline) if again.get("legs") else None
        if found is None:
            info["limited"] = "untraced"
            return trip, info
        info["refused"] = refusal(found, read, ctx)
        if info["refused"] is None and keeps is not None and not keeps(again):
            info["refused"] = "searched"
        if info["refused"] is None:
            info.update(taken=True, lost_s=round(found.bend_lost_s, 1))
            # The passes after this one keep off them too.
            ctx.level_excludes.extend(more)
            return again, info
    except routing.PlanCancelled:
        # A newer plan replaced this one (a DeadlineExceeded too): the plan ends here.
        raise
    except routing.RouterRefused:
        info["limited"] = "no_way_round"
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["limited"] = "time"
    except Exception:  # noqa: BLE001 - a plan is answered without the round
        logger.warning("the bend round could not run", exc_info=True)
        info["limited"] = "table"
    return trip, info
