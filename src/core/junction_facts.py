"""What a rated junction's rating rests on (GET /api/junctions/facts).

The owner, 2026-12-09: "The junction dots should have the known input data similar to how we
show data on roadways and should state where things are inferred." A junction's raters were given
its control (the signal or sign the map tags there) and its roads (class, level, lanes, speed,
traffic, one-way, bike facility; docs/stress/briefs/JUNCTION-BRIEF-LEAN.md). The run keeps only
its answers (`JunctionRater`), so this reads the same inputs from the live map: the control the
load kept, and each road meeting at the junction's nodes with the road panel's own facts
(`segment_info.road_facts`), each a record or an estimate. What no map holds (signal timing,
which approaches stop, sight lines) the raters took as the ordinary case, and the answer says so.

Read only. The spot is the dot's own place, in the query string, never logged here.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.db import DatabaseError, connection

from pipeline.schema import validate_schema_name
from routemaker.unnamed import unnamed_name

from . import cards_es
from . import segment_info as info

logger = logging.getLogger(__name__)

# A dot's spot is the junction's own node (junction_raters._BOX_SQL); a route's marker is on its
# line a few metres off. Within this, the nearest rated node is the junction meant (our default).
FIND_M = 25.0
# FIND_M as degrees, with room (a degree of longitude is shorter): the index's box around the spot.
FIND_DEG = 2 * FIND_M / 100_000.0
# A road whose line passes this near one of the junction's nodes meets there (our default).
MEETS_M = 3.0
# The most nodes the router is asked for names at (a divided road's carriageways, a wide
# junction's corners); a node past it names nothing new in practice (our default).
NAMED_NODES = 2
# The most roads listed: a junction with more is a tangle of driveways (our default).
MOST_ROADS = 8
# A road's direction from the junction is read this far along it, from a line that runs at
# least ARM_MIN_M that way (shorter is the line's own end); two within SAME_ARM_DEG are one
# arm. Our defaults, unmeasured: for the card's drawing only.
ARM_M = 20.0
ARM_MIN_M = 4.0
SAME_ARM_DEG = 25.0
# Which arms a bike may not ride in by or out along (a one-way, a bike ban one way), read from
# the router's bicycle edges at the junction's nodes: only where it has at most this many nodes,
# so a divided road's other carriageway is never missed (our default), and an edge is an arm's
# when its heading is within ARM_MATCH_DEG of it (our default, unmeasured).
DIRECTION_NODES = 4
ARM_MATCH_DEG = 45.0
# `located`'s mark that the router did not answer: no more is asked of it for the card.
SILENT = "silent"

# The control the map tags (the run's `control_tagged`), strongest first.
CONTROL_ORDER = ("signal", "stop", "yield", "crosswalk only", "none", "")
CONTROL_WORDS = {
    "signal": "Traffic signal",
    "all-way stop": "All-way stop",
    "stop": "Stop sign",
    "yield": "Yield sign",
    "crosswalk only": "Marked crosswalk, no signal or sign",
}
CONTROL_USE = (
    "At a signal, crossing is mostly a wait. At your own stop or yield sign you wait for a gap: "
    "the busier road's lanes, speed and traffic decide how hard that is."
)
NO_CONTROL_DETAIL = (
    "Nothing is mapped here, so the raters assumed no signal or sign. One mapped in OpenStreetMap "
    f"replaces this at the next rating. {CONTROL_USE}"
)
# Said under every junction's facts: what the raters had no record of (the brief's own list).
ASSUMED = (
    "Not on any map, so assumed ordinary: signal timing, which approaches stop, sight lines, "
    "island width."
)
# Where raters rated it: our trained model gives no waits.
WAITS = " Waits are the raters' estimates."


# An all-way stop (the owner, 2026-12-11: "intersections should list if it's all way stop,
# signalled, give way, etc."): the run tags a stop sign without saying which approaches stop,
# so it is read from the router's edges at a stop node, as the planner reads it
# (core.junctions.control_of): every road approach the router has arriving there carries a stop
# sign, and there are at least ALL_WAY_MIN of them (a T or a crossing; our default). An
# approach is a road's edges arriving within APPROACH_DEG of the node (about 8 m, the router's
# locate radius: OSM often puts the sign on the stop line a few metres short of the node, and
# the router flags the edge ending there) along one heading, within SAME_ARM_DEG. Another
# junction's approaches in reach only make it stricter.
ALL_WAY_MIN = 3
APPROACH_DEG = info.LOCATE_RADIUS_M / 100_000.0


def _all_way(edges: list[dict], node: tuple[float, float]) -> bool:
    """Whether every road approach the router has arriving at the node stops there."""
    from .junctions import AT_END, _car, _flag, _is_road

    approaches: list[list] = []  # [way, heading, stops]
    for e in edges:
        lon, lat, heading = e.get("correlated_lon"), e.get("correlated_lat"), e.get("heading")
        if lon is None or lat is None or heading is None:
            continue
        if abs(lon - node[0]) > APPROACH_DEG or abs(lat - node[1]) > APPROACH_DEG:
            continue
        if float(e.get("percent_along") or 0.0) < AT_END or not _is_road(e):
            continue
        # A way the router says no motor traffic drives (a sidewalk, a path) is no approach.
        if "access" in (e.get("edge") or {}) and not _car(e):
            continue
        way = (e.get("edge_info") or {}).get("way_id")
        stop = _flag(e, "stop_sign")
        for approach in approaches:
            if approach[0] == way and _apart(approach[1], float(heading)) <= SAME_ARM_DEG:
                approach[2] = approach[2] or stop
                break
        else:
            approaches.append([way, float(heading), stop])
    return len(approaches) >= ALL_WAY_MIN and all(a[2] for a in approaches)


def _apart(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return min(d, 360 - d)


def _control_fact(controls: list[str], all_way: bool = False) -> dict:
    tagged = min(
        (c.strip().lower() for c in controls),
        key=lambda c: CONTROL_ORDER.index(c) if c in CONTROL_ORDER else len(CONTROL_ORDER),
        default="",
    )
    if tagged == "stop" and all_way:
        tagged = "all-way stop"
    if tagged in CONTROL_WORDS:
        return info.fact(
            "control",
            "Control",
            CONTROL_WORDS[tagged],
            info.RECORD,
            info.OSM,
            detail=f"Source: {info.OSM}, as tagged when the junction was rated. {CONTROL_USE}",
        )
    return info.fact(
        "control", "Control", "None mapped", info.ESTIMATED, "Not mapped", detail=NO_CONTROL_DETAIL
    )


def _control_key(controls: list[str], all_way: bool) -> str:
    """The card's control line's key: signal, all_way_stop, stop, yield, crosswalk or none."""
    from .junction_raters import control_key

    key = control_key(controls)
    return "all_way_stop" if key == "stop" and all_way else key


_FIND_SQL = """
SELECT t.junction, t.loaded_at, t.by_model
FROM {table} AS t
WHERE t.location && ST_Expand(ST_SetSRID(ST_MakePoint(%s, %s), 4326), %s)
  AND ST_DWithin(t.location::geography, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s)
