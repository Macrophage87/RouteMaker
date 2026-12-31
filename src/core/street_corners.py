"""Where two streets cross, for the place search: "14th and U", "7th St & Pennsylvania Ave SE",
"Georgia Ave at Colesville Rd", "6th/C" (the owner, 2026-12-29: "Add any other relevant forms of
indexing").

Photon has no crossings, so the map's own roads answer: the ways a bicycle may ride
(`offline_way`) and those it may not (`offline_barred`), which the rebuild writes for the phone's
no-signal squares. Only the roads near the search's point are read, a few miles, then, where the
words can only be streets, a few more (REACH_KM), and of those only the ones whose name starts as
typed (`pipeline.schema.CORNER_INDEXES`). A slow or failed read is no crossing, and the name
search answers. Nothing typed is logged.
"""

from __future__ import annotations

import logging
import math
import re
import time
from typing import NamedTuple

from django.conf import settings
from django.db import DatabaseError, connection, transaction

from pipeline.schema import CORNER_SIDES, corner_bound, corner_key, validate_schema_name
from routemaker.geo import Point, haversine
from routemaker.park_alerts import ORDINALS

logger = logging.getLogger(__name__)

# How far from the search's point a crossing is looked for, km: about 4 mi, then 7 mi, which reads
# three times the ways (docs/DEVELOPMENT.md, "Crossings"). Our defaults.
REACH_KM = (6, 12)
# The longest both reads may take, ms, and the memory for one's list of ways: with PostgreSQL's
# own 4 MB it rereads whole pages of a large map, half as fast again. Our defaults.
TIMEOUT_MS = 600
WORK_MEM = "32MB"
# The most crossings listed: a District street name may cross another in four quadrants.
MOST = 4
# Two meeting points of one pair of streets this near are one crossing: a divided road's two sides.
SAME_CORNER_M = 120
# A place named with the words typed this near the crossing is at it ("14th & U Nails").
AT_CORNER_M = 150

_WORD_JOINT = re.compile(r"\s+(?:and|at|&|@|/)\s+", re.IGNORECASE)
_TIGHT_JOINT = re.compile(r"\s*[&@/]\s*")
_WORDS = re.compile(r"[^\W_]+(?:['\u2019][^\W_]+)*")

SIDES = CORNER_SIDES
QUADRANTS = ("northeast", "northwest", "southeast", "southwest")
# A street known by the rest of its name leaves these off: "Wisconsin" is the Avenue, before
# Wisconsin Circle.
MAIN_TYPES = (
    *("street", "avenue", "road", "boulevard", "drive"),
    *("pike", "lane", "parkway", "highway", "trail"),
)
OTHER_TYPES = ("court", "place", "square", "terrace", "circle", "way", "alley", "crescent")
# One word of a name written two ways: "Fourth" and "4th", "Jr" and "Junior".
_EITHER = {**ORDINALS, "jr": "junior"}
_EITHER |= {other: word for word, other in _EITHER.items()}
_NUMBER = re.compile(r"\d+(st|nd|rd|th)")
_ZIP = re.compile(r"[\s,]*\b\d{5}(-\d{4})?$")
_QUADRANT_FIRST = re.compile(rf"(ne|nw|se|sw|{'|'.join(QUADRANTS)})\b[\s,]*", re.IGNORECASE)


class Street(NamedTuple):
    pattern: str  # what its name on the map matches, for PostgreSQL
    whole: re.Pattern  # ...and nothing more but its type and side
    quadrant: str | None
    # Whether it was typed as a street is: 2 with a number or a street's type ("14th", "River
    # Rd"), 1 as a letter ("U"), 0 as any name ("Wisconsin", "Busboys").
    looks: int
    # What the name must start with, as the index has it: any of `starts`, or, for a direction
    # alone ("North"), that and any word after it.
    starts: tuple[str, ...]
    side_alone: bool


def _starts(either: list[list[str]]) -> tuple[str, ...]:
    """The first words of every name `_street`'s pattern matches."""
    first, *more = either
    if first[0] in SIDES:
        return tuple(f"{first[0]} {word}" for word in more[0]) if more else (first[0],)
    return tuple(side + word for word in first for side in ("", *(f"{side} " for side in SIDES)))


def _street(text: str) -> Street | None:
    from core import geocode

    words = [w.casefold() for w in _WORDS.findall(geocode.expand_abbreviations(text))]
    quadrant = words.pop() if len(words) > 1 and words[-1] in QUADRANTS else None
    if not words:
        return None
    either = [sorted({w, _EITHER.get(w, w)}) for w in words]
    own = r"[^[:alnum:]]+".join(
        "(" + "|".join(re.escape(w).replace("\u2019", "'") for w in ways) + ")" for ways in either
    )
    side = "" if words[0] in SIDES else f"(({'|'.join(SIDES)}) )?"
    # "14th Street North" and "14th", not "First Baptist Church".
    bare = [w for w in words if w not in SIDES]
    named = [w for w in bare if w not in MAIN_TYPES + OTHER_TYPES]
    numbered = len(named) == 1 and (named[0] in ORDINALS or _NUMBER.fullmatch(named[0]))
    typed = len(words) > 1 and bare and bare[-1] in MAIN_TYPES + OTHER_TYPES
    looks = 2 if numbered or typed else int(len(words) == 1 == len(words[0]))
    rest = "|".join((*MAIN_TYPES, *SIDES, *QUADRANTS))
    return Street(
        rf"^{side}{own}([^[:alnum:]]|$)",
        re.compile(rf"{side}{own.replace('[^[:alnum:]]', '[^a-z0-9]')}( ({rest}))*", re.IGNORECASE),
        quadrant,
        looks,
        _starts(either),
        words[0] in SIDES and len(words) == 1,
    )


