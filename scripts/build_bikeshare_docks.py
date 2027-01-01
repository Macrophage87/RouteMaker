#!/usr/bin/env python3
"""The docks of the bikeshares with no feed we may use, which `core.micromobility` plans from with
every count unknown: one src/core/geodata/docks-<operator id>.json each.

Richmond's are from OpenStreetMap (Stephen, 2026-12-27: "You can still route to the dock in
Richmond"). RVA Bike Share, Richmond, publishes no feed that we found, and its site's terms bar
automated scripts, so neither its site nor any list copied from it is read: only OpenStreetMap's
`amenity=bicycle_rental` nodes with its `network`. They have no names, so each dock is named by the
streets it is by.

    PYTHONPATH=src python3 scripts/build_bikeshare_docks.py --pbf <extract.osm.pbf>

`--pbf` also takes a small .osm file. An extract with none of the docks leaves the file as it is.
scripts/refresh_places.py runs it after each map rebuild. Needs osmium.

The rest (`BTS`) are from the Bureau of Transportation Statistics' yearly list of docked bikeshare
stations (Stephen, 2026-12-27: "Generally, add every transit system and bikeshare with the map"),
public domain, fetched only when asked (network, no key):

    PYTHONPATH=src python3 scripts/build_bikeshare_docks.py --bts

A system the list no longer has, or has under half the docks of, keeps its file and is said.

Ithaca's and ValleyBike's, in neither, are the places their operators' own sites show on a map
(docs/SOURCES.md), from a GeoJSON file of points; one with no name there is named by its streets
in the Census Bureau's TIGERweb (public domain, no key):

    PYTHONPATH=src python3 scripts/build_bikeshare_docks.py --points <points.geojson>
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
GEODATA = ROOT / "src/core/geodata"
OUT = GEODATA / "docks-rva.json"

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


def named(point: tuple[float, float], ways: list[Way], street_m: float = STREET_M) -> str | None:
    """The dock's street and the nearest street that meets it ("W Broad St & N Lombardy St"); the
    street alone where none does near by; None where no named street is near."""
    near: dict[str, float] = {}
    paths: dict[str, bool] = {}
    for name, path, nodes in ways:
        for a, b in zip(nodes, nodes[1:], strict=False):
            off = off_line(point, a[1:], b[1:])
            if off < near.get(name, street_m):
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


def tell_apart(stations: list[dict]) -> None:
    """Docks of one name are given a number, west to east."""
    same: dict[str, list[dict]] = defaultdict(list)
    for station in stations:
        same[station["name"]].append(station)
    for name, them in same.items():
        if len(them) > 1:
            for number, station in enumerate(sorted(them, key=lambda s: s["lon"]), start=1):
                station["name"] = f"{name} ({number})"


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
    tell_apart(stations)
    return {
        "source": "OpenStreetMap contributors (ODbL), by scripts/build_bikeshare_docks.py",
        "stations": stations,
    }


# --- The Bureau of Transportation Statistics' list ------------------------------------------------

BTS_URL = "https://data.bts.gov/resource/7m5x-ubud.json"


class Listed(NamedTuple):
    """One system in the Bureau's list."""

    system_id: str
    name: str  # as the list has it, for this file's reader
    # Rows that are no dock of the system's a rider can use, and why.
    leave_out: dict[str, str] = {}  # noqa: RUF012


ALONE = "one dock, too far from the rest to ride between"
BTS: dict[str, Listed] = {
    "danville": Listed("133", "Danville Rides", {"Danville Holding": "where bikes are stored"}),
    "chestertown": Listed("193", "Chestertown"),
    "susquecycle": Listed("186", "SusqueCycle"),
    "hershey": Listed("173", "Hershey Bike Share"),
    "lancaster": Listed("175", "Bike It Lancaster", {"Warehouse": "likely where bikes are stored"}),
    "wyoways": Listed("191", "WYOways"),
    "meadville": Listed(
        "162",
        "Meadville/Lake Wilhelm Bikeshare",
        {
            name: ALONE
            for name in ("Oil Heritage", "Clarion", "Buhl Park", "Conneaut Lake", "Lake Wilhelm")
        },
    ),
    "mover": Listed("169", "Project MOVER"),
    "newhaven": Listed("137", "Ride New Haven"),
    "minuteman": Listed("168", "Minuteman Bike Share"),
    "port": Listed("190", "Port Bikeshare"),
    "portland": Listed("177", "Portland Bikeshare"),
    "cdphp": Listed("113", "CDPHP Cycle!"),
}


def fetch_bts() -> list[dict]:
    """The latest year's rows of the systems in `BTS`."""

    def ask(**params: str) -> list[dict]:
        url = f"{BTS_URL}?{urllib.parse.urlencode({f'${k}': v for k, v in params.items()})}"
        for wait in (10, 30, None):  # the service is often "unavailable" for a moment
            try:
                with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - fixed https
                    found = json.load(response)
                break
            except urllib.error.HTTPError as error:
                if error.code != 503 or wait is None:
                    raise
                time.sleep(wait)
        if not isinstance(found, list):  # an error is an object
            raise ValueError(f"the Bureau's list could not be read: {str(found)[:200]}")
        return found

    year = ask(select="max(year) as year")[0]["year"]
    ids = ",".join(f"'{listed.system_id}'" for listed in BTS.values())
    return ask(where=f"year='{year}' and system_id in ({ids})", limit="5000")


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48]


