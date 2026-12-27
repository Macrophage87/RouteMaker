"""Where DC says a shared e-bike may not be parked (scripts/build_no_parking_zones.py).

The District Department of Transportation's zones for shared scooters and permitted e-bikes. We
have not confirmed that they match the shaded areas in Capital Bikeshare's own app, so they are
used only to withhold the offer to end outside a dock (`core.bikeshare.outside_offer`), never to
say that a place is allowed. DC only: Virginia and Maryland publish none that we found.
"""

from __future__ import annotations

import functools
import json
from pathlib import Path

from . import gbfs

PATH = Path(__file__).resolve().parent / "geodata" / "no-parking-dc.json"

Ring = tuple[tuple[float, float], ...]
Box = tuple[float, float, float, float]


@functools.lru_cache(maxsize=1)
def _zones(path: Path = PATH) -> tuple[tuple[Box, tuple[Ring, ...]], ...]:
    found = []
    for rings in json.loads(path.read_text(encoding="utf-8"))["polygons"]:
        lons = [p[0] for p in rings[0]]
        lats = [p[1] for p in rings[0]]
        box = (min(lons), min(lats), max(lons), max(lats))
        found.append((box, tuple(tuple((p[0], p[1]) for p in ring) for ring in rings)))
    return tuple(found)


def in_zone(lon: float, lat: float) -> bool:
    """Whether the point is in one of DC's no-parking zones."""
    return any(
        west <= lon <= east and south <= lat <= north and gbfs.in_polygon(lon, lat, rings)
        for (west, south, east, north), rings in _zones()
    )
