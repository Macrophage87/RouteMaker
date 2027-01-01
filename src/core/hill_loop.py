"""The hilliest loop of about a length from a start, for Mountain Goat's "Loop by distance"
(`core.bike_loop`; the owner, 2026-12-28, "yes" to a way to ask for "20 miles, as hilly as
possible"). A triangle finds a loop of the right length and climbs only what is in its way: 20 mi
from Dupont Circle came back with 992 ft, where a loop over climbs picked by hand had 2,120 ft.

How it is found (every figure here is our default, unmeasured):

- The hills are the Climbs layer's (`core.hillseek`), less the busy ones (most of their roads LTS
  3 or higher), the mountain-bike trails, and what the rider's settings leave out.
- Which to ride, and in what order, is worked out on paper (`solve`): the most height for the
  length, less a charge for busy road, for road ridden twice, for turns and for length left over.
  A stretch (a climb, or the way from one climb's top to the next one's foot) starts as an
  estimate and is asked of the router when a loop on paper wants it, so the loops get truer each
  round until the best rides only stretches the router has ridden.
- A way between two climbs is asked for with both climbs closed to it, or the shortest way on
  is often straight back down.
- The best loop is then ridden whole through one point a climb, and through one more on each way
  that would otherwise double back, so the plan made from it rides the same hills.
"""

from __future__ import annotations

import logging
import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from routemaker import compact
from routemaker.geo import Point, haversine

from . import hillseek, parallel, refine, routing
from .trailseek import Plane

logger = logging.getLogger(__name__)

LonLat = tuple[float, float]
# A stretch: (a, b) the way from climb a's top to climb b's foot, (c, c) climb c itself. Climbs
# are numbers; HOME is the start.
Key = tuple[int, int]
HOME = -1
# A call the router did not answer, not "no way there".
FAILED = object()

# Climbing given up for a metre of LTS 3, of LTS 4 and Avoid, and of road ridden twice, in metres:
# 0.1 mi of LTS 4 must earn about 50 ft more, and 0.1 mi of doubling back about 100 ft.
BUSY_COST = 0.02
VERY_BUSY_COST = 0.10
RETRACE_COST = 0.20
# And for a turn, as the ranking weighs one (`refine.turn_load`: a sharp turn, a U-turn or a jog
# counts for more), so a loop takes long climbs over a zigzag of short ones (the owner,
# 2026-12-28, "yes" to charging for turns).
TURN_COST = 3.0
# And for a metre of the length asked left unridden, about what a good loop climbs in one: so a
# loop is filled up with lesser climbs, not left short.
SHORT_COST = 0.02
# A loop may run this much over the length asked, and one this much under it is still near it.
OVER = 1.05
# What a loop on paper may be: ridden whole it mostly comes out a little shorter.
AIM = 1.03
UNDER = 0.88
# The climbs weighed, and the most one loop rides (up to two points each, under a plan's 200).
MAX_CLIMBS = 90
MAX_RIDDEN = 40
MAX_POINTS = 60
# Two climbs with this share of one's line on the other are one hill: only one is ridden.
SAME_HILL = 0.3
SAME_HILL_M = 40.0
# The rounds of asking, and how many of a round's best loops have their stretches asked for.
ROUNDS = 20
ASKED_LOOPS = 8
# And how many have their stress read, which takes the router about as long as the stretch did.
READ_LOOPS = 3
# The share of the time kept back for riding the best loops whole.
WHOLE_SHARE = 0.25
# The search on paper: tries a round, seeded so that a loop asked for twice is the same loop.
TRIES = 40
SEED = 20
# The points of a climb closed to the ways beside it: this far apart, none near its ends.
CLOSED_STEP_M = 120.0
CLOSED_INSET_M = 60.0
# Two climbs' together stay under the 200 the router takes (`barriers`).
MAX_CLOSED = 90
# Two stretches on one road are told by cells this wide; less than this shared is a crossing.
CELL_M = 15.0
SHARED_MIN_M = 60.0
# How far a way may set off from the climb's own direction, degrees.
HEADING_TOLERANCE = 100
# The whole loop's rides, each adding points where the last one left the loop on paper, and the
# share of the paper's worth at which it is taken as it is.
WHOLE_RIDES = 6
KEEPS = 0.95
# The loops ridden whole at most, those that came to nothing among them.
MAX_WHOLE = 8
# A second or third loop with more than this share of it ridden twice is not offered.
TWICE_OK = 0.10


