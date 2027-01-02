#!/usr/bin/env python3
"""Draws the land the map is laid over, src/core/geodata/land.geojson, and the rest of the
hemisphere's for the widest zooms, land-world.geojson: what is not land is open
water, which the map shows as water beyond the areas' edges too (routemaker.coverage.land_beyond).

Inputs, each unzipped into a folder of its own name under one folder, all public domain:

- the US states, cut at the shore (US Census Bureau):
  https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_us_state_500k.zip
- the rest, Canada in the view (Natural Earth 1:10m land, lakes and countries):
  https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_land.zip
  https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_lakes.zip
  https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_0_countries.zip
- the hemisphere (Natural Earth 1:110m land and lakes):
  https://naturalearth.s3.amazonaws.com/110m_physical/ne_110m_land.zip
  https://naturalearth.s3.amazonaws.com/110m_physical/ne_110m_lakes.zip

    python3 scripts/areas/build_land.py /path/to/folder

Cut to every known area's boxes and MARGIN around, coarser past NEAR.
tests/test_coverage_areas.py fails when a new area reaches past it: run this again then.
Needs pyshp and shapely.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from draw_outlines import AREAS, HOME_BOX, ROOT, boxes_of, load

OUT = ROOT / "src/core/geodata/land.geojson"
WORLD_OUT = ROOT / "src/core/geodata/land-world.geojson"
WORLD_VIEW = (-180.0, -35.0, 20.0, 84.0)
FLORIDA_BOX = (-82.75, 25.65, -80.70, 27.45)
# routemaker.coverage LAND_FAR and LAND_NEAR.
MARGIN = 8.0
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
WORLD_SOURCE = "Natural Earth 1:110m land and lakes (public domain)"


def write(out: Path, land, view, grid: float, source: str) -> None:
    import shapely
    from shapely.geometry import MultiPolygon, mapping

    # On the grid it is written in, so what is read back is valid.
    land = shapely.set_precision(land, grid)
    kept = MultiPolygon([p for p in polygons(land) if p.area > SMALLEST])
    feature = {
        "type": "Feature",
        "properties": {"source": source, "box": [round(v, 3) for v in view]},
        "geometry": json.loads(json.dumps(mapping(kept)), parse_float=lambda s: round(float(s), 3)),
    }
    out.write_text(json.dumps(feature, separators=(",", ":")) + "\n")
    print(f"{len(kept.geoms)} pieces of land, {out.stat().st_size:,} bytes, valid: {kept.is_valid}")


def main() -> None:
    from shapely.geometry import box
    from shapely.ops import unary_union

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("inputs", type=Path, help="the folder holding cb_2023_us_state_500k/")
    parser.add_argument("--world-only", action="store_true", help="only land-world.geojson")
    args = parser.parse_args()

    def read(name: str, key) -> dict:
        return load(args.inputs / name / f"{name}.shp", key)

    hemisphere = read("ne_110m_land", lambda r: "land")["land"].intersection(box(*WORLD_VIEW))
    hemisphere = hemisphere.difference(read("ne_110m_lakes", lambda r: "lakes")["lakes"])
    write(WORLD_OUT, hemisphere, WORLD_VIEW, 0.01, WORLD_SOURCE)
    if args.world_only:
        return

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
    write(OUT, land, view.bounds, GRID, SOURCE)


def polygons(geometry) -> list:
    return [p for p in getattr(geometry, "geoms", [geometry]) if p.geom_type == "Polygon"]


if __name__ == "__main__":
    main()
