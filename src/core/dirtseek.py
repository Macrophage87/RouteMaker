"""Dirt seek: a candidate generator that goes looking for gravel and for mountain-bike trail.

Why. The route-fitness review of 2026-12-10 (04, findings 1 and 5): Gravel was Default with
unpaved allowed (a Reston to Vienna loop of 22.6 mi (36.4 km) with no unpaved mile, the Cross
County Trail between its ends), and Mountain Bike rode singletrack only where it was the
direct line (`core.mtb` ranks the router's own two or three routes, its near-ties on time).
Neither asked the router for a route through the dirt near the line, so neither ever saw one.

What it does, as the hill seek does for climbs (`core.hillseek`, whose corridor estimate,
pairing, through points and asking it uses as they are). From the segment table it reads the
ways of one kind in the distance budget's corridor round the straight line from the start to
the end:

- GRAVEL (the Gravel ride type): unpaved ways open to bicycles at LTS 1 or 2 - gravel roads,
  towpaths, natural-surface paths - and not the mountain-bike class;
- TRAIL (Mountain Bike): the mountain-bike class (`segment.mtb_only`) up to the rider's
  hardest level, an unrated one counting as `mtbmode.UNRATED_LEVEL`.

It joins them into networks (`trailseek.Network`) and takes up to two runs through each,
from the network's point nearest the start to its point nearest the end: the shortest way
inside it, and a long way round inside the budget (`runs`). A run is kept where a route
riding it fits the budget (`hillseek.estimate_m`, at the plan's own circuity,
`plan_circuity`), less those the router's own routes already ride or that add under
MIN_RUN_M of dirt to them. They are ranked as the plan will choose among their routes
(`gain_m`): the dirt a run adds, at what the ride type's choice counts a metre of it for
(CREDIT), less the metres its route is estimated to add to the router's own; a run whose
dirt is not worth its metres by that is not asked for (`dropped.not_worth`). The best two
runs together where that is worth more than the best alone, then each alone, best first,
are asked for as `through` points inside the run (`via_points`), at most
`hillseek.MAX_CANDIDATES` router calls.

This module only proposes and ranks. `core.routing.dirt_seek` reads the table, asks the
router and keeps the routes inside the budget; `choose` picks the Gravel route by its
unpaved share, and Mountain Bike's are ranked by its own rules (`mtbmode.better`).

Degrading. No table, a table without the columns or without the kind's partial index
(`index_ready`: the seek then costs nothing), a read that fails or runs out of time, no
dirt near the line, or a router that does not ride the way asked for (the off-road graph not
served: the through points snap to some other way): nothing is proposed or nothing is chosen,
and the plan is the router's own, as before. Nothing here needs a map rebuild.

The geometry is pure (no database, no router); `segments` reads the table and
`index_ready` the catalog, and nothing else here touches the database.
"""

from __future__ import annotations

import heapq
import math
import time
from collections.abc import Callable, Sequence

from django.db import connection

from pipeline.schema import (
    CALM_RUN_COLUMN,
    CAR_FREE_COLUMN,
    GRAVEL_INDEX_PREDICATE,
    MTB_LEVEL_COLUMN,
    MTB_ONLY_COLUMN,
    RIDE_INDEX_PREDICATE,
)
from routemaker import mtbmode

from . import hillseek, routing, segment_info, trailseek
from .hillseek import Climb, Seek
from .trailseek import Network, Plane

GRAVEL = "gravel"
TRAIL = "trail"

