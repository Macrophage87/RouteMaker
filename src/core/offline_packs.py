"""Fallback maps ("Map for no signal" until v0.54.0): the road network a phone keeps for riding
off grid or with the planner out, beside the mile-wide corridor each ride already fetches
(Stephen, 2026-11-12: "the one mile would be a default, with a whole region pack an optional
download").

Since 2026-12-25 the network is cut into squares of a quarter degree (`pipeline.offline_squares`)
and a map is a named list of them (`offline_maps.json`), so maps overlap and a square two of them
have is downloaded once (Stephen: areas and "other major corridors should count. If they overlap,
make sure it's only downloaded once"). The squares are built after each map swap
(`pipeline.offline_packs`) as gzip JSON in the format frontend lib/offlineRouter.ts reads (v1),
under `TILES_DIR/offline-packs/packs-<build id>/`, named by `TILES_DIR/offline-packs/manifest.json`
(v 2). The build host makes them and the beta ship script carries them
(`scripts/beta/ship-data.sh`, part `packs`). The web server serves the files (Caddyfile and the
beta nginx template, `/offline-packs/`), and `GET /api/offline/packs` lists them. Map data only:
nothing about a rider.

The regions below are the whole packs built before, one file an area. None is built any more; a v 1
manifest of them (a deployment whose map has not shipped since) is still read and listed as it was,
and the regions say what area each covers.
"""

from __future__ import annotations

import json
from collections.abc import Collection
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from django.conf import settings

# The manifest of whole packs, and of squares.
PACKS_VERSION = 1
SQUARES_VERSION = 2
# A square's side in degrees: about 17 miles tall and 13 wide at Washington. Smaller squares open
# a little less for a ride but are many more files. The phone reads square ids with the same figure.
SQUARE_DEG = 0.25
# A map is listed once at least this many percent of its squares are in the build, so the one file
# serves today's map and each area to come as it goes live. Our default: Pittsburgh (77) and
# Frederick, Cumberland and Gettysburg (87) reach past today's map and are offered from it; the
# next, the East Coast Greenway to New York, has 58 (the 2026-12-25 build).
LISTED_PERCENT = 75
MAPS_PATH = Path(__file__).resolve().parent / "offline_maps.json"


@dataclass(frozen=True)
class Part:
    """One piece of a pack's area: an outline ([lon, lat] around, the first point repeated last),
    or None for the home box less every other pack's outlines (Baltimore and Southern Maryland);
    and the joined area (`routemaker.coverage.joined`) it needs, None for the home box's own."""

    outline: tuple[tuple[float, float], ...] | None
    area: str | None = None
    # The packs of earlier builds this part alone stands for (beside the region's own `replaces`):
    # listed only where the part is served, so a deployment with its joined area off never deletes
    # a kept pack of that ground for one that lacks it.
    replaces: tuple[str, ...] = ()


@dataclass(frozen=True)
class Region:
    id: str
    name: str
    # Its area: the parts a deployment serves, less the outlines of the packs listed before it,
    # so no two packs' areas overlap (the one-mile overlap is in the packs' ways, not here).
    parts: tuple[Part, ...]
    # A later map area's own pack, far off the home map (Southwest Florida): listed, not drawn.
    far: bool = False
    # The name when only its home-box parts are served (its joined area is off).
    home_name: str | None = None
    # The packs of earlier builds it stands for: a phone that kept one downloads this in its place
    # and deletes the old one once every pack standing for it is in (frontend lib/regionPack.ts).
    replaces: tuple[str, ...] = ()


