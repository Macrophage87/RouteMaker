#!/usr/bin/env python3
"""Draws the outlines of the areas from North Carolina to Florida: carolinas, georgia and florida
(src/config/areas/<name>-outline.geojson), and southwest-florida's, which is its box.

Each is whole states (so whole counties). Input, both from the US Census Bureau (public domain),
each unzipped into a folder of its own name under one folder:
https://www2.census.gov/geo/tiger/TIGER2023/COUNTY/tl_2023_us_county.zip and
https://www2.census.gov/geo/tiger/TIGER2023/STATE/tl_2023_us_state.zip

    python3 scripts/areas/draw_south_outlines.py /path/to/census [--areas src/config/areas]

As draw_north_outlines.py: the full TIGER/Line counties, which run out over the water, so a ferry
stays inside from dock to dock; buffer 0.02 degrees, cut to the area's boxes, simplify 0.004, then
cut exactly by the home box and the outlines before it, outer rings only. Two things differ:

- Southwest Florida's box is cut out of florida's outline. It has its own outline file, the box
  itself, which `config.settings` takes when the two are served together.
- Tennessee and Alabama are not cut off at the line: the usual 2 km of their streets come in.

The boxes in the area files are read, not drawn. Also prints checks: land left out, how far an
outline runs into Tennessee and Alabama, overlaps. Needs pyshp and shapely.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from draw_outlines import AREAS, HOME_BOX, boxes_of, load, outer, outline_of, write

EARLIER = (
    "virginia",
    "western-md-pittsburgh",
    "virginia-rest",
    "west-virginia",
    "maryland-delaware",
    "pennsylvania-south-jersey",
    "northern-pennsylvania",
    "new-york-city",
    "new-england",
    "upstate-new-york",
)
SOUTHWEST_FLORIDA = "southwest-florida"
# settings.SOUTHWEST_FLORIDA_BBOX.
SOUTHWEST_FLORIDA_BOX = (-82.75, 25.65, -80.70, 27.45)
# Each area's states and what it is called, in the order the areas go on.
PARTS = {
    "carolinas": (("37", "45"), "North Carolina and South Carolina"),
    "georgia": (("13",), "Georgia"),
    "florida": (("12",), "Florida outside the Southwest Florida box"),
}
# Open water past the state waters: Key West to the Dry Tortugas, and north to Southwest
# Florida's box (the Fort Myers Beach and Marco Island boats).
FERRIES = {"florida": [(-83.0, 24.5, -81.7, 24.75), (-82.2, 24.5, -81.3, 25.65)]}
SOURCE = (
    "US Census Bureau, TIGER/Line 2023 counties (public domain), whole counties, buffered 0.02 "
    "degrees, cut to the area's boxes, simplified 0.004 degrees, less the home box and the "
    "outlines of the areas before it, outer rings only"
)


def main() -> None:
    from shapely.geometry import MultiPolygon, box
    from shapely.ops import unary_union

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("census", type=Path, help="the folder holding tl_2023_us_county/")
    parser.add_argument("--areas", type=Path, default=AREAS, help="the areas folder to write")
    args = parser.parse_args()

    def shapes(name: str, key: str) -> dict:
        return load(args.census / name / f"{name}.shp", lambda r: r[key])

    counties = shapes("tl_2023_us_county", "GEOID")
    states = shapes("tl_2023_us_state", "STUSPS")
    beyond = {code: states[code] for code in ("TN", "AL")}

    florida_box = MultiPolygon([box(*SOUTHWEST_FLORIDA_BOX)])
    source = "config.settings.SOUTHWEST_FLORIDA_BBOX"
    write(args.areas, SOUTHWEST_FLORIDA, "Southwest Florida, its box", source, florida_box)

    drawn = [box(*HOME_BOX), florida_box, *[outline_of(args.areas, name) for name in EARLIER]]
    for name, (fips, label) in PARTS.items():
        mine = [c for c in counties if c[:2] in fips]
        ground = unary_union([counties[c] for c in mine])
        ferries = [box(*b) for b in FERRIES.get(name, [])]
        shape = unary_union([ground.buffer(0.02), *ferries])
        # Simplified before the last cut, whose straight edges a simplification could step over:
        # the preflight refuses an outline that leaves its boxes.
        boxes = boxes_of(args.areas, name)
        shape = shape.intersection(boxes).simplify(0.004).intersection(boxes)
        shape = outer(shape.difference(unary_union(drawn)))
        write(args.areas, name, label, SOURCE, shape)
        shape = outline_of(args.areas, name)
        overlap = sum(shape.intersection(other).area for other in drawn)
        drawn.append(shape)
        left_out = ground.intersection(boxes).difference(unary_union(drawn)).area
        over = ", ".join(f"{k} {shape.intersection(g).area:.3f}" for k, g in beyond.items())
        print(
            f"{name}: {len(mine)} counties, {len(shape.geoms)} polygon(s); in square degrees, "
            f"left out {left_out:.5f}, {over}, overlap {overlap:.9f}"
        )


if __name__ == "__main__":
    main()
