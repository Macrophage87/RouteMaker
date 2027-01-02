"""The two transit ride types: Own Bike + 🚆🚌 and Bikeshare + 🚶🚆🚌.

TRANSIT-ASSIST. Stephen, 2026-10-11: "relative options for a transit assisted commute.
Basically we'd have a selection that would also bring up how long it would roughly take by
bikeshare and metro or bus and metro, or taking bike on metro. Only when enabled." On
2026-10-12 transit became two commuting ride types, chosen like any other (that is how it is
enabled; there is no separate setting), and later that day (15:00) each answers with a short
ranked list: riding directly there always, and the quickest transit trips, quickest first, the
map following the one chosen. The region runs from DC to Baltimore, so the trips use every
system in transitdata/systems.json (WMATA Metro and Metrobus, MARC, Light RailLink, Metro
SubwayLink, VRE), chained: at most `MAX_LEGS` transit legs with a transfer between them.

The owner renamed them on 2026-10-12 (20:35): "Own Bike + Transit" is "Own Bike + 🚆🚌" (said
"Own bike plus train or bus") and "Bikeshare + Transit" is "Bikeshare + 🚶🚆🚌" (said "Bikeshare
plus walk, train or bus"); the ids and links are unchanged.

- **Own Bike + 🚆🚌** (`presets.BIKE_TRANSIT`): the bike goes the whole way, on board or on a
  bus's front rack, where each system's rules allow it, with no leg on foot (a transfer between
  two systems' stops is ridden). Where a train or bus on the way takes no bike, one trip that
  parks it at the first station is offered too, flagged (`_parked`, "Bikes on transit" below).
- **Bikeshare + 🚶🚆🚌** (`presets.BIKESHARE_TRANSIT`): each end on foot or by Capital
  Bikeshare, whichever is quicker (a bikeshare bike is docked before boarding, and the walk from
  that dock to the entrance counts; at the far end, a new bike from a dock near the exit to a
  dock near the destination). Walk, Metro, walk is a fair answer. The docks are named. Walking
  the whole way is offered too, among the options, where it is the quickest or the trip is under
  `WALK_ONLY_M` (the owner, 2026-10-12 20:32), walked by Valhalla's pedestrian costing.

Each option lists its legs compactly (`option_legs`), which the page shows as marks
("🚶 4 min · 🚲 12 min · 🔴 18 min") and says in words (frontend/src/lib/transitMarks.ts).

The answer is a route like any other ride type's (`routing.plan`): its line is the chosen
option's **first ride leg** (the whole ride, riding directly there), with the stress colours
and the rest. The trip is the route's `transit` block (`block`): the options, and the chosen
one's steps in order, each with its line on the map, the total ("about N min, scheduled") and
the time of riding the whole way, said plainly when it is quicker. A route line that is a walk
is walked by Valhalla's pedestrian costing, and the chosen trip's other walks and rides are
routed for the map too (`drawn`: pedestrian or bicycle costing), straight only where the router
does not answer; the drawing never changes a time.

The times are **scheduled** (core.transit_live then times a Metro or Metrobus departure by
WMATA's prediction where it has one, and says "live"): each system's static GTFS, compacted on the
worker into one schedule in the database every few days (core.transit_refresh), or on a host into a
file (`settings.TRANSIT_SCHEDULE_PATH`); the later built is read (`load`). The agencies' terms do
not let this project republish the data, so it is never committed (docs/SOURCES.md). A planned
closure is in it only where the agency published it in the static timetable; every transit answer
says to check for track work. Until WMATA's rail GTFS is built (it needs a WMATA key), Metro runs on
its committed typical timetable from wmata.com (`with_typical_metro`), with or without the file:
waits are half the published interval, never a counted-down departure, and its credit names it
"typical service". Metrobus waits for its GTFS. Every transit time a rider sees says
"scheduled" (`SCHEDULED`), timetable or typical alike: "8:12 am scheduled", "every 8 min,
scheduled".

The time of day
---------------
A plan is for a moment (now, unless the request says when). The file keeps each service id's
calendar day by day (`Schedule.active`), as the feed publishes it with its holidays and service
changes, so a weekend or a holiday a commuter line does not run, or a peak-only route out of its
peak direction, is simply not there. Before 3:00 am a moment belongs to the day before, as GTFS
writes it (25:30 is 1:30 am); from 1 to 5 am both service days are searched, so the day before's
owl trips (even past 27:00) and the new day's first are both found. A service-day minute is real
elapsed time from GTFS's zero (noon less 12 hours), so times are right across daylight saving.

A pattern (one stop order of one route) has the median run time from its first stop to each
later one per band of the service day (`BANDS`), and every trip's departure from its first stop.
At a stop, the next departures of every pattern going on to the stop wanted are merged (same
minute counted once). Where at least three come and every gap is at most `FREQUENT_MIN`, the wait is
half the mean gap (a rider who does not time the trip); otherwise (a near pair before a long gap, or
a first departure more than one gap away, included) the wait is the time to the actual next
departure, and the step says when the one after it leaves. A rider who would miss it is planned on
the next one that can be caught; with none within the hour the trip is left out. A departure more
than `MAX_WAIT_MIN` off is not offered.
On a long trip the cap grows with what riding the whole way costs (`wait_cap_min`), and so does
how far a station may be from either end with your own bike (`station_reach_m`).

Choosing stops
--------------
Straight lines first, the router only where it pays: the nearest `STATION_CANDIDATES` stations
at each end are routed for Own Bike + 🚆🚌 (at most `MAX_ROUTER_CALLS` calls, the direct ride
first, each capped at `CANDIDATE_CALL_S` and all inside the search's budget; a leg the router does
not answer in time is estimated, never fatal); the nearest stations of every other rail system
and the nearest bus stops are estimated from the straight line times `DETOUR`. Walk + 🚆🚌 and
Bikeshare + 🚶🚆🚌 walk to and from the nearest `STATION_CANDIDATES` stations at each end by
the pedestrian router the same way (routing hunt 4, X4-1: a station across a channel, 0.6 mi
in a straight line and 2.0 mi on foot, was chosen on the straight line's estimate). The chosen
option's first ride is then routed as the answer's line, and its time replaces the estimate;
each walk the map draws (`drawn`) is timed as walked too.

Bikes on transit
----------------
Each system's rule is in systems.json with its source, read 2026-10-12: one short line a rider
needs, said once in the notes of a plan that takes a bike on it ("Metro: use the elevators and a
car's end doors."). Bikes ride WMATA Metro at all hours by the elevators (the stations with
neither DC's nor OpenStreetMap's elevator are not used with a bike: unclear bike access is
closed), Metrobus on the front rack, and every MARC, Light RailLink and Metro SubwayLink train
(the owner, 2026-10-12: "you can use it unless it's too crowded to do so. No API knows how many
people can fit." There is no crowding model and no crowding note: "It's common courtesy.").
VRE takes full-size bikes on every train (read 2026-10-12; the owner added VRE that day).
Every station of the other rail systems takes a bike (the owner, 2026-10-12: every station has a
ramp or an elevator, and stairs will do in a pinch).
On the dates in `BLACKOUTS_PATH` (July 4 every year, and dates the owner adds by hand) bikes
are not allowed on Metro (the owner: allowed "at all times except" those days): Own Bike +
🚆🚌 takes no bike on Metro that day and says so plainly; Bikeshare + 🚶🚆🚌 still rides Metro
on foot. A system's bans by day, hour, route and direction are its `bike.bans`
(core.transit_bans), judged trip by trip.
A ban does not take the trip away (the owner, 2026-12-24: "Keep in mind not to outright remove
things with the bike ban because there's the option of parking [the bike] at a station and taking
a bikeshare or other mode at the other end, but should be flagged"). Where a ban, a system or
route that never takes a bike, or a station with no way in for one stands in the way, Own Bike +
🚆🚌 offers one trip that parks the bike at the first station, rides on foot and ends on foot or
by bikeshare (`_parked`), if it is quicker than every transit trip that takes the bike. It is
flagged ("No bikes on this train: park yours at Paoli.") and ranked as if `PARK_PENALTY_S` slower.
A rule on e-bikes alone (`bike.ebike`) changes no trip: it is said where the rider's own bike has
electric assist (`ebike_notes`).

Every sentence is US units first with metric in brackets (OWNER-DECISIONS 85), worded so the
page and a screen reader read the same words.
"""

from __future__ import annotations

import codecs
import fcntl
import hashlib
import json
import logging
import math
import os
import re
import stat
import sys
import tempfile
import time
from array import array
from bisect import bisect_left
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache, partial
from itertools import chain, pairwise
from pathlib import Path
from statistics import median
from typing import BinaryIO, NamedTuple, Protocol
from zoneinfo import ZoneInfo

from routemaker import compact, zones
from routemaker.geo import Point, distance_to_line, haversine
from routemaker.lang import spanish, t
from routemaker.ridetime import ZONE, is_federal_holiday

from . import bikeshare, gbfs, micromobility, presets, transit_bans, transit_pack, walk_turns

logger = logging.getLogger(__name__)

LonLat = list[float]

SCHEMA = 2

# The service day's bands, in minutes after midnight of the service day (GTFS times run
# past 24:00): (start, end, name). 3:00 am to 3:00 am the next morning.
BANDS = (
    (180, 360, "early morning"),
    (360, 570, "morning rush"),
    (570, 900, "midday"),
    (900, 1140, "evening rush"),
    (1140, 1320, "evening"),
    (1320, 1800, "late night"),  # to 30:00: owl trips past 27:00 included
)
DAY_START_MIN = 180
# Weekday rush hour, the `offpeak` bike rule's: the morning and evening rush bands.
RUSH_BANDS = (1, 3)

# Paces. The walk is the bikeshare planner's 3 mph; a street route is about `DETOUR`
# times the straight line, the same figure the bikeshare planner estimates rides with.
WALK_SPEED_KMH = bikeshare.WALK_SPEED_KMH
DETOUR = bikeshare.RIDE_DETOUR
# A share bike's pace by its kind; the classic's where only trains and walks are searched.
SHARE_SPEED_KMH = {kind: profile.speed_kmh for kind, profile in presets.BIKESHARE_BIKES.items()}
BIKESHARE_SPEED_KMH = SHARE_SPEED_KMH[presets.BIKE_CLASSIC]

# How far each leg may go, in straight lines.
WALK_TO_STATION_M = 1609.0  # 1 mi
WALK_TO_STOP_M = 640.0  # 0.4 mi, on foot to a bus stop
RIDE_TO_STOP_M = 1609.0  # 1 mi, on your bike to a bus stop
DOCK_NEAR_M = 800.0  # 0.5 mi, to a dock with a bike, or from one to the destination
DOCK_AT_STATION_M = 400.0  # 0.25 mi, a dock beside the station
BIKE_TO_STATION_M = 8047.0  # 5 mi
# On a long trip a station further than that is still worth the ride (route-fitness review
# 2026-12-10, 06 finding 5: Silver Spring to Columbia rode all 30 mi because the Camden Line's
# stations are 6.5 mi from the end): the reach is this share of riding the whole way, never
# under BIKE_TO_STATION_M. A third is our default (unmeasured; the reviewer's suggestion); the
# ranking still decides whether the trip by that station beats riding.
STATION_REACH_SHARE = 1.0 / 3.0
TRANSFER_M = 400.0  # 0.25 mi between two stops, to change
BUS_STOPS_NEAR = 8  # the nearest bus stops tried, each end
PER_SYSTEM = 2  # the nearest stations of each rail system tried, each end

STATION_CANDIDATES = 3
# Novice and Nervous's hop past a busy stretch (v0.11.0; the owner, 2026-10-21: "We might also
# want to offer transit to avoid particularly problematic sections"): the stations and stops
# within this of the stretch's ends are tried too, boarding near where it begins and getting
# off near where it ends (`plan_bike`'s and `plan_bikeshare`'s `hop`), their legs from the
# start and to the end estimated (no router calls past the budget's).
HOP_NEAR_M = 1609.0  # 1 mi
# The hop is planned unasked only where it is at most this much slower than the quickest
# other transit trip (riding directly there rides the stretch, so is not compared); past it,
# it is listed and the quickest is planned.
HOP_SLACK_S = 900.0  # 15 min
# Router calls for one search: three stations each end, the direct ride and, on Bikeshare +
# 🚶🚆🚌, walking the whole way after the walks to and from the stations (routing hunt 4, X4-1;
# the one call more is Claude's default, not measured).
MAX_ROUTER_CALLS = 2 * STATION_CANDIDATES + 2
# The options each answer lists (the owner, 2026-10-12 15:00): riding directly there always,
# and the quickest transit trips, one of each kind, up to this many.
TRANSIT_OPTIONS = 3
DIRECT = "direct"
# Bikeshare + 🚶🚆🚌 also offers walking the whole way (the owner, 2026-10-12 20:32: "bikeshare
# plus transit could also include walking if that's a reasonable option"): where walking is the
# quickest option, or the trip is under this, in a straight line (1 mi).
WALK_ONLY = "walk"
WALK_ONLY_M = 1609.0
# At most this many transit legs, with a transfer between (the owner, 2026-10-12).
MAX_LEGS = 2

# From a station's entrance to its platform, or back, on foot. Our default, checked against two
# agencies' own published walking times (GTFS pathways, read 2026-12-24; not timed riders, and none
# was found for Metrorail): Baltimore Metro's middle station 120 s, 90th percentile 155 s
# (https://feeds.mta.maryland.gov/gtfs/metro); Boston's 47 s and 113 s, low because its stairs and
# gates have no time (https://cdn.mbta.com/MBTA_GTFS.zip).
ACCESS_WALK_S = 120.0
# The same with a bike, by the elevator. Our default, on the safe side of the same files without
# stairs or escalators: Baltimore 140 s, 90th percentile 175 s; Boston 93 s and 179 s.
ACCESS_BIKE_S = 240.0
# Onto a ferry from the street end of its dock, or off it: a dock is at street level, with a gangway
# and a line to board, on foot or with a bike. 2 min is our default (unmeasured).
ACCESS_DOCK_S = 120.0
# To change at one stop. Our default, unmeasured. OpenTripPlanner's is 120 s on top of the walk
# (https://docs.opentripplanner.org/en/latest/RouteRequest/).
TRANSFER_S = 60.0
# Each change of vehicle costs this much more in the ranking only (the times shown stay the
# times): the bike off one rack or car, an elevator or a street between, and the next departure
# missed if any of it is slow (route-fitness review 2026-12-10, 06 finding 7: a through MARC
# train left at Silver Spring for the Red Line to save 4 min on paper, and a 2 min bus hop to a
# station 0.3 mi away). On foot too since 2026-12-27 (Stephen, of a bus to the station two
# blocks off: "It also somehow expected us to take the bus a block"). 5 min is our default
# (unmeasured; the reviewer's range was 5 to 10 min a change).
CHANGE_PENALTY_S = 300.0
# A trip that leaves the rider's own bike at the first station, because a train or bus on the way
# takes none (`_parked`; the owner, 2026-12-24: "there's the option of parking thebbike at a
# station and taking a bikeshare or other mode at the other end, but should be flagged"). In the
# ranking only, it counts this much longer, so a trip that takes the bike aboard, or rides all the
# way, comes first unless parking saves more than 10 min (`in_order`). Our default, unmeasured.
PARK_PENALTY_S = 600.0
# And locking the bike up takes this long, in the trip's time. Our default, unmeasured.
PARK_S = 120.0
# Departures at most this far apart are "frequent": the wait is half the headway.
FREQUENT_MIN = 15
# A departure further off than this is not offered.
MAX_WAIT_MIN = 60
# Where riding the whole way is long, a later departure can still get there first (route-fitness
# review 2026-12-10, 06 finding 2: a 62 mi ride planned at 9:00 am when the 11:05 am train
# arrives about 3 h sooner). So with your own bike the cap on a wait is what riding the whole
# way takes, where that is longer (`wait_cap_min`): never under MAX_WAIT_MIN, and never past
# the departures read (`_Day.trips_from` looks MAX_WAIT_MIN * 3 ahead). A trip that waits past
# MAX_WAIT_MIN is then offered only where it still gets there before the ride would
# (`_worth_the_wait`). No new figure: the ride's own time is the measure.


def wait_cap_min(whole_s: float | None) -> float:
    """The longest wait for a departure that is searched, in minutes, on a trip that takes
    `whole_s` ridden the whole way."""
    if not whole_s or whole_s <= 0:
        return float(MAX_WAIT_MIN)
    return max(float(MAX_WAIT_MIN), min(whole_s / 60.0, MAX_WAIT_MIN * 3.0))


def _worth_the_wait(options: list, whole_s: float) -> list:
    """`options` less those that wait past MAX_WAIT_MIN for a departure and still get there no
    sooner than riding the whole way (`whole_s`)."""
    return [
        o
        for o in options
        if o.total_s < whole_s or all(leg.wait_s <= MAX_WAIT_MIN * 60.0 for leg in o.legs)
    ]


def station_reach_m(whole_m: float | None) -> float:
    """How far from an end a station is tried with your own bike, in a straight line, on a trip
    that is `whole_m` ridden the whole way (`STATION_REACH_SHARE`)."""
    return max(BIKE_TO_STATION_M, STATION_REACH_SHARE * float(whole_m or 0.0))


# Every Metro station has elevators (WMATA: all 98 stations are accessible), so every one takes
# a bike. A station the elevator files miss (27 of them, NoMa-Gallaudet U among them) was left out,
# and a rider a block from NoMa was sent 14 min to another station (Stephen, 2026-10-21). Its
# bike entrance is then its nearest entrance, where the files have no elevator.
EVERY_STATION_TAKES_A_BIKE = True
SYSTEMS_PATH = Path(__file__).resolve().parent / "transitdata" / "systems.json"
BLACKOUTS_PATH = Path(__file__).resolve().parent / "transitdata" / "metro-bike-blackouts.json"
METRO_SYSTEM = "wmata-rail"
METRO_NAME = "Metro"  # its name in systems.json, which a leg carries
TYPICAL_PATH = Path(__file__).resolve().parent / "transitdata" / "metro-typical.json"


def _month(number: int) -> str:
    months = (
        t("January"), t("February"), t("March"), t("April"), t("May"), t("June"),
        t("July"), t("August"), t("September"), t("October"), t("November"), t("December"),
    )  # fmt: skip
    return months[number - 1]


# A timetable that has ended is said with a trip that starts or ends within this of one of its
# stops: as far as a station is walked to (`WALK_TO_STATION_M`).
SAID_NEAR_M = 1609.0


def day_said(day: date) -> str:
    """A date as a note says it, in the language in force: "July 4"."""
    return t("{month} {number}", month=_month(day.month), number=day.day)


def ended_words(system: str, last_day: date) -> str:
    """A system left out after its own timetable's end (`_without`)."""
    return t(
        "{system} is not planned for this date: its installed timetable ends {day}, {year}.",
        system=system,
        day=day_said(last_day),
        year=last_day.year,
    )


def beyond_words(start: date, last_day: date) -> str:
    """Metro's typical timetable alone, past the installed file (`_typical_beyond`)."""
    return t(
        "Only Metro is planned: the other timetables installed cover {first} to {last}, {year}.",
        first=day_said(start),
        last=day_said(last_day),
        year=last_day.year,
    )


def blackout_words(day: date) -> str:
    """The plain note on a blackout date: "Bikes aren't allowed on Metro today (July 4)."."""
    return t("Bikes aren't allowed on Metro today ({day}).", day=day_said(day))


def blackout_parked_words(day: date, place: str) -> str:
    """The same on a trip that parks the bike for it, in one line with where."""
    return t("No bikes on Metro today ({day}): park at {place}.", day=day_said(day), place=place)


# The holiday note in English (`holiday_words` says it in the language in force). Metro on its
# typical timetable has no holiday timetable: a holiday runs the typical file's `holiday` day
# type (Sunday), and the note says that instead.
HOLIDAY_WORDS = "Holiday: each system on its holiday timetable."
# Said in English whatever the language: the app finds these two among the notes by their words
# and says them itself, translated (frontend/src/lib/transit.ts SAID_IN_TIMES).
SCHEDULED_WORDS = "Scheduled service: check for track work and service alerts before you go."
# Every transit time a rider sees says where it is from, in one word (the owner, 2026-10-12:
# "Make it clear whether it's a schedule or live."): "8:12 am scheduled", "every 8 min,
# scheduled". GTFS timetables and Metro's typical timetable are both "scheduled"; live times
# (v0.7) will say "live". Each transit step and the departure carry it as `source`.
SCHEDULED = "scheduled"
# A departure WMATA predicts (core.transit_live.with_live_trains, with_live_buses): said "live".
LIVE = "live"
LIVE_WORDS = "Departures marked live are WMATA's predictions; the time on board is scheduled."
NO_TRANSIT_WORDS = (
    "No Metro, train or bus is scheduled between these places at this time: riding the whole"
    " way is the plan."
)


def no_transit_words() -> str:
    """`NO_TRANSIT_WORDS` in the language in force."""
    return t(
        "No Metro, train or bus is scheduled between these places at this time: riding the whole"
        " way is the plan."
    )


# The kinds of step. A transit step's mode is its system's (`TRANSIT_MODES`).
RIDE = "ride"  # your own bike
TAKE = "take"  # walk to a bikeshare dock and take a bike
SHARE = "bikeshare"  # ride a bikeshare bike and dock it
WALK = "walk"
ENTER = "enter"  # into a station, to the platform
EXIT = "exit"
METRO = "metro"
RAIL = "rail"
LIGHT_RAIL = "light-rail"
SUBWAY = "subway"
BUS = "bus"
FERRY = "ferry"  # its docks are the schedule's stations (`Stop.rail`), entered as `_access_leg`
TRANSIT_MODES = (METRO, RAIL, LIGHT_RAIL, SUBWAY, BUS, FERRY)


class Unavailable(Exception):
    """The schedule file is missing, unreadable or of another schema."""


def unavailable_said() -> str:
    """The refusal when this server has no transit times, in the rider's language."""
    return t("Transit times are not available on this server right now.")


class NoTransit(Exception):
    """No option at all can be made; the message says why, in words for a rider."""


# --- The schedule ------------------------------------------------------------------


@dataclass(frozen=True)
class System:
    index: int
    id: str
    name: str  # "Metro", "MARC"
    mode: str  # one of TRANSIT_MODES
    words: str  # "the MARC {route}"
    credit: str
    idle_notes: bool
    vehicle: str  # the bike rule: all, trip, offpeak or none
    rule: str  # the bike rule in words
    source: str
    typical: bool = False  # Metro's typical timetable (`with_typical_metro`), not a GTFS
    # A bus agency that states no bike rule: taken as a bike on the rack (the owner,
    # 2026-12-18: "It's very rare to have transit not include bikes"), its card says so.
    unclear: bool = False
    # The feed's own last day of service, when the file says it (scripts/build_transit_schedule):
    # a later day is not covered for this system (`load` leaves it out), never "no service".
    last_day: date | None = None
    # And its first, for a timetable posted before it starts: not covered until then. It can follow
    # the running one as a second row of its system (scripts/merge_transit_schedule.py).
    first_day: date | None = None
    # A rail system's lines by name, each its colour (GTFS `route_color`, "#FB1303"), as the
    # schedule carries them (scripts/build_transit_schedule.py `route_colours`): the map's station
    # and its card show them (the owner, 2026-12-20: "Pittsburgh has colored lines on its light
    # rail. Use those colors").
    colors: tuple[tuple[str, str], ...] = ()
    # Its kept routes by GTFS route id and name ("7": "46"): a realtime prediction names its route
    # by id (core.live_arrivals). Empty in a file built before v0.46.0.
    route_ids: tuple[tuple[str, str], ...] = ()
    # Its stops and routes are held by the numbers riders see, not their GTFS ids (systems.json
    # `public_ids`). False in a file built before v0.54.0.
    public_ids: bool = False
    # Minutes its own clock is behind the schedule's (`ZONE`): 60 for an agency in Central time
    # (scripts/build_transit_schedule.py `zone_shift_min`). Its rules by the hour go by its own.
    shift_min: int = 0
    # Its bans on bikes by day, hour and way (systems.json `bike.bans`, core.transit_bans), on top
    # of `vehicle`. Empty in a file built before v0.50.0.
    bans: tuple[transit_bans.Ban, ...] = ()

    def color(self, route: str) -> str | None:
        """`route`'s colour, "#RRGGBB", or None where the schedule gives it none."""
        return next((c for name, c in self.colors if name == route), None)

    def vehicle_words(self, routes) -> str:
        """The vehicle a step boards: "the MARC Penn Line", "bus B10". A route the feed names after
        the system itself (MDOT MTA's MARC GTFS calls every line "MARC") is not said twice: "the
        MARC", never "the MARC MARC" (Stephen, 2026-11-03: "fix the marc")."""
        name = self.name.lower()
        named = []
        for route in routes:
            route = route.strip()
            if route.lower().startswith(name + " "):
                route = route[len(name) + 1 :]
            if route and route.lower() != name and route not in named:
                named.append(route)
        if not named:
            bare = " ".join(self.words.replace("{route}", "").split())
            # "the MARC"; a bus whose route is its system's name keeps the name ("the Metrobus",
            # never "bus").
            return bare if self.name.lower() in bare.lower() else f"the {self.name}"
        return self.words.format(route=" or ".join(named))

    def route_name(self, route: str) -> str:
        """A route as a note names it: "MARC Camden Line", "Metro Orange Line"."""
        if route.lower() in self.name.lower():
            return self.name
        if self.name.lower() in route.lower():
            return route
        return f"{self.name} {route}"


@dataclass(frozen=True, slots=True)
class Stop:
    index: int
    name: str
    point: tuple[float, float]
    bike_entrance: tuple[float, float]
    bike: bool  # a bike can board here: WMATA's elevator, any MARC or MTA station, a bus stop
    entrances: tuple[tuple[float, float], ...]
    system: int
    rail: bool  # a station (entered and left), not a bus stop
    # Its bike entrance is an elevator the files know; else an entrance, often step-free
    # (Stephen, 2026-10-21: "a lot have walk-in entrances"), and the steps do not say elevator.
    elevator: bool = True
    # Every elevator a bike could use here is out (core.transit_live.blocked_stations): a trip
    # taking its own bike in or out here is ranked this many seconds down (`ELEVATOR_OUT_S`).
    elevator_out_s: float = 0.0
    # Every entrance a bike may use, `bike_entrance` (the map's) first; a bike leg takes the
    # one on its rider's side (`_bike_entrance`). Empty: `bike_entrance` alone.
    bike_entrances: tuple[tuple[float, float], ...] = ()
    # Its GTFS stop ids (a station's platforms and parent), or its public number where its system
    # has `public_ids`: a realtime feed names a stop by them
    # (core.live_arrivals). Empty in a file built before v0.46.0: nothing live there.
    ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Pattern:
    index: int
    system: int
    route: str  # "Red Line", "Penn Line", "B10"
    stops: tuple[int, ...]
    # Numbers held packed: arrays as `parse` reads them, plain tuples in Metro's typical timetable.
    runs: tuple[Sequence[int] | None, ...]  # per band, from the first stop, seconds
    # service index -> departures from the first stop, minutes * 2 + 1 where a bike may board
    trips: Mapping[int, Sequence[int]]
    # The track (the feed's shapes.txt, rail only) through each stop, and each stop's index in it;
    # empty where the feed has none (scripts/build_transit_schedule.py shape_cuts).
    shape: tuple[tuple[float, float], ...] = ()
    cuts: tuple[int, ...] = ()
    # The places in `stops` where riders may not get on, and may not get off (a commuter bus's
    # stops: on at one end, off at the other). Empty in a schedule built before they were read.
    no_board: frozenset[int] = frozenset()
    no_alight: frozenset[int] = frozenset()

    def boards_at(self, pos: int) -> bool:
        """Whether riders get on at place `pos`: never at the last stop."""
        return pos < len(self.stops) - 1 and pos not in self.no_board

    def alights_at(self, pos: int) -> bool:
        """Whether riders get off at place `pos`: never at the first stop."""
        return pos > 0 and pos not in self.no_alight

    def runs_at(self, minute: float) -> Sequence[int]:
        """The run times of the band at `minute`, else the nearest band's."""
        index = band_index(minute)
        order = sorted(range(len(BANDS)), key=lambda i: abs(i - index) if index is not None else -i)
        for i in order:
            if self.runs[i] is not None:
                return self.runs[i]
        raise Unavailable("a pattern has no run times")


@dataclass(frozen=True)
class Hop:
    """One ride from a stop to another: the wait, the ride, the routes that run it, the stops
    the one taken calls at (both ends included), and for an infrequent service the departure
    taken and the one after it (service-day minutes)."""

    wait_s: float
    ride_s: float
    routes: tuple[str, ...]
    path: tuple[int, ...]
    system: int
    pattern: int
    frequent: bool
    depart: float | None = None
    after: float | None = None
    later: tuple[float, ...] = ()  # every later departure seen, for a rider who misses one
    every: float | None = None  # a frequent service: minutes between departures
    first: float | None = None  # typical Metro before its first train: that train (minutes)
    # The patterns whose trains make this ride now (a frequent service's every one that has a
    # departure coming, an infrequent one's the train taken), for the ends they are signed to.
    serving: tuple[int, ...] = ()
    # The pattern each of `later` runs, in step with it: another line may be the next one.
    later_by: tuple[int, ...] = ()

    @property
    def total_s(self) -> float:
        return self.wait_s + self.ride_s


def band_index(minute: float) -> int | None:
    for index, (start, end, _name) in enumerate(BANDS):
        if start <= minute < end:
            return index
    return None


class _Through:
    """`Schedule.at_stop` of a packed schedule: read from the pack, and from `tail` for the stops
    after the packed ones."""

    __slots__ = ("_tail", "_view")

    def __init__(self, view: transit_pack.View, tail: dict[int, list[tuple[int, int]]]) -> None:
        self._view, self._tail = view, tail

    def get(self, stop: int, default=None):
        if stop < self._view.stops:
            return self._view.through(stop) or default
        return self._tail.get(stop, default)

    def __getitem__(self, stop: int) -> list[tuple[int, int]]:
        found = self.get(stop)
        if found is None:
            raise KeyError(stop)
        return found