# Our draft borders, approximate, drawn along the Beltway, the Potomac and the county lines
# riders cross least; the one-mile overlap covers a border's roads on both sides. Our default,
# unmeasured: sizes are measured after the first rebuild that builds them.
# Northern Virginia: the Virginia and West Virginia shore of the Potomac, then the coverage box.
# fmt: off
_POTOMAC_SOUTH = (
    (-78.050, 39.645), (-78.036, 39.636), (-78.010, 39.603), (-77.977, 39.600),
    (-77.958, 39.609), (-77.951, 39.604), (-77.952, 39.593), (-77.946, 39.585),
    (-77.939, 39.587), (-77.936, 39.595), (-77.935, 39.608), (-77.944, 39.615),
    (-77.942, 39.619), (-77.933, 39.618), (-77.923, 39.605), (-77.888, 39.597),
    (-77.881, 39.603), (-77.885, 39.616), (-77.834, 39.603), (-77.830, 39.587),
    (-77.836, 39.566), (-77.878, 39.563), (-77.889, 39.556), (-77.865, 39.538),
    (-77.864, 39.515), (-77.842, 39.518), (-77.837, 39.532), (-77.825, 39.529),
    (-77.826, 39.517), (-77.845, 39.506), (-77.846, 39.499), (-77.802, 39.489),
    (-77.792, 39.491), (-77.782, 39.499), (-77.766, 39.496), (-77.769, 39.490),
    (-77.797, 39.480), (-77.796, 39.471), (-77.778, 39.462), (-77.798, 39.461),
    (-77.786, 39.445), (-77.803, 39.437), (-77.793, 39.431), (-77.755, 39.425),
    (-77.740, 39.402), (-77.736, 39.388), (-77.754, 39.380), (-77.744, 39.360),
    (-77.746, 39.353), (-77.760, 39.344), (-77.760, 39.337), (-77.727, 39.322),
    (-77.693, 39.318), (-77.676, 39.324), (-77.651, 39.311), (-77.616, 39.303),
    (-77.593, 39.301), (-77.567, 39.306), (-77.562, 39.302), (-77.561, 39.286),
    (-77.541, 39.265), (-77.487, 39.248), (-77.458, 39.225), (-77.474, 39.208),
    (-77.479, 39.189), (-77.505, 39.182), (-77.516, 39.171), (-77.527, 39.146),
    (-77.520, 39.121), (-77.486, 39.109), (-77.458, 39.074), (-77.386, 39.062),
    (-77.340, 39.063), (-77.248, 39.027), (-77.245, 39.020), (-77.256, 39.002),
    (-77.245, 38.983), (-77.212, 38.969), (-77.147, 38.964), (-77.103, 38.913),
    (-77.090, 38.904), (-77.068, 38.900), (-77.058, 38.880), (-77.049, 38.871),
    (-77.045, 38.875), (-77.041, 38.871), (-77.032, 38.851), (-77.035, 38.840),
    (-77.045, 38.839), (-77.039, 38.832), (-77.037, 38.814), (-77.043, 38.719),
    (-77.053, 38.710), (-77.080, 38.713), (-77.080, 38.709), (-77.122, 38.686),
    (-77.133, 38.674), (-77.136, 38.650), (-77.130, 38.635), (-77.158, 38.637),
    (-77.169, 38.625), (-77.202, 38.618), (-77.216, 38.637), (-77.203, 38.640),
    (-77.194, 38.653), (-77.201, 38.658), (-77.236, 38.660), (-77.224, 38.646),
    (-77.228, 38.638), (-77.241, 38.639), (-77.248, 38.632), (-77.245, 38.621),
    (-77.256, 38.599), (-77.247, 38.591), (-77.258, 38.583), (-77.264, 38.585),
    (-77.265, 38.580), (-77.257, 38.560), (-77.277, 38.547), (-77.287, 38.519),
    (-77.298, 38.515), (-77.296, 38.507), (-77.310, 38.494), (-77.323, 38.467),
    (-77.326, 38.444), (-77.311, 38.398), (-77.317, 38.395), (-77.317, 38.384),
    (-77.296, 38.370), (-77.280, 38.339), (-77.265, 38.332), (-77.240, 38.331),
    (-77.163, 38.346), (-77.138, 38.368), (-77.085, 38.368), (-77.071, 38.378),
    (-77.053, 38.399), (-77.042, 38.400), (-77.012, 38.375), (-77.016, 38.371),
    (-77.015, 38.333), (-77.025, 38.322), (-77.040, 38.319), (-77.054, 38.323),
    (-77.056, 38.317), (-77.043, 38.309), (-77.029, 38.311), (-77.026, 38.303),
    (-77.002, 38.282), (-77.001, 38.275), (-76.981, 38.274), (-76.962, 38.256),
    (-76.957, 38.237), (-76.967, 38.227), (-76.962, 38.214), (-76.937, 38.202),
    (-76.918, 38.200), (-78.050, 38.200), (-78.050, 39.645),
)
# fmt: on
# The northwest exurbs: its eastern border, then the Maryland bank of the Potomac (the river is
# Maryland's), then the coverage box.
# fmt: off
_NW_EXURBS = (
    (-77.000, 39.720), (-76.950, 39.200), (-76.980, 39.040), (-77.120, 38.940),
    (-77.120, 38.933), (-77.147, 38.964), (-77.212, 38.969), (-77.245, 38.983),
    (-77.256, 39.002), (-77.245, 39.020), (-77.248, 39.027), (-77.340, 39.063),
    (-77.386, 39.062), (-77.458, 39.074), (-77.486, 39.109), (-77.520, 39.121),
    (-77.527, 39.146), (-77.516, 39.171), (-77.505, 39.182), (-77.479, 39.189),
    (-77.474, 39.208), (-77.458, 39.225), (-77.487, 39.248), (-77.541, 39.265),
    (-77.561, 39.286), (-77.562, 39.302), (-77.567, 39.306), (-77.593, 39.301),
    (-77.616, 39.303), (-77.651, 39.311), (-77.676, 39.324), (-77.693, 39.318),
    (-77.727, 39.322), (-77.760, 39.337), (-77.760, 39.344), (-77.746, 39.353),
    (-77.744, 39.360), (-77.754, 39.380), (-77.736, 39.388), (-77.740, 39.402),
    (-77.755, 39.425), (-77.793, 39.431), (-77.803, 39.437), (-77.786, 39.445),
    (-77.798, 39.461), (-77.778, 39.462), (-77.796, 39.471), (-77.797, 39.480),
    (-77.769, 39.490), (-77.766, 39.496), (-77.782, 39.499), (-77.792, 39.491),
    (-77.802, 39.489), (-77.846, 39.499), (-77.845, 39.506), (-77.826, 39.517),
    (-77.825, 39.529), (-77.837, 39.532), (-77.842, 39.518), (-77.864, 39.515),
    (-77.865, 39.538), (-77.889, 39.556), (-77.878, 39.563), (-77.836, 39.566),
    (-77.830, 39.587), (-77.834, 39.603), (-77.885, 39.616), (-77.881, 39.603),
    (-77.888, 39.597), (-77.923, 39.605), (-77.933, 39.618), (-77.942, 39.619),
    (-77.944, 39.615), (-77.935, 39.608), (-77.936, 39.595), (-77.939, 39.587),
    (-77.946, 39.585), (-77.952, 39.593), (-77.951, 39.604), (-77.958, 39.609),
    (-77.977, 39.600), (-78.010, 39.603), (-78.036, 39.636), (-78.050, 39.645),
    (-78.050, 39.720), (-77.000, 39.720),
)
# fmt: on

