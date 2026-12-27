#!/usr/bin/env python3
"""Draws the land the map is laid over, src/core/geodata/land.geojson: what is not land is open
water, which the map shows as water beyond the areas' edges too (routemaker.coverage.land_beyond).

Inputs, each unzipped into a folder of its own name under one folder, all public domain:

- the US states, cut at the shore (US Census Bureau):
  https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_us_state_500k.zip
- the rest, Canada in the view (Natural Earth 1:10m land, lakes and countries):
  https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_land.zip
  https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_lakes.zip
  https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_0_countries.zip

    python3 scripts/areas/build_land.py /path/to/folder

Cut to every known area's boxes and 6 degrees around, about half a wide screen at the map's
widest zoom (its edge pans to the middle), coarser past the first degree.
tests/test_coverage_areas.py fails when a new area reaches past it: run this again then.
Needs pyshp and shapely.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from draw_outlines import AREAS, HOME_BOX, ROOT, boxes_of, load

OUT = ROOT / "src/core/geodata/land.geojson"
FLORIDA_BOX = (-82.75, 25.65, -80.70, 27.45)
# routemaker.coverage LAND_FAR and LAND_NEAR.
MARGIN = 6.0
NEAR = 1.0
FAR_SIMPLIFY = 0.03
# Degrees, our defaults: the shore to about 500 m, and no island under about 1 square km.
SIMPLIFY = 0.005
SMALLEST = 0.0001
GRID = 0.001
# What two files' shores leave along the US coast, not land abroad.
SLIVER = 0.05
SOURCE = (
    "US Census Bureau, 2023 cartographic boundary file cb_2023_us_state_500k; Natural Earth 1:10m "
    "land, lakes and countries outside the United States (both public domain)"
)


def main() -> None:
    import shapely
    from shapely.geometry import MultiPolygon, box, mapping
    from shapely.ops import unary_union

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("inputs", type=Path, help="the folder holding cb_2023_us_state_500k/")
    args = parser.parse_args()

    def read(name: str, key) -> dict:
        return load(args.inputs / name / f"{name}.shp", key)

    known = [boxes_of(AREAS, path.stem) for path in sorted(AREAS.glob("*.json"))]
    west, south, east, north = unary_union([box(*HOME_BOX), box(*FLORIDA_BOX), *known]).bounds
    view = box(west - MARGIN, south - MARGIN, east + MARGIN, north + MARGIN)

    states = read("cb_2023_us_state_500k", lambda r: "US")["US"].intersection(view)
    country = read("ne_10m_admin_0_countries", lambda r: r["ADM0_A3"])["USA"].intersection(view)
    world = read("ne_10m_land", lambda r: "land")["land"].intersection(view)
    lakes = read("ne_10m_lakes", lambda r: "lakes")["lakes"].intersection(view)
    # The two files' borders differ by up to about a mile: the abroad part reaches over the line,
    # so no strip of water shows along it.
    abroad = world.difference(country).difference(lakes)
    abroad = unary_union([p.buffer(0.02) for p in polygons(abroad) if p.area > SLIVER])
    abroad = abroad.intersection(world).difference(lakes)

    land = unary_union([states, abroad])
    near = box(west - NEAR, south - NEAR, east + NEAR, north + NEAR)
    far = land.difference(near.buffer(-0.05, join_style="mitre")).simplify(FAR_SIMPLIFY)
    land = unary_union([land.intersection(near).simplify(SIMPLIFY), far])
    # On the grid it is written in, so what is read back is valid.
    land = shapely.set_precision(land, GRID)
    kept = MultiPolygon([p for p in polygons(land) if p.area > SMALLEST])
    feature = {
        "type": "Feature",
        "properties": {"source": SOURCE, "box": [round(v, 3) for v in view.bounds]},
        "geometry": json.loads(json.dumps(mapping(kept)), parse_float=lambda s: round(float(s), 3)),
    }
    OUT.write_text(json.dumps(feature, separators=(",", ":")) + "\n")
    print(f"{len(kept.geoms)} pieces of land, {OUT.stat().st_size:,} bytes, valid: {kept.is_valid}")


def polygons(geometry) -> list:
    return [p for p in getattr(geometry, "geoms", [geometry]) if p.geom_type == "Polygon"]


if __name__ == "__main__":
    main()
