"""Where ice forms first on a route, and what a route planned for possible ice pays for it.

The owner, 2026-12-06: "Tell people that the route is adjusted for possible ice on this route
and give a chance to override. Decents, bridges, etc should carry a penalty." and "it's a card
that says that it's adjusted for potential black ice/snowy conditions, etc. You can toggle it
off before starting a ride."

So a plan asked with `ice` (the page asks it when the ride's weather says ice or snow is
possible, `frontend/src/lib/rideWeather.ts`, and the rider has not switched it off) prices two
kinds of stretch in the route choice, on every bike ride type (a share bike and a trip's bike
legs among them; the owner, 2026-12-06: "Why not bikeshare? People still ride in winter."), and
on a run and a walk, where the router's ways on foot are weighed (`core.walk_pricing.with_ice`;
"Can runs and walks be done?"):

- a steep descent: the stretches `routemaker.steep_grades` finds downhill, past 5% and past 8%.
  A fall on ice is a braking or cornering fall, and a descent is where a rider must do both.
- a bridge: its deck is cooled from below, so it freezes before the road either side
  (FHWA, "bridges freeze before roads"; literature).

Most winter cycling injuries are falls alone, about 30% of them skids (Niska and Eriksson 2013,
VTI, Swedish hospital data by road type; literature), which is why these are priced at all.

The prices are seconds of flat riding a metre, as `steep_grades` prices its stretches: a hidden
routing price, never a shown time. A descent costs between what a Mass Ride or Novice ride
already pays for a steep grade and for a very steep one (the owner's 2026-10-26 figures, applied
here to ice by the grade, `descent_s_per_m`: our default, unmeasured), on top of that price
where the ride type has it. A bridge costs BRIDGE_S_PER_M (our default,
unmeasured): low, because a river has no way round its bridges and every candidate pays alike.
A crossing is priced once: a deck's metres past BRIDGE_PRICED_M cost nothing more (the route
review of 2026-12-10: by the metre with no cap, a plan left a paved 659 m bridge for a 553 m
one and 619 m of dirt towpath to save 188 m of deck; a long bridge is no icier a decision than
a short one).

Snow on the ground is a second price, apart from the black ice above (the same review: a
route of trail with gentle grades was unchanged under a winter storm alert). At "likely" and
"expected" (SNOW_FROM) every metre is priced by who clears it, from the way's facility class
alone (`snow_kind`; no list of roads): a street 0 (plows and tires clear it), a side path or
a protected lane a little (the plow's windrow lands there), an off-street trail more, an
unpaved way most (SNOW_S_PER_M: our default, unmeasured). The owner, 2026-12-10: "there are
people who ride fat bikes on snow, so we need to make sure we're not preventing them from
riding when properly equipped". So it is a price and never closes a way, the Mountain Bike
ride type does not pay it (`core.routing`), and the ice card's Off removes it with the rest on
any ride type.

The owner, 2026-12-06: "That penalty will change by probability of winter weather." So the
plan is asked with how likely the page reads it (LEVELS), and every price is scaled by that
level's weight (`scale`; the three weights are our default, unmeasured):

- "possible": near freezing after rain, melt or frost. Half price.
- "likely": at or below freezing after rain, melt or frost, or snow on the ground. Full price.
- "expected": freezing rain, or a National Weather Service ice or winter storm alert. Double.

The owner, 2026-12-06: every such plan carries "a note that this penalty is applied, and
basically how strong, with the opportunity to turn it off or reduce it." The card says the
strength (the level the plan was asked with) and has one control: full, reduced, off. Reduced
asks the plan one level down, which halves every price: expected as likely, likely as possible,
possible as "slight" (a quarter; a level only a reduced plan has).

Wooden and metal decks are not priced yet: a traced edge does not say its deck's surface, nor
what a bridge is over. Any mapped bridge of MIN_BRIDGE_M (33 ft [10 m]) or more counts, so a
creek trail's footbridges do (the same review: four of 11 to 18 m on one trail were unlisted
under the old 100 ft [30 m]); a culvert is not mapped as a bridge.

A descent on DC streets the city's plows have finished is clear (`routemaker.plowed`, the
owner, 2026-12-09): `descents` takes `cleared`, whether a stretch (from_m, to_m) rides plowed
streets only, and leaves such a stretch out. A bridge keeps its price there (the review of
2026-12-09): a plowed deck is not a de-iced one, and it still freezes before the road either
side. Riders' reports stay.

A descent's price rises with its steepest grade (`descent_s_per_m`), from DESCENT_S_PER_M at 5%
to VERY_STEEP_DESCENT_S_PER_M at 11% and no further, where it used to step from the one to the
other at 8% (the same review: 210 m at 9% cost 150 s and 240 m cost 720 s). The 11% is our
default, unmeasured.

Pure: no database, no router, no weather. Whether ice is possible is the page's to say.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from routemaker import steep_grades

DESCENT, BRIDGE = "descent", "bridge"
# A spot riders reported snow or ice at, or that has iced before (`routemaker.winter_reports`).
REPORT = "report"

# How likely the page reads ice or snow on the ride, and the weight each puts on the prices.
POSSIBLE, LIKELY, EXPECTED = "possible", "likely", "expected"
# What a rider who reduced the adjusting on a day ice is only possible is planned at: half of half.
SLIGHT = "slight"
LEVELS = {SLIGHT: 0.25, POSSIBLE: 0.5, LIKELY: 1.0, EXPECTED: 2.0}


def scale(level: str | None) -> float:
    """The weight a level puts on the prices; 0 where the plan is not for ice."""
    return LEVELS.get(level or "", 0.0)


# Seconds of flat riding a metre (see the module's note).
DESCENT_S_PER_M = steep_grades.STEEP_S_PER_M
VERY_STEEP_DESCENT_S_PER_M = steep_grades.VERY_STEEP_S_PER_M
# The grade at which a descent reaches the very steep price, rise over run (our default,
# unmeasured): as far past VERY_STEEP as that is past STEEP, so 8% sits halfway.
TOP_DESCENT_GRADE = 2 * steep_grades.VERY_STEEP - steep_grades.STEEP
BRIDGE_S_PER_M = 0.5
# The most of one bridge's deck that is priced, metres (200 ft): a crossing is priced once,
# 30 s at "likely" however long the deck (our default, unmeasured).
BRIDGE_PRICED_M = 60.0
# The shortest bridge counted, metres (33 ft): a creek footbridge is an open span that freezes
# first; shorter is a plank over a ditch (our default, unmeasured; 30 m until 2026-12-10).
MIN_BRIDGE_M = 10.0
# Two bridge runs closer than this are one bridge (a deck mapped in parts), metres.
BRIDGE_JOIN_M = 15.0


@dataclass(frozen=True)
class Spot:
    """One stretch where ice forms first, in metres along the route."""

    kind: str
    from_m: float
    to_m: float
    # A descent's steepest grade (rise over run, positive) and whether it is past 8%.
    grade: float = 0.0
    very_steep: bool = False
    # A report's price, seconds of flat riding (`winter_reports.Priced`), and a current
    # report's level (1 to 5) and age in days; None on a spot known only from earlier days.
    seconds: float = 0.0
    level: int | None = None
    days_ago: int | None = None

    @property
    def length_m(self) -> float:
        return self.to_m - self.from_m


def descent_s_per_m(grade: float) -> float:
    """What a metre of a descent costs by its steepest grade (rise over run, positive): a
    straight line from DESCENT_S_PER_M at 5% to VERY_STEEP_DESCENT_S_PER_M at
    TOP_DESCENT_GRADE, flat beyond either end."""
    span = TOP_DESCENT_GRADE - steep_grades.STEEP
    share = min(1.0, max(0.0, (grade - steep_grades.STEEP) / span))
    return DESCENT_S_PER_M + share * (VERY_STEEP_DESCENT_S_PER_M - DESCENT_S_PER_M)


# Whether a stretch (from_m, to_m) rides streets plowed clear (`routemaker.plowed`); None: none.
Cleared = Callable[[float, float], bool] | None


def descents(profile: Sequence[tuple[float, float | None]], cleared: Cleared = None) -> list[Spot]:
    """The profile's steep descents (`core.routing.grade_profile`), in riding order, but those
    on plowed streets (`cleared`)."""
    found = [
        Spot(
            DESCENT,
            s.from_m,
            s.to_m,
            grade=s.grade,
            very_steep=s.level == steep_grades.LEVEL_VERY_STEEP,
        )
        for s in steep_grades.stretches(profile, frozenset({steep_grades.DOWN}))
    ]
    return [s for s in found if not (cleared and cleared(s.from_m, s.to_m))]


def bridges(pieces: Sequence) -> list[Spot]:
    """The bridges a route's pieces ride (`core.routing.Piece.bridge` and `.metres`), in riding
    order, each at least MIN_BRIDGE_M long. On plowed streets too: plowed is not de-iced."""
    runs: list[list[float]] = []
    at = 0.0
    for piece in pieces:
        metres = float(getattr(piece, "metres", 0.0) or 0.0)
        if getattr(piece, "bridge", False) and metres > 0:
            if runs and at - runs[-1][1] <= BRIDGE_JOIN_M:
                runs[-1][1] = at + metres
            else:
                runs.append([at, at + metres])
        at += metres
    return [Spot(BRIDGE, a, b) for a, b in runs if b - a >= MIN_BRIDGE_M]


def descent_s(profile: Sequence[tuple[float, float | None]], cleared: Cleared = None) -> float:
    """What the profile's steep descents cost a route planned for ice, seconds of flat riding."""
    return sum(s.length_m * descent_s_per_m(s.grade) for s in descents(profile, cleared))


