"""The bikeshare plan: walk to a dock, ride dock to dock, walk to the destination.

FOLLOWUP-BIKESHARE (OWNER-DECISIONS 243-245, 299, 300, 301, 466, 466a). Nothing here is
saved and nothing is tied to a visitor: the plan reads the operator's live feeds
through `core.gbfs` (one copy for the deployment, about 60 s old at most; no history
is kept) and the routers, and answers.

Nearest stations (466, 466a): `nearby_stations` lists three stations near a point
that are at least 3/4 full (to pick a bike up) or at most 1/4 full (to return one),
from the live feed alone. The rider chooses, and a chosen station is passed to `plan`
(`pickup_station`, `dropoff_station`) to be used for that end of the ride. A station
that has not reported for 30 minutes is unavailable everywhere here.

Stations on your way first (the owner, 2026-10-11: "we should prioritize the stations
that would be in the direction of the route"). One rule, used by the station lists,
the plan's choice of docks and its route options: a station costs **its walk plus
the extra riding it adds**. The extra riding is how much farther the station is
from the other end of the trip than the rider's own point is, and never less than
nothing (`extra_riding_m`):

- picking up near the start, a station behind the rider (farther from the
  destination than the start is) adds that much riding; one toward the
  destination adds none;
- returning near the destination, a station past it (farther from the start than
  the destination is) adds that much riding; one on the way in adds none.

So a station on your way is ranked by its walk alone, and one behind you as if it
were its walk plus the extra ride farther away: a dock 100 m behind ranks with one
200 m ahead. Straight lines throughout, so the rule can be checked with a ruler.
A station that adds under `ON_THE_WAY_M` (165 ft (50 m)) is said to be "on your
way"; any other says how much riding it adds. Without the other end (only a start
placed) the list is by distance alone, as before.

The plan
--------
1. Docks that can start the ride: those whose status says the chosen bike type
   is there (a classic is `num_bikes_available - num_ebikes_available`; an
   e-bike is `num_ebikes_available`) and that are renting. For an E-bike, free-
   floating e-bikes near the start count as starts too (245).
2. Docks that can end it: returning, with a free slot.
3. The few best of each by the direction rule above (walk plus extra riding,
   straight lines) are walked for real (Valhalla pedestrian costing on the
   standard graph), and the quickest pair is chosen: the real walks plus the
   ride estimated by the straight line and a detour factor at the bike's pace
   (ties by the walks plus extra riding). The direction rule picks which docks
   are walked; the time picks among them, because it also counts how much a
   dock ahead shortens the ride, which the rule (never below zero) does not:
   picking the pair by the rule alone made about a quarter of simulated
   trips slower (the worst by over 3 minutes) for almost no gain in docks on
   the way (review of PR #94, 2026-10-11). A dock behind still lengthens
   the ride, so the time counts it against. Of the pairs within a minute of the
   quickest, the one with more bikes and slots to spare is used (`best_pair`).
   Only the winner is routed as a ride (`routing.plan`, so the leg has the
   stress order, the presets' hills and everything else a ride has).
   `core.transit` picks the docks of its share-bike rides the same way, with
   every walk estimated (`docks_between`).
   The answer's `options` are the plan's own pair, then the quickest others, up
   to `OPTION_COUNT`.
   Every dock is of one system, the one local to the start (`core.micromobility.routing_for`).
4. Fallback: a nearer dock that has no such bike, or no free slot, is passed
   over with a note. With no availability feed every dock counts and the
   notes say availability is unknown. A system whose counts we have not (Richmond's RVA Bike
   Share) plans the same way, always, and its note says to press Dock not working.
5. E-bike endings (244): the plan ends at a dock, and also offers ending at the
   destination outside a dock (`outside_offer`) where the system's own rules allow it
   (`System.outside_docks`, true of one system so far, whose e-bikes may be locked to a
   public bike rack in its service area), a dock is within `OUTSIDE_NEAR_DOCK_M` of the
   destination, and it is in no known no-parking zone (`core.no_parking`, DC's, and the
   operator's own where its feed has them). The dock is the default; the other ending is
   the last of the plan's `options`. The out-of-dock fee is read from the operator's
   pricing plans, never assumed; where no plan names one the answer says "Extra fee" with
   the operator's page.

Rebalance Ride (REBALANCE-RIDE; Stephen, 2026-10-12)
----------------------------------------------------
The same plan with `rebalance=True` and no destination (Stephen, 2026-11-07: "There's
actually no real destination. You start where you are, and then go to the nearest bikeshare
dock that has extra bikes and then to a bikeshare dock with less ... walk to the dock, then ride
to the next one"). The docks are the station lists' own (`nearby_stations`): the start is a
crowded station (at least 3/4 full, e-bikes counted) near the rider that has a bike of the
chosen type, the quickest walk of the top `NEARBY_COUNT`; the end is the nearest station that
needs bikes (at most 1/4 full) to it. The ride ends at that dock, with no walk after it; the
next Rebalance Ride is planned from there. No distance cap.
There is no public feed of the operator's reward points, so fill (bikes / capacity) from the
station status this module already reads stands in for them, and no points are shown. No
free-floating e-bike (it is not at a crowded station) and no ending outside a dock.

A party (Stephen, 2026-12-12: "the number of people in the party ... so you won't go to a dock with
only 1 bike if you're in a party of 4"): `party` riders, 1 to `PARTY_MAX`, each on a bike of the
chosen kind. A dock starts the ride only with at least `party` bikes of that kind, and ends it only
with at least `party` free slots; the same for a dock the rider chose and for Rebalance Ride's. A
free-floating e-bike is one bike, so a party of two or more starts at a dock; ending outside a dock
needs no slot and is offered as for one rider.

Time at the docks: taking a bike counts `TAKE_BIKE_S` and returning it `RETURN_BIKE_S`, in every
total and in the comparison with walking.

Pace and walking: a rider on foot is planned at `WALK_SPEED_KMH`, 3 mph, an
unhurried pace with a bike to collect, rather than Valhalla's 5.1 km/h.

Every sentence is US units first with metric in brackets (OWNER-DECISIONS 85),
and the steps are worded here so that a screen reader and the page read the
same words.
"""

from __future__ import annotations

import copy
import itertools
import math
from dataclasses import dataclass
from typing import Protocol

from routemaker import lang
from routemaker.geo import Point, haversine
from routemaker.lang import t

from . import gbfs, no_parking, presets, walk_turns

LonLat = list[float]

METRES_PER_MILE = 1609.344
FEET_PER_METRE = 3.28084

BIKES = (presets.BIKE_CLASSIC, presets.BIKE_EBIKE)
ENDING_DOCK = "dock"
ENDING_OUTSIDE = "outside_dock"
ENDINGS = (ENDING_DOCK, ENDING_OUTSIDE)

# How many of the nearest docks (and of the free-floating e-bikes) are walked for
# real before the pair is chosen. Each is one pedestrian route.
START_DOCKS = 3
START_FREE_BIKES = 2
END_DOCKS = 3
# Nothing farther than this in a straight line is offered: 1.9 mi.
SEARCH_RADIUS_M = 3000.0
# A walk past this is said to be long (1.0 mi).
LONG_WALK_M = 1609.0
# Docks closer together than this are no ride, in a straight line: 165 ft.
MIN_RIDE_M = 50.0
# The ride from straight line: a street route is about this much longer.
RIDE_DETOUR = 1.3
# 3 mph. Valhalla's default is 5.1 km/h.
WALK_SPEED_KMH = 4.8
# At the docks: seconds to take a share bike (unlock it, set the seat) and to return it (dock it,
# wait for the light). OpenTripPlanner's defaults, unmeasured here
# (https://docs.opentripplanner.org/en/latest/RouteRequest/, `rental`). Counted once each per
# share-bike ride, here and in `core.transit`; an e-bike left outside a dock is locked too.
TAKE_BIKE_S = 60.0
RETURN_BIKE_S = 30.0
DOCK_S = TAKE_BIKE_S + RETURN_BIKE_S
# A walk this short is "at the dock".
AT_DOCK_M = 25.0
# A station that adds less riding than this is "on your way": 165 ft (50 m), so a dock
# a little to one side of a long trip still counts.
ON_THE_WAY_M = 50.0
# Of pairs of docks about as quick as the quickest, the one with more bikes and free slots to
# spare is used: the last bike or slot may be gone on arrival. Within this many seconds, each dock's
# spare counted up to this many. Both our defaults, unmeasured.
SPARE_WITHIN_S = 60.0
SPARE_ENOUGH = 3
# How many route options a plan offers (start dock and end dock pairs).
OPTION_COUNT = 3
# The most riders in a party (the module's docstring): our default (unmeasured), a family or a
# few friends.
PARTY_MAX = 8


class NoBikeshare(Exception):
    """No bikeshare plan can be made; the message says why, in words for a rider, in the
    request's language (`routemaker.lang` t; the 2026-12-02 review, A4)."""


def unavailable_said() -> str:
    """The refusal when the operator's station data cannot be read, in the rider's language."""
    return t(
        "Bikeshare station data is not available right now, so no dock can be chosen. Try "
        "again shortly."
    )


@dataclass(frozen=True)
class WalkLeg:
    coordinates: list[LonLat]
    distance_m: float
    duration_s: float
    # Its turns, for turn-by-turn on foot (`walk_turns.turns_of`; 2026-11-02).
    turns: tuple[dict, ...] = ()


