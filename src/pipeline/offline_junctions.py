"""What each movement through a junction costs, for the phone's search with no signal (the owner,
2026-12-25: without it "you'd go on side streets that end in impassable crossings on busy roads").

The server prices junctions after the router answers (`core.junctions`, `core.refine`); a phone
cannot, so the prices are worked out when the no-signal squares are cut, with the same code: each
junction's roads, signs and signals are laid out as the router's `/locate` answers them, and
`core.junctions` and `routemaker.intersections` read them as they read a route's. Nothing is priced
by a number of this module's own.

A price is of one movement, from one stretch to another, at one node. Where the server counts
several nodes of a junction once (`intersections.merge_nearby`: a divided road's two
carriageways), each node takes its share of the merged price, so a route through them pays it once.
The ride time is not known when a map is cut, so no hour's factor applies.
"""

from __future__ import annotations

import logging
import math
import os
import time
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import product
from pathlib import Path

from core import junctions, refine
from pipeline import forked
from pipeline.offline_turns import End, NodePrices
from pipeline.rebuild import RebuildTimedOut
from pipeline.schema import validate_schema_name
from routemaker import intersections as model
from routemaker.avoid_junctions import MATCH_RADIUS_M
from routemaker.geo import haversine_lonlat
from routemaker.trace_junctions import APPROACH_M, RawJunction

logger = logging.getLogger(__name__)

# How much round a box is read, degrees (about 250 ft): what lies up a junction's approaches. Our
# default, unmeasured.
MARGIN_DEG = 0.001
# Boxes to a square's side: only one box's roads are held in memory at a time. Our default,
# unmeasured.
BOXES = 8
# At most this many processes price them, whatever the processors: about 200 MB each at the most
# crowded box. Our default, unmeasured past 4.
WORKERS_MAX = 8
# Slices of the boxes for each process: the roads crowd into a few squares. Our default, unmeasured.
SLICES = 64
# The longest the pricing may take, seconds, whatever is left of a rebuild's own budget: 497 squares
# took 34 minutes on one processor (2026-12-26). Our default, unmeasured for a larger map.
PRICING_MAX_S = 3 * 3600
# Prices are kept to this many feet, and one under two steps (6 seconds of riding) is left out. Our
# defaults, unmeasured.
STEP_FT = 50
# A price's extra: halves of a red junction (`refine.red_price_s`), an Avoid-rated junction, or an
# orange one, whose feet can make a longer route worth its miles as an unflagged one's cannot
# (`refine.stress_weight_m`).
RED_HALVES = 2
AVOID = 3
ORANGE = 4
# How much of a road's line its heading at a node is read over, metres. Our default, unmeasured.
HEADING_M = 15.0

SIGNAL, STOP, YIELD = "signal", "stop", "yield"


@dataclass(frozen=True)
class Sign:
    """A signal or sign on a node: the way's direction it faces (1 along its order, -1 against,
    0 both), and whether only the lesser road stops (`stop=minor`)."""

    kind: str
    direction: int = 0
    minor: bool = False


@dataclass(frozen=True)
class Piece:
    """What the segment table says of a stretch of a way."""

    road: model.Road
    trail: bool
    link: bool
    facility: str
    points: tuple[tuple[float, float], ...] = ()


@dataclass(frozen=True)
class Line:
    """A way near a square. `ridden`: a bicycle may ride it, one-way as `direction`."""

    way_id: int
    node_ids: tuple[int, ...]
    points: tuple[tuple[float, float], ...]
    name: str | None
    ridden: bool
    direction: int
    pieces: tuple[Piece, ...]