@dataclass
class Schedule:
    """The timetables. The api's (`_read`) are packed: `stops` and `patterns` are then
    `transit_pack.Rows`, read like lists, each row made as it is asked for. A loop over all of
    either makes them all: ask `near`, `at_stop`, `serves`, `stop_by_id`, `stops_of` or `rail_stops`
    instead."""

    systems: list[System]
    stops: list[Stop] | transit_pack.Rows
    patterns: list[Pattern] | transit_pack.Rows
    services: list[str]  # per service: one 0 or 1 per day from `start`
    start: date
    days: int
    source: dict = field(default_factory=dict)
    # Said with every plan from it: Metro's typical timetable standing in for an installed file
    # that does not reach the date (`load`), or the systems left out (`_without`). Each phrase
    # with its places, worded when read (`note`): the schedule is cached across requests.
    said: tuple[Callable[[], str], ...] = ()
    # Metro's typical timetable's services, one per `TYPICAL_DAY_TYPES` (`with_typical_metro`);
    # () where Metro runs on WMATA's own GTFS or is not in the schedule.
    typical_services: tuple[int, ...] = ()
    # A federal holiday whose typical-Metro day type WMATA's live trains said (the service
    # day and the day type, `with_metro_day`); None: each holiday runs the file's `holiday`.
    metro_day: tuple[date, str] | None = None

    def __post_init__(self) -> None:
        # The packed rows, which have their own indexes; the ones made here are of the others.
        self.packed = self.stops.view if isinstance(self.stops, transit_pack.Rows) else None
        stops, patterns = (
            (self.stops, self.patterns)
            if self.packed is None
            else (self.stops.tail, self.patterns.tail)
        )
        at_stop: dict[int, list[tuple[int, int]]] = {}
        for pattern in patterns:
            for pos, stop in enumerate(pattern.stops):
                at_stop.setdefault(stop, []).append((pattern.index, pos))
        self.at_stop = at_stop if self.packed is None else _Through(self.packed, at_stop)
        self.grid: dict[tuple[int, int], list[int]] = {}
        for stop in stops:
            self.grid.setdefault(transit_pack.square(stop.point), []).append(stop.index)
        self._by_id: dict[tuple[int, str], int] | None = None

    def serves(self, stop: int, boarding: bool) -> bool:
        """Whether any pattern lets riders on (`boarding`) or off at the stop."""
        if self.packed is not None and stop < self.packed.stops:
            mark = transit_pack.BOARDS if boarding else transit_pack.ALIGHTS
            return bool(self.packed.flags(stop) & mark)
        return any(
            self.patterns[p].boards_at(pos) if boarding else self.patterns[p].alights_at(pos)
            for p, pos in self.at_stop.get(stop, ())
        )

    def stop_by_id(self, system: int, stop_id: str) -> Stop | None:
        """A system's stop by one of its GTFS stop ids (`Stop.ids`), or None."""
        if self.packed is not None:
            # No stop after the packed ones (Metro's typical timetable) has an id.
            if system >= len(self.packed.kept):
                return None
            found = (self.stops[i] for i in self.packed.with_id(system, stop_id))
            return next((stop for stop in found if stop_id in stop.ids), None)
        if self._by_id is None:
            self._by_id = {(s.system, i): s.index for s in self.stops for i in s.ids}
        index = self._by_id.get((system, stop_id))
        return None if index is None else self.stops[index]

    def stops_of(self, system: int) -> list[Stop]:
        """A system's stops, in order."""
        if self.packed is None:
            return [stop for stop in self.stops if stop.system == system]
        packed = self.packed.stops_of(system) if system < len(self.packed.kept) else ()
        return [
            *(self.stops[i] for i in packed),
            *(stop for stop in self.stops.tail if stop.system == system),
        ]

    def rail_stops(self) -> Iterable[Stop]:
        """The stations' stops, in order."""
        if self.packed is None:
            return (stop for stop in self.stops if stop.rail)
        rail = (self.stops[i] for i, _marks, _point in self.packed.rail(compact.WORLD))
        return chain(rail, (stop for stop in self.stops.tail if stop.rail))

    @property
    def last_day(self) -> date:
        return self.start + timedelta(days=self.days - 1)

    def covers(self, day: date) -> bool:
        return 0 <= (day - self.start).days < self.days

    @property
    def note(self) -> str:
        """`said`, in the language in force; "" for none."""
        return " ".join(words() for words in self.said)

    def note_by(self, *points: LonLat, reach_m: float = SAID_NEAR_M) -> str:
        """`note`, without a system that has ended and has no station within `reach_m` (as far as
        the trip looks for one) nor bus stop within `SAID_NEAR_M` of any of `points`: a trip
        inside DC said that three bus systems of Pennsylvania were not planned."""
        said = (
            w for w in self.said if (by := getattr(w, "by", None)) is None or by(points, reach_m)
        )
        return " ".join(words() for words in said)

    def active(self, day: date) -> frozenset[int]:
        """The services running on the service day `day`."""
        offset = (day - self.start).days
        if not 0 <= offset < self.days:
            return frozenset()
        return frozenset(i for i, bits in enumerate(self.services) if bits[offset] == "1")

    def near(self, point, limit_m: float, bus_m: float | None = None) -> list[tuple[float, Stop]]:
        """The stops within `limit_m` of `point`, nearest first; with `bus_m`, a bus stop only
        within that."""
        if bus_m is None:
            rail_m = bus_m = limit_m
        else:
            rail_m, limit_m = limit_m, max(limit_m, bus_m)
        lat_cells = math.ceil(limit_m / 1110.0)
        lon_cells = math.ceil(limit_m / (1110.0 * max(0.2, math.cos(math.radians(point[1])))))
        cx, cy = transit_pack.square(point)
        found = []
        for x in range(cx - lon_cells, cx + lon_cells + 1):
            for y in range(cy - lat_cells, cy + lat_cells + 1):
                for index in self.grid.get((x, y), ()):
                    stop = self.stops[index]
                    distance = _distance(point, stop.point)
                    if distance <= (rail_m if stop.rail else bus_m):
                        found.append((distance, stop))
        if self.packed is not None:
            for index, marks, place in self.packed.within(compact.around(point, limit_m)):
                distance = _distance(point, place)
                if distance <= (rail_m if marks & transit_pack.RAIL else bus_m):
                    found.append((distance, self.stops[index]))
        return sorted(found, key=lambda t: (t[0], t[1].index))

    def place(self, stop: Stop) -> str:
        """A stop as a step names it: a station by its name, a bus stop as "the stop at X"."""
        if stop.rail:
            return stop.name
        return f"the stop at {stop.name}" if stop.name else "the bus stop"


# Stephen, 2026-10-21: "I'd say an elevator outage is about a 15 minute penalty" (with no other
# elevator to use; "Most cyclists would just ride from the next station over"), on the ranking's
# score only, never the time shown, and "15 minutes for everyone". In the search, so the same
# line's next station is kept where it wins.
ELEVATOR_OUT_S = 900.0
# Stops of one station (its platforms) lie within this much of each other beyond the nearest.
SAME_STATION_M = 60.0


def with_elevators_out(schedule: Schedule, points, cost_s: float = ELEVATOR_OUT_S) -> Schedule:
    """The schedule with the Metro stations at `points` ([lon, lat]) costing `cost_s` to take
    a bike in or out of (`Stop.elevator_out_s`)."""
    if not points:
        return schedule
    metro = {s.index for s in schedule.systems if s.id == METRO_SYSTEM}
    rail = [stop for stop in schedule.rail_stops() if stop.system in metro]
    # Only the station at each point, not the next one over (Farragut North and West are
    # 227 m apart): the nearest Metro stop, and any of the same station's within
    # SAME_STATION_M more.
    marked: set[int] = set()
    for p in points:
        near = [(_distance(stop.point, p), stop.index) for stop in rail]
        near = [(d, i) for d, i in near if d <= STATION_NEAR_M]
        if near:
            closest = min(d for d, _ in near)
            marked.update(i for d, i in near if d <= closest + SAME_STATION_M)

    out = {i: replace(schedule.stops[i], elevator_out_s=cost_s) for i in marked}
    if schedule.packed is not None:
        return replace(schedule, stops=schedule.stops.with_changed(out))
    return replace(schedule, stops=[out.get(stop.index, stop) for stop in schedule.stops])


_PLATFORM_WAY = re.compile(r"\s+(?:nb|sb|eb|wb)$")
# All-capital words kept as written (up to three letters: "BWI", "MD", "W VA") but these.
_SMALL_WORDS = {"OF": "of", "ST": "St", "NEW": "New"}


def station_name(name: str, system: str) -> str:
    """A rail stop's name as a card says it: MDOT MTA's MARC feed writes "PENN STATION MARC sb"
    and "UNION STATION MARC Washington", said "Penn Station MARC" and "Union Station MARC" (the
    platform's way dropped, the words after the system's name too, capitals as a name has them)."""
    name = _PLATFORM_WAY.sub("", name.strip())
    cut = name.find(f" {system} ")
    if cut >= 0:
        name = name[: cut + len(system) + 1]
    words = name.split()
    plain = [w for w in words if w != system]
    # Only a name in MARC's form, ending in its system's name, all in capitals.
    if words[-1:] != [system] or not plain or any(w != w.upper() for w in plain):
        return name
    return " ".join(
        w if w == system else _SMALL_WORDS.get(w, w if len(w) <= 3 else w.capitalize())
        for w in words
    )


# A name a feed writes all in capitals, as Pittsburgh Regional Transit's T stops ("SOUTH HILLS
# JUNCTION STATION", "BROADWAY AVE AT BELASCO") and many bus agencies' stops, said as names are
# written (the owner, 2026-12-20: "Some of the new transit stations are shown way too big"): a
# street word's short form as the street signs have it, the small words small, an ordinal's ending
# small ("6th"); two letters ("PA", "NE"), a word with no vowel ("PNC", "WCCC") and the few longer
# acronyms named here kept in capitals.
_NAME_LOWER = frozenset("AT OF AND TO ON IN BY FOR OR FROM NEAR OPP".split())
_NAME_SHORT = {
    w.upper(): w
    for w in (
        "St Ave Av Rd Dr Ln Ct Pl Sq Mt Ft Pk Wy Cr Rt Jr Sr Blvd Pkwy Hwy Jct Ctr Hts Rte Tpke"
        " Cir Ter Ext Stn Bldg"
    ).split()
}
_NAME_ACRONYMS = frozenset(
    {"BWI", "CMU", "UPMC", "CCAC", "PRT", "MTA", "MARC", "WMATA", "NIH", "VRE", "USA", "YMCA"}
    | {"MSU", "NSU", "EVMC", "ICTC", "VTC", "DMV"}
)
_NAME_ORDINAL = frozenset({"ST", "ND", "RD", "TH"})
_NAME_ROMAN = re.compile(r"^(?:X{0,3})(?:IX|IV|V?I{0,3})$")
_NAME_PART = re.compile(r"[A-Z]+")


def _name_part(text: str) -> str:
    if text in _NAME_SHORT:
        return _NAME_SHORT[text]
    if (
        text in _NAME_ACRONYMS
        or len(text) <= 2
        or not set(text) & set("AEIOUY")
        or _NAME_ROMAN.match(text)
    ):
        return text
    if text.startswith("MC") and len(text) > 3:
        return "Mc" + text[2:].capitalize()
    return text.capitalize()


def plain_case(name: str) -> str:
    """`name` as it is written where its feed gives it all in capitals; else as given."""
    if not any(c.isalpha() for c in name) or any(c.islower() for c in name):
        return name
    out = []
    for i, word in enumerate(name.split(" ")):
        if i > 0 and word in _NAME_LOWER:
            out.append(word.lower())
            continue

        def part(m: re.Match, word=word) -> str:
            text, start = m.group(0), m.start()
            before = word[start - 1] if start > 0 else ""
            # "6TH", "WENDY'S": an ordinal's ending, an apostrophe's s, small; "66S" kept.
            if before.isdigit() and text in _NAME_ORDINAL or before == "'" and len(text) == 1:
                return text.lower()
            if before == "-" and text in _NAME_LOWER:
                return text.capitalize()  # "Dash-In"
            return _name_part(text)

        out.append(_NAME_PART.sub(part, word))
    return " ".join(out)


# The codes Maryland's bus feed ends a stop's name with, in small letters after a name in
# capitals: the way the bus runs, and far side, near side, mid-block or opposite.
_STOP_CODES = re.compile(r"(?:\s+(?:nb|sb|eb|wb|fs|ns|mb|opp))+$")


# What Tri River Transit's feed ends every stop's name with: "Clothier, call 304-824-2944 for a 3/4
# mile deviation".
_STOP_CALL = re.compile(r", call [\d-]+ for .*$")


def bus_stop_name(name: str) -> str:
    """A bus stop's name as it is said: WMATA's feed joins the two streets with a plus and writes
    them its own way ("M St NW+31 St NW", "Pennsylvania Av NW+22 St NW", "Friendship Heights+Bay
    C"): "M St NW & 31st St NW", "Pennsylvania Ave NW & 22nd St NW", "Friendship Heights, Bay C".
    A name with no plus is as given (its capitals as `plain_case` has them), less the codes it
    ends with ("GAY ST & LOMBARD ST nb": "Gay St & Lombard St"), a number to call and the "#" many
    of NJ TRANSIT's end with."""
    name = _STOP_CALL.sub("", name).rstrip("# ") or name
    name = plain_case(_STOP_CODES.sub("", name) or name)
    if "+" not in name:
        return name
    name = re.sub(r"\s*\+\s*(?=Bay\b)", ", ", name)
    name = re.sub(r"\s*\+\s*", " & ", name)
    name = re.sub(r"\bAv\b", "Ave", name)

    def ordinal(m: re.Match) -> str:
        n = int(m.group(0))
        teen = 11 <= n % 100 <= 13
        return f"{n}{'th' if teen else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"

    return re.sub(r"\b\d+(?= (?:St|Pl)\b)", ordinal, name)


_COLOUR = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _bans(bike: dict, system: str) -> tuple[transit_bans.Ban, ...]:
    """A system's `bike.bans`, their stations named as the schedule's stops are."""
    return transit_bans.parse(
        bike.get("bans") or (), lambda name: plain_case(station_name(name, system))
    )


def _systems(doc: dict) -> list[System]:
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise Unavailable(f"the transit schedule is not schema {SCHEMA}")
    if [b[2] for b in doc.get("bands", [])] != [b[2] for b in BANDS]:
        raise Unavailable("the transit schedule's bands are not this code's")
    return [
        System(
            i,
            s["id"],
            s["name"],
            s["mode"] if s["mode"] in TRANSIT_MODES else RAIL,
            s["words"],
            s.get("credit", ""),
            bool(s.get("idle_notes")),
            s["bike"]["vehicle"],
            s["bike"].get("rule", ""),
            s["bike"].get("source", ""),
            unclear=bool(s["bike"].get("unclear")),
            last_day=date.fromisoformat(s["last_day"]) if s.get("last_day") else None,
            first_day=date.fromisoformat(s["first_day"]) if s.get("first_day") else None,
            colors=tuple(
                (str(name), colour)
                for name, colour in (s.get("colors") or {}).items()
                if isinstance(colour, str) and _COLOUR.match(colour)
            ),
            route_ids=tuple(
                (str(rid), str(name)) for rid, name in (s.get("route_ids") or {}).items()
            ),
            public_ids=bool(s.get("public_ids")),
            shift_min=int(s.get("shift_min") or 0),
            bans=_bans(s["bike"], s["name"]),
        )
        for i, s in enumerate(doc["systems"])
    ]


# SEPTA's codes for the side of the corner a stop is on (far, near, mid-block), not for riders:
# "Broad St & Snyder Av - MBNS", "Chester Rd & 5th St - 2 FS".
_CORNER_SIDE = re.compile(r" - (?:\d )?(?:MB[FN]S?|[FN]S)(?: \d| layover)?$")


def _stop(i: int, s: dict, systems: list[System], one: Callable) -> Stop:
    system = systems[int(s["system"])]
    name = _CORNER_SIDE.sub("", s["name"])
    return Stop(
        i,
        bus_stop_name(name) if system.mode == BUS else plain_case(station_name(name, system.name)),
        one(tuple(s["point"])),
        one(tuple(s.get("bike_entrance") or s["point"])),
        # Every station takes a bike (`EVERY_STATION_TAKES_A_BIKE`); a bus stop, at the curb;
        # never a station its system's own rule leaves out (`no_bike`: the T's low platforms).
        not s.get("no_bike") and (bool(s["bike"]) or EVERY_STATION_TAKES_A_BIKE),
        one(tuple(one(tuple(e)) for e in s.get("entrances") or [s["point"]])),
        int(s["system"]),
        system.mode != BUS,
        bool(s["bike"]),
        bike_entrances=tuple(one(tuple(e)) for e in s.get("bike_entrances") or ()),
        ids=tuple(str(x) for x in s.get("ids") or ()),
    )


def _pattern(i: int, p: dict, stops: int) -> Pattern:
    """A pattern's row, in a schedule of so many `stops`."""
    stops_of = tuple(int(s) for s in p["stops"])
    if any(not 0 <= s < stops for s in stops_of):
        raise Unavailable("a pattern names a stop that is not listed")
    runs = tuple(None if r is None else array("i", (int(x) for x in r)) for r in p["runs"])
    if len(runs) != len(BANDS) or any(r is not None and len(r) != len(stops_of) for r in runs):
        raise Unavailable("a pattern's run times do not match its stops")
    trips = {int(k): array("i", (int(d) for d in v)) for k, v in p["trips"].items()}
    shape = tuple((float(x), float(y)) for x, y in p.get("shape") or ())
    cuts = tuple(int(c) for c in p.get("cuts") or ())
    # A track that does not fit its stops is left out (drawn stop to stop, as before).
    if len(cuts) != len(stops_of) or any(not 0 <= c < len(shape) for c in cuts):
        shape, cuts = (), ()
    return Pattern(
        i,
        int(p["system"]),
        str(p["route"]),
        stops_of,
        runs,
        trips,
        shape,
        cuts,
        frozenset(int(x) for x in p.get("no_board") or ()),
        frozenset(int(x) for x in p.get("no_alight") or ()),
    )


def _calendars(doc: dict) -> tuple[list[str], date, int, dict]:
    """The rest of a `Schedule`: its services, first day, days and source."""
    days = int(doc["days"])
    services = [str(s["days"]) for s in doc["services"]]
    if any(len(bits) != days for bits in services):
        raise Unavailable("a service's calendar is not the file's window")
    source = {s["id"]: s.get("source", {}) for s in doc["systems"]}
    return services, date.fromisoformat(doc["start"]), days, source


def parse(doc: dict) -> Schedule:
    """A schedule held as plain lists."""
    systems = _systems(doc)
    # One copy of each place: a bus stop's is its entrance too.
    seen: dict = {}

    def one(value):
        return seen.setdefault(value, value)

    stops = [_stop(i, s, systems, one) for i, s in enumerate(doc["stops"])]
    calendars = _calendars(doc)
    patterns = [_pattern(i, p, len(stops)) for i, p in enumerate(doc["patterns"])]
    return Schedule(systems, stops, patterns, *calendars)


# --- The packed schedule (core.transit_pack) -------------------------------------------------


def pack(doc: dict, path: Path) -> None:
    """Write `doc` packed at `path`, a row at a time, each checked as `parse` checks it."""
    systems = _systems(doc)
    marks = _MapMarks(systems)
    system = 0
    writer = transit_pack.Writer(path, len(systems))
    try:
        for i, row in enumerate(doc["stops"]):
            stop = _stop(i, row, systems, tuple)
            if stop.system != system:
                marks.next_system()
                system = stop.system
            marks.stop(stop)
            writer.stop(
                stop.system,
                stop.point,
                stop.rail,
                stop.ids,
                (
                    stop.name,
                    stop.point,
                    stop.bike_entrance,
                    stop.bike,
                    stop.entrances,
                    stop.system,
                    stop.rail,
                    stop.elevator,
                    stop.bike_entrances,
                    stop.ids,
                ),
            )
        services, start, days, source = _calendars(doc)
        for i, row in enumerate(doc["patterns"]):
            pattern = _pattern(i, row, len(writer.flags))
            marks.pattern(pattern)
            writer.pattern(
                pattern.system,
                pattern.stops,
                pattern.boards_at,
                pattern.alights_at,
                (
                    pattern.system,
                    pattern.route,
                    array("I", pattern.stops).tobytes(),
                    tuple(None if run is None else run.tobytes() for run in pattern.runs),
                    tuple((service, deps.tobytes()) for service, deps in pattern.trips.items()),
                    pattern.shape,
                    pattern.cuts,
                    pattern.no_board,
                    pattern.no_alight,
                ),
            )
        shown, lines = marks.done()
        for i, peak, street in shown:
            writer.flags[i] |= (
                transit_pack.ON_MAP
                | (transit_pack.PEAK if peak else 0)
                | (transit_pack.STREET if street else 0)
            )
        head = {k: doc[k] for k in ("schema", "bands", "systems")}
        writer.close(
            head
            | {
                "services": services,
                "start": start.isoformat(),
                "days": days,
                "source": source,
                "lines": lines,
            }
        )
    finally:
        writer.abandon()


def _packed_stop(view: transit_pack.View, i: int) -> Stop:
    name, point, bike_entrance, bike, entrances, system, rail, elevator, bikes, ids = view.stop(i)
    return Stop(
        i,
        name,
        point,
        bike_entrance,
        bike,
        entrances,
        view.system[system],
        rail,
        elevator,
        bike_entrances=bikes,
        ids=ids,
    )


def _packed_pattern(view: transit_pack.View, i: int) -> Pattern:
    system, route, stops, runs, trips, shape, cuts, no_board, no_alight = view.pattern(i)
    return Pattern(
        i,
        view.system[system],
        route,
        view.moved(array("I", stops)),
        tuple(None if run is None else array("i", run) for run in runs),
        {service: array("i", deps) for service, deps in trips},
        shape,
        cuts,
        no_board,
        no_alight,
    )


def _packed_rows(view: transit_pack.View) -> tuple[transit_pack.Rows, transit_pack.Rows]:
    return (
        transit_pack.Rows(view, view.stops, partial(_packed_stop, view), transit_pack.STOPS_KEPT),
        transit_pack.Rows(
            view, view.patterns, partial(_packed_pattern, view), transit_pack.PATTERNS_KEPT
        ),
    )


def unpack(path: Path) -> Schedule:
    """The schedule `pack` wrote at `path`, mapped."""
    packed = transit_pack.Pack(path)
    head = packed.head
    systems = _systems(head)
    return Schedule(
        systems,
        *_packed_rows(transit_pack.View(packed, range(len(systems)))),
        head["services"],
        date.fromisoformat(head["start"]),
        head["days"],
        head["source"],
    )


# The parsed schedule and which copy it is (`_copies`): one, replaced when a newer one is there.
_loaded: tuple[tuple, Schedule] | None = None
# Copies found unreadable, with why: not read again for every request.
_broken: dict[tuple, str] = {}


@lru_cache(maxsize=1)
def _areas_of(path: Path = SYSTEMS_PATH) -> dict[str, str]:
    """The map area (systems.json `area`) of each system added before its area is served, by id."""
    systems = json.loads(path.read_text())["systems"]
    return {s["id"]: s["area"] for s in systems if s.get("area")}


@lru_cache(maxsize=1)
def _saved_by_hand(path: Path = SYSTEMS_PATH) -> dict[str, str]:
    """The file of each system whose timetable the owner saves by hand (systems.json
    `feed.by_hand`), by id."""
    systems = json.loads(path.read_text())["systems"]
    return {s["id"]: s["feed"]["file"] for s in systems if s["feed"].get("by_hand")}


def off_map() -> frozenset[str]:
    """The systems, by id, whose map area this deployment does not serve (`RM_COVERAGE_AREAS`):
    not fetched (core.transit_refresh), and left out of any schedule that has them."""
    from django.conf import settings

    served = {*settings.COVERAGE_AREAS, *settings.COVERAGE_JOINED}
    return frozenset(sid for sid, area in _areas_of().items() if area not in served)


def load(path: Path, day: date | None = None) -> Schedule:
    """The current schedule: the file installed at `path` or the one the worker's refresh stored
    in the database (core.transit_refresh), whichever was built later, with Metro on its typical
    timetable where it has no WMATA rail GTFS (`with_typical_metro`). With neither, or one whose
    window does not reach `day` (the GTFS service day, `moment_of`, so a night's owl trips after
    midnight stay on it; default today: it has run out, say), Metro's typical timetable alone,
    from the day before `day`: it needs no refresh, so Metro stays while the other systems wait
    for a newer schedule (`schedule_alert` says so)."""
    day = day or datetime.now(ZONE).date()
    if not _copies(path):
        return typical_only(day)
    try:
        schedule = _read(path)
    except Unavailable:
        if path.exists():
            raise
        return typical_only(day)  # only the stored copy, and it is broken
    if not schedule.covers(day):
        return _typical_beyond(day, schedule.start, schedule.last_day)
    off = {s.index for s in schedule.systems if s.id in off_map()}
    ended = {s.index for s in schedule.systems if s.last_day is not None and s.last_day < day} - off
    waiting = {s.index for s in schedule.systems if s.first_day is not None and s.first_day > day}
    # A system's rows are in the order they start: the last that has started is in force.
    in_force = {s.id: s.index for s in schedule.systems if s.index not in waiting}
    gone = off | ended | waiting | {s.index for s in schedule.systems} - set(in_force.values())
    return _without(schedule, frozenset(gone), frozenset(ended)) if gone else schedule


_trimmed: dict[tuple[int, frozenset[int], frozenset[int]], tuple[Schedule, Schedule]] = {}
# Each trimmed copy keeps the rows it was last asked for (about 8 MB at most: `STOPS_KEPT` and
# `PATTERNS_KEPT` in transit_pack), or holds a whole schedule where that could not be packed: keep
# a few, and none of one read before (`_read`).
TRIMMED_KEPT = 4


def _without(schedule: Schedule, gone: frozenset[int], ended: frozenset[int]) -> Schedule:
    """`schedule` without the timetables (by system index) not in force: those that have ended
    (pipeline-1), have not started or have a later one in their place. A system left with none is
    not covered, so neither planned nor struck through as closed; one that ended is said with every
    plan. Metro's WMATA GTFS gives way to its typical timetable, as when no GTFS is installed."""
    key = (id(schedule), gone, ended)
    if key in _trimmed and _trimmed[key][0] is schedule:
        return _trimmed[key][1]
    kept = [s for s in schedule.systems if s.index not in gone]
    kept_ids = {s.id for s in kept}
    rest = (
        schedule.services,
        schedule.start,
        schedule.days,
        {k: v for k, v in schedule.source.items() if k in kept_ids},
    )
    if schedule.packed is not None:
        trimmed = _packed_without(schedule, kept, rest)
    else:
        trimmed = _listed_without(schedule, kept, rest)
    if METRO_SYSTEM not in kept_ids:
        trimmed = with_typical_metro(trimmed)
    said = []
    for system in schedule.systems:
        if system.index in ended and system.id not in kept_ids:
            words = partial(ended_words, system.name, system.last_day)
            words.by = partial(_stops_by, schedule, system.index)
            said.append(words)
    trimmed.said = tuple(said)
    for old in [k for k, v in _trimmed.items() if v[0] is not schedule]:
        del _trimmed[old]
    while len(_trimmed) >= TRIMMED_KEPT:
        del _trimmed[next(iter(_trimmed))]
    _trimmed[key] = (schedule, trimmed)
    return trimmed


def _stops_by(
    schedule: Schedule, system: int, points: Iterable[LonLat], reach_m: float = SAID_NEAR_M
) -> bool:
    """Whether `system` has a station within `reach_m`, or a bus stop within `SAID_NEAR_M`, of any
    of `points`."""
    return any(
        stop.system == system
        for point in points
        for _m, stop in schedule.near(point, reach_m, SAID_NEAR_M)
    )


def _packed_without(schedule: Schedule, kept: list[System], rest: tuple) -> Schedule:
    """`_without` of a packed schedule: the same rows, seen without the systems not `kept`."""
    view = schedule.packed
    count = len(view.kept)
    systems = [s for s in kept if s.index < count]
    stops, patterns = _packed_rows(
        transit_pack.View(view.pack, [view.kept[s.index] for s in systems])
    )
    trimmed = Schedule([replace(s, index=i) for i, s in enumerate(systems)], stops, patterns, *rest)
    if len(systems) == len(kept):
        return trimmed
    # Metro's typical timetable, after the packed rows: it takes new places, so it is made again.
    trimmed.services = trimmed.services[: schedule.typical_services[0]]
    del trimmed.source[METRO_SYSTEM]
    return with_typical_metro(trimmed)


def _listed_without(schedule: Schedule, kept: list[System], rest: tuple) -> Schedule:
    system_of = {s.index: i for i, s in enumerate(kept)}
    stop_of: dict[int, int] = {}
    stops = []
    for stop in schedule.stops:
        if stop.system in system_of:
            stop_of[stop.index] = len(stops)
            stops.append(replace(stop, index=len(stops), system=system_of[stop.system]))
    patterns = [
        replace(p, index=i, system=system_of[p.system], stops=tuple(stop_of[x] for x in p.stops))
        for i, p in enumerate(p for p in schedule.patterns if p.system in system_of)
    ]
    return Schedule(
        [replace(s, index=i) for i, s in enumerate(kept)],
        stops,
        patterns,
        *rest,
        # The services are kept as they are, so typical Metro's stay at their indices.
        typical_services=schedule.typical_services,
    )


@lru_cache(maxsize=8)
def _typical_beyond(day: date, start: date, last_day: date) -> Schedule:
    """Metro's typical timetable alone for a day the installed file does not reach (before its
    first day or after its last), saying so."""
    return replace(
        typical_only(day),
        said=(partial(beyond_words, start, last_day),),
    )


_BUILT = re.compile(r'"built"\s*:\s*"([^"]+)"')


def file_built(path: Path) -> datetime:
    """When the installed file was built, from its first line, else its own time."""
    with path.open(encoding="utf-8", errors="replace") as file:
        found = _BUILT.search(file.read(500))
    try:
        built = datetime.fromisoformat(found.group(1)) if found else None
    except ValueError:
        built = None
    if built is None or built.tzinfo is None:
        return datetime.fromtimestamp(path.stat().st_mtime, UTC)
    return built


# How long a process trusts what it last knew of the stored schedule's build time, so a request
# asks the database one small question a minute, not the whole schedule.
STORED_CHECK_S = 60.0
_stored_seen: tuple[float, datetime | None] | None = None


def _stored_built() -> datetime | None:
    """When the schedule in the database was built; None for none. The last answer stands where
    the database does not answer (or there is none, in a script)."""
    global _stored_seen
    if _stored_seen is not None and time.monotonic() - _stored_seen[0] < STORED_CHECK_S:
        return _stored_seen[1]
    built = _stored_seen[1] if _stored_seen is not None else None
    try:
        from .transit_refresh import stored_built

        built = stored_built()
    except Exception as error:  # noqa: BLE001 - the installed file is read without it
        logger.info("the stored transit schedule was not checked: %s", type(error).__name__)
    _stored_seen = (time.monotonic(), built)
    return built


_file_seen: tuple[tuple, datetime] | None = None


def _copies(path: Path) -> list[tuple]:
    """The copies of the schedule there are, as `_loaded`'s keys, the later built first:
    ("file", path, time, size) and ("stored", built)."""
    global _file_seen
    found = []
    try:
        stat = path.stat()
        key = ("file", str(path), stat.st_mtime_ns, stat.st_size)
        if _file_seen is None or _file_seen[0] != key:
            _file_seen = (key, file_built(path))
        found.append((_file_seen[1], key))
    except OSError:
        pass
    built = _stored_built()
    if built is not None:
        found.append((built, ("stored", built)))
    return [key for _built, key in sorted(found, reverse=True)]


def _opened(path: Path, key: tuple) -> tuple[tuple, BinaryIO]:
    """A copy's JSON, to be read a piece at a time, and its key: the stored one may have been
    replaced since it was seen."""
    global _stored_seen
    if key[0] == "file":
        return key, path.open("rb")
    from django.db import Error

    from .transit_refresh import stored

    try:
        row = stored()
    except Error as error:
        raise OSError(f"the database did not answer: {type(error).__name__}") from error
    if row is None:
        _stored_seen = (time.monotonic(), None)
        raise OSError("the stored one is gone")
    _stored_seen = (time.monotonic(), row[0])
    return ("stored", row[0]), row[1]


