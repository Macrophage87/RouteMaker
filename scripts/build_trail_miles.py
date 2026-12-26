#!/usr/bin/env python3
"""Write the trail mile markers and the long trails' lines, from the OSM extract.

OWNER-DECISIONS 465 (2026-10-09): "some trails like the MBT and CCT should have
mile markers as they can go a distance without crossing a road." On a long
trail between road crossings the Ride-mode 311 report, "Where am I?" and the
road panel name the nearest trail mile marker where OSM maps one, else the
distance along the named trail from its start ("Capital Crescent Trail, about
mile 3.2"), worked out on the rider's own device (the position never goes to
the server for it). Stephen, 2026-10-16: "Make sure the mile markers are added
to 311 when built." The front end is frontend/src/lib/trailMiles.ts.

What counts as a mile marker, from the OSM wiki
(<https://wiki.openstreetmap.org/wiki/Tag:highway%3Dmilestone>,
<https://wiki.openstreetmap.org/wiki/Tag:waterway%3Dmilestone>,
<https://wiki.openstreetmap.org/wiki/Key:distance>):

- a node tagged highway=milestone, or waterway=milestone (the C&O Canal's
  mileposts stand on the towpath and count the canal's miles from Georgetown),
  with its posted figure in distance=*; failing that, in ref, name or
  inscription as "Mile 3", "MM 3", "MP 3", "Mile Marker 3" or "Milepost 3";
- a node with no milestone tag whose name or ref says so in the same words
  ("Mile 3"; trail mappers often use tourism=information or marker=post);
- railway=milestone (railway:position, a railway's chainage) and
  historic=milestone alone (an old road's stone) are not trail markers and are
  left out; so is any marker more than MARKER_TRAIL_M from a named trail, and
  any marker nearer a main road (highway=motorway, trunk, primary or
  secondary, or their _link) than the trail: an interstate's or state route's
  milepost beside a trail (I-66's posts beside the Custis Trail) counts the
  road's miles, not the trail's.

distance=* defaults to kilometres on the wiki, but posts on the region's
trails count miles and mappers copy the post, so a figure with no unit is read
as miles; one with a unit ("4.8 km", "3 mi", "800 m") is converted to miles.
The figure kept is the post's, to two decimals.

What counts as a trail: a way tagged highway=cycleway, path, track or
bridleway with a name, or highway=footway with a name and bicycle=yes,
designated or permissive; bicycle=no and area=yes are left out. A marker
belongs to the nearest such way within MARKER_TRAIL_M, about 80 ft (25 m), and
takes its name.

The lines (for the computed mile where no marker is near) are drawn only from
ways a bike is meant for: highway=cycleway, or bicycle=yes or designated, or
any way of a trail in MILE_ZERO. The ways of one name are joined at shared
nodes, pieces whose ends lie within JOIN_M, about a quarter mile (400 m, the
stress tiles' trail-run gap), of each other joined across the gap (a trail
that runs on a street for a block), and the longest path through each joined
group taken as the trail's line. A line shorter than
TRAIL_MIN_M (2 miles, 3.2 km) is dropped: a short trail meets a road soon
enough. The line is simplified to about 30 ft (10 m) and rounded to 5
decimals, about 3 ft (1 m).

Where mile 0 is, for each line (each joined piece of a trail on its own):

- with two or more of the trail's markers within LINE_MARKER_M (100 ft, 30 m)
  of the line that fit it, the line runs the way their figures grow, and `s`
  (the metres at the line's first point) is set so the computed mile agrees
  with the posts (the median of each marker's posted metres less its metres
  along). They fit when the posted miles grow with the miles along at a rate
  within FIT_SLOPE (0.8 to 1.25) and no post is more than FIT_RESIDUAL_M (a
  quarter mile) from where the fit puts it. On a long line the measured miles
  can drift further than that from true posts (the C&O above Big Pool, half a
  mile in 78): the posts still fit when their rate is within DRIFT_SLOPE and
  each is within FIT_RESIDUAL_M of where it and its neighbours put it (the
  median of up to two posts either side and its own) and within twice that of
  where the one before puts it; the line is then
  cut into PIECE_M pieces that follow them. A set that does not fit (stray
  posts, two numberings) counts as no posts, and the run names it;
- with one marker, the line runs away from the trail's MILE_ZERO end where the
  table has the trail, else from the end that makes the figure closest to its
  distance along; `s` is the post's metres less its metres along, so the
  computed mile agrees with it; one that puts the line's first point more than
  FIT_RESIDUAL_M before mile 0 counts as no post;
- with none, only a trail in MILE_ZERO whose mile-0 point lies within
  MILE_ZERO_NEAR_M (about a mile, 1.5 km) of an end of this line gets a line,
  starting there, `s` 0. Any other line is left out: no mile is guessed for it.
  So a piece of a trail split from the rest by more than JOIN_M (a long
  on-street stretch) never restarts at mile 0: it gets a line only from its own
  posts;
- names with one MILE_ZERO point are one trail (OSM calls the C&O's path both
  "Canal Trail" and "Canal Towpath"): a line with no posts, left out above, that starts within
  MARKER_TRAIL_M of where another of them ends carries its miles on.

MILE_ZERO holds only the trails whose mile 0 is known: the C&O Canal towpath
(Georgetown, at Rock Creek's mouth; the canal's own mileage), the Capital
Crescent Trail (Georgetown), the Metropolitan Branch Trail (Union Station), the
W&OD (Shirlington), the Great Allegheny Passage (Cumberland) and the Mount
Vernon Trail (the Mount Vernon estate, the National Park Service's "Mount
Vernon Trail Mile 0"). Other trails (the Custis Trail) are left out until their
posts' numbering is checked; their mapped posts still work. A rider's computed
mile is said as "about mile 3.2", never as a post.

ROUTE_TRAILS trails (the GAP, the Mount Vernon and Montour trails) are drawn
from their OSM route relations, whatever the ways' names. MILE_ANCHORS trails
are cut into PIECE_M pieces whose `s` follows the posts and anchors, since the
GAP's measured miles run about 1.2 over its posts in Pennsylvania. A MILE_ANCHORS
trail with no MILE_ZERO (the Montour Trail, whose posts the Montour Trail Council
publishes but OSM does not map) is turned and started from its anchors as from
posts.

Run from the repository root with the development venv (osmium is in
requirements-dev.txt):

    RM_COVERAGE_AREAS=dc-baltimore,virginia,western-md-pittsburgh \\
    .venv311/bin/python scripts/build_trail_miles.py \\
        --pbf <DATA_ROOT>/extracts/source.osm.pbf

It writes frontend/src/amenity-data/trail-miles.json
(frontend/src/amenity-data/README.md, "Trail mile markers"), and fails
(exit 1, nothing written) over SIZE_BUDGET bytes, as the front end keeps the
file offline.
"""

