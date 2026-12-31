"""Write the public data download from the live map tables (`manage.py export_open_data`).

Reads the live segment table, the junction ratings and the bike-parking file, and nothing
else: no ride, rider, account, location or log table is named here, and a test holds that
to be so. What each row says, and what the licences keep out, is `routemaker.open_data`; the
file formats are `routemaker.open_data_files`. docs/OPERATIONS.md, "The open data download",
is the procedure.

Out, split by metro area (the owner, 2026-12-29: "Let's have the later data releases split by
metro area"), in one folder named for the build date:

    routemaker-data-<date>/
        <area>/<area>.gpkg              every layer
        <area>/csv/<layer>.csv          one per layer, geometry as WKT
        <area>/geojson/<layer>.geojson  every layer but roads
        README.md, LICENSE.md
        agency-comparison.json          our ratings against each agency's, miles (the docs' charts)
    routemaker-data-<date>-<area>-gpkg.zip, -csv.zip, -geojson.zip; SHA256SUMS

The areas are whole counties (geodata/metro-areas.geojson, scripts/build_metro_areas.py). Each
road is in the one area it starts in, each junction and rack in the one it stands in; a rating
row or trail that crosses into another area is in both, each with its own part.

The zips and sources.csv are what goes on the GitHub data release (the owner, 2026-11-05: "GitHub
Releases"); uploading is the owner's step, after seeing the files.
"""

from __future__ import annotations

import hashlib
import json
import logging
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction

from pipeline import source
from routemaker import coverage, open_data
from routemaker import open_data_files as files

from .segment_info import ACCESS_WORDS

logger = logging.getLogger(__name__)

# The segment columns the road layer reads. A column a table from before it lacks is read
# as null (`_select`), so an older live table still exports.
ROAD_COLUMNS = (
    "osm_way_id",
    "ordinal",
    "stress_tier",
    "stress_half",
    "stress_rule",
    "stress_ratings",
    "stress_adjustment_id",
    "stress_adjustment_note",
    "stress_adjustment_display",
    "stress_computed_tier",
    "volume_source",
    "volume_aadt",
    "volume_year",
    "volume_estimate",
    "attr_sources",
    "facility",
    "is_trail_class",
    "is_unpaved",
    "is_rough",
    "lit",
    "road_speed_mph",
    "road_lanes",
    "road_lanes_fewer",
    "road_oneway",
    "bike_access_reason",
    "car_free_when",
    "map_class",
    "trail_name",
    "sidepath_name",
    "mtb_only",
    "mtb_level",
    "mtb_name",
    "walk_bike",
    "hazard",
    "scenic",
)


METRO_AREAS = Path(__file__).resolve().parent / "geodata/metro-areas.geojson"
# Our default: an area with fewer road pieces than this (the map's edge just reaching into it)
# goes with its neighbors. The largest area always stays.
MIN_AREA_ROADS = 50_000


def _schema() -> str:
    return settings.SEGMENT_SCHEMA_LIVE


def live_columns(schema: str | None = None) -> frozenset[str]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = 'segment'",
            [schema or _schema()],
        )
        return frozenset(name for (name,) in cursor.fetchall())


def _select(columns: frozenset[str]) -> str:
    return ", ".join(
        (f"s.{name}" if name in columns else f"NULL AS {name}") for name in ROAD_COLUMNS
    )


def _stream(sql: str, size: int) -> Iterator[tuple]:
    """A query's rows, `size` in memory at a time: the export runs in 256M on the beta."""
    # Inside a transaction, so the server-side cursor is not declared WITH HOLD, which would
    # have PostgreSQL copy every row and its geometry before the first fetch.
    with transaction.atomic(), connection.chunked_cursor() as cursor:
        cursor.execute(sql)
        while chunk := cursor.fetchmany(size):
            yield from chunk


@dataclass(frozen=True)
class Area:
    n: int
    key: str
    name: str