def from_bts(listed: Listed, rows: list[dict]) -> dict:
    """The system's docks. Its name for a dock is in `fac_name`, or in `bike_id` where that is
    empty ("-")."""
    stations = {}
    for row in rows:
        if row.get("system_id") != listed.system_id:
            continue
        # Some names end in a broken no-break space ("Geyser Park\u00c2").
        names = (
            " ".join(str(row.get(key) or "").replace("\u00c2", " ").split())
            for key in ("fac_name", "bike_id")
        )
        name = next((n for n in names if n not in ("", "-")), None)
        if name is None or name in listed.leave_out:
            continue
        # The id is the name's, since the list's own row ids are new each year.
        station_id = f"bts-{listed.system_id}-{slug(name)}"
        stations[station_id] = {
            "station_id": station_id,
            "name": name,
            "lon": round(float(row["longitude"]), 6),
            "lat": round(float(row["latitude"]), 6),
        }
    of = max((str(r.get("asofdate", "")) for r in rows), default="")
    return {
        "source": (
            "Bureau of Transportation Statistics, Bikeshare Docked Stations "
            f"(public domain), as of {of[:4]}-{of[4:]}, by scripts/build_bikeshare_docks.py"
        ),
        "stations": [stations[key] for key in sorted(stations)],
    }


def write_bts(rows: list[dict], folder: Path) -> list[str]:
    """Each system's file, and a line on each."""
    said = []
    for operator, listed in BTS.items():
        out = folder / f"docks-{operator}.json"
        doc = from_bts(listed, rows)
        count = len(doc["stations"])
        had = len(json.loads(out.read_text("utf-8"))["stations"]) if out.is_file() else 0
        if count < 2 or count * 2 < had:
            said.append(f"docks: CHECK {listed.name}: {had} -> {count}; {out.name} kept as it is")
            continue
        out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        said.append(f"docks: {listed.name}: {had} -> {count}")
    return said


# --- Places from an operator's own site -----------------------------------------------------------

TIGER_URL = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/Transportation/MapServer"
# A road's number, used only where no road with a name is near: riders look for the name.
ROUTE = re.compile(r"(Co|State|US) (Rd|Rte|Hwy|Hwy\.) ?\d", re.I)
# A campus hub may be well off the street. Our default.
HUB_STREET_M = 250.0
TIGER_LAYERS = (2, 6, 8)  # primary, secondary and local roads
# The points file's `system_id`s, by operator.
HUBS = {"ithaca": "ny-ithaca-bikeshare", "valleybike": "ma-springfield-valleybike"}


def tiger_ways(lon: float, lat: float) -> list[Way]:
    """The named streets near the point. Lines that meet share a corner's coordinates, which stand
    for its node."""
    room = 0.004
    ways: list[Way] = []
    for layer in TIGER_LAYERS:
        query = urllib.parse.urlencode(
            {
                "geometry": f"{lon - room},{lat - room},{lon + room},{lat + room}",
                "geometryType": "esriGeometryEnvelope",
                "inSR": "4326",
                "outSR": "4326",
                "outFields": "NAME",
                "f": "geojson",
            }
        )
        with urllib.request.urlopen(f"{TIGER_URL}/{layer}/query?{query}", timeout=60) as response:  # noqa: S310 - fixed https
            found = json.load(response)
        for feature in found["features"]:
            name, shape = feature["properties"].get("NAME"), feature["geometry"]
            if not name:
                continue
            lines = shape["coordinates"]
            for line in [lines] if shape["type"] == "LineString" else lines:
                at = [(round(x, 6), round(y, 6)) for x, y in line]
                ways.append((name, bool(ROUTE.match(name)), [(hash(p), *p) for p in at]))
    return ways


def from_points(
    operator: str, features: list[dict], streets: Callable[[float, float], list[Way]] = tiger_ways
) -> dict:
    """The operator's docks from the points file, each named as it is there or by its streets."""
    stations = []
    for feature in features:
        if feature["properties"].get("system_id") != HUBS[operator]:
            continue
        lon, lat = (round(x, 5) for x in feature["geometry"]["coordinates"])
        name = feature["properties"].get("name") or named(
            (lon, lat), streets(lon, lat), HUB_STREET_M
        )
        stations.append(
            {
                "station_id": f"{operator}-{lon:.5f}-{lat:.5f}",
                "name": name or "Bikeshare hub",
                "lon": lon,
                "lat": lat,
            }
        )
    stations.sort(key=lambda s: s["station_id"])
    tell_apart(stations)
    return {
        "source": "the operator's own site (docs/SOURCES.md), by scripts/build_bikeshare_docks.py",
        "stations": stations,
    }


def main(argv: list[str] | None = None, fetch: Callable[[], list[dict]] = fetch_bts) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pbf", type=Path, help="the map's extract, for Richmond's docks")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument(
        "--bts", action="store_true", help="fetch the Bureau's list for the others (network)"
    )
    parser.add_argument("--bts-out", type=Path, default=GEODATA, help=argparse.SUPPRESS)
    parser.add_argument("--points", type=Path, help="Ithaca's and ValleyBike's places (network)")
    args = parser.parse_args(argv)
    if not (args.pbf or args.bts or args.points):
        parser.error("give --pbf, --bts or --points")
    if args.points:
        features = json.loads(args.points.read_text("utf-8"))["features"]
        for operator in HUBS:
            doc = from_points(operator, features)
            out = GEODATA / f"docks-{operator}.json"
            had = len(json.loads(out.read_text("utf-8"))["stations"]) if out.is_file() else 0
            if len(doc["stations"]) * 2 < max(had, 4):
                print(f"docks: CHECK {operator}: {had} -> {len(doc['stations'])}; kept as it is")
                continue
            out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"docks: {operator}: {len(doc['stations'])}")
    if args.bts:
        for line in write_bts(fetch(), args.bts_out):
            print(line)
    if args.pbf is None:
        return 0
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
