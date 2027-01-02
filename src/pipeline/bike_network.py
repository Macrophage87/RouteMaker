"""What the zoomed-out map leaves out of the bike network, and how it joins it up (`overview`).

The owner, 2026-10-23, of the city at zoom 12-13: "There's still a bunch of weird orphan
streets. If it doesn't connect to anything, don't include it." "Or try to see if you can make
a connection through <LTS3 roads." And of the suburbs: "There's also all these cul-de-sacs.
They aren't useful for transportation". So, after the popular corridors are set and tidied
(`pipeline.bikeshare_corridors.tidy`), each segment row gets an `overview` mark:

- OVERVIEW_LINK: a calm street (LTS 1-2, not a sidewalk) on the shortest way, no longer than
  LINK_MAX_M, from a piece of the bike network that joins nothing (ORPHAN_MIN_M) to the rest
  of it; and a short gap between two bike facilities (`bikeshare_corridors.tidy`). The map
  draws it with the network's main ways from zoom 12.
- OVERVIEW_ORPHAN: a piece of the bike network (a bike facility, a popular corridor, a named
  trail, a road closed to cars at set times, a long calm street: NETWORK_SQL) under
  ORPHAN_MIN_M in all that no such street joins to the rest. The map leaves it out until
  zoom 14.
- OVERVIEW_SPUR: a street that only leads to itself: a cul-de-sac, a dead end, or a tree of
  them, found by pruning the street graph's dead ends back for up to SPUR_MAX_M (so a long
  rural spur to a town stays). Sidewalks are left out of the graph (they would close every
  cul-de-sac into a loop); a path out of the end (a cut-through) keeps the street. The bike
  network itself is never pruned. The map leaves it out until zoom 14.

The work is done in boxes of BOX_DEG with a margin of MARGIN_DEG round each, wider than any
of the distances above (CONNECT_MARGIN_DEG for the trail joins), so a box sees everything
that decides its rows; a row belongs to the
box its first point is in. Display only: routing reads none of it.
"""

from __future__ import annotations

import heapq
import logging
import math
from array import array
from collections import defaultdict
from collections.abc import Iterable

from . import commuter_streets, stage_timing
from .schema import (
    BIKE_POPULAR_COLUMN,
    CALM_ROAD_MAX_TIER,
    CALM_RUN_COLUMN,
    CAR_FREE_COLUMN,
    FACILITY_COLUMN,
    FACILITY_SHOWN_COLUMN,
    MAIN_ZOOM_COLUMN,
    METRES_PER_MILE,
    MTB_ONLY_COLUMN,
    OVERVIEW_COLUMN,
    OVERVIEW_CONNECTOR,
    OVERVIEW_LINK,
    OVERVIEW_ORPHAN,
    OVERVIEW_SPUR,
    RIDE_ROAD_RUN_MI,
    ROAD_LINK_COLUMN,
    ROADSIDE_COLUMN,
    SEPARATE_BIKEWAY_COLUMN,
    STRAY_ZOOM_COLUMN,
    TRAIL_NAME_COLUMN,
    TRAIL_RUN_COLUMN,
    validate_schema_name,
)

logger = logging.getLogger(__name__)

ORPHAN_MIN_M = 800.0  # about half a mile
LINK_MAX_M = 400.0  # about a quarter mile
SPUR_MAX_M = 800.0
# The streets a link may use: LTS 1 and 2 ("<LTS3 roads").
LINK_MAX_TIER = CALM_ROAD_MAX_TIER

BOX_DEG = 0.05  # about 3.5 mi east-west, 3.4 mi north-south
MARGIN_DEG = 0.02  # about 1 mi, more than every distance above

# Vertex coordinates are matched at 1e-7 degrees (about 1 cm), OSM's own precision.
_GRID = 10_000_000

# The popular corridors a city grid draws from z12, busy or not (frontend/src/stressStyle.js,
# POPULAR_PRIORITY_MIN_CLASS).
POPULAR_PRIORITY_MIN_CLASS = 2

# The bike network as the zoomed-out map draws it (frontend/src/stressStyle.js, the city
# ladder): a bike facility, a popular corridor, a link, a named trail, a road closed to cars at
# set times, a long calm street.
NETWORK_SQL = (
    f"(COALESCE(s.{FACILITY_SHOWN_COLUMN}, s.{FACILITY_COLUMN}) <> 'none'"
    f" OR s.{BIKE_POPULAR_COLUMN} >= 1"
    f" OR s.{OVERVIEW_COLUMN} IN ({OVERVIEW_LINK}, {OVERVIEW_CONNECTOR})"
    f" OR s.{TRAIL_NAME_COLUMN} IS NOT NULL OR cardinality(s.{CAR_FREE_COLUMN}) > 0"
    f" OR (s.stress_tier <= {CALM_ROAD_MAX_TIER} AND NOT s.is_trail_class"
    f" AND COALESCE(s.{CALM_RUN_COLUMN}, 0) >= {round(RIDE_ROAD_RUN_MI * METRES_PER_MILE)}))"
)
# A sidewalk: a walkway beside a road with no bike facility.
SIDEWALK_SQL = (
    f"(s.is_trail_class AND COALESCE(s.{FACILITY_SHOWN_COLUMN}, s.{FACILITY_COLUMN}) = 'none'"
    f" AND COALESCE(s.{ROADSIDE_COLUMN}, false))"
)

# Every way's ends and the vertices it shares with another way, with the distance along it:
# made once a pass (`_graphs`), then read box by box (_GRAPH), the ways found through the
# segment table's spatial index.
_VERTICES = """
DROP TABLE IF EXISTS pg_temp.bike_network_vertex;
CREATE TEMP TABLE bike_network_vertex AS
WITH pts AS (
    SELECT s.id, d.path[1] AS n, d.geom AS g,
           round(ST_X(d.geom) * {grid})::bigint AS kx,
           round(ST_Y(d.geom) * {grid})::bigint AS ky
    FROM {schema}.segment AS s CROSS JOIN LATERAL ST_DumpPoints(s.geometry) AS d
    WHERE s.map_class = 'road' AND NOT s.{mtb}{only}
),
shared AS (
    SELECT kx, ky FROM pts GROUP BY kx, ky HAVING count(DISTINCT id) > 1
),
steps AS (
    SELECT id, n, kx, ky,
           COALESCE(ST_DistanceSphere(lag(g) OVER w, g), 0) AS step,
           max(n) OVER (PARTITION BY id) AS last
    FROM pts
    WINDOW w AS (PARTITION BY id ORDER BY n)
),
along AS (
    SELECT *, sum(step) OVER (PARTITION BY id ORDER BY n) AS at_m FROM steps
)
SELECT a.id, a.n, a.kx, a.ky, a.at_m
FROM along AS a
WHERE a.n = 1 OR a.n = a.last
   OR EXISTS (SELECT 1 FROM shared AS h WHERE h.kx = a.kx AND h.ky = a.ky);
CREATE INDEX ON pg_temp.bike_network_vertex (id, n);
ANALYZE pg_temp.bike_network_vertex;
"""

_GRAPH = """
SELECT v.id, v.kx, v.ky, v.at_m, s.stress_tier, {network}, {sidewalk},
       ST_X(ST_StartPoint(s.geometry)) >= %(west)s
       AND ST_X(ST_StartPoint(s.geometry)) < %(east)s
       AND ST_Y(ST_StartPoint(s.geometry)) >= %(south)s
       AND ST_Y(ST_StartPoint(s.geometry)) < %(north)s
FROM {schema}.segment AS s JOIN pg_temp.bike_network_vertex AS v ON v.id = s.id
WHERE s.map_class = 'road' AND NOT s.{mtb}
  AND s.geometry && ST_MakeEnvelope(%(west)s - %(margin)s, %(south)s - %(margin)s,
                                    %(east)s + %(margin)s, %(north)s + %(margin)s, 4326)
ORDER BY v.id, v.n
"""


