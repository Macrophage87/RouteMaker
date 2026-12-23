"""Whole-map data kept small in memory and looked up by place.

The api keeps five data sets whole (closed sites, barriers, climbs, intervals, Reach's places),
loaded once in gunicorn's master and shared by its workers (config.gunicorn_conf). A coordinate
pair as Python objects is 112 bytes, and a worker that only reads an object writes its reference
count, which copies the page. So:

- `Line`: a line's points in one array, 16 bytes each, read as (lon, lat) pairs as before.
- `Rows`: a file's rows in its order, with the squares each touches (`Cells`), so a lookup reads
  only the rows near it and leaves the other rows' pages shared.

`near` and `by_id` also take a plain sequence, which they read whole. A lookup by box may give rows
just outside it; the caller's own test decides, as it did when it read every row.
"""

from __future__ import annotations

import json
import math
from array import array
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from zlib import crc32

from .geo import EARTH_RADIUS_M

Box = tuple[float, float, float, float]  # west, south, east, north
WORLD: Box = (-180.0, -90.0, 180.0, 90.0)

# Degrees added round a box looked up (about 0.1 mm), so a row the caller's own test takes at the
# last bit of rounding is never missed.
_SLACK = 1e-9
# From a square's key to the next column's; one square up is 1.
_COLUMN = 1 << 32
_NONE = array("i")


class Line(Sequence):
    """A line's (lon, lat) points: a tuple of pairs in all but memory. A ValueError where one is
    not finite, so its row is left out rather than the whole file."""

    __slots__ = ("_xy",)

    def __init__(self, points: Iterable[Sequence[float]]) -> None:
        self._xy: array = (
            points._xy
            if isinstance(points, Line)
            else array("d", [float(v) for x, y in points for v in (x, y)])
        )
        if not math.isfinite(sum(self._xy)):
            raise ValueError("a line's point is not finite")

    def __len__(self) -> int:
        return len(self._xy) // 2

    def __iter__(self) -> Iterator[tuple[float, float]]:
        values = iter(self._xy)
        return zip(values, values, strict=True)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return tuple(self)[i]
        n = len(self)
        if i < 0:
            i += n
        if not 0 <= i < n:
            raise IndexError("line index out of range")
        return self._xy[2 * i], self._xy[2 * i + 1]

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Line):
            return self._xy == other._xy
        return tuple(self) == other if isinstance(other, tuple) else NotImplemented

    def __hash__(self) -> int:
        return hash(tuple(self))

    def __repr__(self) -> str:
        return f"Line({tuple(self)!r})"

    @property
    def box(self) -> Box:
        xs, ys = self._xy[::2], self._xy[1::2]
        return min(xs), min(ys), max(xs), max(ys)


class _Lookup:
    """Row numbers by a whole-number key: two arrays sorted by key, rows of one key in order."""

    __slots__ = ("_keys", "_rows")

    def __init__(self, keys: array, rows: Iterable[int]) -> None:
        rows = array("i", rows)
        order = sorted(range(len(keys)), key=keys.__getitem__)
        self._keys = array("q", (keys[i] for i in order))
        self._rows = array("i", (rows[i] for i in order))

    def between(self, low: int, high: int) -> array:
        keys = self._keys
        start = bisect_left(keys, low)
        if start == len(keys) or keys[start] > high:
            return _NONE
        return self._rows[start : bisect_right(keys, high, start)]