def sign_of(tags: Mapping[str, str], marked: bool = False, agency: bool = False) -> Sign | None:
    """The signal or sign the router reads on a node: `highway`, and a signalized crossing or one
    the rebuild `marked`, an agency's over the node's own tags (`derives_signal`,
    lua/routemaker_remap.lua)."""
    from pipeline import signals

    highway = tags.get("highway")
    reopened = highway == "crossing" and tags.get("bicycle") in ("no", "none")
    if agency and not reopened and highway in (None, "crossing", "stop", "give_way"):
        return Sign(SIGNAL)
    faces = {"forward": 1, "backward": -1}
    if highway == "traffic_signals":
        return Sign(SIGNAL, faces.get(tags.get("traffic_signals:direction") or "", 0))
    if highway in ("stop", "give_way"):
        kind = STOP if highway == "stop" else YIELD
        return Sign(kind, faces.get(tags.get("direction") or "", 0), tags.get("stop") == "minor")
    if highway not in (None, "crossing"):
        return None
    if tags.get("crossing") in signals.NOT_SIGNALISED or tags.get("crossing:signals") == "no":
        return None
    if reopened:
        return None
    if marked or (highway == "crossing" and signals.is_signalised(tags)):
        return Sign(SIGNAL)
    return None


def read_signs(
    pbf: Path | str, marked: Mapping[int, Mapping[str, str]]
) -> Iterator[tuple[int, float, float, Sign]]:
    """The signals and signs on the source extract's nodes, with those the rebuild `marked`
    (`signals.node_tags`, `agency_signals.node_tags`): one pass over its nodes."""
    import osmium

    from pipeline import agency_signals

    tagged = osmium.filter.KeyFilter("highway", "crossing", "crossing:signals")
    left = set(marked)
    nodes = osmium.FileProcessor(str(pbf), osmium.osm.NODE).with_filter(tagged)
    for node in nodes:
        tags = {tag.k: tag.v for tag in node.tags}
        mark = marked.get(node.id, {})
        left.discard(node.id)
        sign = sign_of(tags, bool(mark), agency_signals.NODE_TAG in mark)
        if sign is not None:
            yield node.id, node.location.lon, node.location.lat, sign
    # Marked, with no tag of their own that the filter passes.
    if left:
        nodes = osmium.FileProcessor(str(pbf), osmium.osm.NODE)
        for node in nodes.with_filter(osmium.filter.IdFilter(left)):
            yield node.id, node.location.lon, node.location.lat, Sign(SIGNAL)


@dataclass(frozen=True)
class Ratings:
    """The ratings and lists the server reads at plan time, near a square."""

    raters: Mapping[int, model.RaterRating]
    riders: tuple[model.Rating, ...] = ()
    beacons: tuple[model.Beacon, ...] = ()
    avoid: tuple[tuple[float, float], ...] = ()


# A way's stretch between two nodes of the router's, as ridden: line, first and last place in it.
Edge = tuple[int, int, int]
# A route through a node: the edge in and the edge out.
Move = tuple[Edge, Edge]


