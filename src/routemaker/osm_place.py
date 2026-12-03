"""A named way's line between two cross streets, or a trail's closed bridge, boardwalk, underpass
or ford at one place, from OpenStreetMap (v0.31.0; one place, v0.33.1).

What `scripts/park_alerts.py between` and the closure agent (`core.closure_agent`) share: each
cross street is looked up in Nominatim within the area, the pair of hits nearest each other
(at most `STREETS_APART_MAX_M` apart) is taken as the place, OpenStreetMap's own map call is
read round the two, and `park_alerts.stretch_between` draws the way from where it meets one
street to where it meets the other. The way may be a trail or a road: the drawing only follows
the ways whose name holds it. Where any step finds nothing the place is not clear, and nothing
is drawn.

A closure at one place (`spot`, v0.33.1): the owner, 2026-12-03, on Fairfax's park alerts
("The bridge at Pimmit View Park at the end of Storm Dr. will remain closed") going unplaced
because they name no second place. The place is looked up the same way, the map is read round
it, and the one bridge (boardwalk, underpass, ford) on a way a bicycle may use within
`SPOT_RADIUS_M` of it is drawn. Where there is none, or two are about as near, nothing is drawn.

No network here: `get_json(url)` is the caller's, so the tests pass saved answers.
"""

from __future__ import annotations

import urllib.parse
from collections.abc import Callable

from . import park_alerts as pa

NOMINATIM = "https://nominatim.openstreetmap.org/search?"
OSM_MAP = "https://api.openstreetmap.org/api/0.6/map.json?bbox="
# Two cross streets of one closure are at most this far apart (the same name elsewhere in the
# area is another street): our default.
STREETS_APART_MAX_M = 8000.0
# The map is read this far round the two streets, about 0.4 mi: our default.
MARGIN_DEG = 0.006

# A one-place closure's structure is at most this far from the place's search hit (a street's
# middle, a park's): our default, unmeasured.
SPOT_RADIUS_M = 600.0
# The map is read this far round a one-place closure's hits (about 0.43 mi east-west), so all
# within `SPOT_RADIUS_M` is read.
SPOT_MARGIN_DEG = 0.008
# One structure is drawn only where the next is at least this many times as far: our default.
SPOT_CLEAR_RATIO = 2.0
# Two hits of one place further apart than this from the first are another place of that name.
SPOT_HITS_APART_M = 2000.0
# The trails a park's structure is on (a road's bridge is a road closure). One closed to bicycles
# on the map counts when telling which is meant, but is not drawn: riders are kept off it already.
TRAIL_HIGHWAYS = {"path", "cycleway", "footway", "bridleway", "track", "pedestrian"}
STRUCTURES = ("bridge", "boardwalk", "underpass", "ford")

GetJson = Callable[[str], object]


class NotClear(ValueError):
    """The place could not be found on the map: nothing is drawn."""


def search(query: str, get_json: GetJson) -> list[tuple[float, float]]:
    params = {"q": query, "format": "json", "limit": "8"}
    found = get_json(NOMINATIM + urllib.parse.urlencode(params))
    return [(float(hit["lon"]), float(hit["lat"])) for hit in found or []]


def between(way: str, first: str, second: str, area: str, get_json: GetJson) -> list:
    """The way's line from `first` to `second` as [[lon, lat], ...]; NotClear where the place is
    not clear. A failed read raises the caller's error (OSError and the like)."""
    where = f", {area}" if area else ""
    hits = [search(street + where, get_json) for street in (first, second)]
    way_hits = search(way + where, get_json)

    def off_way(point) -> float:
        # How far the point is from the way's nearest search hit (0 where none was found).
        return min((pa._metres(point, t) for t in way_hits), default=0.0)

    # The pair of streets nearest each other and the way: the two of this one place.
    pairs = sorted(
        (pa._metres(a, b) + off_way(a) + off_way(b), pa._metres(a, b), a, b)
        for a in hits[0]
        for b in hits[1]
        if pa._metres(a, b) <= STREETS_APART_MAX_M
    )
    if not pairs:
        raise NotClear(f"{first} and {second}: not found near each other{where}")
    points = [pairs[0][2], pairs[0][3]]
    bbox = (
        min(p[0] for p in points) - MARGIN_DEG,
        min(p[1] for p in points) - MARGIN_DEG,
        max(p[0] for p in points) + MARGIN_DEG,
        max(p[1] for p in points) + MARGIN_DEG,
    )
    answer = get_json(OSM_MAP + ",".join(f"{v:.5f}" for v in bbox))
    elements = (answer.get("elements") or []) if isinstance(answer, dict) else []
    line = pa.stretch_between(elements, way, first, second)
    if line is None:
        raise NotClear(f"{way} between {first} and {second}: not clear on the map")
    return line


