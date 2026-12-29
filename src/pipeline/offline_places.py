"""The named places a phone searches with no signal (Go with no signal; Stephen, 2026-12-03, "Both:
saved places + offline search"): towns, parks, trailheads, stations, food, shops, bike shops,
sights and other named places from the extract, written to `{schema}.offline_place` by the
rebuild and carried in the no-signal squares (`pipeline.offline_squares`), where frontend
lib/offlineSearch.ts finds them by name.

A place is a node, or a closed way (a park, a building) placed at its first node, which lies on
its outline: close enough for a route that ends on the road nearest it. Multipolygon relations
(some large parks) are not read; their paths and streets usually carry the name. Map data only:
nothing about a rider.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

# The place kinds, in the order the pack lists them (`KINDS`); the phone shows each in words.
# A new kind goes last. "fuel" is the newest: a list without it is an older map's, whose gas
# stations are "place" (lib/offlineSearch.ts asBranches).
KINDS = (
    "town", "park", "trailhead", "station", "food", "shop", "bike", "sight", "place", "peak",
    "fuel",
)  # fmt: skip

_TOWN = frozenset(
    {"city", "town", "village", "hamlet", "suburb", "neighbourhood", "quarter", "locality"}
)
_PARK = frozenset({"park", "nature_reserve", "garden", "recreation_ground", "dog_park"})
_FOOD = frozenset(
    {"cafe", "restaurant", "fast_food", "bar", "pub", "ice_cream", "food_court", "biergarten"}
)
_SIGHT = frozenset(
    {
        "attraction",
        "museum",
        "viewpoint",
        "picnic_site",
        "camp_site",
        "zoo",
        "gallery",
        "theme_park",
    }
)
_PLACE_AMENITY = frozenset(
    {
        "school", "college", "university", "library", "hospital", "townhall", "community_centre",
        "place_of_worship", "post_office", "theatre", "arts_centre", "marketplace",
        "ranger_station", "shelter", "toilets", "drinking_water",
    }
)  # fmt: skip
_BIKE_AMENITY = frozenset({"bicycle_rental", "bicycle_repair_station", "bicycle_parking"})
# Longest name kept (characters): a longer one is a description, not a name. Our default.
MAX_NAME = 80


def place_kind(tags: Mapping[str, str]) -> str | None:
    """The kind of a named place a rider might ride to, or None (no name, or nothing to ride to)."""
    name = tags.get("name")
    if not name or len(name) > MAX_NAME:
        return None
    if tags.get("place") in _TOWN:
        return "town"
    if tags.get("highway") == "trailhead":
        return "trailhead"
    if tags.get("railway") in ("station", "halt") or tags.get("public_transport") == "station":
        return "station"
    if tags.get("shop") == "bicycle" or tags.get("amenity") in _BIKE_AMENITY:
        return "bike"
    if tags.get("amenity") in _FOOD:
        return "food"
    if tags.get("leisure") in _PARK or tags.get("boundary") == "national_park":
        return "park"
    if tags.get("tourism") in _SIGHT or tags.get("historic") in (
        "monument",
        "memorial",
        "castle",
        "fort",
    ):
        return "sight"
    if tags.get("natural") == "peak":
        return "peak"
    if "shop" in tags:
        return "shop"
    if tags.get("amenity") == "fuel":
        return "fuel"
    if tags.get("amenity") in _PLACE_AMENITY or tags.get("leisure") in (
        "sports_centre",
        "stadium",
        "marina",
    ):
        return "place"
    return None


@dataclass(frozen=True)
class OfflinePlace:
    name: str
    kind: str
    lon: float
    lat: float


def deduplicated(places: Iterable[OfflinePlace], cell_deg: float = 0.002) -> list[OfflinePlace]:
    """One of each name and kind in a cell of about 200 m (a park mapped as a node and as its
    outline, a station's platforms and building): the first met. Our default."""
    seen: set[tuple[str, str, int, int]] = set()
    out = []
    for place in places:
        key = (
            place.name.casefold(),
            place.kind,
            int(place.lon // cell_deg),
            int(place.lat // cell_deg),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(place)
    return out
