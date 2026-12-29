"""The junction raters' input from the live map (`manage.py junction_export`).

The 2026-11-14 export that the junction runs rated lived only on the PC and was never committed,
and it gave the new map areas (Virginia, western Maryland, West Virginia, Pittsburgh) nothing:
their junctions are priced by the old formula. This writes the same items (the export's README;
`routemaker.junction_items`) for the junctions of the live map, from what the build host has:

- **The live map's network** (`{schema}.offline_way`): every way a bicycle may ride, with its
  located OSM node ids in order and its line, so two ways meet where they share a node.
- **The live map's road facts** (`{schema}.segment`): each road's level, through lanes each way,
  speed, count and its source, and bike facility, from the piece of the way nearest the junction.
- **The extract the map was built from** (`--pbf`): what the live tables do not keep, read in one
  pass and held in temporary tables for the run: each way's class, name, ref, service, footway,
  one-way, roundabout and turn lanes; the control tags on nodes (signals, stop and give-way signs,
  crosswalks, islands, buttons); and car-only ways (motorways, ramps, ways closed to bicycles),
  which the network leaves out, so a ramp meeting a surface road is seen. Their nodes' places
  take a second pass. And `no_*` turn restrictions, the raised-crossing tag and parking, for
  `blind_entry` only.
- **The flashing beacons** loaded on this server (`FlashingSignal`, active), within 30 m; the
  item's flag is also set by a light OSM maps as flashing (`traffic_signals=blinker`).

What the 2026-11-14 export had that this cannot give: `county` (no county boundaries here: left
out), and `state` only with `--states-pbf` (the unclipped merged extract, whose boundary
relations are whole: `pipeline.states.state_polygons`); without it every item has `area`
(`routemaker.coverage`) and no state. `price_if_crossed`, the formula's own price, is left out
(the raters were told not to lean on it, and F1 of the token trial dropped it).

The map is read in tiles of `TILE_DEG` with a margin, so memory is a tile's, and a junction
belongs to the tile holding its smallest node (no junction is written twice, even where two
areas' boxes overlap). Read only: writes `items.jsonl.gz` and `junction-nodes.tsv` to `--out`.
"""

from __future__ import annotations

import gzip
import json
import logging
import math
import zlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from django.db import connection

from routemaker import junction_items as ji

from . import junction_rated_facts as jrf
from . import stress_edits

log = logging.getLogger(__name__)

# A tile's side and the margin read around it (a junction's nodes reach MERGE_M from its
# smallest, and its arms APPROACH_M beyond that). Our defaults, unmeasured.
TILE_DEG = 0.05
MARGIN_DEG = 0.003
BEACON_M = 30.0
# The rating model learns from the rated junctions of one tile in five: some 280,000 of 1.4 million,
# twice what it first learned from. Our default, unmeasured.
RATED, RATED_ONE_IN = "rated-junctions.jsonl.gz", 5
# Car-only ways: in the map they are no network, but a rider crosses where they meet one.
CAR_ONLY_CLASSES = {"motorway", "motorway_link", "trunk", "trunk_link"}
# Nodes whose tags the raters read.
NODE_HIGHWAYS = {"traffic_signals", "stop", "give_way", "crossing", "mini_roundabout"}
CHUNK = 5000


def _node_wanted(tags: dict) -> bool:
    return (
        tags.get("highway") in NODE_HIGHWAYS
        or "crossing" in tags
        or tags.get("railway") in ("crossing", "level_crossing")
    )


def _car_only(tags: dict) -> bool:
    return tags.get("highway") in CAR_ONLY_CLASSES or tags.get("bicycle") == "no"


# --- The extract, into temporary tables --------------------------------------------------------


def temp_tables() -> None:
    """The run's temporary tables, empty: way tags, node tags, car-only ways, banned turns."""
    with connection.cursor() as cursor:
        cursor.execute(
            "CREATE TEMP TABLE IF NOT EXISTS je_way (way bigint PRIMARY KEY, tags jsonb);"
            "CREATE TEMP TABLE IF NOT EXISTS je_node (node bigint PRIMARY KEY, tags jsonb);"
            "CREATE TEMP TABLE IF NOT EXISTS je_car (way bigint PRIMARY KEY, node_ids bigint[],"
            " tags jsonb, geometry geometry(LineString, 4326));"
            "CREATE TEMP TABLE IF NOT EXISTS je_turn (from_way bigint, to_way bigint);"
            "TRUNCATE je_way, je_node, je_car, je_turn;"
        )