from __future__ import annotations

import argparse
import heapq
import json
import math
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_water_restrooms as water  # noqa: E402  (shared box and text rules)

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "frontend" / "src" / "amenity-data" / "trail-miles.json"
SOURCE = "OpenStreetMap contributors, ODbL 1.0"
COVERAGE_BBOX = water.COVERAGE_BBOX

METRES_PER_MILE = 1609.344
EARTH_M = 6_371_008.8
MARKER_TRAIL_M = 25.0  # about 80 ft
LINE_MARKER_M = 30.0  # about 100 ft
JOIN_M = 400.0  # about a quarter mile; pipeline.schema.TRAIL_RUN_GAP_M
TRAIL_MIN_M = 2 * METRES_PER_MILE
SIMPLIFY_M = 10.0  # about 30 ft
# A multi-post fit: posted miles per mile along, and the most a post may be off it.
FIT_SLOPE = (0.8, 1.25)
FIT_RESIDUAL_M = METRES_PER_MILE / 4
# The rate of posts a long line may drift from (see the docstring): our default. The C&O's is
# 1.006, the Virginia Capital Trail's 1.012.
DRIFT_SLOPE = (0.97, 1.03)
# Mile 0 of the trails whose numbering is known, by trail_key (see the docstring).
_GEORGETOWN_LOCK = (-77.0577, 38.9008)  # C&O Canal mile 0, Rock Creek's mouth
_CCT_ZERO = (-77.0680, 38.9030)  # Georgetown, Water Street
_MBT_ZERO = (-77.0060, 38.8990)  # Union Station
_WOD_ZERO = (-77.0870, 38.8440)  # Shirlington
_GAP_ZERO = (-78.7630, 39.6493)  # Cumberland, where the GAP meets the C&O
# The National Park Service's "Mount Vernon Trail Mile 0", at the Mount Vernon estate
# (https://www.nps.gov/places/mount-vernon-trail-mile-0.htm; its point from the NPS places API).
_MVT_ZERO = (-77.0851, 38.7136)
MILE_ZERO = {
    "chesapeake and ohio canal towpath": _GEORGETOWN_LOCK,
    "chesapeake and ohio canal trail": _GEORGETOWN_LOCK,
    "c and o canal towpath": _GEORGETOWN_LOCK,
    "c and o canal trail": _GEORGETOWN_LOCK,
    "capital crescent trail": _CCT_ZERO,
    "metropolitan branch trail": _MBT_ZERO,
    "washington and old dominion trail": _WOD_ZERO,
    "washington and old dominion railroad trail": _WOD_ZERO,
    "w and od trail": _WOD_ZERO,
    "w and od railroad regional park": _WOD_ZERO,
    "great allegheny passage": _GAP_ZERO,
    "mount vernon trail": _MVT_ZERO,
}
# Trails drawn from their OSM route relations (see the docstring): {relation id: name}. The GAP's
# Maryland and Pennsylvania relations, the Mount Vernon Trail's (it runs on Alexandria's streets)
# and the Montour Trail's main line (its spurs are relations of their own, left out).
ROUTE_TRAILS = {
    1369277: "Great Allegheny Passage",
    2962355: "Great Allegheny Passage",
    1161688: "Mount Vernon Trail",
    2273484: "Montour Trail",
}
# Known posted miles off the mapped posts: (lon, lat, mile).
MILE_ANCHORS = {
    "great allegheny passage": (
        (-79.5960, 39.9939, 87.0),  # the Sheepskin Trail's junction, Dunbar
        (-79.8535, 40.3826, 136.0),  # the Port Perry Flyover
        # Its end at Point State Park: "150 miles ... Cumberland, Md. to Pittsburgh" (gaptrail.org)
        (-80.0132, 40.4419, 150.0),
    ),
    # The main line's posts every 5 miles from mile 0 (Coraopolis), as the Montour Trail Council's
    # own map places them ("Mile Markers" layer of https://montourtrail.org/maps-v-2/, 2026-12-20).
    "montour trail": (
        (-80.14512, 40.50487, 0.0),
        (-80.18637, 40.45798, 5.0),
        (-80.26801, 40.44084, 10.0),
        (-80.27601, 40.38935, 15.0),
        (-80.25816, 40.33532, 20.0),
        (-80.18301, 40.31702, 25.0),
        (-80.10878, 40.29790, 30.0),
        (-80.03650, 40.28917, 35.0),
        (-79.96472, 40.27455, 40.0),
        (-79.90152, 40.29848, 45.0),
    ),
}
ANCHOR_NEAR_M = 100.0  # our default
# A calibrated trail's pieces: our default, unmeasured (the GAP's drift is under 0.1 mi a piece).
PIECE_M = 5 * METRES_PER_MILE
MILE_ZERO_NEAR_M = 1500.0  # about a mile
# Over this the front end's offline copy grows too much; the build fails.
SIZE_BUDGET = 600_000