# Inside the Beltway, drawn along it: part of Washington and Northern Virginia's pack, and cut out
# of the northwest exurbs' outline, which is drawn into it.
_BELTWAY = (
    (-77.040, 39.020), (-76.950, 39.020), (-76.920, 39.000), (-76.870, 38.960),
    (-76.840, 38.890), (-76.860, 38.840), (-76.920, 38.800), (-77.020, 38.785),
    (-77.080, 38.795), (-77.170, 38.780), (-77.230, 38.860), (-77.220, 38.920),
    (-77.180, 38.970), (-77.120, 39.020), (-77.040, 39.020),
)  # fmt: skip


def _box_outline(box) -> tuple[tuple[float, float], ...]:
    west, south, east, north = box
    return ((west, south), (east, south), (east, north), (west, north), (west, south))


# The Virginia / West Virginia line across the 2026-12-17 strip (-79.49 to -78.05), coarse
# (about 2 km, from the Census state lines): the Shenandoah Valley takes the ground south and
# east of it, Western Maryland and West Virginia the ground north and west, so neither repeats
# the other. Our default, as the packs' other edges.
_VA_WV_LINE = (
    (-79.49, 38.52),
    (-79.46, 38.47),
    (-79.31, 38.43),
    (-79.23, 38.5),
    (-79.14, 38.67),
    (-79.11, 38.68),
    (-79.07, 38.79),
    (-79.01, 38.86),
    (-78.87, 38.79),
    (-78.75, 38.94),
    (-78.6, 38.99),
    (-78.59, 39.05),
    (-78.44, 39.17),
    (-78.46, 39.2),
    (-78.37, 39.34),
    (-78.36, 39.48),
    (-78.05, 39.3),
)