# The nearest outline to a point: the one it is in, or for a bridge past every shore the closest.
# No second sort key: with one, PostgreSQL sorts every outline for every road instead of asking the
# index (over an hour for 5 million roads, not about a minute).
_AREA_OF = "SELECT o.n FROM metro_outline o ORDER BY o.g OPERATOR(public.<->) {point} LIMIT 1"


def split_by_area(schema: str | None = None) -> list[Area]:
    """The metro areas the live roads are in, in the outlines' order. Leaves three temporary
    tables on this connection for the row readers: metro_outline (the areas kept), road_area and
    junction_area (the area of every segment and junction rating)."""
    schema = schema or _schema()
    features = json.loads(METRO_AREAS.read_text(encoding="utf-8"))["features"]
    areas = [Area(n, **f["properties"]) for n, f in enumerate(features)]
    road = _AREA_OF.format(point="ST_StartPoint(s.geometry)")
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("DROP TABLE IF EXISTS metro_outline, road_area, junction_area")
        cursor.execute("CREATE TEMP TABLE metro_outline (n int, g geometry)")
        for area, feature in zip(areas, features, strict=True):
            cursor.execute(
                "INSERT INTO metro_outline "
                "SELECT %s, ST_Subdivide(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326), 64)",
                [area.n, json.dumps(feature["geometry"])],
            )
        cursor.execute("CREATE INDEX ON metro_outline USING gist (g)")
        cursor.execute("ANALYZE metro_outline")
        cursor.execute(
            f"CREATE TEMP TABLE road_area AS SELECT s.id, ({road}) AS n FROM {schema}.segment s"
        )
        cursor.execute("SELECT n, count(*) FROM road_area GROUP BY n ORDER BY count(*) DESC, n")
        found = cursor.fetchall()
        kept = [n for n, count in found if count >= MIN_AREA_ROADS] or [n for n, _ in found[:1]]
        cursor.execute("DELETE FROM metro_outline WHERE NOT n = ANY(%s)", [kept])
        cursor.execute(
            f"UPDATE road_area r SET n = ({road}) FROM {schema}.segment s "
            "WHERE s.id = r.id AND NOT r.n = ANY(%s)",
            [kept],
        )
        cursor.execute("CREATE INDEX ON road_area (n, id)")
        cursor.execute("ANALYZE road_area")
        place = _AREA_OF.format(point="j.location")
        cursor.execute(
            f"CREATE TEMP TABLE junction_area AS SELECT j.id, ({place}) AS n "
            "FROM core_junctionrater j"
        )
        cursor.execute("CREATE INDEX ON junction_area (n, id)")
        cursor.execute("ANALYZE junction_area")
    return [area for area in areas if area.n in kept]


def road_rows(
    area: Area,
    schema: str | None = None,
    comparison: open_data.Comparison | None = None,
) -> Iterator[tuple[dict, bytes]]:
    """Every segment of one area (`split_by_area`) as the road layer carries it, streamed; each
    added to `comparison` on the way past, where one is given."""
    schema = schema or _schema()
    columns = live_columns(schema)
    names = [*ROAD_COLUMNS, "length_m"]
    sql = (
        f"SELECT {_select(columns)}, ST_Length(s.geometry::geography), "
        f"ST_AsBinary(s.geometry) FROM {schema}.segment s "
        f"JOIN road_area a USING (id) WHERE a.n = {area.n} "
        "ORDER BY s.osm_way_id, s.ordinal"
    )
    for record in _stream(sql, 2_000):
        row = dict(zip(names, record[:-1], strict=True))
        if isinstance(row["stress_ratings"], str):
            row["stress_ratings"] = json.loads(row["stress_ratings"])
        if comparison is not None:
            comparison.add(row, row["length_m"] or 0.0)
        yield open_data.road_row(row, ACCESS_WORDS), bytes(record[-1])