_SPACE = re.compile(r"[\s,:]*")
_DECODER = json.JSONDecoder()
# How much of a schedule's JSON is read at a time (bytes; a row is about 300, a long one 100 KB).
_PIECE = 256 * 1024


class _Reader:
    """The values of a JSON file one after another, read a piece at a time."""

    def __init__(self, file: BinaryIO) -> None:
        self._file, self._text, self._at = file, "", 0
        self._decode = codecs.getincrementaldecoder("utf-8")().decode
        self._ended = False

    def _more(self) -> bool:
        if self._ended:
            return False
        # At least as much again as is held, so a value of any length is tried only a few times.
        piece = self._file.read(max(_PIECE, len(self._text) - self._at))
        self._ended = not piece
        self._text = self._text[self._at :] + self._decode(piece, final=self._ended)
        self._at = 0
        return True

    def next(self) -> str:
        """The next character that is not a space, a comma or a colon."""
        while True:
            self._at = _SPACE.match(self._text, self._at).end()
            if self._at < len(self._text):
                return self._text[self._at]
            if not self._more():
                raise ValueError("the schedule ends early")

    def skip(self, mark: str) -> None:
        if self.next() != mark:
            raise ValueError(f"the schedule has no {mark} where one belongs")
        self._at += 1

    def value(self):
        self.next()
        while True:
            try:
                value, end = _DECODER.raw_decode(self._text, self._at)
            except ValueError:
                if not self._more():
                    raise
                continue
            # A number may go on in the next piece.
            if end == len(self._text) and self._more():
                continue
            self._at = end
            return value

    def rows(self) -> Iterable:
        self.skip("[")
        while self.next() != "]":
            yield self.value()
        self.skip("]")

    def last_rows(self, key: str, before: Iterable) -> Iterable:
        """The rows of `key`, which follow the rows `before`; then the file is read to its end,
        where a gzipped one is checked."""
        for _row in before:
            pass  # any not read yet
        if self.value() != key:
            raise ValueError(f"the schedule's {key} are not where they belong")
        yield from self.rows()
        while self._file.read(_PIECE):
            pass


def one_at_a_time(file: BinaryIO) -> dict:
    """The schedule's JSON, its stops and patterns decoded one by one as they are read, so the
    whole document is held neither as text nor as Python objects. The build and the merge write
    `stops`, then `patterns`, last (tests/test_transit_refresh.py)."""
    reader = _Reader(file)
    doc: dict = {}
    reader.skip("{")
    while reader.next() != "}":
        key = reader.value()
        if key != "stops":
            doc[key] = reader.value()
            continue
        doc["stops"] = reader.rows()
        doc["patterns"] = reader.last_rows("patterns", doc["stops"])
        break
    return doc


def parse_json(file: BinaryIO, dates_only: bool = False) -> Schedule:
    """`parse` of a schedule's JSON; with `dates_only`, without its stops and patterns, which are
    then neither decoded nor checked."""
    doc = one_at_a_time(file)
    return parse({**doc, "stops": (), "patterns": ()} if dates_only else doc)


class _Busy(Exception):
    """Another process is packing the schedule."""


@lru_cache(maxsize=1)
def _code() -> str:
    """This code and this Python, which a pack is only good for."""
    code = hashlib.sha256(sys.version.encode())
    for module in (__file__, transit_pack.__file__):
        code.update(Path(module).read_bytes())
    return code.hexdigest()


def _pack_folder(kind: str = "transit") -> Path:
    """Where this container's processes keep the packed schedules (or core.live_pack's readings): a
    folder no one else can write to. An OSError where there is none."""
    folder = Path(tempfile.gettempdir()) / f"routemaker-{kind}-{os.getuid()}"
    folder.mkdir(mode=0o700, exist_ok=True)
    found = folder.lstat()
    if not stat.S_ISDIR(found.st_mode) or found.st_uid != os.getuid() or found.st_mode & 0o022:
        raise PermissionError(f"{folder} is not this user's own")
    return folder


# The packed schedules kept: the installed copy's and the stored one's. A process still reading
# one that is deleted keeps it until it reads the next.
PACKS_KEPT = 2
# A pack still being written after this long was left by a process that was killed: one takes
# seconds.
PART_KEPT_S = 3600
# How many times a stored copy may be replaced by a later one as it is about to be packed.
PACK_TRIES = 3


def _pack_name(path: Path, key: tuple) -> str:
    # A file put in place of another of the same time and size has its own change time.
    changed = path.stat().st_ctime_ns if key[0] == "file" else 0
    return hashlib.sha256(repr((key, changed)).encode()).hexdigest()[:32] + _pack_suffix()


def _pack_suffix() -> str:
    """What the names of the packs this code can read end in."""
    return f"-{_code()[:16]}.pack"


def _written(folder: Path, suffix: str) -> list[tuple[float, Path]]:
    """The folder's files of one kind and when each was last written, the latest first. Another
    process may rename or delete one meanwhile."""
    found = []
    for file in folder.glob(f"*{suffix}"):
        with suppress(FileNotFoundError):
            found.append((file.stat().st_mtime, file))
    return sorted(found, reverse=True)


def _mapped(pack_path: Path) -> Schedule | None:
    try:
        return unpack(pack_path)
    except FileNotFoundError:
        return None
    except Exception as error:  # noqa: BLE001 - whatever is wrong with it, it is made again
        logger.warning("a packed transit schedule was damaged: %s", error)
        return None


def _before(folder: Path) -> Schedule | None:
    """The latest schedule packed here, whichever copy it is; None for none."""
    packs = (_mapped(pack) for _at, pack in _written(folder, _pack_suffix()))
    return next((schedule for schedule in packs if schedule is not None), None)


def _packed(path: Path, key: tuple) -> tuple[tuple, Schedule]:
    """A copy, packed: by this process where none has yet, the others then map the same file.
    Where another is at it, `_Busy` if this one has a schedule to go on with; a new worker, with
    none, takes the pack before it, and asks again at its next request (`_before`)."""
    folder = _pack_folder()
    for _try in range(PACK_TRIES):
        whole = folder / _pack_name(path, key)
        if (schedule := _mapped(whole)) is not None:
            return key, schedule
        with whole.with_suffix(".lock").open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if _loaded is not None:
                    raise _Busy from None
                if (schedule := _before(folder)) is not None:
                    return ("before", key), schedule
                fcntl.flock(lock, fcntl.LOCK_EX)
            if (schedule := _mapped(whole)) is not None:  # made while this one waited
                return key, schedule
            opened, file = _opened(path, key)
            with file:
                if opened == key:
                    return key, _pack_at(whole, file)
        # A later one is stored since: its pack has a lock of its own, which another may hold.
        key = opened
    raise OSError("the stored one was replaced each time it was read")


def _pack_at(whole: Path, file: BinaryIO) -> Schedule:
    """Pack a copy's JSON at `whole`, whose lock this process holds, and delete the older packs."""
    for at, left in _written(whole.parent, ".part"):
        if at < time.time() - PART_KEPT_S:
            left.unlink(missing_ok=True)
    part = whole.with_suffix(".part")
    try:
        pack(one_at_a_time(file), part)
        schedule = unpack(part)
        part.replace(whole)
    finally:
        part.unlink(missing_ok=True)
    for _at, old in _written(whole.parent, ".pack")[PACKS_KEPT:]:
        old.unlink(missing_ok=True)
        old.with_suffix(".lock").unlink(missing_ok=True)
    return schedule


def _copy(path: Path, key: tuple) -> tuple[tuple, Schedule]:
    """A copy, packed; held as plain lists, as before there were packs, where it cannot be (a disk
    that is full or cannot be written, a file whose rows are not by system)."""
    try:
        return _packed(path, key)
    except (OSError, transit_pack.Scattered) as error:
        key, file = _opened(path, key)  # an OSError here is the copy's own
        logger.warning("the transit schedule is not packed: %s", error)
        with file:
            return key, parse_json(file)


def preload() -> None:
    """In gunicorn's master, before the first fork (config.gunicorn_conf): the schedule packed, so
    that no rider waits for it. The master keeps nothing: a worker maps the pack in a moment, and
    one that has been replaced is let go once no worker reads it."""
    global _loaded, _stored_seen
    from django.conf import settings

    path = Path(settings.TRANSIT_SCHEDULE_PATH)
    if _copies(path):
        _read(path)
    _loaded = _stored_seen = None


def _read(path: Path, dates_only: bool = False) -> Schedule:
    """The latest built copy of the schedule that can be read (with typical Metro where it has no
    WMATA rail GTFS), kept until there is a later one; `Unavailable` when none can be.

    `dates_only` is `schedule_alert`'s: a stored copy not already held is read for its systems and
    dates alone, and not kept. Its stops and patterns were read whole before it was stored
    (scripts/merge_transit_schedule.py), so damage there is not alerted, only logged by the api that
    meets it. An installed file, which nothing has checked, is still read whole."""
    global _loaded
    why = "none is installed"
    for key in _copies(path):
        if _loaded is not None and _loaded[0] == key:
            return _loaded[1]
        if key in _broken:
            why = _broken[key]
            continue
        try:
            if dates_only and key[0] == "stored":
                key, file = _opened(path, key)
                with file:
                    return parse_json(file, dates_only=True)
            key, schedule = _copy(path, key)
            schedule = with_typical_metro(schedule)
        except _Busy:
            return _loaded[1]  # until the new one is ready
        except OSError as error:  # not read this time; the next request tries again
            why = str(error)
            continue
        except (
            ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError, Unavailable,
        ) as error:  # fmt: skip
            why = str(error)
            _broken[key] = why
            logger.warning("the %s transit schedule could not be read: %s", key[0], why)
            continue
        _loaded = (key, schedule)
        # What was kept for the schedule read before goes with it.
        _trimmed.clear()
        _map_stops.clear()
        return schedule
    raise Unavailable(f"the transit schedule could not be read: {why}")


# --- Metro's typical timetable -------------------------------------------------------------
#
# The owner, 2026-10-12: "Just use defaults. The wmata website has a typical timetable for
# rail." and "Rail is so frequent that it's not a major issue. It's bus where the API helps."
# Until WMATA's rail GTFS is built into the schedule (it needs a WMATA key), Metro runs on
# transitdata/metro-typical.json: each day type's opening hours, each line's minutes between
# trains per time band (wmata.com's line pages), and run times between stations (an estimate:
# the file's `about` and docs/SOURCES.md). Its trains are laid out evenly at those intervals and
# a wait is half the interval (`_hop`): no departure is named or counted down. Metrobus stays
# out until its own GTFS is built, and nothing is said about it.

# The window of a schedule of Metro's typical timetable alone, in days from the day before.
TYPICAL_DAYS = 400
TYPICAL_DAY_TYPES = ("monday-thursday", "friday", "saturday", "sunday")
_WEEKDAY_TYPES = ("monday-thursday",) * 4 + ("friday", "saturday", "sunday")


@lru_cache(maxsize=2)
def _typical_doc(path: Path = TYPICAL_PATH) -> dict:
    return json.loads(path.read_text())


def _metro_config() -> dict:
    systems = json.loads(SYSTEMS_PATH.read_text())["systems"]
    return next(s for s in systems if s["id"] == METRO_SYSTEM)


def typical_day_type(day: date, doc: dict | None = None) -> str:
    """The typical timetable's day type of a service day; a federal holiday runs the file's
    `holiday` day type."""
    doc = doc or _typical_doc()
    if is_federal_holiday(day):
        return doc["holiday"]
    return _WEEKDAY_TYPES[day.weekday()]


def _clock_min(value: str, hours: tuple[int, int]) -> int:
    """A clock time ("05:00") in service-day minutes ("26:00" is 2 am the next morning); "open"
    and "close" are the day's hours."""
    if value == "open":
        return hours[0]
    if value == "close":
        return hours[1]
    hour, minute = value.split(":")
    return int(hour) * 60 + int(minute)


def typical_departures(doc: dict, line: str, day_type: str) -> list[int]:
    """A line's trains from its terminals on a day type, in service-day minutes: from opening
    to closing, evenly at each band's interval ("every 4-5 min" is every 4.5)."""
    opens, closes = (_clock_min(v, (0, 0)) for v in doc["hours"][day_type])
    hours = (opens, closes)
    every = doc["lines"][line]["every"]
    bands = every["weekday"] if day_type in TYPICAL_DAY_TYPES[:2] else every[day_type]
    out: list[int] = []
    at = float(opens)
    for start, end, gap in bands:
        step = sum(gap) / len(gap) if isinstance(gap, list) else float(gap)
        at = max(at, float(_clock_min(start, hours)))
        while at < min(_clock_min(end, hours), closes):
            out.append(round(at))
            at += step
    return out


@lru_cache(maxsize=8)
def typical_only(day: date) -> Schedule:
    """Metro's typical timetable alone (no schedule installed), from the day before `day`."""
    return with_typical_metro(Schedule([], [], [], [], day - timedelta(days=1), TYPICAL_DAYS))


def with_typical_metro(schedule: Schedule, path: Path = TYPICAL_PATH) -> Schedule:
    """`schedule` with Metro on its typical timetable over the schedule's own window, unless it
    already has WMATA's rail GTFS, which then replaces the typical timetable with no setting."""
    if any(s.id == METRO_SYSTEM for s in schedule.systems):
        return schedule
    doc = _typical_doc(path)
    config = _metro_config()
    system = System(
        len(schedule.systems),
        METRO_SYSTEM,
        config["name"],
        config["mode"] if config["mode"] in TRANSIT_MODES else RAIL,
        config["words"],
        doc["credit"],
        bool(config.get("idle_notes")),
        config["bike"]["vehicle"],
        config["bike"].get("rule", ""),
        config["bike"].get("source", ""),
        typical=True,
        bans=_bans(config["bike"], config["name"]),
    )
    stops: list[Stop] = []
    index: dict[str, int] = {}
    for row in doc["stations"]:
        index[row["name"]] = len(schedule.stops) + len(stops)
        stops.append(
            Stop(
                index[row["name"]],
                row["name"],
                tuple(row["point"]),
                tuple(row["bike_entrance"]),
                bool(row["bike"]) or EVERY_STATION_TAKES_A_BIKE,
                tuple(tuple(e) for e in row["entrances"]),
                system.index,
                True,
                bool(row["bike"]),
                bike_entrances=tuple(tuple(e) for e in row.get("bike_entrances") or ()),
            )
        )
    # One service per day type, running on its days of the window.
    services = list(schedule.services)
    service_of: dict[str, int] = {}
    for day_type in TYPICAL_DAY_TYPES:
        service_of[day_type] = len(services)
        services.append(
            "".join(
                "1"
                if typical_day_type(schedule.start + timedelta(days=n), doc) == day_type
                else "0"
                for n in range(schedule.days)
            )
        )
    branches: dict[str, list[dict]] = {}
    for service in doc["services"]:
        branches.setdefault(service["line"], []).append(service)
    patterns: list[Pattern] = []
    for line, found in branches.items():
        trains = {t: typical_departures(doc, line, t) for t in TYPICAL_DAY_TYPES}
        for branch, service in enumerate(found):
            runs = [0]
            for run in service["run_s"]:
                runs.append(runs[-1] + int(run))
            # A line with two services alternates its trains between them (Silver, Yellow).
            trips = {
                service_of[t]: tuple(m * 2 + 1 for m in deps[branch :: len(found)])
                for t, deps in trains.items()
            }
            for order, cumulative in (
                (service["stations"], runs),
                (service["stations"][::-1], [runs[-1] - r for r in runs[::-1]]),
            ):
                patterns.append(
                    Pattern(
                        len(schedule.patterns) + len(patterns),
                        system.index,
                        f"{line} Line",
                        tuple(index[name] for name in order),
                        tuple(tuple(cumulative) for _band in BANDS),
                        trips,
                    )
                )
    return Schedule(
        [*schedule.systems, system],
        schedule.stops + stops,
        schedule.patterns + patterns,
        services,
        schedule.start,
        schedule.days,
        {**schedule.source, METRO_SYSTEM: {"file": path.name, "typical": True}},
        typical_services=tuple(service_of[t] for t in TYPICAL_DAY_TYPES),
    )


def with_metro_day(schedule: Schedule, day: date, day_type: str) -> Schedule:
    """The schedule with Metro's typical timetable running `day_type` on the service day `day`
    in place of the day type it was given (a federal holiday's `holiday`), said in its holiday
    note (`holiday_words`). Unchanged where Metro is not on its typical timetable (WMATA's own
    GTFS has its holidays day by day) or the day is outside the window."""
    if (
        not schedule.typical_services
        or not schedule.covers(day)
        or schedule.metro_day == (day, day_type)
    ):
        return schedule
    offset = (day - schedule.start).days
    services = list(schedule.services)
    for kind, index in zip(TYPICAL_DAY_TYPES, schedule.typical_services, strict=True):
        bit = "1" if kind == day_type else "0"
        services[index] = services[index][:offset] + bit + services[index][offset + 1 :]
    return replace(schedule, services=services, metro_day=(day, day_type))


# An agency's timetable with fewer days left than this is a line from `manage.py
# check_operations` and on the admin operations page (docs/OPERATIONS.md, "Transit schedule").
# Three weeks where its feed cannot be fetched, or nothing refreshes the schedule: a person has to
# act. A week where it can: agencies mostly post the next timetable near the end of this one.
STALE_DAYS = 21
STALE_FETCHED_DAYS = 7
# Said for this long after an agency's timetable has ended, then only on the operations page's list.
ENDED_SAID_DAYS = 14


def refresh_status() -> dict:
    """The worker's last refresh (core.transit_refresh.status), {} where there is none to read."""
    try:
        from .transit_refresh import status

        return status()
    except Exception:  # noqa: BLE001 - said as if nothing refreshed it
        return {}


def schedule_alert(path: Path, today: date | None = None) -> str | None:
    """`check_operations`' lines for the timetables about to run out, one an agency with the day
    it ends and why no newer one is in, or for a schedule that cannot be read; None when all are
    fresh or there is none (the transit ride types are optional, and say so themselves)."""
    if not _copies(path):
        return None
    try:
        schedule = _read(path, dates_only=True)
    except Unavailable as error:
        return f"transit: {error} ({path})"
    today = today or datetime.now(ZONE).date()
    see = " (docs/OPERATIONS.md, 'Transit schedule')"
    left = (schedule.last_day - today).days + 1
    if left <= 0:
        return (
            f"transit: the schedule ran out on {schedule.last_day}; transit plans use Metro's"
            f" typical timetable only until it is refreshed{see}"
        )
    lines = []
    if left < STALE_DAYS:
        lines.append(
            f"transit: the schedule runs out on {schedule.last_day}, {left} day(s) left; it has"
            f" not been refreshed{see}"
        )
    feeds = refresh_status().get("feeds") or {}
    off = off_map()
    for system in schedule.systems:
        end = system.last_day
        if system.id in off or end is None or end >= schedule.last_day:
            continue
        then = [s.first_day for s in schedule.systems[system.index + 1 :] if s.id == system.id]
        if any(first is None or first <= end + timedelta(days=1) for first in then):
            continue  # its next timetable is in
        came = feeds.get(system.id) or {}
        fetched = bool(came.get("fetched"))
        left = (end - today).days + 1
        if left >= (STALE_FETCHED_DAYS if fetched else STALE_DAYS) or left <= -ENDED_SAID_DAYS:
            continue
        if left <= 0:
            line = (
                f"transit: {system.name}'s timetable ran out on {end}; transit plans leave"
                f" {system.name} out until a newer one is in"
            )
        else:
            line = f"transit: {system.name}'s timetable runs out on {end}, {left} day(s) left"
        why = came.get("why")
        if system.id in _saved_by_hand():
            file = _saved_by_hand()[system.id]
            ask = f"save a new {file} by hand once its agency has posted one"
            lines.append(f"{line}; {ask}" + (f" ({why})" if why else "") + see)
        elif fetched:
            lines.append(f"{line}; {why or 'its agency has not posted a newer one yet'}")
        else:
            lines.append(line + (f"; its feed was not fetched: {why}" if why else "") + see)
    return "\n".join(lines) or None


# --- Bike blackout dates ---------------------------------------------------------------


@lru_cache(maxsize=4)
def _blackouts(path: Path) -> tuple[frozenset[str], frozenset[str]]:
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        logger.warning("the Metro bike blackout list could not be read: %s", path)
        return frozenset(), frozenset()
    recurring = frozenset(d["date"] for d in doc.get("recurring", []))
    dates = frozenset(d["date"] for d in doc.get("dates", []))
    return recurring, dates


def bike_blackout(day: date, path: Path = BLACKOUTS_PATH) -> bool:
    """Whether `day` is on the list of dates bikes are not allowed on Metro (the owner: bikes
    are allowed "at all times except" these): Metro takes no bike that day."""
    recurring, dates = _blackouts(path)
    return day.strftime("%m-%d") in recurring or day.isoformat() in dates


def blackout_day(moment: Moment) -> date | None:
    """The blackout date a moment falls in, or None: its service day (00:30 on July 5 is
    still July 4's service) or its calendar date (review TB-4)."""
    for day in (moment.service_day, moment.date):
        if bike_blackout(day):
            return day
    return None


# --- When ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Moment:
    service_day: date  # the GTFS service day (the day before, before 3:00 am)
    minute: float  # minutes after the service day's midnight
    date: date  # the calendar date the rider is travelling on
    holiday: bool

    @property
    def day_type(self) -> str:
        weekday = self.service_day.weekday()
        return "weekday" if weekday < 5 else ("saturday" if weekday == 5 else "sunday")

    @property
    def weekend(self) -> bool:
        return self.service_day.weekday() >= 5

    def rush(self, minute: float) -> bool:
        """Weekday rush hour (the `offpeak` bike rule's), on a working weekday."""
        return not self.weekend and not self.holiday and band_index(minute) in RUSH_BANDS


def day_zero(day: date) -> datetime:
    """GTFS's 00:00:00 of a service day: noon local time less 12 hours (the GTFS reference), in
    UTC, so a time is real elapsed time across a daylight-saving change (2026-11-01 has 25 hours
    and its 08:00 is still 8 am)."""
    noon = datetime(day.year, day.month, day.day, 12, tzinfo=ZONE)
    return noon.astimezone(UTC) - timedelta(hours=12)


def _moment(when: datetime, service_day: date) -> Moment:
    minute = (when.astimezone(UTC) - day_zero(service_day)).total_seconds() / 60.0
    holiday = is_federal_holiday(service_day)
    return Moment(service_day, minute, when.astimezone(ZONE).date(), holiday)


def moment_of(when: datetime) -> Moment:
    """The service day a time belongs to (before 3:00 am, the day before) and its minute."""
    local = when.astimezone(ZONE)
    service_day = local.date()
    if local.hour * 60 + local.minute < DAY_START_MIN:
        service_day -= timedelta(days=1)
    return _moment(when, service_day)


# From 11 pm to 5 am a trip may be on either service day: the day before's owl trips (GTFS times
# past 24:00, even past 27:00) and the new day's first, which SEPTA has from 00:00. Both are
# searched. Our defaults.
BOTH_DAYS = (23 * 60, 5 * 60)


def moments_of(when: datetime) -> list[Moment]:
    """The moment on its service day, then, from 11 pm to 5 am, on the other one too (before
    midnight that is the next day, at a minute below zero)."""
    first = moment_of(when)
    local = when.astimezone(ZONE)
    minute = local.hour * 60 + local.minute
    if BOTH_DAYS[1] <= minute < BOTH_DAYS[0]:
        return [first]
    if minute >= BOTH_DAYS[0]:
        other = local.date() + timedelta(days=1)
    elif first.service_day != local.date():
        other = local.date()
    else:
        other = local.date() - timedelta(days=1)
    return [first, _moment(when, other)]


def clock(minute: float, service_day: date | None = None, zone: ZoneInfo = ZONE) -> str:
    """A service-day minute as a clock: "7:42 am". With its service day, the wall-clock time in
    `zone`, the stop's own
    (as `_local`), so a daylight-saving night says the time the station clock shows; without
    one, the minute read as a plain day (tests and day-free notes). The minute it is in, never
    the next one: a 7:10:52 bus is the 7:10, as its sign and the app's card have it, and told
    "7:11" a rider could miss it."""
    minute = math.floor(minute + 1e-6)
    if service_day is not None:
        at = (day_zero(service_day) + timedelta(minutes=minute)).astimezone(zone)
        total = at.hour * 60 + at.minute
    else:
        total = minute % 1440
    hour, mins = divmod(total, 60)
    suffix = "am" if hour < 12 else "pm"
    return f"{(hour % 12) or 12}:{mins:02d} {suffix}"


# --- Legs and words ----------------------------------------------------------------------


def _distance(a, b) -> float:
    return haversine(Point(a[0], a[1]), Point(b[0], b[1]))


def walk_s(a, b) -> float:
    return _distance(a, b) * DETOUR / (WALK_SPEED_KMH / 3.6)


def ride_s(a, b, speed_kmh: float) -> float:
    return _distance(a, b) * DETOUR / (speed_kmh / 3.6)


def minutes(seconds: float) -> int:
    return max(1, round(seconds / 60))


def miles(metres: float) -> str:
    return f"{metres / bikeshare.METRES_PER_MILE:.0f} mi ({metres / 1000:.0f} km)"


def _pt(point) -> list[float]:
    return [round(point[0], 6), round(point[1], 6)]


class Train(NamedTuple):
    """One departure's own line, its vehicle in words and the stop it is signed to."""

    line: str
    vehicle: str
    toward: str | None


@dataclass(frozen=True)
class Leg:
    mode: str
    seconds: float
    coordinates: tuple[tuple[float, float], ...] = ()
    to: str | None = None  # a place's name; None: the destination, or no name
    lines: tuple[str, ...] = ()
    wait_s: float = 0.0
    change: bool = False  # a transit leg after a change at the same station
    bike: bool = False  # with your own bike (the elevator, on board, the rack)
    estimated: bool = False  # a ride timed from the straight line, not the router
    system: str = ""  # a transit leg's system: "Metro", "MARC"
    vehicle: str = ""  # a transit leg's vehicle in words: "the MARC Penn Line", "bus B10"
    depart: float | None = None  # an infrequent service: the departure taken
    after: float | None = None  # and the one after it
    later: tuple[float, ...] = ()  # the departures after `depart` that were seen, in order
    # Each of `later`'s own train, in step with it; empty where they are all the leg's one line.
    later_by: tuple[Train, ...] = ()
    # The line of the departure taken, one of `lines` (every line that makes the ride).
    taken: str | None = None
    # The leg as the timetable has it, before a live departure named its train.
    planned: Leg | None = None
    board_at: str | None = None  # a transit leg's first stop, by name
    service_day: date | None = None  # a transit leg's service day, for its clock times
    every: float | None = None  # a frequent service: minutes between departures
    first: float | None = None  # typical Metro before its first train: that train
    live: bool = False  # `depart` and `later` are WMATA's predictions (core.transit_live)
    elevator: bool = True  # a station's way in or out with the bike is a known elevator
    elevator_out: bool = False  # and every one is out (the option's row shows it)
    # A transit leg's stops in order, boarding and alighting included: (name, point, seconds
    # after leaving the first), for the stop-by-stop list (Stephen, 2026-11-02: "stop by stop
    # directions for transit"); and the way it runs, its last stop's name ("toward Shady Grove").
    stops: tuple[tuple[str, tuple[float, float], float], ...] = ()
    toward: str | None = None
    # Every line that makes the ride and where its trains are signed to, each once: ("Orange Line",
    # "New Carrollton"), ("Silver Line", "Downtown Largo") (Stephen, 2026-11-03: "Put the acceptable
    # destination options. you still need to know which train to get on").
    towards: tuple[tuple[str, str], ...] = ()
    # A walk's turns as the router gives them (`walk_turns.turns_of`), for turn-by-turn on foot.
    turns: tuple[dict, ...] = ()
    # A ride's time on busy roads and waiting at junctions, added again for ranking only
    # (`Option.score_s`), and its metres on busy roads, said with the option (`busy_m`).
    penalty_s: float = 0.0
    busy_m: float | None = None
    dock: bool = False  # an ENTER or EXIT at a ferry dock (`ACCESS_DOCK_S`), not a station
    # Into the station (or to the bus stop) on foot, your own bike locked up there first.
    parks: bool = False
    # A transit leg's ride in the schedule; and whether it is one that had the bike parked.
    hop: Hop | None = None
    no_bike: bool = False
    # Taking a share bike (`TAKE`) or returning it (`SHARE`), on top of the way there, so timing
    # the way as routed keeps it (`bikeshare.TAKE_BIKE_S`).
    dock_s: float = 0.0
    # The share bike taken (`TAKE`) or ridden (`SHARE`): `presets.BIKESHARE_BIKES`.
    share_bike: str = presets.BIKE_CLASSIC

    @property
    def step_s(self) -> float:
        """The step's own time, all but its wait."""
        return self.seconds + self.dock_s

    @property
    def total_s(self) -> float:
        return self.step_s + self.wait_s

    @property
    def source(self) -> str:
        """The word said after the step's departure times: "live" or "scheduled"."""
        return LIVE if self.live else SCHEDULED

    @property
    def arrive(self) -> float | None:
        """An infrequent service: when the rider reaches the stop (service-day minutes)."""
        return None if self.depart is None else self.depart - self.wait_s / 60.0

    @property
    def transit(self) -> bool:
        return self.mode in TRANSIT_MODES

    @property
    def planned_lines(self) -> tuple[str, ...]:
        """The lines the timetable's own departures were planned on, as an option is named."""
        return self.hop.routes if self.hop is not None else self.lines

    @property
    def after_line(self) -> str | None:
        """The next one's line, where it is not the one taken."""
        line = self.later_by[0].line if self.after is not None and self.later_by else None
        return line if line != self.taken else None

    def taking(self, depart: float) -> Leg:
        """The leg on one of its later departures, named as that one."""
        at = self.later.index(depart)
        rest = self.later[at + 1 :]
        leg = replace(self, depart=depart, after=rest[0] if rest else None, later=rest)
        if not self.later_by:
            return leg
        train = self.later_by[at]
        return replace(
            leg,
            later_by=self.later_by[at + 1 :],
            taken=train.line,
            vehicle=train.vehicle,
            toward=train.toward,
        )

    def _source_said(self) -> str:
        """`source` in a sentence, in the language in force ("scheduled", "live")."""
        return t("live") if self.live else t("scheduled")

    @property
    def zone(self) -> ZoneInfo:
        """The zone of the stop it leaves from, whose clock its departures are said by."""
        if self.stops:
            return zones.zone_of([self.stops[0][1]])
        return zones.zone_of(self.coordinates[:1])

    def clock(self, minute: float) -> str:
        """`clock` at the stop it leaves from."""
        return clock(minute, self.service_day, self.zone)

    def _clock_said(self, minute: float) -> str:
        """The same in a sentence, its zone named where the trip's times need it."""
        with zones.for_place(self.stops and [self.stops[0][1]] or self.coordinates[:1]):
            return self.clock(minute) + zones.suffix()

    def _after_words(self) -> str:
        if self.after is None:
            if self.live and self.every is not None:
                # WMATA predicts a few trains ahead: the last of them is not the last train.
                return t("every {n} min", n=max(1, round(self.every)))
            if self.mode == BUS:
                return t("no later bus within the hour")
            if self.mode == FERRY:
                return t("no later ferry within the hour")
            return t("no later train within the hour")
        time = self._clock_said(self.after)
        source = self._source_said() + (f" ({self.after_line})" if self.after_line else "")
        if self.mode == BUS:
            return t("next bus after that: {time} {source}", time=time, source=source)
        if self.mode == FERRY:
            return t("next ferry after that: {time} {source}", time=time, source=source)
        return t("next train after that: {time} {source}", time=time, source=source)

    def _vehicle_said(self) -> str:
        """The vehicle as a sentence names it: the schedule's words in English ("the MARC Penn
        Line", "bus B10"); in Spanish the line's name after its noun ("tren MARC Penn Line",
        "autobús B10"), the names as they are (routing audit D30)."""
        if not spanish():
            return self.vehicle
        name = self.vehicle.removeprefix("the ").replace(" or ", t(" or "))
        if self.mode == BUS:
            return t("bus {name}", name=name.removeprefix("bus "))
        if self.mode == FERRY:
            return t("ferry {name}", name=re.sub(r"(?i) ferry$", "", name))
        return t("train {name}", name=name)

    def words(self, last: bool = False) -> str:
        """The step as one sentence, in the language in force (`routemaker.lang`; routing
        audit D30). English is as it always was."""
        m = minutes(self.step_s)
        to = self.to or (t("your destination") if last else None)
        if self.mode == RIDE:
            return t("Ride {m} min to {place}.", m=m, place=to) if to else t("Ride {m} min.", m=m)
        if self.mode == TAKE and self.share_bike == presets.BIKE_EBIKE:
            return t(
                "Walk {m} min to the bikeshare dock at {place} and take an e-bike.",
                m=m,
                place=self.to,
            )
        if self.mode == TAKE:
            return t(
                "Walk {m} min to the bikeshare dock at {place} and take a classic bike.",
                m=m,
                place=self.to,
            )
        if self.mode == SHARE:
            return t("Ride the bikeshare bike {m} min and dock it at {place}.", m=m, place=self.to)
        if self.mode == WALK:
            return t("Walk {m} min to {place}.", m=m, place=to) if to else t("Walk {m} min.", m=m)
        if self.dock and not self.parks:
            if self.mode == ENTER:
                return t("Allow {m} min to board.", m=m)
            return t("Allow {m} min to get off.", m=m)
        lift = self.bike and self.elevator
        if self.parks:
            if self.seconds > PARK_S and not self.dock:
                return t("Park your bike and go in: about {m} min.", m=m)
            return t("Park your bike: about {m} min.", m=m)
        if self.mode == ENTER:
            if lift:
                return t("About {m} min into the station by the elevator.", m=m)
            return t("About {m} min into the station.", m=m)
        if self.mode == EXIT:
            if lift:
                return t("About {m} min out of the station by the elevator.", m=m)
            return t("About {m} min out of the station.", m=m)
        vehicle = self._vehicle_said()
        # The way it runs (its last stop), where that is not the stop the rider gets off at:
        # "the Red Line toward Shady Grove" (stop-by-stop transit, 2026-11-02).
        if self.toward and self.toward != (self.to or "").removeprefix("the stop at "):
            vehicle = t("{vehicle} toward {place}", vehicle=vehicle, place=self.toward)
        if self.mode == BUS and self.bike:
            board = t("Put your bike on the front rack of {vehicle}", vehicle=vehicle)
        elif self.change:
            board = t("Change to {vehicle}", vehicle=vehicle)
        elif self.mode == FERRY:
            board = t("Take {vehicle}", vehicle=vehicle)
        else:
            board = t("Board {vehicle}", vehicle=vehicle)
        # The time on board, after the boarding ("ride 10 min to Federal Triangle"): a transit
        # ride, worded apart from a bike ride's "Ride 10 min to ..." above.
        ride = t("ride {m} min to {place}", m=m, place=to) if to else t("ride {m} min", m=m)
        if self.depart is None:
            wait = t("about {m} min wait", m=minutes(self.wait_s))
            source = t("scheduled")
            if self.first is not None:
                # Before opening (#111's review): the first train, not the interval after it.
                return t(
                    "{board} (first train {time} {source}; {wait}); {ride}.",
                    board=board,
                    time=clock(self.first, self.service_day),
                    source=source,
                    wait=wait,
                    ride=ride,
                )
            if self.every is None:
                return t(
                    "{board} ({wait}, {source}); {ride}.",
                    board=board,
                    wait=wait,
                    source=source,
                    ride=ride,
                )
            return t(
                "{board} (every {n} min, {source}; {wait}); {ride}.",
                board=board,
                n=max(1, round(self.every)),
                source=source,
                wait=wait,
                ride=ride,
            )
        # An infrequent service (the owner, 2026-10-12): the departure, when the rider gets
        # there and the time to spare, and the one after it. The app takes the "you arrive"
        # clause out once riding (frontend/src/lib/rideTrip.ts withoutSpare, in both languages).
        place = t(" from {place}", place=self.board_at) if self.board_at else ""
        head = t(
            "{board} at {time} {source}{from}",
            board=board,
            time=clock(self.depart, self.service_day),
            source=self._source_said(),
            **{"from": place},
        )
        return t(
            "{head}: you arrive {time}, {spare} min spare; {after}. {ride}.",
            head=head,
            time=clock(round(self.arrive), self.service_day),
            spare=round(self.wait_s / 60),
            after=self._after_words(),
            ride=ride[:1].upper() + ride[1:],
        )


