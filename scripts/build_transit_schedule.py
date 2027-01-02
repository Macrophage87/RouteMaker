#!/usr/bin/env python3
"""Compact the region's static GTFS feeds into the transit ride types' schedule (core.transit).

TRANSIT-ASSIST. The API reads one JSON file, `<DATA_ROOT>/tiles/transit/transit-schedule.json`. This
writes it from the GTFS zips `scripts/fetch_transit_gtfs.py` downloads on the host, one per feed
in src/core/transitdata/systems.json (WMATA Metro and Metrobus, MDOT MTA, VRE, the bus agencies,
Pittsburgh Regional Transit and the rest; a system keeps only its `route_types` from a shared
feed), and from the Metro stations, entrances and elevators the repository already
carries (frontend/src/rail-data/):

    python3 scripts/build_transit_schedule.py --feeds ~/rmdata/transit \\
        --out "$DATA_ROOT/tiles/transit/transit-schedule.json"

Each system's zip is looked for in `--feeds` by the name systems.json gives it (`feed.file`); a
system whose zip is missing is reported and left out. `--feed SYSTEM=PATH` names one by hand
(a zip or an unzipped folder: the test fixture's form).

What is kept, and nothing else (core.transit's docstring has the method):

- **the service calendar, day by day:** for each service id, which of the `DAYS` days from
  `--date` it runs, read from calendar.txt and calendar_dates.txt as the feed publishes them, so a
  holiday timetable, a weekend with no service and a planned shutdown published as a service
  change are all exact. Past the window a plan says the timetable needs refreshing. Each
  system also keeps its feed's own last day of regular service (`last_day`, `last_service_day`:
  not the latest date of any service, which a lone holiday or special date after the end would
  be): a feed that ends inside the window is reported, with any service after it, and past that
  day core.transit leaves the system out rather than closed. `first_day` (`first_service_day`)
  is the same for a timetable posted before it starts.
- **stops:** WMATA's Metro stations are the map's 98 (each platform matched to the nearest within
  `MATCH_M`), each with its bike entrance as the map picks it (DC's elevator, else
  OpenStreetMap's, else an entrance; `bike` says whether it is an elevator). Other rail systems'
  stations are their GTFS stations (a platform's parent; with no parent, the platforms of one
  name but for their way, "nb" and "sb", within `PLATFORM_M`: MARC's), `bike` true at every
  one (the owner, 2026-10-12: every station has a ramp or an elevator, and stairs will do in a
  pinch; GTFS `wheelchair_boarding` is not read), but where the system's own rule names the
  stations a bike may use (systems.json `bike.stations_named`), the others are `no_bike`. A
  ferry's docks are kept as stations are, but joined by parent alone. Bus stops are kept as
  they are, `bike` true (the rack is at the curb).
- **patterns:** per stop order of each route, the median run time from its first stop to each
  later one per band of the service day (core.transit.BANDS), and every trip's departure from the
  first stop by service id, with whether the trip takes a bike (systems.json `bike.vehicle`;
  `trip` reads GTFS `bikes_allowed`; `bike.no_routes` names the routes that take none; the bans by
  day and hour, `bike.bans`, go into the file as written, for core.transit_bans to judge), and the
  places in its stop order where riders may not get on (`no_board`) or off (`no_alight`: GTFS
  `pickup_type` and `drop_off_type` 1; a phone-ahead stop, 2 or 3, counts as served), written only
  where there are any. A stop with neither (a yard) is left out, and so are the routes
  systems.json `skip_routes` names (an agency's test routes).
- **GTFS ids:** each stop's GTFS stop ids (`ids`: a station's platforms and parent) and each
  system's kept routes by GTFS route id (`route_ids`), so a realtime feed's predictions, which
  name stops and routes by id, find the stop a card is open for (core.live_arrivals). Where the
  realtime feed goes by the numbers riders see (systems.json `public_ids`: NJ TRANSIT's buses),
  each bus stop's `stop_code` and each route's own name instead.
- **colours:** a rail system's lines by name and their GTFS `route_color` ("Red Line": "#FB1303"),
  or systems.json `colors` where the feed has none; the map's stations and their cards show them.

Times past 24:00 stay on their service day, as GTFS writes them. All are on New York's clock: a feed
whose `agency_timezone` is Central has an hour added and says so (`shift_min`, for the rules that go
by its own clock: rush hour, the bans on bikes), so a trip between two zones adds up. The file is
the agencies' data, derived: it stays on the host and is never committed (docs/SOURCES.md).

Standard library only, so it runs on the host without the virtualenv. The committed fixture
`tests/data/transit/` holds small synthetic feeds this is tested against.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import statistics
import sys
import zipfile
from array import array
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from functools import lru_cache
from operator import itemgetter
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

REPO = Path(__file__).resolve().parents[1]
RAIL_DATA = REPO / "frontend" / "src" / "rail-data"
SYSTEMS = REPO / "src" / "core" / "transitdata" / "systems.json"
SCHEMA = 2
# core.transit.BANDS, restated so the script needs nothing but the standard library;
# tests/test_transit.py holds the two equal.
BANDS = (
    (180, 360, "early morning"),
    (360, 570, "morning rush"),
    (570, 900, "midday"),
    (900, 1140, "evening rush"),
    (1140, 1320, "evening"),
    (1320, 1800, "late night"),  # to 30:00: owl trips past 27:00 included
)
# The calendar window kept, in days from --date. Over a year, though it is rebuilt every few days:
# an agency whose site stops answering then runs on what is held until its own feed's last day. A
# day costs one character a service (45 days to 400: 0.15 MB of a 10 MB file, 2 KB gzipped,
# measured 2026-12-23 on 50 feeds).
DAYS = 400
# Run times are those of the services that run this soon, where there are any: a feed may hold next
# season's timetable too.
RUN_TIME_DAYS = 45
# A feed ending within this many days of --date is reported.
ENDS_SOON_DAYS = 45
MATCH_M = 400.0
# Parentless platforms of one name, but for their way, this close are one station.
PLATFORM_M = 200.0
PLATFORM_WAYS = ("nb", "sb", "eb", "wb")
LINES = ("Red", "Blue", "Orange", "Silver", "Green", "Yellow")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def distance_m(a, b) -> float:
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371008.8 * math.asin(math.sqrt(h))


def _round(point) -> list[float]:
    return [round(point[0], 6), round(point[1], 6)]


# --- Metro stations, from the committed rail data -----------------------------------------


def metro_stations(data: Path = RAIL_DATA) -> list[dict]:
    """The map's Metro stations, each with its bike entrance (the map's rule) and entrances."""
    raw = json.loads((data / "metro-stations.geojson").read_text())["features"]
    found = [
        {
            "name": f["properties"]["NAME"],
            "gis_id": f["properties"]["GIS_ID"],
            "point": f["geometry"]["coordinates"][:2],
            "elevators": [],
            "osm_elevators": [],
            "entrances": [],
        }
        for f in raw
    ]
    for f in json.loads((data / "metro-entrances.geojson").read_text())["features"]:
        point = f["geometry"]["coordinates"][:2]
        nearest = min(found, key=lambda s: distance_m(point, s["point"]))
        kind = (
            "elevators"
            if f["properties"]["DESCRIPTION"] == "Metro Station Elevator"
            else "entrances"
        )
        nearest[kind].append(point)
    by_id = {s["gis_id"]: s for s in found}
    for f in json.loads((data / "metro-osm-elevators.geojson").read_text())["features"]:
        station = by_id.get(f["properties"]["station_gis_id"])
        if station is not None:
            station["osm_elevators"].append(f["geometry"]["coordinates"][:2])
    out = []
    for s in sorted(found, key=lambda s: s["name"]):
        entrance, elevator, others = s["point"], False, []
        for kind, is_elevator in (
            ("elevators", True),
            ("osm_elevators", True),
            ("entrances", False),
        ):
            if s[kind]:
                entrance = min(s[kind], key=lambda p: distance_m(p, s["point"]))
                elevator = is_elevator
                others = [p for p in s[kind] if p != entrance]
                break
        out.append(
            {
                "name": s["name"],
                "point": _round(s["point"]),
                "bike_entrance": _round(entrance),
                # Every entrance of the bike entrance's kind, the map's first: a bike leg rides
                # to and from the one on the rider's side (core.transit `_bike_entrance`). The
                # one nearest the station's centre can be across Route 7 or the Dulles Toll Road
                # from the rider (hunt M5).
                "bike_entrances": [_round(entrance)] + [_round(p) for p in others],
                "bike": elevator,
                "entrances": [
                    _round(p) for p in s["elevators"] + s["osm_elevators"] + s["entrances"]
                ]
                or [_round(s["point"])],
                # Its street elevators the files know: one out where another is known is not a
                # reason to rank the station down (Stephen, 2026-10-21: "several of these have
                # redundant elevators, so if one is down, it's not penalized").
                "street_elevators": len(s["elevators"]) + len(s["osm_elevators"]),
            }
        )
    return out


# --- GTFS ---------------------------------------------------------------------------------


class _Folder:
    """An unzipped feed (a folder of .txt files), read as a zip is: the test fixture's form."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def namelist(self) -> list[str]:
        return sorted(p.name for p in self.path.iterdir())

    def open(self, name: str):
        return (self.path / name).open("rb")

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None


