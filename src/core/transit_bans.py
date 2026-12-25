"""An agency's bans on bikes by the day, the hour and the way a train runs (systems.json
`bike.bans`), read by `core.transit` for a plan that takes the rider's own bike aboard.

One ban is a JSON object, and bars a bike where all of what it gives holds; what it leaves out is
no limit:

- `days`: "weekday", "weekend", or "mon" to "sun". `dates`: days of the year, as below. With both,
  either. With neither, every day.
- `except`: dates it does not hold on (the holidays the agency lifts its peak ban for).
- `from`, `to`: the clock window, "06:00" to "09:30", its end not in it. Without them, all day.
- `routes`: only these, by the names a plan says ("Montauk Branch").
- `arriving` or `leaving`: the way, by the stations at the center of the line. `arriving`: a train
  that reaches one of them in the window, for every rider on it before it gets to the first.
  `leaving`: one that leaves the last of them in the window, for every rider still on after it.
  The hour is the train's at that station, not the rider's when they board. A train that runs
  through the center is so inbound up to it and outbound after it. Stations a rule treats one by
  one (a train to New York is barred from Newark too) are a ban each.
  With neither, both ways: a ride any part of which is in the window.
- `why`, `source`: for a reader; not used.

A date is "MM-DD" every year; "YYYY-MM-DD" that year (a holiday that follows another calendar, such
as the eve of Rosh Hashanah, one entry a year with its `source`); a holiday that moves (`MOVING`);
one of those a few days on or back ("thanksgiving-1", "thanksgiving+3"); or the Friday before one
("friday before 07-04"). A holiday is its own day, not the Monday it may be observed on.

What it cannot say: single trains by name or number, a season ("Fridays, May to September"), a
crowded train, or a limit on how many bikes. The hour at a station is the pattern's usual run from
the trip's own start (`core.transit.Pattern.runs`), so a train due within a minute or two of a
window's edge may fall on its wrong side.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache

DAY_MIN = 1440
WEEK = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAYS = {
    **{name: frozenset({i}) for i, name in enumerate(WEEK)},
    "weekday": frozenset(range(5)),
    "weekend": frozenset({5, 6}),
}
# The holidays that move: month, weekday (Monday 0) and which one of the month (-1: the last).
MOVING = {
    "mlk-day": (1, 0, 3),
    "presidents-day": (2, 0, 3),
    "mothers-day": (5, 6, 2),
    "memorial-day": (5, 0, -1),
    "labor-day": (9, 0, 1),
    "columbus-day": (10, 0, 2),
    "thanksgiving": (11, 3, 4),
}
_FRIDAY = 4
_FRIDAY_BEFORE = "friday before "
_ON_OR_BACK = re.compile(r"(.*[a-z])([+-]\d{1,2})")
_CLOCK = re.compile(r"(\d{1,2}):([0-5]\d)")
_KEYS = frozenset(
    ("days", "dates", "except", "from", "to", "routes", "arriving", "leaving", "why", "source")
)


@lru_cache(maxsize=512)
def date_in(words: str, year: int) -> date | None:
    """The day `words` names in `year` (the module's docstring), or None where it has none (a
    dated entry of another year, 29 February). ValueError for words that name no day."""
    if words.startswith(_FRIDAY_BEFORE):
        day = date_in(words.removeprefix(_FRIDAY_BEFORE), year)
        return day and day - timedelta(days=(day.weekday() - _FRIDAY - 1) % 7 + 1)
    shifted = _ON_OR_BACK.fullmatch(words)
    if shifted:
        day = date_in(shifted[1], year)
        return day and day + timedelta(days=int(shifted[2]))
    if words in MOVING:
        month, weekday, nth = MOVING[words]
        if nth < 0:
            last = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
            return last - timedelta(days=(last.weekday() - weekday) % 7)
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (nth - 1))
    if len(words) == 10:
        day = date.fromisoformat(words)
        return day if day.year == year else None
    if words == "02-29" and date(year, 3, 1) - date(year, 2, 1) == timedelta(days=28):
        return None
    return date.fromisoformat(f"{year}-{words}")


def _named(day: date, dates: Sequence[str]) -> bool:
    """Whether `day` is one of `dates`, a day back from the new year's included."""
    return any(day in (date_in(w, day.year), date_in(w, day.year + 1)) for w in dates)


