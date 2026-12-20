"""Builds the region packs for off-grid riding (`core.offline_packs`) from the live
`offline_way` table, after a map swap.

Each pack is the region's ways and those within `OVERLAP_M` of its border, cut at their
junctions (`core.offline_network.graph_of`), as gzip JSON. One pack is read into memory at a
time; the largest (Washington and Northern Virginia) is about 1.2 million edges, half of the
whole-map pack built until 2026-12-20. The packs of one build are written
to `<dir>/packs-<build id>.part/`, renamed into place when all are written, and only then is
`<dir>/manifest.json` replaced (one rename) to name them, so the API never lists half a build.
A build's packs written again (the areas drawn again since) go to `packs-<build id>-2/` and so
on, never over the folder the manifest may name.
The two newest builds are kept, so a phone part way through a download when the manifest moves
still finishes it.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path

from django.db import connection

from core import offline_network
from core.offline_packs import OVERLAP_M, PACKS_VERSION, Region, region_shape, regions
from pipeline import offline_places
from pipeline.schema import validate_schema_name

logger = logging.getLogger(__name__)

# Builds kept beside `current` (the newest is current). Our default.
KEEP_BUILDS = 2


def region_wkt(region: Region, coverage_box) -> str:
    """The region's area as WKT (`core.offline_packs.region_shape`): its parts less the packs
    before it, the home box's part less every other pack."""
    return region_shape(region, coverage_box).wkt


def region_ways(schema: str, area_wkt: str) -> list:
    """The ways of `schema`.offline_way in the area or within OVERLAP_M of it."""
    validate_schema_name(schema)
    query = f"""
        WITH area AS (
            SELECT ST_Buffer(ST_GeomFromText(%s, 4326)::geography, %s)::geometry AS g
        ),
        pieces AS (SELECT ST_Subdivide(area.g, 64) AS p FROM area),
        near AS (
            SELECT DISTINCT w.osm_way_id
            FROM pieces JOIN {schema}.offline_way AS w ON ST_Intersects(w.geometry, pieces.p)
        )
        SELECT w.osm_way_id, w.node_ids, ST_AsText(w.geometry), w.level2, w.flags,
               w.direction, w.name
        FROM near JOIN {schema}.offline_way AS w USING (osm_way_id)
        ORDER BY w.osm_way_id
    """
    with connection.cursor() as cursor:
        cursor.execute(query, [area_wkt, OVERLAP_M])
        rows = cursor.fetchall()
    return offline_network.ways_of(rows)


def region_places(schema: str, area_wkt: str) -> list[list]:
    """The named places of `schema`.offline_place in the area or within OVERLAP_M of it, as the
    pack carries them: [name, kind index (offline_places.KINDS), lon, lat in whole millionths of a
    degree], by name; none where the schema has no such table (a map built before it)."""
    validate_schema_name(schema)
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s)", [f"{schema}.offline_place"])
        if cursor.fetchone()[0] is None:
            return []
        cursor.execute(
            f"""
            WITH area AS (
                SELECT ST_Buffer(ST_GeomFromText(%s, 4326)::geography, %s)::geometry AS g
            ),
            pieces AS (SELECT ST_Subdivide(area.g, 64) AS p FROM area)
            SELECT DISTINCT p.name, p.kind, round(ST_X(p.geometry) * 1e6)::bigint,
                   round(ST_Y(p.geometry) * 1e6)::bigint
            FROM pieces JOIN {schema}.offline_place AS p ON ST_Intersects(p.geometry, pieces.p)
            ORDER BY 1, 2, 3, 4
            """,
            [area_wkt, OVERLAP_M],
        )
        rows = cursor.fetchall()
    kinds = {kind: i for i, kind in enumerate(offline_places.KINDS)}
    return [[name, kinds[kind], lon, lat] for name, kind, lon, lat in rows if kind in kinds]


def _write_pack(path: Path, graph: dict) -> tuple[int, str]:
    raw = json.dumps(graph, separators=(",", ":")).encode()
    # mtime 0: the same network gives the same bytes, so its checksum says whether it changed.
    packed = gzip.compress(raw, compresslevel=9, mtime=0)
    path.write_bytes(packed)
    return len(packed), hashlib.sha256(packed).hexdigest()


def pack_dir_name(build_id: str) -> str:
    """The folder a build's packs are written to. Not a bare build id, so the tile builds'
    pruning (`retention.prune_tile_builds`) and the beta ship script's graph walk never take
    it for a router graph."""
    return f"packs-{build_id}"


