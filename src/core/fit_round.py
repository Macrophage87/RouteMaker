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
  (`seek_choice`) that adds one is passed over. A loop's way back that adds one
  (`adds_through`) is passed over too, as the router's own way back (out-and-back or not)
  is a way without it, and the way back is asked for once more without those runs
  (`refine.make_loop`; the fresh-trip judge of 2026-12-11, group pattern 1: with no second
  ask three group loops came back out-and-backs).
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

Residual review 2026-12-11 (r5 panel, cross-cutting 5), the fourth rule's path half:

- **Unpaved path at speed.** E-bike from Baltimore Penn Station to Towson rode 922 m of unpaved
  Stony Run Walking Path at 24 km/h, when the all-paved plan was 2.5 min quicker and calmer;
  Tandem from Union Station rode 1,262 m of the Mall's gravel walks beside paved Madison Drive.
  Only Road Bike paid for a known unpaved metre. A ride planned faster than a gravel bike
  (`presets.planning_speed_kmh` over UNPAVED_PATH_KMH: E-bike, Tandem, or any type with the
  rider's own speed set above it) or on a bike that minds its surface as much as a cargo bike
  (`avoid_bad_surfaces` at CARGO_SURFACE_AVOIDANCE or more: Fast, Cargo, Tandem, a share bike,
  or any ride with "All paved") pays for each known unpaved metre of a *path* (facility
  `path`: a trail, a park walk; an unpaved road stays the router's to price) at
  UNPAVED_PATH_FACTOR paved metres, asked once from ROUGH_MIN_M as the rough rule is. A rough
  metre keeps the rough rule's price, not both.

The r7 panel (2026-12-11, Gravel 2.1 and Tandem 2.3), two holds on every way round:

- **Worth its miles.** Gravel from Bowie to Jug Bay gained 7.2 mi (11.5 km) from one way round
  a 451 m private drive: the round took a route on its score and the Traffic-wins guard and
  never asked the search's own question of a longer route (`refine.better`: is it worth its
  miles). A longer way round is now taken only where the stress it saves buys the metres it
  adds at the slider's ratio (`swap_worth`: `refine.stress_saved_m` and
  `refine.distance_charge_m`, the search's rule), with the effort charges it removes (a
  through run's THROUGH_S as quiet metres, unknown surface and unpaved path at their
  factors) taken off the metres added. So one 600 s charge buys about its own riding and no
  more unless calm pays the rest.
- **Less of what it was asked round.** Tandem from Union Station "took" a way round 1,262 m
  of the Mall's gravel that rides 1,385 m of the next gravel walk along. A way round a kind
  is taken only where the route rides less of that kind (`kind_fell`: by FELL_MIN_M or by
  half). Where it does not, the router is asked once more with the new run's points excluded
  too (KIND_ASKS, inside the late deadline).

Round 12 (Stephen, 2026-12-11, "Closed when a way round exists"; the fresh-trip judge, offroad
pattern B: Dickerson 5.8 km, Cunningham 3.3 km, Lido 938 m and Meadowood 626 m of drive kept
because the only way round was busier), the first rule made a closure:

- **A private drive is closed where a way round exists.** A way round the through runs that
  rides none (`closed`) is taken whatever its stress, score or worth, the Traffic-wins guard or
  a loop's overlap: only the plan's hard length wall still refuses it (`closed_refusal`). The
  answer keeps the way round's figures (`drive_closed`). A way round that still rides one is
  weighed as before and, refused, asked for once more with its runs excluded too (KIND_ASKS,
  inside the late deadline); only where those asks find no way without one is the drive ridden,
  and said (`through_m`). No way round of any kind brings a drive back (`adds_drive`), as a
  loop's way back never adds one (`refine.make_loop`). The passes after the round (novice,
  steep, red, Avoid junctions) still weigh the route by the ride's own rules (Novice's LTS 4 as
  Avoid among them), asking with the drive's points excluded (`level_excludes`), and take no
  way round that rides more drive than the route (`brings_drive`): Novice's direct and middle
  routes are asked without those exclusions. A way round taken that only moved to the next
  drive along is asked once more without both, as a refused one is.

Every number here is Claude's default, not measured, except THROUGH_S (Valhalla's own default)
and UNKNOWN_SURFACE_FACTOR (measured on Valhalla 3.9.1, see there).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from routemaker.geo import Point, haversine

from . import presets, refine, routing, winding_round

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

