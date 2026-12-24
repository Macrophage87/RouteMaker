"""Live arrivals from two agencies that publish no usable GTFS-realtime: SEPTA's Regional Rail and
PATH (core.live_arrivals `kind`). Each has its own JSON; here is what turns it into the lines and
ways of our timetable. The fetching, its limits and every freshness rule are core.live_arrivals'.
Standard library only; nothing here opens a connection or writes a log line.

**`septa-rail`**: https://www3.septa.org/api/Arrivals/index.php?station=NAME&results=N, one station
an answer, so only the open card's station is asked for. (SEPTA's GTFS-realtime for these trains has
a delay and no stop or time.) Checked on 2026-12-24 at all 156 stations of its timetable:

- 137 stations take their timetable name; `STATION_NAMES` has the other 19 (and the second North
  Philadelphia, whose name is taken but shared).
- `sched_time` and `depart_time` are both the TIMETABLE (arrival and departure): `depart_time` was
  the GTFS departure of the same train for 2,998 of 2,998 rows, trains running late included. The
  only live value is `status`, minutes late ("On Time", "4 min"), the same number as TrainView's.
  So a train's prediction is `depart_time` plus its `status`.
- `next_station` is empty until a train reports where it is. An "On Time" row without one is only
  the timetable: known, not said live (`Train.live`), and no later train of its line and way is
  said live ahead of it (`live_arrivals.joined`). A row without one can still be late (train 3538,
  8 minutes, was in TrainView): its minutes are live.
- A row leaves the answer at its timetable time, whatever its lateness: a train 5 minutes late is
  not in it for those last 5 minutes. The card then says nothing of it, only the next train, live
  or the timetable's (which also leaves out a departure whose time has passed). Only a second
  source, TrainView, would tell it from a train that has left; it is not read.
- A suspended or cancelled train (TrainView's late 999) was in no station's answer. A `status`
  that is not a number of minutes is read as no prediction, whatever its word.
- `line` and `destination` are the whole train's, through Center City ("Lansdale/Doylestown" to
  Wawa), where the timetable has a trip each side of it. `_septa_calls` finds the timetable's own
  line and way by where the train goes next and when it is due.
- The answer does not say when its data was made (its title is the time of the request): it is as
  old as its reading.

**`path`**: https://www.panynj.gov/bin/portauthority/ridepath.json, every station in one answer:
`secondsToArrival` from that message's own `lastUpdated`. Stations and `target`s are codes, which
the timetable's parent stations carry ("place_NWK").
"""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from . import transit
from .gtfs_rt import BadFeed

SEPTA_RAIL = "septa-rail"
PATH = "path"

# Trains asked for each way at a SEPTA station: our default. At Suburban Station, the busiest, 30 a
# way reached 2 h 45 min ahead on a holiday timetable (2026-12-24); a weekday rush is unmeasured.
SEPTA_RESULTS = 40
# How far (minutes) a SEPTA train's own departure may be from our timetable's and still be that
# departure: our timetable's run times are medians by time of day (scripts/build_transit_schedule).
# Our default. On 2026-12-24 (a holiday timetable) it gave all 2,851 rows a rider could board their
# right line and way, where 5 left 50 out; on a working weekday made up from the timetable (no real
# answer from one yet), 8,962 of 8,967, with 3 on a wrong line.
SEPTA_MATCH_MIN = 12.0

# SEPTA's stations whose name the Arrivals API does not take from the timetable, by GTFS stop id.
# Both North Philadelphia stations are one name there: `_septa_calls` tells their trains apart.
STATION_NAMES = {
    "90003": "Wynnefield Avenue",
    "90004": "Gray 30th Street",
    "90201": "Newark",
    "90204": "Claymont",
    "90206": "Highland Ave",
    "90207": "Chester TC",
    "90226": "Norristown TC",
    "90401": "Airport Terminal E-F",
    "90402": "Airport Terminal C-D",
    "90407": "Fern Rock TC",
    "90537": "Delaware Valley College",
    "90539": "9th St",
    "90701": "Trenton",
    "90708": "Holmesburg Jct",
    "90711": "North Philadelphia",
    "90714": "Washington Lane",
    "90804": "Allen Lane",
    "90808": "Chelten Avenue",
    "90809": "Queen Lane",
    "90810": "North Philadelphia",
}
# And the destinations it writes in neither form, by the GTFS stop id each train's trip ended at.
DESTINATIONS = {
    "30th Street Gray": "90004",
    "Airport": "90401",
    "Chestnut H East": "90720",
    "Chestnut H West": "90801",
    "Norristown": "90228",  # Elm Street, the line's end; "Norristown TC" is the stop before
    "Penn Medicine": "90406",
    "Suburban Sta": "90005",
    "Temple U": "90007",
}
_LATE = re.compile(r"(\d{1,3}) mins?")
# TrainView's lateness for a train that is not running.
_NOT_RUNNING = 999


@dataclass(frozen=True)
class Train:
    station: str  # the stop id it is at ("" where the answer is one station's)
    line: str
    toward: str
    at: int  # the prediction, epoch seconds
    due: int  # its timetable departure (the prediction itself where none is given)
    made: float | None  # when this prediction was made; None: when the answer was
    live: bool = True  # False: named by the answer, with nothing live to say of it yet


