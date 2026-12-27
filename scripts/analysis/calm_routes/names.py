"""Step 2: the street names and highway tags of the roads read, from the map's OSM extract.

    names.py EXTRACT.osm.pbf OUT.json ROADS.csv [ROADS.csv...]

ROADS.csv is what the box's database gave (scripts/cloud/sims/calm-routes.sh). A stretch is found
by its street's name, which the map's table does not hold; the highway tag tells a path that is
only proposed or being built, which the map rates as if it were open and hides. Writes
{way: {"name", "highway"}}; a way the extract lacks (deleted since an older map) is left out.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import osmium


def ways_of(paths) -> set[int]:
    ways = set()
    for path in paths:
        with open(path, newline="", encoding="utf-8") as f:
            ways.update(int(row["osm_way_id"]) for row in csv.DictReader(f))
    return ways


def read(extract: str, ways: set[int]) -> dict[str, dict]:
    found = {}
    # Unread node and relation blocks are skipped, so this takes a fraction of a whole read.
    reader = osmium.FileProcessor(extract, osmium.osm.WAY)
    if ways:
        reader = reader.with_filter(osmium.filter.IdFilter(ways))
    for way in reader:
        if way.id in ways:
            found[str(way.id)] = {
                "name": way.tags.get("name"),
                "highway": way.tags.get("highway"),
            }
    return found


def main(extract: str, out: str, *roads: str) -> int:
    ways = ways_of(roads)
    found = read(extract, ways)
    Path(out).write_text(json.dumps(found), encoding="utf-8")
    print(f"{len(found):,} of {len(ways):,} ways found in the extract")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 4:
        raise SystemExit("usage: names.py EXTRACT.osm.pbf OUT.json ROADS.csv [ROADS.csv...]")
    sys.exit(main(*sys.argv[1:]))