# The pace above which a ride is "at speed" on an unpaved path (km/h): Valhalla's default for
# a Cross bicycle, the gravel bike (`presets.VALHALLA_DEFAULT_SPEED_KMH`). A ride planned
# faster than a gravel bike is planned (E-bike 24, Tandem 21) is timed on a path at a pace a
# loose surface does not carry. Group Ride, a Cross bike at that pace, is not over it. The line
# is our default (unmeasured); the 20 km/h is Valhalla's software default.
UNPAVED_PATH_KMH = 20.0
# A known unpaved path metre at speed, in paved metres: half way from a paved metre to what a
# road bike pays on packed gravel (UNKNOWN_SURFACE_FACTOR), as these bikes are not built for
# gravel but are not road bikes on 25 mm tyres either. Our default (unmeasured).
UNPAVED_PATH_FACTOR = 1.0 + (UNKNOWN_SURFACE_FACTOR - 1.0) / 2.0

KINDS = ("through", "unknown_surface", "unpaved", "rough")
# A way round a kind is taken only where the route then rides less of it by this many metres,
# or by half of what it rode where that is less (`kind_fell`): the least worth asking round
# (ROUGH_MIN_M). Our default (unmeasured).
FELL_MIN_M = ROUGH_MIN_M
# The asks one kind gets: a second only where the first answer rides as much of the kind as
# the route did (the next gravel walk along), with that run's points excluded too. One more
# router call, inside the plan's late deadline. Our default (unmeasured).
KIND_ASKS = 2


@dataclass(frozen=True)
class Rules:
    """Which of the rules a plan pays (`rules_for`)."""

    through: bool = True
    unknown_surface: bool = False
    rough: bool = False
    unpaved: bool = False
    # Known unpaved metres of path only, at UNPAVED_PATH_FACTOR (`unpaved` is every known
    # unpaved metre at UNKNOWN_SURFACE_FACTOR, and wins where both are set).
    unpaved_path: bool = False


def at_speed(costing_block: dict | None) -> bool:
    """Whether a plan's own costing (`{"bicycle": {...}}`, the request's) rides an unpaved path
    at speed: planned faster than UNPAVED_PATH_KMH, or minding its surface as a cargo bike does
    (`avoid_bad_surfaces` at CARGO_SURFACE_AVOIDANCE or more)."""
    if not costing_block or not isinstance(costing_block.get("bicycle"), dict):
        return False
    options = costing_block["bicycle"]
    return (
        presets.planning_speed_kmh(costing_block) > UNPAVED_PATH_KMH
        or float(options.get("avoid_bad_surfaces") or 0.0) >= presets.CARGO_SURFACE_AVOIDANCE
    )


