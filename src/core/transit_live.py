"""Live values on the transit plans and station cards (v0.7.0): WMATA's next trains, its rail
incidents and its elevator outages (`core.wmata_live`), laid over the timetable's answer.

A plan is searched on the schedule (`core.transit`). For a plan leaving now, a Metro step's
departure is then WMATA's next train the step's way that the rider can reach in time
(`with_live_trains`, every option, so the ranking sees it), and on the chosen trip a Metrobus
step's is its next bus (`with_live_buses`): the wait is to that train or bus, the time on board
stays the timetable's (WMATA predicts arrivals at the boarding station only), and the step says
"live". A step with no prediction it can catch keeps its timetable time and says "scheduled".
Where a live reading is to hand, the plan and the station card also add, each marked "live" and
credited "Data: WMATA":

- the next trains at a Metro step's boarding station, the way the step goes ("Live: Red Line
  toward Shady Grove in 3 min, 11 min");
- the next buses at a Metrobus step's boarding stop, the way the step goes ("Live: bus 52 in 4
  min, 13 min"; v0.9.0, core.wmata_bus);
- WMATA's rail incidents on the lines the trip uses;
- an elevator out at a station where the rider takes their own bike: "Elevator out at Gallery
  Place: carry your bike on the stairs." It is a warning, not an avoidance (the owner,
  2026-10-13 11:17 UTC: "many people can walk their bike upstairs"). Where no other street
  elevator is known to work there (`blocked_stations`), a trip taking its bike in or out there is
  ranked `ELEVATOR_OUT_S` (15 min) down in the search itself (core.transit.with_elevators_out;
  Stephen, 2026-10-21: "Most cyclists would just ride from the next station over"), and the
  times the rider sees are unchanged; one with a spare elevator is said, never ranked down.

With no live reading (no key, or WMATA not answering) nothing is added: the timetable's answer
is the fallback, and it says "scheduled" as before.
"""

from __future__ import annotations

import logging
import math
import re
import time
from dataclasses import replace
from datetime import UTC, datetime
from functools import lru_cache

from routemaker.lang import t

from . import alert_words, presets, transit, wmata_bus, wmata_live, wmata_trains

logger = logging.getLogger(__name__)

# The ranking cost of an elevator out on the way (15 min; core.transit.ELEVATOR_OUT_S).
ELEVATOR_OUT_S = transit.ELEVATOR_OUT_S
METRO = "Metro"
METROBUS = wmata_bus.METROBUS
# Trains shown per direction.
TRAINS_SHOWN = 2


def _metro_ends(leg: transit.Leg, live: wmata_live.Snapshot):
    """A Metro leg's boarding and alighting stations, as WMATA names them (or None)."""
    if not leg.transit or leg.system != METRO or not leg.coordinates:
        return None, None
    return live.station_near(leg.coordinates[0]), live.station_near(leg.coordinates[-1])


# A WMATA station is the map's (core/transitdata/metro-typical.json) within this.
STREET_MATCH_M = 400.0


def street_elevators(station: wmata_live.Station) -> int:
    """The street elevators the map knows at a WMATA station (`street_elevators` in the typical
    timetable's stations, from DC's and OpenStreetMap's elevators); 0 where none is known."""
    rows = transit._typical_doc().get("stations") or []
    near = [(wmata_live._metres((station.lon, station.lat), tuple(r["point"])), r) for r in rows]
    near = [(d, r) for d, r in near if d <= STREET_MATCH_M]
    return int(min(near, key=lambda t: t[0])[1].get("street_elevators", 0)) if near else 0


def _blocked(station: wmata_live.Station, live: wmata_live.Snapshot) -> bool | None:
    """Whether the elevators out leave the bike no way through the station: True, False where
    another street elevator is known to work (Stephen, 2026-10-21: "several of these have
    redundant elevators, so if one is down, it's not penalized"), None with none out. A
    platform elevator out always counts: the platform's is the only one. A garage's elevators
    are not on the way (`wmata_live.on_the_way`), and count for nothing."""
    out = live.elevators_out(station)
    if not out:
        return None
    # The platform's own ("mezzanine and platform"); one from the street to the platform is a
    # street elevator, and another may serve.
    if any("platform" in o.where.lower() and "street" not in o.where.lower() for o in out):
        return True
    return len(out) >= max(1, street_elevators(station))


# A station closure or elevator outage WMATA reports now holds for a trip leaving within this of
# now; past it only an elevator outage with an estimated return still to come holds, until that
# return. Before, a reading taken on a Tuesday dropped Saturday's trips through a station closed
# by Tuesday's incident and ranked stations down for Tuesday's elevators out (hunt M4). Two hours
# is Claude's default, kept by the owner (not measured): a guess at how long an incident's
# closure lasts. The owner, 2026-11-08: "We can do 2 hrs for WMATA" and "It's not my call. I'm
# staying with your default".
LIVE_HOLDS_S = 2 * 3600.0