@dataclass(frozen=True)
class Board:
    """One answer: its trains, and when it was made (`core.live_arrivals.Index.timestamp`)."""

    trains: tuple[Train, ...]
    timestamp: float | None


@dataclass(frozen=True)
class Call:
    """One train to board at the card's station, in the timetable's own words."""

    route: str
    toward: str
    at: int
    made: float | None
    live: bool = True


@dataclass(frozen=True)
class Reader:
    parse: Callable[[bytes, float], Board]
    calls: Callable[..., list[Call]]  # (schedule, system, platforms, board)
    # The query that asks for one station's answer; None where one address has every station.
    query: Callable[..., str] | None = None


def _json(body: bytes):
    try:
        return json.loads(body)
    except (ValueError, RecursionError):
        raise BadFeed("not JSON") from None


def _items(value) -> list:
    return value if isinstance(value, list) else []


# --- The timetable's departure a train is -------------------------------------------------------


class _Departures:
    """The timetable's departures at a card's platforms, each worked out once an answer."""

    def __init__(self, schedule, system, platforms) -> None:
        self.schedule = schedule
        self.here = [
            (schedule.patterns[p], pos)
            for platform in platforms
            for p, pos in schedule.at_stop.get(platform.index, ())
            if schedule.patterns[p].system == system.index and schedule.patterns[p].boards_at(pos)
        ]
        self._system = system.index
        self._times: dict[tuple, list[float]] = {}
        self._before: dict[int, tuple[set[int], set[str]]] = {}

    def off_min(self, pattern, pos: int, moments) -> float:
        """How far (minutes) the nearest departure of `pattern` is from a time."""
        best = float("inf")
        for moment in moments:
            key = (moment.service_day, pattern.index, pos)
            if key not in self._times:
                active = self.schedule.active(moment.service_day)
                self._times[key] = transit._departures_at(active, pattern, pos)
            best = min([best, *(abs(at - moment.minute) for at in self._times[key])])
        return best

    def before(self, end: int) -> tuple[set[int], set[str]]:
        """The stops a timetable trip goes on to `end` from without coming back through here, and
        the lines that serve `end`."""
        if end not in self._before:
            platforms = {pattern.stops[pos] for pattern, pos in self.here}
            found: set[int] = set()
            lines: set[str] = set()
            for pattern in self.schedule.patterns:
                if pattern.system == self._system and end in pattern.stops:
                    lines.add(pattern.route)
                    for stop in reversed(pattern.stops[: pattern.stops.index(end)]):
                        if stop in platforms:
                            break
                        found.add(stop)
            self._before[end] = (found, lines)
        return self._before[end]


def _moments(at: int):
    return transit.moments_of(datetime.fromtimestamp(at, UTC))


# --- SEPTA Regional Rail ------------------------------------------------------------------------


def _septa_name(stop) -> str:
    return next((STATION_NAMES[i] for i in stop.ids if i in STATION_NAMES), stop.name)


def _septa_query(platforms) -> str:
    asked = {"station": _septa_name(platforms[0]), "results": str(SEPTA_RESULTS)}
    return urllib.parse.urlencode(asked, quote_via=urllib.parse.quote)


def _late_min(status) -> int | None:
    """A train's minutes late, or None where `status` is no number of minutes ("Suspended")."""
    words = str(status or "").strip().lower()
    if words == "on time":
        return 0
    found = _LATE.fullmatch(words)
    late = int(found[1]) if found else _NOT_RUNNING
    return None if late >= _NOT_RUNNING else late


def _philadelphia(text: str, near: float) -> int:
    """A local time as epoch seconds; in the hour the clocks repeat, the one nearer `near`."""
    local = datetime.fromisoformat(text).replace(tzinfo=transit.ZONE)
    both = (local.replace(fold=fold).timestamp() for fold in (0, 1))
    return int(min(both, key=lambda at: abs(at - near)))


def septa_board(body: bytes, read_at: float) -> Board:
    doc = _json(body)
    if not isinstance(doc, dict) or not all(isinstance(ways, list) for ways in doc.values()):
        raise BadFeed("not a station's trains")
    ways = [way for ways in doc.values() for way in ways if isinstance(way, dict)]
    rows = [row for way in ways for rows in way.values() for row in _items(rows)]
    trains, unread = [], 0
    for row in rows:
        try:
            late, reports = _late_min(row["status"]), bool(row["next_station"])
            due = _philadelphia(row["depart_time"], read_at)
            line, toward = str(row["line"]), str(row["destination"])
        except (KeyError, TypeError, ValueError):
            unread += 1
            continue
        if late is not None:
            live = reports or late > 0
            trains.append(Train("", line, toward, due + 60 * late, due, None, live))
    if rows and unread == len(rows):
        raise BadFeed("no train could be read")
    return Board(tuple(trains), read_at)


