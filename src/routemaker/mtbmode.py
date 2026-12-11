"""The Mountain Bike ride type's rules, pure (docs/MTB-TOPO-PLAN.md, slice 6).

OWNER-DECISIONS 90, 111, 148 and 454: "We will need a whole dedicated MTB mode. There's a
whole set of criteria there."; "Mountain Goat and Mountain Bike are separate modes." The
criteria were listed for the owner on 2026-10-11 and approved as they stand ("Those work for
me.", 7:45 am; /mnt/project-files/plans/v0.5.0-plan.md, "Stephen's answers
(2026-10-11)"):

- hardest trail level 2 (blue, IMBA 2), with a choice of 1-4 (`DEFAULT_MAX_LEVEL`, `LEVELS`);
- unrated mountain-bike trails open as level 2 (`UNRATED_LEVEL`);
- strong trail seeking: a trail mile counts about half a road mile (`TRAIL_WEIGHT`); an unpaved
  path that is not a mountain-bike trail counts more (`PATH_TRAIL_WEIGHT`, the owner's call of
  2026-12-11: singletrack at the rider's level weighs less than a gravel path);
- connecting roads up to LTS 2, with LTS 3 for gaps under 0.5 mi (`CONNECTOR_MAX_TIER`,
  `GAP_TIER`, `GAP_MAX_M`); a long LTS 3 run past that is priced in the ranking, not ranked
  before length (`LONG_LTS3_EXTRA`, 2026-12-11); LTS 4 and Avoid stay a rank before length
  "only where no route without them exists" (the owner, 2026-10-11; `LTS4_SLACK_M`): where
  one route is clear of them, and priced (`LTS4_EXTRA`) between two that both ride them
  (the owner, 2026-12-11; `lts4_decides`);
- hills dial at "fine with hills" (`core.presets`);
- loop from a trailhead on (`core.presets`, the front end);
- about 6 mph (10 km/h) on singletrack (`SINGLETRACK_SPEED_KMH`), for time estimates;
- mountain-bike and contour layers on (the front end);
- one-way trails followed; bike-banned and hiking-only trails stay closed (the graph:
  `pipeline.variants.Variant.MTB` opens only what nothing but a rating closes, and Valhalla
  follows `oneway`);
- wet closures not routed on (`closed_when_wet`); the trail page links to MORE's conditions
  (`routemaker.more_links`);
- one MORE link per trail system where MORE has a page, else one general link.

The graph opens every level; the rider's hardest level is held here and in `core.mtb`, on the
router's routes, so one graph serves every choice.

Second pass (the owner, 2026-10-11): "two options for difficulty: preferred difficulty and max
difficulty. Basically it would try to find routes near that intended difficulty and avoid routes
past max difficulty." The hardest level above is the max; the preferred level (default 2, never
above the max: `preferred_level`) discounts the trails near it in the ranking: a trail at it
counts LEVEL_STEP x LEVEL_REACH less of a road metre, one a level away LEVEL_STEP less, and one
further away the ordinary TRAIL_WEIGHT (`Reading.weighted_m`).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

LEVELS = (1, 2, 3, 4)
DEFAULT_MAX_LEVEL = 2
# An unrated mountain-bike trail (the mountain-bike class with no level) counts as this level.
UNRATED_LEVEL = 2

# The rider's preferred level (the second pass): trails at it cost least. An old link or request
# with only the hardest level prefers min(DEFAULT_PREFERRED_LEVEL, hardest).
DEFAULT_PREFERRED_LEVEL = 2
# A discount, never a surcharge (review of #104): a mountain-bike trail metre counts
# TRAIL_WEIGHT - LEVEL_STEP x max(0, LEVEL_REACH - levels away from the preferred one) of a road
# metre: 0.4 at the preferred level, 0.45 one level off, 0.5 (as an unpaved path, and as every
# trail did before the preference) two or more off. So the preferred level is cheapest, an
# off-level trail never costs more than a gravel path or than it did before, and the weight
# stays above 0 (a trail is never free).
# Kept small (re-review of #104): the owner's default is a trail mile at about half a road
# mile (2026-10-11), and the preference moves that only a little, for every link old or new.
LEVEL_STEP = 0.05
LEVEL_REACH = 2

# A metre of trail counts this much of a metre of road in the ranking (the owner's "a trail
# mile counts about half a road mile").
TRAIL_WEIGHT = 0.5
# A metre of unpaved path that is not a mountain-bike trail (a gravel multi-use path, a
# towpath: trail for the seeking, `core.mtb.way_traits`, but no singletrack) counts this much
# of a road metre. The owner's call of 2026-12-11 (R6 fix brief): "singletrack at the rider's
# level weighs LESS than a gravel path (seek can pay)". At TRAIL_WEIGHT, as before, a gravel
# path already on the direct line beat singletrack any longer (0.5 against 0.4: a swap earned
# 0.1 a metre), and the trail seek chose 0 of 12 routes on the residual panel of 2026-12-11
# (Wakefield, Schaeffer Farms). 0.75 is the panel's suggestion, our default (unmeasured);
# TRAIL_WEIGHT here undoes the call in one line.
PATH_TRAIL_WEIGHT = 0.75
# The seek's credit (round 10, 2026-12-11; r8 and r9 panels, Mountain Bike 4: Wakefield to Lake
# Accotink found 1,334 m more singletrack for 1,346 m more riding and lost by 639 ranked
# metres, Schaeffer Farms to Black Hill 2,039 m more for 1,671 m and lost by 550). A route
# the trail seek asked for (`core.routing.dirt_choice`) was ranked against the router's own
# with every metre of the singletrack it went for charged as distance (TRAIL_WEIGHT), so a
# route that adds a metre of riding for each metre of trail could only break even, and a
# singletrack park was ridden past. Each metre of singletrack a sought route rides more than
# the router's own (`Reading.sought_m`) is credited SEEK_CREDIT of a road metre in the
# ranking: TRAIL_WEIGHT, what a trail metre is charged at most, so the trail the seek went
# for rides free off the preferred level and earns LEVEL_STEP x LEVEL_REACH of a metre at
# it. A price in the ranking's own unit, never a rule: the route still pays its extra road,
# LTS 3 and LTS 4, the seek's budget (`dirtseek.BUDGET_RATIO`) still bounds its length, and
# only the seek's routes get it (the router's alternatives are ranked as before). Our
# default, unmeasured, the owner's to set; 0 undoes it in one line.
SEEK_CREDIT = TRAIL_WEIGHT

# Connecting roads: LTS 1 and 2 freely; LTS 3 only for a gap shorter than GAP_MAX_M (0.5 mi);
# LTS 4 and Avoid (5) never, where a route without them exists.
CONNECTOR_MAX_TIER = 2
GAP_TIER = 3
GAP_MAX_M = 0.5 * 1609.344

# What a connecting road past the rule costs in the ranking, in road metres more for each of
# its metres (`Reading.ranked_m`, `better`). The breach was ranked before length outright, so
# a route clear of it won however long: Darnestown to Riley's Lock rode 11.05 mi for a 4.25 mi
# trip to stay off a 0.68 mi LTS 3 run (r7 panel 2026-12-11, Mountain Bike 2.3). The owner,
# 2026-12-11: "avoid hard and fast rules and focus on moderating based on penalties and
# reasonable numbers". A metre of LTS 3 in a run of GAP_MAX_M or more counts 4 road metres
# (3 more): the panel's suggestion, our default, unmeasured, the owner's to set; a route a
# metre shorter no longer wins with a long LTS 3 run, and one clear of it no longer wins at
# any length.
#
# LTS 4 and Avoid are NOT a price against a route without them: the owner's criteria of
# 2026-10-11 have them "only where no route without them exists", and the panel's own fix
# kept that as "the only hard rule". `better` ranks a route clear of them (LTS4_SLACK_M or
# less: 50 m, the ranking's slack since v0.5.0, so a crossing does not decide it; our
# default, unmeasured) above one with more than the slack more, before any length
# (`lts4_decides`). Everywhere else, within the slack or between two routes that both ride
# them (the owner, 2026-12-11: the rank "only applies when a candidate is actually clear of
# them"), each of their metres counts LTS4_EXTRA road metres more, twice LONG_LTS3_EXTRA as
# `core.presets.Exposure` weighs LTS 4 against LTS 3 (2 to 1): 7 road metres a metre (our
# default, unmeasured).
LONG_LTS3_EXTRA = 3.0
LTS4_EXTRA = 2 * LONG_LTS3_EXTRA
LTS4_SLACK_M = 50.0

# About 6 mph (10 km/h) on singletrack and mountain-bike trails, for the time shown.
SINGLETRACK_SPEED_KMH = 10.0


def effective_level(mtb_only: bool, mtb_level: int | None) -> int | None:
    """The level a way counts as for the hardest-level choice: its own (1-4) on a rated
    trail, UNRATED_LEVEL on an unrated mountain-bike trail, None on any other way (a road,
    an ordinary path or trail), which no level choice closes."""
    if mtb_level in LEVELS:
        return int(mtb_level)
    if mtb_only:
        return UNRATED_LEVEL
    return None


def over_level(mtb_only: bool, mtb_level: int | None, max_level: int) -> bool:
    level = effective_level(mtb_only, mtb_level)
    return level is not None and level > max_level


def clamp_level(level: int | None) -> int:
    """The rider's choice, or the default; held to 1-4."""
    if level is None:
        return DEFAULT_MAX_LEVEL
    return min(max(int(level), LEVELS[0]), LEVELS[-1])