# The most a feed may unzip to: the largest measured is 86 MB (2026-12-23), and Metrobus' is not
# known. zipfile reads no more of a file than its header says, so the headers' sum holds.
MAX_UNZIPPED = 1_000_000_000


def open_feed(path: Path):
    if path.is_dir():
        return _Folder(path)
    feed = zipfile.ZipFile(path)
    size = sum(info.file_size for info in feed.infolist())
    if size > MAX_UNZIPPED:
        feed.close()
        raise ValueError(f"it unzips to {size // 1_000_000} MB, over {MAX_UNZIPPED // 1_000_000}")
    # The Staten Island Ferry zips its files in a folder ("siferry-gtfs_2026.1/stops.txt").
    folder = next((n[: -len("stops.txt")] for n in feed.namelist() if n.endswith("/stops.txt")), "")
    if folder and "stops.txt" not in feed.namelist():
        for info in feed.infolist():
            if info.filename.startswith(folder):
                info.filename = info.filename.removeprefix(folder)
                feed.NameToInfo[info.filename] = info
    return feed


def _rows(feed, name: str):
    if name not in feed.namelist():
        return
    with feed.open(name) as raw:
        # Ride On's holiday rows start with a space (" 3,20261225,1"), so matched no service.
        yield from csv.DictReader(
            io.TextIOWrapper(raw, encoding="utf-8-sig"), skipinitialspace=True
        )


def _columns(feed, name: str, *columns: str) -> Iterable[tuple[str | None, ...]]:
    """Only these columns of each row, None for one the file or the row has not: for stop_times.txt,
    where `_rows` takes twice the time (MBTA's 3.3 million rows: 9 s and 4 s, 2026-12-24)."""
    if name not in feed.namelist():
        return
    with feed.open(name) as raw:
        rows = csv.reader(io.TextIOWrapper(raw, encoding="utf-8-sig"), skipinitialspace=True)
        head = next(rows, [])
        width = len(head)
        place = {name: at for at, name in enumerate(head)}  # the last of a repeated one, as `_rows`
        kept = itemgetter(*(place.get(c, width) for c in columns))
        for row in rows:
            if not row:
                continue
            if len(row) != width:
                row = (row + [None] * width)[:width]
            row.append(None)  # the place of a column the file has not
            yield kept(row)


def _seconds(value: str | None) -> int | None:
    value = (value or "").strip()
    if not value:
        return None
    h, m, s = value.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


def _calendar(feed) -> tuple[list[dict], dict[str, list[tuple[str, str]]]]:
    """calendar.txt's rows, and calendar_dates.txt's (service id, exception type) by date."""
    calendar = list(_rows(feed, "calendar.txt"))
    exceptions: dict[str, list[tuple[str, str]]] = {}
    for row in _rows(feed, "calendar_dates.txt"):
        exceptions.setdefault(row["date"], []).append((row["service_id"], row["exception_type"]))
    return calendar, exceptions


def _active(calendar, exceptions, day: date) -> set[str]:
    """The service ids that run on `day`, calendar.txt's with calendar_dates.txt's changes."""
    key = day.strftime("%Y%m%d")
    active = {
        row["service_id"]
        for row in calendar
        if row["start_date"] <= key <= row["end_date"] and row[WEEKDAYS[day.weekday()]] == "1"
    }
    for service, exception in exceptions.get(key, []):
        if exception == "1":
            active.add(service)
        elif exception == "2":
            active.discard(service)
    return active


def _nth_weekday(day: date, weekday: int, nth: int) -> bool:
    """Whether `day` is its month's nth such weekday (Monday is 0); -1 is the last."""
    if day.weekday() != weekday:
        return False
    return (
        (day + timedelta(days=7)).month != day.month if nth < 0 else (day.day - 1) // 7 == nth - 1
    )


