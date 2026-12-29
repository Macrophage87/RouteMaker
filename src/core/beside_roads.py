"""The major road an unnamed service road, path or sidewalk of a route runs beside (the
owner, 2026-10-20, on a frontage road beside East-West Highway: "When going on a service
road, especially next to a major road, say so"), and a service road, path or sidewalk mapped
with that road's own name (the same frontage road: "Turn left onto East-West Highway"; and,
since 2026-11-08, hunt finding X2, a Montgomery County sidepath OSM names "Georgia Avenue":
"Continue on Georgia Avenue" told a rider already on the road nothing of getting off it, and
"Right onto Georgia Avenue" sent one onto the carriageway). Such a way is "path beside Georgia
Avenue", "sidewalk beside ..." or "service road beside ..." in place of the road's name.

Read at plan time from the router, so it needs no rebuild: for each such way of the route,
Valhalla's `/locate` (auto costing, verbose; one request for all of them) at the middle of
the route's run along it answers the drivable edges within BESIDE_M; the nearest of a
major class (MAJOR_CLASSES, not a ramp) with a name, running within BESIDE_ANGLE of
parallel to the way there, is the road beside it. The route description then calls the way
"service road beside East-West Highway" (`routemaker.describe.beside_words`), on the
ride's card, in its voice and in the directions.

A path the rebuild already named for its street (`sidepath_names_of`: "9th Street
Northwest protected bike lane", "path beside Kemp Mill Road") keeps that name, and a path
or a service road with a name of its own keeps it unless the major road beside it has that
same name. The router has BUDGET_S for all of a route's ways together (less when the plan is
short of time); a way it does not answer in time, or answers with no such road, is just
"service road" or "path".
"""

from __future__ import annotations

import logging
import math
import threading
from collections import OrderedDict

from django.conf import settings

from routemaker import describe
from routemaker.geo import Point, bearing, bearing_delta, haversine

logger = logging.getLogger(__name__)

# How far from the way the road's centreline may be: a frontage road or a sidepath and the
# carriageway it runs beside, a divided road's far side aside.
BESIDE_M = 30
# How near parallel the road must run to the way there.
BESIDE_ANGLE = 30.0
# Valhalla's classifications of a road a rider would call major.
MAJOR_CLASSES = frozenset({"motorway", "trunk", "primary", "secondary", "tertiary"})
# The shortest run of a way worth naming: shorter ones are folded into a neighbour anyway.
MIN_RUN_M = 40.0
# The most ways asked about for one route. All of them are asked in one `/locate`, given
# at most BUDGET_S, and never more than a quarter of what the plan has left.
MAX_WAYS = 12
BUDGET_S = 1.0
# What the router answered, by way and spot: a road beside a way changes only at a rebuild.
_CACHE_MAX = 4096
_cache: dict[tuple[int, float, float], str | None] = {}
_MISSING = object()


def _wanted(use: str) -> bool:
    return describe.beside_words(use, "x") is not None


def _spot(pieces: list, indices: list[int]) -> tuple[float, float, float] | None:
    """(lon, lat, bearing) at the middle of the route's run along one way: the piece there,
    and the bearing between the pieces either side of it on the way."""
    total = sum(pieces[i].metres for i in indices)
    at, k = 0.0, 0
    while k < len(indices) - 1 and at + pieces[indices[k]].metres < total / 2:
        at += pieces[indices[k]].metres
        k += 1
    a = pieces[indices[max(k - 1, 0)]]
    b = pieces[indices[min(k + 1, len(indices) - 1)]]
    middle = pieces[indices[k]]
    if a is not b and haversine(Point(a.lon, a.lat), Point(b.lon, b.lat)) > 1.0:
        heading = bearing(Point(a.lon, a.lat), Point(b.lon, b.lat))
    elif middle.heading_in is not None:
        heading = middle.heading_in
    else:
        return None
    return middle.lon, middle.lat, heading


# How far past a shape's end the way's middle may lie and still be beside it (a bend at a
# node): past that the road ends in line with the way, ahead of it or behind, not beside it.
END_SLACK_M = 3.0


