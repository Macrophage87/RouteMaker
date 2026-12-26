#!/usr/bin/env python3
"""Build ghost-bikes.json again from OpenStreetMap's ghost bikes of today and the hand list.

    python3 scripts/refresh_ghost_bikes.py [--write]

For the monthly check, and after a change to ghost-bikes-found.json, without an extract
(docs/OPERATIONS.md, "Ghost bikes: a new area, and the monthly check"). It asks the Overpass API
(network, no key) for every ghost bike in the map areas the list names in `searched`, applies
scripts/build_places.py's rules, and prints what came, went and changed. Without --write it changes
nothing. A map rebuild builds the same file from its extract (scripts/refresh_places.py), and also
leaves out any inside an airport, military site or prison, which this can't see.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_places
import build_water_restrooms as water
import ghost_bikes
from build_land_managers import _overpass

OUT = build_places.OUT.with_name(build_places.GHOST_BIKES_NAME)
AS_OF = OUT.with_name("as-of.json")
README = OUT.with_name("README.md")
# An answer with under this share of the mapped ghost bikes we had is taken for a cut-off one:
# scripts/refresh_places.py's own mark. Our default, unmeasured.
KEEP_SHARE = 0.8


def query(boxes) -> str:
    """Every element build_places.is_ghost_bike takes, in one box round the areas' (one box is
    answered in seconds); `bikes_of` leaves out those between them."""
    wests, souths, easts, norths = zip(*boxes, strict=True)
    box = f"{min(souths)},{min(wests)},{max(norths)},{max(easts)}"
    asks = "".join(f'nwr["{k}"="ghost_bike"];' for k in ("memorial", "memorial:type", "historic"))
    return f"[out:json][timeout:120][bbox:{box}];({asks});out center tags;"


def bikes_of(elements: list[dict]) -> list[build_places.GhostBike]:
    found = []
    for e in elements:
        at = e.get("center", e)
        osm = f"{e['type'][0]}{e['id']}"
        if bike := build_places.ghost_bike(osm, e.get("tags", {}), at["lon"], at["lat"]):
            found.append(bike)
    return found


def changes(old: list[dict], new: list[dict]) -> list[str]:
    was, now = ({p["id"]: p for p in points} for points in (old, new))
    said = lambda p: f"{p['id']} {p.get('n', '(no name)')} at {p['y']}, {p['x']}"  # noqa: E731
    return (
        [f"new: {said(now[i])}" for i in now if i not in was]
        + [f"gone: {said(was[i])}" for i in was if i not in now]
        + [f"changed: {said(now[i])}" for i in now if i in was and now[i] != was[i]]
    )


def main(argv: list[str] | None = None, ask=_overpass) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="write the file, as-of and README row")
    args = parser.parse_args(argv)
    os.environ["RM_COVERAGE_AREAS"] = ",".join(ghost_bikes.searched())
    bikes = bikes_of(ask(query(water.coverage_boxes())))
    old = json.loads(OUT.read_text(encoding="utf-8"))["points"]
    mapped = [p for p in old if not p["id"].startswith("ghost-")]
    if len(bikes) < KEEP_SHARE * len(mapped):
        print(f"REFUSED: {len(bikes)} ghost bikes answered, {len(mapped)} in the file")
        return 1
    doc = build_places.ghost_bikes_document(bikes, ghost_bikes.load())
    print("\n".join(changes(old, doc["points"])) or "no change")
    print(f"{len(doc['points'])} ghost bikes, {len(bikes)} of them in OpenStreetMap")
    if not args.write:
        return 0
    size = build_places.write_document(doc, OUT)
    today = dt.date.today().isoformat()
    as_of = AS_OF.read_text(encoding="utf-8")
    AS_OF.write_text(re.sub(r'("ghost-bikes": ")[\d-]+', rf"\g<1>{today}", as_of), encoding="utf-8")
    sha = hashlib.sha256(OUT.read_bytes()).hexdigest()
    row = f"| ghost-bikes.json ({today}, Overpass) | {len(doc['points'])} | {size:,} | `{sha}` |"
    readme = README.read_text(encoding="utf-8")
    README.write_text(re.sub(r"\| ghost-bikes\.json \(.*", row, readme), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