def _total(legs) -> float:
    return sum(leg.total_s for leg in legs)


def _nearest_entrance(stop: Stop, point) -> tuple[float, float]:
    candidates = stop.entrances or (stop.point,)
    return min(candidates, key=lambda e: _distance(point, e))


def _bike_entrance(stop: Stop, point) -> tuple[float, float]:
    """The entrance a bike uses at `stop` coming from or going to `point`: of its bike
    entrances (its elevators, where it has them), the nearest `point`.

    It was always the one nearest the station's centre: on the stations whose elevators stand
    either side of a highway (Herndon and Reston on the Dulles Toll Road, Tysons and its
    neighbours in Route 7's median, Friendship Heights either side of Wisconsin Avenue) a rider
    from the far side was routed round to it, and a transfer left by whichever entrance was
    nearest, stairs included (hunt M5)."""
    candidates = stop.bike_entrances or (stop.bike_entrance,)
    return min(candidates, key=lambda e: (_distance(point, e), candidates.index(e)))


# --- Departures and reach ----------------------------------------------------------------


class _Day:
    """One plan's view of the schedule: the moment, the services running, the bike rule."""

    def __init__(self, schedule: Schedule, moment: Moment, bike: bool) -> None:
        self.schedule = schedule
        self.moment = moment
        self.bike = bike
        self.active = schedule.active(moment.service_day)
        # By stop, minute and the ids of what narrowed it, which are kept too: a set let go
        # between two searches gave its id, and so its answer, to the next one's.
        self._cache: dict[tuple, tuple[object, object, dict[int, Hop]]] = {}
        # A blackout date: no bike on Metro at all (a rider on foot still rides it).
        self.blackout_day = blackout_day(moment) if bike else None
        self.blackout = self.blackout_day is not None
        # How a ride with no trace is priced (`priced`): as the whole ride is.
        self.pricing = UNPRICED
        # The longest wait for a departure offered (`wait_cap_min`): the plan sets it from what
        # riding the whole way costs.
        self.max_wait_min = float(MAX_WAIT_MIN)
        # The bans that may hold on this service day or past its midnight, by system.
        days = (moment.service_day, moment.service_day + timedelta(days=1))
        self.bans: dict[int, tuple[transit_bans.Ban, ...]] = {}
        for system in schedule.systems if bike else ():
            held = tuple(ban for ban in system.bans if any(ban.on(day) for day in days))
            if held:
                self.bans[system.index] = held
        self._names: dict[int, tuple[str, ...]] = {}
        self._only: dict[int, frozenset[int]] = {}

    def banned(self, pattern: Pattern, start: int, pos: int, later: int) -> bool:
        """Whether a ban keeps a bike off the trip that starts at `start` (minutes), boarded at its
        stop `pos` and left at `later`."""
        bans = self.bans.get(pattern.system)
        if not bans:
            return False
        if pattern.index not in self._names:
            stops = self.schedule.stops
            self._names[pattern.index] = tuple(stops[s].name.lower() for s in pattern.stops)
        names, runs = self._names[pattern.index], pattern.runs_at(start)
        day = self.moment.service_day
        own = start - self.schedule.systems[pattern.system].shift_min  # by the agency's own clock
        return any(
            ban.bars(day, pattern.route, names, lambda i: own + runs[i] / 60.0, pos, later)
            for ban in bans
        )

    def may_bar(self, stop: Stop) -> bool:
        """Whether a bike may be kept off anything that serves `stop` today."""
        if not stop.bike:
            return True
        for index, _pos in self.schedule.at_stop.get(stop.index, ()):
            pattern = self.schedule.patterns[index]
            system = self.schedule.systems[pattern.system]
            if (
                system.vehicle in ("none", "offpeak")
                or pattern.system in self.bans
                or (self.blackout and system.id == METRO_SYSTEM)
                or any(
                    not d & 1 for s, deps in pattern.trips.items() if s in self.active for d in deps
                )
            ):
                return True
        return False

    def bars(self, hop: Hop, minute: float) -> bool:
        """Whether a bike is kept off `hop`, a ride taken on foot by a rider at its first stop at
        `minute`: one of its two stops takes no bike, or with one it is a later train, or none.
        Later by a minute at least: `reach` keeps its answers by the tenth of a minute, and the
        seconds between two such read as a ban on Metro, which has none (2026-12-27)."""
        stop, to = hop.path[0], hop.path[-1]
        if not (self.schedule.stops[stop].bike and self.schedule.stops[to].bike):
            return True
        same = self.reach(stop, minute, None, self._only.setdefault(to, frozenset({to}))).get(to)
        return same is None or same.total_s >= hop.total_s + 60.0

    def boards(self, pattern: Pattern, minute: float, encoded: int) -> bool:
        if not self.bike:
            return True
        system = self.schedule.systems[pattern.system]
        if self.blackout and system.id == METRO_SYSTEM:
            return False
        rule = system.vehicle
        if rule == "none" or not encoded & 1:
            return False
        return not (rule == "offpeak" and self.moment.rush(minute - system.shift_min))

    def departures(self, pattern: Pattern, pos: int, minute: float) -> list[float]:
        """The next `DEPARTURES_SEEN` departures of `pattern` from its stop `pos` at or after
        `minute` (enough to tell a frequent service from a near pair). Each trip is timed with
        the run times of its own band (the band it starts in), as the station card's are
        (`_departures_at`), so a trip that started before a band edge keeps its own times."""
        return [at for at, _start in self.trips_from(pattern, pos, minute, pos + 1)]

    def trips_from(
        self, pattern: Pattern, pos: int, minute: float, later: int | None = None
    ) -> list[tuple[float, int]]:
        """`departures`, each with its trip's start minute (whose band times the rest of it).
        `later`: the stop got off at, for the bans on bikes (`banned`), unread without it."""
        found: list[tuple[float, int]] = []
        reach = [runs[pos] / 60.0 for runs in pattern.runs if runs is not None]
        if not reach:
            reach = [pattern.runs_at(minute)[pos] / 60.0]
        # A trip started this long before `minute` may still be on its way to the stop.
        low = math.ceil(minute - max(reach) - 1e-9) * 2
        soonest = min(reach)
        offsets: dict[int | None, float] = {}
        for service, deps in pattern.trips.items():
            if service not in self.active:
                continue
            taken = 0
            for encoded in deps[bisect_left(deps, low) :]:
                start = encoded >> 1
                # far enough for a missed one's next two, whichever band times it
                if start + soonest - minute > MAX_WAIT_MIN * 3:
                    break
                band = band_index(start)
                if band not in offsets:
                    offsets[band] = pattern.runs_at(start)[pos] / 60.0
                at = start + offsets[band]
                if at - minute > MAX_WAIT_MIN * 3:
                    continue
                if at < minute or not self.boards(pattern, at, encoded):
                    continue
                if later is not None and self.banned(pattern, start, pos, later):
                    continue
                found.append((at, start))
                taken += 1
                if taken == DEPARTURES_SEEN:
                    break
        return sorted(found)[:DEPARTURES_SEEN]

    def reach(self, stop: int, minute: float, patterns=None, targets=None) -> dict[int, Hop]:
        """Every stop one ride from `stop` leaving at or after `minute`, with its wait and ride
        (`patterns` and `targets` narrow it: the second leg's search)."""
        key = (stop, round(minute, 1), id(patterns), id(targets))
        if key in self._cache:
            return self._cache[key][2]
        schedule = self.schedule
        # to -> [(departures, ride s, pattern, pos, later)]
        groups: dict[int, list] = {}
        for p_index, pos in schedule.at_stop.get(stop, ()):
            if patterns is not None and p_index not in patterns:
                continue
            pattern = schedule.patterns[p_index]
            if not pattern.boards_at(pos):
                continue
            trips = self.trips_from(pattern, pos, minute)
            if not trips or trips[0][0] - minute > self.max_wait_min:
                continue
            deps = [at for at, _start in trips]
            # The ride by the first trip's own band, as its departure is: down the line it
            # arrives when the station card says it leaves there.
            runs = pattern.runs_at(trips[0][1])
            for later in range(pos + 1, len(pattern.stops)):
                to = pattern.stops[later]
                if to == stop or not pattern.alights_at(later):
                    continue
                if targets is not None and to not in targets:
                    continue
                if self.bike and not schedule.stops[to].bike:
                    continue
                if pattern.system in self.bans:
                    # Which trips take the bike depends on where it gets off.
                    trips = self.trips_from(pattern, pos, minute, later)
                    if not trips or trips[0][0] - minute > self.max_wait_min:
                        continue
                    deps = [at for at, _start in trips]
                    runs = pattern.runs_at(trips[0][1])
                ride = float(max(0, runs[later] - runs[pos]))
                groups.setdefault(to, []).append((deps, ride, pattern, pos, later))

        def ran(entries, since: float) -> bool:
            for _deps, _ride, pattern, pos, later in entries:
                # One a bike may not board has not started for this rider (`banned`).
                off = later if pattern.system in self.bans else None
                left = (pattern.index, pos, off, since)
                if left not in before:
                    trips = self.trips_from(pattern, pos, since, off)
                    before[left] = bool(trips) and trips[0][0] < minute
                if before[left]:
                    return True
            return False

        before: dict[tuple, bool] = {}
        out = {}
        for to, entries in groups.items():
            system = schedule.systems[schedule.stops[to].system]
            out[to] = _hop(minute, entries, system.typical, system.mode == RAIL, ran)
        self._cache[key] = (patterns, targets, out)
        return out


# How many departures decide whether a service is frequent: every gap between them must be at
# most `FREQUENT_MIN`, so a near pair before a long gap is not taken for a frequent service.
DEPARTURES_SEEN = 4
FREQUENT_SEEN = 3


def _distinct(times) -> list[float]:
    """The departures in order, two within half a minute counted once."""
    distinct: list[float] = []
    for dep in sorted(times):
        if not distinct or dep - distinct[-1] >= 0.5:
            distinct.append(dep)
    return distinct


def headway(times) -> float:
    """The mean gap between the next departures when every gap is at most `FREQUENT_MIN` over
    at least `FREQUENT_SEEN` of them (two patterns leaving the same minute count once); else
    infinity: the service is not frequent, and the actual next departure is waited for."""
    seen = _distinct(times)[:DEPARTURES_SEEN]
    if len(seen) < FREQUENT_SEEN:
        return math.inf
    gaps = [b - a for a, b in zip(seen, seen[1:], strict=False)]
    if max(gaps) > FREQUENT_MIN:
        return math.inf
    return sum(gaps) / len(gaps)


def running_headway(minute: float, times) -> float:
    """`headway` where the first of `times` is within one interval of `minute` (and a minute's
    grace), as the station card has it (`_line_times`); else infinity: the service has not started
    yet, and its first departure is waited for."""
    every = headway(times)
    return every if every < math.inf and min(times) - minute <= every + 1 else math.inf


def typical_wait_min(minute: float, times) -> tuple[float, float | None]:
    """The wait on Metro's typical timetable, and the minutes between its trains: half the
    interval (the mean gap of the next few), or, before the first train or for the last, the
    time until it (the interval None for the last)."""
    seen = _distinct(times)[:DEPARTURES_SEEN]
    every = (seen[-1] - seen[0]) / (len(seen) - 1) if len(seen) > 1 else math.inf
    until = seen[0] - minute
    wait = until if len(seen) == 1 or until > every else every / 2.0
    return wait, None if math.isinf(every) else every


def typical_first(minute: float, times) -> float | None:
    """Before the first train (the wait to it longer than the interval after it): that train's
    minute, which the step names in place of the interval; else None."""
    seen = _distinct(times)[:DEPARTURES_SEEN]
    if len(seen) < 2:
        return None
    every = (seen[-1] - seen[0]) / (len(seen) - 1)
    return seen[0] if seen[0] - minute > every else None


# Patterns to one stop whose rides differ by at most this are one service for the wait (the
# lines sharing Metro's tracks, a bus route's branches); past it a quicker one is a strategy of its
# own (`_hop`).
SAME_RIDE_S = 120.0


def _ride_groups(entries) -> list[list]:
    """The entries by ride time, quickest first, as the prefixes a rider might board: the
    quickest group alone, then it and the next, and so on (rides within `SAME_RIDE_S` of the one
    before stay together)."""
    ordered = sorted(entries, key=lambda e: (e[1], e[2].index))
    groups: list[list] = []
    for entry in ordered:
        if groups and entry[1] - groups[-1][-1][1] <= SAME_RIDE_S:
            groups[-1].append(entry)
        else:
            groups.append([entry])
    return [[e for group in groups[: n + 1] for e in group] for n in range(len(groups))]


def _expected_ride(entries, times) -> float:
    """The ride a rider boarding the first of `entries` to come can expect: each one's ride
    weighted by its share of the next departures seen (`times`, distinct)."""
    seen = _distinct(times)[:DEPARTURES_SEEN]
    until = seen[-1] + 0.25 if seen else math.inf
    weights = [sum(1 for t in deps if t <= until) for deps, *_rest in entries]
    total = sum(weights)
    if not total:
        return min(e[1] for e in entries)
    return sum(w * e[1] for w, e in zip(weights, entries, strict=True)) / total


def _hop(
    minute: float,
    entries,
    typical: bool = False,
    timed: bool = False,
    ran: Callable[[list, float], bool] = lambda _entries, _since: True,
) -> Hop:
    """The ride to one stop from the patterns that go there, the quickest door to door taken.
    On Metro's typical timetable the wait is always `typical_wait_min`, never a departure.

    `timed`: commuter rail, whose trains are met by the timetable however many lines share the
    track: SEPTA's at Jefferson came out at a 2 min wait, half the mean gap of its lines, when the
    next was 4 min off, so changing to it beat the direct train it was.

    `ran(entries, since)`: whether any of them left between `since` and `minute`. Where none did,
    the first is the day's first, and is waited for: half an interval of a service not yet
    started promised a 5:59 am train at a station whose first is 6:04.

    A frequent service's wait is half the headway of every pattern it merges, so its ride is
    what boarding the first to come gives: their rides weighted by their departures. It was the
    quickest pattern's ride, so a local and a limited route on the same stops (S2 every 12 min
    with a 30 min ride, S9 every 12 with 12) came out at a 3 min wait and a 12 min ride, quicker
    than either bus (hunt M3). Each quicker set of patterns alone (`_ride_groups`) is a
    strategy too, frequent or waited for at its next departure, and the quickest is taken:
    waiting for the S9 (6 + 12 min) beats boarding the first bus (3 + about 21)."""

    def interval(group, times) -> float:
        every = math.inf if timed else running_headway(minute, times)
        return every if every == math.inf or started(group, times, every) else math.inf

    def started(group, times, every: float) -> bool:
        # One within half an interval is caught in the wait counted. Looked for as far back as a
        # frequent service's longest gap: after an uneven one, the next is not the day's first.
        since = minute - max(every, FREQUENT_MIN) - 1.0
        return times[0] - minute <= every / 2.0 or ran(group, since)

    def typical_wait(group, times) -> tuple[float, float | None, float | None]:
        """`typical_wait_min`, and `typical_first`."""
        wait, gap = typical_wait_min(minute, times)
        first = typical_first(minute, times)
        if first is None and gap is not None and not started(group, times, gap):
            wait, first = times[0] - minute, times[0]
        return wait, gap, first

    best = None
    for group in _ride_groups(entries):
        times = sorted(t for deps, *_rest in group for t in deps)
        every = interval(group, times)
        if typical or every <= FREQUENT_MIN:
            wait = typical_wait(group, times)[0] if typical else every / 2.0
            cost = wait + _expected_ride(group, times) / 60.0
        else:
            cost = min(e[0][0] + e[1] / 60.0 for e in group) - minute
        if best is None or cost < best[0] - 1e-9:
            best = (cost, group)
    entries = best[1]
    times = sorted(t for deps, *_rest in entries for t in deps)
    first = min(entries, key=lambda e: (e[0][0] + e[1] / 60.0, e[2].index))
    deps, ride, pattern, pos, later = first
    path = pattern.stops[pos : later + 1]
    every = interval(entries, times)
    if typical or every <= FREQUENT_MIN:
        routes = tuple(sorted({e[2].route for e in entries}))
        ride = _expected_ride(entries, times)
        wait, gap, first = typical_wait(entries, times) if typical else (every / 2.0, every, None)
        return Hop(
            wait * 60.0,
            ride,
            routes,
            path,
            pattern.system,
            pattern.index,
            True,
            every=gap,
            first=first,
            serving=tuple(sorted({e[2].index for e in entries})),
        )
    later_times = []
    later_by = []
    for dep, index in sorted((at, e[2].index) for e in entries for at in e[0]):
        if dep >= (later_times[-1] if later_times else deps[0]) + 0.5:
            later_times.append(dep)
            later_by.append(index)
    return Hop(
        (deps[0] - minute) * 60.0,
        ride,
        (pattern.route,),
        path,
        pattern.system,
        pattern.index,
        False,
        deps[0],
        later_times[0] if later_times else None,
        tuple(later_times),
        serving=(pattern.index,),
        later_by=tuple(later_by),
    )


def _position(stops: tuple[int, ...], path: tuple[int, ...]) -> int | None:
    """Where `path` starts in a pattern's `stops` (it is a run of them), else None."""
    size = len(path)
    for pos in range(len(stops) - size + 1):
        if stops[pos : pos + size] == path:
            return pos
    return None


def _track_of(schedule: Schedule, hop: Hop) -> tuple[tuple[float, float], ...]:
    """The hop's line on the map (Stephen, 2026-11-04: "Can't you find the shape files for the
    routes?"): its pattern's track from the stop boarded to the one left, or another serving
    pattern's that runs the same stops; else its stops joined in order."""
    for index in (hop.pattern, *hop.serving):
        pattern = schedule.patterns[index]
        if not pattern.cuts:
            continue
        pos = _position(pattern.stops, hop.path)
        if pos is None:
            continue
        first, last = pattern.cuts[pos], pattern.cuts[pos + len(hop.path) - 1]
        if last > first:
            return pattern.shape[first : last + 1]
    return tuple(tuple(schedule.stops[s].point) for s in hop.path)


def _stops_of(
    schedule: Schedule, hop: Hop
) -> tuple[tuple[tuple[str, tuple[float, float], float], ...], str | None]:
    """A hop's stops, each with its seconds after the first (the pattern's run times scaled to
    the hop's own ride time, which may be another pattern's on a frequent line), and the way
    the pattern runs: its last stop's name. Times are spread evenly where the pattern's are
    unknown."""
    pattern = schedule.patterns[hop.pattern]
    path = hop.path
    pos = _position(pattern.stops, path)
    offsets: list[float] = []
    if pos is not None:
        try:
            runs = pattern.runs_at(hop.depart if hop.depart is not None else 12 * 60)
        except Unavailable:
            runs = ()
        if len(runs) >= pos + len(path):
            base = runs[pos]
            span = runs[pos + len(path) - 1] - base
            if span > 0:
                offsets = [(runs[pos + i] - base) * hop.ride_s / span for i in range(len(path))]
    if not offsets:
        last = max(1, len(path) - 1)
        offsets = [hop.ride_s * i / last for i in range(len(path))]
    stops = tuple(
        (schedule.stops[s].name, tuple(schedule.stops[s].point), round(o, 1))
        for s, o in zip(path, offsets, strict=True)
    )
    # A loop (a bus that ends where it began) has no way to name by its last stop.
    loop = not pattern.stops or pattern.stops[0] == pattern.stops[-1]
    end = None if loop else schedule.stops[pattern.stops[-1]].name
    return stops, end or None


def _towards_of(schedule: Schedule, hop: Hop) -> tuple[tuple[str, str], ...]:
    """Each pattern that makes the hop now (`Hop.serving`, else the one planned) as its route and
    the last stop its trains are signed to, each pair once, in the hop's route order. A loop has
    no last stop to sign it by."""
    found: list[tuple[str, str]] = []
    for index in hop.serving or (hop.pattern,):
        pattern = schedule.patterns[index]
        stops = pattern.stops
        if not stops or stops[0] == stops[-1]:
            continue
        pair = (pattern.route, schedule.stops[stops[-1]].name)
        if pair not in found:
            found.append(pair)
    order = {route: i for i, route in enumerate(hop.routes)}
    return tuple(sorted(found, key=lambda p: (order.get(p[0], len(order)), p[1])))


def _transit_leg(
    schedule: Schedule,
    hop: Hop,
    change: bool,
    bike: bool,
    service_day: date | None = None,
    second: bool = False,
) -> Leg:
    """A ride on transit as a leg. `change`: boarded at the stop the last leg ended at.
    `second`: boarded after another transit leg, which costs the ranking
    CHANGE_PENALTY_S (`Option.score_s`), wherever the change is made."""
    system = schedule.systems[hop.system]
    to = schedule.stops[hop.path[-1]]
    stops, toward = _stops_of(schedule, hop)
    towards = _towards_of(schedule, hop)
    # An infrequent service's next one can be another line's on the same tracks (Stephen,
    # 2026-12-27: "the next useful train could be a different color"): each is named.
    later_by = []
    for index in hop.later_by:
        ends = _towards_of(schedule, replace(hop, serving=(index,)))
        route = schedule.patterns[index].route
        later_by.append(Train(route, system.vehicle_words((route,)), ends[0][1] if ends else None))
        towards += tuple(pair for pair in ends if pair not in towards)
    lines = tuple(dict.fromkeys((*hop.routes, *(train.line for train in later_by))))
    if len({line for line, _end in towards}) > 1 and len({end for _line, end in towards}) > 1:
        # Several lines make the ride, each signed to its own end: no one end is said for them
        # all ("54 or 76 or 91 toward Mondawmin"). `towards` has each.
        toward = toward if hop.depart is not None else None
    return Leg(
        system.mode,
        hop.ride_s + (TRANSFER_S if change else 0.0),
        _track_of(schedule, hop),
        schedule.place(to),
        lines,
        hop.wait_s,
        change=change,
        bike=bike,
        system=system.name,
        vehicle=system.vehicle_words(hop.routes),
        depart=hop.depart,
        after=hop.after,
        later=hop.later,
        later_by=tuple(later_by),
        taken=hop.routes[0] if hop.depart is not None else None,
        board_at=schedule.place(schedule.stops[hop.path[0]]),
        service_day=service_day,
        every=hop.every,
        first=hop.first,
        stops=stops,
        toward=toward,
        towards=towards,
        penalty_s=CHANGE_PENALTY_S if second else 0.0,
        hop=hop,
    )


# --- The router, for own-bike legs ---------------------------------------------------------


@dataclass(frozen=True)
class Ride:
    seconds: float
    coordinates: tuple[tuple[float, float], ...]
    metres: float | None = None  # the routed length, where the router gave it
    # Its metres on busy roads (LTS 3 and up), where its trace was read; its junction waits
    # are in `seconds` then, as the answer's line has them (routing.plan).
    busy_m: float | None = None
    waits_s: float = 0.0
    # A walk's turns (`walk_turns.turns_of`), where the router gave its maneuvers.
    turns: tuple[dict, ...] = ()


class Services(Protocol):
    def ride(self, a: LonLat, b: LonLat) -> Ride | None:
        """A bike route between two points (time and line), or None where there is none."""

    def walk(self, a: LonLat, b: LonLat) -> Ride | None:
        """A walk between two points (time and line), or None where there is none."""


# One router call for a candidate leg may take at most this long; the search as a whole stops
# routing at `until` (the API keeps the rest of the request's budget for the answer's own line).
CANDIDATE_CALL_S = 5.0


