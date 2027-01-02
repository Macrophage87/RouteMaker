"""Spherical geometry on WGS84 coordinates.

Kept deliberately small and dependency-free: every measurement in `measure` is
built from these three functions, so the normative fixture definitions do not
depend on GEOS, PROJ, or a database being present.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

# IUGG mean Earth radius. Valhalla and most OSM tooling use the same figure, so
# distances computed here and distances reported by the router agree to within
# rounding rather than drifting by a fixed factor.
EARTH_RADIUS_M = 6371008.8

METRES_PER_MILE = 1609.344
METRES_PER_FOOT = 0.3048


class Point(tuple):
    """A (lon, lat, ele) triple. Elevation is metres and may be None."""

    __slots__ = ()

    def __new__(cls, lon: float, lat: float, ele: float | None = None):
        return super().__new__(cls, (lon, lat, ele))

    @property
    def lon(self) -> float:
        return self[0]

    @property
    def lat(self) -> float:
        return self[1]

    @property
    def ele(self) -> float | None:
        return self[2]


def haversine(a: Point, b: Point) -> float:
    """Great-circle distance in metres between two points."""
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlat = lat2 - lat1
    dlon = math.radians(b.lon - a.lon)
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(min(1.0, h)))


def bearing(a: Point, b: Point) -> float:
    """Initial bearing from `a` to `b`, in degrees clockwise from north [0, 360)."""
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlon = math.radians(b.lon - a.lon)
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return math.degrees(math.atan2(y, x)) % 360.0


def haversine_lonlat(a: Sequence[float], b: Sequence[float]) -> float:
    """`haversine` of two (lon, lat) pairs with no `Point` made for them: the same formula
    in the same order, so the same metres to the last bit (audit S19). For the hot loops
    over a route's shape."""
    lat1, lat2 = math.radians(a[1]), math.radians(b[1])
    dlat = lat2 - lat1
    dlon = math.radians(b[0] - a[0])
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(min(1.0, h)))


def bearing_lonlat(a: Sequence[float], b: Sequence[float]) -> float:
    """`bearing` of two (lon, lat) pairs with no `Point` made for them, as
    `haversine_lonlat`."""
    lat1, lat2 = math.radians(a[1]), math.radians(b[1])
    dlon = math.radians(b[0] - a[0])
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return math.degrees(math.atan2(y, x)) % 360.0


def bearing_delta(b1: float, b2: float) -> float:
    """Smallest absolute angle between two bearings, in degrees [0, 180]."""
    return abs((b2 - b1 + 180.0) % 360.0 - 180.0)


def cumulative_distances(points: Sequence[Point]) -> list[float]:
    """Along-route distance in metres at each point, starting at 0."""
    out = [0.0]
    for a, b in zip(points, points[1:], strict=False):
        out.append(out[-1] + haversine(a, b))
    return out


def project_onto_segment(point: Point, a: Point, b: Point) -> tuple[float, float]:
    """Nearest point on segment a-b to `point`, as (distance_m, fraction).

    `fraction` is where along the segment the nearest point falls, clamped to
    [0, 1] so an endpoint answers for anything past the end.

    Worked in a local equirectangular frame scaled by the latitude rather than on
    the sphere. Over the tens of metres this is used for, the error is far below
    the survey error of the lines being compared, and the alternative - a
    great-circle cross-track formula - is both slower and wrong at a segment's
    endpoints, where it measures to the extended great circle rather than to the
    segment.
    """
    cos_lat = math.cos(math.radians((a.lat + b.lat) / 2.0))
    ax, ay = a.lon * cos_lat, a.lat
    bx, by = b.lon * cos_lat, b.lat
    px, py = point.lon * cos_lat, point.lat

    dx, dy = bx - ax, by - ay
    if dx == 0.0 and dy == 0.0:
        return haversine(point, a), 0.0

    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    t = min(1.0, max(0.0, t))
    nearest = Point(a.lon + (b.lon - a.lon) * t, a.lat + (b.lat - a.lat) * t)
    return haversine(point, nearest), t


def distance_to_line(point: Point, line: Sequence[Point]) -> tuple[float, float]:
    """Nearest distance from `point` to a polyline, and how far along it that is.

    Returns (distance_m, fraction of the line's length). Distance to the *line*
    rather than to its nearest vertex: an agency survey line and an OSM way
    describe the same road with entirely different vertices, so a vertex-to-vertex
    measure reports a road as far from itself.
    """
    if len(line) < 2:
        return (haversine(point, line[0]), 0.0) if line else (float("inf"), 0.0)

    cumulative = cumulative_distances(line)
    total = cumulative[-1]
    best = (float("inf"), 0.0)
    for index, (a, b) in enumerate(zip(line, line[1:], strict=False)):
        distance, t = project_onto_segment(point, a, b)
        if distance < best[0]:
            along = cumulative[index] + (cumulative[index + 1] - cumulative[index]) * t
            best = (distance, along / total if total else 0.0)
    return best


