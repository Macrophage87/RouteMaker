"""Ferries earn their place: a boat is ridden only where it saves real time, and never where the
rider ticked "Avoid ferries" and there is a way by land (the owner, 2027-01-02: "There should be an
'avoid ferries' check if it's a possibility").

The router alone prices a boat as a short wait and a quick, traffic-free road: on the Virginia to
Maine map Portland to Freeport sailed Casco Bay, Battery Park to the George Washington Bridge rode
the Hudson ferries beside the greenway, and DC to Boston sailed 283 miles. So:

1. Every way searched for by bike counts `WAIT_S` for each boarding (`sent`), in the choice and in
   the time shown. Headways are not in the map: it is our plain default, the same for every boat.
2. Where the plan's first route still takes a boat (`settle`):
   - a crossing over `LONG_M` is left out and the route asked again, unless a point of the rider's
     is on it or there is no other way;
   - the way with no boat is asked for once, and the two are compared where they part. A boat stays
     where it saves at least `MIN_SAVED_S` and `MIN_SAVED_SHARE` of the land way's time there, each
     mile of LTS 4 or worse it adds over the land way counted as `LTS4_MILE_S`.
3. Nothing the plan asks afterwards (the guards, the alternatives, the calm search) may take a boat
   the first route did not keep, even a request that drops the plan's exclusions: both are put on
   each call as it is sent (`sent`), and its answer is checked (`kept`).

A plan whose first route takes no boat asks the router nothing more. "Avoid ferries" is the
router's own hard exclusion, `exclude_ferries`, lifted only where there is no way without a boat.

Every figure here is our default, unmeasured against riders."""

from __future__ import annotations

import bisect
import contextvars
import logging
import math
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from routemaker.geo import haversine_lonlat as metres_between
from routemaker.trace_junctions import decode_polyline6 as decode

logger = logging.getLogger(__name__)

METERS_PER_MILE = 1609.344

# What a boarding costs, seconds: buying a ticket, getting on, and waiting for the boat.
WAIT_S = 30 * 60
# A single crossing longer than this is a cruise, not a way across: 30 miles.
LONG_M = 30 * METERS_PER_MILE
MIN_SAVED_S = 10 * 60
MIN_SAVED_SHARE = 0.10
LTS4_MILE_S = 10 * 60
# How near a rider's point must be to a boat's line, past its docks, to ask for that boat.
ASKED_M = 200.0
# The end of a boat's line that is its dock: a start or a stop there asks for no boat.
DOCK_M = 300.0
# How near a later route's boat must run to a kept one's line to be the same boat.
SAME_M = 150.0
# At most this many more asks with crossings left out, for the long ones and for the unearned.
ROUNDS = 3

# The router's limit on `exclude_locations` (`valhalla/*.json`).
MAX_EXCLUDES = 200
# The router's calls that choose a way; a trace follows the one it is given.
SEARCHES = frozenset({"route", "sources_to_targets", "isochrone", "optimized_route"})
# Valhalla's maneuver onto a ferry (`DirectionsLeg.Maneuver.Type.kFerryEnter`).
FERRY_ENTER = 28
# Its maneuver off one (`kFerryExit`).
FERRY_EXIT = 29


@dataclass
class Rule:
    """What one plan may sail. `allowed` None: not decided yet (the first route's own ask)."""

    avoid: bool = False
    allowed: tuple[tuple, ...] | None = None
    # No boat at all: the router's hard exclusion on every ask.
    none: bool = False
    # Places on the boats left out, on every /route beside the request's own exclusions.
    left_out: tuple[tuple[float, float], ...] = ()
    # The start is the rider on a ride, who may be out on the boat: placed on it all the same.
    riding: bool = False


_rule: contextvars.ContextVar[Rule | None] = contextvars.ContextVar("ferry_rule", default=None)