class RoutingServices:
    """Valhalla's bicycle costing on the ride's own graph (`ride_variant`), with the ride type's
    own options: one cheap call per leg, no trace (the answer's own line is `routing.plan`'s).

    Never fatal: a refusal, a router that does not answer, a call past its cap or past the
    search's budget, or a call beyond `max_calls`, is None, and the leg is estimated from the
    straight line instead. The direct ride is asked first (plan_bike), so it has the budget."""

    def __init__(
        self,
        until: float,
        preset_name: str,
        *,
        max_calls: int | None = None,
        per_call_s: float = CANDIDATE_CALL_S,
        costing: dict | None = None,
        when: str | None = None,
        walk_exclude: list | None = None,
        walk_keep: list | None = None,
        ride_variant: str = "standard",
        ride_exclude: list | None = None,
        ride_keep: list | None = None,
    ) -> None:
        self.until = until
        # A walk's way round closures (Walk, Walk + transit; `core.workzones.foot_zones`): the
        # rings left out of each walk (`exclude_polygons`). Where none is found round them, the
        # walk is asked again with only `walk_keep` (the roads the rider marked closed) left
        # out, and the answer warns of the closures it walks through.
        self._walk_exclude = list(walk_exclude or [])
        self._walk_keep = list(walk_keep or [])
        # A ride's graph and its way round the closures to bicycles, as the answer's own line
        # has them (`routing.plan`): the ride time's graph (the weekend twin, the no-trail graph
        # with "Keep to roads" on; `presets.variant_for_ride`), and the closures and the roads
        # the rider marked closed left out, then only the marked roads where no ride goes round
        # (hunt 2, C3). Ridden on the standard graph through every closure, a trip was timed on
        # trails it would not ride and through a closed bridge, and ranked best, then lost once
        # its line was routed round them. Walks stay on the standard graph, which alone has the
        # pedestrian ways (`include_pedestrian`).
        self._ride_variant = ride_variant
        self._ride_exclude = list(ride_exclude or [])
        self._ride_keep = list(ride_keep or [])
        # The ride time setting the busy roads are read at; None: rides are not traced.
        self._when = when
        self._preset = preset_name
        # The bike legs' costing where it is not the preset's own (Novice and Nervous's
        # Bikeshare + Transit: its pricing at the share bike's pace).
        self._costing = costing
        self._max_calls = MAX_ROUTER_CALLS if max_calls is None else max_calls
        self._per_call_s = per_call_s
        self.calls = 0
        self.spent_s = 0.0  # time in router calls, for the API's log of its phases

    def ride(self, a: LonLat, b: LonLat) -> Ride | None:
        return self._route(a, b, "bicycle", self._costing or presets.costing(self._preset))

    def walk(self, a: LonLat, b: LonLat) -> Ride | None:
        """On foot, as the bikeshare planner walks (Valhalla's pedestrian costing at 3 mph)."""
        return self._route(
            a, b, "pedestrian", {"pedestrian": {"walking_speed": bikeshare.WALK_SPEED_KMH}}
        )

    def _route(self, a: LonLat, b: LonLat, costing: str, options: dict) -> Ride | None:
        from . import routing

        if _distance(a, b) < 5.0:
            return Ride(0.0, (tuple(a), tuple(b)))
        if self.calls >= self._max_calls:
            return None
        now = routing.clock()
        left = self.until - now
        if left <= 0:
            return None
        self.calls += 1
        cap = min(left, self._per_call_s)
        deadline = routing.Deadline(now + cap, cap)
        payload = {
            # Neither end in the tunnel under a DC circle park, as a ride's stops
            # (`routing.circle_park_filter`; the second 2026-11-08 hunt, P7).
            "locations": [
                {"lon": p[0], "lat": p[1], "type": "break", **routing.circle_park_filter(*p[:2])}
                for p in (a, b)
            ],
            "costing": costing,
            "costing_options": options,
            "directions_type": "none",
            "units": "kilometers",
        }
        if costing == "pedestrian":
            # A walk's turns come with it, for turn-by-turn on foot (2026-11-02).
            payload = walk_turns.directions(payload)
            variant, exclude, keep = "standard", self._walk_exclude, self._walk_keep
        else:
            variant, exclude, keep = self._ride_variant, self._ride_exclude, self._ride_keep
        if exclude:
            payload["exclude_polygons"] = exclude
        try:
            try:
                answer = routing._call(variant, "route", payload, deadline)
            except routing.RouterRefused:
                # Any refusal (no path, or a spot inside a closure strip, 170/171): try again
                # without the closures, as a run does.
                if "exclude_polygons" not in payload or len(exclude) <= len(keep):
                    raise
                # No way round the closures: through them (warned of), as a ride goes.
                payload = {
                    key: value for key, value in payload.items() if key != "exclude_polygons"
                }
                if keep:
                    payload["exclude_polygons"] = keep
                answer = routing._call(variant, "route", payload, deadline)
        except (routing.RouterRefused, routing.RouterUnavailable, routing.DeadlineExceeded):
            return None
        finally:
            self.spent_s += routing.clock() - now
        legs = (answer.get("trip") or {}).get("legs") or []
        if not legs:
            return None
        crossings: list[dict] = []
        if costing == "pedestrian":
            # The way taken of the router's, priced for its crossings and the roads it walks
            # with no sidewalk, inside the same call's cap (`walk_turns.walked`, 2026-11-02).
            priced_at = routing.clock()
            try:
                found = walk_turns.walked(answer, routing.walk_asker(deadline), payload)
            finally:
                self.spent_s += routing.clock() - priced_at
            if found is None:
                return None
            legs = [found[0]]
            crossings = found[1]
        shape = tuple(tuple(p) for p in routing.decode_polyline6(legs[0].get("shape", "")))
        summary = legs[0].get("summary") or {}
        length = summary.get("length")
        seconds = float(summary.get("time", 0.0))
        metres = None if length is None else float(length) * 1000.0
        if costing == "pedestrian":
            return Ride(
                seconds, shape, metres, turns=tuple(walk_turns.turns_of(legs[0], shape, crossings))
            )
        if costing != "bicycle" or self._when is None:
            return Ride(seconds, shape, metres)
        # Its busy roads and junction waits, from its trace, inside the same call's cap.
        traced_at = routing.clock()
        try:
            measured = routing.busy_and_waits(
                variant, options, legs[0].get("shape", ""), self._when, deadline
            )
        except (routing.RouterUnavailable, routing.DeadlineExceeded):
            measured = None
        finally:
            self.spent_s += routing.clock() - traced_at
        if measured is None:
            return Ride(seconds, shape, metres)
        busy, waits = measured
        return Ride(seconds + waits, shape, metres, busy, waits)


# --- Busy roads: the ranking's penalty (Stephen, 2026-10-21) --------------------------------

# Stephen, 2026-10-21: "We should order by time to get there with a penalty for time taken on
# busy roads and intersections", and each option says it: "arrive in X min with x mi of busy
# roads". A ride's time on busy roads (LTS 3 and up) and its waits at junctions count twice in
# the ranking (`Option.score_s`); the times shown stay the times.
BUSY_WEIGHT = 1.0
WAITS_WEIGHT = 1.0


@dataclass(frozen=True)
class Pricing:
    """How a ride with no trace is priced: as the whole ride is, where it was traced. `share`
    is the penalty a second of riding; `busy_per_m` its busy metres a metre (None: unknown)."""

    share: float = 0.0
    busy_per_m: float | None = None


# A ride with no trace and no traced whole ride to price it by: no penalty, its busy roads unknown.
UNPRICED = Pricing()


def pricing_of(ride: Ride | None) -> Pricing:
    if ride is None or ride.busy_m is None or not ride.metres or ride.seconds <= 0:
        return UNPRICED
    penalty = _penalty_s(ride)
    return Pricing(penalty / ride.seconds, min(ride.busy_m / ride.metres, 1.0))


def _penalty_s(ride: Ride) -> float:
    moving = max(ride.seconds - ride.waits_s, 0.0)
    busy_s = moving * min((ride.busy_m or 0.0) / ride.metres, 1.0) if ride.metres else 0.0
    return BUSY_WEIGHT * busy_s + WAITS_WEIGHT * ride.waits_s


def priced(ride: Ride | None, seconds: float, line_m: float, pricing: Pricing):
    """(penalty seconds, busy metres or None) for a ride: its own where it was traced, else as
    `pricing` prices one of `seconds` and `line_m`."""
    if ride is not None and ride.busy_m is not None and ride.metres:
        return _penalty_s(ride), ride.busy_m
    busy = None if pricing.busy_per_m is None else pricing.busy_per_m * line_m
    return seconds * pricing.share, busy


# --- Ends: how a trip reaches a stop, or leaves one -----------------------------------------


@dataclass
class _End:
    stop: int
    legs: list[Leg]
    key: str = ""  # how the option's key names this end

    @property
    def seconds(self) -> float:
        return _total(self.legs)


def _best_few(ends, count: int, asked: int | None = None) -> list[_End]:
    """The quickest `count` of `ends`, and the one at the stop `asked`."""
    ranked = sorted((e for e in ends if e is not None), key=lambda e: e.seconds)
    return ranked[:count] + [e for e in ranked[count:] if e.stop == asked]


def _asked_stops(asked: str | None) -> tuple[int | None, int | None]:
    """The stops an option's key gets on and off at ("a82>p25>e60"), for a trip asked for again."""
    named = re.fullmatch(r"a(\d+)>.+>e(\d+)", asked or "")
    return (int(named[1]), int(named[2])) if named else (None, None)


def _and_asked(schedule: Schedule, near: list, more: list, asked: int | None, point, bike: bool):
    """`more` with the stop `asked` for, where the search did not try it: a trip offered at a stop
    its ride passed (`at_passed_stops`) is still there when it is picked."""
    if asked is None or asked >= len(schedule.stops):
        return more
    stop = schedule.stops[asked]
    if any(s.index == asked for s in (*near, *more)) or (bike and not stop.bike):
        return more
    return [*more, stop] if _distance(stop.point, point) <= BIKE_TO_STATION_M else more


def _quicker(*ends: _End | None) -> _End | None:
    found = [e for e in ends if e is not None]
    return min(found, key=lambda e: e.seconds) if found else None


def _candidates(
    schedule: Schedule,
    point,
    bike: bool,
    rail_m: float,
    bus_m: float,
    *,
    boarding: bool,
    near: list[tuple[float, Stop]] | None = None,
):
    """The stops tried at one end, of those where riders get on (`boarding`) or off: the
    nearest stations (routed first), the nearest of every rail system, and the nearest bus stops.
    `near`: the stops at least that near, where looked up already (`Schedule.near`).
    Returns (nearest stations, the rest)."""
    rail, others, per_system, buses = [], [], {}, []
    for distance, stop in schedule.near(point, rail_m, bus_m) if near is None else near:
        if bike and not stop.bike:
            continue
        if not schedule.serves(stop.index, boarding):
            continue
        if stop.rail and distance <= rail_m:
            if len(rail) < STATION_CANDIDATES:
                rail.append(stop)
            elif per_system.get(stop.system, 0) < PER_SYSTEM:
                others.append(stop)
            per_system[stop.system] = per_system.get(stop.system, 0) + 1
        elif not stop.rail and distance <= bus_m and len(buses) < BUS_STOPS_NEAR:
            buses.append(stop)
    return rail, others + buses


def _station_leg(mode: str, stop: Stop) -> Leg:
    """Into (ENTER) or out of (EXIT) a station with your own bike: by its elevator, ranked
    ranked `Stop.elevator_out_s` down where every one is out."""
    return Leg(
        mode,
        ACCESS_BIKE_S,
        bike=True,
        elevator=stop.elevator,
        penalty_s=stop.elevator_out_s,
        elevator_out=stop.elevator_out_s > 0,
    )


def _access_leg(schedule: Schedule, mode: str, stop: Stop, bike: bool) -> Leg:
    """Into (ENTER) or out of (EXIT) a station, or on or off a ferry at its dock: no elevator
    and no way in to a platform there (`ACCESS_DOCK_S`)."""
    if schedule.systems[stop.system].mode == FERRY:
        return Leg(mode, ACCESS_DOCK_S, bike=bike, elevator=False, dock=True)
    return _station_leg(mode, stop) if bike else Leg(mode, ACCESS_WALK_S)


def _line_m(ride: Ride) -> float:
    """A ride's length: the router's, else its straight line's with the usual detour."""
    if ride.metres is not None:
        return ride.metres
    return (
        _distance(ride.coordinates[0], ride.coordinates[-1]) * DETOUR if ride.coordinates else 0.0
    )


def _ride_to(
    schedule: Schedule,
    start,
    stop: Stop,
    ride: Ride | None,
    speed: float,
    pricing: Pricing = UNPRICED,
) -> _End:
    """Ride your own bike to a stop (and, a station, in by the elevator)."""
    to = _bike_entrance(stop, start)
    routed = ride
    if ride is None:
        ride = Ride(ride_s(start, to, speed), (tuple(start), to))
        estimated = True
    else:
        estimated = False
    penalty, busy = priced(routed, ride.seconds, _line_m(ride), pricing)
    legs = [
        Leg(
            RIDE,
            ride.seconds,
            ride.coordinates,
            schedule.place(stop),
            estimated=estimated,
            penalty_s=penalty,
            busy_m=busy,
        )
    ]
    if stop.rail:
        legs.append(_access_leg(schedule, ENTER, stop, True))
    return _End(stop.index, legs, f"a{stop.index}")


def _ride_from(
    schedule: Schedule,
    end,
    stop: Stop,
    ride: Ride | None,
    speed: float,
    pricing: Pricing = UNPRICED,
) -> _End:
    start = _bike_entrance(stop, end)
    routed = ride
    if ride is None:
        ride = Ride(ride_s(start, end, speed), (start, tuple(end)))
        estimated = True
    else:
        estimated = False
    penalty, busy = priced(routed, ride.seconds, _line_m(ride), pricing)
    legs = [_access_leg(schedule, EXIT, stop, True)] if stop.rail else []
    legs.append(
        Leg(
            RIDE,
            ride.seconds,
            ride.coordinates,
            estimated=estimated,
            penalty_s=penalty,
            busy_m=busy,
        )
    )
    return _End(stop.index, legs, f"e{stop.index}")


def _walk_leg(a, b, services: Services | None, to: str | None = None) -> Leg:
    """A walk from `a` to `b`: walked by the pedestrian router where `services` is given and it
    answers (its time, line and turns), else the straight line's estimate (`walk_s`)."""
    walked = services.walk(list(a), list(b)) if services is not None else None
    if walked is None or len(walked.coordinates) < 2:
        return Leg(WALK, walk_s(a, b), (tuple(a), tuple(b)), to)
    return Leg(WALK, walked.seconds, _joined(walked.coordinates, a, b), to, turns=walked.turns)


def _joined(points, a, b) -> tuple[tuple[float, float], ...]:
    """A routed line joined to the leg's own ends (a stop's entrance, a dock), where the router
    snapped off them."""
    out = [tuple(p) for p in points]
    if out[0] != tuple(a):
        out.insert(0, tuple(a))
    if out[-1] != tuple(b):
        out.append(tuple(b))
    return tuple(out)


def _walk_to(
    schedule: Schedule, stop: Stop, point, services: Services | None = None
) -> _End | None:
    """Walk from the start to the stop (and into the station): walked by the router where
    `services` is given (a nearest station), else estimated."""
    entrance = _nearest_entrance(stop, point)
    if _distance(point, entrance) > (WALK_TO_STATION_M if stop.rail else WALK_TO_STOP_M):
        return None
    legs = [_walk_leg(point, entrance, services, schedule.place(stop))]
    if stop.rail:
        legs.append(_access_leg(schedule, ENTER, stop, False))
    return _End(stop.index, legs, f"a{stop.index}")


def _walk_from(
    schedule: Schedule, stop: Stop, point, services: Services | None = None
) -> _End | None:
    """Out of the station (or off the bus) and walk to the destination, walked by the router
    where `services` is given (a nearest station), else estimated."""
    entrance = _nearest_entrance(stop, point)
    if _distance(point, entrance) > (WALK_TO_STATION_M if stop.rail else WALK_TO_STOP_M):
        return None
    legs = [_access_leg(schedule, EXIT, stop, False)] if stop.rail else []
    legs.append(_walk_leg(entrance, point, services))
    return _End(stop.index, legs, f"e{stop.index}")


Docks = gbfs.Snapshot | Sequence[gbfs.Snapshot]


def _dock_systems(docks: Docks) -> Sequence[gbfs.Snapshot]:
    """The bikeshare systems a trip can use, one snapshot each: a train between two cities has
    each city's own at its end (`core.micromobility.snapshots_near`)."""
    return (docks,) if isinstance(docks, gbfs.Snapshot) else docks


def _docks(
    a,
    b,
    snapshot: Docks,
    from_a_m: float,
    from_b_m: float,
    party: int,
    bike: str = presets.BIKE_CLASSIC,
):
    """The docks of a share-bike ride from `a` to `b`, within reach of each and of one system, as
    Bikeshare picks its own (`bikeshare.docks_between`); None where there is no ride to make."""
    speed = SHARE_SPEED_KMH[bike]
    for system in _dock_systems(snapshot):
        found = bikeshare.docks_between(a, b, system, from_a_m, from_b_m, speed, party, bike)
        if found is not None:
            return found
    return None


def _share_legs(
    before, after, pickup, dropoff, to_name: str | None, bike: str = presets.BIKE_CLASSIC
) -> list[Leg]:
    pick_xy, drop_xy = tuple(pickup.point), tuple(dropoff.point)
    return [
        Leg(
            TAKE,
            walk_s(before, pick_xy),
            (tuple(before), pick_xy),
            pickup.name,
            dock_s=bikeshare.TAKE_BIKE_S,
            share_bike=bike,
        ),
        Leg(
            SHARE,
            ride_s(pick_xy, drop_xy, SHARE_SPEED_KMH[bike]),
            (pick_xy, drop_xy),
            dropoff.name,
            estimated=True,
            dock_s=bikeshare.RETURN_BIKE_S,
            share_bike=bike,
        ),
        # Docked before boarding (the owner, 2026-10-12): the walk on from the dock counts.
        Leg(WALK, walk_s(drop_xy, after), (drop_xy, tuple(after)), to_name),
    ]


def _share_to(
    schedule: Schedule,
    stop: Stop,
    start,
    snapshot: Docks,
    party: int = 1,
    bike: str = presets.BIKE_CLASSIC,
) -> _End | None:
    """Walk to a dock with a `bike`, ride to a dock beside the station, walk in."""
    entrance = _nearest_entrance(stop, start)
    docks = _docks(start, entrance, snapshot, DOCK_NEAR_M, DOCK_AT_STATION_M, party, bike)
    if docks is None:
        return None
    legs = _share_legs(start, entrance, *docks, schedule.place(stop), bike)
    if stop.rail:
        legs.append(_access_leg(schedule, ENTER, stop, False))
    return _End(stop.index, legs, f"a{stop.index}")


def _share_from(
    schedule: Schedule,
    stop: Stop,
    end,
    snapshot: Docks,
    party: int = 1,
    bike: str = presets.BIKE_CLASSIC,
) -> _End | None:
    """Out of the station, a new bike from a dock beside it to a dock near the destination."""
    entrance = _nearest_entrance(stop, end)
    docks = _docks(entrance, end, snapshot, DOCK_AT_STATION_M, DOCK_NEAR_M, party, bike)
    if docks is None:
        return None
    legs = [_access_leg(schedule, EXIT, stop, False)] if stop.rail else []
    legs += _share_legs(entrance, end, *docks, None, bike)
    return _End(stop.index, legs, f"e{stop.index}")


def _foot_ends(
    schedule: Schedule,
    end,
    near: list[Stop],
    more: list[Stop],
    services: Services | None,
    snapshot: Docks | None,
    party: int = 1,
    bike: str = presets.BIKE_CLASSIC,
) -> dict[int, _End]:
    """From each stop to the destination on foot or by a bikeshare bike, whichever is quicker; the
    `near` stops' walks walked by the router where `services` is given. No `snapshot`: on foot."""
    ends = {}
    for s in near + more:
        quick = _quicker(
            _walk_from(schedule, s, end, services if s in near else None),
            None if snapshot is None else _share_from(schedule, s, end, snapshot, party, bike),
        )
        if quick is not None:
            ends[s.index] = quick
    return ends


# --- Options --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Option:
    """One way to make the trip. `key` names it to the API (`transit_option`); `direct` is
    riding the whole way (the plain bike route, or bikeshare dock to dock); `walk` is walking
    the whole way."""

    key: str
    legs: tuple[Leg, ...]
    direct: bool = False
    walk: bool = False  # walking the whole way (Bikeshare + 🚶🚆🚌)
    # Novice and Nervous's hop past the busy stretch (`HOP_NEAR_M`): boards near where it
    # begins and gets off near where it ends.
    hop: bool = False
    # Found on the other service day (around 1 to 5 am): that day's moment; else the plan's.
    moment: Moment | None = None
    # A trip with stops (`joined`): the index of each later trip's first leg, one per stop.
    stops_at: tuple[int, ...] = ()

    @property
    def total_s(self) -> float:
        return _total(self.legs)

    @property
    def score_s(self) -> float:
        """What the options are ranked by: the time door to door, and each ride's busy roads and
        junctions on top (`penalty_s`; Stephen, 2026-10-21)."""
        return self.total_s + sum(leg.penalty_s for leg in self.legs)

    @property
    def busy_m(self) -> float | None:
        """Its rides' metres on busy roads; None where any ride's are not known."""
        rides = [leg.busy_m for leg in self.legs if leg.mode in (RIDE, SHARE)]
        if not rides or any(m is None for m in rides):
            return None if rides else 0.0
        return float(sum(rides))

    @property
    def ride(self) -> int:
        """The leg the answer's route line is: the first ride, else the first walk, of at least
        `MIN_LINE_M` (a walk of a few yards from a dock to a stop has no route to draw). An option
        with no ride at all (Walk + 🚆🚌, or a Bikeshare + 🚶🚆🚌 trip walked the whole way) has its
        first walk however short: started at the stop, its line is still the trip's start, so the
        transit after it is followed stop by stop (the api draws a few yards straight)."""
        # A trip with stops (`joined`): its first trip's legs only, the answer's line being its.
        legs = self.legs[: self.stops_at[0]] if self.stops_at else self.legs
        if not any(leg.mode in (RIDE, SHARE) for leg in legs):
            for index, leg in enumerate(legs):
                if leg.mode in (WALK, TAKE):
                    return index
        for modes in ((RIDE, SHARE), (WALK, TAKE)):
            for index, leg in enumerate(legs):
                if leg.mode in modes and line_m(leg) >= MIN_LINE_M:
                    return index
        for index, leg in enumerate(legs):
            if leg.mode in (RIDE, SHARE, WALK, TAKE):
                return index
        return 0

    @property
    def signature(self) -> tuple:
        """What sets an option apart for the rider: its kind and its routes, in order."""
        return (
            self.direct,
            tuple((leg.system, leg.planned_lines) for leg in self.legs if leg.transit),
        )

    @property
    def scheduled(self) -> bool:
        """Any leg on transit: its times are scheduled."""
        return any(leg.transit for leg in self.legs)

    @property
    def parked_at(self) -> str | None:
        """Where the rider's own bike is left, by name, on a trip that parks it (`_parked`)."""
        for index, leg in enumerate(self.legs):
            if leg.parks:
                return self.legs[index - 1].to
        return None


# A leg shorter than this end to end is not routed as the answer's line (the router answers
# NoRoute for two points a few yards apart).
MIN_LINE_M = 20.0


def line_m(leg: Leg) -> float:
    """A leg's ends, how far apart in a straight line (0 for a leg with no line)."""
    if len(leg.coordinates) < 2:
        return 0.0
    return _distance(leg.coordinates[0], leg.coordinates[-1])


def line_length(leg: Leg) -> float:
    """A leg's length along its line; one still drawn straight, with the usual detour."""
    points = leg.coordinates
    along = sum(_distance(a, b) for a, b in zip(points, points[1:], strict=False))
    return along if len(points) > 2 else along * DETOUR


def _transfer(day: _Day, a: Stop, b: Stop, speed: float) -> tuple[list[Leg], float]:
    """From one transit leg's last stop to the next one's first: the same station (a change
    of line), or out, along the street (ridden, with your own bike) and in."""
    if a.index == b.index:
        return [], TRANSFER_S
    bike = day.bike
    legs = []
    if a.rail:
        legs.append(_access_leg(day.schedule, EXIT, a, bike))
    # With a bike, out by the elevator on the next station's side and in by its elevator on
    # this one's (`_bike_entrance`); on foot, the nearest entrances.
    start = _bike_entrance(a, b.point) if bike else _nearest_entrance(a, b.point)
    end = _bike_entrance(b, start) if bike else _nearest_entrance(b, start)
    place = day.schedule.place(b)
    if bike:
        seconds = ride_s(start, end, speed)
        penalty, busy = priced(None, seconds, _distance(start, end) * DETOUR, day.pricing)
        legs.append(
            Leg(
                RIDE,
                seconds,
                (start, end),
                place,
                estimated=True,
                penalty_s=penalty,
                busy_m=busy,
            )
        )
    else:
        legs.append(Leg(WALK, walk_s(start, end), (start, end), place))
    if b.rail:
        legs.append(_access_leg(day.schedule, ENTER, b, bike))
    return legs, _total(legs)


def _search(
    day: _Day,
    starts: list[_End],
    ends: dict[int, _End],
    speed: float,
    max_legs: int = MAX_LEGS,
) -> list[Option]:
    """Every start, one or two transit legs (`max_legs`), and an end."""
    schedule = day.schedule
    # The patterns that reach an end, and the stops a second leg may board them at.
    end_patterns: dict[int, int] = {}
    for stop in ends:
        for p_index, pos in schedule.at_stop.get(stop, ()):
            end_patterns[p_index] = max(end_patterns.get(p_index, 0), pos)
    boardable = {
        stop
        for p_index, last in end_patterns.items()
        for stop in schedule.patterns[p_index].stops[:last]
    }
    targets = frozenset(ends)
    narrowed = frozenset(end_patterns)
    found: list[Option] = []
    for start in starts:
        at = day.moment.minute + start.seconds / 60.0
        for stop, hop in day.reach(start.stop, at).items():
            first = _transit_leg(schedule, hop, False, day.bike, day.moment.service_day)
            legs = start.legs + [first]
            arrive = at + hop.total_s / 60.0
            key = f"{start.key}>p{hop.pattern}"
            if stop in ends:
                found.append(Option(f"{key}>{ends[stop].key}", tuple(legs + ends[stop].legs)))
            if max_legs < 2:
                continue
            here = schedule.stops[stop]
            for _distance_m, next_stop in schedule.near(here.point, TRANSFER_M):
                if next_stop.index not in boardable or (day.bike and not next_stop.bike):
                    continue
                between, seconds = _transfer(day, here, next_stop, speed)
                second_hops = day.reach(next_stop.index, arrive + seconds / 60.0, narrowed, targets)
                for to, second in second_hops.items():
                    if second.system == hop.system and set(second.routes) <= set(hop.routes):
                        continue  # the same line on: no change
                    change = next_stop.index == stop
                    leg = _transit_leg(
                        schedule, second, change, day.bike, day.moment.service_day, second=True
                    )
                    found.append(
                        Option(
                            f"{key}-s{next_stop.index}>p{second.pattern}>{ends[to].key}",
                            tuple(legs + between + [leg] + ends[to].legs),
                        )
                    )
    return found


def rank_key(option: Option, extra_s: float = 0.0) -> tuple:
    """The options' order: the time door to door with the rides' busy roads and junctions on top
    (`Option.score_s`), to the minute, then (the same train) the simpler trip, with fewer transit
    legs. `extra_s` is a ranking cost on top (core.transit_live's elevator out)."""
    score = option.score_s + extra_s
    return (minutes(score), sum(leg.transit for leg in option.legs), score, option.key)


def in_order(options: Sequence[Option]) -> list[Option]:
    """`options`, best first (`rank_key`). A trip that parks the bike comes first only where it
    saves more than `PARK_PENALTY_S` in time over the best trip that takes it, whatever that one's
    own ranking costs (a change with the bike, busy roads); else right after it."""
    ranked = sorted(options, key=rank_key)
    best = next((o for o in ranked if o.parked_at is None), None)
    first = ranked[0] if ranked else None
    if best is None or first is best or best.total_s - first.total_s > PARK_PENALTY_S:
        return ranked
    ranked.remove(best)
    return [best, *ranked]


def _ranked(
    direct: Option | None,
    transit: list[Option],
    walk: Option | None = None,
    hops: list[Option] | None = None,
    parked: Option | None = None,
    asked: Callable[[str], bool] = lambda _key: False,
) -> list[Option]:
    """The direct ride always (and walking the whole way, where it is offered), then the best
    of each kind of transit trip (one per signature), up to `TRANSIT_OPTIONS`; all of them by
    `rank_key`, best first: the time door to door with each ride's busy roads and junction
    waits counted again (Stephen, 2026-10-21). The best of `hops` (Novice and Nervous's hop
    past the busy stretch) is kept too, marked, even where it is not among the best, and so is
    `parked`, the one trip that leaves the bike at a station (`_parked`), and the trip `asked`
    for by its key. Of two of a kind that take as long, the one with less time aboard: changing
    where the lines first meet, not past it and back (2026-12-27: Crystal City to McLean changed
    at Foggy Bottom, two stops beyond Rosslyn)."""

    def order(option: Option) -> tuple:
        aboard = sum(leg.seconds for leg in option.legs if leg.transit)
        return (round(option.score_s), aboard, option.key)

    best: dict[tuple, tuple[tuple, Option]] = {}
    for option in transit:
        ranked = order(option)
        held = best.get(option.signature)
        if held is None or ranked < held[0]:
            best[option.signature] = (ranked, option)
    kept = sorted((option for _order, option in best.values()), key=lambda o: (o.score_s, o.key))
    kept = kept[:TRANSIT_OPTIONS]
    if hops:
        hop = min(hops, key=lambda o: (o.score_s, o.key))
        kept = [o for o in kept if o.signature != hop.signature]
        kept = kept[: TRANSIT_OPTIONS - 1] + [hop]
    picked = min((o for o in transit if asked(o.key)), key=order, default=None)
    if picked is not None and picked not in kept:
        # Beside the best of its kind, which a check on the way may offer in its place.
        kept.append(picked)
    kept += [o for o in (direct, walk, parked) if o is not None]
    # A tie to the minute (the same train) goes to the simpler trip: fewer transit legs.
    return in_order(kept)


def _asked_for(schedule: Schedule, asked: str | None) -> Callable[[str], bool]:
    """Whether a key is the trip `asked` for (`same_trip`), told quickly
    for the many that are not."""
    on, off = _asked_stops(asked)
    if on is None:
        return lambda _key: False
    head, tail = f"a{on}>", f">e{off}"
    return lambda key: (
        key.startswith(head) and key.endswith(tail) and same_trip(schedule, asked, key)
    )


def _runs(day: _Day, patterns: list[Pattern]) -> bool:
    """Whether any of `patterns` leaves a stop (not its last) within the day's wait cap
    (`_Day.max_wait_min`)."""
    minute = day.moment.minute
    for pattern in patterns:
        for pos in range(len(pattern.stops) - 1):
            if not pattern.boards_at(pos):
                continue
            deps = day.departures(pattern, pos, minute)
            if deps and deps[0] - minute <= day.max_wait_min:
                return True
    return False


def _idle(day: _Day, moments: list[Moment], stops) -> list[str]:
    """Plain words for the routes near the trip that have no service at this time (the owner:
    "MARC Camden Line: no weekend service"). Around midnight a route that leaves on the other
    service day (`moments_of`) has service: its trips are offered."""
    schedule, moment = day.schedule, day.moment
    routes: dict[tuple[int, str], list[Pattern]] = {}
    for stop in stops:
        for p_index, _pos in schedule.at_stop.get(stop.index, ()):
            pattern = schedule.patterns[p_index]
            if schedule.systems[pattern.system].idle_notes:
                routes.setdefault((pattern.system, pattern.route), []).append(pattern)
    notes = []
    running = running_services(schedule, moment)
    others = [_other_day(day, other) for other in moments[1:]]
    for (system_index, route), found in sorted(routes.items()):
        if any(_runs(other, found) for other in others):
            continue
        system = schedule.systems[system_index]

        def line(system_index=system_index, route=route, found=found) -> list[Pattern]:
            """The line's patterns at any stop of those found, not only at the stops tried."""
            along = {p for f in found for stop in f.stops for p, _pos in schedule.at_stop[stop]}
            patterns = map(schedule.patterns.__getitem__, sorted(along))
            return [p for p in patterns if p.system == system_index and p.route == route]

        services = {s for p in found for s in p.trips}
        name = system.route_name(route)
        # After midnight a line that runs on the new date is not "no weekend service": it is
        # out of its hours (`closed_stations`' rule).
        if not services & running:
            # Weekends, NJ TRANSIT's Raritan Valley Line runs, but not to New York: a line with
            # trains elsewhere is not said to have none.
            if any(running & p.trips.keys() for p in line()):
                continue
            if moment.holiday:
                notes.append(f"{name}: no holiday service.")
            elif moment.weekend:
                notes.append(f"{name}: no weekend service.")
            else:
                notes.append(f"{name}: no service today.")
            continue
        on_foot = _Day(schedule, moment, bike=False)
        on_foot.max_wait_min = day.max_wait_min
        if not _runs(on_foot, found):
            # SEPTA's Lansdale Line was said to have none at 8 am, five trains in the hour: only
            # its few longer runs called at the stops tried.
            if not _runs(on_foot, line()):
                notes.append(f"{name}: no service at this time.")
        elif day.blackout and system.id == METRO_SYSTEM:
            continue  # said once, by the blackout note
        elif day.bike and not _runs(day, found):
            notes.append(f"{name}: no bikes on board at this time.")
    return notes


