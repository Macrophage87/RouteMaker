"""Sidewalks closed to bicycles by law: a business district's, or every one.

Every sidewalk (`banned`): where a state's or a city's law bars riding on all of them
(`routemaker.state_law.StateLaw.no_riding_sidewalks`: Baltimore, New York City,
Philadelphia, Georgia, Charleston SC,
and New Hampshire by our reading). The owner, 2026-12-10, of a sidewalk: "ignore
it where it would be prohibited".

A business district's sidewalks: on for a state by one field (`routemaker.state_law.StateLaw.
no_riding_business_sidewalks`). Pennsylvania's, 75 Pa.C.S. 3508(b), bars riding a bicycle on "a
sidewalk in a business district" unless an official sign allows it
(https://www.legis.state.pa.us/WU01/LI/LI/CT/HTM/75/00.035.008.000..HTM). The map can
show where it applies, so it is followed, as the District's Central Business District is
(`routemaker.cbd`).

What a business district is, 75 Pa.C.S. 102
(https://www.legis.state.pa.us/WU01/LI/LI/CT/HTM/75/00.001.002.000..HTM): "The territory
contiguous to and including a highway when within any 600 feet along the highway there are
buildings in use for business or industrial purposes, including but not limited to hotels, banks,
or office buildings, railroad stations and public buildings which occupy at least 300 feet of
frontage on one side or 300 feet collectively on both sides of the highway."

So the frontage is measured, from the extract alone (`Frontages`): at points along the sidewalk,
the business frontage within 300 ft each way along it and `DEPTH_M` to either side (the buildings
behind the sidewalk and those across the street) is added up, and 300 ft or more is a business
district. A sidewalk is closed when at least half its length is in one. Frontage is
- a building tagged for business (`BUSINESS_BUILDING`), or with a shop, office or other business
  tagged on it or on a point inside it (`is_business`): many downtown buildings are only
  `building=yes`;
- land mapped `landuse=retail`, `commercial` or `industrial`: a downtown block, or a plaza whose
  buildings stand behind a parking lot.
A business nobody has mapped is missed, so a sidewalk may stay a last resort where the law
closes it.

Open: a sidewalk OSM opens to bicycles (`bicycle=yes`, `designated`, `permissive`: the official
sign), one on a signed bicycle route, one an override opens, and every crosswalk, which is part
of the roadway and no sidewalk. Riding is what the law bars, so where a trail or a short link
ends on a closed sidewalk, the way on to the street is walked
(`trail_closures.add_sidewalk_rides`, `pipeline.run.walk_barred_sidewalks`).

Left out: the law's other clause, a sidewalk with a usable bike-only lane beside it. The rebuild
has no record of which side of the street a lane is on next to a sidewalk mapped as its own way.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence

import osmium

from routemaker import cbd, state_law
from routemaker.facility import _samples
from routemaker.geo import area_projection

NO_BICYCLE = "business_sidewalk"
NO_RIDING = "banned_sidewalk"
# Both close a sidewalk to riding alone: where a trail or a link needs one, it is walked.
WALKABLE = frozenset({NO_BICYCLE, NO_RIDING})

FOOT_M = 0.3048
# The statute's own figures: 300 ft of frontage in any 600 ft along the highway. Read on the
# 600 ft centered on each point, not any 600 ft that takes it in, so the houses past the last
# shop stay out (our default).
WINDOW_M = 600 * FOOT_M
FRONTAGE_M = 300 * FOOT_M
# How far to either side of the sidewalk a building still fronts the street (about 100 ft): a
# street's width and a small setback. Our default.
DEPTH_M = 30.0
# How often along a sidewalk the frontage is measured, and the share of its length that must be
# in a business district. Our defaults.
STEP_M = 25.0
CLOSED_SHARE = 0.5

BUSINESS_LANDUSE = frozenset({"retail", "commercial", "industrial"})
BUSINESS_BUILDING = frozenset(
    {
        "commercial", "retail", "office", "hotel", "industrial", "warehouse", "supermarket",
        "train_station", "public", "government", "civic",
    }
)  # fmt: skip
BUSINESS_TOURISM = frozenset({"hotel", "motel", "hostel"})
BUSINESS_AMENITY = frozenset(
    {
        "bank", "bar", "biergarten", "cafe", "car_rental", "car_wash", "casino", "cinema", "clinic",
        "courthouse", "dentist", "doctors", "fast_food", "food_court", "fuel", "ice_cream",
        "library", "marketplace", "nightclub", "pharmacy", "post_office", "pub", "restaurant",
        "theatre", "townhall", "veterinary",
    }
)  # fmt: skip
# The keys `is_business` reads on a point.
POINT_KEYS = ("shop", "office", "craft", "tourism", "amenity")
NOT_IN_USE = frozenset({"no", "vacant"})
# The grid the business points are held on, in degrees (about 200 m).
POINT_CELL = 0.002

Box = tuple[float, float, float, float]


def is_business(tags) -> bool:
    """A shop, an office or another business or public building's use, on a point or an outline."""
    return (
        any(tags.get(key, "no") not in NOT_IN_USE for key in ("shop", "office", "craft"))
        or tags.get("tourism") in BUSINESS_TOURISM
        or tags.get("amenity") in BUSINESS_AMENITY
    )


