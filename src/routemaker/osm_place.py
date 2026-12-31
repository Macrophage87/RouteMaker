"""A named way's line between two cross streets, or a trail's closed bridge, boardwalk, underpass,
ford or tunnel at one place, from OpenStreetMap (v0.31.0; one place, v0.33.1).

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
it, and the one bridge (boardwalk, underpass, ford, tunnel) on a trail within `SPOT_RADIUS_M` of
it is drawn, unless the map already closes it to bicycles. Where there is none, two are about as
near, or the name is found at two places, nothing is drawn.

A blockage at one place on a named way (`near`, v0.56.0), as riders report one ("tree down on the
W&OD near Hunter Mill Road"): a short stretch either side of where the way meets that street, or
of its point nearest that park or landmark.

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
# One structure is drawn only where the next is at least this many times as far: our default,
# unmeasured.
SPOT_CLEAR_RATIO = 2.0
# Two hits of one place further apart than this are two places of that name, so the place is not
# clear: our default, unmeasured.
SPOT_HITS_APART_M = 2000.0
# The trails a park's structure is on (a road's bridge is a road closure). One closed to bicycles
# on the map counts when telling which is meant, but is not drawn: riders are kept off it already.
TRAIL_HIGHWAYS = {"path", "cycleway", "footway", "bridleway", "track", "pedestrian"}
STRUCTURES = ("bridge", "boardwalk", "underpass", "ford", "tunnel")

# A blockage reported at one place is drawn this far either way of it, and a landmark that is no
# street is at most `NEAR_PLACE_M` from the way: our defaults, unmeasured.
NEAR_HALF_M = 75.0
NEAR_PLACE_M = 400.0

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
    if structure in ("underpass", "tunnel"):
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
    elements. None where there is none, where the next is less than `SPOT_CLEAR_RATIO` times as
    far (the place is not clear), or where the one found is closed to bicycles on the map already
    (nothing to close for a rider). Where `way` names a way on the map (a trail, not a park), the
    one found must be on it, and none other may be nearer: a bridge piece often carries no name,
    so a nearer one that does not is not passed over."""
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
    # Pieces of one structure share a node: join them into groups, in the map's id order.
    groups: list[list[dict]] = []
    for w in sorted(ways, key=lambda w: w.get("id") or 0):
        ends = set(w["nodes"])
        touching = [g for g in groups if any(ends & set(o["nodes"]) for o in g)]
        merged = [o for g in touching for o in g] + [w]
        groups = [g for g in groups if g not in touching] + [sorted(merged, key=lambda o: o["id"])]

    def away(group) -> float:
        return min(
            pa._metres(nodes[n], c)
            for w in group
            for n in w["nodes"]
            if n in nodes
            for c in centres
        )

    def on_way(group) -> bool:
        return any(pa._named(w.get("tags") or {}, way) for w in group)

    near = sorted((away(g), i) for i, g in enumerate(groups) if away(g) <= SPOT_RADIUS_M)
    if way and any(
        e.get("type") == "way"
        and (e.get("tags") or {}).get("highway")  # a park's outline of that name is no trail
        and pa._named(e.get("tags") or {}, way)
        for e in elements
    ):
        mine = [(d, i) for d, i in near if on_way(groups[i])]
        if not mine or (near and near[0] != mine[0]):
            return None  # none on the trail here, or one off it nearer: not clear
        near = mine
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
    if any(pa._metres(h, hits[0]) > SPOT_HITS_APART_M for h in hits):
        raise NotClear(f"{place}: more than one place of that name{where}")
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


def _shapes(
    query: str, get_json: GetJson, box: list | None = None
) -> list[tuple[bool, list, float]]:
    """Each search hit as (whether it is a line, its points, how far across), within `box`."""
    params = {"q": query, "format": "json", "limit": "40", "dedupe": "0", "polygon_geojson": "1"}
    if box:
        params.update(viewbox=",".join(f"{v:.5f}" for v in box), bounded="1")
    shapes = []
    for hit in get_json(NOMINATIM + urllib.parse.urlencode(params)) or []:
        shape = hit.get("geojson") or {}
        line = shape.get("type") == "LineString"
        points = shape["coordinates"] if line else [(hit["lon"], hit["lat"])]
        south, north, west, east = map(float, hit.get("boundingbox") or [0] * 4)
        across = pa._metres((west, south), (east, north))
        shapes.append((line, [(float(p[0]), float(p[1])) for p in points], across))
    return shapes


def near(way: str, place: str, area: str, get_json: GetJson) -> list:
    """`NEAR_HALF_M` of the way either side of `place` as [[lon, lat], ...]; NotClear where it is
    not clear. A failed read raises the caller's error."""
    where = f", {area}" if area else ""
    shapes = _shapes(place + where, get_json)
    if any(s[0] for s in shapes):
        shapes = [s for s in shapes if s[0]]  # a street: not a bus stop or shop named for it
    spots = [p for _, points, _ in shapes for p in points]
    if not spots:
        raise NotClear(f"{place}: not found{where}")
    street = shapes[0][0]
    if not street and any(across > 2 * NEAR_PLACE_M for _, _, across in shapes):
        raise NotClear(f"{place}: a town or a large park is not one place{where}")
    if not street and any(pa._metres(p, spots[0]) > SPOT_HITS_APART_M for p in spots):
        raise NotClear(f"{place}: more than one place of that name{where}")

    def round_(points, pad: float) -> list[float]:
        lons, lats = [p[0] for p in points], [p[1] for p in points]
        return [min(lons) - pad, min(lats) - pad, max(lons) + pad, max(lats) + pad]

    centre = [spots[0]]
    if street:
        # A street runs on for miles: the map is read only where it comes nearest the way.
        found = _shapes(way, get_json, round_(spots, SPOT_MARGIN_DEG))
        pairs = sorted(
            (pa._metres(a, b), a, b)
            for line, points, _ in found
            if line
            for b in points
            for a in spots
        )
        if not pairs:
            raise NotClear(f"{way} near {place}: not found{where}")
        centre = list(pairs[0][1:])
        if any(
            away <= pa.CROSSING_NEAR_M and pa._metres(a, centre[0]) > NEAR_HALF_M * 2
            for away, a, _ in pairs
        ):
            raise NotClear(f"{way} meets {place} at more than one place{where}")
        if pairs[0][0] > STREETS_APART_MAX_M / 4:
            raise NotClear(f"{way} is not near {place}{where}")
    box = round_(centre, SPOT_MARGIN_DEG)
    answer = get_json(OSM_MAP + ",".join(f"{v:.5f}" for v in box))
    elements = (answer.get("elements") or []) if isinstance(answer, dict) else []
    # A street that search knows but the map read does not name is no landmark.
    line = pa.stretch_near(
        elements, way, place, [] if street else centre, NEAR_PLACE_M, NEAR_HALF_M
    )
    if line is None:
        raise NotClear(f"{way} near {place}: not clear on the map")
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
    "near",
    "search",
    "spot",
    "structure_at",
]
