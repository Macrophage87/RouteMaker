#!/usr/bin/env python3
"""Write the ferry crossings on the map, frontend/src/amenity-data/ferries.json (the owner,
2026-12-27: "If there are cross-bay ferries show the trip there").

Every route=ferry way in OpenStreetMap a passenger may take, with an end in a map area, served yet
or not. Left out: private and abandoned ones, those that take no one on foot (rail floats), and
boat tours, which end where they began or say so in their names.
"No bikes" is kept only where OSM says bicycle=no.

    PYTHONPATH=src python3 scripts/build_ferries.py --pbf <extract.osm.pbf>
    python3 scripts/build_ferries.py --overpass <saved answer.json> [--overpass ...]

The Overpass question, one box at a time, is `way["route"="ferry"](south,west,north,east); out geom
tags;`. Run it after a map rebuild that adds an area (docs/OPERATIONS.md, "Adding an area").
Needs shapely; --pbf needs osmium too.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_campsites import every_box  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "frontend/src/amenity-data/ferries.json"
CLOSED = {"no", "private", "residents", "permit", "military", "customers"}
# Our defaults: the line to about 20 m, and the zoom each length (km) shows from, so a bay crossing
# shows on the whole bay and a harbor's many short ones wait until there is room.
SIMPLIFY_DEG = 0.0002
ZOOM_FROM_KM = ((10, 7), (4, 9), (0, 11))
# OSM tags none of these apart from a ferry anyone may take, only names them so.
NOT_A_FERRY = re.compile(r"cruise|airboat|\btours?\b|\((private|inactive)\)", re.IGNORECASE)
# A line whose ends are this near is a tour, not a crossing.
TOUR_ENDS_KM = 0.05

Line = list[tuple[float, float]]


def carries_people(tags: dict[str, str]) -> bool:
    return (
        tags.get("route") == "ferry"
        and tags.get("foot") != "no"
        and tags.get("access") not in CLOSED
        and tags.get("abandoned") != "yes"
        and not NOT_A_FERRY.search(tags.get("name") or "")
    )


def crosses(line: Line) -> bool:
    return len(line) > 1 and km([line[0], line[-1]]) > TOUR_ENDS_KM


def km(line: Line) -> float:
    total = 0.0
    for (x1, y1), (x2, y2) in zip(line, line[1:], strict=False):
        total += math.hypot((x2 - x1) * math.cos(math.radians((y1 + y2) / 2)), y2 - y1) * 111.32
    return total


def feature(tags: dict[str, str], line: Line) -> dict:
    from shapely.geometry import LineString

    drawn = LineString(line).simplify(SIMPLIFY_DEG)
    long = km(line)
    properties = {"zoom": next(z for least, z in ZOOM_FROM_KM if long >= least)}
    if name := (tags.get("name") or "").strip():
        properties["name"] = name
    if tags.get("bicycle") == "no":
        properties["no_bikes"] = True
    return {
        "type": "Feature",
        "properties": properties,
        "geometry": {
            "type": "LineString",
            "coordinates": [[round(x, 4), round(y, 4)] for x, y in drawn.coords],
        },
    }


def build(ways: dict[int, tuple[dict[str, str], Line]], boxes) -> dict:
    def held(point) -> bool:
        return any(w <= point[0] <= e and s <= point[1] <= n for w, s, e, n in boxes)

    features = [
        feature(tags, line)
        for _, (tags, line) in sorted(ways.items())
        if carries_people(tags) and crosses(line) and (held(line[0]) or held(line[-1]))
    ]
    return {"type": "FeatureCollection", "features": features}


def from_overpass(paths: list[Path]) -> dict[int, tuple[dict[str, str], Line]]:
    """A timed-out question answers with a "remark" and no ways: it stops the build."""
    found = {}
    for path in paths:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("remark"):
            raise ValueError(f"{path}: the answer is not whole: {doc['remark'][:120]}")
        for way in doc["elements"]:
            if way["type"] == "way":
                found[way["id"]] = (way["tags"], [(p["lon"], p["lat"]) for p in way["geometry"]])
    return found


def from_extract(path: Path) -> dict[int, tuple[dict[str, str], Line]]:
    import osmium

    found = {}
    ways = osmium.FileProcessor(str(path)).with_locations()
    for way in ways.with_filter(osmium.filter.TagFilter(("route", "ferry"))):
        if way.is_way():
            line = [(n.lon, n.lat) for n in way.nodes if n.location.valid()]
            found[way.id] = ({t.k: t.v for t in way.tags}, line)
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    read = parser.add_mutually_exclusive_group(required=True)
    read.add_argument("--pbf", type=Path)
    read.add_argument("--overpass", type=Path, action="append")
    args = parser.parse_args()
    ways = from_extract(args.pbf) if args.pbf else from_overpass(args.overpass)
    doc = build(ways, every_box())
    if not doc["features"]:
        raise SystemExit("no ferries found; nothing written")
    OUT.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False) + "\n", "utf-8")
    print(f"{len(doc['features'])} ferries of {len(ways)} read, {OUT.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