# The distance budget: a route through the dirt may be this many times the direct route's
# length. Gravel's 1.25 is the review's suggestion; Mountain Bike's 1.5 is what Mountain Goat
# gives a climb at the top of its dial (`presets.seek_distance_ratio(100)`): a mountain-bike
# ride is for the trail. Both our defaults, not measured.
BUDGET_RATIO = {GRAVEL: 1.25, TRAIL: 1.5}
# A run shorter than this is not worth a router call (metres). Our default, not measured.
MIN_RUN_M = 400.0
# How far from the straight line the table is read (metres): the corridor's half width,
# held between these so a short ride still looks beside itself and a long one does not read
# a county. Our defaults, not measured.
MIN_WIDTH_M = 500.0
MAX_WIDTH_M = 5_000.0
# The most segments one read returns. Our default, not measured.
MAX_SEGMENTS = 12_000
# The longest the table read may take (seconds), as the trail seek's
# (`trailseek.TABLE_TIMEOUT_S`, measured there).
TABLE_TIMEOUT_S = trailseek.TABLE_TIMEOUT_S
# A run is already ridden where this share of its metres lie within ON_RUN_M of one of the
# router's own routes (the hill seek's `RIDDEN_MIN`).
RIDDEN_SHARE = hillseek.RIDDEN_MIN
# On the run, not beside it (r7 panel 2026-12-11, Mountain Bike 2.1): the run and the route
# are drawn from the one map, so a route on the run lies on its line. It was the hill seek's
# `ON_CLIMB_M` (50 m), by which singletrack beside a path the router's route rides read as
# ridden (Wakefield: 22 m of singletrack dry, 1,906 m on the ice plan of the same loop, whose
# own way back is on streets). 15 m: our default, unmeasured; the retrace test's own match
# is 12 m (`hillseek.RETRACE_MATCH_M`).
ON_RUN_M = 15.0
# The run and the route are both read every this many metres along (`ridden_share`).
RIDDEN_STEP_M = hillseek.RETRACE_STEP_M
# Gravel's choice: a route is kept for its gravel only where it rides at least this much more
# unpaved than the router's own (metres), and at least this many more unpaved metres for each
# metre it is longer: never further out of the way than the gravel it finds. Our defaults,
# not measured.
MIN_MORE_M = 400.0
WORTH = 1.0
# The long way round aims at this share of the room the budget leaves past the short way,
# not all of it: the estimate is straight lines at an average circuity, and a run sized to
# the whole budget made a route over it about as often as not (round 3 review 2026-12-10,
# C 1: 27 router calls, 3 routes kept). Our default, not measured; the answer's
# `dirt_seek.dropped.over_budget` counts the routes that still came back too long.
LONG_WAY_SHARE = 0.8
# The partial index each kind's read needs (`query`, pipeline.schema's SEGMENT_INDEXES).
INDEX_OF = {GRAVEL: "segment_gravel_geom_idx", TRAIL: "segment_ride_geom_idx"}
# How long an answer to "is the index there?" is kept (seconds), as the table's columns are
# (`segment_info.COLUMN_RECHECK_S`): an index built in place (docs/OPERATIONS.md, "The gravel
# index") is found within this, without a restart.
INDEX_RECHECK_S = segment_info.COLUMN_RECHECK_S

# What a metre of dirt a run adds is worth in metres of a longer route, as each ride type's
# own choice among the routes counts it (`routing.dirt_choice`), so the seek asks for what
# that choice could keep. Gravel: 1 / WORTH (`choose`: a metre more unpaved for each metre
# longer). Mountain Bike: a trail metre counts TRAIL_WEIGHT of a road metre, less
# LEVEL_STEP x LEVEL_REACH at the rider's preferred level (`mtbmode.Reading.weighted_m`), so
# it pays for at most 1 - 0.4 = 0.6 of a metre; the table read carries no level, so every
# run is given the most its trail could count. Derived from those rules: no number of ours.
CREDIT = {
    GRAVEL: 1.0 / WORTH,
    TRAIL: 1.0 - (mtbmode.TRAIL_WEIGHT - mtbmode.LEVEL_STEP * mtbmode.LEVEL_REACH),
}

# What a long way round's name ends with (`runs`), after its network's short way's.
LONG = ":long"
# What a run cut back ends with (`cut_back`), after the run's own name.
CUT = ":cut"
# A route through one run that came back over the budget is asked again through the run cut
# back (residual panel 2026-12-11, Mountain Bike 1 and 2: `over_budget` routes were dropped,
# never asked again shorter), sized from what came back (r7 panel 2026-12-11, Mountain Bike
# 2.2: Schaeffer Farms, three answers over the budget, one of them a retry cut back by 1.5
# times the overshoot, a guess that a stacked network's winding outran): the run is kept in
# the proportion the budget's room bears to what the answer added, at LONG_WAY_SHARE of it
# (`keep_m`). A run may be cut back this many times, each from the answer before it; each
# takes the place of a proposal not yet asked, so the seek's calls stay MAX_ASKS. Our
# default (unmeasured).
MAX_CUTS = 2
# The router calls the seek makes in all, as the hill seek's (`hillseek.MAX_ASKS`): a route of
# no use is replaced by the next run, inside the seek's own time.
MAX_ASKS = hillseek.MAX_ASKS

