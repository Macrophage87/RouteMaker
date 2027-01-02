#!/usr/bin/env python3
"""Write the ferry crossings on the map, frontend/src/amenity-data/ferries.json (the owner,
2026-12-27: "If there are cross-bay ferries show the trip there").

Every route=ferry way in OpenStreetMap a passenger may take, with an end in a map area, served yet
or not. Left out: private and abandoned ones, those that take no one on foot (rail floats), and
boat tours, which end where they began or say so in their names.
"No bikes" is kept only where OSM says bicycle=no.

Each has what its card says (the owner, 2027-01-01: "click on the track for the ferry and find out
it's landing points as well as it's websites. Also adding that crossing to a route"): `by` (who runs
it), `web`, `ends` (the landings' names, where its name does not say them), `seasonal`, `season`
(its first and last day, "MM-DD", where known: `season_of`; src/core/ferries.py has the planner's
rule), and `cross`:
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
# The seasonal boats' first and last days, or None where their page says only that they are
# seasonal, over what OpenStreetMap says: by the name there, and the operator where two share one.
# Each read 2027-01-02, the last season's or the next one's as given. Weekends only, and the days a
# boat does not run within its season, are not here. Read again each spring.
CT_FERRIES = "https://portal.ct.gov/DOT/Traveler/ferries/"
MARINE = "https://whatsupnewp.com/2026/05/jamestown-newport-ferry-returns-saturday-for-2026-season/"
RIDOT = (
    "https://governor.ri.gov/press-releases/"
    "governor-mckee-rhode-island-department-transportation-kick-2025-providence-newport"
)
VIKING = "https://vikingfleet.com/ferry-service/"
THAMES = "https://thamesriverheritagepark.org/water-taxi/"
FORT_DELAWARE = "https://destateparks.com/History/FortDelaware"
BLOCK_ISLAND = "https://www.blockislandferry.com/wp-content/uploads/2026/04/2026schedule-FINAL.pdf"
WATER_TAXI = "https://www.cityexperiences.com/washington-dc/city-cruises/water-taxi/annual-pass/"
SEASONS: dict[str, tuple[tuple[str, str] | None, str]] = {
    # Vermont and New York
    "Local Motion Bike Ferry (Seasonal)": (
        ("05-22", "10-12"),
        "https://www.localmotion.org/bike_ferry",
    ),
    "Island Runner": (("05-28", "09-06"), "https://vtstateparks.com/burton.html"),
    "Ticonderoga Ferry": (None, "https://forttiferry.com/"),
    "Beaver River Ferry": (("07-03", "10-12"), "https://beaverriver.com/getting-here"),
    "Queen City Bike Ferry (seasonal)": (
        ("05-28", "09-06"),
        "https://buffalowaterfront.com/activities/ferry-boat",
    ),
    "Bemus Point – Stow": (None, "https://tourchautauqua.com/directory/bemus-point-stow-ferry"),
    "Athens - Hudson": (None, "https://riverexplorer.com/hudson/details.php?id=3128"),
    "Patchogue - Watch Hill, Fire Island": (
        ("05-15", "10-15"),
        "https://www.nps.gov/fiis/planyourvisit/directions.htm",
    ),
    "Pier 11 – Governors Island (summer weekends)": (
        None,
        "https://www.ferry.nyc/routes-and-schedules/route/governors-island/",
    ),
    "Montauk, NY – Block Island, RI": (("05-22", "10-12"), VIKING),
    "Montauk, NY-New London, CT": (("05-22", "10-12"), VIKING),
    # Virginia to New Jersey and Pennsylvania
    "Tangier-Onancock Ferry (seasonal)": (("05-01", "09-30"), "https://www.tangierferry.com/"),
    "Potomac Water Taxi": (("03-01", "12-31"), WATER_TAXI),
    "Oxford-Bellevue Ferry": (("04-05", "12-31"), "https://oxfordferry.com/"),
    "Delaware City - Fort Delaware": (("04-24", "09-30"), FORT_DELAWARE),
    "Fort Mott - Fort Delaware": (("04-24", "09-30"), FORT_DELAWARE),
    "Tuckerton Seaport - Beach Haven Ferry": (("07-02", "09-06"), "https://lbiferry.com/"),
    "Philadelphia - Camden": (
        ("05-28", "09-06"),
        "https://www.delawareriverwaterfront.com/who-we-are/waterfront-news/"
        "riverlink-ferry-to-set-sail-on-2024-season",
    ),
    "Millersburg Ferry": (("05-01", "10-31"), "https://www.millersburgferry.org/"),
    "Island Belle": (
        ("05-01", "10-31"),
        "https://www.greaterparkersburg.com/wp-content/uploads/2026/08/Island-Schedule-2026.pdf",
    ),
    # Connecticut and Rhode Island
    "Glastonbury–Rocky Hill Ferry": (("04-01", "11-30"), f"{CT_FERRIES}Rocky-Hill-Ferry"),
    "Chester-Hadlyme Ferry": (("04-01", "11-30"), f"{CT_FERRIES}Chester-Hadlyme-Ferry"),
    "Pleasure Beach Water Taxi Service (weekends only)": (
        None,
        "https://www.bridgeportct.gov/content/341307/341415/342217.aspx",
    ),
    "New London City Pier - Fort Trumbull": (("06-06", "09-06"), THAMES),
    "Thames Street Landing/Fort Griswold - Fort Trumbull": (("06-06", "09-06"), THAMES),
    "New London, CT - Block Island, RI": (None, "https://blockislandchamber.com/ferries"),
    "Point Judith – Block Island Hi-Speed Ferry": (("05-08", "10-12"), BLOCK_ISLAND),
    "Newport - Block Island": (("06-19", "09-07"), BLOCK_ISLAND),
    "Ann Street Pier, Newport - Perrotti Park, Newport": (("05-16", "10-12"), MARINE),
    "Fort Adams, Newport - Ann Street Pier, Newport": (("05-16", "10-12"), MARINE),
    "Jamestown - Rose Island Lighthouse": (("05-16", "10-12"), MARINE),
    "Rose Island Lighthouse - Fort Adams, Newport": (("05-16", "10-12"), MARINE),
    "Providence - Newport": (("06-12", "10-12"), RIDOT),
    "Providence - Bristol": (("06-12", "10-12"), RIDOT),
    "Newport - Bristol": (("06-12", "10-12"), RIDOT),
    "Quonset Point - Oak Bluffs Martha’s Vineyard": (
        None,
        "https://www.fastferry.com/marthas-vineyard-fast-ferry/",
    ),
    # Massachusetts
    "Hyannis - Oak Bluffs, Martha’s Vineyard": (
        ("05-01", "10-31"),
        "https://www.hylinecruises.com/?p=375",
    ),
    "Oak Bluffs - Nantucket Ferry": (
        None,
        "https://hylinecruises.com/wp-content/uploads/2026/07/"
        "Island-Connector-Times-Codes-2026.pdf",
    ),
    "Falmouth – Oak Bluffs": (("05-28", "10-11"), "https://islandqueen.com/schedule/"),
    "Falmouth to Edgartown": (None, "https://falmouthedgartownferry.com/"),
    "Woods Hole - Oak Bluffs Ferry": (None, "https://www.steamshipauthority.com/schedules"),
    "New Bedford - Oak Bluffs": (
        ("04-16", "10-11"),
        "https://seastreak.com/wp-content/uploads/2015/05/"
        "Seastreak-Marthas-Vineyard-Schedule-Board-2026-compressed-1.46-MB.pdf",
    ),
    "East 35th Street, NYC – Oak Bluffs, Martha’s Vineyard, MA": (
        ("05-22", "09-07"),
        "https://seastreak.com/ferry-routes-and-schedules/"
        "between-new-jersey-new-york-city-marthas-vineyard/",
    ),
    "Harwich Port - Nantucket": (("05-28", "10-12"), "https://www.freedomferry.com/"),
    "Menemsha Bike Ferry": (None, "https://gomarthasvineyard.com/tags/taxi"),
    "Boston WTC Pier - Provincetown": (
        ("05-16", "10-17"),
        "https://baystatecruisecompany.com/schedule-fares/",
    ),
    "Boston Long Wharf - Salem": (
        ("05-22", "10-31"),
        "https://www.cityexperiences.com/boston/city-cruises/salem-ferry/",
    ),
    "F5: Lynn Ferry": (None, "https://www.mbta.com/LynnFerry"),
    # Maine
    "Bar Harbor, Maine - Yarmouth, Nova Scotia": (
        ("05-20", "10-13"),
        "https://www.ferries.ca/thecat/",
    ),
    "Bar Harbor - Winter Harbor": (
        None,
        "https://downeastwindjammer.com/2026/02/12/our-wintertime-cranberry-cove-commuter-ferry/",
    ),
    "Cranberry Cove Ferry": (
        ("05-28", "10-01"),
        "https://downeastwindjammer.com/ferries/cranberry-cove/",
    ),
    "Eastport - Lubec": (
        ("06-15", "09-15"),
        "https://downeastwindjammer.com/ferries/eastport-lubec/",
    ),
    "Deer Island - Campobello Ferry (Seasonal)": (
        ("05-11", "11-01"),
        "http://www.eastcoastferriesltd.com/Fares-Schedule.html",
    ),
    "Isle au Haut - Duck Harbor": (
        ("05-22", "10-12"),
        "https://www.isleauhautferryservice.com/schedule",
    ),
    "Boothbay Harbor - Monhegan Island": (None, "https://balmydayscruises.com/monhegan-island/"),
    "Frye Island Ferry": (
        ("04-30", "11-01"),
        "https://www.maine.gov/mdot/transit/docs/lcp/2019/apdx-c/_C-10-FryeIslandFerry.pdf",
    ),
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


MONTHS = dict(
    zip("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), range(1, 13), strict=True)
)
DAYS_IN = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
# "May 01-Oct 31", "Jun-Oct": not "May Mo[-1]-Sep Mo[1]", nor a day alone.
SPAN = re.compile(rf"\b({'|'.join(MONTHS)})(?: (\d\d?))? ?- ?({'|'.join(MONTHS)})(?: (\d\d?))?\b")
SHUT = re.compile(r"^(no|off|closed) ?@|\b(off|closed)$")
CONDITIONAL = ("route:conditional", "access:conditional")


def season_in(text: str) -> tuple[str, str] | None:
    """The first and last day, "MM-DD", of the one season in an opening_hours or a conditional
    value; None where it says none this reads, or runs all year."""
    year = [(m, d) for m, days in enumerate(DAYS_IN, 1) for d in range(1, days + 1)]
    runs: set = set()
    shut: set = set()
    for rule in text.split(";"):
        for m1, d1, m2, d2 in SPAN.findall(rule):
            first = (MONTHS[m1], int(d1 or 1))
            last = (MONTHS[m2], int(d2 or DAYS_IN[MONTHS[m2] - 1]))
            inside = {
                day
                for day in year
                if (first <= day <= last if first <= last else day >= first or day <= last)
            }
            if SHUT.search(rule.strip()):
                shut |= inside
            else:
                runs |= inside
    open_ = [day in (runs or set(year)) - shut for day in year]
    starts = [i for i, now in enumerate(open_) if now and not open_[i - 1]]
    ends = [i for i, now in enumerate(open_) if now and not open_[(i + 1) % len(year)]]
    if len(starts) != 1:  # all year, or two seasons
        return None
    return tuple("{:02}-{:02}".format(*year[i]) for i in (starts[0], ends[0]))


def season_of(tags: dict[str, str]) -> tuple[bool, tuple[str, str] | None]:
    """(whether the ferry is seasonal, its first and last day where known)."""
    name = tags.get("name") or ""
    for key in (name, tags.get("operator") or ""):
        if key in SEASONS:
            return True, SEASONS[key][0]
    said = season_in(tags.get("opening_hours") or "")
    for key in CONDITIONAL:
        said = said or season_in(tags.get(key) or "")
    named = re.search(r"\bseasonal\b|\(summer", name, re.IGNORECASE)
    return bool(said or named or tags.get("seasonal", "no") != "no"), said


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
    seasonal, season = season_of(tags)
    if seasonal:
        properties["seasonal"] = True
    if season:
        properties["season"] = list(season)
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
