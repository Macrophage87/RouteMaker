"""Riders' reports of snow and ice, and what they add to a route planned for it.

The owner, 2026-12-06: "put a winter weather reporting tool on the route, current and historic
data should be factored in", on a scale he wrote the same day:

    0  No snow or ice ("0 is only to correct another report")
    1  Some snow or ice visible on route, but easily avoidable with limited need to manuver
    2  snow or ice present and focus/maneuvering required
    3  Not rideable without specific winter equipment (studs/spikes/fat tires)
    4  passable only with a hike-a-bike
    5  impassable

A report keeps its spot, its day and its level: never the time of day, never who sent it (the
privacy rule for riders' reports). A 0 clears the reports near it; they stay in the table as
history, marked with the day they were cleared.

Current data: a report passed on a route planned for ice costs seconds of flat riding by its
level, at most SINGLE_MAX_S until a second report agrees, halving each day ("shown by
staleness", the owner, 2026-10-29: it fades, with no hard end). Historic data: a spot
reported on earlier days, cleared or faded since, has iced before and will again, so it is
priced a little whenever the plan is for ice, by the days it was reported on and the weight
of how likely the ice is (`ice_spots.scale`).

EVERY NUMBER HERE IS OUR DEFAULT, UNMEASURED. Pure rules: no database, no clock.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

LEVELS = (1, 2, 3, 4, 5)
CLEAR = 0

# Seconds of flat riding a report passed costs on its own day, by level: half a minute for ice
# easily ridden round, two minutes where it takes care, then what walking it or turning back costs.
LEVEL_S = {1: 30.0, 2: 120.0, 3: 600.0, 4: 1800.0, 5: 3600.0}
# What one report alone may add, seconds (the owner, 2026-12-06, on the review's card "How
# should one rider's report weigh on everyone's routes?": "Cap what one report adds"). A spot
# counts in full once a second report within SPOT_M agrees, made within AGREE_DAYS of it: a
# lone true report still helps, a lone false one cannot wall off a road.
SINGLE_MAX_S = 120.0
AGREE_DAYS = 1
# A report counts half as much each day it ages.
HALF_LIFE_DAYS = 1.0
# Past this it is history only.
CURRENT_DAYS = 7
# History: reports from the last two winters, by the distinct days a spot was reported on.
MEMORY_DAYS = 730
MEMORY_S_PER_DAY = 30.0
MEMORY_MAX_DAYS = 4
# Reports this close are one spot (history), and a report this close to the line is on the route.
SPOT_M = 50.0
NEAR_M = 40.0
# A 0 clears the reports within this of it, metres (about 330 ft).
CLEAR_M = 100.0
# The page's winter level from fresh reports alone (today's or yesterday's on the route): a
# level 2 or worse reads "likely", a level 1 "possible".
FRESH_DAYS = 1


@dataclass(frozen=True)
class Report:
    lon: float
    lat: float
    level: int
    age_days: int
    cleared: bool = False
    # Cleared on the day it was made: a correction.
    corrected: bool = False


@dataclass(frozen=True)
class Priced:
    """A spot's price on a plan for ice: seconds of flat riding, and for a current report its
    level and age (None: history only)."""

    lon: float
    lat: float
    seconds: float
    level: int | None = None
    days_ago: int | None = None


def current(report: Report) -> bool:
    return not report.cleared and 0 <= report.age_days <= CURRENT_DAYS


def fresh_s(level: int, age_days: int) -> float:
    """What a current report costs a route that passes it."""
    return LEVEL_S.get(level, 0.0) * 0.5 ** (max(age_days, 0) / HALF_LIFE_DAYS)


def memory_s(days: int) -> float:
    """What a spot reported on `days` earlier days costs, before the ice weight."""
    return MEMORY_S_PER_DAY * min(max(days, 0), MEMORY_MAX_DAYS)


def _metres(a_lon: float, a_lat: float, b_lon: float, b_lat: float) -> float:
    x = math.radians(b_lon - a_lon) * math.cos(math.radians((a_lat + b_lat) / 2))
    y = math.radians(b_lat - a_lat)
    return 6_371_000.0 * math.hypot(x, y)


def agreed(report: Report, live: Sequence[Report]) -> bool:
    """Whether another current report within SPOT_M, made within AGREE_DAYS of it, agrees
    that there is snow or ice there (`SINGLE_MAX_S`)."""
    return any(
        other is not report
        and abs(other.age_days - report.age_days) <= AGREE_DAYS
        and _metres(report.lon, report.lat, other.lon, other.lat) <= SPOT_M
        for other in live
    )


def weigh(reports: Sequence[Report], ice_scale: float) -> list[Priced]:
    """The reports as priced spots. Current reports each by level and age; one spot's worst
    stands for the others within SPOT_M of it. History by spot: the distinct earlier days."""
    out: list[Priced] = []
    live = [r for r in reports if current(r)]
    # Each by its own price, capped where nothing agrees; the dearest first, which then stands
    # for the spot.
    each = sorted(
        (
            (
                fresh_s(r.level, r.age_days)
                if agreed(r, live)
                else min(fresh_s(r.level, r.age_days), SINGLE_MAX_S),
                r,
            )
            for r in live
        ),
        key=lambda pair: (-pair[0], -pair[1].level),
    )
    for seconds, r in each:
        if any(_metres(r.lon, r.lat, p.lon, p.lat) <= SPOT_M for p in out):
            continue
        out.append(Priced(r.lon, r.lat, seconds, r.level, r.age_days))
    # A report cleared the day it was made was a correction ("0 is only to correct another
    # report"), not ice that came and went: no history.
    past = [
        r for r in reports if not current(r) and 0 <= r.age_days <= MEMORY_DAYS and not r.corrected
    ]
    spots: list[tuple[float, float, set[int]]] = []
    for r in past:
        for lon, lat, days in spots:
            if _metres(r.lon, r.lat, lon, lat) <= SPOT_M:
                days.add(r.age_days)
                break
        else:
            spots.append((r.lon, r.lat, {r.age_days}))
    for lon, lat, days in spots:
        seconds = memory_s(len(days)) * ice_scale
        if seconds > 0:
            out.append(Priced(lon, lat, seconds))
    return out


def along(coords: Sequence[Sequence[float]], lon: float, lat: float) -> tuple[float, float]:
    """How far a point is from a line of (lon, lat), metres, and how far along the line its
    nearest point is. (inf, 0) for a line with fewer than two points."""
    best, at, run = math.inf, 0.0, 0.0
    k = math.cos(math.radians(lat))
    px, py = lon * k, lat
    for a, b in zip(coords, coords[1:], strict=False):
        ax, ay, bx, by = a[0] * k, a[1], b[0] * k, b[1]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy) * 111_195.0
        t = (
            0.0
            if dx == dy == 0
            else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
        )
        d = math.hypot(px - (ax + t * dx), py - (ay + t * dy)) * 111_195.0
        if d < best:
            best, at = d, run + t * length
        run += length
    return best, at


# The grid `on_route` sorts spots by before measuring: 0.001 of a degree, about 110 m north to
# south and 85 m east to west here, each more than NEAR_M.
_CELL = 0.001


def on_route(
    coords: Sequence[Sequence[float]], priced: Sequence[Priced]
) -> list[tuple[float, Priced]]:
    """The priced spots a line passes within NEAR_M, each with its metres along, in riding order."""
    found = []
    if len(coords) < 2:
        return found
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    pad = 0.001
    box = (min(lons) - pad, min(lats) - pad, max(lons) + pad, max(lats) + pad)
    inside = [p for p in priced if box[0] <= p.lon <= box[2] and box[1] <= p.lat <= box[3]]
    if not inside:
        return found
    # The line's own cells (about 110 m, each with its eight neighbours): a spot in none of
    # them is more than NEAR_M away and is never measured, so a city's worth of reports costs
    # a set lookup each, not a walk of the line (the review of PR #1543).
    cells = set()
    previous = None
    for lon, lat in ((c[0], c[1]) for c in coords):
        steps = 1
        if previous is not None:
            steps = max(1, int(max(abs(lon - previous[0]), abs(lat - previous[1])) / _CELL) + 1)
        for i in range(1, steps + 1):
            t = i / steps
            x = lon if previous is None else previous[0] + (lon - previous[0]) * t
            y = lat if previous is None else previous[1] + (lat - previous[1]) * t
            cx, cy = int(x // _CELL), int(y // _CELL)
            cells.update((cx + i2, cy + j2) for i2 in (-1, 0, 1) for j2 in (-1, 0, 1))
        previous = (lon, lat)
    for p in inside:
        if (int(p.lon // _CELL), int(p.lat // _CELL)) not in cells:
            continue
        d, at = along(coords, p.lon, p.lat)
        if d <= NEAR_M:
            found.append((at, p))
    return sorted(found, key=lambda f: f[0])


def level_from(found: Sequence[tuple[float, Priced]]) -> str | None:
    """The winter level fresh reports on a route read by themselves (`ice_spots.LEVELS`' names);
    None with none from today or yesterday."""
    fresh = [p.level for _at, p in found if p.level is not None and (p.days_ago or 0) <= FRESH_DAYS]
    if not fresh:
        return None
    return "likely" if max(fresh) >= 2 else "possible"
