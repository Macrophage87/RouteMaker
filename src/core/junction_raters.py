"""The raters' junction ratings (`JunctionRater`), read at plan time.

Every junction a bike rides through was rated in the 2026-11-19 junction run: per movement a
stress level and the seconds lost there. A route asks for the rated junctions within reach of
its nodes (`near`): one indexed query a reading, as the table holds some 600,000 rows. The
delay model scales a wait by the rated seconds over the median of the same control and
movement (`medians`), read once and kept until the table changes. Empty when nothing is
loaded or the table cannot be read: a plan is never refused for want of them.
"""

from __future__ import annotations

import logging
import math
import threading
from collections.abc import Sequence

from django.conf import settings
from django.db import DatabaseError, connection
from django.db.models import Max

from routemaker.intersections import RATER_MATCH_M, RATER_MOVES, RaterRating

logger = logging.getLogger(__name__)

# RATER_MATCH_M as degrees, with room (a degree of longitude is shorter than one of
# latitude: this covers it to about 60 N); `intersections.with_raters` checks the metres.
_REACH_DEG = 2 * RATER_MATCH_M / 100_000.0
# The most nodes one query sends; a long route's are asked in batches.
_BATCH = 2000

_lock = threading.Lock()
_memo: tuple[tuple, dict[tuple[str, str], float]] | None = None


def _version() -> tuple:
    from .models import JunctionRater

    # A load replaces every row, so its rows' ids are all new: the highest id (read from the
    # primary key's index, not the table) says which load is in. With the table's own number: a
    # map update switches in home's table (scripts/beta/receive-data.sh), whose ids are home's.
    last = JunctionRater.objects.aggregate(last=Max("id"))["last"]
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s)::oid::bigint", [JunctionRater._meta.db_table])
        return (last, cursor.fetchone()[0])


_NEAR_SQL = """
SELECT DISTINCT t.id, ST_X(t.location), ST_Y(t.location), t.control,
       t.cross_stress, t.left_stress, t.along_stress,
       t.cross_delay_s, t.left_delay_s, t.along_delay_s, t.by_model
FROM {table} AS t
JOIN unnest(%s::float8[], %s::float8[]) AS p(lon, lat)
  ON ST_DWithin(t.location, ST_SetSRID(ST_MakePoint(p.lon, p.lat), 4326), %s)
"""


def near(points: Sequence[tuple[float, float]]) -> tuple[RaterRating, ...]:
    """The rated junctions within reach of any of `points` (lon, lat): each point asks the
    location index on its own, so a long route reads only its own corridor."""
    from .models import JunctionRater

    if not points:
        return ()
    from .routing import _skipped_for_time, plan_cursor

    sql = _NEAR_SQL.format(table=JunctionRater._meta.db_table)
    found: dict[int, RaterRating] = {}
    try:
        # The plan's own cursor: under its deadline, cancelled with it, and in a savepoint,
        # so a failed read leaves a caller's transaction usable (v0.29.0 release review).
        with plan_cursor() as cursor:
            for start in range(0, len(points), _BATCH):
                chunk = points[start : start + _BATCH]
                cursor.execute(sql, [[p[0] for p in chunk], [p[1] for p in chunk], _REACH_DEG])
                for row in cursor.fetchall():
                    found[row[0]] = RaterRating(
                        row[1], row[2], tuple(row[4:7]), tuple(row[7:10]), row[3] or "", row[10]
                    )
    except DatabaseError:
        logger.warning("the junction ratings could not be read", exc_info=True)
        _skipped_for_time()
        return ()
    return tuple(found.values())


# The map's view at its closest zooms (GET /api/junctions/rated): about a mile across at most.
BOX_MAX_LON = 0.04
BOX_MAX_LAT = 0.03
BOX_LIMIT = 1500
# A junction is shown from this level up (routemaker.intersections.RATER_MARK_FROM); the
# map asks for every level only at its very closest zoom (the owner, 2026-11-20: "Anything
# less than 3 only show at the very closest zoom level"). A junction whose nodes carry one of
# BOX_ALWAYS is shown whatever its level (the owner, 2026-12-11, amending that rule: "Rated 3+
# plus signals, all-way stops"). The run tags a stop sign without saying which approaches stop,
# and an all-way stop is told apart only by asking the router at each stop node
# (core.junction_facts.all_way_at), far too slow for a map view: `manage.py mark_all_way_stops`
# asks it once a junction and stores the answer (`JunctionAllWay`), which the view reads as a
# control of its own (ALL_WAY).
ALL_WAY = "all-way stop"
BOX_FROM = 3.0
BOX_ALWAYS = ["signal", ALL_WAY]

