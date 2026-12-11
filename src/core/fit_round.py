"""Ways a ride does not fit, priced at plan time (route-fitness review, 2026-12-10).

Three general rules, each on the route the plan chose, with no rebuild. The reviewers' trips:

- **A private drive ridden through** (review 04, finding 3; review 01, finding 4). A Mountain
  Goat and a Road Bike plan from Poolesville to Sugarloaf rode 1.1 mi (1.8 km) of a farm drive
  (OSM `service=driveway`) end to end, from one public road to another, and a Gravel loop a
  mile of unnamed rural service road: each "service road, LTS 1" in the answer. The graph
  charges a destination-only way 600 s to enter (Valhalla's `destination_only_penalty`; the
  mechanism a school's or a hospital's grounds use, lua/routemaker_remap.lua), which an
  untagged `highway=service` does not pay, and which the climb seek (it reads climb, not
  cost) and a loop's way back (ranked by stress) never read. So here a *through run*, a
  driveway or an unnamed service road ridden for LONG_M or more with none of the plan's own
  points on it, pays that charge at plan time, once a run; a climb-seek candidate
  (`seek_choice`) and a loop's way back (`adds_through`) that add one are passed over.
- **Unknown surface under a road bike** (review 01, finding 4). The graph reads a service
  road with no `surface` as paved, and Road Bike reported "unpaved 0.0" over miles of farm
  lane. A run of LONG_M or more of service road, driveway or track whose surface the map
  does not know is priced for Road Bike as packed gravel is: UNKNOWN_SURFACE_FACTOR times a
  paved metre.
- **Rough unpaved path on an everyday ride** (review 02, finding 4). Default at stress 80
  rode 1.4 mi (2.2 km) of rough dirt path from Baltimore Penn Station to Linthicum, longer
  and no calmer than the paved plan: an LTS 1 dirt path scored as a paved trail. On every
  ride type but Gravel, Mountain Bike and Mountain Goat (and not with Easy MTB trails on,
  the rider's own choice of dirt) a rough unpaved metre is read at about LTS 2.5: half of
  what a metre of LTS 3 adds in the router's own cost at the request's `use_roads`.

The round is `core.winding_round`'s: where the route rides enough of one kind, the plan's own
request is asked again once for that kind with points along those ways excluded
(`exclude_locations`), each route is scored as the search scores it plus the charges above,
and the new route is taken where it scores better by more than `refine.IMPROVEMENT_EPS_S` and
is no busier by the Traffic-wins guard, the charges counted on both sides (`kept`). A way round
rough path is also taken where the worth rule takes it (`worth_round`), the score aside.

Residual review 2026-12-10 (A, finding 5), a fourth rule, Road Bike's only:

- **Known unpaved under a road bike.** Road Bike from Poolesville to Sugarloaf, planned on the
  standard graph while its own was not serving, rode 2.1 mi (3.4 km) of gravel road the map
  knows is unpaved and not rough: no rule above read it. On Road Bike every metre the table
  knows is unpaved is priced as packed gravel is (UNKNOWN_SURFACE_FACTOR), whichever graph the
  plan was made on, in place of the rough rule (one price a metre, one ask).

Every number here is Claude's default, not measured, except THROUGH_S (Valhalla's own default)
and UNKNOWN_SURFACE_FACTOR (measured on Valhalla 3.9.1, see there).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from routemaker.geo import Point, haversine

from . import presets, refine, routing

logger = logging.getLogger(__name__)

# "Long" for a driveway or an unnamed service road ridden through, and for a service road of
# unknown surface under a road bike (metres): 0.2 mi. Our default (unmeasured): review 04 asked
# "about 0.2 mi", review 01 "over 300 m". Shorter ones are the links a ride does use: a lot's
# access, the last yards to a trailhead.
LONG_M = 320.0
# What a through run pays, cost seconds, once a run: Valhalla's `destination_only_penalty`
# default (sif/dynamiccost.h, 600 s), which is what the graph charges to enter a school's
# grounds or a cemetery. Software default, not a measurement.
THROUGH_S = 600.0
# The uses (`Piece.use`, Valhalla's) a through run is made of, and the facility class that is
# never one: a service road closed to cars or carrying a trail is a path.
DRIVE_USE = "driveway"
SERVICE_USE = "service_road"
# The uses whose unknown surface a road bike pays for.
UNKNOWN_SURFACE_USES = frozenset({SERVICE_USE, DRIVE_USE, "track"})
# A metre of unknown surface on those, in paved metres, for a road bicycle: what Valhalla's
# road bicycle pays on packed gravel (`compacted`) at the most it can be told to avoid a
# surface. Measured on Valhalla 3.9.1 (lua/routemaker_remap.lua, `rm:rough_unpaved`: "about
# three times a paved path"); that an unknown surface is priced so is our default.
UNKNOWN_SURFACE_FACTOR = 3.0
# A rough unpaved metre's share of what a metre of LTS 3 adds: "about LTS 2.5" (review 02),
# the midpoint of LTS 2 (which adds nothing in the router's cost) and LTS 3, as a half step
# counts (OWNER-DECISIONS 461a). Our default (unmeasured).
ROUGH_LTS3_SHARE = 0.5
# The least rough unpaved path on a route that is worth asking the router round (metres), as
# `winding_round.WINDING_MIN_M`. Our default (unmeasured).
ROUGH_MIN_M = 400.0
# The ride types that ride dirt on purpose (the owner's Gravel, Mountain Bike and Mountain
# Goat): no rough-surface price.
DIRT_PRESETS = presets.OFFROAD_PRESETS | {presets.MOUNTAIN_BIKE}
# The points one ask excludes, how far apart along a way (metres), and the clearance kept
# round the plan's own points (the router must be able to leave and arrive; and a way with a
# point of the plan on it is entered to stop there, not ridden through), as
# `winding_round`'s: our defaults (unmeasured).
POINTS_PER_ROUND = 60
SAMPLE_M = 40.0
CLEARANCE_M = 300.0

KINDS = ("through", "unknown_surface", "unpaved", "rough")


@dataclass(frozen=True)
class Rules:
    """Which of the rules a plan pays (`rules_for`)."""

    through: bool = True
    unknown_surface: bool = False
    rough: bool = False
    unpaved: bool = False


def rules_for(preset_name: str, easy_mtb: bool = False) -> Rules:
    """A plan's rules: through runs on every ride type, unknown surface and every known
    unpaved metre on Road Bike, rough unpaved path on every other ride type that does not ride
    dirt on purpose."""
    road_bike = preset_name == presets.ROAD_BIKE
    return Rules(
        through=True,
        unknown_surface=road_bike,
        rough=preset_name not in DIRT_PRESETS and not easy_mtb and not road_bike,
        unpaved=road_bike,
    )


@dataclass
class Found:
    """What a route rides of each kind: the indices of its pieces, by kind, and its through
    runs (each a list of indices)."""

    pieces: list
    runs: list[list[int]] = field(default_factory=list)
    unknown: list[int] = field(default_factory=list)
    rough: list[int] = field(default_factory=list)
    unpaved: list[int] = field(default_factory=list)

    def indices(self, kind: str) -> list[int]:
        if kind == "through":
            return [i for run in self.runs for i in run]
        return {"unknown_surface": self.unknown, "unpaved": self.unpaved}.get(kind, self.rough)

    def metres(self, kind: str) -> float:
        return sum(self.pieces[i].metres for i in self.indices(kind))


def _near(piece, points: Sequence) -> bool:
    """Whether a point of the plan is within CLEARANCE_M of the piece. A piece's place is its
    stretch's middle, so half its length is allowed for: a start at the end of a straight
    farm lane drawn with two nodes 700 m apart is 350 m from the only piece's middle, and on
    the lane."""
    here = Point(piece.lon, piece.lat)
    reach = CLEARANCE_M + piece.metres / 2.0
    return any(haversine(here, Point(p[0], p[1])) < reach for p in points)


def _runs(pieces: list, wanted: Callable[[int], bool]) -> list[list[int]]:
    """The runs of consecutive pieces `wanted` holds for."""
    out: list[list[int]] = []
    for index in range(len(pieces)):
        if not wanted(index):
            continue
        if out and out[-1][-1] == index - 1:
            out[-1].append(index)
        else:
            out.append([index])
    return out


def _long(pieces: list, run: list[int]) -> bool:
    return sum(pieces[i].metres for i in run) >= LONG_M


def through_runs(pieces: list, classes: list, points: Sequence) -> list[list[int]]:
    """The through runs on a route: consecutive pieces of driveway or unnamed service road
    (never one the table makes a path), LONG_M or more together, with none of the plan's
    points within CLEARANCE_M of any of them."""

    def private(index: int) -> bool:
        piece = pieces[index]
        if index < len(classes) and classes[index][1] == "path":
            return False
        return piece.use == DRIVE_USE or (piece.use == SERVICE_USE and not piece.names)

    return [
        run
        for run in _runs(pieces, private)
        if _long(pieces, run) and not any(_near(pieces[i], points) for i in run)
    ]


def through_m(pieces: list, classes: list, points: Sequence) -> float:
    """Metres of through run on a route."""
    return sum(pieces[i].metres for run in through_runs(pieces, classes, points) for i in run)


def find(read: refine.Analysis, rules: Rules, points: Sequence) -> Found:
    """What `read` rides of each kind the plan's `rules` price. The surface is the table's
    own (`rated_classes`: the search's shifted classes carry none)."""
    pieces, classes = read.pieces, read.rated_classes
    found = Found(pieces)
    if rules.through:
        found.runs = through_runs(pieces, classes, points)

    def known(index: int) -> bool:
        return index < len(classes) and classes[index][0] != "unknown"

    if rules.unknown_surface:
        runs = _runs(
            pieces,
            lambda i: (
                known(i)
                and pieces[i].use in UNKNOWN_SURFACE_USES
                and getattr(classes[i], "unpaved", None) is None
            ),
        )
        found.unknown = [i for run in runs if _long(pieces, run) for i in run]
    if rules.rough:
        found.rough = [
            i
            for i in range(len(pieces))
            if known(i)
            and getattr(classes[i], "unpaved", None) is True
            and getattr(classes[i], "rough", None) is True
        ]
    if rules.unpaved:
        found.unpaved = [
            i
            for i in range(len(pieces))
            if known(i) and getattr(classes[i], "unpaved", None) is True
        ]
    return found


def charge_m(found: Found, ctx: refine.Context) -> float:
    """A route's charges in metres of quiet riding: each through run's THROUGH_S at the
    request's quiet cost, each metre of unknown surface its UNKNOWN_SURFACE_FACTOR less the
    paved metre the router already counted (a known unpaved metre under a road bike the
    same), each rough unpaved metre ROUGH_LTS3_SHARE of what
    a metre of LTS 3 adds (`refine.lts3_added_m`)."""
    through = len(found.runs) * THROUGH_S / ctx.quiet_cost if ctx.quiet_cost > 0 else 0.0
    return (
        through
        + (UNKNOWN_SURFACE_FACTOR - 1.0)
        * (found.metres("unknown_surface") + found.metres("unpaved"))
        + ROUGH_LTS3_SHARE * refine.lts3_added_m(ctx) * found.metres("rough")
    )


def priced_score(read: refine.Analysis, found: Found, ctx: refine.Context) -> float:
    """The search's score with the route's charges on it."""
    return read.score(ctx) + ctx.quiet_cost * charge_m(found, ctx)


def kept(
    new: refine.Analysis,
    new_found: Found,
    old: refine.Analysis,
    old_found: Found,
    ctx: refine.Context,
) -> bool:
    """`refine.level_round_kept` with each route's charges counted with its exposure, on both
    sides, as it counts a red junction's cost: a way round a rough path or a private drive is
    not "busier" for the quiet street it rides in place of it, and a way round onto a busy
    road still is. Not past the ceiling, and a loop's way back kept apart."""
    return _guard_refusal(new, new_found, old, old_found, ctx) is None


def _guard_refusal(
    new: refine.Analysis,
    new_found: Found,
    old: refine.Analysis,
    old_found: Found,
    ctx: refine.Context,
) -> str | None:
    """Which test of `kept` refuses the new route (`busier`, `ceiling`, `loop`), or None."""
    if new.rated_exposure_m + new.avoid_junction_m + new.red_m + charge_m(new_found, ctx) > (
        refine._allowance(old.rated_exposure_m)
        + old.avoid_junction_m
        + old.red_m
        + charge_m(old_found, ctx)
    ):
        return "busier"
    if refine.too_long(new.length_m, ctx, new) and not refine.too_long(old.length_m, ctx, old):
        return "ceiling"
    return "loop" if refine.loop_refused(new, ctx) else None


def worth_round(
    new: refine.Analysis,
    new_found: Found,
    old: refine.Analysis,
    old_found: Found,
    ctx: refine.Context,
) -> bool:
    """Whether a rough round's way round is taken by the worth rule where the score alone
    would refuse it: where the stress it saves (`refine.stress_weight_m`, metres of LTS 3: LTS
    3, LTS 4 and Avoid at the worth rule's weights, a red junction at the LTS 4 weight, with
    each rough unpaved metre at ROUGH_LTS3_SHARE of a metre of LTS 3, as it is priced here) is
    at least what its added miles are charged (`refine.distance_charge_m`, nothing for a route
    no longer). So a shorter paved route with less LTS 3 is not refused because a red junction
    on it weighs twice in the score, at its junction cost and again at `refine.RED_DETOUR_S`
    (the r5 panel, Default 2: Low stress, Penn Station to Linthicum, back on 2,223 m of rough
    dirt; the paved way round was 1.0 mi shorter with 342 m less LTS 3, refused on "score").
    No new number: the weights are the worth rule's and ROUGH_LTS3_SHARE."""

    def stress(read: refine.Analysis, found: Found) -> float:
        return refine.stress_weight_m(read, ctx) + ROUGH_LTS3_SHARE * found.metres("rough")

    saved = stress(old, old_found) - stress(new, new_found)
    charge = refine.distance_charge_m(
        old.length_m,
        new.length_m,
        ctx,
        refine.charged_m(new, ctx) - refine.charged_m(old, ctx),
    )
    return saved >= 0.0 and saved >= charge


def figures(read: refine.Analysis, found: Found) -> dict[str, float]:
    """A route's figures as the fit round weighed it, for the answer's `refused_routes`."""
    return {
        "length_m": round(read.length_m, 1),
        "lts3_m": round(read.lts3_m, 1),
        "lts4_m": round(read.lts4_m, 1),
        "red_m": round(read.red_m, 1),
        "rough_m": round(found.metres("rough"), 1),
    }


def exclusion_points(found: Found, kind: str, points: Sequence) -> list[tuple[float, float]]:
    """Points on the ways of `kind`, about SAMPLE_M apart along them, clear of the plan's own
    points by CLEARANCE_M; at most POINTS_PER_ROUND."""
    out: list[tuple[float, float]] = []
    since = SAMPLE_M
    last = None
    for index in found.indices(kind):
        piece = found.pieces[index]
        if last is None or index != last + 1:
            since = SAMPLE_M
        last = index
        since += piece.metres
        if since < SAMPLE_M or _near(piece, points):
            continue
        out.append((piece.lon, piece.lat))
        since = 0.0
        if len(out) >= POINTS_PER_ROUND:
            break
    return out


def _worth_asking(found: Found, kind: str) -> bool:
    if kind in ("rough", "unpaved"):
        return found.metres(kind) >= ROUGH_MIN_M
    # A through run and a run of unknown surface are LONG_M or more by what they are.
    return bool(found.indices(kind))


def settle(trip: dict, ctx: refine.Context, rules: Rules, keeps=None) -> tuple[dict, dict]:
    """The route a plan answers with its ways that do not fit priced, and what was done
    (logged, and `fit_round` on the answer): for each kind the route rides enough of, the
    plan's request asked once more with points on those ways excluded, and the new route
    taken where it is better with the charges on (`priced_score`, `kept`).

    `keeps`: as for the level rounds (`refine.level_round_keeps`), where `trip` is not the
    plan's own request answered, a further test a round's route must pass to replace it."""
    info: dict = {
        "through_m": 0.0,
        "unknown_surface_m": 0.0,
        "rough_m": 0.0,
        "unpaved_m": 0.0,
        "asked": 0,
        "taken": [],
        "limited": None,
        # By kind, why a way round asked for was not taken: `score` (no better with the
        # charges on), `busier`, `ceiling`, `loop` (`kept`) or `searched` (`keeps`).
        "refused": {},
    }

    def say(found: Found) -> None:
        info["through_m"] = round(found.metres("through"), 1)
        info["unknown_surface_m"] = round(found.metres("unknown_surface"), 1)
        info["rough_m"] = round(found.metres("rough"), 1)
        info["unpaved_m"] = round(found.metres("unpaved"), 1)

    deadline = refine.late_deadline(ctx)
    try:
        read = refine.analyse(trip, ctx, deadline)
        if read is None:
            info["limited"] = "untraced"
            return trip, info
        found = find(read, rules, ctx.points)
        say(found)
        base = {k: v for k, v in ctx.request.items() if k != "alternates"}
        accepted: list[dict] = []
        for kind in KINDS:
            if not _worth_asking(found, kind):
                continue
            more = exclusion_points(found, kind, ctx.points)
            if not more:
                info["limited"] = info["limited"] or "no_way_round"
                continue
            excludes = [
                *(base.get("exclude_locations") or []),
                *(ctx.level_excludes or []),
                *accepted,
                *({"lon": x, "lat": y} for x, y in more),
            ]
            info["asked"] += 1
            try:
                answer, _timed_out = routing._route(
                    ctx.variant, {**base, "exclude_locations": excludes}, deadline
                )
            except routing.PlanCancelled:
                raise
            except routing.RouterRefused:
                info["limited"] = info["limited"] or "no_way_round"
                continue
            again = answer.get("trip") or {}
            new = refine.analyse(again, ctx, deadline) if again.get("legs") else None
            if new is None:
                info["limited"] = info["limited"] or "untraced"
                continue
            new_found = find(new, rules, ctx.points)
            if (
                priced_score(new, new_found, ctx)
                >= priced_score(read, found, ctx) - refine.IMPROVEMENT_EPS_S
                # A way round rough path is judged by the worth rule too (`worth_round`).
                and not (kind == "rough" and worth_round(new, new_found, read, found, ctx))
            ):
                why = "score"
            else:
                why = _guard_refusal(new, new_found, read, found, ctx)
            if why is None and keeps is not None and not keeps(again):
                why = "searched"
            if why is not None:
                info["refused"][kind] = why
                # The way round refused and the route kept, by kind (`figures`), so a retest
                # can read why (the r5 panel, Default 2); only where one was refused.
                info.setdefault("refused_routes", {})[kind] = {
                    "kept": figures(read, found),
                    "way_round": figures(new, new_found),
                }
            else:
                trip, read, found = again, new, new_found
                info["taken"].append(kind)
                accepted.extend({"lon": x, "lat": y} for x, y in more)
                say(found)
        # The later ways round (the red pass, the Avoid-junction pass) keep off them too.
        ctx.level_excludes.extend(accepted)
    except routing.PlanCancelled:
        # A newer plan replaced this one (a DeadlineExceeded too): the plan ends here.
        raise
    except (routing.DeadlineExceeded, routing.RouterUnavailable):
        info["limited"] = "time"
    except Exception:  # noqa: BLE001 - a plan is answered without the round
        logger.warning("the fit round could not run", exc_info=True)
        info["limited"] = "table"
    return trip, info


def adds_through(new: refine.Analysis, old: refine.Analysis, ctx: refine.Context) -> bool:
    """Whether `new` rides a through run more than `old` does: a loop's way back
    (`refine.make_loop`) that does is passed over, as one past the ceiling is."""
    return (
        through_m(new.pieces, new.rated_classes, ctx.points)
        > through_m(old.pieces, old.rated_classes, ctx.points) + 1.0
    )


def seek_choice(
    trips: list[dict],
    choose: Callable[[list[dict]], int],
    measure: Callable[[dict], float | None],
) -> int:
    """The climb seek's choice among `trips` (`choose`, the index in the list it is given,
    whose first is always the router's own) with the candidates that ride more through run
    than the router's own route passed over: the seek reads climb, not cost, so the graph's
    destination-only charge never reached it (review 04, findings 2(d) and 3). `measure` is a
    trip's metres of through run, None where it cannot be read (then the choice stands)."""
    live = list(range(len(trips)))
    own: float | None = None
    while True:
        index = live[choose([trips[i] for i in live])]
        if index == 0:
            return 0
        if own is None:
            own = measure(trips[0])
        ridden = measure(trips[index])
        if own is None or ridden is None or ridden <= own + 1.0:
            return index
        live.remove(index)
