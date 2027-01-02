"""The map's areas: where routes may be planned and the map is drawn.

The map was one box (`settings.COVERAGE_BBOX`, DC to Baltimore). It can now be
several (`settings.COVERAGE_AREAS`, by name), each its own island of roads: a
box spanning DC and Southwest Florida would take in everything between them, so
each area is kept as its own box and a point is covered when it is in any of
them. The first area is the home area, `COVERAGE_BBOX`, which the District's
and Maryland's own data (transit, closures, mass rides) is for.

A route never spans two areas: its points must all be in one
(`one_area`), and no road joins them anyway.

Southwest Florida is such an island until the rest of Florida is served beside it; then roads
join it to the home area and the settings make it a joined area (`settings.JOINED_WITH`).

An area may be more than one box. A joined area (`settings.COVERAGE_JOINED`;
Virginia, Stephen 2026-12-08) is more of the home map beyond the home box, its
roads joined to the home area's: its boxes are the home area's too, so a point in
any of them is in the home area and a route runs from DC into Virginia.

A joined area's roads are clipped to its outline, not its boxes, so what a point is judged by
(`inside`) is the outline too: a town in a box's corner, with no roads on the map, is outside
(Allentown beside Philadelphia's area). The map greys out the land outside (`land_beyond`).
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterable, Sequence
from functools import lru_cache
from pathlib import Path

Box = tuple[float, float, float, float]


def _settings():
    from django.conf import settings

    return settings


HOME = "dc-baltimore"


def joined() -> dict[str, tuple[Box, ...]]:
    """The joined areas served, {name: their boxes}: more of the home area, beyond its box."""
    found = getattr(_settings(), "COVERAGE_JOINED", None) or {}
    return {name: tuple(tuple(b) for b in area["boxes"]) for name, area in found.items()}


def area_boxes() -> dict[str, tuple[Box, ...]]:
    """{name: (box, ...)}, the home area first: the home box (always `COVERAGE_BBOX`, so a
    setting that moves it moves it here too) and the joined areas' boxes, then one box for
    each later area."""
    home = [tuple(_settings().COVERAGE_BBOX)]
    for boxes_of in joined().values():
        home.extend(boxes_of)
    found: dict[str, tuple[Box, ...]] = {HOME: tuple(home)}
    for name, box in (getattr(_settings(), "COVERAGE_AREAS", None) or {}).items():
        if name != HOME:
            found[name] = (tuple(box),)
    return found


def areas() -> dict[str, Box]:
    """{name: (west, south, east, north)}, the home area first: each area's one rectangle,
    the rectangle around its boxes (only the home box while no joined area is served)."""
    return {name: _around(boxes_of) for name, boxes_of in area_boxes().items()}


def _around(chosen: Sequence[Box]) -> Box:
    return (
        min(b[0] for b in chosen),
        min(b[1] for b in chosen),
        max(b[2] for b in chosen),
        max(b[3] for b in chosen),
    )


def area_names() -> list[str]:
    """The configured areas' names in words, the home area first ("Washington, DC to
    Baltimore", "Virginia", "Southwest Florida"): `settings.COVERAGE_AREA_LABELS` and
    `JOINED_AREA_LABELS`, or the area's own name where it has none. A joined area is named
    after the home area's."""
    labels = getattr(_settings(), "COVERAGE_AREA_LABELS", None) or {}
    joined_labels = getattr(_settings(), "JOINED_AREA_LABELS", None) or {}
    names = [labels.get(HOME, HOME)]
    names += [joined_labels.get(name, name) for name in joined()]
    names += [labels.get(name, name) for name in areas() if name != HOME]
    return names


def boxes() -> list[Box]:
    """Every box of every area, the home box first."""
    return [box for boxes_of in area_boxes().values() for box in boxes_of]


def in_box(box: Sequence[float], lon: float, lat: float) -> bool:
    west, south, east, north = box
    return west <= lon <= east and south <= lat <= north


