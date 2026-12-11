"""Hill seek: a candidate generator that goes looking for climbs near the line.

Why. Right of the hills detent on Mountain Goat (`presets.Preset.hills_tolerate`
False, OWNER-DECISIONS 242) the planner picks the route that climbs most within the
distance budget (`routing.choose_climb`, `presets.seek_distance_ratio`). Before this
module it chose only among the router's own three alternatives, and those are the
router's near-ties on time: they rarely go out of their way for a hill.
OWNER-DECISIONS 205, FOLLOWUP-HILL-SEEK: "a candidate generator that finds climbs
near the line and routes through them, like the trail seek" (`core.trailseek`).

What it does. It reads the Climbs layer's file (frontend/src/climb-data/climbs.json,
every categorised climb on the routable network, Cat 5 to HC: `pipeline.climb_layer`,
`routemaker.climb_categories`). That file is written at build time and committed, so
nothing here needs a map rebuild; a host without it (or with a file it cannot read)
plans as before, and the answer says so. The climbs it looks at are those inside the
distance budget's corridor: an ellipse round the straight line from the start to the
end, the set of climbs a route could ride and still be within the budget,

    CIRCUITY x (start to the climb's foot + the climb's summit to the end)
        + the climb's length <= ratio x the direct route's length

where the direct route is the router's own at the detent and `ratio` the dial's
(1.05 at 10, 1.5 at 100), so the corridor widens as the dial goes right. A climb the
router's own routes already ride is left out (it adds nothing), as is a mostly
unpaved one when the rider has asked to avoid gravel. They are ranked as the climb
search will weigh their routes (residual panel 2026-12-11, Mountain Goat 2): by the height
they gain less the extra riding they are estimated to cost (`net_m`), then one whose summit
leads on toward the end (`onward`), then category, height and the shorter estimate.

From the ranking it proposes: the climbs alone that fit HEADROOM of the budget and net
something, best first, and after the first two the best climb with the best other one
beside it (both ridden, in the order that is shorter). `MAX_CANDIDATES` are asked at once,
and a route that comes back over the budget, doubling back or not at all is replaced by
the next, at most `MAX_ASKS` router calls in all, inside the seek's own time. A plan with
stops or a loop is sought leg by leg (`seek_legs`). Each climb is asked for as `through`
locations along its line from its foot to its summit (`via_points`), in that order, so the
router rides it uphill.
This module only proposes; `core.routing` asks the router and adds what it answers
to the router's own routes, and `choose_climb` picks among them all, with the same
budget and the same measure of climbing as before, less a route that doubles back on
itself for its climbing (`retrace_m`), and passing over a busy climb for a calm route that
climbs about as well unless the rider chose the climb (`rides_busy`, `chosen`; the owner,
2026-11-08).

Naming. `ridden` finds the climbs a route rides uphill - the front end's rule for its
"climbs on your route" list (`climbsAlongRoute`, frontend/src/lib/climbs.ts), kept
the same - and `entries` words each as a description entry: category, length and
height gained, US units first and the metric in brackets.

Everything here is pure (no database, no router), so that it can be tested alone;
`load` is the one place that reads a file, and `ask_each` the one that uses the plan's
pool (`core.parallel`) to start the caller's asks together.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from routemaker import climb_categories, climb_exclusions
from routemaker import profile as profile_rules
from routemaker.describe import point_words
from routemaker.geo import Point, haversine
from routemaker.lang import spanish, t

from . import parallel
from .trailseek import Plane, RouteLine

logger = logging.getLogger(__name__)

# The Climbs layer's file, as committed (docker/api.Dockerfile copies it into the
# api image beside the source).
CLIMBS_FILE = (
    Path(__file__).resolve().parents[2] / "frontend" / "src" / "climb-data" / "climbs.json"
)
# The file's format (`pipeline.climb_layer.FORMAT_VERSION`); another is not read.
FORMAT_VERSION = 1

# Roads run about this much longer than the straight line between two points (a
# typical detour index for a street grid): the corridor's estimate of the way to a
# climb's foot and from its summit.
CIRCUITY = 1.2
# The router calls one plan starts at once for the seek, as the trail seek's
# `SEEK_MAX_CANDIDATES` ...
MAX_CANDIDATES = 3
# ... and the most it makes in all: a route that comes back over the budget, doubling back or
# not at all is replaced by the next proposal while the seek's own time lasts (`ask_each`'s
# `want`; residual panel 2026-12-11, Mountain Goat 2: the seek stopped at three asks, not three
# usable routes, and 31 of 33 routes were thrown away). A retry (the dirt seek's run cut back)
# takes a proposal's place, not one more; a plan sought leg by leg makes one more call, the best
# of each leg together (`seek_legs`). Our default (unmeasured); every ask is inside SEEK_BUDGET_S
# and the plan's deadline.
MAX_ASKS = 6
# The hill seek's own: it asks on while it has time and under MAX_CANDIDATES usable routes
# (`ask_each`'s `want`), to this many calls (r7 panel 2026-12-11, Mountain Goat 2.3: six calls
# ended the seek with seconds of its SEEK_BUDGET_S left, five of them doubling back, and the
# plan kept the flat route). The time box is the bound on planning time; this is the bound
# on calls. Twice MAX_ASKS: our default, unmeasured.
HILL_MAX_ASKS = 2 * MAX_ASKS
# A climb is asked for alone only where its estimate is at most this share of the budget, and
# a pair only where theirs is: the estimate is straight lines at an average circuity, and a
# climb whose estimate just fitted came back over the budget (residual panel 2026-12-11,
# Mountain Goat 2: 17 of 33 routes over it). Our default (unmeasured), the panel's guess.
HEADROOM = 0.85
# What a metre of extra riding must earn in climbing: the climb search's own floor
# (`routing.CLIMB_PER_EXTRA_M`, half the grade the profile chart lists a climb from), so the
# seek ranks its climbs as the choice will weigh their routes. Derived, no number of ours.
CLIMB_PER_EXTRA_M = profile_rules.MIN_CLIMB_GRADE / 2
# The seek's own budget (seconds), from when it starts.
SEEK_BUDGET_S = 8.0
# The least a router call is started with (seconds): a /route with through points.
ROUND_MIN_S = 2.0
# What is kept back from the plan's budget for the answer's own traces (seconds), as
# the traffic-wins check keeps (`routing.MIDDLE_TRACE_RESERVE_S`).
TRACE_RESERVE_S = 8.0
# The via points sit this far in from the climb's foot and summit (metres), so that
# the router snaps to the climb and not to the road across its end (the trail
# seek's `VIA_INSET_M`) ...
VIA_INSET_M = 25.0
# ... and about this far apart up it (metres), with at least a middle one and no
# more than MAX_VIAS on one climb, so that a long climb is not cut short by a road
# that leaves and rejoins it.
VIA_SPACING_M = 1_500.0
MAX_VIAS = 6
# Two climbs ridden in one route must be this far apart (metres) at their feet and
# at their summits: two sides of one hill are a climb and a descent of each other.
PAIR_GAP_M = 300.0
# How close the route must pass every point of a climb's line to ride it, and the
# ridden stretch's length against the climb's (the front end's ON_CLIMB_M and its
# 0.8 to 1.3).
ON_CLIMB_M = 50.0
RIDDEN_MIN = 0.8
RIDDEN_MAX = 1.3
# The route's grid (`trailseek.RouteLine`) keeps a point every 25 m
# (`trailseek.ROUTE_STEP_M`), so its quick test of a climb's ends reaches this much
# further than the exact one.
GRID_SLACK_M = 25.0

METRES_PER_MILE = 1609.344
FEET_PER_METRE = 3.28084

LonLat = tuple[float, float]
# Higher is better: HC, then 1 to 5.
CATEGORY_RANK = {
    name: len(climb_categories.CATEGORIES) - i
    for i, (name, _score) in enumerate(climb_categories.CATEGORIES)
}


class OutOfTime(Exception):
    """The router or the plan's budget ran out during the seek."""