LonLat = tuple[float, float]


def plan_circuity(route_m: float, span_m: float) -> float:
    """How much longer than the straight line this plan's routes run: the router's own route
    over the straight line between its ends, never under the hill seek's street-grid figure
    (`hillseek.CIRCUITY`, 1.2). Round 3 review 2026-12-10, C 1: the seek sized its runs at
    1.2 where the calm routes it was adding to rode 1.3 to 1.9 times the straight line, so
    a run that fitted the estimate made a route over the budget. Measured from the plan
    itself, so no number of ours."""
    if span_m <= 0:
        return hillseek.CIRCUITY
    return max(hillseek.CIRCUITY, route_m / span_m)


def width_m(span_m: float, budget_m: float, circuity: float = hillseek.CIRCUITY) -> float:
    """How far from the straight line a run can lie and still fit the budget (the corridor
    ellipse's half width, at `circuity`), held to MIN_WIDTH_M and MAX_WIDTH_M."""
    reach = budget_m / circuity
    half = 0.5 * math.sqrt(max(0.0, reach * reach - span_m * span_m))
    return min(MAX_WIDTH_M, max(MIN_WIDTH_M, half))


def _reach(network: Network, source, cap_m: float) -> tuple[dict, dict]:
    """The shortest way inside the network from `source` to every node within `cap_m` of it:
    (metres by node, the node before each on its way)."""
    best = {source: 0.0}
    parent: dict = {}
    heap = [(0.0, source)]
    while heap:
        cost, node = heapq.heappop(heap)
        if cost > best.get(node, math.inf):
            continue
        for other, length in network.adj[node]:
            moved = cost + length
            if moved <= cap_m and moved < best.get(other, math.inf):
                best[other] = moved
                parent[other] = node
                heapq.heappush(heap, (moved, other))
    return best, parent


def _way(parent: dict, node) -> list:
    """The nodes from `node` back to the source of `parent` (`_reach`)."""
    path = [node]
    while path[-1] in parent:
        path.append(parent[path[-1]])
    return path


def _run(plane: Plane, network: Network, name: str, length_m: float, path: Sequence) -> Climb:
    return Climb(
        id=name,
        category="",
        length_m=length_m,
        gain_m=0.0,
        grade_pct=0.0,
        line=tuple(plane.lonlat(*network.xy[n]) for n in path),
    )


def _shared_m(network: Network, out_way: Sequence, back_way: Sequence) -> float:
    """The metres two ways inside the network have in common (the same piece, either way)."""
    ridden = {frozenset(pair) for pair in zip(out_way, out_way[1:], strict=False)}
    return sum(
        min(length for other, length in network.adj[a] if other == b)
        for a, b in zip(back_way, back_way[1:], strict=False)
        if frozenset((a, b)) in ridden
    )


