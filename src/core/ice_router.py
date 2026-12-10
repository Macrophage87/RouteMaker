"""The lines a plan for ice sends the router, to price its steep descents itself.

The owner, 2026-12-06: "Why wouldn't we just put the penalties in with all formats?" The calm
search looks for a way round a plan's ice spots by excluding a few points a round
(`refine._ice_rounds`). On a plan it does not read (a long ride, a span past its
limit; `routing.ICE_ROUTER_LIMITS`) the router is first asked once with every steep descent
and reported spot of the route made dearer (Valhalla's `linear_cost_factors`), and the
answer is read and judged as any candidate is (`refine._ice_router`, `refine.refine_ice`).

Measured on the owner's PC, 2026-12-06, Valhalla 3.9.1, bicycle costing, the standard and
weekend routers: the key is read at the request's top level only; a factor of 2 moved a route
partly off a 492 m line and 5 or more wholly; ten lines cost no measurable time; a line that
is not on the network refuses the whole request (400, error 233), so every line here is cut
from the route's own shape and a refusal keeps the route as it was.

Bridges are not sent: a line dears only the way it follows, and the router then crosses the
same bridge by its other side (measured on Key Bridge). A bridge is priced where the
candidates are read (`refine.Analysis.ice_m`), on every plan for ice.

A line carries a shape and a factor and nothing else: Valhalla 3.8.0 and later also read
`ignore_access_restrictions` there, which would lift a closure, and RouteMaker never sends it
(`tests/test_valhalla_config.py`).

FACTOR_PER_SCALE, MAX_LINES and REPORT_HALF_M are our defaults, unmeasured.
"""

from __future__ import annotations

from collections.abc import Sequence

from routemaker import ice_spots
from routemaker.geo import Point, haversine

# How much dearer the router rides a line, for each unit of the plan's ice weight (`factor`).
FACTOR_PER_SCALE = 2.0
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


def factor(scale: float) -> float:
    """How much dearer the router rides a line, by the plan's ice weight (`ice_spots.scale`):
    1.5 on a reduced plan where ice is only possible (slight), 2 possible, 3 likely, 5
    expected; 1 (nothing) with no ice."""
    return 1.0 + FACTOR_PER_SCALE * scale if scale > 0 else 1.0


# A stretch of an answer this close to a line sent is riding it, metres (a parallel way is
# farther off than this).
ON_LINE_M = 5.0


def ridden_m(coords: Sequence[Sequence[float]], sent: Sequence[Sequence[Sequence[float]]]) -> float:
    """The metres of a (lon, lat) line that ride the lines sent (each a (lon, lat) line): each
    step whose middle lies within ON_LINE_M of one."""
    from routemaker import winter_reports

    # Each line's box, a little past it, so a step far from every line is passed over at once
    # (a long ride's shape has thousands of steps).
    pad = ON_LINE_M / 100_000.0
    boxes = [
        (
            line,
            min(p[0] for p in line) - pad * 1.5,
            min(p[1] for p in line) - pad,
            max(p[0] for p in line) + pad * 1.5,
            max(p[1] for p in line) + pad,
        )
        for line in sent
        if len(line) >= 2
    ]
    total = 0.0
    for a, b in zip(coords, coords[1:], strict=False):
        x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if any(
            w <= x <= e and s <= y <= n and winter_reports.along(line, x, y)[0] <= ON_LINE_M
            for line, w, s, e, n in boxes
        ):
            total += haversine(Point(a[0], a[1]), Point(b[0], b[1]))
    return total


def without_factors(
    trip: dict, sent: Sequence[Sequence[Sequence[float]]], factor: float, cost_per_m: float
) -> dict:
    """The trip with the router's cost less what the lines' factor added (review, 2026-12-06:
    an answer that still rides part of a line paid the factor in the router's cost and the
    ice price again in `refine.Analysis.ice_m`): the metres it rides on the lines, at the
    route's own cost a metre, times `factor - 1`. An estimate: the router does not say an
    edge's cost."""
    from . import routing

    coords = [p for leg in trip.get("legs") or [] for p in routing.decode_polyline6(leg["shape"])]
    extra = (factor - 1.0) * ridden_m(coords, sent) * cost_per_m
    summary = dict(trip.get("summary") or {})
    if extra <= 0 or "cost" not in summary:
        return trip
    cost = float(summary["cost"])
    summary["cost"] = min(cost, max(cost - extra, float(summary.get("time") or 0.0)))
    return {**trip, "summary": summary}


def lines(coords: Sequence, found: Sequence, factor: float, encode) -> list[dict]:
    """The `linear_cost_factors` for a route's spots: each cut from the route's own shape, a
    current report first, then the longest."""
    ranked = sorted(
        (s for s in found if s.kind in (ice_spots.DESCENT, ice_spots.REPORT)),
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