class Graph:
    """A box's rows cut into pieces at their junctions."""

    def __init__(self, rows) -> None:
        # piece: (row, node a, node b, metres)
        self.pieces: list[tuple[int, tuple[int, int], tuple[int, int], float]] = []
        self.tier: dict[int, int] = {}
        self.net: set[int] = set()
        self.sidewalk: set[int] = set()
        self.own: set[int] = set()
        last: tuple[int, tuple[int, int], float] | None = None
        for row, kx, ky, at_m, tier, net, sidewalk, own in rows:
            node = (kx, ky)
            if last is not None and last[0] == row and last[1] != node:
                self.pieces.append((row, last[1], node, float(at_m) - last[2]))
            last = (row, node, float(at_m))
            if row not in self.tier:
                self.tier[row] = tier
                if net:
                    self.net.add(row)
                if sidewalk:
                    self.sidewalk.add(row)
                if own:
                    self.own.add(row)


def _components(graph: Graph) -> list[tuple[set[int], set[tuple[int, int]], float]]:
    """The bike network's connected pieces: (rows, nodes, metres)."""
    parent: dict[tuple[int, int], tuple[int, int]] = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for row, a, b, _ in graph.pieces:
        if row in graph.net:
            parent[find(a)] = find(b)
    rows: dict = defaultdict(set)
    nodes: dict = defaultdict(set)
    metres: dict = defaultdict(float)
    for row, a, b, m in graph.pieces:
        if row in graph.net:
            root = find(a)
            rows[root].add(row)
            nodes[root].update((a, b))
            metres[root] += m
    return [(rows[r], nodes[r], metres[r]) for r in rows]


def _link(graph: Graph, start: set[tuple[int, int]], targets: set[tuple[int, int]]):
    """The rows of the shortest way, no longer than LINK_MAX_M, along calm streets from
    `start` to any of `targets`; None where there is none."""
    adjacent: dict = defaultdict(list)
    for row, a, b, m in graph.pieces:
        if row in graph.sidewalk or graph.tier[row] > LINK_MAX_TIER:
            continue
        adjacent[a].append((b, m, row))
        adjacent[b].append((a, m, row))
    best = {node: 0.0 for node in start}
    came: dict = {}
    queue = [(0.0, node) for node in start]
    heapq.heapify(queue)
    while queue:
        d, node = heapq.heappop(queue)
        if d > best.get(node, float("inf")):
            continue
        if node in targets:
            rows = set()
            while node in came:
                node, row = came[node]
                rows.add(row)
            return rows
        for other, m, row in adjacent[node]:
            nd = d + m
            if nd <= LINK_MAX_M and nd < best.get(other, float("inf")):
                best[other] = nd
                came[other] = (node, row)
                heapq.heappush(queue, (nd, other))
    return None


def _spurs(graph: Graph, keep: set[int]) -> set[int]:
    """The rows pruned away as dead ends (SPUR_MAX_M), never one of `keep`."""
    adjacent: dict = defaultdict(set)
    pieces = [p for p in graph.pieces if p[0] not in graph.sidewalk and p[1] != p[2]]
    for i, (_, a, b, _) in enumerate(pieces):
        adjacent[a].add(i)
        adjacent[b].add(i)
    hang: dict = defaultdict(float)
    gone: set[int] = set()
    queue = [node for node, edges in adjacent.items() if len(edges) == 1]
    while queue:
        node = queue.pop()
        if len(adjacent[node]) != 1:
            continue
        i = next(iter(adjacent[node]))
        row, a, b, m = pieces[i]
        if row in keep or hang[node] + m > SPUR_MAX_M:
            continue
        other = b if a == node else a
        adjacent[node].discard(i)
        adjacent[other].discard(i)
        gone.add(i)
        hang[other] = max(hang[other], hang[node] + m)
        if len(adjacent[other]) == 1:
            queue.append(other)
    rows_left = {pieces[i][0] for i in range(len(pieces)) if i not in gone}
    return {pieces[i][0] for i in gone} - rows_left


def _graphs(cursor, schema: str, sql: str, margin: float = MARGIN_DEG):
    """Each box's Graph (BOX_DEG, with `margin` round it) that has rows of its own."""
    cursor.execute(_VERTICES.format(schema=schema, mtb=MTB_ONLY_COLUMN, grid=_GRID, only=""))
    try:
        yield from _boxes(cursor, schema, sql, margin)
    finally:
        cursor.execute("DROP TABLE IF EXISTS pg_temp.bike_network_vertex")


def _boxes(cursor, schema: str, sql: str, margin: float):
    cursor.execute(f"SELECT ST_XMin(e), ST_YMin(e), ST_XMax(e), ST_YMax(e) FROM "
                   f"(SELECT ST_Extent(geometry) AS e FROM {schema}.segment) AS t")  # fmt: skip
    west, south, east, north = cursor.fetchone()
    if west is None:
        return
    x = west
    while x <= east:
        y = south
        while y <= north:
            box = {"west": x, "south": y, "east": x + BOX_DEG, "north": y + BOX_DEG,
                   "margin": margin}  # fmt: skip
            cursor.execute(sql, box)
            graph = Graph(cursor.fetchall())
            if graph.own:
                yield graph
            y += BOX_DEG
        x += BOX_DEG


# A busy run on a street the map draws on both sides of it (the owner, 2026-10-23, of the
# streets near NoMa at z13: "So much are broken up"; a street at LTS 1-2 but for a block or two
# rated LTS 3, such as E Street NE, broke there): a run of busy ways, BRIDGE_MAX_M or less in
# all and running on straight (BRIDGE_TURN_DEG), that leaves a drawn way going on in the same
# direction and comes to another, or to a drawn street it meets in a T where no road goes on
# straight (13th Street NE into Florida Avenue), is a link. A drawn way's end up to
# BRIDGE_JOG_M on along the run counts as met (an offset junction, E Street NE at 9th).
BRIDGE_MAX_M = 250.0  # about 820 ft
BRIDGE_TURN_DEG = 30.0
BRIDGE_JOG_M = 25.0  # about 80 ft
BRIDGE_JOG_DEG = 0.0004  # more than BRIDGE_JOG_M east-west at 40 degrees north
# Drawn at z12-13 in a city grid, near enough (frontend `cityShown`): the network, calm or a
# corridor of class 2 or more.
_DRAWN_SQL = (
    f"({NETWORK_SQL} AND (s.stress_tier <= {CALM_ROAD_MAX_TIER}"
    f" OR s.{BIKE_POPULAR_COLUMN} >= 2 OR s.{OVERVIEW_COLUMN} <> 0))"
)

