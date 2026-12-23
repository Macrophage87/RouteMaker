#!/usr/bin/env python3
"""Write the campsites for the map's Campsites layer (frontend/src/lib/campsites.ts).

The owner, 2026-12-23: "campsites should be indexed and they tend to be more spur of a moment for
instance I would ride on the C&O and camp when I feel tired. Maybe have campsites as a layer in
our maps, typically off by default. Summarize them as either hiker-biker, paid, requires
reservation, amentities, etc."

Three sources, merged into one point per campsite. Where two differ on a fact the managing agency
wins: the first here that states it is kept, and a fact none states stays unknown.

1. `agency-campsites.json`, a hand list of what the managing agencies' own pages say: the
   campsites along the C&O Canal Towpath, the Great Allegheny Passage and the Montour Trail, and
   a few others, each with its page and the day it was read.
2. `ridb-campsites.json`, the federal campgrounds of Recreation.gov (RIDB), cut from its bulk
   export by --ridb or --fetch-ridb (below). "Data Source: Recreation.gov".
3. OpenStreetMap, from the project's own extract: tourism=camp_site, and tourism=caravan_site with
   tents=yes (<https://wiki.openstreetmap.org/wiki/Tag:tourism%3Dcamp_site>).

A tired rider arrives at dusk trusting the card, so a claim needs a source and a doubtful pin is
left out: fewer campsites that hold beat many that may not.

What is left out of OpenStreetMap's: access=private, no or anything else but yes, public,
permissive, designated, customers or permit (unclear access is closed); reservation=members_only;
scout, church, summer and members' camps (by tag, name, operator or website), whatever lies in
their mapped grounds or by one of them, and naturists' (nudism other than no); staff and horse
camps; places reached by boat; informal=yes (nobody's official site); tents=no; an RV park or a
cabin camp by name with no tents=yes; a whole park or forest mapped as one campsite; a single
pitch, tagged or by name ("Site G1"); closed, disused and abandoned ones; and those inside
airports, military sites and prisons (the water layer's rule and code). A campsite only
OpenStreetMap has must also be one somebody answers for (`_stated`): a public or trail operator,
a named one inside public land, a stated fee, access, tents or reservation, or a website where the
name says campground. A nameless one needs the public operator, and one for groups only as well.
Nor may it be one reached only on foot along the Appalachian Trail (`by_the_trail_only`), where
bicycles are not allowed: the trail's compendium authorizes them on no trail, "None at this time"
(<https://www.nps.gov/appa/learn/management/compendium.htm>, read 2026-12-23).

What is left out of Recreation.gov's "Campground" type: picnic pavilions and other day-use places
(no site in its Campsites table is TypeOfUse Overnight), places with only cabins, RV, boat-in
or horse sites, or with only sites held back by the managers (MANAGEMENT), and those it says are
not public, take no tents or are dormitories (NOT_FOR_TENTS; kept in the cut as "left_out", so
OpenStreetMap's pins of them go too). A campground it lists with no sites at all (first come, not
booked there) is kept when its name says it is one. The hand list's "leave_out" does the same for
places an agency's page rules out.

The kind ("k"), one of five:
- "h" hiker-biker: the agency's page calls it that, or its name does;
- "r" reservation required, whatever else it is: nothing to count on when tired;
- "f" free (fee=no) and not known to need a reservation;
- "p" paid and first come: a fee, and no reservations taken;
- "u" details unknown: the sources do not say enough for one of the above. A place that takes
  reservations but does not say they are required is here, with what is known of it kept.

Facts read with care:
- free: OpenStreetMap's fee=no counts only with an operator or a website to check it against, and
  never where a permit is needed;
- drinking water, from OpenStreetMap alone, counts only with an operator or a website too, and at
  a backcountry site is "treat it";
- "reservation required" from any source beats Recreation.gov's "takes reservations", which is
  only that it is booked there;
- groups only: not where Recreation.gov lists ordinary tent sites;
- opening_hours: a season of whole months and days (`season_of`), never office hours.

Recreation.gov states facts mostly in prose. Only plain statements are read: "first-come,
first-served basis only", "No first-come", "advance reservation only", "$20 per night", "No fresh
water is available" (`says_no_water`, which beats a listed amenity), and the amenities its
campsites list; bookable online is "takes reservations", never "required".

The files ridb-campsites.json and agency-campsites.json hold every area's sites; the written
campsites.json holds those in the map's areas (RM_COVERAGE_AREAS, as the other places files).

Run from the repository root with the development venv (scripts/refresh_places.py runs it after
each map rebuild):

    .venv311/bin/python scripts/build_campsites.py --pbf <DATA_ROOT>/extracts/source.osm.pbf

--fetch-ridb downloads Recreation.gov's export again (about 250 MB, no key), or --ridb <zip>
reads a copy; without either the committed cut is used. --overpass <json> (repeatable) reads saved
Overpass answers in place of an extract (`out center tags`, one box each), where no extract can
be had; those have no secured areas or grounds to leave out, and no ways, so the Appalachian
Trail's shelters stay in.
"""