def bridge_spot_s(length_m: float) -> float:
    """What one bridge costs, seconds of flat riding: by the metre up to BRIDGE_PRICED_M, so
    a crossing is priced once."""
    return min(max(length_m, 0.0), BRIDGE_PRICED_M) * BRIDGE_S_PER_M


def bridge_s(pieces: Sequence) -> float:
    """What the pieces' bridges cost a route planned for ice, seconds of flat riding."""
    return sum(bridge_spot_s(s.length_m) for s in bridges(pieces))


# --- Snow on the ground (see the module's note) ---------------------------------------------

# The least weight (`scale`) the snow price is charged at: "likely" and "expected". Below it
# the plan is for black ice near freezing, where a trail is no worse than a street.
SNOW_FROM = LEVELS[LIKELY]
UNPAVED, TRAIL, SIDE = "unpaved", "trail", "side"
# Seconds of flat riding a metre at "likely", by who clears the way (our default, unmeasured):
# at 11 mph an unpaved way then counts as about twice its length, an off-street trail one and
# a half times, a side path or protected lane one and a quarter; each twice that at "expected".
SNOW_S_PER_M = {UNPAVED: 0.2, TRAIL: 0.1, SIDE: 0.05}


def snow_weight(weight: float) -> float:
    """The weight the snow price is charged at: the plan's from SNOW_FROM up, else 0."""
    return weight if weight >= SNOW_FROM else 0.0


