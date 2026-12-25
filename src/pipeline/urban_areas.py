"""Town or country for each way: the Census urban areas, placed at each rebuild.

The classifier's town-or-country switch (`urban`) picks the speed table an unposted way is
read at, the rural floor, the narrow-road rule and the night junction factor. It was a list
of way ids (`urban-areas.json`) made by hand from one extract, so every way mapped or split
since read as country (review 2026-12-02, R5). Now the installer keeps the Census polygons
themselves (`FILE_NAME`, clipped to the map's areas) and each rebuild places its own ways in
them, as `pipeline.states` places ways in the states; the id list is read only where the
polygons are not installed yet, with a warning.

Why the Census urban areas rather than a density rule: they are the definition the
installed list was already made from, so a rebuild on the same extract gives the same
answer and no road changes for the switch alone; they are a published, dated rule (the 2020
urban areas, TIGER/Line `uac20`) and not a figure of ours; and they cover every state
alike. People and jobs around each way (`setting.json`) are installed only for the road
panel and are never a stress input (`routemaker.setting`).
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Sequence
from pathlib import Path

FILE_NAME = "urban-areas.geojson"
# The way-id list, read where `FILE_NAME` is absent (a host installed before it existed).
LEGACY_FILE_NAME = "urban-areas.json"
# How far past an area's box a polygon is kept: a way the clip keeps whole may run past it.
CLIP_MARGIN_DEG = 0.1


# A way is graded urban only if a majority of its length lies inside a Census
# urban area.
#
# Deliberately *not* `pipeline.run`'s `MIN_JURISDICTION_FRACTION`, which it was
# pinned equal to. The two thresholds look like one question - how much of a way
# has to be inside a polygon before the polygon describes the way - and they are
# not, because what each answer costs when it is wrong runs in opposite
# directions.
#
# `MIN_JURISDICTION_FRACTION` is inclusive and its output is a list: a way ten
# percent inside Arlington names Arlington *as well as* whoever else it touches,
# and the organizer reading the jurisdiction report hears about one more agency
# than the ride strictly needs a permit from. Over-reporting is the safe
# direction there, so a low figure is the right one.
#
# This one is a binary switch, and it switches the default speed table: urban
# assumes 30 mph where nothing is posted, rural assumes 50. Ten percent
# therefore meant a Loudoun through road with a hundred metres inside
# Leesburg's urban polygon was graded urban end to end - the *lower*-stress
# reading of an ambiguous input on every mile of it, which is precisely what
# `stress.py`'s defaults exist to refuse ("each erring toward the higher-stress
# reading"), and it takes such a road out of `is_top_tier`, which is what
# Beginner's zero-top-tier-distance invariant and the road-exposure report key
# on. A majority is the figure that makes the switch describe the way rather
# than its end: below half, the rural reading stands, which is the conservative
# one.
#
# The error in the other direction is real too and is why this is a fraction
# rather than containment: a District street whose last block leaves the
# boundary is an urban street, and containment would grade it rural. Half is
# where the two trade off.
MIN_URBAN_FRACTION = 0.5


# A piece's boundary is at most this many vertices, so measuring a way against
# the pieces near it costs a few hundred vertices rather than the whole urban
# area's boundary.
URBAN_PIECE_VERTICES = 256


def small_pieces(area, max_vertices: int = URBAN_PIECE_VERTICES) -> list:
    """`area` split into quadrants, recursively, until no piece's boundary has
    more than `max_vertices` vertices. The pieces tile `area` exactly: they
    share edges and no area."""
    import shapely

    pieces = []
    pending = [part for part in getattr(area, "geoms", [area]) if part.area > 0]
    while pending:
        piece = pending.pop()
        if shapely.get_num_coordinates(piece) <= max_vertices:
            pieces.append(piece)
            continue
        west, south, east, north = piece.bounds
        middle_x, middle_y = (west + east) / 2, (south + north) / 2
        for quadrant in (
            (west, south, middle_x, middle_y),
            (middle_x, south, east, middle_y),
            (west, middle_y, middle_x, north),
            (middle_x, middle_y, east, north),
        ):
            clipped = shapely.clip_by_rect(piece, *quadrant)
            for part in getattr(clipped, "geoms", [clipped]):
                if part.geom_type == "Polygon" and part.area > 0:
                    pending.append(part)
    return pieces


def urban_way_ids(
    ways: Iterable, polygons: Sequence, min_fraction: float = MIN_URBAN_FRACTION
) -> list[int]:
    """Ways with at least `min_fraction` of their length inside an urban area.

    Not containment, so a street that leaves the urban boundary is still graded
    against urban speeds - the alternative grades the last block of a District
    street as rural. And not bare intersection either, which is what this was:
    a way was urban if it touched a polygon anywhere, so a Loudoun through road
    whose end clips Leesburg's urban area was graded at the 30 mph urban default
    along its whole length. Both errors are real; a majority is where they trade
    off, and the asymmetry that puts it there rather than at
    `MIN_JURISDICTION_FRACTION`'s figure is written at the constant.

    Length is measured with the two axes weighed against each other by
    cos(latitude), which is the cheapest thing that makes the ratio a ratio of
    ground lengths. Raw degrees do not cancel the way the earlier comment
    claimed they do: they cancel only while the covered stretch and the whole
    way run in the same direction, because a degree of longitude is 0.78 of a
    degree of latitude at 39 N and the two axes therefore weigh differently. On
    an L-shaped way with one leg east-west and one north-south - a street that
    turns a corner, which is most of them - that bias runs to 13 percent either
    way at the threshold: a way exactly half inside read 0.46 when the inside
    half was the north-south leg and 0.54 when it was the east-west one, so
    which way the covered part happened to point decided whether the road was
    graded at the urban 30 mph default or the rural 50.

    The latitude axis is divided by the cosine rather than the longitude axis
    multiplied by it, which is the same ratio in different units - degrees of
    longitude at this way's latitude instead of metres - and leaves an
    east-west way's coordinates untouched rather than rounding every one of
    them. The scaling is affine, so it commutes with the intersection and can be
    applied to the result rather than to every polygon.
    """
    from shapely.affinity import scale
    from shapely.geometry import LineString
    from shapely.ops import unary_union
    from shapely.strtree import STRtree

    polygons = list(polygons)
    if not polygons:
        return []
    # Cut once, measured per way. The Washington--Arlington urban area is one
    # polygon with a boundary hundreds of thousands of vertices long, nearly
    # every way in the region touches it, and an intersection costs the whole
    # boundary: intersecting each way with the polygons themselves took hours on
    # the real extract. So the union is taken once and split into small pieces,
    # and a way is measured against the union of only the pieces it touches -
    # re-unioned so that a way running along a cut is not counted twice. The
    # union and the split change no area, so the fraction is the one the whole
    # polygons give (tests/test_reference_data_install.py).
    pieces = small_pieces(unary_union(polygons))
    index = STRtree(pieces)
    ids = []
    for way in ways:
        if len(way.coordinates) < 2:
            continue
        line = LineString(way.coordinates)
        nearby = [pieces[i] for i in index.query(line, predicate="intersects")]
        if not nearby:
            continue
        if len(nearby) == 1 and nearby[0].contains(line):
            ids.append(way.osm_id)
            continue
        # A way spans a few kilometres, so one cosine for the whole of it is
        # exact to far better than the threshold's one significant figure.
        cosine = math.cos(math.radians(line.centroid.y))

        def metric_length(geometry, cosine=cosine) -> float:
            return scale(geometry, xfact=1.0, yfact=1.0 / cosine, origin=(0, 0)).length

        # Unioned before the intersection is measured: two adjacent urban areas
        # each covering a third of a way describe a way two thirds urban, and
        # summing the pieces separately would double-count any overlap between
        # them.
        inside = metric_length(line.intersection(unary_union(nearby)))
        total = metric_length(line)
        if total > 0 and inside / total >= min_fraction:
            ids.append(way.osm_id)
    return sorted(ids)


def clipped(polygons: Sequence, boxes: Sequence[Sequence[float]]) -> list:
    """`polygons` cut to the map's area boxes (each widened by `CLIP_MARGIN_DEG`): the
    national file is hundreds of MB, the areas' part of it a few."""
    import shapely

    kept = []
    for west, south, east, north in boxes:
        m = CLIP_MARGIN_DEG
        for polygon in polygons:
            part = shapely.clip_by_rect(polygon, west - m, south - m, east + m, north + m)
            if not part.is_empty and part.area > 0:
                kept.append(part)
    return kept


def write(polygons: Sequence, target: Path, boxes: Sequence[Sequence[float]]) -> None:
    """The polygons as a GeoJSON FeatureCollection, for `load`, with the map areas' `boxes`
    they were cut to (`clipped`), for `installed_boxes`."""
    from shapely.geometry import mapping

    target.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "area_boxes": [list(box) for box in boxes],
                "features": [
                    {"type": "Feature", "properties": {}, "geometry": mapping(polygon)}
                    for polygon in polygons
                ],
            }
        )
    )


def load(path: Path) -> list:
    """The installed polygons (`write`)."""
    from shapely.geometry import shape

    document = json.loads(path.read_text())
    return [shape(f["geometry"]) for f in document["features"] if f.get("geometry")]


def installed_boxes(path: Path) -> list[tuple[float, ...]] | None:
    """The map areas' boxes the installed polygons were cut to, or None in a file written
    before they were recorded (2026-12-24)."""
    boxes = json.loads(path.read_text()).get("area_boxes")
    return None if boxes is None else [tuple(box) for box in boxes]
