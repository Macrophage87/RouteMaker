"""How a walk is chosen among the router's ways, and the crossings it says (Stephen, 2026-11-02:
"Make sure to note crosswalks and prefer signalled crossings", "Add some penalty for more
dangerous crossings, especially sliplanes", "Signalled only against busy roads, similar to how
it's done by bike", "Also penalize walking along a road without a sidewalk, especially a busier
one").

Valhalla's pedestrian costing knows none of this: it charges a few seconds for crossing a
bigger road, never asks whether a signal stops its traffic, and prices a carriageway with no
sidewalk as it prices a sidewalk. So a walk asks the router for its other ways too
(`ALTERNATES`), traces each (`/trace_attributes`, one call a way), and takes the way whose
walking time plus these charges is least:

- A crossing of a busy road with no signal (`UNSIGNALLED_S`): a primary or secondary road
  (`BUSY_CLASSES`) costs two minutes, a trunk road or motorway (`SEVERE_CLASSES`) four, and a
  minute more where there is no crosswalk (`UNMARKED_S`). A quiet street is crossed anywhere
  for nothing, as a ride crosses one: a signal is sought only where the road is busy. The
  router names a crossed road's class alone (not its speed, lanes or count, which the bike
  junction model reads from the segment table), so the class is the busy test here.
- A slip lane crossed with no signal (`SLIP_LANE_S`): a minute more, whatever its class:
  turning traffic comes fast round it and seldom looks.
- Walking along a main road's carriageway with no sidewalk mapped: each second on it costs
  `ROADSIDE_FACTORS` more by how busy the road is (`roadside_level`), as much again on a
  collector, three times more on a busy road. The bike graph's stress marks in the lane
  count (10, 11 and 15 "lanes") are read as the tiers they mark, not as lanes. A
  neighbourhood street is not charged: its sidewalks are seldom mapped on it, so "none
  mapped" would charge nearly every one.

A signal is the router's flag on the crossing's own nodes and edges, which a signalled
crosswalk carries (`highway=traffic_signals`, written onto `crossing=traffic_signals` nodes by
lua/routemaker_remap.lua). A crosswalk is a mapped crossing way (Valhalla's
`pedestrian_crossing`, from `footway=crossing`), marked or not.

Only the router's own ways are compared: where none of them passes the signal, the walk
crosses where the best of them does, and says so (`crossing_turns`). Where a trace fails or no
time is left, the router's first way is walked as it was, with no crossings said.
"""

from __future__ import annotations

import contextvars
import logging
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from itertools import pairwise

from routemaker import calm, describe, ice_spots
from routemaker.geo import Point, bearing, haversine
from routemaker.trace_junctions import CROSSING_USE, NOT_A_ROAD_USES, SLIP_LANE_USE

from . import beside_roads

logger = logging.getLogger(__name__)

# How many other ways a walk asks the router for (Valhalla's `alternates`; the graphs' own
# `max_alternates` is 3).
ALTERNATES = 2

# What a walk's trace asks for.
TRACE_ATTRIBUTES = (
    "edge.length",
    "edge.use",
    "edge.road_class",
    "edge.sidewalk",
    "edge.speed_limit",
    "edge.lane_count",
    "edge.traffic_signal",
    "edge.names",
    "edge.mean_elevation",
    "edge.bridge",
    "edge.begin_heading",
    "edge.end_heading",
    "edge.begin_shape_index",
    "edge.end_shape_index",
    "node.traffic_signal",
    "node.intersecting_edge.use",
    "node.intersecting_edge.road_class",
    "node.intersecting_edge.driveability",
    "shape",
)

# Valhalla's uses that are not a carriageway: a walk on one is off the road.
WALKWAY_USES = frozenset(
    {
        "footway",
        "sidewalk",
        "path",
        "pedestrian",
        "cycleway",
        CROSSING_USE,
        "steps",
        "mountain_bike",
        "bridleway",
        "living_street",
        "elevator",
        "track",
    }
)