from __future__ import annotations

import argparse
import csv
import difflib
import html
import io
import json
import math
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
from itertools import pairwise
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
    "Data Source: Recreation.gov; National Park Service, Great Allegheny Passage Conservancy, "
    "Montour Trail Council and Maryland DNR pages (agency-campsites.json)"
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
# One campground's loops and group areas, mapped apart (the same page or the same "X - " name).
PART_M = 800.0
# A campsite this close to a scout, church or members' camp is one of its own.
GROUNDS_M = 800.0
# A campsite this close to the Appalachian Trail is on it, unless a road or a trail open to bikes
# comes within REACHED_M. Our defaults, set from the extract of 2026-12-23: the trail's shelters
# are up to 400 m off it and 240 m or more from a road, the campgrounds by it within 60 m of one.
ON_THE_AT_M = 800.0
REACHED_M = 150.0
# A new cut of Recreation.gov with fewer than this share of the last one's campgrounds is refused.
SHRINK = 0.8

HIKER_BIKER = re.compile(
    r"\b(hiker|hike)[\s/&-]*(and )?bik|\bbik(e|er|ers|ing)[\s-](in|camp)", re.I
)
NO_TENTS = re.compile(r"\bRV\b|\bcabins?\b", re.I)
SCOUTS = re.compile(r"\bscouts?\b|bsa\b|\bBCMSR\b|heart of virginia council", re.I)
STAFF = re.compile(r"\bstaff\b", re.I)
HORSES = re.compile(r"\b(horses?|equestrian)\b", re.I)
# Whose camp it is, by name, operator or website: not the public's.
MEMBERS = re.compile(
    r"\b(bible|church|christian|ministr(y|ies)|missionary|(arch)?diocese|methodist|presbyterian|"
    r"baptist|episcopal|lutheran|retreat cent(er|re)|and ?retreats?\b|ymca|ywca|4-?h\b|"
    r"easter ?seals|summer[ -]camps?|for children|(owners?'?|sports?m[ae]n'?s?|members'?) "
    r"(association|club))",
    re.I,
)
NO_PUBLIC = re.compile(
    r"no public access|private (park|property)|no overnight camping|guided retreats", re.I
)
BY_BOAT = re.compile(
    r"\b(paddle|canoe|kayak|boat)[ -]?(in|only|camp(s|ing|sites?)?|to)\b|"
    r"chickee|chickadee|\bwater trail\b",
    re.I,
)
# Land and trails open to the public, by who runs them or what they are called.
PUBLIC = re.compile(
    r"\bnational (park|forest|preserve|seashore|recreation area|wildlife refuge)|park service|"
    r"forest service|\busfs\b|\bfdacs\b|natural resources|department of|\bstate (park|forest)|"
    r"\bcounty\b|\bparks\b|\bpark (authority|district)|recreation (&|and) parks|"
    r"water management district|corps of engineers|conservancy|land (&|and) water trust|"
    r"\btrail (club|council|conservancy|association)",
    re.I,
)
PUBLIC_LAND = re.compile(
    r"\b(national|state|county|regional) (historical )?(park|forest|preserve|seashore|"
    r"recreation area|reserve|natural area)|wildlife management area",
    re.I,
)
ON_A_TRAIL = re.compile(r"\btrail (-|–|head|camp|shelter)", re.I)
A_CAMPGROUND = re.compile(r"camp(ground|sites?\b|ing\b|[ -]resort)|\bRV\b|\bKOA\b|jellystone", re.I)
GROUPS = re.compile(r"\byouth (group|camp)|\bgroup (camp|tent|site)|\borganized group", re.I)
A_PITCH = re.compile(
    r"^((camp ?)?(ground )?site|pitch|tent( pad)?|group (camping area|(camp)?site)|#|no\.?)?"
    r"\s*#?\s*-?\s*([a-z]{0,2}-?\d+[a-z]?|[a-z])$|^group (camp)?site$",
    re.I,
)
A_LOOP = re.compile(r"\s+-\s+[^-]*\b(loop|campground)$|\s+(small|large) group campground$", re.I)
BOOKED_AT = re.compile(r"recreation\.gov/camping/campgrounds/(\d+)", re.I)
# Words that say "campsite" and not which one, left out when names are compared.
PLAIN_WORDS = frozenset(
    "a and the at in of campground campgrounds campsite campsites camp camping camps hiker hikers "
    "hike biker bikers bike biking hbo overnight primitive backcountry recreation recreational "
    "area rec family site sites tent tents park shelter".split()
)
THE_AT = re.compile(r"^Appalachian (National Scenic )?Trail\b", re.I)
# Ways a bicycle may use only where OpenStreetMap says so, and ways no one rides.
ON_FOOT = frozenset("path footway steps pedestrian bridleway track corridor platform".split())
NOT_RIDDEN = frozenset(
    "motorway motorway_link raceway construction proposed abandoned razed".split()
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
    # An OpenStreetMap one's Recreation.gov id, from its website; and whether it says enough of
    # itself to stand alone (`_stated`). Neither is written.
    booked_as: str | None = None
    stated: bool | None = None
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


def _own_words(name: str | None) -> list[str]:
    plain = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    plain = re.sub(r"\([^)]*\)", " ", plain).replace("'", "")
    return [w for w in re.findall(r"[a-z0-9]+", plain) if w not in PLAIN_WORDS]


def name_words(name: str | None) -> frozenset[str]:
    return frozenset(_own_words(name))


def name_key(name: str | None) -> str:
    """What tells one campsite's name from another's: "Fifteen Mile Creek Campsite" and
    "Fifteenmile Creek Campground" are both "fifteenmilecreek"; "" for a name with nothing
    of its own ("Campground")."""
    return "".join(_own_words(name))


def same_place(a: Camp, b: Camp, same_name_m: float = SAME_NAME_M) -> float | None:
    """How far apart two records are when they are one campsite, else None."""
    apart = water._metres(a.lon, a.lat, b.lon, b.lat)
    ka, kb = name_key(a.name), name_key(b.name)
    if ka and ka == kb:
        return apart if apart <= same_name_m else None
    if ka and kb:
        wa, wb = name_words(a.name), name_words(b.name)
        short, long = sorted((ka, kb), key=len)
        # A name inside the other; its words in any order ("Boggs Campsite, Montour Trail",
        # "Montour Trail - Boggs Trailhead Campsite"); spelled a letter apart ("Mathews",
        # "Matthews Arm"); or the same long start ("W.P. Franklin N", "W.P. Franklin Lock and Dam
        # Campground").
        alike = (
            (len(short) >= 5 and short in long)
            or (min(len(wa), len(wb)) >= 2 and (wa <= wb or wb <= wa))
            or difflib.SequenceMatcher(None, short, long).ratio() >= 0.92
            or (len(short) >= 10 and short[:10] == long[:10])
        ) and bool(a.group) == bool(b.group)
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
    # Required, from any source, beats "booked there", which does not say whether it is.
    if first.reservation == "a" and then.reservation == "y":
        fill["reservation"] = "y"
    # A permit has its own fee: OpenStreetMap's fee=no does not speak of it.
    if (first.permit or then.permit) and then.by == "o" and fill.get("fee") == "n":
        fill["fee"] = None
    # OpenStreetMap maps the place itself; an agency's point may be its gate, or a rounded one.
    if "o" in then.by and "o" not in first.by:
        fill |= {"id": then.id, "lon": then.lon, "lat": then.lat, "approx": None}
    by = first.by + "".join(b for b in then.by if b not in first.by)
    return replace(first, **fill, by=by)


# --- OpenStreetMap ------------------------------------------------------------------------


def is_campsite(tags) -> bool:
    kind = tags.get("tourism")
    return kind == "camp_site" or (kind == "caravan_site" and tags.get("tents") == "yes")


def _whose(tags) -> str:
    """Whose place it is, for the rules on names; apostrophes made plain."""
    said = (tags.get(k, "") for k in ("name", "operator", "website"))
    return " ".join(said).replace("’", "'")


def not_the_publics(tags) -> bool:
    """A scout, church, summer or members' camp, a naturists' one, or a place that says it is
    private."""
    whose = _whose(tags)
    said = " ".join(tags.get(k, "") for k in ("description", "note", "fixme"))
    return bool(
        tags.get("scout") == "yes"
        or tags.get("nudism", "no") != "no"
        or tags.get("reservation") == "members_only"
        or tags.get("leisure") == "summer_camp"
        or tags.get("amenity") in ("events_venue", "place_of_worship", "monastery")
        or tags.get("landuse") == "religious"
        or tags.get("operator:type") == "religious"
        or SCOUTS.search(whose)
        or MEMBERS.search(whose)
        or NO_PUBLIC.search(said)
    )


def by_the_public(tags) -> bool:
    """Run by a public body or a trail's club: its operator, or a .gov page."""
    host = urlsplit(water.website_of(tags) or "").hostname or ""
    return (
        tags.get("operator:type") in ("public", "government")
        or bool(PUBLIC.search(tags.get("operator", "")))
        or host.endswith(".gov")
    )


def _stated(tags, name: str | None, in_public_land: bool) -> bool:
    """Whether a campsite only OpenStreetMap has is one somebody answers for (the docstring)."""
    if by_the_public(tags):
        return True
    if not name or tags.get("group_only") == "yes" or GROUPS.search(name):
        return False
    # "Camp Fraser" in a park is as likely a youth camp as a campsite.
    a_camp = re.match(r"camp \w", name, re.I) and tags.get("backcountry") != "yes"
    return bool(
        (in_public_land and not a_camp)
        or ON_A_TRAIL.search(name)
        or any(tags.get(k) for k in ("fee", "access", "reservation"))
        or tags.get("tents") == "yes"
        or (water.website_of(tags) and A_CAMPGROUND.search(name))
    )


_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
_DAY = rf"{_MONTH}(?: \d{{1,2}})?"
_SEASON = re.compile(rf"^({_DAY})\s*-\s*({_DAY})(?:\s+open|:?\s+24/7|:?\s+00:00-24:00)?$")
_OUT_OF_SEASON = re.compile(rf"^{_DAY}\s*-\s*{_DAY}:?\s+(?:closed|off)$", re.I)


def season_of(hours: str | None) -> str | None:
    """The months a campsite is open, "Mar 30-Nov 30", when that is all its opening_hours say.
    Clock hours are the office's, and a value read in part could be wrong: both are left out."""
    rules = [" ".join(r.split()) for r in (hours or "").split(";") if r.strip()]
    seasons = [m for r in rules if (m := _SEASON.match(r))]
    if len(seasons) != 1 or not all(_SEASON.match(r) or _OUT_OF_SEASON.match(r) for r in rules):
        return None
    return f"{seasons[0][1]}-{seasons[0][2]}"


def from_osm(
    osm: str, tags: dict[str, str], lon: float, lat: float, in_public_land: bool = False
) -> Camp | None:
    """The campsite an OpenStreetMap element maps, or None when a rider cannot pitch there."""
    name = water._text(tags.get("name"))
    if name and len(name) < 2:  # a stray letter, not a name
        name = None
    permit = tags.get("access") == "permit"
    said = " ".join(tags.get(k, "") for k in ("name", "note", "description", "website"))
    if (
        not is_campsite(tags)
        or not_the_publics(tags)
        or STAFF.search(name or "")
        or HORSES.search(name or "")
        or BY_BOAT.search(said if "water trail" not in said.lower() else name or "")
        or tags.get("informal") == "yes"
        or tags.get("camp_site") == "camp_pitch"
        or tags.get("boundary") in ("protected_area", "national_park")
        or tags.get("leisure") == "nature_reserve"
        or tags.get("tents") == "no"
        or tags.get("opening_hours", "").strip().lower() in ("closed", "off")
        or not places.is_open_to_public({**tags, "access": "yes"} if permit else tags)
        or (tags.get("tents") != "yes" and NO_TENTS.search(name or ""))
    ):
        return None

    def yes_no(value: str | None) -> str | None:
        return "y" if value in YES else "n" if value == "no" else None

    website = https_only(water.website_of(tags))
    booked = BOOKED_AT.search(website or "")
    fee = yes_no(tags.get("fee"))
    answered_for = tags.get("operator") or website
    if fee == "n" and (permit or not answered_for):
        fee = None
    drinking = {"yes": "p", "no": "n", "untreated": "t"}.get(tags.get("drinking_water", ""))
    if drinking == "p" and tags.get("backcountry") == "yes":
        drinking = "t"
    if drinking == "p" and not answered_for:
        drinking = None
    if drinking is None and says_no_water(said, group=True):
        drinking = "n"
    booking = {"required": "y", "yes": "a", "recommended": "a", "no": "n"}
    group = tags.get("group_only") == "yes" or GROUPS.search(name or "")
    return Camp(
        id=osm,
        name=name,
        lon=round(lon, 5),
        lat=round(lat, 5),
        hiker_biker=True if HIKER_BIKER.search(name or "") else None,
        fee=fee,
        reservation=booking.get(tags.get("reservation", "")),
        water=drinking,
        toilets=yes_no(tags.get("toilets")),
        showers=yes_no(tags.get("shower")),
        group=True if group else None,
        permit=True if permit else None,
        hours=season_of(tags.get("opening_hours")),
        website=website,
        booked_as=f"rg{int(booked[1])}" if booked else None,
        stated=_stated(tags, name, in_public_land),
        by="o",
    )


@dataclass(frozen=True)
class Grounds:
    """The mapped areas that say whose land a campsite is on."""

    private: tuple[water.SecuredArea, ...] = ()
    public: tuple[water.SecuredArea, ...] = ()


def grounds_kind(tags) -> str | None:
    """ "private" for a scout, church or members' ground, "public" for a park or forest open to
    all, None for any other area."""
    if tags.get("tourism") in ("camp_site", "caravan_site", "camp_pitch"):
        return None
    land = (
        tags.get("boundary") in ("protected_area", "national_park")
        or tags.get("leisure") in ("nature_reserve", "park")
        or tags.get("landuse") in ("forest", "recreation_ground")
    )
    if land and tags.get("access") not in ("private", "no"):
        if by_the_public(tags) or PUBLIC_LAND.search(tags.get("name", "")):
            return "public"
    private = (
        tags.get("leisure") == "summer_camp"
        or tags.get("landuse") == "religious"
        or tags.get("amenity") in ("place_of_worship", "monastery")
        or (land and (SCOUTS.search(_whose(tags)) or MEMBERS.search(_whose(tags))))
    )
    return "private" if private else None


def read_grounds(path: Path) -> Grounds:
    """The extract's grounds, by whose they are."""
    import osmium

    found: dict[str, list[water.SecuredArea]] = {"private": [], "public": []}

    class Handler(osmium.SimpleHandler):
        def area(self, a):
            t = a.tags
            if not any(k in t for k in ("leisure", "boundary", "landuse", "amenity")):
                return
            kind = grounds_kind(dict(t))
            if kind is None:
                return
            try:
                for outer in a.outer_rings():
                    ring = tuple((n.lon, n.lat) for n in outer)
                    holes = tuple(
                        tuple((n.lon, n.lat) for n in inner) for inner in a.inner_rings(outer)
                    )
                    found[kind].append(water.SecuredArea(kind, ring, holes))
            except osmium.InvalidLocationError:
                return

    Handler().apply_file(str(path), locations=True)
    return Grounds(tuple(found["private"]), tuple(found["public"]))


def _inside(elements: list[water.Element], areas: tuple[water.SecuredArea, ...]) -> set[str]:
    boxed = [(a, a.box()) for a in areas if len(a.outer) >= 3]
    return {
        e.osm
        for e in elements
        if any(
            w <= e.lon <= east and s <= e.lat <= n and a.holds(e.lon, e.lat)
            for a, (w, s, east, n) in boxed
        )
    }


def osm_camps(elements: list[water.Element], grounds: Grounds) -> list[Camp]:
    """OpenStreetMap's campsites, less those on, or right by, a scout, church or members' camp."""
    ours = _inside(elements, grounds.public)
    theirs = _inside(elements, grounds.private) - ours
    private = [e for e in elements if not_the_publics(e.tags) and is_campsite(e.tags)]
    found = []
    for e in elements:
        alone = not by_the_public(e.tags) and e.osm not in ours
        if alone and (
            e.osm in theirs
            or any(water._metres(e.lon, e.lat, p.lon, p.lat) <= GROUNDS_M for p in private)
        ):
            continue
        if c := from_osm(e.osm, e.tags, e.lon, e.lat, e.osm in ours):
            found.append(c)
    return found


Line = tuple[tuple[float, float], ...]


def open_to_bikes(tags) -> bool:
    """A road, or a path or track where bicycles are said to be allowed."""
    said = tags.get("bicycle") in ("yes", "designated", "permissive")
    if tags.get("highway") in NOT_RIDDEN:
        return False
    if tags.get("highway") in ON_FOOT:
        return said
    return said or (tags.get("bicycle") != "no" and places.is_open_to_public(tags))


def read_ways(path: Path, camps: list[Camp]) -> tuple[list[Line], list[Line]]:
    """The Appalachian Trail's ways near `camps`, and the ways open to bikes near them. The trail's
    are those its route relations hold (many are nameless), or that have its name."""
    import osmium

    size = 0.02  # degrees: a square and its neighbors reach past ON_THE_AT_M
    near = {
        (int(c.lon // size) + i, int(c.lat // size) + j)
        for c in camps
        for i in (-1, 0, 1)
        for j in (-1, 0, 1)
    }
    of_the_at: set[int] = set()
    trail: list[Line] = []
    rideable: list[Line] = []

    class Routes(osmium.SimpleHandler):
        def relation(self, r):
            if r.tags.get("route") == "hiking" and THE_AT.search(r.tags.get("name", "")):
                of_the_at.update(m.ref for m in r.members if m.type == "w")

    class Ways(osmium.SimpleHandler):
        def way(self, w):
            if "highway" not in w.tags:
                return
            line = tuple((n.location.lon, n.location.lat) for n in w.nodes if n.location.valid())
            if not any((int(x // size), int(y // size)) in near for x, y in line):
                return
            tags = dict(w.tags)
            if open_to_bikes(tags):
                rideable.append(line)
            elif w.id in of_the_at or THE_AT.search(tags.get("name", "")):
                trail.append(line)

    Routes().apply_file(str(path))
    Ways().apply_file(str(path), locations=True)
    return trail, rideable


def _metres_to(c: Camp, line: Line) -> float:
    """From a campsite to the nearest point of a line, on a local plane."""
    ky = 111_195.0
    kx = ky * math.cos(math.radians(c.lat))
    at = [((x - c.lon) * kx, (y - c.lat) * ky) for x, y in line]
    best = min(math.hypot(x, y) for x, y in at)
    for (ax, ay), (bx, by) in pairwise(at):
        dx, dy = bx - ax, by - ay
        if length := dx * dx + dy * dy:
            t = min(max(-(ax * dx + ay * dy) / length, 0.0), 1.0)
            best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return best


def by_the_trail_only(c: Camp, trail: list[Line], rideable: list[Line]) -> bool:
    """Whether a campsite only OpenStreetMap has is by the Appalachian Trail with no road or trail
    open to bikes that reaches it. What an agency or Recreation.gov lists is left to them."""
    return (
        c.by == "o"
        and any(_metres_to(c, line) <= ON_THE_AT_M for line in trail)
        and not any(_metres_to(c, line) <= REACHED_M for line in rideable)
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
    """The campsites, less the single pitches: one named as a pitch, or a nameless one inside a
    named campsite."""
    named = [c for c in camps if c.name and not A_PITCH.match(c.name)]
    return named + [
        c
        for c in camps
        if not c.name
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


def _campground_of(name: str | None) -> str:
    return A_LOOP.sub("", name or "")


def one_campground(camps: list[Camp]) -> list[Camp]:
    """One pin for a campground whose loops are mapped apart, or a group area beside one: the
    ordinary one with the most facts, under the name they share."""
    kept: list[Camp] = []
    for c in sorted(camps, key=lambda c: (bool(c.group), -_known(c), c.id)):
        name = _campground_of(c.name)
        part_of = next(
            (
                i
                for i, k in enumerate(kept)
                if water._metres(c.lon, c.lat, k.lon, k.lat) <= PART_M
                and (
                    c.group
                    or (c.website and c.website == k.website)
                    or (name != c.name and name_key(name) == name_key(_campground_of(k.name)))
                    or (c.name or "").endswith(" Loop")
                    and (k.name or "").endswith(" Loop")
                )
            ),
            None,
        )
        if part_of is None:
            kept.append(c)
        elif name != c.name and name_key(name) == name_key(_campground_of(kept[part_of].name)):
            kept[part_of] = replace(kept[part_of], name=name)
    return [
        replace(k, name=_campground_of(k.name)) if (k.name or "").endswith(" Loop") else k
        for k in kept
    ]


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
NOT_FOR_TENTS = re.compile(
    r"\bnot a public campground|\bonly scouts\b|"
    r"\btents( or temporary structures)? are not (permitted|allowed) inside|\bdormitor(y|ies)\b",
    re.I,
)
NEEDS_PERMIT = re.compile(
    r"\bmust (also )?(carry|have|obtain) an? (free )?(backcountry|camping|wilderness) permit", re.I
)
# Hookups are for RVs: "no water or electric hookups" says nothing of drinking water.
HOOKUPS = re.compile(
    r"\b(potable )?(water|electric(al|ity)?|sew(er|age))\b"
    r"([ ,/]+(and|or|and/or)?[ ,/]*(water|electric(al|ity)?|sew(er|age))\b)*[ -]*hook-?ups?",
    re.I,
)
A_NO_WATER = re.compile(
    r"\bno (\w+ or )?((fresh|potable|drinking|running) )*water\b(?! ski| craft)|"
    r"\bno [\w ,-]*,? or ((fresh|potable|drinking) )?water\b|"
    r"\bwater (is|will) not (be )?(available|provided|on[- ]?site)|"
    r"\b(bring|pack in) your (own )?((potable|drinking) )?water\b",
    re.I,
)
# A "no water" that is of a season, of a place nearby or of the dump station, not of the campsite.
NOT_ALWAYS = re.compile(
    r"\b(season(al)?|off-?season|winter|spring|summer|fall|cold(er)?|freez\w+|months?|peak|"
    r"until|from|after|before|during|when|if|trail ?heads?|dump station|parking|picnic area|"
    r"day[- ]use|beach|(jan|febr)uary|march|april|june|july|august|(sept|nov|dec)ember|october|"
    r"temporar\w+)\b",
    re.I,
)
OF_GROUPS = re.compile(r"\bgroup (camp|site)", re.I)


def says_no_water(words: str, group: bool) -> bool:
    """Whether a campground's own words plainly say it has no water, at any time."""
    for sentence in re.split(r"(?<=[.!?])\s+", HOOKUPS.sub("hookups", words)):
        if not A_NO_WATER.search(sentence) or NOT_ALWAYS.search(sentence):
            continue
        # A family campground's page also tells of the group campground nearby.
        if OF_GROUPS.search(sentence) and not group:
            continue
        return True
    return False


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
    name = re.sub(r"\s*\((?:[A-Z]{2}|HBO)\)|\s+Permits$", "", plain_text(name))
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


def ridb_camps(tables: dict[str, Iterable[dict[str, str]]], boxes) -> tuple[list[Camp], list[Camp]]:
    """Recreation.gov's campgrounds in `boxes` where a rider can pitch a tent, and those it says are
    no place for one (NOT_FOR_TENTS)."""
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

    found, left_out = [], []
    for fid, row in facilities.items():
        name = tidy_name(row["FacilityName"])
        overnight = {t for t, night in types[fid] if night and TENT_TYPES.search(t)}
        listed = CAMP_NAME.search(name or "") and not NOT_CAMP_NAME.search(name or "")
        if not name or (types[fid] and not overnight) or (not types[fid] and not listed):
            continue
        bookable = row["Reservable"] == "true"
        words = plain_text(row["FacilityDescription"] + " " + row["FacilityUseFeeDescription"])
        group = bool(overnight) and all(t.startswith("GROUP") for t in overnight)
        listed_there = _amenities(amenities[fid])
        if says_no_water(words, group):
            listed_there.pop("water_season", None)
            listed_there["water"] = "n"
        permit = NEEDS_PERMIT.search(words) or row["FacilityName"].strip().endswith("Permits")
        reservation = "a" if bookable else None
        if FIRST_COME_ONLY.search(words):
            reservation = "n"
        elif BOOK_FIRST.search(words):
            reservation = "y"
        lon, lat = float(row["FacilityLongitude"]), float(row["FacilityLatitude"])
        (left_out if NOT_FOR_TENTS.search(words) else found).append(
            Camp(
                id=f"rg{int(fid)}",
                name=name,
                lon=round(lon, 5),
                lat=round(lat, 5),
                hiker_biker=True if HIKER_BIKER.search(name) else None,
                fee="n" if NO_FEE.search(words) else "y" if A_FEE.search(words) else None,
                reservation=reservation,
                # False, and not unknown, where it lists ordinary sites: OpenStreetMap's
                # group_only=yes is then of a part.
                group=group if overnight else None,
                permit=True if permit else None,
                website=f"https://www.recreation.gov/camping/campgrounds/{int(fid)}"
                if bookable
                else https_only(row["FacilityReservationURL"]) or pages.get(fid),
                approx=True if _rounded(lon, lat) else None,
                by="r",
                **listed_there,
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
    return sorted(once, key=lambda c: int(c.id[2:])), left_out


def every_box() -> list[tuple[float, float, float, float]]:
    """Every area's boxes, served yet or not, so the cut is good when one is turned on."""
    areas = (REPO / "src" / "config" / "areas").glob("*.json")
    joined = water.joined_boxes(sorted(p.stem for p in areas))
    return [water.COVERAGE_BBOX, water.SOUTHWEST_FLORIDA_BBOX, *joined]


def read_ridb(path: Path) -> tuple[list[Camp], list[Camp], str]:
    """The campgrounds in Recreation.gov's export, those left out by its own words, and the
    export's day."""
    csv.field_size_limit(10_000_000)
    with zipfile.ZipFile(path) as z:
        members = {t: z.getinfo(f"{t}_API_v1.csv") for t in TABLES}
        for m in members.values():
            if m.file_size > MAX_ZIP_MEMBER:
                raise ValueError(f"{m.filename}: {m.file_size:,} bytes is more than expected")

        def rows(member):
            with z.open(member) as f:
                yield from csv.DictReader(io.TextIOWrapper(f, "utf-8-sig", newline=""))

        camps, left_out = ridb_camps({t: rows(m) for t, m in members.items()}, every_box())
        day = "{:04d}-{:02d}-{:02d}".format(*members["Facilities"].date_time[:3])
    return camps, left_out, day


def fetch_ridb(to: Path) -> None:
    ask = urllib.request.Request(RIDB_URL, headers={"User-Agent": "campsite-data-build/1.0"})
    with urllib.request.urlopen(ask, timeout=120) as answer, to.open("wb") as out:
        shutil.copyfileobj(answer, out)


def write_ridb(camps: list[Camp], left_out: list[Camp], day: str, out: Path) -> None:
    """Write the cut. One far smaller than the last is refused: a truncated or changed export
    reads as fewer campgrounds, not as an error."""
    if out.is_file():
        had = len(load_ridb(out)[0])
        if len(camps) < SHRINK * had:
            raise ValueError(
                f"{out.name}: {len(camps)} campgrounds where the last cut had {had}, under "
                f"{SHRINK:.0%}; the old one is kept. If the drop is real, delete it first"
            )

    def row(c: Camp) -> str:
        facts = {f.name: v for f in fields(Camp) if (v := getattr(c, f.name)) is not None}
        del facts["by"]
        return json.dumps(facts, ensure_ascii=False, separators=(",", ":"))

    head = json.dumps({"source": "Data Source: Recreation.gov", "url": RIDB_URL, "export": day})
    lists = ", ".join(
        f'"{key}": [\n' + ",\n".join(map(row, those)) + "\n]"
        for key, those in (("campgrounds", camps), ("left_out", left_out))
    )
    out.write_text(f"{head[:-1]}, {lists}}}\n", encoding="utf-8")


def load_ridb(path: Path) -> tuple[list[Camp], list[Camp]]:
    """The cut's campgrounds, and those Recreation.gov's own words leave out."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    return tuple(
        [Camp(**row, by="r") for row in doc.get(k, [])] for k in ("campgrounds", "left_out")
    )


# --- The agencies' pages --------------------------------------------------------------------

_ANSWERS = {
    "fee": {"yes": "y", "no": "n"},
    "reservation": {"required": "y", "no": "n"},
    "water": {"potable": "p", "treat": "t", "no": "n"},
    "water_season": {"canal": "c", "seasonal": "s"},
    "toilets": {"yes": "y", "no": "n"},
    "showers": {"yes": "y", "no": "n"},
}


@dataclass(frozen=True)
class LeaveOut:
    """A place an agency's page rules out: whatever the other sources have in its box."""

    name: str
    box: tuple[float, float, float, float]

    def holds(self, c: Camp) -> bool:
        w, s, e, n = self.box
        return w <= c.lon <= e and s <= c.lat <= n


def load_links(path: Path) -> dict[str, str | None]:
    """The hand list's moved and dead addresses: where each is now, or None."""
    links = json.loads(path.read_text(encoding="utf-8")).get("links", {})
    if any(to is not None and https_only(to) is None for to in links.values()):
        raise ValueError("links: an address must be a plain https one, or null")
    return links


def load_leave_out(path: Path) -> list[LeaveOut]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    found = []
    for place in doc.get("leave_out", []):
        if place["page"] not in doc["pages"] or not place.get("why"):
            raise ValueError(f"{place.get('name')}: needs a page and a reason")
        found.append(LeaveOut(place["name"], tuple(place["box"])))
    return found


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
            permit=s.get("permit"),
            nights=s.get("nights"),
            mile=s.get("mile"),
            website=doc["pages"][s["page"]]["url"],
            by="a",
            **facts,
        )
        found.append((camp, s.get("ridb")))
    return found


# --- Together -----------------------------------------------------------------------------


def _absorb(
    camp: Camp, others: list[Camp], booked_as: str | None = None
) -> tuple[Camp, list[Camp]]:
    """`camp` with every record of the same campsite in `others` under it, and the rest. A record
    that links Recreation.gov's page for it (`booked_as`) is one."""
    near = []
    for o in others:
        apart = water._metres(camp.lon, camp.lat, o.lon, o.lat)
        linked = booked_as is not None and o.booked_as == booked_as
        if apart <= SAME_SPOT_M or linked or same_place(camp, o) is not None:
            near.append((apart, o))
    if not near:
        return camp, others
    # The same name first, then the nearest.
    near.sort(key=lambda n: (name_key(n[1].name) != name_key(camp.name), n[0]))
    for _, o in near:
        camp = laid_over(camp, o)
    taken = {id(o) for _, o in near}
    # Again from the mapped point: a rounded one may be too far from the campsite's other parts.
    return _absorb(camp, [o for o in others if id(o) not in taken], booked_as)


def together(
    agency: list[tuple[Camp, str | None]],
    ridb: list[Camp],
    osm: list[Camp],
    left_out: list[Camp] = (),
) -> tuple[list[Camp], list[str]]:
    """One record per campsite, and the agency list's sites that no source places. `left_out` are
    the places Recreation.gov's words rule out: OpenStreetMap's records of them go."""
    osm = without_pitches(osm_once(osm))
    for c in left_out:
        _, osm = _absorb(c, osm, c.id)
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
            camp, osm = _absorb(camp, osm, f"rg{fid}" if fid else None)
        out.append(camp)
    for camp in by_id.values():
        camp, osm = _absorb(camp, osm, camp.id)
        out.append(camp)
    return out + one_campground([c for c in osm if c.stated is not False]), unplaced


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


def near_coverage(lon: float, lat: float, by: float = 0.05) -> bool:
    boxes = water.coverage_boxes()
    return any(w - by <= lon <= e + by and s - by <= lat <= n + by for w, s, e, n in boxes)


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
        grounds = read_grounds(args.pbf)
    else:
        elements, secured, grounds = from_overpass(args.overpass), [], Grounds()
    kept, left_out = water.leave_out_secured(elements, secured)
    # A little over the edge too: what a campsite there is part of may lie outside.
    kept = [e for e in kept if near_coverage(e.lon, e.lat)]
    leave_out = load_leave_out(AGENCY)
    osm = [c for c in osm_camps(kept, grounds) if not any(p.holds(c) for p in leave_out)]
    ridb, no_tents = load_ridb(RIDB)
    booked = [water.Element(c.id, {}, c.lon, c.lat) for c in ridb]
    open_ids = {e.osm for e in water.leave_out_secured(booked, secured)[0]}
    ridb = [c for c in ridb if c.id in open_ids]

    camps, unplaced = together(load_agency(AGENCY), ridb, osm, no_tents)
    camps = [c for c in camps if water.in_coverage(c.lon, c.lat)]
    trail, rideable = read_ways(args.pbf, camps) if args.pbf else ([], [])
    on_foot = [c for c in camps if by_the_trail_only(c, trail, rideable)]
    camps = [c for c in camps if c not in on_foot]
    links = load_links(AGENCY)
    camps = [replace(c, website=links.get(c.website, c.website)) for c in camps]
    size = write_document(document(camps), args.out)
    by = Counter(kind_of(c) for c in camps)
    print(f"{len(camps)} campsites ({', '.join(f'{w} {by[k]}' for k, w in KINDS.items())})")
    print(f"no fee stated: {sum(c.fee is None for c in camps)}; "
          f"no water stated: {sum(c.water is None for c in camps)}")  # fmt: skip
    lo = ", ".join(f"{k} {n}" for k, n in sorted(left_out.items())) or "none"
    print(f"left out inside airports, military sites and prisons: {sum(left_out.values())} ({lo})")
    if on_foot:
        names = ", ".join(c.name or c.id for c in on_foot)
        print(f"left out, reached on foot by the Appalachian Trail: {names}")
    if unplaced:
        print(f"agency sites no source places, left off the map: {', '.join(unplaced)}")
    print(f"{args.out}: {size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
