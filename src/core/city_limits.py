"""The major cities, whose traffic signals take the cities' shorter waits
(`routemaker.junction_delay`).

The owner, 2026-11-08: "along stroads that you'd find in many of the suburbs, the light cycles
are a lot longer than what you'd find in DC", and of the longer suburban waits, "Not really
needed for DC" "or the major cities". A signal in a major city takes the cities' shorter waits
and is not weighted up in the ranking; a signal anywhere else is timed as a suburban one.

A major city is an incorporated place with 100,000 people or more and 3,500 or more a square
mile of land in the 2020 Census (both our default, unmeasured): one rule for every state, where
the first four (the District, Baltimore City, Alexandria and Arlington) were named by hand. The
size leaves out small towns with a dense center; the density leaves out large cities built as
suburbs (Virginia Beach, 1,900 a square mile), though not every one (Pembroke Pines, near
Miami). The cuts keep the four and take in Pittsburgh (5,500), Richmond (3,800) and Norfolk
(4,500); Fort Myers (86,000 people, 2,200 a square mile) stays suburban. Arlington, a county
with no incorporated place in it, is read as one.

The District is OpenStreetMap's boundary (`core.mass_tiles.inside_dc`, border roads inside). The
rest are the US Census Bureau's 2023 cartographic boundary files (public domain), simplified to
0.0001 degrees (about 30 ft) and snapped to 1e-5 degrees, in `geodata/city-boundaries.geojson`,
written by `scripts/build_city_boundaries.py` (docs/SOURCES.md). A point on a border road may
fall either side; a wait is a figure, not a promise.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

CITY_BOUNDARIES_PATH = Path(__file__).resolve().parent / "geodata" / "city-boundaries.geojson"


@lru_cache(maxsize=1)
def _cities() -> tuple[tuple[tuple[float, float, float, float], list], ...]:
    """Each city's (box (west, south, east, north), polygons as rings of (lon, lat))."""
    data = json.loads(CITY_BOUNDARIES_PATH.read_bytes())
    out = []
    for feature in data["features"]:
        polygons = [
            [[(float(pt[0]), float(pt[1])) for pt in ring] for ring in polygon]
            for polygon in feature["geometry"]["coordinates"]
        ]
        points = [pt for polygon in polygons for ring in polygon for pt in ring]
        box = (
            min(x for x, _ in points),
            min(y for _, y in points),
            max(x for x, _ in points),
            max(y for _, y in points),
        )
        out.append((box, polygons))
    return tuple(out)


def city_names() -> tuple[str, ...]:
    """The names of the cities in the boundary file, for tests and the docs."""
    data = json.loads(CITY_BOUNDARIES_PATH.read_bytes())
    return tuple(feature["properties"]["name"] for feature in data["features"])


def in_major_city(lon: float, lat: float) -> bool:
    """Whether a point lies in a major city (see the module docstring)."""
    from routemaker.cbd import in_polygons

    from .mass_tiles import inside_dc

    for (west, south, east, north), polygons in _cities():
        if west <= lon <= east and south <= lat <= north and in_polygons((lon, lat), polygons):
            return True
    return inside_dc(lon, lat)