def begin(avoid: bool, riding: bool = False) -> Rule:
    """The rule of the plan running in this context, until the next plan's."""
    rule = Rule(avoid=avoid, none=avoid, riding=riding)
    _rule.set(rule)
    return rule


def current() -> Rule | None:
    """The rule of the plan running in this context."""
    return _rule.get()


@contextmanager
def no_boat(rule: Rule) -> Iterator[None]:
    """The router asked with no boat at all."""
    was, rule.none = rule.none, True
    try:
        yield
    finally:
        rule.none = was


@dataclass(frozen=True)
class Crossing:
    """One boat of a trip: its line, metres and seconds (the wait included), and where it runs on
    the trip's whole line (vertex indices)."""

    line: tuple
    metres: float
    seconds: float
    begin: int
    end: int
    name: str | None


@dataclass(frozen=True)
class Stretch:
    """A piece of a trip as read from its trace."""

    metres: float
    # LTS 4 or worse.
    busy: bool
    # The boat's name on a ferry ("" where it has none); None ashore.
    boat: str | None


@dataclass
class Settled:
    """What was decided: the answer to plan on, and what the page says of it."""

    answer: dict
    # Every way for this trip takes a boat.
    needed: bool = False
    # A boat the router offered was left out.
    left_out: bool = False


def sent(endpoint: str, payload: dict) -> dict:
    """A search for a way by bike as sent: each boarding's wait, and no boat at all where the
    plan's rule says."""
    if endpoint not in SEARCHES or payload.get("costing") != "bicycle":
        return payload
    rule = _rule.get()
    options = dict(payload.get("costing_options") or {})
    bicycle = {"ferry_cost": WAIT_S, **(options.get("bicycle") or {})}
    if rule is not None and rule.none:
        bicycle["exclude_ferries"] = True
    options["bicycle"] = bicycle
    payload = {**payload, "costing_options": options}
    if rule is not None and rule.none and endpoint == "route":
        # Nor a point by a dock placed on the boat's own line, which it could only sail from.
        payload["locations"] = [
            one if i == 0 and rule.riding else _ashore(one)
            for i, one in enumerate(payload.get("locations") or [])
        ]
    if rule is not None and rule.left_out and endpoint == "route":
        own = list(payload.get("exclude_locations") or [])
        places = [{"lon": lon, "lat": lat} for lon, lat in rule.left_out]
        payload["exclude_locations"] = own[: MAX_EXCLUDES - len(places)] + places
    return payload


def _ashore(point: dict) -> dict:
    return {**point, "search_filter": {**(point.get("search_filter") or {}), "exclude_ferry": True}}


def kept(answer: dict) -> dict | None:
    """A /route answer without the trips that take a boat the plan did not keep; None where that
    is every one. As it is before the rule is decided, and outside a plan."""
    rule = _rule.get()
    if rule is None or rule.allowed is None or not isinstance(answer, dict):
        return answer
    trip = answer.get("trip")
    if not trip:
        return answer
    others = [one for one in answer.get("alternates") or [] if _allowed((one or {}).get("trip"))]
    if _allowed(trip):
        if len(others) == len(answer.get("alternates") or []):
            return answer
        return {**answer, "alternates": others}
    if not others:
        return None
    return {**answer, "trip": others[0]["trip"], "alternates": others[1:]}


def _allowed(trip: dict | None) -> bool:
    lines = (_rule.get() or Rule()).allowed or ()
    return all(_near(_middle(one.line), lines) for one in crossings(trip or {}))


