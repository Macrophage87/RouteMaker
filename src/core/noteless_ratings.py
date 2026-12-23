"""The rated stretches whose Why line has no note of ours (`manage.py noteless_ratings`).

An approved stress row a rider may read about (public, its note approved:
`routemaker.stress.StressAdjustment.is_shown`) but with no `public_note` leaves the road panel to
say what the rating rests on from the road's own facts (`core.segment_info.own_evidence_words`;
the owner, 2026-12-21, of a rural road: "There needs to be more, is this area sparse from census
data, etc"). This lists those stretches, one adjustment a line, with the ways and the facts a
writer of the note would read, so a note can be written for each (a person, or a batch through
the API) and loaded as a note-only change.

Read from:

- **The override table** (`public.override`): approved rows not superseded, kind `stress`, whose
  value is public, its note approved, and has no `public_note`. One adjustment may span ways:
  its tier, half, floor, category and display are its first row's; every row is carried as it
  is (`override_rows`: way, exact value, source), for a note-only change.
- **The segment table** (`{schema}.segment`; `--schema live` on the box before its export renames
  it): every row carrying such an adjustment with no note written, so only stretches on the map
  are listed. The facts are the panel's own (`core.segment_info.road_facts`), from the longest
  piece of the stretch, and each way's raw columns (speed and whether posted, count, year and
  source, lanes, setting, urban, surface, bike facility). No grade: the table has none.
- **The extract** (`--pbf`, optional): each way's `highway`, `name` and `ref`, which the table
  does not keep; without it, names from the table's trail and sidepath names only.

Streaming: the segment rows come through a server-side cursor in adjustment order and one
adjustment is held at a time. Writes `noteless-ratings.jsonl.gz` and `noteless-ratings-summary.json`
(counts by area and level, ways, miles; and the approved noteless rows a rider cannot read, by
why, which a note alone would not show). Read only.

**Notes a rider cannot read** (`unshown`, `unshown-notes.jsonl.gz`): the other side. On the beta
some of the 2026-12-18 sweep's rows read "RouteMaker's raters" with no note, and a note may well
be there: a hidden row, or one whose category and note are still `proposed`, reaches the road
panel as its id and nothing else (`StressAdjustment.exposed`). So this lists every approved, live
stress row that has a `public_note` a rider cannot read, one adjustment a line (its visibility
and annotation status, the note, its ways and rows, its area from the map's first piece of it),
with counts by why and by area in the summary, for the owner to decide. It changes nothing.
"""

from __future__ import annotations

import gzip
import json
import logging
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

from django.db import connection, transaction

from pipeline.schema import validate_schema_name
from routemaker import coverage, setting

from . import segment_info as si

log = logging.getLogger(__name__)

ITEMS = "noteless-ratings.jsonl.gz"
SUMMARY = "noteless-ratings-summary.json"
UNSHOWN = "unshown-notes.jsonl.gz"
METRES_PER_MILE = 1609.344

# The segment columns read, beyond the panel's (`segment_info`'s): where the table has them.
_EXTRA_COLUMNS = ("trail_name", "sidepath_name", "mtb_name")

# An approved, live stress row with no public note, as SQL over `override`.
_NOTELESS = """
    kind = 'stress' AND approved AND superseded_by_id IS NULL
    AND coalesce(btrim(value->>'public_note'), '') = ''
"""
_SHOWN = "value->>'visibility' = 'public' AND value->>'annotation_status' = 'approved'"


def _columns(schema: str) -> list[str]:
    have = si.live_columns(schema)
    wanted = (*si.REQUIRED_COLUMNS, *si.OPTIONAL_COLUMNS, *_EXTRA_COLUMNS)
    return [c for c in dict.fromkeys(wanted) if c in have]


