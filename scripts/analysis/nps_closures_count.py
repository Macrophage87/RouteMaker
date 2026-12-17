#!/usr/bin/env python3
"""Count what the National Park Service rule (`pipeline.restricted_areas.nps_closures`; 36 CFR
4.30) would close in an extract, per NPS unit, read only.

    python scripts/analysis/nps_closures_count.py --pbf <DATA_ROOT>/extracts/source.osm.pbf \\
        [--ncr nps-ncr-road-centerlines.geojson] [--live-access live.tsv] [--csv OUT.csv]

Reads the extract's judged ways (`restricted_areas.nps_candidate`: unpaved, or a path, track
or bridleway with no surface), its parks and protected areas, and its route relations
(bicycle and off-road vehicle), as the rebuild does (without the owner's overrides, the curated
grounds' walks, a land manager's listed trails or the area rules that judge a way first, so a
way inside a base or a golf course in a park counts here as the NPS rule's). `--ncr` is the
NPS National Capital Region's road centerlines as fetched (`pipeline.nps_roads`; without it the
OSM tags alone decide, as the rebuild does without `nps-roads.json`). `--live-access` is a TSV
of `osm_way_id<TAB>bike_access_reason` from today's live segment table (blank = open), for the
miles today's map has open that the rule closes. Prints:

- the boundary areas read as NPS units (`restricted_areas.nps_unit`), with their tags, and the
  `boundary=national_park|protected_area` areas whose name sounds like a national park unit but
  that are *not* read as one, to check by hand;
- per unit, the miles judged, closed and open, the open miles by reason (NCR public, NCR bikes,
  tags, route, park table, preserve ORV, cars-open OSM, override), and the miles open on
  today's live map that the rule closes (and judged miles the live map does not hold);
- per unit, the miles v0.43.0 newly closes: a park road whose `bicycle=yes|permissive` no
  longer opens it ("A"), and a way under half inside judged as leading in, an end inside and
  100 m inside ("B"), with each such way; the miles B judges that stay open ("judged by B,
  open"); and the trail miles `bicycle=yes|permissive` still opens, for the owner;
- every Rapidan way in Shenandoah with its status and its farthest point from the gate at
  Skyline Drive, and every closed way named like a trail that must stay open (Towpath, Mount
  Vernon, Rock Creek, Capital Crescent, Shark Valley, Bear Island).

`--csv` writes every judged way in the rebuild's report layout (`nps-closures.csv`).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

import osmium  # noqa: E402

from pipeline import nps_roads, restricted_areas, route_relations  # noqa: E402
from pipeline.extract import read_ways  # noqa: E402
from routemaker.geo import haversine_lonlat  # noqa: E402

MILE_M = 1609.344
# Trails the rule must leave open (the owner's ask): any closed way of theirs is printed.
KEEP_OPEN = (
    "towpath",
    "mount vernon",
    "rock creek",
    "capital crescent",
    "shark valley",
    "bear island",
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
KINDS = [kind for kind, _prefixes in restricted_areas.NPS_OPEN_KINDS]
RAPIDAN_GATE = restricted_areas._RAPIDAN_GATE
RAPIDAN_BOX = (-78.50, 38.45, -78.30, 38.60)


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


def live_access(path: str | None) -> dict[int, bool] | None:
    """Way id -> open on today's live map (blank reason, or an open one)."""
    if not path:
        return None
    from pipeline.climb_layer import open_access_reasons

    opened = set(open_access_reasons())
    out: dict[int, bool] = {}
    for line in Path(path).read_text().splitlines():
        way_id, _tab, reason = line.partition("\t")
        reason = reason.strip()
        out[int(way_id)] = not reason or reason in opened
    return out


def wanted(tags) -> bool:
    name = (tags.get("name") or "").lower()
    return restricted_areas.nps_candidate(tags) or (
        "highway" in tags and ("rapidan" in name or any(w in name for w in KEEP_OPEN))
    )


def v043_change(m, by_id) -> str | None:
    """Why v0.43.0 newly closes a closed way: "B" when under half of it is inside (judged by
    its meters inside, `NPS_INSIDE_MIN_M`), "A" when a park road's `bicycle=yes|permissive`
    opened it before; None otherwise."""
    if not m.closed:
        return None
    if m.share < restricted_areas.INSIDE_FRACTION:
        return "B"
    tags = by_id[m.way_id].tags if m.way_id in by_id else {}
    if (
        tags.get("bicycle") in restricted_areas.NPS_OPEN_BICYCLE
        and tags.get("highway") not in restricted_areas.NPS_TRAIL_HIGHWAY
    ):
        return "A"
    return None