def runs(
    segments: Sequence[Sequence[LonLat]],
    start: LonLat,
    end: LonLat,
    budget_m: float,
    circuity: float = hillseek.CIRCUITY,
) -> list[Climb]:
    """The runs through each network of `segments` a route within `budget_m` could ride, the
    longest first. A network is entered at its point nearest the start and left at its point
    nearest the end, and gives up to two runs between them:

    - the short way: the shortest way inside it;
    - the long way (residual C-3, 2026-12-10): through the point of the network that makes
      the longest ride inside LONG_WAY_SHARE of the room the budget leaves past the short
      way, out to it and on from it by the shortest ways, where the two do not meet at it
      by the same way (a spur ridden out and back is no more trail) nor share more than
      the retrace slack on the way (`hillseek.RETRACE_SLACK_M`: the route would be dropped
      for it, `routing.dirt_seek`). Where both of the plan's points are inside one trail
      system the short way is the route the router already gave, and only this one adds
      trail.

    `circuity`: what the ways to and from a run are estimated at over their straight lines
    (`plan_circuity`).

    A run is held as a `hillseek.Climb` (its line from where it is entered to where it is
    left, no category and no height), so the hill seek's estimate and through points serve
    it as they are."""
    plane = Plane(start, end)
    network = Network(segments, plane)
    far = (plane.ex, plane.ey)
    out: list[Climb] = []
    for nodes in network.components():
        entry = min(nodes, key=lambda n: (math.hypot(*network.xy[n]), n))
        exit_ = min(nodes, key=lambda n: (math.dist(network.xy[n], far), n))
        if entry == exit_:
            continue
        name = f"{entry[0]},{entry[1]}"
        # The longest run here that fits the budget: the budget less the way to and from it.
        ends = _run(plane, network, name, 0.0, (entry, exit_))
        cap_m = budget_m - hillseek.estimate_m(start, end, (ends,), circuity)
        if cap_m < MIN_RUN_M:
            continue
        out_m, out_by = _reach(network, entry, cap_m)
        back_m, back_by = _reach(network, exit_, cap_m)
        short_m = out_m.get(exit_)
        if short_m is None:
            continue
        if short_m >= MIN_RUN_M:
            out.append(_run(plane, network, name, short_m, _way(out_by, exit_)[::-1]))
        long_m = short_m + LONG_WAY_SHARE * (cap_m - short_m)
        through = [
            (-(out_m[n] + back_m[n]), n)
            for n in out_m
            if n in back_m
            and n not in (entry, exit_)
            and out_by[n] != back_by[n]
            and short_m + MIN_RUN_M <= out_m[n] + back_m[n] <= long_m
        ]
        # The longest first; shortest ways out and on share no piece but on a tie, so the
        # first is nearly always the one.
        for length, turn in sorted(through):
            out_way, back_way = _way(out_by, turn)[::-1], _way(back_by, turn)
            if _shared_m(network, out_way, back_way) <= hillseek.RETRACE_SLACK_M:
                out.append(_run(plane, network, name + LONG, -length, out_way + back_way[1:]))
                break
    return sorted(out, key=lambda r: (-r.length_m, r.id))


def _samples(line: Sequence[LonLat], plane: Plane) -> list[tuple[float, float]]:
    """Points every RIDDEN_STEP_M along `line` on the plane, its last point too."""
    out = [(x, y) for x, y, _ux, _uy in hillseek._resampled(line, plane)]
    if line:
        out.append(plane.xy(*line[-1]))
    return out


def ridden_share(run: Climb, lines: Sequence[Sequence[LonLat]]) -> float:
    """The largest share of the run's length within ON_RUN_M of one of `lines` (the router's
    own routes, or a route asked through the run): the run and each line read every
    RIDDEN_STEP_M along, so a long straight piece counts by its metres, not its two ends."""
    plane = Plane(run.foot, run.summit)
    points = _samples(run.line, plane)
    if not points:
        return 0.0
    cell = ON_RUN_M
    most = 0
    for line in lines:
        if len(line) < 2:
            continue
        grid: dict[tuple[int, int], list[tuple[float, float]]] = {}
        for x, y in _samples(line, plane):
            grid.setdefault((math.floor(x / cell), math.floor(y / cell)), []).append((x, y))
        on = 0
        for x, y in points:
            cx, cy = math.floor(x / cell), math.floor(y / cell)
            if any(
                math.hypot(x - ox, y - oy) <= ON_RUN_M
                for dx in (-1, 0, 1)
                for dy in (-1, 0, 1)
                for ox, oy in grid.get((cx + dx, cy + dy), ())
            ):
                on += 1
        most = max(most, on)
    return most / len(points)


def rides_m(runs_asked: Sequence[Climb], lines: Sequence[Sequence[LonLat]]) -> float:
    """The metres of the runs that `lines` ride (`ridden_share` of each run's length)."""
    return sum(ridden_share(run, lines) * run.length_m for run in runs_asked)


def already_ridden(run: Climb, lines: Sequence[Sequence[LonLat]]) -> bool:
    """Whether one of `lines` (the router's own routes) rides the run: RIDDEN_SHARE of its
    length within ON_RUN_M of the line."""
    return ridden_share(run, lines) >= RIDDEN_SHARE