# The holidays systems.json `no_service.days` may name.
HOLIDAYS = {
    "New Year's Day": lambda d: (d.month, d.day) == (1, 1),
    "Memorial Day": lambda d: d.month == 5 and _nth_weekday(d, 0, -1),
    "July 4": lambda d: (d.month, d.day) == (7, 4),
    "Labor Day": lambda d: d.month == 9 and _nth_weekday(d, 0, 1),
    "Thanksgiving": lambda d: d.month == 11 and _nth_weekday(d, 3, 4),
    "Christmas": lambda d: (d.month, d.day) == (12, 25),
}


def service_calendar(
    feed, start: date, days: int = DAYS, no_service: Iterable[str] = ()
) -> dict[str, str]:
    """Each service id that runs in the window: a string of `days` 0s and 1s from `start`.
    Nothing runs on a `no_service` holiday (`HOLIDAYS`), whatever the feed says."""
    closed = [HOLIDAYS[name] for name in no_service]
    calendar, exceptions = _calendar(feed)
    ids = {row["service_id"] for row in calendar}
    ids |= {sid for rows in exceptions.values() for sid, _e in rows}
    bits = {sid: ["0"] * days for sid in ids}
    for offset in range(days):
        day = start + timedelta(days=offset)
        if any(is_closed(day) for is_closed in closed):
            continue
        for service in _active(calendar, exceptions, day):
            bits[service][offset] = "1"
    return {sid: "".join(b) for sid, b in sorted(bits.items()) if "1" in b}


# A feed's regular service, for its last day (`last_service_day`): a day is a service day when it
# runs at least `REGULAR_DAY_SHARE` of a usual day's trips, and the regular timetable runs to
# the last service day whose week (it and the six days before) holds at least
# `REGULAR_WEEK_SHARE` of a usual week's service days.
REGULAR_DAY_SHARE = 0.25
REGULAR_WEEK_SHARE = 0.5
# A feed's days are counted this far each side of the build's first: some end on 9999-12-31.
COUNTED = timedelta(days=5 * 366)


def daily_trips(feed, near: date | None = None) -> dict[date, int]:
    """The trips that run each day of the feed's whole span, from calendar.txt and
    calendar_dates.txt, by trips.txt's service ids (a feed with no trips.txt counts each service
    once), within `COUNTED` of `near` (default today). Days with none are left out."""
    calendar, exceptions = _calendar(feed)
    trips: dict[str, int] = {}
    for row in _rows(feed, "trips.txt"):
        trips[row["service_id"]] = trips.get(row["service_id"], 0) + 1
    keys = [row["start_date"] for row in calendar] + [row["end_date"] for row in calendar]
    keys += [key for key, rows in exceptions.items() if any(e == "1" for _s, e in rows)]
    if not keys:
        return {}
    near = near or date.today()
    first = max(datetime.strptime(min(keys), "%Y%m%d").date(), near - COUNTED)
    last = min(datetime.strptime(max(keys), "%Y%m%d").date(), near + COUNTED)
    daily: dict[date, int] = {}
    day = first
    while day <= last:
        active = _active(calendar, exceptions, day)
        count = sum(trips.get(sid, 0) for sid in active) if trips else len(active)
        if count:
            daily[day] = count
        day += timedelta(days=1)
    return daily


def last_service_day(feed, daily: dict[date, int] | None = None) -> date | None:
    """The last day of the feed's regular service. None for a feed with no service at all.

    Not the latest date of any service: that was `max()` over calendar.txt's end dates and every
    date calendar_dates.txt adds, so one late date (MARC's Thanksgiving `WE,20261126,1` after a
    timetable ending 2026-10-20, a special-event service, one service id with a far end date)
    hid the real end. Inside the window the regular services' bits then went to 0, and the
    system stayed "covered" with no trips: every station struck through as "no MARC service
    today" on an ordinary weekday, and the freshness alert quiet (hunt M1). Here a day counts
    only if it runs a fair share of a usual day's trips (`REGULAR_DAY_SHARE`) inside a week of
    regular service (`REGULAR_WEEK_SHARE`), so a lone holiday or a few special trips after the
    end are not the end. `stray_service_days` lists what runs after it, for the build's warning.
    """
    daily = daily_trips(feed) if daily is None else daily
    if not daily:
        return None
    # A usual day's trips: the day the median trip runs on, not the median day, which a long
    # tail of a few special trips a day would make (one day of 2 trips is as many days as one of
    # 40, but not as many trips).
    counts = sorted(daily.values())
    half, running = sum(counts) / 2, 0
    typical = next(count for count in counts if (running := running + count) >= half)
    busy = sorted(day for day, count in daily.items() if count >= REGULAR_DAY_SHARE * typical)
    busy_set = set(busy)

    def week(day: date) -> int:
        return sum(day - timedelta(days=back) in busy_set for back in range(7))

    usual = statistics.median(week(day) for day in busy)
    return next(day for day in reversed(busy) if week(day) >= REGULAR_WEEK_SHARE * usual)


def first_service_day(daily: dict[date, int]) -> date | None:
    """The first day of the feed's service (`daily_trips`): the first whose week (it and the six
    after) has at least `REGULAR_WEEK_SHARE` of a usual week's days, so a lone special day long
    before the start is not it. Any trips count: a light week, such as a holiday one, is service."""
    if not daily:
        return None

    def week(day: date) -> int:
        return sum(day + timedelta(days=ahead) in daily for ahead in range(7))

    usual = statistics.median(week(day) for day in daily)
    return next(day for day in sorted(daily) if week(day) >= REGULAR_WEEK_SHARE * usual)


def stray_service_days(daily: dict[date, int], last_day: date | None) -> list[date]:
    """The days with service after the regular timetable's last day: left out of plans."""
    return sorted(day for day in daily if last_day is not None and day > last_day)


def line_name(long: str) -> str:
    """MDOT MTA's MARC long name, "PENN - WASHINGTON", as the line's name: "Penn Line"; a long
    name already a line's ("Penn Line") stays."""
    if " - " not in long:
        return long
    first = long.split(" - ")[0].strip()
    return f"{first.title()} Line" if first else long