def preferred_level(preferred: int | None, max_level: int | None) -> int:
    """The rider's preferred level, or the default; held to 1-4 and never above the hardest
    level (`clamp_level(max_level)`): a link with only the old level reads min(2, that level)."""
    top = clamp_level(max_level)
    if preferred is None:
        return min(DEFAULT_PREFERRED_LEVEL, top)
    return min(clamp_level(preferred), top)


# --- wet closures -----------------------------------------------------------------------

# The conditional keys a wet closure is mapped on (OSM wiki, "Conditional restrictions":
# `access:conditional=no @ wet`, read 2026-10-11).
WET_KEYS = tuple(
    f"{mode}{side}:conditional"
    for mode in ("access", "vehicle", "bicycle", "mtb")
    for side in ("", ":forward", ":backward")
)
CLOSED_VALUES = frozenset({"no", "private", "dismount"})
_WET = re.compile(r"\bwet\b", re.IGNORECASE)


def _branches(value: str) -> Iterable[tuple[str, str]]:
    """(value, condition) pairs of an OSM conditional: `no @ wet; yes @ (Sa,Su)`."""
    depth, start, parts = 0, 0, []
    for i, char in enumerate(value):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(depth - 1, 0)
        elif char == ";" and depth == 0:
            parts.append(value[start:i])
            start = i + 1
    parts.append(value[start:])
    for part in parts:
        if "@" not in part:
            continue
        head, _, condition = part.partition("@")
        yield head.strip().lower(), condition.strip()


