"""What a place search asks for: a kind of place ("coffee", "nearest pharmacy", "baño") or a name.

The kinds, their OpenStreetMap tags and their words are one list, place-kinds.json in
frontend/src/lib, which the page reads the same way (placeKinds.ts beside it); both are tested on
the phrases in placeKindsCases.json. A kind is asked for only when the whole phrase is one of its
words: "Park Road" and "Coffee, VA" are names.

Restrooms, drinking water and repair stands come from the map's own file (`own_places`) or not at
all, never from Photon: it leaves out a place with no name, which most of them are, and the file
leaves out those on private land (scripts/build_water_restrooms.py). It is packed small and loaded
once in gunicorn's master (config.gunicorn_conf).
"""

from __future__ import annotations

import json
import logging
import math
import re
import unicodedata
from array import array
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

logger = logging.getLogger(__name__)

LIST_PATH = Path(__file__).resolve().parents[2] / "frontend/src/lib/place-kinds.json"
OWN_PATH = Path(__file__).resolve().parents[2] / "frontend/src/amenity-data/water-restrooms.json"

_LIST = json.loads(LIST_PATH.read_text(encoding="utf-8"))
_ASKS = [re.compile(ask) for ask in _LIST["asks"]]
_PLACE = re.compile(_LIST["place"])
TAGS = {kind: tuple(entry["tags"]) for kind, entry in _LIST["kinds"].items()}
WORDS = {
    word: kind
    for kind, entry in _LIST["kinds"].items()
    for word in (*entry["en"], *entry.get("es", ()))
}
del _LIST


def phrase(q: str) -> str:
    """The words to look up: lower case, no accents, apostrophes or end marks, and none that
    only say "near me"."""
    kept = "".join(
        c
        for c in unicodedata.normalize("NFD", q)
        if c not in "'\u2019.?!" and not unicodedata.category(c).startswith("M")
    )
    words = " ".join(kept.lower().split())
    for ask in _ASKS:
        found = ask.search(words)
        words = found[1] if found else words
    return words


def _singulars(word: str) -> list[str]:
    return [word, re.sub("ies$", "y", word), re.sub("es$", "", word), re.sub("s$", "", word)]


def kind_of(words: str) -> str | None:
    """The kind a whole phrase (`phrase`) asks for, singular or plural, or None."""
    first, *rest = words.replace("-", " ").split(" ")
    if not rest:
        forms = _singulars(first)
    else:
        forms = [
            " ".join([a, *rest[:-1], b]) for a in _singulars(first) for b in _singulars(rest[-1])
        ]
    return next((WORDS[form] for form in forms if form in WORDS), None)


class Asked(NamedTuple):
    kind: str
    words: str
    place: str | None  # "bethesda", for "coffee in Bethesda"


def asked(q: str) -> Asked | None:
    """The kind of place a query asks for, and the place it names to look near; None for a name."""
    words = phrase(q)
    kind = kind_of(words)
    if kind is not None:
        return Asked(kind, words, None)
    for joint in _PLACE.finditer(words):
        head = words[: joint.start()]
        kind = kind_of(head)
        if kind is not None:
            return Asked(kind, head, words[joint.end() :])
    return None


# --- the map's own places --------------------------------------------------------------------

_RESTROOM, _WATER, _STAND, _SHOP = 1, 2, 4, 8
# What each kind takes from the file, and the tag and the name of a place with none.
_SORTS = {
    _RESTROOM: ("amenity", "toilets", "Restroom"),
    _WATER: ("amenity", "drinking_water", "Drinking water"),
    _STAND: ("amenity", "bicycle_repair_station", "Repair stand"),
    _SHOP: ("shop", "bicycle", "Bike shop"),
}
OWN = {"restroom": _RESTROOM, "water": _WATER, "bike_repair": _STAND | _SHOP}


def _sorts(row: dict) -> int:
    # Water that is there and to drink ("p"), as the Water button takes it; "n" is not to drink.
    return (
        (_RESTROOM if "t" in row else 0)
        | (_WATER if row.get("w") == "p" else 0)
        | (_STAND if "rs" in row else 0)
        | (_SHOP if row.get("bs") == 1 else 0)
    )


class _Own(NamedTuple):
    at: array  # lon, lat, lon, lat, ...
    sorts: bytes
    osm: array  # the element's number, a way's negative, 0 for none
    names: dict[int, str]


@lru_cache(maxsize=1)
def own_places() -> _Own | None:
    """The file's places, read once; None where it cannot be read."""
    at, sorts, osm, names = array("d"), bytearray(), array("q"), {}
    try:
        for row in json.loads(OWN_PATH.read_bytes())["points"]:
            lon, lat = float(row["x"]), float(row["y"])
            if name := row.get("n"):
                names[len(sorts)] = str(name)
            at.extend((lon, lat))
            kind, number = row["id"][:1], row["id"][1:]
            osm.append((int(number) * (-1 if kind == "w" else 1)) if number.isdigit() else 0)
            sorts.append(_sorts(row))
    except (OSError, ValueError, KeyError, TypeError):
        logger.warning("place kinds: %s could not be read; it has no places", OWN_PATH)
        return None
    return _Own(at, bytes(sorts), osm, names)


def nearest_own(kind: str, lat: float, lon: float, reach_km: float) -> Iterator[dict] | None:
    """Our own places of a kind within `reach_km`, nearest first, as search rows; None where the
    kind is Photon's to answer."""
    wanted = OWN.get(kind)
    if wanted is None:
        return None
    own = own_places()
    if own is None:
        return iter(())
    # Flat distance, plenty for the order of what is near.
    up = 111.2
    along = up * math.cos(math.radians(lat))
    at = own.at
    near = []
    for i, sorts in enumerate(own.sorts):
        if sorts & wanted:
            away = math.hypot((at[2 * i] - lon) * along, (at[2 * i + 1] - lat) * up)
            if away <= reach_km:
                near.append((away, i))
    near.sort()
    return (_row(own, i, wanted) for _, i in near)


def _row(own: _Own, i: int, wanted: int) -> dict:
    sort = next(bit for bit in _SORTS if bit & wanted & own.sorts[i])
    key, value, plain = _SORTS[sort]
    name = own.names.get(i, plain)
    number = own.osm[i]
    return {
        "name": name,
        "label": name,
        "lon": own.at[2 * i],
        "lat": own.at[2 * i + 1],
        "kind": "other",
        "osm_type": ("W" if number < 0 else "N") if number else None,
        "osm_id": abs(number) or None,
        "osm_key": key,
        "osm_value": value,
        "way_in": None,
    }