def _back_at(outage: wmata_live.Outage) -> datetime | None:
    """An outage's estimated return (WMATA's local time, "2026-10-17T23:59:59"), or None."""
    try:
        back = datetime.fromisoformat(outage.back or "")
    except ValueError:
        return None
    return back.replace(tzinfo=transit.ZONE) if back.tzinfo is None else back


def holding(
    live: wmata_live.Snapshot | None, moment: transit.Moment | None, now: float | None = None
) -> wmata_live.Snapshot | None:
    """The reading with only the incidents and elevator outages that hold for a trip leaving at
    `moment` (`LIVE_HOLDS_S`); all of it where `moment` is None."""
    if live is None or moment is None:
        return live
    now = _wall() if now is None else now
    ahead_s = (moment.minute - _minute(moment, now)) * 60.0
    soon = ahead_s <= LIVE_HOLDS_S
    leaves = datetime.fromtimestamp(now + ahead_s, UTC)

    def holds(outage: wmata_live.Outage) -> bool:
        back = _back_at(outage)
        # Out now and the trip soon: it holds, even with WMATA's estimate already past (an
        # overdue return is no sign the elevator is back). Later, only until a return to come.
        return soon or (back is not None and leaves < back)

    outages = tuple(o for o in live.outages if holds(o))
    incidents = live.incidents if soon else ()
    if outages == live.outages and incidents == live.incidents:
        return live
    return replace(live, outages=outages, incidents=incidents)


# A train predicted this many minutes out or fewer counts as in service for a holiday's day type
# (`holiday_day_type`); Claude's pick, not measured.
HOLIDAY_TRAIN_MIN = 2

# The weekday day type the live trains showed on a holiday, by service day (`holiday_day_type`):
# kept so that the rest of that service day is planned on it once both timetables are open,
# as the docstring says (hunt 3, T3-6: from 6 am it was read again from each fresh reading,
# so the same holiday went back to Sunday's timetable and its note changed between two
# requests a few minutes apart). Each process keeps its own, and the shared route cache's
# memcached (`route_cache.SHARED`) one for every worker where there is one. Kept for
# `HOLIDAY_SEEN_S`, a service day and some (Claude's default, not measured).
_holiday_seen: dict = {}
HOLIDAY_SEEN_S = 30 * 3600


def _seen_name(day) -> str:
    return f"holiday-day-type:{day.isoformat()}"


def _seen_day_type(day, weekday: str) -> bool:
    """Whether the live trains were seen running `weekday`'s timetable on service day `day`."""
    if _holiday_seen.get(day) == weekday:
        return True
    from .route_cache import _shared

    shared = _shared()
    if shared is None:
        return False
    try:
        # Any container on the network can write to memcached: only this exact value counts.
        found = shared.get(_seen_name(day)) == weekday.encode()
    except Exception:  # noqa: BLE001 - a cache that fails knows nothing: the trains are read
        logger.info("the holiday day type could not be read from the shared cache", exc_info=True)
        return False
    if found:
        _holiday_seen[day] = weekday
    return found


def _remember_day_type(day, weekday: str) -> None:
    _holiday_seen.clear()  # one service day at a time
    _holiday_seen[day] = weekday
    from .route_cache import _shared

    shared = _shared()
    if shared is None:
        return
    try:
        shared.set(_seen_name(day), weekday.encode(), HOLIDAY_SEEN_S)
    except Exception:  # noqa: BLE001 - this process still keeps it
        logger.info("the holiday day type could not be kept in the shared cache", exc_info=True)


def forget_holiday_service() -> None:
    """Forget the day types seen (the tests)."""
    _holiday_seen.clear()


