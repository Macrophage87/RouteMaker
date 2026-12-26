"""Builds the no-signal squares (`core.offline_packs`) from the live `offline_way` table, after a
map swap.

The squares of one build (`pipeline.offline_squares`) are written to `<dir>/packs-<build id>.part/`,
renamed into place when all are written, and only then is `<dir>/manifest.json` replaced (one
rename) to name them, so the API never lists half a build. A build cut again (its folder holds whole
packs, or squares of another size) goes to `packs-<build id>-2/` and so on, never over the folder
the manifest may name.
The two newest builds are kept, so a phone part way through a download when the manifest moves
still finishes it.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import struct
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from django.db import connection, transaction

from core import offline_network
from core.offline_packs import SQUARE_DEG, SQUARES_VERSION, listed_maps
from pipeline import offline_squares
from pipeline.offline_junctions import read_prices
from pipeline.offline_network import OfflineWay
from pipeline.schema import validate_schema_name

logger = logging.getLogger(__name__)

# Builds kept beside `current` (the newest is current). Our default.
KEEP_BUILDS = 2
# The file that says a build's folder has all its squares, and which.
SQUARES_FILE = "squares.json"
# Rows held at a time while the tables are read.
READ_ROWS = 2000


def line_points(wkb: bytes) -> tuple[tuple[float, float], ...]:
    """The points of a LineString's WKB, or of its EWKB with an SRID."""
    order = "<" if wkb[0] == 1 else ">"
    at = 9 if struct.unpack_from(f"{order}I", wkb, 1)[0] & 0x20000000 else 5
    count = struct.unpack_from(f"{order}I", wkb, at)[0]
    flat = struct.unpack_from(f"{order}{2 * count}d", wkb, at + 4)
    return tuple(zip(flat[::2], flat[1::2], strict=True))


def _stream(query: str) -> Iterator[tuple]:
    """The query's rows, READ_ROWS at a time from a server-side cursor."""
    with transaction.atomic(), connection.chunked_cursor() as cursor:
        cursor.execute(query)
        while rows := cursor.fetchmany(READ_ROWS):
            yield from rows


def read_ways(schema: str) -> Iterator[OfflineWay]:
    """Every way of `schema`.offline_way, by id."""
    validate_schema_name(schema)
    for way_id, node_ids, wkb, level2, flags, direction, name in _stream(
        "SELECT osm_way_id, node_ids, ST_AsBinary(geometry), level2, flags, direction, name"
        f" FROM {schema}.offline_way ORDER BY osm_way_id"
    ):
        points = line_points(bytes(wkb))
        yield OfflineWay(way_id, tuple(node_ids), points, level2, flags, direction, name)


def read_places(schema: str) -> Iterator[tuple[str, str, float, float]]:
    """The named places of `schema`.offline_place (name, kind, lon, lat); none where the schema has
    no such table (a map built before it)."""
    validate_schema_name(schema)
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s)", [f"{schema}.offline_place"])
        if cursor.fetchone()[0] is None:
            return
    yield from _stream(
        f"SELECT name, kind, ST_X(geometry), ST_Y(geometry) FROM {schema}.offline_place"
    )


def pack_dir_name(build_id: str) -> str:
    """The folder a build's squares are written to. Not a bare build id, so the tile builds'
    pruning (`retention.prune_tile_builds`) and the beta ship script's graph walk never take
    it for a router graph."""
    return f"packs-{build_id}"


def _revisions(out_dir: Path, base: str) -> list[int]:
    """The revisions of a build in `out_dir`: 1 for `base`, n for `base-n` (cut again since), in
    order."""
    found = []
    for path in out_dir.glob(f"{base}*"):
        rest = path.name[len(base) :]
        if rest == "":
            found.append(1)
        elif rest.startswith("-") and rest[1:].isdigit():
            found.append(int(rest[1:]))
        # Else a half-written one (.part).
    return sorted(found)


def _revision(base: str, n: int) -> str:
    return base if n == 1 else f"{base}-{n}"