class Services(Protocol):
    """What the planner asks of the routers: a pedestrian route (None: no way on
    foot), and the ride leg as the route API's body."""

    def walk(self, a: LonLat, b: LonLat) -> WalkLeg | None: ...

    def ride(self, a: LonLat, b: LonLat) -> dict: ...


# --- Words ----------------------------------------------------------------------


def miles(metres: float) -> str:
    """US first, metric in brackets: "0.2 mi (0.3 km)"; "300 ft (90 m)" when short."""
    if metres < 160.0:
        feet = metres * FEET_PER_METRE
        feet = round(feet, -1) if feet >= 100 else round(feet)
        short_m = round(metres, -1) if metres >= 100 else round(metres)
        return f"{feet:.0f} ft ({short_m:.0f} m)"
    return f"{metres / METRES_PER_MILE:.1f} mi ({metres / 1000:.1f} km)"


def minutes(seconds: float) -> str:
    whole = max(1, round(seconds / 60))
    return f"{whole} min"


# --- Candidates -------------------------------------------------------------------


@dataclass
class Pick:
    """One place a leg starts or ends."""

    kind: str  # "dock", "free_bike" or "outside_dock"
    name: str
    lon: float
    lat: float
    station_id: str | None = None
    status: gbfs.StationStatus | None = None
    known: bool = False  # availability read from the feed
    stale: bool = False  # the station has not reported for 30 minutes: unavailable

    @property
    def point(self) -> LonLat:
        return [self.lon, self.lat]


def _distance(a: LonLat, b: LonLat) -> float:
    return haversine(Point(*a), Point(*b))


def _dock_pick(station: gbfs.Station, snapshot: gbfs.Snapshot) -> Pick:
    status = None if snapshot.status is None else snapshot.status.get(station.station_id)
    return Pick(
        "dock",
        station.name,
        station.lon,
        station.lat,
        station.station_id,
        status,
        known=status is not None,
        stale=status is not None and snapshot.reporting_stale(status),
    )


def _nearest(snapshot: gbfs.Snapshot, around: LonLat) -> list[tuple[float, gbfs.Station]]:
    near = [
        (_distance(around, [s.lon, s.lat]), s)
        for s in snapshot.stations
        if abs(s.lat - around[1]) < 0.05 and abs(s.lon - around[0]) < 0.07
    ]
    return sorted(
        ((d, s) for d, s in near if d <= SEARCH_RADIUS_M), key=lambda t: (t[0], t[1].name)
    )


def _by_distance(snapshot: gbfs.Snapshot, around: LonLat) -> list[tuple[float, gbfs.Station]]:
    """Every station, nearest first: the station lists have no distance cap (the owner,
    2026-10-10: "no distance cap, always show the top 3")."""
    return sorted(
        ((_distance(around, [s.lon, s.lat]), s) for s in snapshot.stations),
        key=lambda t: (t[0], t[1].name),
    )


def extra_riding_m(station: LonLat, point: LonLat, other_end: LonLat | None) -> float:
    """The riding a station adds to the trip, in straight-line metres: how much farther it
    is from `other_end` (the destination, picking up; the start, returning) than `point`
    (the start, picking up; the destination, returning) is, and never below zero. None
    for `other_end`: nothing to measure against, so nothing is added."""
    if other_end is None:
        return 0.0
    return max(0.0, _distance(station, other_end) - _distance(point, other_end))


def station_cost_m(station: LonLat, point: LonLat, other_end: LonLat | None) -> float:
    """The one ranking rule: the walk to the station plus the extra riding it adds."""
    return _distance(point, station) + extra_riding_m(station, point, other_end)


def _ranked(
    stations: list[tuple[float, gbfs.Station]], point: LonLat, other_end: LonLat | None
) -> list[tuple[float, gbfs.Station]]:
    """`stations` (distance, station) best first by `station_cost_m`; ties by distance, then
    name."""
    return sorted(
        stations,
        key=lambda t: (
            station_cost_m([t[1].lon, t[1].lat], point, other_end),
            t[0],
            t[1].name,
        ),
    )


def on_the_way(extra_m: float) -> bool:
    return extra_m < ON_THE_WAY_M


def way_words(extra_m: float) -> str:
    """ "on your way", or "adds 0.2 mi (0.3 km) of riding": the reason, in words."""
    if on_the_way(extra_m):
        return lang.es("on your way")
    return lang.es("adds {distance} of riding", distance=miles(extra_m))


def _can_start(pick: Pick, bike: str, snapshot: gbfs.Snapshot, party: int = 1) -> bool:
    """A bike of the kind for each of the `party` riders, at a dock renting and reporting."""
    if snapshot.status is None:
        return True  # unknown: the nearest are used and the plan says so
    return (
        pick.status is not None
        and not pick.stale
        and pick.status.can_rent
        and pick.status.bikes_of(bike) >= max(1, party)
    )


def _can_end(pick: Pick, snapshot: gbfs.Snapshot, party: int = 1) -> bool:
    """A free slot for each of the `party` riders, at a dock returning and reporting."""
    if snapshot.status is None:
        return True
    return (
        pick.status is not None
        and not pick.stale
        and pick.status.can_return
        and pick.status.docks >= max(1, party)
    )


def spare(pick: Pick, bike: str, starting: bool, party: int = 1) -> int:
    """The bikes (`starting`) or free slots at `pick` past the party's own, up to `SPARE_ENOUGH`:
    none at a free-floating e-bike, enough where no slot is needed, none where unknown."""
    if pick.kind == "outside_dock":
        return SPARE_ENOUGH
    if pick.status is None:
        return 0
    count = pick.status.bikes_of(bike) if starting else pick.status.docks
    return min(max(0, count - max(1, party)), SPARE_ENOUGH)


def best_pair(pairs: list, bike: str, party: int = 1) -> int:
    """The index of the pair to use, of `pairs` as (seconds, start, end) quickest first: of those
    within `SPARE_WITHIN_S` of the quickest, the one with most to spare, both ends together; the
    quicker on a tie. A free-floating e-bike that is the quickest start stays the start: it is
    offered only as the plan's own (`_options`), and it is there or not, with none to spare."""
    first = pairs[0][1]

    def to_spare(index: int) -> int:
        _, start, end = pairs[index]
        return spare(start, bike, True, party) + spare(end, bike, False, party)

    near = [
        i
        for i, p in enumerate(pairs)
        if p[0] <= pairs[0][0] + SPARE_WITHIN_S and (first.kind != "free_bike" or p[1] is first)
    ]
    return max(near, key=to_spare)


def docks_between(
    start: LonLat,
    end: LonLat,
    snapshot: gbfs.Snapshot,
    start_within_m: float,
    end_within_m: float,
    speed_kmh: float,
    party: int = 1,
    bike: str = presets.BIKE_CLASSIC,
) -> tuple[Pick, Pick] | None:
    """The docks to take a `bike` from and return it to between two points of a transit
    trip, picked as `plan` picks its own (the few best at each end by `station_cost_m`, then the
    quickest pair, or one about as quick with more to spare), with the walks estimated from the
    straight line, so no router is asked. None where there is nothing to ride."""
    if bike not in snapshot.system.bikes:
        return None

    def near(point: LonLat, other: LonLat, within_m: float, usable, count: int) -> list[Pick]:
        # The nearest within reach, in the rule's order.
        found = [(d, s) for d, s in _nearest(snapshot, point) if d <= within_m]
        picks = (_dock_pick(station, snapshot) for _, station in _ranked(found, point, other))
        return list(itertools.islice((p for p in picks if usable(p)), count))

    starts = near(
        start, end, start_within_m, lambda p: _can_start(p, bike, snapshot, party), START_DOCKS
    )
    ends = near(end, start, end_within_m, lambda p: _can_end(p, snapshot, party), END_DOCKS)
    pairs = sorted(
        (
            (
                _ride_s(start, s.point, WALK_SPEED_KMH)
                + _ride_s(s.point, e.point, speed_kmh)
                + _ride_s(e.point, end, WALK_SPEED_KMH),
                s,
                e,
            )
            for s in starts
            for e in ends
            if s.station_id != e.station_id and _distance(s.point, e.point) >= MIN_RIDE_M
        ),
        key=lambda p: p[0],
    )
    if not pairs:
        return None
    _, pickup, dropoff = pairs[best_pair(pairs, bike, party)]
    return pickup, dropoff


# Why a dock cannot start or end a ride: worded in a note on the plan (lang.es), and in every
# language (t) when the dock the rider chose is refused (tests/test_lang.py built_keys).
STALE_WORDS = "has not reported in over 30 minutes, so its count cannot be trusted"
NO_READING_WORDS = "has no availability reading"
NOT_IN_SERVICE_WORDS = "is not in service"
NOT_RENTING_WORDS = "is not renting bikes right now"
NO_EBIKES_WORDS = "has no e-bikes right now"
NO_CLASSIC_WORDS = "has no classic bikes right now"
NOT_RETURNING_WORDS = "is not taking bikes back right now"
NO_SLOTS_WORDS = "has no free slots right now"
# Some, but fewer than the party (the module's docstring).
FEW_BIKES_WORDS = "doesn't have a bike for everyone in your party right now"
FEW_SLOTS_WORDS = "doesn't have a free slot for everyone in your party right now"
WHY_NOT_WORDS = (
    STALE_WORDS,
    NO_READING_WORDS,
    NOT_IN_SERVICE_WORDS,
    NOT_RENTING_WORDS,
    NO_EBIKES_WORDS,
    NO_CLASSIC_WORDS,
    NOT_RETURNING_WORDS,
    NO_SLOTS_WORDS,
    FEW_BIKES_WORDS,
    FEW_SLOTS_WORDS,
)