class Corner(NamedTuple):
    streets: tuple[Street, Street]
    place: str | None  # typed after a comma, lower case: "silver spring, md"

    @property
    def looks(self) -> int:
        """2 and more where the words can only be two streets ("14th and U"), 1 where a letter is
        all that says so ("Wisconsin and M", "Barnes and N"), 0 for any two names."""
        return sum(street.looks for street in self.streets)


def asked(q: str, trail=lambda text: None) -> Corner | None:
    """The two streets a search joins by "and", "&", "at" or "/", or None. `trail` gives the whole
    name of a trail typed by its initials ("CCT and River Rd")."""
    from core import geocode

    lead, _, place = q.partition(",")
    place = _ZIP.sub("", place.strip())
    if quadrant := _QUADRANT_FIRST.match(place):
        lead, place = f"{lead} {quadrant[1]}", place[quadrant.end() :]
    parts = _WORD_JOINT.split(lead.strip())
    tight = len(parts) == 1
    if tight:
        parts = _TIGHT_JOINT.split(lead.strip())
        # "H&M", "C&O": not a corner.
        if all(len(part) < 2 for part in parts):
            return None
    if len(parts) != 2:
        return None
    first, second = (_street(trail(part) or part) for part in parts)
    if first is None or second is None or first.pattern == second.pattern:
        return None
    # The letters of "AT&T" and "C&O" are no streets, nor is a trail's name typed as one.
    first, second = (
        street._replace(looks=0) if trail(part) or tight and street.looks == 1 else street
        for part, street in zip(parts, (first, second), strict=True)
    )
    corner = Corner((first, second), " ".join(place.casefold().split()) or None)
    # "Satay & Sushi Bar, 4654 Wisconsin Ave" is a listing; with a town after it, only a
    # pair with a street in it is worth looking there for.
    if corner.place and (not corner.looks or geocode.address_part(q)):
        return None
    return corner


# The roads of each name in the box, then where one of each meets. {start} and the bounds only say
# again, in the index's own words, what the name's pattern and the box do: with the index
# (`pipeline.schema.CORNER_INDEXES`) hardly another road is fetched, and a live table from before
# it gives the same answer, slowly, by its geometry index. A road and a bridge over it count: a
# trail's crossing often is one.
_WAYS = f"""
    SELECT w.name, w.geometry FROM {{schema}}.{{table}} AS w
    WHERE w.name IS NOT NULL AND {{start}}
      AND {corner_bound("YMin", "w.geometry")} <= %(top)s
      AND {corner_bound("YMax", "w.geometry")} >= %(bottom)s
      AND {corner_bound("XMin", "w.geometry")} <= %(right)s
      AND {corner_bound("XMax", "w.geometry")} >= %(left)s
      AND w.geometry && ST_MakeEnvelope(%(west)s, %(south)s, %(east)s, %(north)s, 4326)
      AND w.name ~* %({{street}})s"""
_QUERY = """
WITH firsts AS MATERIALIZED ({first}
), seconds AS MATERIALIZED ({second})
SELECT DISTINCT a.name, b.name, ST_X(met.p), ST_Y(met.p)
FROM firsts AS a
JOIN seconds AS b ON a.name <> b.name AND ST_Intersects(a.geometry, b.geometry)
CROSS JOIN LATERAL (
    SELECT ST_PointOnSurface(d.geom) AS p
    FROM ST_Dump(ST_Intersection(a.geometry, b.geometry)) AS d
) AS met
"""


# The box's edges in the index's units are widened by this, degrees (1 m), so that no rounding of a
# way's bounds can leave out one that touches the box.
_ROUNDING = 1e-5


def _start_sql(street: Street, of: str, params: dict) -> str:
    """The condition that a way's name starts as the street typed; its words go in `params`."""
    key = corner_key("w.name")
    words = {f"{of}{n}": word for n, word in enumerate(street.starts)}
    params |= words
    typed = [corner_key(f"%({word})s::text") for word in words]
    if street.side_alone:
        # "north" and "north 14th", not "northern": "!" is the character after a space.
        return f"{key} >= {typed[0]} AND {key} < ({typed[0]} || '!')"
    return f"{key} IN ({', '.join(typed)})"