# Central Virginia (Virginia, pass 1; Stephen, 2026-11-14; 2026-12-08: "not the whole state just
# yet"): Richmond, Petersburg, Williamsburg and the Capital Trail, Fredericksburg's south side, the
# Northern Neck, and Charlottesville: south of the home box's 38.2 N.
_VA_CENTRAL = _box_outline((-78.76, 37.1, -76.02, 38.2))
# The Shenandoah Valley: west of the home box's -78.05: Winchester, Front Royal, Luray and the US
# 29 side through Madison and Culpeper, and from 2026-12-17 on to Maryland's western tip (-79.49):
# Harrisonburg and the George Washington National Forest's north end, up to the West Virginia line.
_VA_VALLEY = ((-78.05, 38.2), (-79.49, 38.2), *_VA_WV_LINE, (-78.05, 38.2))
# Western Maryland and West Virginia (Stephen, 2026-12-10, "Metro plus GAP corridor"): Hancock to
# Cumberland, Frostburg and Garrett County, the C&O Canal's upper end, the Western Maryland Rail
# Trail and the GAP's first miles; and from 2026-12-17 West Virginia down to the Virginia line
# (Berkeley Springs, Romney, Moorefield, Seneca Rocks).
_MD_WEST = (*_VA_WV_LINE, (-78.05, 39.72), (-79.49, 39.72), _VA_WV_LINE[0])
# Greater Pittsburgh: north of the Mason-Dixon line (the GAP from Meyersdale to Pittsburgh, the
# Montour Trail) and Morgantown's strip below it.
_PITTSBURGH = (
    (-80.53, 41.18), (-80.53, 39.72), (-80.43, 39.72), (-80.43, 39.43), (-79.49, 39.43),
    (-79.49, 39.72), (-78.60, 39.72), (-78.60, 41.18), (-80.53, 41.18),
)  # fmt: skip

# The 2026-12-22 extent (Stephen: the rest of Virginia, all of West Virginia, the whole Delmarva).
# Our defaults, unmeasured, as the packs' other edges; a pack over about 35 MB is split once built.
# West Virginia, coarse (about 2 to 3 km, from the Census state line): the packs before it keep
# the panhandles and the counties Frederick to Cumberland and Pittsburgh already hold.
_WEST_VIRGINIA = (
    (-82.66, 38.18), (-82.59, 38.27), (-82.61, 38.44), (-82.34, 38.46), (-82.31, 38.59),
    (-82.19, 38.62), (-82.24, 38.79), (-82.05, 39.04), (-81.92, 39.0), (-81.88, 38.9),
    (-81.8, 38.96), (-81.83, 39.08), (-81.76, 39.11), (-81.77, 39.19), (-81.69, 39.29),
    (-81.59, 39.29), (-81.57, 39.35), (-81.46, 39.43), (-81.38, 39.36), (-81.23, 39.41),
    (-80.89, 39.64), (-80.86, 39.72), (-80.89, 39.77), (-80.62, 40.32), (-80.65, 40.39),
    (-80.62, 40.47), (-80.69, 40.58), (-80.63, 40.64), (-80.5, 40.64), (-80.5, 39.74),
    (-79.47, 39.74), (-79.47, 39.23), (-79.11, 39.49), (-78.97, 39.47), (-78.77, 39.67),
    (-78.68, 39.56), (-78.49, 39.54), (-78.44, 39.64), (-78.1, 39.7), (-78.0, 39.62),
    (-77.82, 39.62), (-77.81, 39.51), (-77.75, 39.51), (-77.77, 39.45), (-77.72, 39.4),
    (-77.7, 39.31), (-77.83, 39.11), (-78.33, 39.43), (-78.39, 39.15), (-78.59, 38.95),
    (-78.77, 38.87), (-78.86, 38.75), (-78.99, 38.82), (-79.27, 38.4), (-79.49, 38.44),
    (-79.55, 38.53), (-79.64, 38.57), (-79.77, 38.26), (-79.9, 38.17), (-79.98, 37.98),
    (-80.23, 37.75), (-80.27, 37.68), (-80.2, 37.62), (-80.3, 37.56), (-80.29, 37.49),
    (-80.47, 37.4), (-80.55, 37.45), (-80.77, 37.35), (-80.84, 37.4), (-80.83, 37.33),
    (-80.94, 37.28), (-81.23, 37.21), (-81.36, 37.31), (-81.55, 37.19), (-81.68, 37.18),
    (-81.86, 37.27), (-82.01, 37.45), (-81.97, 37.51), (-82.07, 37.52), (-82.31, 37.66),
    (-82.66, 38.18),
)  # fmt: skip
# Southwest Virginia: west of Central Virginia's -78.76 (Lynchburg, Roanoke, Blacksburg, Bristol)
# and of Danville's -79.9 below 37.1, with Highland and Bath north of 38.2 (West Virginia's pack,
# before it, keeps its own ground).
_VA_SOUTHWEST = (
    (-83.7, 36.5), (-79.9, 36.5), (-79.9, 37.1), (-78.76, 37.1), (-78.76, 38.2), (-79.49, 38.2),
    (-79.49, 38.65), (-83.7, 38.65), (-83.7, 36.5),
)  # fmt: skip
# The Delmarva east of the home box: Delaware, Maryland's Eastern Shore and Virginia's. Smith
# Island, west of -76.02 inside Central Virginia's box, stays in that pack.
_DELMARVA = (
    (-76.1, 37.05), (-75.0, 37.05), (-75.0, 39.86), (-76.02, 39.86), (-76.02, 38.2),
    (-76.1, 38.2), (-76.1, 37.05),
)  # fmt: skip
# Hampton Roads and Southside: Virginia below 37.1 east of -79.9 (Norfolk, Virginia Beach,
# Suffolk, Emporia, South Hill, Danville, Martinsville).
_HAMPTON_ROADS = _box_outline((-79.9, 36.5, -75.8, 37.1))
# Southern St. Mary's County below the home box's 38.2 (Point Lookout), from the Census line.
_ST_MARYS_TIP = (
    (-76.32, 38.03), (-76.54, 38.13), (-76.58, 38.21), (-76.36, 38.21), (-76.31, 38.14),
    (-76.31, 38.04), (-76.32, 38.03),
)  # fmt: skip

