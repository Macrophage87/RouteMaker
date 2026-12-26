"""Step 1: the counties simulated, and the ground around them.

    area.py OUTLINES_ZIP WORK --area FIPS[,FIPS...] [--buffer-mi 4] [--lodes-year 2022]

The area is the union of the counties' 2020 outlines (their five-digit FIPS codes). The region is
the area and `--buffer-mi` around it: homes and jobs there count too, so that a trip may cross the
county line. Fixes are looked for in the zone, the area and 300 m (about 1,000 ft) around it, so
that a road along the line counts.

Writes meta.json (settings, the map's center, the boxes to read, the states touched), area.pkl
and counties.pkl; prints one line a Census file the area needs, "blocks URL" or "jobs URL".
Exits 2 when a code is not a county's.
"""

from __future__ import annotations

import argparse
import io
import json
import pickle
import sys
import zipfile
from pathlib import Path

import numpy as np
import shapefile
import shapely

sys.path[:0] = [
    str(Path(__file__).resolve().parents[1]),
    str(Path(__file__).resolve().parents[3] / "src"),
]

from calm_routes import network as C  # noqa: E402 - needs the path above
from pipeline.chunks import STATE_FIPS  # noqa: E402

ZONE_M = 300.0
# Roads are read this far past the region, so that a crossing at its edge keeps both sides, and
# crossings a little further still.
ROAD_PAD_M, JUNCTION_PAD_M = 300.0, 400.0
OUTLINES_URL = "https://www2.census.gov/geo/tiger/TIGER2020/COUNTY/tl_2020_us_county.zip"
BLOCKS_URL = "https://www2.census.gov/geo/tiger/TIGER2020/TABBLOCK20/"
JOBS_URL = "https://lehd.ces.census.gov/data/lodes/LODES8/{st}/wac/"
POSTAL = {f"{fips:02d}": postal for postal, fips in STATE_FIPS.items()}
# No county is wider than this from its middle: a cheap first look before reading its outline.
COUNTY_REACH_DEG = 3.0


def blocks_name(statefp: str) -> str:
    return f"tl_2020_{statefp}_tabblock20.zip"


def jobs_name(statefp: str, year: str) -> str:
    return f"{POSTAL[statefp].lower()}_wac_S000_JT00_{year}.csv.gz"


def census_files(states, year: str) -> list[tuple[str, str]]:
    out = []
    for st in states:
        out.append(("blocks", BLOCKS_URL + blocks_name(st)))
        out.append(("jobs", JOBS_URL.format(st=POSTAL[st].lower()) + jobs_name(st, year)))
    return out


def grow(geom, meters):
    """`geom` (lon/lat) and `meters` around it."""
    flat = shapely.transform(geom, C.line_m)
    wide = shapely.buffer(flat, meters, quad_segs=16)
    return shapely.transform(wide, lambda xy: np.c_[C.lonlat(xy[:, 0], xy[:, 1])])


def outline(reader, k):
    return shapely.geometry.shape(reader.shape(k).__geo_interface__)


def main() -> int:
    ap = argparse.ArgumentParser(description="The counties simulated and the ground around them.")
    ap.add_argument("outlines")
    ap.add_argument("work", type=Path)
    ap.add_argument("--area", required=True)
    ap.add_argument("--buffer-mi", type=float, default=4.0)
    ap.add_argument("--lodes-year", default="2022")
    args = ap.parse_args()
    wanted = [x.strip() for x in args.area.split(",") if x.strip()]
    with zipfile.ZipFile(args.outlines) as z:
        stem = next(n for n in z.namelist() if n.endswith(".shp"))[:-4]
        reader = shapefile.Reader(
            **{ext: io.BytesIO(z.read(f"{stem}.{ext}")) for ext in ("shp", "shx", "dbf")}
        )
    fields = [f[0] for f in reader.fields[1:]]
    recs = [dict(zip(fields, rec, strict=True)) for rec in reader.iterRecords()]
    chosen = [k for k, d in enumerate(recs) if d["GEOID"] in wanted]
    missing = sorted(set(wanted) - {recs[k]["GEOID"] for k in chosen})
    if missing or not chosen:
        print(f"not a county's FIPS code: {', '.join(missing) or 'none given'}", file=sys.stderr)
        return 2
    area = shapely.make_valid(shapely.union_all([outline(reader, k) for k in chosen]))
    area = shapely.buffer(area, 0)
    x0, y0, x1, y1 = area.bounds
    C.set_center(*C.center_for((y0 + y1) / 2, (x0 + x1) / 2))
    region = grow(area, args.buffer_mi * C.MI) if args.buffer_mi > 0 else area
    zone = grow(area, ZONE_M)
    road_clip, junction_clip = grow(region, ROAD_PAD_M), grow(region, JUNCTION_PAD_M)

    rx0, ry0, rx1, ry1 = road_clip.bounds
    counties = []
    for k, d in enumerate(recs):
        lon, lat, reach = float(d["INTPTLON"]), float(d["INTPTLAT"]), COUNTY_REACH_DEG
        if not (rx0 - reach < lon < rx1 + reach and ry0 - reach < lat < ry1 + reach):
            continue
        g = shapely.make_valid(outline(reader, k))
        if g.intersects(road_clip):
            counties.append(
                {
                    "geoid": d["GEOID"],
                    "name": d["NAMELSAD"],
                    "statefp": d["STATEFP"],
                    "in_area": d["GEOID"] in wanted,
                    "geom": g,
                }
            )
    states = sorted({c["statefp"] for c in counties})

    args.work.mkdir(parents=True, exist_ok=True)
    with (args.work / "counties.pkl").open("wb") as f:
        pickle.dump(counties, f)
    shapes = {"area": area, "zone": zone, "region": region}
    shapes |= {"road_clip": road_clip, "junction_clip": junction_clip}
    with (args.work / "area.pkl").open("wb") as f:
        pickle.dump(shapes, f)
    meta = {
        "area": wanted,
        "area_names": [recs[k]["NAMELSAD"] for k in chosen],
        "states": states,
        "buffer_mi": args.buffer_mi,
        "lodes_year": args.lodes_year,
        "center": [C.LAT0, C.LON0],
        "road_box": list(road_clip.bounds),
        "junction_box": list(junction_clip.bounds),
    }
    (args.work / "meta.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    for kind, url in census_files(states, args.lodes_year):
        print(kind, url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