class _Heads:
    """The roads round a square, laid out as the router's `/locate` answers them."""

    def __init__(self, lines: Sequence[Line], signs: Mapping[int, Sign], ratings: Ratings) -> None:
        self.lines = lines
        self.signs = signs
        self.ratings = ratings
        uses: dict[int, int] = defaultdict(int)
        for line in lines:
            for node in line.node_ids:
                uses[node] += 1
            uses[line.node_ids[0]] += 1
            uses[line.node_ids[-1]] += 1
        # Where the router has a node: ways meet or end, or there is a sign.
        self.cuts: list[list[int]] = []
        # The edges leaving each node.
        self.leaving: dict[int, list[Edge]] = defaultdict(list)
        self.at: dict[int, tuple[float, float]] = {}
        for index, line in enumerate(lines):
            cut = [i for i, n in enumerate(line.node_ids) if uses[n] > 1 or n in signs]
            self.cuts.append(cut)
            for a, b in zip(cut, cut[1:], strict=False):
                self.leaving[line.node_ids[a]].append((index, a, b))
                self.leaving[line.node_ids[b]].append((index, b, a))
            for i in cut:
                self.at[line.node_ids[i]] = line.points[i]
        self._entries: dict[Edge, dict] = {}
        self._headings: dict[Edge, float] = {}
        self._ids: dict[Edge, int] = {}
        self._roads: dict[tuple[int, int], tuple[Piece, model.Road]] = {}
        self._junctions: dict[Move, model.Junction | None] = {}
        self._nodes: dict[Edge, junctions.Node | None] = {}
        self._answers: dict[int, dict] = {}
        self._arounds: dict[int, dict] = {}

    def begin(self, edge: Edge) -> int:
        return self.lines[edge[0]].node_ids[edge[1]]

    def end(self, edge: Edge) -> int:
        return self.lines[edge[0]].node_ids[edge[2]]

    def ridden(self, edge: Edge) -> bool:
        """Whether a bicycle may ride the edge the way it runs."""
        line, a, b = edge
        way = self.lines[line]
        return way.ridden and way.direction != (-1 if b > a else 1)

    def _id(self, edge: Edge) -> int:
        return self._ids.setdefault(edge, len(self._ids) + 1)

    def metres(self, edge: Edge) -> float:
        line, a, b = edge
        points = self.lines[line].points[min(a, b) : max(a, b) + 1]
        return sum(haversine_lonlat(p, q) for p, q in zip(points, points[1:], strict=False))

    def heading(self, edge: Edge) -> float:
        """The compass heading the edge leaves its first node on."""
        if edge not in self._headings:
            line, a, b = edge
            points = self.lines[line].points
            step = 1 if b > a else -1
            x0, y0 = points[a]
            here, gone, at = points[a], 0.0, points[a + step]
            for i in range(a + step, b + step, step):
                part = haversine_lonlat(here, points[i])
                if part > 0 and gone + part >= HEADING_M:
                    t = (HEADING_M - gone) / part
                    at = (
                        here[0] + (points[i][0] - here[0]) * t,
                        here[1] + (points[i][1] - here[1]) * t,
                    )
                    break
                gone += part
                here = at = points[i]
            east = (at[0] - x0) * math.cos(math.radians(y0))
            self._headings[edge] = math.degrees(math.atan2(east, at[1] - y0)) % 360.0
        return self._headings[edge]

    def arrives(self, edge: Edge) -> float:
        """The compass heading it reaches its last node on."""
        return (self.heading((edge[0], edge[2], edge[1])) + 180.0) % 360.0

    def piece(self, line: int, node: int) -> tuple[Piece, model.Road]:
        """The segment table's piece of the way at a node (its nearest: `roads_by_way`)."""
        way = self.lines[line]
        key = (line, node if len(way.pieces) > 1 else 0)
        if key not in self._roads:
            at = self.at[node]
            piece = min(
                way.pieces,
                key=lambda p: min((haversine_lonlat(at, q) for q in p.points), default=0.0),
            )
            self._roads[key] = piece, model.by_traffic(_alone(piece.road)).incoming
        return self._roads[key]

    def busy(self, line: int, node: int) -> bool:
        piece, by_traffic = self.piece(line, node)
        return not piece.trail and (piece.road.busy or by_traffic.busy)

    def _signed(self, edge: Edge) -> str | None:
        """The signal or sign the edge arrives at."""
        line, a, b = edge
        node = self.end(edge)
        sign = self.signs.get(node)
        if sign is None or sign.direction == (-1 if b > a else 1):
            return None
        if sign.minor and not sign.direction:
            roads = {e[0]: self.piece(e[0], node) for e in self.leaving[node]}
            top = max((p.road.level for p, _ in roads.values() if not p.trail), default=0.0)
            if roads[line][0].road.level >= top:
                return None
        return sign.kind

    def entry(self, edge: Edge) -> dict:
        """The edge as a verbose `/locate` answer has it (`junctions.LOCATE_EDGE_FIELDS`)."""
        if edge not in self._entries:
            line, a, b = edge
            way = self.lines[line]
            piece, _ = self.piece(line, self.end(edge))
            car = not piece.trail and (b > a or not piece.road.oneway)
            lane = {"lane": "dedicated", "protected": "separated"}.get(piece.facility, "none")
            sign = self._signed(edge)
            use = "path" if piece.trail else "ramp" if piece.link else "road"
            self._entries[edge] = {
                "edge_id": {"value": self._id(edge)},
                "edge": {
                    "access": {"car": car},
                    "classification": {"use": use, "link": piece.link},
                    "cycle_lane": lane,
                    "end_node": self.end(edge),
                    "forward": True,
                    "traffic_signal": sign == SIGNAL,
                    "stop_sign": sign == STOP,
                    "yield_sign": sign == YIELD,
                },
                "edge_info": {
                    "way_id": way.way_id,
                    "names": [way.name] if way.name else [],
                    "shape": _line6(way.points[a], way.points[b]),
                },
            }
        return self._entries[edge]

    def answer(self, node: int) -> dict:
        """`/locate` at the node."""
        if node not in self._answers:
            place = {"correlated_lon": self.at[node][0], "correlated_lat": self.at[node][1]}
            edges = []
            for edge in self.leaving[node]:
                back = (edge[0], edge[2], edge[1])
                out = {**self.entry(edge), **place, "percent_along": 0.0}
                into = {**self.entry(back), **place, "percent_along": 1.0}
                edges += [
                    {**out, "heading": self.heading(edge)},
                    {**into, "heading": self.arrives(back)},
                ]
            self._answers[node] = {"edges": edges, "nodes": [self._located(node)]}
        return self._answers[node]

    def _located(self, node: int) -> dict:
        signal = node in self.signs and self.signs[node].kind == SIGNAL
        lon, lat = self.at[node]
        return {"node_id": node, "lon": lon, "lat": lat, "traffic_signal": signal}

    def around(self, node: int) -> dict:
        """`/locate` round the node (APPROACH_M): the edges of the nodes within reach of it."""
        if node not in self._arounds:
            seen, waiting = {node}, [node]
            edges: dict[Edge, None] = {}
            while waiting:
                for edge in self.leaving[waiting.pop()]:
                    edges[edge] = edges[edge[0], edge[2], edge[1]] = None
                    to = self.end(edge)
                    if (
                        to not in seen
                        and haversine_lonlat(self.at[node], self.at[to]) <= APPROACH_M
                    ):
                        seen.add(to)
                        waiting.append(to)
            self._arounds[node] = {
                "edges": [self.entry(e) for e in edges],
                "nodes": [self._located(n) for n in seen],
            }
        return self._arounds[node]

    def straight(self, edge: Edge) -> Edge | None:
        """The way on from the edge's end, straight ahead, as a bicycle may ride it."""
        came = self.arrives(edge)
        best, least = None, model.STRAIGHT_MAX_DEG
        for out in self.leaving[self.end(edge)]:
            turn = abs((self.heading(out) - came + 180.0) % 360.0 - 180.0)
            if out != (edge[0], edge[2], edge[1]) and turn <= least and self.ridden(out):
                best, least = out, turn
        return best

    def before(self, edge: Edge) -> Edge | None:
        """The way straight in to the edge's first node."""
        left = self.heading(edge)
        best, least = None, model.STRAIGHT_MAX_DEG
        for out in self.leaving[self.begin(edge)]:
            came = (out[0], out[2], out[1])
            turn = abs((self.arrives(came) - left + 180.0) % 360.0 - 180.0)
            if out != edge and turn <= least and self.ridden(came):
                best, least = came, turn
        return best

    def node(self, came: Edge) -> junctions.Node | None:
        """The junction an edge arrives at, as `junctions.node_from_locate` reads it."""
        if came not in self._nodes:
            node = self.end(came)
            answer = self.answer(node)
            found = junctions.node_from_locate(answer, self._raw(came, None), approaches=False)
            # Its approaches are read only where no signal is at the node (`junctions.nodes_at`).
            if found is not None and (
                junctions.control_of(found) is not model.Control.SIGNAL
                or model.beacon_at(*self.at[node], self.ratings.beacons) is not None
            ):
                back, gone, edge = [], self.metres(came), self.before(came)
                while edge is not None and gone <= APPROACH_M and len(back) < 8:
                    back.append(self._id(edge))
                    gone += self.metres(edge)
                    edge = self.before(edge)
                raw = self._raw(came, None, tuple(back))
                found = junctions.node_from_locate(answer, raw, self.around(node))
            self._nodes[came] = found
        return self._nodes[came]

    def _raw(self, came: Edge, out: Edge | None, back: tuple[int, ...] = ()) -> RawJunction:
        node = self.end(came)
        uses = [self.entry(e)["edge"]["classification"]["use"] for e in (came, out) if e]
        arrives = self.arrives(came)
        leaves = self.heading(out) if out else arrives
        return RawJunction(
            m=0.0,
            lon=self.at[node][0],
            lat=self.at[node][1],
            in_edge_id=self._id(came),
            in_way=self.lines[came[0]].way_id,
            out_way=self.lines[(out or came)[0]].way_id,
            movement=model.movement_of(arrives, leaves),
            in_use=uses[0],
            out_use=uses[-1],
            out_edge_id=self._id(out) if out else None,
            in_heading=arrives,
            out_heading=leaves,
            back_edge_ids=back,
        )

    def junction(self, came: Edge, out: Edge) -> model.Junction | None:
        """The movement's junction, as the server's model takes it, before its raters' reading."""
        key = (came, out)
        if key not in self._junctions:
            self._junctions[key] = self._junction(came, out)
        return self._junctions[key]

    def _junction(self, came: Edge, out: Edge) -> model.Junction | None:
        node = self.node(came)
        if node is None:
            return None
        leaving = self._id(out)
        node = replace(node, out_arm=next((a for a in node.arms if leaving in a.edge_ids), None))
        at = self.end(came)
        roads = {
            (0, self.lines[e[0]].way_id): self.piece(e[0], at)[0].road for e in self.leaving[at]
        }
        built = junctions.build_junctions([self._raw(came, out)], {0: node}, roads)
        if self.ratings.beacons:
            signs = [junctions.control_of(node, signals=False)]
            built = model.with_beacons(built, self.ratings.beacons, signs)
        return model.with_ratings(built, self.ratings.riders)[0]

    def beside(self, came: Edge, out: Edge) -> list[tuple[float, int, Edge, Edge]]:
        """The movement among those a rider makes straight on within MERGE_WITHIN_M before and
        after it: (metres from it, node, edge in, edge out), in order."""
        found = [(0.0, self.end(came), came, out)]
        m, edge = -self.metres(came), came
        while m >= -model.MERGE_WITHIN_M and (before := self.before(edge)) is not None:
            found.insert(0, (m, self.end(before), before, edge))
            m, edge = m - self.metres(before), before
        m, edge = self.metres(out), out
        while m <= model.MERGE_WITHIN_M and (after := self.straight(edge)) is not None:
            found.append((m, self.end(edge), edge, after))
            m, edge = m + self.metres(after), after
        return found

    def price(self, came: Edge, out: Edge) -> tuple[int, int]:
        """The movement's price: STEP_FT steps, and its extra (RED_HALVES a whole red, ORANGE)."""
        own = self.junction(came, out)
        if own is None:
            return 0, 0
        raters = self.ratings.raters
        node = self.end(came)
        # Alone first: most movements cost nothing, and what is beside one only lowers it.
        solo = model.assess(replace(own, rater=raters.get(node)))
        if solo is None or solo.cost_ft < 2 * STEP_FT:
            return 0, 0
        route, place = [], 0
        for m, at, one, other in self.beside(came, out):
            if m == 0.0:
                place = len(route)
            junction = own if m == 0.0 else self.junction(one, other)
            if junction is not None and (len(self.leaving[at]) > 2 or m == 0.0):
                route.append(replace(junction, m=m))
        near = [raters[at] for _m, at, _a, _b in self.beside(came, out) if at in raters]
        route = model.share_controls(model.with_raters(route, near))
        events = [model.assess(junction) for junction in route]
        mine = events[place]
        if mine is None or mine.cost_ft <= 0:
            return 0, 0
        total = sum(e.cost_ft for e in events if e is not None)
        for merged in model.merge_nearby([e for e in events if e is not None]):
            if abs(merged.m) <= 2 * model.MERGE_WITHIN_M and merged.cost_ft > 0:
                share = mine.cost_ft / total
                severity = refine.avoidance_severity(merged)
                extra = ORANGE if severity == model.ORANGE else 0
                if severity == model.RED:
                    # A small share of a red one is flagged all the same.
                    extra = round(RED_HALVES * share) or ORANGE
                return round(merged.cost_ft * share / STEP_FT), extra
        return 0, 0

    def read(self, node: int) -> bool:
        """Whether the server would read the junction at all (`junctions.events_of`): a road that is
        busy, or a rating that can cost something. The segment table has no road class, so a road's
        level stands for it."""
        rated = self.ratings.raters.get(node)
        hardest = max((s or 0.0 for s in rated.stress), default=0.0) if rated else 0.0
        roads = [e[0] for e in self.leaving[node] if not self.piece(e[0], node)[0].trail]
        return (
            hardest >= model.RATER_FREE_BELOW
            or any(self.busy(line, node) for line in roads)
            or (
                hardest >= model.RATER_GIVE_WAY_FROM
                and any(self.piece(line, node)[0].road.level >= 2 for line in roads)
            )
            or model.rating_at(*self.at[node], self.ratings.riders) is not None
        )

    def prices(self, node: int, avoid: bool) -> NodePrices | None:
        """The node's priced movements, or None where every one is free."""
        edges = sorted(
            (e for e in self.leaving[node] if self.lines[e[0]].ridden),
            key=lambda e: self._end(e),
        )
        if not (avoid or self.read(node)):
            return None
        moves = []
        for i, back in enumerate(edges):
            came = (back[0], back[2], back[1])
            for j, out in enumerate(edges):
                if i == j or not (self.ridden(came) and self.ridden(out)):
                    continue
                steps, extra = self.price(came, out)
                if avoid:
                    extra = AVOID
                if steps or extra:
                    moves.append((i, j, min(steps, 255), extra))
        return NodePrices(node, tuple(map(self._end, edges)), tuple(moves)) if moves else None

    def _end(self, edge: Edge) -> End:
        line, a, b = edge
        way = self.lines[line]
        return way.way_id, way.node_ids[a + (1 if b > a else -1)]