def area_of(lon: float, lat: float) -> str | None:
    """The name of the area the point is in, or None outside them all."""
    for name, boxes_of in area_boxes().items():
        if any(in_box(box, lon, lat) for box in boxes_of):
            return name
    return None


def joined_area_of(lon: float, lat: float) -> str | None:
    """The joined area the point is in (beyond the home box), or None: `area_of` counts a
    joined area as the home area, for what needs to know which part it is (trail links)."""
    if in_box(_settings().COVERAGE_BBOX, lon, lat):
        return None
    found = [
        name
        for name, boxes_of in joined().items()
        if any(in_box(box, lon, lat) for box in boxes_of)
    ]
    if len(found) > 1:
        # Joined areas' boxes overlap (Virginia's north box reaches western Maryland and
        # West Virginia): the area whose outline holds the point wins; in neither outline (the
        # outlines fill the overlap, so only a made-up one), the first listed.
        from django.contrib.gis.geos import Point

        config = getattr(_settings(), "COVERAGE_JOINED", None) or {}
        for name in found:
            outline = config[name].get("outline")
            if outline and _outline_shape(str(outline)).covers(Point(lon, lat)):
                return name
    return found[0] if found else None


_outlines = threading.local()


def _outline_shape(path: str):
    """The outline, prepared for quick point tests, with GeoDjango's GEOS: the api image has
    it, while shapely is only in the pipeline image. One per thread, since a prepared
    geometry builds its index on first use and is not safe to share."""
    from django.contrib.gis.geos import GEOSGeometry

    kept = getattr(_outlines, "kept", None)
    if kept is None:
        kept = _outlines.kept = {}
    if path not in kept:
        kept[path] = GEOSGeometry(json.dumps(outline_geometry(path))).prepared
    return kept[path]


def box_of(lon: float, lat: float) -> Box | None:
    """The rectangle of the area the point is in (`areas`), or None outside them all."""
    name = area_of(lon, lat)
    return None if name is None else areas()[name]


def inside(lon: float, lat: float) -> bool:
    """Whether the map has the ground at the point: in the home box, in a joined area's
    outline, or in a later area's box."""
    if in_box(_settings().COVERAGE_BBOX, lon, lat):
        return True
    name = area_of(lon, lat)
    if name != HOME:
        return name is not None
    outlined = _joined_outlines()
    if outlined is None:
        return True
    from django.contrib.gis.geos import Point

    return _home_ground(*outlined)[1].covers(Point(lon, lat))


def _joined_outlines() -> tuple[tuple[Box, ...], tuple[str, ...]] | None:
    """The home area as its road clip takes it: (boxes, outline paths), a joined area with no
    outline by its boxes; None while no joined area has an outline."""
    chosen, outlines = [tuple(_settings().COVERAGE_BBOX)], []
    for area in (getattr(_settings(), "COVERAGE_JOINED", None) or {}).values():
        if area.get("outline"):
            outlines.append(str(area["outline"]))
        else:
            chosen.extend(tuple(b) for b in area["boxes"])
    return (tuple(chosen), tuple(outlines)) if outlines else None


def _home_ground(chosen: tuple[Box, ...], outlines: tuple[str, ...]):
    """(rings, prepared): the union of the boxes and outlines, by its outer edges only. A gap
    it surrounds is open water (Delaware Bay, the James), so a point there is taken. One per
    thread, as `_outline_shape`."""
    from django.contrib.gis.geos import GEOSGeometry, MultiPolygon, Polygon

    kept = getattr(_outlines, "ground", None)
    if kept is None or kept[0] != (chosen, outlines):
        shapes = [Polygon.from_bbox(box) for box in chosen]
        shapes += [GEOSGeometry(json.dumps(outline_geometry(path))) for path in outlines]
        union = shapes[0]
        for shape in shapes[1:]:
            union = union.union(shape)
        parts = [union] if union.geom_type == "Polygon" else list(union)
        filled = MultiPolygon([Polygon(part.exterior_ring) for part in parts])
        rings = [_counter_clockwise([list(p) for p in part.exterior_ring]) for part in parts]
        kept = _outlines.ground = ((chosen, outlines), (rings, filled.prepared))
    return kept[1]


