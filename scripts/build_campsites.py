#!/usr/bin/env python3
"""Write the campsites for the map's Campsites layer (frontend/src/lib/campsites.ts).

The owner, 2026-12-23: "campsites should be indexed and they tend to be more spur of a moment for
instance I would ride on the C&O and camp when I feel tired. Maybe have campsites as a layer in
our maps, typically off by default. Summarize them as either hiker-biker, paid, requires
reservation, amentities, etc."

Three sources, merged into one point per campsite. Where two differ on a fact the managing agency
wins: the first here that states it is kept, and a fact none states stays unknown.

1. `agency-campsites.json`, a hand list of what the National Park Service and the Great Allegheny
   Passage Conservancy say of the campsites along the C&O Canal Towpath and the Great Allegheny
   Passage, each with its page and the day it was read.
2. `ridb-campsites.json`, the federal campgrounds of Recreation.gov (RIDB), cut from its bulk
   export by --ridb or --fetch-ridb (below). "Data Source: Recreation.gov".
3. OpenStreetMap, from the project's own extract: tourism=camp_site, and tourism=caravan_site with
   tents=yes (<https://wiki.openstreetmap.org/wiki/Tag:tourism%3Dcamp_site>).

What is left out of OpenStreetMap's: access=private, no or anything else but yes, public,
permissive, designated, customers or permit (unclear access is closed); reservation=members_only;
the scouts' own camps (scout=yes, or by name, operator or website) and staff areas; informal=yes
(nobody's official site); tents=no; an RV park or a cabin camp by name with no tents=yes; a pitch
(tourism=camp_pitch, camp_site=camp_pitch), and one mapped as a campsite of its own: a numbered or
nameless one within PITCH_M of a named campsite; closed, disused and abandoned ones; and those
inside airports, military sites and prisons (the water layer's rule and code).

What is left out of Recreation.gov's "Campground" type: picnic pavilions and other day-use places
(no site in its Campsites table is TypeOfUse Overnight), and places with only cabins, RV, boat-in
or horse sites, or with only sites held back by the managers (MANAGEMENT). A campground it
lists with no sites at all (first come, not booked there) is kept when its name says it is one.

The kind ("k"), one of five:
- "h" hiker-biker: the agency's page calls it that, or its name does;
- "r" reservation required, whatever else it is: nothing to count on when tired;
- "f" free (fee=no) and not known to need a reservation;
- "p" paid and first come: a fee, and no reservations taken;
- "u" details unknown: the sources do not say enough for one of the above. A place that takes
  reservations but does not say they are required is here, with what is known of it kept.

Recreation.gov states facts mostly in prose. Only plain statements are read: "first-come,
first-served basis only", "No first-come", "advance reservation only", "$20 per night", and the
amenities its campsites list; bookable online is "takes reservations", never "required".

The files ridb-campsites.json and agency-campsites.json hold every area's sites; the written
campsites.json holds those in the map's areas (RM_COVERAGE_AREAS, as the other places files).

Run from the repository root with the development venv (scripts/refresh_places.py runs it after
each map rebuild):

    .venv311/bin/python scripts/build_campsites.py --pbf <DATA_ROOT>/extracts/source.osm.pbf

--fetch-ridb downloads Recreation.gov's export again (about 250 MB, no key), or --ridb <zip>
reads a copy; without either the committed cut is used. --overpass <json> (repeatable) reads saved
Overpass answers in place of an extract (`out center tags`, one box each), where no extract can
be had; those have no secured areas to leave out.
"""

from __future__ import annotations

import argparse
import csv
import html
import io
import json
import re
import shutil
import sys
import tempfile
import unicodedata
import urllib.request
import zipfile
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, fields, replace
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_places as places  # noqa: E402  (the extract's reader, and which access is open)
import build_water_restrooms as water  # noqa: E402  (shared box, text and secured-area rules)

REPO = Path(__file__).resolve().parents[1]
AMENITY = REPO / "frontend" / "src" / "amenity-data"
OUT = AMENITY / "campsites.json"
AGENCY = AMENITY / "agency-campsites.json"
RIDB = AMENITY / "ridb-campsites.json"
RIDB_URL = "https://ridb.recreation.gov/downloads/RIDBFullExport_V1_CSV.zip"
SOURCE = "OpenStreetMap contributors, ODbL 1.0"
ALSO = (
    "Data Source: Recreation.gov; National Park Service and Great Allegheny Passage "
    "Conservancy pages (agency-campsites.json)"
)