def route_names(feed, metro: bool, long_first: bool = False, line: bool = False) -> dict[str, str]:
    """Each route's name as a step says it. `long_first` (systems.json `route_name` long): the
    GTFS long name before the short one, for a system whose short names are numbers (VRE).
    `line` (`route_name` line): the line named from the long name's first part, for a system
    whose short name is the same for every route (MARC's is "MARC")."""
    out = {}
    for row in _rows(feed, "routes.txt"):
        short = (row.get("route_short_name") or "").strip()
        long = (row.get("route_long_name") or "").strip()
        if metro:
            words = f"{row['route_id']} {short} {long}".lower()
            colour = next((c for c in LINES if c.lower() in words), None)
            out[row["route_id"]] = (
                f"{colour} Line" if colour else (long or short or row["route_id"])
            )
        elif line and line_name(long):
            out[row["route_id"]] = line_name(long)
        elif long_first:
            # PRT writes its lines in capitals ("RED LINE"): said "Red Line".
            spoken = long.title() if long and long == long.upper() else long
            out[row["route_id"]] = spoken or short or row["route_id"]
        else:
            out[row["route_id"]] = short or long or row["route_id"]
    return out


_HEX = re.compile(r"^[0-9a-fA-F]{6}$")
# Feeds that leave route_color unset often write white or black for every route: no line colour.
_PLACEHOLDER = {"FFFFFF", "000000"}
# Systems whose stations the map draws itself, in its own colours (frontend/src/rail-data: Metro's
# lines, the Penn Line): their cards and diamonds take no feed colour, so map and card agree.
_MAP_DRAWN = {"wmata-rail", "marc"}


def route_colours(feed, names: dict[str, str], used: set[str], config: dict) -> dict[str, str]:
    """A rail system's lines by name, each its GTFS `route_color` as "#RRGGBB" (PRT's "RED LINE":
    "#FB1303"), only the names a kept pattern runs (`used`). systems.json `colors` (name: hex,
    with `colors_source`) stands in where the feed gives a line none. A bus's route colours are
    left out: its stops are rings, and its routes many."""
    if config["mode"] == "bus" or config.get("id") in _MAP_DRAWN:
        return {}
    out: dict[str, str] = {}
    for row in _rows(feed, "routes.txt"):
        name = names.get(row["route_id"])
        colour = (row.get("route_color") or "").strip().lstrip("#").upper()
        if name in used and name not in out and _HEX.match(colour) and colour not in _PLACEHOLDER:
            out[name] = f"#{colour}"
    if len(out) > 1 and len(set(out.values())) == 1:
        out = {}  # one colour for every line is the feed's default, not the lines' own
    for name, colour in (config.get("colors") or {}).items():
        if name in used and name not in out and _HEX.match(colour.lstrip("#")):
            out[name] = f"#{colour.lstrip('#').upper()}"
    return dict(sorted(out.items()))


# The schedule's one clock (core.transit.ZONE): every system's minutes are New York's.
SCHEDULE_ZONE = ZoneInfo("America/New_York")


def zone_shift_min(feed, day: date) -> int:
    """Minutes to add to the feed's times to have them on `SCHEDULE_ZONE`'s clock: 60 for a feed
    in Central time, 0 for an Eastern one. GTFS times are all in agency.txt's `agency_timezone`,
    at stops across a zone line too. Both clocks change on the same nights and a service day
    counts from noon less 12 hours, so it is the same every day of the year."""
    row = next(_rows(feed, "agency.txt"), None) or {}
    name = (row.get("agency_timezone") or "").strip()
    try:
        zone = ZoneInfo(name) if name else SCHEDULE_ZONE
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError(f"agency.txt's agency_timezone is not a time zone: {name!r}") from None
    noon = datetime(day.year, day.month, day.day, 12)
    behind = noon.replace(tzinfo=zone).timestamp() - noon.replace(tzinfo=SCHEDULE_ZONE).timestamp()
    return round(behind / 60)


def band_index(minute: float) -> int | None:
    for index, (start, end, _name) in enumerate(BANDS):
        if start <= minute < end:
            return index
    return None


def kept_routes(feed, config: dict) -> tuple[set[str] | None, set[str]]:
    """The route ids a system keeps from its feed, and those whose trips take no bike.

    systems.json `route_types`: only routes of these GTFS route types (one agency's feed can hold
    several systems: PRT's buses, its light rail and its inclines). None keeps every route.
    `bike.no_routes`: a pattern matched in full against a route's short name (else its id), for
    the routes whose buses carry no bike by the agency's own rule (OmniRide's commuter Express);
    their trips are kept for the walking ride types, with no bike.
    `skip_routes`: a pattern matched the same way, for routes in the feed that no rider can take
    (Fairfax Connector's test routes)."""
    types = {str(t) for t in config.get("route_types") or ()}
    no_bike = config["bike"].get("no_routes")
    pattern = re.compile(no_bike) if no_bike else None
    skip = re.compile(config["skip_routes"]) if config.get("skip_routes") else None
    kept: set[str] | None = set() if types or skip else None
    without: set[str] = set()
    for row in _rows(feed, "routes.txt"):
        route = row["route_id"]
        short = (row.get("route_short_name") or "").strip() or route
        if (
            kept is not None
            and (not types or (row.get("route_type") or "").strip() in types)
            and not (skip and skip.fullmatch(short))
        ):
            kept.add(route)
        if pattern is not None and pattern.fullmatch(short):
            without.add(route)
    return kept, without


def _bike_of(rule: str, row: dict) -> int:
    if rule == "trip":
        return 1 if (row.get("bikes_allowed") or "").strip() == "1" else 0
    return 0 if rule == "none" else 1


def interpolated(rows: list[tuple]) -> list[tuple[int, str, int]]:
    """A trip's stop times with the stops that are not timepoints (blank times, which GTFS
    allows between two timed stops) given times between their timed neighbours: by
    shape_dist_traveled where the feed has it, else evenly by stop. Untimed stops before the first
    timed one or after the last are dropped (nothing to interpolate from)."""
    timed = [i for i, r in enumerate(rows) if r[2] is not None]
    out = []
    for i, (seq, stop_id, seconds, distance) in enumerate(rows):
        if seconds is None:
            before = max((t for t in timed if t < i), default=None)
            after = min((t for t in timed if t > i), default=None)
            if before is None or after is None:
                continue
            a, b = rows[before], rows[after]
            if distance is not None and a[3] is not None and b[3] is not None and b[3] > a[3]:
                share = (distance - a[3]) / (b[3] - a[3])
            else:
                share = (i - before) / (after - before)
            seconds = round(a[2] + (b[2] - a[2]) * min(1.0, max(0.0, share)))
        out.append((seq, stop_id, seconds))
    return out


def _barred(value: str | None) -> bool:
    """A stop time's `pickup_type` or `drop_off_type`: 1 is none there; blank is as usual, and a
    phone-ahead stop (2, 3) is served."""
    return (value or "").strip() == "1"


