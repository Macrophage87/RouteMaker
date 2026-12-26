"""The facts of the change report the cloud box writes after a build (`manage.py change_report`;
docs/OPERATIONS.md, "The change report from the box"): the old map against the new one, for the
owner to read on his phone before he approves an ordinary rebuild. `routemaker.change_report`
turns them into checks and a page.

No comparison of its own: the changed roads are Review's rebuild list
(`stress_review.compute_rebuild`), the county figures `stress_changes`, the agency counts
`import_cloud_build`'s.

Private by what it reads. Only the two segment schemas, Review's rebuild rows (computed here
from those two schemas and rolled back, so nothing is left in the database),
reference/counties.geojson and the row counts of the build's own spot-fixes.csv. Never riders'
suggestions, the pending agencies' ratings, overrides and their reasons, accounts, or a setting
that names a server
(tests/test_change_report.py holds it to that list).
"""

from __future__ import annotations

import csv
import json
from dataclasses import asdict
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction

from pipeline.schema import validate_schema_name
from pipeline.spot_fixes import FIXED, LISTED, REPORT_NAME
from pipeline.variants import Variant
from routemaker.agency_lts import source_name

from . import stress_changes, stress_review
from .models import ReviewItem

METRES_PER_MILE = 1609.344
# The longest one statement may run (our default, unmeasured).
STATEMENT_TIMEOUT = "20min"
# Named changes listed in the page (our default).
ROADS_MAX = 60
SIDE_TABLES = (
    "offline_way",
    "offline_place",
    "offline_barred",
    "offline_sign",
    "border_crossing",
)


def _rows(sql: str, params=()) -> list[tuple]:
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def _has(schema: str, table: str) -> bool:
    return _rows("SELECT to_regclass(%s) IS NOT NULL", [f"{schema}.{table}"])[0][0]


def _shown(schema: str) -> str:
    """The ways the miles count: not the hidden ones, nor a road's own ridden sidewalks, which
    Review's rebuild list leaves out as well."""
    rules = ", ".join(f"'{rule}'" for rule in stress_review.SIDEWALK_RULES)
    hidden = "map_class <> 'hidden' AND " if "map_class" in stress_review._columns(schema) else ""
    return f"{hidden}stress_rule NOT IN ({rules})"


def miles_by_level(schema: str) -> dict[str, float]:
    """{"1".."5", "closed": miles}."""
    closed = (
        f"map_class = '{stress_review.CLOSED_CLASS}'"
        if "map_class" in stress_review._columns(schema)
        else "false"
    )
    miles = {k: 0.0 for k in ("1", "2", "3", "4", "5", "closed")}
    for key, metres in _rows(
        f"SELECT CASE WHEN {closed} THEN 'closed' ELSE stress_tier::text END, "
        f"sum(ST_Length(geometry::geography)) FROM {schema}.segment "
        f"WHERE {_shown(schema)} GROUP BY 1"
    ):
        miles[key] = metres / METRES_PER_MILE
    return miles


def areas(old: str, new: str) -> list[dict]:
    """The road pieces of each served area in both maps, by where each piece starts: an area's
    outline where it has one, so a neighbor's roads in the corner of its box never count."""
    shapes: list[tuple[str, str, str]] = [
        (name, settings.COVERAGE_AREA_LABELS.get(name, name), _box_json(box))
        for name, box in settings.COVERAGE_AREAS.items()
    ]
    for name, area in settings.COVERAGE_JOINED.items():
        label = settings.JOINED_AREA_LABELS.get(name, name)
        shapes += [(name, label, shape) for shape in _outline(area["outline"])]
    totals: dict[str, dict] = {}
    for name, label, shape in shapes:
        row = totals.setdefault(name, {"name": name, "label": label, "old": 0, "new": 0})
        for side, schema in (("old", old), ("new", new)):
            row[side] += _rows(
                f"""WITH a AS MATERIALIZED (
                        SELECT ST_Subdivide(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)) AS g)
                    SELECT count(*) FROM {schema}.segment s
                    WHERE EXISTS (
                        SELECT 1 FROM a WHERE ST_Intersects(a.g, ST_StartPoint(s.geometry)))
                      AND s.geometry && (SELECT ST_SetSRID(ST_Extent(g)::geometry, 4326) FROM a)""",
                [shape],
            )[0][0]
    return list(totals.values())


def _box_json(box) -> str:
    w, s, e, n = box
    return json.dumps(
        {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}
    )


def _outline(path) -> list[str]:
    document = json.loads(path.read_text())
    if document.get("type") == "FeatureCollection":
        return [json.dumps(f["geometry"]) for f in document["features"] if f.get("geometry")]
    return [json.dumps(document.get("geometry") or document)]


def side_tables(old: str, new: str) -> list[dict]:
    """The rows of each table beside the segments; None where a map has no such table."""

    def count(schema: str, table: str) -> int | None:
        return (
            _rows(f"SELECT count(*) FROM {schema}.{table}")[0][0] if _has(schema, table) else None
        )

    return [{"name": t, "old": count(old, t), "new": count(new, t)} for t in SIDE_TABLES]


def agencies(old: str, new: str) -> list[dict]:
    """The approved agencies' rated pieces in both maps (never a pending agency's)."""
    from .management.commands.import_cloud_build import agency_rating_counts

    before, after = agency_rating_counts(old) or {}, agency_rating_counts(new) or {}
    return [
        {
            "name": source_name(agency),
            "old": before[agency][0] if agency in before else None,
            "new": rated,
        }
        for agency, (rated, _used) in after.items()
    ]