def holiday_day_type(live: wmata_live.Snapshot | None, now: float | None = None) -> str | None:
    """The typical timetable's day type WMATA's live trains show Metro running on a federal
    holiday, where they can say: the service day's own weekday type, when the reading (fresh,
    and taken on the holiday) has a train in service predicted at a station at a time the
    weekday timetable is open and the holiday's day type (Sunday) is not. None otherwise, and
    the holiday keeps the file's `holiday` day type.

    Hunt 2, T9: every federal holiday ran Metro's Sunday timetable, opening at 6 am. The review
    believed (not verified against WMATA) that some holidays, Columbus Day and Veterans Day,
    run weekday service, so an early trip on one was refused. The owner, 2026-11-08: "We have
    a live API." The rule here is Claude's design, not WMATA's or the owner's: WMATA's live
    data says only what runs now, so a train arriving or boarding (or due within
    `HOLIDAY_TRAIN_MIN`) between the weekday and the Sunday opening (5 to 6 am), or after
    Sunday's closing on a Friday (midnight to 2 am), is taken to show the weekday timetable
    running, and the rest of that service day is planned on it (`_holiday_seen`). A train
    predicted further out is not trusted: a prediction is not a train in service. Once both
    timetables are open, both run trains and the predictions do not say which, so a holiday
    on which no train was seen in those hours stays on Sunday's; a trip leaving now is timed
    on the predicted trains anyway (`with_live_trains`). A holiday planned ahead of the day,
    or with no fresh reading, keeps the Sunday rule."""
    if live is None or live.stale or not live.trains:
        return None
    now = _wall() if now is None else now
    if now - live.as_of > LIVE_FRESH_S:
        return None
    moment = transit.moment_of(datetime.fromtimestamp(live.as_of, UTC))
    if not moment.holiday:
        return None
    doc = transit._typical_doc()
    holiday = doc["holiday"]
    weekday = transit._WEEKDAY_TYPES[moment.service_day.weekday()]
    if weekday == holiday:
        return None
    if _seen_day_type(moment.service_day, weekday):
        return weekday

    def hours(kind: str) -> tuple[int, int]:
        opens, closes = (transit._clock_min(v, (0, 0)) for v in doc["hours"][kind])
        return opens, closes

    def only_weekday(minute: float) -> bool:
        (w_open, w_close), (h_open, h_close) = hours(weekday), hours(holiday)
        return w_open <= minute < w_close and not h_open <= minute < h_close

    # A train in passenger service ("" is WMATA's line for one that is not), arriving or
    # boarding at a station ("ARR", "BRD") or due within `HOLIDAY_TRAIN_MIN`, while only the
    # weekday timetable is open.
    for train in live.trains:
        if not train.line:
            continue
        here = train.arriving or train.boarding
        if not here and (train.minutes is None or train.minutes > HOLIDAY_TRAIN_MIN):
            continue
        minute = moment.minute + (train.minutes or 0)
        if only_weekday(minute):
            _remember_day_type(moment.service_day, weekday)
            return weekday
    return None


def with_holiday_service(
    schedule: transit.Schedule, live: wmata_live.Snapshot | None, now: float | None = None
) -> transit.Schedule:
    """`schedule` with typical Metro on the day type WMATA's live trains show on the holiday
    the reading was taken on (`holiday_day_type`); as it is where they cannot say."""
    kind = holiday_day_type(live, now)
    if kind is None:
        return schedule
    day = transit.moment_of(datetime.fromtimestamp(live.as_of, UTC)).service_day
    return transit.with_metro_day(schedule, day, kind)


def blocked_stations(
    live: wmata_live.Snapshot | None, moment: transit.Moment | None = None
) -> list[wmata_live.Station]:
    """The WMATA stations whose elevators out leave a bike no way through (`_blocked`), one
    per station (its other platforms' codes left out), for a trip leaving at `moment`
    (`holding`; None: now)."""
    live = holding(live, moment)
    if live is None:
        return []
    out: list[wmata_live.Station] = []
    for station in live.stations.values():
        if any(o.name == station.name for o in out):
            continue
        if _blocked(station, live):
            out.append(station)
    return out


def _outage_stations(
    option: transit.Option, live: wmata_live.Snapshot, blocked: bool = True
) -> list[str]:
    """The stations, in trip order, where the rider's own bike needs an elevator that is out
    and no other known one serves (`_blocked`); with `blocked` False, those where another
    street elevator still works."""
    out: list[str] = []
    for leg in option.legs:
        if not leg.bike:
            continue
        for station in _metro_ends(leg, live):
            if station is None or station.name in out:
                continue
            if _blocked(station, live) is blocked:
                out.append(station.name)
    return out


# A closed station this near a Metro leg's drawn line is on it: the train passes it.
CLOSED_ON_LINE_M = 120.0


def _near_line(point, coordinates) -> bool:
    """Whether `point` ([lon, lat]) is within `CLOSED_ON_LINE_M` of the drawn line."""
    lat0 = math.radians(point[1])
    kx, ky = 111_320.0 * math.cos(lat0), 110_540.0

    def xy(p):
        return ((p[0] - point[0]) * kx, (p[1] - point[1]) * ky)

    pts = [xy(p) for p in coordinates]
    if len(pts) == 1:
        return math.hypot(*pts[0]) <= CLOSED_ON_LINE_M
    for (ax, ay), (bx, by) in zip(pts, pts[1:], strict=False):
        dx, dy = bx - ax, by - ay
        length = dx * dx + dy * dy
        t = 0.0 if length == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / length))
        if math.hypot(ax + t * dx, ay + t * dy) <= CLOSED_ON_LINE_M:
            return True
    return False


