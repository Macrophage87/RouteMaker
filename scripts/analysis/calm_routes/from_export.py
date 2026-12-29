"""The same two files as the database gives, read from an open data download's GeoPackage.

    from_export.py routemaker-data.gpkg [roads-1-of-2.gpkg ...] META.json OUT_DIR

A large map's roads are in files of their own: name every one after routemaker-data.gpkg.
For running the simulation without the box: the download (docs/OPERATIONS.md, "The open data
download") carries the roads and the rated crossings. Writes OUT_DIR/roads.csv and
OUT_DIR/junctions.csv.
"""

from __future__ import annotations

import csv
import heapq
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from calm_routes import sql  # noqa: E402 - needs the path above

ROAD_SOURCE = {c: f"r.{c}" for c in sql.ROADS} | {
    "closed": "COALESCE(r.bike_access LIKE 'Closed%', 0)"
}
JUNCTION_SOURCE = "r.junction, r.osm_node_id, r.control, r.cross_lts, r.cross_delay_s"
# What a GeoPackage geometry has before its WKB: 8 bytes, then a box of this many by its flags.
ENVELOPE_BYTES = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}


def wkb(blob: bytes) -> bytes:
    return blob[8 + ENVELOPE_BYTES[(blob[3] >> 1) & 7] :]


def layer(con, name: str, select: str, box, order: str):
    west, south, east, north = box
    return con.execute(
        f"SELECT {select} FROM {name} r JOIN rtree_{name}_geom i ON r.fid = i.id "
        f"WHERE i.maxx >= ? AND i.minx <= ? AND i.maxy >= ? AND i.miny <= ? ORDER BY {order}",
        (west, east, south, north),
    )


def main(*args: str) -> int:
    import shapely

    *gpkgs, meta_path, out_dir = args
    meta = json.loads(Path(meta_path).read_text(encoding="utf-8"))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cons = [sqlite3.connect(f"file:{gpkg}?mode=ro", uri=True) for gpkg in gpkgs]
    having = {
        name: [c for c in cons if c.execute(f"PRAGMA table_info({name})").fetchone()]
        for name in ("roads", "junctions")
    }
    if not all(having.values()):
        raise SystemExit("no roads or no junctions in the files given: name every roads-*.gpkg")
    with (out / "roads.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(sql.ROADS)
        order = "r.osm_way_id, r.ordinal"
        select = ", ".join([order, *(ROAD_SOURCE[c] for c in sql.ROADS)])
        files = [layer(c, "roads", select, meta["road_box"], order) for c in having["roads"]]
        for row in heapq.merge(*files, key=lambda row: row[:2]):
            w.writerow([*row[2:-1], wkb(row[-1]).hex()])
    with (out / "junctions.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(sql.JUNCTIONS)
        for row in layer(
            having["junctions"][0],
            "junctions",
            JUNCTION_SOURCE + ", r.geom",
            meta["junction_box"],
            "r.junction, r.osm_node_id",
        ):
            point = shapely.from_wkb(wkb(row[-1]))
            w.writerow([*row[:-1], repr(point.x), repr(point.y)])
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 4:
        raise SystemExit(
            "usage: from_export.py routemaker-data.gpkg [ROADS.gpkg ...] META.json OUT_DIR"
        )
    sys.exit(main(*sys.argv[1:]))