def _metres(a: Sequence[float], b: Sequence[float]) -> float:
    return haversine(Point(a[0], a[1]), Point(b[0], b[1]))


@dataclass(frozen=True)
class Climb:
    """One categorised climb from the file, its line from its foot to its summit."""

    id: str
    category: str
    length_m: float
    gain_m: float
    grade_pct: float
    line: tuple[LonLat, ...]
    unpaved: bool = False
    name: str | None = None
    # What most of it is ridden on ("p" path, "g" gravel, "m" mountain-bike trail, "" road)
    # and whether most of its roads are LTS 3 or higher (the file's `s` and `b`).
    surface: str = ""
    busy: bool = False

    @property
    def foot(self) -> LonLat:
        return self.line[0]

    @property
    def summit(self) -> LonLat:
        return self.line[-1]

    @property
    def rank(self) -> int:
        return CATEGORY_RANK.get(self.category, 0)


# --- The file ----------------------------------------------------------------------

_cache: dict[str, tuple[tuple[int, int], tuple[Climb, ...] | None]] = {}
# The paths found missing, so that a host without the file logs it once, not every plan.
_missing: set[str] = set()


def parse(doc: object) -> tuple[Climb, ...] | None:
    """The climbs of the file's document, or None where it is not the file's shape. An
    entry that is not a categorised climb with a line is left out, and so is one taken
    off by hand for not being a public way open to bikes (`routemaker.climb_exclusions`)."""
    if not isinstance(doc, dict) or doc.get("version") != FORMAT_VERSION:
        return None
    rows = doc.get("climbs")
    if not isinstance(rows, list):
        return None
    out: list[Climb] = []
    for row in rows:
        try:
            line = tuple((float(lon), float(lat)) for lon, lat in row["line"])
            climb = Climb(
                id=str(row["id"]),
                category=str(row["c"]),
                length_m=float(row["l"]),
                gain_m=float(row["r"]),
                grade_pct=float(row["g"]),
                line=line,
                unpaved=bool(row.get("u")),
                name=row.get("n") or None,
                surface=str(row.get("s") or ""),
                busy=bool(row.get("b")),
            )
        except (KeyError, TypeError, ValueError):
            continue
        if climb_exclusions.is_excluded(climb.id):
            continue
        if len(line) >= 2 and climb.category in CATEGORY_RANK and climb.length_m > 0:
            out.append(climb)
    return tuple(out)


def load(path: Path | str | None = None) -> tuple[Climb, ...] | None:
    """The climbs in the Climbs layer's file, read once and again only when it
    changes; None where there is no file or it cannot be read (the seek then does
    not run)."""
    path = Path(path or CLIMBS_FILE)
    try:
        stat = path.stat()
    except OSError:
        if str(path) not in _missing:
            _missing.add(str(path))
            logger.warning("there is no climbs file at %s; the hill seek is off", path)
        return None
    # Back again: should it go missing later, that is said again.
    _missing.discard(str(path))
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _cache.get(str(path))
    if cached is not None and cached[0] == key:
        return cached[1]
    try:
        climbs = parse(json.loads(path.read_bytes()))
    except (OSError, ValueError):
        climbs = None
    if climbs is None:
        logger.warning("the climbs file %s could not be read; the hill seek is off", path)
    _cache[str(path)] = (key, climbs)
    return climbs


# --- The corridor ------------------------------------------------------------------


def estimate_m(
    start: LonLat, end: LonLat, climbs: Sequence[Climb], circuity: float = CIRCUITY
) -> float:
    """How long a route from `start` to `end` riding `climbs` in order is estimated
    to be: `circuity` (CIRCUITY, or the plan's own where the caller knows it,
    `dirtseek.plan_circuity`) times the straight lines between them, plus the climbs."""
    way = 0.0
    at = start
    for climb in climbs:
        way += _metres(at, climb.foot)
        at = climb.summit
    way += _metres(at, end)
    return circuity * way + sum(c.length_m for c in climbs)