# The ways a run counts as off the street (`Reading.trail_m`, core.run_plan): a trail, a park path
# or a track, packed gravel and dirt alike; never a sidewalk or a crossing.
TRAIL_USES = frozenset(
    {"footway", "path", "pedestrian", "cycleway", "mountain_bike", "bridleway", "track"}
)
# The key `choose` keeps the chosen way's `Reading.ways` under in its leg, for `walk_turns`.
WAYS_KEY = "ways"
# Valhalla's `mean_elevation` where the graph has no elevation there.
NO_ELEVATION_BELOW_M = -1000.0
# What a flight of steps with no name is called (the app has the word in each language).
STAIRS = "stairs"

QUIET, MEDIUM, BUSY, SEVERE = 0, 1, 2, 3
SEVERE_CLASSES = frozenset({"motorway", "trunk"})
BUSY_CLASSES = frozenset({"primary", "secondary"})
MEDIUM_CLASSES = frozenset({"tertiary", "unclassified"})

UNSIGNALLED_S = {BUSY: 120.0, SEVERE: 240.0}
UNMARKED_S = 60.0
SLIP_LANE_S = 60.0
ROADSIDE_FACTORS = {QUIET: 0.0, MEDIUM: 1.0, BUSY: 3.0, SEVERE: 3.0}
# A road this fast (posted, km/h) or with this many lanes in the walk's direction is busy to
# walk along, whatever its class (`intersections.TRAFFIC_HEAVY_MPH`, 30 mph; two lanes a way,
# `TRAFFIC_MULTILANE_EACH_WAY`); from MEDIUM_KPH (25 mph) a collector.
BUSY_KPH = 48.0
MEDIUM_KPH = 40.0
BUSY_LANES = 2
# The lane counts that are not lanes: the bike graph's stress marks, which the remap writes as
# `lanes:forward`/`lanes:backward` to steer the bicycle costing (lua/routemaker_remap.lua
# `GRADED_LANES`, `HALF_GRADED_LANES`, `HALF_LOW_LANES`; `routemaker.calm`), and which a walk's
# trace of the same graph reads back as `edge.lane_count`. Read as lanes they made every
# street rated 2.5 (10 "lanes"), 3.5 (11) or 4 (15) busy to walk along (hunt finding C6,
# 2026-11-08): a 2.5 residential street with no sidewalk mapped, nearly every one, was charged
# three times its walking time, and lost Run's quiet-street credit. Each now reads as the tier
# it marks (`roadside_level`).
GRADED_LANES = calm.GRADED_LANES
HALF_GRADED_LANES = calm.HALF_GRADED_LANES
HALF_LOW_LANES = calm.HALF_LOW_LANES

# The crossings a walk says: at most this many (a walk is short).
MAX_CROSSINGS = 20


def roadside_level(edge: dict) -> int:
    """How busy a carriageway is to walk along with no sidewalk: by its class, its posted
    speed and its lanes a way. A stress mark in the lane count is read as the tier it marks,
    never as lanes (`GRADED_LANES`): LTS 4 or Avoid (15) is busy, 3.5 (11) at least a
    collector, and 2.5 (10) says nothing of its lanes, so its class and speed decide."""
    cls = str(edge.get("road_class") or "")
    if cls in SEVERE_CLASSES:
        return SEVERE
    speed = edge.get("speed_limit")
    speed = float(speed) if isinstance(speed, (int, float)) else 0.0
    lanes = edge.get("lane_count")
    lanes = int(lanes) if isinstance(lanes, (int, float)) else 1
    floor = QUIET
    if lanes >= GRADED_LANES:
        return BUSY
    if lanes == HALF_GRADED_LANES:
        floor, lanes = MEDIUM, 1
    elif lanes == HALF_LOW_LANES:
        lanes = 1
    if cls in BUSY_CLASSES or speed >= BUSY_KPH or lanes >= BUSY_LANES:
        return BUSY
    if cls in MEDIUM_CLASSES or speed >= MEDIUM_KPH:
        return MEDIUM
    return floor