TRAIL_HIGHWAYS = frozenset({"cycleway", "path", "track", "bridleway"})
RIDE_FOOTWAY = frozenset({"yes", "designated", "permissive"})
LINE_BICYCLE = frozenset({"yes", "designated"})
MAIN_ROADS = frozenset(
    {"motorway", "trunk", "primary", "secondary"}
    | {f"{k}_link" for k in ("motorway", "trunk", "primary", "secondary")}
)
MILESTONE_KEYS = ("highway", "waterway")
_NUMBER = r"([0-9]+(?:\.[0-9]+)?)"
_DISTANCE = re.compile(rf"^\s*{_NUMBER}\s*(mi|mile|miles|km|m)?\s*$", re.IGNORECASE)
_WORDS = re.compile(
    rf"\b(?:mile\s*(?:marker|post)?|milepost|mm|mp)\s*#?\s*{_NUMBER}\b", re.IGNORECASE
)


@dataclass(frozen=True)
class Marker:
    osm: str
    lon: float
    lat: float
    mile: float
    trail: str = ""


@dataclass(frozen=True)
class Trail:
    name: str
    start_m: int
    line: tuple[tuple[float, float], ...]


def metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle metres, as the front end's haversineM measures them."""
    (lon1, lat1), (lon2, lat2) = a, b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_M * math.asin(min(1.0, math.sqrt(h)))