def rating_rows(area: Area, schema: str | None = None) -> Iterator[tuple[dict, bytes]]:
    """Each reviewed rating row, every way it covers in the area collected into one feature."""
    schema = schema or _schema()
    sql = f"""SELECT stress_adjustment_id, max(stress_tier), bool_or(stress_half),
                       max(stress_computed_tier), max(stress_adjustment_direction),
                       max(stress_adjustment_category), max(stress_adjustment_note),
                       max(stress_adjustment_display),
                       max((stress_ratings->>'formula')::int),
                       bool_or((stress_ratings->>'formula_half')::boolean),
                       count(DISTINCT osm_way_id),
                       sum(ST_Length(geometry::geography)),
                       ST_AsBinary(ST_Multi(ST_Collect(geometry)))
                FROM {schema}.segment JOIN road_area a USING (id)
                WHERE a.n = {area.n} AND stress_adjustment_id IS NOT NULL
                GROUP BY stress_adjustment_id ORDER BY stress_adjustment_id"""
    keys = (
        "row_id", "tier", "half", "computed_tier", "direction", "category", "note",
        "display", "formula", "formula_half", "ways", "length_m",
    )  # fmt: skip
    # A few at a time: one row can cover 29,000 ways (map 20261227T015857Z ran out of its 256M).
    for record in _stream(sql, 5):
        yield open_data.owner_row(dict(zip(keys, record[:-1], strict=True))), bytes(record[-1])


def trail_rows(area: Area, schema: str | None = None) -> Iterator[tuple[dict, bytes]]:
    """The area's part of each named trail, one feature a name."""
    schema = schema or _schema()
    sql = f"""SELECT trail_name, sum(ST_Length(geometry::geography)),
                       sum(CASE WHEN is_unpaved THEN ST_Length(geometry::geography) ELSE 0 END)
                           / NULLIF(sum(ST_Length(geometry::geography)), 0),
                       count(DISTINCT osm_way_id),
                       ST_AsBinary(ST_Multi(ST_LineMerge(ST_Collect(geometry))))
                FROM {schema}.segment JOIN road_area a USING (id)
                WHERE a.n = {area.n} AND trail_name IS NOT NULL
                GROUP BY trail_name ORDER BY trail_name"""
    for name, length_m, unpaved, ways, wkb in _stream(sql, 100):
        row = {"name": name, "length_m": length_m, "unpaved_share": unpaved, "ways": ways}
        yield open_data.trail_row(row), bytes(wkb)


def junction_rows(area: Area) -> Iterator[tuple[dict, bytes]]:
    """The raters' junction ratings, one point per node (empty until they are loaded)."""
    sql = f"""SELECT junction, node, control, cross_stress, cross_delay_s, left_stress,
                      left_delay_s, along_stress, along_delay_s, by_model,
                      ST_X(location), ST_Y(location)
               FROM core_junctionrater JOIN junction_area a USING (id)
               WHERE a.n = {area.n} ORDER BY junction, node"""
    keys = (
        "junction", "node", "control", "cross_stress", "cross_delay_s", "left_stress",
        "left_delay_s", "along_stress", "along_delay_s", "by_model",
    )  # fmt: skip
    for record in _stream(sql, 10_000):
        row = dict(zip(keys, record[:-2], strict=True))
        yield open_data.junction_row(row), files.point_wkb(record[-2], record[-1])


def check_complete(counts: dict[str, int]) -> None:
    """Every road and junction found at the start was written: a table loaded again during the
    export has new ids, and its rows would be left out without a word."""
    with connection.cursor() as cursor:
        for layer, query in (
            ("roads", "SELECT count(*) FROM road_area"),
            ("junctions", "SELECT count(*) FROM junction_area"),
        ):
            cursor.execute(query)
            (expected,) = cursor.fetchone()
            if counts.get(layer, 0) != expected:
                raise RuntimeError(
                    f"{counts.get(layer, 0):,} of {expected:,} {layer} were written: "
                    "the table changed during the export; run it again"
                )


