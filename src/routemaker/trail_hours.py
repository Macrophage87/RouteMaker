"""Trails shut at set hours every day, by a season's schedule (v0.57.0).

Stephen, 2027-01-02, of the Zoo Loop Trail on the Rock Creek Trail: "that trail is closed in the
evening and night hours, which vary seasonally". A plan leaving at 8 pm rode it.

A person reads each trail's posted hours into `src/core/geodata/trail-hours.json`: its seasons
(first and last day, month and day, every year, and that season's opening and closing times), the
days it does not open at all, its page, and its line. `zones` makes them closures (source
"trail_hours"), closed from each closing to the next opening, a year and more ahead. A trail is
shut by one zone at a time: the seasons follow on, and are cut round a day it stays closed.

Two things differ from any other closure: a plan looks at the time the rider gets there
(`workzones.reached`), and the map signs a coming closing only in its last hour
(`closing_soon`). docs/OPERATIONS.md, "Trail opening hours", has the steps.

Pure: no network, no database. `core.workzones.snapshot` adds `zones(now)` to the snapshot.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

from . import ddot_advisories, lang
from . import workzones as wz
from . import zones as time_zones

SOURCE = wz.TRAIL_HOURS
GEODATA = Path(__file__).resolve().parents[1] / "core" / "geodata" / "trail-hours.json"
# How far ahead the closures are made: a plan may leave up to a year from now (`api.near_now`).
AHEAD_DAYS = 370
# Hours recur, so the file is read again twice a year, not every 45 days (our default).
STALE_DAYS = 190
# How long before closing the map signs it (our default, unmeasured): all day would be clutter.
SIGN_BEFORE = timedelta(hours=1)


@dataclass(frozen=True)
class Season:
    """Opening hours from `first` to `last` ((month, day), both included), every year."""

    first: tuple[int, int]
    last: tuple[int, int]
    opens: time
    closes: time


@dataclass(frozen=True)
class Trail:
    trail_id: str
    road: str
    page: str
    reason: str
    on_foot: bool | None
    seasons: tuple[Season, ...]
    closed_days: frozenset[tuple[int, int]]
    ways: frozenset[int]
    lines: tuple[tuple[tuple[float, float], ...], ...]
    # Another way once it is shut, in a line for the closure's card.
    instead: str = ""


def _month_day(text: str) -> tuple[int, int]:
    day = date.fromisoformat(f"2001-{text}")  # no leap year: Feb 29 is no season's edge
    return day.month, day.day


def parse(data: Mapping) -> tuple[list[Trail], str]:
    """The file's trails and the day it was last read."""
    trails = [
        Trail(
            trail_id=str(row["id"]),
            road=str(row["road"]),
            page=str(row["page"]),
            reason=str(row["reason"]),
            on_foot=row["on_foot"] if isinstance(row.get("on_foot"), bool) else None,
            seasons=tuple(
                Season(
                    _month_day(s["first"]),
                    _month_day(s["last"]),
                    time.fromisoformat(s["opens"]),
                    time.fromisoformat(s["closes"]),
                )
                for s in row["seasons"]
            ),
            closed_days=frozenset(_month_day(d) for d in row.get("closed_days") or []),
            ways=frozenset(int(w) for w in row["ways"]),
            lines=tuple(
                tuple((float(lon), float(lat)) for lon, lat in line) for line in row["lines"]
            ),
            instead=str(row.get("instead") or ""),
        )
        for row in data["trails"]
    ]
    return trails, str(data.get("updated") or "")


@lru_cache(maxsize=1)
def _loaded() -> tuple[tuple[Trail, ...], str]:
    trails, updated = parse(json.loads(GEODATA.read_text()))
    return tuple(trails), updated


def updated() -> str:
    """The day the file was last read: the source's "read at"."""
    return _loaded()[1]