def patterns(
    feed,
    services: dict[str, str],
    names,
    stop_key,
    bike_rule: str,
    routes: set[str] | None = None,
    no_bike: frozenset[str] | set[str] = frozenset(),
    shift_min: int = 0,
) -> list[dict]:
    """Per (route, stop order, where riders get on and off): median runs per band, and each trip's
    first departure (minutes of the service day, times two, plus 1 where it takes a bike) by
    service id.

    `stop_key` maps a GTFS stop id to the output's stop index, or None to drop the stop.
    `routes` (`kept_routes`): only these route ids' trips, None for all; `no_bike`: route ids
    whose trips take no bike; `shift_min`: `zone_shift_min`, added to every departure.
    """

    def wanted(row) -> bool:
        return row["service_id"] in services and (routes is None or row["route_id"] in routes)

    trips = {
        row["trip_id"]: (
            row["route_id"],
            row["service_id"],
            0 if row["route_id"] in no_bike else _bike_of(bike_rule, row),
        )
        for row in _rows(feed, "trips.txt")
        if wanted(row)
    }
    shape_of = {
        row["trip_id"]: (row.get("shape_id") or "").strip()
        for row in _rows(feed, "trips.txt")
        if wanted(row)
    }
    # Each trip's stop times, four numbers a stop: sequence, stop (its place in `stop_at`),
    # seconds, distance; NaN for none.
    times: dict[str, array] = {}
    stop_at: dict[str, int] = {}
    # (trip, stop sequence) -> (riders may get on, and off), where they may not do both
    limits: dict[tuple[str, int], tuple[bool, bool]] = {}
    # Each clock time is worked out once: a big city's feed repeats them a million times over.
    clock = lru_cache(maxsize=None)(_seconds)
    for trip, departs, arrives, stop_id, sequence, along, pickup, drop_off in _columns(
        feed,
        "stop_times.txt",
        "trip_id",
        "departure_time",
        "arrival_time",
        "stop_id",
        "stop_sequence",
        "shape_dist_traveled",
        "pickup_type",
        "drop_off_type",
    ):
        if trip not in trips:
            continue
        seconds = clock(departs)
        if seconds is None:
            seconds = clock(arrives)
        distance = (along or "").strip()
        no_on, no_off = _barred(pickup), _barred(drop_off)
        if no_on or no_off:
            limits[trip, int(sequence)] = (not no_on, not no_off)
        # Numbers, not Python objects: Metrobus has 2.5 million stop times.
        times.setdefault(trip, array("d")).extend(
            (
                int(sequence),
                stop_at.setdefault(stop_id, len(stop_at)),
                math.nan if seconds is None else seconds,
                float(distance) if distance else math.nan,
            )
        )
    stop_ids = list(stop_at)
    repeat: dict[str, list[tuple[int, int, int]]] = {}
    for row in _rows(feed, "frequencies.txt"):
        repeat.setdefault(row["trip_id"], []).append(
            (_seconds(row["start_time"]), _seconds(row["end_time"]), int(row["headway_secs"]))
        )
    # (name, stops, no_board, no_alight) ->
    # {"runs": band -> [runs], "later" the same, "trips": service -> [encoded departures]}
    found: dict[tuple, dict] = {}
    for trip in list(times):
        packed = times.pop(trip)
        raw = [
            (int(seq), stop_ids[int(at)], None if t != t else int(t), None if d != d else d)
            for seq, at, t, d in zip(*[iter(packed)] * 4, strict=True)
        ]
        raw.sort(key=lambda r: r[0])
        rows = interpolated(raw)
        route, service, bike = trips[trip]
        stops, deps, served = [], [], []
        for seq, stop_id, seconds in rows:
            key = stop_key(stop_id)
            on, off = limits.get((trip, seq), (True, True))
            if key is None or not (on or off):
                continue
            if stops and stops[-1] == key:
                served[-1] = (served[-1][0] or on, served[-1][1] or off)
                continue
            stops.append(key)
            deps.append(seconds)
            served.append((on, off))
        if len(stops) < 2:
            continue
        # Nobody gets off at the first stop or on at the last, whether or not the feed says so.
        no_board = tuple(i for i, (on, _off) in enumerate(served[:-1]) if not on)
        no_alight = tuple(i for i, (_on, off) in enumerate(served) if i and not off)
        runs = array("i", (d - deps[0] for d in deps))
        starts = [deps[0]]
        if trip in repeat:
            # From the trip's first stop in the feed, which may be one left out above.
            lead = deps[0] - rows[0][2]
            starts = [
                t + lead for begin, end, every in repeat[trip] for t in range(begin, end, every)
            ]
        pattern = found.setdefault(
            (names.get(route, route), tuple(stops), no_board, no_alight),
            {"runs": {}, "later": {}, "trips": {}, "shape": ""},
        )
        # The first trip's track that names one: the pattern's line on the map (shapes.txt).
        if not pattern["shape"] and shape_of.get(trip):
            pattern["shape"] = shape_of[trip]
        for first in (start + shift_min * 60 for start in starts):
            # A trip that starts before 3 am of its own service day (SEPTA's) is a late-night one:
            # a pattern of such trips alone had no run times, and every plan near it failed.
            band = band_index(first / 60)
            if band is None:
                band = len(BANDS) - 1
            soon = "1" in services[service][:RUN_TIME_DAYS]
            pattern["runs" if soon else "later"].setdefault(band, []).append(runs)
            pattern["trips"].setdefault(service, []).append((first // 60) * 2 + bike)
    out = []
    for (name, stops, no_board, no_alight), found_pattern in sorted(found.items()):
        runs = []
        for index in range(len(BANDS)):
            rows = found_pattern["runs"].get(index) or found_pattern["later"].get(index)
            runs.append(
                [round(statistics.median(r[i] for r in rows)) for i in range(len(stops))]
                if rows
                else None
            )
        out.append(
            {
                "route": name,
                "stops": list(stops),
                "runs": runs,
                "trips": {
                    sid: sorted(deps) for sid, deps in sorted(found_pattern["trips"].items())
                },
                **({"no_board": list(no_board)} if no_board else {}),
                **({"no_alight": list(no_alight)} if no_alight else {}),
                **({"shape_id": found_pattern["shape"]} if found_pattern["shape"] else {}),
            }
        )
    return out


# --- Track shapes (shapes.txt) ------------------------------------------------------------

# A shape is drawn to within this of the agency's line (metres), keeping each stop's point.
SHAPE_TOLERANCE_M = 8.0
# A stop farther than this from its pattern's shape: the shape is not that pattern's, left out.
SHAPE_STOP_M = 400.0


def shapes(feed, wanted: set[str]) -> dict[str, list[tuple[float, float]]]:
    """The wanted shapes' points in order (shapes.txt, by shape_pt_sequence); none where the
    feed has no shapes.txt."""
    if "shapes.txt" not in feed.namelist():
        return {}
    found: dict[str, list[tuple[int, tuple[float, float]]]] = {}
    for row in _rows(feed, "shapes.txt"):
        sid = row["shape_id"]
        if sid in wanted:
            point = (float(row["shape_pt_lon"]), float(row["shape_pt_lat"]))
            found.setdefault(sid, []).append((int(row["shape_pt_sequence"]), point))
    return {sid: [p for _seq, p in sorted(rows)] for sid, rows in found.items()}


def _simplified(points: list, tolerance_m: float) -> list:
    """Douglas-Peucker on a short stretch, both ends kept (metres, by a local flat projection)."""
    if len(points) <= 2:
        return list(points)
    lat = math.radians(points[0][1])
    sx, sy = 111_320.0 * math.cos(lat), 110_540.0

    def off(p, a, b) -> float:
        ax, ay, bx, by = a[0] * sx, a[1] * sy, b[0] * sx, b[1] * sy
        px, py = p[0] * sx, p[1] * sy
        dx, dy = bx - ax, by - ay
        length = dx * dx + dy * dy
        t = 0.0 if length == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length))
        return math.hypot(px - ax - t * dx, py - ay - t * dy)

    worst, at = 0.0, 0
    for i in range(1, len(points) - 1):
        d = off(points[i], points[0], points[-1])
        if d > worst:
            worst, at = d, i
    if worst <= tolerance_m:
        return [points[0], points[-1]]
    return _simplified(points[: at + 1], tolerance_m)[:-1] + _simplified(points[at:], tolerance_m)