def load_extract(pbf: Path) -> dict[str, int]:
    """Read the extract once into the session's temporary tables `je_way` (way tags), `je_node`
    (node control tags), `je_car` (car-only ways with their lines) and `je_turn` (each `no_*` turn
    restriction's from and to way, for `blind_entry`). Counts."""
    import osmium

    from pipeline.states import read_nodes

    temp_tables()
    ways: list[tuple] = []
    nodes: list[tuple] = []
    turns: list[tuple] = []
    car: dict[int, tuple[list[int], dict]] = {}
    counts = {"ways": 0, "nodes": 0, "car-only ways": 0}

    def flush(sql: str, rows: list[tuple]) -> None:
        if rows:
            with connection.cursor() as cursor:
                cursor.executemany(sql, rows)
            rows.clear()

    kinds = osmium.osm.NODE | osmium.osm.WAY | osmium.osm.RELATION
    processor = osmium.FileProcessor(str(pbf), kinds).with_filter(
        osmium.filter.KeyFilter("highway", "crossing", "railway", "restriction")
    )
    for obj in processor:
        tags = {t.k: t.v for t in obj.tags}
        if obj.is_way():
            if "highway" not in tags:
                continue
            kept = {k: tags[k] for k in ji.WAY_KEYS if k in tags}
            ways.append((obj.id, json.dumps(kept)))
            counts["ways"] += 1
            if _car_only(tags):
                car[obj.id] = ([n.ref for n in obj.nodes], kept)
            if len(ways) >= CHUNK:
                flush("INSERT INTO je_way VALUES (%s, %s) ON CONFLICT DO NOTHING", ways)
        elif obj.is_relation():
            if tags.get("type") == "restriction" and tags.get("restriction", "").startswith("no_"):
                ends = {m.role: m.ref for m in obj.members if m.type == "w"}
                if "from" in ends and "to" in ends:
                    turns.append((ends["from"], ends["to"]))
        elif _node_wanted(tags):
            kept = {k: tags[k] for k in (*ji.NODE_KEYS, *ji.BLIND_NODE_KEYS) if k in tags}
            nodes.append((obj.id, json.dumps(kept)))
            counts["nodes"] += 1
            if len(nodes) >= CHUNK:
                flush("INSERT INTO je_node VALUES (%s, %s) ON CONFLICT DO NOTHING", nodes)
    flush("INSERT INTO je_way VALUES (%s, %s) ON CONFLICT DO NOTHING", ways)
    flush("INSERT INTO je_node VALUES (%s, %s) ON CONFLICT DO NOTHING", nodes)
    counts["turn restrictions"] = len(turns)
    flush("INSERT INTO je_turn VALUES (%s, %s)", turns)
    at = read_nodes(pbf, {n for refs, _ in car.values() for n in refs})
    rows = []
    for way, (refs, tags) in car.items():
        located = [(n, at[n]) for n in refs if n in at]
        if len(located) < 2:
            continue
        line = "LINESTRING(" + ",".join(f"{p[0]} {p[1]}" for _, p in located) + ")"
        rows.append((way, [n for n, _ in located], json.dumps(tags), line))
        if len(rows) >= CHUNK:
            flush("INSERT INTO je_car VALUES (%s, %s, %s, ST_GeomFromText(%s, 4326))", rows)
    flush("INSERT INTO je_car VALUES (%s, %s, %s, ST_GeomFromText(%s, 4326))", rows)
    counts["car-only ways"] = len(car)
    with connection.cursor() as cursor:
        cursor.execute("CREATE INDEX IF NOT EXISTS je_car_geom ON je_car USING gist (geometry)")
        cursor.execute("CREATE INDEX IF NOT EXISTS je_turn_from ON je_turn (from_way)")
        cursor.execute("ANALYZE je_way; ANALYZE je_node; ANALYZE je_car; ANALYZE je_turn")
    return counts


# --- One tile --------------------------------------------------------------------------------


_WAYS_SQL = """
SELECT o.osm_way_id, o.node_ids, ST_AsGeoJSON(o.geometry, 7), w.tags, o.name, true
FROM {schema}.offline_way AS o
LEFT JOIN je_way AS w ON w.way = o.osm_way_id
WHERE o.geometry && ST_MakeEnvelope(%(w)s, %(s)s, %(e)s, %(n)s, 4326)
UNION ALL
SELECT c.way, c.node_ids, ST_AsGeoJSON(c.geometry, 7), c.tags, NULL, false
FROM je_car AS c
WHERE c.geometry && ST_MakeEnvelope(%(w)s, %(s)s, %(e)s, %(n)s, 4326)
  AND NOT EXISTS (SELECT 1 FROM {schema}.offline_way AS o WHERE o.osm_way_id = c.way)
"""