def _alongside(shape: list[tuple[float, float]], lon: float, lat: float) -> float | None:
    """The bearing of the shape's segment nearest (lon, lat) among those it lies beside (its
    foot on the segment, within END_SLACK_M of its ends); None where it lies beside none."""
    x_m = 111_320.0 * math.cos(math.radians(lat))
    y_m = 110_540.0
    best: tuple[float, float] | None = None
    for a, b in zip(shape, shape[1:], strict=False):
        if a == b:
            continue
        ax, ay = (a[0] - lon) * x_m, (a[1] - lat) * y_m
        bx, by = (b[0] - lon) * x_m, (b[1] - lat) * y_m
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        t = -(ax * dx + ay * dy) / (length * length)
        if t * length < -END_SLACK_M or (t - 1) * length > END_SLACK_M:
            continue
        t = min(max(t, 0.0), 1.0)
        d = math.hypot(ax + t * dx, ay + t * dy)
        if best is None or d < best[0]:
            best = (d, bearing(Point(*a), Point(*b)))
    return best[1] if best else None


def road_beside(
    edges: list[dict],
    way_id: int,
    heading: float,
    same_as: frozenset[str] = frozenset(),
    at: tuple[float, float] | None = None,
) -> str | None:
    """The name of the nearest major road among the router's `edges` (a `/locate`
    answer's) that runs within BESIDE_ANGLE of parallel to `heading`, either way; None
    where there is none. With `same_as` (a named service road's names, lower case), only a
    road of one of those names. `at` (lon, lat) is the way's middle, where it was asked:
    a road it is not beside there (one that ends in line with it) is not the road beside
    it; without it, each edge's own nearest point."""
    from .routing import decode_polyline6

    best: tuple[float, str] | None = None
    for edge in edges:
        info = edge.get("edge_info") or {}
        classification = (edge.get("edge") or {}).get("classification") or {}
        if info.get("way_id") == way_id or classification.get("link"):
            continue
        if classification.get("classification") not in MAJOR_CLASSES:
            continue
        names = [n.strip() for n in info.get("names") or [] if isinstance(n, str) and n.strip()]
        name = describe.street_label(names)
        if not name or (same_as and not same_as & {n.lower() for n in names}):
            continue
        try:
            lon, lat = float(edge["correlated_lon"]), float(edge["correlated_lat"])
            shape = decode_polyline6(str(info.get("shape") or ""))
        except (KeyError, TypeError, ValueError):
            continue
        road = _alongside(shape, *(at or (lon, lat)))
        if road is None:
            continue
        angle = bearing_delta(heading, road)
        if min(angle, 180.0 - angle) > BESIDE_ANGLE:
            continue
        distance = float(edge.get("distance") or 0.0)
        if distance <= BESIDE_M and (best is None or distance < best[0]):
            best = (distance, describe.readable(name))
    return best[1] if best else None


def _not_kept_if_down(error: Exception) -> None:
    """Counts a look-up that failed because the router is down against keeping the plan's answer
    (`routing._skipped_for_time`). Not one that was only slow: the time given is short, and a
    plan without these words is still worth keeping. Not a refusal, which would come again."""
    from . import routing

    if isinstance(error, routing.RouterUnavailable) and not isinstance(
        error, routing.RouterTimedOut
    ):
        routing._skipped_for_time()


def _locate(spots: list[tuple[float, float]], timeout_s: float) -> list[list[dict] | None]:
    """The router's drivable edges within BESIDE_M of each (lon, lat), in one `/locate`
    (it takes many locations and answers one item each, in order); None for a location it
    did not answer. An answer that is not a list (an error) raises ValueError."""
    from . import routing

    payload = {
        # No reachability asked (`junctions.LOCATE_REACHABILITY`): a road beyond the radius, which
        # it could add, is never the one beside.
        "locations": [
            {"lat": lat, "lon": lon, "radius": BESIDE_M, "minimum_reachability": 0}
            for lon, lat in spots
        ],
        "costing": "auto",
        "verbose": True,
    }
    url = f"{settings.VALHALLA_UPSTREAMS['standard'].rstrip('/')}/locate"
    answer = routing._transport(url, payload, timeout_s)
    if not isinstance(answer, list):
        # An error answer, not one of "no road here": raised, so nothing is remembered of it.
        raise ValueError(f"/locate answered {type(answer).__name__}, not a list")
    out: list[list[dict] | None] = []
    for k in range(len(spots)):
        item = answer[k] if k < len(answer) else None
        if not isinstance(item, dict):
            # This location was not answered: unknown, not "no road beside it".
            out.append(None)
            continue
        out.append([e for e in item.get("edges") or [] if isinstance(e, dict)])
    return out