def crossing_level(classes: Sequence[str]) -> int:
    """How busy the roads crossed are, by the busiest one's class."""
    level = QUIET
    for cls in classes:
        if cls in SEVERE_CLASSES:
            return SEVERE
        if cls in BUSY_CLASSES:
            level = BUSY
        elif cls in MEDIUM_CLASSES and level < MEDIUM:
            level = MEDIUM
    return level


@dataclass(frozen=True)
class Crossing:
    """One road (or a slip lane and its road, at one crosswalk) the walk crosses."""

    m: float  # metres along the walk
    point: tuple[float, float]
    level: int
    signal: bool
    marked: bool  # by a crosswalk (a mapped crossing way)
    slip: bool
    # The names of the ways the walk is on either side of it: never the road crossed.
    own: frozenset[str] = frozenset()
    # Where its road is looked up: a crosswalk's middle (`point` may be its kerb, nearer the
    # street it runs beside), the way the walk heads there, and the crosswalk's length.
    # `heading` is None where the trace did not say.
    middle: tuple[float, float] | None = None
    heading: float | None = None
    metres: float = 0.0

    @property
    def penalty_s(self) -> float:
        if self.signal:
            return 0.0
        out = UNSIGNALLED_S.get(self.level, 0.0)
        if self.level >= BUSY and not self.marked:
            out += UNMARKED_S
        if self.slip:
            out += SLIP_LANE_S
        return out

    @property
    def said(self) -> bool:
        """Said in the walk's directions: every crosswalk, and any busy road crossed."""
        return self.marked or self.level >= BUSY or self.slip

    @property
    def control(self) -> str:
        if self.signal:
            return "signal"
        return "crosswalk" if self.marked else "none"


@dataclass(frozen=True)
class Reading:
    """A traced way's charges, and what a run weighs besides (core.run_plan): its metres on
    trails (`TRAIL_USES`), its length, and its climb and descent from the edges' mean
    elevations (None where the graph has none)."""

    roadside_s: float = 0.0
    crossings: tuple[Crossing, ...] = field(default_factory=tuple)
    trail_m: float = 0.0
    metres: float = 0.0
    # Quiet streets (a road at QUIET to walk along), and the metres in unbroken stretches of
    # trail or quiet street at least LONG_STRETCH_M long, no crossing or busier road between.
    quiet_m: float = 0.0
    long_m: float = 0.0
    climb_m: float | None = None
    descent_m: float | None = None
    # The bridges it crosses (`ice_spots.bridges`, from the edges' `bridge`).
    bridges: tuple = ()
    # On a plan for ice (`icy`): the steep descents, bridges and reported spots on the way
    # (`ice_spots.Spot`) and their price in seconds (`with_ice`); none and 0 otherwise.
    ice: tuple = ()
    ice_s: float = 0.0
    # Its edges in order, (metres, what the way is: `way_word`), for its unnamed turns' words.
    ways: tuple[tuple[float, str | None], ...] = ()

    @property
    def penalty_s(self) -> float:
        return self.roadside_s + sum(c.penalty_s for c in self.crossings) + self.ice_s

    @property
    def signals(self) -> int:
        """The signalled crossings: each a wait for the light."""
        return sum(1 for c in self.crossings if c.signal)


def _decode(encoded: str) -> list[tuple[float, float]]:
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


def _roads(edge: dict) -> list[dict]:
    """The roads (open to cars) at the node `edge` arrives at, other than the walk's own."""
    node = edge.get("end_node") or {}
    return [
        other
        for other in node.get("intersecting_edges") or []
        if other.get("use") not in NOT_A_ROAD_USES and other.get("driveability") is not None
    ]


def _signal(edge: dict) -> bool:
    return bool(edge.get("traffic_signal") or (edge.get("end_node") or {}).get("traffic_signal"))


