#!/usr/bin/env python3
"""Draws src/config/areas/{virginia-rest,west-virginia,maryland-delaware}-outline.geojson for the
extent the owner asked for on 2026-12-22: the rest of Virginia, all of West Virginia, the whole
Delmarva peninsula (and southern St. Mary's MD, the last of Maryland outside the map).

Input: the US Census Bureau's 2023 cartographic boundary file cb_2023_us_state_5m (public
domain), unzipped into a folder that holds cb_2023_us_state_5m/cb_2023_us_state_5m.shp:

    python3 scripts/areas/draw_outlines.py /path/to/census [--areas src/config/areas]

Needs pyshp (`shapefile`) and shapely. The same method as the 2026-12-17 outlines
(western-md-pittsburgh and virginia): buffer 0.02 degrees, cut to the area's boxes less the home
box, simplify 0.004 degrees, outer rings only; each outline also less the outlines before it
(western-md-pittsburgh's and virginia's, which are left as they are, then virginia-rest's, then
West Virginia's), so no two overlap (the clip is even-odd). virginia.json is served already, so
the rest of Virginia is an area of its own. Also prints checks (land left out, overlaps) and the
coarse outlines the offline packs take (core/offline_packs.py).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AREAS = ROOT / "src" / "config" / "areas"
# The home box (dc-baltimore), left out of every joined area's outline.
HOME_BOX = (-78.05, 38.2, -76.02, 39.72)
CENSUS = "US Census Bureau, 2023 cartographic boundary file cb_2023_us_state_5m (public domain), "
WMP = "western-md-pittsburgh"


def load(path: Path, key) -> dict:
    """The shapefile's shapes, unioned by `key` of each record."""
    import shapefile
    from shapely.geometry import shape
    from shapely.ops import unary_union

    reader = shapefile.Reader(str(path))
    fields = [field[0] for field in reader.fields[1:]]
    out: dict = {}
    for row in reader.iterShapeRecords():
        record = dict(zip(fields, row.record, strict=True))
        out.setdefault(key(record), []).append(shape(row.shape.__geo_interface__))
    return {k: unary_union(v) for k, v in out.items()}


def outer(geometry):
    """The polygons' outer rings alone."""
    from shapely.geometry import MultiPolygon, Polygon

    polygons = [geometry] if geometry.geom_type == "Polygon" else list(geometry.geoms)
    return MultiPolygon(
        [Polygon(p.exterior) for p in polygons if p.geom_type == "Polygon" and p.area > 1e-9]
    )


def boxes_of(areas: Path, name: str):
    from shapely.geometry import box
    from shapely.ops import unary_union

    return unary_union([box(*b) for b in json.loads((areas / f"{name}.json").read_text())["boxes"]])


def outline_of(areas: Path, name: str):
    from shapely.geometry import shape

    return shape(json.loads((areas / f"{name}-outline.geojson").read_text())["geometry"])


def write(areas: Path, name: str, label: str, source: str, geometry) -> None:
    from shapely.geometry import mapping

    feature = {"type": "Feature", "properties": {"name": label, "source": source}}
    feature["geometry"] = json.loads(
        json.dumps(mapping(geometry)), parse_float=lambda s: round(float(s), 6)
    )
    (areas / f"{name}-outline.geojson").write_text(
        json.dumps(feature, separators=(",", ":")) + "\n"
    )


def source(less: str) -> str:
    return (
        f"{CENSUS}buffered 0.02 degrees, cut to the area's boxes less the home box and less the "
        f"{less} outlines, simplified 0.004 degrees, outer rings only"
    )


def main() -> None:
    from shapely.geometry import box
    from shapely.ops import unary_union

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("census", type=Path, help="the folder holding cb_2023_us_state_5m/")
    parser.add_argument("--areas", type=Path, default=AREAS, help="the areas folder to write")
    args = parser.parse_args()
    areas = args.areas
    states = load(
        args.census / "cb_2023_us_state_5m" / "cb_2023_us_state_5m.shp", lambda r: r["STUSPS"]
    )
    home = box(*HOME_BOX)

    def draw(codes: list[str], name: str, less: list[str]):
        # Simplify first, then cut by the home box and the earlier outlines exactly (no buffer),
        # so each new outline takes its neighbors' vertices on the shared edge: no slivers, no
        # overlaps.
        shapes = unary_union([states[code] for code in codes]).buffer(0.02)
        shapes = shapes.intersection(boxes_of(areas, name)).simplify(0.004)
        return outer(shapes.difference(unary_union([home, *[outline_of(areas, o) for o in less]])))

    va = draw(["VA"], "virginia-rest", [WMP, "virginia"])
    write(
        areas,
        "virginia-rest",
        "Virginia beyond the home box and the virginia area",
        source("western-md-pittsburgh and virginia"),
        va,
    )
    wv = draw(["WV"], "west-virginia", [WMP, "virginia", "virginia-rest"])
    write(
        areas,
        "west-virginia",
        "West Virginia beyond the home box and western-md-pittsburgh",
        source("western-md-pittsburgh, virginia and virginia-rest"),
        wv,
    )
    mdde = draw(
        ["MD", "DE"], "maryland-delaware", [WMP, "virginia", "virginia-rest", "west-virginia"]
    )
    write(
        areas,
        "maryland-delaware",
        "Delaware, and Maryland beyond the home box (the Eastern Shore, southern St. Mary's)",
        source("western-md-pittsburgh, virginia, virginia-rest and west-virginia"),
        mdde,
    )

    # Checks: each state's land outside the map is inside its new outline; no overlaps.
    names = (WMP, "virginia", "virginia-rest", "west-virginia", "maryland-delaware")
    outlines = {name: outline_of(areas, name) for name in names}
    covered = unary_union([home, *outlines.values()])
    for code in ("VA", "WV", "MD", "DE"):
        missed = states[code].difference(covered)
        where = [round(v, 2) for v in missed.bounds] if not missed.is_empty else ""
        print(code, "land left out (sq deg):", round(missed.area, 5), where)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            shared = outlines[a].boundary.intersection(outlines[b].boundary).length
            overlap = outlines[a].intersection(outlines[b]).area
            print("overlap", a, b, round(overlap, 9), "shared edge", round(shared, 4))

    # Coarse pack outlines (about 2-3 km): all of West Virginia; southern St. Mary's.
    coarse = states["WV"].buffer(0.02).simplify(0.03)
    if coarse.geom_type != "Polygon":
        coarse = max(coarse.geoms, key=lambda p: p.area)
    print("WV pack ring:", [(round(x, 2), round(y, 2)) for x, y in coarse.exterior.coords])
    tip = states["MD"].intersection(box(-76.7, 37.8, -76.0, 38.2)).buffer(0.01).convex_hull
    print(
        "St Mary's tip hull, VA land inside (sq deg):",
        round(tip.intersection(states["VA"]).area, 5),
    )
    print("tip ring:", [(round(x, 2), round(y, 2)) for x, y in tip.simplify(0.01).exterior.coords])


if __name__ == "__main__":
    main()