def trail_opened_by_yes(m, by_id) -> bool:
    """A trail (not a cycleway, which opens by its class) opened by its own
    `bicycle=yes|permissive`: what would close if trails followed roads."""
    tags = by_id[m.way_id].tags if m.way_id in by_id else {}
    return (
        m.why == restricted_areas.WHY_NPS_TAGGED_OPEN
        and tags.get("highway") in restricted_areas.NPS_TRAIL_HIGHWAY - {"cycleway"}
        and tags.get("bicycle") in restricted_areas.NPS_OPEN_BICYCLE
        and tags.get("bicycle") not in restricted_areas.NPS_ROAD_OPEN_BICYCLE
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pbf", required=True)
    parser.add_argument("--ncr", help="NCR Road Centerlines GeoJSON as fetched")
    parser.add_argument("--live-access", help="TSV osm_way_id<TAB>bike_access_reason (live)")
    parser.add_argument("--csv")
    args = parser.parse_args()

    units = _Units()
    units.apply_file(args.pbf, locations=True)
    print("NPS units read (boundary areas whose operator/owner names the Service):")
    for osm, name, nps, shown in sorted(units.rows, key=lambda r: r[1]):
        if nps:
            rule = restricted_areas.NPS_PARK_RULES.get(name.lower())
            table = f" [park table: {rule.kind}, {rule.url}, {rule.checked}]" if rule else ""
            print(f"  {osm} {name or '(unnamed)'}: {shown}{table}")
    print("boundary areas named like a park unit but NOT read as NPS (check by hand):")
    for osm, name, nps, shown in sorted(units.rows, key=lambda r: r[1]):
        if not nps and any(word in name.lower() for word in UNIT_WORDS):
            print(f"  {osm} {name}: {shown}")

    ways = read_ways(args.pbf, keep=wanted)
    areas = restricted_areas.restricted_areas(args.pbf)
    routes = route_relations.read_routes(args.pbf)
    roads = nps_roads.NpsRoads()
    if args.ncr:
        roads = nps_roads.from_rows(nps_roads.rows(json.loads(Path(args.ncr).read_text())))
        print(f"NCR road lines read: {len(roads.features)}")
    else:
        print("no --ncr: the OSM tags alone decide whether a road is open to cars")
    judged_ways = [w for w in ways if restricted_areas.nps_candidate(w.tags)]
    ncr = nps_roads.match([(w.osm_id, w.coordinates) for w in judged_ways], roads)
    found = restricted_areas.nps_closures(
        [(w.osm_id, w.tags, w.coordinates) for w in judged_ways],
        areas[restricted_areas.PARK],
        bicycle_routes={w for w, r in routes.items() if r.bicycle_route},
        ncr=ncr,
        orv_routes={w for w, r in routes.items() if r.orv},
        hiking_names={w: r.hiking_names for w, r in routes.items() if r.hiking_names},
    )
    live = live_access(args.live_access)
    by_id = {w.osm_id: w for w in ways}
    result = {m.way_id: m for m in found}

    print(f"judged ways in the extract: {len(judged_ways)}; inside an NPS unit: {len(found)}")
    print(f"NCR matches among judged ways: {Counter(ncr.values())}")
    print()
    print("Per unit, miles (judged = routable ways the rule reads):")
    header = [
        "unit", "judged", "closed", "open", *KINDS, "newly closed", "not in live",
        "closed by A", "closed by B", "judged by B, open", "trail yes/permissive",
    ]  # fmt: skip
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    table: dict[str, Counter] = defaultdict(Counter)
    for m in found:
        row = table[m.installation]
        miles = m.length_m / MILE_M
        row["judged"] += miles
        change = v043_change(m, by_id)
        if change:
            row[f"closed by {change}"] += miles
        if not m.closed and m.share < restricted_areas.INSIDE_FRACTION:
            row["judged by B, open"] += miles
        if not m.closed and trail_opened_by_yes(m, by_id):
            row["trail yes/permissive"] += miles
        if m.closed:
            row["closed"] += miles
            if live is not None:
                if m.way_id not in live:
                    row["not in live"] += miles
                elif live[m.way_id]:
                    row["newly closed"] += miles
        else:
            row["open"] += miles
            row[restricted_areas.nps_open_kind(m.why) or "?"] += miles
    total: Counter = Counter()
    for unit in sorted(table, key=lambda u: (-table[u]["judged"], u)):
        total.update(table[unit])
        cells = [unit] + [f"{table[unit][k]:.1f}" for k in header[1:]]
        print("| " + " | ".join(cells) + " |")
    print("| **all** | " + " | ".join(f"{total[k]:.1f}" for k in header[1:]) + " |")
    if live is None:
        print("(no --live-access: newly closed not counted)")

    def at(way_id: int) -> str:
        pts = by_id[way_id].coordinates if way_id in by_id else []
        if not pts:
            return "?"
        lon, lat = pts[len(pts) // 2]
        return f"{lat:.5f},{lon:.5f}"

    def live_word(way_id: int) -> str:
        if live is None:
            return ""
        return {True: "live: open", False: "live: closed", None: "live: absent"}[live.get(way_id)]

    print()
    print("ways v0.43.0 newly closes (A: bicycle=yes|permissive no longer opens a park road; B:")
    print(f"under half inside, an end and {restricted_areas.NPS_INSIDE_MIN_M:.0f} m inside):")
    changed = [m for m in found if v043_change(m, by_id)]
    for m in sorted(changed, key=lambda m: (m.installation, -m.length_m)):
        print(
            f"  {v043_change(m, by_id)} way {m.way_id} {m.installation}: {m.highway} "
            f"{m.name!r} {m.length_m / MILE_M:.2f} mi, {m.share * m.length_m:.0f} m inside "
            f"(share {m.share:.2f}) at {at(m.way_id)} {m.tags}"
        )
    print()
    print("longest newly closed ways (open on today's map):")
    newly = [m for m in found if m.closed and live is not None and live.get(m.way_id)]
    for m in sorted(newly, key=lambda m: -m.length_m)[:25]:
        print(
            f"  way {m.way_id} {m.installation}: {m.highway} {m.name!r} "
            f"{m.length_m / MILE_M:.2f} mi at {at(m.way_id)} {m.tags}"
        )
    print()
    print("Big Cypress designated ORV trails opened (miles):")
    for kind in ("preserve ORV", "preserve ORV track"):
        orv = [m for m in found if restricted_areas.nps_open_kind(m.why) == kind]
        print(f"  {kind}: {len(orv)} ways, {sum(m.length_m for m in orv) / MILE_M:.1f} mi")
        for m in sorted(orv, key=lambda m: -m.length_m)[:10]:
            print(
                f"    way {m.way_id} {m.highway} {m.name!r} {m.length_m / MILE_M:.2f} mi {m.tags}"
            )
    print()
    print("SFWMD levees opened, by name (miles):")
    levees: Counter = Counter()
    for m in found:
        if restricted_areas.nps_open_kind(m.why) == "SFWMD levee":
            levees[(m.installation, m.name or "(unnamed)")] += m.length_m / MILE_M
    for (unit, name), miles in levees.most_common():
        print(f"  {unit}: {name!r} {miles:.1f} mi")
    print()
    print("Appalachian Trail ways judged (the corridor unit judges only the trail), miles:")
    words = restricted_areas.NPS_TRAIL_CORRIDOR_UNITS["appalachian national scenic trail"]
    names = {w: r.hiking_names for w, r in routes.items() if r.hiking_names}
    trail: Counter = Counter()
    for m in found:
        if restricted_areas.nps_is_corridor_trail(words, m.way_id, {"name": m.name}, names):
            trail[(m.installation, "closed" if m.closed else "open")] += m.length_m / MILE_M
    for (unit, status), miles in sorted(trail.items()):
        print(f"  {unit}: {status} {miles:.1f} mi")
    print(f"  all: {sum(trail.values()):.1f} mi")
    print()
    print("Big Cypress named ways left closed (for the owner to look at):")
    named = Counter()
    count = Counter()
    for m in found:
        if m.installation == "Big Cypress National Preserve" and m.closed and m.name:
            named[(m.name, m.highway)] += m.length_m / MILE_M
            count[(m.name, m.highway)] += 1
    for (name, highway), miles in named.most_common():
        print(f"  {name!r} ({highway}): {count[(name, highway)]} ways, {miles:.1f} mi")
    print()
    print(
        "closed ways named Towpath, Mount Vernon, Rock Creek, Capital Crescent, Shark Valley, "
        "Bear Island (none is the pass):"
    )
    for m in found:
        if m.closed and any(word in m.name.lower() for word in KEEP_OPEN):
            print(
                f"  way {m.way_id} {m.name!r} {m.installation} {m.length_m / MILE_M:.2f} mi "
                f"at {at(m.way_id)} {m.tags} {m.why} {live_word(m.way_id)}"
            )
    print()
    print(f"Rapidan ways in Shenandoah's box (gate at {RAPIDAN_GATE[1]}, {RAPIDAN_GATE[0]}):")
    for way in sorted(ways, key=lambda w: w.osm_id):
        name = (way.tags.get("name") or "").lower()
        if "rapidan" not in name or not way.coordinates:
            continue
        lon, lat = way.coordinates[len(way.coordinates) // 2]
        if not (
            RAPIDAN_BOX[0] <= lon <= RAPIDAN_BOX[2] and RAPIDAN_BOX[1] <= lat <= RAPIDAN_BOX[3]
        ):
            continue
        far = max(haversine_lonlat(p, RAPIDAN_GATE) for p in way.coordinates)
        m = result.get(way.osm_id)
        if m is not None:
            status = f"{m.status}: {m.why}"
        elif not restricted_areas.nps_candidate(way.tags):
            status = "not judged (paved or no surface on a road)"
        elif restricted_areas.track_closed_by_tags(way.tags):
            status = "closed by its own tags (the tag rules'; not this rule's to open)"
        else:
            status = "not in an NPS unit"
        keys = " ".join(
            f"{k}={way.tags[k]}"
            for k in ("highway", "surface", "tracktype", "bicycle", "motor_vehicle")
            if k in way.tags
        )
        print(
            f"  way {way.osm_id} {way.tags.get('name')!r} {keys}; farthest point "
            f"{far / MILE_M:.2f} mi from the gate; {status} {live_word(way.osm_id)}"
        )
    if args.csv:
        Path(args.csv).write_text(restricted_areas.military_report_csv(found, "unit"))
        print(f"wrote {args.csv}")


if __name__ == "__main__":
    main()