class Cells:
    """The rows touching each square of a grid `size` degrees wide."""

    __slots__ = ("_found", "size")

    def __init__(self, size: float, boxes: Iterable[Box]) -> None:
        self.size = size
        keys, rows = array("q"), array("i")
        for row, (west, south, east, north) in enumerate(boxes):
            for x in range(math.floor(west / size), math.floor(east / size) + 1):
                for y in range(math.floor(south / size), math.floor(north / size) + 1):
                    keys.append(x * _COLUMN + y)
                    rows.append(row)
        self._found = _Lookup(keys, rows)

    def around(self, lon: float, lat: float) -> list[int]:
        """The rows of a point's square and the eight about it: by column, then up it."""
        middle = math.floor(lon / self.size) * _COLUMN + math.floor(lat / self.size)
        between, out = self._found.between, []
        for key in (middle - _COLUMN, middle, middle + _COLUMN):
            out += between(key - 1, key + 1)
        return out

    def touching(self, box: Box) -> set[int]:
        west, south, east, north = box
        low = math.floor((south - _SLACK) / self.size)
        high = math.floor((north + _SLACK) / self.size)
        out: set[int] = set()
        for x in range(
            math.floor((west - _SLACK) / self.size), math.floor((east + _SLACK) / self.size) + 1
        ):
            out.update(self._found.between(x * _COLUMN + low, x * _COLUMN + high))
        return out


class Rows(Sequence):
    """A file's rows, in its order, with a lookup by box and, where `ids` are given, by id."""

    __slots__ = ("_cells", "_ids", "_items")

    # Degrees: about 7 miles (11 km), under the reach of most lookups by box.
    CELL = 0.1

    def __init__(self, items: Sequence, boxes: Iterable[Box], ids: Iterable[str] = ()) -> None:
        self._items = items
        self._cells = Cells(self.CELL, boxes)
        keys = array("q", (crc32(i.encode()) for i in ids))
        self._ids = _Lookup(keys, range(len(keys)))

    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self) -> Iterator:
        return iter(self._items)

    def __getitem__(self, i):
        return self._items[i]

    def __eq__(self, other: object) -> bool:
        return tuple(self) == tuple(other) if isinstance(other, Rows | tuple) else NotImplemented

    __hash__ = None

    def near(self, *boxes: Box) -> list:
        """The rows touching every one of `boxes`, in the file's order."""
        return [self[i] for i in sorted(set.intersection(*map(self._cells.touching, boxes)))]

    def by_id(self, wanted: str):
        key = crc32(wanted.encode())
        rows = (self[i] for i in self._ids.between(key, key))
        return next((row for row in rows if row.id == wanted), None)


def near(rows: Iterable, *boxes: Box) -> Iterable:
    """The rows that may touch every one of `boxes`, in order: every row where not a `Rows`."""
    return rows.near(*boxes) if isinstance(rows, Rows) else rows


def by_id(rows: Iterable, wanted: str):
    """The first row of that id, or None."""
    if isinstance(rows, Rows):
        return rows.by_id(wanted)
    return next((row for row in rows if row.id == wanted), None)


def around(point: Sequence[float], metres: float) -> Box:
    """A box holding every place within `metres` of a point by `geo.haversine`; the whole world
    where it would reach a pole or the 180th meridian."""
    lon, lat = point[0], point[1]
    reach = max(0.0, metres) / EARTH_RADIUS_M * (1 + 1e-9)
    up = math.degrees(reach)
    if not (up < 90 and -90 < lat - up and lat + up < 90):
        return WORLD
    wide = math.degrees(math.asin(math.sin(reach) / math.cos(math.radians(lat))))
    if lon - wide < -180 or lon + wide > 180:
        return WORLD
    return lon - wide, lat - up, lon + wide, lat + up


def _packed(value):
    """GeoJSON coordinates with each list of pairs a `Line`; what is not one is left as it is."""
    if not (isinstance(value, list) and value and isinstance(value[0], list) and value[0]):
        return value
    if isinstance(value[0][0], list):
        return [_packed(part) for part in value]
    try:
        return Line(value)
    except (TypeError, ValueError):
        return value


def _pack(row: dict) -> dict:
    for key in ("line", "coordinates"):
        if key in row:
            row[key] = _packed(row[key])
    return row


def read_json(path: Path):
    """A JSON file, its lines packed as each row is read: the whole file is never held as Python
    numbers."""
    return json.loads(path.read_bytes(), object_hook=_pack)
