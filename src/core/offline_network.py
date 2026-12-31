"""The road network around a route, for the phone to search with no signal (off-grid riding;
Stephen, 2026-11-12: "the one mile would be a default, with a whole region pack an optional
download").

Reads the live `offline_way` table (`pipeline.offline_network`), takes the ways within
`CORRIDOR_M` of the route's line, cuts them at the junctions among them, and answers in the format
frontend lib/offlineRouter.ts reads (v1). Map data for an area: nothing about the rider is kept or
logged.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from itertools import chain

from django.conf import settings
from django.db import DatabaseError, connection, transaction

from pipeline.offline_network import AVOID_LEVEL2, OfflineWay, split_edges
from pipeline.offline_turns import PRICES_FILE, read_prices_of, turns_of
from pipeline.schema import validate_schema_name
from routemaker import calm

from . import offline_packs, presets

VERSION = 1
# Coordinates as whole millionths of a degree (lib/offlineRouter.ts GRAPH_DEG).
SCALE = 1_000_000
# About a mile either side of the line (Stephen, 2026-11-12: "the one mile would be a default").
CORRIDOR_M = 1609
# At most this many ways in one answer, nearest the line first, so a long ride through the city
# stays a download of a few MB and a bounded read. Our default, unmeasured.
MAX_WAYS = 25_000
# The line is simplified to about this (degrees, about 100 ft north to south; our default,
# unmeasured) before the search, so a long route's
# thousands of points do not slow the corridor query; a mile's width hides the difference.
SIMPLIFY_DEG = 0.0003
# At most this many points of the route's line in a request (the phone sends at most 1,500,
# frontend lib/offlineWayBack.ts OFFLINE_LINE_POINTS), so the body stays under MAX_BODY_BYTES.
MAX_LINE_POINTS = 2_000
MAX_BODY_BYTES = 64 * 1024
# The longest line taken, about 250 miles: a double century with room to spare. A longer line
# would only widen the read (a line doubling back on itself covers more ground for its length);
# refused with a 400. Our default, unmeasured.
MAX_LINE_M = 400_000
# The corridor's buffer is cut into pieces of at most this many vertices, so the GiST index finds
# the ways along a long or diagonal route rather than inside its whole bounding box.
SUBDIVIDE_VERTICES = 64
# The longest the corridor read may take before it is given up (the API answers 503). Our default,
# unmeasured.
TIMEOUT_MS = 5000
# A read given up is asked again after this many seconds (the phone asks up to 5 more times;
# our default): each try leaves more of the area in the database's memory. On the beta, 2026-12-24,
# 13 miles answered on the second try and 60 miles on the third.
TOO_SLOW_RETRY_S = 3


class NotBuilt(Exception):
    """The live map was built before the offline network existed: the next rebuild adds it."""


class TooSlow(Exception):
    """The corridor read ran past TIMEOUT_MS."""


def _table(schema: str) -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s) IS NOT NULL", [f"{schema}.offline_way"])
        return bool(cursor.fetchone()[0])


def corridor_ways(
    line: Sequence[tuple[float, float]], width_m: float = CORRIDOR_M
) -> list[OfflineWay]:
    """The ways within `width_m` of the line, at most MAX_WAYS, nearest first."""
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    if not _table(schema):
        raise NotBuilt
    wkt = "LINESTRING(" + ",".join(f"{lon} {lat}" for lon, lat in line) + ")"
    # The buffer in metres (geography), cut into small pieces that the geometry index can match one
    # by one; a way touching two pieces is taken once. The ways found are looked up as an array of
    # ids, never joined back: the planner takes the pieces for 1,000 rows, so it expected most of
    # the table and read all of it for a join (every ride's fetch ran past TIMEOUT_MS on the
    # beta's four-area map, 2026-12-23).
    query = f"""
        WITH route AS (SELECT ST_Simplify(ST_GeomFromText(%s, 4326), %s) AS g),
        pieces AS (
            SELECT ST_Subdivide(ST_Buffer(route.g::geography, %s)::geometry, %s) AS p FROM route
        )
        SELECT w.osm_way_id, w.node_ids, ST_AsText(w.geometry), w.level2, w.flags,
               w.direction, w.name
        FROM {schema}.offline_way AS w, route
        WHERE w.osm_way_id = ANY (ARRAY(
            SELECT DISTINCT near.osm_way_id
            FROM pieces JOIN {schema}.offline_way AS near ON ST_Intersects(near.geometry, pieces.p)
        ))
        ORDER BY w.geometry <-> route.g
        LIMIT %s
    """
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SELECT set_config('statement_timeout', %s, true)", [str(TIMEOUT_MS)])
            # The same estimate would have every fetch compiled, longer than most take to run.
            cursor.execute("SELECT set_config('jit', 'off', true)")
            cursor.execute(query, [wkt, SIMPLIFY_DEG, width_m, SUBDIVIDE_VERTICES, MAX_WAYS])
            rows = cursor.fetchall()
    except DatabaseError as error:
        if "statement timeout" in str(error) or "canceling statement" in str(error):
            raise TooSlow from error
        raise
    return ways_of(rows)


def ways_of(rows) -> list[OfflineWay]:
    """The ways of rows read as (id, node ids, WKT line, level2, flags, direction, name)."""
    return [
        OfflineWay(
            osm_id=int(way_id),
            node_ids=tuple(int(n) for n in node_ids),
            coordinates=_points(text),
            level2=int(level2),
            flags=int(flags),
            direction=int(direction),
            name=name,
        )
        for way_id, node_ids, text, level2, flags, direction, name in rows
    ]


def _points(wkt: str) -> tuple[tuple[float, float], ...]:
    inner = wkt[wkt.index("(") + 1 : wkt.rindex(")")]
    return tuple((float(x), float(y)) for x, y in (pair.split() for pair in inner.split(",")))


def graph_of(ways: Sequence[OfflineWay], prices: Mapping[int, bytes] | None = None) -> dict:
    """The network as lib/offlineRouter.ts reads it (v1): nodes, edges of six, shapes, names; and,
    where there are any, what its junctions cost (`turns`, `pipeline.offline_turns`)."""
    prices = prices or {}
    edges = split_edges(ways, prices)
    index: dict[int, int] = {}
    nodes: list[int] = []
    names: list[str] = []
    name_at: dict[str, int] = {}
    flat: list[int] = []
    shapes: list[list[int] | int] = []
    ends: list[tuple[int, int, int]] = []

    def node(osm_id: int, point: tuple[float, float]) -> int:
        at = index.get(osm_id)
        if at is None:
            at = index[osm_id] = len(nodes) // 2
            nodes.extend((round(point[0] * SCALE), round(point[1] * SCALE)))
        return at

    for edge in edges:
        a = node(edge.a_node, edge.coordinates[0])
        b = node(edge.b_node, edge.coordinates[-1])
        if edge.name:
            if edge.name not in name_at:
                name_at[edge.name] = len(names)
                names.append(edge.name)
            name = name_at[edge.name]
        else:
            name = -1
        flat.extend((a, b, round(edge.length_m, 1), edge.level2, edge.flags, name))
        for at, after in ((edge.a_node, edge.a_next), (edge.b_node, edge.b_next)):
            if at in prices:
                ends.append((at, edge.way_id, after))
        inner = edge.coordinates[1:-1]
        shapes.append(
            [v for lon, lat in inner for v in (round(lon * SCALE), round(lat * SCALE))]
            if inner
            else 0
        )
    graph = {"v": VERSION, "nodes": nodes, "edges": flat, "shapes": shapes, "names": names}
    turns = turns_of(ends, index, prices)
    return {**graph, "turns": turns} if turns["at"] else graph


def junction_prices_of(ways: Sequence[OfflineWay]) -> dict[int, bytes]:
    """What the junctions among the ways cost, as the no-signal squares have it: from the file
    written beside them. None before a build has written one."""
    built = offline_packs.manifest()
    if built is None:
        return {}
    path = offline_packs.packs_dir() / built["dir"] / PRICES_FILE
    return read_prices_of(path, chain.from_iterable(way.node_ids for way in ways))


def line_length_m(line: Sequence[tuple[float, float]]) -> float:
    """The line's length along the ground, in metres (haversine)."""
    total = 0.0
    for (lon1, lat1), (lon2, lat2) in zip(line, line[1:], strict=False):
        p1, p2 = math.radians(lat1), math.radians(lat2)
        dp, dl = p2 - p1, math.radians(lon2 - lon1)
        a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        total += 2 * 6_371_008.8 * math.asin(min(1.0, math.sqrt(a)))
    return total