def net_m(start: LonLat, end: LonLat, climbs: Sequence[Climb], circuity: float = CIRCUITY) -> float:
    """What a route riding `climbs` is estimated to net over the direct one, as the climb
    search's worth rule weighs it (`routing.choose_climb`): the height they gain less
    CLIMB_PER_EXTRA_M for each metre the route is estimated longer for them (its estimate
    over the same estimate through no climb, which at the plan's own circuity is the
    router's own route)."""
    longer = max(
        0.0, estimate_m(start, end, climbs, circuity) - estimate_m(start, end, (), circuity)
    )
    # A climb that does not lead on is ridden back down: its own length again (r7 panel
    # 2026-12-11, Mountain Goat 2.3: 46 of 82 asks came back doubling back, `onward` only
    # breaking ties between climbs of the same estimated worth). A price in the ranking and
    # in what is worth asking, not a bar: a big climb off the line can still be asked. Its
    # length once more is the panel's fix, our default, unmeasured.
    longer += sum(c.length_m for c in climbs if not onward(c, end))
    return sum(c.gain_m for c in climbs) - CLIMB_PER_EXTRA_M * longer


def onward(climb: Climb, end: LonLat) -> bool:
    """Whether the climb's summit is no further from the end than its foot: ridden up, the
    route goes on from the top, and need not come back down the way it went up (residual
    panel 2026-12-11, Mountain Goat 2: 14 of 33 routes dropped for doubling back)."""
    return _metres(climb.summit, end) <= _metres(climb.foot, end)


def preference(
    climb: Climb, start: LonLat, end: LonLat, circuity: float = CIRCUITY
) -> tuple[float, bool, int, float, float]:
    """The ranking's key, smallest first: the most estimated net worth (`net_m`), then a
    climb that leads on toward the end (`onward`), then higher categories, more height and
    the shorter estimate. Residual panel 2026-12-11, Mountain Goat 2: ranked by category
    first, the three asks went to the biggest climbs at the corridor's edge, the likeliest
    to come back over the budget or doubling back, and no plan rode a sought climb."""
    return (
        -net_m(start, end, (climb,), circuity),
        not onward(climb, end),
        -climb.rank,
        -climb.gain_m,
        estimate_m(start, end, (climb,), circuity),
    )


def in_corridor(
    climbs: Iterable[Climb],
    start: LonLat,
    end: LonLat,
    budget_m: float,
    avoid_gravel: bool = False,
    circuity: float = CIRCUITY,
) -> list[Climb]:
    """The climbs a route within `budget_m` could ride, best first (`circuity`: as
    `estimate_m`'s)."""
    near = [
        c
        for c in climbs
        if not (avoid_gravel and c.unpaved) and estimate_m(start, end, (c,), circuity) <= budget_m
    ]
    return sorted(near, key=lambda c: preference(c, start, end, circuity))


def apart(a: Climb, b: Climb) -> bool:
    """Whether two climbs are far enough apart to be ridden in one route."""
    return _metres(a.foot, b.foot) >= PAIR_GAP_M and _metres(a.summit, b.summit) >= PAIR_GAP_M


def ordered(start: LonLat, end: LonLat, a: Climb, b: Climb) -> tuple[Climb, Climb]:
    """Two climbs in the order that makes the shorter route (the same at any circuity)."""
    if estimate_m(start, end, (b, a)) < estimate_m(start, end, (a, b)):
        return b, a
    return a, b


def propose(
    near: Sequence[Climb],
    start: LonLat,
    end: LonLat,
    budget_m: float,
    limit: int = MAX_ASKS,
    circuity: float = CIRCUITY,
) -> list[tuple[Climb, ...]]:
    """What to ask the router for, best bet first (`near` in `in_corridor`'s order;
    `circuity`: as `estimate_m`'s), each inside HEADROOM of the budget and worth something
    by `net_m`:

    - the climbs alone, each apart from those already asked for;
    - after the first two, the best climb with the best other one beside it, where the two
      are estimated to net more than it alone (both ridden, in the shorter order).

    Singles come first (residual panel 2026-12-11, Mountain Goat 2): a pair is the
    likeliest to come back over the budget."""
    if limit < 1:
        return []
    room = HEADROOM * budget_m
    fits = [
        c
        for c in near
        if estimate_m(start, end, (c,), circuity) <= room and net_m(start, end, (c,), circuity) > 0
    ]
    if not fits:
        return []
    singles: list[tuple[Climb, ...]] = []
    for climb in fits:
        if all(apart(climb, c) for (c,) in singles):
            singles.append((climb,))
    first = fits[0]
    alone = net_m(start, end, (first,), circuity)
    pair = None
    for other in fits[1:]:
        if not apart(first, other):
            continue
        both = ordered(start, end, first, other)
        if (
            estimate_m(start, end, both, circuity) <= room
            and net_m(start, end, both, circuity) > alone
        ):
            pair = both
            break
    out = singles[:2] + ([pair] if pair else []) + singles[2:]
    return out[:limit]


def unasked(
    near: Sequence[Climb], start: LonLat, end: LonLat, budget_m: float, circuity: float = CIRCUITY
) -> dict[str, int]:
    """Why climbs of `near` are not asked for (`Seek.dropped`): `headroom` (the estimate past
    HEADROOM of the budget) and `not_worth` (estimated to net nothing, `net_m`)."""
    out = {"headroom": 0, "not_worth": 0}
    for c in near:
        if estimate_m(start, end, (c,), circuity) > HEADROOM * budget_m:
            out["headroom"] += 1
        elif net_m(start, end, (c,), circuity) <= 0:
            out["not_worth"] += 1
    return out


def _along(line: Sequence[LonLat], plane: Plane) -> list[float]:
    out = [0.0]
    for a, b in zip(line, line[1:], strict=False):
        out.append(out[-1] + math.dist(plane.xy(*a), plane.xy(*b)))
    return out


def _point_at(line: Sequence[LonLat], along: Sequence[float], metres: float) -> LonLat:
    for i in range(1, len(line)):
        if along[i] >= metres:
            span = along[i] - along[i - 1]
            f = (metres - along[i - 1]) / span if span > 0 else 0.0
            a, b = line[i - 1], line[i]
            return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
    return line[-1]


