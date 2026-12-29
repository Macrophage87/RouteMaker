#!/usr/bin/env python3
"""Write the outlines of the metro areas the open data download is split by.

    python scripts/build_metro_areas.py <folder of Census files>

The areas are the planned pieces of the lower 48 (docs/chunked-build/pieces.json, whole
counties), so the downloads and a build in pieces would share one set. The counties are the
Census Bureau's 2024 cartographic boundary file (cb_2024_us_county_5m.zip, from
https://www2.census.gov/geo/tiger/GENZ2024/shp/, public domain; docs/SOURCES.md), joined and
simplified with their shared edges kept shared. A road outside every outline (a bridge, a pier)
goes to the nearest area (`core.open_data_export`). Needs shapely.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import shapely
from build_report311_towns import records
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
PIECES = ROOT / "docs/chunked-build/pieces.json"
OUTPUT = ROOT / "src/core/geodata/metro-areas.geojson"
TOLERANCE_DEGREES = 0.005  # about a third of a mile; our default
DECIMALS = 4


def main() -> int:
    counties = {
        row["GEOID"]: geometry
        for row, geometry in records(Path(sys.argv[1]) / "cb_2024_us_county_5m.zip")
    }
    pieces = json.loads(PIECES.read_text(encoding="utf-8"))["pieces"]
    joined = [unary_union([counties[code] for code in piece["counties"]]) for piece in pieces]
    features = []
    for piece, shape in zip(
        pieces, shapely.coverage_simplify(joined, TOLERANCE_DEGREES), strict=True
    ):
        geometry = json.loads(
            shapely.to_geojson(shape), parse_float=lambda t: round(float(t), DECIMALS)
        )
        features.append(
            {
                "type": "Feature",
                "properties": {"key": piece["key"], "name": piece["name"]},
                "geometry": geometry,
            }
        )
    lines = ",\n".join(json.dumps(f, ensure_ascii=False, separators=(",", ":")) for f in features)
    OUTPUT.write_text(
        '{"type":"FeatureCollection","features":[\n' + lines + "\n]}\n", encoding="utf-8"
    )
    print(f"{len(features)} areas, {OUTPUT.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
