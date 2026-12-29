"""Where two streets cross, for the place search: "14th and U", "7th St & Pennsylvania Ave SE",
"Georgia Ave at Colesville Rd", "6th/C" (the owner, 2026-12-29: "Add any other relevant forms of
indexing").

Photon has no crossings, so the map's own roads answer: the ways a bicycle may ride
(`offline_way`) and those it may not (`offline_barred`), which the rebuild writes for the phone's
no-signal squares. Only the roads near the search's point are read, by their geometry index, a few
miles first and then REACH_KM; a slow or failed read is no crossing, and the name search answers.
Nothing typed is logged.
"""

from __future__ import annotations

import logging
import math
import re
import time
from typing import NamedTuple

from django.conf import settings
from django.db import DatabaseError, connection, transaction

from pipeline.schema import validate_schema_name
from routemaker.geo import Point, haversine
from routemaker.park_alerts import ORDINALS

logger = logging.getLogger(__name__)

# How far from the search's point a crossing is looked for, km: about 4 mi, then 10 mi. Around DC
# the second reads four times the ways (docs/DEVELOPMENT.md, "Crossings"). Our defaults.
REACH_KM = (6, 16)
# The longest both reads may take, ms, and the memory for one's list of ways: with PostgreSQL's
# own 4 MB it rereads whole pages of a large map, half as fast again. Our defaults.
TIMEOUT_MS = 800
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

SIDES = ("north", "south", "east", "west")
QUADRANTS = ("northeast", "northwest", "southeast", "southwest")
# A street known by the rest of its name leaves these off: "Wisconsin" is the Avenue, before
# Wisconsin Circle.
MAIN_TYPES = (
    *("street", "avenue", "road", "boulevard", "drive"),
    *("pike", "lane", "parkway", "highway", "trail"),
)
OTHER_TYPES = ("court", "place", "square", "terrace", "circle", "way", "alley", "crescent")
_FIRST = {number: word for word, number in ORDINALS.items()}


class Street(NamedTuple):
    pattern: str  # what its name on the map matches, for PostgreSQL
    whole: re.Pattern  # ...and nothing more but its type and side
    quadrant: str | None
    sure: bool  # typed as only a street is: a number, a letter or a street's type in it


def _street(text: str) -> Street | None:
    from core import geocode

    words = [w.casefold() for w in _WORDS.findall(geocode.expand_abbreviations(text))]
    quadrant = words.pop() if len(words) > 1 and words[-1] in QUADRANTS else None
    if not words:
        return None
    # "Fourth" and "4th" are one street, named either way.
    either = [{w, ORDINALS.get(w, w), _FIRST.get(w, w)} for w in words]
    own = r"[^[:alnum:]]+".join(
        "(" + "|".join(sorted(re.escape(w).replace("\u2019", "'") for w in ways)) + ")"
        for ways in either
    )
    side = "" if words[0] in SIDES else f"(({'|'.join(SIDES)}) )?"
    sure = (
        words[-1] in MAIN_TYPES + OTHER_TYPES
        and len(words) > 1
        or any(len(w) == 1 or w in ORDINALS or w in _FIRST for w in words)
    )
    rest = "|".join((*MAIN_TYPES, *SIDES, *QUADRANTS))
    return Street(
        rf"^{side}{own}([^[:alnum:]]|$)",
        re.compile(rf"{side}{own.replace('[^[:alnum:]]', '[^a-z0-9]')}( ({rest}))*", re.IGNORECASE),
        quadrant,
        sure,
    )


class Corner(NamedTuple):
    streets: tuple[Street, Street]
    place: str | None  # typed after a comma, lower case: "silver spring, md"

    @property
    def sure(self) -> bool:
        return any(street.sure for street in self.streets)


def asked(q: str, trail=lambda text: None) -> Corner | None:
    """The two streets a search joins by "and", "&", "at" or "/", or None. `trail` gives the whole
    name of a trail typed by its initials ("CCT and River Rd")."""
    from core import geocode

    lead, _, place = q.partition(",")
    parts = _WORD_JOINT.split(lead.strip())
    if len(parts) == 1:
        parts = _TIGHT_JOINT.split(lead.strip())
        # "H&M", "C&O": not a corner.
        if all(len(part) < 2 for part in parts):
            return None
    if len(parts) != 2:
        return None
    first, second = (_street(trail(part) or part) for part in parts)
    if first is None or second is None or first.pattern == second.pattern:
        return None
    corner = Corner((first, second), " ".join(place.casefold().split()) or None)
    # "Satay & Sushi Bar, 4654 Wisconsin Ave" is a listing; with a town after it, only what a
    # street alone is called is worth looking there for.
    return None if corner.place and (not corner.sure or geocode.address_part(q)) else corner


