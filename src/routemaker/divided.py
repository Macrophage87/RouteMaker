"""Divided roads: a one-way way that is one carriageway of a two-way road.

OSM maps a road with a median as two one-way ways, one each direction, usually
under the same name. Georgia Avenue in Montgomery County, most of Connecticut
Avenue and 16th Street NW are mapped so. OWNER-DECISIONS 109 rates a one-way
street lower than a two-way one ("1 Way is typically lower stress at similar
characteristics"), but a carriageway of a divided road is not a one-way street:
the traffic the other way is still there, across a median, and the rider meets
it at every junction. Read as one-way, the relief put 0.44 mi of Connecticut
Avenue's unposted two-lane carriageways at LTS 1 under the District's 20 mph,
and 0.31 mi more at LTS 2; read as the two-way road they are, they take the
LTS 3 floor.

A way is a carriageway here when it is one-way, of a road class that is
divided (DIVIDED_HIGHWAY), named, and another one-way way of the same name runs
the opposite direction alongside it: between MIN_LATERAL_M and PAIR_M to one
side, within a step along. A one-way couplet (two parallel one-way streets a
block apart) is further apart than that, and its two streets are almost always
named differently; a street that changes direction at a junction meets itself
end to end, not alongside. Same-named ways that close into a short ring are
circles and loops, not divided roads (`small_loops`, review r1), and a partner
must be alongside at MIN_ALONGSIDE points. Memory on the region: 133 MiB for
56,352 candidates, 19 s.

A second, wider reading guards the District's two-way record (OWNER-DECISIONS
190 row C4, and 216, which makes it the routing direction): a block is the
whole road, so a two-way record must never make one carriageway two-way.
`carriageway_pairs` pairs a one-way with an opposite one-way of the same street
alongside it within C4_PAIR_M, and reads the street's name without the
District's quadrant (South Capitol Street is "Southwest" on one carriageway and
"Southeast" on the other, 12 m apart; E Street NW's carriageways are 57 to 65 m
apart and H Street NW's 52 m, past PAIR_M; combined correctness review). It is
not the stress reading: item 109's divided-road flag keeps PAIR_M, and since
2026-11-13 reads the name without its quadrant too (North Capitol Street's
carriageways are "Northeast" and "Northwest").

A third reading closes the U-turn where a median ends (`median_uturns`). Where
the two carriageways meet at the median's nose, the router saw one carriageway
end and the other begin at the same node, and turned from one onto the other as
it would at any junction: a U-turn across the oncoming lanes, around the end of
a raised median. On Frederick Road (MD 144) at the Beltway in Catonsville the
route came down Woodlawn Avenue, turned right onto the westbound carriageway and
U-turned at the ramp signal onto the eastbound one, to reach the side path a few
metres along (the owner, 2026-10-24: "There were some left turns on my route
across a median", "Which wasn't possible"). Each such U-turn becomes a
`no_u_turn` restriction in the graph's extract (`pipeline.run`, INJECT_TAGS).
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable

from .tags import ONEWAY_JUNCTIONS, is_oneway

DIVIDED_HIGHWAY = frozenset({"trunk", "primary", "secondary", "tertiary", "unclassified"})
# Median plus both carriageways' half widths: a wide median on a suburban
# arterial is 20-30 m. A District block is 100 m and more.
PAIR_M = 45.0
# Opposite direction: the cosine between the two directions of travel.
OPPOSITE_COS = -0.7
CELL_DEG = 0.001  # about 110 m north-south, 85 m east-west here
M_PER_DEG_LAT = 111_195.0
STEP_M = 20.0
MIN_LATERAL_M = 4.0
# A same-named ring shorter than this round is a circle or loop, not a road.
LOOP_MAX_M = 1_000.0
# Sample points a partner must be alongside at (fewer on a way that short).
MIN_ALONGSIDE = 2


# The C4 guard's band: a carriageway pair further apart than PAIR_M, up to this
# (E Street NW at 57 to 65 m, South Capitol Street SW 910656606 and its SE
# carriageway 88 m apart at the Suitland Parkway junction). Wide on purpose: what
# the guard can get wrong is to leave a one-way OSM street one-way that the
# District records as two-way, which routes no one against traffic.
C4_PAIR_M = 100.0
# The C4 guard's road classes: the divided ones and residential boulevards.
C4_HIGHWAY = DIVIDED_HIGHWAY | {"residential"}
# The classes that make a residential way beside them a service lane (`count_sides`).
BUSIER = frozenset({"trunk", "primary", "secondary", "tertiary"})
# The District's quadrants as OSM spells them at the end of a street's name.
QUADRANTS = (" Northwest", " Northeast", " Southwest", " Southeast", " NW", " NE", " SW", " SE")


def street_name(name: str) -> str:
    """A street's name without the District's quadrant: the one street either
    side of a quadrant line (South Capitol Street Southwest and Southeast)."""
    for quadrant in QUADRANTS:
        if name.endswith(quadrant):
            return name[: -len(quadrant)]
    return name


def _candidate(tags: dict[str, str], highways=DIVIDED_HIGHWAY) -> bool:
    """A one-way, named way of a divided class. Not a roundabout: it is one-way
    (OWNER-DECISIONS 228), and the far side of its ring, running the other way,
    is not a carriageway's other half, nor is a road's carriageway the ring's.
    Same-named rings were already left out (`small_loops`); 149 roundabout
    ways (2.6 mi [4.2 km]) of rings named for the road through them (Charles
    Town Pike, Dundalk Avenue) were flagged in the 2026-09-25 extract, so read
    two-way."""
    return (
        tags.get("highway") in highways
        and tags.get("junction") not in ONEWAY_JUNCTIONS
        and is_oneway(tags)
        and bool(tags.get("name"))
    )


def _steps(coordinates, reverse: bool):
    """(lon, lat, unit east, unit north) every STEP_M or less along the way,
    in the direction of travel. Densified, so two carriageways mapped with
    sparse vertices at different places along a straight still meet."""
    pts = list(coordinates)
    if reverse:
        pts.reverse()
    k = math.cos(math.radians(pts[0][1]))
    for a, b in zip(pts, pts[1:], strict=False):
        dx, dy = (b[0] - a[0]) * k, b[1] - a[1]
        norm = math.hypot(dx, dy)
        if norm == 0:
            continue
        n = max(1, math.ceil(norm * M_PER_DEG_LAT / STEP_M))
        for i in range(n):
            f = i / n
            yield a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, dx / norm, dy / norm


def _length_m(coordinates) -> float:
    k = math.cos(math.radians(coordinates[0][1]))
    return sum(
        math.hypot((b[0] - a[0]) * k, b[1] - a[1]) * M_PER_DEG_LAT
        for a, b in zip(coordinates, coordinates[1:], strict=False)
    )


def _end(point) -> tuple[float, float]:
    return round(point[0], 7), round(point[1], 7)


def small_loops(ways, name_of=None) -> set[int]:
    """Same-named one-way ways that close on each other into a ring under
    LOOP_MAX_M round: a circle (Ward, Tenley, Blair Circles) or a one-way loop
    road (Americana Circle), whose two sides face each other across the ring
    without being a divided road (review r1). A short split round a traffic
    island closes the same way and is no divided arterial either."""
    name_of = name_of or (lambda tags: tags["name"])
    parent: dict[int, int] = {}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    ends: dict[tuple, list[int]] = defaultdict(list)
    length: dict[int, float] = {}
    for way in ways:
        parent[way.osm_id] = way.osm_id
        length[way.osm_id] = _length_m(way.coordinates)
        for point in (way.coordinates[0], way.coordinates[-1]):
            ends[(name_of(way.tags), *_end(point))].append(way.osm_id)
    for ids in ends.values():
        for other in ids[1:]:
            parent[find(other)] = find(ids[0])
    members: dict[int, list[int]] = defaultdict(list)
    for osm_id in parent:
        members[find(osm_id)].append(osm_id)
    closed_ends: dict[int, bool] = defaultdict(lambda: True)
    for ids in ends.values():
        # A ring uses every end exactly twice; a dangling end opens it.
        closed_ends[find(ids[0])] &= len(ids) == 2
    loops: set[int] = set()
    for root, ids in members.items():
        if closed_ends[root] and sum(length[i] for i in ids) <= LOOP_MAX_M:
            loops.update(ids)
    return loops


def carriageways(ways: Iterable) -> set[int]:
    """The ids of the ways (anything with osm_id, tags and coordinates) that
    are one carriageway of a divided road."""
    # The name without the District's quadrant (`street_name`): North Capitol Street's
    # carriageways are "Northeast" on one side and "Northwest" on the other, and read as two
    # one-way streets they missed the two-way road's steps (the owner, 2026-11-13: a road
    # misrated means the formula or its data is wrong).
    return _paired(ways, DIVIDED_HIGHWAY, lambda tags: street_name(tags["name"]), PAIR_M)


def count_sides(ways: Iterable) -> set[int]:
    """The ways that are one side of a road drawn as two one-way ways, for sharing the
    road's traffic count (`pipeline.conflation.share_with_carriageways`): `carriageways`
    with residential streets, and with the short splits round a traffic island that
    `small_loops` leaves out. Neither is a divided road to the stress reading, but one
    count is still the traffic of both sides.

    A residential way with a busier-class one-way way of its name beside at least half of it
    is a service lane (East-West Highway's, Veirs Mill Road's): the count is the main road's,
    so the lane is no side. Half, not a touch: a split street's class can change partway."""

    def name_of(tags):
        return street_name(tags["name"])

    candidates = [w for w in ways if len(w.coordinates) >= 2 and _candidate(w.tags, C4_HIGHWAY)]
    sides = _paired(candidates, C4_HIGHWAY, name_of, PAIR_M, short_splits=True)
    lanes = [w for w in candidates if w.osm_id in sides and w.tags["highway"] == "residential"]
    names = {name_of(w.tags) for w in lanes}
    busier = _cells(
        (w for w in candidates if w.tags["highway"] in BUSIER and name_of(w.tags) in names), name_of
    )

    def service_lane(way) -> bool:
        name, steps = name_of(way.tags), list(_travel(way))
        beside = sum(_alongside(way.osm_id, name, *s, busier, any_direction=True) for s in steps)
        return 2 * beside >= len(steps)

    return sides - {w.osm_id for w in lanes if service_lane(w)}