def _alone(road: model.Road) -> model.Junction:
    return model.Junction(0.0, 0.0, 0.0, model.Movement.STRAIGHT, road, road)


def _line6(*points: tuple[float, float]) -> str:
    """The points as the router encodes a shape (precision 6)."""
    out = []
    lat = lon = 0
    for x, y in points:
        new_lat, new_lon = round(y * 1e6), round(x * 1e6)
        for delta in (new_lat - lat, new_lon - lon):
            delta = ~(delta << 1) if delta < 0 else delta << 1
            while delta >= 0x20:
                out.append(chr((0x20 | (delta & 0x1F)) + 63))
                delta >>= 5
            out.append(chr(delta + 63))
        lat, lon = new_lat, new_lon
    return "".join(out)


def node_prices(
    lines: Iterable[Line],
    signs: Mapping[int, Sign],
    ratings: Ratings,
    box: tuple[float, float, float, float] | None = None,
) -> Iterator[NodePrices]:
    """The priced movements at every junction of `lines` in `box` (west, south, east, north; its
    west and south sides are in it)."""
    heads = _Heads(
        [line for line in lines if len(line.node_ids) > 1 and line.pieces], signs, ratings
    )
    here = [
        node
        for node, (lon, lat) in heads.at.items()
        if len(heads.leaving[node]) > 1
        and (box is None or (box[0] <= lon < box[2] and box[1] <= lat < box[3]))
    ]
    avoid = set()
    for point in ratings.avoid:
        # The junction's own node: one charge for each pass.
        near = min(
            (n for n in here if len(heads.leaving[n]) > 2),
            key=lambda n: haversine_lonlat(point, heads.at[n]),
            default=None,
        )
        if near is not None and haversine_lonlat(point, heads.at[near]) <= MATCH_RADIUS_M:
            avoid.add(near)
    for node in here:
        found = heads.prices(node, node in avoid)
        if found is not None:
            yield found