def adds_dirt(run: Climb, lines: Sequence[Sequence[LonLat]]) -> bool:
    """Whether a run is worth a router call beside `lines` (the router's own routes): not
    already ridden, and at least MIN_RUN_M of it not on them (round 3 review 2026-12-10,
    C 1: no call where the best it could add is under what a route is kept for)."""
    share = ridden_share(run, lines)
    return share < RIDDEN_SHARE and (1.0 - share) * run.length_m >= MIN_RUN_M


def via_points(run: Climb) -> list[LonLat]:
    """The through points that ask for a run: it is cut into equal parts, each at most about
    `hillseek.VIA_SPACING_M` long (two at least, `hillseek.MAX_VIAS` at most), and a point
    is put in the middle of each, in riding order.

    Not at its ends, as a climb's are (`hillseek.via_points`, 25 m in from its foot and its
    summit). A run's ends are the network's points nearest the plan's, by the straight
    line; they are not where a road meets the trail. A through point is passed without
    turning round, and the points are passed in order, so one beside an end that is no way
    in made the router ride in by another way, out to the end and back over its own way:
    the route came back longer than the estimate and was dropped for its length or its
    doubling back (all-types retest of 2026-12-10, Mountain Bike: 16 routes asked for on
    eight trips, 8 over the budget, 5 doubling back, 3 kept and none chosen). With the
    points inside the run the router finds its own way on and off it; the end parts, half
    a part each at most, are ridden where they are its way."""
    plane = Plane(run.foot, run.summit)
    along = hillseek._along(run.line, plane)
    total = along[-1]
    parts = min(hillseek.MAX_VIAS, max(2, math.ceil(total / hillseek.VIA_SPACING_M)))
    return [hillseek._point_at(run.line, along, total * (k + 0.5) / parts) for k in range(parts)]


def vias_of(runs_asked: Sequence[Climb]) -> list[LonLat]:
    return [point for run in runs_asked for point in via_points(run)]


def gain_m(
    asked: Sequence[Climb],
    fresh_m: Sequence[float],
    start: LonLat,
    end: LonLat,
    credit: float,
    circuity: float = hillseek.CIRCUITY,
) -> float:
    """What a route through the runs `asked` (in riding order) is estimated to be worth over
    the router's own, in metres, as the plan's choice counts it: the dirt they add
    (`fresh_m`, each run's metres not on the router's routes) at `credit` (CREDIT), less
    the metres the route is longer for them: its estimate over the same estimate through no
    run (`hillseek.estimate_m` at `circuity`, which at the plan's own circuity is the
    router's own route; a shorter route gains nothing for it). Above zero: a route the
    choice could keep."""
    direct_m = hillseek.estimate_m(start, end, (), circuity)
    longer = max(0.0, hillseek.estimate_m(start, end, asked, circuity) - direct_m)
    return credit * sum(fresh_m) - longer


def propose(
    fresh: Sequence[tuple[Climb, float]],
    start: LonLat,
    end: LonLat,
    budget_m: float,
    credit: float,
    limit: int = MAX_ASKS,
    circuity: float = hillseek.CIRCUITY,
) -> tuple[list[tuple[Climb, ...]], int]:
    """What to ask the router for, best bet first, and how many of `fresh` (the runs worth a
    call, each with the metres of dirt it adds) are not worth their metres (`gain_m` not
    above zero) and so are not asked for at all.

    The runs worth theirs are ranked by `gain_m`, the most first (all-types retest of
    2026-12-10: ranked by length, the three asked for were the three whose estimates sat
    nearest the budget, and so the three likeliest to come back over it; and a route that
    adds more metres than its dirt is credited is not kept by the choice whatever the
    budget, so its call bought nothing). First the best run with another beside it (apart,
    `hillseek.apart`; inside the budget; in the shorter order) where the two are worth
    more than the best alone; then each run alone in rank order, the pair's partner last."""

    def gain(asked: tuple[Climb, ...]) -> float:
        return gain_m(asked, [metres[run.id] for run in asked], start, end, credit, circuity)

    metres = {run.id: fresh_m for run, fresh_m in fresh}
    ranked = sorted(
        ((gain((run,)), run) for run, _fresh_m in fresh), key=lambda item: (-item[0], item[1].id)
    )
    worth = [run for value, run in ranked if value > 0]
    if not worth or limit < 1:
        return [], len(fresh) - len(worth)
    first = worth[0]
    best, pair = gain((first,)), None
    for other in worth[1:]:
        if not hillseek.apart(first, other):
            continue
        both = hillseek.ordered(start, end, first, other)
        if hillseek.estimate_m(start, end, both, circuity) <= budget_m and gain(both) > best:
            best, pair = gain(both), both
    partner = [run for run in pair or () if run is not first]
    alone = [run for run in worth if run not in partner] + partner
    out = ([pair] if pair else []) + [(run,) for run in alone]
    return out[:limit], len(fresh) - len(worth)


