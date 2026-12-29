"""A mile along a trail, and a trail at a town, for the place search: "C&O mile 14", "mile 7
Capital Crescent Trail", "Capital Crescent Trail at Bethesda" (the owner, 2026-12-29: "Add any
other relevant forms of indexing").

A mile is the map's own (trail-miles.json, as the mile markers are drawn from): the post there,
else the place on the trail's line (`park_alerts.trail_lines`). A trail at a town is the nearest
point of the trail's ways to it (`offline_way`). A trail's short name is the initials of its own:
the C&O, the W&OD, the CCT and the MBT are nobody's list. Nothing typed is logged.
"""

from __future__ import annotations

import json
import logging
import math
import re
from functools import lru_cache
from typing import NamedTuple

from django.conf import settings
from django.db import DatabaseError, connection, transaction

from pipeline.schema import validate_schema_name
from routemaker import park_alerts
from routemaker.geo import Point, haversine

logger = logging.getLogger(__name__)

# How far from a town's middle its trail may pass, km (about 3 mi), and the read's longest, ms.
# Our defaults.
TOWN_REACH_KM = 5
TIMEOUT_MS = 700
# Two trails of one name's miles this near each other are one place: the C&O is mapped as the
# Canal Trail and as the Canal Towpath.
SAME_SPOT_M = 500
MOST = 2
# How long a stretch is cut to find the place at its end, miles.
CUT_MI = 0.01

SMALL = frozenset({"and", "of", "the"})
KINDS = frozenset({"trail", "towpath", "canal", "greenway", "path"})

_NUMBER = r"#?(?P<mile>\d{1,3}(?:\.\d+)?)"
_MILE = r"(?:mile(?:\s?(?:post|marker))?|mm|mp)"
_ASKED = (
    re.compile(rf"(?P<trail>.+?),?\s+(?:at\s+)?{_MILE}\s*{_NUMBER}", re.IGNORECASE),
    re.compile(
        rf"{_MILE}\s*{_NUMBER},?\s+(?:(?:of|on|along)\s+)?(?P<trail>.+)",
        re.IGNORECASE,
    ),
)
_AT = re.compile(r"(?P<trail>.+?)\s+(?:at|in|near)\s+(?P<town>.+)", re.IGNORECASE)


def _words(text: str) -> list[str]:
    spaced = re.sub(r"['\u2019]", "", text.casefold()).replace("&", " and ")
    return [w for w in re.findall(r"\w+", spaced) if w != "the"]


def _core(words: list[str]) -> list[str]:
    """A name's words without the kind of trail it ends with."""
    end = len(words)
    while end > 0 and words[end - 1] in KINDS:
        end -= 1
    return words[:end]


def _initials(words: list[str]) -> str:
    return "".join(w[0] for w in words if w not in SMALL)


def is_short_for(text: str, name: str) -> bool:
    """Whether `text` is a trail's name by its initials, with or without its kind: "CCT", "W&OD
    Trail" and "C and O canal". Two letters or more."""
    typed = "".join(w for w in _core(_words(text)) or _words(text) if w not in SMALL)
    own = _words(name)
    return len(typed) > 1 and typed in {
        _initials(own[:end]) for end in range(len(_core(own)), len(own) + 1)
    }


def fit(text: str, name: str) -> int | None:
    """How well `text` names the trail: 0 by its initials or its whole name, with or without its
    kind; 1 by its first words; None where it does not."""
    typed, own = _words(text), _words(name)
    bare = _core(typed)
    if is_short_for(text, name) or bare and (own == typed or _core(own) == bare):
        return 0
    return 1 if bare and own[: len(typed)] == typed else None


@lru_cache(maxsize=1)
def _miles() -> dict:
    """The mile file, read once: {"trails": [...], "markers": [...]}, empty where it cannot be."""
    try:
        data = json.loads(park_alerts.TRAIL_MILES.read_text(encoding="utf-8"))
        return {"trails": list(data["trails"]), "markers": list(data["markers"])}
    except (OSError, ValueError, KeyError, TypeError):
        logger.warning("place search: the trail mile file could not be read")
        return {"trails": [], "markers": []}


@lru_cache(maxsize=1)
def _names() -> tuple[str, ...]:
    data = _miles()
    return tuple(sorted({t["n"] for t in data["trails"]} | {m["t"] for m in data["markers"]}))


def whole_name(text: str) -> str | None:
    """The whole name of a trail typed by its initials ("CCT"), where only one trail with miles
    has them."""
    found = [name for name in _names() if is_short_for(text, name)]
    return found[0] if len(found) == 1 else None


def _row(name: str, lon: float, lat: float, value: str, kind: str = "other") -> dict:
    return {
        "name": name,
        "label": name,
        "lon": round(lon, 6),
        "lat": round(lat, 6),
        "kind": kind,
        "osm_type": None,
        "osm_id": None,
        "osm_key": None,
        "osm_value": value,
        "way_in": None,
    }


