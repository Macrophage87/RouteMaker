"""The transit timetable packed in one file, which every process of the api maps and shares.

Read as Python objects, the timetable was the most of each worker's memory: today's 36,827 stops
took about 200 MB a worker, five times as many about 1 GB. Packed, its rows stay in a file
(core.transit._packed makes it, once a container for each new timetable) that is mapped, not read:
the kernel keeps one copy of the pages in use, for all the workers, and may drop them. A worker
holds only the rows it was asked about last (`Rows`).

The file: each stop and pattern as one `marshal` row, then arrays of numbers over them (`Pack`):
where each row starts, the stops by square of the map and by GTFS id, and the patterns through
each stop. It is this container's own cache, never stored nor sent (`marshal` is only safe to
read, and only the same from one Python to the next, for that).

`View` is a pack with only some of its systems (the timetables in force that day), its rows
numbered as if the others were not there. Nothing is copied for it.

This module knows rows and numbers; what a stop or a pattern is, core.transit says. Standard
library only, as core.transit is.
"""

from __future__ import annotations

import marshal
import math
import mmap
import os
from array import array
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable, Iterator, Sequence
from functools import lru_cache
from pathlib import Path
from zlib import crc32

from routemaker.compact import Box

MAGIC = b"RMTT0001"
# From a square's key to the next column's, and from a system's stop ids to the next one's.
_COLUMN = 1 << 32

# A stop's marks, one byte.
RAIL, BOARDS, ALIGHTS, ON_MAP, PEAK, STREET = 1, 2, 4, 8, 16, 32

# The rows each `Rows` keeps made: about 1 KB a stop and 4 KB a pattern. Our defaults: a plan reads
# a few hundred patterns.
STOPS_KEPT = 4096
PATTERNS_KEPT = 1024

CELL = 0.01  # degrees: a square of the stops' grid


def square(point) -> tuple[int, int]:
    return (math.floor(point[0] / CELL), math.floor(point[1] / CELL))


class Scattered(ValueError):
    """A timetable whose rows are not together by system, as the build and the merge write them."""


class Writer:
    """Writes a pack at `path`: `stop` for each, then `pattern` for each, then `close`."""

    def __init__(self, path: Path, systems: int) -> None:
        self._file = path.open("wb")
        self._at = self._file.write(MAGIC)
        self._systems = systems
        self._sections: dict[str, tuple[str, int, int]] = {}
        # Where each system's stops and patterns start, and the end of the last one's.
        self._first: dict[str, list[int]] = {"stop": [0], "pattern": [0]}
        self._rows = {"stop": array("Q"), "pattern": array("Q")}
        self.flags = bytearray()
        self._xy = array("d")
        self._cells = array("q")
        self._ids, self._id_stops = array("q"), array("I")
        # Each pattern's stops one after another, and how many each has.
        self._called, self._lengths = array("I"), array("I")

    def _row(self, kind: str, system: int, row: tuple) -> None:
        first, starts = self._first[kind], self._rows[kind]
        if not len(first) - 1 <= system < self._systems:
            raise Scattered(f"a {kind} is not beside its system's others")
        first.extend([len(starts)] * (system + 1 - len(first)))
        starts.append(self._at)
        self._at += self._file.write(marshal.dumps(row))

    def stop(self, system: int, point, rail: bool, ids: Iterable[str], row: tuple) -> None:
        number = len(self._rows["stop"])
        x, y = square(point)
        self._row("stop", system, row)
        self.flags.append(RAIL if rail else 0)
        self._xy.extend(point)
        self._cells.append(x * _COLUMN + y)
        for one in ids:
            self._ids.append(system * _COLUMN + crc32(one.encode()))
            self._id_stops.append(number)

    def pattern(self, system: int, stops: Sequence[int], boards, alights, row: tuple) -> None:
        """`boards` and `alights`: whether riders get on, and off, at each place."""
        if not self._rows["pattern"]:
            self._end("stop")
        low, high = self._first["stop"][system : system + 2]
        if any(not low <= stop < high for stop in stops):
            raise Scattered("a pattern calls at another system's stop")
        self._row("pattern", system, row)
        for pos, stop in enumerate(stops):
            self.flags[stop] |= (BOARDS if boards(pos) else 0) | (ALIGHTS if alights(pos) else 0)
        self._called.extend(stops)
        self._lengths.append(len(stops))

    def _end(self, kind: str) -> None:
        first = self._first[kind]
        first.extend([len(self._rows[kind])] * (self._systems + 1 - len(first)))

    def _section(self, name: str, numbers: array) -> None:
        self._at += self._file.write(bytes(-self._at % 8))
        self._sections[name] = (numbers.typecode, self._at, len(numbers))
        self._at += self._file.write(numbers)

    def _by_key(self, name: str, keys: array, rows: Sequence[int]) -> None:
        """Rows sorted by key, those of one key in order."""
        order = sorted(range(len(keys)), key=keys.__getitem__)
        self._section(f"{name}_keys", array("q", (keys[i] for i in order)))
        self._section(f"{name}_rows", array("I", (rows[i] for i in order)))

    def close(self, head: dict) -> None:
        """`head`: what every process holds whole, any plain values."""
        self._end("stop")
        self._end("pattern")
        count = len(self._rows["stop"])
        for kind, starts in self._rows.items():
            # A row's end is not kept: `marshal` stops at it.
            self._section(f"{kind}_rows", starts)
        self._section("flags", array("B", self.flags))
        self._section("xy", self._xy)
        self._by_key("cell", self._cells, range(count))
        self._by_key("id", self._ids, self._id_stops)
        self._section("rail", array("I", (i for i, f in enumerate(self.flags) if f & RAIL)))
        # The patterns through each stop, with its place in each: stop i's are from through[i] to
        # through[i + 1], in the patterns' order.
        through = array("I", bytes(4 * (count + 1)))
        for stop in self._called:
            through[stop + 1] += 1
        for i in range(count):
            through[i + 1] += through[i]
        free = through[:]
        patterns = array("I", bytes(4 * len(self._called)))
        places = patterns[:]
        at = 0
        for number, length in enumerate(self._lengths):
            for pos in range(length):
                stop = self._called[at + pos]
                patterns[free[stop]], places[free[stop]] = number, pos
                free[stop] += 1
            at += length
        self._section("through", through)
        self._section("through_patterns", patterns)
        self._section("through_places", places)
        self._file.write(marshal.dumps((self._first, self._sections, head)))
        self._file.write(self._at.to_bytes(8, "little"))
        self._file.flush()
        os.fsync(self._file.fileno())  # whole on the disk before it is given its name
        self._file.close()

    def abandon(self) -> None:
        """Close the file, whether or not it is whole."""
        self._file.close()


