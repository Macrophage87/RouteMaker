#!/usr/bin/env python3
"""The docks of a bikeshare with no feed we may use, from OpenStreetMap (Stephen, 2026-12-27:
"You can still route to the dock in Richmond").

RVA Bike Share, Richmond, publishes no feed that we found, and its site's terms bar automated
scripts, so neither its site nor any list copied from it is read here: only OpenStreetMap's
`amenity=bicycle_rental` nodes with its `network`. They have no names, so each dock is named by the
streets it is by. Writes src/core/geodata/docks-rva.json, which `core.micromobility` plans from
with every count unknown.

    PYTHONPATH=src python3 scripts/build_bikeshare_docks.py --pbf <extract.osm.pbf>

`--pbf` also takes a small .osm file. An extract with none of the docks leaves the file as it is.
scripts/refresh_places.py runs it after each map rebuild. Needs osmium.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src/core/geodata/docks-rva.json"

NETWORK = "RVA Bike Share"
# OpenStreetMap nodes with no station running there, checked 2026-12-24: a dock that is gone would
# send a rider to nothing. Taken out of this list once OpenStreetMap drops them.
GONE = {
    7687696012: "no station running here (2026-12-24)",
    7687696015: "no station running here (2026-12-24)",
    7687696021: "no station running here (2026-12-24)",
    10972281498: "no station running here (2026-12-24)",
}
# How far from a dock its street may be, and that street's nearest cross street, in metres. Our
# defaults: a dock is on or beside its street, and Richmond's blocks are about 100 m.
STREET_M = 60.0
CROSS_M = 200.0

STREETS = frozenset(
    {
        "primary",
        "secondary",
        "tertiary",
        "trunk",
        "unclassified",
        "residential",
        "living_street",
        "pedestrian",
        "cycleway",
        "footway",
        "path",
        "service",
    }
)
# A named path or drive is used only where no named street is as near as this again.
PATHS = frozenset({"cycleway", "footway", "path", "service"})
SHORT = {
    "Street": "St",
    "Avenue": "Ave",
    "Road": "Rd",
    "Boulevard": "Blvd",
    "Drive": "Dr",
    "Lane": "Ln",
    "Place": "Pl",
    "Court": "Ct",
    "Parkway": "Pkwy",
}
POINTS = {"North": "N", "South": "S", "East": "E", "West": "W"}

Way = tuple[str, bool, list[tuple[int, float, float]]]  # name, a path, its nodes: id, lon, lat


def short(name: str) -> str:
    """ "West Broad Street" as the signs and Capital Bikeshare's docks have it: "W Broad St"."""
    words = name.split()
    if len(words) > 2 and words[0] in POINTS:
        words[0] = POINTS[words[0]]
    if len(words) > 1:
        words[-1] = SHORT.get(words[-1], words[-1])
    return " ".join(words)


def plain(name: str) -> str:
    """A street without its direction: North and South Morris Street are one street, no corner."""
    first, _, rest = short(name).partition(" ")
    return rest if first in POINTS.values() and rest else short(name)


def _metres(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    scale = 111_320.0
    return (b[0] - a[0]) * scale * math.cos(math.radians(a[1])), (b[1] - a[1]) * scale


def off_line(point: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    """How far the point is from the line between two others, in metres."""
    ax, ay = _metres(point, a)
    bx, by = _metres(point, b)
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    along = 0.0 if length == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / length))
    return math.hypot(ax + along * dx, ay + along * dy)


def named(point: tuple[float, float], ways: list[Way]) -> str | None:
    """The dock's street and the nearest street that meets it ("W Broad St & N Lombardy St"); the
    street alone where none does near by; None where no named street is near."""
    near: dict[str, float] = {}
    paths: dict[str, bool] = {}
    for name, path, nodes in ways:
        for a, b in zip(nodes, nodes[1:], strict=False):
            off = off_line(point, a[1:], b[1:])
            if off < near.get(name, STREET_M):
                near[name] = off
                paths[name] = path
    if not near:
        return None
    street = min(near, key=lambda n: (paths[n], near[n], n))
    at: dict[int, tuple[float, float]] = {
        node[0]: node[1:] for name, _, nodes in ways if name == street for node in nodes
    }
    crossings = [
        (path, math.hypot(*_metres(point, at[node[0]])), name)
        for name, path, nodes in ways
        if plain(name) != plain(street)
        for node in nodes
        if node[0] in at
    ]
    crossings = [c for c in crossings if c[1] <= CROSS_M]
    if not crossings:
        return short(street)
    return f"{short(street)} & {short(min(crossings)[2])}"


def read(source: Path) -> tuple[list[dict], list[Way]]:
    """The network's docks, and the named streets near them."""
    import osmium

    docks: list[dict] = []
    for node in osmium.FileProcessor(str(source), osmium.osm.NODE).with_filter(
        osmium.filter.TagFilter(("amenity", "bicycle_rental"))
    ):
        if node.tags.get("network") == NETWORK and node.id not in GONE:
            capacity = node.tags.get("capacity", "")
            docks.append(
                {
                    "id": node.id,
                    "lon": round(node.location.lon, 6),
                    "lat": round(node.location.lat, 6),
                    "capacity": int(capacity) if capacity.isdecimal() else None,
                }
            )
    if not docks:
        return [], []
    # A box round them all: only the streets in it are kept.
    room = 0.01
    west, east = min(d["lon"] for d in docks) - room, max(d["lon"] for d in docks) + room
    south, north = min(d["lat"] for d in docks) - room, max(d["lat"] for d in docks) + room
    ways: list[Way] = []
    for way in (
        osmium.FileProcessor(str(source), osmium.osm.NODE | osmium.osm.WAY)
        .with_locations()
        .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
        .with_filter(osmium.filter.KeyFilter("highway"))
    ):
        name, kind = way.tags.get("name"), way.tags.get("highway")
        if not name or kind not in STREETS:
            continue
        nodes = [
            (n.ref, n.location.lon, n.location.lat)
            for n in way.nodes
            if n.location.valid()
            and west <= n.location.lon <= east
            and south <= n.location.lat <= north
        ]
        if nodes:
            ways.append((name, kind in PATHS, nodes))
    return docks, ways


def build(docks: list[dict], ways: list[Way]) -> dict:
    stations = []
    for dock in sorted(docks, key=lambda d: d["id"]):
        station = {
            "station_id": f"osm-node-{dock['id']}",
            "name": named((dock["lon"], dock["lat"]), ways) or NETWORK,
            "lon": dock["lon"],
            "lat": dock["lat"],
        }
        if dock["capacity"] is not None:
            station["capacity"] = dock["capacity"]
        stations.append(station)
    # Two docks at one corner are told apart by a number, west to east.
    same: dict[str, list[dict]] = defaultdict(list)
    for station in stations:
        same[station["name"]].append(station)
    for name, them in same.items():
        if len(them) > 1:
            for number, station in enumerate(sorted(them, key=lambda s: s["lon"]), start=1):
                station["name"] = f"{name} ({number})"
    return {
        "source": "OpenStreetMap contributors (ODbL), by scripts/build_bikeshare_docks.py",
        "stations": stations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pbf", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    docks, ways = read(args.pbf)
    if not docks:
        print(f"docks: none of {NETWORK}'s in this extract; {args.out.name} kept as it is")
        return 0
    doc = build(docks, ways)
    args.out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"docks: {len(doc['stations'])} of {NETWORK}'s -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