def via_points(climb: Climb) -> list[LonLat]:
    """The through points that ask for a climb, from near its foot to near its
    summit: VIA_INSET_M in from each end and at most about VIA_SPACING_M apart
    between, at least three and no more than MAX_VIAS."""
    plane = Plane(climb.foot, climb.summit)
    along = _along(climb.line, plane)
    total = along[-1]
    inset = min(VIA_INSET_M, total / 4)
    inner = total - 2 * inset
    steps = min(MAX_VIAS - 1, max(2, math.ceil(inner / VIA_SPACING_M)))
    return [_point_at(climb.line, along, inset + inner * k / steps) for k in range(steps + 1)]


def vias_of(climbs: Sequence[Climb]) -> list[LonLat]:
    out: list[LonLat] = []
    for climb in climbs:
        out.extend(via_points(climb))
    return out


# --- Along a route -----------------------------------------------------------------


@dataclass(frozen=True)
class Ridden:
    """A climb a route rides uphill, and where along the route (metres, the line's
    own measure) it starts and reaches the summit."""

    climb: Climb
    start_m: float
    summit_m: float


def ridden(
    coordinates: Sequence[LonLat],
    climbs: Iterable[Climb],
    tolerance_m: float = ON_CLIMB_M,
) -> list[Ridden]:
    """The climbs the route rides uphill, in the order it reaches them: every point of
    the climb's line, foot to summit, within `tolerance_m` of the route, each further
    along it than the one before (a descent of the same road does not count), and the
    stretch of route from the foot to the summit RIDDEN_MIN to RIDDEN_MAX times the
    climb's length (a route that leaves the climb and comes back does not ride it).
    The front end's `climbsAlongRoute`, in Python."""
    if len(coordinates) < 2:
        return []
    plane = Plane(coordinates[0], coordinates[-1])
    xy = [plane.xy(lon, lat) for lon, lat in coordinates]
    cumulative = [0.0]
    for a, b in zip(xy, xy[1:], strict=False):
        cumulative.append(cumulative[-1] + math.dist(a, b))
    # The route's grid: which climbs come near it at all, before the ordered walk.
    near = RouteLine(xy, radius=tolerance_m + GRID_SLACK_M)

    def place(x: float, y: float, i: int) -> tuple[float, float] | None:
        """(metres along, metres away) of the nearest point of segment i."""
        ax, ay = xy[i - 1]
        bx, by = xy[i]
        if x < min(ax, bx) - tolerance_m or x > max(ax, bx) + tolerance_m:
            return None
        if y < min(ay, by) - tolerance_m or y > max(ay, by) + tolerance_m:
            return None
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / length2))
        away = math.hypot(x - (ax + t * dx), y - (ay + t * dy))
        if away > tolerance_m:
            return None
        return cumulative[i - 1] + t * math.sqrt(length2), away

    def first_near(x: float, y: float, segment: int, from_m: float) -> tuple[int, float] | None:
        for i in range(max(1, segment), len(xy)):
            hit = place(x, y, i)
            if hit is not None and hit[0] + 1e-6 >= from_m:
                return i, hit[0]
        return None

    def last_near(x: float, y: float, segment: int, to_m: float) -> tuple[int, float] | None:
        for i in range(min(segment, len(xy) - 1), 0, -1):
            hit = place(x, y, i)
            if hit is not None and hit[0] <= to_m + 1e-6:
                return i, hit[0]
        return None

    out: list[Ridden] = []
    for climb in climbs:
        points = [plane.xy(lon, lat) for lon, lat in climb.line]
        if near.nearest(*points[0]) is None or near.nearest(*points[-1]) is None:
            continue
        segment, along = 1, 0.0
        hits: list[tuple[int, float]] = []
        for x, y in points:
            hit = first_near(x, y, segment, along)
            if hit is None:
                break
            hits.append(hit)
            segment, along = hit
        if len(hits) < len(points):
            continue
        # Back from the summit: the last time before it that the route passed each
        # point, so a route that rolls down the climb first starts it at the turn.
        start = hits[-1]
        for x, y in reversed(points[:-1]):
            hit = last_near(x, y, *start)
            if hit is None:
                break
            start = hit
        length = along - start[1]
        if not (RIDDEN_MIN * climb.length_m <= length <= RIDDEN_MAX * climb.length_m):
            continue
        out.append(Ridden(climb, start[1], along))
    return sorted(out, key=lambda r: r.start_m)


def candidates_for_naming(
    climbs: Iterable[Climb], start: LonLat, end: LonLat, route_m: float
) -> list[Climb]:
    """The climbs a route of `route_m` from `start` to `end` could ride: a route
    passes its climbs' feet and summits in order, so they lie within its own length's
    ellipse (the straight lines are no longer than the route between them), give or
    take the tolerance at each end."""
    reach = route_m + 2 * ON_CLIMB_M
    return [
        c
        for c in climbs
        if _metres(start, c.foot) + _metres(c.foot, c.summit) + _metres(c.summit, end) <= reach
    ]


# --- In words ----------------------------------------------------------------------


def _feet(metres: float) -> str:
    return f"{round(metres * FEET_PER_METRE):,} ft ({round(metres):,} m)"


def climb_words(climb: Climb) -> str:
    """ "Category 4 climb, 0.8 miles (1.3 km) at 5.0%, 262 ft (80 m) gained": the
    Climbs layer's name for it (`climb_categories.describe`, the map's accessible
    name) and the height gained, feet and metres each with a thousands separator
    ("2,930 ft (893 m)"), as the front end's `formatClimb` says it. The category and
    grade are the file's: its whole metres would not always score the same category
    again."""
    name = (
        t("Hors catégorie (HC) climb")
        if climb.category == "HC"
        else t("Category {category} climb", category=climb.category)
    )
    miles = climb.length_m / METRES_PER_MILE
    one = math.isclose(round(miles, 1), 1.0)
    mi = t("{n} mile", n=f"{miles:.1f}") if one else t("{n} miles", n=f"{miles:.1f}")
    return t(
        "{name}, {mi} ({km} km) at {grade}%, {gain} gained",
        name=name,
        mi=mi,
        km=f"{climb.length_m / 1000:.1f}",
        grade=f"{climb.grade_pct:.1f}",
        gain=_feet(climb.gain_m),
    )