ORDER BY t.location <-> ST_SetSRID(ST_MakePoint(%s, %s), 4326)
LIMIT 1
"""
_NODES_SQL = """
SELECT ST_X(t.location), ST_Y(t.location), t.control
FROM {table} AS t
WHERE t.junction = %s
ORDER BY t.node
"""


def _junction(
    lon: float, lat: float
) -> tuple[list[tuple[float, float]], list[str], object, str, bool] | None:
    """The rated junction nearest the spot within FIND_M: its nodes' places, their controls,
    when it was loaded, its id and whether the rating model estimated it; None when none is."""
    from .models import JunctionRater

    table = JunctionRater._meta.db_table
    with connection.cursor() as cursor:
        cursor.execute(
            _FIND_SQL.format(table=table), [lon, lat, FIND_DEG, lon, lat, FIND_M, lon, lat]
        )
        found = cursor.fetchone()
        if not found:
            return None
        cursor.execute(_NODES_SQL.format(table=table), [found[0]])
        rows = cursor.fetchall()
    return [(r[0], r[1]) for r in rows], [r[2] or "" for r in rows], found[1], found[0], found[2]


def _roads_at(nodes: list[tuple[float, float]]) -> list[dict]:
    """The live segment rows meeting at the nodes, nearest first, each with the bearings
    (degrees from north) its line leaves the node by (`arms`): one where it ends there, two
    where it runs through. Sidewalks and other ways the map hides are left out, as the raters'
    input left them out."""
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    have = info.live_columns(schema)
    wanted = [c for c in (*info.REQUIRED_COLUMNS, *info.OPTIONAL_COLUMNS) if c in have]
    select = ", ".join(f"h.{c}" for c in wanted)
    hidden = "AND s.map_class <> 'hidden'" if "map_class" in have else ""
    lons = [n[0] for n in nodes]
    lats = [n[1] for n in nodes]
    sql = f"""
        WITH p AS (
            SELECT ST_SetSRID(ST_MakePoint(lon, lat), 4326) AS g
            FROM unnest(%s::float8[], %s::float8[]) AS u(lon, lat)
        ), h AS (
            SELECT s.*, ST_Distance(s.geometry::geography, p.g::geography) AS distance_m,
                   ST_LineLocatePoint(s.geometry, p.g) AS f,
                   GREATEST(ST_Length(s.geometry::geography), 0.01) AS len
            FROM p JOIN {schema}.segment AS s
              ON s.geometry && ST_Expand(p.g, 0.0001)
             AND ST_DWithin(s.geometry::geography, p.g::geography, %s)
            WHERE TRUE {hidden}
        )
        SELECT {select}, h.distance_m,
               CASE WHEN h.f * h.len > %s THEN degrees(ST_Azimuth(
                   ST_LineInterpolatePoint(h.geometry, h.f)::geography,
                   ST_LineInterpolatePoint(h.geometry, GREATEST(h.f - %s / h.len, 0))::geography))
               END AS back_deg,
               CASE WHEN (1 - h.f) * h.len > %s THEN degrees(ST_Azimuth(
                   ST_LineInterpolatePoint(h.geometry, h.f)::geography,
                   ST_LineInterpolatePoint(h.geometry, LEAST(h.f + %s / h.len, 1))::geography))
               END AS ahead_deg
        FROM h
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [lons, lats, MEETS_M, ARM_MIN_M, ARM_M, ARM_MIN_M, ARM_M])
        names = [d[0] for d in cursor.description]
        rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
    rows.sort(key=lambda r: r["distance_m"])
    return rows


