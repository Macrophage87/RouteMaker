"""A GTFS-realtime TripUpdates reader, standard library only (v0.46.0).

The owner, 2026-12-20: "When pressing the bus stop, look up the live data". The agencies publish
their predictions as GTFS-realtime protocol buffers (<https://gtfs.org/realtime/reference/>).
Only the few fields a stop's card needs are read, straight from the protobuf wire format, so no
protobuf library (and no generated code) is added to the images:

    FeedMessage   header (1): FeedHeader { timestamp (3) }
                  entity (2): FeedEntity { id (1), is_deleted (2), trip_update (3) }
    TripUpdate    trip (1): TripDescriptor { trip_id (1), start_date (3),
                                             schedule_relationship (4), route_id (5),
                                             direction_id (6),
                                             NYCT's own (1001) { is_assigned (2) } }
                  stop_time_update (2): StopTimeUpdate { stop_sequence (1), arrival (2),
                                             departure (3), stop_id (4),
                                             schedule_relationship (5) }
                  timestamp (4)
    StopTimeEvent delay (1), time (2)

MTA New York City Transit's extension (<https://api.mta.info/nyct-subway.proto.txt>,
NyctTripDescriptor) says whether a train has been assigned to a trip: one with none is the
timetable's time (`TripUpdate.assigned`). A feed without the extension says nothing of it, and its
trips are all taken as assigned.

Every other field is skipped by its wire type. A body that is not a FeedMessage raises
`BadFeed`; the caller then shows the timetable's times.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


class BadFeed(Exception):
    """The body is not a readable GTFS-realtime FeedMessage."""


# TripDescriptor.schedule_relationship and StopTimeUpdate.schedule_relationship values.
TRIP_CANCELED = 3
STOP_SKIPPED = 1
# TripDescriptor's extension by NYCT (the subway and the Staten Island Railway).
NYCT_TRIP = 1001
NYCT_IS_ASSIGNED = 2


@dataclass(frozen=True)
class StopTime:
    stop_id: str
    sequence: int | None
    arrival: int | None  # epoch seconds
    departure: int | None
    skipped: bool = False


@dataclass(frozen=True)
class TripUpdate:
    trip_id: str
    route_id: str
    direction_id: int | None
    canceled: bool
    stops: tuple[StopTime, ...]
    # False only where the feed carries NYCT's extension and it names no train for the trip yet.
    assigned: bool = True


@dataclass(frozen=True)
class Feed:
    timestamp: int | None
    trips: tuple[TripUpdate, ...]


def _varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        if pos >= len(buf) or shift > 63:
            raise BadFeed("a number runs past the end")
        byte = buf[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7


def _fields(buf: bytes):
    """(field number, wire type, value) for each field: an int for varints and fixed numbers,
    bytes for length-delimited ones."""
    pos, end = 0, len(buf)
    while pos < end:
        # Most keys, sizes and numbers are one byte: those are read here, without a call.
        key = buf[pos]
        if key < 0x80:
            pos += 1
        else:
            key, pos = _varint(buf, pos)
        number, wire = key >> 3, key & 7
        if number == 0:
            raise BadFeed("field number 0")
        if wire == 2:
            if pos < end and buf[pos] < 0x80:
                size, pos = buf[pos], pos + 1
            else:
                size, pos = _varint(buf, pos)
            if pos + size > end:
                raise BadFeed("a field runs past the end")
            value, pos = buf[pos : pos + size], pos + size
        elif wire == 0:
            value, pos = _varint(buf, pos)
        elif wire == 1:
            if pos + 8 > end:
                raise BadFeed("a fixed64 runs past the end")
            value, pos = int.from_bytes(buf[pos : pos + 8], "little"), pos + 8
        elif wire == 5:
            if pos + 4 > end:
                raise BadFeed("a fixed32 runs past the end")
            value, pos = int.from_bytes(buf[pos : pos + 4], "little"), pos + 4
        else:
            raise BadFeed(f"wire type {wire}")
        yield number, wire, value


def _text(value) -> str:
    if not isinstance(value, bytes):
        raise BadFeed("a string field is not length-delimited")
    return value.decode("utf-8", "replace")


def _signed(value: int) -> int:
    """An int64 varint as a signed number."""
    return value - (1 << 64) if value >= 1 << 63 else value


def _event_time(buf: bytes) -> int | None:
    """A StopTimeEvent's absolute time. An event that gives only a `delay` (no `time`) is None:
    the stop then has no live time here, and the card keeps its timetable's times for it."""
    for number, wire, value in _fields(buf):
        if number == 2 and wire == 0:
            return _signed(value)
    return None