def _why_not_start(pick: Pick, bike: str) -> str:
    st = pick.status
    if st is None:
        return NO_READING_WORDS
    if pick.stale:
        return STALE_WORDS
    if not st.installed:
        return NOT_IN_SERVICE_WORDS
    if not st.renting:
        return NOT_RENTING_WORDS
    if st.bikes_of(bike) > 0:
        return FEW_BIKES_WORDS
    return NO_EBIKES_WORDS if bike == presets.BIKE_EBIKE else NO_CLASSIC_WORDS


def _why_not_end(pick: Pick) -> str:
    st = pick.status
    if st is None:
        return NO_READING_WORDS
    if pick.stale:
        return STALE_WORDS
    if not st.installed:
        return NOT_IN_SERVICE_WORDS
    if not st.returning:
        return NOT_RETURNING_WORDS
    if st.docks > 0:
        return FEW_SLOTS_WORDS
    return NO_SLOTS_WORDS


def _chosen_refused(pick: Pick, why: str) -> NoBikeshare:
    """The dock the rider chose cannot be used, said in the rider's language."""
    return NoBikeshare(
        t(
            "The dock you chose, {place}, {why}. Choose another, or let the plan choose.",
            place=pick.name,
            why=t(why),
        )
    )


def start_candidates(
    origin: LonLat,
    bike: str,
    snapshot: gbfs.Snapshot,
    notes: list[str],
    dest: LonLat | None = None,
    party: int = 1,
):
    """The docks (and free e-bikes) that can start a ride, with a bike for each of the `party`,
    best first by the walk plus the extra riding each adds toward `dest`, with a note for each
    nearer dock passed over for having no bike. Also the nearest dock that can start it,
    (distance, pick) or None, for the note that says why a farther one was chosen."""
    near = _nearest(snapshot, origin)
    passed: list[tuple[float, Pick]] = []
    nearest: tuple[float, Pick] | None = None
    for distance, station in near:
        pick = _dock_pick(station, snapshot)
        if _can_start(pick, bike, snapshot, party):
            nearest = (distance, pick)
            break
        passed.append((distance, pick))
    picks: list[tuple[float, Pick]] = []
    for distance, station in _ranked(near, origin, dest):
        pick = _dock_pick(station, snapshot)
        if _can_start(pick, bike, snapshot, party):
            picks.append((distance, pick))
            if len(picks) == START_DOCKS:
                break
    for distance, pick in passed[:2]:
        notes.append(
            lang.es(
                "The nearest dock, {place}, {distance} away, {why}; the plan uses a farther one."
                if pick is passed[0][1]
                else "The next dock, {place}, {distance} away, {why}.",
                place=pick.name,
                distance=miles(distance),
                why=lang.es(_why_not_start(pick, bike)),
            )
        )
    free: list[tuple[float, Pick]] = []
    # A free e-bike is one bike: a party starts at a dock.
    if bike == presets.BIKE_EBIKE and snapshot.free_bikes and party <= 1:
        floating = sorted(
            (
                station_cost_m([b.lon, b.lat], origin, dest),
                _distance(origin, [b.lon, b.lat]),
                index,
            )
            for index, b in enumerate(snapshot.free_bikes)
            if abs(b.lat - origin[1]) < 0.05 and abs(b.lon - origin[0]) < 0.07
        )
        for _, distance, index in floating:
            if distance > SEARCH_RADIUS_M:
                continue
            found = snapshot.free_bikes[index]
            free.append(
                (
                    distance,
                    Pick("free_bike", lang.es("an e-bike outside a dock"), found.lon, found.lat),
                )
            )
            if len(free) == START_FREE_BIKES:
                break
    return picks, free, nearest


def end_candidates(
    dest: LonLat,
    snapshot: gbfs.Snapshot,
    notes: list[str],
    origin: LonLat | None = None,
    party: int = 1,
):
    """The docks that can end the ride, with a free slot for each of the `party`, best first by
    the walk plus the extra riding each adds past `dest` (measured from `origin`), the notes
    for nearer docks passed over, and the nearest dock that can end it (or None)."""
    near = _nearest(snapshot, dest)
    passed: list[tuple[float, Pick]] = []
    nearest: tuple[float, Pick] | None = None
    for distance, station in near:
        pick = _dock_pick(station, snapshot)
        if _can_end(pick, snapshot, party):
            nearest = (distance, pick)
            break
        passed.append((distance, pick))
    picks: list[tuple[float, Pick]] = []
    for distance, station in _ranked(near, dest, origin):
        pick = _dock_pick(station, snapshot)
        if _can_end(pick, snapshot, party):
            picks.append((distance, pick))
            if len(picks) == END_DOCKS:
                break
    for distance, pick in passed[:2]:
        notes.append(
            lang.es(
                "The dock nearest your destination, {place}, {distance} away, {why}; the plan ends"
                " at a farther one."
                if pick is passed[0][1]
                else "The next dock, {place}, {distance} away, {why}.",
                place=pick.name,
                distance=miles(distance),
                why=lang.es(_why_not_end(pick)),
            )
        )
    return picks, nearest


# --- The rider's own choice of dock (OWNER-DECISIONS 466a) ---------------------------


def _pinned(station_id: str, around: LonLat, snapshot: gbfs.Snapshot) -> tuple[float, Pick]:
    for station in snapshot.stations:
        if station.station_id == station_id:
            return _distance(around, [station.lon, station.lat]), _dock_pick(station, snapshot)
    raise NoBikeshare(
        t(
            "The dock you chose is no longer in the operator's list. Choose another, or let "
            "the plan choose."
        )
    )


def pinned_start(
    origin: LonLat, station_id: str, bike: str, snapshot: gbfs.Snapshot, party: int = 1
):
    """The dock the rider chose to take a bike from, in place of the nearest ones. It must
    still be able to start the ride, or the rider is told why not."""
    distance, pick = _pinned(station_id, origin, snapshot)
    if not _can_start(pick, bike, snapshot, party):
        raise _chosen_refused(pick, _why_not_start(pick, bike))
    return [(distance, pick)], []


def pinned_end(dest: LonLat, station_id: str, snapshot: gbfs.Snapshot, party: int = 1):
    distance, pick = _pinned(station_id, dest, snapshot)
    if not _can_end(pick, snapshot, party):
        raise _chosen_refused(pick, _why_not_end(pick))
    return [(distance, pick)]


# --- The nearest stations to pick up from or return to (OWNER-DECISIONS 466, 466a) -----

PICKUP = "pickup"
DROPOFF = "dropoff"
ACTIONS = (PICKUP, DROPOFF)
# How many are listed, and how full a station is to be listed: to take a bike, at least 3/4
# full; to return one, at most 1/4 full (bikes / (bikes + free docks)).
NEARBY_COUNT = 3
FULL_AT_LEAST = 0.75
EMPTY_AT_MOST = 0.25


@dataclass(frozen=True)
class NearbyStation:
    station_id: str
    name: str
    lon: float
    lat: float
    percent_full: int
    distance_m: float
    bikes: int
    ebikes: int | None  # None: the feed does not tell them apart
    docks: int
    # The riding the station adds (`extra_riding_m`) and whether that is "on your way";
    # None for both when the list has no other end to measure against.
    extra_m: float | None = None
    on_the_way: bool | None = None


def _fitting(
    point: LonLat,
    action: str,
    snapshot: gbfs.Snapshot,
    toward: LonLat | None,
    also=None,
) -> list[tuple[float, gbfs.Station, gbfs.StationStatus, float]]:
    """The `NEARBY_COUNT` stations near `point` that fit the action (`nearby_stations`), best
    first, as (distance, station, status, fullness); `also(status)`, where given, must hold
    too (Rebalance Ride: a bike of the chosen type). No distance cap."""
    assert snapshot.status is not None
    fitting: list[tuple[float, gbfs.Station, gbfs.StationStatus, float]] = []
    for distance, station in _by_distance(snapshot, point):
        status = snapshot.status.get(station.station_id)
        if status is None or snapshot.reporting_stale(status):
            continue
        fullness = status.fullness
        if fullness is None:
            continue
        if action == PICKUP:
            fits = status.can_rent and fullness >= FULL_AT_LEAST
        else:
            fits = status.can_return and fullness <= EMPTY_AT_MOST
        if not fits or (also is not None and not also(status)):
            continue
        fitting.append((distance, station, status, fullness))
        # By distance, the cost (distance + extra) of the stations still to come is at least
        # their distance; once three fit and the next is farther than the third-best cost so
        # far, none can rank higher.
        if len(fitting) >= NEARBY_COUNT:
            costs = sorted(station_cost_m([s.lon, s.lat], point, toward) for _, s, _, _ in fitting)
            if distance > costs[NEARBY_COUNT - 1]:
                break
    return sorted(
        fitting,
        key=lambda t: (station_cost_m([t[1].lon, t[1].lat], point, toward), t[0], t[1].name),
    )[:NEARBY_COUNT]