# Each busy way that could be in a run, with what each of its ends meets: 2 a drawn way going
# on straight, 1 a drawn way at any angle where no road goes on straight (a T), 0 neither.
# Directions are taken away from the end: a way lying back alongside is not going on.
_BRIDGE = """
WITH cand AS (
    SELECT s.id, s.geometry, ST_Length(s.geometry::geography) AS m,
           degrees(ST_Azimuth(ST_StartPoint(s.geometry), ST_EndPoint(s.geometry))) AS bearing
    FROM {schema}.segment AS s
    WHERE s.map_class = 'road' AND s.stress_tier > {calm} AND s.{overview} = 0
      AND NOT s.is_trail_class AND NOT ({drawn})
      AND ST_Length(s.geometry::geography) <= %(bridge_max)s
      AND NOT ST_DWithin(ST_StartPoint(s.geometry), ST_EndPoint(s.geometry), %(touch)s)
), ends AS (
    SELECT c.id, e.n, e.p, CASE e.n WHEN 0 THEN c.bearing + 180 ELSE c.bearing END AS outward
    FROM cand AS c
    CROSS JOIN LATERAL (VALUES (0, ST_StartPoint(c.geometry)), (1, ST_EndPoint(c.geometry)))
        AS e (n, p)
), near AS (
    -- Each road way's ends near a candidate's end, with its direction away from that end.
    SELECT e.id, e.n, s.id AS other, ({drawn}) AS drawn,
           ST_DWithin(s.geometry, e.p, %(touch)s) AS touches,
           ST_DWithin(q.q, e.p, %(touch)s) AS at_end,
           ST_DWithin(q.q::geography, e.p::geography, %(jog)s)
               AND abs(mod((degrees(ST_Azimuth(e.p, q.q)) - e.outward + 540)::numeric, 360)
                       - 180) <= %(turn)s AS ahead,
           abs(mod((degrees(ST_Azimuth(q.q, q.r)) - e.outward + 540)::numeric, 360) - 180)
               <= %(turn)s AS on
    FROM ends AS e
    JOIN {schema}.segment AS s
      ON s.geometry && ST_Expand(e.p, %(jog_deg)s) AND s.map_class = 'road' AND s.id <> e.id
    CROSS JOIN LATERAL (VALUES (ST_StartPoint(s.geometry), ST_EndPoint(s.geometry)),
                               (ST_EndPoint(s.geometry), ST_StartPoint(s.geometry))) AS q (q, r)
), meets AS (
    SELECT e.id, e.n, CASE
        WHEN bool_or(n.drawn AND n.on AND (n.at_end OR n.ahead)) THEN 2
        WHEN bool_or(n.drawn AND n.touches) AND NOT bool_or(n.at_end AND n.on) THEN 1
        ELSE 0 END AS meets
    FROM ends AS e
    LEFT JOIN near AS n ON n.id = e.id AND n.n = e.n
    GROUP BY e.id, e.n
)
SELECT c.id, c.m, c.bearing,
       round(ST_X(ST_StartPoint(c.geometry)) * {grid})::bigint,
       round(ST_Y(ST_StartPoint(c.geometry)) * {grid})::bigint,
       round(ST_X(ST_EndPoint(c.geometry)) * {grid})::bigint,
       round(ST_Y(ST_EndPoint(c.geometry)) * {grid})::bigint,
       m0.meets, m1.meets
FROM cand AS c
JOIN meets AS m0 ON m0.id = c.id AND m0.n = 0
JOIN meets AS m1 ON m1.id = c.id AND m1.n = 1
"""


def _turn(a: float, b: float) -> float:
    """The turn in degrees from heading a to heading b, 0 to 180."""
    return abs((b - a + 180) % 360 - 180)


def _bridges(rows) -> set[int]:
    """The busy ways in runs that join the drawn network up (`_BRIDGE`'s rows)."""
    ways = {}
    at = defaultdict(list)
    for way, metres, bearing, x0, y0, x1, y1, meets0, meets1 in rows:
        ways[way] = (metres, float(bearing), ((x0, y0), (x1, y1)), (meets0, meets1))
        at[(x0, y0)].append(way)
        at[(x1, y1)].append(way)

    def heading(way: int, entered: int) -> float:
        """The way's direction, ridden in from end `entered`."""
        return ways[way][1] + (180 if entered else 0)

    found: set[int] = set()
    for first, (_, _, _, meets) in ways.items():
        for start in (0, 1):
            if meets[start] != 2:
                continue
            setting_off = heading(first, start)
            run, total, way, entered = [first], ways[first][0], first, start
            while True:
                _, _, points, meets = ways[way]
                if meets[1 - entered]:
                    found.update(run)
                    break
                point, now = points[1 - entered], heading(way, entered)
                after = []
                for other in at[point]:
                    if other in run or total + ways[other][0] > BRIDGE_MAX_M:
                        continue
                    into = 0 if ways[other][2][0] == point else 1
                    turn = _turn(now, heading(other, into))
                    if turn <= BRIDGE_TURN_DEG and (
                        _turn(setting_off, heading(other, into)) <= BRIDGE_TURN_DEG
                    ):
                        after.append((turn, other, into))
                if not after:
                    break
                _, way, entered = min(after)
                run.append(way)
                total += ways[way][0]
    return found


@stage_timing.step
def mark(schema: str) -> dict[str, int]:
    """Set `overview` (OVERVIEW_LINK, OVERVIEW_ORPHAN, OVERVIEW_SPUR) on the staging table.
    Returns the rows of each, for the log."""
    from django.db import connection

    from .bikeshare_corridors import TOUCH_DEG
    from .writers import refuse_live_schema

    validate_schema_name(schema)
    refuse_live_schema(schema)
    sql = _GRAPH.format(
        schema=schema,
        network=NETWORK_SQL,
        sidewalk=SIDEWALK_SQL,
        mtb=MTB_ONLY_COLUMN,
    )
    links: set[int] = set()
    orphans: set[int] = set()
    spurs: set[int] = set()
    with connection.cursor() as cursor:
        cursor.execute(
            _BRIDGE.format(
                schema=schema,
                calm=CALM_ROAD_MAX_TIER,
                overview=OVERVIEW_COLUMN,
                drawn=_DRAWN_SQL,
                grid=_GRID,
            ),
            {
                "bridge_max": BRIDGE_MAX_M,
                "turn": BRIDGE_TURN_DEG,
                "touch": TOUCH_DEG,
                "jog": BRIDGE_JOG_M,
                "jog_deg": BRIDGE_JOG_DEG,
            },
        )
        bridges = _bridges(cursor.fetchall())
        cursor.execute(
            f"UPDATE {schema}.segment SET {OVERVIEW_COLUMN} = %s "
            f"WHERE id = ANY(%s::bigint[]) AND {OVERVIEW_COLUMN} = 0",
            [OVERVIEW_LINK, sorted(bridges)],
        )
        for graph in _graphs(cursor, schema, sql):
            found = _box(graph)
            links |= found[0]
            orphans |= found[1]
            spurs |= found[2]
        spurs -= links | orphans
        # A join inside a bit that joins nothing is an orphan with it.
        for value, ids, over in (
            (OVERVIEW_LINK, links, [0]),
            (OVERVIEW_ORPHAN, orphans, [0, OVERVIEW_LINK, OVERVIEW_CONNECTOR]),
            (OVERVIEW_SPUR, spurs, [0]),
        ):
            cursor.execute(
                f"UPDATE {schema}.segment SET {OVERVIEW_COLUMN} = %s "
                f"WHERE id = ANY(%s::bigint[]) AND {OVERVIEW_COLUMN} = ANY(%s::smallint[])",
                [value, sorted(ids), over],
            )
    return {
        "busy blocks bridged": len(bridges),
        "links": len(links),
        "orphans": len(orphans),
        "spurs": len(spurs),
    }


def _box(graph: Graph) -> tuple[set[int], set[int], set[int]]:
    """A box's links (any row), orphans and spurs (its own rows)."""
    components = _components(graph)
    joined = set().union(*(nodes for _, nodes, m in components if m >= ORPHAN_MIN_M))
    links: set[int] = set()
    orphans: set[int] = set()
    for rows, nodes, metres in components:
        if metres >= ORPHAN_MIN_M or not rows & graph.own:
            continue
        way = _link(graph, nodes, joined) if joined else None
        if way is None:
            orphans |= rows & graph.own
        else:
            links |= way - graph.net
    spurs = _spurs(graph, graph.net | links) & graph.own
    return links, orphans, spurs


