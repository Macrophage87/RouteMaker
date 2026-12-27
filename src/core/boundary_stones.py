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
# What else a search for a stone may say; any other word means another place ("Boundary Stone
# pub", "Boundary Street").
FILLER = frozenset(
    "the of dc d c washington original district columbia federal historic no number intermediate"
    " corner".split()
)
# How near one of ours a Photon row for a stone stands: OpenStreetMap has one 280 ft (85 m) off.
SAME_STONE_M = 150
_OSM_STONE = re.compile(r"boundary (stone|marker)|cornerstone", re.IGNORECASE)


def asked(q: str) -> list[dict] | None:
    """The stones a search is for: one by its number or corner, a side's nine, all 40 for
    "boundary stones", or None when it is for something else."""
    text = re.sub(r"\b([ns][ew])[\s#.-]*([1-9])\b", r"\1 \2", q.casefold())
    words = re.findall(r"[^\W_]+", text)
    side = number = corner = None
    boundary = stone = False
    for i, word in enumerate(words):
        if word == "boundary":
            boundary = True
        elif word in ("cornerstone", "cornerstones"):
            boundary = stone = True
        elif word in QUADRANTS and side is None:
            side = QUADRANTS[word]
        elif word in CORNERS and corner is None:
            corner = word.upper()
        elif re.fullmatch(r"[1-9]", word) and number is None:
            number = word
        elif word in NUMBERS and number is None:
            number = str(NUMBERS.index(word) + 1)
        elif word in ("stone", "stones", "marker", "markers") or (
            # Still being typed: "boundary sto".
            i == len(words) - 1 and len(word) >= 3 and "stones".startswith(word)
        ):
            stone = True
        elif word not in FILLER:
            return None
    if not (boundary and stone):
        return None
    if corner is not None:
        # "North east 4": not a corner, and no side we can be sure of.
        return [s for s in STONES if s["id"] == corner] if side is None and number is None else None
    if side is None:
        return STONES if number is None else [s for s in STONES if s["id"].endswith(number)]
    return [
        s for s in STONES if s["id"] == f"{side}{number}" or not number and s["id"][:-1] == side
    ]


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
            "label": f"{_name(stone)}, {stone['town']}",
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