def rebalance_starts(
    origin: LonLat, dest: LonLat | None, bike: str, snapshot: gbfs.Snapshot, party: int = 1
) -> list[tuple[float, Pick]]:
    """Rebalance Ride's docks to start from: crowded stations near the start (the pick-up
    list's), each with a bike of the chosen type, best first toward `dest` (None: nearest)."""
    if snapshot.status is None:
        return []
    found = _fitting(
        origin, PICKUP, snapshot, dest, also=lambda st: st.bikes_of(bike) >= max(1, party)
    )
    return [(distance, _dock_pick(station, snapshot)) for distance, station, _, _ in found]


def rebalance_ends(
    dest: LonLat, origin: LonLat | None, snapshot: gbfs.Snapshot, party: int = 1
) -> list[tuple[float, Pick]]:
    """Rebalance Ride's docks to end at: stations that need bikes near `dest` (the drop-off
    list's; the dock the ride starts from, since 2026-11-07), best first on the way in from
    `origin` (None: nearest)."""
    if snapshot.status is None:
        return []
    found = _fitting(dest, DROPOFF, snapshot, origin, also=lambda st: st.docks >= max(1, party))
    return [(distance, _dock_pick(station, snapshot)) for distance, station, _, _ in found]


def _fill_words(pick: Pick, rounding) -> str:
    fullness = None if pick.status is None else pick.status.fullness
    if fullness is None:
        return t("its fill can't be read")
    return t("{pct}% full", pct=rounding(fullness * 100))


def rebalance_pinned_start(picks: list[tuple[float, Pick]]) -> None:
    """A dock the rider chose to start a Rebalance Ride from must be crowded (at least 3/4
    full), as the pick-up list's are, or the rider is told why not."""
    for _, pick in picks:
        fullness = None if pick.status is None else pick.status.fullness
        if fullness is None or fullness < FULL_AT_LEAST:
            # Rounded down, so a station just short of 3/4 never reads "75% full".
            raise NoBikeshare(
                t(
                    "{place} isn't crowded right now ({fill}), so it can't start a Rebalance "
                    "Ride. Choose another, or let the plan choose.",
                    place=pick.name,
                    fill=_fill_words(pick, math.floor),
                )
            )


def rebalance_pinned_end(picks: list[tuple[float, Pick]]) -> None:
    """A dock the rider chose to end a Rebalance Ride at must need bikes (at most 1/4 full),
    as the drop-off list's do, or the rider is told why not."""
    for _, pick in picks:
        fullness = None if pick.status is None else pick.status.fullness
        if fullness is None or fullness > EMPTY_AT_MOST:
            # Rounded up, so a station just over 1/4 never reads "25% full".
            raise NoBikeshare(
                t(
                    "{place} doesn't need bikes right now ({fill}), so it can't end a Rebalance "
                    "Ride. Choose another, or let the plan choose.",
                    place=pick.name,
                    fill=_fill_words(pick, math.ceil),
                )
            )


def nearby_stations(
    point: LonLat, action: str, snapshot: gbfs.Snapshot, toward: LonLat | None = None
) -> list[NearbyStation]:
    """The `NEARBY_COUNT` stations near `point` that fit the action, best first, from the live
    feed alone (nothing stored).

    pickup: installed, renting, reporting in the last 30 minutes, and at least 3/4 full.
    dropoff: installed, returning, reporting in the last 30 minutes, and at most 1/4 full.
    Ranked by the walk plus the extra riding each adds (the module's docstring): `toward` is
    the other end of the trip, the destination for a pick-up and the start for a drop-off.
    Without it, by distance alone. No distance cap: the three that fit, however far (the
    owner, 2026-10-10). With no availability feed there is nothing to list (the caller says
    availability is unknown)."""
    if action not in ACTIONS:
        raise ValueError(f"not an action: {action}")
    if snapshot.status is None:
        return []
    best = _fitting(point, action, snapshot, toward)
    found: list[NearbyStation] = []
    for distance, station, status, fullness in best:
        extra = (
            None if toward is None else extra_riding_m([station.lon, station.lat], point, toward)
        )
        found.append(
            NearbyStation(
                station_id=station.station_id,
                name=station.name,
                lon=round(station.lon, 6),
                lat=round(station.lat, 6),
                percent_full=round(fullness * 100),
                distance_m=round(distance, 1),
                bikes=status.bikes,
                ebikes=min(status.ebikes, status.bikes) if status.ebikes_known else None,
                docks=status.docks,
                extra_m=None if extra is None else round(extra, 1),
                on_the_way=None if extra is None else on_the_way(extra),
            )
        )
    return found


# --- E-bike endings ---------------------------------------------------------------


# How near a dock the destination must be for a bike to be left there: the service area's edge is
# not published as data, and a place this near a dock is plausibly inside it. About 0.5 mi. Our
# default (unmeasured).
OUTSIDE_NEAR_DOCK_M = 800.0


def outside_offer(bike: str, snapshot: gbfs.Snapshot, dest: LonLat) -> dict:
    """Whether a ride may end outside a dock at `dest`, and what the operator says it costs:
    an E-bike (244), of a system whose own rules allow it, near enough to its docks, in no
    no-parking zone. A feed's zones only ever withhold it: an empty list of them allows nothing."""

    def no(reason: str) -> dict:
        return {"offered": False, "reason": reason, "fee": None}

    if bike != presets.BIKE_EBIKE:
        return no("classic_bikes_end_at_docks")
    if not snapshot.system.outside_docks:
        return no("docks_only")
    if not any(_distance([s.lon, s.lat], dest) <= OUTSIDE_NEAR_DOCK_M for s in snapshot.stations):
        return no("far_from_docks")
    zones = snapshot.zones
    if no_parking.in_zone(*dest) or (zones is not None and not zones.allows_ending(*dest)):
        return no("no_parking_zone")
    plan = gbfs.out_of_dock_fee(snapshot.pricing or [])
    fee = None
    if plan is not None:
        fee = {
            "name": plan.name,
            "price": plan.price,
            "currency": plan.currency,
            "description": plan.description,
        }
    return {"offered": True, "reason": None, "fee": fee}


def outside_reason(reason: str, system: gbfs.System) -> str:
    """Why ending outside a dock is not offered, in one line."""
    if reason == "classic_bikes_end_at_docks":
        return t("A classic bike is returned to a dock.")
    if reason == "docks_only":
        return t("{system} bikes are returned to a dock.", system=system.name)
    if reason == "far_from_docks":
        return t(
            "Your destination may be outside the {system} service area, so end at a dock.",
            system=system.name,
        )
    return t("Your destination is in a no-parking area for e-bikes, so end at a dock.")


def outside_words(fee: dict | None, system: gbfs.System) -> str:
    """What to know before leaving an e-bike outside a dock, with the operator's page."""
    said = [fee_words(fee), t("Lock it to a public bike rack.")]
    if system.id == "cabi":  # the one app we know to shade them
        said.append(t("Check the {system} app for shaded no-parking areas.", system=system.name))
    if system.ebike_page:
        said.append(system.ebike_page)
    return " ".join(said)


def no_counts_said(system: gbfs.System) -> str:
    """On every plan of a system whose counts we have not (Stephen, 2026-12-27: "You can still route
    to the dock in Richmond. If there's no bikes there, press the dock not working button")."""
    return t(
        "We have no live counts for {system}. No bike or space when you get there? "
        "Press Dock not working.",
        system=system.name,
    )


def closed_said(system: gbfs.System) -> str:
    """No dates: these systems publish none, and ours are a guess (`Operator.closed_months`)."""
    return t("{system} is closed for the season.", system=system.name)


def no_such_bike(system: gbfs.System, bike: str) -> str | None:
    """Why a system can't give a `bike`, where it is known to have none; else None."""
    if bike in system.bikes:
        return None
    if bike == presets.BIKE_EBIKE:
        return t("{system} has only classic bikes. Try Bikeshare.", system=system.name)
    return t("{system} has only e-bikes. Try Bikeshare e-bike.", system=system.name)


def fee_words(fee: dict | None) -> str:
    """The out-of-dock fee as the operator's data has it, never a figure of our own."""
    if fee is None:
        return t("Extra fee.")
    return t("Extra fee: {price}.", price=f"{fee['price']} {fee['currency']}".strip())


def pricing_note(snapshot: gbfs.Snapshot, bike: str) -> str | None:
    """The operator's e-bike price information, as its words, for information only."""
    if bike != presets.BIKE_EBIKE or not snapshot.pricing:
        return None
    parts = [p.description or f"{p.name}: {p.price} {p.currency}" for p in snapshot.pricing]
    return lang.es(
        "Operator's price information: {prices} This is shown from the operator's data, not as a"
        " quote.",
        prices=" ".join(parts),
    )


# --- The plan ---------------------------------------------------------------------


def _ride_s(a: LonLat, b: LonLat, speed_kmh: float) -> float:
    return _distance(a, b) * RIDE_DETOUR / (speed_kmh / 3.6)


def _stop_out(pick: Pick, bike: str, snapshot: gbfs.Snapshot) -> dict:
    st = pick.status
    return {
        "kind": pick.kind,
        "name": pick.name,
        "lon": round(pick.lon, 6),
        "lat": round(pick.lat, 6),
        "station_id": pick.station_id,
        "availability": "known" if pick.known or pick.kind != "dock" else "unknown",
        "bikes_available": None if st is None else st.said_of(bike),
        "classic_available": st.classic if st is not None and st.ebikes_known else None,
        "ebikes_available": (
            min(st.ebikes, st.bikes) if st is not None and st.ebikes_known else None
        ),
        "docks_available": None if st is None else st.docks,
    }


