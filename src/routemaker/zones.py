"""Which time zone a place keeps, and the zone a request's times are read in.

The map runs from Maine to the Gulf and into Central time (the Florida Panhandle west of the
Apalachicola River; then Kentucky, Indiana, Tennessee, Alabama and on west). A time about a place
is read on that place's own clock:

- `zone_at(lon, lat)`: Eastern or Central, by the line of 49 CFR 71.5 (`zone_line.json`, written
  by scripts/build_time_zone_line.py; the page's lib/zones.ts and the connector hold the same
  line, so all three agree). The line is within about 55 m (180 ft) of the county line, or of the
  waterway in Gulf County, Florida, plus 11 m of rounding: nearer than that a place may be read on
  the other side. In the middle of the Great Lakes it is the state line.
- `here()`: the zone times with no place of their own are read in. A plan sets it to its start's
  (`at`), and a closure's words to the closure's; anywhere else it is Eastern, the service's own.

Two zones are enough so far: Indiana's and Kentucky's own IANA names have kept New York's or
Chicago's rules since 2007. Mountain time starts at `MOUNTAIN_FROM_LON`, where this table ends: a
map area west of it needs that line too (tests/test_zones.py fails until it has it). A place that
keeps the other zone's time by custom (Phenix City, Alabama) is read as the rule has it.
"""

from __future__ import annotations

import contextvars
import json
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")
CENTRAL = ZoneInfo("America/Chicago")
# As riders write them: the same letters in summer and winter.
LETTERS = {EASTERN.key: "ET", CENTRAL.key: "CT"}

# The easternmost Mountain time in 49 CFR 71.7 is in North and South Dakota, past this.
MOUNTAIN_FROM_LON = -100.0

LINE_FILE = Path(__file__).with_name("zone_line.json")
LINE_SCALE = 10_000


def _decoded(text: str) -> list[tuple[int, int]]:
    """Google's polyline encoding, latitude first, as [(x, y), ...] in `LINE_SCALE` parts."""
    points, at, step, shift, pair = [], [0, 0], 0, 0, 0
    for char in text:
        byte = ord(char) - 63
        step |= (byte & 0x1F) << shift
        shift += 5
        if byte < 0x20:
            at[pair] += ~(step >> 1) if step & 1 else step >> 1
            if pair:
                points.append((at[1], at[0]))
            pair, step, shift = 1 - pair, 0, 0
    return points


@lru_cache(maxsize=1)
def _line() -> tuple[tuple[tuple[float, float], ...], float, float]:
    """The line, north to south, and its westernmost and easternmost longitudes."""
    points = _decoded(json.loads(LINE_FILE.read_text())["line"])
    line = tuple((x / LINE_SCALE, y / LINE_SCALE) for x, y in points)
    return line, min(p[0] for p in line), max(p[0] for p in line)


@lru_cache(maxsize=4096)
def zone_at(lon: float, lat: float) -> ZoneInfo:
    """The time zone the place keeps (the module's notes say how near the line it is right)."""
    line, west_end, east_end = _line()
    if lon > east_end:
        return EASTERN
    if lon < west_end:
        return CENTRAL
    # Past the line's ends (Canada, the Gulf) it runs on due north and south.
    lat = min(max(lat, line[-1][1] + 1e-9), line[0][1] - 1e-9)
    west = False
    for (x1, y1), (x2, y2) in zip(line, line[1:], strict=False):
        if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
            west = not west
    return CENTRAL if west else EASTERN


def zone_of(points: Iterable[Sequence[float]] | None) -> ZoneInfo:
    """The zone of a line's or a plan's first point; `here()` with none."""
    first = next(iter(points or ()), None)
    return here() if first is None else zone_at(float(first[0]), float(first[1]))


def letters(zone: ZoneInfo) -> str:
    return LETTERS[zone.key]


_here: contextvars.ContextVar[ZoneInfo] = contextvars.ContextVar("time_zone", default=EASTERN)
_named: contextvars.ContextVar[bool] = contextvars.ContextVar("time_zone_named", default=False)


def here() -> ZoneInfo:
    """The zone times with no place of their own are read in (the module's notes)."""
    return _here.get()


def suffix() -> str:
    """ " CT" or " ET" after a clock time the server writes: on a trip across the line, and for any
    Central place (the server does not know the device's own zone, and most of the map is Eastern);
    "" otherwise, so an Eastern trip's words are as they were."""
    return f" {letters(here())}" if _named.get() or here() is not EASTERN else ""


def in_hand() -> tuple[ZoneInfo, ...]:
    """The zones whose days an answer's words ("today", "tomorrow") may be counted in."""
    return (EASTERN, CENTRAL) if _named.get() else (here(),)


@contextmanager
def at(zone: ZoneInfo, named: bool = False) -> Iterator[None]:
    """Read times in `zone` while the block runs, in the threads it starts too (`core.parallel`),
    naming it (`suffix`) where asked."""
    tokens = _here.set(zone), _named.set(named)
    try:
        yield
    finally:
        _named.reset(tokens[1])
        _here.reset(tokens[0])


def for_trip(points: Sequence[Sequence[float]] | None):
    """`at` the zone of a trip's start, its times named where its points are not all in one."""
    found = {zone_at(float(p[0]), float(p[1])) for p in points or ()}
    return at(zone_of(points), named=len(found) > 1)


def for_place(line: Sequence[Sequence[float]] | None):
    """`at` the zone of a place along the trip in hand (a closure's line)."""
    zone = zone_of(line)
    return at(zone, named=_named.get() or zone != here())