# --- The staging tables, a square at a time -------------------------------------------------------

_LINES = """
SELECT osm_way_id, node_ids, ST_AsBinary(geometry), name, true, direction
FROM {schema}.offline_way WHERE geometry && ST_MakeEnvelope(%s, %s, %s, %s, 4326)
UNION ALL
SELECT osm_way_id, node_ids, ST_AsBinary(geometry), name, false, 0
FROM {schema}.offline_barred WHERE geometry && ST_MakeEnvelope(%s, %s, %s, %s, 4326)
ORDER BY 1
"""
_PIECES = """
SELECT osm_way_id, GREATEST(stress_tier, stress_unsmoothed_tier),
       stress_half AND GREATEST(stress_tier, stress_unsmoothed_tier) = stress_tier,
       road_speed_mph, road_lanes, road_oneway, volume_aadt, road_default_speed_mph, road_urban,
       facility, is_trail_class, road_link, ST_AsBinary(geometry)
FROM {schema}.segment WHERE geometry && ST_MakeEnvelope(%s, %s, %s, %s, 4326)
"""
_SIGNS = """
SELECT node_id, kind, direction, minor FROM {schema}.offline_sign
WHERE geometry && ST_MakeEnvelope(%s, %s, %s, %s, 4326)
"""
_RATERS = """
SELECT node, ST_X(location), ST_Y(location), control, by_model,
       cross_stress, left_stress, along_stress
FROM core_junctionrater WHERE location && ST_MakeEnvelope(%s, %s, %s, %s, 4326)
"""
_SQUARES = """
SELECT DISTINCT floor(ST_X(p) / %s)::int, floor(ST_Y(p) / %s)::int
FROM {schema}.offline_way, LATERAL (VALUES (ST_StartPoint(geometry)), (ST_EndPoint(geometry))) v(p)
ORDER BY 1, 2
"""