def _add_arm(arms: list[float], bearing: float | None) -> None:
    """Add a bearing unless one within SAME_ARM_DEG is there (a divided road's two
    carriageways, a way split at the node, are one arm)."""
    if bearing is None:
        return
    bearing = round(float(bearing)) % 360
    if all(min(abs(bearing - a), 360 - abs(bearing - a)) > SAME_ARM_DEG for a in arms):
        arms.append(bearing)


def _edges_at(node: tuple[float, float], located: dict) -> list[dict]:
    """The router's edges at a node, asked once for the card (`located` keeps them); raises
    `RouterSilent` as `locate_edges` does, and again without asking once it has (`SILENT`)."""
    if located.get(SILENT):
        raise info.RouterSilent("the router did not answer this card")
    if node not in located:
        try:
            located[node] = info.locate_edges(node[1], node[0], "bicycle")
        except info.RouterSilent:
            located[SILENT] = True
            raise
    return located[node]


def _locate(nodes: list[tuple[float, float]], located: dict) -> None:
    """Ask the router for every node `located` lacks in one request; a silent router is
    remembered (`SILENT`), so nothing asks it again."""
    missing = [n for n in nodes if n not in located]
    if not missing or located.get(SILENT):
        return
    try:
        located.update(zip(missing, info.locate_edges_many(missing, "bicycle"), strict=True))
    except info.RouterSilent:
        located[SILENT] = True


def stop_nodes(nodes: list[tuple[float, float]], controls: list[str]) -> list[tuple[float, float]]:
    """The first few of the junction's nodes tagged with a stop sign: those `all_way_at` asks
    the router about."""
    stops = [n for n, c in zip(nodes, controls, strict=True) if (c or "").strip().lower() == "stop"]
    return stops[:NAMED_NODES]