def graphs(build: str) -> dict[str, bool]:
    return {
        v.value: (settings.TILES_DIR / v.value / build / "tiles.tar").is_file() for v in Variant
    }


class _Undo(Exception):
    """Rolls Review's rows back once they are read."""


def changed_roads(old: str, new: str, build: str) -> dict:
    """Review's rebuild list, summed: miles calmer, more stressful, newly closed and newly open
    to bicycles, and the largest changes by road name. A road closed to bicycles in both maps is
    left out: its level reaches no rider. Its rows are rolled back."""
    found: dict = {}
    # A closed road is not in the new map's network, so its name is the old one's.
    joins, names = "", ["NULLIF(i.name, '')"]
    for alias, schema in (("n", new), ("o", old)):
        if _has(schema, "offline_way"):
            joins += f" LEFT JOIN {schema}.offline_way {alias} ON {alias}.osm_way_id = i.osm_way_id"
            names.append(f"NULLIF({alias}.name, '')")
    way = "CASE WHEN i.new_closed AND NOT i.old_closed THEN 'closed' " + (
        "WHEN i.old_closed AND NOT i.new_closed THEN 'reopened' "
        "WHEN i.new_step < i.old_step THEN 'calmer' ELSE 'busier' END"
    )
    queue = ReviewItem.Queue.REBUILD.value
    where = "WHERE i.queue = %s AND i.build_id = %s AND NOT (i.old_closed AND i.new_closed)"
    try:
        with transaction.atomic():
            stress_review.compute_rebuild(build, old, new, stretches=False)
            found["totals"] = {
                k: {"roads": count, "miles": metres / METRES_PER_MILE}
                for k, count, metres in _rows(
                    f"SELECT {way}, count(*), sum(i.length_m) FROM review_item i {where} "
                    "GROUP BY 1",
                    [queue, build],
                )
            }
            rows = _rows(
                f"""
                SELECT COALESCE({", ".join(names)}, '') AS road, i.area, {way} AS way,
                       i.old_step::float8, i.new_step::float8,
                       sum(i.length_m) AS metres,
                       (array_agg(ST_Y(i.point) ORDER BY i.length_m DESC))[1],
                       (array_agg(ST_X(i.point) ORDER BY i.length_m DESC))[1]
                FROM review_item i {joins} {where}
                GROUP BY 1, 2, 3, 4, 5 ORDER BY metres DESC, 1, 2
                """,
                [queue, build],
            )
            raise _Undo
    except _Undo:
        pass
    found["unnamed_miles"] = sum(r[5] for r in rows if not r[0]) / METRES_PER_MILE
    found["roads"] = [
        {
            "name": name,
            "area": area,
            "way": kind,
            "old": before,
            "new": after,
            "miles": metres / METRES_PER_MILE,
            "lat": round(lat, 5) if lat is not None else None,
            "lon": round(lon, 5) if lon is not None else None,
        }
        for name, area, kind, before, after, metres, lat, lon in rows
        if name
    ][:ROADS_MAX]
    return found


def spot_fixes() -> dict[str, int] | None:
    """How many roads the last rebuild here fixed and listed (`pipeline.spot_fixes`), each
    counted once; None where its report cannot be read."""
    path = Path(settings.REBUILD_WORK_DIR) / "reports" / REPORT_NAME
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            found = {(row["kind"], row["way"]) for row in csv.DictReader(handle)}
    except (OSError, KeyError, ValueError):
        return None
    return {kind: sum(k == kind for k, _way in found) for kind in (FIXED, LISTED)}


def facts(old: str, new: str, build: str, old_build: str = "", old_is_home: bool = True) -> dict:
    """Everything the page's figures come from, as plain JSON. A part that fails is left out
    and named in `missing`, so one bad query does not cost the rest."""
    validate_schema_name(old)
    validate_schema_name(new)
    out: dict = {"build": build, "old_build": old_build, "old_is_home": old_is_home, "missing": []}
    out["spot_fixes"] = spot_fixes()
    # Where each area is, to say which have no test route.
    out["boxes"] = {n: [box] for n, box in settings.COVERAGE_AREAS.items()}
    out["boxes"] |= {n: a["boxes"] for n, a in settings.COVERAGE_JOINED.items()}

    def part(name: str, make) -> None:
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT}'")
                    # Stopped (box-report.sh), its query ends too, not only this process.
                    cursor.execute("SET LOCAL client_connection_check_interval = '5s'")
                out[name] = make()
        except Exception as error:  # noqa: BLE001 - said on the page and in the log
            out["missing"].append(name)
            # The kind of error alone goes in the page's facts: a message may name a host.
            print(f"change report: no {name}: {type(error).__name__}: {error}", flush=True)

    part("graphs", lambda: graphs(build))
    part("miles", lambda: {"old": miles_by_level(old), "new": miles_by_level(new)})
    part("changed", lambda: changed_roads(old, new, build))
    part("areas", lambda: areas(old, new))
    part("tables", lambda: side_tables(old, new))
    part("agencies", lambda: agencies(old, new))
    part("unpaired", lambda: asdict(stress_changes.unpaired(old, new)))
    # The PC's own stress change report, word for word.
    counted = stress_changes.Unpaired(**out["unpaired"]) if "unpaired" in out else None
    part(
        "stress_changes",
        lambda: stress_changes.report(old, new, settings.REBUILD_REFERENCE_DIR, counted),
    )
    return out