def sentence(item: Ridden, scale: float = 1.0) -> str:
    """One line of the description: "At 3.2 mi (5.1 km): Snider Lane, Category 4 climb,
    0.8 miles (1.3 km) at 5.0%, 262 ft (80 m) gained, to the summit at 4.0 mi (6.4 km)."
    with the climb's name where the file has one (`pipeline.climb_names`) and, where it
    says so, that it is mostly unpaved."""
    climb = item.climb
    said = climb_words(climb)
    if climb.name and spanish():
        # "Snider Lane, subida de categoría 4": a common noun after the name (English keeps
        # "Category", the classification's own name).
        said = said[:1].lower() + said[1:]
    named = f"{climb.name}, " if climb.name else ""
    text = t(
        "At {where}: {climb}, to the summit at {summit}.",
        where=point_words(item.start_m * scale),
        climb=f"{named}{said}",
        summit=point_words(item.summit_m * scale),
    )
    if climb.unpaved:
        text += t(" Mostly unpaved.")
    return text


def row(item: Ridden, scale: float = 1.0) -> dict:
    """The answer's `hills_seek.climbs` row for a climb ridden."""
    climb = item.climb
    return {
        "id": climb.id,
        "category": climb.category,
        "length_m": round(climb.length_m),
        "gain_m": round(climb.gain_m),
        "grade_pct": climb.grade_pct,
        "from_m": round(item.start_m * scale),
        "to_m": round(item.summit_m * scale),
        "unpaved": climb.unpaved,
        "name": climb.name,
        "text": climb_words(climb),
        "sought": False,
    }


def entry(item: Ridden, scale: float = 1.0) -> dict:
    """A description entry (`routemaker.describe`'s shape), kind "climb": from the
    climb's foot to its summit along the route, scaled to the router's length."""
    at, to = item.start_m * scale, item.summit_m * scale
    return {
        "kind": "climb",
        "from_m": round(at),
        "to_m": round(to),
        "from_mi": round(at / METRES_PER_MILE, 2),
        "to_mi": round(to / METRES_PER_MILE, 2),
        "street": item.climb.name,
        "tier": None,
        "facility": None,
        "turn": None,
        "severity": None,
        "via": None,
        "group": None,
        "surface": "unpaved" if item.climb.unpaved else None,
        "text": sentence(item, scale),
        "text_lanes_hidden": None,
    }


def with_entries(description: list[dict] | None, added: list[dict]) -> list[dict] | None:
    """The description with `added` in route order, each before the entry that starts
    where it does or after it (so after the stretch it begins in); None stays None."""
    if description is None or not added:
        return description
    out: list[dict] = []
    pending = sorted(added, key=lambda e: e["from_m"])
    for item in description:
        while pending and pending[0]["from_m"] <= item["from_m"]:
            out.append(pending.pop(0))
        out.append(item)
    out.extend(pending)
    return out


# --- The choice --------------------------------------------------------------------
#
# The owner, 2026-11-08 (hunt P3, V7): "Skip busy climbs if there's a better calm one, yes,
# unless intentionally chosen". Before, `routing.choose_climb` kept the route that climbs most
# whatever roads its climbs were on, and whatever it rode to get the climbing.

# A route that rides a busy climb (the file's `busy`: most of its roads LTS 3 or higher) is
# passed over for a calm one that climbs at least this share as much ("about as well").
CALM_CLIMB_SHARE = 0.8
# A point of the plan within this of a climb's line chose it (the climb card's "Ride this
# climb" puts its foot and top in the plan; a climb searched for by name is a point on it):
# a chosen climb is never passed over for being busy. The ridden rule's reach (ON_CLIMB_M).
CHOSEN_M = ON_CLIMB_M
# Doubling back: the route resampled every RETRACE_STEP_M; a sample within RETRACE_MATCH_M of
# one at least RETRACE_GAP_M earlier along the same leg, running the same way or the other
# (not across it: a road crossed twice is no retrace), counts its step as ridden again.
RETRACE_STEP_M = 10.0
RETRACE_MATCH_M = 12.0
RETRACE_GAP_M = 60.0
# How parallel the two stretches must be (|cos| of the angle between them): about 45 degrees.
RETRACE_PARALLEL = 0.7
# A route that rides back over its own way this much more than the router's own is not a
# choice at all (`refine.RETRACE_SLACK_M`, the calm search's own slack for the same test).
RETRACE_SLACK_M = 50.0


def _resampled(line: Sequence[LonLat], plane: Plane) -> list[tuple[float, float, float, float]]:
    """(x, y, dx, dy) every RETRACE_STEP_M along `line` on the plane, with the unit
    direction of the stretch the sample is on."""
    out: list[tuple[float, float, float, float]] = []
    carry = 0.0
    for a, b in zip(line, line[1:], strict=False):
        ax, ay = plane.xy(*a)
        bx, by = plane.xy(*b)
        length = math.hypot(bx - ax, by - ay)
        if length <= 0:
            continue
        ux, uy = (bx - ax) / length, (by - ay) / length
        at = carry
        while at < length:
            out.append((ax + ux * at, ay + uy * at, ux, uy))
            at += RETRACE_STEP_M
        carry = at - length
    return out


def retrace_m(legs: Sequence[Sequence[LonLat]]) -> float:
    """The metres of a route (its legs' lines, [lon, lat]) that ride back over a way the same
    leg has already ridden, in either direction: an out-and-back to pad a climb (up, down and
    up again), or a climb ridden against the way the route is going. A leg is the stretch
    between the plan's own points, as `refine.retrace_m` counts it: a stop down a dead end is
    the rider's to ride out to and back from."""
    lines = [line for line in legs if len(line) >= 2]
    if not lines:
        return 0.0
    plane = Plane(lines[0][0], lines[-1][-1])
    cell = RETRACE_MATCH_M
    gap = round(RETRACE_GAP_M / RETRACE_STEP_M)
    total = 0.0
    for line in lines:
        seen: dict[tuple[int, int], list[tuple[int, float, float, float, float]]] = {}
        for i, (x, y, ux, uy) in enumerate(_resampled(line, plane)):
            cx, cy = math.floor(x / cell), math.floor(y / cell)
            again = any(
                i - j >= gap
                and math.hypot(x - ox, y - oy) <= RETRACE_MATCH_M
                and abs(ux * ox_u + uy * oy_u) >= RETRACE_PARALLEL
                for dx in (-1, 0, 1)
                for dy in (-1, 0, 1)
                for j, ox, oy, ox_u, oy_u in seen.get((cx + dx, cy + dy), ())
            )
            if again:
                total += RETRACE_STEP_M
            seen.setdefault((cx, cy), []).append((i, x, y, ux, uy))
    return total