def junction_areas() -> set[int]:
    """The areas (`Area.n`) with junction ratings."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT DISTINCT n FROM junction_area")
        return {n for (n,) in cursor.fetchall()}


# A segment counts as on an Arlington comfort line where at least this share of it lies
# within this many metres of the line (cross streets touch only a few metres of it).
ARLINGTON_BUFFER_M = 12
ARLINGTON_SHARE = 0.6


class ArlingtonUnavailable(OSError):
    """The county's service failed or answered with an error; Arlington is left out."""


def fetch_arlington(url: str = open_data.ARLINGTON_BCI_URL) -> list[tuple[str, str]]:
    """Arlington's comfort lines as (map code, GeoJSON geometry), read from the county's
    service for the comparison only; nothing of it is written to the download."""
    out: list[tuple[str, str]] = []
    offset = 0
    while True:
        query = urllib.parse.urlencode(
            {
                "where": "MapCode IN ({})".format(
                    ", ".join(f"'{code}'" for code in open_data.ARLINGTON_COMFORT)
                ),
                "outFields": "MapCode",
                "outSR": 4326,
                "f": "geojson",
                "orderByFields": "OBJECTID",
                "resultOffset": offset,
                "resultRecordCount": 2000,
            }
        )
        request = urllib.request.Request(
            f"{url}/query?{query}", headers={"User-Agent": "RouteMaker open data export"}
        )
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 (fixed https URL)
            try:
                page = json.load(response)
            except ValueError as error:
                raise ArlingtonUnavailable(f"not JSON at offset {offset}") from error
        # ArcGIS reports a failure as a 200 with an "error" member: never a partial count.
        if not isinstance(page, dict) or "error" in page:
            raise ArlingtonUnavailable(f"ArcGIS error at offset {offset}: {page!r:.200}")
        features = page.get("features") or []
        for feature in features:
            code = (feature.get("properties") or {}).get("MapCode")
            if code in open_data.ARLINGTON_COMFORT and feature.get("geometry"):
                out.append((code, json.dumps(feature["geometry"])))
        if not features or not (
            page.get("exceededTransferLimit")
            or page.get("properties", {}).get("exceededTransferLimit")
        ):
            return out
        offset += len(features)


def arlington_comparison(
    lines: list[tuple[str, str]], comparison: open_data.Comparison, schema: str | None = None
) -> int:
    """Add each live segment that runs along Arlington's comfort lines to the comparison,
    against the comfort category it runs along most (summed over every piece of that
    category, as the county cuts a street into short lines). Returns the segments matched."""
    schema = schema or _schema()
    if not lines:
        return 0
    matched = 0
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("CREATE TEMP TABLE arlington_comfort (code text, g geometry) ON COMMIT DROP")
        cursor.executemany(
            "INSERT INTO arlington_comfort VALUES "
            "(%s, ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326), 26918))",
            lines,
        )
        cursor.execute("CREATE INDEX ON arlington_comfort USING gist (g)")
        cursor.execute("ANALYZE arlington_comfort")
        cursor.execute(
            f"""WITH area AS (
                    SELECT ST_Transform(ST_SetSRID(ST_Extent(g), 26918), 4326) AS box
                    FROM arlington_comfort),
                nearby AS (
                    SELECT seg.stress_tier, seg.stress_half, seg.map_class,
                           ST_Length(seg.geometry::geography) AS length_m,
                           ST_Transform(seg.geometry, 26918) AS g
                    FROM {schema}.segment seg, area
                    WHERE seg.geometry && area.box)
                SELECT s.stress_tier, s.stress_half, s.map_class, s.length_m, best.code
                FROM nearby s CROSS JOIN LATERAL (
                    SELECT a.code,
                           ST_Length(ST_Intersection(s.g, ST_Union(ST_Buffer(a.g, %s)))) AS along
                    FROM arlington_comfort a
                    WHERE ST_DWithin(s.g, a.g, %s)
                    GROUP BY a.code
                    ORDER BY along DESC LIMIT 1) best
                WHERE best.along >= %s * ST_Length(s.g)""",
            [ARLINGTON_BUFFER_M, ARLINGTON_BUFFER_M, ARLINGTON_SHARE],
        )
        for tier, half, map_class, length_m, code in cursor.fetchall():
            row = {"stress_tier": tier, "stress_half": half, "map_class": map_class}
            comparison.add_arlington(code, row, length_m or 0.0)
            matched += 1
    return matched