def way_word(use: str) -> str | None:
    """What a way with no name is called, as a ride's description calls it: "sidewalk", "path"
    (`TRAIL_USES`), "service road", "alley", "stairs"; CROSSING_USE for a crosswalk; None for
    any other."""
    if use in ("sidewalk", CROSSING_USE):
        return use
    if use == "steps":
        return STAIRS
    if use in TRAIL_USES:
        return describe.UNNAMED_PATH
    return describe.SERVICE_WORDS.get(use)


def _degrees(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def _middle(shape: Sequence[tuple[float, float]], first: dict, last: dict) -> dict:
    """A crosswalk's `Crossing.middle`, `heading` and `metres`, from its first edge to its
    last; empty where the trace has no line for it."""
    a, b = first.get("begin_shape_index"), last.get("end_shape_index")
    if not (isinstance(a, int) and isinstance(b, int) and 0 <= a < b < len(shape)):
        return {}
    line = [Point(*p) for p in shape[a : b + 1]]
    steps = [haversine(p, q) for p, q in pairwise(line)]
    total = sum(steps)
    if total <= 0:
        return {}
    gone = 0.0
    middle = line[0]
    for p, q, step in zip(line, line[1:], steps, strict=False):
        if step > 0 and gone + step >= total / 2:
            f = (total / 2 - gone) / step
            middle = Point(p.lon + (q.lon - p.lon) * f, p.lat + (q.lat - p.lat) * f)
            break
        gone += step
    return {
        "middle": (middle.lon, middle.lat),
        "heading": bearing(line[0], line[-1]),
        "metres": total,
    }


def _walkway(edge: dict) -> bool:
    return str(edge.get("use") or "") in WALKWAY_USES


def read(trace: dict, seconds_per_m: float) -> Reading:
    """The charges of one traced walk (`TRACE_ATTRIBUTES`; lengths in kilometres), its time on
    foot at `seconds_per_m`."""
    edges = trace.get("edges") or []
    shape = _decode(trace["shape"]) if isinstance(trace.get("shape"), str) else []
    starts: list[float] = []
    along = 0.0
    for edge in edges:
        starts.append(along)
        along += float(edge.get("length") or 0.0) * 1000.0

    def node_point(index: int) -> tuple[float, float] | None:
        end = edges[index].get("end_shape_index")
        if isinstance(end, int) and 0 <= end < len(shape):
            return shape[end]
        return None

    roadside = 0.0
    for edge in edges:
        if _walkway(edge) or str(edge.get("sidewalk") or "none") in ("left", "right", "both"):
            continue
        if str(edge.get("use") or "") not in ("road", SLIP_LANE_USE):
            continue
        level = roadside_level(edge)
        if level == QUIET:
            # A neighbourhood street's sidewalk is seldom mapped on it (OSM's `sidewalk=*`):
            # read as none, every street would be charged. Only a main road is.
            continue
        metres = float(edge.get("length") or 0.0) * 1000.0
        roadside += metres * seconds_per_m * ROADSIDE_FACTORS[level]

    crossings: list[Crossing] = []
    taken: set[int] = set()  # node indices (the end of edges[i]) already in a crossing
    i = 0
    while i < len(edges):
        if edges[i].get("use") != CROSSING_USE:
            i += 1
            continue
        first = i
        while i + 1 < len(edges) and edges[i + 1].get("use") == CROSSING_USE:
            i += 1
        last = i
        nodes = [n for n in range(first - 1, last + 1) if 0 <= n < len(edges) - 1]
        roads = [road for n in nodes for road in _roads(edges[n])]
        taken.update(nodes)
        i += 1
        if not roads:
            continue
        signal = any(_signal(edges[n]) for n in range(max(first - 1, 0), last + 1))
        middle = first if first < last else max(first - 1, 0)
        point = node_point(middle) or node_point(first)
        if point is None:
            continue
        crossings.append(
            Crossing(
                m=starts[middle] + float(edges[middle].get("length") or 0.0) * 1000.0,
                point=point,
                level=crossing_level([str(r.get("road_class") or "") for r in roads]),
                signal=signal,
                marked=True,
                slip=any(r.get("use") == SLIP_LANE_USE for r in roads),
                own=_names(edges[max(first - 1, 0) : last + 2]),
                **_middle(shape, edges[first], edges[last]),
            )
        )
    for n in range(len(edges) - 1):
        if n in taken:
            continue
        here, there = edges[n], edges[n + 1]
        roads = _roads(here)
        if not roads:
            continue
        if _walkway(here) and _walkway(there):
            pass  # a path or sidewalk across a road with no crossing mapped
        elif not _walkway(here) and not _walkway(there):
            # Along a carriageway, straight on past a side road: it crosses that road. A turn
            # off it is not read as a crossing (it may be onto the near side).
            if not _straight_on(here, there):
                continue
        else:
            continue
        point = node_point(n)
        if point is None:
            continue
        crossings.append(
            Crossing(
                m=starts[n] + float(here.get("length") or 0.0) * 1000.0,
                point=point,
                level=crossing_level([str(r.get("road_class") or "") for r in roads]),
                signal=_signal(here),
                marked=False,
                slip=any(r.get("use") == SLIP_LANE_USE for r in roads),
                own=_names([here, there]),
                middle=point,
                heading=_degrees(here.get("end_heading")),
            )
        )
    crossings.sort(key=lambda c: c.m)
    trail = sum(
        float(edge.get("length") or 0.0) * 1000.0
        for edge in edges
        if str(edge.get("use") or "") in TRAIL_USES
    )
    # A stretch ends at every crossing of a road busier than quiet, or with a light.
    quiet, long = _calm(edges, [c.m for c in crossings if c.signal or c.level > QUIET])
    climb, descent = _climb(edges)
    return Reading(
        round(roadside, 1),
        tuple(_merged(crossings)),
        trail_m=round(trail, 1),
        metres=round(along, 1),
        quiet_m=round(quiet, 1),
        long_m=round(long, 1),
        climb_m=climb,
        descent_m=descent,
        bridges=tuple(ice_spots.bridges([_Deck(e) for e in edges])),
        ways=tuple(
            (float(e.get("length") or 0.0) * 1000.0, way_word(str(e.get("use") or "")))
            for e in edges
        ),
    )


class _Deck:
    """A traced edge as `ice_spots.bridges` reads a piece: its metres and whether a bridge."""

    def __init__(self, edge: dict) -> None:
        self.metres = float(edge.get("length") or 0.0) * 1000.0
        self.bridge = bool(edge.get("bridge"))


# --- Ice and snow -----------------------------------------------------------------------------
# The owner, 2026-12-06: "Can runs and walks be done?" A plan asked with `ice` weighs its ways
# on foot for ice too: each of the router's ways pays for its steep descents (from the leg's
# own elevation samples, asked for by `walk_turns.directions`), its bridges and the spots
# riders reported, at the prices a ride pays (`ice_spots.spots_s`; our default, unmeasured),
# in `Reading.penalty_s`, so a walk's and a run's choice among the router's ways counts them.
# How often along a leg the router samples its elevation for the descents, metres: a ride's
# interval (`routing.ELEVATION_INTERVAL_M`).
ELEVATION_INTERVAL_M = 30
_ice: contextvars.ContextVar[tuple[float, tuple]] = contextvars.ContextVar(
    "walk_pricing_ice", default=(0.0, ())
)


@contextmanager
def icy(weight: float, reports: Sequence = ()) -> Iterator[None]:
    """Within the block, the plan's ways on foot are weighed for ice at `weight`
    (`ice_spots.scale`; 0: not), with the riders' reports priced for it
    (`routemaker.winter_reports.Priced`)."""
    token = _ice.set((float(weight or 0.0), tuple(reports)))
    try:
        yield
    finally:
        _ice.reset(token)


def ice_weight() -> float:
    return _ice.get()[0]


def with_ice(reading: Reading, leg: dict) -> Reading:
    """`reading` with the leg's ice spots and their price, on a plan for ice; else as it is."""
    weight, reports = _ice.get()
    if weight <= 0:
        return reading
    length_m = float((leg.get("summary") or {}).get("length") or 0.0) * 1000.0
    profile = [
        (min(i * ELEVATION_INTERVAL_M, length_m), h)
        for i, h in enumerate(leg.get("elevation") or [])
    ]
    shape = _decode(leg["shape"]) if reports and isinstance(leg.get("shape"), str) else []
    found = ice_spots.reported(shape, reports) + ice_spots.descents(profile) + list(reading.bridges)
    return replace(reading, ice=tuple(found), ice_s=round(ice_spots.spots_s(found, weight), 1))


# A stretch of trail or quiet street this long (metres), unbroken, is a runner's long stretch
# (Stephen, 2026-11-02: "Runners like long safe paths and roads too").
LONG_STRETCH_M = 800.0


# Streets as quiet as a road at QUIET to run along; and ways that carry a stretch on without
# counting as quiet themselves (a sidewalk beside an unknown road, a service way).
QUIET_STREET_USES = frozenset({"living_street", "culdesac"})
CONTINUING_USES = frozenset({"sidewalk", "service_road", "driveway", "alley"})


def _calm(edges: Sequence[dict], breaks: Sequence[float] = ()) -> tuple[float, float]:
    """(metres on quiet streets, trail and quiet-street metres in long unbroken stretches): a
    calm edge is a trail (`TRAIL_USES`) or a quiet street; a sidewalk or service way carries
    a stretch on, counting to its length but never credited itself (trails over sidewalks);
    any other edge breaks it, and so does a crossing at `breaks` (metres along) whether or
    not it has an edge of its own."""
    marks = sorted(breaks)
    quiet = long = run = calm = along = 0.0
    k = 0

    def close() -> None:
        nonlocal long, run, calm
        if run >= LONG_STRETCH_M:
            long += calm
        run = calm = 0.0

    for edge in edges:
        use = str(edge.get("use") or "")
        metres = float(edge.get("length") or 0.0) * 1000.0
        start, along = along, along + metres
        on_road = (use == "road" and roadside_level(edge) == QUIET) or use in QUIET_STREET_USES
        if on_road:
            quiet += metres
        credited = use in TRAIL_USES or on_road
        if not (credited or use in CONTINUING_USES):
            close()
            continue
        while k < len(marks) and marks[k] < start:
            k += 1
        # A crossing inside or at the end of this edge: the stretch ends there.
        at = start
        while k < len(marks) and marks[k] <= along:
            run += marks[k] - at
            calm += (marks[k] - at) if credited else 0.0
            close()
            at = marks[k]
            k += 1
        run += along - at
        calm += (along - at) if credited else 0.0
    close()
    return quiet, long


def _climb(edges: Sequence[dict]) -> tuple[float | None, float | None]:
    """(climb, descent) in metres from one edge's mean elevation to the next's; (None, None)
    where fewer than two edges have one. Rough (an edge's own rise is averaged away) but it
    never counts a climb that is not there."""
    heights = []
    for edge in edges:
        value = edge.get("mean_elevation")
        if isinstance(value, (int, float)) and value > NO_ELEVATION_BELOW_M:
            heights.append(float(value))
    if len(heights) < 2:
        return None, None
    up = sum(max(b - a, 0.0) for a, b in zip(heights, heights[1:], strict=False))
    down = sum(max(a - b, 0.0) for a, b in zip(heights, heights[1:], strict=False))
    return round(up, 1), round(down, 1)


# Two crossings this close along the walk are one road's two halves (a divided road, a
# crosswalk split by an island): one crossing, priced and said once.
SAME_CROSSING_M = 30.0


def _merged(crossings: list[Crossing]) -> list[Crossing]:
    """`crossings` (in order along the walk) with each run of crossings within SAME_CROSSING_M
    of the one before made one: its busiest road, a signal where either half has one (a
    junction's signal is often mapped on one node; the busier road's own where one is busier), a
    crosswalk where either is. A slip lane
    is never merged with its road: each is crossed and said on its own."""
    out: list[Crossing] = []
    for crossing in crossings:
        last = out[-1] if out else None
        if (
            last is not None
            and crossing.m - last.m <= SAME_CROSSING_M
            and crossing.slip == last.slip
        ):
            busier = crossing if crossing.level > last.level else last
            out[-1] = Crossing(
                m=last.m,
                point=busier.point,
                level=busier.level,
                # Where both are as busy, a signal on either is the junction's; else the
                # busier road's own.
                signal=(last.signal or crossing.signal)
                if crossing.level == last.level
                else busier.signal,
                marked=last.marked or crossing.marked,
                slip=last.slip,
                own=last.own | crossing.own,
                middle=busier.middle,
                heading=busier.heading,
                metres=busier.metres,
            )
            continue
        out.append(crossing)
    return out


def _names(edges: Sequence[dict]) -> frozenset[str]:
    return frozenset(
        n for edge in edges for n in edge.get("names") or [] if isinstance(n, str) and n
    )


# A walk along a carriageway that bends less than this at a junction goes straight on across
# the side road (a street's name may change there: South to North Broadway).
STRAIGHT_DEG = 40.0


def _straight_on(a: dict, b: dict) -> bool:
    """Whether the walk goes straight on from edge `a` to edge `b`: by their headings, and
    where the router gave none, by a name the two share."""
    end, begin = a.get("end_heading"), b.get("begin_heading")
    if isinstance(end, (int, float)) and isinstance(begin, (int, float)):
        turn = abs((float(begin) - float(end) + 180.0) % 360.0 - 180.0)
        return turn < STRAIGHT_DEG
    names_a = {n for n in a.get("names") or [] if isinstance(n, str)}
    names_b = {n for n in b.get("names") or [] if isinstance(n, str)}
    return bool(names_a & names_b)


Ask = Callable[[str, dict], object]


@dataclass(frozen=True)
class Chosen:
    """The walk taken: the router's leg, and the crossings it says (`crossing_turns`)."""

    leg: dict
    crossings: tuple[Crossing, ...] = ()
    # The charges that chose it, for the log and the tests: (way's index, seconds) a way.
    scores: tuple[tuple[int, float], ...] = ()
    # Its reading (None where it was not traced), for a run's climb and trail metres.
    reading: Reading | None = None


def trace_payload(leg: dict, costing_options: dict | None) -> dict:
    return {
        "encoded_polyline": leg.get("shape", ""),
        "shape_match": "walk_or_snap",
        "costing": "pedestrian",
        "costing_options": costing_options or {},
        "filters": {"attributes": list(TRACE_ATTRIBUTES), "action": "include"},
        "units": "kilometers",
    }


def _legs(answer: dict) -> list[dict]:
    out = []
    for trip in [answer.get("trip") or {}] + [
        (alt or {}).get("trip") or {} for alt in answer.get("alternates") or []
    ]:
        legs = trip.get("legs") or []
        if len(legs) == 1 and isinstance(legs[0].get("shape"), str):
            out.append(legs[0])
    return out


# How a way is scored from its walking time and its reading: a walk's is the time and the charges;
# a run weighs trails and waits besides (core.run_plan.weigh).
Weigh = Callable[[float, Reading], float]


def walk_score(seconds: float, reading: Reading) -> float:
    return seconds + reading.penalty_s


def choose(
    answer: dict, ask: Ask, costing_options: dict | None = None, weigh: Weigh = walk_score
) -> Chosen | None:
    """The router's way (of `answer`'s, with its `alternates`) whose walking time and charges
    are least (`weigh`), with its crossings. `ask(action, payload)` asks the router and gives
    its answer, or None where it cannot (refused, out of time). None where `answer` has no
    leg."""
    legs = _legs(answer)
    if not legs:
        return None
    best: tuple[float, int, Reading] | None = None
    scores: list[tuple[int, float]] = []
    for index, leg in enumerate(legs):
        trace = ask("trace_attributes", trace_payload(leg, costing_options))
        if not isinstance(trace, dict) or not trace.get("edges"):
            if index == 0:
                return Chosen(legs[0])
            continue
        summary = leg.get("summary") or {}
        seconds = float(summary.get("time") or 0.0)
        metres = float(summary.get("length") or 0.0) * 1000.0
        try:
            reading = with_ice(read(trace, seconds / metres if metres > 0 else 0.75), leg)
        except (TypeError, ValueError, KeyError, IndexError) as error:
            logger.info("a walk's trace could not be read: %s", error)
            if index == 0:
                return Chosen(legs[0])
            continue
        score = weigh(seconds, reading)
        scores.append((index, round(score, 1)))
        if best is None or score < best[0]:
            best = (score, index, reading)
    assert best is not None
    _score, index, reading = best
    leg = {**legs[index], WAYS_KEY: reading.ways}
    return Chosen(leg, reading.crossings, tuple(scores), reading)


def crossing_turns(crossings: Sequence[Crossing], ask: Ask) -> list[dict]:
    """The crossings a walk says (`Crossing.said`), as its turns carry them: {"movement":
    "cross", "street" (the road crossed, by `/locate` on the cars' graph; None where it has no
    name or none is found), "point", "control" ("signal", "crosswalk" or "none"), "busy",
    "slip"}, and "m", its metres along the walk, which `walk_turns.turns_of` places it by and
    drops."""
    said = [c for c in crossings if c.said][:MAX_CROSSINGS]
    if not said:
        return []
    names: list[str | None] = [None] * len(said)
    answer = ask(
        "locate",
        {
            "locations": [
                {
                    "lon": (c.middle or c.point)[0],
                    "lat": (c.middle or c.point)[1],
                    "radius": round(beside_roads.crossed_reach(c.metres)),
                }
                for c in said
            ],
            "costing": "auto",
            "verbose": True,
        },
    )
    if isinstance(answer, list):
        for i, found in enumerate(answer[: len(said)]):
            names[i] = _road_name(found, said[i])
    return [
        {
            "movement": "cross",
            "street": names[i],
            "point": [round(c.point[0], 6), round(c.point[1], 6)],
            "control": c.control,
            "busy": c.level >= BUSY,
            "slip": c.slip,
            "m": c.m,
        }
        for i, c in enumerate(said)
    ]


def _road_name(found, crossing: Crossing) -> str | None:
    """The name of the road crossed, from one `/locate` answer: the nearest that runs more
    across the walk than along it (`beside_roads.road_crossed`), not one the walk is on
    (`Crossing.own`). At a corner the street walked beside is often the nearer (a walk along
    Grace Street over 8th Street was told "Cross Grace Street"). Where neither the walk's
    heading nor any road's line is known, just the nearest. Its street name before its route
    number (`describe.street_label`)."""
    if not isinstance(found, dict):
        return None
    edges = [e for e in found.get("edges") or [] if isinstance(e, dict)]
    if crossing.heading is not None and any((e.get("edge_info") or {}).get("shape") for e in edges):
        return beside_roads.road_crossed(
            edges,
            crossing.heading,
            crossing.middle or crossing.point,
            beside_roads.crossed_reach(crossing.metres),
            crossing.own,
        )
    edges.sort(key=lambda e: float(e.get("distance") or 0.0))
    for entry in edges:
        classification = (entry.get("edge") or {}).get("classification") or {}
        if classification.get("use") not in (None, "road", SLIP_LANE_USE):
            continue
        names = [
            n for n in (entry.get("edge_info") or {}).get("names") or [] if isinstance(n, str) and n
        ]
        if names and not crossing.own.intersection(names):
            return describe.street_label(names)
    return None