def snow_kind(cls) -> str | None:
    """Which snow price a piece pays, from its class (`core.routing.PieceClass`: the facility
    key and `unpaved`): an unpaved way, an off-street trail ("path"), a side path or protected
    lane ("protected"); None on a street, with or without a painted lane."""
    if getattr(cls, "unpaved", None):
        return UNPAVED
    facility = cls[1] if len(cls) > 1 else None
    return {"path": TRAIL, "protected": SIDE}.get(facility)


def snow_metres(pieces: Sequence, classes: Sequence) -> dict[str, float]:
    """The route's metres by snow price (`snow_kind`), every kind present."""
    out = {UNPAVED: 0.0, TRAIL: 0.0, SIDE: 0.0}
    for piece, cls in zip(pieces, classes, strict=False):
        kind = snow_kind(cls)
        if kind:
            out[kind] += float(getattr(piece, "metres", 0.0) or 0.0)
    return out


# The shortest unpaved or trail run a plan looks for a way round, metres (a quarter mile; our
# default, unmeasured): shorter is a link, not worth leaving the route for.
SNOW_RUN_MIN_M = 400.0


def snow_runs(pieces: Sequence, classes: Sequence) -> list[Spot]:
    """The route's unbroken unpaved and off-street trail runs of SNOW_RUN_MIN_M or more, in
    riding order, as spots of kind UNPAVED and TRAIL: what the search may look round
    (`core.refine.ice_targets`). Not shown as spots; a side path is priced but not looked round."""
    runs: list[list] = []
    at = 0.0
    for piece, cls in zip(pieces, classes, strict=False):
        metres = float(getattr(piece, "metres", 0.0) or 0.0)
        kind = snow_kind(cls)
        if kind in (UNPAVED, TRAIL) and metres > 0:
            if runs and runs[-1][0] == kind and at - runs[-1][2] < 1e-6:
                runs[-1][2] = at + metres
            else:
                runs.append([kind, at, at + metres])
        at += metres
    return [Spot(kind, a, b) for kind, a, b in runs if b - a >= SNOW_RUN_MIN_M]


def snow_s(metres: dict[str, float]) -> float:
    """What those metres cost at "likely", seconds of flat riding."""
    return sum(SNOW_S_PER_M[kind] * m for kind, m in metres.items())


def reported(coords: Sequence[Sequence[float]], priced: Sequence) -> list[Spot]:
    """The reported spots a line of (lon, lat) passes (`winter_reports.on_route`), as spots."""
    from routemaker import winter_reports

    return [
        Spot(REPORT, at, at, seconds=p.seconds, level=p.level, days_ago=p.days_ago)
        for at, p in winter_reports.on_route(coords, priced)
    ]


def spots_s(found: Sequence[Spot], weight: float) -> float:
    """What the spots cost a way planned for ice at `weight` (`scale`), seconds: a run's or a
    walk's price (`core.walk_pricing.with_ice`), a second on foot counted as one riding (our
    default, unmeasured)."""
    total = 0.0
    for s in found:
        if s.kind == DESCENT:
            total += weight * s.length_m * descent_s_per_m(s.grade)
        elif s.kind == BRIDGE:
            total += weight * bridge_spot_s(s.length_m)
        else:
            total += s.seconds
    return total


def report_s(found: Sequence[Spot]) -> float:
    """What the reported spots cost, seconds of flat riding (already weighed for the ice)."""
    return sum(s.seconds for s in found if s.kind == REPORT)


def public(found: Sequence[Spot]) -> list[dict]:
    """The spots as the answer gives them, in riding order: whole metres, and a descent's
    steepest grade as a whole percent. No sentence: the page words its own card."""
    return [
        {
            "kind": s.kind,
            "from_m": round(s.from_m),
            "to_m": round(s.to_m),
            "grade_pct": round(s.grade * 100) if s.kind == DESCENT else None,
            "level": s.level,
            "days_ago": s.days_ago,
        }
        for s in sorted(found, key=lambda spot: spot.from_m)
        if s.kind in (DESCENT, BRIDGE, REPORT)
    ]