def crossings(trip: dict) -> list[Crossing]:
    """The boats a trip boards, in riding order. A point of the rider's out on the water ends a
    leg there, and the next one starts aboard: one boat all the same, from dock to dock."""
    legs = trip.get("legs") or []
    kinds = {m.get("type") for g in legs for m in g.get("maneuvers") or []}
    if not kinds & {FERRY_ENTER, FERRY_EXIT}:
        return []
    found: list[Crossing] = []
    offset = 0
    for number, leg in enumerate(legs):
        shape = decode(leg.get("shape") or "")
        maneuvers = leg.get("maneuvers") or []
        for i, one in enumerate(maneuvers):
            a, b = one.get("begin_shape_index", 0), one.get("end_shape_index", 0)
            line = tuple(shape[a : b + 1])
            if len(line) < 2:
                continue
            name = (one.get("street_names") or [None])[0]
            # The boat the leg before ended on, where this one goes on with it.
            aboard = None
            if number and i == 0 and found and found[-1].end == offset - 1:
                aboard = found[-1] if found[-1].name == name else None
            if one.get("type") != FERRY_ENTER and not (
                number and i == 0 and _starts_aboard(maneuvers, aboard)
            ):
                continue
            boat = Crossing(
                line=line,
                metres=float(one.get("length") or 0.0) * 1000.0,
                seconds=float(one.get("time") or 0.0),
                begin=offset + a,
                end=offset + b,
                name=name,
            )
            if aboard is not None:
                boat = Crossing(
                    line=aboard.line + line,
                    metres=aboard.metres + boat.metres,
                    seconds=aboard.seconds + boat.seconds,
                    begin=aboard.begin,
                    end=boat.end,
                    name=name,
                )
                found.pop()
            found.append(boat)
        offset += len(shape)
    return found


def _starts_aboard(maneuvers: list[dict], aboard: Crossing | None) -> bool:
    """Whether a later leg's first maneuver, which the router calls a start and not a ferry, is
    on a boat: the next one is off it, or the whole leg goes on along the boat (`aboard`, of the
    same name) the leg before ended on, to another point on the water."""
    after = maneuvers[1].get("type") if len(maneuvers) > 1 else None
    if after == FERRY_EXIT:
        return True
    return aboard is not None and aboard.name is not None and len(maneuvers) <= 2


def settle(
    answer: dict,
    request: dict,
    points: list,
    rule: Rule,
    ask: Callable[[dict], dict | None],
    read: Callable[[dict], list[Stretch] | None],
) -> Settled:
    """Which of the first route's boats stay, and the answer to plan on.

    `ask(request)`: the router's answer, or None where there is no route. Any other failure (its
    clock, the router away) raises, and the plan goes on with what it has (`routing._plan`).
    `read(trip)`: the trip's stretches in order, or None where it could not be read: its boats are
    then weighed on time alone. Asked only for a crossing over `LONG_M`, which may be several
    boats, and for one that saves the time."""
    out = Settled(answer)
    found = crossings(answer.get("trip") or {})

    def decided(now: dict, lines=()) -> Settled:
        out.answer = now
        rule.allowed = tuple(lines)
        rule.none = not rule.allowed
        return out

    def without(more: list[Crossing], stay: list[Crossing] = ()) -> dict | None:
        """The route with `more` left out too; None, and they are not, where there is none."""
        before = rule.left_out
        rule.left_out = (*before, *(_away_from(one, stay) for one in more))
        other = ask(request)
        if other is None:
            rule.left_out = before
        else:
            out.left_out = True
        return other

    # A cruise is no way across.
    for _ in range(ROUNDS):
        long = _cruises(answer["trip"], found, points, read) if found else []
        other = without(long) if long else None
        if other is None:
            break
        answer = other
        found = crossings(answer.get("trip") or {})
    if not found:
        return decided(answer)

    land = None
    if not rule.avoid:  # "Avoid ferries" asked that already: there is no way without one
        with no_boat(rule):
            land = ask(request)
    if land is None or crossings(land.get("trip") or {}):
        out.needed = True
        return decided(answer, (c.line for c in found))

    stay, go = _weigh(answer["trip"], land["trip"], found, points, read)
    for _ in range(ROUNDS):
        # Some earn their place and some do not: the same trip without those.
        other = without(go, stay) if go and stay else None
        if other is None:
            break
        answer = other
        found = crossings(answer.get("trip") or {})
        stay, go = _weigh(answer["trip"], land["trip"], found, points, read)
    if stay:
        return decided(answer, (c.line for c in found))
    out.left_out = True
    return decided(land)