# The reference latitude where no map area is configured (a caller outside Django): the
# home area's, as every caller used before the areas.
HOME_REFERENCE_LAT = 38.9


# An area taller than this, in degrees of latitude, is projected on a cone (`_cone`) rather
# than with one reference latitude. Our default: today's tallest, the home area with every
# area of 2026-12-22 joined, is 4.66 and keeps the figures its thresholds were tuned with.
TALL_AREA_DEG = 5.0


def _cone(box: Sequence[float]):
    """`xy(lon, lat)` in metres on a cone through the box (Lambert's conformal conic, on the
    sphere): every angle is kept, and a distance is off by the same small share in every
    direction: at most 0.24 percent from 36.5 to 47.5 N, 0.46 from the Florida Keys to Maryland
    (24.45 to 39.72 N) and 1.1 from the Keys to Maine (measured against haversine). x and y
    run east and north at the box's middle meridian and turn by up to a few degrees away from
    it, so compare bearings with each other, never with a compass."""
    west, south, east, north = box
    # Where the scale is exactly true: these two latitudes even out the error between the
    # box's middle (short) and its edges (long).
    middle, reach = (south + north) / 2, (north - south) / 2 * math.sqrt(0.5)
    low, high = math.radians(middle - reach), math.radians(middle + reach)

    def stretch(lat: float) -> float:
        return math.tan(math.pi / 4 + lat / 2)

    turn = math.log(math.cos(low) / math.cos(high)) / math.log(stretch(high) / stretch(low))
    size = EARTH_RADIUS_M * math.cos(low) * stretch(low) ** turn / turn
    lon0 = (west + east) / 2

    def xy(lon: float, lat: float) -> tuple[float, float]:
        radius = size * stretch(math.radians(lat)) ** -turn
        angle = turn * math.radians(lon - lon0)
        return radius * math.sin(angle), -radius * math.cos(angle)

    return xy


def _flat(cosine: float):
    """`xy(lon, lat)` in metres with one east-west scale, a reference latitude's cosine."""

    def xy(lon: float, lat: float) -> tuple[float, float]:
        return math.radians(lon) * EARTH_RADIUS_M * cosine, math.radians(lat) * EARTH_RADIUS_M

    return xy


def area_projection():
    """A flat (x, y) in metres for points anywhere in the map's areas, for distances, grids
    and the angles between lines. Each area (the nearest by latitude for a point outside
    every box) has one projection, so grids and distances built from it agree; two areas
    never meet. An area of several boxes (the home area with Virginia joined) is one, over
    the rectangle around them, so no road is cut where two of its boxes meet.

    An area up to `TALL_AREA_DEG` tall is equirectangular about its middle latitude. One
    fixed 38.9 N made east-west distances 13% short in Southwest Florida (review 2026-12-02,
    R6); an area's own middle leaves them out at its edges alone: about 1 percent for the
    home box, and with the 2026-12-22 areas (36.52 to 41.18 N) 3.1 percent short at the North
    Carolina line and 3.5 percent long at Butler (measured against haversine, 2026-12-24).

    A taller area is on a cone (`_cone`), true to 0.24 percent from the North Carolina line to
    northern Maine, where a middle latitude would be 7.6 percent short and 10 percent long.

    Returns `xy(lon, lat)`."""
    try:
        from . import coverage

        boxes = list(coverage.areas().values())
    except Exception:  # noqa: BLE001 - no settings configured: the home area's figure
        boxes = []
    planes = [
        (
            box[1],
            box[3],
            _cone(box)
            if box[3] - box[1] > TALL_AREA_DEG
            else _flat(math.cos(math.radians((box[1] + box[3]) / 2))),
        )
        for box in boxes
    ] or [(-90.0, 90.0, _flat(math.cos(math.radians(HOME_REFERENCE_LAT))))]
    if len(planes) == 1:
        return planes[0][2]

    def xy(lon: float, lat: float) -> tuple[float, float]:
        nearest = planes[0][2]
        nearest_gap = math.inf
        for south, north, plane in planes:
            gap = max(south - lat, lat - north, 0.0)
            if gap < nearest_gap:
                nearest, nearest_gap = plane, gap
        return nearest(lon, lat)

    return xy
