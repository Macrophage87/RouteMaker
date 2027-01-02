#!/usr/bin/env python3
"""Measure a climb for frontend/src/climb-data/event-climbs.json: a road closed to bicycles
except at its events, which `manage.py build_climbs` therefore never finds.

    PYTHONPATH=src python3 scripts/build_event_climb.py WAYS.json ELEVATION_DIR WAY_ID... \\
        --name NAME

WAYS.json is Overpass's `out tags geom;` for the ways, named foot to summit. ELEVATION_DIR holds
the map build's HGT tiles (N44/N44W072.hgt). The figures are the Climbs layer's own
(`pipeline.climb_layer`). Prints the entry and its heights, one every 30 m; the dates and the link
are added by hand (docs/OPERATIONS.md, "Climbs open only at events").
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from pipeline import climb_layer as cl


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("ways", type=Path)
    parser.add_argument("elevation", type=Path)
    parser.add_argument("way_ids", type=int, nargs="+")
    parser.add_argument("--name", required=True)
    args = parser.parse_args()

    elements = {e["id"]: e for e in json.loads(args.ways.read_text())["elements"]}
    segments = []
    for way in args.way_ids:
        element = elements[way]
        tags = element["tags"]
        segments.append(
            cl.SegmentLine(
                key=(way, 0),
                coords=tuple((p["lon"], p["lat"]) for p in element["geometry"]),
                oneway=tags.get("oneway") == "yes",
                name=args.name,
                structure="bridge" in tags or "tunnel" in tags,
            )
        )
    ground = cl.HgtElevation(args.elevation)
    # Joined as named, not by `cl.strokes`: a bend where two ways meet can be sharper than it joins.
    stroke = cl.Stroke()
    for i, segment in enumerate(segments):
        coords = segment.coords
        after = segments[i + 1].coords if i + 1 < len(segments) else None
        forward = (
            coords[0] == stroke.coords[-1] if stroke.coords else coords[-1] in (after or coords)
        )
        ordered = coords if forward else coords[::-1]
        if stroke.coords and ordered[0] != stroke.coords[-1]:
            raise SystemExit(f"way {segment.key[0]} does not start where the one before it ends")
        for point in ordered if not stroke.coords else ordered[1:]:
            if stroke.coords:
                stroke.edge_part.append(i)
            stroke.coords.append(point)
        stroke.parts.append((i, forward))
    found = cl.climbs_on_stroke(stroke, segments, ground)
    if len(found) != 1:
        raise SystemExit(f"{len(found)} climbs on it, not one")
    entry = found[0].entry()
    ridden = cl.Stroke(
        parts=[(0, True)],
        coords=found[0].line,
        edge_part=[0] * (len(found[0].line) - 1),
    )
    heights = [s.elevation for s in cl.sample(ridden, ground)]
    print(json.dumps({"climb": entry, "heights": [round(h, 1) for h in heights]}))


if __name__ == "__main__":
    main()