def _counter_clockwise(ring: list[list[float]]) -> list[list[float]]:
    twice = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:], strict=False))
    return ring if twice > 0 else ring[::-1]


def one_area(points: Iterable[Sequence[float]]) -> str | None:
    """The one area every point is in, or None when a point is outside them all
    or the points are in two areas."""
    found: str | None = None
    for p in points:
        name = area_of(p[0], p[1])
        if name is None or (found is not None and name != found):
            return None
        found = name
    return found


def box_meeting(west: float, south: float, east: float, north: float) -> Box | None:
    """The rectangle of the area (`areas`) whose boxes the rectangle reaches into, or None
    when it reaches none. The areas are far apart, so a tile or a map view from zoom 7 in
    reaches at most one (wider tiles are not cut to it: `core.stress_tiles.SPINES`); the
    rectangle, not the box, so a tile across two boxes of one area is not cut at the seam
    between them."""
    for name, boxes_of in area_boxes().items():
        for b_west, b_south, b_east, b_north in boxes_of:
            if not (east < b_west or west > b_east or north < b_south or south > b_north):
                return areas()[name]
    return None


def envelope(selected: Iterable[Box] | None = None) -> Box:
    """The one rectangle around the areas: only for a tool that takes a single box
    and whose answer is then checked against `inside`."""
    return _around(list(selected) if selected is not None else boxes())


def polygon_geojson(selected: Iterable[Box] | None = None, outlines: Iterable[dict] = ()) -> str:
    """The areas as one GeoJSON MultiPolygon Feature, for the tools that clip to a
    polygon (`osmium extract --polygon`, `pmtiles extract --region`): one polygon per box,
    then the polygons of each outline given (a GeoJSON Polygon or MultiPolygon geometry; a
    joined area's, `outline_geometry`)."""
    chosen = list(selected) if selected is not None else boxes()
    rings = [[[[w, s], [e, s], [e, n], [w, n], [w, s]]] for (w, s, e, n) in chosen]
    for geometry in outlines:
        if geometry["type"] == "Polygon":
            rings.append(geometry["coordinates"])
        else:
            rings.extend(geometry["coordinates"])
    return json.dumps(
        {
            "type": "Feature",
            "properties": {},
            "geometry": {"type": "MultiPolygon", "coordinates": rings},
        }
    )


def outline_geometry(path) -> dict:
    """A joined area's outline file (a GeoJSON Feature, or a bare geometry) as its geometry."""
    found = json.loads(Path(path).read_text())
    return found.get("geometry", found) if found.get("type") == "Feature" else found


def area_rings() -> list[list[list[float]]]:
    """The areas' edges as closed rings of [lon, lat], counter-clockwise, the home area first:
    what `inside` judges by (`core.api.coverage_geometry`). The home area is the outer edges of its
    box and the joined areas' outlines together, with no seam between them; a later area is its
    box."""
    rings: list[list[list[float]]] = []
    outlined = _joined_outlines()
    for name, boxes_of in area_boxes().items():
        if name == HOME and outlined is not None:
            rings.extend(_home_ground(*outlined)[0])
        else:
            rings.extend(union_rings(boxes_of))
    return rings


# The land the areas are laid over, by scripts/areas/build_land.py (public domain).
LAND = Path(__file__).resolve().parents[1] / "core" / "geodata" / "land.geojson"
# The rest of the hemisphere's, coarse, for the widest zooms (the same script).
LAND_WORLD = LAND.with_name("land-world.geojson")
# How far past the areas' rectangle each shore is given, degrees: past LAND_NEAR a coarser one will
# do, and past LAND_FAR, seen only from far out, LAND_WORLD's.
LAND_FAR, LAND_NEAR = 8.0, 1.0
LAND_FAR_SIMPLIFY = 0.03