def posted_mile(tags: dict[str, str]) -> float | None:
    """The figure on the post, in miles, or None when the tags give none (see the docstring)."""
    if "railway" in tags:
        return None
    milestone = any(tags.get(k) == "milestone" for k in MILESTONE_KEYS)
    if milestone:
        m = _DISTANCE.match(tags.get("distance", ""))
        if m:
            value, unit = float(m.group(1)), (m.group(2) or "mi").lower()
            if unit == "km":
                value /= METRES_PER_MILE / 1000
            elif unit == "m":
                value /= METRES_PER_MILE
            return round(value, 2)
    elif tags.get("historic") == "milestone" or "highway" in tags:
        # An old road's stone, or a crossing or bus stop that happens to say "Mile".
        return None
    for key in ("ref", "name") + (("inscription",) if milestone else ()):
        m = _WORDS.search(tags.get(key, ""))
        if m:
            return round(float(m.group(1)), 2)
    return None


def is_trail(tags: dict[str, str]) -> bool:
    """A named way a rider can take (see the docstring)."""
    if not water._text(tags.get("name")) or tags.get("area") == "yes":
        return False
    if tags.get("bicycle") == "no":
        return False
    highway = tags.get("highway")
    if highway in TRAIL_HIGHWAYS:
        return True
    return highway == "footway" and tags.get("bicycle") in RIDE_FOOTWAY


def trail_key(name: str) -> str:
    """A trail's name to match on, as lib/trailMiles.ts trailKey: lower case, "&" as "and"."""
    name = re.sub(r"[^a-z0-9 ]+", " ", name.lower().replace("&", " and "))
    return " ".join(name.split())


def is_line_way(tags: dict[str, str]) -> bool:
    """A trail way the lines are drawn from: one a bike is meant for, or a MILE_ZERO trail's."""
    if tags.get("highway") == "cycleway" or tags.get("bicycle") in LINE_BICYCLE:
        return True
    return trail_key(tags.get("name", "")) in MILE_ZERO


def _flat(origin_lat: float):
    kx = math.cos(math.radians(origin_lat)) * math.pi * EARTH_M / 180
    ky = math.pi * EARTH_M / 180
    return lambda p: (p[0] * kx, p[1] * ky)


def project(line, point) -> tuple[float, float]:
    """(metres from the line, metres along it) for the point's nearest place on the line."""
    flat = _flat(point[1])
    px, py = flat(point)
    best = (math.inf, 0.0)
    along = 0.0
    for a, b in pairwise(line):
        (ax, ay), (bx, by) = flat(a), flat(b)
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        t = 0.0 if seg2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
        d = math.hypot(ax + t * dx - px, ay + t * dy - py)
        length = metres(a, b)
        if d < best[0]:
            best = (d, along + t * length)
        along += length
    return best


def line_length(line) -> float:
    return sum(metres(a, b) for a, b in pairwise(line))


def simplify(line, tolerance: float = SIMPLIFY_M):
    """Douglas-Peucker in flat metres; the ends always stay."""
    if len(line) < 3:
        return list(line)
    flat = _flat(line[0][1])
    pts = [flat(p) for p in line]
    keep = [False] * len(line)
    keep[0] = keep[-1] = True
    stack = [(0, len(line) - 1)]
    while stack:
        i, j = stack.pop()
        (ax, ay), (bx, by) = pts[i], pts[j]
        dx, dy = bx - ax, by - ay
        seg = math.hypot(dx, dy)
        worst, at = -1.0, -1
        for k in range(i + 1, j):
            px, py = pts[k]
            d = (
                math.hypot(px - ax, py - ay)
                if seg == 0
                else abs(dx * (ay - py) - dy * (ax - px)) / seg
            )
            if d > worst:
                worst, at = d, k
        if worst > tolerance:
            keep[at] = True
            stack += [(i, at), (at, j)]
    return [p for p, k in zip(line, keep, strict=True) if k]


def _farthest(adj, start) -> tuple[object, dict]:
    dist = {start: 0.0}
    prev: dict = {}
    heap = [(0.0, 0, start)]
    tie = 0
    while heap:
        d, _, node = heapq.heappop(heap)
        if d > dist[node]:
            continue
        for nxt, w in adj[node]:
            nd = d + w
            if nd < dist.get(nxt, math.inf):
                dist[nxt] = nd
                prev[nxt] = node
                tie += 1
                heapq.heappush(heap, (nd, tie, nxt))
    far = max(dist, key=lambda n: (dist[n], str(n)))
    return far, prev


