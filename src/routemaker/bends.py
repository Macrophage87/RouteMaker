"""Bends too tight to ride at speed (Stephen, 2027-01-01: "Windy isn't nessisarily the issue its
turning so sharply thst you can't go at speed").

A rider takes a bend no faster than its radius and a comfortable lean allow, so a tight one is
braked for and ridden out of. This is the time that loses against riding the same line straight,
read off the route's own line: a sweeping curve loses nothing, however much it winds
(`routemaker.winding` measures that). Turns at junctions are priced elsewhere
(`core.refine.weigh_turns`), by the same lean, braking and pick-up.

Map lines are a few points joined by straights. To keep a curve drawn with few points from
reading as a corner, a vertex is given the widest arc that fits it (`radius_m`), and wobbles
under SIMPLIFY_M are smoothed away first. Checked 2027-01-01 on OpenStreetMap's lines around DC at
16 mph: Capital Crescent Trail 0 seconds a mile, Beach Drive 0, Rock Creek Trail 2.9, Sligo Creek
Trail 4.4, Cabin John Trail 35.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence

Plane = Sequence[tuple[float, float]]

# The comfortable lean, and how hard a rider brakes and picks up again. The lean is our default,
# not measured; braking and pick-up are the junction model's (`junction_delay.YIELD_DELAY_S`).
LEAN_TAN = math.tan(math.radians(15.0))
GRAVITY_MS2 = 9.81
BRAKE_MS2 = 1.5
SPEED_UP_MS2 = 0.8
# How far a point may sit off the line through its neighbors and be a wobble of the drawing (m).
# About half a trail's width. Our default, not measured.
SIMPLIFY_M = 1.0
# How far inside a drawn corner its arc may cut (m), or a right angle between two long straights
# would read as a sweeping curve. On the lines above 2, 3 and 5 m read alike. Our default.
CUT_M = 3.0
# No bend is read tighter than this (m): a fold in the line is a mapping slip or a U-turn.
MIN_RADIUS_M = 1.0


def corner_ms(radius_m: float) -> float:
    """The speed a bend of this radius is ridden at."""
    return math.sqrt(GRAVITY_MS2 * radius_m * LEAN_TAN)


def slowing_s(corner: float, in_ms: float | None, out_ms: float | None) -> float:
    """The seconds lost braking from `in_ms` to `corner` and speeding up again to `out_ms`,
    against riding on (0 for a speed not known, or no faster than the corner's)."""
    lost = 0.0
    if in_ms and in_ms > corner:
        lost += (in_ms - corner) ** 2 / (2.0 * BRAKE_MS2 * in_ms)
    if out_ms and out_ms > corner:
        lost += (out_ms - corner) ** 2 / (2.0 * SPEED_UP_MS2 * out_ms)
    return lost


def simplify(points: Plane, first: int, last: int, tolerance_m: float = SIMPLIFY_M) -> list[int]:
    """The indices of `points[first..last]` kept, both ends included, so that none dropped is
    over `tolerance_m` from the line (Douglas and Peucker's way, with a stack: a long trail's
    line is thousands of points)."""
    kept = {first, last}
    stack = [(first, last)]
    limit = tolerance_m * tolerance_m
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        (ax, ay), (bx, by) = points[i], points[j]
        dx, dy = bx - ax, by - ay
        span = dx * dx + dy * dy
        worst, at = limit, -1
        for k in range(i + 1, j):
            px, py = points[k][0] - ax, points[k][1] - ay
            if span > 0:
                share = min(1.0, max(0.0, (px * dx + py * dy) / span))
                px, py = px - share * dx, py - share * dy
            off = px * px + py * py
            if off > worst:
                worst, at = off, k
        if at >= 0:
            kept.add(at)
            stack += [(i, at), (at, j)]
    return sorted(kept)


def radius_m(before: tuple, here: tuple, after: tuple) -> float:
    """The widest arc the two straights meeting at `here` hold, half of each left for the
    bends beside it, that cuts no more than CUT_M inside the corner; infinite where the line
    runs straight on."""
    one, two = math.dist(before, here), math.dist(here, after)
    if one <= 0 or two <= 0:
        return math.inf
    turn = math.atan2(after[1] - here[1], after[0] - here[0]) - math.atan2(
        here[1] - before[1], here[0] - before[0]
    )
    turn = abs((turn + math.pi) % (2 * math.pi) - math.pi)
    if turn < 1e-6:
        return math.inf
    half = min(turn, 3.14) / 2
    return max(
        MIN_RADIUS_M, min(min(one, two) / 2 / math.tan(half), CUT_M / (1 / math.cos(half) - 1))
    )


def lost_s(points: Plane, corners: dict[int, float], speed_ms: float) -> float:
    """The seconds the line loses at `speed_ms` against riding it with no bend: `corners` are
    the speeds held at some of its points (by index), each braked for as late and ridden out of
    as soon as it can be, so bends close together are not each charged a full pick-up."""
    held = {i: v for i, v in corners.items() if v < speed_ms}
    if not held or speed_ms <= 0:
        return 0.0
    speeds = [held.get(i, speed_ms) for i in range(len(points))]
    steps = [math.dist(a, b) for a, b in zip(points, points[1:], strict=False)]
    for i, step in enumerate(steps):
        speeds[i + 1] = min(speeds[i + 1], math.sqrt(speeds[i] ** 2 + 2 * SPEED_UP_MS2 * step))
    for i in range(len(steps) - 1, -1, -1):
        speeds[i] = min(speeds[i], math.sqrt(speeds[i + 1] ** 2 + 2 * BRAKE_MS2 * steps[i]))
    total = 0.0
    for step, a, b in zip(steps, speeds, speeds[1:], strict=False):
        if a >= speed_ms and b >= speed_ms:
            continue
        gain, brake = 2 * SPEED_UP_MS2, 2 * BRAKE_MS2
        # The fastest it gets in between, where the step is too short to reach full speed.
        top = math.sqrt((gain * brake * step + brake * a * a + gain * b * b) / (gain + brake))
        if top >= speed_ms:
            total += slowing_s(b, speed_ms, None) + slowing_s(a, None, speed_ms)
        else:
            top = max(top, a, b)
            total += max(0.0, (top - a) / SPEED_UP_MS2 + (top - b) / BRAKE_MS2 - step / speed_ms)
    return total


def corners(points: Plane, kept: Sequence[int], skip: Collection[int] = ()) -> dict[int, float]:
    """The speed each bend is ridden at, by its place in `kept` (`simplify`'s), but for those
    in `skip`."""
    found = {}
    for at in range(1, len(kept) - 1):
        if at in skip:
            continue
        radius = radius_m(points[kept[at - 1]], points[kept[at]], points[kept[at + 1]])
        if radius < math.inf:
            found[at] = corner_ms(radius)
    return found