def closed_on(option: transit.Option, live: wmata_live.Snapshot) -> list[str]:
    """The closed stations (WMATA's incidents, `Snapshot.closed`) a trip's Metro legs board at,
    leave at or pass through with the rider's own bike, in trip order."""
    closed = live.closed()
    if not closed:
        return []
    out: list[str] = []
    for leg in option.legs:
        if not leg.bike or not leg.transit or leg.system != METRO or not leg.coordinates:
            continue
        for code in closed:
            station = live.stations.get(code)
            if station is None or station.name in out:
                continue
            if _near_line((station.lon, station.lat), leg.coordinates):
                out.append(station.name)
    return out


def skip_closed(plan: transit.Plan, live: wmata_live.Snapshot | None) -> transit.Plan:
    """Own Bike + 🚆🚌 without the trips that take the bike through a station WMATA says is
    closed. The owner, 2026-10-18: "typically the shuttles don't allow bikes, so own bike is
    affected" and "There is the option to ride through the closure as well": the direct ride is
    always an option, so a plan is never left empty. Bikeshare + 🚶🚆🚌 keeps its trips (a rider
    without a bike can take the shuttle); the step's WMATA alert says so."""
    # A closure reported now, for a trip that leaves while it holds (`holding`).
    live = holding(live, plan.moment)
    if live is None or plan.mode != presets.BIKE_TRANSIT or not plan.options:
        return plan
    kept = [o for o in plan.options if not closed_on(o, live)]
    if len(kept) == len(plan.options):
        return plan
    names = list(dict.fromkeys(n for o in plan.options for n in closed_on(o, live)))
    one = len(names) == 1
    if not kept:
        # Nothing else to offer: the trips stay, and the rider is told.
        if one:
            note = t(
                "{station} is closed (WMATA): every trip here takes a bike through it.",
                station=names[0],
            )
        else:
            note = t(
                "{stations} are closed (WMATA): every trip here takes a bike through them.",
                stations=_and(names),
            )
        return replace(plan, notes=[*plan.notes, note])
    chosen = plan.options[plan.chosen].key
    index = next((i for i, o in enumerate(kept) if o.key == chosen), 0)
    if one:
        note = t(
            "{station} is closed (WMATA): trips taking a bike through it are left out.",
            station=names[0],
        )
    else:
        note = t(
            "{stations} are closed (WMATA): trips taking a bike through them are left out.",
            stations=_and(names),
        )
    return replace(plan, options=kept, chosen=index, notes=[*plan.notes, note])