def squares_in(schema: str) -> list[tuple[int, int]]:
    """The squares with a way's end in them."""
    from core.offline_packs import SQUARE_DEG

    return _rows(schema, _SQUARES, [SQUARE_DEG, SQUARE_DEG])


def _rows(schema: str, query: str, params: Sequence = ()) -> list[tuple]:
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute(query.format(schema=validate_schema_name(schema)), params)
        return cursor.fetchall()


def read_roads(
    schema: str, box: tuple[float, float, float, float]
) -> tuple[list[Line], dict[int, Sign], dict[int, model.RaterRating]]:
    """The roads that touch a box (west, south, east, north), and the signs and the raters' ratings
    in it."""
    from pipeline.offline_packs import line_points

    pieces: dict[int, list[Piece]] = defaultdict(list)
    for way, tier, half, speed, lanes, oneway, aadt, default, urban, *rest in _rows(
        schema, _PIECES, box
    ):
        facility, trail, link, at = rest
        road = model.Road(
            tier,
            speed,
            lanes,
            oneway,
            aadt,
            default_speed_mph=default,
            urban=urban,
            painted_lane=facility == "lane",
            half=bool(half),
        )
        pieces[way].append(Piece(road, trail, link, facility, line_points(bytes(at))))
    lines = [
        Line(way, tuple(nodes), line_points(bytes(at)), *rest, tuple(pieces.get(way, ())))
        for way, nodes, at, *rest in _rows(schema, _LINES, [*box, *box])
    ]
    signs = {node: Sign(*rest) for node, *rest in _rows(schema, _SIGNS, box)}
    raters = {
        node: model.RaterRating(lon, lat, tuple(stress), (None,) * 3, control or "", by_model)
        for node, lon, lat, control, by_model, *stress in _rows(schema, _RATERS, box)
    }
    return lines, signs, raters