def carriageway_pairs(ways: Iterable, names: Iterable[str] | None = None) -> set[int]:
    """The ways that are one of a pair of opposite one-way carriageways of one
    street, read widely for the C4 guard (the module docstring): C4_HIGHWAY,
    the name without its quadrant (`street_name`), up to C4_PAIR_M apart.
    `names`, where given, limits the search to those streets, which is what the
    guard needs and a fraction of the region's one-ways."""
    wanted = None if names is None else {street_name(name) for name in names}

    def name_of(tags):
        return street_name(tags["name"])

    if wanted is not None:
        ways = [w for w in ways if w.tags.get("name") and name_of(w.tags) in wanted]
    return _paired(ways, C4_HIGHWAY, name_of, C4_PAIR_M)


def _paired(
    ways: Iterable, highways, name_of, pair_m: float, short_splits: bool = False
) -> set[int]:
    candidates = [w for w in ways if len(w.coordinates) >= 2 and _candidate(w.tags, highways)]
    loops = set() if short_splits else small_loops(candidates, name_of)
    candidates = [w for w in candidates if w.osm_id not in loops]
    cells = _cells(candidates, name_of)
    found: set[int] = set()
    for way in candidates:
        if _has_partner(way.osm_id, name_of(way.tags), _travel(way), cells, pair_m):
            found.add(way.osm_id)
    return found