def chosen(climb: Climb, points: Sequence[Sequence[float]]) -> bool:
    """Whether one of the plan's points lies on the climb's line (within CHOSEN_M): the
    rider chose it (the owner: "unless intentionally chosen")."""
    if not points:
        return False
    plane = Plane(climb.foot, climb.summit)
    line = RouteLine([plane.xy(lon, lat) for lon, lat in climb.line], radius=CHOSEN_M)
    for point in points:
        x, y = plane.xy(float(point[0]), float(point[1]))
        if line.nearest(x, y) is not None:
            return True
        # The ends themselves, which the grid's step may fall short of.
        if min(_metres(point, climb.foot), _metres(point, climb.summit)) <= CHOSEN_M:
            return True
    return False


def rides_busy(
    coordinates: Sequence[LonLat], climbs: Iterable[Climb], points: Sequence[Sequence[float]]
) -> bool:
    """Whether the route rides uphill a busy climb (the file's `busy`) the rider did not
    choose (`chosen`)."""
    busy = [c for c in climbs if c.busy and not chosen(c, points)]
    return bool(busy) and bool(ridden(coordinates, busy))


# --- The seek ----------------------------------------------------------------------


@dataclass
class Seek:
    """What the seek did: the routes it found (each with the climbs it asked for) and
    the climbs a route might be named for."""

    trips: list[dict] = field(default_factory=list)
    asked_for: list[tuple[Climb, ...]] = field(default_factory=list)
    # The corridor's climbs, for naming the route kept.
    near: list[Climb] = field(default_factory=list)
    asked: int = 0
    limited: str | None = None
    # Why a route asked for is not among `trips`, by reason, each a count (round 3 review
    # 2026-12-10, C 1 and 4: "asked 3, found 0" did not say which test failed): `refused`
    # (the router had no route through the points), and what the caller's own tests add
    # (`routing.dirt_seek` and `routing.hill_seek`: `over_budget`, `retrace`, each replaced
    # by the next proposal; `dirtseek.seek`: `ridden`, runs not asked for because the
    # router's own routes already ride them, and `not_worth`, runs not asked for because
    # their dirt is not worth the metres they add; `seek_legs`: `headroom` and `not_worth`,
    # climbs not asked for, `unasked`).
    dropped: dict[str, int] = field(default_factory=dict)
    # The hill seek's plain road route (`routing.hill_seek`), asked for through no climb and
    # so not one of `trips`: the trip where the router answered one the plan had not
    # already, and what came of the ask (`found`, `same`: a route the plan already had,
    # `refused`, `time`; None where it was not asked).
    road: dict | None = None
    road_said: str | None = None
    # Where the seek ran leg by leg (`seek_legs`), the legs each of `trips` rides its sought
    # climbs on, in the same order; None where it did not.
    legs: list[tuple[int, ...]] | None = None
    # The router's alternatives asked for leg by leg on a loop or a plan with stops
    # (`routing.hill_seek`): `asked` (router calls) and `found` (routes added to `trips`,
    # each with no climb asked for); None where none was asked.
    alternates: dict | None = None

    # Every proposal a router call was started for, in order (`ask_each`), usable or not.
    tried: list = field(default_factory=list)
    # The second round (`seek_more`): what it asked and found and, where it asked nothing,
    # why; None where it was not wanted. `more`, where the caller set it, runs it.
    second: dict | None = None
    more: Callable[[], list[dict]] | None = None

    def drop(self, why: str, count: int = 1) -> None:
        if count > 0:
            self.dropped[why] = self.dropped.get(why, 0) + count

    def info(self) -> dict:
        said: dict = {
            "near": len(self.near),
            "asked": self.asked,
            "found": len(self.trips),
            "limited": self.limited,
        }
        if self.dropped:
            said["dropped"] = dict(self.dropped)
        if self.road_said is not None:
            said["road"] = self.road_said
        if self.alternates is not None:
            said["alternates"] = dict(self.alternates)
        if self.second is not None:
            said["second_round"] = dict(self.second)
        return said


@dataclass(frozen=True)
class Leg:
    """One leg of a plan the seek looks along: from the plan's point `start` to its next,
    `end`; the most a route may ride on it (`budget_m`); the router's own routes' lines on it
    (`already`), and their circuity (`circuity`, as `estimate_m`'s)."""

    index: int
    start: LonLat
    end: LonLat
    budget_m: float
    already: tuple = ()
    circuity: float = CIRCUITY


def seek(
    climbs: Sequence[Climb] | None,
    start: LonLat,
    end: LonLat,
    budget_m: float,
    already: Sequence[Sequence[LonLat]],
    ask: Callable[[list[LonLat]], dict | None],
    left: Callable[[], float],
    avoid_gravel: bool = False,
    limit: int = HILL_MAX_ASKS,
    circuity: float = CIRCUITY,
    usable: Callable[[dict, tuple], str | None] | None = None,
) -> Seek:
    """Ask the router for routes through the best climbs near the line.

    `climbs` is the file's (None: no file, and nothing is asked: `limited` is
    "no_climbs"); `budget_m` the most a route may be (the dial's ratio times the
    direct route); `already` the router's own routes' lines, whose climbs are not
    asked for again. `ask(vias)` is one router call through the points, answering
    the trip or None where the router has no route, and raising OutOfTime; `left()`
    is the seconds the seek may still spend; `usable(trip, proposal)`, where given, why a route
    answered is no use (`over_budget`, `retrace`; None where it is), and such a route is
    replaced by the next proposal (`ask_each`'s `want`).

    `circuity`: what the ways to a climb's foot and from its summit are estimated at over
    their straight lines; the caller's own plan's where it knows it
    (`dirtseek.plan_circuity`). All-types retest of 2026-12-10: sized at CIRCUITY (1.2)
    beside calm routes that ran 1.4 to 1.7 times the straight line, 11 of the 25 routes
    the seek found on eight Mountain Goat trips came back over the budget (Bethesda to
    Poolesville: both of its through routes), each a router call that bought nothing; the
    dirt seek's runs were sized so in #1628."""
    leg = Leg(0, start, end, budget_m, tuple(already), circuity)
    out = seek_legs(climbs, [leg], lambda by_leg: ask(by_leg[0]), left, avoid_gravel, usable, limit)
    return out


