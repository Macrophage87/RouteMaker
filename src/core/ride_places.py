"""Where the bikeshare and transit ride types make sense, for the ride type lists to leave them out
elsewhere (the owner, 2026-12-23: "Hide options that wouldn't make sense like bikeshare where there
isn't one").

The answer is the same for everyone and rides on GET /api/coverage (`properties.ride_types`): the
device decides with it (frontend/src/lib/ridePlaces.ts), so where the rider is or starts is never
asked for here.

- `bikeshare`: the boxes of the bikeshare operator routing uses (`micromobility.ROUTING`), its
  `area`. A box, not its docks: the operator's license keeps its live feed out of anything handed
  on as data (docs/SOURCES.md, "Capital Bikeshare").
- `transit`: the squares, `STEP` degrees a side, within a bike ride of a stop the planner has:
  `transit.BIKE_TO_STATION_M` of a station, `transit.RIDE_TO_STOP_M` of a bus stop. Each kind is
  rows of squares as runs: {"1945": [-3853, 12]} is twelve squares from x -3853, y 1945 (a point's
  square is its degrees over `step`, rounded down).

The schedule is 9 MB of JSON and most of a worker's memory once `transit.load` has it, so a page's
first GET must not load it: only its systems and stops are read here, a stop at a time, once per
file and worker, and the squares alone are kept.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Iterable
from datetime import date
from functools import lru_cache
from pathlib import Path

from core import micromobility, transit

logger = logging.getLogger(__name__)

# Degrees a side: about 1.4 by 1.1 mi (2.2 by 1.7 km) at DC. Our default (unmeasured).
STEP = 0.02

Cell = tuple[int, int]
_SPACE = re.compile(r"[\s,:]*")


def cell(point) -> Cell:
    return math.floor(point[0] / STEP), math.floor(point[1] / STEP)


def _systems_and_stops(text: str) -> tuple[list[dict], list[tuple[Cell, int]], date, int]:
    """The schedule file's systems, its stops as (square, system), its first day and its days. The
    file is walked key by key (scripts/build_transit_schedule.py writes `patterns`, nearly all of
    it, last), so what follows the stops is never parsed."""
    decoder = json.JSONDecoder()
    found: dict = {}
    at = text.index("{") + 1
    while not {"systems", "start", "days"} <= found.keys() or "stops" not in found:
        at = _SPACE.match(text, at).end()
        key, at = decoder.raw_decode(text, at)
        at = _SPACE.match(text, at).end()
        if key != "stops":
            found[key], at = decoder.raw_decode(text, at)
            continue
        stops: list[tuple[Cell, int]] = []
        at = _SPACE.match(text, at + 1).end()
        while text[at] != "]":
            stop, at = decoder.raw_decode(text, at)
            stops.append((cell(stop["point"]), int(stop["system"])))
            at = _SPACE.match(text, at).end()
        found["stops"] = stops
        at += 1
    return (
        found["systems"],
        found["stops"],
        date.fromisoformat(found["start"]),
        int(found["days"]),
    )


@lru_cache(maxsize=1)
def _kinds(
    path: Path, _mtime: float
) -> tuple[list[tuple[bool, date | None, set[Cell]]], date, int]:
    """Each system of the file at `path`: whether it is a bus, its own last day, its stops'
    squares."""
    systems, stops, start, days = _systems_and_stops(path.read_text())
    out = [
        (
            s["mode"] == transit.BUS,
            date.fromisoformat(s["last_day"]) if s.get("last_day") else None,
            set(),
        )
        for s in systems
    ]
    for square, system in stops:
        out[system][2].add(square)
    return out, start, days


def _within(squares: Iterable[Cell], reach_m: float) -> set[Cell]:
    """The squares any part of which can be within `reach_m` of a stop in `squares`."""
    squares = set(squares)
    if not squares:
        return set()
    high = STEP * 111_320
    out: set[Cell] = set()
    offsets: dict[int, list[Cell]] = {}
    for x, y in squares:
        if y not in offsets:
            wide = high * math.cos(math.radians(y * STEP))
            tall_n, wide_n = math.ceil(reach_m / high), math.ceil(reach_m / wide)
            offsets[y] = [
                (dx, dy)
                for dx in range(-wide_n, wide_n + 1)
                for dy in range(-tall_n, tall_n + 1)
                # The gap between the two squares' nearest edges.
                if math.hypot(max(0, abs(dx) - 1) * wide, max(0, abs(dy) - 1) * high) <= reach_m
            ]
        out.update((x + dx, y + dy) for dx, dy in offsets[y])
    return out


def _rows(squares: set[Cell]) -> dict[str, list[int]]:
    rows: dict[str, list[int]] = {}
    last: dict[int, int] = {}
    for x, y in sorted(squares, key=lambda c: (c[1], c[0])):
        row = rows.setdefault(str(y), [])
        if last.get(y) == x - 1:
            row[-1] += 1
        else:
            row += [x, 1]
        last[y] = x
    return rows


@lru_cache(maxsize=1)
def _transit(path: Path, mtime: float | None, day: date) -> dict:
    """As `transit.load` plans on `day`: the systems whose timetables run then, and Metro always
    (its typical timetable where the file has none or does not reach the day)."""
    rail = {cell(row["point"]) for row in transit._typical_doc()["stations"]}
    bus: set[Cell] = set()
    if mtime is not None:
        systems, start, days = _kinds(path, mtime)
        if 0 <= (day - start).days < days:
            for is_bus, last_day, squares in systems:
                if last_day is None or last_day >= day:
                    (bus if is_bus else rail).update(squares)
    return {
        "step": STEP,
        "rail": _rows(_within(rail, transit.BIKE_TO_STATION_M)),
        "bus": _rows(_within(bus, transit.RIDE_TO_STOP_M)),
    }


def described(path: Path, day: date) -> dict:
    """`properties.ride_types`. A part that cannot be said is left out, and the lists then hide
    nothing for it: never a failure of the coverage answer."""
    out: dict = {}
    area = micromobility.ROUTING.area
    if area is not None:
        out["bikeshare"] = [list(area)]
    try:
        try:
            mtime = path.stat().st_mtime
        except FileNotFoundError:
            mtime = None
        out["transit"] = _transit(path, mtime, day)
    except Exception:  # noqa: BLE001 - a list of ride types must not fail the map's own area
        logger.warning("the transit schedule's stops could not be read", exc_info=True)
    return out