def closed_when_wet(tags: dict[str, str]) -> bool:
    """Whether a way is mapped closed when wet (`bicycle:conditional=no @ wet` and the like).
    The graph cannot know the ground, so the Mountain Bike graph treats it as closed, and the
    trail page sends the rider to MORE for the day's conditions (the owner's defaults of
    2026-10-11: "wet closures not routed on")."""
    for key in WET_KEYS:
        value = tags.get(key)
        if not value:
            continue
        for head, condition in _branches(value):
            if head in CLOSED_VALUES and _WET.search(condition):
                return True
    return False


# --- a route's reading -------------------------------------------------------------------


@dataclass(frozen=True)
class Stretch:
    """One piece of a route as the ranking reads it: its length, stress tier (1-5, or None
    for unknown), whether it is trail (a mountain-bike trail, or an unpaved trail-class way),
    whether it is singletrack (a mountain-bike-only way), and its level for the choice."""

    metres: float
    tier: int | None
    trail: bool
    singletrack: bool
    level: int | None


@dataclass(frozen=True)
class Reading:
    length_m: float
    trail_m: float
    singletrack_m: float
    # Metres on trails above the rider's hardest level.
    over_level_m: float
    # Connecting roads past the rule: LTS 3 runs of GAP_MAX_M or longer (their whole length),
    # and every metre of LTS 4 and Avoid.
    long_lts3_m: float
    lts4_m: float
    # Metres on trails up to the hardest level but easier, or harder, than the preferred one.
    easier_m: float = 0.0
    harder_m: float = 0.0
    # The preference's discount: LEVEL_STEP of a road metre per level of reach left, summed.
    level_discount_m: float = 0.0
    # Trail metres that are an unpaved path, not singletrack (PATH_TRAIL_WEIGHT).
    path_trail_m: float = 0.0
    # What else the plan charges the route, in road metres (`core.routing.dirt_choice`: its
    # ice on a plan for ice, at the ride's flat speed); 0 where nothing is.
    priced_m: float = 0.0
    # Singletrack metres a route the trail seek asked for rides more than the router's own
    # (`core.routing.dirt_choice`), credited at SEEK_CREDIT; 0 on every other route.
    sought_m: float = 0.0

    @property
    def weighted_m(self) -> float:
        """The ranking's length: a singletrack metre counts TRAIL_WEIGHT of a road metre, and
        less near the preferred level (`trail_weight`); an unpaved path's PATH_TRAIL_WEIGHT."""
        single = self.trail_m - self.path_trail_m
        return (
            self.length_m
            - self.trail_m
            + TRAIL_WEIGHT * single
            + PATH_TRAIL_WEIGHT * self.path_trail_m
            - self.level_discount_m
        )

    @property
    def breach_m(self) -> float:
        return self.long_lts3_m + self.lts4_m

    @property
    def ranked_m(self) -> float:
        """What `better` ranks by once the hard rules are even (the rider's level, and LTS 4
        and Avoid beyond LTS4_SLACK_M): the weighted length, the connecting roads past the
        rule at their price (LONG_LTS3_EXTRA, LTS4_EXTRA), what else the plan charges, less the
        seek's credit (SEEK_CREDIT a metre of `sought_m`)."""
        return (
            self.weighted_m
            + LONG_LTS3_EXTRA * self.long_lts3_m
            + LTS4_EXTRA * self.lts4_m
            + self.priced_m
            - SEEK_CREDIT * self.sought_m
        )