KINDS = {
    "h": "hiker-biker",
    "f": "free",
    "p": "paid, first come",
    "r": "reservation required",
    "u": "details unknown",
}
# How far apart two records of one campsite may be, by how alike their names are. Our defaults,
# unmeasured: a campground's point is its gate in one source and its middle in another.
SAME_NAME_M = 3_000.0
LIKE_NAME_M = 800.0
NO_NAME_M = 250.0
# This close, two sources' records are one campsite whatever they call it.
SAME_SPOT_M = 60.0
# A numbered or nameless campsite this close to a named one is one of its pitches.
PITCH_M = 400.0
# Two OpenStreetMap elements of one name this close are one campsite mapped twice.
OSM_TWICE_M = 500.0

HIKER_BIKER = re.compile(
    r"\b(hiker|hike)[\s/&-]*(and )?bik|\bbik(e|er|ers|ing)[\s-](in|camp)", re.I
)
NO_TENTS = re.compile(r"\bRV\b|\bcabins?\b", re.I)
SCOUTS = re.compile(r"\bscouts?\b|bsa\b|\bBCMSR\b|heart of virginia council", re.I)
STAFF = re.compile(r"\bstaff\b", re.I)
A_PITCH = re.compile(r"^((camp ?)?site|pitch|tent( pad)?|#|no\.?)?\s*#?\s*(\d+[a-z]?|[a-z])$", re.I)
# Words that say "campsite" and not which one, left out when names are compared.
PLAIN_WORDS = frozenset(
    "a and the at in of campground campgrounds campsite campsites camp camping camps hiker hikers "
    "hike biker bikers bike biking hbo overnight primitive backcountry recreation recreational "
    "area rec family site sites tent tents park shelter".split()
)
# Whole answers, or left unknown.
YES = frozenset({"yes", "hot", "cold"})


@dataclass(frozen=True)
class Camp:
    """A campsite as one source, or all of them, has it. None is "not stated"."""

    id: str
    name: str | None = None
    lon: float | None = None
    lat: float | None = None
    hiker_biker: bool | None = None
    fee: str | None = None  # "y", "n"
    # "y" required, "a" taken (not known to be required), "n" none: first come.
    reservation: str | None = None
    water: str | None = None  # "p" drinking water, "t" treat it first, "n" none
    # "c" off mid-November to mid-April (the C&O Canal's), "s" in season only.
    water_season: str | None = None
    toilets: str | None = None  # "y", "n"
    showers: str | None = None  # "y", "n"
    group: bool | None = None  # groups only
    permit: bool | None = None
    nights: int | None = None  # the most nights a stay, where that is one or two
    mile: float | None = None  # the trail's mile, from the agency's page
    hours: str | None = None
    website: str | None = None
    # The point is a rounded one, up to a mile off.
    approx: bool | None = None
    # Which sources it comes from: "a" the agency's page, "r" Recreation.gov, "o" OpenStreetMap.
    by: str = ""


def kind_of(c: Camp) -> str:
    if c.reservation == "y":
        return "r"
    if c.hiker_biker:
        return "h"
    if c.fee == "n":
        return "f"
    if c.fee == "y" and c.reservation == "n":
        return "p"
    return "u"


def name_key(name: str | None) -> str:
    """What tells one campsite's name from another's: "Fifteen Mile Creek Campsite" and
    "Fifteenmile Creek Campground" are both "fifteenmilecreek"; "" for a name with nothing
    of its own ("Campground")."""
    plain = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    plain = re.sub(r"\([^)]*\)", " ", plain).replace("'", "")
    words = re.findall(r"[a-z0-9]+", plain)
    return "".join(w for w in words if w not in PLAIN_WORDS)


def same_place(a: Camp, b: Camp, same_name_m: float = SAME_NAME_M) -> float | None:
    """How far apart two records are when they are one campsite, else None."""
    apart = water._metres(a.lon, a.lat, b.lon, b.lat)
    ka, kb = name_key(a.name), name_key(b.name)
    if ka and ka == kb:
        return apart if apart <= same_name_m else None
    if ka and kb:
        short, long = sorted((ka, kb), key=len)
        alike = len(short) >= 5 and short in long and bool(a.group) == bool(b.group)
        return apart if alike and apart <= LIKE_NAME_M else None
    return apart if apart <= NO_NAME_M else None