VIRGINIA = "virginia"
VIRGINIA_REST = "virginia-rest"
WESTERN_MD_PITTSBURGH = "western-md-pittsburgh"
WEST_VIRGINIA = "west-virginia"
MARYLAND_DELAWARE = "maryland-delaware"

# The whole packs, in the order they were listed, each a few of the old riding areas put together
# (the owner, 2026-12-20: "We might want to use larger chunks"). A ride opened the one pack that
# covered the rider, whole, so none was made larger than about 35 MB to download. Kept as they were
# last built, for the v 1 manifests that name them.
REGIONS: tuple[Region, ...] = (
    Region(
        id="dc-nova",
        name="Washington and Northern Virginia",
        # Inside the Beltway, and everything south of the Potomac in the home box: Virginia and
        # the West Virginia panhandle (Martinsburg, Charles Town), the river being the line riders
        # cross least outside DC (Stephen, 2026-11-15: "Divide the map along the Potomac. There
        # are so few crossings outside DC that it's reasonable to divide there").
        parts=(Part(_BELTWAY), Part(_POTOMAC_SOUTH)),
        replaces=("beltway", "nova", "all"),
    ),
    Region(
        id="baltimore-somd",
        name="Baltimore and Southern Maryland",
        # The home box's Maryland side east of the northwest exurbs, outside the Beltway:
        # Baltimore and its suburbs, Bowie and Laurel, the Eastern Shore across the Bay Bridge,
        # and Charles, Calvert and St. Mary's Counties.
        parts=(Part(None), Part(_ST_MARYS_TIP, MARYLAND_DELAWARE)),
        replaces=("baltimore", "rest", "all"),
    ),
    Region(
        id="frederick-cumberland",
        name="Frederick to Cumberland",
        # Montgomery outside the Beltway, Frederick, Washington and Carroll Counties and western
        # Howard, north of the Potomac (the river, Maryland's, with it); then Western Maryland and
        # West Virginia where that area is served.
        parts=(Part(_NW_EXURBS), Part(_MD_WEST, WESTERN_MD_PITTSBURGH, replaces=("md-west",))),
        home_name="Northwest exurbs",
        replaces=("nw-exurbs", "all"),
    ),
    Region(
        id="pittsburgh",
        name="Greater Pittsburgh",
        parts=(Part(_PITTSBURGH, WESTERN_MD_PITTSBURGH),),
    ),
    Region(
        id="va-central-valley",
        name="Central Virginia and Shenandoah Valley",
        parts=(Part(_VA_CENTRAL, VIRGINIA), Part(_VA_VALLEY, VIRGINIA)),
        replaces=("va-central", "va-valley"),
    ),
    Region(id="west-virginia", name="West Virginia", parts=(Part(_WEST_VIRGINIA, WEST_VIRGINIA),)),
    Region(
        id="va-southwest", name="Southwest Virginia", parts=(Part(_VA_SOUTHWEST, VIRGINIA_REST),)
    ),
    Region(
        id="delmarva",
        name="Delmarva",
        parts=(Part(_DELMARVA, MARYLAND_DELAWARE), Part(_DELMARVA, VIRGINIA_REST)),
    ),
    Region(
        id="hampton-roads",
        name="Hampton Roads and Southside",
        parts=(Part(_HAMPTON_ROADS, VIRGINIA_REST),),
    ),
)