@dataclass(frozen=True)
class Missed:
    """A departure a trip can no longer catch (`_retimed`), said only while true of the answer
    shown (`_missed_said`): the trip chosen, or the options, can change after it is found."""

    text: str | None  # None: moved to a later departure, worded with the time it leaves now
    trip: str  # the trip's key
    index: int  # its step
    leg: Leg  # that step, with the departure missed
    left_out: bool = False  # the trip went
    picked: bool = False  # and it was the rider's own pick
    judged: bool = False  # `text` is what to say, whatever the trip shown (`joined`)


@dataclass
class Plan:
    """A transit ride type's options, ranked quickest first, and the one chosen (the first,
    unless the rider chose another by its key)."""

    mode: str
    options: list[Option]
    moment: Moment
    notes: list[str]
    credits: dict[str, str] = field(default_factory=dict)  # system name -> credit
    chosen: int = 0
    asked: str | None = None  # the key the rider asked for, when it is no longer an option
    picked: bool = False  # the option chosen is the rider's own pick
    missed: tuple[Missed, ...] = ()
    shared: tuple[gbfs.System, ...] = ()  # the bikeshares as they were read for it

    @property
    def option(self) -> Option:
        return self.options[self.chosen]

    @property
    def when(self) -> Moment:
        """The chosen option's moment: its own service day's, for a trip found on the other
        one (around 1 to 5 am), else the plan's."""
        return self.option.moment or self.moment

    @property
    def legs(self) -> list[Leg]:
        return list(self.option.legs)

    @property
    def ride(self) -> int:
        return self.option.ride

    @property
    def direct(self) -> Option | None:
        return next((o for o in self.options if o.direct), None)

    @property
    def bike_only_s(self) -> float | None:
        direct = self.direct
        return None if direct is None else direct.total_s


def choose(
    plan: Plan, key: str | None, schedule: Schedule | None = None, hop: bool = False
) -> Plan:
    """The plan with the option `key` chosen; the same trip under another key where it is not
    (`same_trip`), else the best where it is not (or no longer) one. With no key and `hop`
    (Novice and Nervous's hop asked for), the hop past the busy stretch where there is one."""
    if key is None and hop:
        # Against the other transit trips only: riding directly there rides the stretch.
        others = [o.total_s for o in plan.options if not (o.hop or o.direct or o.walk)]
        quickest = min(others, default=float("inf"))
        for index, option in enumerate(plan.options):
            if option.hop and option.total_s <= quickest + HOP_SLACK_S:
                return replace(plan, chosen=index, asked=None, picked=False)
    if key is None:
        return plan
    for index, option in enumerate(plan.options):
        if option.key == key:
            return replace(plan, chosen=index, asked=None, picked=True)
    if schedule is not None:
        for index, option in enumerate(plan.options):
            if same_trip(schedule, key, option.key):
                return replace(plan, chosen=index, asked=None, picked=True)
    return replace(plan, chosen=0, asked=key, picked=False)


def _key_parts(schedule: Schedule, key: str) -> tuple | None:
    """A transit option's key as the trip the rider sees: its stops (the start's, each change's
    and the end's) and its lines in order (each pattern's system and route), or None for a key
    that is not a transit trip's or names a pattern this schedule does not have."""
    parts = []
    for token in re.split(r"[>-]", key):
        if token[:1] == "p" and token[1:].isdigit():
            index = int(token[1:])
            if index >= len(schedule.patterns):
                return None
            pattern = schedule.patterns[index]
            parts.append((pattern.system, pattern.route))
        else:
            parts.append(token)
    return tuple(parts) if any(isinstance(p, tuple) for p in parts) else None


def same_trip(schedule: Schedule, asked: str, key: str) -> bool:
    """Whether two keys are the same trip: the same stops and the same lines, by any of their
    patterns. A trip's key names the pattern that reached each stop first, which can be another
    of the same line's a minute later, so a pick kept by its exact key was lost on a plan again
    (Stephen, 2026-10-21: "I can't even click on the other options")."""
    a = _key_parts(schedule, asked)
    return a is not None and a == _key_parts(schedule, key)


def running_services(schedule: Schedule, moment: Moment) -> frozenset[int]:
    """The services that make a line "running" for the moment's words: its service day's, and
    between midnight and 3 am (the day before's service day) the new date's too, since its first
    train that morning is said (`station_times`). Plans still wait for actual departures."""
    active = schedule.active(moment.service_day)
    if moment.service_day != moment.date:
        active = active | schedule.active(moment.date)
    return active


@dataclass(frozen=True)
class Closed:
    stop: Stop
    system: System
    reason: str  # "no MARC weekend service"


# A station with no service this many days either side of the day is not said to be closed: a
# timetable can list one long before its trains call there.
STATION_IN_USE_DAYS = 21


def closed_stations(schedule: Schedule, moment: Moment) -> list[Closed]:
    """The stations with no service at all on the moment's service day (the owner, 2026-10-12:
    struck through and greyed on the map): a weekend or holiday a line does not run, or a
    planned closure the agency published in its timetable. A station outside its hours on a day
    it runs is not closed. Bus stops are left out. Beyond the installed window nothing is said.
    Between midnight and 3 am (the day before's service day) a station with service on the new
    date is not closed either: its card gives that day's first train (`station_times`). Only the
    map's word changes; a plan still waits for the trains' actual departures. A station with no
    service for weeks (`STATION_IN_USE_DAYS`) is left out."""
    if not schedule.covers(moment.service_day):
        return []
    active = running_services(schedule, moment)
    offset = (moment.service_day - schedule.start).days
    near = slice(max(0, offset - STATION_IN_USE_DAYS), offset + STATION_IN_USE_DAYS + 1)
    in_use = {i for i, bits in enumerate(schedule.services) if "1" in bits[near]}
    out = []
    for stop in schedule.rail_stops():
        # The services of the patterns through it that are in use.
        serving = [
            trips
            for index in dict(schedule.at_stop.get(stop.index, ()))
            if not in_use.isdisjoint(trips := schedule.patterns[index].trips)
        ]
        if not serving or any(service in active for trips in serving for service in trips):
            continue
        system = schedule.systems[stop.system]
        if moment.holiday:
            reason = f"no {system.name} holiday service"
        elif moment.weekend:
            reason = f"no {system.name} weekend service"
        else:
            reason = f"no {system.name} service today"
        out.append(Closed(stop, system, reason))
    return out


# --- A station's times, for its card on the map (the owner, 2026-10-12) ---------------------
#
# Stephen, 2026-10-12: "In the metro and marc icons on the map, put either the headways for
# metro or in the case of MARC when the next train would be in each direction". A station's card
# says, for each rail stop at the station (`STATION_NEAR_M`, the nearest of each system): a
# frequent system's line (Metro, Light RailLink, Metro SubwayLink: `FREQUENT_MODES`) with the
# minutes between its trains now, and a commuter line (MARC, VRE) or a ferry with its next each way,
# its destination and time. A direction with nothing more today says so. Scheduled, as every
# transit time is (`SCHEDULED`); Metro on its typical timetable where no WMATA GTFS is installed.

STATION_NEAR_M = 400.0  # a stop this close to the map's station is at it (railClosures' MATCH_M)
# A system's stops of the nearest one's name this close to it are one station's platforms: MDOT
# MTA's MARC feed lists each station once per direction ("PENN STATION MARC nb" and "... sb",
# 6 m apart, both "Penn Station MARC" by `station_name`) with no parent station, and the card
# needs both to say each way's next train.
PLATFORM_M = 200.0
# A bus stop's card: the stops this close to the one tapped (the same curb, another agency's pole).
BUS_STOP_NEAR_M = 30.0
FREQUENT_MODES = (METRO, LIGHT_RAIL, SUBWAY)
EVERY_SEEN_MIN = 60  # a frequent line's interval is read from its trains within this
EVERY_SEEN = 3  # and only from at least this many of them: fewer are said one by one
EVERY = "every"
NEXT = "next"
NONE = "none"


@dataclass(frozen=True)
class LineTime:
    """One line's times at a station: `EVERY` (minutes between trains), `NEXT` (the next train
    one way: its destination and minute of `service_day`, the moment's own when None), or
    `NONE` (none more today that way; `today` False when none ran at all, and `toward` None for
    both ways). A commuter line's `NEXT` also carries `departures`: that way's trains left on
    the same service day, the next first, each its minute and last stop (its timetable)."""

    stop: Stop
    system: System
    route: str
    kind: str
    every_min: int | None = None
    toward: str | None = None
    depart: float | None = None
    today: bool = True
    service_day: date | None = None
    departures: tuple[tuple[float, str], ...] = ()


def _departures_at(active, pattern: Pattern, pos: int) -> list[float]:
    """Every departure of `pattern` from its stop `pos` on a service day (`active`: the services
    running), in service-day minutes: each trip's start plus the run times of its own band."""
    offsets: dict[int | None, float] = {}
    out: list[float] = []
    for service, deps in pattern.trips.items():
        if service not in active:
            continue
        for encoded in deps:
            start = encoded >> 1
            band = band_index(start)
            if band not in offsets:
                offsets[band] = pattern.runs_at(start)[pos] / 60.0
            out.append(start + offsets[band])
    return out


def _direction(schedule: Schedule, pattern: Pattern, reference: Pattern) -> int:
    """0 where `pattern` heads the way its route's longest pattern does, else 1: by which of that
    pattern's ends its own last stop is nearer (a short-turn heads toward the far end)."""
    last = schedule.stops[pattern.stops[-1]].point
    to_end = _distance(last, schedule.stops[reference.stops[-1]].point)
    to_start = _distance(last, schedule.stops[reference.stops[0]].point)
    return 0 if to_end <= to_start else 1


def _longest(patterns) -> Pattern:
    return max(patterns, key=lambda p: (len(p.stops), -p.index))


def _every_min(times: list[float]) -> int | None:
    """The minutes between the next trains, read from at least `EVERY_SEEN` of them within
    `EVERY_SEEN_MIN` of the first, else None."""
    distinct: list[float] = []
    for dep in sorted(times):
        if not distinct or dep - distinct[-1] >= 0.5:
            distinct.append(dep)
    seen = [dep for dep in distinct if dep - distinct[0] <= EVERY_SEEN_MIN][:DEPARTURES_SEEN]
    if len(seen) < EVERY_SEEN:
        return None
    return max(1, round((seen[-1] - seen[0]) / (len(seen) - 1)))


def card_stops(
    schedule: Schedule, point, bus: bool = False, ferry: bool = False
) -> dict[int, list[Stop]]:
    """The stops a card at `point` speaks for, by system in the schedule's order: each system's
    nearest rail stop within `STATION_NEAR_M` (a bus stop within `BUS_STOP_NEAR_M` with `bus`),
    first, and its other platforms of that name within `PLATFORM_M`. With `ferry`, a dock's card:
    the ferries alone (every operator's at the pier); without it, never a ferry. `bus` wins."""
    reach = BUS_STOP_NEAR_M if bus else STATION_NEAR_M
    nearby = [
        stop
        for _distance_m, stop in schedule.near(point, reach)
        if stop.rail != bus and (bus or (schedule.systems[stop.system].mode == FERRY) == ferry)
    ]
    nearest: dict[int, Stop] = {}
    for stop in nearby:
        nearest.setdefault(stop.system, stop)
    return {
        system_index: [
            s
            for s in nearby
            if s.system == system_index
            and s.name == nearest[system_index].name
            and _distance(s.point, nearest[system_index].point) <= PLATFORM_M
        ]
        for system_index in sorted(nearest)
    }


def station_times(
    schedule: Schedule,
    point,
    when: datetime,
    bus: bool = False,
    timetable: bool = False,
    ferry: bool = False,
) -> list[LineTime]:
    """The lines at the rail stops within `STATION_NEAR_M` of `point` (the nearest of each
    system), at `when`: in the schedule's system order, then its route order. Bus stops are left
    out, and beyond the installed window nothing is said. Between midnight and 3 am (the day
    before's service day), a way with no more trains that night gives the first one of the new
    day instead of "no more trains today". `bus`: the bus stops within `BUS_STOP_NEAR_M` instead,
    a bus stop's card on the map's transit layer (`map_stops`). `ferry`: the ferries at the docks
    there instead, a dock's card. `timetable`: a commuter line's
    `NEXT` carries its `departures` too (the card's Timetable)."""
    moment = moment_of(when)
    if not schedule.covers(moment.service_day):
        return []
    active = schedule.active(moment.service_day)
    # The new day's trips before 3 am (SEPTA has them on it, not past 24:00 of the day before) are
    # tonight's: their services, and the minutes from one day's zero to the other's.
    tonight = None
    after = moment.service_day + timedelta(days=1)
    if schedule.covers(after):
        shift = (day_zero(after) - day_zero(moment.service_day)).total_seconds() / 60.0
        tonight = (schedule.active(after), shift)
    morning = None
    if moment.service_day != moment.date and schedule.covers(moment.date):
        morning = (schedule.active(moment.date), moment.date)
    out: list[LineTime] = []
    for system_index, platforms in card_stops(schedule, point, bus, ferry).items():
        stop = platforms[0]
        system = schedule.systems[system_index]
        leaving = sorted(
            (p_index, pos)
            for platform in platforms
            for p_index, pos in schedule.at_stop.get(platform.index, ())
            # it ends here, or only lets riders off: nobody leaves on it
            if schedule.patterns[p_index].boards_at(pos)
        )
        # Each route's ways are read against its longest pattern through this station, not the
        # system's: MARC's feed names all three lines "MARC", and against the Brunswick Line's
        # ends both of Penn Station's ways head the same way.
        references: dict[str, Pattern] = {}
        for p_index, _pos in leaving:
            pattern = schedule.patterns[p_index]
            best = references.get(pattern.route)
            references[pattern.route] = pattern if best is None else _longest((best, pattern))
        # route -> direction -> [(pattern, pos)], in the order the routes first appear
        routes: dict[str, dict[int, list[tuple[Pattern, int]]]] = {}
        for p_index, pos in leaving:
            pattern = schedule.patterns[p_index]
            direction = _direction(schedule, pattern, references[pattern.route])
            routes.setdefault(pattern.route, {}).setdefault(direction, []).append((pattern, pos))
        for route, ways in routes.items():
            out.extend(
                _line_times(
                    schedule, active, moment, tonight, morning, stop, system, route, ways, timetable
                )
            )
    return out


def _line_times(
    schedule, active, moment, tonight, morning, stop, system, route, ways, timetable=False
) -> list[LineTime]:
    """One route's `LineTime`s at a stop, from its patterns there by direction. `tonight`: the
    next day's services and how many minutes later it starts, for its trips before 3 am, read as
    tonight's. `morning` (the services and date of the new day, after midnight) gives a finished
    way its first train from 3 am."""
    # direction -> (every departure today, the next ones: minute, pattern, service day or None)
    found: dict[int, tuple[list[float], list[tuple[float, Pattern, date | None]]]] = {}
    for direction, entries in sorted(ways.items()):
        today: list[float] = []
        upcoming: list[tuple[float, Pattern, date | None]] = []
        for pattern, pos in entries:
            departures = _departures_at(active, pattern, pos)
            if tonight is not None:
                early = _departures_at(tonight[0], pattern, pos)
                departures += [at + tonight[1] for at in early if at < DAY_START_MIN]
            for at in departures:
                today.append(at)
                if at >= moment.minute:
                    upcoming.append((at, pattern, None))
        if not upcoming and morning is not None:
            for pattern, pos in entries:
                upcoming.extend(
                    (at, pattern, morning[1])
                    for at in _departures_at(morning[0], pattern, pos)
                    if at >= DAY_START_MIN
                )
        upcoming.sort(key=lambda t: (t[0], t[1].index))
        found[direction] = (today, upcoming)
    if not any(today or upcoming for today, upcoming in found.values()):
        return [LineTime(stop, system, route, NONE, today=False)]
    if system.mode in FREQUENT_MODES:
        # Running now: at least `EVERY_SEEN` trains at an interval, the next within it (before
        # the first train of the morning, the first trains each way are said instead).
        every = []
        for _today, upcoming in found.values():
            tonight = [t for t, _p, day in upcoming if day is None]
            e = _every_min(tonight)
            if e is not None and tonight[0] - moment.minute <= e + 1:
                every.append(e)
        if every:
            return [LineTime(stop, system, route, EVERY, every_min=min(every))]
    out = []
    for direction, (today, upcoming) in found.items():
        if upcoming:
            at, pattern, day = upcoming[0]
            toward = schedule.stops[pattern.stops[-1]].name
            departures: list[tuple[float, str]] = []
            if timetable and system.mode not in FREQUENT_MODES:
                # The way's timetable: one train per minute (two patterns' trips at once are one).
                for minute, p, _day in upcoming:
                    last = schedule.stops[p.stops[-1]].name
                    if not departures or minute - departures[-1][0] >= 0.5:
                        departures.append((minute, last))
            out.append(
                LineTime(
                    stop,
                    system,
                    route,
                    NEXT,
                    toward=toward,
                    depart=at,
                    service_day=day,
                    departures=tuple(departures),
                )
            )
        else:
            # The destination of the way's longest pattern: where its trains went today.
            pattern = _longest(p for p, _pos in ways[direction])
            toward = schedule.stops[pattern.stops[-1]].name
            out.append(LineTime(stop, system, route, NONE, toward=toward, today=bool(today)))
    return out


def _window_note(schedule: Schedule, moment: Moment) -> list[str]:
    if schedule.covers(moment.service_day):
        return []
    return [
        t(
            "The timetables installed run {first} to {last}: no transit is planned for this date.",
            first=day_said(schedule.start),
            last=day_said(schedule.last_day),
        )
    ]


def _credits(schedule: Schedule) -> dict[str, str]:
    return {s.name: s.credit for s in schedule.systems}


def _other_day(day: _Day, moment: Moment) -> _Day:
    """The same plan's day at another service day's moment."""
    alt = _Day(day.schedule, moment, day.bike)
    alt.pricing = day.pricing
    alt.max_wait_min = day.max_wait_min
    return alt


def _search_days(
    day: _Day, moments: list[Moment], starts, ends, speed: float, max_legs: int = MAX_LEGS
) -> list[Option]:
    """`_search` on the plan's service day and, from 11 pm to 5 am, the other one too (each
    option found there carries that day's moment)."""
    found = _search(day, starts, ends, speed, max_legs)
    for other in moments[1:]:
        alt = _other_day(day, other)
        found += [replace(o, moment=other) for o in _search(alt, starts, ends, speed, max_legs)]
    return found


def _line_stops(schedule: Schedule, near, bike: bool, *, boarding: bool) -> dict[tuple, Stop]:
    """Each bus line's nearest stop among `near` (nearest first), each way of it a line of its own:
    its other way stops across the street."""
    found: dict[tuple, Stop] = {}
    for _distance_m, stop in near:
        if stop.rail or (bike and not stop.bike) or not schedule.serves(stop.index, boarding):
            continue
        for index, _pos in schedule.at_stop.get(stop.index, ()):
            pattern = schedule.patterns[index]
            found.setdefault((pattern.system, pattern.route, pattern.stops[-1]), stop)
    return found


def _direct_buses(
    day: _Day,
    moments: list[Moment],
    ends_near: tuple,
    tried: tuple[Iterable[int], Iterable[int]],
    board: Callable[[Stop], _End | None],
    leave: Callable[[Stop], _End | None],
    speed: float,
) -> list[Option]:
    """The trips on one bus that stops within reach of both ends (`ends_near`: the stops near the
    start and near the end), at stops the search did not try (`tried`). Downtown the nearest
    `BUS_STOPS_NEAR` are one block's, and the direct bus went unseen (2026-12-27: from Harrisburg's
    Capitol a 55 min walk, with bus 9 from Market Square 0.3 mi off; Richmond's Pulse the same)."""
    on = _line_stops(day.schedule, ends_near[0], day.bike, boarding=True)
    off = _line_stops(day.schedule, ends_near[1], day.bike, boarding=False)
    lines = [
        line
        for line in on.keys() & off.keys()
        if on[line].index not in tried[0] or off[line].index not in tried[1]
    ]
    starts = [board(stop) for stop in {on[line].index: on[line] for line in lines}.values()]
    ends = {stop.index: leave(stop) for stop in {off[k].index: off[k] for k in lines}.values()}
    return _search_days(
        day,
        moments,
        [start for start in starts if start is not None],
        {stop: end for stop, end in ends.items() if end is not None},
        speed,
        max_legs=1,
    )


def _hop_stops(schedule: Schedule, point, other, bike: bool, *, boarding: bool) -> list[Stop]:
    """The stations and stops a hop past a busy stretch tries at one of its ends, `point`:
    only those nearer it than the stretch's `other` end, so the hop boards before the
    stretch and gets off after it."""
    near, more = _candidates(schedule, point, bike, HOP_NEAR_M, HOP_NEAR_M, boarding=boarding)
    return [s for s in near + more if _distance(s.point, point) < _distance(s.point, other)]


def _hops(day: _Day, moments, starts: list[_End], ends: dict[int, _End], speed: float):
    """The trips from `starts` to `ends` (each a hop's), marked `hop`, with keys of their own."""
    starts = [replace(s, key=f"h{s.key}") for s in starts]
    ends = {stop: replace(e, key=f"h{e.key}") for stop, e in ends.items()}
    return [replace(o, hop=True) for o in _search_days(day, moments, starts, ends, speed)]


def plan_bike(
    schedule,
    start,
    end,
    when: datetime,
    services: Services,
    speed_kmh: float,
    hop: list | None = None,
    docks: Callable[[], Docks | None] | None = None,
    park: bool = True,
    asked: str | None = None,
) -> Plan:
    """Own Bike + 🚆🚌: the bike goes the whole way. Riding directly there, and up to two
    transit legs (Metro, a train, a bus's rack) with rides between, no leg on foot; and, where a
    train or bus on the way takes no bike, one trip that parks it at the first station (`_parked`,
    with `docks` for a bikeshare bike at the far end; `park` off where the bike is needed after).
    `hop`: Novice and Nervous's busy stretch, where it begins and ends (`HOP_NEAR_M`).
    `asked`: the key of the trip the rider picked, whose stops are tried too."""
    moments = moments_of(when)
    moment = moments[0]
    day = _Day(schedule, moment, bike=True)
    found: list[Option] = []
    notes = _window_note(schedule, moment)
    if day.blackout:
        notes.append(blackout_words(day.blackout_day))
    # Riding directly there first: it is always offered, so it has the router before the
    # candidates; with no answer it is estimated from the straight line.
    routed = services.ride(start, end)
    whole = routed or Ride(ride_s(start, end, speed_kmh), (tuple(start), tuple(end)))
    # The rides the router could not trace are priced as the whole ride is.
    day.pricing = pricing_of(routed)
    # A long ride waits longer for a train and rides further to a station (`wait_cap_min`,
    # `station_reach_m`).
    day.max_wait_min = wait_cap_min(whole.seconds)
    reach_m = station_reach_m(_line_m(whole))
    penalty, busy = priced(routed, whole.seconds, _line_m(whole), day.pricing)
    direct = Option(
        DIRECT,
        (
            Leg(
                RIDE,
                whole.seconds,
                whole.coordinates,
                estimated=routed is None,
                penalty_s=penalty,
                busy_m=busy,
            ),
        ),
        direct=True,
    )
    # Looked up once for the trips with the bike and the one that parks it: `reach_m` is the most.
    by_start = schedule.near(start, reach_m, RIDE_TO_STOP_M)
    by_end = schedule.near(end, reach_m, RIDE_TO_STOP_M)
    near_start, more_start = _candidates(
        schedule, start, True, reach_m, RIDE_TO_STOP_M, boarding=True, near=by_start
    )
    near_end, more_end = _candidates(
        schedule, end, True, reach_m, RIDE_TO_STOP_M, boarding=False, near=by_end
    )
    on, off = _asked_stops(asked)
    more_start = _and_asked(schedule, near_start, more_start, on, start, True)
    more_end = _and_asked(schedule, near_end, more_end, off, end, True)
    hops: list[Option] = []
    parked: Option | None = None
    if not _window_note(schedule, moment):
        starts = [
            _ride_to(
                schedule,
                start,
                s,
                services.ride(start, list(_bike_entrance(s, start))),
                speed_kmh,
                day.pricing,
            )
            for s in near_start
        ] + [_ride_to(schedule, start, s, None, speed_kmh, day.pricing) for s in more_start]
        ends = {
            s.index: _ride_from(
                schedule,
                end,
                s,
                services.ride(list(_bike_entrance(s, end)), end),
                speed_kmh,
                day.pricing,
            )
            for s in near_end
        }
        for s in more_end:
            ends[s.index] = _ride_from(schedule, end, s, None, speed_kmh, day.pricing)
        found = _search_days(day, moments, starts, ends, speed_kmh) + _direct_buses(
            day,
            moments,
            (by_start, by_end),
            ({e.stop for e in starts}, ends),
            lambda stop: _ride_to(schedule, start, stop, None, speed_kmh, day.pricing),
            lambda stop: _ride_from(schedule, end, stop, None, speed_kmh, day.pricing),
            speed_kmh,
        )
        found = _worth_the_wait(found, direct.total_s)
        if hop:
            hop_starts = [
                _ride_to(schedule, start, s, None, speed_kmh, day.pricing)
                for s in _hop_stops(schedule, hop[0], hop[1], True, boarding=True)
            ]
            hop_ends = {
                s.index: _ride_from(schedule, end, s, None, speed_kmh, day.pricing)
                for s in _hop_stops(schedule, hop[1], hop[0], True, boarding=False)
            }
            hops = _worth_the_wait(
                _hops(day, moments, hop_starts, hop_ends, speed_kmh), direct.total_s
            )
        if park:
            quickest = min((o.total_s for o in found + hops), default=math.inf)
            on_foot = (
                _candidates(
                    schedule, start, False, reach_m, RIDE_TO_STOP_M, boarding=True, near=by_start
                ),
                _candidates(
                    schedule,
                    end,
                    False,
                    BIKE_TO_STATION_M,
                    WALK_TO_STOP_M,
                    boarding=False,
                    near=by_end,
                ),
            )
            parked = _parked(
                day, moments, start, end, on_foot, starts, speed_kmh, services, docks, quickest
            )
            if parked is not None and not _worth_the_wait([parked], direct.total_s):
                parked = None
        if not found and not hops and parked is None:
            if near_start and near_end:
                if not day.blackout:  # Metro may well run: the note above says why not
                    notes.append(no_transit_words())
            elif not near_start:
                notes.append(
                    t(
                        "No station that takes a bike is within {distance} of the start: riding"
                        " the whole way is the plan.",
                        distance=miles(reach_m),
                    )
                )
            else:
                notes.append(
                    t(
                        "No station that takes a bike is within {distance} of the destination:"
                        " riding the whole way is the plan.",
                        distance=miles(reach_m),
                    )
                )
        notes += _idle(day, moments, near_start + more_start + near_end + more_end)
    if note := schedule.note_by(start, end, reach_m=reach_m):
        notes.append(note)
    return Plan(
        presets.BIKE_TRANSIT,
        _ranked(direct, found, hops=hops, parked=parked, asked=_asked_for(schedule, asked)),
        moment,
        notes,
        _credits(schedule),
    )


def _parked(
    day: _Day,
    moments: list[Moment],
    start,
    end,
    on_foot: tuple[tuple[list[Stop], list[Stop]], tuple[list[Stop], list[Stop]]],
    ridden: list[_End],
    speed_kmh: float,
    services: Services,
    docks: Callable[[], Docks | None] | None,
    quickest_s: float,
) -> Option | None:
    """The best trip that leaves the rider's own bike at the first station because a train or bus
    on the way takes none (a ban, a bus with no rack, a station with no way in for a bike): ride
    there, park, take it on foot, then walk or take a bikeshare bike at the far end, whichever is
    quicker (`_foot_ends`, as Bikeshare + 🚶🚆🚌). None where nothing keeps the bike off (the owner,
    2026-12-24, `PARK_PENALTY_S`), or where it is no quicker, to the minute, than the trips that
    take the bike aboard (`quickest_s`): the ban is not in the way then. `on_foot`: the stops
    tried at each end (`_candidates`). `ridden`: the rides to the stations as found already.
    `docks`, a feed to wait for, is asked only once a barred trip is found on foot."""
    schedule = day.schedule
    (near, more), (near_end, more_end) = on_foot
    if not any(day.may_bar(stop) for stop in near + more + near_end + more_end):
        return None
    rides = {e.stop: e.legs[0] for e in ridden}
    starts = []
    for stop in near + more:
        ride = (
            rides.get(stop.index)
            or _ride_to(schedule, start, stop, None, speed_kmh, day.pricing).legs[0]
        )
        into = _access_leg(schedule, ENTER, stop, False) if stop.rail else Leg(ENTER, 0.0)
        seconds = PARK_S + into.seconds
        leave = Leg(ENTER, seconds, penalty_s=PARK_PENALTY_S, parks=True, dock=into.dock)
        starts.append(_End(stop.index, [ride, leave], f"ka{stop.index}"))
    foot = _Day(schedule, moments[0], bike=False)
    foot.max_wait_min = day.max_wait_min
    bikes = {m.service_day: _Day(schedule, m, bike=True) for m in moments[1:]}
    for other in bikes.values():
        other.max_wait_min = day.max_wait_min
    bikes[moments[0].service_day] = day

    def quicker(seconds: float) -> bool:
        return quickest_s == math.inf or minutes(seconds) < minutes(quickest_s)

    def first_barred(snapshot: Docks | None, last_leg: bool) -> Option | None:
        """The best trip quick enough that a train or bus bars the bike from; without
        `last_leg`, quick enough before its last leg, which a bikeshare bike may shorten."""
        ends = _foot_ends(schedule, end, near_end, more_end, None, snapshot)
        found = _search_days(foot, moments, starts, ends, BIKESHARE_SPEED_KMH)
        for option in sorted(found, key=lambda o: (o.score_s, o.key)):
            if not quicker(option.total_s - (0.0 if last_leg else option.legs[-1].total_s)):
                continue
            moment = option.moment or moments[0]
            barred = _barred(option, bikes[moment.service_day], moment.minute)
            if any(leg.no_bike for leg in barred.legs):
                return barred
        return None

    best = first_barred(None, last_leg=docks is None)
    if best is None:
        return None
    if docks is not None:
        snapshot = docks()
        if snapshot is not None:
            best = first_barred(snapshot, last_leg=True)
        elif not quicker(best.total_s):
            best = first_barred(None, last_leg=True)
    if best is None:
        return None
    last = best.legs[-1]
    if best.legs[-2].mode == SHARE or len(last.coordinates) < 2:
        return best
    # Its walk from the station as the router walks it, not the straight line's guess.
    walk = _walk_leg(last.coordinates[0], last.coordinates[-1], services)
    best = replace(best, legs=(*best.legs[:-1], walk))
    return best if quicker(best.total_s) else None


def _barred(option: Option, day: _Day, minute: float) -> Option:
    """A trip on foot from the first station, its trains and buses that keep a bike off marked
    (`Leg.no_bike`): `day` is the same service day with the bike."""
    legs = []
    for leg in option.legs:
        if leg.hop is not None and day.bars(leg.hop, minute - 1e-6):
            leg = replace(leg, no_bike=True)
        legs.append(leg)
        minute += leg.total_s / 60.0
    return replace(option, legs=tuple(legs))