def _walk_out(leg: WalkLeg | None, to_name: str) -> dict | None:
    if leg is None:
        return None
    return {
        "geometry": {
            "type": "LineString",
            "coordinates": [[round(lon, 6), round(lat, 6)] for lon, lat in leg.coordinates],
        },
        "distance_m": round(leg.distance_m, 1),
        "duration_s": round(leg.duration_s, 1),
        "to": to_name,
        "turns": list(leg.turns),
    }


def _start_step(
    pick: Pick, bike: str, walk: WalkLeg, counted: bool = True, rebalance: bool = False
) -> str:
    """`counted`: whether we have the system's counts; `no_counts_said` says it, once."""
    # In the language in force (`routemaker.lang`; routing audit D30); English as it was.
    if pick.kind == "free_bike":
        return t(
            "Walk {distance} to an e-bike parked outside a dock, "
            "and unlock it with the operator's app.",
            distance=miles(walk.distance_m),
        )
    st = pick.status
    n = None if st is None else st.said_of(bike)
    if n is None:
        count = t("availability unknown")
    else:
        count = t("1 available") if n == 1 else t("{n} available", n=n)
    lead = (
        t("Start at the dock at {place}", place=pick.name)
        if walk.distance_m < AT_DOCK_M
        else t(
            "Walk {distance} to the dock at {place}",
            distance=miles(walk.distance_m),
            place=pick.name,
        )
    )
    crowded = t(", which is crowded") if rebalance else ""
    if not counted:
        if bike == presets.BIKE_EBIKE:
            return t("{lead}, take an e-bike.", lead=lead)
        return t("{lead}, take a classic bike.", lead=lead)
    if bike == presets.BIKE_EBIKE:
        return t(
            "{lead}{crowded}, take an e-bike ({count}).", lead=lead, crowded=crowded, count=count
        )
    return t(
        "{lead}{crowded}, take a classic bike ({count}).", lead=lead, crowded=crowded, count=count
    )


def _end_step(
    pick: Pick, ride_m: float, bike: str, rebalance: bool = False, counted: bool = True
) -> str:
    if pick.kind == "outside_dock":
        return t(
            "Ride {distance} to your destination and leave the e-bike there, outside a dock.",
            distance=miles(ride_m),
        )
    if not counted:
        return t("Ride {distance} to the dock at {place}.", distance=miles(ride_m), place=pick.name)
    st = pick.status
    if st is None:
        slots = t("availability unknown")
    else:
        slots = t("1 free slot") if st.docks == 1 else t("{n} free slots", n=st.docks)
    if rebalance:
        # The drop-off is chosen at the pick-up dock, from the counts then (frontend
        # lib/rebalanceDock.ts): the plan's is the one that needs bikes now.
        return t(
            "Then choose where to dock, from the counts at the dock. "
            "For now the nearest that needs bikes is {place}, {distance} away.",
            place=pick.name,
            distance=miles(ride_m),
        )
    needs = ""
    return t(
        "Ride {distance} to the dock at {place}{needs} ({slots}).",
        distance=miles(ride_m),
        place=pick.name,
        needs=needs,
        slots=slots,
    )


def _bikes_words(ebike: bool, party: int) -> str:
    """ "an e-bike", or "4 classic bikes" for a party of four."""
    if party <= 1:
        return lang.es("an e-bike" if ebike else "a classic bike")
    return lang.es("{n} e-bikes" if ebike else "{n} classic bikes", n=party)


