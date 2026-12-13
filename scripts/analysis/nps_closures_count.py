#!/usr/bin/env python3
"""Count what the National Park Service rule (`pipeline.restricted_areas.nps_closures`; 36 CFR
4.30) would close in an extract, per NPS unit, read only.

    python scripts/analysis/nps_closures_count.py --pbf <DATA_ROOT>/extracts/source.osm.pbf \\
        [--csv OUT.csv]

Reads the extract's unpaved and trail-class ways, its parks and protected areas, and its route
relations, as the rebuild does (without the owner's overrides, the curated grounds' walks, a
land manager's listed trails or the area rules that judge a way first, so a way inside a base
or a golf course in a park counts here as the NPS rule's). Prints:

- the boundary areas read as NPS units (`restricted_areas.nps_unit`), with their tags, and the
  `boundary=national_park|protected_area` areas whose name sounds like a national park unit but
  that are *not* read as one (no `operator`/`owner` naming the Service), to check by hand;
- per unit, the ways and miles closed and left open;
- the ways and miles by reason, and the longest closed ways;
- the trails the rule must keep open (the C&O Canal towpath, the Mount Vernon Trail, the Rock
  Creek Trail, the Capital Crescent Trail) where any of their ways would close, and every
  Rapidan Fire Road way with its status.

`--csv` writes every judged way in the rebuild's report layout (`nps-closures.csv`).
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

import osmium  # noqa: E402

from pipeline import restricted_areas, route_relations  # noqa: E402
from pipeline.extract import read_ways  # noqa: E402

MILE_M = 1609.344
# Trails the rule must leave open (the owner's ask): any closed way of theirs is printed.
KEEP_OPEN = (
    "towpath",
    "mount vernon trail",
    "rock creek trail",
    "capital crescent",
)
# Words in a protected area's name that suggest a National Park System unit.
UNIT_WORDS = (
    "national park",
    "national historical park",
    "national historic site",
    "national battlefield",
    "national military park",
    "national memorial",
    "national seashore",
    "national preserve",
    "national recreation area",
    "memorial parkway",
    "rock creek park",
    "catoctin mountain park",
    "prince william forest park",
    "greenbelt park",
    "wolf trap",
)


class _Units(osmium.SimpleHandler):
    """Every park or protected boundary area's id, name and the tags the NPS test reads."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[tuple[str, str, bool, str]] = []

    def area(self, a) -> None:  # noqa: N802 - osmium's callback name
        if a.tags.get("boundary") not in restricted_areas.PARK_BOUNDARY:
            return
        tags = {t.k: t.v for t in a.tags}
        osm = f"{'w' if a.from_way() else 'r'}{a.orig_id()}"
        shown = " ".join(
            f"{k}={tags[k]}"
            for k in ("boundary", "operator", "owner", "operator:wikidata", "protect_class")
            if k in tags
        )
        self.rows.append((osm, tags.get("name") or "", restricted_areas.nps_unit(tags), shown))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pbf", required=True)
    parser.add_argument("--csv")
    args = parser.parse_args()

    units = _Units()
    units.apply_file(args.pbf, locations=True)
    print("NPS units read (boundary areas whose operator/owner names the Service):")
    for osm, name, nps, shown in sorted(units.rows, key=lambda r: r[1]):
        if nps:
            print(f"  {osm} {name or '(unnamed)'}: {shown}")
    print("boundary areas named like a park unit but NOT read as NPS (check by hand):")
    for osm, name, nps, shown in sorted(units.rows, key=lambda r: r[1]):
        if not nps and any(word in name.lower() for word in UNIT_WORDS):
            print(f"  {osm} {name}: {shown}")

    ways = read_ways(args.pbf, keep=restricted_areas.nps_candidate)
    areas = restricted_areas.restricted_areas(args.pbf)
    routes = route_relations.read_routes(args.pbf)
    found = restricted_areas.nps_closures(
        [(w.osm_id, w.tags, w.coordinates) for w in ways],
        areas[restricted_areas.PARK],
        bicycle_routes={w for w, r in routes.items() if r.bicycle_route},
    )
    coords = {w.osm_id: w.coordinates for w in ways}

    print(f"candidate ways (unpaved or trail-class): {len(ways)}; inside an NPS unit: {len(found)}")
    print("per unit: closed / left open")
    for unit, closed_n, closed_mi, open_n, open_mi in restricted_areas.nps_summary(found):
        print(
            f"  {unit}: {closed_n} ways closed ({closed_mi:.1f} mi), "
            f"{open_n} left open ({open_mi:.1f} mi)"
        )
    by_why: Counter = Counter()
    metres: Counter = Counter()
    for m in found:
        by_why[m.why] += 1
        metres[m.why] += m.length_m
    print("by reason:")
    for why, n in by_why.most_common():
        print(f"  {why}: {n} ways, {metres[why] / MILE_M:.1f} mi")

    def at(way_id: int) -> str:
        pts = coords.get(way_id) or []
        if not pts:
            return "?"
        lon, lat = pts[len(pts) // 2]
        return f"{lat:.5f},{lon:.5f}"

    print("longest closed ways:")
    for m in sorted((m for m in found if m.closed), key=lambda m: -m.length_m)[:25]:
        print(
            f"  way {m.way_id} {m.installation}: {m.highway} {m.name!r} "
            f"{m.length_m / MILE_M:.2f} mi at {at(m.way_id)} {m.tags}"
        )
    print("trails to keep open: any closed way of theirs (none is the pass):")
    for m in found:
        if m.closed and any(word in m.name.lower() for word in KEEP_OPEN):
            print(f"  way {m.way_id} {m.name!r} {m.installation} at {at(m.way_id)} {m.tags}")
    print("Rapidan Fire Road (open only where OSM tags it for bicycles):")
    for m in found:
        if "rapidan" in m.name.lower():
            print(f"  way {m.way_id} {m.status}: {m.why} {m.tags}")
    if args.csv:
        Path(args.csv).write_text(restricted_areas.military_report_csv(found, "unit"))
        print(f"wrote {args.csv}")


if __name__ == "__main__":
    main()