_LIVE_SQL = """
SELECT DISTINCT ON (p.node, s.osm_way_id)
       p.node, s.osm_way_id, {step}, s.road_speed_mph, {default_speed}, s.road_lanes,
       s.volume_aadt, s.volume_source, {estimate}, s.facility, s.is_trail_class
FROM unnest(%s::bigint[], %s::bigint[], %s::float8[], %s::float8[]) AS p(node, way, lon, lat)
JOIN {schema}.segment AS s ON s.osm_way_id = p.way
ORDER BY p.node, s.osm_way_id, s.geometry <-> ST_SetSRID(ST_MakePoint(p.lon, p.lat), 4326)
"""


def _json(value):
    # A raw cursor hands jsonb back as text (Django leaves it undecoded).
    return json.loads(value) if isinstance(value, str) else value


def read_ways(schema: str, box: tuple[float, float, float, float]) -> list[ji.Way]:
    w, s, e, n = box
    out = []
    with connection.cursor() as cursor:
        cursor.execute(_WAYS_SQL.format(schema=schema), {"w": w, "s": s, "e": e, "n": n})
        for way, node_ids, line, tags, name, rideable in cursor.fetchall():
            tags = dict(_json(tags) or {})
            if name and "name" not in tags:
                tags["name"] = name
            coords = [tuple(p) for p in json.loads(line)["coordinates"]]
            if len(coords) != len(node_ids):
                continue
            out.append(ji.Way(way, list(node_ids), coords, tags, bool(rideable)))
    return out


def live_pieces(schema: str, wanted: list[tuple[int, ji.Way, tuple[float, float]]]) -> None:
    """Each (node, way) its live facts, from the way's piece nearest the node: set on
    `way.live[node]` in the `junction_rated_facts.live_legs` form, with the sources."""
    from . import segment_info

    if not wanted:
        return
    have = segment_info.live_columns(schema)
    default = "s.road_default_speed_mph" if "road_default_speed_mph" in have else "NULL::smallint"
    # Absent on a table built before it (`pipeline.traffic_estimates`).
    estimate = "s.volume_estimate" if "volume_estimate" in have else "NULL::jsonb"
    sql = _LIVE_SQL.format(
        schema=schema, step=jrf._step_sql(schema), default_speed=default, estimate=estimate
    )
    by = {(node, way.id): way for node, way, _ in wanted}
    with connection.cursor() as cursor:
        for start in range(0, len(wanted), CHUNK):
            part = wanted[start : start + CHUNK]
            cursor.execute(
                sql,
                [
                    [n for n, _, _ in part],
                    [w.id for _, w, _ in part],
                    # float(): a whole-number coordinate read as int makes a mixed list,
                    # which psycopg refuses ("cannot dump lists of mixed types").
                    [float(p[0]) for _, _, p in part],
                    [float(p[1]) for _, _, p in part],
                ],
            )
            for (
                node,
                way,
                level,
                speed,
                default_speed,
                lanes,
                count,
                source,
                estimate,
                facility,
                trail,
            ) in cursor.fetchall():
                target = by[(node, way)]
                posted = "maxspeed" in target.tags
                target.live[node] = {
                    "level": None if level is None else float(level),
                    "speed_mph": speed,
                    "speed_source": (
                        "posted"
                        if posted
                        else "state default"
                        if speed is not None and speed == default_speed
                        else "estimate"
                        if speed is not None
                        else None
                    ),
                    "lanes_each_way": lanes,
                    "count": count,
                    "count_source": source,
                    "count_estimate": _json(estimate),
                    "facility": "path" if trail else (facility or "none"),
                }


def _beacons(box) -> list[tuple[float, float]]:
    from .models import FlashingSignal

    w, s, e, n = box
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT ST_X(location), ST_Y(location) FROM {FlashingSignal._meta.db_table} "  # noqa: S608 - fixed name
            "WHERE active AND location && ST_MakeEnvelope(%s, %s, %s, %s, 4326)",
            [w, s, e, n],
        )
        return [tuple(r) for r in cursor.fetchall()]


def _rated_nodes(box) -> dict[int, dict | None]:
    """Each node the raters rated, with their levels; None where its roads' facts have changed
    since. The rating model's own estimates are not ratings."""
    from .models import JunctionRatedFacts, JunctionRater

    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT t.node, t.cross_stress, t.left_stress, f.changed FROM "  # noqa: S608 - fixed names
            f"{JunctionRater._meta.db_table} AS t LEFT JOIN {JunctionRatedFacts._meta.db_table} "
            "AS f ON f.junction = t.junction "
            "WHERE NOT t.by_model AND t.location && ST_MakeEnvelope(%s, %s, %s, %s, 4326)",
            list(box),
        )
        return {
            node: None if changed else {"cross": cross, "left": left}
            for node, cross, left, changed in cursor.fetchall()
        }