def plan(
    origin: LonLat,
    dest: LonLat | None,
    bike: str,
    ending: str,
    snapshot: gbfs.Snapshot,
    services: Services,
    speed_kmh: float,
    pickup_station: str | None = None,
    dropoff_station: str | None = None,
    rebalance: bool = False,
    party: int = 1,
    closest_start: bool = False,
) -> dict:
    """The route API's body for a bikeshare plan: the ride leg's own body, with the
    walks, docks, availability, fee and notes under `bikeshare`. A chosen `pickup_station`
    or `dropoff_station` (a station id) is used for that end in place of the nearest docks.
    `rebalance`: Rebalance Ride, from a crowded station to one that needs bikes (the module's
    docstring); always a dock at each end. `party`: how many ride together, each on a bike of
    the kind (the module's docstring). `dest` is None there: the ride ends at the dock.
    `closest_start`: the rider is at a dock that is not working (left out of `snapshot`), so the
    ride starts at the nearest one with a bike, not the best on the way (Stephen, 2026-12-25:
    "route to the closest next one").

    Raises NoBikeshare where there is no dock to start or end at, no way on foot, or
    nothing to ride; routing's own errors pass through from the ride.
    """
    notes: list[str] = []
    refused = no_such_bike(snapshot.system, bike)
    if refused is not None and not rebalance:
        raise NoBikeshare(refused)
    if rebalance and not snapshot.system.counts:
        raise NoBikeshare(
            t(
                "Rebalance Ride needs live counts, and we have none for {system}. Try Bikeshare.",
                system=snapshot.system.name,
            )
        )
    if rebalance and snapshot.status is None:
        raise NoBikeshare(
            t(
                "Station availability can't be read right now, so there is no telling which "
                "stations are crowded. Try Bikeshare, or try again shortly."
            )
        )
    if rebalance:
        ending = ENDING_DOCK
        dest = None
    offer = (
        {"offered": False, "reason": None, "fee": None}
        if dest is None
        else outside_offer(bike, snapshot, dest)
    )
    use_outside = ending == ENDING_OUTSIDE and offer["offered"]
    if ending == ENDING_OUTSIDE and not use_outside:
        notes.append(outside_reason(offer["reason"], snapshot.system))

    nearest_start: tuple[float, Pick] | None = None
    nearest_end: tuple[float, Pick] | None = None
    if pickup_station:
        docks, free = pinned_start(origin, pickup_station, bike, snapshot, party)
        if rebalance:
            rebalance_pinned_start(docks)
    elif rebalance:
        docks, free = rebalance_starts(origin, None, bike, snapshot, party), []
    else:
        docks, free, nearest_start = start_candidates(origin, bike, snapshot, notes, dest, party)
        if closest_start and nearest_start:
            docks, free = [nearest_start], []
    ebike = bike == presets.BIKE_EBIKE
    if rebalance and not docks:
        raise NoBikeshare(
            t(
                "No station has e-bikes to spare right now (none is at least 3/4 full). Try "
                "the other bike type, or plain Bikeshare."
            )
            if ebike
            else t(
                "No station has classic bikes to spare right now (none is at least 3/4 full). "
                "Try the other bike type, or plain Bikeshare."
            )
        )
    if not docks and not free and party > 1:
        raise NoBikeshare(
            t(
                "No dock within {distance} of the start has {n} e-bikes right now. Try the other "
                "bike type, or move the start.",
                distance=miles(SEARCH_RADIUS_M),
                n=party,
            )
            if ebike
            else t(
                "No dock within {distance} of the start has {n} classic bikes right now. Try the "
                "other bike type, or move the start.",
                distance=miles(SEARCH_RADIUS_M),
                n=party,
            )
        )
    if not docks and not free:
        raise NoBikeshare(
            t(
                "No dock within {distance} of the start has an e-bike right now. Try the other "
                "bike type, or move the start.",
                distance=miles(SEARCH_RADIUS_M),
            )
            if ebike
            else t(
                "No dock within {distance} of the start has a classic bike right now. Try the "
                "other bike type, or move the start.",
                distance=miles(SEARCH_RADIUS_M),
            )
        )
    ends: list[tuple[float, Pick]] = []
    if rebalance:
        # The end is chosen near the start found (`rebalance_ends`), once its walk is known.
        pass
    elif not use_outside:
        if dropoff_station:
            ends = pinned_end(dest, dropoff_station, snapshot, party)
        else:
            ends, nearest_end = end_candidates(dest, snapshot, notes, origin, party)
        if not ends and not dropoff_station and not _nearest(snapshot, dest):
            # No dock there at all: not "right now", which reads as worth waiting for
            # (route-fitness review 2026-12-10, 06 finding 10: Glenmont to Olney).
            raise NoBikeshare(
                t(
                    "No bikeshare dock is within {distance} of the destination. "
                    "Move the destination.",
                    distance=miles(SEARCH_RADIUS_M),
                )
            )
        if not ends and party > 1:
            raise NoBikeshare(
                t(
                    "No dock within {distance} of the destination has {n} free slots right now. "
                    "Move the destination.",
                    distance=miles(SEARCH_RADIUS_M),
                    n=party,
                )
            )
        if not ends:
            raise NoBikeshare(
                t(
                    "No dock within {distance} of the destination has a free slot right now. "
                    "Move the destination.",
                    distance=miles(SEARCH_RADIUS_M),
                )
            )

    # Every candidate's walk asked at once on the router pool (`core.parallel`, review
    # speed-10) and read in order, as they were asked one after another before.
    from . import parallel

    start_picks = [pick for _, pick in [*docks, *free]]
    end_picks = [] if use_outside or rebalance else [pick for _, pick in ends]
    start_walks = [parallel.submit(services.walk, origin, pick.point) for pick in start_picks]
    end_walks = [parallel.submit(services.walk, pick.point, dest) for pick in end_picks]
    starts: list[tuple[Pick, WalkLeg]] = []
    for pick, future in zip(start_picks, start_walks, strict=True):
        leg = future.result()
        if leg is not None:
            starts.append((pick, leg))
    if not starts:
        for future in end_walks:
            future.cancel()
        raise NoBikeshare(t("There is no way on foot from the start to a dock that has a bike."))
    finishes: list[tuple[Pick, WalkLeg | None]] = []
    # Rebalance Ride: each start's own ends, the stations that need bikes nearest it, ridden
    # to with no walk after (the module's docstring). Every other plan: the same ends for all.
    ends_near: dict[int, list[tuple[Pick, WalkLeg | None]]] = {}
    if rebalance:
        pinned = pinned_end(origin, dropoff_station, snapshot, party) if dropoff_station else None
        if pinned:
            rebalance_pinned_end(pinned)
        for index, (s_pick, _) in enumerate(starts):
            near = (
                pinned
                if pinned is not None
                else rebalance_ends(s_pick.point, None, snapshot, party)
            )
            ends_near[index] = [(pick, None) for _, pick in near]
        if not any(ends_near.values()):
            raise NoBikeshare(
                t(
                    "No station needs bikes right now (none is at most 1/4 full). Try plain "
                    "Bikeshare."
                )
            )
    elif use_outside:
        finishes.append((Pick("outside_dock", lang.es("your destination"), dest[0], dest[1]), None))
    else:
        for pick, future in zip(end_picks, end_walks, strict=True):
            leg = future.result()
            if leg is not None:
                finishes.append((pick, leg))
        if not finishes:
            raise NoBikeshare(
                t("There is no way on foot from a dock with a free slot to the destination.")
            )

    # Every pair, quickest first: the real walks plus the estimated ride. Ties by the walks
    # plus the extra riding each end adds (straight lines). The docks walked were already
    # chosen by that rule; the time also credits a dock ahead for the riding it saves.
    pairs = []
    for index, (s_pick, s_walk) in enumerate(starts):
        s_extra = extra_riding_m(s_pick.point, origin, dest)
        for e_pick, e_walk in ends_near[index] if rebalance else finishes:
            if s_pick.station_id is not None and s_pick.station_id == e_pick.station_id:
                continue
            if _distance(s_pick.point, e_pick.point) < MIN_RIDE_M:
                continue
            e_extra = (
                0.0
                if e_walk is None or dest is None
                else extra_riding_m(e_pick.point, dest, origin)
            )
            cost = s_walk.distance_m + s_extra + (e_walk.distance_m if e_walk else 0.0) + e_extra
            total = (
                s_walk.duration_s
                + DOCK_S
                + _ride_s(s_pick.point, e_pick.point, speed_kmh)
                + (e_walk.duration_s if e_walk else 0.0)
            )
            pairs.append((cost, total, s_pick, s_walk, s_extra, e_pick, e_walk, e_extra))
    if not pairs and rebalance:
        raise NoBikeshare(
            t(
                "The crowded stations and the ones that need bikes are within a few steps of "
                "each other, so there is no Rebalance Ride to make. Try plain Bikeshare."
            )
        )
    if not pairs:
        raise NoBikeshare(
            t(
                "The nearest docks to the start and to the destination are the same, so there "
                "is nothing to ride. Walking is the way."
            )
        )
    if rebalance:
        # The nearest crowded station by the walk, then the nearest that needs bikes to it.
        pairs.sort(key=lambda p: (p[3].duration_s, _distance(p[2].point, p[5].point)))
    else:
        pairs.sort(key=lambda p: (p[1], p[0]))
    quickest = pairs[0]
    if not rebalance:
        pairs.insert(0, pairs.pop(best_pair([(p[1], p[2], p[5]) for p in pairs], bike, party)))
    _, _, start, walk_start, start_extra, end, walk_end, end_extra = pairs[0]

    # What was passed over, said once the choice is made.
    if (
        nearest_start is not None
        and start.kind == "dock"
        and start.station_id != nearest_start[1].station_id
    ):
        near_d, near_pick = nearest_start
        lead = lang.es(
            "The nearest dock with {bikes}, {place}, is closer, {distance} away",
            bikes=_bikes_words(ebike, party),
            place=near_pick.name,
            distance=miles(near_d),
        )
        notes.append(
            _passed_words(
                lead,
                extra_riding_m(near_pick.point, origin, dest),
                True,
                start,
                start_extra,
                _why_passed(start is quickest[2], start, near_pick, bike, True, party),
            )
        )
    if start.kind == "free_bike":
        nearest_dock = nearest_start[0] if nearest_start else None
        notes.append(
            lang.es("The plan starts at an e-bike parked outside a dock, near you.")
            if nearest_dock is None
            else lang.es(
                "The plan starts at an e-bike parked outside a dock, near you, rather than the"
                " nearest dock with one, {distance} away: the walk plus the ride is quicker.",
                distance=miles(nearest_dock),
            )
        )
    if not use_outside and nearest_end is not None and end.station_id != nearest_end[1].station_id:
        near_d, near_pick = nearest_end
        slots = lang.es("a free slot") if party <= 1 else lang.es("{n} free slots", n=party)
        lead = lang.es(
            "The dock nearest your destination with {slots}, {place}, is closer, {distance} away",
            slots=slots,
            place=near_pick.name,
            distance=miles(near_d),
        )
        notes.append(
            _passed_words(
                lead,
                extra_riding_m(near_pick.point, dest, origin),
                False,
                end,
                end_extra,
                _why_passed(end is quickest[5], end, near_pick, bike, False, party),
            )
        )
    options = _options(pairs, bike, use_outside, snapshot, no_destination=dest is None)
    # The other ending, last (244). Not where the rider asked for this very pair again: that
    # answer lists it alone (frontend lib/bikeshareOptions.ts).
    pinned_pair = bool(pickup_station) and (use_outside or bool(dropoff_station))
    if offer["offered"] and not pinned_pair:
        if use_outside:
            others = _dock_finishes(dest, origin, snapshot, services, party)
        else:
            others = [(Pick("outside_dock", lang.es("your destination"), dest[0], dest[1]), None)]
        other = _other_ending(starts, others, origin, dest, speed_kmh, bike, snapshot)
        if other is not None:
            options.append({**other, "rank": len(options) + 1, "chosen": False})

    ride = services.ride(start.point, end.point)

    # Availability and data notes. `kinds`: the ones the app shows by themselves, by what they
    # are about (`note_kinds`); the rest say why the plan is as it is.
    kinds: dict[str, str] = {}
    if ending == ENDING_OUTSIDE and not use_outside:
        kinds[outside_reason(offer["reason"], snapshot.system)] = "outside"
    if use_outside:
        words = outside_words(offer["fee"], snapshot.system)
        notes.insert(0, words)
        kinds[words] = "outside"
    said = len(notes)
    if not snapshot.system.counts:
        notes.append(no_counts_said(snapshot.system))
    elif snapshot.status is None:
        notes.append(
            lang.es(
                "The operator's availability data could not be read, so whether a dock has a bike "
                "or a free slot is unknown; docks were chosen by distance alone."
            )
        )
    if snapshot.stale:
        notes.append(
            lang.es(
                "The operator's feeds did not answer just now; availability is from a minute or "
                "two ago and may have changed."
            )
        )
    kinds.update(dict.fromkeys(notes[said:], "counts"))
    if (
        bike == presets.BIKE_EBIKE
        and snapshot.free_bikes is None
        and "free_bike_status" not in snapshot.unlisted
    ):
        notes.append(
            lang.es("Free-floating e-bikes could not be checked, so only docks were considered.")
        )
    said = len(notes)
    for alert in (snapshot.alerts or [])[:2]:
        notes.append(lang.es("The operator reports: {alert}", alert=alert))
    kinds.update(dict.fromkeys(notes[said:], "operator"))
    said = len(notes)
    for leg, label in ((walk_start, "start"), (walk_end, "destination")):
        if leg is not None and leg.distance_m > LONG_WALK_M:
            notes.append(
                lang.es(
                    "The walk from the start is long, {distance}."
                    if label == "start"
                    else "The walk to the destination is long, {distance}.",
                    distance=miles(leg.distance_m),
                )
            )
    kinds.update(dict.fromkeys(notes[said:], "long_walk"))

    ride_m = float(ride.get("distance_m", 0.0))
    ride_s = float(ride.get("duration_s", 0.0))
    walk_s = (walk_start.duration_s if walk_start else 0.0) + (
        walk_end.duration_s if walk_end else 0.0
    )
    walk_m = (walk_start.distance_m if walk_start else 0.0) + (
        walk_end.distance_m if walk_end else 0.0
    )

    # Is the whole walk about as quick? One more pedestrian route says so.
    # Not on a Rebalance Ride, which has no destination to walk to.
    direct = None if dest is None else services.walk(origin, dest)
    total_s = round(walk_s + DOCK_S + ride_s, 1)
    walk_note = _walk_note(direct, total_s)
    if walk_note:
        notes.append(walk_note)
        kinds[walk_note] = "walk_instead"

    counted = snapshot.system.counts
    steps = [{"kind": "walk", "text": _start_step(start, bike, walk_start, counted, rebalance)}]
    steps.append({"kind": "ride", "text": _end_step(end, ride_m, bike, rebalance, counted)})
    if walk_end is not None:
        steps.append(
            {
                "kind": "walk",
                "text": t(
                    "Return the bike, then walk {distance} to your destination.",
                    distance=miles(walk_end.distance_m),
                ),
            }
        )
    title = lang.es("Rebalance Ride" if rebalance else "Bikeshare")
    kind_said = t("e-bike") if bike == presets.BIKE_EBIKE else t("classic bike")
    about = t("about {time} in all", time=minutes(total_s))
    summary = f"{title}, {kind_said}: {about}. " + " ".join(step["text"] for step in steps)

    endings = [
        {
            "kind": ENDING_DOCK,
            "offered": True,
            "chosen": not use_outside,
            "reason": None,
            "reason_text": None,
            "fee": None,
            "fee_text": None,
            "walk_m": None if use_outside else round(walk_end.distance_m, 1) if walk_end else None,
            "text": (
                lang.es(
                    "End at the dock at {place}, then walk {distance} to your destination.",
                    place=end.name,
                    distance=miles(walk_end.distance_m),
                )
                if not use_outside and walk_end
                else lang.es(
                    "End at a dock that needs bikes, chosen at {start}; for now {place}.",
                    start=start.name,
                    place=end.name,
                )
                if rebalance
                else lang.es("End at the nearest dock with a free slot.")
            ),
        }
    ]
    # Rebalance Ride ends where a bike is needed, a dock: no outside ending is offered.
    if bike == presets.BIKE_EBIKE and not rebalance:
        endings.append(
            {
                "kind": ENDING_OUTSIDE,
                "offered": offer["offered"],
                "chosen": use_outside,
                "reason": offer["reason"],
                "reason_text": (
                    None if offer["offered"] else outside_reason(offer["reason"], snapshot.system)
                ),
                "fee": offer["fee"],
                "fee_text": fee_words(offer["fee"]) if offer["offered"] else None,
                "walk_m": None,
                "text": (
                    outside_words(offer["fee"], snapshot.system)
                    if offer["offered"]
                    else outside_reason(offer["reason"], snapshot.system)
                ),
            }
        )

    pricing = []
    if bike == presets.BIKE_EBIKE:
        pricing = [
            {
                "name": p.name,
                "price": p.price,
                "currency": p.currency,
                "description": p.description,
            }
            for p in snapshot.pricing or []
        ]
    availability = "unknown" if snapshot.status is None else ("stale" if snapshot.stale else "live")
    body = dict(ride)
    body["bikeshare"] = {
        "bike": bike,
        "rebalance": rebalance,
        "ending": ENDING_OUTSIDE if use_outside else ENDING_DOCK,
        "start": _stop_out(start, bike, snapshot),
        "end": _stop_out(end, bike, snapshot),
        "walk_start": _walk_out(walk_start, start.name),
        "walk_end": _walk_out(walk_end, lang.es("your destination")),
        "ride_m": round(ride_m, 1),
        "ride_s": round(ride_s, 1),
        "walk_m": round(walk_m, 1),
        "walk_s": round(walk_s, 1),
        "dock_s": DOCK_S,
        "total_s": total_s,
        "availability": availability,
        "endings": endings,
        "pricing": pricing,
        "pricing_note": pricing_note(snapshot, bike),
        "steps": steps,
        "summary": summary,
        "notes": notes,
        "note_kinds": [kinds.get(note, "detail") for note in notes],
        "walk_instead": _walk_instead(direct, total_s),
        "options": options,
        "credit": snapshot.system.credit,
        "counts_published": snapshot.system.counts,
        "operator": snapshot.system.id,
    }
    # The chosen option carries the routed ride's own figures, not the estimate; the others'
    # rides are scaled by how its own came out against its estimate.
    if options:
        estimate_s = _ride_s(start.point, end.point, speed_kmh)
        _scale_rides(options, ride_s / estimate_s, ride_m / options[0]["ride_m"])
        options[0]["ride_m"] = round(ride_m, 1)
        options[0]["total_s"] = total_s
        options[0]["estimated"] = False
        options[0]["text"] = _option_text(options[0])
        if not rebalance:
            _rank_rest(options)
    body["attribution"] = snapshot.system.cited_after(ride.get("attribution", []))
    # The standard way through a closure (v0.8.2) is a bike plan's: a share bike's ride
    # leg sits between walks it does not carry.
    body["closure_through"] = None
    if body.get("avoid_alternate"):
        # The way round an Avoid-rated junction (335) is shown in place of the ride
        # leg, so it carries the same walks and docks (its ride and totals its own)
        # and the operator's credit (the review of 351e65b).
        around = dict(body["avoid_alternate"])
        around["bikeshare"] = alternate_block(body["bikeshare"], around, direct)
        around["attribution"] = snapshot.system.cited_after(around.get("attribution", []))
        body["avoid_alternate"] = around
    return body