def _weigh(trip: dict, land: dict, found: list[Crossing], points, read):
    """(the boats that stay, those that go): each group of boats between two places where the
    routes meet is weighed on its own, so one unearned boat does not cost the trip another."""
    ours, theirs = _Along(trip), _Along(land)
    at = {}
    for index, place in enumerate(theirs.places):
        at.setdefault(place, index)
    groups: list[list] = []
    for one in found:
        a = next((i for i in range(one.begin, 0, -1) if ours.places[i] in at), 0)
        last = len(ours.places) - 1
        b = next((i for i in range(one.end, last) if ours.places[i] in at), last)
        if groups and a < groups[-1][1]:
            groups[-1][1] = max(b, groups[-1][1])
            groups[-1][2].append(one)
        else:
            groups.append([a, b, [one]])
    stay: list[Crossing] = []
    go: list[Crossing] = []
    cruises = [(one.begin, one.end) for one in _cruises(trip, found, points, read)]
    stretches: list = []
    for a, b, boats in groups:
        if any(_asked_for(one, points) for one in boats):
            stay += boats
            continue
        c = at.get(ours.places[a], 0) if a else 0
        d = at.get(ours.places[b], 0) if b < len(ours.places) - 1 else len(theirs.places) - 1
        if d <= c:  # a loop or an out and back meets itself: the whole trips are compared
            a, b, c, d = 0, len(ours.places) - 1, 0, len(theirs.places) - 1
        land_s = theirs.seconds[d] - theirs.seconds[c]
        saved_s = land_s - (ours.seconds[b] - ours.seconds[a])
        needed_s = max(MIN_SAVED_S, MIN_SAVED_SHARE * land_s)
        if any(a <= begin and end <= b for begin, end in cruises):
            needed_s = math.inf
        if saved_s >= needed_s:
            if not stretches:
                stretches = [read(trip), read(land)]
            if None not in stretches:
                more_m = _busy_m(stretches[0], ours.metres[a], ours.metres[b]) - _busy_m(
                    stretches[1], theirs.metres[c], theirs.metres[d]
                )
                saved_s -= LTS4_MILE_S * max(0.0, more_m) / METERS_PER_MILE
        earned = saved_s >= needed_s
        logger.info(
            "ferry %s: saves %.0f min of %.0f by land: %s",
            ", ".join(one.name or "unnamed" for one in boats),
            saved_s / 60,
            land_s / 60,
            "kept" if earned else "left out",
        )
        (stay if earned else go).extend(boats)
    return stay, go


class _Along:
    """A trip's line: each vertex, and its metres and seconds from the start."""

    def __init__(self, trip: dict) -> None:
        self.places: list = []  # its vertices, rounded: where two trips meet
        self.line: list = []
        self.metres: list[float] = []
        self.seconds: list[float] = []
        metres = seconds = 0.0
        for leg in trip.get("legs") or []:
            shape = decode(leg.get("shape") or "")
            if not shape:
                continue
            along = [0.0]
            for a, b in zip(shape, shape[1:], strict=False):
                along.append(along[-1] + metres_between(a, b))
            times = [0.0] * len(shape)
            spent = 0.0
            for one in leg.get("maneuvers") or []:
                a = min(one.get("begin_shape_index", 0), len(shape) - 1)
                b = min(one.get("end_shape_index", a), len(shape) - 1)
                took, span = float(one.get("time") or 0.0), along[b] - along[a]
                for i in range(a, b + 1):
                    part = (along[i] - along[a]) / span if span else 1.0
                    times[i] = spent + took * part
                spent += took
            self.line += shape
            self.places += [(round(x, 5), round(y, 5)) for x, y in shape]
            self.metres += [metres + m for m in along]
            self.seconds += [seconds + s for s in times]
            metres += along[-1]
            seconds += spent