def keep_m(run_m: float, own_m: float, most_m: float, answer_m: float) -> float:
    """How much of a run to keep where the route through it came back `answer_m` long, over
    the budget `most_m`, the router's own route being `own_m`: the run in the proportion the
    room (the budget over the own route) bears to what the answer added, at LONG_WAY_SHARE of
    that, as a long way round is sized. Measured, not estimated: a stacked network winds more
    than the straight lines say, by about the same factor for the part kept."""
    added_m = answer_m - own_m
    if added_m <= 0:
        return run_m
    return LONG_WAY_SHARE * run_m * max(0.0, most_m - own_m) / added_m


def cut_back(run: Climb, keep_m: float) -> Climb:
    """The run's first `keep_m` metres along its line, from where it is entered: the router
    finds its own way on from where the cut run ends (`keep_m`)."""
    plane = Plane(run.foot, run.summit)
    along = hillseek._along(run.line, plane)
    keep_m = max(0.0, min(keep_m, along[-1]))
    line = [p for p, at in zip(run.line, along, strict=True) if at < keep_m]
    line.append(hillseek._point_at(run.line, along, keep_m))
    return _cut(run, keep_m, line)


def _cut(run: Climb, keep_m: float, line: list) -> Climb:
    return Climb(
        id=run.id + CUT,
        category="",
        length_m=keep_m,
        gain_m=0.0,
        grade_pct=0.0,
        line=tuple(line),
    )


def seek(
    segments: Sequence[Sequence[LonLat]],
    start: LonLat,
    end: LonLat,
    budget_m: float,
    already: Sequence[Sequence[LonLat]],
    ask: Callable[[list[LonLat]], dict | None],
    left: Callable[[], float],
    limit: int = MAX_ASKS,
    circuity: float = hillseek.CIRCUITY,
    kind: str = GRAVEL,
    usable: Callable[[dict, tuple], str | None] | None = None,
    retry: Callable | None = None,
) -> Seek:
    """Ask the router for routes through the best runs of dirt near the line: `segments`
    the table's ways of the kind, `budget_m` the most a route may be, `already` the router's
    own routes' lines, `ask` and `left` as `hillseek.seek`'s, `circuity` as `runs`'s, `kind`
    whose choice the runs are ranked for (CREDIT); `usable` and `retry` as
    `hillseek.ask_each`'s (a route of no use replaced by the next run, or by `retry`'s)."""
    leg = hillseek.Leg(0, start, end, budget_m, tuple(already), circuity)
    out = seek_legs(
        segments, [leg], lambda by_leg: ask(by_leg[0]), left, kind, usable, retry, limit
    )
    return out