def read_prices(
    schema: str,
    squares: Iterable[tuple[int, int]] | None = None,
    workers: int | None = None,
    deadline: float | None = None,
) -> Iterator[NodePrices]:
    """The priced movements at every junction of `schema` (in `squares`, all of them if None); none
    where the map was built before the tables this reads.

    In up to `workers` forked processes (None: a processor each, WORKERS_MAX at most), each with a
    database connection of its own and one box's roads in memory; the same prices in the same
    order as one process gives.

    Past `deadline` (a `time.monotonic` instant), or PRICING_MAX_S from its start, it stops with
    `RebuildTimedOut`, its processes killed."""
    limit = time.monotonic() + PRICING_MAX_S
    deadline = limit if deadline is None else min(deadline, limit)
    from core import avoid_junctions, flashing_signals
    from core.junction_suggestions import approved_ratings

    tables = [f"{schema}.offline_sign", f"{schema}.offline_barred"]
    if None in _rows(schema, "SELECT to_regclass(%s), to_regclass(%s)", tables)[0]:
        logger.warning("no-signal squares: %s has no junction tables: no junction prices", schema)
        return
    whole = Ratings(
        {},
        approved_ratings(),
        flashing_signals.active(),
        tuple((a.lon, a.lat) for a in avoid_junctions.approved()),
    )
    boxes = [
        (x, y)
        for sx, sy in (squares_in(schema) if squares is None else squares)
        for x, y in product(
            range(sx * BOXES, (sx + 1) * BOXES), range(sy * BOXES, (sy + 1) * BOXES)
        )
    ]
    here = os.getpid()

    def price(start: int, stop: int) -> list[tuple[int, bytes]]:
        if os.getpid() != here:
            _own_connection()
        return [
            (found.node, found.pack())
            for x, y in boxes[start:stop]
            for found in _box_prices(schema, x, y, whole)
        ]

    if workers is None:
        workers = min(forked.available_cores(), WORKERS_MAX)
    if not forked.will_fork(len(boxes), workers, BOXES):
        # One box at a time, so no more is held than the caller keeps.
        for i, (x, y) in enumerate(boxes):
            if time.monotonic() >= deadline:
                raise RebuildTimedOut(
                    f"the junction pricing ran out of time with {len(boxes) - i} of {len(boxes)}"
                    " boxes left"
                )
            yield from _box_prices(schema, x, y, whole)
        return
    parts = forked.map_slices(
        price, len(boxes), workers, BOXES, deadline=deadline, slices_per_worker=SLICES
    )
    for i, part in enumerate(parts):
        parts[i] = []
        for node, packed in part:
            yield NodePrices.unpack(node, packed)


# The connections a forked child was born with, held so that it never closes the parent's.
_inherited: list = []


def _own_connection() -> None:
    """In a forked child, once: a database connection of its own."""
    from django.db import connections

    if not _inherited:
        _inherited.append(connections["default"])
        connections["default"] = connections.create_connection("default")


def _box_prices(schema: str, x: int, y: int, whole: Ratings) -> Iterator[NodePrices]:
    from core.offline_packs import SQUARE_DEG

    side = SQUARE_DEG / BOXES
    box = (x * side, y * side, (x + 1) * side, (y + 1) * side)
    west, south = box[0] - MARGIN_DEG, box[1] - MARGIN_DEG
    east, north = box[2] + MARGIN_DEG, box[3] + MARGIN_DEG
    lines, signs, raters = read_roads(schema, (west, south, east, north))
    ratings = Ratings(
        raters,
        tuple(r for r in whole.riders if west <= r.lon <= east and south <= r.lat <= north),
        tuple(b for b in whole.beacons if west <= b.lon <= east and south <= b.lat <= north),
        tuple(p for p in whole.avoid if west <= p[0] <= east and south <= p[1] <= north),
    )
    yield from node_prices(lines, signs, ratings, box)
