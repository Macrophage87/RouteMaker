"""An agency's live predictions, packed: one small copy for every worker of the api
(core.live_arrivals).

Read as Python objects, New York's buses took about 20 MB in each worker on Christmas Eve, and
each worker downloaded and read them for itself. Packed, a call at a stop is 12 bytes (`Index`),
and one worker writes the pack to a file (`Shared`) that the others map, not read: the kernel
keeps one copy of its pages for all of them, and may drop them.

A pack holds a feed's predictions alone: each trip's line and stops, and when it calls at them. Of
the card that asked, nothing: not the stop, nor who, nor any key or token. Its file is named by a
hash of the feed's bare address, and is only ever a whole system's feed: an answer an agency
gives for one station (SEPTA's) would say which station was asked for, and is never given here.

Standard library only. When to fetch, and what is too old to show, are core.live_arrivals'.
"""

from __future__ import annotations

import fcntl
import hashlib
import logging
import math
import mmap
import os
import struct
import time
from array import array
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterator, Mapping
from contextlib import suppress
from dataclasses import dataclass
from itertools import accumulate
from pathlib import Path
from zlib import crc32

from . import gtfs_rt

logger = logging.getLogger(__name__)

# What it is, its checksum (of all that follows it), how many trips, calls, predictions, names and
# bytes of names it has, and when the feed was made (NaN: not known).
_HEAD = struct.Struct("=8s6Id")
_MAGIC = b"RMLA0001"
_CHECKED = 12  # where the checksum's bytes start
_LAST = 1 << 32  # times are kept in 32 bits: to the year 2106
# How often a worker looks again whether another's fetch has ended. Our default, unmeasured.
_LOOK_S = 0.05


class Damaged(ValueError):
    """Not a whole pack."""


@dataclass(frozen=True)
class Trip:
    route_id: str
    assigned: bool  # gtfs_rt.TripUpdate.assigned
    stops: tuple[str, ...]  # every stop's id, those with no prediction too: they say its way


def packed(body: bytes, read_at: float | None = None) -> Index:
    """A TripUpdates feed's predictions, packed a trip at a time as it is read. `read_at`: when,
    for a feed whose header does not say when it was made. Raises `gtfs_rt.BadFeed`."""
    numbers: dict[str, int] = {}  # each stop's or route's id
    routes, firsts, assigned = array("I"), array("I", [0]), bytearray()
    stops, whens = array("I"), array("I")

    def take(trip: gtfs_rt.TripUpdate) -> None:
        if trip.canceled:
            return
        routes.append(numbers.setdefault(trip.route_id, len(numbers)))
        assigned.append(trip.assigned)
        for stop in trip.stops:
            # Boarding: a departure time first (an arrival where only that is given).
            when = stop.departure or stop.arrival or 0
            boards = stop.stop_id and not stop.skipped and 0 < when < _LAST
            stops.append(numbers.setdefault(stop.stop_id, len(numbers)))
            whens.append(when if boards else 0)
        firsts.append(len(stops))

    made = gtfs_rt.read(body, take) or read_at
    # The predictions by stop, each stop's in the feed's order: where each stop's start, then
    # which calls they are.
    counts = array("I", bytes(4 * (len(numbers) + 1)))
    for stop, when in zip(stops, whens, strict=True):
        if when:
            counts[stop + 1] += 1
    starts = array("I", accumulate(counts))
    calls = array("I", bytes(4 * starts[-1]))
    free = starts[:]
    for call, stop in enumerate(stops):
        if whens[call]:
            calls[free[stop]] = call
            free[stop] += 1
    names = [name.encode() for name in numbers]
    ends = array("I", accumulate(map(len, names), initial=0))
    by_name = array("I", sorted(range(len(names)), key=names.__getitem__))
    counted = (len(routes), len(stops), len(calls), len(names), ends[-1])
    head = _HEAD.pack(_MAGIC, 0, *counted, math.nan if made is None else made)
    sections = (routes, firsts, stops, whens, starts, calls, ends, by_name, assigned, *names)
    data = bytearray(head)
    for section in sections:
        data += section
    data[_CHECKED - 4 : _CHECKED] = struct.pack("=I", crc32(memoryview(data)[_CHECKED:]))
    return Index(data)


class Index:
    """A feed's predictions, read from its pack, in memory or in a mapped file."""

    def __init__(self, data) -> None:
        """Raises `Damaged`."""
        self.data = view = memoryview(data)
        if len(view) < _HEAD.size:
            raise Damaged("too short")
        magic, check, trips, calls, predictions, names, text, made = _HEAD.unpack_from(view)
        lengths = (trips, trips + 1, calls, calls, names + 1, predictions, names + 1, names)
        if magic != _MAGIC or len(view) != _HEAD.size + 4 * sum(lengths) + trips + text:
            raise Damaged("not a pack, or not all of it")
        if crc32(view[_CHECKED:]) != check:
            raise Damaged("its checksum is wrong")
        at, sections = _HEAD.size, []
        for length in lengths:
            sections.append(view[at : at + 4 * length].cast("I"))
            at += 4 * length
        self._routes, self._firsts, self._stops, self._whens = sections[:4]
        self._starts, self._calls, self._ends, self._by_name = sections[4:]
        self._assigned, self._text = view[at : at + trips], view[at + trips :]
        # When the feed was made (its header's time; when it was read where the header has none).
        self.timestamp: float | None = None if math.isnan(made) else made

    @property
    def at_stop(self) -> _AtStop:
        return _AtStop(self)  # not held: the two would keep each other, and the file, in memory

    def _name(self, number: int) -> bytes:
        return bytes(self._text[self._ends[number] : self._ends[number + 1]])

    def number(self, name: str) -> int | None:
        asked, among = name.encode(), self._by_name
        place = bisect_left(among, asked, key=self._name)
        found = place < len(among) and self._name(among[place]) == asked
        return among[place] if found else None

    def trip(self, number: int) -> Trip:
        calls = self._stops[self._firsts[number] : self._firsts[number + 1]]
        stops = tuple(self._name(stop).decode() for stop in calls)
        route = self._name(self._routes[number]).decode()
        return Trip(route, bool(self._assigned[number]), stops)


