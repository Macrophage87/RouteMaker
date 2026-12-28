"""DC's 40 boundary stones in the place search (the owner, 2026-12-27: "make sure you can find
them in photon too").

OpenStreetMap, and so Photon, lacks some of them, names one for the wrong side, and spells the
rest three ways ("Southwest No. 4 Boundary Marker of the Original District of Columbia"), so
"SW4 boundary stone" found next to nothing. The search answers from the map's own list instead
(frontend/src/lib/boundaryStones.ts; the two files are held equal by a test).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from routemaker.geo import Point, haversine

PATH = Path(__file__).resolve().parent / "geodata" / "boundary-stones.json"
STONES: list[dict] = json.loads(PATH.read_text(encoding="utf-8"))

QUADRANTS = {
    "northeast": "NE",
    "northwest": "NW",
    "southeast": "SE",
    "southwest": "SW",
    "ne": "NE",
    "nw": "NW",
    "se": "SE",
    "sw": "SW",
}
CORNERS = ("north", "south", "east", "west")
NUMBERS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
NUMBERS += tuple("123456789")
# What a row says of a stone nobody will find standing there.
MISSING = {"NE1": "plaque only", "SE7": "in storage", "NW5": "closed to visitors"}
TOWNS = {t for s in STONES for t in s["town"].casefold().split()} - {"washington"}
STONE_WORDS = ("stone", "stones", "marker", "markers")
# What else a search for a stone may say; any other word means another place ("Boundary Stone
# pub", "Boundary Street").
FILLER = {
    *"the of dc d c washington original district columbia federal historic".split(),
    *"no number intermediate corner in near me nearby".split(),
    *" ".join(MISSING.values()).split(),
}
# How near one of ours a Photon row for a stone stands: OpenStreetMap has one 280 ft (85 m) off.
SAME_STONE_M = 150
_OSM_STONE = re.compile(r"boundary (stone|marker)|cornerstone", re.IGNORECASE)


def _words(q: str) -> list[str]:
    """Its words, with "S.W. 4", "sw4" and "south west 4" all as a side, then a number."""
    text = re.sub(r"['\u2019]s\b", "", q.casefold())
    text = re.sub(r"\b([ns])\.\s?([ew])\b", r"\1\2", text)
    text = re.sub(r"\b(north|south)[\s-]+(east|west)\b", r"\1\2", text)
    return re.findall(r"[^\W\d_]+|\d+", text)


def asked(q: str) -> list[dict] | None:
    """The stones a search is for: one by its number or corner, a side's or a town's, all 40 for
    "boundary stones", or None when it is for something else."""
    words = _words(q)
    side = number = corner = None
    boundary = stone = cornerstone = False
    towns = set()
    for i, word in enumerate(words):
        # The last word may still be being typed: "boundary sto", "boundary stone northe".
        last = i == len(words) - 1
        if word == "boundary":
            boundary = True
        elif word in ("cornerstone", "cornerstones"):
            cornerstone = True
        elif word in QUADRANTS and side is None:
            side = QUADRANTS[word]
        elif word in CORNERS and corner is None:
            corner = word.upper()
        elif word in NUMBERS and number is None:
            number = str(NUMBERS.index(word) % 9 + 1)
        elif word in STONE_WORDS or (
            last and len(word) >= 3 and any(w.startswith(word) for w in STONE_WORDS)
        ):
            stone = True
        elif word in TOWNS:
            towns.add(word)
        elif word not in FILLER and not (
            last and any(w.startswith(word) for w in (*QUADRANTS, *CORNERS, *TOWNS))
        ):
            return None
    # "Cornerstone" alone is a church or a bank.
    if not (boundary and (stone or cornerstone) or cornerstone and corner and not side):
        return None
    if corner:
        return None if side or number else [s for s in STONES if s["id"] == corner]
    found = [
        s
        for s in STONES
        if (not side or s["id"][:-1] == side) and (not number or s["id"][-1] == number)
    ]
    # A town typed with a stone's own name only says where it is.
    in_town = [s for s in found if towns & set(s["town"].casefold().split())]
    return in_town or found


def _name(stone: dict) -> str:
    own = stone["id"]
    place = f"{own.capitalize()} corner" if own.lower() in CORNERS else f"{own[:2]} {own[2:]}"
    return f"Boundary stone, {place}"


def rows(stones: list[dict], near: tuple[float, float] | None) -> list[dict]:
    """The stones as the search's rows, nearest `near` (lon, lat) first where one is given."""
    if near is not None:
        stones = sorted(stones, key=lambda s: haversine(Point(*near), Point(*s["at"])))
    return [
        {
            "name": _name(stone),
            "label": ", ".join(
                filter(None, (_name(stone), stone["town"], MISSING.get(stone["id"])))
            ),
            "lon": stone["at"][0],
            "lat": stone["at"][1],
            "kind": "other",
            "osm_type": None,
            "osm_id": None,
            "osm_key": "historic",
            "osm_value": "boundary_stone",
            "way_in": None,
        }
        for stone in stones
    ]


def is_one(row: dict) -> bool:
    """Whether a Photon row is one of the 40."""
    here = Point(row["lon"], row["lat"])
    return _OSM_STONE.search(row["name"]) is not None and any(
        haversine(here, Point(*s["at"])) < SAME_STONE_M for s in STONES
    )