def laid_over(first: Camp, then: Camp) -> Camp:
    """`first`, with what it does not state taken from `then`."""
    fill = {
        f.name: getattr(then, f.name)
        for f in fields(Camp)
        if f.name not in ("id", "by") and getattr(first, f.name) is None
    }
    # A season is the season of the same source's water.
    if first.water is not None:
        fill.pop("water_season", None)
    # OpenStreetMap maps the place itself; an agency's point may be its gate, or a rounded one.
    if "o" in then.by and "o" not in first.by:
        fill |= {"id": then.id, "lon": then.lon, "lat": then.lat, "approx": None}
    by = first.by + "".join(b for b in then.by if b not in first.by)
    return replace(first, **fill, by=by)


# --- OpenStreetMap ------------------------------------------------------------------------


def is_campsite(tags) -> bool:
    kind = tags.get("tourism")
    return kind == "camp_site" or (kind == "caravan_site" and tags.get("tents") == "yes")


def from_osm(osm: str, tags: dict[str, str], lon: float, lat: float) -> Camp | None:
    """The campsite an OpenStreetMap element maps, or None when a rider cannot pitch there."""
    name = water._text(tags.get("name"))
    if name and len(name) < 2:  # a stray letter, not a name
        name = None
    whose = " ".join(tags.get(k, "") for k in ("name", "operator", "website"))
    permit = tags.get("access") == "permit"
    if (
        not is_campsite(tags)
        or tags.get("scout") == "yes"
        or SCOUTS.search(whose)
        or STAFF.search(name or "")
        or tags.get("informal") == "yes"
        or tags.get("camp_site") == "camp_pitch"
        or tags.get("tents") == "no"
        or tags.get("reservation") == "members_only"
        or tags.get("opening_hours", "").strip().lower() in ("closed", "off")
        or not places.is_open_to_public({**tags, "access": "yes"} if permit else tags)
        or (tags.get("tents") != "yes" and NO_TENTS.search(name or ""))
    ):
        return None

    def yes_no(value: str | None) -> str | None:
        return "y" if value in YES else "n" if value == "no" else None

    drinking = tags.get("drinking_water")
    booking = {"required": "y", "yes": "a", "recommended": "a", "no": "n"}
    return Camp(
        id=osm,
        name=name,
        lon=round(lon, 5),
        lat=round(lat, 5),
        hiker_biker=True if HIKER_BIKER.search(name or "") else None,
        fee=yes_no(tags.get("fee")),
        reservation=booking.get(tags.get("reservation", "")),
        water={"yes": "p", "no": "n", "untreated": "t"}.get(drinking or ""),
        toilets=yes_no(tags.get("toilets")),
        showers=yes_no(tags.get("shower")),
        group=True if tags.get("group_only") == "yes" else None,
        permit=True if permit else None,
        hours=water._text(tags.get("opening_hours")),
        website=water.website_of(tags),
        by="o",
    )


def from_overpass(paths: Iterable[Path]) -> list[water.Element]:
    """The elements of saved Overpass answers, once each. A timed-out query answers with a
    "remark" and no elements, which is not "no campsites here": it stops the build."""
    found: dict[str, water.Element] = {}
    for path in paths:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("remark"):
            raise ValueError(f"{path}: the answer is not whole: {doc['remark'][:120]}")
        for e in doc["elements"]:
            at = e.get("center", e)
            if e.get("tags") and "lon" in at:
                osm = f"{e['type'][0]}{e['id']}"
                found[osm] = water.Element(osm, e["tags"], at["lon"], at["lat"])
    return list(found.values())


def without_pitches(camps: list[Camp]) -> list[Camp]:
    """The campsites, less the single pitches mapped as campsites inside a named one."""
    named = [c for c in camps if c.name and not A_PITCH.match(c.name)]
    return named + [
        c
        for c in camps
        if (not c.name or A_PITCH.match(c.name))
        and not any(water._metres(c.lon, c.lat, n.lon, n.lat) <= PITCH_M for n in named)
    ]


def _known(c: Camp) -> int:
    return sum(getattr(c, f.name) is not None for f in fields(Camp))