def trail_lines(ways: list[list[tuple[int, float, float]]]) -> list[list[tuple[float, float]]]:
    """The longest path through each joined group of one name's ways (see the docstring)."""
    where: dict[int, tuple[float, float]] = {}
    adj: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for way in ways:
        for (r1, x1, y1), (r2, x2, y2) in pairwise(way):
            where[r1], where[r2] = (x1, y1), (x2, y2)
            w = metres((x1, y1), (x2, y2))
            adj[r1].append((r2, w))
            adj[r2].append((r1, w))
    # Connected pieces, then their loose ends joined across a gap of up to JOIN_M.
    piece: dict[int, int] = {}
    for start in adj:
        if start in piece:
            continue
        piece[start] = start
        todo = [start]
        while todo:
            node = todo.pop()
            for nxt, _ in adj[node]:
                if nxt not in piece:
                    piece[nxt] = start
                    todo.append(nxt)
    ends = [n for n in adj if len({m for m, _ in adj[n]}) == 1]
    for i, a in enumerate(ends):
        for b in ends[i + 1 :]:
            if piece[a] != piece[b]:
                gap = metres(where[a], where[b])
                if gap <= JOIN_M:
                    adj[a].append((b, gap))
                    adj[b].append((a, gap))
    seen: set[int] = set()
    out = []
    for start in sorted(adj):
        if start in seen:
            continue
        a, _ = _farthest(adj, start)
        b, prev = _farthest(adj, a)
        group = set(prev) | {a}
        # Everything reached from `a` is this group.
        seen |= group
        path = [b]
        while path[-1] != a:
            path.append(prev[path[-1]])
        out.append([where[n] for n in reversed(path)])
    return out


def _fit(near: list[tuple[float, float]]) -> tuple[float, float] | None:
    """(slope, start) of posted metres against metres along, or None when the posts do not fit."""
    n = len(near)
    ma = sum(a for a, _ in near) / n
    mp = sum(p for _, p in near) / n
    sxx = sum((a - ma) ** 2 for a, _ in near)
    if sxx == 0:
        return None
    slope = sum((a - ma) * (p - mp) for a, p in near) / sxx
    offsets = sorted(p - a for a, p in near)
    mid = n // 2
    start = offsets[mid] if n % 2 else (offsets[mid - 1] + offsets[mid]) / 2
    return slope, start


def _posts_on(line, markers: list[Marker]) -> list[tuple[float, float]]:
    """(metres along, posted metres) of the posts within LINE_MARKER_M of the line, in order."""
    at = ((project(line, (m.lon, m.lat)), m.mile * METRES_PER_MILE) for m in markers)
    return sorted((along, posted) for (off, along), posted in at if off <= LINE_MARKER_M)


def _one_start(near: list[tuple[float, float]], start: float) -> bool:
    """Whether every post is within FIT_RESIDUAL_M of the miles counted from one start."""
    return all(abs(p - a - start) <= FIT_RESIDUAL_M for a, p in near)


def _drifts(near: list[tuple[float, float]], slope: float) -> bool:
    """Whether the posts, off any one start, still follow the line (see the docstring)."""
    offsets = [p - a for a, p in near]
    return (
        DRIFT_SLOPE[0] <= slope <= DRIFT_SLOPE[1]
        and all(
            abs(o - median(offsets[max(0, i - 2) : i + 3])) <= FIT_RESIDUAL_M
            for i, o in enumerate(offsets)
        )
        # A lasting step is a second numbering, not drift.
        and all(abs(b - a) <= 2 * FIT_RESIDUAL_M for a, b in pairwise(offsets))
    )


def follows_drift(line, markers: list[Marker]) -> bool:
    """Whether `orient`'s line needs pieces: its posts fit by drifting, not from one start."""
    near = _posts_on(line, markers)
    fit = _fit(near) if len(near) >= 2 else None
    return fit is not None and not _one_start(near, fit[1]) and _drifts(near, fit[0])


