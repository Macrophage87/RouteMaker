#!/usr/bin/env python3
"""DC's no-parking zones for shared bikes and scooters, where RouteMaker does not offer to leave a
share e-bike outside a dock (`core.no_parking`): src/core/geodata/no-parking-dc.json.

The District Department of Transportation's "Shared Mobility No Parking Zones" (Open Data DC, CC BY
4.0; docs/SOURCES.md), fetched from DC's map service (network, no key):

    PYTHONPATH=src python3 scripts/build_no_parking_zones.py

`--source` reads a saved copy of its GeoJSON instead. Each outline is simplified by at most
`TOLERANCE_M`. An answer with under half the zones the file has leaves it as it is and says so.
scripts/refresh_places.py runs it with `--zones`. Needs shapely.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src/core/geodata/no-parking-dc.json"
URL = (
    "https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/"
    "Transportation_Shared_Mobility_WebMercator/MapServer/7/query"
    "?where=1%3D1&outFields=OBJECTID&outSR=4326&f=geojson"
)
# At most this far from the published outline, in metres (3 ft), and coordinates to 6 decimals
# (4 in). Our defaults: far finer than a phone's own position.
TOLERANCE_M = 0.9
METRES_PER_DEGREE = 111_320.0


def fetch() -> dict:
    with urllib.request.urlopen(URL, timeout=120) as response:  # noqa: S310 - fixed https
        return json.load(response)


def build(doc: dict, day: str) -> dict:
    """The zones' polygons, each a list of rings (outer first) of [lon, lat]."""
    from shapely.geometry import shape

    if doc.get("exceededTransferLimit") or doc.get("properties", {}).get("exceededTransferLimit"):
        raise ValueError("the service sent only part of the zones")
    features = doc.get("features")
    if not isinstance(features, list):  # an error is an object without them
        raise ValueError(f"the zones could not be read: {str(doc)[:200]}")
    polygons = []
    for feature in features:
        if not feature.get("geometry"):
            continue
        # A degree of longitude is shorter than one of latitude, so this is the most it can move.
        found = shape(feature["geometry"]).simplify(TOLERANCE_M / METRES_PER_DEGREE)
        for polygon in getattr(found, "geoms", [found]):
            if polygon.is_empty:
                continue
            polygons.append(
                [
                    [[round(x, 6), round(y, 6)] for x, y, *_ in ring.coords]
                    for ring in (polygon.exterior, *polygon.interiors)
                ]
            )
    return {
        "source": (
            "District Department of Transportation, Shared Mobility No Parking Zones "
            f"(Open Data DC, CC BY 4.0), fetched {day}, simplified by at most 3 ft (0.9 m), "
            "by scripts/build_no_parking_zones.py"
        ),
        "zones": len(features),
        "polygons": polygons,
    }


def main(argv: list[str] | None = None, get: Callable[[], dict] = fetch) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, help="a saved copy of the service's GeoJSON")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    raw = json.loads(args.source.read_text("utf-8")) if args.source else get()
    doc = build(raw, datetime.now(UTC).date().isoformat())
    had = json.loads(args.out.read_text("utf-8"))["zones"] if args.out.is_file() else 0
    if not doc["zones"] or doc["zones"] * 2 < had:
        print(f"no-parking zones: CHECK {had} -> {doc['zones']}; {args.out.name} kept as it is")
        return 0
    args.out.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"no-parking zones: {had} -> {doc['zones']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