def _share_direct(
    start, end, services: Services, snapshot, party: int = 1, bike: str = presets.BIKE_CLASSIC
) -> Option | None:
    """Bikeshare the whole way: walk to a dock with a `bike`, ride it to a dock near the
    destination, walk on."""
    docks = _docks(start, end, snapshot, DOCK_NEAR_M, DOCK_NEAR_M, party, bike)
    if docks is None:
        return None
    pickup, dropoff = docks
    legs = _share_legs(start, end, pickup, dropoff, None, bike)
    ride = services.ride(list(pickup.point), list(dropoff.point))
    if ride is not None:
        legs[1] = replace(legs[1], seconds=ride.seconds, coordinates=ride.coordinates)
    return Option(DIRECT, tuple(legs), direct=True)


def _walk_whole(start, end, services: Services) -> Option:
    """Walking the whole way: Valhalla's pedestrian costing, else the straight line's estimate."""
    walked = services.walk(start, end)
    if walked is None:
        walked = Ride(walk_s(start, end), (tuple(start), tuple(end)))
    leg = Leg(
        WALK,
        walked.seconds,
        walked.coordinates,
        estimated=walked.metres is None,
        turns=walked.turns,
    )
    return Option(WALK_ONLY, (leg,), walk=True)


def walk_offered(start, end, walk_total_s: float, others: list[Option]) -> bool:
    """Walking the whole way is offered where the trip is under `WALK_ONLY_M` (a straight line),
    or where it is quicker than every other option there is."""
    if _distance(start, end) <= WALK_ONLY_M:
        return True
    return bool(others) and walk_total_s < min(o.total_s for o in others)


def plan_bikeshare(
    schedule,
    start,
    end,
    when: datetime,
    services: Services,
    snapshot,
    hop: list | None = None,
    party: int = 1,
    bike: str = presets.BIKE_CLASSIC,
    asked: str | None = None,
) -> Plan:
    """Bikeshare + 🚶🚆🚌: bikeshare the whole way, or each end on foot or by bikeshare,
    whichever is quicker (a bikeshare bike is docked before boarding), with up to two transit
    legs between; and walking the whole way where that is reasonable (`walk_offered`).
    `hop`: Novice and Nervous's busy stretch, where it begins and ends (`HOP_NEAR_M`).
    `party`: how many ride together, so a dock has a bike and a slot for each (core.bikeshare).
    `bike`: the operator's classic or its e-bike, at a dock on every ride: an e-bike left outside
    a dock is not looked for, nor is a ride ended outside one.
    `asked`: the key of the trip the rider picked, whose stops are tried too."""
    moments = moments_of(when)
    moment = moments[0]
    day = _Day(schedule, moment, bike=False)
    found: list[Option] = []
    notes = _window_note(schedule, moment)
    systems = _dock_systems(snapshot)
    if any(s.status is None and s.system.counts for s in systems):
        notes.append(
            t("Bike and dock availability is unknown right now: the nearest docks are used.")
        )
    # Bikeshare directly there first, so its ride has the router before anything else.
    direct = _share_direct(start, end, services, snapshot, party, bike)
    near_start, more_start = _candidates(
        schedule, start, False, BIKE_TO_STATION_M, WALK_TO_STOP_M, boarding=True
    )
    near_end, more_end = _candidates(
        schedule, end, False, BIKE_TO_STATION_M, WALK_TO_STOP_M, boarding=False
    )
    on, off = _asked_stops(asked)
    more_start = _and_asked(schedule, near_start, more_start, on, start, False)
    more_end = _and_asked(schedule, near_end, more_end, off, end, False)
    hops: list[Option] = []
    if not _window_note(schedule, moment):
        # The walks to and from the nearest stations walked by the router (hunt 4, X4-1).
        starts = _best_few(
            [
                _quicker(
                    _walk_to(schedule, s, start, services if s in near_start else None),
                    _share_to(schedule, s, start, snapshot, party, bike),
                )
                for s in near_start + more_start
            ],
            STATION_CANDIDATES + BUS_STOPS_NEAR,
            on,
        )
        ends = _foot_ends(schedule, end, near_end, more_end, services, snapshot, party, bike)
        found = _search_days(day, moments, starts, ends, BIKESHARE_SPEED_KMH) + _direct_buses(
            day,
            moments,
            tuple(schedule.near(point, WALK_TO_STOP_M) for point in (start, end)),
            ({e.stop for e in starts}, ends),
            lambda stop: _quicker(
                _walk_to(schedule, stop, start),
                _share_to(schedule, stop, start, snapshot, party, bike),
            ),
            lambda stop: _foot_ends(schedule, end, [], [stop], None, snapshot, party, bike).get(
                stop.index
            ),
            BIKESHARE_SPEED_KMH,
        )
        if hop:
            hop_starts = _best_few(
                [
                    _share_to(schedule, s, start, snapshot, party, bike)
                    for s in _hop_stops(schedule, hop[0], hop[1], False, boarding=True)
                ],
                STATION_CANDIDATES + BUS_STOPS_NEAR,
            )
            hop_ends = {}
            for s in _hop_stops(schedule, hop[1], hop[0], False, boarding=False):
                shared = _share_from(schedule, s, end, snapshot, party, bike)
                if shared is not None:
                    hop_ends[s.index] = shared
            hops = _hops(day, moments, hop_starts, hop_ends, BIKESHARE_SPEED_KMH)
        if not found and not hops:
            notes.append(no_transit_words())
        notes += _idle(day, moments, near_start + more_start + near_end + more_end)
    if note := schedule.note_by(start, end, reach_m=BIKE_TO_STATION_M):
        notes.append(note)
    # Walking the whole way: decided on the straight line's estimate (no router call where it
    # is plainly out), then walked by the router for its time and line.
    others = [o for o in (direct, *found, *hops) if o is not None]
    walk = None
    if walk_offered(start, end, walk_s(start, end), others):
        walk = _walk_whole(start, end, services)
    if direct is None and not found and not hops and walk is None:
        for system in systems:
            refused = bikeshare.no_such_bike(system.system, bike)
            if refused is not None:
                raise NoTransit(refused)
        if bike == presets.BIKE_EBIKE:
            raise NoTransit(
                t(
                    "No dock with an e-bike near the start has a free dock near the "
                    "destination, and no transit is in reach on foot or by bikeshare at both ends."
                )
            )
        raise NoTransit(
            t(
                "No dock with a classic bike near the start has a free dock near the "
                "destination, and no transit is in reach on foot or by bikeshare at both ends."
            )
        )
    return Plan(
        presets.BIKESHARE_TRANSIT,
        _ranked(direct, found, walk, hops, asked=_asked_for(schedule, asked)),
        moment,
        notes,
        _credits(schedule),
        shared=tuple(s.system for s in systems),
    )


# Walk + 🚆🚌 offers walking the whole way where nothing else is found, up to this far (a straight
# line): further than that, "no transit" is the answer, not a three-hour walk.
WALK_FALLBACK_M = 8047.0  # 5 mi


def plan_walk_transit(schedule, start, end, when: datetime, services: Services) -> Plan:
    """Walk + 🚆🚌 (Stephen, 2026-11-02: "add a walk mode and a walk+transit mode"): each end on
    foot, with up to two transit legs between (Bikeshare + 🚶🚆🚌 without the bikes); and
    walking the whole way where that is reasonable (`walk_offered`), or where no transit is."""
    moments = moments_of(when)
    moment = moments[0]
    day = _Day(schedule, moment, bike=False)
    found: list[Option] = []
    notes = _window_note(schedule, moment)
    near_start, more_start = _candidates(
        schedule, start, False, WALK_TO_STATION_M, WALK_TO_STOP_M, boarding=True
    )
    near_end, more_end = _candidates(
        schedule, end, False, WALK_TO_STATION_M, WALK_TO_STOP_M, boarding=False
    )
    if not _window_note(schedule, moment):
        # The walks to and from the nearest stations walked by the router, as Own Bike + 🚆🚌
        # rides to its own (hunt 4, X4-1: a station across a channel ranked first on the
        # straight line's estimate); the rest estimated.
        starts = _best_few(
            [_walk_to(schedule, s, start, services) for s in near_start]
            + [_walk_to(schedule, s, start) for s in more_start],
            STATION_CANDIDATES + BUS_STOPS_NEAR,
        )
        ends = {}
        for s in near_end + more_end:
            walked = _walk_from(schedule, s, end, services if s in near_end else None)
            if walked is not None:
                ends[s.index] = walked
        # A transfer between stops is walked, at a walker's pace.
        found = _search_days(day, moments, starts, ends, WALK_SPEED_KMH) + _direct_buses(
            day,
            moments,
            tuple(schedule.near(point, WALK_TO_STOP_M) for point in (start, end)),
            ({e.stop for e in starts}, ends),
            lambda stop: _walk_to(schedule, stop, start),
            lambda stop: _walk_from(schedule, stop, end),
            WALK_SPEED_KMH,
        )
        if not found:
            notes.append(no_transit_words())
        notes += _idle(day, moments, near_start + more_start + near_end + more_end)
    if note := schedule.note_by(start, end):
        notes.append(note)
    walk = None
    if walk_offered(start, end, walk_s(start, end), found) or (
        not found and _distance(start, end) <= WALK_FALLBACK_M
    ):
        walk = _walk_whole(start, end, services)
    if not found and walk is None:
        raise NoTransit(
            t("No transit is in reach on foot at both ends, and it is too far to walk.")
        )
    return Plan(presets.WALK_TRANSIT, _ranked(None, found, walk), moment, notes, _credits(schedule))


# A trip with stops: its legs' keys, joined (never in a leg's own key, `_key_parts`).
STOPS_KEY_SEP = "+"


def joined(plans: list[Plan], done: int = 0) -> Plan:
    """A trip with stops (Stephen, 2026-11-02: "Add the stops in for all"): each leg between them
    planned as a trip of its own, leaving the stop when the leg before arrives there, and its chosen
    option's legs one after another. The trip is that one option: a leg's other options are not
    offered, and it is never "riding the whole way", which would draw it start to end past its
    stops. Each leg's end before the last is named as its stop ("stop 1"), counted on from the
    `done` stops the rider has already reached."""
    if len(plans) == 1:
        return plans[0]
    legs: list[Leg] = []
    stops_at: list[int] = []
    key = STOPS_KEY_SEP.join(plan.option.key for plan in plans)
    missed: list[Missed] = []
    for number, plan in enumerate(plans, start=1):
        if number > 1:
            stops_at.append(len(legs))
        for m in plan.missed:
            # Why a leg's trip was left out is judged by that leg's own options, not the others'.
            if m.left_out and (text := _left_out_said(plan, m)):
                missed.append(replace(m, text=text, judged=True))
            elif not m.left_out and m.trip == plan.option.key:
                # A leg's own trip is now part of this one.
                missed.append(replace(m, trip=key, index=len(legs) + m.index))
        part = list(plan.option.legs)
        if number < len(plans) and part and part[-1].to is None:
            part[-1] = replace(part[-1], to=t("stop {number}", number=number + done))
        legs.extend(part)
    first = plans[0]
    option = Option(
        key,
        tuple(legs),
        walk=all(plan.option.walk for plan in plans),
        moment=first.option.moment,
        stops_at=tuple(stops_at),
    )
    notes: list[str] = []
    credits: dict[str, str] = {}
    for plan in plans:
        notes.extend(note for note in plan.notes if note not in notes)
        credits.update(plan.credits)
    # Only the first leg's trip is ever asked for by its key.
    return Plan(
        first.mode,
        [option],
        first.moment,
        notes,
        credits,
        asked=first.asked,
        missed=tuple(missed),
    )


def plan_walk(schedule, start, end, when: datetime, services: Services) -> Plan:
    """Walk (Stephen, 2026-11-02): the whole way on foot, by Valhalla's pedestrian costing
    (sidewalks, paths, crosswalks; Settings' Avoid stairs kept), as one option of one walk."""
    return Plan(presets.WALK, [_walk_whole(start, end, services)], moments_of(when)[0], [], {})


# --- The answer's block ------------------------------------------------------------------------


def with_ride(plan: Plan, seconds: float) -> Plan:
    """The plan with its chosen option's route line timed by the routed line (the answer's
    own), a ride's or a walk's (`with_rides`)."""
    return with_rides(plan, {plan.option.ride: seconds})


def with_rides(
    plan: Plan,
    seconds: dict[int, float],
    busy: dict[int, float] | None = None,
    keep: bool = True,
) -> Plan:
    """The plan with its chosen option's ride and walk legs timed as routed: `seconds` by leg
    index (the route line's own, each later ride routed for its stress colours, and a walk as
    walked: hunt 4, X4-1); the waits for infrequent departures are worked out again from the new
    times, and an option whose departure can no longer be caught goes, as `with_ride`. Another
    option with the same ride or walk is timed by it too (`_timed_alike`). The
    options are ranked again (`resorted`); without `keep` (the rider chose none), the best of
    them is chosen, which may now be another (the caller plans it)."""
    option = plan.option
    legs = list(option.legs)
    changed = False
    for index, routed in seconds.items():
        leg = legs[index]
        if leg.mode not in (RIDE, SHARE, *_ON_FOOT):
            continue
        # Its busy metres as routed (`busy`, the answer's own stress breakdown) where given;
        # the penalty keeps its share of the ride's time.
        share = leg.penalty_s / leg.seconds if leg.seconds > 0 else 0.0
        busy_m = (busy or {}).get(index, leg.busy_m)
        legs[index] = replace(
            leg, seconds=routed, estimated=False, penalty_s=routed * share, busy_m=busy_m
        )
        changed = True
    if not changed:
        return plan
    plan = _timed_alike(plan, [(option.legs[index], legs[index]) for index in seconds])
    option = plan.option
    legs, missed = _retimed(plan.when.minute, legs, option.key)
    if legs is None:
        # No departure this trip could catch within the hour: the option goes, and is never
        # totalled as caught. The quickest that is left is planned instead.
        if len(plan.options) == 1:
            raise NoTransit(" ".join(m.text for m in missed if m.text))
        return _left_out(plan, missed)
    options = list(plan.options)
    options[plan.chosen] = replace(option, legs=tuple(legs))
    ranked = resorted(replace(plan, options=options, missed=(*plan.missed, *missed)))
    return ranked if keep else replace(ranked, chosen=0)


def _ends(leg: Leg) -> tuple:
    """What makes two rides or walks the same one: how, and from where to where."""
    points = [tuple(round(x, 5) for x in p) for p in (leg.coordinates[0], leg.coordinates[-1])]
    return (leg.mode, leg.share_bike, *points)


def _timed_alike(plan: Plan, routed: Iterable[tuple[Leg, Leg]]) -> Plan:
    """The plan with every other option's rides and walks that are the same as one of `routed`
    (as searched, as routed) timed as it was. Only the chosen trip's were: its true time was then
    ranked against others still counting that ride from its straight line, and won by one (Stephen,
    2026-12-27, of a bus to the station he started beside: "It also somehow expected us to take
    the bus a block": 58 min on paper, 85 ridden). One that can no longer catch its
    departure goes."""
    known = {(_ends(was), was.seconds): leg for was, leg in routed if was.coordinates}
    options, chosen, missed = [], 0, []
    for number, option in enumerate(plan.options):
        if number == plan.chosen:
            chosen = len(options)
            options.append(option)
            continue
        legs = [
            replace(
                leg,
                seconds=same.seconds,
                penalty_s=same.penalty_s,
                busy_m=same.busy_m,
                estimated=False,
            )
            if leg.mode in (RIDE, SHARE, *_ON_FOOT)
            and leg.coordinates
            and (same := known.get((_ends(leg), leg.seconds))) is not None
            else leg
            for leg in option.legs
        ]
        if legs != list(option.legs):
            moment = option.moment or plan.moment
            legs, moved = _retimed(moment.minute, legs, option.key)
            missed += moved
            if legs is None:
                continue
            option = replace(option, legs=tuple(legs))
        options.append(option)
    return replace(plan, options=options, chosen=chosen, missed=(*plan.missed, *missed))


# A stop the ride passes this near is one to use instead (`at_passed_stops`): as far as a dock may
# be from its station.
PASSED_M = DOCK_AT_STATION_M
# And only where it saves this much, so the trip does not change for nothing.
PASSED_SAVES_S = 60.0


def _from_passed(
    schedule: Schedule, leg: Leg, line: list[Point], stops, near: Callable, *, leaving: bool
) -> list[_End]:
    """The ends at those of `stops` that `line`, the routed `leg`, passes (`PASSED_M`): the part
    of that ride from there on (`leaving` the train) or up to there, and the way back to it.
    `near(stop)` gives the end as the search makes it, its ride estimated."""
    out = []
    for index in stops:
        stop = schedule.stops[index]
        at_door = min(
            distance_to_line(Point(*e), line)[0]
            for e in (stop.entrances or (stop.point,)) + tuple(stop.bike_entrances)
        )
        if at_door > PASSED_M:
            continue
        end = near(stop)
        ride = (
            next((i for i, x in enumerate(end.legs) if x.mode == leg.mode), None) if end else None
        )
        if ride is None:
            continue
        there = end.legs[ride].coordinates[0 if leaving else -1]
        off_m, share = distance_to_line(Point(*there), line)
        share = 1.0 - share if leaving else share
        metres = max(
            line_m(leg), sum(haversine(a, b) for a, b in zip(line, line[1:], strict=False))
        )
        share += off_m * DETOUR / metres if metres else 0.0
        end.legs[ride] = replace(
            end.legs[ride],
            seconds=leg.seconds * share,
            penalty_s=leg.penalty_s * share,
            busy_m=None if leg.busy_m is None else leg.busy_m * share,
        )
        out.append(end)
    return out


def _changed_alike(found: Option, option: Option, moment: Moment) -> Option | None:
    """`found` with its change timed as `option`'s is, which may be routed already; None where it is
    that trip again, or takes other systems or changes elsewhere."""
    if found.key == option.key:
        return None
    a, b = ([i for i, leg in enumerate(o.legs) if leg.transit] for o in (found, option))
    if [found.legs[i].system for i in a] != [option.legs[i].system for i in b]:
        return None
    if len(b) == 1:
        return found
    changes = [
        (o.legs[at[0]].hop.path[-1], o.legs[at[1]].hop.path[0])
        for o, at in ((found, a), (option, b))
    ]
    if changes[0] != changes[1]:
        return None
    between = option.legs[b[0] + 1 : b[1]]
    legs = [*found.legs[: a[0] + 1], *between, *found.legs[a[1] :]]
    timed, _missed = _retimed(moment.minute, legs, found.key)
    return None if timed is None else replace(found, legs=tuple(timed))


def at_passed_stops(
    plan: Plan,
    schedule: Schedule,
    start,
    end,
    lines: Mapping[int, Sequence],
    speed_kmh: float,
    snapshot: Docks | None = None,
    party: int = 1,
    bike: str = presets.BIKE_CLASSIC,
    ready: Callable[[Plan], Plan] = lambda plan: plan,
) -> Plan:
    """The plan with each trip got off at, or on at, a stop its ride passes on the way, where that
    is quicker: the best chosen. Stephen, 2026-12-27, Tenleytown to the Arboretum by bikeshare:
    "it passed an obvious stop and then kept going. It should have stopped at NoMa" (the Red Line
    to Rhode Island Ave, then a ride back down the trail past NoMa).

    The search tries the stations nearest in a straight line (`STATION_CANDIDATES`), which there
    were two across the Anacostia and Rhode Island Ave; the ride's own line shows which others
    count. `lines`: the chosen trip's rides as routed, by leg. The others that make the same ride
    are looked at too. `ready` puts the live trains on the trips found and drops any at a closed
    station."""
    own = plan.mode == presets.BIKE_TRANSIT
    routed = {
        _ends(plan.legs[index]): [Point(*p) for p in line]
        for index, line in lines.items()
        if len(line) >= 2 and plan.legs[index].mode in (RIDE, SHARE)
    }
    options = list(plan.options)
    for number, option in enumerate(options):
        aboard = [i for i, leg in enumerate(option.legs) if leg.transit]
        if not aboard or option.hop or option.stops_at or option.parked_at is not None:
            continue
        first, last = aboard[0], aboard[-1]
        if option.legs[first].hop is None or option.legs[last].hop is None:
            continue
        on, off = option.legs[first].hop.path, option.legs[last].hop.path
        head, tail = option.key.split(">")[0], option.key.split(">")[-1]
        starts = [_End(on[0], list(option.legs[:first]), head)]
        ends = {off[-1]: _End(off[-1], list(option.legs[last + 1 :]), tail)}

        def ridden(legs: Iterable[Leg]) -> tuple[Leg, list[Point]] | None:
            found = [leg for leg in legs if leg.mode in (RIDE, SHARE) and _ends(leg) in routed]
            return (found[0], routed[_ends(found[0])]) if len(found) == 1 else None

        def boarding(stop: Stop) -> _End | None:
            if own:
                return _ride_to(schedule, start, stop, None, speed_kmh)
            return _share_to(schedule, stop, start, snapshot, party, bike)

        def leaving(stop: Stop) -> _End | None:
            if own:
                return _ride_from(schedule, end, stop, None, speed_kmh)
            return _share_from(schedule, stop, end, snapshot, party, bike)

        to, away = ridden(option.legs[:first]), ridden(option.legs[last + 1 :])
        if to is not None:
            passed = [s for s in on[1:-1] if schedule.stops[s].bike or not own]
            starts += _from_passed(schedule, *to, passed, boarding, leaving=False)
        if away is not None:
            passed = [s for s in off[1:-1] if schedule.stops[s].bike or not own]
            found = _from_passed(schedule, *away, passed, leaving, leaving=True)
            ends.update({e.stop: e for e in found})
        if len(starts) + len(ends) == 2:
            continue
        moment = option.moment or plan.moment
        day = _Day(schedule, moment, bike=own)
        day.max_wait_min = wait_cap_min(plan.bike_only_s) if own else day.max_wait_min
        same = [
            replace(alike, moment=option.moment)
            for o in _search(day, starts, ends, speed_kmh)
            if (alike := _changed_alike(o, option, moment)) is not None
        ]
        if not same:
            continue
        same = ready(replace(plan, options=same, chosen=0, moment=moment)).options
        best = min(same, key=rank_key, default=None)
        if best is not None and best.score_s <= option.score_s - PASSED_SAVES_S:
            options[number] = best
    if all(a is b for a, b in zip(options, plan.options, strict=True)):
        return plan
    # Two trips can come to the same one.
    options = list({o.key: o for o in sorted(options, key=rank_key, reverse=True)}.values())
    return replace(plan, options=in_order(options), chosen=0)


def _left_out(plan: Plan, missed: list[Missed]) -> Plan:
    """The plan without its chosen trip, whose departure is `missed`: the best left is chosen.
    A rider's own pick is then `asked` for and gone, as one no longer scheduled is."""
    options = list(plan.options)
    gone = options.pop(plan.chosen)
    return replace(
        plan,
        options=options,
        chosen=0,
        asked=gone.key if plan.picked else plan.asked,
        picked=False,
        missed=(*plan.missed, *(replace(m, picked=plan.picked) for m in missed)),
    )


def resorted(plan: Plan) -> Plan:
    """The options in `rank_key` order again, the same one chosen: the chosen trip's rides timed
    as routed can move it past another (Stephen, 2026-10-21: A listed first at 106 min above B at
    88 min, which was still an estimate)."""
    key = plan.option.key
    options = in_order(plan.options)
    return replace(
        plan, options=options, chosen=next(i for i, o in enumerate(options) if o.key == key)
    )


# The most router calls `drawn` makes for one trip's lines, each one's cap, and the time they may
# all take from when the trip is chosen: drawing changes only the walks' times (hunt 4, X4-1),
# so it never holds an answer long (review of #134: twelve 5 s calls could hold a ready answer for
# half a minute). A line that is a walk (`api._walked_line`) is walked from the same budget.
MAX_DRAW_CALLS = 6
DRAW_CALL_S = 1.5
DRAW_BUDGET_S = 4.0
_ON_FOOT = (WALK, TAKE)


def drawn(plan: Plan, services: Services, skip: Iterable[int] = ()) -> Plan:
    """The plan with its chosen trip's walks and rides, all but the route line's (the answer's
    own), routed for the map: a walk by Valhalla's pedestrian costing, a ride by the bike's, so
    each is drawn along the streets and paths. A walk is timed as walked too (hunt 4, X4-1: a
    walk across a channel was promised at its straight line's estimate), and the infrequent
    departures' waits worked out again from it (`_retimed`); a ride keeps its time. Where a
    walk so timed can no longer catch its departure, the trip goes as `with_rides` drops one,
    the best left chosen for the caller to plan (its key is another); a trip that is the only
    one (a trip with stops, joined) keeps its walked times and says plainly that the departure
    may be missed. A leg the router does not route (or one of a few yards) keeps its straight
    line and time. `skip` names legs (by index) already routed elsewhere: the later rides
    routed for their stress colours."""
    option = plan.option
    legs = list(option.legs)
    skipped = set(skip)
    changed = timed = False
    for index, leg in enumerate(legs):
        if index == option.ride or index in skipped:
            continue
        if leg.mode not in (*_ON_FOOT, RIDE, SHARE):
            continue
        # A routed ride has its shape already; a leg of a few yards has no route to draw.
        if len(leg.coordinates) != 2 or line_m(leg) < MIN_LINE_M:
            continue
        a, b = list(leg.coordinates[0]), list(leg.coordinates[-1])
        routed = services.walk(a, b) if leg.mode in _ON_FOOT else services.ride(a, b)
        if routed is None or len(routed.coordinates) < 2:
            continue
        # Joined to the leg's own ends (a stop's entrance, a dock), where the router snapped off.
        points = _joined(routed.coordinates, a, b)
        if leg.mode in _ON_FOOT:
            legs[index] = replace(leg, coordinates=points, turns=routed.turns)
            if routed.seconds != leg.seconds:
                legs[index] = replace(legs[index], seconds=routed.seconds)
                timed = True
        else:
            legs[index] = replace(leg, coordinates=points, turns=())
        changed = True
    if not changed:
        return plan
    missed: list[Missed] = []
    if timed:
        # The waits again from the walks as walked. Only the walks to and from the nearest
        # stations are walked in the search: a walk to a bus stop or a farther station, a
        # transfer, a dock's, or a later trip's with stops is first walked here, and those are
        # the infrequent departures' legs (hunt 4, X4-1 review: a 15 min walk to an 8:06 bus
        # from 8:00, said with no word).
        again, missed = _retimed(plan.when.minute, legs, option.key)
        if again is not None:
            legs = again
        elif len(plan.options) > 1 and not option.stops_at:
            # No departure seen can be caught now: the trip goes, never totalled as caught,
            # and the best left is chosen; the caller plans its line (`with_rides`).
            return _left_out(plan, missed)
        else:
            # The only trip (one of a trip with stops, joined): it stays, its walks as walked
            # and its waits as planned, and the departure that may be missed said plainly.
            _, missed = _retimed(plan.when.minute, legs, option.key, kept=True)
    options = list(plan.options)
    options[plan.chosen] = replace(option, legs=tuple(legs))
    return resorted(replace(plan, options=options, missed=(*plan.missed, *missed)))


def _retimed(
    minute: float, legs: list[Leg], trip: str = "", kept: bool = False
) -> tuple[list[Leg] | None, list[Missed]]:
    """The infrequent departures' waits again from when the rider now reaches each stop; one
    the rider would miss is said plainly and the next catchable one taken, with the one after
    it (the owner, 2026-10-12), each for `trip`, the trip's key. None when no departure seen can
    be caught; with `kept`, the trip is kept all the same (`drawn`, the only trip), and the note
    says so rather than that it is left out."""
    found: list[Missed] = []
    at = minute
    out = []
    for index, leg in enumerate(legs):
        if leg.depart is not None:
            # A change in the station takes TRANSFER_S, which is in the leg's own time.
            arrive = at + (TRANSFER_S / 60.0 if leg.change else 0.0)
            if leg.depart < arrive - 1e-6:
                missed = leg.depart
                catchable = [t for t in leg.later if t >= arrive - 1e-6]
                if leg.live and leg.every is not None and not catchable:
                    # A frequent service whose predictions run out before the rider gets there:
                    # its timetable's wait again, half the interval, never a trip left out.
                    own = leg.planned or leg
                    leg = replace(
                        leg,
                        vehicle=own.vehicle,
                        toward=own.toward,
                        lines=own.lines,
                        towards=own.towards,
                        planned=None,
                        depart=None,
                        after=None,
                        later=(),
                        later_by=(),
                        taken=None,
                        live=False,
                        wait_s=leg.every * 30.0,
                    )
                    out.append(leg)
                    at += leg.total_s / 60.0
                    continue
                if not catchable or catchable[0] - arrive > MAX_WAIT_MIN:
                    if kept:
                        found.append(
                            Missed(
                                t(
                                    "As walked, you may miss the {time} {source} ({vehicle}), and"
                                    " no later one leaves within the hour: leave earlier, or plan"
                                    " another way.",
                                    time=clock(missed, leg.service_day),
                                    source=leg._source_said(),
                                    vehicle=leg._vehicle_said(),
                                ),
                                trip,
                                index,
                                leg,
                            )
                        )
                        return None, found
                    found.append(
                        Missed(
                            t(
                                "You would miss the {time} {source} ({vehicle}) and no later one"
                                " leaves within the hour: that trip is left out.",
                                time=clock(missed, leg.service_day),
                                source=leg._source_said(),
                                vehicle=leg._vehicle_said(),
                            ),
                            trip,
                            index,
                            leg,
                            left_out=True,
                        )
                    )
                    return None, found
                found.append(Missed(None, trip, index, leg))
                leg = leg.taking(catchable[0])
            leg = replace(leg, wait_s=max(0.0, (leg.depart - arrive) * 60.0))
        out.append(leg)
        at += leg.total_s / 60.0
    return out, found


# Less time than this to spare for an infrequent departure is "cutting it close" (the owner,
# 2026-10-12): Go shows a countdown to it.
CLOSE_S = 300.0


def _local(moment: Moment, minute: float, zone: ZoneInfo = ZONE) -> str:
    """A service-day minute as a local ISO time in `zone`, for the page's clock (real elapsed
    time from the service day's GTFS zero, so right across a daylight-saving change)."""
    at = day_zero(moment.service_day) + timedelta(minutes=minute)
    return at.astimezone(zone).isoformat(timespec="seconds")


def departure(plan: Plan) -> dict | None:
    """The chosen trip's first infrequent departure: when it leaves and from where, when the
    rider gets there, the time to spare and the one after it, as Go shows it. A frequent
    service timed live (a train every few minutes) is not one: it never shows a countdown."""
    legs = plan.legs
    for index, leg in enumerate(legs):
        if not leg.transit or leg.depart is None or (leg.live and leg.every is not None):
            continue
        reach = plan.when.minute + _total(legs[:index]) / 60.0
        if leg.change:
            reach += TRANSFER_S / 60.0  # as the step says it (`Leg.arrive`)
        zone = leg.zone
        return {
            "step": index,
            "system": leg.system,
            "vehicle": leg.vehicle,
            "board_at": leg.board_at,
            "departs": clock(leg.depart, plan.when.service_day, zone),
            "departs_at": _local(plan.when, leg.depart, zone),
            "arrive_at": _local(plan.when, reach, zone),
            "next": None if leg.after is None else clock(leg.after, plan.when.service_day, zone),
            "next_at": None if leg.after is None else _local(plan.when, leg.after, zone),
            "next_line": leg.after_line,
            "spare_s": round(leg.wait_s),
            "close": leg.wait_s < CLOSE_S,
            "planned_at": _local(plan.when, plan.when.minute, zones.here()),
            "point": _pt(leg.coordinates[0]) if leg.coordinates else None,
            "source": leg.source,
            "label": (
                f"{leg.system} {clock(leg.depart, plan.when.service_day, zone)} {leg.source}"
                f" · {round(leg.wait_s / 60)} min spare"
            ),
        }
    return None