def rules_for(preset_name: str, easy_mtb: bool = False, costing_block: dict | None = None) -> Rules:
    """A plan's rules: through runs on every ride type, unknown surface and every known
    unpaved metre on Road Bike, rough unpaved path on every other ride type that does not ride
    dirt on purpose, and known unpaved path on one of those planned at speed (`at_speed`, read
    from the plan's own `costing_block` where given, else the ride type's own)."""
    road_bike = preset_name == presets.ROAD_BIKE
    everyday = preset_name not in DIRT_PRESETS and not easy_mtb and not road_bike
    if costing_block is None and preset_name in presets.PRESETS:
        costing_block = {"bicycle": dict(presets.PRESETS[preset_name].costing_options)}
    return Rules(
        through=True,
        unknown_surface=road_bike,
        rough=everyday,
        unpaved=road_bike,
        # Not on Group Ride, whatever its speed: its winding round's path rule prices every
        # unpaved metre already (`winding_round.surface_s`), so this would charge it twice.
        unpaved_path=(
            everyday and preset_name not in winding_round.PATH_PRESETS and at_speed(costing_block)
        ),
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
    # What a metre in `unpaved` is read as, in paved metres (`charge_m`).
    unpaved_factor: float = UNKNOWN_SURFACE_FACTOR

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
        found.unknown = [i for run in unknown_surface_runs(pieces, classes) for i in run]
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
    elif rules.unpaved_path:
        rough = set(found.rough)
        found.unpaved = [
            i
            for i in range(len(pieces))
            if known(i)
            and classes[i][1] == "path"
            and getattr(classes[i], "unpaved", None) is True
            and i not in rough
        ]
        found.unpaved_factor = UNPAVED_PATH_FACTOR
    return found


# A stretch's words where the map knows no surface for a long service road or track under a
# road bike (r5 panel 2026-12-11, Road Bike finding 6: Purcellville to Harpers Ferry rode
# 1,621 m of unnamed service road said only "service road, low stress (LTS 1)"). In the
# description's catalogs (`routemaker.lang_*`).
UNMAPPED_WORDS = "surface not mapped"


def unknown_surface_runs(pieces: list, classes: list) -> list[list[int]]:
    """The runs of the unknown-surface rule (`find`): LONG_M or more together of service road,
    driveway or track whose surface the table does not know."""
    runs = _runs(
        pieces,
        lambda i: (
            i < len(classes)
            and classes[i][0] != "unknown"
            and pieces[i].use in UNKNOWN_SURFACE_USES
            and getattr(classes[i], "unpaved", None) is None
        ),
    )
    return [run for run in runs if _long(pieces, run)]


def say_unmapped(
    entries: list[dict] | None,
    leg_runs: list,
    pieces: list,
    classes: list,
    total_m: float | None,
) -> list[dict] | None:
    """`entries` (a route description, `routing.describe_route`) with each stretch that rides
    an unknown-surface run (`unknown_surface_runs`) for half its length or LONG_M saying so
    (UNMAPPED_WORDS) after its traffic words, and flagged `surface_unmapped_m`. For a ride
    whose rules price unknown surface (Road Bike): what the fit round could not ride round,
    the rider is told. `leg_runs` and `total_m` place the pieces as the description does
    (an untraced leg its metres; scaled to the router's length)."""
    if not entries:
        return entries
    from routemaker.lang import t

    wanted = {i for run in unknown_surface_runs(pieces, classes) for i in run}
    if not wanted:
        return entries
    spans: list[tuple[float, float]] = []
    at = 0.0
    for run in leg_runs:
        if isinstance(run, tuple):
            for i in range(run[0], run[1]):
                metres = max(pieces[i].metres, 0.0)
                if i in wanted:
                    spans.append((at, at + metres))
                at += metres
        else:
            at += float(run or 0.0)
    if at <= 0:
        return entries
    scale = (total_m / at) if total_m else 1.0
    words = t(UNMAPPED_WORDS)
    out = []
    for entry in entries:
        if entry.get("kind") == "stretch":
            start, end = float(entry["from_m"]), float(entry["to_m"])
            overlap = sum(max(0.0, min(end, b * scale) - max(start, a * scale)) for a, b in spans)
            if overlap > 0 and (overlap >= LONG_M or overlap >= (end - start) / 2.0):
                entry = {**entry, "surface_unmapped_m": round(overlap)}
                for key in ("text", "text_lanes_hidden"):
                    text = entry.get(key)
                    if isinstance(text, str) and text.endswith("."):
                        entry[key] = f"{text[:-1]}, {words}."
        out.append(entry)
    return out


def charge_m(found: Found, ctx: refine.Context) -> float:
    """A route's charges in metres of quiet riding: each through run's THROUGH_S at the
    request's quiet cost, each metre of unknown surface its UNKNOWN_SURFACE_FACTOR less the
    paved metre the router already counted (a known unpaved metre under a road bike the
    same; an unpaved path metre at speed its UNPAVED_PATH_FACTOR less one), each rough
    unpaved metre ROUGH_LTS3_SHARE of what a metre of LTS 3 adds (`refine.lts3_added_m`)."""
    return effort_charge_m(found, ctx) + (
        ROUGH_LTS3_SHARE * refine.lts3_added_m(ctx) * found.metres("rough")
    )


def effort_charge_m(found: Found, ctx: refine.Context) -> float:
    """The part of `charge_m` that is effort, not stress, in metres of quiet riding: the
    through runs' THROUGH_S, unknown surface and known unpaved metres at their factors less
    the paved metre the router counted. What `swap_worth` counts as distance."""
    through = len(found.runs) * THROUGH_S / ctx.quiet_cost if ctx.quiet_cost > 0 else 0.0
    return (
        through
        + (UNKNOWN_SURFACE_FACTOR - 1.0) * found.metres("unknown_surface")
        + (found.unpaved_factor - 1.0) * found.metres("unpaved")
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
    No new number: the weights are the worth rule's and ROUGH_LTS3_SHARE.

    It judges only a way round rough path: a way round known unpaved path at speed
    (`Rules.unpaved_path`) is judged by the score and its charge, so one dearer than the
    charge is still refused. But it counts that charge where either route rides such path:
    the charge is effort, not stress, so each such metre counts in the distance weighed
    (`blended_m`) as UNPAVED_PATH_FACTOR paved metres, and a way round rough dirt onto an
    unpaved path at speed pays for it. With a distance target the charge reads actual miles
    (`refine.distance_charge_m`), so there it counts only through the score.

    On Novice and Nervous a way round that takes real LTS 4 and up off the route is always
    taken (`refine.avoid_removed`; Stephen, 2026-12-11: "Only for LTS3, treat LTS4+ like Avoid
    for Novice")."""
    if refine.avoid_removed(old, new, ctx):
        return True

    def stress(read: refine.Analysis, found: Found) -> float:
        return refine.stress_weight_m(read, ctx) + ROUGH_LTS3_SHARE * found.metres("rough")

    def distance(read: refine.Analysis, found: Found) -> float:
        path_m = found.metres("unpaved") if found.unpaved_factor == UNPAVED_PATH_FACTOR else 0.0
        return refine.charged_m(read, ctx) + (UNPAVED_PATH_FACTOR - 1.0) * path_m

    saved = stress(old, old_found) - stress(new, new_found)
    charge = refine.distance_charge_m(
        old.length_m,
        new.length_m,
        ctx,
        distance(new, new_found) - distance(old, old_found),
    )
    return saved >= 0.0 and saved >= charge


def kind_fell(kind: str, old_found: Found, new_found: Found) -> bool:
    """Whether a way round `kind` rides less of it than the route it would replace: by
    FELL_MIN_M, or by half of what that route rode where that is less."""
    old_m, new_m = old_found.metres(kind), new_found.metres(kind)
    return old_m - new_m >= min(FELL_MIN_M, old_m / 2.0)


def swap_worth(
    new: refine.Analysis,
    new_found: Found,
    old: refine.Analysis,
    old_found: Found,
    ctx: refine.Context,
) -> tuple[float, float]:
    """(the stress a way round saves, the stress its added miles must save), in metres of LTS
    3, as the search weighs a longer route (`refine.worth_it`): `refine.stress_saved_m` and
    a red junction's price (`refine.red_price_saved_m`) with
    each rough unpaved metre at ROUGH_LTS3_SHARE (as `worth_round`), against
    `refine.distance_charge_m` of the metres added (`refine.charged_m`) less the effort
    charges the way round removes (`effort_charge_m`: a through run's 600 s is riding the old
    route is charged, so a way round may add that much for nothing). With a distance target
    the charge reads actual miles, as everywhere. No new number."""
    saved = (
        refine.stress_saved_m(old, new, ctx)
        # Each red junction the way round takes off, at its price (as `refine.worth_it`).
        + refine.red_price_saved_m(old, new, ctx)
        + ROUGH_LTS3_SHARE * (old_found.metres("rough") - new_found.metres("rough"))
    )
    added = (refine.charged_m(new, ctx) + effort_charge_m(new_found, ctx)) - (
        refine.charged_m(old, ctx) + effort_charge_m(old_found, ctx)
    )
    return saved, refine.distance_charge_m(old.length_m, new.length_m, ctx, added)


def worth_swap(
    new: refine.Analysis,
    new_found: Found,
    old: refine.Analysis,
    old_found: Found,
    ctx: refine.Context,
) -> bool:
    """Whether a way round is worth its miles (`swap_worth`): always where it is no longer,
    where the worth rule is off, and on Novice and Nervous where it takes real LTS 4 and up
    off the route (`refine.avoid_removed`)."""
    if new.length_m <= old.length_m or not ctx.worth_rule:
        return True
    if refine.avoid_removed(old, new, ctx):
        return True
    saved, charge = swap_worth(new, new_found, old, old_found, ctx)
    return charge <= 0.0 or saved >= charge


def figures(read: refine.Analysis, found: Found) -> dict[str, float]:
    """A route's figures as the fit round weighed it, for the answer's `refused_routes` and
    `taken_routes`."""
    return {
        "length_m": round(read.length_m, 1),
        "lts3_m": round(read.lts3_m, 1),
        "lts4_m": round(read.lts4_m, 1),
        "red_m": round(read.red_m, 1),
        "rough_m": round(found.metres("rough"), 1),
        "through_m": round(found.metres("through"), 1),
        "unpaved_m": round(found.metres("unpaved"), 1),
        "unknown_surface_m": round(found.metres("unknown_surface"), 1),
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
    taken where it is better with the charges on (`priced_score`, `kept`), rides less of the
    kind (`kind_fell`; asked a second time where it does not, KIND_ASKS) and, where longer, is
    worth its miles (`worth_swap`). `refused` says which test refused (`score`, `not_less`,
    `worth`, `busier`, `ceiling`, `loop`, `searched`, `through`), `refused_routes` and
    `taken_routes` both routes' figures, with the worth rule's two sides where it decided.
    A way round the private drives that rides none is taken on the ceiling alone, and said
    (`drive_closed`; R12_D); no way round adds a drive (`adds_drive`).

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
        # charges on), `not_less` (rides as much of the kind), `worth` (longer and not worth
        # its miles), `busier`, `ceiling`, `loop` (`kept`) or `searched` (`keeps`).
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
        # The passes after this one take no way round that rides more drive (R12_D).
        ctx.drives_closed = ctx.drives_closed or rules.through
        base = {k: v for k, v in ctx.request.items() if k != "alternates"}
        accepted: list[dict] = []
        for kind in KINDS:
            if not _worth_asking(found, kind):
                continue
            more = exclusion_points(found, kind, ctx.points)
            if not more:
                info["limited"] = info["limited"] or "no_way_round"
                continue
            taken_more: list = []
            # The route as this kind found it, for `drive_closed` (a second ask may follow
            # a way round taken that only moved to the next drive along).
            first_through_m, first_length_m = found.metres("through"), read.length_m
            for attempt in range(KIND_ASKS):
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
                    break
                again = answer.get("trip") or {}
                new = refine.analyse(again, ctx, deadline) if again.get("legs") else None
                if new is None:
                    info["limited"] = info["limited"] or "untraced"
                    break
                new_found = find(new, rules, ctx.points)
                # A private drive is closed where a way round it exists (R12_D): a way round
                # the drives that rides none is taken whatever the tests below say.
                closed = kind == "through" and not new_found.runs
                # On Novice and Nervous a way round of any kind that takes real LTS 4 and up
                # off the route is taken as the worth rule takes it (`refine.avoid_removed`).
                calmer = refine.avoid_removed(read, new, ctx)
                if adds_drive(new_found, found):
                    # No way round of any kind brings a drive back (R12_D).
                    why = "through"
                elif (
                    priced_score(new, new_found, ctx)
                    >= priced_score(read, found, ctx) - refine.IMPROVEMENT_EPS_S
                    # A way round rough path is judged by the worth rule too (`worth_round`);
                    # only rough: a way round unpaved path at speed is judged by its charge.
                    and not (kind == "rough" and worth_round(new, new_found, read, found, ctx))
                    and not calmer
                ):
                    why = "score"
                elif not calmer and not kind_fell(kind, found, new_found):
                    # The next gravel walk along, the next farm drive: not what was asked.
                    why = "not_less"
                elif not worth_swap(new, new_found, read, found, ctx):
                    why = "worth"
                else:
                    why = _guard_refusal(new, new_found, read, found, ctx)
                if closed:
                    # Only the ceiling holds (`closed_refusal`); what the tests above said is
                    # kept on the answer (`drive_closed.overruled`).
                    overruled = why
                    why = closed_refusal(new, read, ctx)
                    if why is None:
                        info["drive_closed"] = {
                            "through_m": round(first_through_m, 1),
                            "lts4_m": round(new.lts4_m, 1),
                            "lts3_m": round(new.lts3_m, 1),
                            "added_m": round(new.length_m - first_length_m, 1),
                            "overruled": overruled,
                        }
                if why is None and keeps is not None and not closed:
                    # The searched route read with this round's charges on both sides, as
                    # `_guard_refusal` reads the round's own two (`refine.searched_kept`): a
                    # rough path or a private drive on it is not the LTS 1 it is rated. Each
                    # route's snow still counts on its own side, as that test counted it
                    # (`refine.level_round_sides`; 0 on a plan with no snow priced): this
                    # round's own guard reads none.
                    def priced(whole, new=new, new_found=new_found) -> bool:
                        whole_found = find(whole, rules, ctx.points)
                        if _guard_refusal(new, new_found, whole, whole_found, ctx) is not None:
                            return False
                        asked_m, allowed_m = refine.level_round_sides(new, whole, ctx)
                        return asked_m + charge_m(new_found, ctx) <= allowed_m + charge_m(
                            whole_found, ctx
                        )

                    if not refine.searched_kept(keeps, again, priced):
                        why = "searched"
                routes = {"kept": figures(read, found), "way_round": figures(new, new_found)}
                if new.length_m > read.length_m and ctx.worth_rule:
                    saved, charge = swap_worth(new, new_found, read, found, ctx)
                    routes["worth"] = {"saved_m": round(saved, 1), "charge_m": round(charge, 1)}
                if why is None:
                    # Both routes' figures where one was taken too (the r7 panel, Gravel 2.1:
                    # the answer could not show what a 7.2 mi swap had been weighed as).
                    info.setdefault("taken_routes", {})[kind] = {
                        "replaced": routes["kept"],
                        "taken": routes["way_round"],
                        **({"worth": routes["worth"]} if "worth" in routes else {}),
                    }
                    info["refused"].pop(kind, None)
                    info.get("refused_routes", {}).pop(kind, None)
                    trip, read, found = again, new, new_found
                    if kind not in info["taken"]:
                        info["taken"].append(kind)
                    taken_more = list(more)
                    say(found)
                    # A way round taken that only moved to the next drive along is asked
                    # once more without both too, as a refused one is (R12_D): a drive is
                    # ridden only where the asks find no way without one.
                    if kind != "through" or not found.runs or attempt + 1 >= KIND_ASKS:
                        break
                    further = exclusion_points(found, kind, ctx.points)
                    if not further:
                        break
                    more = [*more, *further]
                    continue
                if kind in info["taken"]:
                    # The second ask round a drive already gone round found nothing better:
                    # the first way round stands, and the answer says it was taken.
                    break
                info["refused"][kind] = why
                # The way round refused and the route kept, by kind (`figures`), so a retest
                # can read why (the r5 panel, Default 2); only where one was refused.
                info.setdefault("refused_routes", {})[kind] = routes
                # A way round the drives that still rides one is asked again too (R12_D): a
                # drive is ridden only where the asks find no way without one.
                again_asked = why == "not_less" or (kind == "through" and bool(new_found.runs))
                if not again_asked or attempt + 1 >= KIND_ASKS:
                    break
                # Once more with the run the answer slid to excluded too.
                further = exclusion_points(new_found, kind, ctx.points)
                if not further:
                    break
                more = [*more, *further]
            accepted.extend({"lon": x, "lat": y} for x, y in taken_more)
        if not info.get("refused_routes", True):
            del info["refused_routes"]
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


def adds_drive(new_found: Found, old_found: Found) -> bool:
    """Whether a way round rides more private drive (through run) than the route it would
    replace: never taken, for any kind (R12_D), as a loop's way back that adds one is never
    kept (`adds_through`)."""
    return new_found.metres("through") > old_found.metres("through") + 1.0


def brings_drive(new: refine.Analysis, old: refine.Analysis, ctx: refine.Context) -> bool:
    """Whether a pass after the fit round (the novice round and its direct route, the steep
    round, the red pass, the Avoid-junction pass) would put a private drive back on the route:
    where the round read the plan for them (`Context.drives_closed`), a way round that rides
    more through run than the route it would replace (`adds_through`) is never taken (R12_D;
    Stephen, 2026-12-11: "Closed when a way round exists"). The route kept rides none where
    one exists, so the way round is refused, not the drive."""
    return bool(getattr(ctx, "drives_closed", False)) and adds_through(new, old, ctx)


def closed_refusal(new: refine.Analysis, old: refine.Analysis, ctx: refine.Context) -> str | None:
    """What still refuses a way round that rides no private drive where the route rode one
    (R12_D; Stephen, 2026-12-11: "Closed when a way round exists"): only the plan's hard
    length wall (`refine.past_ceiling`: past the ceiling, or past the ride type's own
    ceiling over the direct guard's distance), where the route it would replace is not past
    it, as a loop's way back is never past it (`refine.make_loop`). Not its stress, score,
    worth, the Traffic-wins guard or a loop's overlap: the drive is closed."""
    if refine.past_ceiling(new.length_m, ctx) and not refine.past_ceiling(old.length_m, ctx):
        return "ceiling"
    return None


def adds_through(new: refine.Analysis, old: refine.Analysis, ctx: refine.Context) -> bool:
    """Whether `new` rides a through run more than `old` does: a loop's way back
    (`refine.make_loop`) that does is passed over, and the way back asked for once more
    without those runs."""
    return (
        through_m(new.pieces, new.rated_classes, ctx.points)
        > through_m(old.pieces, old.rated_classes, ctx.points) + 1.0
    )


def through_found(read: refine.Analysis, ctx: refine.Context) -> Found:
    """`read`'s through runs alone (`find` with the through rule only)."""
    return find(read, Rules(through=True), ctx.points)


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