def seek_legs(
    climbs: Sequence[Climb] | None,
    legs: Sequence[Leg],
    ask: Callable[[dict[int, list[LonLat]]], dict | None],
    left: Callable[[], float],
    avoid_gravel: bool = False,
    usable: Callable[[dict, tuple], str | None] | None = None,
    limit: int = HILL_MAX_ASKS,
) -> Seek:
    """`seek` leg by leg (residual panel 2026-12-11, Mountain Goat 1: a loop, or a plan with
    a stop, got no climb search at all, and a loop twice the miles of the one-way climbed
    less). Each leg's climbs are proposed as a two-point plan's are, between its own points
    and within its own share of the budget; the proposals are asked best first, taking the
    legs in turn, and each asks the whole plan with the climb's points on its own leg
    (`ask({leg: vias})`). Where two or more legs found a usable route, the best of each are
    asked once more together, so a loop can climb on its way out and its way back.

    `Seek.near` is every leg's corridor; `Seek.legs` says which legs each route of `trips`
    rides a sought climb on."""
    out = Seek()
    if climbs is None:
        out.limited = "no_climbs"
        return out
    per_leg: list[list[tuple[int, tuple[Climb, ...]]]] = []
    for leg in legs:
        near = in_corridor(climbs, leg.start, leg.end, leg.budget_m, avoid_gravel, leg.circuity)
        out.near.extend(c for c in near if all(c.id != n.id for n in out.near))
        taken = {r.climb.id for line in leg.already for r in ridden(line, near)}
        fresh = [c for c in near if c.id not in taken]
        for why, count in unasked(fresh, leg.start, leg.end, leg.budget_m, leg.circuity).items():
            out.drop(why, count)
        proposals = propose(fresh, leg.start, leg.end, leg.budget_m, limit, leg.circuity)
        per_leg.append([(leg.index, p) for p in proposals])
    # Best first, the legs in turn.
    asks: list[tuple[int, tuple[Climb, ...]]] = []
    for rank in range(max((len(p) for p in per_leg), default=0)):
        asks.extend(p[rank] for p in per_leg if rank < len(p))
    asks = asks[:limit]

    ask_each(out, asks, ask, left, _leg_vias, usable=usable, want=MAX_CANDIDATES, most=limit)
    # The best usable route on each leg, ridden together.
    best: dict[int, tuple[Climb, ...]] = {}
    for index, climbs_on in out.asked_for:
        best.setdefault(index, climbs_on)
    if len(best) > 1 and out.limited is None:
        ask_each(out, [tuple(sorted(best.items()))], ask, left, _leg_vias, usable=usable)
    out.legs = []
    _flatten(out, 0)
    return out


def _leg_vias(proposal: tuple) -> dict[int, list[LonLat]]:
    """A leg-by-leg proposal's through points, by leg: one leg's climbs, or several legs'
    together (`seek_legs`)."""
    if proposal and isinstance(proposal[0], tuple):
        return {index: vias_of(climbs_on) for index, climbs_on in proposal}
    index, climbs_on = proposal
    return {index: vias_of(climbs_on)}


def _flatten(out: Seek, start: int) -> None:
    """`out.asked_for` from `start` on, as `ask_each` left it (each a leg's proposal, or
    several legs' together), made the climbs asked for, and their legs added to `out.legs`."""
    for at in range(start, len(out.asked_for)):
        proposal = out.asked_for[at]
        if proposal and isinstance(proposal[0], tuple):
            out.legs.append(tuple(index for index, _c in proposal))
            out.asked_for[at] = tuple(c for _index, climbs_on in proposal for c in climbs_on)
        else:
            out.legs.append((proposal[0],))
            out.asked_for[at] = proposal[1]


def propose_behind(
    near: Sequence[Climb],
    tried: Iterable[frozenset],
    start: LonLat,
    end: LonLat,
    budget_m: float,
    limit: int = MAX_CANDIDATES,
    circuity: float = CIRCUITY,
) -> list[tuple[Climb, ...]]:
    """The second round's asks on one leg (`seek_more`): the climbs `propose` would ask
    alone (inside HEADROOM of the budget, worth something by `net_m`) that no call was
    started for (`tried`: each proposal's climb ids), the biggest first: the higher category
    (`Climb.rank`), then the more height gained, each apart from those before it. `propose`
    ranks by the estimated net worth, which puts the short climbs on the line first; this is
    the other end of the same list, the sustained climbing the worth rule credits in full.
    No number of its own."""
    room = HEADROOM * budget_m
    tried = set(tried)
    fits = [
        c
        for c in near
        if frozenset((c.id,)) not in tried
        and estimate_m(start, end, (c,), circuity) <= room
        and net_m(start, end, (c,), circuity) > 0
    ]
    out: list[tuple[Climb, ...]] = []
    for climb in sorted(fits, key=lambda c: (-c.rank, -c.gain_m)):
        if len(out) >= limit:
            break
        if all(apart(climb, c) for (c,) in out):
            out.append((climb,))
    return out


