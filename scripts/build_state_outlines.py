#!/usr/bin/env python3
"""Adds states to src/core/geodata/state-outlines.geojson, which says which states a ride enters
(`core.workzones.SOURCE_STATES`, `core.routing.stop_as_yield`).

    python3 scripts/build_state_outlines.py <folder holding tl_2023_us_state/> NJ NY CT ...

Input: the US Census Bureau's TIGER/Line 2023 states (public domain), unzipped, from
https://www2.census.gov/geo/tiger/TIGER2023/STATE/tl_2023_us_state.zip. A state already in the file
is left as it is; the first four (PA, WV, DE, VA) are OpenStreetMap's (docs/SOURCES.md). The new
ones are simplified together to about 0.002 degrees, and grown or cut to meet the ones there, so
no crack between two states reads as Maryland, which has no outline. Needs pyshp and shapely 2.1.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "areas"))

from draw_outlines import load, outer  # noqa: E402

FILE = Path(__file__).resolve().parents[1] / "src/core/geodata/state-outlines.geojson"
SOURCE = (
    "; the others: US Census Bureau, TIGER/Line 2023 states (public domain), simplified together "
    "to about 0.002 degrees"
)
TOLERANCE = 0.002
# How far a new state is grown to meet one already there: the two sources' borders part by less.
MEET = 0.005


def main() -> int:
    import shapely
    from shapely.geometry import mapping, shape

    folder, codes = Path(sys.argv[1]), sys.argv[2:]
    doc = json.loads(FILE.read_text())
    there = {f["properties"]["state"]: shape(f["geometry"]) for f in doc["features"]}
    states = load(
        folder / "tl_2023_us_state" / "tl_2023_us_state.shp", lambda r: (r["STUSPS"], r["NAME"])
    )
    new = {key: g for key, g in states.items() if key[0] in codes and key[0] not in there}
    if not new:
        raise SystemExit("no new state named")
    old = shapely.union_all(list(there.values()))
    simple = shapely.coverage_simplify(list(new.values()), TOLERANCE)
    # A new state laps about 10 m over an old one, so rounding opens no crack between them.
    inner = old.buffer(-0.0001, join_style="mitre")
    # The strip beside the states already there that no new state holds yet.
    crack = old.buffer(MEET).difference(shapely.union_all([inner, *simple]))
    for (code, name), geometry in zip(new, simple, strict=True):
        grown = geometry.union(geometry.buffer(MEET).intersection(crack))
        crack = crack.difference(grown)
        grown = shapely.set_precision(outer(grown.difference(inner)), 1e-5)
        doc["features"].append(
            {
                "type": "Feature",
                "properties": {"name": name, "state": code},
                "geometry": json.loads(json.dumps(mapping(grown))),
            }
        )
    if SOURCE not in doc["source"]:
        doc["source"] += SOURCE
    FILE.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{len(doc['features'])} states, {FILE.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