def _is(structure: str, tags: dict) -> bool:
    bridge = str(tags.get("bridge", "no")).lower()
    if structure == "boardwalk":
        return bridge == "boardwalk" or str(tags.get("boardwalk", "no")).lower() == "yes"
    if structure == "bridge":
        return bridge not in ("no", "", "boardwalk")
    if structure == "underpass":
        return str(tags.get("tunnel", "no")).lower() not in ("no", "")
    if structure == "ford":
        return str(tags.get("ford", "no")).lower() not in ("no", "")
    return False


def _trail(tags: dict) -> bool:
    return tags.get("highway") in TRAIL_HIGHWAYS


def _no_bicycles(tags: dict) -> bool:
    return str(tags.get("bicycle", "")).lower() == "no"


def structure_at(elements: list[dict], structure: str, way: str, centres: list) -> list | None:
    """The one `structure` on a trail within `SPOT_RADIUS_M` of any of `centres`, as
    [[lon, lat], ...] (its pieces joined where they share a node), from OpenStreetMap's own
    elements. Where `way` names one, only those on it are taken (a park's name, which no trail
    holds, takes them all). None where there is none, where the next is less than
    `SPOT_CLEAR_RATIO` times as far (the place is not clear), or where the one found is closed to
    bicycles on the map already (nothing to close for a rider)."""
    nodes = {
        e["id"]: (float(e["lon"]), float(e["lat"]))
        for e in elements
        if e.get("type") == "node" and "lat" in e
    }
    ways = [
        w
        for w in elements
        if w.get("type") == "way"
        and len([n for n in w.get("nodes") or [] if n in nodes]) >= 2
        and _trail(w.get("tags") or {})
        and _is(structure, w.get("tags") or {})
    ]
    named = [w for w in ways if way and pa._named(w.get("tags") or {}, way)]
    ways = named or ways
    # Pieces of one structure share a node: join them into groups.
    groups: list[list[dict]] = []
    for w in ways:
        ends = set(w["nodes"])
        touching = [g for g in groups if any(ends & set(o["nodes"]) for o in g)]
        merged = [w] + [o for g in touching for o in g]
        groups = [g for g in groups if g not in touching] + [merged]

    def away(group) -> float:
        return min(
            pa._metres(nodes[n], c)
            for w in group
            for n in w["nodes"]
            if n in nodes
            for c in centres
        )

    near = sorted((away(g), i) for i, g in enumerate(groups) if away(g) <= SPOT_RADIUS_M)
    if not near:
        return None
    if len(near) > 1 and near[1][0] < SPOT_CLEAR_RATIO * max(near[0][0], 1.0):
        return None
    group = groups[near[0][1]]
    if all(_no_bicycles(w.get("tags") or {}) for w in group):
        return None
    # Its pieces end to end: the first piece, then each that meets an end so far.
    pieces = [[n for n in w["nodes"] if n in nodes] for w in group]
    line = pieces.pop(0)
    while pieces:
        for i, ids in enumerate(pieces):
            if ids[0] == line[-1]:
                line += ids[1:]
            elif ids[-1] == line[-1]:
                line += ids[-2::-1]
            elif ids[-1] == line[0]:
                line = ids[:-1] + line
            elif ids[0] == line[0]:
                line = ids[:0:-1] + line
            else:
                continue
            pieces.pop(i)
            break
        else:
            break  # a piece meeting the others mid-way: the joined line is enough to close it
    return [[round(nodes[n][0], 7), round(nodes[n][1], 7)] for n in line]


def spot(structure: str, way: str, place: str, area: str, get_json: GetJson) -> list:
    """The closed `structure` at `place` (on `way` where it names a trail) as [[lon, lat], ...];
    NotClear where it is not clear. A failed read raises the caller's error."""
    if structure not in STRUCTURES:
        raise NotClear(f"{structure!r}: not a structure drawn at one place")
    where = f", {area}" if area else ""
    hits = search(place + where, get_json)
    if not hits:
        raise NotClear(f"{place}: not found{where}")
    hits = [h for h in hits if pa._metres(h, hits[0]) <= SPOT_HITS_APART_M]
    pad = SPOT_MARGIN_DEG
    bbox = (
        min(p[0] for p in hits) - pad,
        min(p[1] for p in hits) - pad,
        max(p[0] for p in hits) + pad,
        max(p[1] for p in hits) + pad,
    )
    answer = get_json(OSM_MAP + ",".join(f"{v:.5f}" for v in bbox))
    elements = (answer.get("elements") or []) if isinstance(answer, dict) else []
    line = structure_at(elements, structure, way, hits)
    if line is None:
        raise NotClear(f"the {structure} at {place}: not clear on the map")
    return line


def length_m(line: list) -> float:
    return sum(pa._metres(a, b) for a, b in zip(line, line[1:], strict=False))


__all__ = [
    "NotClear",
    "SPOT_RADIUS_M",
    "STREETS_APART_MAX_M",
    "STRUCTURES",
    "between",
    "length_m",
    "search",
    "spot",
    "structure_at",
]