def rack_points(path: Path) -> dict[str, dict[int, list[tuple[dict, bytes]]]]:
    """{layer: {`Area.n`: its racks}}."""
    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, dict[int, list[tuple[dict, bytes]]]] = {}
    point = _AREA_OF.format(point="ST_SetSRID(ST_MakePoint(p.lon, p.lat), 4326)")
    with connection.cursor() as cursor:
        for layer, points in open_data.rack_rows(data.get("points", ())).items():
            points = list(points)
            cursor.execute(
                f"SELECT ({point}) FROM unnest(%s::float8[], %s::float8[]) "
                "WITH ORDINALITY AS p (lon, lat, i) ORDER BY p.i",
                [[lon for _, lon, _ in points], [lat for _, _, lat in points]],
            )
            out[layer] = {}
            for (fields, lon, lat), (n,) in zip(points, cursor.fetchall(), strict=True):
                out[layer].setdefault(n, []).append((fields, files.point_wkb(lon, lat)))
    return out


@dataclass
class Result:
    folder: Path
    counts: dict[str, int] = field(default_factory=dict)
    indexed: list[str] = field(default_factory=list)
    zips: list[Path] = field(default_factory=list)
    areas: dict[str, int] = field(default_factory=dict)  # each area's name and its road pieces
    comparison: dict = field(default_factory=dict)

    def summary(self) -> str:
        counts = ", ".join(f"{name} {count:,}" for name, count in self.counts.items())
        index = "spatial index added" if self.indexed else "no spatial index (GDAL not found)"
        return f"{self.folder}: {counts}; {len(self.areas)} areas; {index}; {len(self.zips)} zips"


def _tee(rows: Iterator[tuple[dict, bytes]], beside: list) -> Iterator[tuple[dict, bytes]]:
    """The rows, each added to every file in `beside` on the way past."""
    for item in rows:
        for table in beside:
            table.add((item,))
        yield item


def map_states() -> list[str]:
    """The states of the map's configured areas, the joined ones too."""
    served = {coverage.HOME, *coverage.joined(), *coverage.areas()}
    return sorted({state for area in served for state in source.AREA_STATES[area]})