def orient(
    line, markers: list[Marker], zero: tuple[float, float] | None = None
) -> tuple[list[tuple[float, float]], int] | None:
    """The line running from mile 0 and the metres at its first point, or None when no mile
    can be given along it (see the docstring). `zero` is the trail's MILE_ZERO point, if any."""
    line = list(line)
    total = line_length(line)
    near = _posts_on(line, markers)
    if len(near) >= 2:
        fit = _fit(near)
        if fit and fit[0] < 0:
            line.reverse()
            near = sorted((total - a, p) for a, p in near)
            fit = _fit(near)
        if fit and FIT_SLOPE[0] <= fit[0] <= FIT_SLOPE[1]:
            if _one_start(near, fit[1]):
                return line, round(fit[1])
            if _drifts(near, fit[0]):
                return line, round(near[0][1] - near[0][0])
        near = []  # stray posts or two numberings: as if none
    if len(near) == 1:
        along, posted = near[0]
        if zero is not None:
            backwards = metres(line[-1], zero) < metres(line[0], zero)
        else:
            backwards = abs(posted - (total - along)) < abs(posted - along)
        if backwards:
            line.reverse()
            along = total - along
        if posted - along >= -FIT_RESIDUAL_M:
            return line, round(posted - along)
        # Mile 0 far along the line: which way the miles run is not known, so as if no post.
    if zero is None:
        return None
    if metres(line[-1], zero) < metres(line[0], zero):
        line.reverse()
    if metres(line[0], zero) > MILE_ZERO_NEAR_M:
        return None
    return line, 0


def cut(line, at: list[float]) -> list[list[tuple[float, float]]]:
    """The line cut at these metres along it (each cut point in both pieces)."""
    pieces: list[list[tuple[float, float]]] = []
    current = [tuple(line[0])]
    marks = sorted(m for m in at if 0 < m < line_length(line))
    along = 0.0
    for a, b in pairwise(line):
        length = metres(a, b)
        while marks and marks[0] < along + length:
            share = (marks.pop(0) - along) / length
            point = (
                round(a[0] + (b[0] - a[0]) * share, 5),
                round(a[1] + (b[1] - a[1]) * share, 5),
            )
            if point != current[-1]:
                current.append(point)
            pieces.append(current)
            current = [point]
        if tuple(b) != current[-1]:
            current.append(tuple(b))
        along += length
    pieces.append(current)
    return [p for p in pieces if len(p) >= 2]