class Pack:
    """A pack mapped from its file; the map ends with the last thing that reads it, and the file
    may be deleted before then."""

    def __init__(self, path: Path) -> None:
        with path.open("rb") as file:
            self._map = mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ)
        if self._map[: len(MAGIC)] != MAGIC:
            raise ValueError("not a packed transit schedule")
        self._bytes = memoryview(self._map)
        end = int.from_bytes(self._map[-8:], "little")
        self.first, sections, self.head = marshal.loads(self._bytes[end:-8])
        self._numbers = {
            name: self._bytes[at : at + count * array(code).itemsize].cast(code)
            for name, (code, at, count) in sections.items()
        }

    def __getitem__(self, section: str) -> memoryview:
        return self._numbers[section]

    def row(self, kind: str, number: int) -> tuple:
        return marshal.loads(self._bytes[self._numbers[f"{kind}_rows"][number] :])


class _Spans:
    """Rows renumbered: the runs of a pack's rows that are kept, closed up."""

    __slots__ = ("count", "ends", "new", "old")

    def __init__(self, runs: Iterable[tuple[int, int]]) -> None:
        self.old: list[int] = []
        self.ends: list[int] = []
        self.new: list[int] = []
        self.count = 0
        for start, end in runs:
            if start == end:
                continue
            if self.ends and self.ends[-1] == start:
                self.ends[-1] = end
            else:
                self.old.append(start)
                self.ends.append(end)
                self.new.append(self.count)
            self.count += end - start

    def packed(self, number: int) -> int:
        """The pack's number of row `number`."""
        k = bisect_right(self.new, number) - 1
        return self.old[k] + number - self.new[k]

    def kept(self, packed: int) -> int | None:
        """The number of the pack's row `packed`; None where it is left out."""
        k = bisect_right(self.old, packed) - 1
        if k < 0 or packed >= self.ends[k]:
            return None
        return self.new[k] + packed - self.old[k]