def _closable(way, opened: Collection[int]) -> bool:
    """A sidewalk with no bicycle tag, not in `opened` (signed bicycle routes, and what an
    override or a land manager's list opens)."""
    return (
        way.osm_id not in opened
        and way.tags.get("highway") != "cycleway"
        and "bicycle" not in way.tags
        and cbd.is_sidewalk(way.tags)
    )


def banned(ways, law_by_way: Mapping[int, str], opened: Collection[int] = frozenset()) -> set[int]:
    """The sidewalks a law bars riding on wherever they are, by each way's state or city code."""
    codes = {
        code
        for code, law in (state_law.STATE_LAW | state_law.PLACE_LAW).items()
        if law.no_riding_sidewalks
    }
    return {
        way.osm_id for way in ways if law_by_way.get(way.osm_id) in codes and _closable(way, opened)
    }


def barred_candidates(
    ways,
    state_by_way: Mapping[int, str],
    opened: Collection[int] = frozenset(),
) -> dict[int, Sequence[tuple[float, float]]]:
    """The sidewalks a state's law may close, with their coordinates: in a state whose law bars
    riding on a business district's sidewalks (`_closable`)."""
    found = {}
    for way in ways:
        law = state_law.law(state_by_way.get(way.osm_id))
        if (
            law is not None
            and law.no_riding_business_sidewalks
            and _closable(way, opened)
            and len(way.coordinates) >= 2
        ):
            found[way.osm_id] = way.coordinates
    return found