def _time_left(deadline=None) -> float:
    """BUDGET_S, or less where the plan, or the caller's own `deadline` (a
    `routing.Deadline`: a candidate's), has less left: a quarter of what is left, and never
    more than one call may take."""
    from . import routing

    now = routing.clock()
    left = BUDGET_S
    ends = routing._plan_ends.get()
    if ends is not None:
        left = min(left, (ends - now) / 4)
    if deadline is not None:
        left = min(left, (deadline.at - now) / 4, deadline.per_call_s)
    return left


def names_of(pieces: list, named: dict[int, str] | None = None) -> dict[int, str]:
    """Each unnamed service road, path or sidewalk of the route that runs beside a major
    road, by way id: its name for the description ("service road beside East-West
    Highway"), a `describe.BesideName`. And a service road mapped with the name of the
    major road it runs beside (the owner, 2026-10-20, on East-West Highway's frontage road,
    told "Turn left onto East-West Highway"), and a path or sidewalk mapped so (hunt finding
    X2, 2026-11-08: a sidepath named "Georgia Avenue" was "Continue on Georgia Avenue"):
    named so too, in place of its own name, which would otherwise make it one street with
    the road. `named` are the ways already named (`sidepath_names_of`), left alone. Empty
    where the router is silent."""
    named = named or {}
    runs: dict[int, list[int]] = {}
    for i, piece in enumerate(pieces):
        if not piece.way_id or piece.way_id in named:
            continue
        # A named way of any kind `beside_words` names (a service road, a path, a sidewalk;
        # never an alley or a parking aisle) is asked about too, and renamed only where the
        # road beside it has one of its own names (`road_beside`'s `same_as`): a trail with a
        # name of its own keeps it.
        if _wanted(piece.use):
            runs.setdefault(piece.way_id, []).append(i)
    ways = sorted(
        (w for w, idx in runs.items() if sum(pieces[i].metres for i in idx) >= MIN_RUN_M),
        # The unnamed first: a named service road or path is renamed only where the road
        # beside it has its name, which most do not.
        key=lambda w: (bool(pieces[runs[w][0]].names), -sum(pieces[i].metres for i in runs[w])),
    )[:MAX_WAYS]
    roads: dict[int, str | None] = {}
    asked: list[tuple[int, tuple[int, float, float], float, float, float]] = []
    for way in ways:
        spot = _spot(pieces, runs[way])
        if spot is None:
            continue
        lon, lat, heading = spot
        key = (way, round(lon, 4), round(lat, 4))
        cached = _cache.get(key, _MISSING)
        if cached is _MISSING:
            asked.append((way, key, lon, lat, heading))
        else:
            roads[way] = cached
    left = _time_left()
    if asked and left > 0.05:
        try:
            answers = _locate([(lon, lat) for _w, _k, lon, lat, _h in asked], left)
        except Exception as error:  # noqa: BLE001 - the ways are just "service road" or "path"
            logger.info(
                "the roads beside the route's unnamed ways could not be read", exc_info=True
            )
            _not_kept_if_down(error)
            answers = None
        if answers is not None:
            if len(_cache) >= _CACHE_MAX:
                _cache.clear()
            for (way, key, lon, lat, heading), edges in zip(asked, answers, strict=True):
                if edges is None:
                    continue
                own = frozenset(n.lower() for n in pieces[runs[way][0]].names)
                road = road_beside(edges, way, heading, own, (lon, lat))
                _cache[key] = road
                roads[way] = road
    found: dict[int, str] = {}
    for way, road in roads.items():
        words = describe.beside_words(pieces[runs[way][0]].use, road) if road else None
        if words:
            found[way] = describe.BesideName(words)
    return found


# --- The road a crosswalk crosses ----------------------------------------------------
#
# A crosswalk between two turns is said "Cross the road" where no junction event names the
# road: only busy roads have events, and the trace names no way but the route's own. So the
# road is read here, as a walk's crossing is (`walk_pricing.crossing_turns`), from `/locate`
# at the middle of the crosswalk.
# How far from a crosswalk's middle the centreline of the road crossed may be: half a wide
# road's carriageways. Our default, unmeasured.
CROSSED_M = 15.0
# A longer crosswalk crosses a wider road, whose carriageways lie further from its middle: as
# far as its own ends and this much more (`crossed_reach`). Our default, unmeasured.
CROSSED_PAST_END_M = 3.0
# The most crosswalks asked about for one route, all in one `/locate` like the ways above: a
# trip along a side path passes one at every corner. Our default, unmeasured.
MAX_CROSSWALKS = 40