def busy_cost(stress: dict | None) -> float:
    if not stress:
        return 0.0
    very = stress.get("4", 0.0) + stress.get("5", 0.0)
    return BUSY_COST * stress.get("3", 0.0) + VERY_BUSY_COST * very


def metres_between(a: Sequence[float], b: Sequence[float]) -> float:
    return haversine(Point(a[0], a[1]), Point(b[0], b[1]))


def joined(parts: Sequence[list[LonLat]]) -> list[LonLat]:
    """A trip's legs as one line, each point where two meet once."""
    return [p for k, part in enumerate(parts) for p in (part[1:] if k else part)]


@dataclass
class Stretch:
    """A climb, or a way between two, as the router rode it."""

    line: list[LonLat]
    metres: float
    climb_m: float
    stress: dict | None = None
    cells: frozenset = frozenset()
    # Its cells and those beside them, for another stretch's to be found in.
    around: frozenset = frozenset()
    turns: float = 0.0
    # As the router gave it, for its stress to be read; None once it has been.
    unread: tuple[list, str | None] | None = None

    @property
    def worth(self) -> float:
        return self.climb_m - busy_cost(self.stress) - TURN_COST * self.turns


@dataclass
class Ride:
    """One whole loop as the router rode it."""

    parts: list[list[LonLat]]
    metres: float
    climb_m: float
    retrace_m: float
    graph: str | None = None
    # Metres per stress key; None where it could not be read.
    stress: dict | None = None
    turns: float = 0.0
    # Metres short of the length asked.
    short_m: float = 0.0

    @property
    def line(self) -> list[LonLat]:
        return joined(self.parts)

    @property
    def score(self) -> float:
        given_up = RETRACE_COST * self.retrace_m + busy_cost(self.stress) + TURN_COST * self.turns
        return self.climb_m - given_up - SHORT_COST * self.short_m


def heading(ride: Ride) -> float:
    """The way the loop goes out, degrees from north: from its start to its middle."""
    line = [p for part in ride.parts for p in part]
    lon, lat = line[0]
    east = sum(p[0] - lon for p in line) * math.cos(math.radians(lat))
    north = sum(p[1] - lat for p in line)
    return math.degrees(math.atan2(east, north)) % 360.0


def same_hill(a: hillseek.Climb, b: hillseek.Climb) -> bool:
    """Whether much of the shorter climb is on the other's road, either way up."""
    if a.length_m > b.length_m:
        a, b = b, a
    if metres_between(a.foot, b.foot) > a.length_m + b.length_m:
        return False
    plane = Plane(b.foot, b.summit)
    line = hillseek.RouteLine([plane.xy(*p) for p in b.line], radius=SAME_HILL_M)
    points = [p[:2] for p in hillseek._resampled(a.line, plane)[::3]]
    on = sum(line.nearest(x, y) is not None for x, y in points)
    return on > SAME_HILL * len(points)


def nearby(
    climbs: Sequence, start: LonLat, target_m: float, paved: bool = False, roads_only: bool = False
) -> list[hillseek.Climb]:
    """The climbs a loop of `target_m` could ride, the likeliest `MAX_CLIMBS`: half by what each
    earns ridden alone from the start, half by its own steepness, no hill twice."""
    reach = target_m / 2 / hillseek.CIRCUITY
    fits = []
    for climb in compact.near(climbs, compact.around(start, reach)):
        if climb.busy or climb.surface == "m" or (paved and climb.unpaved):
            continue
        if roads_only and climb.surface == "p":
            continue
        way = metres_between(start, climb.foot) + metres_between(climb.summit, start)
        alone = hillseek.CIRCUITY * way + climb.length_m
        if alone <= target_m:
            fits.append((climb.gain_m / alone, climb.gain_m / (climb.length_m + 500.0), climb))
    by_way = [c for *_, c in sorted(fits, key=lambda f: (-f[0], f[2].id))]
    by_grade = [c for *_, c in sorted(fits, key=lambda f: (-f[1], f[2].id))]
    kept: list[hillseek.Climb] = []
    seen: set[str] = set()
    for pair in zip(by_way, by_grade, strict=True):
        for climb in pair:
            if climb.id in seen or len(kept) >= MAX_CLIMBS:
                continue
            seen.add(climb.id)
            if not any(same_hill(climb, k) for k in kept):
                kept.append(climb)
    return kept