def wanted_ways(schema: str) -> set[int]:
    """The ways of the listed stretches, for the extract's pass."""
    schema = validate_schema_name(schema)
    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT DISTINCT s.osm_way_id FROM {schema}.segment AS s
            WHERE s.stress_adjustment_note IS NULL AND s.stress_adjustment_id IN (
                SELECT value->>'adjustment_id' FROM override WHERE {_NOTELESS} AND {_SHOWN})
            """
        )
        return {int(row[0]) for row in cursor.fetchall()}


def way_tags(pbf: Path, ways: set[int]) -> dict[int, dict[str, str]]:
    """`highway`, `name` and `ref` of `ways` from the extract, in one pass over its ways."""
    import osmium

    out: dict[int, dict[str, str]] = {}
    if not ways:
        return out
    processor = osmium.FileProcessor(str(pbf), osmium.osm.WAY).with_filter(
        osmium.filter.KeyFilter("highway")
    )
    for way in processor:
        if way.id in ways:
            tags = {k: way.tags.get(k) for k in ("highway", "name", "ref")}
            out[way.id] = {k: v for k, v in tags.items() if v}
    return out


def _rows(schema: str) -> Iterator[dict]:
    """The segment rows of the listed stretches, in adjustment, way and piece order, each with
    its length in metres and start point, and on a stretch's first row alone its override rows
    (`override_rows`): one adjustment can span over 6,000 ways, and with all of them on every row
    memory grew by the square (the likely cause of the 2026-12-23 build's 35 GB peak)."""
    schema = validate_schema_name(schema)
    columns = list(dict.fromkeys((*_columns(schema), "osm_way_id", "ordinal")))
    select = ", ".join(f"s.{c}" for c in columns)
    sql = f"""
        WITH o AS (
            SELECT value->>'adjustment_id' AS adj,
                   json_agg(json_build_object(
                       'osm_way_id', osm_way_id, 'value', value, 'source', source
                   ) ORDER BY osm_way_id, id) AS override_rows
            FROM override WHERE {_NOTELESS} AND {_SHOWN}
            GROUP BY 1
        ), listed AS (
            SELECT {select},
                   ST_Length(s.geometry::geography) AS length_m,
                   ST_X(ST_StartPoint(s.geometry)) AS lon, ST_Y(ST_StartPoint(s.geometry)) AS lat,
                   row_number() OVER (
                       PARTITION BY s.stress_adjustment_id ORDER BY s.osm_way_id, s.ordinal
                   ) AS nth
            FROM {schema}.segment AS s
            WHERE s.stress_adjustment_note IS NULL
              AND s.stress_adjustment_id IN (SELECT adj FROM o)
        )
        SELECT listed.*, o.override_rows
        FROM listed LEFT JOIN o ON listed.nth = 1 AND o.adj = listed.stress_adjustment_id
        ORDER BY listed.stress_adjustment_id, listed.nth
    """
    # A named (server-side) cursor streams the rows; psycopg2 allows one only in a transaction.
    with transaction.atomic(), connection.connection.cursor(name="noteless_ratings") as cursor:
        cursor.itersize = 5000
        cursor.execute(sql)
        names = [d[0] for d in cursor.description]
        for row in cursor:
            out = dict(zip(names, row, strict=True))
            if isinstance(out["override_rows"], str):
                out["override_rows"] = json.loads(out["override_rows"])
            yield out


def _grouped(rows: Iterable[dict]) -> Iterator[list[dict]]:
    group: list[dict] = []
    for row in rows:
        if group and row["stress_adjustment_id"] != group[0]["stress_adjustment_id"]:
            yield group
            group = []
        group.append(row)
    if group:
        yield group


def _raw(row: dict) -> dict:
    """One way's facts as the table holds them, for a writer who wants the numbers."""
    assumed = [str(a) for a in (si._json(row.get("stress_assumed")) or [])]
    speed = row.get("road_speed_mph")
    sq_mi = row.get("setting_sq_mi")
    people, jobs = row.get("setting_people"), row.get("setting_jobs")
    band = (
        setting.band(people, jobs, float(sq_mi))
        if sq_mi and people is not None and jobs is not None
        else None
    )
    out = {
        "speed_mph": speed,
        "speed_posted": (
            None if speed is None else "maxspeed" not in assumed and "maxspeed unit" not in assumed
        ),
        "speed_how": si._speed_how(row) if speed is not None else None,
        "aadt": row.get("volume_aadt"),
        "aadt_year": row.get("volume_year"),
        "aadt_source": row.get("volume_source"),
        "count_check": row.get("volume_check"),
        # Never in `aadt`: an estimate for a road no agency counted.
        "aadt_estimate": si._json(row.get("volume_estimate")),
        "lanes": row.get("road_lanes"),
        "lanes_fewer": row.get("road_lanes_fewer"),
        "oneway": row.get("road_oneway"),
        "urban": row.get("road_urban"),
        "setting_band": band,
        "setting_people": people,
        "setting_homes": row.get("setting_homes"),
        "setting_jobs": jobs,
        "setting_sq_mi": round(float(sq_mi), 3) if sq_mi else None,
        "unpaved": row.get("is_unpaved"),
        "rough": row.get("is_rough"),
        "pavement_pci": row.get("pavement_pci"),
        "bike_facility": row.get("facility_shown") or row.get("facility"),
        "path": bool(row.get("is_trail_class")),
        "assumed": assumed,
    }
    return {k: v for k, v in out.items() if v is not None and v != []}


def _name(row: dict, tags: dict[str, str]) -> str | None:
    return (
        tags.get("name")
        or tags.get("ref")
        or row.get("mtb_name")
        or row.get("trail_name")
        or row.get("sidepath_name")
        or None
    )


# The router's use or classification for an OSM `highway`, as Valhalla sets them, so the kind
# said here is the panel's (`segment_info.road_kind`); the table keeps no class.
_HIGHWAY_USES = {
    "cycleway": "cycleway",
    "path": "path",
    "footway": "footway",
    "pedestrian": "pedestrian",
    "bridleway": "bridleway",
    "steps": "steps",
    "track": "track",
    "living_street": "living_street",
    "service": "service_road",
}
_HIGHWAY_CLASSES = {
    "motorway": "motorway",
    "trunk": "trunk",
    "primary": "primary",
    "secondary": "secondary",
    "tertiary": "tertiary",
    "unclassified": "unclassified",
    "residential": "residential",
}


def road_kind(row: dict, highway: str | None) -> str:
    """The kind of way the road panel names for `row`, from its OSM `highway` (the extract's);
    "Road" without one, as the panel says with no router answer."""
    router: dict[str, str] = {}
    highway = highway or ""
    if highway.endswith("_link"):
        router["use"] = "ramp"
    elif highway in _HIGHWAY_USES:
        router["use"] = _HIGHWAY_USES[highway]
    elif highway in _HIGHWAY_CLASSES:
        router["classification"] = _HIGHWAY_CLASSES[highway]
    return si.road_kind(router, row)[0]


def item(group: list[dict], tags: dict[int, dict[str, str]]) -> dict:
    """One adjustment's line."""
    rows = group[0]["override_rows"]
    value = rows[0]["value"]
    ways: dict[int, dict] = {}
    longest: dict[int, dict] = {}
    for row in group:
        way = int(row["osm_way_id"])
        length = float(row["length_m"] or 0.0)
        entry = ways.setdefault(way, {"osm_way_id": way, "length_m": 0.0, "pieces": 0})
        entry["length_m"] += length
        entry["pieces"] += 1
        if way not in longest or length > float(longest[way]["length_m"] or 0.0):
            longest[way] = row
    out_ways = []
    for way, entry in ways.items():
        row = longest[way]
        found = tags.get(way, {})
        out_ways.append(
            {
                "osm_way_id": way,
                "name": _name(row, found),
                "highway": found.get("highway"),
                "length_m": round(entry["length_m"], 1),
                "pieces": entry["pieces"],
                "facts": _raw(row),
            }
        )
    main = max(group, key=lambda r: float(r["length_m"] or 0.0))
    facts = [
        {k: f[k] for k in ("id", "label", "value", "kind", "source", "date") if f.get(k)}
        for f in si.road_facts(main)
    ]
    computed = main.get("stress_computed_tier")
    return {
        "adjustment_id": main["stress_adjustment_id"],
        "tier": int(value["tier"]),
        "half": bool(value.get("half")),
        "level": si.step_label(si.step_value(int(value["tier"]), bool(value.get("half")))),
        "at_least": bool(value.get("at_least")),
        "category": value.get("category"),
        "display": value.get("display"),
        "computed_tier": int(computed) if computed is not None else None,
        "computed_half": bool(main.get("stress_computed_half")),
        "direction": main.get("stress_adjustment_direction"),
        "rule": main.get("stress_rule"),
        "area": coverage.area_of(float(main["lon"]), float(main["lat"])),
        "length_m": round(sum(w["length_m"] for w in out_ways), 1),
        "panel_says": si.why_words(
            main, road_kind(main, tags.get(int(main["osm_way_id"]), {}).get("highway"))
        ),
        "facts": facts,
        "ways": out_ways,
        # The override rows themselves, exactly, for a note-only change: a file that loads the
        # same value with a `public_note` updates each in place (`load_access_overrides`,
        # `update`). Their ways may differ from the map's where OSM split a way since.
        "override_rows": rows,
    }


_UNSHOWN_NOTE = """
    kind = 'stress' AND approved AND superseded_by_id IS NULL
    AND coalesce(btrim(value->>'public_note'), '') <> ''
"""


def unshown(schema: str) -> Iterator[dict]:
    """Each adjustment whose approved rows carry a note a rider cannot read (hidden, or its
    category and note proposed), with its rows and where its first way lies on the map."""
    schema = validate_schema_name(schema)
    sql = f"""
        SELECT o.value->>'adjustment_id' AS adjustment_id,
               json_agg(json_build_object(
                   'osm_way_id', o.osm_way_id, 'value', o.value, 'source', o.source
               ) ORDER BY o.osm_way_id, o.id) AS override_rows,
               (array_agg(p.lon ORDER BY o.osm_way_id) FILTER (WHERE p.lon IS NOT NULL))[1],
               (array_agg(p.lat ORDER BY o.osm_way_id) FILTER (WHERE p.lat IS NOT NULL))[1]
        FROM override AS o
        LEFT JOIN LATERAL (
            SELECT ST_X(ST_StartPoint(s.geometry)) AS lon, ST_Y(ST_StartPoint(s.geometry)) AS lat
            FROM {schema}.segment AS s WHERE s.osm_way_id = o.osm_way_id
            ORDER BY s.ordinal LIMIT 1
        ) AS p ON true
        WHERE {_UNSHOWN_NOTE} AND NOT ({_SHOWN})
        GROUP BY 1 ORDER BY 1
    """
    with connection.cursor() as cursor:
        cursor.execute(sql)
        for adjustment, rows, lon, lat in cursor.fetchall():
            rows = json.loads(rows) if isinstance(rows, str) else rows
            values = [r["value"] for r in rows]
            whys = sorted(
                {f"{v.get('visibility', '?')}/{v.get('annotation_status', '?')}" for v in values}
            )
            notes = list(dict.fromkeys(r["value"].get("public_note") for r in rows))
            area = coverage.area_of(float(lon), float(lat)) if lon is not None else None
            yield {
                "adjustment_id": adjustment,
                "why": whys,
                "notes": notes,
                "category": rows[0]["value"].get("category"),
                "display": rows[0]["value"].get("display"),
                "level": si.step_label(
                    si.step_value(int(rows[0]["value"]["tier"]), bool(rows[0]["value"].get("half")))
                ),
                "on_map": lon is not None,
                "area": area if lon is not None else None,
                "ways": sorted({int(r["osm_way_id"]) for r in rows}),
                "override_rows": rows,
            }


def unshown_counts() -> dict[str, int]:
    """Approved noteless stretches a rider cannot read about, by why: a note alone would not
    show on them (hidden, or its category and note not approved)."""
    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT coalesce(value->>'visibility', '?') || '/' ||
                   coalesce(value->>'annotation_status', '?'),
                   count(DISTINCT value->>'adjustment_id')
            FROM override WHERE {_NOTELESS} AND NOT ({_SHOWN})
            GROUP BY 1 ORDER BY 1
            """
        )
        return {key: int(n) for key, n in cursor.fetchall()}


def _write_unshown(out: Path, schema: str) -> dict:
    """Writes UNSHOWN; returns its counts by why and by area."""
    by_why: Counter[str] = Counter()
    by_area: dict[str, Counter[str]] = {}
    stretches = 0
    part = out / (UNSHOWN + ".part")
    with gzip.open(part, "wt", encoding="utf-8") as lines:
        for line in unshown(schema):
            lines.write(json.dumps(line, sort_keys=True, default=str) + "\n")
            stretches += 1
            why = " + ".join(line["why"])
            by_why[why] += 1
            area = line["area"] or ("outside the areas" if line["on_map"] else "not on the map")
            by_area.setdefault(area, Counter())[why] += 1
    part.replace(out / UNSHOWN)
    return {
        "stretches": stretches,
        "by_why": dict(sorted(by_why.items())),
        "by_area": {a: dict(sorted(c.items())) for a, c in sorted(by_area.items())},
    }


def export(
    out: Path,
    schema: str,
    pbf: Path | None = None,
    say: Callable[[str], None] = log.info,
) -> dict:
    """Writes ITEMS and SUMMARY under `out`; returns the summary."""
    out.mkdir(parents=True, exist_ok=True)
    tags: dict[int, dict[str, str]] = {}
    if pbf is not None:
        ways = wanted_ways(schema)
        say(f"Reading the class and name of {len(ways):,} ways from {pbf} ...")
        tags = way_tags(pbf, ways)
    by_area: Counter[str] = Counter()
    by_level: Counter[str] = Counter()
    miles_by_area: Counter[str] = Counter()
    stretches = ways_n = pieces = 0
    metres = 0.0
    part = out / (ITEMS + ".part")
    with gzip.open(part, "wt", encoding="utf-8") as items:
        for group in _grouped(_rows(schema)):
            line = item(group, tags)
            items.write(json.dumps(line, sort_keys=True, default=str) + "\n")
            area = line["area"] or "outside the areas"
            stretches += 1
            ways_n += len(line["ways"])
            pieces += len(group)
            metres += line["length_m"]
            by_area[area] += 1
            miles_by_area[area] += line["length_m"] / METRES_PER_MILE
            by_level[line["level"]] += 1
    part.replace(out / ITEMS)
    summary = {
        "schema": schema,
        "stretches": stretches,
        "ways": ways_n,
        "pieces": pieces,
        "miles": round(metres / METRES_PER_MILE, 1),
        "by_area": {
            a: {"stretches": n, "miles": round(miles_by_area[a], 1)}
            for a, n in sorted(by_area.items())
        },
        "by_level": dict(sorted(by_level.items())),
        "names_from_extract": pbf is not None,
        "not_shown_noteless": unshown_counts(),
        "unshown_notes": _write_unshown(out, schema),
    }
    (out / SUMMARY).write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    return summary