def seek_legs(
    segments: Sequence[Sequence[LonLat]],
    legs: Sequence[hillseek.Leg],
    ask: Callable[[dict], dict | None],
    left: Callable[[], float],
    kind: str = GRAVEL,
    usable: Callable[[dict, tuple], str | None] | None = None,
    retry: Callable | None = None,
    limit: int = MAX_ASKS,
) -> Seek:
    """`seek` leg by leg, as the hill seek's `hillseek.seek_legs`: a loop's way out and its
    way back (residual panel 2026-12-11, Mountain Bike 1: the seek read the way out only).
    Each leg's runs are its own, read from the one corridor's `segments`; the proposals are
    asked best first, the legs in turn, each the whole plan with the run's points on its own
    leg (`ask({leg: points})`). `Seek.legs` says which leg each route found rides its run on;
    a run's proposal in `retry` and `usable` is (leg, runs)."""
    out = Seek()
    per_leg = []
    for leg in legs:
        near = runs(segments, leg.start, leg.end, leg.budget_m, leg.circuity)
        # A loop's legs read the one corridor: each run counted once in `near`.
        out.near.extend(run for run in near if all(run.id != n.id for n in out.near))
        # Each run with the metres of dirt it adds: those not on the router's own routes
        # (`adds_dirt`'s test), and for a long way round no more than it is longer than what
        # those routes ride of the short way it would be ridden in place of.
        shares = {run.id: ridden_share(run, leg.already) for run in near}
        ridden_m = {run.id: shares[run.id] * run.length_m for run in near}
        fresh = []
        for run in near:
            adds_m = (1.0 - shares[run.id]) * run.length_m
            if run.id.endswith(LONG):
                adds_m = min(adds_m, run.length_m - ridden_m.get(run.id.removesuffix(LONG), 0.0))
            if shares[run.id] >= RIDDEN_SHARE:
                out.drop("ridden")
            elif adds_m < MIN_RUN_M:
                # Apart from `ridden` (r7 panel 2026-12-11, Mountain Bike 2.4: one word for
                # two things, on a route that rode 181 m of trail).
                out.drop("short")
            else:
                fresh.append((run, adds_m))
        proposals, not_worth = propose(
            fresh, leg.start, leg.end, leg.budget_m, CREDIT[kind], limit, leg.circuity
        )
        out.drop("not_worth", not_worth)
        per_leg.append([(leg.index, p) for p in proposals])
    asks: list = []
    for rank in range(max((len(p) for p in per_leg), default=0)):
        asks.extend(p[rank] for p in per_leg if rank < len(p))
    hillseek.ask_each(
        out, asks[:limit], ask, left, lambda p: {p[0]: vias_of(p[1])},
        usable=usable, want=hillseek.MAX_CANDIDATES, retry=retry, most=limit,
    )  # fmt: skip
    out.legs = [(index,) for index, _runs in out.asked_for]
    out.asked_for = [runs_asked for _index, runs_asked in out.asked_for]
    return out


def choose(lengths_m: Sequence[float], unpaved_m: Sequence[float]) -> int:
    """Gravel's choice: the index of the route with the largest unpaved share, the first
    being the router's own, which stays unless another rides MIN_MORE_M more unpaved and
    WORTH more unpaved metres for each metre it is longer."""

    def share(i: int) -> float:
        return unpaved_m[i] / lengths_m[i] if lengths_m[i] > 0 else 0.0

    best = 0
    for i in range(1, len(lengths_m)):
        more = unpaved_m[i] - unpaved_m[0]
        longer = max(0.0, lengths_m[i] - lengths_m[0])
        if more >= MIN_MORE_M and more >= WORTH * longer and share(i) > share(best):
            best = i
    return best


# --- The table ---------------------------------------------------------------------

# By (schema, kind): whether the kind's index was there and valid, and when that was read.
_index_seen: dict[tuple[str, str], tuple[bool, float]] = {}


def index_ready(schema: str, kind: str) -> bool:
    """Whether the live table has the partial index the kind's read goes through
    (INDEX_OF), built and valid. Without it the read walks the whole geometry index: on
    2026-12-10 five of eight Gravel plans paid 2 to 2.5 s for it and none got a route (round
    3 review, C 2), so the seek is skipped (`routing.dirt_seek`, `limited: no_index`) until
    the index is built. Read from the catalog once a table and kept INDEX_RECHECK_S, either
    answer: a plan pays nothing for it, and an index built in place or a table swapped in
    is found within that."""
    key = (schema, kind)
    seen = _index_seen.get(key)
    now = time.monotonic()
    if seen is not None and now - seen[1] < INDEX_RECHECK_S:
        return seen[0]
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT i.indisvalid AND i.indisready FROM pg_index AS i "
            "WHERE i.indexrelid = to_regclass(%s) AND i.indrelid = to_regclass(%s)",
            [f"{schema}.{INDEX_OF[kind]}", f"{schema}.segment"],
        )
        row = cursor.fetchone()
    ready = bool(row and row[0])
    _index_seen[key] = (ready, now)
    return ready


def forget_indexes() -> None:
    """The next `index_ready` reads the catalog afresh (tests; a swap in this process)."""
    _index_seen.clear()