def _why_passed(
    quickest: bool, chosen: Pick, near: Pick, bike: str, starting: bool, party: int
) -> str:
    """Why `chosen` is used rather than `near`, the nearer dock: `quickest`, it is in the
    quickest pair; else it was taken for what it has to spare (`best_pair`)."""
    if quickest:
        return lang.es("the walk plus the ride is quicker")
    if spare(chosen, bike, starting, party) > spare(near, bike, starting, party):
        return lang.es(
            "it has more bikes to spare and is about as quick"
            if starting
            else "it has more free slots to spare and is about as quick"
        )
    return lang.es("the walk plus the ride is about as quick")


def _passed_words(
    lead: str, near_extra: float, starting: bool, chosen: Pick, chosen_extra: float, why: str
) -> str:
    """The note for a nearer dock passed over: why the chosen one is used instead."""
    if on_the_way(near_extra):
        return lang.es(
            "{lead} in a straight line; this plan starts at {place} because {why}."
            if starting
            else "{lead} in a straight line; this plan ends at {place} because {why}.",
            lead=lead,
            place=chosen.name,
            why=why,
        )
    return lang.es(
        "{lead}, but {near}; this plan starts at {place}, {way}, because {why}."
        if starting
        else "{lead}, but {near}; this plan ends at {place}, {way}, because {why}.",
        lead=lead,
        near=way_words(near_extra),
        place=chosen.name,
        way=way_words(chosen_extra),
        why=why,
    )


def _option_end(pick: Pick, walk: WalkLeg | None, extra: float, bike: str, snapshot) -> dict:
    out = _stop_out(pick, bike, snapshot)
    out["walk_m"] = round(walk.distance_m, 1) if walk else 0.0
    out["walk_s"] = round(walk.duration_s, 1) if walk else 0.0
    out["extra_m"] = round(extra, 1)
    out["on_the_way"] = on_the_way(extra)
    out["way_text"] = way_words(extra)
    return out


def _option_text(option: dict) -> str:
    """One option in plain words, US units first, for the button and a screen reader."""
    pickup, dropoff = option["pickup"], option["dropoff"]
    if pickup["kind"] == "free_bike":
        first = lang.es(
            "Pick up an e-bike outside a dock, {distance} walk", distance=miles(pickup["walk_m"])
        )
    else:
        first = lang.es(
            "Pick up at {place}, {distance} walk",
            place=pickup["name"],
            distance=miles(pickup["walk_m"]),
        )
    # A Rebalance Ride has no destination to be on the way to, nor a walk after the ride.
    first += f", {pickup['way_text']}." if pickup.get("way_text") else "."
    if dropoff["kind"] == "outside_dock":
        second = lang.es("Leave the e-bike at your destination, outside a dock, for an extra fee.")
    elif not dropoff.get("way_text"):
        second = lang.es("Return at {place}.", place=dropoff["name"])
    else:
        second = lang.es(
            "Return at {place}, {distance} walk, {way}.",
            place=dropoff["name"],
            distance=miles(dropoff["walk_m"]),
            way=dropoff["way_text"],
        )
    about = lang.es("About {time} in all.", time=minutes(option["total_s"]))
    return f"{first} {second} {about}"


def _options(
    pairs: list,
    bike: str,
    use_outside: bool,
    snapshot: gbfs.Snapshot,
    no_destination: bool = False,
) -> list[dict]:
    """Up to `OPTION_COUNT` start-and-end pairs, the plan's own, then quickest first; a
    Rebalance Ride's in its own order, the nearest crowded station by the walk, then the nearest
    that needs bikes to it.
    An option can be asked for again with its `pickup_station` and `dropoff_station` (and
    `ending`), so a free-floating e-bike, which has no id to ask for, is offered only when it
    is the plan's own start."""
    out: list[dict] = []
    for index, (_, total, s_pick, s_walk, s_extra, e_pick, e_walk, e_extra) in enumerate(pairs):
        if index > 0 and s_pick.kind == "free_bike":
            continue
        option = {
            "rank": len(out) + 1,
            "chosen": index == 0,
            "pickup": _option_end(s_pick, s_walk, s_extra, bike, snapshot),
            "dropoff": _option_end(e_pick, e_walk, e_extra, bike, snapshot),
            "pickup_station": s_pick.station_id,
            "dropoff_station": None if use_outside else e_pick.station_id,
            "ending": ENDING_OUTSIDE if use_outside else ENDING_DOCK,
            "ride_m": round(_distance(s_pick.point, e_pick.point) * RIDE_DETOUR, 1),
            "total_s": round(total, 1),
            "estimated": True,
            "cost_m": round(
                (s_walk.distance_m if s_walk else 0.0)
                + s_extra
                + (e_walk.distance_m if e_walk else 0.0)
                + e_extra,
                1,
            ),
        }
        if no_destination:
            # Nothing to be on the way to (Rebalance Ride): no way words.
            option["pickup"]["way_text"] = ""
            option["dropoff"]["way_text"] = ""
        option["text"] = _option_text(option)
        out.append(option)
        if len(out) == OPTION_COUNT:
            break
    return out