def osm_once(camps: list[Camp]) -> list[Camp]:
    """One campsite for one mapped twice (a node in its area): the one with more facts, filled in
    from the other."""
    kept: list[Camp] = []
    for c in sorted(camps, key=lambda c: (-_known(c), c.id)):
        key = name_key(c.name)
        twin = next(
            (
                i
                for i, k in enumerate(kept)
                if key and key == name_key(k.name) and same_place(k, c, OSM_TWICE_M) is not None
            ),
            None,
        )
        if twin is None:
            kept.append(c)
        else:
            kept[twin] = laid_over(kept[twin], c)
    return kept


# --- Recreation.gov -----------------------------------------------------------------------

# The site types a rider with a tent can use.
TENT_TYPES = re.compile(r"^(GROUP )?(STANDARD|TENT ONLY|WALK TO|HIKE TO)\b|^SHELTER\b", re.I)
CAMP_NAME = re.compile(r"\bcamp(ground|site|ing)?s?\b", re.I)
NOT_CAMP_NAME = re.compile(
    r"\bRV\b|picnic|pavilion|\bshelter|ranger|permit|\bhorse\b|boat[- ]in|cabin|day use|visitor",
    re.I,
)
FIRST_COME_ONLY = re.compile(
    r"available on a first[- ]come,? first[- ]served?d? basis only|"
    r"\bis a first[- ]come,? first[- ]serve|no fee or reservation required",
    re.I,
)
BOOK_FIRST = re.compile(
    r"\bno first[- ]come|\b(by|advance) reservations? only|100% reserv|"
    r"\breservations? (is|are) required",
    re.I,
)
NO_FEE = re.compile(r"\bno fee\b", re.I)
A_FEE = re.compile(
    r"\$\d[\d.]*\s*(/|per|a)?\s*(night|site)|\$\d[\d.]* (basic )?camping fee|"
    r"purchase and claim a site",
    re.I,
)
MAX_ZIP_MEMBER = 400_000_000
TABLES = ("Facilities", "Campsites", "CampsiteAttributes", "Links")


def plain_text(value: str | None) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value or "")).split())


def https_only(url: str | None) -> str | None:
    """The address if it is a plain https one; the export is other people's text."""
    url = (url or "").strip()
    if len(url) > water.MAX_URL or re.search(r"[\s<>\"'\\]", url):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    return url if parts.scheme == "https" and parts.hostname and "@" not in parts.netloc else None


def tidy_name(name: str) -> str | None:
    """ "SENECA SHADOWS" as "Seneca Shadows", and "CRANESNEST CAMPGROUND (VA)" without its state."""
    name = re.sub(r"\s*\((?:[A-Z]{2}|HBO)\)", "", plain_text(name))
    if name.isupper():
        name = re.sub(r"[A-Za-z][A-Za-z']*", lambda m: m[0].capitalize(), name)
    return water._text(name)


def _rounded(lon: float, lat: float) -> bool:
    """A point given in whole minutes: up to a mile (1.6 km) off."""
    return all(abs(v * 60 - round(v * 60)) < 2e-3 for v in (lon, lat))


def _amenities(names: set[str]) -> dict[str, str]:
    """The facts a campground's listed amenities state; one not listed is not stated."""
    found: dict[str, str] = {}
    drinking = {n for n in names if "DRINKING WATER" in n}
    seasonal = {"DRINKING WATER (PEAK SEASON)", "WATER (SEASONAL)"}
    if drinking:
        found["water"] = "p"
        if names & seasonal and "DRINKING WATER (HAND PUMP)" not in names:
            found["water_season"] = "s"
    elif "NON-POTABLE WATER" in names:
        found["water"] = "t"
    if any("TOILETS" in n for n in names):
        found["toilets"] = "y"
    if any("SHOWERS" in n for n in names):
        found["showers"] = "y"
    return found


