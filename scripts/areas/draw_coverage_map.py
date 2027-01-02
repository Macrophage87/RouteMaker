#!/usr/bin/env python3
"""Draws docs/generator/coverage-map.json: the simplified outlines on the help page Where it works
(docs/generator/coverage.py).

Input: the US Census Bureau's 2023 cartographic boundary file of counties, 1:500,000 (public
domain), from https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_us_county_500k.zip:

    python3 scripts/areas/draw_coverage_map.py /path/to/cb_2023_us_county_500k.zip

Needs geopandas and shapely 2.1 or later. Run it again when an area is added or grows
(src/config/areas, SOUTHWEST_FLORIDA_BBOX) or the pieces change (docs/chunked-build/pieces.json);
the levels themselves are in docs/generator/coverage.py, not here.

Three maps are written, each `scale` units to the drawing's pixel: `region` (Virginia to
Maine), `florida`, and `us` (the lower 48 with the planned pieces). Each has `land` and one
path per area (fills), `states` and `pieces` (lines), and points: `labels` and `cities`. `us`
has the pieces' `names` too. The shapes are simplified together, so a shared border stays one line.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AREAS = ROOT / "src" / "config" / "areas"
OUT = ROOT / "docs" / "generator" / "coverage-map.json"
# settings.COVERAGE_BBOX and settings.SOUTHWEST_FLORIDA_BBOX.
HOME_BOX = (-78.05, 38.2, -76.02, 39.72)
FLORIDA_BOX = (-82.75, 25.65, -80.70, 27.45)
# Each joined area and the states it takes in: its road clip runs 2 km past them.
JOINED = {
    "virginia": ("51",),
    "western-md-pittsburgh": ("24", "42", "54"),
    "virginia-rest": ("51",),
    "west-virginia": ("54",),
    "maryland-delaware": ("10", "24"),
    "pennsylvania-south-jersey": ("34", "42"),
    "northern-pennsylvania": ("34", "42"),
    "new-york-city": ("34", "36"),
    "new-england": ("09", "23", "25", "33", "36", "44", "50"),
    "upstate-new-york": ("36",),
    "carolinas": ("37", "45"),
    "georgia": ("13",),
    "florida": ("12",),
}
LEFT_OUT = {"02", "15", "60", "66", "69", "72", "78"}
SCALE = 4
CITIES = {
    "region": {
        "Pittsburgh": (-79.996, 40.441),
        "Baltimore": (-76.612, 39.290),
        "Washington": (-77.037, 38.907),
        "Richmond": (-77.436, 37.541),
        "Charleston": (-81.633, 38.350),
        "Philadelphia": (-75.165, 39.953),
        "New York": (-74.006, 40.713),
        "Boston": (-71.059, 42.360),
        "Buffalo": (-78.878, 42.886),
        "Albany": (-73.756, 42.653),
        "Burlington": (-73.212, 44.476),
        "Portland": (-70.256, 43.659),
    },
    "florida": {
        "Sarasota": (-82.531, 27.336),
        "Fort Myers": (-81.872, 26.641),
        "Naples": (-81.795, 26.142),
    },
}


def crs(lon: float, lat: float, south: float, north: float) -> str:
    return (
        f"+proj=aea +lat_1={south} +lat_2={north} +lat_0={lat} +lon_0={lon} +datum=NAD83 +units=m"
    )


def path(geometry, place) -> str:
    """The shape as one SVG path in whole units, each point relative to the last."""
    from shapely.geometry import LineString

    out = []
    parts = getattr(geometry, "geoms", [geometry])
    for part in parts:
        closed = part.geom_type == "Polygon"
        if not closed and not isinstance(part, LineString):
            continue
        for ring in [part.exterior, *part.interiors] if closed else [part]:
            points = []
            for x, y in ring.coords:
                p = place(x, y)
                if not points or p != points[-1]:
                    points.append(p)
            if len(points) < (4 if closed else 2):
                continue
            if closed:
                points.pop()
            steps = "".join(
                f"{b[0] - a[0]},{b[1] - a[1]} " for a, b in zip(points, points[1:], strict=False)
            )
            text = f"M{points[0][0]},{points[0][1]}l{steps.strip()}" + ("z" if closed else "")
            out.append(text.replace(",-", "-").replace(" -", "-"))
    return "".join(out)


def lines(shapes):
    """The borders two of the shapes share, each once, with no coast."""
    from shapely import line_merge, union_all

    found = []
    for i, a in enumerate(shapes):
        for b in shapes[i + 1 :]:
            if a.intersects(b):
                shared = a.intersection(b)
                found += [
                    g for g in getattr(shared, "geoms", [shared]) if g.geom_type.endswith("String")
                ]
    return line_merge(union_all(found))


def draw(
    counties,
    projection: str,
    window,
    width: int,
    tolerance_px: float,
    smallest_px: float,
    name: str,
) -> dict:
    """One map: `counties` has columns state, piece, area and geometry (longitude and latitude),
    already cut along every area's edge."""
    import geopandas
    import shapely

    units = counties.dissolve(["state", "piece", "area"]).reset_index().to_crs(projection)
    corners = geopandas.GeoSeries([window], crs=4269).to_crs(projection)
    west, south, east, north = corners.total_bounds if window is not None else units.total_bounds
    metres = (east - west) / width
    whole = shapely.set_precision(shapely.make_valid(units.geometry.to_numpy()), 1)
    # Cutting along a shared line leaves stray lines and points: keep the polygons.
    solid = [
        shapely.union_all([g for g in shapely.get_parts(s) if g.geom_type.endswith("Polygon")])
        for s in whole
    ]
    units = units[[not s.is_empty for s in solid]].reset_index(drop=True)
    solid = [s for s in solid if not s.is_empty]
    units.geometry = shapely.coverage_simplify(solid, tolerance_px * metres)

    def trim(geometry):
        """Without the islands too small to see."""
        kept = [
            g
            for g in getattr(geometry, "geoms", [geometry])
            if g.geom_type == "Polygon" and g.area > (smallest_px * metres) ** 2
        ]
        return shapely.union_all(kept)

    def place(x: float, y: float) -> tuple[int, int]:
        return round((x - west) / metres * SCALE), round((north - y) / metres * SCALE)

    def union(rows):
        return shapely.union_all(rows.geometry.values)

    def by(column):
        return [union(rows) for key, rows in units.groupby(column) if key]

    def at(lon: float, lat: float) -> list[float]:
        p = geopandas.GeoSeries.from_xy([lon], [lat], crs=4269).to_crs(projection).iloc[0]
        x, y = place(p.x, p.y)
        return [round(x / SCALE), round(y / SCALE)]

    drawn = {
        "width": width,
        "height": math.ceil((north - south) / metres),
        "scale": SCALE,
        "land": path(trim(union(units)), place),
        "states": path(lines(by("state")), place),
        "areas": {k: path(trim(union(rows)), place) for k, rows in units.groupby("area") if k},
        "labels": {},
        "cities": {n: at(*p) for n, p in CITIES.get(name, {}).items()},
    }
    if name == "us":
        drawn["pieces"] = path(lines(by("piece")), place)
    key = "piece" if name == "us" else "area"
    for k, rows in units.groupby(key):
        if k:
            shape = union(rows)
            largest = max(getattr(shape, "geoms", [shape]), key=lambda g: g.area)
            spot = shapely.maximum_inscribed_circle(largest, metres).coords[0]
            x, y = place(*spot)
            drawn["labels"][str(k)] = [round(x / SCALE), round(y / SCALE)]
    return drawn