def cells_of(line: Sequence[LonLat], plane: Plane) -> tuple[frozenset, frozenset]:
    """The cells a line runs through, and those with their neighbors."""
    cells = frozenset(
        (math.floor(x / CELL_M), math.floor(y / CELL_M))
        for x, y, _ux, _uy in hillseek._resampled(line, plane)
    )
    near = frozenset((x + i, y + j) for x, y in cells for i in (-1, 0, 1) for j in (-1, 0, 1))
    return cells, near


class Paper:
    """What is known of the stretches between and up the climbs: the router's own where it has
    ridden them, an estimate where it has not."""

    def __init__(self, start: LonLat, climbs: Sequence[hillseek.Climb]) -> None:
        self.climbs = climbs
        self.start = start
        self.known: dict[Key, Stretch] = {}
        self.plane = Plane(start, start)
        self.circuity = hillseek.CIRCUITY
        self.rate = 0.0
        self.straight = {
            (a, b): metres_between(
                start if a == HOME else climbs[a].summit, start if b == HOME else climbs[b].foot
            )
            for a in range(HOME, len(climbs))
            for b in range(HOME, len(climbs))
            if a != b
        }
        self._shared: dict[tuple[Key, Key], float] = {}

    def add(self, key: Key, stretch: Stretch) -> None:
        stretch.cells, stretch.around = cells_of(stretch.line, self.plane)
        self.known[key] = stretch

    def settle(self) -> None:
        """The estimates again, from what has been ridden."""
        ways = [(s, self.straight[k]) for k, s in self.known.items() if k[0] != k[1]]
        straight = sum(m for _s, m in ways)
        metres = sum(s.metres for s, _m in ways)
        if straight > 0 and metres > 0:
            self.circuity = min(max(metres / straight, 1.0), 2.0)
            self.rate = sum(s.climb_m - TURN_COST * s.turns for s, _m in ways) / metres

    def tables(self) -> tuple[dict, dict]:
        """Each way's and each climb's (metres, worth)."""
        ways = {}
        for key, straight in self.straight.items():
            metres = self.circuity * straight
            ways[key] = (metres, self.rate * metres)
        up = {c: (climb.length_m, climb.gain_m) for c, climb in enumerate(self.climbs)}
        for (a, b), stretch in self.known.items():
            if a == b:
                up[a] = (stretch.metres, stretch.worth)
            else:
                ways[a, b] = (stretch.metres, stretch.worth)
        return ways, up

    def shared_m(self, a: Key, b: Key) -> float:
        """The metres two ridden stretches both ride."""
        pair = (a, b) if a < b else (b, a)
        if pair not in self._shared:
            one, other = self.known[pair[0]], self.known[pair[1]]
            share = len(one.cells & other.around) / max(len(one.cells), 1) * one.metres
            self._shared[pair] = share if share >= SHARED_MIN_M else 0.0
        return self._shared[pair]

    def twice_m(self, keys: Sequence[Key]) -> float:
        """The metres a loop of `keys` rides twice, as far as it is known."""
        known = [k for k in keys if k in self.known]
        return sum(self.shared_m(a, b) for i, a in enumerate(known) for b in known[:i])


def keys_of(order: Sequence[int]) -> list[Key]:
    """A loop's stretches in the order ridden."""
    out: list[Key] = []
    at = HOME
    for c in order:
        out += [(at, c), (c, c)]
        at = c
    return [*out, (at, HOME)]


