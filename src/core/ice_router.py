"""A plan for ice the search does not read: the steep descents priced in the router itself.

The owner, 2026-12-06: "Why wouldn't we just put the penalties in with all formats?" The calm
search looks for a way round a plan's steep descents and bridges (`refine._ice_rounds`), but it
does not run on a long ride or a span past its limit (`routing._refine_limit`). There the
router is asked once more with the route's own steep descents, and the spots riders reported,
made dearer (Valhalla's `linear_cost_factors`), and its answer is taken where it rides less of
them for the time it adds.

Measured on the owner's PC, 2026-12-06, Valhalla 3.9.1, bicycle costing, the standard and
weekend routers: the key is read at the request's top level only; a factor of 2 moved a route
partly off a 492 m line and 5 or more wholly; ten lines cost no measurable time; a line that
is not on the network refuses the whole request (400, error 233), so every line here is cut
from the route's own shape and a refusal keeps the route as it was.

Bridges are not sent: a line dears only the way it follows, and the router then crosses the
same bridge by its other side (measured on Key Bridge). The search's rounds price bridges.
Nor are they in the price here, on either route: a bridge is read from a trace, and this pass
reads none. The answer's `ice.spots` still lists every bridge the route rides.

A line carries a shape and a factor and nothing else: Valhalla 3.8.0 and later also read
`ignore_access_restrictions` there, which would lift a closure, and RouteMaker never sends it
(`tests/test_valhalla_config.py`).

FACTORS, MAX_LINES and REPORT_HALF_M are our defaults, unmeasured.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from routemaker import ice_spots
from routemaker.geo import Point, haversine

logger = logging.getLogger(__name__)

# How much dearer the router rides a line, by how likely the ice is (`ice_spots.LEVELS`).
FACTORS = {ice_spots.POSSIBLE: 2.0, ice_spots.LIKELY: 3.0, ice_spots.EXPECTED: 5.0}
# The most lines one request carries, the longest descents first.
MAX_LINES = 20
# A reported spot is a point: the route this far either side of it is its line, metres.
REPORT_HALF_M = 40.0
# Valhalla's error for a line it could not follow ("Failed to edge walk line feature").
EDGE_WALK_ERROR = 233


def cut(coords: Sequence[Sequence[float]], from_m: float, to_m: float) -> list[tuple[float, float]]:
    """The part of a (lon, lat) line between two distances along it, metres."""
    out: list[tuple[float, float]] = []
    at = 0.0
    for a, b in zip(coords, coords[1:], strict=False):
        metres = haversine(Point(a[0], a[1]), Point(b[0], b[1]))
        end = at + metres
        if metres > 0 and end > from_m and at < to_m:
            for d in (max(from_m, at), min(to_m, end)):
                share = (d - at) / metres
                point = (a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share)
                if not out or out[-1] != point:
                    out.append(point)
        at = end
        if at >= to_m:
            break
    return out if len(out) >= 2 else []


def spots(profile: Sequence, coords: Sequence, reports: Sequence) -> list:
    """The route's steep descents and reported spots (`ice_spots.Spot`)."""
    return ice_spots.descents(profile) + ice_spots.reported(coords, reports)


def price_s(found: Sequence, scale: float) -> float:
    """What those spots cost the route, seconds of flat riding, as the route choice prices
    them (`routing.rider_hill_s`; a report's seconds are already weighed for the ice)."""
    descents = sum(
        s.length_m
        * (ice_spots.VERY_STEEP_DESCENT_S_PER_M if s.very_steep else ice_spots.DESCENT_S_PER_M)
        for s in found
        if s.kind == ice_spots.DESCENT
    )
    return scale * descents + ice_spots.report_s(found)


def lines(coords: Sequence, found: Sequence, factor: float, encode) -> list[dict]:
    """The `linear_cost_factors` for a route's spots: each cut from the route's own shape, a
    current report first, then the longest."""
    ranked = sorted(
        found,
        key=lambda s: (0 if s.level is not None else 1, -s.length_m, -s.seconds),
    )
    out: list[dict] = []
    for spot in ranked:
        if len(out) >= MAX_LINES:
            break
        a, b = spot.from_m, spot.to_m
        if spot.kind == ice_spots.REPORT:
            a, b = spot.from_m - REPORT_HALF_M, spot.to_m + REPORT_HALF_M
        line = cut(coords, max(a, 0.0), b)
        if line:
            out.append({"shape": encode(line), "factor": factor})
    return out


def _time_s(trip: dict) -> float:
    return float((trip.get("summary") or {}).get("time", 0.0))


def reroute(trip: dict, level: str | None, reports: Sequence, ask, read) -> tuple[dict, dict]:
    """The route asked again with its ice spots dearer, taken where its time and its ice price
    together are less. `ask(lines)`: the router's trip for the plan's request with those
    lines, raising `RouterRefused` and the like; `read(trip)`: its (profile, coords).
    Returns the route to ride and what happened, for the log."""
    from . import routing

    scale = ice_spots.scale(level)
    factor = FACTORS.get(level or "", 0.0)
    if not scale or factor <= 1:
        return trip, {"asked": False}
    profile, coords = read(trip)
    found = spots(profile, coords, reports)
    from .dedodge import encode_polyline6

    asked = lines(coords, found, factor, encode_polyline6)
    if not asked:
        return trip, {"asked": False, "spots": len(found)}
    info: dict = {"asked": True, "lines": len(asked), "taken": False}
    candidate = None
    # A line the router could not follow refuses the whole request: asked once more with the
    # first half of them (the reports and the longest descents), then the route stays.
    for attempt in (asked, asked[: len(asked) // 2]):
        if not attempt:
            break
        try:
            candidate = ask(attempt)
            info.pop("refused", None)
            break
        except routing.RouterRefused as refused:
            info["refused"] = refused.code
        except (routing.DeadlineExceeded, routing.RouterUnavailable):
            info["refused"] = "time"
            break
    if candidate is None:
        return trip, info
    if not (candidate or {}).get("legs") or len(candidate["legs"]) != len(trip.get("legs") or []):
        return trip, info
    was = _time_s(trip) + price_s(found, scale)
    now_found = spots(*read(candidate), reports)
    now = _time_s(candidate) + price_s(now_found, scale)
    info["saved_s"] = round(was - now)
    if now < was - routing.HILLS_EPS_S:
        info["taken"] = True
        return candidate, info
    return trip, info