def seek_more(
    out: Seek,
    climbs: Sequence[Climb] | None,
    legs: Sequence[Leg],
    ask: Callable[[dict[int, list[LonLat]]], dict | None],
    left: Callable[[], float],
    avoid_gravel: bool = False,
    usable: Callable[[dict, tuple], str | None] | None = None,
) -> list[dict]:
    """A second round of `seek_legs`, for a climb search whose first round's routes were
    not worth their riding once the roller credit came off one for the LTS 4 it adds
    (`routing.choose_climb`, `forfeited`; r9 panel 2026-12-11, Mountain Goat 1: Dupont to
    Silver Spring asked three short climbs on the line, all three came back usable so the
    seek stopped, the winner forfeited, and the plan answered the flat direct route at
    58 ft a mile while Porter Street, Category 4 and 98 m, sat seventh in the list, unasked).

    Up to MAX_CANDIDATES more climbs, the biggest not yet asked (`propose_behind`), the legs
    in turn, started together and inside the seek's own time (`left`, the first round's
    box: no new budget). The routes found are added to `out` and returned; `out.second`
    says `asked`, `found` and, where nothing was asked, `why`: `no_climbs` (no file),
    `none_left` (no climb left to ask) or `time` (under ROUND_MIN_S of the seek's time)."""
    said: dict = {"asked": 0, "found": 0, "why": None}
    out.second = said
    if climbs is None:
        said["why"] = "no_climbs"
        return []
    tried: dict[int, set[frozenset]] = {}
    for proposal in out.tried:
        if proposal and not isinstance(proposal[0], tuple):
            tried.setdefault(proposal[0], set()).add(frozenset(c.id for c in proposal[1]))
    per_leg: list[list[tuple[int, tuple[Climb, ...]]]] = []
    for leg in legs:
        near = in_corridor(climbs, leg.start, leg.end, leg.budget_m, avoid_gravel, leg.circuity)
        taken = {r.climb.id for line in leg.already for r in ridden(line, near)}
        fresh = [c for c in near if c.id not in taken]
        behind = propose_behind(
            fresh, tried.get(leg.index, ()), leg.start, leg.end, leg.budget_m,
            circuity=leg.circuity,
        )  # fmt: skip
        per_leg.append([(leg.index, p) for p in behind])
    asks: list[tuple[int, tuple[Climb, ...]]] = []
    for rank in range(max((len(p) for p in per_leg), default=0)):
        asks.extend(p[rank] for p in per_leg if rank < len(p))
    asks = asks[:MAX_CANDIDATES]
    if not asks:
        said["why"] = "none_left"
        return []
    if left() < ROUND_MIN_S:
        said["why"] = "time"
        return []
    found_before, asked_before = len(out.trips), out.asked
    ask_each(out, asks, ask, left, _leg_vias, usable=usable)
    if out.legs is None:
        out.legs = []
    _flatten(out, found_before)
    said["asked"] = out.asked - asked_before
    said["found"] = len(out.trips) - found_before
    if not said["asked"]:
        said["why"] = "time"
    return out.trips[found_before:]


class _NotAsked(OutOfTime):
    """A proposal left unasked: the seek had under ROUND_MIN_S left when its turn came."""


def ask_each(
    out: Seek,
    proposals: Sequence,
    ask: Callable,
    left: Callable[[], float],
    vias: Callable = vias_of,
    usable: Callable[[dict, tuple], str | None] | None = None,
    want: int | None = None,
    retry: Callable | None = None,
    most: int | None = None,
) -> Seek:
    """Each proposal asked of the router through its points (`vias`: a climb's from its foot
    to its summit, `vias_of`), while the seek has time; the routes it answers are added to
    `out` in the order they are read (the dirt seek, `core.dirtseek`, asks the same way,
    through its own points).

    The asks are independent, so they are started together on the plan's pool
    (`core.parallel`, at most its bound at once; round 3 review 2026-12-10, C 5: they ran
    one after another, three router calls' time on every Mountain Goat, Gravel and Mountain
    Bike plan) and read in order. Each still starts only with ROUND_MIN_S of the seek's
    time left; where the pool is off they run in turn, as before. A router or a budget out
    of time on one ask says so (`limited`), starts no more, and keeps what the others
    answered.

    `want`, where given, is how many are started at once; a route the router has none for,
    or that `usable(trip, proposal)` finds no use (its reason counted in `out.dropped`), is
    replaced by the next proposal not yet asked (residual panel 2026-12-11, Mountain Goat 2:
    the seek counted asks, not usable routes). `retry(proposal, trip, why)`, where given, may
    answer a proposal to ask next in place of one found no use (the dirt seek's run cut back, once);
    it takes the place of the last proposal not yet asked, so no more than `most` (MAX_ASKS where
    not given) are started in all. None: every proposal is started at once, as before."""

    ended: list[bool] = []

    def one(proposal) -> dict | None:
        # None is started once one has run out of time, as when they were asked in turn.
        if ended or left() < ROUND_MIN_S:
            raise _NotAsked
        try:
            return ask(vias(proposal))
        except OutOfTime:
            ended.append(True)
            raise

    queue = list(proposals)
    running: list = []
    # The most router calls started in all where a route of no use is replaced (`want`): a
    # retry takes the place of a proposal, it does not add one.
    cap = len(queue) if want is None else (MAX_ASKS if most is None else most)
    started: list[int] = []

    def start() -> None:
        proposal = queue.pop(0)
        started.append(1)
        out.tried.append(proposal)
        running.append((proposal, parallel.submit(one, proposal)))

    for _ in range(len(queue) if want is None else min(want, len(queue), cap)):
        start()
    while running:
        proposal, future = running.pop(0)
        try:
            trip = future.result()
        except _NotAsked:
            out.limited = "time"
            continue
        except OutOfTime:
            out.asked += 1
            out.limited = "time"
            continue
        out.asked += 1
        if not (trip and trip.get("legs")):
            why: str | None = "refused"
        else:
            why = usable(trip, proposal) if usable is not None else None
        if why is None:
            out.trips.append(trip)
            out.asked_for.append(proposal)
            continue
        out.drop(why)
        if want is None or ended:
            continue
        again = retry(proposal, trip, why) if retry is not None and trip else None
        if again is not None:
            queue.insert(0, again)
        if queue and len(started) < cap:
            start()
    return out


__all__ = [
    "CLIMBS_FILE",
    "Climb",
    "OutOfTime",
    "Ridden",
    "Seek",
    "Leg",
    "ask_each",
    "chosen",
    "entry",
    "in_corridor",
    "load",
    "propose",
    "propose_behind",
    "retrace_m",
    "rides_busy",
    "ridden",
    "seek",
    "seek_legs",
    "seek_more",
    "via_points",
    "with_entries",
]