def _septa_destination(schedule, system, words: str):
    stop_id = DESTINATIONS.get(words)
    if stop_id is not None:
        return schedule.stop_by_id(system.index, stop_id)
    ours = [stop for stop in schedule.stops if stop.system == system.index]
    return next((s for s in ours if words in (s.name, _septa_name(s))), None)


def _septa_match(departures: _Departures, train: Train, end):
    """The timetable's departure a train is, as (how it fits, its pattern, how far off in time), or
    None: one within `SEPTA_MATCH_MIN` whose later stops hold the train's destination `end`, else
    one that reaches a stop another trip goes on to `end` from (the train runs on through Center
    City as another line)."""
    moments, (through, lines) = _moments(train.due), departures.before(end.index)
    best = None
    for pattern, pos in departures.here:
        later = pattern.stops[pos + 1 :]
        direct = end.index in later
        if not direct and not through.intersection(later):
            continue
        off = departures.off_min(pattern, pos, moments)
        if off > SEPTA_MATCH_MIN:
            continue
        ends = pattern.stops[-1] == end.index
        # Its own line first, then one that serves its destination.
        line = 0 if pattern.route == f"{train.line} Line" else 1 if pattern.route in lines else 2
        key = (not direct, not ends, line, off, pattern.index)
        if best is None or key < best[0]:
            best = (key, pattern, off)
    return best


def _septa_calls(schedule, system, platforms, board: Board) -> list[Call]:
    here = _Departures(schedule, system, platforms)
    asked, ours = _septa_name(platforms[0]), {p.index for p in platforms}
    # Another station the API gives the same name: its trains are in this answer too.
    others = [
        _Departures(schedule, system, [stop])
        for stop in schedule.stops
        if stop.system == system.index and stop.index not in ours and _septa_name(stop) == asked
    ]
    out = []
    for train in board.trains:
        end = _septa_destination(schedule, system, train.toward)
        if end is None or end.index in ours:
            continue  # a place we do not know, or the train ends here
        found = _septa_match(here, train, end)
        if found is None:
            continue
        rivals = (_septa_match(other, train, end) for other in others)
        if any(rival is not None and rival[2] < found[2] for rival in rivals):
            continue
        toward = schedule.stops[found[1].stops[-1]].name
        out.append(Call(found[1].route, toward, train.at, train.made, train.live))
    return out


# --- PATH ---------------------------------------------------------------------------------------


def path_board(body: bytes, read_at: float) -> Board:
    doc = _json(body)
    if not isinstance(doc, dict) or not isinstance(doc.get("results"), list):
        raise BadFeed("not PATH's stations")
    trains, rows = [], 0
    for station in doc["results"]:
        for way in _items(station.get("destinations") if isinstance(station, dict) else None):
            for row in _items(way.get("messages") if isinstance(way, dict) else None):
                rows += 1
                try:
                    made = datetime.fromisoformat(row["lastUpdated"])
                    if made.tzinfo is None:
                        made = made.replace(tzinfo=transit.ZONE)
                    at = int(made.timestamp() + int(row["secondsToArrival"]))
                    line = f"{row['lineColor']}|{row.get('headSign') or ''}"
                    place, toward = (
                        f"place_{station['consideredStation']}",
                        f"place_{row['target']}",
                    )
                except (KeyError, TypeError, ValueError):
                    continue
                trains.append(Train(place, line, toward, at, at, made.timestamp()))
    if rows and not trains:
        raise BadFeed("no train could be read")
    # As old as its newest message; each train is judged by its own as well.
    return Board(tuple(trains), max((t.made for t in trains if t.made), default=read_at))


def _path_calls(schedule, system, platforms, board: Board) -> list[Call]:
    """Each train by its target station, its line's color (the timetable's own route colors) and,
    for the two lines of one color between Journal Square and 33rd Street, whether its sign says
    "via Hoboken" or, failing that, which of them the timetable runs nearest its time."""
    here = _Departures(schedule, system, platforms)
    ids = {i for platform in platforms for i in platform.ids}
    hoboken = schedule.stop_by_id(system.index, "place_HOB")
    out = []
    for train in board.trains:
        end = schedule.stop_by_id(system.index, train.toward) if train.station in ids else None
        if end is None:
            continue
        colors, sign = train.line.upper().split("|", 1)
        fits = [(p, pos) for p, pos in here.here if end.index in p.stops[pos + 1 :]]
        colored = [f for f in fits if (system.color(f[0].route) or "none").lstrip("#") in colors]
        fits = colored or fits
        if "VIA HOBOKEN" in sign and hoboken is not None:
            fits = [f for f in fits if hoboken.index in f[0].stops] or fits
        if not fits:
            continue
        moments = _moments(train.at)
        pattern, _pos = min(
            fits,
            key=lambda f: (
                f[0].stops[-1] != end.index,
                here.off_min(*f, moments),
                len(f[0].stops),
                f[0].index,
            ),
        )
        toward = schedule.stops[pattern.stops[-1]].name
        out.append(Call(pattern.route, toward, train.at, train.made))
    return out


READERS = {
    SEPTA_RAIL: Reader(septa_board, _septa_calls, _septa_query),
    PATH: Reader(path_board, _path_calls),
}