class View:
    """The rows of `pack` of the systems `kept` (by their place in it, in order), numbered from 0
    without the others."""

    def __init__(self, pack: Pack, kept: Sequence[int]) -> None:
        self.pack = pack
        self.kept = tuple(kept)
        # A kept system's place here, by its place in the pack.
        self.system = {old: new for new, old in enumerate(self.kept)}
        self._stops, self._patterns = (
            _Spans((pack.first[kind][s], pack.first[kind][s + 1]) for s in self.kept)
            for kind in ("stop", "pattern")
        )
        self.stops, self.patterns = self._stops.count, self._patterns.count

    def stop(self, number: int) -> tuple:
        return self.pack.row("stop", self._stops.packed(number))

    def pattern(self, number: int) -> tuple:
        return self.pack.row("pattern", self._patterns.packed(number))

    def moved(self, stops: Sequence[int]) -> tuple[int, ...]:
        """A pattern's stops, all of one system, from the pack's numbers to these."""
        if not stops:
            return ()
        by = self._stops.kept(stops[0]) - stops[0]
        return tuple(stop + by for stop in stops) if by else tuple(stops)

    def through(self, stop: int) -> list[tuple[int, int]]:
        """The patterns through a stop and its place in each, in the patterns' order."""
        at, pack = self._stops.packed(stop), self.pack
        start, end = pack["through"][at], pack["through"][at + 1]
        if start == end:
            return []
        patterns = pack["through_patterns"]
        by = self._patterns.kept(patterns[start]) - patterns[start]
        return [
            (p + by, pos)
            for p, pos in zip(patterns[start:end], pack["through_places"][start:end], strict=True)
        ]

    def flags(self, stop: int) -> int:
        return self.pack["flags"][self._stops.packed(stop)]

    def _inside(
        self, rows: Iterable[int], box: Box
    ) -> Iterator[tuple[int, int, tuple[float, float]]]:
        flags, xy, kept = self.pack["flags"], self.pack["xy"], self._stops.kept
        west, south, east, north = box
        for at in rows:
            lon, lat = xy[2 * at], xy[2 * at + 1]
            if west <= lon <= east and south <= lat <= north:
                number = kept(at)
                if number is not None:
                    yield number, flags[at], (lon, lat)

    def rail(self, box: Box) -> Iterator[tuple[int, int, tuple[float, float]]]:
        """The rail stops inside `box`, in order: each its number, marks and place."""
        return self._inside(self.pack["rail"], box)

    def within(self, box: Box) -> Iterator[tuple[int, int, tuple[float, float]]]:
        """Every stop inside `box`, as `rail`, in no order of use."""
        keys, rows = self.pack["cell_keys"], self.pack["cell_rows"]
        (west, south), (east, north) = square(box[:2]), square(box[2:])
        for x in range(west, east + 1):
            start = bisect_left(keys, x * _COLUMN + south)
            yield from self._inside(
                rows[start : bisect_right(keys, x * _COLUMN + north, start)], box
            )

    def stops_of(self, system: int) -> range:
        """The stops of a system, which lie together."""
        first, end = self.pack.first["stop"][self.kept[system] :][:2]
        if first == end:
            return range(0)
        start = self._stops.kept(first)
        return range(start, start + end - first)

    def head(self, name: str, stop: int):
        """What the pack's head has for a stop in `name`, a dict by the pack's numbers."""
        return self.pack.head[name].get(self._stops.packed(stop))

    def with_id(self, system: int, stop_id: str) -> Iterator[int]:
        """The stops of a system that may have this GTFS id (one sum is two ids now and then),
        the last first."""
        keys = self.pack["id_keys"]
        key = self.kept[system] * _COLUMN + crc32(stop_id.encode())
        start = bisect_left(keys, key)
        for at in reversed(self.pack["id_rows"][start : bisect_right(keys, key, start)]):
            yield self._stops.kept(at)


class Rows(Sequence):
    """A list in all but memory: `count` rows made by `make` when asked for, the last `keep` of
    them kept, then `tail`, a plain list (Metro's typical timetable). `changed`: rows by number
    that stand in for the packed ones."""

    __slots__ = ("changed", "count", "tail", "view", "_make")

    def __init__(self, view: View, count: int, make: Callable, keep: int) -> None:
        self.view, self.count = view, count
        self.tail: list = []
        self.changed: dict = {}
        self._make = lru_cache(keep)(make)

    def _copy(self) -> Rows:
        new = object.__new__(Rows)
        new.view, new.count, new._make = self.view, self.count, self._make
        new.tail, new.changed = self.tail, self.changed
        return new

    def with_changed(self, rows: dict) -> Rows:
        """These rows with those of `rows` in the places it gives."""
        new = self._copy()
        new.tail = [rows.get(self.count + i, row) for i, row in enumerate(self.tail)]
        new.changed = self.changed | {i: row for i, row in rows.items() if i < self.count}
        return new

    def __add__(self, more: list) -> Rows:
        new = self._copy()
        new.tail = [*self.tail, *more]
        return new

    def __len__(self) -> int:
        return self.count + len(self.tail)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[n] for n in range(*i.indices(len(self)))]
        if i < 0:
            i += len(self)
            if i < 0:
                raise IndexError("row index out of range")
        if i >= self.count:
            return self.tail[i - self.count]
        if self.changed and i in self.changed:
            return self.changed[i]
        return self._make(i)

    def __iter__(self) -> Iterator:
        return (self[i] for i in range(len(self)))

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Rows | list):
            return NotImplemented
        return len(self) == len(other) and all(a == b for a, b in zip(self, other, strict=True))

    __hash__ = None