def _written(out_dir: Path, base: str) -> list[int]:
    """The revisions of a build in `out_dir` with all their packs written: 1 for `base`, n for
    `base-n` (written again, the areas drawn again since), in order."""
    found = []
    for path in out_dir.glob(f"{base}*"):
        rest = path.name[len(base) :]
        if rest == "":
            n = 1
        elif rest.startswith("-") and rest[1:].isdigit():
            n = int(rest[1:])
        else:
            continue  # a half-written one (.part)
        if (path / "packs.json").is_file():
            found.append(n)
    return sorted(found)


def _revision(base: str, n: int) -> str:
    return base if n == 1 else f"{base}-{n}"


def build_packs(
    schema: str, out_dir: Path, build_id: str, coverage_box, now: datetime | None = None
) -> dict:
    """Write every region's pack for `build_id` and then the manifest that names them; the
    manifest. A build whose packs are already written (a retry with the same id: the same map)
    is not written again."""
    out_dir.mkdir(parents=True, exist_ok=True)
    base = pack_dir_name(build_id)
    written = _written(out_dir, base)
    name = _revision(base, written[-1] if written else 1)
    final = out_dir / name
    built = regions()
    packs = None
    if written:
        packs = json.loads((final / "packs.json").read_text())
        # Written for other regions (the packs drawn again since, as on 2026-12-20, and
        # build_offline_packs run for the map already live): built again, never listed as they
        # were, which the API would give no area. In a folder of their own: the one there may
        # be the one the manifest names, whose files phones are downloading; _prune takes it
        # once the manifest names the new one.
        if [(p["id"], p["name"]) for p in packs] != [(r.id, r.name) for r in built]:
            packs = None
            name = _revision(base, written[-1] + 1)
            final = out_dir / name
    if packs is None:
        part = out_dir / f"{name}.part"
        if part.exists():
            shutil.rmtree(part)
        part.mkdir()
        packs = []
        for region in built:
            area = region_wkt(region, coverage_box)
            ways = region_ways(schema, area)
            graph = offline_network.graph_of(ways)
            # The named places Go searches with no signal (lib/offlineSearch.ts); a phone
            # before them reads the network and leaves these keys.
            graph["places"] = region_places(schema, area)
            graph["place_kinds"] = list(offline_places.KINDS)
            file = f"{region.id}.json.gz"
            size, digest = _write_pack(part / file, graph)
            count = len(ways)
            place_count = len(graph["places"])
            del ways, graph
            packs.append(
                {
                    "id": region.id,
                    "name": region.name,
                    "file": file,
                    "bytes": size,
                    "ways": count,
                    "places": place_count,
                    "sha256": digest,
                }
            )
            logger.info("offline pack %s: %d ways, %d bytes", region.id, count, size)
        (part / "packs.json").write_text(json.dumps(packs, indent=1))
        if final.exists():
            shutil.rmtree(final)
        part.rename(final)
    found = {
        "v": PACKS_VERSION,
        "build_id": build_id,
        "dir": name,
        "built_at": (now or datetime.now(UTC)).isoformat(timespec="seconds"),
        "graph_v": offline_network.VERSION,
        "packs": packs,
    }
    # The manifest last, in one rename: before it, the API still lists the previous build,
    # whose files are all there.
    staged = out_dir / "manifest.json.next"
    staged.write_text(json.dumps(found, indent=1))
    os.replace(staged, out_dir / "manifest.json")
    _prune(out_dir, keep=name)
    return found


def _prune(out_dir: Path, keep: str) -> None:
    """Keep the manifest's build and the newest KEEP_BUILDS - 1 others (a phone part way
    through a download when the manifest moves still finishes it); remove a half-written
    build left more than a day ago (one written now may be another run's)."""
    builds = sorted(
        (p for p in out_dir.iterdir() if p.is_dir() and p.name.startswith("packs-")),
        key=lambda p: p.name,
        reverse=True,
    )
    older = [b for b in builds if b.name != keep and not b.name.endswith(".part")]
    for build in older[KEEP_BUILDS - 1 :]:
        shutil.rmtree(build, ignore_errors=True)
    stale = time.time() - 86_400
    for build in builds:
        if build.name.endswith(".part") and build.stat().st_mtime < stale:
            shutil.rmtree(build, ignore_errors=True)