# A junction's dot sits at one of its own nodes: the one the most road arms leave (`_ARMS_SQL`),
# where a rider sees the roads cross; of those, the smallest OSM node id (the run names a
# junction "j" and its smallest node id). Not their middle: the run's nodes include driveway,
# alley and sidewalk nodes along a street, and their middle lands partway up the block (the
# owner, 2026-11-21: "The junction dots are misaligned", at 3rd St and Rhode Island Ave NW).
# Not the smallest id alone either: that is often a crosswalk or service-road node beside the
# crossing (the owner, 2026-12-11, at 15th St and K St NW: "The dots appear sporadically and
# not at major intersections"; its dot sat on 15th St's crosswalk south of K St's service
# road, 15 m from the main crossing). When no road can be read, the smallest id, as before.
#
# The view's dots nearest its middle first: the map asks a box twice its view
# (frontend/src/lib/ratedMap.ts), so where a box holds more than BOX_LIMIT the padding loses
# its dots before the view does, and the answer says it was cut (`cut`), never an arbitrary
# subset dropped without a word (it was the lowest junction ids kept). Near is round, not
# square: a degree of longitude is scaled by the cosine of the box's latitude (`k`).
#
# In two steps, so a box costs what it did before the dots moved to the crossing (the PR #1648
# review: 70-117 ms became 680-740 ms on 600,000 rows when every node in the box had its road
# arms counted, the planner walked the junction index over the whole table, and JIT came on):
# `j` reads the box's junctions from the location index, grouped, the nearest the middle by
# their nearest node, a fifth over BOX_LIMIT (BOX_FETCH_OVER), with their nodes in the box; only
# those nodes then have their road arms counted (`{arms}`, `_ARMS_SQL`), one look-up of the
# segment index a node. The junctions no road meets are dropped after (`{road}`), which can
# leave fewer than BOX_LIMIT: `fetched` says how many `j` read, on a row of its own where none
# is left, and where it read its fill the box may have held more (`in_box`'s `cut`). Kept by
# level or control (`BOX_ALWAYS`) after grouping (HAVING), so a signaled junction keeps all its
# nodes in the box for its dot's spot, not only the one tagged with the signal. A junction
# stored as an all-way stop (`JunctionAllWay`, one row a junction, by its unique index) has
# ALL_WAY among its controls while it still has a stop sign: a flag a reload of the ratings left
# behind (the junction's sign gone or changed) is not read, before `mark_all_way_stops` prunes it.
_BOX_SQL = """
WITH j AS MATERIALIZED (
    SELECT t.junction,
           MAX(t.cross_stress) AS cross_stress, MAX(t.left_stress) AS left_stress,
           MAX(t.along_stress) AS along_stress, MAX(t.cross_delay_s) AS cross_delay_s,
           MAX(t.left_delay_s) AS left_delay_s, MAX(t.along_delay_s) AS along_delay_s,
           array_agg(DISTINCT t.control)
               || CASE WHEN bool_or(a.all_way) AND bool_or(lower(btrim(t.control)) = 'stop')
                       THEN ARRAY[%(all_way)s]::varchar[]
                       ELSE ARRAY[]::varchar[] END AS controls,
           array_agg(t.location ORDER BY t.node) AS nodes,
           MIN(power((ST_X(t.location) - %(lon)s) * %(k)s, 2)
               + power(ST_Y(t.location) - %(lat)s, 2)) AS near
    FROM {table} AS t
    LEFT JOIN {all_way} AS a ON a.junction = t.junction AND a.all_way
    WHERE t.location && ST_MakeEnvelope(%(west)s, %(south)s, %(east)s, %(north)s, 4326)
    GROUP BY t.junction
    HAVING MAX(GREATEST(COALESCE(t.cross_stress, 0), COALESCE(t.left_stress, 0),
                        COALESCE(t.along_stress, 0))) >= %(from)s
        OR bool_or(t.control = ANY(%(always)s))
        OR (bool_or(a.all_way) AND bool_or(lower(btrim(t.control)) = 'stop')
            AND %(all_way)s = ANY(%(always)s))
    ORDER BY near, t.junction
    LIMIT %(fetch)s
), dot AS (
    SELECT j.junction, j.cross_stress, j.left_stress, j.along_stress, j.cross_delay_s,
           j.left_delay_s, j.along_delay_s, j.controls, spot.location, spot.arms
    FROM j
    CROSS JOIN LATERAL (
        SELECT t.location, {arms} AS arms
        FROM unnest(j.nodes) WITH ORDINALITY AS t(location, node)
        ORDER BY arms DESC, t.node
        LIMIT 1
    ) AS spot
)
SELECT d.*, c.fetched
FROM (SELECT count(*) AS fetched FROM j) AS c
LEFT JOIN LATERAL (
    SELECT dot.junction, ST_X(dot.location), ST_Y(dot.location),
           dot.cross_stress, dot.left_stress, dot.along_stress,
           dot.cross_delay_s, dot.left_delay_s, dot.along_delay_s, dot.controls
    FROM dot
    {road}
    ORDER BY power((ST_X(dot.location) - %(lon)s) * %(k)s, 2)
             + power(ST_Y(dot.location) - %(lat)s, 2), dot.junction
    LIMIT %(limit)s
) AS d ON true
"""
# How many junctions `_BOX_SQL` reads, for each one it may answer, before dropping those no
# road meets.
BOX_FETCH_OVER = 1.2