def _onto(a, b, p) -> tuple[float, float]:
    """Where `p` falls on the segment a-b (0 to 1) and how far it is from it (metres)."""
    lat = math.radians(p[1])
    sx, sy = 111_320.0 * math.cos(lat), 110_540.0
    ax, ay, bx, by, px, py = a[0] * sx, a[1] * sy, b[0] * sx, b[1] * sy, p[0] * sx, p[1] * sy
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    t = 0.0 if length == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length))
    return t, math.hypot(px - ax - t * dx, py - ay - t * dy)


# Past the best place found for a stop, the search ends once the track is this much farther off:
# a loop or an out-and-back coming near the stop again later is not taken for it.
SHAPE_LEAVE_M = 500.0


def shape_cuts(line: list, stops: list) -> tuple[list[list[float]], list[int]] | None:
    """A pattern's track (Stephen, 2026-11-04: "Can't you find the shape files for the routes?"):
    the shape from its first stop to its last, through each stop's own point, simplified, and the
    index of each stop's point in it, so a ride from one stop to another is a slice. Each stop is
    placed on the nearest segment not behind the stop before it, the first pass by it (the search
    ends once the track has left it). None where a stop is over SHAPE_STOP_M from the shape (not
    this pattern's track) or the shape is too short."""
    if len(line) < 2 or len(stops) < 2:
        return None
    placed: list[tuple[int, float]] = []
    seg, frac = 0, 0.0
    for stop in stops:
        best, best_d = None, math.inf
        for i in range(seg, len(line) - 1):
            t, d = _onto(line[i], line[i + 1], stop)
            if i == seg and t < frac:
                t, d = frac, distance_m(stop, _along(line[i], line[i + 1], frac))
            if d < best_d:
                best, best_d = (i, t), d
            elif best_d <= SHAPE_STOP_M and d > best_d + SHAPE_LEAVE_M:
                break
        if best is None or best_d > SHAPE_STOP_M:
            return None
        placed.append(best)
        seg, frac = best
    points: list[list[float]] = [_round(stops[0])]
    cuts: list[int] = [0]
    for k in range(1, len(stops)):
        (i1, _t1), (i2, _t2) = placed[k - 1], placed[k]
        between = [stops[k - 1], *line[i1 + 1 : i2 + 1], stops[k]]
        kept = _simplified(between, SHAPE_TOLERANCE_M)
        points.extend(_round(p) for p in kept[1:])
        cuts.append(len(points) - 1)
    return points, cuts


def _along(a, b, t: float) -> tuple[float, float]:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _stops(feed) -> dict[str, dict]:
    return {row["stop_id"]: row for row in _rows(feed, "stops.txt")}


def _point(row) -> tuple[float, float]:
    return (float(row["stop_lon"]), float(row["stop_lat"]))


def _point_of(row: dict) -> tuple[float, float]:
    """An output stop's place: its "point" (a GTFS row's own place where it has none)."""
    if "point" in row:
        return (float(row["point"][0]), float(row["point"][1]))
    return _point(row)


def _add_id(stops: _Stops, index: int, stop_id: str) -> None:
    """An output stop's GTFS stop ids (`ids`): a realtime feed's predictions name a stop by its
    GTFS id, and core.live_arrivals finds the card's stop by it."""
    ids = stops.rows[index].setdefault("ids", [])
    if stop_id not in ids:
        ids.append(stop_id)


class _Stops:
    """The output's stop list, shared by every system."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, row: dict) -> int:
        self.rows.append(row)
        return len(self.rows) - 1


def metro_stop_key(feed, stops: _Stops, system: int, report: list[str], data: Path):
    """WMATA's platforms, matched to the map's stations by position."""
    first = len(stops.rows)
    for station in metro_stations(data):
        stops.add({**station, "system": system})
    station_rows = stops.rows[first:]
    rows = _stops(feed)
    keys: dict[str, int | None] = {}
    for stop_id, row in rows.items():
        parent = rows.get(row.get("parent_station") or "", row)
        point = _point(parent)
        index, best = min(
            ((i, distance_m(point, s["point"])) for i, s in enumerate(station_rows)),
            key=lambda t: t[1],
        )
        if best <= MATCH_M:
            keys[stop_id] = first + index
            _add_id(stops, first + index, stop_id)
        else:
            keys[stop_id] = None
            if row.get("location_type", "0") in ("", "0"):
                report.append(
                    f"metro stop {stop_id} ({row.get('stop_name')}) matches no map station"
                )
    return keys.get


def _platform_station(name: str) -> str:
    """A platform's station when the feed has no parent: "PENN STATION MARC nb" -> "PENN STATION
    MARC" (MDOT MTA's MARC feed lists each station once per way)."""
    words = name.strip().split()
    return " ".join(words[:-1]) if len(words) > 1 and words[-1] in PLATFORM_WAYS else name.strip()


