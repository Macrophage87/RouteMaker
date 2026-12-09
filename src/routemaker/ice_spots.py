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

Wooden and metal decks are not priced yet: a traced edge does not say its deck's surface.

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
# The shortest bridge counted, metres (100 ft): a culvert or a footbridge over a ditch has the
# ground's warmth close under it (our default, unmeasured).
MIN_BRIDGE_M = 30.0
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


def bridge_s(pieces: Sequence) -> float:
    """What the pieces' bridges cost a route planned for ice, seconds of flat riding."""
    return sum(s.length_m for s in bridges(pieces)) * BRIDGE_S_PER_M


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
            total += weight * s.length_m * BRIDGE_S_PER_M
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
    ]