def main() -> int:
    import geopandas
    import shapely
    from shapely.geometry import box

    ask = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ask.add_argument("counties", type=Path)
    ask.add_argument("--out", type=Path, default=OUT)
    args = ask.parse_args()

    counties = geopandas.read_file(args.counties)[["GEOID", "STATEFP", "geometry"]]
    counties = counties[~counties.STATEFP.isin(LEFT_OUT)].rename(columns={"STATEFP": "state"})
    pieces = json.loads((ROOT / "docs/chunked-build/pieces.json").read_text())["pieces"]
    piece_of = {c: p["number"] for p in pieces for c in p["counties"]}
    counties["piece"] = counties.GEOID.map(piece_of)
    missing = counties[counties.piece.isna()].GEOID.tolist()
    if missing:
        raise SystemExit(f"counties in no piece: {missing}")

    shapes = {
        "dc-baltimore": (box(*HOME_BOX), None),
        "southwest-florida": (box(*FLORIDA_BOX), None),
    }
    for area, states in JOINED.items():
        outline = json.loads((AREAS / f"{area}-outline.geojson").read_text())
        outline = outline.get("geometry", outline)
        if outline["type"] == "FeatureCollection":
            outline = outline["features"][0]["geometry"]
        shapes[area] = (shapely.geometry.shape(outline).buffer(0), states)

    joined = shapely.union_all([shapes[a][0] for a in JOINED])
    near = {a: joined.intersection(box(*shapes[a][0].bounds)) for a in JOINED}
    cut = []
    for row in counties.itertuples():
        left = row.geometry
        for area, (shape, states) in shapes.items():
            if (states is None or row.state in states) and left.intersects(shape):
                cut.append((row.state, row.piece, area, left.intersection(shape)))
                left = left.difference(shape)
        for area, states in JOINED.items():
            # An outline drawn earlier runs 2 km over the state line: that strip is its neighbor's.
            strip = near[area]
            if row.state in states and left.intersects(strip):
                cut.append((row.state, row.piece, area, left.intersection(strip)))
                left = left.difference(strip)
        if not left.is_empty:
            cut.append((row.state, row.piece, "", left))
    table = geopandas.GeoDataFrame(
        cut, columns=["state", "piece", "area", "geometry"], crs=counties.crs
    )

    region = box(-83.75, 36.4, -66.8, 47.5)
    florida = box(-83.0, 25.0, -80.0, 27.75)

    def window(b):
        found = table.copy()
        found["piece"] = 0
        found.geometry = found.geometry.intersection(b)
        return found[~found.geometry.is_empty]

    maps = {
        "region": draw(window(region), crs(-75.5, 41.9, 38, 46), region, 540, 0.9, 2.5, "region"),
        "florida": draw(
            window(florida), crs(-81.5, 26.4, 25.5, 27.3), florida, 190, 0.9, 2.5, "florida"
        ),
        "us": draw(table, crs(-96, 38, 29.5, 45.5), None, 760, 1.0, 2.2, "us"),
    }
    maps["us"]["names"] = [p["name"].replace("\u2013", " to ") for p in pieces]
    args.out.write_text(json.dumps(maps, separators=(",", ":")) + "\n", encoding="utf-8")
    for name, m in maps.items():
        print(name, m["width"], m["height"], len(json.dumps(m)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
