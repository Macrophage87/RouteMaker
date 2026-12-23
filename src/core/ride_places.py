"""Where the bikeshare and transit ride types make sense, for the ride type lists to leave them out
elsewhere (the owner, 2026-12-23: "Hide options that wouldn't make sense like bikeshare where there
isn't one").

The answer is the same for everyone and rides on GET /api/coverage (`properties.ride_types`): the
device decides with it (frontend/src/lib/ridePlaces.ts), so where the rider is or starts is never
asked for here.

- `bikeshare`: the boxes of the bikeshare operator routing uses (`micromobility.ROUTING`), its
  `area`. A box, not its docks: the operator's license keeps its live feed out of anything handed
  on as data (docs/SOURCES.md, "Capital Bikeshare").
- `transit`: the squares, `STEP` degrees a side, near enough to a stop the planner has: `rail` and
  `bus` by bike (`BIKE_REACH_M` of a station, `transit.RIDE_TO_STOP_M` of a bus stop), `walk` to
  either on foot (`transit.WALK_TO_STATION_M`, `transit.WALK_TO_STOP_M`). Each is rows of
  squares as runs: {"1945": [-3853, 12]} is twelve squares from x -3853, y 1945 (a point's square
  is its degrees over `step`, rounded down).

The schedule is 9 MB of JSON and most of a worker's memory once `transit.load` has it, so a page's
first GET must not load it: only its systems and stops are read here, a stop at a time, once per
copy of the schedule and worker, and the squares alone are kept.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import NamedTuple

from core import micromobility, transit

logger = logging.getLogger(__name__)

# Degrees a side: about 1.4 by 1.1 mi (2.2 by 1.7 km) at DC. Our default (unmeasured).
STEP = 0.02
# With your own bike the planner tries stations up to a third of the trip away and never less than
# `transit.BIKE_TO_STATION_M` (`transit.station_reach_m`). Where the trip ends is not known here, so
# this covers trips up to 30 mi. Our default (unmeasured).
BIKE_REACH_M = 2 * transit.BIKE_TO_STATION_M

Cell = tuple[int, int]
_SPACE = re.compile(r"[\s,:]*")


def cell(point) -> Cell:
    return math.floor(point[0] / STEP), math.floor(point[1] / STEP)


def _systems_and_stops(text: str) -> tuple[list[dict], list[tuple[Cell, int]], date, int]:
    """The schedule's systems, its stops as (square, system), its first day and its days. It
    is walked key by key (scripts/build_transit_schedule.py writes `patterns`, nearly all of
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


class _Read(NamedTuple):
    systems: list[dict]
    squares: list[set[Cell]]  # each system's stops', in the order of `systems`
    start: date
    days: int


_kept: tuple[tuple, _Read] | None = None
_broken: set[tuple] = set()


def _read(path: Path) -> tuple[tuple, _Read] | None:
    """The copy of the schedule `transit.load` plans on (the file at `path` or the one the worker
    stored, the later built first), with its key; None where there is none. Raises where there are
    some and none can be read."""
    global _kept
    keys = transit._copies(path)
    for key in keys:
        if _kept is not None and _kept[0] == key:
            return _kept
        if key in _broken:
            continue
        try:
            key, body = transit._body(path, key)
            systems, stops, start, days = _systems_and_stops(body.decode())
            squares: list[set[Cell]] = [set() for _ in systems]
            for square, system in stops:
                squares[system].add(square)
        except OSError:  # not read this time; the next request tries again
            continue
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            _broken.add(key)
            logger.warning("the %s transit schedule's stops could not be read", key[0])
            continue
        _kept = (key, _Read(systems, squares, start, days))
        return _kept
    if keys:
        raise transit.Unavailable("no copy of the transit schedule could be read")
    return None


def _in_force(systems: list[dict], day: date) -> list[int]:
    """The systems (by index) whose timetables run on `day`, as `transit.load` picks them: of an
    agency's, the last that has started, unless it has ended."""

    def on(system: dict, key: str) -> date | None:
        return date.fromisoformat(system[key]) if system.get(key) else None

    latest: dict[str, int] = {}
    for i, system in enumerate(systems):
        if (on(system, "first_day") or day) <= day:
            latest[system["id"]] = i
    return [i for i in latest.values() if (on(systems[i], "last_day") or day) >= day]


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


_answer: tuple[tuple, dict] | None = None


def _transit(path: Path, day: date) -> dict:
    """As `transit.load` plans on `day`: the systems whose timetables run then, and Metro always
    (its typical timetable where the schedule has none or does not reach the day)."""
    global _answer
    found = _read(path)
    asked = (found and found[0], day)
    if _answer is not None and _answer[0] == asked:
        return _answer[1]
    rail = {cell(row["point"]) for row in transit._typical_doc()["stations"]}
    bus: set[Cell] = set()
    if found is not None:
        read = found[1]
        if 0 <= (day - read.start).days < read.days:
            for i in _in_force(read.systems, day):
                (bus if read.systems[i]["mode"] == transit.BUS else rail).update(read.squares[i])
    out = {
        "step": STEP,
        "rail": _rows(_within(rail, BIKE_REACH_M)),
        "bus": _rows(_within(bus, transit.RIDE_TO_STOP_M)),
        "walk": _rows(
            _within(rail, transit.WALK_TO_STATION_M) | _within(bus, transit.WALK_TO_STOP_M)
        ),
    }
    _answer = (asked, out)
    return out


def described(path: Path, day: date) -> dict:
    """`properties.ride_types`. A part that cannot be said is left out, and the lists then hide
    nothing for it: never a failure of the coverage answer."""
    out: dict = {}
    area = micromobility.ROUTING.area
    if area is not None:
        out["bikeshare"] = [list(area)]
    try:
        out["transit"] = _transit(path, day)
    except Exception:  # noqa: BLE001 - a list of ride types must not fail the map's own area
        logger.warning("the transit schedule's stops could not be read", exc_info=True)
    return out