def _travel(way):
    """The way's `_steps`, in its direction of travel."""
    return _steps(way.coordinates, way.tags.get("oneway") == "-1")


def _cells(ways: Iterable, name_of) -> dict[tuple, list]:
    """The ways' steps by street name and cell, as `_alongside` looks them up."""
    cells: dict[tuple, list] = defaultdict(list)
    for way in ways:
        name = name_of(way.tags)
        for lon, lat, ux, uy in _travel(way):
            key = (name, int(lon // CELL_DEG), int(lat // CELL_DEG))
            cells[key].append((way.osm_id, lon, lat, ux, uy))
    return cells


def _has_partner(osm_id, name, steps, cells, pair_m: float = PAIR_M) -> bool:
    """Alongside an opposite same-named way at MIN_ALONGSIDE sample points, or
    at every point of a way too short to have that many."""
    steps = list(steps)
    need = min(MIN_ALONGSIDE, len(steps))
    hits = 0
    for lon, lat, ux, uy in steps:
        if _alongside(osm_id, name, lon, lat, ux, uy, cells, pair_m):
            hits += 1
            if hits >= need:
                return True
    return False


def _alongside(
    osm_id, name, lon, lat, ux, uy, cells, pair_m: float = PAIR_M, any_direction: bool = False
) -> bool:
    k = math.cos(math.radians(lat))
    cx, cy = int(lon // CELL_DEG), int(lat // CELL_DEG)
    # The cells within the band each way: one for PAIR_M, more for a wider band.
    rx = max(1, math.ceil(pair_m / (CELL_DEG * M_PER_DEG_LAT * k)))
    ry = max(1, math.ceil(pair_m / (CELL_DEG * M_PER_DEG_LAT)))
    for ix in range(cx - rx, cx + rx + 1):
        for iy in range(cy - ry, cy + ry + 1):
            for other, olon, olat, ox, oy in cells.get((name, ix, iy), ()):
                facing = ux * ox + uy * oy
                if any_direction:
                    facing = -abs(facing)
                if other == osm_id or facing > OPPOSITE_COS:
                    continue
                ex = (olon - lon) * k * M_PER_DEG_LAT
                ey = (olat - lat) * M_PER_DEG_LAT
                # Alongside, not end to end: a street that is one-way north
                # for a block and one-way south for the next meets itself
                # head on at the junction, with no lateral offset.
                lateral = abs(ex * uy - ey * ux)
                along = abs(ex * ux + ey * uy)
                if MIN_LATERAL_M <= lateral <= pair_m and along <= STEP_M:
                    return True
    return False


# The U-turn at a median's end (`median_uturns`). Each carriageway's direction
# there is read over this much of it: the last few metres of a nose curve round
# towards the other carriageway (MD 144's eastbound one leaves the Beltway ramp
# signal heading east-south-east, the westbound one arrives south-west).
UTURN_CHORD_M = STEP_M
# The restriction each is written as: a plain `restriction`, which the router
# applies to bicycles as to every vehicle (an `except=bicycle` would not).
NO_UTURN_TAGS = {"type": "restriction", "restriction": "no_u_turn"}


def median_uturns(
    ways: Iterable, two_way_for_bicycles=lambda tags: False
) -> list[tuple[int, int, int]]:
    """(from way, via node, to way): a U-turn from one carriageway of a divided
    road onto its opposite carriageway at a node they share, the end of a median.

    Read on `extract.Way`s (`node_ids` and `located_points`). Both ways are
    one-way, named, of a divided class (`_candidate`), and the same street, and
    their directions at the node are within OPPOSITE_COS of head on (each read
    over UTURN_CHORD_M). Not `carriageways`: a split as short as MD 144's at
    Woodlawn Avenue (about 130 m round its island, with a left-turn lane in it)
    closes into a ring that reads as a traffic island there, and its U-turn is
    across the island all the same. The rider has another way on from the node: a
    divided road that ends in a point, with no road beyond, keeps its U-turn,
    which is its only way back (`_way_on` says what a way on is; run per variant,
    on the ways the variant keeps). A carriageway open to bicycles both ways
    (`two_way_for_bicycles`, a contraflow lane) is no U-turn at all and is left
    out."""
    ways = [w for w in ways if len(w.coordinates) >= 2]
    arriving: dict[int, list[tuple]] = defaultdict(list)
    leaving: dict[int, list[tuple]] = defaultdict(list)
    for way in ways:
        if not _candidate(way.tags) or two_way_for_bicycles(way.tags):
            continue
        points = way.located_points()
        if way.tags.get("oneway") == "-1":
            points.reverse()
        name = way.tags["name"]
        for i, (index, _, _) in enumerate(points):
            node = way.node_ids[index]
            onward = i < len(points) - 1
            if i > 0:
                arriving[node].append((way.osm_id, name, _chord(points, i, -1), onward))
            if onward:
                leaving[node].append((way.osm_id, name, _chord(points, i, 1)))
    # Another way on is asked for only where a carriageway ends and another leaves.
    ends = {n for n, ins in arriving.items() if n in leaving and not all(i[3] for i in ins)}
    touching: dict[int, set[int]] = defaultdict(set)
    for way in ways:
        if _way_on(way.tags):
            for node in way.node_ids:
                if node in ends:
                    touching[node].add(way.osm_id)
    found = []
    for node, ins in arriving.items():
        for from_id, name, (ax, ay), onward in ins:
            for to_id, other, (bx, by) in leaving.get(node, ()):
                if to_id == from_id or other != name:
                    continue
                if ax * bx + ay * by > OPPOSITE_COS:
                    continue
                if onward or touching[node] - {from_id, to_id}:
                    found.append((from_id, node, to_id))
    return sorted(found)


# The ways that count as a way on from a median's end: roads and cycle tracks a
# bicycle may use. Not a footway or path (closed to bicycles unless the rebuild
# opens it, which differs by variant), a motorway, or a road proposed or under
# construction: a nose with only those beyond it is a dead end, and keeps its
# U-turn.
WAY_ON_HIGHWAY = DIVIDED_HIGHWAY | {"residential", "living_street", "service", "cycleway"}
CLOSED_ACCESS = frozenset({"no", "private"})


def _way_on(tags) -> bool:
    return (
        tags.get("highway") in WAY_ON_HIGHWAY
        and tags.get("bicycle") not in CLOSED_ACCESS
        and (tags.get("access") not in CLOSED_ACCESS or tags.get("bicycle") is not None)
    )


def _chord(points, i: int, step: int) -> tuple[float, float]:
    """The unit direction of travel at point `i` of `points` ((index, lon, lat) in
    the direction of travel), over UTURN_CHORD_M of the way before it (`step` -1)
    or after it (1), or as much of the way as there is."""
    _, lon, lat = points[i]
    k = math.cos(math.radians(lat)) * M_PER_DEG_LAT
    j, dx, dy = i, 0.0, 0.0
    while 0 <= j + step < len(points):
        j += step
        _, olon, olat = points[j]
        dx, dy = (olon - lon) * k, (olat - lat) * M_PER_DEG_LAT
        if math.hypot(dx, dy) >= UTURN_CHORD_M:
            break
    if step < 0:
        dx, dy = -dx, -dy
    norm = math.hypot(dx, dy) or 1.0
    return dx / norm, dy / norm