def ridb_camps(tables: dict[str, Iterable[dict[str, str]]], boxes) -> list[Camp]:
    """Recreation.gov's campgrounds in `boxes` where a rider can pitch a tent."""
    facilities: dict[str, dict[str, str]] = {}
    for row in tables["Facilities"]:
        if row["FacilityTypeDescription"] != "Campground" or row["Enabled"] != "true":
            continue
        try:
            lon, lat = float(row["FacilityLongitude"]), float(row["FacilityLatitude"])
        except ValueError:
            continue
        if any(w <= lon <= e and s <= lat <= n for w, s, e, n in boxes):
            facilities[row["FacilityID"]] = row
    types: dict[str, set[tuple[str, bool]]] = {k: set() for k in facilities}
    site_of: dict[str, str] = {}
    for row in tables["Campsites"]:
        if row["FacilityID"] in facilities:
            site_of[row["CampsiteID"]] = row["FacilityID"]
            types[row["FacilityID"]].add((row["CampsiteType"], row["TypeOfUse"] == "Overnight"))
    amenities: dict[str, set[str]] = {k: set() for k in facilities}
    for row in tables["CampsiteAttributes"]:
        # An amenity's value is its own name in words ("SHOWERS": "Showers"); others ("Shower/Bath
        # Type") are left alone.
        at = site_of.get(row["EntityID"])
        if at and row["AttributeName"].isupper() and row["AttributeValue"].strip():
            amenities[at].add(row["AttributeName"])
    pages: dict[str, str] = {}
    for row in tables["Links"]:
        if row["EntityID"] in facilities and row["LinkType"] == "Official Web Site":
            if url := https_only(row["URL"]):
                pages.setdefault(row["EntityID"], url)

    found = []
    for fid, row in facilities.items():
        name = tidy_name(row["FacilityName"])
        overnight = {t for t, night in types[fid] if night and TENT_TYPES.search(t)}
        listed = CAMP_NAME.search(name or "") and not NOT_CAMP_NAME.search(name or "")
        if not name or (types[fid] and not overnight) or (not types[fid] and not listed):
            continue
        bookable = row["Reservable"] == "true"
        words = plain_text(row["FacilityDescription"] + " " + row["FacilityUseFeeDescription"])
        reservation = "a" if bookable else None
        if FIRST_COME_ONLY.search(words):
            reservation = "n"
        elif BOOK_FIRST.search(words):
            reservation = "y"
        lon, lat = float(row["FacilityLongitude"]), float(row["FacilityLatitude"])
        found.append(
            Camp(
                id=f"rg{int(fid)}",
                name=name,
                lon=round(lon, 5),
                lat=round(lat, 5),
                hiker_biker=True if HIKER_BIKER.search(name) else None,
                fee="n" if NO_FEE.search(words) else "y" if A_FEE.search(words) else None,
                reservation=reservation,
                group=True if overnight and all(t.startswith("GROUP") for t in overnight) else None,
                website=f"https://www.recreation.gov/camping/campgrounds/{int(fid)}"
                if bookable
                else https_only(row["FacilityReservationURL"]) or pages.get(fid),
                approx=True if _rounded(lon, lat) else None,
                by="r",
                **_amenities(amenities[fid]),
            )
        )
    # The same campground listed twice, bookable and not: the bookable one first.
    once: list[Camp] = []
    for c in sorted(found, key=lambda c: (c.reservation is None, int(c.id[2:]))):
        twin = next(
            (
                i
                for i, k in enumerate(once)
                if name_key(k.name) == name_key(c.name) and same_place(k, c) is not None
            ),
            None,
        )
        if twin is None:
            once.append(c)
        else:
            once[twin] = laid_over(once[twin], c)
    return sorted(once, key=lambda c: int(c.id[2:]))


def every_box() -> list[tuple[float, float, float, float]]:
    """Every area's boxes, served yet or not, so the cut is good when one is turned on."""
    areas = (REPO / "src" / "config" / "areas").glob("*.json")
    joined = water.joined_boxes(sorted(p.stem for p in areas))
    return [water.COVERAGE_BBOX, water.SOUTHWEST_FLORIDA_BBOX, *joined]


def read_ridb(path: Path) -> tuple[list[Camp], str]:
    """The campgrounds in Recreation.gov's export, and the export's day."""
    csv.field_size_limit(10_000_000)
    with zipfile.ZipFile(path) as z:
        members = {t: z.getinfo(f"{t}_API_v1.csv") for t in TABLES}
        for m in members.values():
            if m.file_size > MAX_ZIP_MEMBER:
                raise ValueError(f"{m.filename}: {m.file_size:,} bytes is more than expected")

        def rows(member):
            with z.open(member) as f:
                yield from csv.DictReader(io.TextIOWrapper(f, "utf-8-sig", newline=""))

        camps = ridb_camps({t: rows(m) for t, m in members.items()}, every_box())
        day = "{:04d}-{:02d}-{:02d}".format(*members["Facilities"].date_time[:3])
    return camps, day