def query(
    schema: str,
    start: LonLat,
    end: LonLat,
    reach_m: float,
    kind: str,
    max_level: int,
    columns: set[str] | frozenset[str],
) -> tuple[str, list] | None:
    """`segments`' query and its parameters; None where the table cannot say which ways are
    of the kind (`columns`: the live table's) or there is no band to read.

    Each kind is read through a partial index that holds little but its rows, the query
    carrying the index's predicate word for word so the planner proves it (residual C-1,
    2026-12-10: through the whole geometry index the read ran past TABLE_TIMEOUT_S and the
    seek never ran). Trail: the ride layer's (`RIDE_INDEX_PREDICATE`, every `mtb_only` row;
    on every table since v0.7.0). Gravel: `segment_gravel_geom_idx`
    (`GRAVEL_INDEX_PREDICATE`), built by the rebuild, or by hand on a live table from before
    it (docs/OPERATIONS.md, "The gravel index"); without it the read is the slow one, and the
    plan does not make it (`index_ready`)."""
    boxes = trailseek.band_cells([[start, end]], reach_m)
    if not boxes:
        return None
    params: list = []
    if kind == TRAIL:
        if MTB_ONLY_COLUMN not in columns:
            return None
        level = f"s.{MTB_LEVEL_COLUMN}" if MTB_LEVEL_COLUMN in columns else "NULL::int"
        where = f"s.{MTB_ONLY_COLUMN} IS TRUE AND coalesce({level}, %s) <= %s"
        if {CALM_RUN_COLUMN, CAR_FREE_COLUMN} <= set(columns):
            where = f"({RIDE_INDEX_PREDICATE}) AND {where}"
        params += [mtbmode.UNRATED_LEVEL, int(max_level)]
    else:
        where = f"({GRAVEL_INDEX_PREDICATE})"
        if MTB_ONLY_COLUMN in columns:
            where += f" AND s.{MTB_ONLY_COLUMN} IS NOT TRUE"
        # A way closed to bicycles is no gravel to seek (`trailseek.open_reasons`).
        if trailseek.ACCESS_COLUMN in columns:
            where += (
                f" AND (s.{trailseek.ACCESS_COLUMN} IS NULL"
                f" OR s.{trailseek.ACCESS_COLUMN} = ANY(%s))"
            )
            params.append(trailseek.open_reasons())
    # One index scan a strip, each segment once, as the trail seek reads its band.
    sql = (
        "SELECT ST_AsText(seg.geometry) FROM ("
        "SELECT DISTINCT ON (seg.id) seg.geometry "
        "FROM unnest(%s::float8[], %s::float8[], %s::float8[], %s::float8[]) "
        "AS box(west, south, east, north) "
        f"CROSS JOIN LATERAL (SELECT s.id, s.geometry FROM {schema}.segment AS s "
        "WHERE s.geometry && ST_MakeEnvelope(box.west, box.south, box.east, box.north, 4326) "
        f"AND {where}) AS seg"
        ") AS seg LIMIT %s"
    )
    strips = [list(column) for column in zip(*boxes, strict=True)]
    return sql, [*strips, *params, MAX_SEGMENTS]


def segments(
    schema: str, start: LonLat, end: LonLat, reach_m: float, kind: str, max_level: int
) -> list[list[LonLat]] | None:
    """The table's ways of `kind` within about `reach_m` of the straight line, as lists of
    (lon, lat); None where the table cannot say (`query`). Read under a statement timeout
    (`routing.plan_cursor`); one that runs past it raises `routing.DeadlineExceeded`."""
    with routing.plan_cursor(cap_s=TABLE_TIMEOUT_S) as cursor:
        asked = query(
            schema, start, end, reach_m, kind, max_level, segment_info.live_columns(schema)
        )
        if asked is None:
            return None
        cursor.execute(*asked)
        return [trailseek._parse_line(row[0]) for row in cursor.fetchall()]


__all__ = [
    "BUDGET_RATIO",
    "GRAVEL",
    "TRAIL",
    "adds_dirt",
    "already_ridden",
    "choose",
    "cut_back",
    "forget_indexes",
    "gain_m",
    "index_ready",
    "plan_circuity",
    "propose",
    "query",
    "runs",
    "seek",
    "seek_legs",
    "segments",
    "via_points",
    "width_m",
]