def calibrated(
    line, start: int, markers: list[Marker], anchors
) -> list[tuple[int, list[tuple[float, float]]]]:
    """(s, piece) for each PIECE_M of the line, its miles following the trail's posts on the line
    and its MILE_ANCHORS (see the docstring), linear between them and flat past the last. `start`
    is `orient`'s, the line's first point's posted metres."""
    found = [(0.0, float(start))]
    near = [(m.lon, m.lat, m.mile, LINE_MARKER_M) for m in markers]
    near += [(lon, lat, mile, ANCHOR_NEAR_M) for lon, lat, mile in anchors]
    for lon, lat, mile, within in near:
        off, along = project(line, (lon, lat))
        if off <= within:
            found.append((along, mile * METRES_PER_MILE))
    points: list[tuple[float, float]] = []
    for along, posted in sorted(found):
        if not points or posted > points[-1][1]:  # a stray post that runs backwards is left out
            points.append((along, posted))

    def posted_at(along: float) -> float:
        if along >= points[-1][0]:
            return along + points[-1][1] - points[-1][0]
        for (a0, p0), (a1, p1) in pairwise(points):
            if a0 <= along <= a1:
                share = (along - a0) / (a1 - a0) if a1 > a0 else 0.0
                return along + (p0 - a0) + share * ((p1 - a1) - (p0 - a0))
        return along + start

    out = []
    along = 0.0
    total = line_length(line)
    for piece in cut(line, [PIECE_M * k for k in range(1, int(total // PIECE_M) + 1)]):
        out.append((max(0, round(posted_at(along))), piece))  # never a negative mile
        along += line_length(piece)
    return out


class _Grid:
    """Trail segments by 0.005-degree cell (about 500 m), for the nearest-trail test."""

    CELL = 0.005

    def __init__(self) -> None:
        self.cells: dict[tuple[int, int], list] = defaultdict(list)

    def add(self, name: str, a, b) -> None:
        xs = range(
            int(math.floor(min(a[0], b[0]) / self.CELL)),
            int(math.floor(max(a[0], b[0]) / self.CELL)) + 1,
        )
        ys = range(
            int(math.floor(min(a[1], b[1]) / self.CELL)),
            int(math.floor(max(a[1], b[1]) / self.CELL)) + 1,
        )
        for x in xs:
            for y in ys:
                self.cells[(x, y)].append((name, a, b))

    def nearest(self, point, within: float) -> tuple[str | None, float]:
        """The nearest segment's name within `within` metres (None for none), and its distance."""
        cx, cy = int(math.floor(point[0] / self.CELL)), int(math.floor(point[1] / self.CELL))
        best, name = within, None
        for x in (cx - 1, cx, cx + 1):
            for y in (cy - 1, cy, cy + 1):
                for trail, a, b in self.cells.get((x, y), ()):
                    d, _ = project((a, b), point)
                    if d <= best:
                        best, name = d, trail
        return name, best


def in_box(lon: float, lat: float) -> bool:
    return water.in_coverage(lon, lat)


Ways = dict[str, list[list[tuple[int, float, float]]]]


def build(
    markers: list[Marker],
    ways: Ways,
    roads: list[list[tuple[int, float, float]]] = (),
    line_ways: Ways | None = None,
) -> tuple[list[Trail], list[Marker], Counter]:
    """The trails' lines, the markers kept (each with its trail), and the markers left out by
    why ("trail": no named trail near; "road": nearer a main road). `ways` are every named
    trail way, `line_ways` those the lines are drawn from (all of `ways` when not given)."""
    grid = _Grid()
    for name, parts in ways.items():
        for way in parts:
            for (_, x1, y1), (_, x2, y2) in pairwise(way):
                grid.add(name, (x1, y1), (x2, y2))
    road_grid = _Grid()
    for way in roads:
        for (_, x1, y1), (_, x2, y2) in pairwise(way):
            road_grid.add("road", (x1, y1), (x2, y2))
    kept: list[Marker] = []
    lost: Counter = Counter()
    for m in markers:
        name, d = grid.nearest((m.lon, m.lat), MARKER_TRAIL_M)
        if name is None:
            lost["trail"] += 1
        elif road_grid.nearest((m.lon, m.lat), d)[0] is not None:
            lost["road"] += 1
        else:
            kept.append(Marker(m.osm, round(m.lon, 5), round(m.lat, 5), m.mile, name))
    by_trail: dict[str, list[Marker]] = defaultdict(list)
    for m in kept:
        by_trail[m.trail].append(m)
    trails: list[Trail] = []
    left: list[tuple[str, list]] = []  # the lines with no miles of their own
    line_ways = ways if line_ways is None else line_ways
    for name in sorted(line_ways):
        zero = MILE_ZERO.get(trail_key(name))
        anchors = MILE_ANCHORS.get(trail_key(name))
        posts = by_trail.get(name, [])
        if anchors and zero is None:
            posts = posts + [Marker("", x, y, mile, name) for x, y, mile in anchors]
        for line in trail_lines(line_ways[name]):
            if line_length(line) < TRAIL_MIN_M:
                continue
            # Simplified first, so the start is measured along the line the front end measures.
            short = simplify(line)
            oriented = orient(short, posts, zero)
            if oriented is None:
                left.append((name, short))
                continue
            short, start = oriented
            pieces = (
                calibrated(short, start, by_trail.get(name, []), anchors or ())
                if anchors or follows_drift(short, posts)
                else [(start, short)]
            )
            for s, piece in pieces:
                trails.append(Trail(name, s, tuple((round(x, 5), round(y, 5)) for x, y in piece)))
    bare = []
    for name, line in left:
        on = len(_posts_on(line, by_trail.get(name, [])))
        if not on:
            bare.append((name, line))
        elif on >= 2:
            print(
                f"trail miles: no miles on {line_length(line) / METRES_PER_MILE:.1f} mi of "
                f"{name}: its {on} posts do not fit",
                file=sys.stderr,
            )
    trails += carried_on(trails, bare)
    return trails, kept, lost


def carried_on(trails: list[Trail], left: list[tuple[str, list]]) -> list[Trail]:
    """The lines of `left` that start where a line of the same MILE_ZERO trail ends, with its
    miles carried on (see the docstring); each is taken out of `left`."""
    out: list[Trail] = []
    found = True
    while found:
        found = False
        for item in left:
            name, line = item
            zero = MILE_ZERO.get(trail_key(name))
            for t in trails + out if zero else ():
                if MILE_ZERO.get(trail_key(t.name)) != zero:
                    continue
                if metres(line[-1], t.line[-1]) < metres(line[0], t.line[-1]):
                    line = line[::-1]
                if metres(line[0], t.line[-1]) <= MARKER_TRAIL_M:
                    start = round(t.start_m + line_length(t.line))
                    out.append(
                        Trail(name, start, tuple((round(x, 5), round(y, 5)) for x, y in line))
                    )
                    left.remove(item)
                    found = True
                    break
            if found:
                break
    return out


def read_extract(path: Path) -> tuple[list[Marker], Ways, list, Ways]:
    """The marker candidates, the named trail ways, the main roads, and the trail ways the
    lines are drawn from (a ROUTE_TRAILS trail's from its relations), in the coverage box."""
    import osmium

    route_ways: dict[int, str] = {}

    class Routes(osmium.SimpleHandler):
        def relation(self, r):
            name = ROUTE_TRAILS.get(r.id)
            if name:
                for m in r.members:
                    if m.type == "w":
                        route_ways[m.ref] = name

    Routes().apply_file(str(path))
    routed = {trail_key(n) for n in ROUTE_TRAILS.values()}
    markers: list[Marker] = []
    ways: Ways = defaultdict(list)
    line_ways: Ways = defaultdict(list)
    roads: list[list[tuple[int, float, float]]] = []

    class Handler(osmium.SimpleHandler):
        def node(self, n):
            t = n.tags
            if not ("highway" in t or "waterway" in t or "name" in t or "ref" in t):
                return
            mile = posted_mile(dict(t))
            if mile is None:
                return
            lon, lat = n.location.lon, n.location.lat
            if in_box(lon, lat):
                markers.append(Marker(f"n{n.id}", lon, lat, mile))

        def way(self, w):
            if "highway" not in w.tags:
                return
            tags = dict(w.tags)
            road = tags["highway"] in MAIN_ROADS
            route = route_ways.get(w.id)
            if not road and not route and not is_trail(tags):
                return
            nodes = [
                (nd.ref, nd.location.lon, nd.location.lat) for nd in w.nodes if nd.location.valid()
            ]
            if len(nodes) < 2 or not any(in_box(x, y) for _, x, y in nodes):
                return
            if route:
                line_ways[route].append(nodes)
            if road:
                roads.append(nodes)
                return
            if not is_trail(tags):
                return
            name = water._text(tags.get("name"))
            ways[name].append(nodes)
            if is_line_way(tags) and trail_key(name) not in routed:
                line_ways[name].append(nodes)

    Handler().apply_file(str(path), locations=True)
    return markers, dict(ways), roads, dict(line_ways)


def document(trails: list[Trail], markers: list[Marker]) -> dict:
    """The file the front end reads: short keys."""

    def figure(mile: float) -> float | int:
        return int(mile) if mile == int(mile) else mile

    return {
        "source": SOURCE,
        "trails": [{"n": t.name, "s": t.start_m, "l": [list(p) for p in t.line]} for t in trails],
        "markers": [
            {"id": m.osm, "x": m.lon, "y": m.lat, "t": m.trail, "m": figure(m.mile)}
            for m in sorted(markers, key=lambda m: int(m.osm[1:]))
        ],
    }


def write_document(doc: dict, out: Path, budget: int | None = None) -> int:
    """Write the file, one trail or marker per line; its size in bytes. Over `budget`
    nothing is written (the size is still returned)."""

    def block(rows: list) -> str:
        lines = [json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows]
        return "[\n" + ",\n".join(lines) + ("\n" if lines else "") + "]"

    text = (
        '{"source":'
        + json.dumps(doc["source"])
        + ',"trails":'
        + block(doc["trails"])
        + ',\n"markers":'
        + block(doc["markers"])
        + "}\n"
    )
    data = text.encode("utf-8")
    if budget is not None and len(data) > budget:
        return len(data)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    return len(data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--pbf", type=Path, required=True, help="<DATA_ROOT>/extracts/source.osm.pbf"
    )
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--budget", type=int, default=SIZE_BUDGET, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    candidates, ways, roads, line_ways = read_extract(args.pbf)
    trails, markers, lost = build(candidates, ways, roads, line_ways)
    size = write_document(document(trails, markers), args.out, args.budget)
    on = Counter(m.trail for m in markers)
    print(f"{len(trails)} trail lines over {TRAIL_MIN_M / METRES_PER_MILE:g} miles")
    top = ", ".join(f"{name} {n}" for name, n in on.most_common(8)) or "none"
    print(f"{len(markers)} mile markers on {len(on)} trails ({top})")
    print(f"left out, not on a named trail: {lost['trail']}")
    print(f"left out, nearer a main road than the trail: {lost['road']}")
    if size > args.budget:
        print(
            f"error: {size:,} bytes, over {args.budget:,}; nothing written "
            "(the front end keeps the file offline)",
            file=sys.stderr,
        )
        return 1
    print(f"{args.out}: {size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
