"""The two reads of the map's database: which segments and rated crossings, and which columns.

    sql.py roads META.json SCHEMA COLUMN[,COLUMN...]     the segment table's columns it has
    sql.py junctions META.json

Prints one COPY statement for psql, clipped to the area's box and sent row by row as it is read
(a whole layer held in memory once ran a server out of it). Standard library only.

Speeds and counts from the agencies whose records we may use but not hand on are left
blank, as in the open data download (`routemaker.open_data`), because ranked.csv carries them.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))

from routemaker import open_data  # noqa: E402 - needs the path above

# The columns of the files written, the same whether they come from the database or from an open
# data download (from_export.py).
ROADS = (
    "osm_way_id", "ordinal", "lts", "rule", "facility", "map_class", "closed",
    "walk_bike", "mtb_only", "speed_mph", "aadt", "sidepath_name", "geom",
)  # fmt: skip
JUNCTIONS = ("junction", "node", "control", "cross_lts", "cross_delay_s", "lon", "lat")

# Reasons that leave a way open to bicycles; any other one closes it. The words are
# `core.segment_info.ACCESS_WORDS`, which a test holds this to.
OPEN_REASONS = ("override_open", "bicycle_use_sidepath")
NEEDED = ("osm_way_id", "ordinal", "geometry", "stress_tier", "stress_rule", "map_class")


def _quoted(values) -> str:
    return ", ".join("'" + v.replace("'", "''") + "'" for v in sorted(values))


def _box(meta: dict, key: str) -> str:
    return "ST_MakeEnvelope({}, {}, {}, {}, 4326)".format(*(repr(float(v)) for v in meta[key]))


def roads(meta: dict, schema: str, columns) -> str:
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", schema):
        raise SystemExit(f"sql.py: not a schema name: {schema!r}")
    have = set(columns)
    lacking = [c for c in NEEDED if c not in have]
    if lacking:
        raise SystemExit(f"sql.py: {schema}.segment has no {', '.join(lacking)}")

    def col(name: str, type_: str) -> str:
        # A column newer than this table is read as empty.
        return f"s.{name}" if name in have else f"NULL::{type_}"

    counts = _quoted(open_data.OPEN_ROAD_AGENCIES)
    speeds = _quoted({"", *open_data.OPEN_ROAD_AGENCIES, *open_data.NOT_AN_AGENCY} - {None})
    sources = col("attr_sources", "jsonb")
    fields = {
        "osm_way_id": "s.osm_way_id",
        "ordinal": "s.ordinal",
        "lts": f"s.stress_tier + CASE WHEN {col('stress_half', 'boolean')} AND s.stress_tier < 5"
        " THEN 0.5 ELSE 0 END",
        "rule": "s.stress_rule",
        "facility": col("facility", "text"),
        "map_class": "s.map_class",
        "closed": f"COALESCE({col('bike_access_reason', 'text')} NOT IN ('', "
        f"{_quoted(OPEN_REASONS)}), false)",
        "walk_bike": col("walk_bike", "boolean"),
        "mtb_only": col("mtb_only", "boolean"),
        "speed_mph": f"CASE WHEN COALESCE({sources}->>'maxspeed', '') IN ({speeds})"
        f" THEN {col('road_speed_mph', 'integer')} END",
        "aadt": f"CASE WHEN COALESCE({col('volume_source', 'text')}, '') IN ({counts})"
        f" THEN {col('volume_aadt', 'integer')} END",
        "sidepath_name": col("sidepath_name", "text"),
        "geom": "encode(ST_AsBinary(s.geometry), 'hex')",
    }
    select = ", ".join(f"{fields[name]} AS {name}" for name in ROADS)
    return (
        f"COPY (SELECT {select} FROM {schema}.segment s WHERE s.geometry && "
        f"{_box(meta, 'road_box')} ORDER BY s.osm_way_id, s.ordinal) "
        "TO STDOUT WITH (FORMAT csv, HEADER)"
    )


def junctions(meta: dict) -> str:
    return (
        "COPY (SELECT junction, node, control, cross_stress AS cross_lts, cross_delay_s, "
        "ST_X(location) AS lon, ST_Y(location) AS lat FROM public.core_junctionrater "
        f"WHERE location && {_box(meta, 'junction_box')} ORDER BY junction, node) "
        "TO STDOUT WITH (FORMAT csv, HEADER)"
    )


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 4) or argv[0] != ("junctions" if len(argv) == 2 else "roads"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    meta = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    print(junctions(meta) if argv[0] == "junctions" else roads(meta, argv[2], argv[3].split(",")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