# The first zoom (12 or 13) whose map draws a way, over the segment table as `s`; null for
# neither: `cityShown` (frontend/src/stressStyle.js) in SQL, so change both. `outside`: where
# the way is out of a city grid. Zoom 11 and wider draw a way by zoom 12's rule, out of any grid.
# A road with car-free times counts as drawn at any ride time, so nothing is left out for a piece
# that is whole at weekends. `corridors`: the zoom 7-11 tiles, which name the top popular
# corridors too.
def _drawn_from(optional: frozenset[str], outside: str, corridors: bool = False) -> str:
    from core import stress_tiles

    link = f"s.{ROAD_LINK_COLUMN}"
    popular = f"s.{BIKE_POPULAR_COLUMN}"
    car_free = f"cardinality(s.{CAR_FREE_COLUMN}) > 0"
    busy = f"(s.stress_tier > {CALM_ROAD_MAX_TIER} AND NOT {car_free})"
    calm = f"({stress_tiles.CALM_STREET_RULE}) IS TRUE"
    facility = f"COALESCE(s.{FACILITY_SHOWN_COLUMN}, s.{FACILITY_COLUMN})"
    named = f"({stress_tiles.trail_name_rule(True, corridors)}) IS NOT NULL"
    # A named trail's sidewalk is drawn (`notSidewalk`; Key Bridge).
    sidewalk = f"(({stress_tiles.sidewalk_rule(optional)}) IS TRUE AND NOT {named})"
    rung = (
        f"CASE WHEN {popular} >= {POPULAR_PRIORITY_MIN_CLASS} THEN 12 WHEN {busy} THEN NULL "
        f"WHEN {facility} IN ('path', 'protected') OR {calm} OR {car_free} "
        f"OR {named} THEN 12 "
        f"WHEN {facility} = 'lane' OR {popular} >= 1 THEN 13 END"
    )
    return (
        f"CASE WHEN {sidewalk} OR s.{MTB_ONLY_COLUMN} "
        f"OR ({busy} AND s.{SEPARATE_BIKEWAY_COLUMN}) OR s.{OVERVIEW_COLUMN} = {OVERVIEW_ORPHAN} "
        "THEN NULL "
        f"WHEN s.{OVERVIEW_COLUMN} IN ({OVERVIEW_LINK}, {OVERVIEW_CONNECTOR}) AND NOT {link} "
        "THEN 12 "
        f"WHEN s.{OVERVIEW_COLUMN} = {OVERVIEW_SPUR} THEN CASE WHEN NOT ({calm}) THEN {rung} END "
        f"WHEN ({outside}) AND NOT {link} THEN 12 ELSE {rung} END"
    )


def _opening_view(zoom: int) -> str:
    """What the map keeps of the tiles below zoom 12, over `s`: `openingViewKeeps`
    (frontend/src/stressStyle.js) in SQL, so change both."""
    from core import stress_tiles

    popular = f"s.{BIKE_POPULAR_COLUMN}"
    facility = f"COALESCE(s.{FACILITY_SHOWN_COLUMN}, s.{FACILITY_COLUMN})"
    long_way = (
        f"({stress_tiles.trail_name_rule(True, True)}) IS NOT NULL "
        f"OR cardinality(s.{CAR_FREE_COLUMN}) > 0"
    )
    if zoom < LONG_TRAILS_MAX_ZOOM:
        return f"({popular} = 3 OR {long_way})"
    return (
        f"({popular} <> {POPULAR_PRIORITY_MIN_CLASS} OR {facility} IN ('path', 'protected') "
        f"OR {long_way})"
    )


# Further out than this the map keeps only the named trails, the top corridors and the car-free
# roads (frontend/src/stressStyle.js).
LONG_TRAILS_MAX_ZOOM = 10

STRAY_MIN_M = 1609.344  # a mile

# THE WIDEST TRAILS VIEW. Zoom 9 and further out draws only the longer trails, by zoom
# (LONG_TRAIL_MIN_MI). Stephen, 2027-01-02: "have options for more trimming at say zoom 9 or so",
# and of the three shown the pick was "Trails of 3+ miles"; then "Perhaps trim to just the longer
# trails at even higher zooms", read as further out. The 6 and 10 are our default, unmeasured.
# A trail's length is that of its ways of one name ("Trail", "Towpath" or "Path" at its end aside,
# so the C&O is one), those within LONG_TRAIL_GAP_DEG of each other counted together, so a gap at a
# road or a bridge does not cut it short. Its stretches on a street count, drawn or not (Stephen,
# the same day: "Some have short road sections, but should still be counted"), up to as much
# again as its path (LONG_TRAIL_WITH_ROAD), so a downtown street with a stretch of cycle track is no
# trail. A short bit under another name that fills such a gap stays, if no more than half of it is
# road, and no bit of a long trail is a stray there. The top corridors on streets and the car-free
# roads wait for zoom 10. The gap and the road share are our default, unmeasured.
LONG_TRAIL_MIN_MI = {9: 3, 8: 6, 7: 10}
LONG_TRAIL_GAP_DEG = 0.03  # about 2 miles
LONG_TRAIL_WITH_ROAD = 2

_SHORT_TRAILS = """
WITH ways AS (
    SELECT s.*, (({where}) AND ({drawn_from}) = 12 AND {opening_view} AND s.{column} = 0)
        IS TRUE AS shown
    FROM {schema}.segment AS s WHERE s.map_class = 'road'
), drawn AS MATERIALIZED (
    -- What the map draws there, and the trails' road sections that it does not: those only count.
    SELECT s.id, s.geometry, s.shown, ST_Length(s.geometry::geography) AS m,
        regexp_replace(s.{name}, ' (Trail|Towpath|Path)$', '') AS trail,
        s.shown AND ({trail}) IS NOT NULL AS is_trail,
        COALESCE(s.{run}, 0) AS run
    FROM ways AS s
    WHERE s.shown OR (s.{name} IS NOT NULL AND {facility} <> 'path')
), pieces AS (
    SELECT *, ST_ClusterDBSCAN(geometry, eps := %(gap)s, minpoints := 1)
            OVER (PARTITION BY trail) AS piece,
        ST_ClusterDBSCAN(geometry, eps := %(touch)s, minpoints := 1)
            OVER (PARTITION BY trail) AS bit
    FROM drawn WHERE trail IS NOT NULL
), lengths AS MATERIALIZED (
    SELECT id, geometry, shown, trail, bit, m, is_trail,
        greatest(max(run) FILTER (WHERE is_trail) OVER w,
                 least(sum(m) OVER w,
                     %(with_road)s * COALESCE(sum(m) FILTER (WHERE is_trail) OVER w, 0)))
            >= %(long)s AS long
    FROM pieces WINDOW w AS (PARTITION BY trail, piece)
), between AS (
    -- A short bit that runs from one place on the long trails to another, under its own name.
    SELECT b.trail, b.bit
    FROM (SELECT trail, bit, ST_Collect(geometry) AS g, sum(m) AS m,
                 ST_Expand(ST_Extent(geometry)::geometry, %(touch)s) AS box
          FROM lengths WHERE NOT long GROUP BY trail, bit
          HAVING sum(m) <= %(with_road)s * sum(m) FILTER (WHERE is_trail)) AS b
    JOIN lengths AS l ON l.long AND l.shown AND l.geometry && b.box
        AND ST_DWithin(l.geometry, b.g, %(touch)s)
    GROUP BY b.trail, b.bit, b.m
    HAVING ST_Length(ST_BoundingDiagonal(ST_Collect(ST_ClosestPoint(b.g, l.geometry)))::geography)
        >= b.m / 2
)
UPDATE {schema}.segment AS s SET {column} = %(zoom)s
FROM drawn AS d LEFT JOIN lengths AS l USING (id)
WHERE s.id = d.id AND d.shown AND (l.long OR EXISTS (
    SELECT 1 FROM between AS b WHERE b.trail = l.trail AND b.bit = l.bit)) IS NOT TRUE
"""