def _clock(value: str) -> int:
    found = _CLOCK.fullmatch(value)
    if found is None:
        raise ValueError(f"a bike ban's time is not HH:MM: {value!r}")
    return int(found[1]) * 60 + int(found[2])


@dataclass(frozen=True)
class Ban:
    days: frozenset[int] = frozenset()
    dates: tuple[str, ...] = ()
    but: tuple[str, ...] = ()  # `except`
    start: int = 0
    end: int | None = None  # None: to the end of the service day
    routes: frozenset[str] = frozenset()  # lower case; empty: every one
    arriving: frozenset[str] = frozenset()  # station names as the schedule says them, lower case
    leaving: frozenset[str] = frozenset()

    def on(self, day: date) -> bool:
        """Whether it holds on the calendar date `day`, at some hour."""
        if _named(day, self.but):
            return False
        if not self.days and not self.dates:
            return True
        return day.weekday() in self.days or _named(day, self.dates)

    def bars(
        self,
        service_day: date,
        route: str,
        names: Sequence[str],
        at: Callable[[int], float],
        board: int,
        off: int,
    ) -> bool:
        """Whether a bike may not ride from the place `board` to `off` of a trip's stops: their
        `names` (lower case) in order, and when the trip is at each (`at`, service-day minutes)."""
        if self.routes and route.lower() not in self.routes:
            return False
        if self.arriving:
            first = next((i for i, name in enumerate(names) if name in self.arriving), None)
            if first is None or board >= first:
                return False
            begins = ends = at(first)
        elif self.leaving:
            places = [i for i, name in enumerate(names) if name in self.leaving]
            if not places or off <= places[-1]:
                return False
            begins = ends = at(places[-1])
        else:
            begins, ends = at(board), at(off)
        # Past midnight a trip is on its service day and on the new date alike, as Metro's
        # blackout dates are read (`core.transit.blackout_day`).
        for day, passed in ((service_day, 0), (service_day + timedelta(days=1), DAY_MIN)):
            if ends < passed or not self.on(day):
                continue
            if ends - passed >= self.start and (self.end is None or begins - passed < self.end):
                return True
        return False


def parse(rows: Sequence[dict], station: Callable[[str], str] = str) -> tuple[Ban, ...]:
    """systems.json `bike.bans`; `station`: how the schedule says a station's name. ValueError for
    one that cannot be read: a ban left out unsaid would send a bike onto a train that bars it."""
    out = []
    for row in rows:
        unknown = set(row) - _KEYS
        if unknown:
            raise ValueError(f"a bike ban has no such key: {', '.join(sorted(unknown))}")
        if row.get("arriving") and row.get("leaving"):
            raise ValueError("a bike ban is arriving or leaving, not both")
        dates, but = tuple(row.get("dates", ())), tuple(row.get("except", ()))
        for words in (*dates, *but):
            date_in(words, 2028)  # raises where it names no day
        try:
            days = frozenset().union(*(_DAYS[name] for name in row.get("days", ())))
        except KeyError as error:
            raise ValueError(f"a bike ban's day is not known: {error}") from error
        start = _clock(row["from"]) if "from" in row else 0
        end = _clock(row["to"]) if "to" in row else None
        if end is not None and end <= start:
            raise ValueError("a bike ban's window ends before it starts")
        out.append(
            Ban(
                days,
                dates,
                but,
                start,
                end,
                frozenset(name.lower() for name in row.get("routes", ())),
                frozenset(station(name).lower() for name in row.get("arriving", ())),
                frozenset(station(name).lower() for name in row.get("leaving", ())),
            )
        )
    return tuple(out)
