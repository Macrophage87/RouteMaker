"""The junction raters' input, built from ways and node tags: one item a junction.

The 2026-11-14 export (`junctions-20261114.README.md`, made on the PC by a script never
committed) gave the raters one JSON object a junction: its legs, each with its arms (way, name,
class, level, through lanes each way, speed, count, one-way, direction, bearing, bike facility,
approach tags, `turn_lanes`) and its control. `core.junction_export` reads the live map and its
extract and hands the ways here; this module only assembles, so it needs no database (the
re-rate script imports `turn_lanes` from it, as it runs without Django).

The rules, the export's where it wrote them down (our defaults, unmeasured, otherwise):

- **A junction node** is where three or more arms meet, two or more of them rideable (a way
  through a node is two arms, one ending there one). Car-only ways (a motorway ramp) count, so a
  ramp meeting a surface road is seen.
- **One junction of several nodes.** Nodes on one roundabout ring are one junction. An
  intersection node (two or more named roads meet there, or a signal, a ramp or a roundabout)
  joins another within `MERGE_M` that shares a road with it (a divided road's carriageways), or
  that a road or link shorter than `LINK_M` joins it to directly (a median crossing, a slip
  lane). Any other junction node (a crosswalk, a driveway, a sidewalk's join) goes with the
  nearest intersection node within `MERGE_M` on a road it shares, else stands alone. Only
  intersection nodes link to each other, so a street's driveways never chain two intersections
  a block apart into one (the 2026-12-04 fault at 3rd St NW, `junction_rerate_input.py`).
- **Arms and legs.** An arm leaves the junction on a way; a stretch of way from one of the
  junction's nodes to another is inside it and is no arm. Arms with the same name (or way,
  unnamed) whose bearings are within `SAME_LEG_DEG` are one leg, so the two carriageways of a
  divided road are one divided leg.
- The id is "j" and the junction's smallest OSM node id, as the runs named them.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from routemaker.gap_wait import CAR_CLASSES, LANE_FT, item_gap_wait_s

MERGE_M = 30.0
LINK_M = 60.0
SAME_LEG_DEG = 35.0
# Node tags read along an arm (crosswalks, stop and give-way signs, signals sit there).
APPROACH_M = 40.0
# A bearing is read toward this far out along the arm.
BEARING_M = 8.0

ROAD_CLASSES = CAR_CLASSES | {"service"}
LINK_CLASSES = {c for c in ROAD_CLASSES if c.endswith("_link")}
RAMP_CLASSES = {"motorway_link", "trunk_link"}
MAJOR_CLASSES = {"trunk", "primary", "secondary", "trunk_link", "primary_link", "secondary_link"}
ROUNDABOUT = {"roundabout", "circular"}
# Blind entry (Furth et al. 2026, Table 5): a path beside a road crossing a side street. Our
# defaults, unmeasured: the most a path's bearing may differ from the road's, the most its edge may
# sit from the road's edge, how far from the road's centerline it crosses, how far back along the
# path it is read, and a parking lane's width.
BLIND_PARALLEL_DEG = 20.0
BLIND_SETBACK_M = 2.5
BLIND_REACH_M = 30.0
BLIND_LOOK_M = 10.0
PARKING_FT = 8.0
PATH_CLASSES = {"cycleway", "footway", "path"}
# Car road classes from calmest to busiest (a link as its road). The road a blind-entry path runs
# beside is tertiary or busier, or rated level BLIND_MAIN_LEVEL or more on the live map; the road
# it crosses is of a lower class, or of the same class with a level at least 1 lower or a count
# at most BLIND_COUNT_SHARE of the other's.
ROAD_RANK = (
    "living_street",
    "residential",
    "unclassified",
    "tertiary",
    "secondary",
    "primary",
    "trunk",
)
BLIND_MAIN_LEVEL = 3
BLIND_COUNT_SHARE = 0.5
PARKING_KEYS = (
    "parking:lane:both",
    "parking:lane:left",
    "parking:lane:right",
    "parking:both",
    "parking:left",
    "parking:right",
)
# The node tags the raters read (the export's `node_tags` and `approach_tags`).
NODE_KEYS = (
    "highway",
    "crossing",
    "crossing:markings",
    "crossing:signals",
    "crossing:island",
    "button_operated",
    "direction",
    "stop",
    "traffic_signals",
    "traffic_signals:direction",
    "railway",
)
# The way tags read here (`core.junction_export` keeps only these from the extract).
WAY_KEYS = (
    "highway",
    "name",
    "ref",
    "service",
    "footway",
    "cycleway",
    "junction",
    "oneway",
    "lanes",
    "turn:lanes",
    "turn:lanes:forward",
    "turn:lanes:backward",
    "lanes:forward",
    "maxspeed",
    "bicycle",
    # Read only for `blind_entry`, which no other field uses.
    "crossing",
    "crossing:signals",
    "traffic_calming",
    *PARKING_KEYS,
)
# Node tags kept for `blind_entry` only: the items' `node_tags` and `approach_tags` keep NODE_KEYS.
BLIND_NODE_KEYS = ("traffic_calming",)


@dataclass
class Way:
    """One OSM way as the export reads it: its nodes and their places in order, its tags, and
    whether a bicycle may ride it (it is in the live map's network)."""

    id: int
    nodes: Sequence[int]
    coords: Sequence[tuple[float, float]]
    tags: Mapping[str, str]
    rideable: bool = True
    # The live map's facts for the way at each junction node: {node: {...}}
    # (`core.junction_export.live_pieces`).
    live: dict[int, dict] = field(default_factory=dict)

    @property
    def cls(self) -> str:
        return self.tags.get("highway", "")

    @property
    def road(self) -> bool:
        return self.cls in ROAD_CLASSES

    def key(self) -> str:
        """The road this way is part of: its name, else its ref, else itself."""
        return (self.tags.get("name") or self.tags.get("ref") or f"way {self.id}").lower()


def metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    dx = (a[0] - b[0]) * math.cos(math.radians((a[1] + b[1]) / 2)) * 111_320
    dy = (a[1] - b[1]) * 110_540
    return math.hypot(dx, dy)


def bearing(a: tuple[float, float], b: tuple[float, float]) -> int:
    dx = (b[0] - a[0]) * math.cos(math.radians((a[1] + b[1]) / 2))
    dy = b[1] - a[1]
    return round(math.degrees(math.atan2(dx, dy))) % 360


def _apart(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return min(d, 360 - d)


def turn_lanes(way: Mapping, here: set[int]) -> str | None:
    """The lanes marked for turning on the way's approach to this junction, or None.

    `turn:lanes` describes the lanes where a way ends, in its direction of travel: a one-way's
    (or `:forward`) at its last node, `:backward` at its first. A way that runs on to another
    intersection keeps the lanes of the end it reaches there, not of this one. `way` is
    {"tags": ..., "nodes": [...]} (the re-rate script's form)."""
    tags, ends = way.get("tags", {}), way.get("nodes", [])
    if not ends:
        return None
    # A one-way drawn against the traffic leaves at its last node: its lanes are the first node's.
    if ends[-1] in here and tags.get("oneway") != "-1":
        oneway = tags.get("oneway") in ("yes", "1", "true")
        return tags.get("turn:lanes" if oneway else "turn:lanes:forward") or (
            tags.get("turn:lanes") if not oneway and "lanes:forward" not in tags else None
        )
    if ends[0] in here:
        return tags.get("turn:lanes:backward") or (
            tags.get("turn:lanes") if tags.get("oneway") == "-1" else None
        )
    return None


# --- Junction nodes and their grouping -------------------------------------------------------


def _signal(tags: Mapping[str, str] | None) -> bool:
    tags = tags or {}
    return tags.get("highway") == "traffic_signals" or tags.get("crossing") == "traffic_signals"


def junction_nodes(ways: Iterable[Way]) -> dict[int, list[tuple[Way, int]]]:
    """{node: [(way, index of the node in it), ...]} for every junction node (the module
    docstring): three or more arms, two or more rideable."""
    at: dict[int, list[tuple[Way, int]]] = {}
    for way in ways:
        for i, node in enumerate(way.nodes):
            at.setdefault(node, []).append((way, i))
    out = {}
    for node, places in at.items():
        if len(places) < 2:
            continue  # one way through a node: two arms at most
        arms = rideable = 0
        for way, i in places:
            n = 1 if i in (0, len(way.nodes) - 1) else 2
            arms += n
            rideable += n if way.rideable else 0
        if arms >= 3 and rideable >= 2:
            out[node] = places
    return out


def _core(places: list[tuple[Way, int]], tags: Mapping[str, str] | None) -> bool:
    """An intersection node: two named roads, a signal, a ramp or link, or a roundabout."""
    roads = {w.key() for w, _ in places if w.road and w.cls != "service"}
    return (
        len(roads) >= 2
        or _signal(tags)
        or any(w.cls in LINK_CLASSES or w.tags.get("junction") in ROUNDABOUT for w, _ in places)
    )


class _Union:
    def __init__(self) -> None:
        self.up: dict[int, int] = {}

    def find(self, a: int) -> int:
        self.up.setdefault(a, a)
        while self.up[a] != a:
            self.up[a] = self.up[self.up[a]]
            a = self.up[a]
        return a

    def join(self, a: int, b: int) -> None:
        self.up[self.find(a)] = self.find(b)


def _near(points: Mapping[int, tuple[float, float]], reach_m: float):
    """A lookup of nodes within `reach_m` of a place (a grid of cells of that size)."""
    cell = reach_m / 100_000.0
    grid: dict[tuple[int, int], list[int]] = {}
    for node, (lon, lat) in points.items():
        grid.setdefault((int(lon // cell), int(lat // cell)), []).append(node)

    def around(place: tuple[float, float]) -> Iterable[int]:
        cx, cy = int(place[0] // cell), int(place[1] // cell)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for node in grid.get((cx + dx, cy + dy), ()):
                    if metres(place, points[node]) <= reach_m:
                        yield node

    return around


def group(
    found: Mapping[int, list[tuple[Way, int]]], node_tags: Mapping[int, Mapping[str, str]]
) -> list[list[int]]:
    """The junction nodes in junctions (the module docstring), each sorted."""
    place = {n: ps[0][0].coords[ps[0][1]] for n, ps in found.items()}
    roads = {n: {w.key() for w, _ in ps if w.road} for n, ps in found.items()}
    core = {n for n, ps in found.items() if _core(ps, node_tags.get(n))}
    union = _Union()
    for n in found:
        union.find(n)
    # Roundabout rings: every junction node on joined ring ways is one junction.
    ring_ways = {
        w.id: w for ps in found.values() for w, _ in ps if w.tags.get("junction") in ROUNDABOUT
    }
    for way in ring_ways.values():
        on = [n for n in way.nodes if n in found]
        for a, b in zip(on, on[1:], strict=False):
            union.join(a, b)
    # Short connectors between two junction nodes (a median crossing, a slip lane).
    for ps in found.values():
        for way, _ in ps:
            if way.road and way.nodes[0] in core and way.nodes[-1] in core:
                length = sum(metres(a, b) for a, b in zip(way.coords, way.coords[1:], strict=False))
                if length < LINK_M:
                    union.join(way.nodes[0], way.nodes[-1])
    near = _near({n: place[n] for n in core}, MERGE_M)
    for n in core:
        for other in near(place[n]):
            if other != n and roads[n] & roads[other]:
                union.join(n, other)
    for n in found:
        if n in core:
            continue
        mine = {w.key() for w, _ in found[n]}
        best = min(
            (o for o in near(place[n]) if roads[o] & mine),
            key=lambda o: metres(place[n], place[o]),
            default=None,
        )
        if best is not None:
            union.join(n, best)
    out: dict[int, list[int]] = {}
    for n in found:
        out.setdefault(union.find(n), []).append(n)
    return sorted((sorted(g) for g in out.values()), key=lambda g: g[0])


# --- Items -------------------------------------------------------------------------------------


def _oneway(tags: Mapping[str, str]) -> int:
    """1 along the way's order, -1 against it, 0 both ways (for cars)."""
    value = tags.get("oneway")
    if value == "-1":
        return -1
    if value in ("yes", "1", "true") or tags.get("junction") in ROUNDABOUT:
        return 1
    if tags.get("highway") in ("motorway", "motorway_link") and value != "no":
        return 1
    return 0


def _arm_end(way: Way, i: int, step: int, inside: set[int]) -> tuple[list[int], int] | None:
    """The nodes along the arm leaving node index `i` in direction `step` (+1 or -1) within
    `APPROACH_M`, and the index of the farthest node within `BEARING_M` (at least the next one);
    None where the next node is the junction's own (a stretch inside it)."""
    j = i + step
    if not 0 <= j < len(way.nodes) or way.nodes[j] in inside:
        return None
    along: list[int] = []
    aim, run, k = j, 0.0, i
    while 0 <= k + step < len(way.nodes) and run <= max(APPROACH_M, BEARING_M):
        run += metres(way.coords[k], way.coords[k + step])
        k += step
        if run <= APPROACH_M:
            along.append(way.nodes[k])
        if run <= BEARING_M:
            aim = k
    return along, aim


def arms_of(nodes: Sequence[int], found: Mapping[int, list[tuple[Way, int]]], node_tags) -> list:
    """Each arm leaving the junction: (way, node, its fields)."""
    inside = set(nodes)
    out = []
    seen: set[tuple[int, int, int]] = set()
    for node in nodes:
        for way, i in found[node]:
            for step in (1, -1):
                end = _arm_end(way, i, step, inside)
                if end is None or (way.id, node, step) in seen:
                    continue
                seen.add((way.id, node, step))
                along, aim = end
                oneway = _oneway(way.tags)
                direction = "both" if not oneway else ("out" if oneway == step else "in")
                approach = {}
                for n in along:
                    tags = node_tags.get(n) or {}
                    approach |= {k: v for k, v in tags.items() if k in NODE_KEYS}
                heading = bearing(way.coords[i], way.coords[aim])
                out.append((way, node, step, direction, heading, approach or None))
    return out


def aadt_estimate(live: Mapping) -> dict:
    """The arm's traffic estimate where no agency counted it (`pipeline.traffic_estimates`), in
    its own field so it is never read as a count; nothing where there is none."""
    found = live.get("count_estimate")
    if live.get("count") is not None or not found:
        return {}
    keys = ("aadt", "low", "high", "source", "average")
    return {"aadt_estimate": {k: found[k] for k in keys if k in found}}


def _arm(way: Way, node: int, direction: str, heading: int, approach, inside: set[int]) -> dict:
    tags = way.tags
    live = way.live.get(node) or {}
    road = way.road
    return {
        "osm_way": way.id,
        "name": tags.get("name"),
        "ref": tags.get("ref"),
        "class": way.cls,
        "service": tags.get("service"),
        "footway": tags.get("footway"),
        "level": live.get("level"),
        "through_lanes_each_way": live.get("lanes_each_way") if road else None,
        "speed_mph": live.get("speed_mph") if road else None,
        "speed_source": live.get("speed_source") if road else None,
        "aadt": live.get("count") if road else None,
        "aadt_source": live.get("count_source") if road else None,
        **aadt_estimate(live if road else {}),
        "oneway": direction != "both",
        "direction": direction,
        "bearing": heading,
        "facility": live.get("facility") or ("path" if not road and way.rideable else "none"),
        "open_to_bikes": way.rideable,
        "crossing_way": tags.get("footway") == "crossing" or tags.get("cycleway") == "crossing",
        "approach_tags": approach,
        "turn_lanes": turn_lanes({"tags": tags, "nodes": way.nodes}, inside) if road else None,
    }


def legs_of(arms: list[dict]) -> list[dict]:
    """Arms of one road whose bearings are within `SAME_LEG_DEG` are one leg."""
    legs: list[dict] = []
    for arm in arms:
        key = (arm["name"] or arm["ref"] or f"way {arm['osm_way']}").lower()
        for leg in legs:
            if leg["leg"] == key and any(
                _apart(a["bearing"], arm["bearing"]) <= SAME_LEG_DEG for a in leg["arms"]
            ):
                leg["arms"].append(arm)
                break
        else:
            legs.append({"leg": key, "divided": False, "arms": [arm]})
    for leg in legs:
        ways = {a["direction"] for a in leg["arms"]}
        leg["divided"] = {"in", "out"} <= ways
    return legs


def _rideable_level(leg: dict) -> float | None:
    levels = [a["level"] for a in leg["arms"] if a["open_to_bikes"] and a["level"] is not None]
    return max(levels) if levels else None


# --- Blind entry ------------------------------------------------------------------------------


def _xy(p: tuple[float, float], o: tuple[float, float]) -> tuple[float, float]:
    """`p` in metres east and north of `o`."""
    return (p[0] - o[0]) * math.cos(math.radians(o[1])) * 111_320, (p[1] - o[1]) * 110_540


def _from_line(p: tuple[float, float], way: Way) -> tuple[float, int, str]:
    """Metres from `p` to the way's line, the bearing of its nearest stretch, and the way's side
    ("left" or "right", along the way) `p` is on."""
    best = (math.inf, 0, "right")
    for a, b in zip(way.coords, way.coords[1:], strict=False):
        (ax, ay), (bx, by) = _xy(a, p), _xy(b, p)
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, -(ax * dx + ay * dy) / ((dx * dx + dy * dy) or 1.0)))
        side = "left" if dy * ax - dx * ay > 0 else "right"
        best = min(best, (math.hypot(ax + t * dx, ay + t * dy), bearing(a, b), side))
    return best


def _half_width_m(way: Way, side: str) -> float:
    """From the road's centerline to its edge on `side`: half its lanes (`lanes`, else the live
    map's each way, else one each way) at LANE_FT, and PARKING_FT where parking is tagged on that
    side."""
    one = _oneway(way.tags) != 0
    try:
        lanes = int(way.tags.get("lanes", ""))
    except ValueError:
        each = next((v["lanes_each_way"] for v in way.live.values() if v.get("lanes_each_way")), 1)
        lanes = each * (1 if one else 2)

    def parks(side: str) -> bool:
        value = way.tags.get(f"parking:{side}") or way.tags.get(f"parking:lane:{side}")
        return bool(value) and value not in ("no", "no_parking", "no_stopping", "separate")

    parked = parks("both") or parks(side)
    return (lanes * LANE_FT / 2 + parked * PARKING_FT) * 0.3048


def _parallel(a: float, b: float) -> bool:
    """Bearings within `BLIND_PARALLEL_DEG` of each other, either way along."""
    d = _apart(a, b)
    return min(d, 180 - d) <= BLIND_PARALLEL_DEG


def _look_back(way: Way, i: int, step: int) -> tuple[float, float] | None:
    """The path's first node at least `BLIND_LOOK_M` back along it from node index `i` (its end
    where it is shorter), or None where the path ends at `i`."""
    k, run = i, 0.0
    while 0 <= k + step < len(way.nodes) and (k == i or run < BLIND_LOOK_M):
        run += metres(way.coords[k], way.coords[k + step])
        k += step
    return None if k == i else way.coords[k]


def _live(way: Way, key: str) -> float | None:
    values = [v[key] for v in way.live.values() if v.get(key) is not None]
    return max(values) if values else None


def _rank(way: Way) -> int:
    cls = way.cls.removesuffix("_link")
    return ROAD_RANK.index(cls) if cls in ROAD_RANK else -1


def _busy(main: Way) -> bool:
    """The road is busy enough for a path beside it to be flagged."""
    level = _live(main, "level")
    return _rank(main) >= ROAD_RANK.index("tertiary") or (level or 0) >= BLIND_MAIN_LEVEL


def _quieter(crossed: Way, main: Way) -> bool:
    """`crossed` is the side street of the two: a lower class, or the same class and clearly
    quieter on the live map."""
    if _rank(crossed) != _rank(main):
        return _rank(crossed) < _rank(main)
    lo, hi = _live(crossed, "level"), _live(main, "level")
    if lo is not None and hi is not None and lo <= hi - 1:
        return True
    lo, hi = _live(crossed, "count"), _live(main, "count")
    return lo is not None and hi is not None and lo <= hi * BLIND_COUNT_SHARE


def _blind_skip(node: int, paths: list[Way], node_tags: Mapping[int, Mapping[str, str]]) -> bool:
    """A signal for the crossing itself (a pedestrian or bike phase) or a raised crossing."""
    for tags in [node_tags.get(node) or {}, *(w.tags for w in paths)]:
        if _signal(tags) or tags.get("crossing:signals") == "yes":
            return True
        if tags.get("traffic_calming") == "table":
            return True
    return False


def blind_entry(
    nodes: Sequence[int],
    found: Mapping[int, list[tuple[Way, int]]],
    node_tags: Mapping[int, Mapping[str, str]],
    banned_turns: Collection[tuple[int, int]] = (),
) -> list[dict]:
    """Bike-open paths that cross a quieter side street (`_quieter`) right beside a busy road
    (`_busy`; parallel, setback under `BLIND_SETBACK_M` at the crossing and `BLIND_LOOK_M` back)
    that drivers may turn off into it (no one-way or `no_*` ban against it), unsignalled and not
    raised (Furth et al. 2026, Table 5). Each {"path_way", "crosses", "beside"}: the path's way and
    the crossed and parallel roads' names (else ref, else "way <id>")."""
    drive = CAR_CLASSES - {"motorway", "motorway_link"}
    roads = {w.id: w for n in nodes for w, _ in found[n] if w.cls in drive and _busy(w)}
    out: dict[tuple, dict] = {}
    for node in nodes:
        here = found[node][0][0].coords[found[node][0][1]]
        paths = [
            (w, i) for w, i in found[node] if w.rideable and not w.road and w.cls in PATH_CLASSES
        ]
        if not paths or _blind_skip(node, [w for w, _ in paths], node_tags):
            continue
        arms = [(w, back) for w, i in paths for s in (1, -1) if (back := _look_back(w, i, s))]
        # Crossing: the path goes on past the road on both sides, in line.
        if not any(
            _apart(bearing(here, a), bearing(here, b)) >= 140
            for k, (_, a) in enumerate(arms)
            for _, b in arms[k + 1 :]
        ):
            continue
        for crossed in {w.key() for w, _ in found[node] if w.cls in drive}:
            sides = [
                (w, i, s)
                for w, i in found[node]
                if w.cls in drive and w.key() == crossed
                for s in (1, -1)
                if 0 <= i + s < len(w.nodes)
            ]
            if len(sides) < 2:
                continue  # the road ends at the path: no crossing
            for main in roads.values():
                if main.key() == crossed or any(x.id == main.id for x, _ in found[node]):
                    continue
                apart, heading, flank = _from_line(here, main)
                if apart > BLIND_REACH_M:
                    continue
                half = _half_width_m(main, flank)
                # The crossed road's side away from `main`: cars turning off it go that way.
                side, i, s = max(sides, key=lambda a: _from_line(a[0].coords[a[1] + a[2]], main)[0])
                if not _quieter(side, main):
                    continue
                if _oneway(side.tags) == -s:
                    continue  # one-way toward the main road
                if any((main.id, r.id) in banned_turns for r, _, _ in sides):
                    continue
                beside = [
                    w
                    for w, back in arms
                    if _parallel(bearing(here, back), heading)
                    and max(apart, _from_line(back, main)[0]) - half < BLIND_SETBACK_M
                ]
                if beside:
                    name = main.tags.get("name") or main.tags.get("ref") or f"way {main.id}"
                    tags = side.tags
                    crossing = tags.get("name") or tags.get("ref") or f"way {side.id}"
                    entry = {"path_way": beside[0].id, "crosses": crossing, "beside": name}
                    out.setdefault((entry["path_way"], crossed, name.lower()), entry)
    return [out[k] for k in sorted(out, key=str)]


def item_of(
    nodes: Sequence[int],
    found: Mapping[int, list[tuple[Way, int]]],
    node_tags: Mapping[int, Mapping[str, str]],
    *,
    beacon: bool = False,
    state: str | None = None,
    area: str | None = None,
    banned_turns: Collection[tuple[int, int]] = (),
) -> dict:
    """One junction's rater item, in the 2026-11-14 export's shape (its README), with the
    Florida run's `through_lanes_each_way`, `gap_wait_s` and `blind_entry`."""
    inside = set(nodes)
    arms = [
        _arm(way, node, direction, heading, approach, inside)
        for way, node, _step, direction, heading, approach in arms_of(nodes, found, node_tags)
    ]
    legs = legs_of(arms)
    places = [found[n][0][0].coords[found[n][0][1]] for n in nodes]
    ways = {w.id: w for n in nodes for w, _ in found[n]}
    car = [leg for leg in legs if any(a["class"] in ROAD_CLASSES for a in leg["arms"])]
    roads = [leg for leg in car if any(a["class"] != "service" for a in leg["arms"])]
    links = any(a["class"] in LINK_CLASSES for a in arms)
    ramp = any(a["class"] in RAMP_CLASSES for a in arms) and any(
        a["class"] in ROAD_CLASSES - LINK_CLASSES - {"motorway", "trunk"} for a in arms
    )
    divided = {leg["leg"] for leg in roads if leg["divided"]}
    roundabout = any(w.tags.get("junction") in ROUNDABOUT for w in ways.values()) or any(
        (node_tags.get(n) or {}).get("highway") == "mini_roundabout" for n in nodes
    )
    flags = {
        "roundabout": roundabout,
        "five_plus_legs": len(car) >= 5,
        "slip_or_link_leg": links,
        "ramp_meets_surface": ramp,
        "divided_crosses_divided": len(divided) >= 2,
        "major_road": any(a["class"] in MAJOR_CLASSES for a in arms)
        or any((a["level"] or 0) >= 3 for a in arms if a["class"] in ROAD_CLASSES),
    }
    flags["complex"] = any(flags[k] for k in flags if k != "major_road")
    tags = {
        str(n): {k: v for k, v in (node_tags.get(n) or {}).items() if k in NODE_KEYS}
        for n in nodes
        if node_tags.get(n)
    }
    item = {
        "id": f"j{min(nodes)}",
        "lon": round(sum(p[0] for p in places) / len(places), 6),
        "lat": round(sum(p[1] for p in places) / len(places), 6),
        "state": state,
        "area": area,
        "osm_nodes": sorted(nodes),
        "flags": flags,
        "car_legs_count": len(car),
        "control": {
            "traffic_signals": any(_signal(node_tags.get(n)) for n in nodes),
            "node_tags": tags or None,
            "flashing_beacon_within_30m": beacon,
            "trail_or_protected_lane_here": any(
                a["open_to_bikes"] and a["facility"] in ("path", "protected") for a in arms
            ),
        },
        "legs": legs,
        "legs_count": sum(
            any(a["class"] in ROAD_CLASSES or not a["crossing_way"] for a in leg["arms"])
            for leg in legs
        ),
        "legs_count_all": len(legs),
    }
    item["gap_wait_s"] = item_gap_wait_s(item)
    item["blind_entry"] = blind_entry(nodes, found, node_tags, banned_turns)
    return item


def control_tagged(item: Mapping) -> str:
    """The control the map tags at the junction, as the runs' CSV names it: signal, stop,
    yield, crosswalk only, none."""
    control = item.get("control") or {}
    if control.get("traffic_signals"):
        return "signal"
    tags = list((control.get("node_tags") or {}).values())
    tags += [a.get("approach_tags") or {} for leg in item.get("legs") or [] for a in leg["arms"]]
    seen = {t.get("highway") for t in tags}
    if "stop" in seen:
        return "stop"
    if "give_way" in seen:
        return "yield"
    if "crossing" in seen or any(t.get("crossing") for t in tags):
        return "crosswalk only"
    return "none"


def rideable_levels(item: Mapping) -> list[float | None]:
    """Each leg a bicycle may ride: its hardest level (None where the map has none)."""
    out = []
    for leg in item.get("legs") or []:
        if any(a.get("open_to_bikes", True) for a in leg["arms"]):
            out.append(_rideable_level(leg))
    return out