def regions() -> tuple[Region, ...]:
    """The whole packs a deployment had: each of REGIONS with the parts the deployment serves (its
    home-box parts, and a joined area's where that area is served, `routemaker.coverage.joined`),
    none of a region with no part served; then one pack for each later map area, its outline the
    area's box (`routemaker.coverage`; Southwest Florida, the owner, 2026-11-23), far off the home
    map."""
    from routemaker import coverage

    served = set(coverage.joined())
    found = []
    for region in REGIONS:
        parts = tuple(p for p in region.parts if p.area is None or p.area in served)
        if not parts:
            continue
        whole = len(parts) == len(region.parts)
        name = region.name if whole or region.home_name is None else region.home_name
        stands = region.replaces + tuple(r for p in parts for r in p.replaces)
        found.append(replace(region, parts=parts, name=name, replaces=stands))
    later = {name: box for name, box in coverage.areas().items() if name != coverage.HOME}
    # And one that has joined the home map since (`settings.JOINED_WITH`).
    later |= {n: boxes[0] for n, boxes in coverage.joined().items() if n in AREA_PACK_NAMES}
    extra = tuple(
        Region(
            id=name,
            name=AREA_PACK_NAMES.get(name, name),
            parts=(Part(_box_outline(box)),),
            far=True,
        )
        for name, box in later.items()
    )
    return tuple(found) + extra


AREA_PACK_NAMES = {"southwest-florida": "Southwest Florida"}

# Pieces of an area smaller than this (square degrees, about 100 m square) are seams where two
# outlines drawn from the same line part by a rounding, not ground: left out.
_SLIVER = 1e-6


@lru_cache(maxsize=16)
def _shape(region_id: str, built: tuple[Region, ...], box: tuple[float, ...]):
    """The region's area as a GEOS (Multi)Polygon: its outlines (the box for the part with none)
    less the outlines of the packs before it (for the box, of every other pack), so no two
    areas overlap. GeoDjango's GEOS, which the api image has (shapely is only the pipeline's)."""
    from django.contrib.gis.geos import MultiPolygon, Polygon

    def union(outlines):
        shapes = [Polygon(o) for o in outlines]
        if not shapes:
            return None
        return MultiPolygon(*shapes).unary_union if len(shapes) > 1 else shapes[0]

    at = next(i for i, r in enumerate(built) if r.id == region_id)
    region = built[at]
    others = [r for r in built if not r.far and r is not region]
    earlier = [r for r in built[:at] if not r.far]
    pieces = []
    for part in region.parts:
        if part.outline is None:
            cut = [p.outline for r in others for p in r.parts if p.outline is not None]
            outline = _box_outline(box)
        else:
            cut = [p.outline for r in earlier for p in r.parts if p.outline is not None]
            outline = part.outline
        piece = Polygon(outline)
        less = union(cut)
        if less is not None:
            piece = piece.difference(less)
        pieces.append(piece)
    shape = pieces[0]
    for piece in pieces[1:]:
        shape = shape.union(piece)
    polygons = [shape] if shape.geom_type == "Polygon" else list(shape)
    kept = [p for p in polygons if p.geom_type == "Polygon" and p.area >= _SLIVER]
    return MultiPolygon(*kept) if len(kept) != 1 else kept[0]


