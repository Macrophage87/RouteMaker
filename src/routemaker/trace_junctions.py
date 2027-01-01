"""The junctions of a traced route, read from Valhalla's `/trace_attributes`.

What `routemaker.intersections` needs from the router: where the route passes a
node, the compass headings it arrives and leaves on, which ways it comes from
and goes to, and what kind of edge each of the other roads at the node is
(Valhalla's own `use`: a `turn_channel` is a slip lane, a `pedestrian_crossing`
is a marked crossing). Nothing here touches the network or the database.

The extra attributes are asked for in `TRACE_ATTRIBUTES`; a trace that lacks
them (an older router, a test double) simply has no junctions, and the route is
answered without the intersection list rather than refused.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from .geo import haversine_lonlat
from .intersections import Movement, movement_of

# What `core.routing.trace_leg` asks the router for besides the stress join's
# own four: `edge.id` is what ties a traced edge to `/locate`'s directed edge
# (and its stop, yield and signal flags).
TRACE_ATTRIBUTES = (
    "edge.id",
    "edge.use",
    "edge.road_class",
    "edge.begin_heading",
    "edge.end_heading",
    "node.intersecting_edge.begin_heading",
    "node.intersecting_edge.road_class",
    "node.intersecting_edge.use",
    "node.intersecting_edge.driveability",
    # Whether a bicycle may ride each other way away from the node: a fork is a
    # choice only between rideable ways (`describe.fork_movement`).
    "node.intersecting_edge.cyclability",
    # The signal flags the junction delay reads (`routemaker.junction_delay`): on the
    # node, and on an edge that ends at a signalled node (a stop line short of the junction).
    "node.traffic_signal",
    "edge.traffic_signal",
    # Whether the edge is a bridge or a tunnel: a route over or under an Avoid-rated
    # junction does not pass through it (`separated_line`, the 2026-11-08 hunt, J6).
    "edge.bridge",
    "edge.tunnel",
    # Which ways a bicycle may ride each edge ("forward", "backward" or "both"): a two-way
    # side path keeps its side streets' price (`sidepath_crossings.with_road`).
    "edge.traversability",
)

# The road classes (Valhalla's, from OSM `highway`) on which a way can be LTS 3
# or worse. A junction none of whose roads is one of these is a neighbourhood
# junction and costs nothing, which spares the segment query most of a ride's
# nodes. A residential street rated LTS 3 on its own speed or volume is not of
# these classes: `core.junctions.events_of` reads such a junction by its roads'
# tier instead (`junctions.busy_by_tier`, one segment-table query a route; the
# 2026-11-08 hunt, H5), so its crossings are priced too (docs/DEVELOPMENT.md,
# "Intersection costs").
BUSY_CLASSES = frozenset({"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified"})

# Valhalla's `use` values this model reads. A slip lane is Valhalla's name for a
# channelised turn; both are drawn from OSM `highway=*_link` at an intersection.
SLIP_LANE_USE = "turn_channel"
CROSSING_USE = "pedestrian_crossing"
# The uses of a path, trail, cycletrack or sidewalk: a route arriving or leaving
# on one crosses a road as a trail crossing does (item 185). OSM's
# `crossing=traffic_signals` on the crossing node does not reach the router's
# signal flag; where the crossing is part of a signalized junction, the
# junction's own `highway=traffic_signals` does, on the stop-line nodes a few
# metres up the road's arms, and `core.junctions` reads it there
# (`APPROACH_M`). The round-1 report said the Pennsylvania Ave and Virginia Ave
# cycletracks' crossings of 13th, 15th and 21st St NW had no signal flag on the
# road's arms; the round-2 review's 30 m search found flags within 30 m at 31 of
# 48 such trail crossings, so that statement was wrong.
PATH_USES = frozenset(
    {"cycleway", "footway", "path", "mountain_bike", "sidewalk", "pedestrian", "bridleway"}
)
# Other ways at a node that are never a road a rider crosses: every path, and these.
NOT_A_ROAD_USES = PATH_USES | frozenset(
    {
        "steps",
        "track",
        "pedestrian_crossing",
        "driveway",
        "parking_aisle",
        "drive_through",
        "rest_area",
        "service_area",
    }
)


# How far up each road from a junction a signal, and up the rider's own
# approach a stop or yield sign, still belongs to the junction: about 100 ft.
# OSM in the District and Maryland puts `highway=traffic_signals` (and often
# `highway=stop`) on the stop-line nodes 7-30 m before the junction node, and
# the router flags the edge that ends there, not the junction (review r2: of 95
# junctions priced as having no signal, 49 had a signal flag within 30 m).
APPROACH_M = 30.0


@dataclass(frozen=True)
class RawJunction:
    """One node of a traced route, before the segment table says what is there."""

    m: float
    lon: float
    lat: float
    in_edge_id: int | None
    in_way: int
    out_way: int
    movement: Movement
    in_use: str | None
    out_use: str | None
    # Valhalla's `use` of each other edge at the node, and whether a car may
    # drive it one way only (`driveability` is not "both").
    others: tuple[tuple[str | None, bool], ...] = field(default_factory=tuple)
    # Valhalla's road class of the way the route arrives on, of the one it leaves
    # on, and of each other road at the node.
    in_class: str | None = None
    out_class: str | None = None
    other_classes: tuple[str | None, ...] = field(default_factory=tuple)
    # A point on the edge the route arrives by: half way along it, interpolated,
    # never one of its vertices (a vertex at a node would exclude every edge
    # there, the cross street's too, when a re-plan excludes it).
    approach: tuple[float, float] | None = None
    # The middle of the edge the route leaves by: excluded alone, it closes this movement and
    # leaves the junction open to every other (`core.refine`).
    leave: tuple[float, float] | None = None
    # The directed edge the route leaves by, which ties it to `/locate`'s.
    out_edge_id: int | None = None
    # The compass headings the route arrives and leaves on.
    in_heading: float | None = None
    out_heading: float | None = None
    # The rider's own edges before the in-edge whose far end is within
    # APPROACH_M of the node along the route (nearest first): a stop sign or a
    # signal on one is the rider's own, a stop line short of the junction.
    back_edge_ids: tuple[int, ...] = ()
    # The router flags a traffic signal at the node, or on the rider's own approach within
    # APPROACH_M of it (`routemaker.junction_delay`). From the trace alone: a signal up a
    # cross road only is not seen here (`core.junctions` reads those with `/locate`, and
    # the delay model takes its reading as `signals`: hunt J5).
    signal: bool = False
    # Each of `others`' headings away from the node (degrees), None where the router gave
    # none; empty for a junction built without them.
    other_headings: tuple[float | None, ...] = ()
    # Where the route enters a roundabout here (its in-edge is off the ring, its out-edge
    # on it: the router's `edge.roundabout`, asked by `calm.TRACE_ATTRIBUTES`), the
    # movement the ride round the ring makes, from the heading it arrives on to the
    # heading of the first edge off it: a right at the first exit, straight on, or a left
    # (a U-turn included) past the arms between (`intersections.ROUNDABOUT_FACTOR_ONTO`;
    # hunt J4). None elsewhere, and where the route ends on the ring.
    ring_movement: Movement | None = None
    # Which ways a bicycle may ride the edge the route arrives by (the router's
    # `edge.traversability`: "forward", "backward" or "both"); None where not asked.
    in_traversability: str | None = None

    @property
    def in_one_way(self) -> bool:
        """The rider arrives on an edge a bicycle may ride one way only, as the router reads
        it; False where it may be ridden both ways, or where that was not read."""
        return self.in_traversability in ("forward", "backward")

    @property
    def slip_lane(self) -> bool:
        return SLIP_LANE_USE in (self.in_use, self.out_use) or any(
            use == SLIP_LANE_USE for use, _one_way in self.others
        )

    @property
    def cross_road_count(self) -> int:
        """How many of the other edges at the node are roads a rider crosses.
        A way that only passes near the node (a sidepath three metres from the
        carriageway it follows) shares no node with it and so has none here."""
        return sum(1 for use, _one_way in self.others if use not in NOT_A_ROAD_USES)

    @property
    def has_cross_roads(self) -> bool:
        return self.cross_road_count > 0

    @property
    def possibly_busy(self) -> bool:
        """Whether any road at the node is of a class that can be LTS 3 or worse."""
        return any(
            cls in BUSY_CLASSES for cls in (self.in_class, self.out_class, *self.other_classes)
        )

    @property
    def marked_crossing(self) -> bool:
        """The route crosses by a mapped crossing way (Valhalla's
        `pedestrian_crossing`: a trail crossing a road, a crosswalk)."""
        return CROSSING_USE in (self.in_use, self.out_use)

    @property
    def path_crossing(self) -> bool:
        """The route arrives or leaves on a path, trail, cycletrack or
        sidewalk: a road it crosses here is a trail crossing (item 185)."""
        return self.in_use in PATH_USES or self.out_use in PATH_USES


def edge_id_of(edge: dict) -> int | None:
    """The directed edge's GraphId value, however the router spells it."""
    raw = edge.get("id")
    if isinstance(raw, dict):
        raw = raw.get("value")
    return int(raw) if isinstance(raw, int) else None