@dataclass
class Placer:
    """Each junction's state (from `--states-pbf`'s polygons) and map area."""

    polygons: dict = field(default_factory=dict)

    def state(self, lon: float, lat: float) -> str | None:
        if not self.polygons:
            return None
        from django.contrib.gis.geos import Point

        point = Point(lon, lat, srid=4326)
        for state, shape in self.polygons.items():
            if shape.contains(point):
                return state
        return None

    @staticmethod
    def area(lon: float, lat: float) -> str | None:
        from routemaker import coverage

        return coverage.joined_area_of(lon, lat) or coverage.area_of(lon, lat)


def tile_items(
    schema: str,
    tile: tuple[float, float, float, float],
    placer: Placer,
    unrated: bool = False,
    counts: dict | None = None,
    answers: bool = False,
) -> Iterator[dict]:
    """The items of the junctions whose smallest node lies in `tile`: with `unrated` only those
    no rater has rated, with `answers` only those one has, each with its levels (`answer`)."""
    w, s, e, n = tile
    wide = (w - MARGIN_DEG, s - MARGIN_DEG, e + MARGIN_DEG, n + MARGIN_DEG)
    counts = counts if counts is not None else {}
    ways = read_ways(schema, wide)
    if not ways:
        return
    counts["ways without extract tags"] = counts.get("ways without extract tags", 0) + sum(
        1 for way in ways if "highway" not in way.tags
    )
    with connection.cursor() as cursor:
        node_ids = sorted({n for way in ways for n in way.nodes})
        tags: dict[int, dict] = {}
        for start in range(0, len(node_ids), 50_000):
            cursor.execute(
                "SELECT node, tags FROM je_node WHERE node = ANY(%s)",
                [node_ids[start : start + 50_000]],
            )
            tags.update({node: _json(t) for node, t in cursor.fetchall()})
        cursor.execute(
            "SELECT from_way, to_way FROM je_turn WHERE from_way = ANY(%s)",
            [sorted({way.id for way in ways})],
        )
        banned = set(cursor.fetchall())
    found = ji.junction_nodes(ways)
    groups = []
    for nodes in ji.group(found, tags, ways):
        way, i = found[nodes[0]][0]
        lon, lat = way.coords[i]
        if w <= lon < e and s <= lat < n:
            groups.append(nodes)
    rated = _rated_nodes(wide) if unrated or answers else {}
    if answers:
        # Every node of a junction carries its rating: the first one's.
        groups = [g for g in groups if next((rated[x] for x in g if x in rated), None)]
    elif rated:
        kept = [g for g in groups if not rated.keys() & set(g)]
        counts["already rated"] = counts.get("already rated", 0) + len(groups) - len(kept)
        groups = kept
    wanted = []
    for nodes in groups:
        for node in nodes:
            for way, i in found[node]:
                wanted.append((node, way, way.coords[i]))
    live_pieces(schema, wanted)
    beacons = _beacons(wide)
    near = ji.nearby(found)
    for nodes in groups:
        places = [found[x][0][0].coords[found[x][0][1]] for x in nodes]
        beacon = any(ji.metres(p, b) <= BEACON_M for p in places for b in beacons)
        mid = (sum(p[0] for p in places) / len(places), sum(p[1] for p in places) / len(places))
        item = ji.item_of(
            nodes,
            found,
            tags,
            beacon=beacon,
            state=placer.state(*mid),
            area=placer.area(*mid),
            banned_turns=banned,
            near=near,
        )
        if answers:
            item["answer"] = next(rated[x] for x in nodes if x in rated)
        item["node_places"] = {
            str(x): [round(p[0], 7), round(p[1], 7)] for x, p in zip(nodes, places, strict=True)
        }
        yield item


def tiles(boxes: Iterable[tuple[float, float, float, float]]) -> list[tuple[float, ...]]:
    """The tiles of a global grid of `TILE_DEG` that the boxes touch, each once."""
    cells: set[tuple[int, int]] = set()
    for w, s, e, n in boxes:
        # A hair inside each edge: 38.9 / 0.05 is 777.99999 in floating point.
        for x in range(math.floor(w / TILE_DEG + 1e-9), math.ceil(e / TILE_DEG - 1e-9)):
            for y in range(math.floor(s / TILE_DEG + 1e-9), math.ceil(n / TILE_DEG - 1e-9)):
                cells.add((x, y))
    return [
        (x * TILE_DEG, y * TILE_DEG, (x + 1) * TILE_DEG, (y + 1) * TILE_DEG)
        for x, y in sorted(cells)
    ]