def _written_squares(folder: Path) -> dict | None:
    """The squares a folder holds, all written and cut as they are now, or None."""
    try:
        found = json.loads((folder / SQUARES_FILE).read_text())
    except (OSError, ValueError):
        return None
    if (
        found["square_deg"] != SQUARE_DEG
        or found["graph_v"] != offline_network.VERSION
        or found.get("turns_v") != offline_squares.TURNS_VERSION
    ):
        return None
    return found["squares"]


def write_squares(ways, places, final: Path, prices=()) -> dict:
    """Cut the network into `final`, by way of `final`.part, with its junctions' `prices`; its
    squares."""
    part = final.with_name(f"{final.name}.part")
    if part.exists():
        shutil.rmtree(part)
    part.mkdir(parents=True)
    squares = offline_squares.cut_squares(ways, places, part, part, prices)
    if not squares:
        # An empty table is no map: the last build's squares stay listed.
        shutil.rmtree(part)
        raise RuntimeError("the offline_way table has no ways to cut")
    cut = {
        "square_deg": SQUARE_DEG,
        "graph_v": offline_network.VERSION,
        "turns_v": offline_squares.TURNS_VERSION,
        "squares": squares,
    }
    (part / SQUARES_FILE).write_text(json.dumps(cut, indent=1))
    part.rename(final)
    return squares


def write_manifest(
    out_dir: Path, folder: str, build_id: str, squares: dict, now: datetime | None = None
) -> dict:
    """Name the build's folder in the manifest, in one rename: before it, the API still lists the
    previous build, whose files are all there."""
    found = {
        "v": SQUARES_VERSION,
        "build_id": build_id,
        "dir": folder,
        "built_at": (now or datetime.now(UTC)).isoformat(timespec="seconds"),
        "graph_v": offline_network.VERSION,
        "squares": squares,
    }
    staged = out_dir / "manifest.json.next"
    staged.write_text(json.dumps(found, indent=1))
    os.replace(staged, out_dir / "manifest.json")
    return found


def map_report(squares: dict) -> list[str]:
    """What the build offers, a line each: every listed map's squares and size, and the squares in
    no listed map."""
    lines = []
    left = set(squares)
    for found in listed_maps(squares):
        left -= set(found.squares)
        size = sum(squares[s]["bytes"] for s in found.squares)
        lines.append(f"{found.id}: {len(found.squares)} squares, {size / 1e6:.1f} MB")
    size = sum(squares[s]["bytes"] for s in left)
    lines.append(
        f"in no listed map: {len(left)} squares, {size / 1e6:.1f} MB"
        + (f" ({', '.join(sorted(left))})" if left else "")
    )
    return lines


class SquaresNotBuilt(RuntimeError):
    """The no-signal squares of a map now live could not be cut: the last ones stay listed."""


def build_packs(
    schema: str,
    out_dir: Path,
    build_id: str,
    now: datetime | None = None,
    deadline: float | None = None,
) -> dict:
    """Write every square for `build_id` and then the manifest that names them; the manifest. A
    build already cut (a retry with the same id: the same map) is not cut again.

    A junction pricing that fails, or runs past `deadline` (`offline_junctions.read_prices`), fails
    the whole build, and the manifest goes on naming the last one: with no prices a phone's route
    would take side streets into crossings nobody can make (the owner's word on it is in
    `pipeline.offline_junctions`)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    base = pack_dir_name(build_id)
    revisions = _revisions(out_dir, base)
    name = _revision(base, revisions[-1] if revisions else 1)
    squares = _written_squares(out_dir / name) if revisions else None
    if squares is None:
        # In a folder of its own: the one there may be the one the manifest names, whose files
        # phones are downloading; _prune takes it once the manifest names the new one.
        if revisions:
            name = _revision(base, revisions[-1] + 1)
        started = time.monotonic()
        squares = write_squares(
            read_ways(schema),
            read_places(schema),
            out_dir / name,
            read_prices(schema, deadline=deadline),
        )
        size = sum(s["bytes"] for s in squares.values())
        taken = time.monotonic() - started
        logger.info("no-signal squares: %d, %d bytes, %.0f s", len(squares), size, taken)
    found = write_manifest(out_dir, name, build_id, squares, now)
    for line in map_report(squares):
        logger.info("no-signal map %s", line)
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
