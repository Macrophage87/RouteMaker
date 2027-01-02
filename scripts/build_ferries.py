#!/usr/bin/env python3
"""Write the ferry crossings on the map, frontend/src/amenity-data/ferries.json (the owner,
2026-12-27: "If there are cross-bay ferries show the trip there").

Every route=ferry way in OpenStreetMap a passenger may take, with an end in a map area, served yet
or not. Left out: private and abandoned ones, those that take no one on foot (rail floats), and
boat tours, which end where they began or say so in their names.
"No bikes" is kept only where OSM says bicycle=no.

Each has what its card says (the owner, 2027-01-01: "click on the track for the ferry and find out
it's landing points as well as it's websites. Also adding that crossing to a route"): `by` (who runs
it), `web`, `ends` (the landings' names, where its name does not say them), `seasonal`, and `cross`:
a landing, a point on the line and the other landing, to put in a route. `cross` is left out where
routes do not take the ferry (lua/routemaker_remap.lua closes_unclear_ferry).

    PYTHONPATH=src python3 scripts/build_ferries.py --pbf <extract.osm.pbf>
    python3 scripts/build_ferries.py --overpass <saved answer.json> [--overpass ...]

The Overpass question, one box at a time, is `way["route"="ferry"](south,west,north,east); out geom
tags;`. Run it after a map rebuild that adds an area (docs/OPERATIONS.md, "Adding an area").
Needs shapely; --pbf needs osmium too.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_campsites import every_box  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "frontend/src/amenity-data/ferries.json"
CLOSED = {"no", "private", "residents", "permit", "military", "customers"}
# Our defaults: the line to about 20 m, and the zoom each length (km) shows from, so a bay crossing
# shows on the whole bay and a harbor's many short ones wait until there is room.
SIMPLIFY_DEG = 0.0002
ZOOM_FROM_KM = ((10, 7), (4, 9), (0, 11))
# OSM tags none of these apart from a ferry anyone may take, only names them so. The emergency one
# (Stumpy Point to Rodanthe) runs only while North Carolina's Highway 12 is cut.
NOT_A_FERRY = re.compile(
    r"cruise|airboat|\btours?\b|\((private|inactive)\)|emergency", re.IGNORECASE
)
# A line whose ends are this near is a tour, not a crossing.
TOUR_ENDS_KM = 0.05

# Where OpenStreetMap is behind (checked 2027-01-01): the company's name there is its old one, the
# site it names is gone, and the boats stop in winter.
CORRECTED = {
    "Potomac Riverboat Company": {
        "operator": "Potomac Water Taxi",
        "website": "https://citycruises.com/washington-dc/water-taxis",
        "seasonal": "yes",
    }
}
# The operators' own sites, for a ferry OpenStreetMap gives none (each opened 2027-01-01).
SITES = {
    "CAT": "https://www.catchacat.org/getting-around/savannah-belles-ferry/",
    "Delaware River and Bay Authority": "https://www.cmlf.com/",
    "Downeast Windjammer Cruise Lines, LLC": "https://downeastwindjammer.com/",
    "Hardy Boat Cruises": "https://hardyboat.com/",
    "Hornblower Cruises": "https://www.ferry.nyc/",
    "Isle of Shoals Steamship Company": "https://islesofshoals.com/",
    "Liberty Landing Ferry": "https://www.libertylandingcityferry.com/",
    "MBTA": "https://www.mbta.com/schedules/ferry",
    "Monhegan Boat Line": "https://monheganboat.com/",
    "NY Waterway": "https://www.nywaterway.com/",
    "North Carolina Department of Transportation": "https://www.ncdot.gov/travel-maps/ferry-tickets-services/",
    "Seastreak": "https://seastreak.com/",
    "State of Delaware": "https://deldot.gov/Programs/woodland_ferry/",
    "Statue City Cruises": "https://statuecitycruises.com/",
    "The South Ferry Company, Inc.": "https://www.southferry.com/",
    "Virginia Department of Transportation": "https://www.vdot.virginia.gov/about/our-system/ferries/",
}
# As the map build reads them (lua/routemaker_remap.lua FERRY_MOTOR_KEYS and the rest).
GRANTED = {"yes", "designated", "permissive"}
BIKES = GRANTED | {"dismount"}
MOTOR_KEYS = ("motor_vehicle", "motorcar", "hgv", "motorcycle")
ROAD_CLASSES = {
    *("motorway", "trunk", "primary", "secondary", "tertiary"),
    *("unclassified", "residential", "service", "living_street"),
}
# How far from every other ferry a crossing's own point needs to be (our default): past this,
# farther is no better, and the one nearest the middle is taken.
CLEAR_KM = 0.3
# A piece this small a part of its ferry, and this near one of its docks, is a lane there (our
# defaults).
LANE_PART = 0.25
LANE_KM = 1.0

Line = list[tuple[float, float]]


def carries_people(tags: dict[str, str]) -> bool:
    return (
        tags.get("route") == "ferry"
        and tags.get("foot") != "no"
        and tags.get("access") not in CLOSED
        and tags.get("abandoned") != "yes"
        and not NOT_A_FERRY.search(tags.get("name") or "")
    )


def crosses(line: Line) -> bool:
    return len(line) > 1 and km([line[0], line[-1]]) > TOUR_ENDS_KM


def km(line: Line) -> float:
    total = 0.0
    for (x1, y1), (x2, y2) in zip(line, line[1:], strict=False):
        total += math.hypot((x2 - x1) * math.cos(math.radians((y1 + y2) / 2)), y2 - y1) * 111.32
    return total


def takes_bikes(tags: dict[str, str]) -> bool:
    """Whether routes may ride it: its bicycle tag says so, or it carries cars and has none."""
    if "bicycle" in tags:
        return tags["bicycle"] in BIKES
    return tags.get("ferry") in ROAD_CLASSES or any(tags.get(k) in GRANTED for k in MOTOR_KEYS)


def landings(tags: dict[str, str]) -> list[str]:
    """The two landings' names, where OSM has them and the ferry's own name does not say both."""
    ends = [" ".join((tags.get(key) or "").split()) for key in ("from", "to")]
    name = (tags.get("name") or "").casefold()
    if not all(ends) or ends[0] == ends[1] or all(e.casefold() in name for e in ends):
        return []
    return ends


def website(tags: dict[str, str]) -> str:
    url = tags.get("website") or tags.get("contact:website") or tags.get("url") or ""
    url = url.split(";")[0].strip()
    if url and "://" not in url:
        url = f"https://{url}"
    if re.match(r"https?://[^\s/]+\.", url):
        return url
    return SITES.get(tags.get("operator", ""), "")


def joined(ways: dict[int, tuple[dict[str, str], Line]]) -> dict[int, tuple[Line, int]]:
    """Each way's crossing, as its two landings and the way its middle is on. OSM cuts some ferries
    into pieces of one name (Jamestown-Scotland's lanes at each dock): those are one crossing, from
    one far end to the other."""
    at: dict[tuple, list[int]] = defaultdict(list)
    for way, (tags, line) in ways.items():
        for end in {line[0], line[-1]}:
            at[(tags.get("name") or way, end)].append(way)
    out: dict[int, tuple[Line, int]] = {}
    for first in ways:
        if first in out:
            continue
        pieces, ask = {first}, [first]
        while ask:
            tags, line = ways[ask.pop()]
            for end in (line[0], line[-1]):
                more = set(at.get((tags.get("name"), end), ())) - pieces
                pieces |= more
                ask += more
        longest = max(pieces, key=lambda way: km(ways[way][1]))
        own = ways[longest][1]
        ends = {e for w in pieces for e in (ways[w][1][0], ways[w][1][-1])}
        loose = [e for e in ends if len(at[(ways[first][0].get("name"), e)]) == 1]
        far = max(combinations(sorted(loose), 2), key=lambda p: km(list(p)), default=None)
        # Two docks side by side at one end, or a loop, are no whole crossing: each piece is.
        whole = len(pieces) > 1 and far and km(list(far)) > km([own[0], own[-1]])
        for way in pieces:
            line = ways[way][1]
            out[way] = (list(far), longest) if whole else ([line[0], line[-1]], way)
    return out


def lanes(ways: dict[int, tuple[dict[str, str], Line]]) -> dict[int, int]:
    """Each short piece by a dock of a longer ferry of its name, with that ferry: OSM leaves some
    lanes apart from the crossing, and with fewer tags (Cape May-Lewes)."""
    out = {}
    for way, (tags, line) in ways.items():
        name, by = tags.get("name"), tags.get("operator")
        longer = [
            other
            for other, (its, track) in ways.items()
            if name
            and its.get("name") == name
            and (not by or its.get("operator") == by)
            and km(track) * LANE_PART > km(line)
            and min(km([e, d]) for e in (line[0], line[-1]) for d in (track[0], track[-1]))
            < LANE_KM
        ]
        if longer:
            out[way] = max(longer, key=lambda other: km(ways[other][1]))
    return out


def own_point(line: Line, others: list[Line]) -> tuple[float, float]:
    """A point on the middle half of the line, clear of the other ferries: a route asked through it
    takes this ferry, not one that runs beside it (the water taxis from Alexandria)."""
    from shapely import STRtree
    from shapely.geometry import LineString, Point

    east = math.cos(math.radians(line[0][1]))
    flat = [LineString([(x * east, y) for x, y in other]) for other in others]
    tree, track = STRtree(flat), LineString([(x * east, y) for x, y in line])
    best, found = (-1.0, 0.0), line[0]
    for step in range(25, 76):
        point: Point = track.interpolate(step / 100, normalized=True)
        near = tree.query_nearest(point, return_distance=True)[1] if flat else []
        clear = min(near[0] * 111.32 if len(near) else CLEAR_KM, CLEAR_KM)
        rank = (round(clear, 3), -abs(step - 50))
        if rank > best or step == 25:
            best, found = rank, (point.x / east, point.y)
    return found


def feature(tags: dict[str, str], line: Line, cross: Line | None = None) -> dict:
    from shapely.geometry import LineString

    drawn = LineString(line).simplify(SIMPLIFY_DEG)
    long = km(line)
    properties = {"zoom": next(z for least, z in ZOOM_FROM_KM if long >= least)}
    if name := (tags.get("name") or "").strip():
        properties["name"] = name
    if tags.get("bicycle") == "no":
        properties["no_bikes"] = True
    if by := (tags.get("operator") or "").split(";")[0].strip():
        properties["by"] = by
    if web := website(tags):
        properties["web"] = web
    if ends := landings(tags):
        properties["ends"] = ends
    if tags.get("seasonal", "no") != "no" or "seasonal" in name.casefold():
        properties["seasonal"] = True
    if cross and takes_bikes(tags):
        properties["cross"] = [[round(x, 5), round(y, 5)] for x, y in cross]
    return {
        "type": "Feature",
        "properties": properties,
        "geometry": {
            "type": "LineString",
            "coordinates": [[round(x, 4), round(y, 4)] for x, y in drawn.coords],
        },
    }


def build(ways: dict[int, tuple[dict[str, str], Line]], boxes) -> dict:
    def held(point) -> bool:
        return any(w <= point[0] <= e and s <= point[1] <= n for w, s, e, n in boxes)

    kept = {
        way: ({**tags, **CORRECTED.get(tags.get("operator", ""), {})}, line)
        for way, (tags, line) in sorted(ways.items())
        if carries_people(tags) and crosses(line) and (held(line[0]) or held(line[-1]))
    }
    of = lanes(kept)
    kept = {way: (kept[of.get(way, way)][0], line) for way, (_, line) in kept.items()}
    whole = joined(kept)
    whole |= {way: whole[ferry] for way, ferry in of.items()}

    def cross(way: int) -> Line:
        (a, b), middle = whole[way]
        others = [line for other, (_, line) in kept.items() if whole[other][1] != middle]
        return [a, own_point(kept[middle][1], others), b]

    features = [
        feature(tags, line, cross(way) if takes_bikes(tags) else None)
        for way, (tags, line) in kept.items()
    ]
    return {"type": "FeatureCollection", "features": features}


def from_overpass(paths: list[Path]) -> dict[int, tuple[dict[str, str], Line]]:
    """A timed-out question answers with a "remark" and no ways: it stops the build."""
    found = {}
    for path in paths:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("remark"):
            raise ValueError(f"{path}: the answer is not whole: {doc['remark'][:120]}")
        for way in doc["elements"]:
            if way["type"] == "way":
                found[way["id"]] = (way["tags"], [(p["lon"], p["lat"]) for p in way["geometry"]])
    return found


def from_extract(path: Path) -> dict[int, tuple[dict[str, str], Line]]:
    import osmium

    found = {}
    ways = osmium.FileProcessor(str(path)).with_locations()
    for way in ways.with_filter(osmium.filter.TagFilter(("route", "ferry"))):
        if way.is_way():
            line = [(n.lon, n.lat) for n in way.nodes if n.location.valid()]
            found[way.id] = ({t.k: t.v for t in way.tags}, line)
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    read = parser.add_mutually_exclusive_group(required=True)
    read.add_argument("--pbf", type=Path)
    read.add_argument("--overpass", type=Path, action="append")
    args = parser.parse_args()
    ways = from_extract(args.pbf) if args.pbf else from_overpass(args.overpass)
    doc = build(ways, every_box())
    if not doc["features"]:
        raise SystemExit("no ferries found; nothing written")
    OUT.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False) + "\n", "utf-8")
    print(f"{len(doc['features'])} ferries of {len(ways)} read, {OUT.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
