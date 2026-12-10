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
inside it, and the longest way round the budget allows (`runs`). A run is kept where a route
riding it fits the budget (`hillseek.estimate_m`), the longest first, less those the
router's own routes already ride. The best run with the best
other one beside it, the best alone and the next best alone are asked for as `through`
points, at most `hillseek.MAX_CANDIDATES` router calls.

This module only proposes and ranks. `core.routing.dirt_seek` reads the table, asks the
router and keeps the routes inside the budget; `choose` picks the Gravel route by its
unpaved share, and Mountain Bike's are ranked by its own rules (`mtbmode.better`).

Degrading. No table, a table without the columns, a read that fails or runs out of time, no
dirt near the line, or a router that does not ride the way asked for (the off-road graph not
served: the through points snap to some other way): nothing is proposed or nothing is chosen,
and the plan is the router's own, as before. Nothing here needs a map rebuild.

The geometry is pure (no database, no router); `segments` is the one place that reads the
table.
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Callable, Sequence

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
from .trailseek import Network, Plane, RouteLine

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
# A run is already ridden where this share of its points lie within ON_RUN_M of one of the
# router's own routes (the hill seek's `RIDDEN_MIN` and `ON_CLIMB_M`).
RIDDEN_SHARE = hillseek.RIDDEN_MIN
ON_RUN_M = hillseek.ON_CLIMB_M
# Gravel's choice: a route is kept for its gravel only where it rides at least this much more
# unpaved than the router's own (metres), and at least this many more unpaved metres for each
# metre it is longer: never further out of the way than the gravel it finds. Our defaults,
# not measured.
MIN_MORE_M = 400.0
WORTH = 1.0

LonLat = tuple[float, float]


def width_m(span_m: float, budget_m: float) -> float:
    """How far from the straight line a run can lie and still fit the budget (the corridor
    ellipse's half width, at the hill seek's circuity), held to MIN_WIDTH_M and MAX_WIDTH_M."""
    reach = budget_m / hillseek.CIRCUITY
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


def runs(
    segments: Sequence[Sequence[LonLat]], start: LonLat, end: LonLat, budget_m: float
) -> list[Climb]:
    """The runs through each network of `segments` a route within `budget_m` could ride, the
    longest first. A network is entered at its point nearest the start and left at its point
    nearest the end, and gives up to two runs between them:

    - the short way: the shortest way inside it;
    - the long way (residual C-3, 2026-12-10): through the point of the network that makes
      the longest ride the budget allows, out to it and on from it by the shortest ways,
      where the two do not meet at it by the same way (a spur ridden out and back is no
      more trail). Where both of the plan's points are inside one trail system the short
      way is the route the router already gave, and only this one adds trail.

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
        cap_m = budget_m - hillseek.estimate_m(start, end, (ends,))
        if cap_m < MIN_RUN_M:
            continue
        out_m, out_by = _reach(network, entry, cap_m)
        back_m, back_by = _reach(network, exit_, cap_m)
        short_m = out_m.get(exit_)
        if short_m is None:
            continue
        if short_m >= MIN_RUN_M:
            out.append(_run(plane, network, name, short_m, _way(out_by, exit_)[::-1]))
        through = [
            (-(out_m[n] + back_m[n]), n)
            for n in out_m
            if n in back_m
            and n not in (entry, exit_)
            and out_by[n] != back_by[n]
            and short_m + MIN_RUN_M <= out_m[n] + back_m[n] <= cap_m
        ]
        if through:
            length, turn = min(through)
            path = _way(out_by, turn)[::-1] + _way(back_by, turn)[1:]
            out.append(_run(plane, network, f"{name}:long", -length, path))
    return sorted(out, key=lambda r: (-r.length_m, r.id))


def already_ridden(run: Climb, lines: Sequence[Sequence[LonLat]]) -> bool:
    """Whether one of `lines` (the router's own routes) rides the run: RIDDEN_SHARE of its
    points within ON_RUN_M of the line."""
    plane = Plane(run.foot, run.summit)
    points = [plane.xy(lon, lat) for lon, lat in run.line]
    for line in lines:
        if len(line) < 2:
            continue
        route = RouteLine([plane.xy(lon, lat) for lon, lat in line], radius=ON_RUN_M)
        on = sum(1 for x, y in points if route.nearest(x, y) is not None)
        if on >= RIDDEN_SHARE * len(points):
            return True
    return False


def seek(
    segments: Sequence[Sequence[LonLat]],
    start: LonLat,
    end: LonLat,
    budget_m: float,
    already: Sequence[Sequence[LonLat]],
    ask: Callable[[list[LonLat]], dict | None],
    left: Callable[[], float],
    limit: int = hillseek.MAX_CANDIDATES,
) -> Seek:
    """Ask the router for routes through the best runs of dirt near the line: `segments`
    the table's ways of the kind, `budget_m` the most a route may be, `already` the router's
    own routes' lines, `ask` and `left` as `hillseek.seek`'s."""
    out = Seek()
    out.near = runs(segments, start, end, budget_m)
    fresh = [run for run in out.near if not already_ridden(run, already)]
    proposals = hillseek.propose(fresh, start, end, budget_m, limit)
    # A network's other run starts and ends where its first does, so the hill seek's
    # pairing passes it over (`hillseek.apart`): it is asked for alone while calls are left.
    asked = {run.id for proposal in proposals for run in proposal}
    proposals += [(run,) for run in fresh if run.id not in asked][: limit - len(proposals)]
    return hillseek.ask_each(out, proposals, ask, left)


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
    it (docs/OPERATIONS.md, "The gravel index"); without it the read is the slow one."""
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
    "already_ridden",
    "choose",
    "query",
    "runs",
    "seek",
    "segments",
    "width_m",
]