def corridor_graph(line: Sequence[tuple[float, float]], width_m: float = CORRIDOR_M) -> dict:
    """The network within `width_m` of the line. NotBuilt before a rebuild has written it;
    TooSlow past TIMEOUT_MS."""
    ways = corridor_ways(line[:MAX_LINE_POINTS], width_m)
    return graph_of(ways, junction_prices_of(ways))


# The slider positions a phone's route far past the most direct one is weighed against, as the
# plan's is (`routing.FIT_STRESS_LADDER`'s under Default's, held equal by a test).
GUARD_STRESS = (40, 0)


def junction_prices(stress: int) -> list[float]:
    """What the phone charges a junction in a no-signal square (`pipeline.offline_junctions`), as
    the plan's score does (`refine.Analysis.score`) at a stress slider position: the share of its
    feet that count, the seconds of quiet riding a red one and an Avoid-rated one add, and the
    metres a longer route may add for each metre of LTS 3 it saves (`refine.worth_ratio`)."""
    from routemaker.avoid_junctions import AVOID_JUNCTION_PENALTY_S

    from . import refine

    return [
        round(refine.intersection_weight(stress), 3),
        round(refine.red_detour_s_for(stress), 1),
        round(AVOID_JUNCTION_PENALTY_S / refine.QUIET_COST_FACTOR, 1),
        round(refine.worth_ratio_at(presets.calm_rate_for(stress), presets.maxcalm_for(stress)), 3),
    ]