# Only a junction a road meets is a dot on the map: where only paths, trails and sidewalks join
# (a park's walks, a garden's grid) there is no traffic to cross, and every join of two walks
# drew a dot (the owner, 2026-12-09: "When zoomed in, there's a bunch of random connections
# that are marked as intersections"). A road is a segment that is not of a trail class
# (footway, path, cycleway, pedestrian, bridleway, steps) and that the map draws, running
# through one of the junction's nodes: a node sits on its ways' lines, so within ROAD_AT_DEG
# (about 2 m, as core.junctions.TIER_NEAR_DEG; our default) of it. A path crossing a road,
# or a park drive, still shows.
#
# A node's road arms: each such segment ending at it is one, each running through it two (a
# street split at the crossing and one that is not count the same). At 15th St and K St NW the
# main crossing has five, the service road's corner three, the crosswalk node on 15th St two.
ROAD_AT_DEG = 2.0e-5
_ARMS_SQL = """(
    SELECT COALESCE(SUM(CASE
        WHEN ST_DWithin(ST_StartPoint(s.geometry), t.location, {near})
          OR ST_DWithin(ST_EndPoint(s.geometry), t.location, {near}) THEN 1 ELSE 2 END), 0)
    FROM {schema}.segment AS s
    WHERE ST_DWithin(s.geometry, t.location, {near})
      AND NOT s.is_trail_class{drawn}
)"""
_ROAD_AT_SQL = "WHERE dot.arms > 0"


def _road_at(sql: str) -> str:
    """The view's query, kept to junctions a road meets (`_ROAD_AT_SQL`), each dot at its node
    with the most road arms (`_ARMS_SQL`). Where the live segment table cannot be read (none
    yet loaded), every junction at its smallest node id, as before."""
    from pipeline.schema import validate_schema_name

    from . import segment_info

    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    have = segment_info.live_columns(schema)
    if "is_trail_class" not in have:
        return sql.replace("{arms}", "0").replace("{road}", "")
    drawn = "\n      AND s.map_class <> 'hidden'" if "map_class" in have else ""
    arms = _ARMS_SQL.format(schema=schema, near=repr(ROAD_AT_DEG), drawn=drawn)
    return sql.replace("{arms}", arms).replace("{road}", _ROAD_AT_SQL)


# The control a junction's nodes carry (the run's `control_tagged`), strongest first, as
# core.junction_facts reads it; and the word the map's rows give it. The run tags a stop sign
# without saying on which approaches: an all-way stop (ALL_WAY) is one the router said every
# approach stops at, stored by `mark_all_way_stops` (`_BOX_SQL` adds it to the controls), and
# the card's facts ask the router again (core.junction_facts). Anything else, or nothing, is
# "none": nothing mapped.
CONTROL_ORDER = ("signal", ALL_WAY, "stop", "yield", "crosswalk only")
CONTROL_KEYS = {
    "signal": "signal",
    ALL_WAY: "all_way_stop",
    "stop": "stop",
    "yield": "yield",
    "crosswalk only": "crosswalk",
}


def control_key(controls: Sequence[str | None]) -> str:
    """The strongest control of a junction's nodes, as the map's rows name it: signal,
    all_way_stop, stop, yield, crosswalk or none."""
    tagged = [(c or "").strip().lower() for c in controls]
    for control in CONTROL_ORDER:
        if control in tagged:
            return CONTROL_KEYS[control]
    return "none"


def parse_box(text: str) -> tuple[float, float, float, float]:
    """The view as west,south,east,north in degrees: in range, and zoomed in."""
    parts = text.split(",")
    if len(parts) != 4:
        raise ValueError("bbox is west,south,east,north")
    try:
        west, south, east, north = (float(p) for p in parts)
    except ValueError as error:
        raise ValueError("bbox is four numbers") from error
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("bbox is west,south,east,north, each in range, west before east")
    if east - west > BOX_MAX_LON or north - south > BOX_MAX_LAT:
        raise ValueError("zoom in: the view is too large to show rated junctions")
    return west, south, east, north