# The roads of either name in the box, then where one of each meets. The names are matched on
# the box's rows alone. A road and a bridge over it count: a trail's crossing often is one.
_QUERY = """
WITH box AS (
    SELECT ST_MakeEnvelope(%(west)s, %(south)s, %(east)s, %(north)s, 4326) AS g
), named AS MATERIALIZED (
    SELECT w.name, w.geometry FROM {schema}.offline_way AS w
    WHERE w.geometry && (SELECT g FROM box) AND (w.name ~* %(first)s OR w.name ~* %(second)s)
    UNION ALL
    SELECT b.name, b.geometry FROM {schema}.offline_barred AS b
    WHERE b.geometry && (SELECT g FROM box) AND (b.name ~* %(first)s OR b.name ~* %(second)s)
), firsts AS MATERIALIZED (SELECT * FROM named WHERE name ~* %(first)s
), seconds AS MATERIALIZED (SELECT * FROM named WHERE name ~* %(second)s)
SELECT DISTINCT a.name, b.name, ST_X(met.p), ST_Y(met.p)
FROM firsts AS a
JOIN seconds AS b ON a.name <> b.name AND ST_Intersects(a.geometry, b.geometry)
CROSS JOIN LATERAL (
    SELECT ST_PointOnSurface(d.geom) AS p
    FROM ST_Dump(ST_Intersection(a.geometry, b.geometry)) AS d
) AS met
"""


def _read(corner: Corner, near: tuple[float, float], reach_km: float, ms: int) -> list[tuple]:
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
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(
            "SELECT set_config('statement_timeout', %s, true), set_config('work_mem', %s, true),"
            " set_config('jit', 'off', true)",
            [str(ms), WORK_MEM],
        )
        cursor.execute(_QUERY.format(schema=schema), params)
        return cursor.fetchall()


def _pairs(corner: Corner, met: list[tuple], near: tuple[float, float]) -> list[tuple]:
    """Each meeting as (how far its names are from those typed, metres away, names, point), the
    best first; a quadrant typed on either street must be one of the two's."""
    typed = {street.quadrant for street in corner.streets} - {None}
    found = []
    for first, second, lon, lat in met:
        if typed and not typed & {name.split()[-1].casefold() for name in (first, second)}:
            continue
        loose = sum(
            street.whole.fullmatch(name) is None
            for street, name in zip(corner.streets, (first, second), strict=True)
        )
        away = haversine(Point(*near), Point(lon, lat))
        found.append((loose, away, f"{first} & {second}", (lon, lat)))
    return sorted(found)


def rows(corner: Corner, near: tuple[float, float]) -> list[dict]:
    """The crossings nearest `near` (lon, lat) as the search's rows; none where the streets do not
    cross within reach, or the roads cannot be read in time."""
    found: list[tuple] = []
    until = time.monotonic() + TIMEOUT_MS / 1000
    try:
        for reach in REACH_KM:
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


def named_place(q: str, corner: Corner, ours: list[dict], found: list[dict]) -> dict | None:
    """The place of the name search that is really named what was typed, "Barnes & Noble" or
    "Busboys and Poets": its name whole, or the beginning of it where neither part can only be a
    street. None for one at the crossing, or named for a corner."""
    from core.geocode import plain_name

    def plain(text: str) -> str:
        return plain_name(text.replace("&", " and "))

    typed = plain(q)
    for row in found:
        own = plain(row["name"])
        if row["osm_key"] in _CORNER_KINDS or row["osm_value"] == "bicycle_rental":
            continue
        if own != typed and (corner.sure or not f"{own} ".startswith(f"{typed} ")):
            continue
        here = Point(row["lon"], row["lat"])
        if all(haversine(here, Point(r["lon"], r["lat"])) > AT_CORNER_M for r in ours):
            return row
    return None