def export(
    out: Path,
    boxes: list[tuple[float, float, float, float]],
    placer: Placer,
    unrated: bool = False,
    say=print,
) -> dict:
    """Write `items.jsonl.gz` and `junction-nodes.tsv` to `out` for every junction in the boxes
    (in the live map's network). The extract must be loaded (`load_extract`) first."""
    schema = stress_edits.live_schema()
    out.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {"junctions": 0}
    every = tiles(boxes)
    with (
        gzip.open(out / "items.jsonl.gz", "wt", encoding="utf-8") as items,
        open(out / "junction-nodes.tsv", "w", encoding="utf-8") as nodes,
    ):
        nodes.write("junction\tnode\tlon\tlat\n")
        for k, tile in enumerate(every, 1):
            for item in tile_items(schema, tile, placer, unrated, counts):
                places = item.pop("node_places")
                for node, (lon, lat) in places.items():
                    nodes.write(f"{item['id']}\t{node}\t{lon}\t{lat}\n")
                items.write(json.dumps(item, separators=(",", ":")) + "\n")
                counts["junctions"] += 1
            if k % 50 == 0:
                say(f"  {k:,} of {len(every):,} tiles, {counts['junctions']:,} junctions")
    return counts


def export_rated(out: Path, boxes: list[tuple[float, float, float, float]], say=print) -> int:
    """Write `rated-junctions.jsonl.gz`: the junctions our raters rated in one tile in
    RATED_ONE_IN, with their levels, for the rating model to learn from and never for a rater
    (docs/stress/rating-model.md). The extract must be loaded first. How many."""
    schema = stress_edits.live_schema()
    out.mkdir(parents=True, exist_ok=True)
    every = [
        t for t in tiles(boxes) if zlib.crc32(f"{t[0]:.2f},{t[1]:.2f}".encode()) % RATED_ONE_IN == 0
    ]
    part, count = out / f"{RATED}.part", 0
    try:
        with gzip.open(part, "wt", encoding="utf-8") as items:
            for k, tile in enumerate(every, 1):
                for item in tile_items(schema, tile, Placer(), answers=True):
                    del item["node_places"]
                    items.write(json.dumps(item, separators=(",", ":")) + "\n")
                    count += 1
                if k % 50 == 0:
                    say(f"  {k:,} of {len(every):,} tiles, {count:,} junctions")
        if count:
            part.replace(out / RATED)
    finally:
        part.unlink(missing_ok=True)
    return count


def blind_entries(items: Path, out: Path, say=print) -> dict:
    """Write `out` (`junction`, `paths`: the path ways, comma-separated) for each junction of
    `items` (an `items.jsonl[.gz]` already exported) that has `blind_entry` when built again from
    the live map: so a run's flagged junctions can be rated again without exporting anew. The
    extract must be loaded (`load_extract`) first. A junction whose nodes have changed since may be
    missed or grouped otherwise. Counts."""
    opener = gzip.open if items.suffix == ".gz" else open
    places: dict[str, tuple[float, float]] = {}
    with opener(items, "rt", encoding="utf-8") as lines:
        for line in lines:
            if line.strip():
                item = json.loads(line)
                places[item["id"]] = (item["lon"], item["lat"])
    schema = stress_edits.live_schema()
    # A junction's tile is its smallest node's; its `lon`, `lat` is its nodes' middle, within
    # MERGE_M of every node, so a box this much wider finds it.
    eps = 0.0005
    every = tiles((lon - eps, lat - eps, lon + eps, lat + eps) for lon, lat in places.values())
    counts = {"junctions": len(places), "found": 0, "flagged": 0}
    with open(out, "w", encoding="utf-8") as rows:
        rows.write("junction\tpaths\n")
        for k, tile in enumerate(every, 1):
            for item in tile_items(schema, tile, Placer(), counts=counts):
                if item["id"] not in places:
                    continue
                counts["found"] += 1
                if item["blind_entry"]:
                    paths = sorted({e["path_way"] for e in item["blind_entry"]})
                    rows.write(f"{item['id']}\t{','.join(map(str, paths))}\n")
                    counts["flagged"] += 1
            if k % 50 == 0:
                say(f"  {k:,} of {len(every):,} tiles, {counts['flagged']:,} flagged")
    return counts