def fetch_ridb(to: Path) -> None:
    ask = urllib.request.Request(RIDB_URL, headers={"User-Agent": "campsite-data-build/1.0"})
    with urllib.request.urlopen(ask, timeout=120) as answer, to.open("wb") as out:
        shutil.copyfileobj(answer, out)


def write_ridb(camps: list[Camp], day: str, out: Path) -> None:
    rows = []
    for c in camps:
        row = {f.name: v for f in fields(Camp) if (v := getattr(c, f.name)) is not None}
        del row["by"]
        rows.append(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
    head = json.dumps({"source": "Data Source: Recreation.gov", "url": RIDB_URL, "export": day})
    out.write_text(
        head[:-1] + ', "campgrounds": [\n' + ",\n".join(rows) + "\n]}\n", encoding="utf-8"
    )


def load_ridb(path: Path) -> list[Camp]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    return [Camp(**row, by="r") for row in doc["campgrounds"]]


# --- The agencies' pages --------------------------------------------------------------------

_ANSWERS = {
    "fee": {"yes": "y", "no": "n"},
    "reservation": {"required": "y", "no": "n"},
    "water": {"potable": "p", "treat": "t", "no": "n"},
    "water_season": {"canal": "c", "seasonal": "s"},
    "toilets": {"yes": "y", "no": "n"},
    "showers": {"yes": "y", "no": "n"},
}


def load_agency(path: Path) -> list[tuple[Camp, str | None]]:
    """The hand list's campsites, checked, each with the Recreation.gov id it is placed by. One
    with no place of its own has none yet (lon and lat None)."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    for key, page in doc["pages"].items():
        if https_only(page.get("url")) is None or not page.get("read") or not page.get("publisher"):
            raise ValueError(f"page {key}: needs an https url, a publisher and the day it was read")
    found: list[tuple[Camp, str | None]] = []
    seen: set[str] = set()
    for s in doc["sites"]:
        if not s.get("id") or s["id"] in seen or not s.get("name"):
            raise ValueError(f"a site needs a name and an id of its own: {s!r}")
        seen.add(s["id"])
        try:
            facts = {k: words[s[k]] for k, words in _ANSWERS.items() if k in s}
        except KeyError as wrong:
            raise ValueError(f"{s['id']}: {wrong} is not an answer the list uses") from None
        camp = Camp(
            id=s["id"],
            name=s["name"],
            lon=s.get("lon"),
            lat=s.get("lat"),
            hiker_biker=s.get("hiker_biker"),
            group=s.get("group"),
            nights=s.get("nights"),
            mile=s.get("mile"),
            website=doc["pages"][s["page"]]["url"],
            by="a",
            **facts,
        )
        found.append((camp, s.get("ridb")))
    return found


# --- Together -----------------------------------------------------------------------------


def _absorb(camp: Camp, others: list[Camp]) -> tuple[Camp, list[Camp]]:
    """`camp` with every record of the same campsite in `others` under it, and the rest."""
    near = []
    for o in others:
        apart = water._metres(camp.lon, camp.lat, o.lon, o.lat)
        if apart <= SAME_SPOT_M or same_place(camp, o) is not None:
            near.append((apart, o))
    # The same name first, then the nearest.
    near.sort(key=lambda n: (name_key(n[1].name) != name_key(camp.name), n[0]))
    for _, o in near:
        camp = laid_over(camp, o)
    taken = {id(o) for _, o in near}
    return camp, [o for o in others if id(o) not in taken]


def together(
    agency: list[tuple[Camp, str | None]], ridb: list[Camp], osm: list[Camp]
) -> tuple[list[Camp], list[str]]:
    """One record per campsite, and the agency list's sites that no source places."""
    osm = without_pitches(osm_once(osm))
    out: list[Camp] = []
    unplaced: list[str] = []
    by_id = {c.id: c for c in ridb}
    for camp, fid in agency:
        booked = by_id.pop(f"rg{fid}", None) if fid else None
        if booked:
            camp = laid_over(camp, booked)
        if camp.lon is None:
            # No point of its own: only the one campsite mapped by this very name.
            named = [o for o in osm if name_key(o.name) == name_key(camp.name)]
            if len(named) != 1:
                unplaced.append(camp.name)
                continue
            camp = laid_over(camp, named[0])
            osm = [o for o in osm if o is not named[0]]
        else:
            camp, osm = _absorb(camp, osm)
        out.append(camp)
    for camp in by_id.values():
        camp, osm = _absorb(camp, osm)
        out.append(camp)
    return out + osm, unplaced


def document(camps: list[Camp]) -> dict:
    """The file the front end reads: short keys, absent facts left out."""
    points = []
    for c in sorted(camps, key=lambda c: (c.id[0], [int(n) for n in re.findall(r"\d+", c.id)])):
        d = {"id": c.id, "x": c.lon, "y": c.lat, "k": kind_of(c)}
        d |= {
            key: value
            for key, value in (
                ("n", c.name),
                ("hb", 1 if c.hiker_biker else None),
                ("fee", c.fee),
                ("r", c.reservation),
                ("w", c.water),
                ("ws", c.water_season),
                ("t", c.toilets),
                ("s", c.showers),
                ("g", 1 if c.group else None),
                ("pm", 1 if c.permit else None),
                ("nt", c.nights),
                ("mi", c.mile),
                ("h", c.hours),
                ("web", c.website),
                ("ap", 1 if c.approx else None),
                ("by", c.by),
            )
            if value is not None
        }
        points.append(d)
    return {"source": SOURCE, "also": ALSO, "points": points}


def write_document(doc: dict, out: Path) -> int:
    """Write the file, one campsite per line; its size in bytes."""
    lines = [json.dumps(p, ensure_ascii=False, separators=(",", ":")) for p in doc["points"]]
    head = json.dumps({"source": doc["source"], "also": doc["also"]}, separators=(",", ":"))
    text = head[:-1] + ',"points":[\n' + ",\n".join(lines) + ("\n" if lines else "") + "]}\n"
    out.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    osm_from = parser.add_mutually_exclusive_group(required=True)
    osm_from.add_argument("--pbf", type=Path, help="<DATA_ROOT>/extracts/source.osm.pbf")
    osm_from.add_argument(
        "--overpass", type=Path, action="append", help="a saved Overpass answer (repeatable)"
    )
    ridb_from = parser.add_mutually_exclusive_group()
    ridb_from.add_argument("--ridb", type=Path, help="a copy of Recreation.gov's bulk export")
    ridb_from.add_argument(
        "--fetch-ridb", action="store_true", help="download the export again (about 250 MB)"
    )
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)

    if args.fetch_ridb:
        with tempfile.TemporaryDirectory() as tmp:
            fetch_ridb(Path(tmp) / "ridb.zip")
            write_ridb(*read_ridb(Path(tmp) / "ridb.zip"), RIDB)
    elif args.ridb:
        write_ridb(*read_ridb(args.ridb), RIDB)

    if args.pbf:
        elements, secured = places.read_elements(args.pbf, is_campsite)
    else:
        elements, secured = from_overpass(args.overpass), []
    kept, left_out = water.leave_out_secured(elements, secured)
    osm = [c for e in kept if (c := from_osm(e.osm, e.tags, e.lon, e.lat))]
    ridb = load_ridb(RIDB)
    booked = [water.Element(c.id, {}, c.lon, c.lat) for c in ridb]
    open_ids = {e.osm for e in water.leave_out_secured(booked, secured)[0]}
    ridb = [c for c in ridb if c.id in open_ids]

    camps, unplaced = together(load_agency(AGENCY), ridb, osm)
    camps = [c for c in camps if water.in_coverage(c.lon, c.lat)]
    size = write_document(document(camps), args.out)
    by = Counter(kind_of(c) for c in camps)
    print(f"{len(camps)} campsites ({', '.join(f'{w} {by[k]}' for k, w in KINDS.items())})")
    print(f"no fee stated: {sum(c.fee is None for c in camps)}; "
          f"no water stated: {sum(c.water is None for c in camps)}")  # fmt: skip
    lo = ", ".join(f"{k} {n}" for k, n in sorted(left_out.items())) or "none"
    print(f"left out inside airports, military sites and prisons: {sum(left_out.values())} ({lo})")
    if unplaced:
        print(f"agency sites no source places, left off the map: {', '.join(unplaced)}")
    print(f"{args.out}: {size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
