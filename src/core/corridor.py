"""The ways along a line and beside it, for the connector's corridor report (the advocacy
toolkit; the owner, 2026-12-04: "Let's build it").

A corridor report reads a street block by block: what the rider has on it, in the direction
ridden. The route's own description gives the facility of the way it rides, with the traffic.
Two things it cannot see, which a hand-made map of the Q and R Street corridor missed on
2026-12-04: a lane against the traffic of a one-way street (`facility_shown`, the contraflow
the map shows), and a protected lane or path mapped as a way of its own beside the road. This
module finds both, from the live segment table and the line alone, with no rebuild:

- every segment within BESIDE_M of the line that runs along it (its two ends project at least
  ALONG_SHARE of its length apart onto the line, which leaves out the streets that cross it),
- "on" the line where its middle is within ON_M of it, else "beside" it, kept only where it is
  a bike way (trail class, or a path or protected lane by `facility`),
- each with where it runs along the line (metres from the line's start) and whether it runs
  the way the line does (`with_line`), so a one-way's contraflow lane counts only for a rider
  going against the traffic.

Nothing about a rider is read or kept: the line is the planned route's, and the answer is the
map's own rows.
"""

from __future__ import annotations

import json
import logging

from django.conf import settings

from pipeline.schema import validate_schema_name

from . import segment_info

logger = logging.getLogger(__name__)

# The middle of a way this close to the line is on it (a road's centreline and the route traced
# along it; our default, unmeasured). Further, up to BESIDE_M, it is beside it: as
# `routemaker.facility.BESIDE_M`'s separately mapped lanes, 3 to 12 m off the centreline, with
# room for a wide boulevard's far side path (our default, unmeasured).
ON_M = 8.0
BESIDE_M = 25.0
# A way runs along the line where its ends project at least this share of its length apart
# (our default, unmeasured): a cross street projects to one spot.
ALONG_SHARE = 0.5
# The longest line read, in points (a corridor, not a long ride): the connector sends at most
# 500 at 5 decimals, inside the API's 16 KiB body.
MAX_POINTS = 600

COLUMNS = (
    "facility",
    "facility_shown",
    "separate_bikeway",
    "stress_tier",
    "stress_half",
    "is_trail_class",
    "sidepath_name",
    "trail_name",
    "road_speed_mph",
    "road_lanes",
    "road_oneway",
    "volume_aadt",
    "volume_source",
    "stress_assumed",
    "map_class",
    "mtb_only",
)

_ALONG = """
WITH r AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%(line)s), 4326) AS g),
rl AS (SELECT g, ST_Length(g::geography) AS len FROM r),
c AS (
    SELECT s.osm_way_id, s.ordinal,
           ST_LineLocatePoint(rl.g, ST_StartPoint(s.geometry)) AS ta,
           ST_LineLocatePoint(rl.g, ST_EndPoint(s.geometry)) AS tb,
           ST_Distance(ST_LineInterpolatePoint(s.geometry, 0.5)::geography, rl.g::geography)
               AS off_m,
           ST_Length(s.geometry::geography) AS seg_m,
           rl.len AS line_m,
           {columns}
    FROM {schema}.segment AS s, rl
    WHERE s.geometry && ST_Expand(rl.g, 0.0005)
      AND ST_DWithin(s.geometry::geography, rl.g::geography, %(beside)s)
)
SELECT * FROM c
WHERE abs(tb - ta) * line_m >= %(share)s * seg_m AND off_m <= %(beside)s
ORDER BY least(ta, tb)
"""


class Unavailable(RuntimeError):
    """The live table cannot be read."""


def _select(present: frozenset[str]) -> str:
    return ", ".join(f"s.{c}" if c in present else f"NULL AS {c}" for c in COLUMNS)


def _bike_way(row: dict) -> bool:
    """A way beside the line that a rider would take instead of the road: a bike way."""
    if row.get("mtb_only") or row.get("map_class") in ("barred", "hidden"):
        return False
    return bool(row.get("is_trail_class")) or row.get("facility") in ("path", "protected")


def along(line: list[list[float]]) -> list[dict]:
    """The segments along `line` ([lon, lat] points) and the bike ways beside it, in order
    along it: {from_m, to_m, role ("on" or "beside"), off_m, with_line, way_id, and the map's
    own columns}. Raises Unavailable where the table cannot be read."""
    if len(line) < 2:
        return []
    line = line[:MAX_POINTS]
    geojson = json.dumps({"type": "LineString", "coordinates": [[p[0], p[1]] for p in line]})
    try:
        schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
        present = segment_info.live_columns(schema)
        from .routing import plan_cursor

        with plan_cursor(cap_s=10.0) as cursor:
            cursor.execute(
                _ALONG.format(schema=schema, columns=_select(present)),
                {"line": geojson, "beside": BESIDE_M, "share": ALONG_SHARE},
            )
            names = [d[0] for d in cursor.description]
            rows = [dict(zip(names, r, strict=True)) for r in cursor.fetchall()]
    except Exception as failed:  # noqa: BLE001 - a missing or locked table is "unavailable"
        logger.warning("the corridor's ways could not be read", exc_info=True)
        raise Unavailable("the map's ways could not be read") from failed
    out = []
    for row in rows:
        on = row["off_m"] <= ON_M
        if not on and not _bike_way(row):
            continue
        if row.get("map_class") == "hidden" and on:
            continue
        line_m = row.pop("line_m")
        ta, tb = row.pop("ta"), row.pop("tb")
        assumed = row.get("stress_assumed")
        if isinstance(assumed, str):
            assumed = json.loads(assumed)
        out.append(
            {
                "from_m": round(min(ta, tb) * line_m),
                "to_m": round(max(ta, tb) * line_m),
                "role": "on" if on else "beside",
                "off_m": round(row.pop("off_m"), 1),
                "with_line": tb >= ta,
                "way_id": row.pop("osm_way_id"),
                "seg_m": round(row.pop("seg_m")),
                **{k: v for k, v in row.items() if k not in ("ordinal", "stress_assumed")},
                "stress_assumed": assumed or [],
            }
        )
    return out


def rider_facility(row: dict) -> str:
    """The facility a rider going the line's way has on an "on" row: a one-way's contraflow
    lane (`facility_shown`) counts against the traffic only (the way's own direction is the
    traffic's, `road_oneway`)."""
    own = row.get("facility") or "none"
    shown = row.get("facility_shown")
    if shown and row.get("road_oneway") and not row.get("with_line"):
        return shown
    return own