def midpoint_along(
    shape: list[tuple[float, float]], begin: int, end: int
) -> tuple[float, float] | None:
    """The point half way along `shape[begin..end]` by ground distance,
    interpolated between the two vertices it falls between; None where the
    stretch has no length."""
    if begin is None or end is None or begin >= end or end >= len(shape):
        return None
    lengths = [
        haversine_lonlat(a, b)
        for a, b in zip(shape[begin:end], shape[begin + 1 : end + 1], strict=True)
    ]
    total = sum(lengths)
    if total <= 0:
        return None
    half = total / 2
    for (a, b), length in zip(
        zip(shape[begin:end], shape[begin + 1 : end + 1], strict=True), lengths, strict=True
    ):
        if length > 0 and half <= length:
            t = half / length
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        half -= length
    return shape[end]


def trace_shape(trace: dict, fallback: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """The shape the trace's `begin_shape_index` and `end_shape_index` count
    in: the trace's own, where it was asked for. The router drops repeated and
    near-repeated vertices from the shape it was given, so the route's shape is
    not the same list (measured on the live router, Falls Church to the Capitol:
    927 vertices given, 922 traced, and the junctions read from the given shape
    drifted onto the wrong nodes for 245 of 342 edges)."""
    encoded = trace.get("shape")
    return decode_polyline6(encoded) if encoded else fallback


def separated_line(
    trace: dict, fallback: list[tuple[float, float]]
) -> tuple[list[tuple[float, float]], list[bool] | None]:
    """The traced leg's line (`trace_shape`) and, for each of its segments, whether it lies
    on a bridge or a tunnel edge (`edge.bridge`, `edge.tunnel`): what
    `avoid_junctions.passages` reads to tell a route over or under a junction from one
    through it (J6). None for the flags where the trace has no edges with shape indices
    (an older router, a test double): every segment at grade, as before."""
    line = trace_shape(trace, fallback)
    edges = trace.get("edges") or []
    if len(line) < 2 or not edges:
        return line, None
    flags = [False] * (len(line) - 1)
    for edge in edges:
        begin, end = edge.get("begin_shape_index"), edge.get("end_shape_index")
        if begin is None or end is None:
            return line, None
        if edge.get("bridge") or edge.get("tunnel"):
            for k in range(max(0, begin), min(end, len(flags))):
                flags[k] = True
    return line, flags


def decode_polyline6(encoded: str) -> list[tuple[float, float]]:
    """Valhalla's encoded shape (precision 6) as [(lon, lat), ...] (as
    `core.routing.decode_polyline6`, which this package may not import)."""
    coordinates: list[tuple[float, float]] = []
    index = lat = lon = 0
    while index < len(encoded):
        for axis in (0, 1):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if axis == 0:
                lat += delta
            else:
                lon += delta
        coordinates.append((lon / 1e6, lat / 1e6))
    return coordinates


def junctions_of_trace(
    trace: dict, shape: list[tuple[float, float]], offset_m: float = 0.0
) -> list[RawJunction]:
    """Every node the traced leg passes through where something is decided.

    `shape` is the leg's decoded shape (lon, lat), used only where the trace
    has no shape of its own (`trace_shape`); `offset_m` the metres the route
    has already gone. A node between two edges of the same way with no other
    road at it is a continuation and is left out, as is a node whose headings
    the router did not give."""
    return junctions_along(read_edges(trace, shape), offset_m)


@dataclass(frozen=True)
class EdgeReading:
    """A traced leg's junctions (`junctions_of_trace`) and, where asked, its edges' middles
    (`edge_midpoints`), read once at the leg's start (audit S19): each edge's metres
    (`steps`), each junction with the index of its in-edge, and each middle as (its edge's
    index, lon, lat, the edge's length). `junctions_along` and `marks_along` place them
    along the route by adding the steps up from the caller's offset, in the order the
    readings themselves add them, so a reading shifted gives exactly what one read at that
    offset does. None of it is changed after: a reading may be shared."""

    steps: tuple[float, ...]
    junctions: tuple[tuple[int, RawJunction], ...]
    marks: tuple[tuple[int, float, float, float], ...] | None = None


def read_edges(
    trace: dict,
    shape: list[tuple[float, float]],
    marks: bool = False,
    own: list[tuple[float, float]] | None = None,
) -> EdgeReading:
    """The leg's `EdgeReading` at offset 0, its edges' middles too with `marks`. `shape` as
    `junctions_of_trace`'s; `own` the trace's own shape (`trace_shape`), where the caller
    has decoded it already. Each edge's middle is found once, for its junction's `approach`
    and its mark both."""
    shape = own if own is not None and trace.get("shape") else trace_shape(trace, shape)
    edges = trace.get("edges") or []
    to_metres = 1609.344 if trace.get("units") == "miles" else 1000.0
    steps = tuple(float(edge.get("length") or 0.0) * to_metres for edge in edges)
    middles: dict[int, tuple[float, float] | None] = {}

    def middle(index: int) -> tuple[float, float] | None:
        if index not in middles:
            edge = edges[index]
            middles[index] = midpoint_along(
                shape, edge.get("begin_shape_index"), edge.get("end_shape_index")
            )
        return middles[index]

    junctions: list[tuple[int, RawJunction]] = []
    along = 0.0
    for index, (here, there) in enumerate(zip(edges, edges[1:], strict=False)):
        along += steps[index]
        end = here.get("end_shape_index")
        in_heading, out_heading = here.get("end_heading"), there.get("begin_heading")
        if end is None or end >= len(shape) or in_heading is None or out_heading is None:
            continue
        in_way, out_way = int(here.get("way_id") or 0), int(there.get("way_id") or 0)
        others = tuple(
            (other.get("use"), other.get("driveability") not in (None, "both"))
            for other in (here.get("end_node") or {}).get("intersecting_edges") or []
        )
        other_classes = tuple(
            other.get("road_class")
            for other in (here.get("end_node") or {}).get("intersecting_edges") or []
        )
        other_headings = tuple(
            None if other.get("begin_heading") is None else float(other["begin_heading"])
            for other in (here.get("end_node") or {}).get("intersecting_edges") or []
        )
        if in_way == out_way and not others:
            continue
        lon, lat = shape[end]
        junctions.append(
            (
                index,
                RawJunction(
                    m=along,
                    lon=lon,
                    lat=lat,
                    in_edge_id=edge_id_of(here),
                    in_way=in_way,
                    out_way=out_way,
                    movement=movement_of(float(in_heading), float(out_heading)),
                    in_use=here.get("use"),
                    out_use=there.get("use"),
                    others=others,
                    in_class=here.get("road_class"),
                    out_class=there.get("road_class"),
                    other_classes=other_classes,
                    approach=middle(index),
                    leave=middle(index + 1),
                    out_edge_id=edge_id_of(there),
                    in_heading=float(in_heading),
                    out_heading=float(out_heading),
                    back_edge_ids=_back_edge_ids(edges, index, to_metres),
                    signal=_signal_at(edges, index, to_metres),
                    other_headings=other_headings,
                    ring_movement=_ring_movement(edges, index),
                    in_traversability=here.get("traversability"),
                ),
            )
        )
    found = None
    if marks:
        found = []
        for index, length in enumerate(steps):
            point = middle(index)
            if point is not None and length > 0:
                found.append((index, point[0], point[1], length))
    return EdgeReading(steps, tuple(junctions), None if found is None else tuple(found))


def junctions_along(reading: EdgeReading, offset_m: float = 0.0) -> list[RawJunction]:
    """`reading`'s junctions at `offset_m` metres along the route: a new list, of the
    reading's own (unchanged) junctions where the offset is 0."""
    if offset_m == 0.0:
        return [raw for _index, raw in reading.junctions]
    out: list[RawJunction] = []
    along = offset_m
    walked = 0
    for index, raw in reading.junctions:
        while walked <= index:
            along += reading.steps[walked]
            walked += 1
        out.append(replace(raw, m=along))
    return out


def marks_along(
    reading: EdgeReading, offset_m: float = 0.0
) -> list[tuple[float, float, float, float]]:
    """`reading`'s edge middles at `offset_m` metres along the route, as `edge_midpoints`
    gives them; the reading must have been read with its marks."""
    if reading.marks is None:
        raise ValueError("an edge reading read without its marks")
    out = []
    along = offset_m
    walked = 0
    for index, lon, lat, length in reading.marks:
        while walked < index:
            along += reading.steps[walked]
            walked += 1
        out.append((along + length / 2, lon, lat, length))
    return out


def _signal_at(edges: list[dict], index: int, to_metres: float) -> bool:
    """Whether the router flags a signal at the node `edges[index]` arrives at: on the node,
    on the in-edge, or on one of the rider's edges before it that ends within APPROACH_M of
    the node along the route, short of an earlier junction with a road and not nearer one
    (`_nearer_earlier_junction`). A signal on an earlier junction or behind it is that
    junction's: most stop lines in the District and Maryland carry `highway=traffic_signals`
    with no direction, so the flag on the stop line for the other direction, just past a
    signalised junction the rider has crossed, read the same as their own stop line before
    the next one (the 2026-11-08 hunt, J2-1: a residential T 40 m past a suburban signal was
    timed as a second signal of its own, 15 s shown and 60 ranked, where it costs nothing)."""
    here = edges[index]
    if (here.get("end_node") or {}).get("traffic_signal") or here.get("traffic_signal"):
        return True
    gone = float(here.get("length") or 0.0) * to_metres
    for back in range(index - 1, -1, -1):
        if gone > APPROACH_M:
            return False
        edge = edges[back]
        if _meets_road(edge):
            # An earlier junction: its signal, or one behind it, is its own.
            return False
        if (
            edge.get("traffic_signal") or (edge.get("end_node") or {}).get("traffic_signal")
        ) and not _nearer_earlier_junction(edges, back, gone, to_metres):
            return True
        gone += float(edge.get("length") or 0.0) * to_metres
    return False


# Valhalla's road classes a junction is read at (`_meets_road`); a path's "service_other",
# a driveway's or a parking aisle's, is none.
_ROAD_CLASSES = frozenset(
    {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential"}
)


def _meets_road(edge: dict) -> bool:
    """Whether a road (not a path, driveway or service road) meets the node `edge` arrives at."""
    return any(
        other.get("use") not in NOT_A_ROAD_USES and other.get("road_class") in _ROAD_CLASSES
        for other in (edge.get("end_node") or {}).get("intersecting_edges") or []
    )


def _nearer_earlier_junction(edges: list[dict], back: int, gone: float, to_metres: float) -> bool:
    """Whether the route behind the node `edges[back]` arrives at, `gone` metres back from
    the junction asked about, reaches a junction with a road nearer to that node than
    `gone`: a signal flagged there is that junction's."""
    walked = float(edges[back].get("length") or 0.0) * to_metres
    for earlier in range(back - 1, -1, -1):
        if walked >= gone:
            return False
        if _meets_road(edges[earlier]):
            return True
        walked += float(edges[earlier].get("length") or 0.0) * to_metres
    return False


def _ring_movement(edges: list[dict], index: int) -> Movement | None:
    """The movement through the roundabout the route enters at the node `edges[index]`
    arrives at (`RawJunction.ring_movement`), or None where it enters none there."""
    if edges[index].get("roundabout") or not edges[index + 1].get("roundabout"):
        return None
    arrive = edges[index].get("end_heading")
    for after in edges[index + 2 :]:
        if after.get("roundabout"):
            continue
        leave = after.get("begin_heading")
        if arrive is None or leave is None:
            return None
        return movement_of(float(arrive), float(leave))
    return None


def _back_edge_ids(edges: list[dict], index: int, to_metres: float) -> tuple[int, ...]:
    """The ids of the route's edges before `edges[index]` (the in-edge) whose
    far end - the node they arrive at - is within APPROACH_M of the in-edge's
    end along the route, nearest first."""
    found: list[int] = []
    gone = float(edges[index].get("length") or 0.0) * to_metres
    for back in range(index - 1, -1, -1):
        if gone > APPROACH_M:
            break
        edge_id = edge_id_of(edges[back])
        if edge_id is not None:
            found.append(edge_id)
        gone += float(edges[back].get("length") or 0.0) * to_metres
    return tuple(found)


def edge_midpoints(
    trace: dict, shape: list[tuple[float, float]], offset_m: float = 0.0
) -> list[tuple[float, float, float, float]]:
    """Every traced edge's middle: (metres along the route at it, lon, lat,
    the edge's length), the middle interpolated half way along the edge's
    shape. The calm search excludes busy edges by these points: a piece's
    middle can sit within a metre or two of a node on a short stretch, and an
    exclusion there takes out the cross street as well."""
    return marks_along(read_edges(trace, shape, marks=True), offset_m)