# The zoomed-out ways in pieces under STRAY_MIN_M, or of connectors alone (minor trails aside).
# Ways the map hides there (`_drawn_from`, `_opening_view`: orphans, sidewalks, ramps, a busy
# road beside its own bikeway) and ways already left out nearer in anchor nothing.
_STRAYS = """
WITH drawn AS (
    SELECT s.id, s.geometry, ST_Length(s.geometry::geography) AS m, s.{overview} AS overview,
        {minor} AS minor
    FROM {schema}.segment AS s
    WHERE s.map_class = 'road' AND ({where})
        AND ({drawn_from}) = 12 AND {opening_view} AND s.{column} = 0
), pieces AS (
    SELECT id, m, overview, minor,
        ST_ClusterDBSCAN(geometry, eps := %(touch)s, minpoints := 1) OVER () AS piece
    FROM drawn
), short AS (
    SELECT piece FROM pieces GROUP BY piece
    HAVING sum(m) < %(stray_min)s OR bool_and(overview = {connector} AND NOT minor)
)
UPDATE {schema}.segment AS s SET {column} = %(zoom)s
FROM pieces AS p JOIN short USING (piece)
WHERE s.id = p.id AND s.{column} = 0
"""


@stage_timing.step
def mark_strays(schema: str) -> dict[int, int]:
    """Set `stray_zoom` (STRAY_ZOOM_COLUMN): a way the z11 tiles draw in a piece under
    STRAY_MIN_M is left out at z11 and below (11); else one the z10 map draws in such a piece
    is left out at z7-10 (10). So is a piece of connectors alone. The owner, 2026-10-23,
    circling short bits at zoom 10-11: "These bits too".
    First, at each zoom, the lines few commuters would ride (`commuter_streets.hide`) and, at
    zoom 9 and further out, all but the long trails (_SHORT_TRAILS: 9, 8 and 7).
    Returns the rows at each zoom, for the log."""
    from django.db import connection

    from core import stress_tiles

    from .bikeshare_corridors import TOUCH_DEG
    from .writers import refuse_live_schema

    validate_schema_name(schema)
    refuse_live_schema(schema)
    with connection.cursor() as cursor:
        optional = _columns(cursor, schema)
        stats = {}
        for zoom, level in (
            (11, stress_tiles.TRAILS_NEAR),
            (10, stress_tiles.TRAILS),
            (9, stress_tiles.TRAILS),
            (8, stress_tiles.TRAILS),
            (7, stress_tiles.TRAILS),
        ):
            long_mi = LONG_TRAIL_MIN_MI.get(zoom)
            # The long-trail rule leaves every street out by itself.
            hidden = 0 if long_mi else commuter_streets.hide(cursor, schema, zoom)
            where, _ = stress_tiles.zoomed_out_where(level, optional)
            # The country roads that zoom draws join its bits up, and their own scraps are strays.
            rural = stress_tiles.rural_roads(level, optional)
            if rural and zoom >= level.rural_min_zoom:
                where = f"{where} OR {rural}"
            drawn = {
                "schema": schema,
                "where": where,
                "column": STRAY_ZOOM_COLUMN,
                "drawn_from": _drawn_from(optional, "true", corridors=True),
                "opening_view": _opening_view(zoom),
            }
            if long_mi:
                cursor.execute(
                    _SHORT_TRAILS.format(
                        name=TRAIL_NAME_COLUMN,
                        facility=f"COALESCE(s.{FACILITY_SHOWN_COLUMN}, s.{FACILITY_COLUMN})",
                        trail=stress_tiles.trail_name_rule(True, False),
                        run=TRAIL_RUN_COLUMN,
                        **drawn,
                    ),
                    {
                        "gap": LONG_TRAIL_GAP_DEG,
                        "long": long_mi * 1609.344,
                        "touch": TOUCH_DEG,
                        "with_road": LONG_TRAIL_WITH_ROAD,
                        "zoom": zoom,
                    },
                )
                stats[zoom] = hidden + cursor.rowcount
                continue
            cursor.execute(
                _STRAYS.format(
                    **drawn,
                    overview=OVERVIEW_COLUMN,
                    connector=OVERVIEW_CONNECTOR,
                    minor=_MINOR_TRAIL_SQL,
                ),
                {"touch": TOUCH_DEG, "stray_min": STRAY_MIN_M, "zoom": zoom},
            )
            stats[zoom] = hidden + cursor.rowcount
    return stats


# THE STRAY BITS AT ZOOM 12-13. `mark` finds the pieces of the whole bike network that join
# nothing, but at z12 and z13 the map draws only part of it in a city grid: a painted lane waits
# for z13, and a busy street that is no main corridor and every plain street for z14. So a bit
# joined to the rest only through ways not drawn yet floated alone (the owner, 2026-12-27:
# "There's still these tiny little bits that show up on higher zooms"). Here each zoom's own
# drawn ways are cut into pieces, and one under ORPHAN_MIN_M is left out until the next zoom that
# joins it up. Ways within STRAY_TOUCH_DEG count as joined: at these zooms the gap does not show.
STRAY_TOUCH_DEG = 0.00025  # about 25 m (80 ft), 2 pixels at z12; our default, unmeasured
STREET_STRAY_ZOOMS = (13, 12)

# Every way that z12 or z13 draws, with the first of them that does.
_STREETS_DRAWN = """
DROP TABLE IF EXISTS pg_temp.bike_network_drawn;
CREATE TEMP TABLE bike_network_drawn AS
WITH ways AS (
    SELECT s.id, floor(ST_X(p.start) / {cell}) AS cx, floor(ST_Y(p.start) / {cell}) AS cy,
        ST_Length(ST_Transform(s.geometry, 3857)) AS road_m
    FROM {schema}.segment AS s,
        LATERAL (SELECT ST_Transform(ST_StartPoint(s.geometry), 3857) AS start) AS p
    WHERE s.map_class = 'road'
), cells AS (
    SELECT cx, cy, sum(road_m) AS road_m FROM ways GROUP BY cx, cy
), shown AS (
    SELECT s.id, s.geometry, {drawn_from} AS from_zoom
    FROM {schema}.segment AS s JOIN ways USING (id) JOIN cells USING (cx, cy)
)
SELECT id, geometry, from_zoom, ST_Length(geometry::geography) AS m,
    floor(ST_X(ST_StartPoint(geometry)) / {box})::int AS bx,
    floor(ST_Y(ST_StartPoint(geometry)) / {box})::int AS by
FROM shown WHERE from_zoom IS NOT NULL;
CREATE INDEX ON pg_temp.bike_network_drawn USING gist (geometry);
ANALYZE pg_temp.bike_network_drawn;
"""

# A piece that reaches past the margin is longer than ORPHAN_MIN_M inside it, so a box judges
# every piece of its own rows rightly.
_STREET_STRAYS = """
WITH near AS (
    SELECT id, m, bx = %(bx)s AND by = %(by)s AS own,
        ST_ClusterDBSCAN(geometry, eps := %(touch)s, minpoints := 1) OVER () AS piece
    FROM pg_temp.bike_network_drawn
    WHERE from_zoom <= %(zoom)s
        AND geometry && ST_MakeEnvelope(%(west)s - %(margin)s, %(south)s - %(margin)s,
                                        %(east)s + %(margin)s, %(north)s + %(margin)s, 4326)
), short AS (
    SELECT piece FROM near GROUP BY piece HAVING sum(m) < %(stray_min)s AND bool_or(own)
)
UPDATE {schema}.segment AS s SET {column} = %(zoom)s
FROM near JOIN short USING (piece)
WHERE s.id = near.id AND near.own AND s.{column} < %(zoom)s
"""


