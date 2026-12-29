"""The time a rider loses at junctions, which the router's own time leaves out.

Valhalla's bicycle costing (3.9.1, `BicycleCost::TransitionCost`) times a junction as its
`stopimpact` (0 to 7, from the classes of the roads that meet) times a turn cost of 0.15 s
going straight: about a second at most for a straight crossing, whatever controls it. A
real stop costs a rider far more. Fajans and Curry measured riders at a steady effort on
two parallel San Francisco streets: one stop every 530 ft (California St) against one every
2,800 ft (Sacramento St) cut the average speed from 14.2 to 10.9 mph, about 9.5 s for each
extra stop (77 s a mile over about 8 more stops a mile; "Why Bicyclists Hate Stop Signs",
ACCESS 18, 2001, https://www.accessmagazine.org/spring-2001/bicyclists-hate-stop-signs). So a
line through twenty stop signs was timed as if it had none, and a route on a grid of all-way
stops was both timed too quick and preferred over a trail of the same length (the owner's ride of
2026-10-20: the grid line he was sent took 11 minutes longer than his usual, flatter
way, which the router had timed 3 minutes slower).

The delay is read from the route's own trace (`trace_junctions.junctions_of_trace`), at
every node where the rider crosses or joins a road, not only at the busy junctions the
junction model asks `/locate` about. Stop and yield signs reach the router only through
`/locate`, so this model does not see them; it reads who gives way from the roads' classes:

- a junction with a traffic signal on the node or the rider's approach (`RawJunction.signal`),
  or one the junction model reads as signalised (`signals`: `core.junctions` reads a signal
  up each road's arms from `/locate`, which the trace does not carry), costs
  SIGNAL_DELAY_S. From the trace alone a signalised trail crossing whose signal is on the
  road's stop lines or its centre node was a 30 s give-way, where the junction model priced
  it as signalised (hunt J5, 2026-11-08);
- one where the rider, going straight on, crosses a road as busy as their own or busier
  (an arm on each side), turns onto such a road where their own does not go on ahead, or
  crosses or comes out onto any road from a path, makes the rider give way: on the
  District's and Maryland's residential grids most such crossings are stop signs. Giving
  way to a neighbourhood street costs STOP_DELAY_S; to a busier road, which does not stop
  for the rider, more (GIVE_WAY_DELAY_S), the wait for a gap in its traffic (the owner,
  2026-10-20: "a stop sign against a busy street without one probably costs more"); where
  the junction model reads an all-way stop (`all_way`: `intersections.all_way_points`), the
  busier road stops too, and giving way to it is one stop, STOP_DELAY_S;
- one where the rider is on the busier road (a side road joining from one side, a turn off
  their own road onto a street no busier at a T, a turn off onto a quieter street), or
  only meets driveways, parking aisles and service roads, costs nothing.

A path beside a road (the map's `roadside`, or a ridden sidewalk), a separately mapped or
centre-running cycle track included, takes the priority of the road it runs beside (the
caller's `beside`, by junction point: `core.routing.beside_ranks` reads that road from
`/locate`, or from a road at the node that runs within AHEAD_DEG of the path either way,
`beside_rank_at`). Its side streets then cost what they cost a rider on that road, at a
signal it waits the along wait, and riding straight back into that road is no give-way (the
owner, 2026-12-12: Fast rode Pennsylvania Avenue NW and 14th St NW beside their cycle tracks,
"with the same light cycle", as the tracks were timed giving way at every side street and at
the cross-street signals' side-street wait). A timing correction: the numbers are as they
were. A park trail, and a roadside path whose road is not read, gives way as above.

In the District a rider may treat a stop sign as a yield sign (the owner, 2026-10-20: "in
low stress neighborhood roads in DC, bikes aren't required to stop at stop signs if there's
no cross traffic"; DC's Safer Streets Amendment Act of 2022), and in Delaware (21 Del. C.
4196A(c), where the road crossed has two lanes or fewer; the lanes are not checked here). So
where the road given way to is a neighbourhood street (unclassified or residential) and the
law allows it (the caller's `rolls`), the stop is a slow-and-roll at YIELD_DELAY_S. Maryland
has no such rule, and a busier road crossed is a full stop: there is cross traffic.

Junctions that cost something and lie within MERGE_M of the first of them along the route
are one stop (a divided road's two carriageways, a signal's stop line and its junction):
the dearest of them counts, or the signal's wait where one of them is a signal (a divided
road's second carriageway is not mapped with a signal of its own); two signals within
SIGNAL_MERGE_M are one wait, as the junction model reads one junction. Junctions that cost
nothing (a driveway, a way split) neither start nor stretch such a run, so a street with a
driveway every few metres still counts each of its stop signs.

Signals outside the major cities (the owner, 2026-11-08: "along stroads that you'd find in
many of the suburbs, the light cycles are a lot longer than what you'd find in DC"). In the
owner's rides, the stopped time at a red was a median of 19 s at 4 signals on the
District's and Baltimore's grids, 52 s at 21 suburban signals, and 66 s (mean 68 s) at the 16
where the rider crossed a big suburban road; arrivals on green do not show, so the wait per
arrival there is inferred at about 45 to 55 s. He chose (`signal_wait`), outside the
major cities (`core.city_limits`, the caller's `suburban`):

- crossing or turning onto a trunk or primary road, or one the junction model reads with 4 or
  more lanes or a speed of 40 mph or more (`big`), SUBURBAN_BIG_SIGNAL_S;
- any other signal, a secondary road crossed and riding along the big road through its own
  signals included, SUBURBAN_SIGNAL_S (the owner, later the same day: "I don't think there
  are many 15 second suburban signals. Never really encountered one. 30 is probably more
  realistic. Cities do have quicker signal changes.").

In the cities the wait is measured from the owner's rides at the District's signals
(2026-11-13; "Use the values from real data"), by the busiest road at the signal, the
rider's own included, and by what the rider does there: riding along that road, or
crossing or turning onto it from a side street ("Calmer streets often have lower signal
priority"). The ranking counts the wait at a red, the median stop (CITY_RED_S); the time
shown is the average per pass, green passes included (CITY_PASS_S), since he stopped at
about 42% of big-road crossings and 21% of passes riding along one. Both are scaled by the
ride-time setting (`when`, CITY_HOUR_FACTOR, measured: night 0.68, a weekday about 1.15,
the weekend 1.01; the owner, 2026-11-13, "make sure to add a time of day penalty").

Outside the cities the waits at a red are as above, and the time shown is the average per
pass in a year of his rides (SUBURBAN_PASS_S, about 9,000 passes; "sometimes the light is
green"); his choice of 2026-11-08 ("Averages for time, reds for choice"). The suburbs'
passes did not run shorter early, so they take no ride-time factor.

The time shown is those seconds. When routes are ranked a suburban signal's wait counts
SUBURBAN_SIGNAL_WEIGHT times ("I'd probably double A, with a 2x penalty but keep those
numbers. There's a 'pain' factor to waiting at busy roads"); a city's counts once.

Beg buttons (the owner: "They aren't very common in DC, but they are definitely frustrating
elsewhere"). A suburban signal where the rider crosses or turns onto a big or secondary road
from a path, a sidepath, a trail or a minor road (unclassified, residential, service) is read
as actuated, and so is any signal whose crossing the map tags `button_operated=yes` where the
rider is on the crossing or the path (`buttons`, the ways' OSM ids). Such a crossing ranks as
BUTTON_RANKED_S of waiting ("something like a 2 minute wait, still not as bad as a stop sign
across the same road"; "If there are cars waiting, then it wouldn't, but we should penalize
those"), held below what giving way at a stop sign across the same road costs the ranking
(`stop_extra_s`, from the junction model); its time shown stays the signal's measured wait.
Ride no longer says anything at one, and since 2026-11-10 none of this is priced
(`BUTTONS_PRICED` is off): the owner, "Remove the 'push button' to cross. It generally only
gets the ones that are on timers", then chose to drop the ranking's penalty too. A button
crossing ranks as the plain signal it is read as.
On Road Bike's weight it counts ROAD_BIKE_BUTTON_S, held below two-thirds of that stop sign
(the owner: "Call that 10 minutes on a road bike in pain level. ... Just make sure it's less
than half a stop sign against an uncontrolled busy road", then, told half a stop sign could
fall under a plain signal, "make it 2/3 of one"); the order stays a plain signal, then the
button, then that stop sign. Tandem takes that price too, by the owner's decision, not by its
2x wait weight (2026-11-08: "That should be at the 10x. It's really obnoxious to try to
navigate to a button on a tandem."): the ride types are named
(`presets.ROAD_BIKE_BUTTON_RIDES`, passed in as `road_bike_buttons`); any other ride type,
whatever its wait weight, ranks a button by the usual stacked rule (at 2x, held at 5x the wait
at a red). Above a wait weight of 1 (Road Bike, Tandem) any signal ranks below the stop sign
across the same road (Claude's default, `ranked_s`).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from .intersections import (
    MERGE_WITHIN_M,
    Movement,
    RaterRating,
    rater_at,
    time_factor,
)
from .trace_junctions import NOT_A_ROAD_USES, PATH_USES, RawJunction

# One full stop and the speed built up again. Our default, 8 s: Fajans and Curry's 14.2 to
# 10.9 mph at one stop every 530 ft against one every 2,800 ft (see the docstring) is about
# 9.5 s a stop (it was misread as 7.6 s until the methodology audit's check, 2026-11-13).
# CITY_PASS_S and SUBURBAN_PASS_S include it for the share of passes that stopped.
STOP_DELAY_S = 8.0
# A full stop by the rider's pace (the route-fitness review of 2026-12-10, finding 2: "a rider
# at speed loses more than a slow one at each stop"). Braking to a stop from v and picking up
# to v again loses v/2b + v/2a against riding on (the kinematics YIELD_DELAY_S and the turns'
# lost seconds use: 1.5 m/s/s braking, 0.8 m/s/s pick-up, inferred, not measured), so the
# seconds grow with the pace: STOP_DELAY_S is the stop at STOP_REFERENCE_KMH, Default's
# 11.2 mph (18 km/h, the pace the 8 s was set for; our default), and a ride planned faster or
# slower loses about 0.27 s more or less for each km/h (Road Bike at 15.5 mph: 9.9 s; a
# rider who set 20 mph: 11.7 s; Cargo at 8.7 mph: 6.9 s). On every wait that holds a full
# stop with no signal: a stop sign, and giving way to a busier road. Not a stop rolled as a
# yield, and not a signal, whose seconds are measured passes.
STOP_BRAKE_MS2 = 1.5
STOP_PICKUP_MS2 = 0.8
STOP_REFERENCE_KMH = 18.0


def stop_speed_extra_s(speed_kmh: float | None) -> float:
    """What a full stop costs a ride planned at `speed_kmh` over STOP_DELAY_S (less, where
    slower than STOP_REFERENCE_KMH); 0 where the pace is not known."""
    if not speed_kmh:
        return 0.0
    per_ms = 1.0 / (2.0 * STOP_BRAKE_MS2) + 1.0 / (2.0 * STOP_PICKUP_MS2)
    return round((speed_kmh - STOP_REFERENCE_KMH) / 3.6 * per_ms, 1)


# A signal: the average wait for a rider arriving at random, red squared over twice the
# cycle (Webster's uniform delay with no queue), at a 100 s cycle with 50 s of red, is
# 12.5 s, and the half of arrivals that meet red also lose a stop (half of STOP_DELAY_S):
# about 16.5 s, rounded down to 15. The junction model's own price; the wait at a signal is
# `signal_wait`'s.
SIGNAL_DELAY_S = 15.0
# A city signal (`core.city_limits`) from the owner's rides, measured
# at DC's signals on 2026-11-13: 92,843 junction passes in 2,330 rides, of them 34,156
# straight through a signal (reports/ride-check/junction-test/junction-waits-by-band.csv,
# outside the repository; the scripts are in reports/ride-check/code). Split by what the
# rider does there, True crossing or turning onto a busier road from a side street, False
# riding along the busiest road (its own green comes first), and by the busiest road,
# (big: trunk or primary, or 4+ lanes, or 40 mph+; secondary; any other).
#
# The wait at a red, as the ranking counts it: the median stop, when he stopped (more than
# 3 s within 40 m). Crossing a big road 29 s (IQR 17-44, 474 junctions), riding along one 25 s
# (13-39, 914 junctions); a secondary road 21 s and 20 s; any other 20 s. Until 2026-11-13
# these were 30, 15 and 20 s from 4 signals, and then the stop-rate split was applied to
# them as well, giving 41.4 s and 19.2 s, which no red measured (the methodology audit,
# area 07, 2.3).
CITY_RED_S = {True: (29.0, 21.0, 20.0), False: (25.0, 20.0, 20.0)}
# The time shown: the average per pass, green passes included, plus STOP_DELAY_S for the
# share that stopped. Crossing a big road he stopped at 42% of passes, riding along it 21%; a
# secondary road 39% and 19%; any other 28% both ways (only 118 crossings).
CITY_PASS_S = {True: (16.9, 13.3, 8.6), False: (7.8, 6.4, 9.4)}
# The ride-time setting (`routemaker.ridetime`) on a city signal's time shown and its red: the
# same passes' average by setting over the average of all, the mix of signals held fixed.
# Night 0.68; the weekday, rush or not, about 1.15; the weekend 1.01. One factor for every
# city signal. The owner, 2026-11-13: "make sure to add a time of day penalty like we had
# earlier"; the methodology audit (area 07, 2.6) found the earlier factors were the stress
# model's (0.5, 1.25, 0.85) reused, not measured waits.
CITY_HOUR_FACTOR = {
    None: 1.0,
    "night": 0.68,
    "weekday_rush": 1.14,
    "weekday_offpeak": 1.15,
    "weekend": 1.01,
}
SUBURBAN_PASS_S = (24.0, 15.0, 10.0)
# The wait at a red outside the major cities, as the ranking counts it before the suburban
# weight (see the docstring; the owner's rides and his choices of 2026-11-08):
# crossing or turning onto a big road (trunk or primary, or 4+ lanes, or 40 mph+), and every
# other suburban signal, riding along the big road included ("I don't think there are many
# 15 second suburban signals. Never really encountered one. 30 is probably more realistic.
# Cities do have quicker signal changes.").
SUBURBAN_BIG_SIGNAL_S = 45.0
SUBURBAN_SIGNAL_S = 30.0
# How many times a suburban red's wait counts when routes are ranked: the owner's "pain"
# factor at busy roads. A city's red counts once.
SUBURBAN_SIGNAL_WEIGHT = 2.0
# The most a wait counts in the ranking, the ride type's wait weight and the suburban weight
# (or a button's two minutes) stacked, as a multiple of the wait at a red (a signal's) or of
# the wait shown (any other): Road Bike's 3x on a suburban signal's 2x would be 6x (the
# owner, 2026-11-08: "Maybe go to 5. People prefer free flow on road bikes."). A city signal
# stays at Road Bike's 3x.
MAX_STACKED_WEIGHT = 5.0
# Whether a beg-button crossing is priced at all (see the docstring). Off since the owner's
# word of 2026-11-10: the buttons read (inferred, and the map's `button_operated` tags) were
# mostly signals on timers ("It generally only gets the ones that are on timers"), so the
# ranking's penalty went with Ride's cue, and every such crossing ranks as a plain signal.
# The rule below is kept, switched off, in case better button data turns up.
BUTTONS_PRICED = False

# A crossing read as needing a beg button (see the docstring), as the ranking counts it: two
# minutes of waiting, held below a stop sign across the same road (`signal_wait`).
BUTTON_RANKED_S = 120.0
# How far below that stop sign's price a button crossing is held (seconds of waiting).
BUTTON_BELOW_STOP_S = 1.0
# A button crossing at Road Bike's wait weight (`ranked_s`), as weighted seconds of waiting
# (the 3x included, in place of BUTTON_RANKED_S and the 5x stacked cap): the owner,
# 2026-11-08, "Call that 10 minutes on a road bike in pain level. Most people are clipped
# in and riding on the road so it would really suck. Just make sure it's less than half a
# stop sign against an uncontrolled busy road." Run shares Road Bike's wait weight, and so
# this. Tandem takes it too, at its own 2x (the owner, 2026-11-08: "That should be at the 10x.
# It's really obnoxious to try to navigate to a button on a tandem."). Which ride types take it
# is named (`presets.ROAD_BIKE_BUTTON_RIDES`), never read from the wait weight.
ROAD_BIKE_BUTTON_S = 600.0
# The share of the stop sign across the same road, at that weight, a Road Bike button is
# held below (the owner, 2026-11-08, told half a stop sign could fall under a plain signal:
# "make it 2/3 of one"). Where that share is no dearer than the plain light, the light is
# held 2 s below it and the button 1 s below it (`ranked_s`).
ROAD_BIKE_BUTTON_STOP_SHARE = 2.0 / 3.0
# The classes a suburban signal's big-road wait is for, and the secondary road a beg button is
# also read at (ranks).
BIG_SIGNAL_MAX_RANK = 2
SECONDARY_SIGNAL_RANK = 3
# A rider arriving on a road this quiet or quieter (unclassified, residential, a service road,
# a path) at a suburban signal on a big or secondary road is read as needing its button.
BUTTON_MIN_OWN_RANK = 5
# Giving way to a road busier than a neighbourhood street, which does not stop for the
# rider, by the busiest such road's rank (`ROAD_RANK`): the wait for a gap in its traffic
# and the stop. The Highway Capacity Manual's levels of service for a two-way-stop
# approach (HCM 6th ed., Exhibit 20-2: A up to 10 s of control delay, B 10-15, C 15-25,
# D 25-35) put a minor street meeting light traffic near 10 s and one meeting an arterial
# at its busier hours at 25 s or more; these are one value per class, through the day.
# Inferred from those bands, not measured on riders.
GIVE_WAY_DELAY_S = {0: 30.0, 1: 30.0, 2: 30.0, 3: 20.0, 4: 12.0}
# How far off the rider's own heading another road may leave the node and still be their
# own road going on ahead (degrees).
AHEAD_DEG = 30.0
# A stop taken as a yield: slowing from about 12 to 5 mph and back loses about 1.7 s by the
# kinematics alone (1.5 m/s/s braking, 0.8 m/s/s pick-up), and Fajans and Curry's energy
# count (rolling through at 5 mph saves about a quarter of a full stop's energy) puts it
# near 6 s at a steady effort; between the two. Inferred, not measured.
YIELD_DELAY_S = 4.0
# The quietest road a stop taken as a yield is still a full stop for: busier than this is cross
# traffic (Valhalla's tertiary and up).
ROLL_MAX_BUSY_RANK = 5
# Junctions this close along the route are one stop (metres): a divided road's median is
# rarely wider, and a signal's stop line sits 7 to 30 m before its junction.
MERGE_M = 35.0
# Two signals this close along the route are one wait (metres): the junction model's own
# reach for one junction's nodes (`intersections.MERGE_WITHIN_M`, a divided road's two
# carriageways), which wide suburban medians (US 1, US 29, MD 3 class) reach past MERGE_M.
SIGNAL_MERGE_M = MERGE_WITHIN_M

# Valhalla's road classes from the busiest down. A class not listed (None, a path's
# "service_other") ranks below every road.
ROAD_RANK = {
    "motorway": 0,
    "trunk": 1,
    "primary": 2,
    "secondary": 3,
    "tertiary": 4,
    "unclassified": 5,
    "residential": 6,
}
# A road the rider meets that never makes them give way: driveways, alleys and parking
# aisles are Valhalla's "service_other" class.
_NO_RANK = len(ROAD_RANK)
NO_RANK = _NO_RANK


def _rank(road_class: str | None) -> int:
    return ROAD_RANK.get(road_class or "", _NO_RANK)


def road_rank(road_class: str | None) -> int:
    """A road class's rank (ROAD_RANK); NO_RANK for any other."""
    return _rank(road_class)