def solve(
    paper: Paper, limit_m: float, count: int, rng: random.Random, begun: Sequence = ()
) -> list[tuple[int, ...]]:
    """Up to `count` loops worth most on paper within `limit_m`: the climbs added one by one where
    each earns most for its length, then some taken out and others put in, over and over (an
    iterated local search of the orienteering problem). `begun`: loops to start from too."""
    way, up = paper.tables()
    known = paper.known

    def grow(order: list[int], metres: float, noise: float) -> list[int]:
        out = [c for c in up if c not in set(order)]
        while out and len(order) < MAX_RIDDEN:
            best = None
            stops = [HOME, *order, HOME]
            pairs = [(k, a, b) for k, (a, b) in enumerate(zip(stops, stops[1:], strict=False))]
            ridden = [key for key in keys_of(order) if key in known] if order else []
            # The first climb must be worth the ride for itself, not to use up the length.
            unused = SHORT_COST if order else 0.0

            def twice(key: Key, ridden=ridden) -> float:
                """The charge for riding `key` over what the loop rides already."""
                if key not in known:
                    return 0.0
                return RETRACE_COST * sum(paper.shared_m(key, r) for r in ridden if r != key)

            for c in out:
                own_m, own_w = up[c]
                own_w -= twice((c, c))
                if own_w <= 0:
                    continue
                own = [*ridden, (c, c)] if (c, c) in known else ridden
                for k, a, b in pairs:
                    m1, w1 = way[a, c]
                    m2, w2 = way[c, b]
                    m0, w0 = way[a, b] if a != b else (0.0, 0.0)
                    more = m1 + own_m + m2 - m0
                    earns = w1 + own_w + w2 - w0 + unused * more
                    if metres + more > limit_m or earns <= 0:
                        continue
                    share = (1.0 + noise * (rng.random() - 0.5)) / max(more, 50.0)
                    if best is not None and earns * share <= best[0]:
                        continue
                    # The loop so far, and the climb itself: down it to its foot is no way to it.
                    earns -= twice((a, c), own) + twice((c, b), own)
                    rank = earns * share
                    if earns > 0 and (best is None or rank > best[0]):
                        best = (rank, c, k, more)
            if best is None:
                break
            _rank, c, k, more = best
            order.insert(k, c)
            out.remove(c)
            metres += more
        return order

    def measure(order: Sequence[int]) -> tuple[float, float]:
        if not order:
            return 0.0, 0.0
        keys = keys_of(order)
        rows = [up[a] if a == b else way[a, b] for a, b in keys]
        worth = sum(w for _m, w in rows) - RETRACE_COST * paper.twice_m(keys)
        metres = sum(m for m, _w in rows)
        return metres, worth - SHORT_COST * max(0.0, limit_m - metres)

    found: dict[tuple[int, ...], float] = {}
    now: list[int] = []
    now_worth = -math.inf
    for turn in range(TRIES):
        if turn % 25 == 0 or not now:
            left, now_worth = [], -math.inf
            if 0 < turn // 25 <= len(begun):
                left = list(begun[turn // 25 - 1])
                while measure(left)[0] > limit_m:
                    left.pop(rng.randrange(len(left)))
        elif rng.random() < 0.5:
            # A run of climbs out, or a few at random, and the room filled again.
            size = max(1, round(len(now) * rng.uniform(0.15, 0.5)))
            at = rng.randrange(len(now))
            left = now[:at] + now[at + size :]
        else:
            size = max(1, round(len(now) * rng.uniform(0.15, 0.5)))
            gone = set(rng.sample(now, size))
            left = [c for c in now if c not in gone]
        order = grow(left, measure(left)[0], noise=0.8 if turn else 0.0)
        if not order:
            continue
        worth = measure(order)[1]
        found[tuple(order)] = worth
        if worth >= now_worth:
            now, now_worth = order, worth
    best = sorted(found.items(), key=lambda f: (-f[1], f[0]))
    return [order for order, _worth in best[:count]]


def ends_of(climb: hillseek.Climb) -> tuple[LonLat, LonLat]:
    """A climb's points near its foot and its summit, in from the roads across its ends."""
    points = hillseek.via_points(climb)
    return points[0], points[-1]


def middle_of(climb: hillseek.Climb) -> LonLat:
    points = hillseek.via_points(climb)
    return points[len(points) // 2]


def missed(stretch: Stretch, rode: frozenset, plane: Plane) -> tuple[int, float, LonLat] | None:
    """Where a loop left a stretch it was meant to ride (`rode`: the cells about the loop): the
    middle of the longest run it missed, as (its length in samples, metres along the stretch,
    point), or None."""
    samples = hillseek._resampled(stretch.line, plane)
    best, since = (0, 0), None
    for k in range(len(samples) + 1):
        if k < len(samples):
            x, y, _ux, _uy = samples[k]
            if (math.floor(x / CELL_M), math.floor(y / CELL_M)) not in rode:
                since = k if since is None else since
                continue
        if since is not None:
            best, since = max(best, (k - since, since)), None
    run, first = best
    if run * hillseek.RETRACE_STEP_M < SHARED_MIN_M:
        return None
    along = hillseek._along(stretch.line, plane)
    at = (first + run / 2) * hillseek.RETRACE_STEP_M
    return run, at, hillseek._point_at(stretch.line, along, at)


def closed_points(climb: hillseek.Climb) -> list[LonLat]:
    """Points along a climb that keep a way between climbs off it."""
    plane = Plane(climb.foot, climb.foot)
    along = hillseek._along(climb.line, plane)
    room = along[-1] - 2 * CLOSED_INSET_M
    steps = min(MAX_CLOSED, max(1, round(room / CLOSED_STEP_M)))
    return [
        hillseek._point_at(climb.line, along, CLOSED_INSET_M + room * k / steps)
        for k in range(steps + 1)
    ]


def bearing(a: LonLat, b: LonLat) -> int:
    east = (b[0] - a[0]) * math.cos(math.radians(a[1]))
    return round(math.degrees(math.atan2(east, b[1] - a[1]))) % 360


class Finder:
    """One search: the climbs, what the router has said of the stretches, and the loops ridden.
    `router` is `bike_loop.Router`; `payload_of(points)` the ride's own /route request."""

    def __init__(self, router, start, target_m: float, payload_of: Callable, climbs) -> None:
        self.router = router
        self.start = (float(start[0]), float(start[1]))
        self.target_m = target_m
        self.payload_of = payload_of
        self.climbs = climbs
        self.paper = Paper(self.start, climbs)
        # Asked for already: the router has no such stretch where it is not known.
        self.asked: set[Key] = set()
        self.failed: set[Key] = set()
        self.unanswered = 0
        # What is kept back for riding the loops whole.
        self.whole_s = router.left() * WHOLE_SHARE

    # --- Asking

    def call(self, payload: dict) -> tuple[dict, list, str | None] | None:
        """One /route: its trip, its legs' lines and its graph; None where there is no way."""
        try:
            answer, graph = self.router.ask(payload, max(self.router.left(), 0.1))
        except (routing.RouterRefused, routing.NoRoute):
            return None
        trip = (answer or {}).get("trip") or {}
        parts = [routing.decode_polyline6(leg.get("shape", "")) for leg in trip.get("legs") or []]
        if len(parts) != len(payload["locations"]) - 1 or any(len(p) < 2 for p in parts):
            return None
        return trip, parts, graph

    def stress_of(self, parts: list, graph: str | None) -> dict | None:
        """Metres per stress key over `parts`, or None where they cannot be read. Read as one
        line, not a call a part; part by part where that has no match."""
        if self.router.trace is None or self.router.low():
            return None
        whole = [joined(parts)]
        try:
            for lines in (whole, parts) if len(parts) > 1 else (whole,):
                stress = self.router.trace(lines, graph, max(self.router.left(), 0.1))
                if stress is not None or self.router.low():
                    return stress
            return None
        except routing.PlanCancelled:
            raise
        except Exception:  # noqa: BLE001 - a ride with its levels unread is still a ride
            logger.info("hill loop: a stretch's stress could not be read", exc_info=True)
            return None

    def stretch(self, key: Key) -> Stretch | None:
        a, b = key
        if a == b:
            payload = self.payload_of(hillseek.via_points(self.climbs[a]))
            tries = [payload]
        else:
            out = self.start if a == HOME else ends_of(self.climbs[a])[1]
            into = self.start if b == HOME else ends_of(self.climbs[b])[0]
            closed = [p for c in key if c != HOME for p in closed_points(self.climbs[c])]
            payload = self.payload_of([out, into])
            for place, c, end in ((0, a, -2), (1, b, 0)):
                if c != HOME:
                    line = self.climbs[c].line
                    payload["locations"][place] |= {
                        "heading": bearing(line[end], line[end + 1]),
                        "heading_tolerance": HEADING_TOLERANCE,
                    }
            shut = {**payload, "exclude_locations": [{"lon": x, "lat": y} for x, y in closed]}
            tries = [shut, self.payload_of([out, into])]
        for payload in tries:
            got = self.call(payload)
            if got is None:
                continue
            trip, parts, graph = got
            return Stretch(
                line=joined(parts),
                metres=routing._trip_length_m(trip),
                climb_m=routing._climb_of(trip),
                turns=refine.turn_load(trip),
                unread=(parts, graph),
            )
        return None

    def results(self, futures: Sequence) -> list:
        """What each of the pool's calls gave, `FAILED` for one that failed."""
        out = []
        for future in futures:
            try:
                out.append(routing.await_future(future))
            except routing.PlanCancelled:
                raise
            except (routing.RouterUnavailable, routing.DeadlineExceeded):
                self.unanswered += 1
                out.append(FAILED)
            except Exception:  # noqa: BLE001 - one call's failure is not the search's
                logger.info("hill loop: a stretch could not be ridden", exc_info=True)
                out.append(FAILED)
        return out

    def read(self, key: Key) -> None:
        """A ridden stretch's stress, read only once a loop near the best wants it: until then
        it is taken as quiet, so a busy one is found out before it is ridden."""
        stretch = self.paper.known[key]
        parts, graph = stretch.unread
        stretch.unread = None
        stretch.stress = self.stress_of(parts, graph)

    def learn(self, keys: Sequence[Key], unread: Sequence[Key] = ()) -> None:
        self.asked.update(keys)
        reads = [parallel.submit(self.read, key) for key in unread]
        found = self.results([parallel.submit(self.stretch, key) for key in keys])
        self.results(reads)
        for key, stretch in zip(keys, found, strict=True):
            if stretch is FAILED:
                if key not in self.failed:
                    # No answer is not "no way": asked once more, should a loop still want it.
                    self.failed.add(key)
                    self.asked.discard(key)
                    continue
                stretch = None
            if stretch is None:
                # No way there: never worth it on paper.
                line = [self.start, self.start]
                stretch = Stretch(line=line, metres=10 * self.target_m, climb_m=0.0)
            self.paper.add(key, stretch)
        self.paper.settle()

    # --- The loops

    def orders(self) -> list[tuple[int, ...]]:
        """The loops worth most, best first, each of stretches the router has ridden."""
        rng = random.Random(SEED)
        seen: dict[tuple[int, ...], None] = {}
        loops: list[tuple[int, ...]] = []
        took = 0.0
        for _ in range(ROUNDS):
            left = self.router.left()
            # A round as long as the last must leave the whole loops their time.
            if left - took < self.whole_s:
                break
            loops = solve(self.paper, AIM * self.target_m, ASKED_LOOPS, rng, loops)
            wanted = dict.fromkeys(k for o in loops for k in keys_of(o) if k not in self.asked)
            unread = self.unread(loops[:READ_LOOPS])
            seen.update(dict.fromkeys(loops))
            if not wanted and not unread:
                break
            self.learn(list(wanted), unread)
            took = left - self.router.left()
        known = self.paper.known
        ridden = [o for o in seen if all(k in known for k in keys_of(o))]
        fits = [o for o in ridden if self.paper_m(o) <= OVER * self.target_m]
        return sorted(fits, key=self.paper_worth, reverse=True)

    def unread(self, orders: Sequence) -> list[Key]:
        """The stretches of `orders` ridden but with their stress not read."""
        known = self.paper.known
        keys = dict.fromkeys(k for o in orders for k in keys_of(o))
        return [k for k in keys if k in known and known[k].unread]

    def paper_m(self, order: Sequence[int]) -> float:
        return sum(self.paper.known[k].metres for k in keys_of(order))

    def paper_worth(self, order: Sequence[int]) -> float:
        keys = keys_of(order)
        worth = sum(self.paper.known[k].worth for k in keys)
        short = max(0.0, self.target_m - self.paper_m(order))
        return worth - RETRACE_COST * self.paper.twice_m(keys) - SHORT_COST * short

    def whole(self, points: list[LonLat]) -> Ride | None:
        got = self.call(self.payload_of([self.start, *points, self.start]))
        if got is None:
            return None
        trip, parts, graph = got
        ride = Ride(
            parts=parts,
            metres=routing._trip_length_m(trip),
            climb_m=routing._climb_of(trip),
            retrace_m=0.0,
            graph=graph,
            turns=refine.turn_load(trip),
        )
        ride.short_m = max(0.0, self.target_m - ride.metres)
        ride.retrace_m = retraced(ride.line)
        ride.stress = self.stress_of(parts, graph)
        return ride

    def near(self, ride: Ride) -> bool:
        return UNDER * self.target_m <= ride.metres <= OVER * self.target_m

    def ridden(self, order: Sequence[int]) -> Ride | None:
        """The loop ridden whole through as few points as keep it: one up each climb to start
        with, then one more on each stretch where the ride left it, until it is worth about what
        it was on paper. The best of those near the length asked."""
        keys = keys_of(order)
        points: dict[Key, dict[float, LonLat]] = {k: {} for k in keys}
        for c in order:
            points[c, c][self.climbs[c].length_m / 2] = middle_of(self.climbs[c])
        best = None
        worth = self.paper_worth(order)
        for _ in range(WHOLE_RIDES):
            asked = [p for k in keys for _at, p in sorted(points[k].items())]
            ride = self.results([parallel.submit(self.whole, asked)])[0]
            if ride is None or ride is FAILED:
                break
            # One whose stress went unread for want of time only looks calmer.
            blind = best is not None and best.stress is not None and ride.stress is None
            if self.near(ride) and not blind and (best is None or ride.score > best.score):
                best = ride
            if (
                best is ride and ride.score >= worth - (1 - KEEPS) * abs(worth)
            ) or self.router.low():
                break
            _cells, rode = cells_of(ride.line, self.paper.plane)
            left = [(missed(self.paper.known[k], rode, self.paper.plane), k) for k in keys]
            # The longest first, while there is room for a point.
            left = sorted((m for m in left if m[0]), key=lambda m: -m[0][0])
            left = left[: MAX_POINTS - len(asked)]
            if not left:
                break
            for (_run, along, point), key in left:
                points[key][along] = point
        return best


def retraced(line: Sequence[LonLat]) -> float:
    """The metres of a loop on a way it has already ridden, either way."""
    return hillseek.retrace_m([line])


def apart(orders: Sequence, taken: Sequence[set[int]], count: int) -> list[tuple[int, ...]]:
    """The first `count` of `orders` with most of their climbs in no other and in none of
    `taken`."""
    out: list[tuple[int, ...]] = []
    for order in orders:
        mine = set(order)
        others = [*taken, *map(set, out)]
        if len(out) < count and all(len(mine & t) <= 0.5 * min(len(mine), len(t)) for t in others):
            out.append(order)
    return out


def search(router, start, target_m: float, payload_of, climbs, count: int):
    """The finder after its search over `climbs` (`nearby`'s), and up to `count` loops ridden, best
    first, no two with most of their climbs the same. No loop: no hills to speak of here."""
    finder = Finder(router, start, target_m, payload_of, climbs)
    rides: list[Ride] = []
    taken: list[set[int]] = []
    orders = finder.orders() if climbs else []
    tried = 0

    def offered() -> list[Ride]:
        rides.sort(key=lambda ride: -ride.score)
        return rides[:1] + [r for r in rides[1:] if r.retrace_m <= TWICE_OK * r.metres]

    while (more := count - len(offered())) > 0 and tried < MAX_WHOLE and router.left() > 0:
        batch = apart(orders, taken, min(more, MAX_WHOLE - tried))
        if not batch:
            break
        unread = finder.unread(batch)
        if unread and not router.low():
            # Taken as quiet so far: read, they may not be the best.
            finder.learn([], unread)
            orders.sort(key=finder.paper_worth, reverse=True)
            continue
        # The best few not yet tried, ridden side by side.
        tried += len(batch)
        orders = [o for o in orders if o not in batch]
        futures = [parallel.submit(finder.ridden, order) for order in batch]
        for order, ride in zip(batch, finder.results(futures), strict=True):
            if ride is not None and ride is not FAILED:
                taken.append(set(order))
                rides.append(ride)
    return finder, offered()