class _AtStop(Mapping):
    """The predictions at each stop, by its GTFS id: (time, trip number, the stop's place in its
    trip)."""

    def __init__(self, index: Index) -> None:
        self._index = index

    def __getitem__(self, stop_id: str) -> list[tuple[int, int, int]]:
        index = self._index
        number = index.number(stop_id)
        found = []
        if number is not None:
            for call in index._calls[index._starts[number] : index._starts[number + 1]]:
                trip = bisect_right(index._firsts, call) - 1
                found.append((index._whens[call], trip, call - index._firsts[trip]))
        if not found:
            raise KeyError(stop_id)
        return found

    def __iter__(self) -> Iterator[str]:
        starts = self._index._starts
        for number in range(len(starts) - 1):
            if starts[number] < starts[number + 1]:
                yield self._index._name(number).decode()

    def __len__(self) -> int:
        return sum(1 for _ in self)


# --- One copy for every worker ----------------------------------------------------------------


class Shared:
    """The packs in a folder of this container's (`folder` gives it, or an OSError), for each feed:

    - `NAME.pack`: its last good reading, put there whole by a rename;
    - `NAME.tried`: when it was last fetched, whether that worked and how long to wait before the
      next fetch (`_TRIED`). The worker that
      fetches holds this file's lock, which the kernel lets go of if that worker dies.
    """

    def __init__(self, folder: Callable[[], Path]) -> None:
        self._folder = folder
        self._said = False

    def feed(self, url: str) -> SharedFeed | None:
        """A feed's files, to be closed; None where there can be none: the worker then keeps its
        own reading."""
        try:
            name = hashlib.sha256(url.encode()).hexdigest()[:32]
            return SharedFeed(self._folder() / f"{name}.tried")
        except OSError as error:
            if not self._said:
                logger.warning("live arrivals are not shared: %s", type(error).__name__)
            self._said = True
            return None

    def forget(self, now: float, after_s: float) -> None:
        """Delete the readings of the feeds not fetched for `after_s`, and when that was. One being
        fetched stays."""
        with suppress(OSError):
            for path in self._folder().glob("*.tried"):
                left = [path.with_suffix(end) for end in (".pack", ".part")]
                if path.stat().st_size == 0 and not any(file.exists() for file in left):
                    continue
                with SharedFeed(path) as feed:
                    if feed.lock() and not feed.tried_within(now, after_s):
                        feed.forget()


_TRIED = struct.Struct("=d?d")


class SharedFeed:
    def __init__(self, path: Path) -> None:
        self._pack = path.with_suffix(".pack")
        # Never deleted, so that every worker locks the same file.
        self._file = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)

    def __enter__(self) -> SharedFeed:
        return self

    def __exit__(self, *_error) -> None:
        os.close(self._file)  # and its lock with it

    def lock(self, wait_s: float = 0.0) -> bool:
        """Take the turn to fetch, unless another worker has it for all of `wait_s`."""
        until = time.monotonic() + wait_s
        while True:
            try:
                fcntl.flock(self._file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except BlockingIOError:
                if time.monotonic() >= until:
                    return False
            time.sleep(_LOOK_S)

    def tried(self) -> tuple[float, bool, float] | None:
        """When it was last fetched (on the machine's clock since it started, `time.monotonic`,
        which every worker shares), whether that worked, and the seconds to the next fetch."""
        kept = os.pread(self._file, _TRIED.size, 0)
        return _TRIED.unpack(kept) if len(kept) == _TRIED.size else None

    def tried_within(self, now: float, seconds: float) -> bool:
        """(A time ahead of `now` is from before the machine last started.)"""
        tried = self.tried()
        return tried is not None and 0 <= now - tried[0] <= seconds

    def reading(self) -> Index | None:
        """The last good reading, mapped; None where there is none, or it is damaged."""
        try:
            with self._pack.open("rb") as file:
                return Index(mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:  # ValueError: an empty file, or `Damaged`
            logger.warning("a shared live reading was unusable: %s", type(error).__name__)
            return None

    # Below, with the lock held.

    def keep(self, reading: Index, now: float, wait_s: float) -> Index:
        """Share a reading: it is then the mapped one. Where it cannot be written, the reading as it
        is, and the other workers fetch their own."""
        part = self._pack.with_suffix(".part")
        try:
            part.write_bytes(reading.data)
            part.replace(self._pack)
            self._mark(now, True, wait_s)
        except OSError as error:
            logger.warning("a live reading is not shared: %s", type(error).__name__)
            with suppress(OSError):
                self.forget()
            return reading
        return self.reading() or reading

    def failed(self, now: float, wait_s: float) -> None:
        with suppress(OSError):
            self._mark(now, False, wait_s)

    def forget(self) -> None:
        for path in (self._pack, self._pack.with_suffix(".part")):
            path.unlink(missing_ok=True)
        os.ftruncate(self._file, 0)

    def _mark(self, now: float, worked: bool, wait_s: float) -> None:
        os.pwrite(self._file, _TRIED.pack(now, worked, wait_s), 0)