def _and(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return t("{first} and {last}", first=", ".join(names[:-1]), last=names[-1])


@lru_cache(maxsize=1)
def _line_orders() -> tuple[tuple[str, tuple[tuple[float, float], ...]], ...]:
    """Each Metro service's stations in order, end to end, as (line, points): the typical
    timetable's own (core/transitdata/metro-typical.json)."""
    doc = transit._typical_doc()
    points = {s["name"]: tuple(s["point"]) for s in doc.get("stations", ())}
    return tuple(
        (service["line"], tuple(points[name] for name in service["stations"] if name in points))
        for service in doc.get("services", ())
    )


def _place(station: wmata_live.Station, order) -> int | None:
    here = (station.lon, station.lat)
    near = [(wmata_live._metres(here, point), i) for i, point in enumerate(order)]
    best = min(near, default=None)
    return best[1] if best and best[0] <= STREET_MATCH_M else None


def _end(train: wmata_live.Train, live: wmata_live.Snapshot) -> wmata_live.Station | None:
    """A train's last stop: by its code, else, where WMATA gives a sign and no code ("New Crlton",
    seen 2026-12-24 while the Orange Line was single tracking), the one station of its line whose
    name the sign shortens (its letters in order, from the start of a word)."""
    end = live.stations.get(train.destination_code or "")
    sign = re.sub(r"[^a-z]", "", train.destination.lower())
    if end is not None or len(sign) < 4:
        return end
    found = {}
    for station in live.stations.values():
        if not any(wmata_live.same_line(train.line, line) for line in station.lines):
            continue
        words = re.findall(r"[a-z]+", station.name.lower())
        for i in range(len(words)):
            letters = iter("".join(words[i:]))
            if words[i][0] == sign[0] and all(c in letters for c in sign):
                found.setdefault(station.name, station)
    return next(iter(found.values())) if len(found) == 1 else None


def _toward(train: wmata_live.Train, board, alight, live: wmata_live.Snapshot) -> bool | None:
    """Whether a train at the boarding station goes the step's way, by stop order along its line:
    its last stop lies past the boarding station on the alighting station's side, at or beyond
    the alighting station. None where no service of its line holds all three. Not by distance:
    the Red Line is a U, and Glenmont is nearer Shady Grove than Union Station is (Stephen,
    2026-12-08)."""
    end = _end(train, live)
    if end is None or alight is None:
        return None
    for line, order in _line_orders():
        if not wmata_live.same_line(train.line, line):
            continue
        at, off, last = (_place(s, order) for s in (board, alight, end))
        if at is None or off is None or last is None or off == at:
            continue
        # A train that ends here, or turns back short of the step's stop, is not its train.
        return (last - at) * (off - at) > 0 and abs(last - at) >= abs(off - at)
    return None


def _elsewhere(train: wmata_live.Train, board, alight, live: wmata_live.Snapshot) -> bool:
    """Whether the train is on a service of its line that calls at the boarding station and not at
    the alighting one: a Silver Line train to Downtown Largo is not one for New Carrollton."""
    end = _end(train, live)
    if end is None or alight is None:
        return False
    services = [
        order
        for line, order in _line_orders()
        if wmata_live.same_line(train.line, line)
        and _place(board, order) is not None
        and _place(end, order) is not None
    ]
    return bool(services) and all(_place(alight, order) is None for order in services)


def _between(line: str, board, alight) -> set[tuple]:
    """The stops a line's services call at from one station to the other, either way."""
    found = set()
    for name, order in _line_orders():
        if wmata_live.same_line(name, line):
            at, off = _place(board, order), _place(alight, order)
            if at is not None and off is not None and at != off:
                found.add(order[min(at, off) : max(at, off) + 1])
    return found


def _same_ride(line: str, lines, board, alight) -> bool:
    """Whether `line` is one of the step's `lines`, or shares their tracks the whole way: the
    Silver Line does for Potomac Ave to Metro Center, and a train of any color there is the rider's
    (Stephen, 2026-12-27). The Blue Line's long way round from Pentagon to L'Enfant Plaza is not
    the Yellow Line's."""
    if not lines or any(wmata_live.same_line(line, own) for own in lines):
        return True
    if alight is None:
        return False
    here = _between(line, board, alight)
    return any(here & _between(own, board, alight) for own in lines)


def _when(trains: list[wmata_live.Train]) -> str:
    return ", ".join(wmata_live.train_minutes(t) for t in trains[:TRAINS_SHOWN])


def _coming(leg: transit.Leg, live: wmata_live.Snapshot) -> list[wmata_live.Train]:
    """A Metro step's next trains at its boarding station, soonest first: its lines and any that
    share their tracks to its last stop (`_same_ride`), its way.
    Its way is the trains signed to a stop ahead (`_toward`), and a train whose last stop no line
    order places, on their track (WMATA's `Group`, one per way at a platform), unless trains the
    other way use that track too (single tracking)."""
    board, alight = _metro_ends(leg, live)
    if board is None:
        return []
    lines = set(leg.lines)
    here = live.trains_at(board)
    same = {line: _same_ride(line, lines, board, alight) for line in {t.line for t in here}}
    trains = [t for t in here if t.minutes is not None and same[t.line]]
    ways = [(t, _toward(t, board, alight, live)) for t in trains]
    tracks = {(t.station, t.group) for t, ours in ways if ours and t.group}
    tracks -= {(t.station, t.group) for t, ours in ways if ours is False}
    way = [
        t
        for t, ours in ways
        if ours
        or (
            ours is None
            and t.group
            and (t.station, t.group) in tracks
            and not _elsewhere(t, board, alight, live)
        )
    ]
    return sorted(way, key=lambda t: t.minutes)


def step_live(leg: transit.Leg, live: wmata_live.Snapshot) -> dict | None:
    """A Metro step's next trains now, its way: {"text", "minutes"}, or None."""
    trains = _coming(leg, live)
    if not trains:
        return None
    first = trains[0]
    alike = [t for t in trains if (t.line, t.destination) == (first.line, first.destination)]
    return {
        "text": f"Live: {first.line} toward {first.destination} in {_when(alike)}.",
        "minutes": [t.minutes for t in trains[:TRAINS_SHOWN]],
        "lines": [t.line for t in trains[:TRAINS_SHOWN]],
        "source": "live",
    }


# --- Live departures (v0.10.0) --------------------------------------------------------------
#
# The owner, 2026-10-19: "Can live metro data be used". A plan for now takes WMATA's predicted
# departures where they cover a step. A reading older than `LIVE_FRESH_S`, or kept past its time
# (`Snapshot.stale`), times nothing; nor does a plan for more than `NOW_S` from now.
LIVE_FRESH_S = 180.0
NOW_S = 120.0
# The clock the plan's moment is checked against (a test pins it).
_wall = time.time


def _minute(moment: transit.Moment, wall: float) -> float:
    """An epoch time as the moment's service-day minute."""
    at = datetime.fromtimestamp(wall, UTC) - transit.day_zero(moment.service_day)
    return at.total_seconds() / 60.0


def _for_now(moment: transit.Moment, as_of: float | None, now: float) -> bool:
    if as_of is None or now - as_of > LIVE_FRESH_S:
        return False
    return abs(_minute(moment, now) - moment.minute) * 60.0 <= NOW_S


def _caught(leg: transit.Leg, reach: float, departs: list) -> transit.Leg | None:
    """The step timed on the first predicted departure the rider reaches the stop for (`reach`,
    service-day minutes), the rest seen after it kept for a rider who misses it; None where the
    predictions run out before the rider gets there. Each is its minute, or its minute and its
    `transit.Train`, by which the step names it and the next."""
    given = [d if isinstance(d, tuple) else (d, None) for d in departs]
    catch = sorted(
        (d for d in given if reach - 1e-6 <= d[0] <= reach + transit.MAX_WAIT_MIN),
        key=lambda d: d[0],
    )
    if not catch:
        return None
    trains = tuple(train for _t, train in catch if train is not None)
    leg = replace(
        leg,
        later=tuple(t for t, _train in catch),
        later_by=trains if len(trains) == len(catch) else (),
        wait_s=(catch[0][0] - reach) * 60.0,
        first=None,
        live=True,
        planned=leg,
    )
    lines = tuple(dict.fromkeys((*leg.lines, *(train.line for train in trains))))
    ends = {(train.line, train.toward): None for train in trains if train.toward}
    if lines != leg.lines:
        new = [pair for pair in ends if pair[0] not in leg.lines]
        leg = replace(leg, lines=lines, towards=(*leg.towards, *new))
    return leg.taking(catch[0][0])


def _timed(option: transit.Option, moment: transit.Moment, departs_for) -> transit.Option:
    """The option with each step `departs_for(index, leg)` predicts (departures as service-day
    minutes, or None) timed live, and every later timetable departure worked out again from when
    the rider now gets there. Unchanged where nothing is predicted or the trip no longer holds.
    A step after a frequent service's estimated wait (half the interval) is not timed live: the
    rider's time at its stop is a guess, too rough to name one train."""
    legs = list(option.legs)
    at = moment.minute
    changed = False
    exact = True
    for index, leg in enumerate(legs):
        departs = departs_for(index, leg) if leg.transit and exact else None
        if departs:
            caught = _caught(leg, at, departs)
            if caught is not None:
                legs[index] = leg = caught
                changed = True
        exact = exact and (not leg.transit or leg.depart is not None)
        at += leg.total_s / 60.0
    if not changed:
        return option
    retimed, _notes = transit._retimed(moment.minute, legs)
    return option if retimed is None else replace(option, legs=tuple(retimed))


def _train(leg: transit.Leg, train: wmata_live.Train, live: wmata_live.Snapshot) -> transit.Train:
    """A predicted train as the step names it: its line as the step spells it, and its last stop."""
    line = next((own for own in leg.lines if wmata_live.same_line(train.line, own)), train.line)
    end = _end(train, live)
    return transit.Train(line, f"the {line}", end.name if end is not None else train.destination)


def with_live_trains(
    plan: transit.Plan, live: wmata_live.Snapshot | None, now: float | None = None
) -> transit.Plan:
    """The plan with every option's Metro steps timed on WMATA's next trains, where the reading
    is fresh and the plan is for now, ranked again on the new totals."""
    if live is None or live.stale or not plan.options:
        return plan
    now = _wall() if now is None else now
    if not _for_now(plan.moment, live.as_of, now):
        return plan

    def timed_live(option: transit.Option) -> transit.Option:
        moment = option.moment or plan.moment

        def departs_for(_index, leg):
            if leg.system != METRO:
                return None
            return [
                (_minute(moment, live.as_of + t.minutes * 60.0), _train(leg, t, live))
                for t in _coming(leg, live)
            ]

        return _timed(option, moment, departs_for)

    timed = [timed_live(option) for option in plan.options]
    if all(a is b for a, b in zip(timed, plan.options, strict=True)):
        return plan
    chosen = plan.option.key
    ranked = transit.in_order(timed)
    index = 0 if plan.chosen == 0 else next(i for i, o in enumerate(ranked) if o.key == chosen)
    return replace(plan, options=ranked, chosen=index)


def with_live_buses(
    plan: transit.Plan, buses: wmata_bus.StepLives | None, now: float | None = None
) -> transit.Plan:
    """The plan with its chosen trip's Metrobus steps timed on their next buses (the step lives
    `bus_legs` asked for), where the reading is fresh and the plan is for now."""
    if buses is None or not buses.steps:
        return plan
    now = _wall() if now is None else now
    moment = plan.when
    if not _for_now(moment, buses.as_of, now):
        return plan

    def departs_for(index, leg):
        said = buses.steps.get(index)
        if leg.system != METROBUS or not said:
            return None
        return [_minute(moment, buses.as_of + m * 60.0) for m in said.get("minutes", ())]

    option = _timed(plan.option, moment, departs_for)
    if option is plan.option:
        return plan
    options = list(plan.options)
    options[plan.chosen] = option
    return replace(plan, options=options)


def bus_legs(plan: transit.Plan) -> list[tuple[int, str, tuple, tuple]]:
    """The chosen trip's Metrobus steps, for their live lines: (index, route, boarding stop,
    alighting stop), at most `wmata_bus.MAX_STOPS`. The other options are not asked for: only
    the chosen one's steps are shown, and picking another plans it (and asks) again."""
    out = []
    for index, leg in enumerate(plan.option.legs):
        if leg.transit and leg.system == METROBUS and leg.lines and len(leg.coordinates) >= 2:
            out.append((index, leg.lines[0], leg.coordinates[0], leg.coordinates[-1]))
    return out[: wmata_bus.MAX_STOPS]


def annotate(
    block: dict,
    plan: transit.Plan,
    live: wmata_live.Snapshot | None,
    buses: wmata_bus.StepLives | None = None,
) -> dict:
    """The route answer's `transit` block with the live values added (in place, and returned):
    each Metro and Metrobus step's `live` (or null), and `live` on the block: the elevator
    warnings, WMATA's incidents on the lines used, the credit and the reading's time; null with
    no reading."""
    steps = block.get("steps", [])
    for step in steps:
        step.setdefault("live", None)
    block["live"] = None
    bus_steps = buses.steps if buses is not None else {}
    for index, words in bus_steps.items():
        if index < len(steps):
            steps[index]["live"] = words
    if live is None and not bus_steps:
        return block
    warnings: list[str] = []
    alerts: list[wmata_live.Incident] = []
    used: list[str] = []
    if live is not None:
        option = plan.option
        # The outages and incidents that hold when the trip leaves (`holding`).
        live = holding(live, plan.moment)
        warnings = [wmata_live.elevator_words(name) for name in _outage_stations(option, live)]
        warnings += [
            wmata_live.spare_elevator_words(name)
            for name in _outage_stations(option, live, blocked=False)
        ]
        for index, leg in enumerate(option.legs):
            if index < len(steps) and leg.transit and leg.system == METRO:
                steps[index]["live"] = step_live(leg, live)
                used += [line for line in leg.lines if line not in used]
        alerts = list({i.text: i for i in live.incidents_on(used)}.values())
    shown = warnings or alerts or any(s.get("live") for s in steps)
    if not shown:
        return block
    if live is not None:
        as_of = wmata_live.as_of_iso(live)
    else:
        as_of = wmata_live.wall_iso(buses.as_of if buses and buses.as_of else time.time())
    block["live"] = {
        "warnings": warnings,
        "alerts": [i.text for i in alerts],
        "alert_items": [alert_words.item(i, used) for i in alerts],
        "credit": wmata_live.CREDIT,
        "as_of": as_of,
    }
    return block


def station(point, live: wmata_live.Snapshot | None) -> dict | None:
    """A map station's live values for its card: the next trains by line and way, the elevators
    out, and WMATA's incidents on its lines; None where it is no WMATA station or nothing is
    live."""
    if live is None:
        return None
    found = live.station_near(point)
    if found is None:
        return None
    # By line, end and track: WMATA's `Group` is the platform track, one per way at a platform
    # (the owner: at Gallery Place the "After that" train was a Red Line one to
    # Glenmont, which the ride's card took for a Shady Grove one by where Glenmont lies).
    groups: dict[tuple[str, str, str | None], list[wmata_live.Train]] = {}
    for train in live.trains_at(found):
        if train.minutes is None or not train.destination:
            continue
        track = f"{train.station}:{train.group}" if train.group else None
        groups.setdefault((train.line, train.destination, track), []).append(train)
    trains = []
    for (line, toward, track), group in groups.items():
        group.sort(key=lambda train: train.minutes)
        # Where the train ends, so a ride's boarding card can tell a train going its way, and far
        # enough, from WMATA's place rather than its name ("Vienna/Fairfax-GMU").
        end = live.stations.get(group[0].destination_code or "")
        trains.append(
            {
                "line": line,
                "toward": toward,
                "end": [end.lon, end.lat] if end else None,
                "track": track,
                "minutes": [train.minutes for train in group[:TRAINS_SHOWN]],
                "when": _when(group),
            }
        )
    trains.sort(key=lambda t: (t["line"], t["minutes"][0], t["toward"]))
    lines = live.lines_at(found)
    # As a plan through the station says it (`annotate`): the stairs only where none works.
    words = wmata_live.elevator_words if _blocked(found, live) else wmata_live.spare_elevator_words
    elevators = [{"words": words(found.name), "where": o.where} for o in live.elevators_out(found)][
        :1
    ]
    return {
        "station": found.name,
        "trains": trains,
        "elevators": elevators,
        "alerts": list(dict.fromkeys(i.text for i in live.incidents_on(lines))),
        "credit": wmata_live.CREDIT,
        "as_of": wmata_live.as_of_iso(live),
    }


# --- Where the next vehicle is, while a rider waits (v0.9.0) -------------------------------

# A bus stop in the timetable this near a step's end is that stop.
STOP_MATCH_M = 40.0
# A bus this near a stop before the boarding one is "at" it, for the stops back.
BUS_NEAR_STOP_M = 300.0


def bus_stops_back(schedule: transit.Schedule | None, route: str, board, alight):
    """A function of a bus's point: how many stops it is before the boarding stop on the
    route's pattern that runs from `board` on to `alight` (the timetable's stop sequence), or
    None where that is not known. None with no timetable."""
    if schedule is None:
        return None
    system = next((s.index for s in schedule.systems if s.name == METROBUS), None)
    if system is None:
        return None

    def stops_at(point) -> set[int]:
        return {
            stop.index for _d, stop in schedule.near(point, STOP_MATCH_M) if stop.system == system
        }

    boarding, alighting = stops_at(board), stops_at(alight)
    found: list[tuple[transit.Pattern, int]] = []
    for stop in boarding:
        for pattern_index, pos in schedule.at_stop.get(stop, ()):
            pattern = schedule.patterns[pattern_index]
            if not wmata_bus.same_route(pattern.route, route):
                continue
            if any(s in alighting for s in pattern.stops[pos + 1 :]):
                found.append((pattern, pos))
    if not found:
        return None

    def back(point) -> int | None:
        best: tuple[float, int] | None = None
        for pattern, pos in found:
            for j in range(pos + 1):
                stop = schedule.stops[pattern.stops[j]]
                d = wmata_live._metres(point, stop.point)
                # At the rider's own stop only when there; a stop before it within reach.
                near = STOP_MATCH_M if j == pos else BUS_NEAR_STOP_M
                if d <= near and (best is None or d < best[0]):
                    best = (d, pos - j)
        return None if best is None else best[1]

    return back


def train_where(
    live: wmata_live.Snapshot | None, board_point, alight_point, line: str, trains
) -> dict | None:
    """Where the next train of `line` the step's way is: {"text", "point", "away", "as_of"}, or
    None (no reading, no station matched, no train coming)."""
    if live is None or trains is None:
        return None
    board = live.station_near(board_point)
    alight = live.station_near(alight_point)
    if board is None or alight is None or board.code == alight.code:
        return None
    approach = wmata_trains.next_train(
        trains, line, set(live.codes(board)), set(live.codes(alight))
    )
    if approach is None:
        return None
    said = wmata_trains.words(approach, live)
    if said is None:
        return None
    text, point = said
    return {"text": text, "point": point, "away": approach.away, "as_of": trains.as_of}


def vehicle_out(kind: str, found: dict | None) -> dict | None:
    """The answer's `vehicle`: the words, the map point and the mark's name, the count to say
    again only when it changes, the credit and the reading's time."""
    if found is None:
        return None
    noun = "bus" if kind == "bus" else "train"
    return {
        "kind": kind,
        "text": found["text"],
        # A train's words already say "Next Red Line train ..."; a bus's start "Bus 52 is ...".
        "label": f"{'Next bus: ' if noun == 'bus' else ''}{found['text'].rstrip('.')}"
        f" ({wmata_live.CREDIT}, live)",
        "point": found["point"],
        "away": found["away"],
        "credit": wmata_live.CREDIT,
        "source": "live",
        "as_of": wmata_live.wall_iso(found["as_of"]),
    }