def land_beyond() -> dict[str, list]:
    """What the map greys out: the land outside the areas (`land`, polygons), and the areas' edges
    where they run over land (`edge`, lines). Open water is neither, so it is drawn as the water it
    is (the owner, 2026-12-27: "We obviously aren't biking here, but show the water"). Points on it
    are still judged by `inside`."""
    rings = area_rings()
    return _land_beyond(json.dumps(rings), envelope())


@lru_cache(maxsize=2)
def _land_beyond(rings: str, around: Box) -> dict[str, list]:
    from django.contrib.gis.geos import GEOSGeometry, Polygon

    def view(pad: float) -> Polygon:
        west, south, east, north = around
        return Polygon.from_bbox((west - pad, south - pad, east + pad, north + pad))

    land = GEOSGeometry(json.dumps(outline_geometry(LAND))).intersection(view(LAND_FAR))
    # The two overlap a little and are joined, so no line shows where the coarser shore starts.
    far = land.difference(view(LAND_NEAR - 0.05)).simplify(LAND_FAR_SIMPLIFY, True)
    world = GEOSGeometry(json.dumps(outline_geometry(LAND_WORLD)))
    world = world.difference(view(LAND_FAR - 0.05))
    land = land.intersection(view(LAND_NEAR)).union(far).union(world)
    beyond, edge = land, []
    for ring in json.loads(rings):
        ground = Polygon(ring)
        beyond = beyond.difference(ground)
        edge.extend(_parts(ground.boundary.intersection(land).merged, "LineString"))
    return {
        "land": [_rounded(part.coords) for part in _parts(beyond, "Polygon")],
        "edge": [_rounded(part.coords) for part in edge],
    }


def _parts(geometry, kind: str) -> list:
    if geometry.geom_type == kind:
        return [] if geometry.empty else [geometry]
    if geometry.geom_type.startswith("Multi") or geometry.geom_type == "GeometryCollection":
        return [part for one in geometry for part in _parts(one, kind)]
    return []


def _rounded(coordinates):
    """To about 10 m, the outlines' own detail being coarser."""
    if isinstance(coordinates[0], float):
        return [round(v, 4) for v in coordinates]
    return [_rounded(c) for c in coordinates]


def union_rings(chosen: Sequence[Box]) -> list[list[list[float]]]:
    """The outer edges of the union of axis-aligned boxes, closed and counter-clockwise,
    corners only. A gap the boxes surround (a hole) is not drawn; the area files are drawn
    without one (tests/test_coverage_areas.py)."""
    xs = sorted({v for b in chosen for v in (b[0], b[2])})
    ys = sorted({v for b in chosen for v in (b[1], b[3])})

    def covered(i: int, j: int) -> bool:
        if not (0 <= i < len(xs) - 1 and 0 <= j < len(ys) - 1):
            return False
        cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
        return any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in chosen)

    # The cells' edges with no covered cell beyond them, each run with the area on its left.
    edges: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            if not covered(i, j):
                continue
            for beyond, start, end in (
                ((i, j - 1), (i, j), (i + 1, j)),  # south, run east
                ((i + 1, j), (i + 1, j), (i + 1, j + 1)),  # east, run north
                ((i, j + 1), (i + 1, j + 1), (i, j + 1)),  # north, run west
                ((i - 1, j), (i, j + 1), (i, j)),  # west, run south
            ):
                if not covered(*beyond):
                    edges.setdefault(start, []).append(end)
    rings = []
    while edges:
        start = next(iter(edges))
        ring = [start]
        here = start
        while True:
            ends = edges[here]
            nxt = ends.pop()
            if not ends:
                del edges[here]
            if nxt == start:
                break
            ring.append(nxt)
            here = nxt
        # Corners only: drop the points along a straight run.
        corners = [
            p
            for k, p in enumerate(ring)
            if not (
                (ring[k - 1][0] == p[0] == ring[(k + 1) % len(ring)][0])
                or (ring[k - 1][1] == p[1] == ring[(k + 1) % len(ring)][1])
            )
        ]
        points = [[xs[i], ys[j]] for i, j in corners]
        area = sum(
            a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1], strict=True)
        )
        if area > 0:
            rings.append([*points, points[0]])
    return rings