class Frontages:
    """The business buildings and land in an extract near `sidewalks`, collected while
    `restricted_areas` assembles the extract's areas (`area`), and the sidewalks in a business
    district (`closed`)."""

    def __init__(self, sidewalks: Mapping[int, Sequence[tuple[float, float]]]) -> None:
        self.sidewalks = sidewalks
        self.outlines: list[list[tuple[float, float]]] = []
        self.points: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)
        lons = [lon for coords in sidewalks.values() for lon, _lat in coords]
        lats = [lat for coords in sidewalks.values() for _lon, lat in coords]
        margin = 0.01
        self.box: Box | None = (
            (min(lons) - margin, min(lats) - margin, max(lons) + margin, max(lats) + margin)
            if lons
            else None
        )

    def _near(self, lon: float, lat: float) -> bool:
        west, south, east, north = self.box
        return west <= lon <= east and south <= lat <= north

    def read_points(self, pbf) -> None:
        """The businesses mapped as points, before the areas are read."""
        if self.box is None:
            return
        processor = osmium.FileProcessor(str(pbf), osmium.osm.NODE).with_filter(
            osmium.filter.KeyFilter(*POINT_KEYS)
        )
        for node in processor:
            lon, lat = node.lon, node.lat
            if self._near(lon, lat) and is_business(node.tags):
                self.points[(int(lon // POINT_CELL), int(lat // POINT_CELL))].append((lon, lat))

    def _holds_business(self, ring: list[tuple[float, float]]) -> bool:
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        return any(
            cbd.ring_holds(point, ring)
            for cx in range(int(min(xs) // POINT_CELL), int(max(xs) // POINT_CELL) + 1)
            for cy in range(int(min(ys) // POINT_CELL), int(max(ys) // POINT_CELL) + 1)
            for point in self.points.get((cx, cy), ())
        )

    def area(self, a) -> None:
        """One assembled area of the extract: kept where it is business frontage."""
        if self.box is None:
            return
        tags = a.tags
        building = tags.get("building", "no") != "no"
        land = tags.get("landuse") in BUSINESS_LANDUSE
        if not building and not land:
            return
        known = land or tags.get("building") in BUSINESS_BUILDING or is_business(tags)
        for outer in a.outer_rings():
            first = outer[0]
            if not self._near(first.lon, first.lat):
                continue
            ring = [(n.lon, n.lat) for n in outer]
            if known or self._holds_business(ring):
                self.outlines.append(ring)

    def closed(self) -> set[int]:
        """The sidewalks at least `CLOSED_SHARE` of whose length is in a business district."""
        if not self.outlines or not self.sidewalks:
            return set()
        # Here, not above: shapely is a pipeline-image package (`restricted_areas._Shapes`).
        import shapely

        xy = area_projection()
        shapes = []
        for ring in self.outlines:
            if len(ring) >= 4:
                shape = shapely.make_valid(shapely.Polygon([xy(lon, lat) for lon, lat in ring]))
                if not shape.is_empty:
                    shapes.append(shape)
        tree = shapely.STRtree(shapes)
        found = set()
        for osm_id, coords in self.sidewalks.items():
            total = inside = 0.0
            points = [xy(lon, lat) for lon, lat in coords]
            for (a, b), metres in _steps(points):
                total += metres
                if _frontage_m(shapely, tree, shapes, a, b) >= FRONTAGE_M:
                    inside += metres
            if total > 0 and inside >= CLOSED_SHARE * total:
                found.add(osm_id)
        return found


def _steps(points: Sequence[tuple[float, float]]):
    """((a point along the line, the unit vector along the line there), the meters it stands
    for), every `STEP_M`."""
    for a, b in zip(points, points[1:], strict=False):
        length = math.dist(a, b)
        if length <= 0:
            continue
        along = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
        for point, _bearing, metres in _samples([a, b], STEP_M):
            yield (point, along), metres


def _frontage_m(shapely, tree, shapes, point, along) -> float:
    """The business frontage in the `WINDOW_M` of street centered on `point`, both sides added:
    on each side, the length along the street that some business outline covers."""
    (x, y), (ux, uy) = point, along
    half = WINDOW_M / 2

    def corner(t: float, s: float) -> tuple[float, float]:
        return (x + t * ux - s * uy, y + t * uy + s * ux)

    total = 0.0
    for side in (DEPTH_M, -DEPTH_M):
        strip = shapely.Polygon(
            [corner(-half, 0), corner(half, 0), corner(half, side), corner(-half, side)]
        )
        spans = []
        for index in tree.query(strip, predicate="intersects"):
            for part in shapely.get_parts(shapes[index].intersection(strip)):
                ts = [(px - x) * ux + (py - y) * uy for px, py in shapely.get_coordinates(part)]
                spans.append((min(ts), max(ts)))
        reached = -half
        for start, end in sorted(spans):
            total += max(0.0, end - max(start, reached))
            reached = max(reached, end)
    return total