def _busy_m(stretches: list[Stretch], start_m: float, end_m: float) -> float:
    total = at = 0.0
    for one in stretches:
        if one.busy:
            total += max(0.0, min(at + one.metres, end_m) - max(at, start_m))
        at += one.metres
    return total


def _cruises(trip: dict, found: list[Crossing], points: list, read) -> list[Crossing]:
    """The single boats over `LONG_M` no point of the rider's is on. The router says one boat
    after another as one crossing: where that is over it, its boats are told apart by name."""
    long = [one for one in found if one.metres > LONG_M]
    stretches = read(trip) if long else None
    if stretches is None:
        return [one for one in long if not _asked_for(one, points)]
    line = _Along(trip)
    out = []
    for crossing in long:
        start_m, end_m = line.metres[crossing.begin], line.metres[crossing.end]
        runs: list[list] = []  # [name, from, to]
        at = 0.0
        for one in stretches:
            middle = at + one.metres / 2
            if one.boat is not None and start_m <= middle <= end_m:
                if runs and one.boat in ("", runs[-1][0]):
                    runs[-1][2] = at + one.metres
                else:
                    runs.append([one.boat, at, at + one.metres])
            at += one.metres
        for name, from_m, to_m in runs:
            begin = max(crossing.begin, bisect.bisect_right(line.metres, from_m) - 1)
            end = min(crossing.end, bisect.bisect_left(line.metres, to_m))
            boat = tuple(line.line[begin : end + 1])
            if (
                to_m - from_m > LONG_M
                and len(boat) > 1
                and not _asked_for(
                    whole := Crossing(boat, to_m - from_m, 0.0, begin, end, name), points
                )
            ):
                out.append(whole)
    return out


def _asked_for(one: Crossing, points: list) -> bool:
    """Whether a point of the rider's is out on the boat's line, past its docks."""
    for lon, lat in (p[:2] for p in points):
        place = (float(lon), float(lat))
        docks = (one.line[0], one.line[-1])
        if (
            min(metres_between(place, dock) for dock in docks) > DOCK_M
            and _off(place, one.line) < ASKED_M
        ):
            return True
    return False


def _near(place, lines) -> bool:
    return any(_off(place, line) <= SAME_M for line in lines)


def _middle(line) -> tuple[float, float]:
    return _part(line, 0.5)


def _part(line, share: float) -> tuple[float, float]:
    """The place `share` of the way along a line."""
    spans = [metres_between(a, b) for a, b in zip(line, line[1:], strict=False)]
    left = share * sum(spans)
    for (a, b), span in zip(zip(line, line[1:], strict=False), spans, strict=True):
        if span and left <= span:
            t = left / span
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        left -= span
    return line[-1]


def _away_from(one: Crossing, keep) -> tuple[float, float]:
    """A place on a boat's line that leaves it out, as far as may be from the boats that stay:
    harbor lines run side by side, and the router leaves out the line nearest the place."""
    if not keep:
        return _middle(one.line)
    places = [_part(one.line, share / 10) for share in range(2, 9)]
    return max(places, key=lambda p: min(_off(p, other.line) for other in keep))


def _off(place, line) -> float:
    """Metres from a place to a line."""
    best = math.inf
    k = math.cos(math.radians(place[1]))
    for a, b in zip(line, line[1:], strict=False):
        ax, ay = (a[0] - place[0]) * k, a[1] - place[1]
        bx, by = (b[0] - place[0]) * k, b[1] - place[1]
        dx, dy = bx - ax, by - ay
        size = dx * dx + dy * dy
        t = 0.0 if not size else max(0.0, min(1.0, -(ax * dx + ay * dy) / size))
        best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return math.radians(best) * 6_371_009.0