def _sql(corner: Corner, near: tuple[float, float], reach_km: float) -> tuple[str, dict]:
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    lon, lat = near
    dlat = reach_km / 111.32
    dlon = dlat / math.cos(math.radians(lat))
    params = {
        "west": lon - dlon,
        "east": lon + dlon,
        "south": lat - dlat,
        "north": lat + dlat,
        "first": corner.streets[0].pattern,
        "second": corner.streets[1].pattern,
    }
    params |= {
        "left": math.floor((params["west"] - _ROUNDING) * 100),
        "right": math.floor((params["east"] + _ROUNDING) * 100),
        "bottom": math.floor((params["south"] - _ROUNDING) * 100),
        "top": math.floor((params["north"] + _ROUNDING) * 100),
    }
    ways = {}
    for of, street in zip(("first", "second"), corner.streets, strict=True):
        start = _start_sql(street, of, params)
        ways[of] = "\n    UNION ALL".join(
            _WAYS.format(schema=schema, table=table, start=start, street=of)
            for table in ("offline_way", "offline_barred")
        )
    return _QUERY.format(**ways), params


def _read(corner: Corner, near: tuple[float, float], reach_km: float, ms: int) -> list[tuple]:
    with transaction.atomic(), connection.cursor() as cursor:
        # No bitmap scan: it would join the names' index with the geometry one, and read that for
        # every road in the box, which the bounds in the names' index have already answered.
        cursor.execute(
            "SELECT set_config('statement_timeout', %s, true), set_config('work_mem', %s, true),"
            " set_config('jit', 'off', true), set_config('enable_bitmapscan', 'off', true)",
            [str(ms), WORK_MEM],
        )
        cursor.execute(*_sql(corner, near, reach_km))
        return cursor.fetchall()


def _pairs(corner: Corner, met: list[tuple], near: tuple[float, float]) -> list[tuple]:
    """Each meeting as (how far its names are from those typed, metres away, names, point), the
    best first; a quadrant typed on either street must be one of the two's. A longer name than was
    typed counts only where both look like streets: "Black and White" is not Black Oak Court."""
    longer = all(street.looks for street in corner.streets)
    typed = {street.quadrant for street in corner.streets} - {None}
    found = []
    for first, second, lon, lat in met:
        if typed and not typed & {name.split()[-1].casefold() for name in (first, second)}:
            continue
        loose = sum(
            street.whole.fullmatch(name) is None
            for street, name in zip(corner.streets, (first, second), strict=True)
        )
        if loose and not longer:
            continue
        away = haversine(Point(*near), Point(lon, lat))
        found.append((loose, away, f"{first} & {second}", (lon, lat)))
    return sorted(found)


def rows(corner: Corner, near: tuple[float, float]) -> list[dict]:
    """The crossings nearest `near` (lon, lat) as the search's rows; none where the streets do not
    cross within reach, or the roads cannot be read in time."""
    found: list[tuple] = []
    until = time.monotonic() + TIMEOUT_MS / 1000
    try:
        for reach in REACH_KM if corner.looks else REACH_KM[:1]:
            left = max(1, round((until - time.monotonic()) * 1000))
            found = _pairs(corner, _read(corner, near, reach, left), near)
            if found and not found[0][0]:
                break
    except DatabaseError as error:
        # Its kind alone: the message may hold the words typed.
        logger.warning("place search: crossings could not be read: %s", type(error).__name__)
    kept: list[tuple] = []
    for loose, _, name, at in found:
        if loose > found[0][0] or len(kept) == MOST:
            break
        if all(haversine(Point(*at), Point(*other)) > SAME_CORNER_M for _, other in kept):
            kept.append((name, at))
    return [
        {
            "name": name,
            "label": name,
            "lon": round(lon, 6),
            "lat": round(lat, 6),
            "kind": "other",
            "osm_type": None,
            "osm_id": None,
            "osm_key": None,
            "osm_value": "intersection",
            "way_in": None,
        }
        for name, (lon, lat) in kept
    ]


# Rows named for the corner they stand at: a bus stop, a dock, the street itself.
_CORNER_KINDS = {"highway", "public_transport", "railway"}


def named_place(q: str, corner: Corner, found: list[dict], ours: list[dict]) -> dict | None:
    """The place of the name search that is really named what was typed: "14th & U", or, where the
    words may not be streets, with them in its name ("Barnes and N", "Busboys and Poets"). None
    for one at a crossing of `ours`, or named for a corner."""
    from core.geocode import plain_name

    def plain(text: str) -> str:
        return plain_name(text.replace("&", " and "))

    typed = plain(q)
    for row in found:
        own = plain(row["name"])
        if row["osm_key"] in _CORNER_KINDS or row["osm_value"] == "bicycle_rental":
            continue
        if own != typed and (corner.looks > 1 or f" {typed}" not in f" {own}"):
            continue
        here = Point(row["lon"], row["lat"])
        if all(haversine(here, Point(r["lon"], r["lat"])) > AT_CORNER_M for r in ours):
            return row
    return None