@stage_timing.step
def mark_street_strays(schema: str) -> dict[int, int]:
    """Set `stray_zoom` to 13 or 12 on the bits the z13 or z12 map would draw alone (see
    above). Runs after `mark_strays`. A zoom draws every way a wider one does, but for ramps, so
    a bit stray at one is stray at each wider one too. Returns the rows at each zoom."""
    from django.db import connection

    from core import stress_tiles

    from .writers import refuse_live_schema

    validate_schema_name(schema)
    refuse_live_schema(schema)
    stats = dict.fromkeys(STREET_STRAY_ZOOMS, 0)
    with connection.cursor() as cursor:
        optional = _columns(cursor, schema)
        cursor.execute(
            _STREETS_DRAWN.format(
                schema=schema,
                drawn_from=_drawn_from(optional, f"cells.road_m < {stress_tiles.DENSE_ROAD_M}"),
                cell=stress_tiles.DENSE_CELL_M,
                box=BOX_DEG,
            )
        )
        cursor.execute("SELECT DISTINCT bx, by FROM pg_temp.bike_network_drawn ORDER BY 1, 2")
        for bx, by in cursor.fetchall():
            for zoom in STREET_STRAY_ZOOMS:
                cursor.execute(
                    _STREET_STRAYS.format(schema=schema, column=STRAY_ZOOM_COLUMN),
                    {"bx": bx, "west": bx * BOX_DEG, "east": (bx + 1) * BOX_DEG,
                     "by": by, "south": by * BOX_DEG, "north": (by + 1) * BOX_DEG,
                     "margin": MARGIN_DEG, "touch": STRAY_TOUCH_DEG,
                     "stray_min": ORPHAN_MIN_M, "zoom": zoom},
                )  # fmt: skip
                stats[zoom] += cursor.rowcount
        cursor.execute("DROP TABLE pg_temp.bike_network_drawn")
    return stats


def remark_strays(schema: str) -> dict[int, int]:
    """Both passes again, from nothing, on a map already built and waiting in staging
    (`manage.py mark_stray_bits`), all or nothing. A table built before zoom 12-13 were marked has
    a check that refuses 12 and 13, and one before zoom 7 and 8 refuses those, so it is replaced."""
    from django.db import connection, transaction

    from .writers import refuse_live_schema

    validate_schema_name(schema)
    refuse_live_schema(schema)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                f"ALTER TABLE {schema}.segment "
                f"DROP CONSTRAINT IF EXISTS segment_{STRAY_ZOOM_COLUMN}_check, "
                f"ADD CONSTRAINT segment_{STRAY_ZOOM_COLUMN}_check "
                f"CHECK ({STRAY_ZOOM_COLUMN} = 0 OR {STRAY_ZOOM_COLUMN} BETWEEN 7 AND 13)"
            )
            cursor.execute(
                f"UPDATE {schema}.segment SET {STRAY_ZOOM_COLUMN} = 0 "
                f"WHERE {STRAY_ZOOM_COLUMN} <> 0"
            )
        commuter_streets.show(schema)
        return mark_strays(schema) | mark_street_strays(schema)


# THE TRAILS JOINED UP ZOOMED OUT ("make connections across from the MBT to Rock Creek trail
# and to the anactostia riverwalk trail system. Include the minor trails and connections to
# them."). What the z11 tiles draw (`core.stress_tiles.zoomed_out_where`) and every off-road
# path (a minor trail) fall into connected pieces; from each piece the calmest way to the
# nearest other piece (CONNECT_COST, by tier; sidewalks left out) no costlier than
# CONNECT_MAX_M, or MAJOR_CONNECT_MAX_M between two pieces of a mile or more (STRAY_MIN_M), is
# marked OVERVIEW_CONNECTOR, and so is every minor trail in a piece that then reaches a mile.
CONNECT_COST = {1: 1.0, 2: 1.15, 3: 2.0, 4: 4.0}
CONNECT_MAX_M = 800.0
MAJOR_CONNECT_MAX_M = 3000.0
# The margin round each box for those searches: about 2.1 mi (3.4 km) east-west.
CONNECT_MARGIN_DEG = 0.04

_MINOR_TRAIL_SQL = (
    f"(COALESCE(s.{FACILITY_SHOWN_COLUMN}, s.{FACILITY_COLUMN}) = 'path'"
    f" AND NOT s.{MTB_ONLY_COLUMN})"
)

_PIECES_OUT = """
WITH drawn AS (
    SELECT s.id, s.geometry, ST_Length(s.geometry::geography) AS m, ({where}) AS kept
    FROM {schema}.segment AS s
    WHERE s.map_class = 'road' AND (({where}) OR {minor})
), pieces AS (
    SELECT id, m, kept,
           ST_ClusterDBSCAN(geometry, eps := %(touch)s, minpoints := 1) OVER () AS piece
    FROM drawn
)
SELECT id, kept, piece, sum(m) OVER (PARTITION BY piece) FROM pieces
"""


def _connect_box(graph: Graph, piece_of: dict[int, int], metres: dict[int, float]):
    """The calmest ways from each piece with rows of the box's own to its nearest other piece
    within CONNECT_MAX_M and, for a piece of a mile or more, to its nearest such piece within
    MAJOR_CONNECT_MAX_M (through any smaller piece on the way): (cost, piece, piece, rows)."""
    adjacent: dict = defaultdict(list)
    node_piece: dict = {}
    for row, a, b, m in graph.pieces:
        piece = piece_of.get(row)
        if piece is not None:
            node_piece[a] = node_piece[b] = piece
            adjacent[a].append((b, 0.0, row))
            adjacent[b].append((a, 0.0, row))
            continue
        cost = CONNECT_COST.get(graph.tier[row])
        if row in graph.sidewalk or cost is None:
            continue
        adjacent[a].append((b, m * cost, row))
        adjacent[b].append((a, m * cost, row))
    nodes_of: dict = defaultdict(list)
    for node, piece in node_piece.items():
        nodes_of[piece].append(node)
    found = []
    for piece in sorted({piece_of[row] for row in graph.own if row in piece_of}):
        searches = [(CONNECT_MAX_M, False)]
        if metres[piece] >= STRAY_MIN_M:
            searches.append((MAJOR_CONNECT_MAX_M, True))
        for limit, major in searches:
            best = dict.fromkeys(nodes_of[piece], 0.0)
            came: dict = {}
            queue = [(0.0, n) for n in nodes_of[piece]]
            heapq.heapify(queue)
            while queue:
                d, node = heapq.heappop(queue)
                if d > best.get(node, float("inf")):
                    continue
                other = node_piece.get(node)
                if other is not None and other != piece:
                    if not major or metres[other] >= STRAY_MIN_M:
                        rows = set()
                        while node in came:
                            node, row = came[node]
                            if row not in piece_of:
                                rows.add(row)
                        found.append((d, piece, other, frozenset(rows)))
                        break
                for nxt, cost, row in adjacent[node]:
                    nd = d + cost
                    if nd <= limit and nd < best.get(nxt, float("inf")):
                        best[nxt] = nd
                        came[nxt] = (node, row)
                        heapq.heappush(queue, (nd, nxt))
    return found