def label(option: Option, mode: str) -> str:
    """The option in a few words: how it starts, its transit legs, how it ends."""
    if option.direct:
        if mode == presets.BIKE_TRANSIT:
            return t("Ride the whole way")
        return t("Bikeshare the whole way")
    if option.walk:
        return t("Walk the whole way")
    walk = t("walk")
    ends = {RIDE: t("ride"), TAKE: t("bikeshare"), SHARE: t("bikeshare"), WALK: walk}
    parts = [ends.get(option.legs[0].mode, walk)]
    for leg in option.legs:
        if not leg.transit:
            continue
        lines = " or ".join(leg.planned_lines)
        routes = lines.replace(" or ", t(" or "))
        if leg.mode == BUS:
            parts.append(t("bus {routes} to {place}", routes=routes, place=leg.to))
        elif lines.lower() in leg.system.lower():
            parts.append(t("{system} to {place}", system=leg.system, place=leg.to))
        else:
            parts.append(
                t("{system} to {place} ({routes})", system=leg.system, place=leg.to, routes=routes)
            )
    parts.append(_ending(option, ends, walk))
    words = ", ".join(parts)
    return words[0].upper() + words[1:]


def _ending(option: Option, ends: dict, walk: str) -> str:
    """How the option ends, for its label: a ride (own bike or share bike) after its last
    transit leg names the ending, else the last leg's own mode. A share ride always ends with
    the walk on from the dock (`_share_legs`), so its last leg alone read "walk" for a trip
    that ends on a bikeshare bike (routing hunt 4, X4-5)."""
    last_transit = max((i for i, leg in enumerate(option.legs) if leg.transit), default=-1)
    after = [leg.mode for leg in option.legs[last_transit + 1 :]]
    for mode in (SHARE, RIDE):
        if mode in after:
            return ends[mode]
    return ends.get(option.legs[-1].mode, walk)


# The compact legs' kinds (`option_legs`): a walk, your own bike, a bikeshare bike, or transit.
_LEG_KIND = {WALK: WALK, TAKE: WALK, RIDE: RIDE, SHARE: SHARE}


def option_legs(option: Option) -> list[dict]:
    """The option's legs, compactly, for its row ("🚶 4 min · 🚲 12 min · 🔴 18 min"; the
    page draws the marks, frontend/src/lib/transitMarks.ts): one entry per walk, ride or
    transit leg in order, with its minutes. Walking into and out of a station counts with the
    walk or ride beside it, two walks or rides in a row are one, and a transit leg's minutes
    include its wait, so the legs add up to about the option's total. Parking your own bike and
    the way in after it (`Leg.parks`) are time on foot, a walk of their own."""
    out: list[dict] = []
    carry = 0.0  # a station's way out, held for the walk or ride after it
    for leg in option.legs:
        if leg.mode in (ENTER, EXIT) and not leg.parks:
            if leg.mode == ENTER and out and out[-1]["mode"] in _LEG_KIND.values():
                out[-1]["seconds"] += leg.seconds
            else:
                carry += leg.seconds
            continue
        if leg.transit:
            entry = {
                "mode": leg.mode,
                "system": leg.system or None,
                "lines": list(leg.planned_lines),
                "seconds": leg.total_s,
            }
        else:
            kind = WALK if leg.parks else _LEG_KIND[leg.mode]
            entry = {"mode": kind, "system": None, "lines": [], "seconds": leg.step_s + carry}
            carry = 0.0
        if out and not leg.transit and out[-1]["mode"] == entry["mode"]:
            out[-1]["seconds"] += entry["seconds"]
            continue
        out.append(entry)
    if carry and out:
        out[-1]["seconds"] += carry
    for entry in out:
        entry["minutes"] = minutes(entry.pop("seconds"))
    return out


def holiday_words(
    option: Option, schedule: Schedule | None, service_day: date | None = None
) -> str:
    """The holiday note, true to the systems the option uses: Metro on its typical timetable
    runs its Sunday one (the typical file's `holiday` day type), or the weekday one WMATA's
    live trains showed running on `service_day` (`Schedule.metro_day`), the others
    their own."""
    typical = {s.name for s in schedule.systems if s.typical} if schedule is not None else set()
    used = {leg.system for leg in option.legs if leg.transit}
    if not used & typical:
        return t("Holiday: each system on its holiday timetable.")
    kind = _typical_doc()["holiday"]
    said = schedule.metro_day if schedule is not None else None
    if said is not None and said[0] == service_day and said[1] != kind:
        return t("Holiday, but live trains show Metro on its weekday timetable.")
    day = {"sunday": t("Sunday"), "saturday": t("Saturday")}.get(kind, kind.capitalize())
    if used <= typical:
        return t("Holiday: Metro on its {day} timetable.", day=day)
    return t("Holiday: Metro on its {day} timetable, the others on their holiday ones.", day=day)


@lru_cache(maxsize=4)
def ebike_rules(path: Path = SYSTEMS_PATH) -> dict[str, str]:
    """What each agency's own page says keeps an e-bike off or limits it (systems.json
    `bike.ebike`, with its source), by system id: only where it says so. Read from the committed
    file, not the built schedule, so a rule is said without a rebuild."""
    return {
        system["id"]: system["bike"]["ebike"]["rule"]
        for system in json.loads(path.read_text())["systems"]
        if system["bike"].get("ebike")
    }


def ebike_notes(plan: Plan, schedule: Schedule | None) -> list[str]:
    """An e-bike taken aboard a system that bans or limits them: one short line each. The trip
    stays (the owner, of bans on bikes: "not to outright remove things with the bike ban ... but
    should be flagged")."""
    if schedule is None:
        return []
    rules = ebike_rules()
    said = {s.name: rules[s.id] for s in schedule.systems if s.id in rules}
    aboard = dict.fromkeys(leg.system for leg in plan.legs if leg.transit and leg.bike)
    return [f"{name}: {t(said[name])}" for name in aboard if name in said]


def _same_line(a: Leg, b: Leg) -> bool:
    return a.system == b.system and (a.vehicle == b.vehicle or not set(a.lines).isdisjoint(b.lines))


def _left_out_said(plan: Plan, m: Missed) -> str | None:
    """Why a trip was left out (`Missed.left_out`), so why its line is not offered: not said where
    a trip offered takes that line (the try-out of v0.50.0: "You would miss the 6:53 am" beside
    the trip on the 6:53). The rider's own pick is always answered for."""
    offered = [leg for option in plan.options for leg in option.legs if leg.transit]
    if m.judged or not any(_same_line(leg, m.leg) for leg in offered):
        return m.text
    return t("You would miss that trip: the best one left is shown.") if m.picked else None


def _missed_said(plan: Plan) -> list[str]:
    """The missed departures (`Missed`) to say with the trip shown. One a trip was moved off is
    said only of that trip, while it still leaves later than that, with the time it leaves now
    (live times can move it); of two on one step, the last."""
    legs = plan.legs
    said: dict[tuple[str, int], str | None] = {}
    for number, m in enumerate(plan.missed):
        if m.left_out:
            said["other", number] = _left_out_said(plan, m)
            continue
        leg = legs[m.index] if m.trip == plan.option.key else None
        if leg is None or leg.depart is None:
            continue
        if m.text is not None:
            said["other", number] = m.text if leg.depart == m.leg.depart else None
        elif math.floor(leg.depart) > math.floor(m.leg.depart):
            said["moved", m.index] = t(
                "You would miss the {time} {source} ({vehicle}): planned on the {next}"
                " {next_source} instead.",
                time=m.leg._clock_said(m.leg.depart),
                source=m.leg._source_said(),
                vehicle=m.leg._vehicle_said(),
                next=leg._clock_said(leg.depart),
                next_source=leg._source_said(),
            )
    return list(dict.fromkeys(text for text in said.values() if text))


def _rule_said(name: str, rule: str) -> str:
    """A system's bike rule beside a trip; one that starts "None" is of the agency's bikes page."""
    rule = f"no bikes{rule[4:]}" if rule.startswith("None ") else f"{rule[0].lower()}{rule[1:]}"
    return f"{name}: {rule}"


def rules_to_heed(schedule: Schedule | None, moment: Moment) -> set[str]:
    """The systems whose bike rule is shown with the trip, not folded with the steps
    (docs/RELEASING.md, "Text on cards"): one with a ban on that day, for a later train may bar the
    bike, and the Tide's "Walk your bike on". Racks and elevators stay folded."""
    days = {moment.service_day, moment.date}
    return {
        s.name
        for s in (schedule.systems if schedule is not None else ())
        if s.rule.startswith("Walk your bike") or any(ban.on(d) for ban in s.bans for d in days)
    }


def _notes(plan: Plan, rules: dict[str, str], later: bool = False) -> list[str]:
    legs = plan.legs
    notes = [*plan.notes, *_missed_said(plan)]
    if plan.asked is not None and not any(m.picked for m in plan.missed):
        notes.insert(0, t("The trip chosen is no longer scheduled: the quickest is shown."))
    for leg in legs:
        rule = rules.get(leg.system)
        if leg.transit and leg.bike and rule:
            said = _rule_said(leg.system, rule)
            if said not in notes:
                notes.append(said)
    # A bike taken at the far end is counted now, not when the rider gets there (TB-9); on a trip
    # that leaves `later`, so is the first one.
    ridden = later
    for leg in legs:
        ridden = ridden or leg.transit
        if ridden and leg.mode == TAKE and leg.to:
            said = far_dock_words(leg.to)
            if said not in notes:
                notes.append(said)
    if any(leg.transit and leg.live for leg in legs):
        notes.append(LIVE_WORDS)
    if any(leg.transit for leg in legs):
        notes.append(SCHEDULED_WORDS)
    return notes


def parked_for_metro_ban(option: Option, day: date | None) -> bool:
    """Whether a trip parks the bike because of Metro's ban on the blackout date `day`."""
    return day is not None and any(leg.no_bike and leg.system == METRO_NAME for leg in option.legs)


def parked_words(option: Option, blackout: date | None = None) -> str | None:
    """The flag on a trip that parks the rider's own bike, in one short sentence; else None.
    `blackout`: the plan's blackout date, said in it where it is why."""
    place = option.parked_at
    if place is None:
        return None
    if blackout is not None and parked_for_metro_ban(option, blackout):
        return blackout_parked_words(blackout, place)
    at = next(i for i, leg in enumerate(option.legs) if leg.parks)
    first = next(leg for leg in option.legs[at:] if leg.transit)
    if not first.no_bike:
        return t("No bikes on part of this trip: park yours at {place}.", place=place)
    if first.mode == BUS:
        return t("No bikes on this bus: park yours at {place}.", place=place)
    if first.mode == FERRY:
        return t("No bikes on this ferry: park yours at {place}.", place=place)
    return t("No bikes on this train: park yours at {place}.", place=place)


def far_dock_words(dock: str) -> str:
    return t("Bikes at {dock} are counted now; check on arrival.", dock=dock)


# A line's service note (`_idle`), always English: "VRE Manassas Line: no service at this time."
_IDLE_NOTE = re.compile(r": no (?:weekend |holiday )?service\b")
# Its trains run with no bike aboard: of the trip only where it takes that line.
_NO_BIKES_NOTE = re.compile(r"^(.+): no bikes on board at this time\.$")


def note_kind(
    note: str, plan: Plan, rules: dict[str, str], heed: Collection[str] = frozenset()
) -> str:
    """What a note is about, so the app need not read its sentence: `idle` a line not running, or
    one that bars bikes and that the trip does not take,
    `rule` a system's bike rule (`warning` for one in `heed`, `rules_to_heed`), `dock` a dock
    counted now, `times` where the times are from (the app says these four elsewhere, or out of
    the way); else `warning`, always shown."""
    if note in (LIVE_WORDS, SCHEDULED_WORDS):
        return "times"
    if _IDLE_NOTE.search(note):
        return "idle"
    no_bikes = _NO_BIKES_NOTE.match(note)
    if no_bikes:
        line = no_bikes[1].lower()
        used = (name.lower() for leg in plan.legs if leg.transit for name in leg.lines)
        return "warning" if any(line.endswith(name) for name in used) else "idle"
    if any(leg.mode == TAKE and leg.to and note == far_dock_words(leg.to) for leg in plan.legs):
        return "dock"
    system = next((name for name, r in rules.items() if r and note == _rule_said(name, r)), None)
    if system is not None:
        return "warning" if system in heed else "rule"
    return "warning"


def block(
    plan: Plan, schedule: Schedule | None = None, later: bool = False, assist: bool = False
) -> dict:
    """The route answer's `transit` object: the options, and the chosen one's steps, total
    and comparison with riding the whole way. `later`: the trip leaves later than now. `assist`:
    the rider's own bike is an e-bike (`ebike_notes`)."""
    option = plan.option
    total = option.total_s
    rules = {s.name: s.rule for s in schedule.systems} if schedule is not None else {}
    heed = rules_to_heed(schedule, plan.when)
    notes = _notes(plan, rules, later)
    if assist:
        notes = ebike_notes(plan, schedule) + notes
    # Own Bike + 🚆🚌 on a blackout date: no option takes a bike on Metro, and it is said, in the
    # trip's own flag where it parks the bike for it (`parked_words`).
    blackout = blackout_day(plan.moment) if plan.mode == presets.BIKE_TRANSIT else None
    if parked_for_metro_ban(option, blackout):
        notes = [note for note in notes if note != blackout_words(blackout)]
    # The bikeshare systems this trip rides, each ride's own (a train between two cities can use
    # both's): their credit, and what to know where we have no counts of them.
    read = {system.id: system for system in plan.shared}
    ridden = (
        micromobility.routing_for(leg.coordinates[-1], plan.when.service_day).system
        for leg in option.legs
        if leg.mode == SHARE and leg.coordinates
    )
    shared = dict.fromkeys(read.get(system.id, system) for system in ridden)
    notes = notes + [bikeshare.no_counts_said(system) for system in shared if not system.counts]
    steps = []
    last_index = len(option.legs) - 1
    for index, leg in enumerate(option.legs):
        steps.append(
            {
                "mode": leg.mode,
                "text": leg.words(last=index == last_index),
                "seconds": round(leg.step_s),
                "wait_s": round(leg.wait_s),
                "to": leg.to,
                "lines": list(leg.lines),
                # The line of the departure taken, where the step has one of its own.
                "line": leg.taken,
                "system": leg.system or None,
                "departs": None if leg.depart is None else leg.clock(leg.depart),
                "every_min": None if leg.every is None else max(1, round(leg.every)),
                # Where a transit step's times are from: "scheduled", or "live" where WMATA's
                # predictions time its departure (core.transit_live).
                "source": leg.source if leg.transit else None,
                "first_train": None if leg.first is None else leg.clock(leg.first),
                "with_bike": leg.bike,
                "elevator": leg.mode in (ENTER, EXIT) and leg.bike and leg.elevator,
                "bike": leg.share_bike if leg.mode == TAKE else None,
                "counted_now": leg.mode == TAKE and far_dock_words(leg.to or "") in notes,
                "parks_bike": leg.parks,
                # The route's own line is this step's: the map draws the rest from here.
                "route_line": index == option.ride,
                "coordinates": [_pt(p) for p in leg.coordinates] if index != option.ride else [],
                # Stop by stop and turn by turn (2026-11-02): a transit step's stops, boarding
                # and alighting included, with the seconds after leaving the first, and the way
                # it runs; a walk's turns where it was routed.
                "stops": [
                    {"name": name, "point": _pt(point), "after_s": round(after)}
                    for name, point, after in leg.stops
                ]
                if leg.transit and leg.stops
                else None,
                "toward": leg.toward if leg.transit else None,
                "towards": [{"line": line, "toward": end} for line, end in leg.towards]
                if leg.transit and leg.towards
                else None,
                "turns": list(leg.turns) if leg.turns else None,
            }
        )
    total_min = minutes(total)
    live_times = any(leg.transit and leg.live for leg in option.legs)
    share = plan.mode == presets.BIKESHARE_TRANSIT
    whole = t("Riding a bikeshare bike") if share else t("Riding")
    if option.direct and share:
        summary = t("About {m} min door to door, by bikeshare.", m=total_min)
    elif option.direct:
        summary = t("About {m} min door to door, riding the whole way.", m=total_min)
    elif option.walk:
        summary = t("About {m} min door to door, walking.", m=total_min)
    elif live_times:
        summary = t("About {m} min door to door, with live departures.", m=total_min)
    else:
        summary = t("About {m} min door to door, scheduled.", m=total_min)
    used = list(dict.fromkeys(leg.system for leg in option.legs if leg.transit))
    out = {
        "mode": plan.mode,
        "key": option.key,
        # The trip asked for (`transit_option`) is in none of the options: the best is chosen
        # (`choose`), and a ride checking its trip changes to it (frontend lib/tripCheck.ts).
        "asked_gone": plan.asked is not None,
        # A trip with stops (Stephen, 2026-11-03: each stop starts a new trip): where each trip
        # after a stop begins, by step; ridden one trip at a time. Empty: no stops.
        "stop_steps": list(option.stops_at),
        "direct": option.direct,
        "total_s": round(total),
        "minutes": total_min,
        "summary": summary,
        "bike_only_s": None if plan.bike_only_s is None else round(plan.bike_only_s),
        "comparison": None,
        "riding_quicker": False,
        "note_kinds": [note_kind(n, plan, rules, heed) for n in notes],
        "options": [
            {
                "key": o.key,
                "label": label(o, plan.mode),
                "total_s": round(o.total_s),
                "minutes": minutes(o.total_s),
                "direct": o.direct,
                "walk": o.walk,
                "hop": o.hop,
                "chosen": index == plan.chosen,
                "busy_m": None if o.busy_m is None else round(o.busy_m),
                "ride_m": round(sum(line_length(g) for g in o.legs if g.mode in (RIDE, SHARE))),
                "elevator_out": any(leg.elevator_out for leg in o.legs),
                "parked_at": o.parked_at,
                "parked_note": parked_words(o, blackout),
                "legs": option_legs(o),
            }
            for index, o in enumerate(plan.options)
        ],
        "steps": steps,
        "notes": notes,
        "day_type": plan.when.day_type,
        "band": None,
        "holiday": plan.when.holiday,
        "bike_blackout": blackout is not None,
        "scheduled": option.scheduled,
        # A departure on the chosen trip is WMATA's prediction (its step says "live").
        "live_times": live_times,
        "credits": [
            *(plan.credits[name] for name in used if plan.credits.get(name)),
            *dict.fromkeys(system.credit for system in shared),
        ],
        "departure": departure(plan),
    }
    band = band_index(plan.when.minute)
    if band is not None:
        out["band"] = BANDS[band][2]
    if plan.when.holiday and option.scheduled:
        out["notes"].append(holiday_words(option, schedule, plan.when.service_day))
        out["note_kinds"].append("warning")
    transit = [o for o in plan.options if o.scheduled]
    if option.direct and transit:
        best = min(o.total_s for o in transit)
        best_min = minutes(best)
        out["riding_quicker"] = total <= best
        if total <= best:
            out["comparison"] = t(
                "{how} the whole way is quickest: the quickest transit trip is about {m} min.",
                how=whole,
                m=best_min,
            )
        else:
            out["comparison"] = t(
                "{how} the whole way: about {m} min. Transit could save about {saved} min.",
                how=whole,
                m=total_min,
                saved=max(1, total_min - best_min),
            )
    elif option.scheduled and plan.bike_only_s is not None:
        bike_min = minutes(plan.bike_only_s)
        if plan.bike_only_s <= total:
            out["riding_quicker"] = True
            out["comparison"] = t(
                "{how} the whole way is quicker: about {m} min, against about {transit} min with"
                " transit.",
                how=whole,
                m=bike_min,
                transit=total_min,
            )
        else:
            out["comparison"] = t(
                "{how} the whole way: about {m} min. Transit saves about {saved} min.",
                how=whole,
                m=bike_min,
                saved=max(1, bike_min - total_min),
            )
    return out


# --- The map's transit layer (the owner, 2026-12-18) ---------------------------------------
#
# "Do all the busses too for the transit layer", and rail "if they allow bikes and have reasonable
# headways": every stop of the installed schedule, for the map's station layer (GET
# /api/transit/stops). One a bike may not board at is shown too, said so (the owner, 2026-12-18:
# "there's options that don't require bikes, like walk plus transit"; park the bike and ride). Metro
# is left out: the map draws its stations from the committed files (frontend/src/rail-data), as it
# does MARC's Penn Line, whose stations the map leaves out of these itself. A rail station's
# platforms are one point; a bus stop's poles of one name at one curb are one too. Rail from mid
# zoom, bus stops only close in, and never more than `MAP_STOPS_MAX` in one answer.

MAP_LEFT_OUT = frozenset({METRO_SYSTEM})
MAP_RAIL_MIN_ZOOM = 10
MAP_BUS_MIN_ZOOM = 15
MAP_RAIL_SPAN_DEG = 6.0  # the widest box asked for at rail zooms, each way
MAP_BUS_SPAN_DEG = 0.3  # and at bus zooms
MAP_STOPS_MAX = 2000
MAP_BUS_SAME_M = 20.0
# A line whose stops are this close, half of them or more, stops at the street as a bus does: the
# map holds its own stops back as it does bus stops (the owner, 2026-12-27: "Reduce the zoom that
# the trolley stops are shown at in Philly"). Measured on the feeds of 2026-12: SEPTA's trolley
# lines are 160-380 m, the next closest line, Pittsburgh's Red, 504. The cut is our default.
STREET_GAP_M = 450.0
STREET_LINE_STOPS = 4  # an incline's two ends are close too, and are stations


# A stop's bike word on the map: a bike boards; none does (the agency's rule, or a station its
# rule leaves out); or its bus agency states no rule (`System.unclear`).
BIKE_YES = "yes"
BIKE_NO = "no"
BIKE_UNCLEAR = "unclear"


@dataclass(frozen=True)
class MapStop:
    system: str  # the system's name: "PRT Light Rail", "Ride On"
    name: str
    point: tuple[float, float]
    bus: bool
    bike: str = BIKE_YES
    # The lines' colours at a rail station, in the system's order of its lines (`System.colors`):
    # its diamond on the map and its card's chips. Empty for a bus stop or a line with none.
    colors: tuple[str, ...] = ()
    # A commuter bus stop: only peak-only patterns (`_peak_only`) serve it, or its system is
    # systems.json `commuter`. The map shows it only fully zoomed in, in its own colour (the
    # owner, 2026-12-23: "Only show the commuter bus at full zoom, as they are way less
    # frequent"). Never a rail station.
    commuter: bool = False
    # The system's bike rule in words, where it bars bikes at some hours or days (`System.bans`).
    rule: str = ""
    # A ferry dock: shown from the rail stations' zooms with a mark of its own. No track is drawn.
    ferry: bool = False
    # A rail stop only lines with stops at the street serve (`STREET_GAP_M`).
    street: bool = False


def map_bike(system: System, stop: Stop) -> str:
    """Whether a bike boards at `stop` by its system's rule (`MapStop.bike`). `trip` and
    `offpeak` take one on some trips, so yes; the card's times are the stop's own."""
    if system.vehicle == "none" or not stop.bike:
        return BIKE_NO
    return BIKE_UNCLEAR if system.unclear else BIKE_YES


@lru_cache(maxsize=1)
def _commuter_systems(path: Path = SYSTEMS_PATH) -> frozenset[str]:
    """The bus systems systems.json marks `commuter` (MTA's Commuter Bus), by id: read from the
    committed file, so a schedule built before the flag needs no rebuild."""
    return frozenset(s["id"] for s in json.loads(path.read_text())["systems"] if s.get("commuter"))


def _peak_only(pattern: Pattern) -> bool:
    """A pattern that runs at rush hour and never at midday: commuter service. An owl or an
    evening-only pattern is not."""
    return pattern.runs[2] is None and any(pattern.runs[i] is not None for i in RUSH_BANDS)


class _MapMarks:
    """The stops the layer shows, found from every stop, then every pattern, in order: a station's
    platforms are one, and a bus stop's poles."""

    def __init__(self, systems: list[System]) -> None:
        self._systems = systems
        # Each stop's the one shown for it, itself or one before it; -1: none (`MAP_LEFT_OUT`).
        self._shown_by = array("i")
        # Whether a pattern serves it at midday, or off the rush: a bus stop none of whose poles
        # has one is a commuter stop.
        self._all_day = bytearray()
        # The lines through each stop of a rail system that has colors, by name.
        self._routes: dict[int, set[str]] = {}
        # Each rail stop's place and lines, and each line's meters between stops, by the two.
        self._points: dict[int, tuple[float, float]] = {}
        self._lines: dict[int, set[tuple[int, str]]] = {}
        self._gaps: dict[tuple[int, str], dict[tuple[int, int], float]] = {}
        # The stops shown, by system and name.
        self._named: dict[tuple[int, str], list[Stop]] = {}

    def next_system(self) -> None:
        """No more stops of the systems before: where a schedule is read by system, what is held
        of theirs can go."""
        self._named.clear()

    def stop(self, stop: Stop) -> None:
        shown = -1
        if self._systems[stop.system].id not in MAP_LEFT_OUT:
            same = self._named.setdefault((stop.system, stop.name), [])
            reach = PLATFORM_M if stop.rail else MAP_BUS_SAME_M
            near = (s for s in same if _distance(s.point, stop.point) <= reach)
            shown = next(near, stop).index
            if shown == stop.index:
                same.append(stop)
        if stop.rail:
            self._points[stop.index] = stop.point
        self._shown_by.append(shown)
        self._all_day.append(0)

    def pattern(self, pattern: Pattern) -> None:
        system = self._systems[pattern.system]
        if system.colors and system.mode != BUS:
            for i in pattern.stops:
                self._routes.setdefault(i, set()).add(pattern.route)
        if system.mode not in (BUS, FERRY):
            line = (pattern.system, pattern.route)
            gaps = self._gaps.setdefault(line, {})
            for i in pattern.stops:
                self._lines.setdefault(i, set()).add(line)
            for a, b in pairwise(pattern.stops):
                if (a, b) not in gaps:
                    gaps[a, b] = _distance(self._points[a], self._points[b])
        if not _peak_only(pattern):
            for i in pattern.stops:
                self._all_day[i] = 1

    def _street(self, line: tuple[int, str]) -> bool:
        gaps = self._gaps[line]
        stops = {i for pair in gaps for i in pair}
        return len(stops) >= STREET_LINE_STOPS and median(gaps.values()) < STREET_GAP_M

    def done(self) -> tuple[list[tuple[int, bool, bool]], dict[int, tuple[str, ...]]]:
        """Each stop shown, whether only peak-only patterns serve it, and whether only lines with
        stops at the street do; and by stop shown, the names of its lines."""
        lines: dict[int, set[str]] = {}
        street = {line for line in self._gaps if self._street(line)}
        served = {self._shown_by[i] for i in self._lines}
        station = {self._shown_by[i] for i, found in self._lines.items() if found - street}
        for i, shown in enumerate(self._shown_by):
            if shown >= 0:
                self._all_day[shown] |= self._all_day[i]
                if i in self._routes:
                    lines.setdefault(shown, set()).update(self._routes[i])
        return (
            [
                (i, not self._all_day[i], i in served and i not in station)
                for i, shown in enumerate(self._shown_by)
                if shown == i
            ],
            {i: tuple(sorted(found)) for i, found in lines.items()},
        )


def _map_stop(
    schedule: Schedule, stop: Stop, lines: Iterable[str] | None, peak: bool, street: bool
) -> MapStop:
    system = schedule.systems[stop.system]
    return MapStop(
        system.name,
        stop.name,
        stop.point,
        not stop.rail,
        map_bike(system, stop),
        tuple(dict.fromkeys(c for name, c in system.colors if name in (lines or ()))),
        not stop.rail and (peak or system.id in _commuter_systems()),
        rule=system.rule if system.bans else "",
        ferry=system.mode == FERRY,
        street=street,
    )


_map_stops: dict[int, tuple[Schedule, tuple[MapStop, ...]]] = {}
# The installed schedule and a trimmed one, say; emptied when the file is read again (`_read`).
MAP_STOPS_KEPT = 2


def _all_map_stops(schedule: Schedule) -> tuple[MapStop, ...]:
    """Every stop the layer can show, rail first; kept for the schedule (it is cached too)."""
    cached = _map_stops.get(id(schedule))
    if cached is not None and cached[0] is schedule:
        return cached[1]
    marks = _MapMarks(schedule.systems)
    for stop in schedule.stops:
        marks.stop(stop)
    for pattern in schedule.patterns:
        marks.pattern(pattern)
    shown, lines = marks.done()
    found = [_map_stop(schedule, schedule.stops[i], lines.get(i), *how) for i, *how in shown]
    out = tuple(sorted(found, key=lambda s: s.bus))
    while len(_map_stops) >= MAP_STOPS_KEPT:
        del _map_stops[next(iter(_map_stops))]
    _map_stops[id(schedule)] = (schedule, out)
    return out


def map_stops(schedule: Schedule, box, zoom: float) -> tuple[list[MapStop], bool]:
    """The stops inside `box` (west, south, east, north) at `zoom`: rail stations and docks from
    `MAP_RAIL_MIN_ZOOM`, bus stops too from `MAP_BUS_MIN_ZOOM`; and whether `MAP_STOPS_MAX` cut
    the list (rail kept first)."""
    if zoom < MAP_RAIL_MIN_ZOOM:
        return [], False
    return stops_in(schedule, box, zoom >= MAP_BUS_MIN_ZOOM, MAP_STOPS_MAX)


def stops_in(
    schedule: Schedule, box, bus: bool = True, most: int | None = None
) -> tuple[list[MapStop], bool]:
    """The stops the map can show inside `box`, rail first, at most `most` (None: all); and whether
    that cut the list."""
    if schedule.packed is not None:
        return _packed_map_stops(schedule, box, bus, most)
    west, south, east, north = box
    found = [
        s
        for s in _all_map_stops(schedule)
        if (bus or not s.bus) and west <= s.point[0] <= east and south <= s.point[1] <= north
    ]
    return found[:most], most is not None and len(found) > most


def _packed_map_stops(
    schedule: Schedule, box, bus: bool, most: int | None
) -> tuple[list[MapStop], bool]:
    """`map_stops` by the pack's marks, without reading a stop outside the box. The stops after the
    packed ones are Metro's typical timetable's, which the layer leaves out."""
    view = schedule.packed

    def shown(rows, rail: bool) -> list[tuple[int, int]]:
        return sorted(
            (i, marks)
            for i, marks, _point in rows
            if marks & transit_pack.ON_MAP and bool(marks & transit_pack.RAIL) == rail
        )

    found = shown(view.rail(box), True)
    if bus:
        found += shown(view.within(box), False)
    return [
        _map_stop(
            schedule,
            schedule.stops[i],
            view.head("lines", i),
            bool(marks & transit_pack.PEAK),
            bool(marks & transit_pack.STREET),
        )
        for i, marks in found[:most]
    ], most is not None and len(found) > most
