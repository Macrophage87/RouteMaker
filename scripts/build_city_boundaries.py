#!/usr/bin/env python3
"""Write the outlines of the big cities, whose signals take the cities' shorter waits.

    python scripts/build_city_boundaries.py <folder of Census files>

A general rule, so no city needs an entry of its own: every incorporated place in STATES with at
least MIN_PEOPLE people and MIN_PER_SQ_MI people per square mile of land (`core.city_limits`,
which says how the two were chosen). For a state the map grows into, add it to STATES and run
this again (the whole country is 154 cities and 1 MB, more than the API should hold in memory).

The Census Bureau's files, all public domain (docs/SOURCES.md): the 2023 cartographic boundary
files of places and counties (cb_2023_us_place_500k.zip, cb_2023_us_county_500k.zip, from
https://www2.census.gov/geo/tiger/GENZ2023/shp/) and the 2020 population base of the city
estimates (sub-est2023.csv, from
https://www2.census.gov/programs-surveys/popest/datasets/2020-2023/cities/totals/). Simplified
as the 311 towns' outlines are (`build_report311_towns.outline`). Needs shapely.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

from build_report311_towns import outline, records
from shapely.geometry import mapping

OUTPUT = Path(__file__).resolve().parents[1] / "src/core/geodata/city-boundaries.geojson"
MIN_PEOPLE = 100_000
MIN_PER_SQ_MI = 3_500
SQ_M_PER_SQ_MI = 2_589_988.110336
# The states the map covers or is planned to: Maine to Florida, along the coast.
STATES = frozenset("CT DE FL GA MA MD ME NC NH NJ NY PA RI SC VA VT WV".split())
# The Census estimates' code for an incorporated place, whole.
WHOLE_PLACE = "162"
# The District is OpenStreetMap's boundary (`core.mass_tiles.inside_dc`), not this file's.
DISTRICT = "1150000"
# Arlington, Virginia: a county with no incorporated place in it, so the city estimates do not
# list it. Its people in the 2020 Census.
COUNTIES = {"51013": 238_643}


def main() -> int:
    folder = Path(sys.argv[1])
    with open(folder / "sub-est2023.csv", encoding="latin-1", newline="") as f:
        people = {
            row["STATE"] + row["PLACE"]: int(row["ESTIMATESBASE2020"])
            for row in csv.DictReader(f)
            if row["SUMLEV"] == WHOLE_PLACE
        }
    people.pop(DISTRICT, None)
    people |= COUNTIES
    features = []
    for name in ("cb_2023_us_place_500k", "cb_2023_us_county_500k"):
        for row, geometry in records(folder / f"{name}.zip"):
            count = people.get(row["GEOID"], 0) if row["STUSPS"] in STATES else 0
            land = int(row["ALAND"]) / SQ_M_PER_SQ_MI
            if count < MIN_PEOPLE or count / land < MIN_PER_SQ_MI:
                continue
            features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "name": row["NAMELSAD"],
                        "state": row["STUSPS"],
                        "geoid": row["GEOID"],
                        "people": count,
                        "per_sq_mi": round(count / land),
                    },
                    "geometry": mapping(outline(geometry)),
                }
            )
    features.sort(key=lambda f: f["properties"]["geoid"])
    OUTPUT.write_text(
        json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":"))
        + "\n"
    )
    print(f"{len(features)} cities, {OUTPUT.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