def trail_weight(level: int | None, preferred: int | None) -> float:
    """What a trail metre of this level counts of a road metre, at this preferred level:
    TRAIL_WEIGHT less LEVEL_STEP for each level of LEVEL_REACH left. No level (an unpaved
    path) or no preference: TRAIL_WEIGHT."""
    if level is None or preferred is None:
        return TRAIL_WEIGHT
    return TRAIL_WEIGHT - LEVEL_STEP * max(0, LEVEL_REACH - abs(level - preferred))


def read(stretches: Sequence[Stretch], max_level: int, preferred: int | None = None) -> Reading:
    """A route's figures for the ranking, from its stretches in riding order. `preferred`
    None: no preferred level, every trail up to the hardest level alike (the first pass).
    Only a way with a level is discounted: a road, or an ordinary unpaved path (rated 0, no
    MTB level: 456b), keeps its weight whatever the preference, and a trail past the hardest
    level gets no discount (the hard rule ranks it)."""
    length = trail = single = over = lts4 = path = 0.0
    easier = harder = extra = 0.0
    long_lts3 = 0.0
    # The busy run being ridden: its whole length (LTS 3 and above) and its LTS 3 metres.
    run = run_lts3 = 0.0

    def close_run() -> float:
        return run_lts3 if run >= GAP_MAX_M else 0.0

    for s in stretches:
        length += s.metres
        if s.trail:
            trail += s.metres
            if not s.singletrack:
                path += s.metres
        if s.singletrack:
            single += s.metres
        if s.level is not None and s.level > max_level:
            over += s.metres
        elif s.level is not None and preferred is not None:
            if s.level < preferred:
                easier += s.metres
            elif s.level > preferred:
                harder += s.metres
            if s.trail:
                extra += (TRAIL_WEIGHT - trail_weight(s.level, preferred)) * s.metres
        if s.tier is not None and s.tier >= 4 and not s.trail:
            lts4 += s.metres
        # One run for every busy piece in a row (residual panel 2026-12-11, Mountain Bike 3:
        # Seneca Road LTS 3 545 m, LTS 4 34 m, LTS 3 521 m read as two short gaps and no
        # breach, so a busier piece in the middle made the route look calmer). LTS 4 and Avoid
        # keep the run going and are counted in `lts4_m`; the run's LTS 3 metres in
        # `long_lts3_m` where the whole run is GAP_MAX_M or more.
        if s.tier is not None and s.tier >= GAP_TIER and not s.trail:
            run += s.metres
            if s.tier == GAP_TIER:
                run_lts3 += s.metres
        elif s.metres > 0:
            long_lts3 += close_run()
            run = run_lts3 = 0.0
    long_lts3 += close_run()
    return Reading(length, trail, single, over, long_lts3, lts4, easier, harder, extra, path)