def level_factors(
    preset_name: str, stress: int | None = None, carrying: str | None = None
) -> list[float]:
    """By stress level times 2 (index 2 to 10; 0 and 1 unused), the multiple of a stretch's
    riding time the phone's search charges for it: the ride's own calm metres per metre
    (`routemaker.calm.multiplier`), the figure the route ranking and the rolling chart price each
    level at for this ride type and stress slider, so the offline way back prefers the levels the
    server's plan would. Facility classes are left out (the network does not carry them). An
    unknown ride type is priced as Default, and a load the ride type does not take as its own
    first. After the levels come the junctions' prices (`junction_prices`, index 11 to 14), then,
    below the top of the slider, the levels' again at each busier position of the plan's direct
    guard (`GUARD_STRESS`; 11 numbers each, the most direct last)."""
    if preset_name not in presets.PRESETS:
        preset_name = "default"
    own = presets.PRESETS[preset_name].carrying
    if carrying is not None and (own is None or carrying not in own):
        carrying = None
    dial = presets.stress_start(preset_name, carrying) if stress is None else int(stress)
    exposure = presets.exposure_for(preset_name, carrying)
    # No price for LTS 4.5 of its own on Mass Ride, whose routes are not ranked, nor on Novice.
    lts45_extra = preset_name != "mass-ride" and not exposure.lts4_as_avoid
    factors = [*_by_level(dial, exposure, lts45_extra), *junction_prices(dial)]
    if not presets.maxcalm_for(dial):
        for busier in GUARD_STRESS:
            if busier < dial:
                factors += _by_level(busier, exposure, lts45_extra)
    return factors


def _by_level(dial: int, exposure: presets.Exposure, lts45_extra: bool) -> list[float]:
    pricing = calm.Pricing(
        use_roads=presets.use_roads_for(dial),
        rate=presets.calm_rate_for(dial),
        weights=(exposure.lts3, exposure.lts4, exposure.avoid),
        maxcalm=presets.maxcalm_for(dial),
        lts45_extra=lts45_extra,
    )
    factors = [1.0, 1.0]
    for level2 in range(2, AVOID_LEVEL2 + 1):
        tier = 5 if level2 == AVOID_LEVEL2 else level2 // 2
        half = level2 != AVOID_LEVEL2 and level2 % 2 == 1
        value = calm.multiplier(tier, None, pricing, half)
        factors.append(round(max(value or 1.0, 1.0), 3))
    # Avoid costs at least twice LTS 4 offline: the server charges its entry on top of the level
    # (the alley mark and `quiet_cost_s`), which the network does not carry. Our default,
    # unmeasured.
    factors[AVOID_LEVEL2] = max(factors[AVOID_LEVEL2], round(2 * factors[8], 3))
    return factors