def _side_key(name: str) -> str:
    """The name a parentless platform shares with its station's other side: its station's name
    without a closing "STATION" (PRT names one side "KILLARNEY", the other "KILLARNEY STATION")."""
    base = _platform_station(name)
    return base[: -len(" STATION")] if base.upper().endswith(" STATION") else base


def station_stop_key(
    feed, stops: _Stops, system: int, bike_named: str | None = None, sides_by_name: bool = True
):
    """A rail system's stations: each platform goes to its parent station, or with no parent, to
    the station of its name without its way ("nb", "sb") or a closing "STATION" within
    `PLATFORM_M`.

    `bike_named` (systems.json `bike.stations_named`): a bike boards and leaves only at the
    stations whose GTFS name this pattern finds on any of its platforms (PRT: bikes on and off
    the T only at its high-platform stations); every other station is `no_bike`.

    `sides_by_name`: whether parentless platforms join by name. Not a ferry's: a zip shared with
    buses has a pole named as the pier it stands by, and the dock would move to it."""
    named = re.compile(bike_named) if bike_named else None
    rows = _stops(feed)
    keys: dict[str, int] = {}
    entrances: dict[str, list] = {}
    # A parentless platform's station name -> the first such platform's id (its station)
    sides: dict[str, str] = {}
    # SEPTA's M calls at an "Employee Platform - Employees Only": no rider can use it.
    rows = {
        i: r for i, r in rows.items() if "employees only" not in (r.get("stop_name") or "").lower()
    }
    for row in rows.values():
        if row.get("location_type") == "2" and row.get("parent_station"):
            entrances.setdefault(row["parent_station"], []).append(_round(_point(row)))
    for stop_id, row in sorted(rows.items()):
        if row.get("location_type", "0") not in ("", "0"):
            continue
        parent_id = row.get("parent_station") or ""
        parent = rows.get(parent_id)
        station_id = parent_id if parent else stop_id
        if not parent and sides_by_name:
            base = _side_key(row.get("stop_name") or "")
            first = sides.setdefault(base, stop_id)
            if distance_m(_point(rows[first]), _point(row)) <= PLATFORM_M:
                station_id = first
        if station_id not in keys:
            place = parent or row
            point = _round(_point(place))
            keys[station_id] = stops.add(
                {
                    "name": (
                        (place.get("stop_name") or "").strip()
                        if parent
                        else _platform_station(place.get("stop_name") or "")
                    ),
                    "point": point,
                    "bike_entrance": point,
                    # Every station takes a bike (the owner, 2026-10-12: "I believe all
                    # stations have ways to board with either ramps or elevators. Most people
                    # can carry bikes up and down stairs in a pinch."); the system's own rule
                    # still says which trips do.
                    "bike": True,
                    "entrances": entrances.get(station_id) or [point],
                    "system": system,
                    **(
                        {"no_bike": True}
                        if named is not None and not named.search(place.get("stop_name") or "")
                        else {}
                    ),
                }
            )
        elif not parent and named is not None and named.search(row.get("stop_name") or ""):
            # Another platform of the station is named as one a bike may use: so is the station.
            stops.rows[keys[station_id]].pop("no_bike", None)
        keys[stop_id] = keys[station_id]
        # A realtime feed names the platform, or now and then its parent station.
        _add_id(stops, keys[stop_id], stop_id)
        if parent:
            _add_id(stops, keys[stop_id], parent_id)
    return keys.get


def bus_stop_key(feed, stops: _Stops, system: int, public_ids: bool = False):
    keys: dict[str, int] = {}
    for stop_id, row in sorted(_stops(feed).items()):
        if row.get("location_type", "0") not in ("", "0"):
            continue
        point = _round(_point(row))
        code = (row.get("stop_code") or "").strip()
        keys[stop_id] = stops.add(
            {
                "name": (row.get("stop_name") or "").strip(),
                "point": point,
                "bike_entrance": point,
                "bike": True,
                "entrances": [point],
                "system": system,
                "ids": ([code] if code else []) if public_ids else [stop_id],
            }
        )
    return keys.get


def _source(path: Path) -> dict:
    files = sorted(path.iterdir()) if path.is_dir() else [path]
    digest = hashlib.sha256()
    for file in files:
        digest.update(file.read_bytes())
    return {
        "file": path.name,
        "bytes": sum(f.stat().st_size for f in files),
        "sha256": digest.hexdigest(),
    }


def load_systems(path: Path = SYSTEMS) -> list[dict]:
    return json.loads(path.read_text())["systems"]


