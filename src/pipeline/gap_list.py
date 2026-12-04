"""Gaps in the calm network, ranked by what fixing each would join (the advocacy toolkit; the
owner, 2026-12-04: "Let's build it").

Furth, Mekuria and Nixon (2016) found a city's calm streets form islands cut apart by a few busy
links and crossings. This finds them in the map's own network, around one spot:

- calm ways (LTS 2 or calmer, ridden rather than walked; LTS 2.5 and up is busy) are joined
  into islands where they meet;
- a node a busy way passes through is a barrier: calm ways that meet only there are not joined,
  unless the junction's raters found the crossing calm (`cross_stress` at most CALM_CROSS); a
  divided road's two carriageways, joined by a piece under MEDIAN_M, are one crossing;
- a junction of calm streets the raters found hard to cross is a barrier too;
- a gap is either such a barrier crossing between two islands (fix: a calm crossing), or a busy
  stretch of at most LINK_MAX_M between two islands (fix: a calm link along it).

Each gap joins two islands; what it is worth is the smaller island's miles (the miles a rider on
one side could newly reach at low stress, counted once), per mile of fix, with a crossing counted
as FIX_FLOOR_M. One gap a pair of islands, the shortest fix. Islands under ISLAND_MIN_M are
driveways and stubs, left out.

Direction is ignored: a one-way calm street joins its island both ways here (a contraflow lane
is a separate fix). Pure: no database; `core.gaps` reads the ways.
"""

from __future__ import annotations

import heapq
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence

from pipeline.offline_network import EDGE_WALK, OfflineEdge, OfflineWay, split_edges

# LTS 2 or calmer is calm (level times 2 at most 4); anything above, LTS 2.5 included, is busy
# (the LTS method's split between "interested but concerned" riders and the rest: Furth et al.
# 2016; the half step on the busy side so that no road is neither, the review of 2026-12-04).
CALM_LEVEL2 = 4
BUSY_LEVEL2 = 5
# A junction rated this calm or calmer to cross joins what meets there (the LTS scale: LTS 2).
CALM_CROSS = 2.0
# The longest busy stretch a link gap spans: about a third of a mile (our default, unmeasured):
# longer is a corridor project, which the corridor report reads.
LINK_MAX_M = 550.0
# A crossing fix counts as this long, so a crossing and a short link compare on one scale (our
# default, unmeasured; about 260 ft, a wide junction and its approaches).
FIX_FLOOR_M = 80.0
# Islands shorter than this are left out: a driveway or a dead-end stub (our default, unmeasured).
ISLAND_MIN_M = 400.0
# A calm piece this short between two barrier nodes is a divided road's median crossing: the two
# nodes are one crossing (our default, unmeasured; a wide median with turn lanes).
MEDIAN_M = 40.0
METRES_PER_MILE = 1609.344


class _Islands:
    """Union-find over calm edge ends."""

    def __init__(self) -> None:
        self.up: dict[object, object] = {}

    def find(self, key: object) -> object:
        self.up.setdefault(key, key)
        root = key
        while self.up[root] != root:
            root = self.up[root]
        while self.up[key] != root:
            self.up[key], key = root, self.up[key]
        return root

    def join(self, a: object, b: object) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.up[ra] = rb


def _calm(edge: OfflineEdge) -> bool:
    return edge.level2 <= CALM_LEVEL2 and not edge.flags & EDGE_WALK


def _busy(edge: OfflineEdge) -> bool:
    return edge.level2 >= BUSY_LEVEL2