def export(
    out_dir: Path,
    built: str,
    racks: Path | None,
    schema: str | None = None,
    arlington: list[tuple[str, str]] | None = None,
) -> Result:
    """Write the download for `built` (a date) under `out_dir`. `arlington` is Arlington's
    comfort lines (`fetch_arlington`), for the comparison only; None leaves it out."""
    folder = out_dir / f"routemaker-data-{built}"
    folder.mkdir(parents=True, exist_ok=True)
    result = Result(folder)
    comparison = open_data.Comparison()
    areas = split_by_area(schema)
    with_junctions = junction_areas()
    if not with_junctions:
        logger.warning("no junction ratings loaded: the junctions layer is left out")
    racks_by_area: dict[str, dict[int, list]] = {}
    if racks is not None and racks.exists():
        racks_by_area = rack_points(racks)
    elif racks is not None:
        logger.warning("no bike-parking file at %s: the rack layers are left out", racks)

    line, multi = "LINESTRING", "MULTILINESTRING"
    names = ["roads", "rating_rows", "trails"]
    names += [*(["junctions"] if with_junctions else []), *racks_by_area]
    result.counts = dict.fromkeys(names, 0)
    members: dict[str, dict[str, list[Path]]] = {}
    for area in areas:
        layers: list[tuple[str, str, Iterator[tuple[dict, bytes]]]] = [
            ("roads", line, road_rows(area, schema, comparison)),
            ("rating_rows", multi, rating_rows(area, schema)),
            ("trails", multi, trail_rows(area, schema)),
        ]
        if area.n in with_junctions:
            layers.append(("junctions", "POINT", junction_rows(area)))
        for name, points in racks_by_area.items():
            if area.n in points:
                layers.append((name, "POINT", iter(points[area.n])))
        members[area.key] = _write_area(folder / area.key, built, area, layers, result)

    check_complete(result.counts)
    if arlington:
        arlington_comparison(arlington, comparison, schema)
    result.comparison = comparison.summary()
    (folder / "agency-comparison.json").write_text(
        json.dumps({"built": built, "agencies": result.comparison}, indent=1) + "\n",
        encoding="utf-8",
    )
    metros = [(area.key, area.name, result.areas[area.name]) for area in areas]
    described = {name: (open_data.LAYER_FIELDS[name], result.counts[name]) for name in names}
    (folder / "README.md").write_text(
        files.readme(built, described, result.comparison, metros=metros, states=map_states()),
        encoding="utf-8",
    )
    (folder / "LICENSE.md").write_text(files.LICENSE_TEXT, encoding="utf-8")

    sources = files.sources_csv(map_states())
    (folder / "sources.csv").write_text(sources, encoding="utf-8")
    # Beside the zips too, so the release's page shows it without a download of the data.
    beside = out_dir / f"routemaker-data-{built}-sources.csv"
    beside.write_text(sources, encoding="utf-8")

    common = [
        folder / name
        for name in ("README.md", "LICENSE.md", "sources.csv", "agency-comparison.json")
    ]
    for key, kinds in members.items():
        for kind, paths in kinds.items():
            target = out_dir / f"routemaker-data-{built}-{key}-{kind}.zip"
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
                for member in [*paths, *common]:
                    archive.write(member, member.relative_to(out_dir))
            result.zips.append(target)
    sums = "".join(f"{_sha256(z)}  {z.name}\n" for z in (*result.zips, beside))
    (out_dir / f"routemaker-data-{built}-SHA256SUMS").write_text(sums, encoding="utf-8")
    return result


def _write_area(
    folder: Path,
    built: str,
    area: Area,
    layers: list[tuple[str, str, Iterator[tuple[dict, bytes]]]],
    result: Result,
) -> dict[str, list[Path]]:
    """One area's files, {format: its files}; their counts are added to `result`."""
    (folder / "csv").mkdir(parents=True, exist_ok=True)
    (folder / "geojson").mkdir(exist_ok=True)
    gpkg = files.GeoPackage(folder / f"{area.key}.gpkg")
    out: dict[str, list[Path]] = {"gpkg": [gpkg.path], "csv": [], "geojson": []}
    for name, geometry, rows in layers:
        fields = open_data.LAYER_FIELDS[name]
        gpkg.layer(name, geometry, fields, open_data.LAYER_DESCRIPTIONS[name])
        out["csv"].append(folder / "csv" / f"{name}.csv")
        beside = [files.CsvLayer(out["csv"][-1], name, fields)]
        if name != "roads":
            out["geojson"].append(folder / "geojson" / f"{name}.geojson")
            beside.append(files.GeoJsonLayer(out["geojson"][-1], name))
        count = gpkg.add(name, _tee(rows, beside))
        for table in beside:
            table.close()
        result.counts[name] += count
        if name == "roads":
            result.areas[area.name] = count
    gpkg.about(files.about_rows(built, map_states()))
    gpkg.close()
    result.indexed += files.add_spatial_index(gpkg.path, [name for name, *_ in layers])
    return out


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()