@stage_timing.step
def connect(schema: str) -> dict[str, int]:
    """Mark OVERVIEW_CONNECTOR on the staging table (see above): the ways found in every box
    are joined shortest first (so the result does not hang on the order the boxes are read),
    and kept only where the pieces they join reach STRAY_MIN_M. Returns the rows marked."""
    from django.db import connection

    from core import stress_tiles

    from .bikeshare_corridors import TOUCH_DEG
    from .writers import refuse_live_schema

    validate_schema_name(schema)
    refuse_live_schema(schema)
    with connection.cursor() as cursor:
        optional = _columns(cursor, schema)
        where, _ = stress_tiles.zoomed_out_where(stress_tiles.TRAILS_NEAR, optional)
        cursor.execute(
            _PIECES_OUT.format(schema=schema, where=where, minor=_MINOR_TRAIL_SQL),
            {"touch": TOUCH_DEG},
        )
        piece_of: dict[int, int] = {}
        metres: dict[int, float] = {}
        minor: dict[int, int] = {}
        for row, kept, piece, piece_m in cursor.fetchall():
            piece_of[row] = piece
            metres[piece] = float(piece_m)
            if not kept:
                minor[row] = piece
        sql = _GRAPH.format(
            schema=schema,
            network=NETWORK_SQL,
            sidewalk=SIDEWALK_SQL,
            mtb=MTB_ONLY_COLUMN,
        )
        candidates = []
        for graph in _graphs(cursor, schema, sql, CONNECT_MARGIN_DEG):
            candidates += _connect_box(graph, piece_of, metres)
    parent: dict[int, int] = {}
    total = dict(metres)

    def find(a: int) -> int:
        while parent.setdefault(a, a) != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    taken = []
    for _, a, b, rows in sorted(candidates, key=lambda c: (c[0], c[1], c[2])):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
            total[ra] += total[rb]
            taken.append((a, rows))
    ways = {row for a, rows in taken if total[find(a)] >= STRAY_MIN_M for row in rows}
    trails = {row for row, piece in minor.items() if total[find(piece)] >= STRAY_MIN_M}
    with connection.cursor() as cursor:
        cursor.execute(
            f"UPDATE {schema}.segment SET {OVERVIEW_COLUMN} = {OVERVIEW_CONNECTOR} "
            f"WHERE id = ANY(%s::bigint[])",
            [sorted(ways | trails)],
        )
    return {"connecting ways": len(ways), "minor trails": len(trails)}


# THE MAIN WAYS OF THE TRAIL NETWORK. `connect` keeps every off-road path that touches the trails,
# so Columbia and Reston, where every cul-de-sac has one, drew as a bramble (the owner, 2026-12-27:
# "this keeps looking like a jumbled mess"; "Other dense areas too"). One rule for every place,
# with one length T, tells the main ways from the side paths, over the ways the z11 tiles draw by
# their own rule (the long trails, the popular corridors, the long calm roads), the connectors and
# every other off-road path:
#   1. What the z11 tiles draw by their own rule is main. A connected piece with none of it starts
#      from its longest through way, where that is T or longer.
#   2. The way to the point farthest from everything drawn so far is main, again and again, while
#      that point is T or more away. So no side path shorter than T is, and a main one runs to
#      its end.
#   3. So is a way left out between two drawn points where going round by the drawn ways is T or
#      more longer, or where nothing drawn joins them ("make connections across from the MBT to
#      Rock Creek trail").
# A way the z11 map hides (`_drawn_from`, `_opening_view`, as for the stray bits) is in none of it:
# it neither counts as drawn nor carries a join. A calm road that z11 draws and z10 does not may
# still stand in for a join at z10; accepted.
# T by zoom (11 stands for every zoom further out) halves as the map's scale doubles, so it stays
# about as long on the screen. Our defaults, unmeasured. Each zoom starts from the one before.
MAIN_REACH_M = {11: 1609.344, 12: 804.672, 13: 402.336}  # 1, 1/2 and 1/4 mile
# A way is measured in parts of at most this, so the middle of a long one counts as a point too.
MAIN_PART_M = 200.0
# The connected pieces are read and marked in batches of about this many ways, to bound memory; a
# bigger piece is one batch. Our default.
MAIN_BATCH_WAYS = 100_000

_MAIN_WAYS = """
DROP TABLE IF EXISTS pg_temp.main_way;
CREATE TEMP TABLE main_way AS
SELECT s.id, COALESCE(({where}), false) AS seed,
       ST_ClusterDBSCAN(s.geometry, eps := {touch}, minpoints := 1) OVER () AS piece
FROM {schema}.segment AS s
WHERE s.map_class = 'road' AND ({drawn_from}) = 12 AND {opening_view}
  AND (({where}) OR {minor} OR s.{overview} = {connector});
CREATE INDEX ON pg_temp.main_way (piece);
ANALYZE pg_temp.main_way;
"""


class _Network:
    """Ways as nodes and parts (MAIN_PART_M), with each node's distance to the nearest drawn one.
    `rows`: (way, main already, x, y, metres along it), a way's rows together and in order."""

    def __init__(self, rows: Iterable[tuple[int, bool, int, int, float]]) -> None:
        self.ids = array("q")  # way: its segment id, zoom (0 not drawn) and first part
        self.zoom = array("b")
        self.first = array("q")
        self.a, self.b, self.m, self.way = array("q"), array("q"), array("d"), array("q")
        self.x, self.y = array("d"), array("d")  # node: degrees; NaN for a point inside a way
        node_at: dict[tuple[int, int], int] = {}
        seeds = []
        before, before_m = -1, 0.0
        for row, seed, kx, ky, at_m in rows:
            node = node_at.get((kx, ky))
            if node is None:
                node = node_at[(kx, ky)] = self._node(kx / _GRID, ky / _GRID)
            if not self.ids or self.ids[-1] != row:
                if seed:
                    seeds.append(len(self.ids))
                self.ids.append(row)
                self.zoom.append(0)
                self.first.append(len(self.m))
            else:
                metres = float(at_m) - before_m
                parts = max(1, math.ceil(metres / MAIN_PART_M))
                for part in range(parts):
                    end = node if part == parts - 1 else self._node(math.nan, math.nan)
                    if end != before:
                        self.a.append(before)
                        self.b.append(end)
                        self.m.append(metres / parts)
                        self.way.append(len(self.ids) - 1)
                    before = end
            before, before_m = node, float(at_m)
        self.first.append(len(self.m))
        del node_at
        self.parts: list[list[int]] = [[] for _ in self.x]
        for part, (a, b) in enumerate(zip(self.a, self.b, strict=True)):
            self.parts[a].append(part)
            self.parts[b].append(part)
        nodes = range(len(self.x))
        self.away = array("d", [math.inf]) * len(nodes)  # metres to the nearest drawn node ...
        self.nearest = array("q", nodes)  # ... which it is ...
        self.back = array("q", [-1]) * len(nodes)  # ... and the part towards it
        self.group = array("q", nodes)  # union-find: the nodes the drawn ways join
        self.queue: list[tuple[float, int]] = []
        for way in seeds:
            self._draw(way, min(MAIN_REACH_M))

    def _node(self, x: float, y: float) -> int:
        self.x.append(x)
        self.y.append(y)
        return len(self.x) - 1

    def _find(self, node: int) -> int:
        group = self.group
        while group[node] != node:
            group[node] = group[group[node]]
            node = group[node]
        return node

    def _draw(self, way: int, zoom: int) -> None:
        if self.zoom[way]:
            return
        self.zoom[way] = zoom
        for part in range(self.first[way], self.first[way + 1]):
            a, b = self.a[part], self.b[part]
            self.group[self._find(a)] = self._find(b)
            for node in (a, b):
                if self.away[node] > 0:
                    self.away[node], self.nearest[node] = 0.0, node
                    heapq.heappush(self.queue, (0.0, node))

    def _spread(self) -> None:
        """Bring `away` up to date with what was drawn since."""
        away, queue = self.away, self.queue
        while queue:
            d, node = heapq.heappop(queue)
            if d > away[node]:
                continue
            for part in self.parts[node]:
                other = self.a[part] + self.b[part] - node
                if d + self.m[part] < away[other]:
                    away[other] = d + self.m[part]
                    self.nearest[other], self.back[other] = self.nearest[node], part
                    heapq.heappush(queue, (away[other], other))

    def _way_back(self, node: int) -> list[int]:
        """The ways from `node` to the nearest drawn node."""
        found = []
        while self.away[node] > 0:
            part = self.back[node]
            found.append(self.way[part])
            node = self.a[part] + self.b[part] - node
        return found

    def _sweep(self, start: int) -> tuple[float, int, list[int], Iterable[int]]:
        """The node farthest from `start`: (metres, node, the ways to it, every node reached)."""
        best, back, queue = {start: 0.0}, {}, [(0.0, start)]
        d, node = 0.0, start
        while queue:
            d_next, at = heapq.heappop(queue)
            if d_next > best[at]:
                continue
            d, node = d_next, at
            for part in self.parts[at]:
                other = self.a[part] + self.b[part] - at
                if d + self.m[part] < best.get(other, math.inf):
                    best[other], back[other] = d + self.m[part], part
                    heapq.heappush(queue, (best[other], other))
        end, ways = node, []
        while node != start:
            ways.append(self.way[back[node]])
            node = self.a[back[node]] + self.b[back[node]] - node
        return d, end, ways, best

    def _throughs(self) -> list[tuple[float, list[int]]]:
        """The longest through way of each piece with nothing drawn: (metres, ways)."""
        found, seen = [], bytearray(len(self.x))
        for start in range(len(self.x)):
            if seen[start] or self.away[start] < math.inf:
                continue
            _, end, _, piece = self._sweep(start)
            for node in piece:
                seen[node] = 1
            metres, _, ways, _ = self._sweep(end)
            found.append((metres, ways))
        return found

    def _round_within(self, start: int, end: int, limit: float) -> bool:
        """Whether drawn ways go from `start` to `end` in less than `limit` metres."""
        lat = 111_000.0  # a little under a degree's metres, so never more than the way itself
        lon = lat * math.cos(math.radians(self.y[end])) if self.y[end] == self.y[end] else 0.0
        best, queue = {start: 0.0}, [(0.0, start)]
        while queue:
            d, node = heapq.heappop(queue)
            if node == end:
                return True
            if d > best[node]:
                continue
            for part in self.parts[node]:
                if not self.zoom[self.way[part]]:
                    continue
                other = self.a[part] + self.b[part] - node
                far = d + self.m[part]
                if far >= limit or far >= best.get(other, math.inf):
                    continue
                straight = math.hypot(
                    (self.x[other] - self.x[end]) * lon, (self.y[other] - self.y[end]) * lat
                )
                if far + straight >= limit:  # never so where either is NaN
                    continue
                best[other] = far
                heapq.heappush(queue, (far, other))
        return False

    def _joins(self, zoom: int, reach: float) -> None:
        shortest: dict[tuple[int, int], tuple[float, int]] = {}
        for part, metres in enumerate(self.m):
            a, b = self.a[part], self.b[part]
            if self.zoom[self.way[part]] or self.nearest[a] == self.nearest[b]:
                continue
            ends = (self.nearest[a], self.nearest[b])
            pair = (min(ends), max(ends))
            join = (self.away[a] + metres + self.away[b], part)
            if join[0] < math.inf and join < shortest.get(pair, (math.inf, 0)):
                shortest[pair] = join
        for (metres, part), (start, end) in sorted((j, pair) for pair, j in shortest.items()):
            if self._find(start) == self._find(end) and self._round_within(
                start, end, metres + reach
            ):
                continue
            ways = self._way_back(self.a[part]) + self._way_back(self.b[part])
            for way in [*ways, self.way[part]]:
                self._draw(way, zoom)

    def main(self) -> dict[int, int]:
        """Each main way's zoom."""
        self._spread()
        throughs = self._throughs()
        for zoom, reach in sorted(MAIN_REACH_M.items()):
            for metres, ways in throughs:
                if metres >= reach:
                    for way in ways:
                        self._draw(way, zoom)
            self._spread()
            far = [(-d, node) for node, d in enumerate(self.away) if reach <= d < math.inf]
            heapq.heapify(far)
            while far:
                d, node = heapq.heappop(far)
                now = self.away[node]
                if now != -d:  # nearer since: back in its place
                    if now >= reach:
                        heapq.heappush(far, (-now, node))
                    continue
                for way in self._way_back(node):
                    self._draw(way, zoom)
                self._spread()
            self._joins(zoom, reach)
            self._spread()
        return {self.ids[way]: zoom for way, zoom in enumerate(self.zoom) if zoom}


