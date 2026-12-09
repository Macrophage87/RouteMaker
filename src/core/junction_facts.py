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

from . import segment_info as info

logger = logging.getLogger(__name__)

# A dot's spot is the junction's own node (junction_raters._BOX_SQL); a route's marker is on its
# line a few metres off. Within this, the nearest rated node is the junction meant (our default).
FIND_M = 25.0
# A road whose line passes this near one of the junction's nodes meets there (our default).
MEETS_M = 3.0
# The most nodes the router is asked for names at (a divided road's carriageways, a wide
# junction's corners); a node past it names nothing new in practice (our default).
NAMED_NODES = 4
# The most roads listed: a junction with more is a tangle of driveways (our default).
MOST_ROADS = 8

# The control the map tags (the run's `control_tagged`), strongest first.
CONTROL_ORDER = ("signal", "stop", "yield", "crosswalk only", "none", "")
CONTROL_WORDS = {
    "signal": "Traffic signal",
    "stop": "Stop sign",
    "yield": "Yield sign",
    "crosswalk only": "Marked crosswalk, no signal or sign",
}
CONTROL_USE = (
    "A signal stops the traffic, so crossing is mostly a wait; with a stop or yield sign on the "
    "rider's road the rider waits for a gap, and the lanes, speed and traffic of the busier road "
    "decide how hard that is."
)
NO_CONTROL_DETAIL = (
    "Nothing is mapped here, so the raters took it as having no signal or sign. A signal or stop "
    f"sign mapped in OpenStreetMap replaces this at the next rating. {CONTROL_USE}"
)
# Said under every junction's facts: what the raters had no record of (the brief's own list).
ASSUMED = (
    "No map holds the signal timing, which approaches stop, sight lines or island width, so the "
    "raters took the ordinary case for those. The waits are their estimates."
)


def _control_fact(controls: list[str]) -> dict:
    tagged = min(
        (c.strip().lower() for c in controls),
        key=lambda c: CONTROL_ORDER.index(c) if c in CONTROL_ORDER else len(CONTROL_ORDER),
        default="",
    )
    if tagged in CONTROL_WORDS:
        return info._fact(
            "control",
            "Control",
            CONTROL_WORDS[tagged],
            info.RECORD,
            info.OSM,
            detail=f"Source: {info.OSM}, as tagged when the junction was rated. {CONTROL_USE}",
        )
    return info._fact(
        "control", "Control", "None mapped", info.ESTIMATED, "Not mapped", detail=NO_CONTROL_DETAIL
    )


_FIND_SQL = """
SELECT t.junction, t.loaded_at
FROM {table} AS t
WHERE ST_DWithin(t.location::geography, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s)
ORDER BY t.location <-> ST_SetSRID(ST_MakePoint(%s, %s), 4326)
LIMIT 1
"""
_NODES_SQL = """
SELECT ST_X(t.location), ST_Y(t.location), t.control
FROM {table} AS t
WHERE t.junction = %s
ORDER BY t.node
"""


def _junction(lon: float, lat: float) -> tuple[list[tuple[float, float]], list[str], object] | None:
    """The rated junction nearest the spot within FIND_M: its nodes' places, their controls and
    when it was loaded; None when none is."""
    from .models import JunctionRater

    table = JunctionRater._meta.db_table
    with connection.cursor() as cursor:
        cursor.execute(_FIND_SQL.format(table=table), [lon, lat, FIND_M, lon, lat])
        found = cursor.fetchone()
        if not found:
            return None
        cursor.execute(_NODES_SQL.format(table=table), [found[0]])
        rows = cursor.fetchall()
    return [(r[0], r[1]) for r in rows], [r[2] or "" for r in rows], found[1]


def _roads_at(nodes: list[tuple[float, float]]) -> list[dict]:
    """The live segment rows meeting at the nodes, one a way (its nearest row), nearest first;
    sidewalks and other ways the map hides left out, as the raters' input left them out."""
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    have = info.live_columns(schema)
    wanted = [c for c in (*info.REQUIRED_COLUMNS, *info.OPTIONAL_COLUMNS) if c in have]
    select = ", ".join(f"s.{c}" for c in wanted)
    hidden = "AND s.map_class <> 'hidden'" if "map_class" in have else ""
    lons = [n[0] for n in nodes]
    lats = [n[1] for n in nodes]
    sql = f"""
        SELECT DISTINCT ON (s.osm_way_id) {select}, p.i AS node_i,
               ST_Distance(s.geometry::geography, p.g::geography) AS distance_m
        FROM (
            SELECT i, ST_SetSRID(ST_MakePoint(lon, lat), 4326) AS g
            FROM unnest(%s::float8[], %s::float8[]) WITH ORDINALITY AS u(lon, lat, i)
        ) AS p
        JOIN {schema}.segment AS s
          ON s.geometry && ST_Expand(p.g, 0.0001)
         AND ST_DWithin(s.geometry::geography, p.g::geography, %s)
        WHERE TRUE {hidden}
        ORDER BY s.osm_way_id, distance_m
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [lons, lats, MEETS_M])
        names = [d[0] for d in cursor.description]
        rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
    rows.sort(key=lambda r: r["distance_m"])
    return rows


def _names(nodes: list[tuple[float, float]], ways: set[int]) -> dict[int, str]:
    """The ways' names from the router's edges at the first few nodes; what it does not name
    (or a silent router) is named from the table's own names by the caller."""
    found: dict[int, str] = {}
    for lon, lat in nodes[:NAMED_NODES]:
        if ways <= set(found):
            break
        try:
            edges = info.locate_edges(lat, lon, "bicycle")
        except info.RouterSilent:
            break
        for way in ways - set(found):
            facts = info.edge_facts(edges, way)
            if facts and facts.get("name"):
                found[way] = facts["name"]
    return found


def _road_name(row: dict, named: dict[int, str]) -> str:
    way = int(row["osm_way_id"])
    name = (
        named.get(way) or row.get("sidepath_name") or row.get("trail_name") or row.get("mtb_name")
    )
    if name:
        return str(name)
    return info.UNNAMED_PATH_TITLE if row.get("is_trail_class") else info.UNNAMED_ROAD_TITLE


def _road(row: dict, name: str) -> dict:
    tier, half = int(row["stress_tier"]), row.get("stress_half") is True
    facts = [f for f in info.road_facts(row) if f["input"]]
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
        return {"found": False, "control": None, "roads": [], "evidence": None, "assumed": ""}
    nodes, controls, loaded_at = found
    control = _control_fact(controls)
    try:
        rows = _roads_at(nodes)
    except DatabaseError:
        logger.warning("the roads at a junction could not be read", exc_info=True)
        rows = []
    named = _names(nodes, {int(r["osm_way_id"]) for r in rows}) if rows else {}
    roads: list[dict] = []
    seen: set[tuple] = set()
    for row in rows:
        road = _road(row, _road_name(row, named))
        # A street split at the junction is two ways with the same facts: one line.
        key = (road["name"], road["level"], tuple((f["id"], f["value"]) for f in road["facts"]))
        if key in seen:
            continue
        seen.add(key)
        roads.append(road)
    # The busiest road first, as the raters rate across it.
    roads.sort(key=lambda r: (r["path"], -r["step"]))
    roads = roads[:MOST_ROADS]
    inputs = [control, *(f for r in roads for f in r["facts"])]
    when = loaded_at.strftime("%B %Y") if hasattr(loaded_at, "strftime") else None
    return {
        "found": True,
        "control": control,
        "roads": roads,
        "evidence": info.evidence_of(inputs),
        "assumed": ASSUMED,
        "rated": when,
    }
