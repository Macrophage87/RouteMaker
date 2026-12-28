#!/usr/bin/env python3
"""Draws the outlines of the areas from Pennsylvania to Maine: pennsylvania-south-jersey,
northern-pennsylvania, new-york-city, new-england and upstate-new-york
(src/config/areas/<name>-outline.geojson).

Each is whole counties, by the pieces of docs/chunked-build/pieces.json, less Pittsburgh's nine,
which western-md-pittsburgh holds; the upstate-new-york piece is split at the New York line, its
Pennsylvania and New Jersey counties being northern-pennsylvania. Input, both from the US Census
Bureau (public domain), each unzipped into a folder of its own name under one folder:
https://www2.census.gov/geo/tiger/TIGER2023/COUNTY/tl_2023_us_county.zip and
https://www2.census.gov/geo/tiger/TIGER2023/STATE/tl_2023_us_state.zip

    python3 scripts/areas/draw_north_outlines.py /path/to/census [--areas src/config/areas]

As draw_outlines.py: buffer 0.02 degrees, cut to the area's boxes, simplify 0.004, then cut
exactly by the home box and the outlines before it, outer rings only. Three things differ:

- The full TIGER/Line counties, not the cartographic ones: they run out over the water (three
  miles at sea, the middle of the Great Lakes), so a ferry stays inside from dock to dock.
- FERRIES adds the open water between the state waters that a ferry crosses. The clip drops a
  way with no node inside.
- Canada is cut off along the TIGER line (simplified to about 50 m), so the 2 km buffer brings no
  Canadian streets in. Only a way that crosses the border, a bridge, runs past it.

The boxes in the area files are read, not drawn. Also prints checks: counties left out, Canadian
ground taken in, overlaps. Needs pyshp and shapely.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from draw_outlines import AREAS, HOME_BOX, ROOT, WMP, boxes_of, load, outer, outline_of, write

EARLIER = ("virginia", WMP, "virginia-rest", "west-virginia", "maryland-delaware")
STATES = {"PA": "42", "NJ": "34", "NY": "36", "CT": "09", "RI": "44", "MA": "25", "VT": "50"}
STATES |= {"NH": "33", "ME": "23"}
# Allegheny, Armstrong, Beaver, Butler, Fayette, Greene, Somerset, Washington, Westmoreland.
PITTSBURGH = {"42003", "42005", "42007", "42019", "42051", "42059", "42111", "42125", "42129"}
# Areas that take only some states of their pieces.
ONLY = {"northern-pennsylvania": ("PA", "NJ"), "upstate-new-york": ("NY",)}
# Each area's pieces and what it is called, in the order the areas go on.
PARTS = {
    "pennsylvania-south-jersey": (
        ("pittsburgh-cleveland", "philadelphia-delmarva"),
        "Southern and western Pennsylvania beyond Pittsburgh's counties, and South Jersey",
    ),
    "northern-pennsylvania": (
        ("upstate-new-york",),
        "North-central and northeast Pennsylvania, and Warren County NJ",
    ),
    "new-york-city": (("new-york",), "New York City, Long Island and North Jersey"),
    "new-england": (
        ("connecticut-maine", "boston"),
        "New England, and Columbia, Dutchess and Orange Counties NY",
    ),
    "upstate-new-york": (
        ("upstate-new-york",),
        "Upstate New York",
    ),
}
# Open water between the state waters: Cape May to Lewes; the sound round Block Island, west to
# Montauk; Boston to Provincetown.
FERRIES = {
    "pennsylvania-south-jersey": [(-75.12, 38.77, -74.95, 38.98)],
    "new-england": [(-71.9, 41.05, -71.0, 41.36), (-70.7, 42.1, -70.4, 42.3)],
}
# Where land or water outside the United States is Canada's, not the open Atlantic.
CANADA = [(-84.0, 41.6, -76.0, 47.8), (-76.0, 43.3, -66.0, 47.8)]
SOURCE = (
    "US Census Bureau, TIGER/Line 2023 counties and states (public domain), whole counties, "
    "buffered 0.02 degrees, cut to the area's boxes, simplified 0.004 degrees, less the home box "
    "and the outlines of the areas before it, cut at the Canadian line, outer rings only"
)


def main() -> None:
    from shapely.geometry import box
    from shapely.ops import unary_union

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("census", type=Path, help="the folder holding tl_2023_us_county/")
    parser.add_argument("--areas", type=Path, default=AREAS, help="the areas folder to write")
    args = parser.parse_args()

    def shapes(name: str, key: str) -> dict:
        return load(args.census / name / f"{name}.shp", lambda r: r[key])

    pieces = json.loads((ROOT / "docs/chunked-build/pieces.json").read_text())["pieces"]
    counties_of = {p["key"]: p["counties"] for p in pieces}
    counties = {
        geoid: geometry
        for geoid, geometry in shapes("tl_2023_us_county", "GEOID").items()
        if geoid[:2] in STATES.values()
    }
    country = unary_union(list(shapes("tl_2023_us_state", "STUSPS").values()))
    canada = unary_union([box(*b) for b in CANADA]).difference(country)
    line = canada.simplify(0.0005)

    drawn = [box(*HOME_BOX), *[outline_of(args.areas, name) for name in EARLIER]]
    held = set(PITTSBURGH)
    for name, (keys, label) in PARTS.items():
        states = {STATES[s] for s in ONLY.get(name, STATES)}
        mine = [c for k in keys for c in counties_of[k] if c in counties and c not in PITTSBURGH]
        mine = [c for c in mine if c[:2] in states]
        held.update(mine)
        ground = unary_union([counties[c] for c in mine])
        ferries = [box(*b) for b in FERRIES.get(name, [])]
        shape = unary_union([ground.buffer(0.02), *ferries])
        # Simplified before the last cut, whose straight edges a simplification could step over:
        # the preflight refuses an outline that leaves its boxes.
        boxes = boxes_of(args.areas, name)
        shape = shape.intersection(boxes).simplify(0.004).intersection(boxes)
        shape = outer(shape.difference(unary_union([line, *drawn])))
        write(args.areas, name, label, SOURCE, shape)
        shape = outline_of(args.areas, name)
        overlap = sum(shape.intersection(other).area for other in drawn)
        drawn.append(shape)
        # The boxes hold every county's land; what they leave out is open water.
        left_out = ground.intersection(boxes).difference(unary_union(drawn)).area
        print(
            f"{name}: {len(mine)} counties, {len(shape.geoms)} polygon(s); in square degrees, "
            f"left out {left_out:.5f}, Canada {shape.intersection(canada).area:.5f}, "
            f"overlap {overlap:.9f}"
        )
    print("counties in no area:", sorted(set(counties) - held) or "none")


if __name__ == "__main__":
    main()