def all_way_at(nodes: list[tuple[float, float]], controls: list[str], located: dict) -> bool:
    """Whether one of the first few stop-tagged nodes (`stop_nodes`) is an all-way stop
    (`_all_way`). The router's edges are read from `located` where they are there, else asked;
    raises `RouterSilent` where it does not answer before one is found. The card asks it
    (`_all_way_at`), and `manage.py mark_all_way_stops` for every stop-signed junction."""
    for node in stop_nodes(nodes, controls):
        if _all_way(_edges_at(node, located), node):
            return True
    return False


def _all_way_at(
    nodes: list[tuple[float, float]], controls: list[str], located: dict, junction: str = ""
) -> bool:
    """`all_way_at`; where the router is silent, what `mark_all_way_stops` last stored."""
    try:
        return all_way_at(nodes, controls, located)
    except info.RouterSilent:
        return bool(junction) and _stored_all_way(junction)


def _stored_all_way(junction: str) -> bool:
    from .models import JunctionAllWay

    try:
        return JunctionAllWay.objects.filter(junction=junction, all_way=True).exists()
    except DatabaseError:
        logger.warning("the stored all-way stops could not be read", exc_info=True)
        return False


def _blocked(
    nodes: list[tuple[float, float]], roads: list[tuple[dict, set[int]]], located: dict
) -> None:
    """Set each road's `no_entry` and `no_exit`: its arms a bike may not ride in by toward the
    junction, and out along away from it, as the router's bicycle edges at the nodes say. An
    arm is judged only where the router lists an edge there; it is closed one way only where no
    road with an arm at that bearing (within SAME_ARM_DEG) is open that way, so a divided road's
    two one-way carriageways, two roads here, do not close each other's arms. With no word (a
    silent router, too many nodes) nothing is said, and the card claims nothing is impossible."""
    if len(nodes) > DIRECTION_NODES:
        return
    from .junctions import AT_END, AT_START

    edges: list[dict] = []
    for node in nodes:
        try:
            found = _edges_at(node, located)
        except info.RouterSilent:
            return
        for e in found:
            lon, lat = e.get("correlated_lon"), e.get("correlated_lat")
            if lon is None or lat is None or e.get("heading") is None:
                continue
            if abs(lon - node[0]) <= APPROACH_DEG and abs(lat - node[1]) <= APPROACH_DEG:
                edges.append(e)
    # (arm, "in" or "out", whether a bike may ride it that way), from every road.
    marks: list[tuple[float, str, bool]] = []
    for road, ways in roads:
        for e in edges:
            if (e.get("edge_info") or {}).get("way_id") not in ways:
                continue
            along = float(e.get("percent_along") or 0.0)
            if along >= AT_END:
                way, arm = "in", float(e["heading"]) + 180
            elif along <= AT_START:
                way, arm = "out", float(e["heading"])
            else:
                continue
            near = [a for a in road["arms"] if _apart(a, arm) <= ARM_MATCH_DEG]
            if not near:
                continue
            access = (e.get("edge") or {}).get("access")
            ok = access.get("bicycle", True) is not False if isinstance(access, dict) else True
            marks.append((min(near, key=lambda a: _apart(a, arm)), way, ok))

    def closed(arm: float, way: str) -> bool:
        here = [m for m in marks if _apart(m[0], arm) <= SAME_ARM_DEG]
        return bool(here) and not any(m[1] == way and m[2] for m in here)

    for road, _ in roads:
        road["no_entry"] = [a for a in road["arms"] if closed(a, "in")]
        road["no_exit"] = [a for a in road["arms"] if closed(a, "out")]


def _names(
    nodes: list[tuple[float, float]], ways: set[int], located: dict | None = None
) -> dict[int, dict]:
    """The router's facts of the ways (`info.edge_facts`: `name`, `use`) from its edges at the
    first few nodes, those with no name too; what it does not name (or a silent router) is named
    from the table's own names by the caller."""
    found: dict[int, dict] = {}
    located = {} if located is None else located
    for lon, lat in nodes[:NAMED_NODES]:
        if ways <= set(found):
            break
        try:
            edges = _edges_at((lon, lat), located)
        except info.RouterSilent:
            break
        for way in ways - set(found):
            facts = info.edge_facts(edges, way)
            if facts:
                found[way] = facts
    return found