def box_rows(rows: Sequence[Sequence]) -> list[dict]:
    """The answer's junctions from the query's rows: one a junction, at its own node, with
    its hardest movement's level (the dot's color), every movement that can be made there and
    its control (`control_key`), so the card says it without waiting for the facts."""
    from routemaker.intersections import RATER_MOVES

    out = []
    for _junction, lon, lat, *rest, controls in rows:
        moves = [
            {"move": name, "level": level, "wait_s": None if wait is None else round(wait)}
            for name, level, wait in zip(RATER_MOVES, rest[:3], rest[3:6], strict=True)
            if level is not None
        ]
        out.append(
            {
                "lon": round(lon, 6),
                "lat": round(lat, 6),
                "level": max(move["level"] for move in moves),
                "moves": moves,
                "control": control_key(controls or ()),
            }
        )
    return out


def in_box(box: tuple[float, float, float, float], every: bool = False) -> dict:
    """The junctions a road meets (`_road_at`) rated 3 or more, signaled or stored as an
    all-way stop (`BOX_ALWAYS`) in a map view, or every rated one with `every`, for the plain
    map's dots at its closest zooms (the owner, 2026-11-20: "Anything less than 3 only show at
    the very closest zoom level"; 2026-12-11: "Rated 3+ plus signals, all-way stops"):
    `junctions`, the box's middle first, at most BOX_LIMIT, and `cut`, whether the box held
    more, or may have: where `_BOX_SQL` read its fill of junctions and dropped some no road
    meets, the ones beyond it were not looked at, so it says cut, never complete when it may
    not be. None could be read: none."""
    from django.db import connection, transaction

    from .models import JunctionAllWay, JunctionRater

    west, south, east, north = box
    lon, lat = (west + east) / 2, (south + north) / 2
    fetch = int(BOX_LIMIT * BOX_FETCH_OVER) + 1
    params = {
        "west": west,
        "south": south,
        "east": east,
        "north": north,
        "from": 0.0 if every else BOX_FROM,
        "always": BOX_ALWAYS,
        "all_way": ALL_WAY,
        "lon": lon,
        "lat": lat,
        "k": math.cos(math.radians(lat)),
        "fetch": fetch,
        "limit": BOX_LIMIT + 1,
    }
    try:
        sql = _road_at(
            _BOX_SQL.replace("{table}", JunctionRater._meta.db_table).replace(
                "{all_way}", JunctionAllWay._meta.db_table
            )
        )
        # Without JIT: the road arms' look-ups are costed far above what they take (PostGIS
        # prices ST_DWithin high), which turns JIT on, and compiling cost some 250-300 ms of a
        # read that runs in under 100 (the PR #1648 review). Set for this read only: in a
        # savepoint inside a caller's transaction, and set back after.
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SELECT current_setting('jit'), set_config('jit', 'off', true)")
            previous = cursor.fetchone()[0]
            cursor.execute(sql, params)
            rows = cursor.fetchall()
            cursor.execute("SELECT set_config('jit', %s, true)", [previous])
    except DatabaseError:
        logger.warning("the junction ratings could not be read", exc_info=True)
        return {"junctions": [], "cut": False}
    found = [row[:-1] for row in rows if row[0] is not None]
    cut = len(found) > BOX_LIMIT or rows[0][-1] >= fetch
    return {"junctions": box_rows(found[:BOX_LIMIT]), "cut": cut}


def _read_medians() -> dict[tuple[str, str], float]:
    from .models import JunctionRater

    table = JunctionRater._meta.db_table
    out: dict[tuple[str, str], float] = {}
    with connection.cursor() as cursor:
        for move in RATER_MOVES:
            column = f"{move}_delay_s"
            cursor.execute(
                f"SELECT control, percentile_cont(0.5) WITHIN GROUP (ORDER BY {column}) "  # noqa: S608 - fixed names
                f"FROM {table} WHERE {column} IS NOT NULL GROUP BY control"
            )
            for control, median in cursor.fetchall():
                if median:
                    out[(control or "", move)] = float(median)
    return out


def medians() -> dict[tuple[str, str], float]:
    """The median rated seconds by (control, movement), for `junction_delay.rater_scaled`."""
    global _memo
    try:
        version = _version()
        with _lock:
            if _memo is not None and _memo[0] == version:
                return _memo[1]
        found = _read_medians()
    except DatabaseError:
        logger.warning("the junction rating medians could not be read", exc_info=True)
        return {}
    with _lock:
        _memo = (version, found)
    return found


def loaded() -> bool:
    """Whether any ratings are loaded: with none, a plan reads none (no query a candidate)."""
    try:
        return _version()[0] is not None
    except DatabaseError:
        return False


def digest() -> str:
    """The table's version, for the route cache's key."""
    try:
        return repr(_version())
    except DatabaseError:
        return ""