def region_shape(region: Region, box=None):
    """The region's area (`_shape`) in the home box `box`, the coverage box by default."""
    built = regions()
    if all(r.id != region.id for r in built):
        built = built + (region,)
    return _shape(region.id, built, tuple(box or settings.COVERAGE_BBOX))


def area_of(region_id: str) -> dict | None:
    """A region's area for the phone, which draws the areas on a map and opens the kept pack
    that covers the rider: `shape`, its polygons, each [outer ring, hole, ...] of [lon, lat] to
    five places (about a metre); and whether it is `far` off the home map (listed only). None for
    an id no longer built. Also the fields a phone from before 2026-12-20 reads (`outline`, its
    largest polygon's outer ring; `outside_beltway`, `whole`, `separate`): without them such a
    phone reads every pack as the whole home box and opens the first kept anywhere in it."""
    region = next((r for r in regions() if r.id == region_id), None)
    if region is None:
        return None
    shape = region_shape(region)
    polygons = [shape] if shape.geom_type == "Polygon" else list(shape)
    if not polygons:
        # Nothing left of it (packs before it cover it all): no area to draw or open.
        return None
    largest = max(polygons, key=lambda p: p.area)
    return {
        "shape": [
            [[[round(x, 5), round(y, 5)] for x, y in ring.coords] for ring in polygon]
            for polygon in polygons
        ],
        "far": region.far,
        "outline": [[round(x, 5), round(y, 5)] for x, y in largest.exterior_ring.coords],
        "outside_beltway": False,
        "whole": False,
        "separate": region.far,
    }


def replaces(region_id: str) -> list[str]:
    """The packs of earlier builds the region stands for (`Region.replaces`)."""
    return next((list(r.replaces) for r in regions() if r.id == region_id), [])


def square_id(x: int, y: int) -> str:
    """ "x_y": the square from x to x + 1 times SQUARE_DEG east, and y north."""
    return f"{x}_{y}"


def square_file(square: str) -> str:
    return f"sq-{square}.json.gz"


@dataclass(frozen=True)
class NamedMap:
    """A map a rider picks by name. docs/OPERATIONS.md, "Fallback maps", has the rules for a
    new one."""

    id: str
    name: str
    kind: str  # "area", or "corridor" for a long route no one area holds
    squares: tuple[str, ...]
    # The whole packs of earlier builds it stands for: a phone deletes a kept one once every listed
    # map standing for it is in. The fewest areas that hold that pack's ground.
    replaces: tuple[str, ...] = ()
    far: bool = False


@lru_cache(maxsize=1)
def named_maps() -> tuple[NamedMap, ...]:
    """Every map, areas first, in the file's order."""
    maps = [
        NamedMap(
            id=m["id"],
            name=m["name"],
            kind=m["kind"],
            squares=tuple(m["squares"]),
            replaces=tuple(m.get("replaces", ())),
            far=m.get("far", False),
        )
        for m in json.loads(MAPS_PATH.read_text())["maps"]
    ]
    return tuple(sorted(maps, key=lambda m: m.kind != "area"))


def listed_maps(squares: Collection[str]) -> list[NamedMap]:
    """The maps to offer from a build with these squares: those with LISTED_PERCENT of theirs in
    it, each with only the squares it has."""
    listed = []
    for found in named_maps():
        held = tuple(s for s in found.squares if s in squares)
        if held and len(held) * 100 >= len(found.squares) * LISTED_PERCENT:
            listed.append(replace(found, squares=held))
    return listed


def packs_dir() -> Path:
    return Path(settings.TILES_DIR) / "offline-packs"


def manifest() -> dict | None:
    """The newest build's manifest, of squares (v 2) or whole packs (v 1), or None before any
    rebuild has built one."""
    path = packs_dir() / "manifest.json"
    try:
        found = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(found, dict) or "dir" not in found:
        return None
    if found.get("v") not in (PACKS_VERSION, SQUARES_VERSION):
        return None
    return found