def breach_flags(stretches: Sequence[Stretch]) -> list[bool]:
    """For each stretch, whether it is connecting road past the rule as `read` counts it: LTS 4
    or Avoid off trail, or part of a busy run (LTS 3 and above, off trail) of GAP_MAX_M or
    more."""
    flags = [False] * len(stretches)
    run: list[int] = []
    run_m = 0.0

    def close() -> None:
        if run_m >= GAP_MAX_M:
            for i in run:
                flags[i] = True

    for i, s in enumerate(stretches):
        busy = s.tier is not None and s.tier >= GAP_TIER and not s.trail
        if busy:
            run.append(i)
            run_m += s.metres
            if s.tier >= 4:
                flags[i] = True
        elif s.metres > 0:
            close()
            run, run_m = [], 0.0
    close()
    return flags


def lts4_decides(a: Reading, b: Reading) -> bool:
    """Whether LTS 4 and Avoid road ranks one of two routes before any length: they differ by
    more than LTS4_SLACK_M and the one with less is clear of it (LTS4_SLACK_M or less: a
    crossing). The owner's rule is "only where no route without them exists" (2026-10-11;
    restated 2026-12-11: the rank applies only when a candidate is actually clear of them):
    between two routes that both ride it there is no route without, and the type's price
    decides (`Reading.ranked_m`, each of their metres at LTS4_EXTRA). Before, 52 m less LTS 4
    ranked a route first at any length: Loch Raven went from 5.18 mi to 15.14 mi and still
    rode 1,630 m of it (r8 panel 2026-12-11, Mountain Bike 1)."""
    return abs(a.lts4_m - b.lts4_m) > LTS4_SLACK_M and min(a.lts4_m, b.lts4_m) <= LTS4_SLACK_M


def decided_by(a: Reading, b: Reading) -> str:
    """What `better` ranks two routes by, for the answer: `level` (metres above the rider's
    level), `lts4` (one is clear of LTS 4 and Avoid road and the other is not) or `price`
    (`ranked_m`)."""
    if abs(a.over_level_m - b.over_level_m) > 1.0:
        return "level"
    return "lts4" if lts4_decides(a, b) else "price"


def better(a: Reading, b: Reading) -> bool:
    """Whether route `a` ranks above route `b`: fewer metres above the rider's level first
    (a hard rule the search tries to clear), then a route clear of LTS 4 and Avoid connecting
    road above one that is not (the owner's rule of 2026-10-11, "only where no route without
    them exists": `lts4_decides`, beyond LTS4_SLACK_M, so a crossing does not decide it), then
    the shorter ranked length (`ranked_m`: trail at half, less for a trail near the preferred
    level, each metre of a long LTS 3 run at its price, LONG_LTS3_EXTRA, and each metre of
    LTS 4 and Avoid at LTS4_EXTRA: a price between two routes that both ride it)."""
    if abs(a.over_level_m - b.over_level_m) > 1.0:
        return a.over_level_m < b.over_level_m
    if lts4_decides(a, b):
        return a.lts4_m < b.lts4_m
    return a.ranked_m < b.ranked_m


def best(readings: Sequence[Reading]) -> int:
    """The index of the best-ranked route (the first on a tie)."""
    chosen = 0
    for i in range(1, len(readings)):
        if better(readings[i], readings[chosen]):
            chosen = i
    return chosen


def duration_s(router_s: float, length_m: float, singletrack_m: float) -> float:
    """The time shown: the router's time for the rest of the route, in proportion, and
    SINGLETRACK_SPEED_KMH on the singletrack. The router times a trail as it times a
    smooth path; a rider on singletrack goes about 6 mph (10 km/h). Never less than the
    router's own time: a steep trail it already times slower keeps its time."""
    if length_m <= 0 or singletrack_m <= 0:
        return router_s
    singletrack_m = min(singletrack_m, length_m)
    share = router_s * singletrack_m / length_m
    return router_s - share + max(share, singletrack_m / (SINGLETRACK_SPEED_KMH / 3.6))