@stage_timing.step
def mark_main(schema: str) -> dict[int, int]:
    """Set `main_zoom` (MAIN_ZOOM_COLUMN; see above) on the staging table, after `connect` and
    `mark`, and before `mark_strays`, which reads it. An off-road path that is main from z11 and
    that the z11 tiles would not draw, being in a piece too short for `connect`, becomes an
    OVERVIEW_CONNECTOR, so they do. Returns the rows at each zoom."""
    from django.db import connection, transaction

    from core import stress_tiles

    from .bikeshare_corridors import TOUCH_DEG
    from .writers import refuse_live_schema

    validate_schema_name(schema)
    refuse_live_schema(schema)
    stats = dict.fromkeys(MAIN_REACH_M, 0)
    # One transaction: a server-side cursor needs it.
    with transaction.atomic(), connection.cursor() as cursor:
        # The z11 tiles' own rule, without the connectors.
        optional = _columns(cursor, schema)
        where, _ = stress_tiles.zoomed_out_where(
            stress_tiles.TRAILS_NEAR, optional - {OVERVIEW_COLUMN}
        )
        cursor.execute(
            _MAIN_WAYS.format(
                schema=schema,
                where=where,
                touch=TOUCH_DEG,
                drawn_from=_drawn_from(optional, "true", corridors=True),
                opening_view=_opening_view(min(MAIN_REACH_M)),
                overview=OVERVIEW_COLUMN,
                minor=_MINOR_TRAIL_SQL,
                connector=OVERVIEW_CONNECTOR,
            )
        )
        cursor.execute("SELECT piece, count(*) FROM pg_temp.main_way GROUP BY piece ORDER BY piece")
        batches: list[list[int]] = []  # first piece, last piece, ways
        for piece, ways in cursor.fetchall():
            if batches and batches[-1][2] + ways <= MAIN_BATCH_WAYS:
                batches[-1][1:] = [piece, batches[-1][2] + ways]
            else:
                batches.append([piece, piece, ways])
        for first, last, _ in batches:
            only = (
                " AND s.id IN (SELECT id FROM pg_temp.main_way "
                f"WHERE piece BETWEEN {first} AND {last})"
            )
            cursor.execute(
                _VERTICES.format(schema=schema, mtb=MTB_ONLY_COLUMN, grid=_GRID, only=only)
            )
            with connection.connection.cursor(name="main_ways") as rows:
                rows.itersize = 20_000
                rows.execute(
                    "SELECT v.id, w.seed, v.kx, v.ky, v.at_m FROM pg_temp.bike_network_vertex AS v "
                    "JOIN pg_temp.main_way AS w ON w.id = v.id ORDER BY v.id, v.n"
                )
                found = _Network(rows).main()
            cursor.execute(
                f"UPDATE {schema}.segment AS s SET {MAIN_ZOOM_COLUMN} = v.zoom, "
                f"{OVERVIEW_COLUMN} = CASE WHEN v.zoom = {min(MAIN_REACH_M)} AND NOT w.seed "
                f"THEN {OVERVIEW_CONNECTOR} ELSE s.{OVERVIEW_COLUMN} END "
                "FROM unnest(%s::bigint[], %s::smallint[]) AS v (id, zoom) "
                "JOIN pg_temp.main_way AS w ON w.id = v.id WHERE s.id = v.id",
                [list(found), list(found.values())],
            )
            for zoom in found.values():
                stats[zoom] += 1
        cursor.execute("DROP TABLE pg_temp.main_way; DROP TABLE IF EXISTS "
                       "pg_temp.bike_network_vertex")  # fmt: skip
    return stats


def _columns(cursor, schema: str) -> frozenset[str]:
    cursor.execute(
        "SELECT array_agg(column_name::text) FROM information_schema.columns "
        "WHERE table_schema = %s AND table_name = 'segment'",
        [schema],
    )
    return frozenset(cursor.fetchone()[0] or ())