def crossed_reach(metres: float) -> float:
    """How far from the middle of a crosswalk `metres` long the road it crosses may be."""
    return min(max(CROSSED_M, metres / 2 + CROSSED_PAST_END_M), float(BESIDE_M))


def road_crossed(
    edges: list[dict],
    heading: float,
    at: tuple[float, float],
    reach_m: float = CROSSED_M,
    own: frozenset[str] = frozenset(),
) -> str | None:
    """The name of the nearest road among `edges` (a `/locate` answer's), not a ramp, a
    driveway or a parking aisle, nor one of the names in `own` (the ways either side), within
    `reach_m` of `at` and more across `heading` than along it; None where there is none."""
    from .routing import decode_polyline6

    best: tuple[float, str] | None = None
    for edge in edges:
        info = edge.get("edge_info") or {}
        classification = (edge.get("edge") or {}).get("classification") or {}
        if classification.get("link") or classification.get("use") not in (None, "road"):
            continue
        names = [n for n in info.get("names") or [] if isinstance(n, str)]
        if own.intersection(names):
            continue
        name = describe.street_label(names)
        try:
            distance = float(edge.get("distance") or 0.0)
            road = _alongside(decode_polyline6(str(info.get("shape") or "")), *at)
        except (TypeError, ValueError):
            continue
        if not name or road is None or distance > reach_m:
            continue
        angle = bearing_delta(heading, road)
        if min(angle, 180.0 - angle) >= 45.0 and (best is None or distance < best[0]):
            best = (distance, describe.readable(name))
    return best[1] if best else None