def _road_name(row: dict, named: dict[int, dict]) -> str:
    router = named.get(int(row["osm_way_id"])) or {}
    name = (
        router.get("name")
        or row.get("sidepath_name")
        or row.get("trail_name")
        or row.get("mtb_name")
    )
    if name:
        return str(name)
    # As the road panel says it (`segment_info.describe`), from the router's `use` too.
    return unnamed_name(row, router.get("use"), router.get("use") in info.PATH_USES)


def _road(row: dict, name: str) -> dict:
    tier, half = int(row["stress_tier"]), row.get("stress_half") is True
    # Without the traffic estimate: the rating does not rest on it.
    facts = [f for f in info.road_facts({**row, "volume_estimate": None}) if f["input"]]
    path = bool(row.get("is_trail_class")) or info.is_mtb_trail(row)
    return {
        "name": name,
        "level": "Avoid" if tier >= 5 else f"LTS {info.step_label(info.step_value(tier, half))}",
        "step": info.step_value(tier, half),
        "path": path,
        "facts": facts,
    }


def junction_facts(lon: float, lat: float) -> dict:
    """The rated junction at the spot and what its rating rests on, or `{"found": false}`."""
    try:
        found = _junction(lon, lat)
    except DatabaseError:
        logger.warning("the junction ratings could not be read", exc_info=True)
        found = None
    if not found:
        return {
            "found": False,
            "control": None,
            "control_key": None,
            "roads": [],
            "evidence": None,
            "assumed": "",
        }
    nodes, controls, loaded_at, junction, by_model = found
    located: dict = {}
    # The router asked once for all the nodes where `_blocked` reads them all.
    if len(nodes) <= DIRECTION_NODES:
        _locate(nodes, located)
    all_way = _all_way_at(nodes, controls, located, junction)
    control = _control_fact(controls, all_way)
    try:
        rows = _roads_at(nodes)
    except DatabaseError:
        logger.warning("the roads at a junction could not be read", exc_info=True)
        rows = []
    named = _names(nodes, {int(r["osm_way_id"]) for r in rows}, located) if rows else {}
    # One a way, from its nearest row; its arms from every row of it.
    by_way: dict[int, dict] = {}
    arms_of: dict[int, list[float]] = {}
    for row in rows:
        way = int(row["osm_way_id"])
        by_way.setdefault(way, row)
        arms = arms_of.setdefault(way, [])
        _add_arm(arms, row.get("back_deg"))
        _add_arm(arms, row.get("ahead_deg"))
    roads: list[dict] = []
    seen: dict[tuple, dict] = {}
    ways_of: dict[int, set[int]] = {}
    for way, row in by_way.items():
        road = _road(row, _road_name(row, named))
        # A street split at the junction is two ways with the same facts: one line, both arms.
        key = (road["name"], road["level"], tuple((f["id"], f["value"]) for f in road["facts"]))
        if key in seen:
            for arm in arms_of[way]:
                _add_arm(seen[key]["arms"], arm)
            ways_of[id(seen[key])].add(way)
            continue
        road["arms"] = list(arms_of[way])
        seen[key] = road
        ways_of[id(road)] = {way}
        roads.append(road)
    if roads:
        _blocked(nodes, [(r, ways_of[id(r)]) for r in roads], located)
    # The busiest road first, as the raters rate across it.
    roads.sort(key=lambda r: (r["path"], -r["step"]))
    roads = roads[:MOST_ROADS]
    inputs = [control, *(f for r in roads for f in r["facts"])]
    assumed = ASSUMED if by_model else ASSUMED + WAITS
    when = loaded_at.strftime("%B %Y") if hasattr(loaded_at, "strftime") else None
    answer = {
        "found": True,
        "control": control,
        "control_key": _control_key(controls, all_way),
        "roads": roads,
        "evidence": info.evidence_of(inputs),
        "assumed": f"{assumed} {'Estimated by our trained model' if by_model else 'Rated'} {when}; "
        "the roads are as the map has them now."
        if when
        else assumed,
        "rated": when,
    }
    # Made in English, then worded for a Spanish reader.
    return cards_es.junction_card(answer)