def find(
    ways: Iterable[OfflineWay],
    cross_stress: Mapping[int, float] | None = None,
    *,
    limit: int = 10,
    junction_of: Mapping[int, str] | None = None,
) -> list[dict]:
    """The gaps among `ways`, best first, at most `limit`. `cross_stress` is the junction
    raters' crossing level by node. Each gap: {kind ("crossing" or "link"), node (a crossing's)
    or nodes (a link's ends), line ([lon, lat] points: the crossing's spot, or the link's path),
    fix_m, busy_level, names (the busy roads), rated_cross (the raters' level, or None),
    joins_m (the smaller island's length), sides_m (both islands), score}. `junction_of` gives
    each rated node's junction: the raters' one rating is copied to every node of a junction,
    driveway and alley nodes too, so a junction with any busy node is a busy road's crossing
    and never splits the calm streets at its other nodes (the review, 2026-12-04)."""
    cross_stress = cross_stress or {}
    junction_of = junction_of or {}
    edges = split_edges(ways)
    busy_at: dict[int, list[OfflineEdge]] = defaultdict(list)
    for edge in edges:
        if _busy(edge):
            busy_at[edge.a_node].append(edge)
            busy_at[edge.b_node].append(edge)

    busy_junctions = {junction_of[n] for n in busy_at if n in junction_of}

    def calm_barrier(node: int) -> bool:
        """Calm streets meeting at a junction the raters found hard to cross (a blind corner,
        a wide skewed junction): intersections are often the worse gap (the owner, 2026-12-04:
        "Often these are more of an issue")."""
        rated = cross_stress.get(node)
        return (
            node not in busy_at
            and rated is not None
            and rated > CALM_CROSS
            and junction_of.get(node, node) not in busy_junctions
        )

    def barrier(node: int) -> bool:
        if node not in busy_at:
            return calm_barrier(node)
        rated = cross_stress.get(node)
        return rated is None or rated > CALM_CROSS

    def end(node: int, i: int, name: str | None) -> object:
        """A calm edge's end at a barrier is its own: calm ways that meet only there stay
        apart. At a hard junction of calm streets, a street ridden straight on crosses nothing:
        its own pieces (by name) stay joined."""
        if not barrier(node):
            return node
        if name and calm_barrier(node):
            return (node, name)
        return (node, i)

    islands = _Islands()
    ends: list[tuple[int, object, object]] = []
    for i, edge in enumerate(edges):
        if not _calm(edge):
            continue
        a = end(edge.a_node, i, edge.name)
        b = end(edge.b_node, i, edge.name)
        islands.join(a, b)
        ends.append((i, a, b))
    length: dict[object, float] = defaultdict(float)
    at_node: dict[int, set[object]] = defaultdict(set)
    for i, a, _b in ends:
        edge = edges[i]
        root = islands.find(a)
        length[root] += edge.length_m
        at_node[edge.a_node].add(root)
        at_node[edge.b_node].add(root)
    big = {root for root, m in length.items() if m >= ISLAND_MIN_M}
    touching = {node: roots & big for node, roots in at_node.items() if roots & big}

    best: dict[frozenset, dict] = {}

    def offer(pair: frozenset, gap: dict) -> None:
        held = best.get(pair)
        if held is None or gap["fix_m"] < held["fix_m"]:
            best[pair] = gap

    point = {}
    for edge in edges:
        point[edge.a_node] = edge.coordinates[0]
        point[edge.b_node] = edge.coordinates[-1]

    # Crossings: a barrier where two islands meet. A divided road's carriageways are crossed at
    # two nodes joined by a short calm piece across the median: they are one crossing.
    median = _Islands()
    for edge in edges:
        if (
            _calm(edge)
            and edge.length_m <= MEDIAN_M
            and barrier(edge.a_node)
            and barrier(edge.b_node)
        ):
            median.join(edge.a_node, edge.b_node)
    crossings: dict[object, list[int]] = defaultdict(list)
    for node in set(busy_at) | set(cross_stress):
        if barrier(node):
            crossings[median.find(node)].append(node)
    for nodes in crossings.values():
        roots = set().union(*(touching.get(n, set()) for n in nodes))
        if len(roots) < 2:
            continue
        nodes.sort()
        roads = [e for n in nodes for e in busy_at.get(n, ())]
        rated = [cross_stress[n] for n in nodes if n in cross_stress]
        calm_junction = not roads
        if calm_junction:
            # A hard junction of calm streets: named by the streets that meet there.
            roads = [e for e in edges if e.a_node in nodes or e.b_node in nodes]
        ordered = sorted(roots, key=lambda r: -length[r])
        for other in ordered[1:]:
            offer(
                frozenset((ordered[0], other)),
                {
                    "kind": "crossing",
                    "node": nodes[0],
                    "line": [list(point[n]) for n in nodes],
                    "fix_m": 0.0,
                    # A calm junction's level is the raters' crossing level, not its streets'.
                    "busy_level": max(rated) if calm_junction else max(e.level2 for e in roads) / 2,
                    "names": sorted({e.name for e in roads if e.name}),
                    "rated_cross": max(rated) if rated else None,
                    "nodes": nodes,
                    "_pair": (ordered[0], other),
                },
            )

    # Links: the shortest busy stretch from each island's edge to another island.
    links: dict[int, list[tuple[OfflineEdge, int]]] = defaultdict(list)
    for edge in edges:
        if _busy(edge):
            links[edge.a_node].append((edge, edge.b_node))
            links[edge.b_node].append((edge, edge.a_node))
    for start, roots in touching.items():
        if start not in links:
            continue
        seen: dict[int, float] = {start: 0.0}
        queue: list[tuple[float, int, tuple]] = [(0.0, start, ())]
        while queue:
            dist, node, path = heapq.heappop(queue)
            if dist > seen.get(node, float("inf")):
                continue
            if path:
                for root in touching.get(node, ()):
                    for own in roots:
                        if root != own:
                            _offer_link(offer, own, root, start, node, path, dist, length)
                if node in touching:
                    continue
            for edge, onward in links[node]:
                step = dist + edge.length_m
                if step <= LINK_MAX_M and step < seen.get(onward, float("inf")):
                    seen[onward] = step
                    heapq.heappush(queue, (step, onward, (*path, (edge, node))))

    out = []
    for gap in best.values():
        a, b = gap.pop("_pair")
        sides = sorted((length[a], length[b]), reverse=True)
        gap["joins_m"] = round(sides[1])
        gap["sides_m"] = [round(sides[0]), round(sides[1])]
        gap["fix_m"] = round(gap["fix_m"])
        gap["score"] = round(sides[1] / max(gap["fix_m"], FIX_FLOOR_M), 2)
        out.append(gap)
    out.sort(key=lambda g: (-g["score"], -g["joins_m"]))
    return out[:limit]