def _windows(trail: Trail, today: date) -> Iterable[tuple[date, date, Season | None]]:
    """(first day, last day, season) from `today` on, in order; season None on a closed day."""
    until = today + timedelta(days=AHEAD_DAYS)
    for year in range(today.year - 1, until.year + 1):
        shut = sorted(date(y, *d) for y in (year, year + 1) for d in trail.closed_days)
        for season in trail.seasons:
            first = date(year, *season.first)
            last = date(year + (season.last < season.first), *season.last)
            if last < today or first > until:
                continue
            for day in shut:
                if first <= day <= last:
                    if first < day:
                        yield first, day - timedelta(days=1), season
                    yield day, day, None
                    first = day + timedelta(days=1)
            if first <= last:
                yield first, last, season


def zones(now: datetime, trails: Iterable[Trail] | None = None) -> list[wz.Zone]:
    """The trails' closures in force now or in the next `AHEAD_DAYS`."""
    out = []
    for trail in _loaded()[0] if trails is None else trails:
        zone = time_zones.zone_of(trail.lines[0])
        today = now.astimezone(zone).date()
        for first, last, season in _windows(trail, today):
            if last < today:
                continue
            daily = None
            if season is not None:
                daily = (
                    season.closes.hour,
                    season.closes.minute,
                    season.opens.hour,
                    season.opens.minute,
                )
            out += [
                wz.Zone(
                    zone_id=f"{SOURCE}-{trail.trail_id}-{first:%Y%m%d}{index:02d}",
                    source=SOURCE,
                    kind=wz.CLOSED,
                    penalty_s=0.0,
                    line=line,
                    road=trail.road,
                    description=trail.reason,
                    start=datetime.combine(first, time(0), zone),
                    end=datetime.combine(last + timedelta(days=1), time(0), zone),
                    reason=trail.reason,
                    title=f"{trail.road}: closed",
                    url=trail.page,
                    on_foot=trail.on_foot,
                    daily=daily,
                )
                for index, line in enumerate(trail.lines)
            ]
    return out


def instead(zone: wz.Zone) -> str:
    """The other way once `zone`'s trail is shut, as its card says it; "" for any other closure."""
    if zone.source != SOURCE:
        return ""
    trail_id = zone.zone_id.removeprefix(f"{SOURCE}-").rpartition("-")[0]
    return next(
        (lang.es(t.instead) for t in _loaded()[0] if t.trail_id == trail_id and t.instead), ""
    )


def closing_soon(zone: wz.Zone, now: datetime, every: Iterable[wz.Zone]) -> bool:
    """Whether an open trail's next closing (`zone`) is within `SIGN_BEFORE`: False while any of
    `every` has it shut already (a night that runs into the next season, or a closed day)."""
    if any(z.source == SOURCE and z.line == zone.line and wz.active(z, now) for z in every):
        return False
    return wz.active(zone, now + SIGN_BEFORE)


def hours_words(way_id: int | None, now: datetime) -> str | None:
    """A trail's hours today, for its road card: "Open 7 am to 5 pm", "Closed today". None for
    any other way."""
    for trail in _loaded()[0]:
        if way_id not in trail.ways:
            continue
        zone = time_zones.zone_of(trail.lines[0])
        day = now.astimezone(zone).date()
        for first, last, season in _windows(trail, day):
            if first <= day <= last:
                if season is None:
                    return "Closed today"
                with time_zones.for_place(trail.lines[0]):
                    opens, closes = (
                        wz.clock_text(datetime.combine(day, at, zone))
                        for at in (season.opens, season.closes)
                    )
                return f"Open {opens} to {closes}"
    return None


def stale(today: date) -> bool:
    return ddot_advisories.stale(updated(), today, STALE_DAYS)


def check_due(today: date) -> list[str]:
    """What to check in the file: that it was not read for a while."""
    if not stale(today):
        return []
    return [f"Trail hours: not updated since {updated() or 'never'}; read each trail's page again"]