# --- a mile ----------------------------------------------------------------------------------


def _at_mile(name: str, mile: float) -> tuple[float, float] | None:
    """Where a trail's mile is, (lon, lat); None past its end, or where two of its sections are
    numbered alike."""
    data = _miles()
    for post in data["markers"]:
        if post["t"] == name and post["m"] == mile:
            return post["x"], post["y"]
    low = name.casefold()
    source = next((k for k, (own, *_) in park_alerts.MILE_TRAILS.items() if own in low), name)
    # The stretch from the mile on begins there; at the trail's end, the one up to it ends there.
    for first, last, end in ((mile, mile + CUT_MI, 0), (mile - CUT_MI, mile, -1)):
        lines = park_alerts.trail_lines(source, first, last, data)
        if lines:
            return tuple(lines[0][end])
    return None


def mile_rows(q: str, near: tuple[float, float] | None) -> list[dict]:
    """The mile a search asks for as the search's rows, the trail named best and
    nearest `near` (lon, lat) first; none for anything else, or a mile the trail does not have."""
    asked = next(filter(None, (ask.fullmatch(q.strip()) for ask in _ASKED)), None)
    if asked is None:
        return []
    mile = float(asked["mile"])
    found = []
    for name in _names():
        how = fit(asked["trail"], name)
        if how is not None and (at := _at_mile(name, mile)):
            away = haversine(Point(*near), Point(*at)) if near else 0.0
            found.append((how, away, name, at))
    kept: list[tuple] = []
    for _, _, name, at in sorted(found):
        if all(haversine(Point(*at), Point(*other)) > SAME_SPOT_M for _, other in kept):
            kept.append((name, at))
    return [_row(f"{name} mile {mile:g}", *at, "trail_mile") for name, at in kept[:MOST]]


# --- a trail at a town -----------------------------------------------------------------------


class At(NamedTuple):
    trail: str
    town: str


def at_town(q: str) -> At | None:
    """The trail and the town of "Capital Crescent Trail at Bethesda", or None: the first is
    called a trail, or is one's initials."""
    asked = _AT.fullmatch(q.strip())
    if asked is None:
        return None
    words = _words(asked["trail"])
    trail = words[-1:] and words[-1] in KINDS - {"canal"} and _core(words)
    if not trail and not any(is_short_for(asked["trail"], name) for name in _names()):
        return None
    return At(asked["trail"], asked["town"])


# Each trail's nearest point to the town, by its name; the reading of the name is ours, not the
# database's.
_QUERY = """
WITH town AS (SELECT ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326) AS p),
near AS MATERIALIZED (
    SELECT w.name, w.geometry FROM {schema}.offline_way AS w
    WHERE w.geometry && ST_MakeEnvelope(%(west)s, %(south)s, %(east)s, %(north)s, 4326)
      AND w.name ~* %(kinds)s
)
SELECT DISTINCT ON (near.name) near.name, ST_X(c.p), ST_Y(c.p)
FROM near, town, LATERAL (SELECT ST_ClosestPoint(near.geometry, town.p) AS p) AS c
ORDER BY near.name, ST_Distance(c.p::geography, town.p::geography)
"""


def town_rows(asked: At, town: dict) -> list[dict]:
    """The trail's nearest point to the town found, as the search's row; none where no trail so
    named passes within TOWN_REACH_KM, or the ways cannot be read in time."""
    lon, lat = town["lon"], town["lat"]
    dlat = TOWN_REACH_KM / 111.32
    dlon = dlat / math.cos(math.radians(lat))
    schema = validate_schema_name(settings.SEGMENT_SCHEMA_LIVE)
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "SELECT set_config('statement_timeout', %s, true), set_config('jit', 'off', true)",
                [str(TIMEOUT_MS)],
            )
            cursor.execute(
                _QUERY.format(schema=schema),
                {
                    "lon": lon,
                    "lat": lat,
                    "west": lon - dlon,
                    "east": lon + dlon,
                    "south": lat - dlat,
                    "north": lat + dlat,
                    "kinds": rf"\m({'|'.join(sorted(KINDS))})\M",
                },
            )
            read = cursor.fetchall()
    except DatabaseError as error:
        # Its kind alone: the message may hold the words typed.
        logger.warning("place search: a trail could not be read: %s", type(error).__name__)
        return []
    here = Point(lon, lat)
    found = sorted(
        (how, haversine(here, Point(x, y)), name, (x, y))
        for name, x, y in read
        if (how := fit(asked.trail, name)) is not None
    )
    return [
        _row(f"{name} at {town['name']}", *at, "trail_place", "trail")
        for _, away, name, at in found[:1]
        if away <= TOWN_REACH_KM * 1000
    ]