def _dock_finishes(
    dest: LonLat, origin: LonLat, snapshot: gbfs.Snapshot, services, party: int
) -> list[tuple[Pick, WalkLeg | None]]:
    """The docks to end at, each with its walk; none where there are none. The other ending is an
    extra: a walk the router does not answer in time leaves its dock out, never the plan."""
    from . import parallel, routing

    ends, _ = end_candidates(dest, snapshot, [], origin, party)
    walks = [(pick, parallel.submit(services.walk, pick.point, dest)) for _, pick in ends]
    found: list[tuple[Pick, WalkLeg | None]] = []
    for pick, future in walks:
        try:
            leg = future.result()
        except (routing.RouterUnavailable, routing.DeadlineExceeded):
            continue
        if leg is not None:
            found.append((pick, leg))
    return found


def _other_ending(
    starts: list[tuple[Pick, WalkLeg]],
    finishes: list[tuple[Pick, WalkLeg | None]],
    origin: LonLat,
    dest: LonLat,
    speed_kmh: float,
    bike: str,
    snapshot: gbfs.Snapshot,
) -> dict | None:
    """The quickest pair with the ending the plan does not have, as an option; None where there is
    none. Always from a dock: a free-floating e-bike has no id to ask for again."""
    pairs = []
    for s_pick, s_walk in starts:
        for e_pick, e_walk in finishes:
            if s_pick.station_id is None or s_pick.station_id == e_pick.station_id:
                continue
            if _distance(s_pick.point, e_pick.point) < MIN_RIDE_M:
                continue
            total = s_walk.duration_s + DOCK_S + (e_walk.duration_s if e_walk else 0.0)
            total += _ride_s(s_pick.point, e_pick.point, speed_kmh)
            s_extra = extra_riding_m(s_pick.point, origin, dest)
            e_extra = extra_riding_m(e_pick.point, dest, origin) if e_walk else 0.0
            pairs.append((0.0, total, s_pick, s_walk, s_extra, e_pick, e_walk, e_extra))
    if not pairs:
        return None
    best = min(pairs, key=lambda p: p[1])
    return _options([best], bike, best[6] is None, snapshot)[0]


def _scale_rides(options: list[dict], time_ratio: float, length_ratio: float) -> None:
    """The options not chosen, their estimated rides scaled as the chosen one's changed: they
    share most of its trip, so its waits and winding streets are theirs too. Without it the
    chosen option, the only one routed, was shown slower than the rest."""
    if time_ratio <= 0 or length_ratio <= 0:
        return
    for option in options:
        if option["chosen"]:
            continue
        rest_s = option["pickup"]["walk_s"] + option["dropoff"]["walk_s"] + DOCK_S
        option["total_s"] = round(rest_s + (option["total_s"] - rest_s) * time_ratio, 1)
        option["ride_m"] = round(option["ride_m"] * length_ratio, 1)
        option["text"] = _option_text(option)


def _rank_rest(options: list[dict]) -> None:
    """The options after the plan's own, quickest first again once their rides are scaled, the
    other ending's last."""
    options[1:] = sorted(
        options[1:], key=lambda o: (o["ending"] != options[0]["ending"], o["total_s"])
    )
    for rank, option in enumerate(options, start=1):
        option["rank"] = rank


def _walk_note(direct: WalkLeg | None, total_s: float) -> str | None:
    """The note that walking the whole way is as quick or quicker, and by how much, where it is
    (`direct`, the pedestrian route from the start to the destination, against the plan's
    `total_s`)."""
    if direct is None or direct.duration_s > total_s:
        return None
    # The minutes as both are shown, so the difference is the one a rider can work out.
    saved = max(1, round(total_s / 60)) - max(1, round(direct.duration_s / 60))
    if saved > 0:
        return lang.es(
            "Walking the whole way, {distance}, takes about {time}, {saved} min less than this"
            " plan.",
            distance=miles(direct.distance_m),
            time=minutes(direct.duration_s),
            saved=saved,
        )
    return lang.es(
        "Walking the whole way, {distance} in about {time}, is as quick as this plan.",
        distance=miles(direct.distance_m),
        time=minutes(direct.duration_s),
    )


def _walk_instead(direct: WalkLeg | None, total_s: float) -> dict | None:
    """The figures of `_walk_note`, where it is said."""
    if direct is None or direct.duration_s > total_s:
        return None
    return {"distance_m": round(direct.distance_m, 1), "duration_s": round(direct.duration_s, 1)}


def alternate_block(block: dict, around: dict, direct: WalkLeg | None = None) -> dict:
    """A bikeshare plan's `bikeshare` for its way round an Avoid-rated junction: the
    same walks, docks, availability, endings and notes, with the ride's length and time,
    the total, the ride step and the summary for the way round. Whether walking the whole
    way (`direct`) is as quick is asked again against the way round's own total."""
    out = copy.deepcopy(block)
    old_ride_m = float(block.get("ride_m") or 0.0)
    old_ride_s = float(block.get("ride_s") or 0.0)
    old_total_s = float(block.get("total_s") or 0.0)
    ride_m = float(around.get("distance_m") or 0.0)
    ride_s = float(around.get("duration_s") or 0.0)
    total_s = float(block.get("walk_s") or 0.0) + float(block.get("dock_s") or 0.0) + ride_s
    out["ride_m"] = round(ride_m, 1)
    out["ride_s"] = round(ride_s, 1)
    out["total_s"] = round(total_s, 1)
    kinds = dict(zip(out.get("notes") or [], out.get("note_kinds") or [], strict=False))
    notes = [n for n in out.get("notes") or [] if n != _walk_note(direct, old_total_s)]
    walk_note = _walk_note(direct, total_s)
    if walk_note:
        notes.append(walk_note)
        kinds[walk_note] = "walk_instead"
    out["notes"] = notes
    out["note_kinds"] = [kinds.get(note, "detail") for note in notes]
    out["walk_instead"] = _walk_instead(direct, total_s)
    summary = str(out.get("summary") or "")
    # The words as the plan wrote them, in the request's language (routing audit D30).
    summary = summary.replace(
        t("about {time} in all", time=minutes(old_total_s)),
        t("about {time} in all", time=minutes(total_s)),
        1,
    )
    for step in out.get("steps") or []:
        if step.get("kind") != "ride":
            continue
        before = step["text"]
        # The ride step opens with its length, whatever the language: the first one is it.
        step["text"] = before.replace(miles(old_ride_m), miles(ride_m), 1)
        summary = summary.replace(before, step["text"], 1)
    out["summary"] = summary
    if old_ride_s > 0 and old_ride_m > 0:
        _scale_rides(out.get("options") or [], ride_s / old_ride_s, ride_m / old_ride_m)
    for option in out.get("options") or []:
        if option.get("chosen"):
            option["ride_m"] = round(ride_m, 1)
            option["total_s"] = round(total_s, 1)
            option["text"] = _option_text(option)
    if out.get("options") and not out.get("rebalance"):
        _rank_rest(out["options"])
    return out


class RoutingServices:
    """The real routers: pedestrian routes on the standard graph, and the ride leg
    through `routing.plan` as the plan's preset says."""

    def __init__(self, deadline, plan_ride) -> None:
        self._deadline = deadline
        self._plan_ride = plan_ride

    def walk(self, a: LonLat, b: LonLat) -> WalkLeg | None:
        from . import routing

        if _distance(a, b) < 5.0:
            return WalkLeg([a, b], 0.0, 0.0)
        payload = {
            # Neither end in the tunnel under a DC circle park, as a ride's stops
            # (`routing.circle_park_filter`; the second 2026-11-08 hunt, P7).
            "locations": [
                {"lon": p[0], "lat": p[1], "type": "break", **routing.circle_park_filter(*p[:2])}
                for p in (a, b)
            ],
            "costing": "pedestrian",
            "costing_options": {"pedestrian": {"walking_speed": WALK_SPEED_KMH}},
            "directions_type": "none",
            "units": "kilometers",
        }
        payload = walk_turns.directions(payload)
        try:
            answer = routing._call("standard", "route", payload, self._deadline)
        except routing.RouterRefused as refusal:
            if refusal.code not in routing.NO_PATH_CODES | routing.NO_EDGE_CODES:
                routing.logger.warning("a pedestrian route was refused: %s", refusal)
            return None
        # The way taken of the router's, priced for its crossings and the roads it walks with
        # no sidewalk (`walk_turns.walked`, 2026-11-02).
        found = walk_turns.walked(answer, routing.walk_asker(self._deadline), payload)
        if found is None:
            return None
        leg, crossings = found
        summary = leg.get("summary") or {}
        shape = routing.decode_polyline6(leg.get("shape", ""))
        return WalkLeg(
            [list(p) for p in shape],
            float(summary.get("length", 0.0)) * 1000.0,
            float(summary.get("time", 0.0)),
            tuple(walk_turns.turns_of(leg, shape, crossings)),
        )

    def ride(self, a: LonLat, b: LonLat) -> dict:
        return self._plan_ride([a, b])