def build(
    feeds: dict[str, Path],
    start: date,
    data: Path = RAIL_DATA,
    systems_path: Path = SYSTEMS,
    days: int = DAYS,
) -> tuple[dict, list[str]]:
    report: list[str] = []
    stops = _Stops()
    systems, services, all_patterns = [], [], []
    for config in load_systems(systems_path):
        path = feeds.get(config["id"])
        if path is None:
            typical = " (the API runs Metro on its typical timetable)"
            report.append(
                f"{config['id']}: no feed given, left out"
                + (typical if config.get("stations") == "wmata-map" else "")
            )
            continue
        system = len(systems)
        with open_feed(path) as feed:
            no_service = (config.get("no_service") or {}).get("days", ())
            calendar = service_calendar(feed, start, days, no_service)
            if not calendar:
                report.append(f"{config['id']}: no service in the {days} days from {start}")
            # Past it the system is "not covered", not closed (core.transit.load leaves it out
            # and says so), and the freshness alert counts down to the earliest such end.
            daily = daily_trips(feed, start)
            first_day = first_service_day(daily)
            last_day = last_service_day(feed, daily)
            window_end = start + timedelta(days=min(days, ENDS_SOON_DAYS) - 1)
            if last_day is not None and last_day < window_end:
                stray = stray_service_days(daily, last_day)
                report.append(
                    f"{config['id']}: its timetable ends {last_day}, before {window_end}; it is"
                    " left out of plans after that: fetch a newer feed"
                    + (
                        f" (service on {len(stray)} later day(s), the last {stray[-1]}, such as a"
                        " holiday or special date, is left out with it)"
                        if stray
                        else ""
                    )
                )
            first_service = len(services)
            index = {sid: first_service + i for i, sid in enumerate(calendar)}
            services.extend({"system": system, "days": bits} for bits in calendar.values())
            if config.get("stations") == "wmata-map":
                key = metro_stop_key(feed, stops, system, report, data)
            elif config["mode"] == "bus":
                key = bus_stop_key(feed, stops, system, bool(config.get("public_ids")))
            else:
                key = station_stop_key(
                    feed,
                    stops,
                    system,
                    config["bike"].get("stations_named"),
                    sides_by_name=config["mode"] != "ferry",
                )
            routes, no_bike = kept_routes(feed, config)
            shift_min = zone_shift_min(feed, start)
            names = route_names(
                feed,
                metro=config.get("stations") == "wmata-map",
                long_first=config.get("route_name") == "long",
                line=config.get("route_name") == "line",
            )
            # A line the agency's riders know by another name (systems.json `lines_said`).
            said = config.get("lines_said") or {}
            names = {rid: said.get(name, name) for rid, name in names.items()}
            found = patterns(
                feed,
                calendar,
                names,
                key,
                config["bike"]["vehicle"],
                routes,
                no_bike,
                shift_min,
            )
            # Rail's tracks (a bus runs the streets the map shows already; its shapes would be
            # most of the file).
            tracks = (
                shapes(feed, {p["shape_id"] for p in found if p.get("shape_id")})
                if config["mode"] != "bus"
                else {}
            )
            colours = route_colours(feed, names, {p["route"] for p in found}, config)
            # Each kept route's GTFS id and its name: a realtime prediction names its route by id.
            running = {p["route"] for p in found}
            route_ids = {
                rid: name
                for rid, name in sorted(names.items())
                if (routes is None or rid in routes) and name in running
            }
            if config.get("public_ids"):
                route_ids = {name: name for name in route_ids.values()}
        drawn = 0
        for pattern in found:
            line = tracks.get(pattern.pop("shape_id", ""), [])
            cut = shape_cuts(line, [_point_of(stops.rows[s]) for s in pattern["stops"]])
            if cut is not None:
                pattern["shape"], pattern["cuts"] = cut
                drawn += 1
        if tracks:
            report.append(f"{config['id']}: {drawn} of {len(found)} patterns follow their track")
        # A `trip` rule reads the feed's `bikes_allowed`: a feed that stops saying it takes the
        # bike off every trip, so say so (systems.json: use `all` where the agency's rule allows).
        if (
            config["bike"]["vehicle"] == "trip"
            and found
            and not any(d % 2 for p in found for deps in p["trips"].values() for d in deps)
        ):
            report.append(
                f"{config['id']}: no trip says bikes_allowed 1, so a bike boards none of its"
                " trips: check the feed or set bike.vehicle in systems.json"
            )
        # A ban that names a station or a line the feed does not have bars nothing: say so.
        said = {stops.rows[i]["name"] for p in found for i in p["stops"]}
        said |= {p["route"] for p in found}
        for ban in config["bike"].get("bans", ()) if found else ():
            named = [n for key in ("arriving", "leaving", "routes") for n in ban.get(key, ())]
            if lost := [n for n in named if n not in said]:
                report.append(
                    f"{config['id']}: a bike ban names {', '.join(lost)}, not in the feed: fix"
                    " bike.bans in systems.json"
                )
        # The owner, 2026-12-20: "Each line should have a color": a kept rail line left without
        # one (the feed gives none, systems.json `colors` names none) is drawn in fallback green. A
        # dock has a mark of its own, whatever its lines' colours.
        if config["mode"] not in ("bus", "ferry") and config["id"] not in _MAP_DRAWN:
            bare = sorted({p["route"] for p in found} - set(colours))
            if bare:
                report.append(
                    f"{config['id']}: no colour for {', '.join(bare)}: add it to systems.json"
                    " `colors` (with `colors_source`)"
                )
        for pattern in found:
            pattern["system"] = system
            pattern["trips"] = {str(index[sid]): deps for sid, deps in pattern["trips"].items()}
        all_patterns.extend(found)
        if not found:
            report.append(f"{config['id']}: no patterns")
        systems.append(
            {
                **{k: config[k] for k in ("id", "name", "operator", "mode", "words", "credit")},
                "idle_notes": config.get("idle_notes", False),
                "bike": config["bike"],
                **({"colors": colours} if colours else {}),
                **({"route_ids": route_ids} if route_ids else {}),
                **({"public_ids": True} if config.get("public_ids") else {}),
                **({"shift_min": shift_min} if shift_min else {}),
                "source": _source(path),
                **({"first_day": first_day.isoformat()} if first_day is not None else {}),
                **({"last_day": last_day.isoformat()} if last_day is not None else {}),
            }
        )
    # Only the stops a pattern uses, renumbered.
    used = sorted({s for p in all_patterns for s in p["stops"]})
    renumber = {old: new for new, old in enumerate(used)}
    for pattern in all_patterns:
        pattern["stops"] = [renumber[s] for s in pattern["stops"]]
    doc = {
        "schema": SCHEMA,
        "built": datetime.now().astimezone().isoformat(timespec="seconds"),
        "bands": [list(b) for b in BANDS],
        "start": start.isoformat(),
        "days": days,
        "systems": systems,
        "services": services,
        "stops": [stops.rows[old] for old in used],
        "patterns": all_patterns,
    }
    return doc, report


def default_start(now: datetime | None = None) -> date:
    """Yesterday in Washington, whatever the host's zone: tonight's owl trips run on yesterday's
    service day until 3 am, and a host on UTC is already "tomorrow" from 8 pm Eastern."""
    now = now or datetime.now(SCHEDULE_ZONE)
    return now.astimezone(SCHEDULE_ZONE).date() - timedelta(days=1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--feeds", type=Path, help="the folder the fetch script wrote")
    parser.add_argument(
        "--feed", action="append", default=[], metavar="SYSTEM=PATH", help="one feed by hand"
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--date",
        type=date.fromisoformat,
        default=default_start(),
        help="the first service day kept (default yesterday in Washington)",
    )
    args = parser.parse_args(argv)
    feeds: dict[str, Path] = {}
    if args.feeds is not None:
        for config in load_systems():
            path = args.feeds / config["feed"]["file"]
            if path.exists():
                feeds[config["id"]] = path
    for item in args.feed:
        system, _sep, path = item.partition("=")
        feeds[system] = Path(path)
    doc, report = build(feeds, args.date)
    for line in report:
        print(f"warning: {line}", file=sys.stderr)
    if not doc["patterns"]:
        print("nothing written: the feed has no trips in the window", file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")))
    tmp.replace(args.out)
    print(
        f"wrote {args.out}: {', '.join(s['id'] for s in doc['systems'])};"
        f" {len(doc['stops'])} stops, {len(doc['patterns'])} patterns,"
        f" {len(doc['services'])} services, {DAYS} days from {args.date}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