def crossed_names(pieces: list) -> dict[int, str]:
    """The road each crosswalk of the route crosses (`road_crossed`), by the index in
    `pieces` of the crosswalk's middle piece. At most MAX_CROSSWALKS of them, in one `/locate`,
    within `_time_left`; a crosswalk not answered is left out."""
    asked: list[tuple[int, float, float, float, float]] = []
    i = 0
    while i < len(pieces) and len(asked) < MAX_CROSSWALKS:
        first = i
        while i < len(pieces) and pieces[i].use == describe.CROSSING_USE:
            i += 1
        if i > first:
            spot = _spot(pieces, list(range(first, i)))
            if spot is not None:
                reach = crossed_reach(sum(pieces[k].metres for k in range(first, i)))
                asked.append(((first + i - 1) // 2, *spot, reach))
        i = max(i, first + 1)
    left = _time_left()
    if not asked or left <= 0.05:
        return {}
    try:
        answers = _locate([(lon, lat) for _i, lon, lat, _h, _r in asked], left)
    except Exception as error:  # noqa: BLE001 - the crossing is just "the road"
        logger.info("the roads the route's crosswalks cross could not be read", exc_info=True)
        _not_kept_if_down(error)
        return {}
    found = {
        index: road_crossed(edges or [], heading, (lon, lat), reach)
        for (index, lon, lat, heading, reach), edges in zip(asked, answers, strict=True)
    }
    return {index: road for index, road in found.items() if road}


# --- The road a roadside path's junctions take their priority from -------------------
#
# A path beside a road, a separately mapped cycle track included, takes the priority of the
# road it runs beside at its junctions (`routemaker.junction_delay.delay_at`'s `beside`; the
# owner, 2026-12-12, on the Pennsylvania Avenue NW and 14th St NW cycle tracks: Fast rode the
# road "with the same light cycle" because the track was timed as giving way at every side
# street). Such a track crosses its side streets at nodes of its own, so the road beside is
# not in the route's trace: it is read here, as the name above is, from `/locate` at the
# middle of the route's run along each such way: the nearest road of any class
# (`junction_delay.ROAD_RANK`, not a ramp, not a driveway or parking aisle) within BESIDE_M
# running within BESIDE_ANGLE of parallel to it. Read at plan time, so it needs no rebuild.
#
# Remembered by way id alone: a way runs beside one road, whatever stretch of it a candidate
# rides, and that changes only at a rebuild. A process-wide LRU of CLASS_CACHE_MAX ways, so a
# plan's dozens of candidates ask about each roadside way once between them; a failed or
# unanswered ask is not remembered, so the next plan asks again.
CLASS_CACHE_MAX = 8192
_class_cache: OrderedDict[int, str | None] = OrderedDict()
_class_lock = threading.Lock()


def _cached_class(way: int) -> object:
    """The road class remembered beside `way` (None: no road beside it), or _MISSING."""
    with _class_lock:
        if way not in _class_cache:
            return _MISSING
        _class_cache.move_to_end(way)
        return _class_cache[way]


def _keep_class(way: int, cls: str | None) -> None:
    with _class_lock:
        _class_cache[way] = cls
        _class_cache.move_to_end(way)
        while len(_class_cache) > CLASS_CACHE_MAX:
            _class_cache.popitem(last=False)


def road_class_beside(
    edges: list[dict], way_id: int, heading: float, at: tuple[float, float] | None = None
) -> str | None:
    """Valhalla's class of the nearest road among `edges` (a `/locate` answer's) that runs
    within BESIDE_ANGLE of parallel to `heading`, either way, within BESIDE_M, of a class
    `junction_delay.ROAD_RANK` ranks; None where there is none. `at` as in `road_beside`."""
    from routemaker.junction_delay import ROAD_RANK

    from .routing import decode_polyline6

    best: tuple[float, str] | None = None
    for edge in edges:
        info = edge.get("edge_info") or {}
        classification = (edge.get("edge") or {}).get("classification") or {}
        cls = classification.get("classification")
        if info.get("way_id") == way_id or classification.get("link") or cls not in ROAD_RANK:
            continue
        try:
            lon, lat = float(edge["correlated_lon"]), float(edge["correlated_lat"])
            shape = decode_polyline6(str(info.get("shape") or ""))
        except (KeyError, TypeError, ValueError):
            continue
        road = _alongside(shape, *(at or (lon, lat)))
        if road is None:
            continue
        angle = bearing_delta(heading, road)
        if min(angle, 180.0 - angle) > BESIDE_ANGLE:
            continue
        distance = float(edge.get("distance") or 0.0)
        if distance <= BESIDE_M and (best is None or distance < best[0]):
            best = (distance, cls)
    return best[1] if best else None


def classes_of(
    pieces: list, roadside: list[bool], deadline=None, ask: bool = True
) -> dict[int, str]:
    """The road class each path of the route that runs beside a road (`roadside`, piece by
    piece: the segment table's `roadside`, or a ridden sidewalk) runs beside, by way id
    (`road_class_beside`). A way already read (`_class_cache`) is not asked again; the rest,
    the longest MAX_WAYS of them, in one `/locate`, within `_time_left(deadline)`. Without
    `ask` only what is remembered is answered: no `/locate`. Empty where the router is
    silent; a way it does not answer in time is left out, and its junctions are timed as a
    path's."""
    from routemaker.trace_junctions import PATH_USES

    runs: dict[int, list[int]] = {}
    for i, (piece, beside) in enumerate(zip(pieces, roadside, strict=False)):
        if beside and piece.way_id and piece.use in PATH_USES:
            runs.setdefault(piece.way_id, []).append(i)
    found: dict[int, str | None] = {}
    unknown: list[int] = []
    for way in runs:
        cached = _cached_class(way)
        if cached is _MISSING:
            unknown.append(way)
        else:
            found[way] = cached  # type: ignore[assignment]
    if not ask or not unknown:
        return {way: cls for way, cls in found.items() if cls}
    unknown.sort(key=lambda w: -sum(pieces[i].metres for i in runs[w]))
    asked: list[tuple[int, float, float, float]] = []
    for way in unknown[:MAX_WAYS]:
        spot = _spot(pieces, runs[way])
        if spot is not None:
            asked.append((way, *spot))
    left = _time_left(deadline)
    if asked and left > 0.05:
        try:
            answers = _locate([(lon, lat) for _w, lon, lat, _h in asked], left)
        except Exception as error:  # noqa: BLE001 - the junctions are timed as a path's
            logger.info(
                "the roads beside the route's roadside paths could not be read", exc_info=True
            )
            _not_kept_if_down(error)
            answers = None
        if answers is not None:
            for (way, lon, lat, heading), edges in zip(asked, answers, strict=True):
                if edges is None:
                    continue
                cls = road_class_beside(edges, way, heading, (lon, lat))
                _keep_class(way, cls)
                found[way] = cls
    return {way: cls for way, cls in found.items() if cls}