def _offer_link(offer, own, root, start, end, path, dist, length) -> None:
    line: list[list[float]] = []
    for edge, came_from in path:
        points = edge.coordinates if came_from == edge.a_node else tuple(reversed(edge.coordinates))
        line.extend([list(p) for p in (points if not line else points[1:])])
    roads = [edge for edge, _ in path]
    offer(
        frozenset((own, root)),
        {
            "kind": "link",
            "nodes": [start, end],
            "line": line,
            "fix_m": dist,
            "busy_level": max(e.level2 for e in roads) / 2,
            "names": sorted({e.name for e in roads if e.name}),
            "rated_cross": None,
            "_pair": (own, root),
        },
    )


def miles(metres: float) -> float:
    return round(metres / METRES_PER_MILE, 2)


def describe(gap: Mapping) -> str:
    """The gap in one line, roads only (never the neighbourhood)."""
    roads = " and ".join(gap.get("names") or []) or "an unnamed road"
    level = gap["busy_level"]
    lts = f"LTS {level:g}" if level < 5 else "a road to avoid"
    joins = miles(gap["joins_m"])
    if gap["kind"] == "crossing":
        rated = gap.get("rated_cross")
        today = (
            f"rated LTS {rated:g} to cross today"
            if rated is not None
            else f"{lts}, no crossing rating"
        )
        return f"A calm crossing at {roads} ({today}) would join {joins} mi of calm streets."
    return (
        f"A calm link along {miles(gap['fix_m'])} mi of {roads} ({lts}) would join {joins} mi"
        " of calm streets."
    )


def line_points(line: Sequence[Sequence[float]], most: int) -> list[list[float]]:
    """At most `most` points of a line, its ends kept."""
    if len(line) <= most:
        return [list(p) for p in line]
    step = (len(line) - 1) / (most - 1)
    return [list(line[round(i * step)]) for i in range(most)]