def _angle_off(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def _parallel(a: float | None, b: float | None) -> bool:
    """Two headings run along one line, either way, within AHEAD_DEG."""
    if a is None or b is None:
        return False
    off = _angle_off(a, b)
    return min(off, 180.0 - off) <= AHEAD_DEG


def parallel(a: float | None, b: float | None) -> bool:
    """Two headings (degrees) run along one line, either way, within AHEAD_DEG; False where
    either is not known."""
    return _parallel(a, b)


def beside_rank_at(junction: RawJunction) -> int | None:
    """The rank of the road a rider on a path runs beside, where it meets the node: a road
    there (an arm, or the road the rider merges into) whose heading is within AHEAD_DEG of
    the path's own, either way, the busiest of them; None where no road at the node runs so
    (a separately mapped cycle track crosses its side streets at nodes of its own, and the
    road beside is read from the router's `/locate` instead: `core.routing.beside_ranks`)."""
    if junction.in_use not in PATH_USES:
        return None
    path = junction.in_heading
    ranks = []
    if len(junction.other_headings) == len(junction.others):
        for (use, _one_way), cls, heading in zip(
            junction.others, junction.other_classes, junction.other_headings, strict=False
        ):
            if use not in NOT_A_ROAD_USES and _rank(cls) < _NO_RANK and _parallel(heading, path):
                ranks.append(_rank(cls))
    if (
        junction.out_use not in PATH_USES
        and _rank(junction.out_class) < _NO_RANK
        and _parallel(junction.out_heading, path)
    ):
        ranks.append(_rank(junction.out_class))
    return min(ranks) if ranks else None


def _beside(junction: RawJunction, beside: int | None) -> int | None:
    """`beside` where the rider arrives on a path (a path beside a road takes the road's
    priority, the owner, 2026-12-12: a cycle track "with the same light cycle" as the road
    beside it); None elsewhere."""
    if beside is None or junction.in_use not in PATH_USES or beside >= _NO_RANK:
        return None
    return beside


def _straight_on(junction: RawJunction, beside: int | None = None) -> bool:
    """Straight on along one road (OSM often splits a street into ways at a junction); on a
    path beside a road (`beside`), straight on along the path or back into that road."""
    if junction.movement is not Movement.STRAIGHT:
        return False
    if beside is not None:
        return junction.out_use in PATH_USES or _rank(junction.out_class) == beside
    return junction.in_way == junction.out_way or junction.in_class == junction.out_class


def delay_at(
    junction: RawJunction, rolls: bool = False, beacon: bool = False, beside: int | None = None
) -> float:
    """The seconds a rider loses at one junction (see the module docstring); `rolls`: a
    stop sign there may be taken as a yield (`core.routing.stop_as_yield`); `beacon`: the
    map's signal there is a known flashing beacon, so the rider gives way as at a stop sign;
    `beside`: the rank of the road the rider's path runs beside here (`beside_rank_at`,
    `core.routing.beside_ranks`), whose priority a rider arriving on that path takes: a side
    street costs what it costs on that road, and riding straight back into it is no give-way.
    None: a path gives way to every road it crosses or comes out onto, as before."""
    beside = _beside(junction, beside)
    arms = [
        _rank(cls)
        for (use, _one_way), cls in zip(junction.others, junction.other_classes, strict=False)
        if use not in NOT_A_ROAD_USES and _rank(cls) < _NO_RANK
    ]
    from_path = junction.in_use in PATH_USES
    to_path = junction.out_use in PATH_USES
    out = _NO_RANK if to_path else _rank(junction.out_class)
    if junction.signal and not beacon and junction.others:
        # Before the arms: a signal whose only other arms are a service road's or a trail's
        # (a shopping-centre entrance, a trail crossing the rider's road) stops the rider on
        # the road as any signal does. Read after them, the rider along a suburban stroad was
        # timed through every signalised entrance for nothing (the 2026-11-08 hunt, J2-5).
        return SIGNAL_DELAY_S
    if beside is None:
        if not arms:
            # No road crosses here: a way's end, or only driveways, paths and service roads
            # meet the route. A path coming out onto a road still gives way to it.
            return _stop(out, rolls) if from_path and out < _NO_RANK else 0.0
        if from_path:
            # A path crossing a road or coming out onto one gives way to it (a park trail; a
            # path beside a road whose road is not known).
            return _stop(min(out, *arms), rolls)
    # A road, or a path beside one (`beside`) read as that road.
    own = _rank(junction.in_class) if beside is None else beside
    straight_on = _straight_on(junction, beside)
    if straight_on:
        # Straight on along one road (OSM often splits a street into ways at a junction):
        # the rider gives way only where a road as busy as their own or busier crosses it,
        # an arm on each side; a side road joining from one side (a T) does not stop them.
        given_way = [rank for rank in arms if rank <= own]
        if len(given_way) < 2:
            return 0.0
        return _stop(min(given_way), rolls)
    if beside is not None:
        # Leaving a path beside a road by a turn is no longer riding with that road (#1686):
        # onto a path or a crosswalk where a road as busy as the one beside meets the node
        # (across that road), the rider gives way to it; a left turn onto a road gives way
        # as a path coming out onto a road always did.
        if out >= _NO_RANK and any(rank <= beside for rank in arms):
            return _stop(min(arms), rolls)
        if junction.movement is Movement.LEFT and out < _NO_RANK:
            return _stop(min([out, *arms]), rolls)
    # A turn, or straight on onto another road: giving way where the road joined is as
    # busy as the rider's own or busier; turning off onto a quieter one costs nothing here.
    if out > own:
        return 0.0
    if out == own and not _crossed(junction, own):
        # Turning off a road that goes on ahead onto one no busier, with nothing else
        # as busy at the node (a T): the rider is on the through road and does not stop.
        return 0.0
    return _stop(min([out, *arms]), rolls)


def _crossed(junction: RawJunction, own: int) -> bool:
    """Whether a road as busy as the rider's own, other than their own going on ahead,
    meets the node: a junction whose roads carry no headings counts as crossed."""
    if len(junction.other_headings) != len(junction.others) or junction.in_heading is None:
        return True
    for (use, _one_way), cls, heading in zip(
        junction.others, junction.other_classes, junction.other_headings, strict=False
    ):
        if use in NOT_A_ROAD_USES or _rank(cls) > own:
            continue
        if heading is None:
            return True
        off = abs((heading - junction.in_heading + 180.0) % 360.0 - 180.0)
        if not (off <= AHEAD_DEG and _rank(cls) == own):
            return True
    return False


def _stop(busiest_rank: int, rolls: bool) -> float:
    """Giving way where the busiest road given way to has this rank: the wait for a gap
    where it is busier than a neighbourhood street (GIVE_WAY_DELAY_S), else a yield where the
    law allows one (`rolls`) and a full stop elsewhere."""
    if busiest_rank in GIVE_WAY_DELAY_S:
        return GIVE_WAY_DELAY_S[busiest_rank]
    return YIELD_DELAY_S if rolls and busiest_rank >= ROLL_MAX_BUSY_RANK else STOP_DELAY_S


@dataclass(frozen=True)
class SignalWait:
    """A signal's wait (`signal_wait`): the seconds shown, the seconds the ranking counts,
    and whether the rider is read as needing to press its button."""

    seconds: float
    ranked_s: float
    button: bool = False
    # The wait at a red, which MAX_STACKED_WEIGHT is a multiple of.
    red_s: float | None = None
    # A stop sign across the same road, as the ranking counts it at 1x: its give-way wait
    # plus the junction model's price for it over the signal (`signal_wait`'s
    # `stop_extra_s`); None where that is not known.
    stop_s: float | None = None
    # The signal's own ranked wait, as if it needed no button (`ranked_s` on Road Bike).
    signal_ranked_s: float | None = None
    # A light a button is read at for some rider (a suburban crossing of a big or secondary
    # road, or a rider on a crossing or a path), where a plain light ranks below the button
    # on Road Bike (`_signal`).
    button_light: bool = False


# Valhalla's `use` of the ways a rider on a crossing or a path is on (`buttons`).
_CROSSING_USES = PATH_USES | {"pedestrian_crossing"}


def _own_rank(junction: RawJunction, beside: int | None = None) -> int:
    """The rank of the way the rider arrives on: a path, a trail or a crossing ranks below
    every road, but a path beside a road (`beside`, `delay_at`) ranks as that road."""
    beside = _beside(junction, beside)
    if beside is not None:
        return beside
    if junction.in_use in _CROSSING_USES:
        return _NO_RANK
    return _rank(junction.in_class)


def signal_crossed_rank(junction: RawJunction, beside: int | None = None) -> int | None:
    """The rank of the busiest road the rider crosses or turns onto at a signal, of the
    roads as busy as their own or busier, their own road going on ahead left out; None
    where they ride along the busier road (a side road joining, a turn off it onto a
    quieter one) or meet no road. `beside`: the rank of the road the rider's path runs
    beside (`delay_at`), which is then their own road, ahead or behind them."""
    beside = _beside(junction, beside)
    own = _own_rank(junction, beside)
    headed = len(junction.other_headings) == len(junction.others)
    ranks: list[int] = []
    for i, ((use, _one_way), cls) in enumerate(
        zip(junction.others, junction.other_classes, strict=False)
    ):
        rank = _rank(cls)
        if use in NOT_A_ROAD_USES or rank >= _NO_RANK or rank > own:
            continue
        heading = junction.other_headings[i] if headed else None
        if rank == own and heading is not None and junction.in_heading is not None:
            if beside is not None:
                if _parallel(heading, junction.in_heading):
                    # The road the rider's path runs beside.
                    continue
            elif _angle_off(heading, junction.in_heading) <= AHEAD_DEG:
                # The rider's own road going on ahead.
                continue
        ranks.append(rank)
    straight_on = _straight_on(junction, beside)
    out = _NO_RANK if junction.out_use in _CROSSING_USES else _rank(junction.out_class)
    if not straight_on and out <= own and out < _NO_RANK:
        ranks.append(out)
    return min(ranks) if ranks else None


def signal_wait(
    junction: RawJunction,
    suburban: bool = False,
    big: bool = False,
    tagged_button: bool = False,
    stop_extra_s: float | None = None,
    when: str | None = None,
    own_big: bool = False,
    beside: int | None = None,
) -> SignalWait:
    """The wait at one signal (see the module docstring). `suburban`: it lies outside the
    major cities (`core.city_limits`); `big`: the junction model reads a
    road crossed or joined there with 4 lanes or more or at 40 mph or more
    (`intersections.big_signal_points`); `tagged_button`: the map tags a way the rider
    arrives or leaves on `button_operated=yes`; `stop_extra_s`: what the junction model
    charges the ranking for a stop sign there over the signal, as seconds of waiting
    (None: not known, and the button crossing is not held below it); `when`: the ride-time
    setting (`routemaker.ridetime`), which the cities' time shown is read by; `own_big`: the
    junction model reads the rider's own road there with 4 lanes or more or at 40 mph or
    more (`intersections.own_big_signal_points`), which counts in the busiest road the time
    is read by, never in the suburban big-road red (which is for crossing or joining one);
    `beside`: the rank of the road the rider's path runs beside (`delay_at`), whose wait the
    path takes: riding along it through its own signal, the along wait.

    The ranked wait here is at 1x: a suburban signal keeps its 2x even above the stop sign
    across the same road. Above 1x `ranked_s` holds it below that stop sign (hunt J2-4)."""
    beside = _beside(junction, beside)
    own = _own_rank(junction, beside)
    crossed = signal_crossed_rank(junction, beside)
    # Crossing or turning onto a big road, or onto a secondary one: the crossings a beg
    # button is read at, where the rider comes from a path or a minor road.
    onto_big = crossed is not None and (crossed <= BIG_SIGNAL_MAX_RANK or big)
    onto_busy = onto_big or crossed == SECONDARY_SIGNAL_RANK
    busiest = _busiest(own, crossed, big or own_big)
    if suburban:
        # No ride-time factor: the suburbs' passes did not run shorter early, and there are
        # too few to measure one (the methodology audit, area 07, 2.6).
        red = SUBURBAN_BIG_SIGNAL_S if onto_big else SUBURBAN_SIGNAL_S
        seconds = SUBURBAN_PASS_S[busiest]
        ranked = red * SUBURBAN_SIGNAL_WEIGHT
    else:
        # Crossing or turning onto a road busier than the rider's own (or one the junction
        # model reads as big where the rider's own is not); riding along it otherwise, a
        # road as busy as the rider's own crossed included, as the passes were counted.
        crossing = crossed is not None and (crossed < own or (big and not own_big))
        red = city_red_s(busiest, crossing, when)
        seconds = city_pass_s(busiest, crossing, when)
        ranked = red
    stop = None
    if stop_extra_s is not None and crossed is not None:
        # A stop sign across the same road: its give-way wait, plus the junction model's
        # price for it over the signal's, both as the ranking counts them. Only where the
        # rider crosses or joins a road: riding along the busier road (a turn off it, a side
        # road joining) there is no stop sign across a road to hold the light below, and a
        # plain stop plus the model's extra there had ranked a Road Bike light at a right
        # turn off a suburban primary at about half of Default's (the 2026-11-08 hunt, J3-1).
        stop = _stop(crossed, False) + stop_extra_s
    if not BUTTONS_PRICED:
        # A plain signal: no button, and no Road Bike hold below one (`_signal`).
        return SignalWait(seconds, ranked, False, red, stop, ranked, False)
    inferred = suburban and onto_busy and own >= BUTTON_MIN_OWN_RANK
    on_crossing = junction.in_use in _CROSSING_USES or junction.out_use in _CROSSING_USES
    button_light = (suburban and onto_busy) or on_crossing
    if not (inferred or (tagged_button and on_crossing)):
        return SignalWait(seconds, ranked, False, red, stop, ranked, button_light)
    pressed = BUTTON_RANKED_S
    if stop is not None:
        pressed = min(pressed, stop - BUTTON_BELOW_STOP_S)
    # Never below the signal's own wait as ranked: a button does not make a light quicker.
    return SignalWait(seconds, max(pressed, ranked), True, red, stop, ranked, True)


def hour_factor(when: str | None, suburban: bool = False) -> float:
    """The ride-time factor on a give-way wait as the ranking counts it, giving way to a road
    busier than a neighbourhood street (a city signal has its own measured factor,
    CITY_HOUR_FACTOR): the junction model's
    (`intersections.time_factor`; rush hour x1.25, weekend x0.85, night x0.5 in the cities
    and x0.85 outside them, 1.0 off-peak or with no setting). The owner, 2026-11-13, choosing
    the split signals: "make sure to add a time of day penalty like we had earlier"."""
    return time_factor(when, urban=not suburban)


def _give_way_ranked(
    cost: float,
    when: str | None,
    suburban: Callable[[float, float], bool] | None,
    here: tuple[float, float],
) -> float:
    """A junction's wait with no signal as the ranking counts it: giving way to a busy road
    (more than a stop's STOP_DELAY_S) by the hour (`hour_factor`); a quiet street's stop or
    yield is not scaled, as the junction model's are not. `suburban` is asked only where a
    ride time is set, at night, where its answer can change the factor."""
    if when is None or cost <= STOP_DELAY_S:
        return cost
    outside = when == "night" and suburban is not None and suburban(*here)
    return round(cost * hour_factor(when, outside), 1)


def city_red_s(busiest: int, crossing: bool, when: str | None = None) -> float:
    """A city signal's wait at a red, as the ranking counts it: `busiest` 0 big, 1
    secondary, 2 any other; `crossing`: the rider crosses or turns onto the busier road
    rather than riding along it; `when`: the ride-time setting (CITY_HOUR_FACTOR)."""
    return round(CITY_RED_S[crossing][busiest] * CITY_HOUR_FACTOR.get(when, 1.0), 1)


def city_pass_s(busiest: int, crossing: bool, when: str | None = None) -> float:
    """A city signal's time shown, the average per pass, read as `city_red_s` is."""
    return round(CITY_PASS_S[crossing][busiest] * CITY_HOUR_FACTOR.get(when, 1.0), 1)


def _busiest(own: int, crossed: int | None, big: bool) -> int:
    """The busiest road at a signal, the rider's own included, as the passes were counted
    by it: 0 big, 1 secondary, 2 any other. `big`: a road there, the rider's own included
    (`signal_wait`'s `big` or `own_big`), has 4 lanes or more or a speed of 40 mph or more."""
    busiest = own if crossed is None else min(crossed, own)
    if big or busiest <= BIG_SIGNAL_MAX_RANK:
        return 0
    return 1 if busiest == SECONDARY_SIGNAL_RANK else 2


@dataclass(frozen=True)
class Wait:
    """One run's wait (`waits`): where along the traced route it begins (metres) and its
    node, the seconds shown and the seconds the ranking counts, and whether the rider is
    read as needing to press a signal's button there."""

    m: float
    lon: float
    lat: float
    seconds: float
    ranked_s: float
    button: bool = False
    # A signal's wait at a red (`SignalWait.red_s`); None: the wait shown is the base.
    red_s: float | None = None
    # The run's signal's stop sign across the same road and own ranked wait
    # (`SignalWait.stop_s`, `signal_ranked_s`), for `ranked_s`.
    stop_s: float | None = None
    signal_ranked_s: float | None = None
    # The run's signal is a light a button is read at for some rider (`SignalWait`).
    button_light: bool = False
    # Where along the route, and at which node, the run's button signal is (metres, lon,
    # lat): `m`, `lon` and `lat` are the run's first junction, which can be a stop line or
    # the other carriageway short of it (the signal review of 2026-11-08). None: no button.
    button_at: tuple[float, float, float] | None = None


def beside_of(
    junction: RawJunction, beside: Mapping[tuple[float, float], int] | None
) -> int | None:
    """The rank of the road a rider arriving on a path runs beside at `junction`, by its point
    in `beside` (the caller's: only a path the map reads as beside a road is in it); None
    where it is not."""
    if not beside or junction.in_use not in PATH_USES:
        return None
    return beside.get((junction.lon, junction.lat))


def waits(
    junctions: Iterable[RawJunction],
    rolls: Callable[[float, float], bool] | None = None,
    beacon: Callable[[float, float], bool] | None = None,
    signals: Collection[tuple[float, float]] = (),
    suburban: Callable[[float, float], bool] | None = None,
    big: Collection[tuple[float, float]] = (),
    buttons: Collection[int] = (),
    stop_extra_s: Mapping[tuple[float, float], float] | None = None,
    when: str | None = None,
    own_big: Collection[tuple[float, float]] = (),
    speed_kmh: float | None = None,
    beside: Mapping[tuple[float, float], int] | None = None,
    all_way: Collection[tuple[float, float]] = (),
) -> list[Wait]:
    """Each run's wait: each junction's `delay_at`, the costing junctions within MERGE_M of
    the first of a run counted once, at the dearest or, where one of them is a signal, at
    the signal's wait (`signal_wait`; the run's dearest signal as ranked). `rolls(lon, lat)`
    says where a stop sign may be taken as a yield, `beacon(lon, lat)` where a mapped signal
    is a known flashing beacon (the junction model's beacon list), `suburban(lon, lat)`
    where a signal lies outside the major cities (`core.city_limits`); None: nowhere. Each
    is asked only where its answer can change the cost. `signals`: the points of the
    junctions the junction model reads as signalised (`intersections.signal_points` of the
    route's events), a signal there as on the node; `big`: those it reads a big road at
    (`intersections.big_signal_points`); `buttons`: the OSM ways the map tags
    `button_operated=yes`; `stop_extra_s`: by signal point, what a stop sign there would
    cost the ranking over the signal, as seconds of waiting (`intersections.stop_extra_ft`);
    `when`: the ride-time setting the cities' signal times are read by (`signal_wait`);
    `own_big`: the signal points where it reads the rider's own road as a big one
    (`intersections.own_big_signal_points`). A signal within SIGNAL_MERGE_M of a run with a
    signal joins it: the junction model's one junction (`intersections.MERGE_WITHIN_M`).
    The ride's arrival times place each wait where it is (`routemaker.time_marks`).
    `speed_kmh`: the pace the ride is planned at on the flat, which a full stop's seconds
    grow with (`stop_speed_extra_s`); None: STOP_DELAY_S as it is. `beside`: by junction
    point, the rank of the road the rider's path runs beside there (`delay_at`;
    `core.routing.beside_ranks`); None, or a point not in it: a path as before. `all_way`:
    the points the junction model reads as all-way stops (`intersections.all_way_points`),
    where giving way to a busier road is a stop, STOP_DELAY_S, not the wait for a gap."""
    out: list[Wait] = []
    run: Wait | None = None
    run_signal: SignalWait | None = None
    # Where along the route the run's latest signal is (metres): SIGNAL_MERGE_M is measured
    # from it, not from the run's first junction, which can be a costing junction short of
    # the signal (the 2026-11-08 hunt, J3-3: a path coming out 15 m short of a divided
    # road's first carriageway had split its two signals into two waits and two button cues).
    run_signal_m = 0.0

    def signal_run(run: Wait, signal: SignalWait) -> Wait:
        return replace(
            run,
            seconds=signal.seconds,
            ranked_s=signal.ranked_s,
            red_s=signal.red_s,
            stop_s=signal.stop_s,
            signal_ranked_s=signal.signal_ranked_s,
            button_light=signal.button_light,
        )

    for junction in sorted(junctions, key=lambda j: j.m):
        here = (junction.lon, junction.lat)
        if not junction.signal and here in signals:
            junction = replace(junction, signal=True)
        is_beacon = junction.signal and beacon is not None and beacon(*here)
        road_beside = beside_of(junction, beside)
        cost = delay_at(junction, False, is_beacon, road_beside)
        if cost == STOP_DELAY_S and rolls is not None and rolls(*here):
            cost = delay_at(junction, True, is_beacon, road_beside)
        if cost > STOP_DELAY_S and here in all_way and not (junction.signal and not is_beacon):
            # Every approach stops: no gap to wait for, one stop (taken in full, District too).
            cost = STOP_DELAY_S
        if cost <= 0:
            continue
        signal = None
        if junction.signal and not is_beacon:
            signal = signal_wait(
                junction,
                suburban=suburban is not None and suburban(*here),
                big=here in big,
                tagged_button=bool(buttons)
                and (junction.in_way in buttons or junction.out_way in buttons),
                stop_extra_s=(stop_extra_s or {}).get(here),
                when=when,
                own_big=here in own_big,
                beside=road_beside,
            )
        button_at = (junction.m, *here) if signal is not None and signal.button else None
        if run is not None and (
            junction.m - run.m <= MERGE_M
            # A divided road's two carriageways, both signalised, whose nodes lie 35-45 m
            # apart along the trace: one crossing, as the junction model reads it (the
            # 2026-11-08 hunt, J2-2: two waits of 24 s shown and 120 ranked, and two
            # "Light may need a button press" cues, for one crossing of a suburban road).
            or (
                signal is not None
                and run_signal is not None
                and junction.m - run_signal_m <= SIGNAL_MERGE_M
            )
        ):
            if signal is not None:
                run_signal_m = junction.m
            if signal is not None and (
                run_signal is None
                or (signal.ranked_s, signal.seconds) > (run_signal.ranked_s, run_signal.seconds)
            ):
                run_signal = signal
            if run.button_at is None and button_at is not None:
                run = replace(run, button=True, button_at=button_at)
            if run_signal is not None:
                run = signal_run(run, run_signal)
            elif cost > run.seconds:
                ranked = _give_way_ranked(cost, when, suburban, here)
                run = replace(run, seconds=cost, ranked_s=ranked)
            continue
        if run is not None:
            out.append(run)
        run_signal = signal
        run_signal_m = junction.m
        # Giving way to a busy road ranks by the hour too (`hour_factor`); a quiet street's
        # stop or yield does not, as the junction model's quiet-street stops are not scaled.
        ranked = cost if signal is not None else _give_way_ranked(cost, when, suburban, here)
        run = Wait(junction.m, *here, cost, ranked)
        if signal is not None:
            run = replace(signal_run(run, signal), button=signal.button, button_at=button_at)
    if run is not None:
        out.append(run)
    extra = stop_speed_extra_s(speed_kmh)
    if extra:
        # A full stop with no signal (`red_s` None), shown and ranked alike.
        out = [
            replace(w, seconds=w.seconds + extra, ranked_s=w.ranked_s + extra)
            if w.red_s is None and w.seconds >= STOP_DELAY_S
            else w
            for w in out
        ]
    return out


# --- The raters' seconds (the 2026-11-19 junction run) ------------------------
#
# The raters gave each junction movement the seconds a rider loses there. Their waits run
# long against the measured ones (a signal crossed: median 30 s rated, 13.5 s on the owner's
# rides), so they are not used as they are: a wait the model times keeps the model's figure
# (measured in the cities, the owner's choices outside them) times the rated seconds over the
# median rated seconds of the same control and movement. The raters rank junctions within a
# class; the measured figures set the class (the owner, 2026-11-20: waits "scaled to your
# measured figures"). The ratio is held between RATER_RATIO_MIN and RATER_RATIO_MAX
# (Claude's default, unmeasured), so one rater's long guess cannot outweigh the measurements.
RATER_RATIO_MIN = 0.5
RATER_RATIO_MAX = 2.0


def rater_ratio(
    rater: RaterRating, move: str, medians: Mapping[tuple[str, str], float]
) -> float | None:
    """The rated seconds of `move` over the median of its control and movement, held in
    range; None where either is missing."""
    seconds = rater.delay(move)
    median = medians.get((rater.control, move))
    if seconds is None or not median:
        return None
    return min(max(seconds / median, RATER_RATIO_MIN), RATER_RATIO_MAX)


def _rater_move(junction: RawJunction, signal: bool, beside: int | None = None) -> str:
    """The raters' movement for a wait at `junction`: a left is `left`; at a signal
    (`signal`: the run is timed as one, a signal the junction model shares across the
    junction's nodes included), riding along the busiest road is `along`, read as the
    measured passes were counted (`signal_wait`); any other wait is crossing or joining a
    road (`cross`)."""
    if junction.movement is Movement.LEFT:
        return "left"
    if signal:
        crossed = signal_crossed_rank(junction, beside)
        if crossed is None or crossed >= _own_rank(junction, beside):
            return "along"
    return "cross"


def rater_scaled(
    found: Sequence[Wait],
    junctions: Iterable[RawJunction],
    raters: Sequence[RaterRating],
    medians: Mapping[tuple[str, str], float],
    beside: Mapping[tuple[float, float], int] | None = None,
) -> list[Wait]:
    """The waits with each one at a rated junction scaled by `rater_ratio`: its seconds
    shown and as ranked, and its red, alike. A run's first node can be a stop line or a
    divided road's near carriageway short of the rated node, so the run's nodes within
    MERGE_M of its start are read, nearest first."""
    if not raters or not medians:
        return list(found)
    ordered = sorted(junctions, key=lambda j: j.m)
    out = []
    for wait in found:
        ratio = None
        for junction in ordered:
            if junction.m < wait.m or junction.m - wait.m > MERGE_M:
                continue
            rater = rater_at(junction.lon, junction.lat, raters)
            if rater is not None:
                move = _rater_move(junction, wait.red_s is not None, beside_of(junction, beside))
                ratio = rater_ratio(rater, move, medians)
                break
        if ratio is None:
            out.append(wait)
            continue
        out.append(
            replace(
                wait,
                seconds=wait.seconds * ratio,
                ranked_s=wait.ranked_s * ratio,
                red_s=None if wait.red_s is None else wait.red_s * ratio,
                signal_ranked_s=(
                    None if wait.signal_ranked_s is None else wait.signal_ranked_s * ratio
                ),
            )
        )
    return out


def delay_runs(
    junctions: Iterable[RawJunction],
    rolls: Callable[[float, float], bool] | None = None,
    beacon: Callable[[float, float], bool] | None = None,
    signals: Collection[tuple[float, float]] = (),
    **reading,
) -> list[tuple[float, float]]:
    """Each run's wait as (metres along the traced route where it begins, seconds shown):
    `waits`, whose other arguments `reading` passes on."""
    return [(w.m, w.seconds) for w in waits(junctions, rolls, beacon, signals, **reading)]


def delay_s(
    junctions: Iterable[RawJunction],
    rolls: Callable[[float, float], bool] | None = None,
    beacon: Callable[[float, float], bool] | None = None,
    signals: Collection[tuple[float, float]] = (),
    **reading,
) -> float:
    """The route's junction delay in seconds shown: the sum of its runs' waits (`waits`)."""
    return float(sum(w.seconds for w in waits(junctions, rolls, beacon, signals, **reading)))


def ranked_s(
    found: Iterable[Wait], wait_weight: float = 1.0, *, road_bike_buttons: bool = False
) -> float:
    """The waits as the ranking counts them (`Wait.ranked_s`): a suburban signal's
    SUBURBAN_SIGNAL_WEIGHT times, a button crossing's at BUTTON_RANKED_S. With a ride type's
    `wait_weight` (`presets.wait_weight_for`: Road Bike's 3), each wait times it, the two
    stacked never past MAX_STACKED_WEIGHT times the wait at a red (a signal's; any other
    wait's shown), nor below the wait as ranked at 1x. Above 1x a signal never ranks past
    the stop sign across the same road at that weight (`Wait.stop_s`, less
    BUTTON_BELOW_STOP_S; the 2026-11-08 hunt, J2-4: on Road Bike, and at the
    traffic-tolerant end of the slider, the suburban 2x had sent riders across busy roads at
    stop signs a block from the light). That cap is Claude's default, not the owner's; at
    1x a suburban signal keeps its 2x. With `road_bike_buttons` (the ride types
    `presets.ROAD_BIKE_BUTTON_RIDES` names: Road Bike, Run and, by the owner's decision,
    Tandem) and a wait weight above 1, a button crossing counts ROAD_BIKE_BUTTON_S, held below
    two-thirds of that stop sign, and a plain signal ranks below the button there
    (`_road_bike_button`). Without it a button crossing is weighted as any other wait (the
    stacked rule). The sum is given back divided by `wait_weight`, as
    `refine.Analysis.score` multiplies it by that again."""
    if wait_weight <= 0:
        return 0.0
    road_bike = road_bike_buttons and wait_weight > 1.0
    total = 0.0
    for w in found:
        if road_bike and w.button:
            total += _road_bike_button(w, wait_weight)
            continue
        total += _signal(w, w.ranked_s, wait_weight, road_bike)
    return float(total / wait_weight)


def _weighted(w: Wait, ranked: float, wait_weight: float) -> float:
    """A wait ranked at `ranked` (at 1x), at `wait_weight`: the stacked cap, then the stop
    sign across the same road (see `ranked_s`)."""
    weighted = wait_weight * ranked
    if wait_weight > 1.0:
        base = w.seconds if w.red_s is None else w.red_s
        weighted = min(weighted, max(MAX_STACKED_WEIGHT * base, ranked))
        if w.stop_s is not None:
            # Claude's default (hunt J2-4), not the owner's: above 1x a signal ranks 1 s
            # below the stop sign across the same road at most, over its 1x floor too.
            weighted = min(weighted, max(wait_weight * w.stop_s - BUTTON_BELOW_STOP_S, 0.0))
    return weighted


def _button_hold(w: Wait, wait_weight: float) -> float | None:
    """ROAD_BIKE_BUTTON_STOP_SHARE of the stop sign across the same road at `wait_weight`,
    as weighted seconds; None where that stop sign is not priced."""
    if w.stop_s is None:
        return None
    return ROAD_BIKE_BUTTON_STOP_SHARE * wait_weight * w.stop_s


def _signal(w: Wait, ranked: float, wait_weight: float, road_bike: bool = True) -> float:
    """A plain signal (or any other wait) ranked at `ranked` (at 1x), at `wait_weight`:
    `_weighted`, and above 1x at a light a button is read at for some rider
    (`Wait.button_light`), where two-thirds of the stop sign across the same road is no
    more than 1 s above the light, the light held 2 s below it, so that a button there
    (`_road_bike_button`, 1 s below it) still ranks above the same light with no button.
    That hold is part of Road Bike's button rule (`road_bike`); without it, `_weighted` alone."""
    weighted = _weighted(w, ranked, wait_weight)
    hold = (
        _button_hold(w, wait_weight) if road_bike and wait_weight > 1.0 and w.button_light else None
    )
    if hold is not None and weighted > hold - 2.0 * BUTTON_BELOW_STOP_S:
        weighted = max(hold - 2.0 * BUTTON_BELOW_STOP_S, 0.0)
    return weighted


def _road_bike_button(w: Wait, wait_weight: float) -> float:
    """A button crossing at Road Bike's wait weight, as weighted seconds of waiting: the
    owner, 2026-11-08: "Call that 10 minutes on a road bike in pain level. Most people are
    clipped in and riding on the road so it would really suck. Just make sure it's less than
    half a stop sign against an uncontrolled busy road", then, told half a stop sign could
    fall under a plain signal, "make it 2/3 of one". So ROAD_BIKE_BUTTON_S, at least 1 s
    above the same light with no button (`_signal`), and held BUTTON_BELOW_STOP_S below
    two-thirds of the stop sign across the same road at that weight where it is priced (that
    hold wins over the floor: it is the owner's; the light is held 2 s below it there)."""
    plain = w.signal_ranked_s if w.signal_ranked_s is not None else w.ranked_s
    light = _signal(w, plain, wait_weight)
    weighted = max(ROAD_BIKE_BUTTON_S, light + BUTTON_BELOW_STOP_S)
    hold = _button_hold(w, wait_weight)
    if hold is not None:
        weighted = min(weighted, max(hold - BUTTON_BELOW_STOP_S, 0.0))
    return weighted