def _stop_time(buf: bytes) -> StopTime:
    stop_id, sequence, arrival, departure, relation = "", None, None, None, 0
    for number, wire, value in _fields(buf):
        if number == 1 and wire == 0:
            sequence = value
        elif number == 2 and wire == 2:
            arrival = _event_time(value)
        elif number == 3 and wire == 2:
            departure = _event_time(value)
        elif number == 4 and wire == 2:
            stop_id = _text(value)
        elif number == 5 and wire == 0:
            relation = value
    return StopTime(stop_id, sequence, arrival, departure, relation == STOP_SKIPPED)


def _assigned(buf: bytes) -> bool:
    """NyctTripDescriptor.is_assigned: left out, it is false (proto2's default)."""
    return any(n == NYCT_IS_ASSIGNED and w == 0 and v for n, w, v in _fields(buf))


def _trip_update(buf: bytes) -> TripUpdate:
    trip_id, route_id, direction, relation, assigned = "", "", None, 0, True
    stops: list[StopTime] = []
    for number, wire, value in _fields(buf):
        if number == 1 and wire == 2:
            for n, w, v in _fields(value):
                if n == 1 and w == 2:
                    trip_id = _text(v)
                elif n == 4 and w == 0:
                    relation = v
                elif n == 5 and w == 2:
                    route_id = _text(v)
                elif n == 6 and w == 0:
                    direction = v
                elif n == NYCT_TRIP and w == 2:
                    assigned = _assigned(v)
        elif number == 2 and wire == 2:
            stops.append(_stop_time(value))
    canceled = relation == TRIP_CANCELED
    return TripUpdate(trip_id, route_id, direction, canceled, tuple(stops), assigned)


def read(body: bytes, take: Callable[[TripUpdate], None]) -> int | None:
    """Give `take` each of a TripUpdates feed's trips, one at a time as it is read, so that they are
    never all held; the feed's timestamp. Vehicle positions and alerts in the same message are
    skipped. A `BadFeed` may come after some trips were given."""
    if not isinstance(body, bytes | bytearray):
        raise BadFeed("not bytes")
    body = bytes(body)
    timestamp = None
    saw_header = False
    try:
        for number, wire, value in _fields(body):
            if number == 1 and wire == 2:
                saw_header = True
                for n, w, v in _fields(value):
                    if n == 3 and w == 0:
                        timestamp = v
            elif number == 2 and wire == 2:
                deleted = False
                update = None
                for n, w, v in _fields(value):
                    if n == 2 and w == 0:
                        deleted = bool(v)
                    elif n == 3 and w == 2:
                        update = _trip_update(v)
                if update is not None and not deleted:
                    take(update)
    except (BadFeed, RecursionError, UnicodeError) as error:
        raise BadFeed(str(error) or "unreadable") from None
    if not saw_header:
        # Every FeedMessage has its header (it is `required`): an HTML error page has none.
        raise BadFeed("no feed header")
    return timestamp


def parse(body: bytes) -> Feed:
    """A whole feed at once, for the tests."""
    trips: list[TripUpdate] = []
    timestamp = read(body, trips.append)
    return Feed(timestamp, tuple(trips))


# --- Writing, for the tests' fixtures --------------------------------------------------------


def _put_varint(value: int) -> bytes:
    value &= (1 << 64) - 1
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _put(number: int, value) -> bytes:
    if isinstance(value, int):
        return _put_varint(number << 3) + _put_varint(value)
    data = value.encode() if isinstance(value, str) else bytes(value)
    return _put_varint(number << 3 | 2) + _put_varint(len(data)) + data


def encode(feed: Feed) -> bytes:
    """A FeedMessage holding `feed`'s trips (tests build their fixtures with it)."""
    header = _put(1, "2.0") + (_put(3, feed.timestamp) if feed.timestamp is not None else b"")
    out = _put(1, header)
    for index, trip in enumerate(feed.trips):
        descriptor = _put(1, trip.trip_id)
        if trip.canceled:
            descriptor += _put(4, TRIP_CANCELED)
        if trip.route_id:
            descriptor += _put(5, trip.route_id)
        if trip.direction_id is not None:
            descriptor += _put(6, trip.direction_id)
        if not trip.assigned:
            descriptor += _put(NYCT_TRIP, _put(NYCT_IS_ASSIGNED, 0))
        body = _put(1, descriptor)
        for stop in trip.stops:
            update = b""
            if stop.sequence is not None:
                update += _put(1, stop.sequence)
            if stop.arrival is not None:
                update += _put(2, _put(2, stop.arrival))
            if stop.departure is not None:
                update += _put(3, _put(2, stop.departure))
            if stop.stop_id:
                update += _put(4, stop.stop_id)
            if stop.skipped:
                update += _put(5, STOP_SKIPPED)
            body += _put(2, update)
        out += _put(2, _put(1, str(index)) + _put(3, body))
    return out
