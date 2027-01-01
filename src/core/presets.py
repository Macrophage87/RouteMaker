"""The routing presets the public planner offers, and the one place they are defined.

Each preset is a tile variant (layer 1) and a set of per-request bicycle
costing options (layer 2) from PLAN.md's Routing model table. Layers 3 and 4 -
the costing fork, candidate search and ranking - do not exist yet, so what a
preset does today is exactly what is written here, and the view that proxies to
Valhalla reads nothing else.

The stress and hills sliders (PUBLIC-DIALS, owner requests of 2026-09-27)
set `use_roads` and `use_hills` per request; each preset below states where
they start, and the other dials stay the preset's own:

- **Default**: stress 70 (`use_roads` 0.10), the owner's "90" of 2026-09-27 on the
  scale before the rescale of 2026-10-01 (below); hills at the
  middle of the slider. The owner, 2026-09-27: "For hilliness, we can go from
  a default which is basically fastest time for most people in the middle, to
  hill avoidant, and even hill seeking." Mapping that middle to `use_hills` 1.0
  (Valhalla's hills weight off) is an implementation choice.
  Since 2026-12-28 it starts at 6%, left of the middle's 8% (`DEFAULT_HILLS`).
- **Group Ride**: "L1: standard variant, trails allowed" (its trails toggle ships on; the
  "Keep to roads, not trails" switch, offered on every ride type, turns it off:
  `variant_for_ride`); "L2: Cross,
  mid use_roads, high maneuver_penalty, high gate_cost" (the high gate cost is gone: the
  owner, 2026-11-08, a gate's large charge is for Tandem and Cargo only). Cross rather than
  Hybrid so that the rural references' gravel is cheap rather than merely
  permitted (PLAN, Presets).
- **Mass Ride**: "L1: no-trail variant"; "L2: use_roads at max, use_hills near
  zero, high maneuver_penalty"; Hybrid (PLAN, Presets). Its stress slider is
  locked at 0 (the owner's "Lock at 0 (Recommended)"). Its planning speed is 6 mph, the
  default of the mass ride speed band, so the duration it reports is moving
  time at parade pace rather than at Hybrid's 18 km/h. The no-trail graph also
  has no contraflow (the owner, 2026-10-02: "contraflow lanes are not for group
  rides or mass rides"; `pipeline.variants.close_contraflow`), so a Mass Ride
  never rides a one-way street against its traffic.

The plan names no numbers for "high". The figures here are the first
calibration, stated so that they can be argued with: Valhalla's own bicycle
defaults are 5 s per maneuver and 30 s per gate, and "high" is taken as a
maneuver priced at half a minute, which is enough to buy a few hundred metres
of extra distance to avoid a turn on a city route without letting it dominate a
rural one. Gates are priced below (`GATE_COST_S`). The reference-route invariants in
the Quality bar are what retune them.

Every dial is stated on every preset ("Every dial exists on every preset"), so
nothing is left to whatever the pinned Valhalla release defaults to. In
particular both state-crossing options are sent as zero: the owner decision
under "State crossing penalty" is that the router does not avoid state lines
for any modality, and Valhalla's default of 600 s would otherwise apply at
every border control node the pipeline inserts.

No preset arms the hard surface exclusion, which only engages when
`avoid_bad_surfaces` is exactly 1.0 (PLAN, Presets).
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any

from pipeline.variants import Variant
from routemaker import sidewalks
from routemaker.ridetime import WEEKEND

# Valhalla's bicycle defaults, stated so that "high" below reads against them.
VALHALLA_MANEUVER_PENALTY_S = 5
VALHALLA_GATE_COST_S = 30
VALHALLA_GATE_PENALTY_S = 300
VALHALLA_PRIVATE_ACCESS_PENALTY_S = 450

# What a gate costs every ride type but Cargo and Tandem: Valhalla's 30 s, as time and as cost,
# and no penalty on top. The owner, 2026-11-08, of the large gate penalty: it "was intended just for
# Tandem, and possibly cargo too. Basically, bollards aren't huge deterrents in most cases."
# (and 2026-10-04, PLAN item 336: "Flag them and maybe 30 seconds. 10 minutes would keep people
# off traffic free roads"). Until then every preset sent Valhalla's default penalty of 300 s,
# so each cycle barrier and narrow bollard the transform makes a gate (lua/routemaker_remap.lua,
# `remap_node`) and each untagged park or trail gate cost 330 s, about half a mile of side
# streets at Default, and routes left traffic-free trails to avoid furniture that takes seconds
# to pass (hunt T1, H3). Group Ride and Road Bike had 120 s, for the same reason no longer.
# Valhalla charges it only at a gate that carries no access tags (sif/dynamiccost.h), and the
# transform also makes kissing gates, stiles and turnstiles gates, so they cost this too. A
# plain gate a bicycle passes freely and wide (no restricting access, motor-vehicle key,
# `opening_hours` or `locked`, and no `maxwidth` under 1.5 m) is no gate after the next rebuild
# (lua/routemaker_remap.lua `wide_open_gate`, hunt 4 R4-2), so no ride type pays the 30 s there:
# asked on a decision card "Can plain wide trail gates cost nothing for every ride type?",
# the owner, 2026-11-09, chose "Free for everyone" ("Cargo and Tandem stay on trails like the
# Riverwalk. Other ride types lose about 30 s per plain gate. Narrow gaps keep the charge.
# Needs a map rebuild.").
GATE_COST_S = VALHALLA_GATE_COST_S
GATE_PENALTY_S = 0

MID = 0.5

# Default's starting position on the stress slider, after the rescale of
# 2026-10-01 (below): 70 is where the old 90 sits. The owner, 2026-09-27:
# "It seems that the current default is probably a bit too traffic tolerant
# for most people. For instance my route to work, would typically be about
# 2 hrs on full trails. Instead it puts me on a set of roads where almost a
# quarter are LTS4." and, of the faster road route, "It is faster, but not
# worth it for most people." Chosen from the trip measurements in
# docs/DEVELOPMENT.md, "The stress and hills sliders". The owner's answer of
# 2026-09-27 to "Keep Default at 75, or 90?": "90" - on the scale of that day.
# `use_roads_for` keeps that route: 70 now plans exactly what 90 did.
DEFAULT_STRESS = 70

# Cargo Bike. The owner, 2026-09-27: "Also another popular option in our city
# would be cargo bikes. People use cargo bikes in our region quite often. They
# tend not to be great on hills. Also have a button to differentiate carrying
# cargo vs carrying children, which have different levels of traffic stress
# tolerance." And later the same day, to be more inclusive: the choice is
# carrying cargo or carrying passengers (OWNER-DECISIONS 241: "Let's also call it
# passengers, as people bring dogs too"; the id stays "people").
# PLAN's Cargo row: "No narrow gaps, gentle grades | L2: high gate_cost, low
# use_hills". Hybrid, as PLAN's Presets list it.
#
# - Hills: well toward avoid (`use_hills` 0.4).
# - Speed: 14 km/h (8.7 mph), a loaded cargo bike's cruising pace unassisted,
#   against Hybrid's 18; it only changes the times shown and the time-based
#   cost, not which ways are allowed.
# - Narrow gaps: the transform already turns cycle barriers, bollards
#   whose tagged gap is under 1.5 m, kissing gates, stiles and turnstiles into
#   gates (`NARROW_GAP_M`, `HARD_BARRIERS`, lua/routemaker_remap.lua), so a gate
#   charge of fifteen minutes keeps a cargo route out of them unless there is no
#   other way (the owner, 2026-11-08: the large gate penalty is for Tandem "and
#   possibly cargo too"; every other ride type pays `GATE_COST_S`). A plain
#   gate a bicycle passes freely and wide is no gate after the next rebuild, so it
#   carries no charge for any ride type (`wide_open_gate`, hunt 4 R4-2): asked whether
#   the charge should apply only to gaps under 1.5 m, stiles and cycle barriers, the
#   owner, 2026-11-09: "Yes. Tandems regularly use that trail.";
#   and, since that also takes the 30 s off every other ride type, asked on a decision
#   card "Can plain wide trail gates cost nothing for every ride type?", he chose
#   "Free for everyone". A locked gate stays a gate. Valhalla
#   adds `gate_cost` to the route's time as well as its cost and `gate_penalty`
#   to the cost alone, so the charge is a 30 s slow-down plus a penalty: the
#   five minutes of `gate_cost` it was until 2026-11-08 put five minutes per
#   barrier on Cargo's arrival times (hunt C4). Steps are already priced out for
#   every bicycle by Valhalla (1 km/h and its steps factor). Upstream does not
#   close stiles and kissing gates to bicycles, as this comment said until then.
# - Surface: rough and unpaved weigh more (0.6, still below the 1.0 at which the
#   hard exclusion arms, so a gravel link is dear rather than impossible).
# - Stress: carrying cargo starts where Default does (the owner, 2026-09-28:
#   "Same as Default, 90 (Recommended)"); cargo with passengers where the top of the
#   slider was that day, where a tier 3 or 4 way costs several times its
#   length and a path or protected lane wins unless avoiding it takes much
#   longer. That is STRESS_TODAYS_TOP (80) after the rescale, so Cargo Bike
#   plans what it did. It stays there below the new top (the owner,
#   2026-10-02, item 194: Trailmaxxing moves to 100 and cargo with passengers stays
#   at 80); the new top can go many times the straight line.
# - Electric assist (the owner, 2026-09-27: "Cargo bikes with E assist still
#   have problems on hills. They tend to be very heavy. The assist doesn't
#   cancel out the hill in many cases. People with more powerful motors can
#   increase hill tolerance. We want to be more novice friendly."): e-bike
#   legality (the e-bike graph) and a somewhat faster pace, and the same
#   hill-averse start; a rider with a strong motor moves the hills slider.
CARRYING_CARGO = "cargo"
CARRYING_PEOPLE = "people"
# Carrying cargo tracks Default; cargo with passengers is the old top, 80 (item 194).
# The rider-visible name is "Cargo with passengers" (item 241); the id, "people", is the
# one links, saved plans and the API use, so it does not change.
CARGO_CARRYING_STRESS = {CARRYING_CARGO: DEFAULT_STRESS, CARRYING_PEOPLE: 80}
CARGO_HILLS = -60
CARGO_PLANNING_SPEED_KMH = 14.0
CARGO_GATE_COST_S = VALHALLA_GATE_COST_S
CARGO_GATE_PENALTY_S = 870
CARGO_SURFACE_AVOIDANCE = 0.6
CARGO_ASSIST_PLANNING_SPEED_KMH = 18.0

# The rest of PLAN's table (the owner, 2026-09-27: "Add the other presets too,
# like trailmaxxing"), each at layers 1 and 2 only. What a preset's row gives
# layer 4 is not built, and its card says what it does today.
LOW_SURFACE_AVOIDANCE = 0.1
HIGH_SURFACE_AVOIDANCE = 0.75
# An e-bike's cruising speed with assist, 15 mph: the US class 1 and 2 limit is
# 20 mph, and a rider in town cruises well under it.
EBIKE_PLANNING_SPEED_KMH = 24.0
# Where the E-bike ride type's hills slider starts: halfway into "fine with hills"
# (FOLLOWUP-HILLS-TOLERATE, OWNER-DECISIONS 242: "People with ebikes would probably
# just want a more direct route as hills wouldn't affect them too much"; "The E-bike
# ride type would start toward tolerate"). Half the router's climbing charge is taken
# off; 50 rather than the top, so a long steep grade still counts for something (the
# battery and the rider's nerve, as Bikeshare's e-bike start says). The
# implementation's figure, for the owner to confirm.
EBIKE_HILLS = 50
# Where Everyday's hills slider starts, and its bike's on the way to transit: an LT1 grade of 6%
# (the owner, 2026-12-28, of 8% as more climb tolerant than most riders: "6 feels more accurate").
DEFAULT_HILLS = -29
# Where Fast's hills slider starts: a strong rider's LT1 grade, about 11% (the owner,
# 2026-10-23: "More for fast, less for cargo").
FAST_HILLS = 40
HIGH_MANEUVER_PENALTY_S = 30

# The turn charge above the old top of the slider (STRESS_TODAYS_TOP), where the calm detour
# search runs. Valhalla's own 5 s (VALHALLA_MANEUVER_PENALTY_S) is next to nothing against the
# price of a road at `use_roads` 0, so a calm route could take a dozen turns along trail links
# and side paths where a calm road ran beside them. The owner, 2026-11-10, after a commute on
# the Bethesda Trolley Trail: "Trailmaxxing seems to cause a lot of fiddly turns when there's
# an easy road nearby"; he picked "raise the turn charge above stress 80 ... and count turns in
# the calm search". 15 s is our default, not measured; a ride type that already charges more
# (HIGH_MANEUVER_PENALTY_S) keeps its own.
CALM_MANEUVER_PENALTY_S = 15
# The same turn charge at every traffic setting, Default (where Go plans) included: owner decision
# 254 (2026-10-03), "Turns should also carry a penalty as they do add some cognitive load ... on
# every preset", whose every-preset half the above-80 change (#1139) left unbuilt; the backlog's
# "fewer turns" item (2026-11-12). With it on, Valhalla's 5 s becomes CALM_MANEUVER_PENALTY_S at
# every position, the ranking counts turns everywhere (`refine.turn_m`), and the side-street
# dodge pass charges the turns a dodge adds (`dedodge.needed_m`). The owner turned it on
# 2026-11-12 ("Every setting") after the route scorecard's before/after table (at 70: 4% fewer
# turns, LTS 4 flat; at 25: 7% fewer turns, 1.7 mi more LTS 4 across 38 trips). False would put
# every plan back on the above-80-only rule. 15 s stays our default, not measured.
TURN_CHARGE_EVERY_SETTING = True

# A rider's "Fewer turns" (the backlog's "fewer turns" item, 2026-11-12; `Dials.fewer_turns`,
# the API's `fewer_turns`, Go's and Plan's "Fewer turns" option): the router's turn charge of a
# ride type that already plans for fewer turns (Group Ride, Road Bike), and the calm search's
# ranking counts turns at that price at every position (`refine.turn_m`). Our default, not
# measured.
FEWER_TURNS_PENALTY_S = HIGH_MANEUVER_PENALTY_S
# A rider's "All paved" (`Dials.paved`, the API's `paved`): Valhalla's `avoid_bad_surfaces`
# raised to this on the rider's own ride type, so gravel and dirt are left wherever pavement
# runs near (1 would close them outright, and a trip with no paved way would fail). Our
# default, not measured.
PAVED_SURFACE_AVOIDANCE = 0.9


# The rider's "Turns" (Stephen, 2027-01-01: "the turns slider should be for all turn tolerance";
# `Dials.turn_cost_s`, the API's `turn_cost_s`): the seconds a plain turn counts as, 0 to this, in
# place of the ride type's own (`own_turn_s`). What sharp turns, U-turns, quick second turns and
# braking add moves with it (`turn_scale`). Twice what "Fewer turns" charges. Our default, not
# measured.
MAX_TURN_COST_S = 60


# The rider's "Sharp bends" (Stephen, 2027-01-01: "turning so sharply thst you can't go at
# speed"; `Dials.bend_weight`): how many seconds of riding each second lost slowing for a bend
# counts as, 0 to this. 0 on every ride type, so no route changes until a rider moves it. The
# other ride sliders' top; our default, not measured.
MAX_BEND_WEIGHT = 5


def own_turn_s(name: str) -> float:
    """What a plain turn counts as on a ride type, seconds: the router's charge, 30 s on Group
    Ride, Mass Ride, Road Bike and Tandem, and CALM_MANEUVER_PENALTY_S on the others."""
    charge = PRESETS[name].costing_options.get("maneuver_penalty", VALHALLA_MANEUVER_PENALTY_S)
    return float(max(charge, CALM_MANEUVER_PENALTY_S))


def turn_scale(name: str, turn_cost_s: float | None) -> float:
    """How many times its own turn prices a ride counts at the rider's "Turns"; 1 unset."""
    return 1.0 if turn_cost_s is None else turn_cost_s / own_turn_s(name)


def with_rider_choices(
    costing_block: dict, fewer_turns: bool | float = False, paved: bool = False
) -> dict:
    """`costing_block` (a `costing` answer, `{"bicycle": {...}}`) with the rider's turn choice
    and "All paved" applied, in place. `fewer_turns` (`routing.Dials.turn_choice`) is "Fewer
    turns", which like "All paved" only ever raises its charge, or the rider's "Turns" in
    seconds, which is the charge."""
    options = costing_block["bicycle"]
    if not isinstance(fewer_turns, bool):
        options["maneuver_penalty"] = fewer_turns
    elif fewer_turns:
        options["maneuver_penalty"] = max(
            options.get("maneuver_penalty", VALHALLA_MANEUVER_PENALTY_S), FEWER_TURNS_PENALTY_S
        )
    if paved:
        options["avoid_bad_surfaces"] = max(
            options.get("avoid_bad_surfaces", 0.0), PAVED_SURFACE_AVOIDANCE
        )
    return costing_block


# The mass ride speed band's default planning speed, 6 mph, in Valhalla's km/h.
MASS_RIDE_PLANNING_SPEED_KMH = round(6 * 1.609344, 1)

# Off everywhere, meaning sent as zero (owner decision, State crossing penalty).
_NO_STATE_CROSSING_PENALTY = {"country_crossing_cost": 0, "country_crossing_penalty": 0}

# "Legal but avoid" (stress tier 5): the transform gives those roadways
# upstream's alley use, and Valhalla charges `alley_penalty` - this many
# seconds of cost, no time - each time a route enters one from something that
# is not an alley (sif/dynamiccost.h, base_transition_cost). It does not depend
# on use_roads, so it reaches every preset, Mass Ride at the direct end of the
# stress slider included, and the way stays routable when it is the only one.
# This is 1,800 s of cost, not 30 minutes of riding. An edge costs its time
# times a factor of 1 or more (1 + grade + accommodation * roadway stress,
# more on bad surfaces; sif/bicyclecost.cc), so a detour's extra cost is more than its extra time:
# the penalty alone buys under 30 minutes of detour (4.8 km at Mass Ride's
# parade pace, 9 km at Hybrid's 18 km/h, only at a factor of 1), and less the
# hillier or busier the detour. What the router weighs is the penalty plus
# the tier-5 way's own LTS 4 cost against the detour's cost. Only
# tier-5 ways pay it (the owner, 2026-09-27: "Only tier-5 roads"): OSM's own
# alleys are service roads in the graph, and `destination_only_penalty` is not
# sent, so OSM's destination-only and private-for-cars ways pay Valhalla's
# own 600 s exactly as before.
AVOID_ENTRY_PENALTY_S = 1800
# An Avoid-rated junction's penalty (FOLLOWUP-ISECT-AVOID, OWNER-DECISIONS 308: "Probably a
# 30 minute penalty like Avoid."): the same 1,800 cost seconds as an Avoid road's entry
# charge, once for each pass, applied on whole routes at plan time rather than in the
# graph, so the list needs no rebuild (`core.avoid_junctions`; restated as
# `routemaker.avoid_junctions.AVOID_JUNCTION_PENALTY_S`, held equal by its tests).
AVOID_JUNCTION_PENALTY_S = AVOID_ENTRY_PENALTY_S
# LTS 4.5's price over LTS 4's, and what Avoid pays with it (the owner, 2026-12-31: "some
# intermediate, like 20 or so, with the penalty only on avoid. Right now, if there's a 4 and a
# 4.5 road, it will just pick the shorter one."). No entry charge on 4.5: Avoid alone has one.
#
# Below the top of the slider each metre ridden of either costs this many metres of quiet riding
# more, on every ride type at every position: on Everyday 14.34 + 5.66 = 20 for 4.5. The router
# prices all three levels alike by the metre, so it is added at plan time on whole routes
# (`refine.busy_extra_m`), and Avoid pays it too so it is never cheaper than 4.5. Not on Novice
# and Nervous, which price 4 and up as Avoid already (`Exposure.lts4_as_avoid`).
LTS45_EXTRA_QUIET_M = 5.66
# At the top of the slider, where the stress order ranks: a metre of 4.5 or Avoid counts as this
# many of LTS 4 in the top figure (`refine.Analysis.top_m`; 20 / 14.34, the same step), and the
# worth rule weighs a metre of 4.5 at this many of LTS 3 (LTS 4 is 2 and Avoid 3), so that it
# reads 1 + 5 x 2.86 = 15.3 where LTS 4 reads 11 and Avoid 16.
LTS45_TOP_WEIGHT = 1.4
LTS45_WORTH_WEIGHT = 2.86

# Valhalla's own default, and well below the 1.0 at which the surface exclusion
# arms, so surface is a cost multiplier rather than a gate on all three.
_SURFACE_AVOIDANCE = 0.25
# `use_living_streets`, as Valhalla's bicycle costing reads it (hunt C5, 2026-11-08): only as
# an entry charge, 500 s x (1 - 2 x the value) each time a route turns onto a living street,
# and nothing at 0.5 or above (sif/dynamiccost.cc at 3.9.1). Bicycle costing prices a living
# street's length from `use_roads` alone (0.2 + 0.8 x use_roads as its roadway stress,
# sif/bicyclecost.cc), so a stress-averse ride type already prefers one, and a value above 0.5
# adds nothing to that, so no ride type sends more than 0.5 (Trailmaxxing's and Novice's 1.0
# rode as Default's 0.5 do; review 2026-12-02, R12).
_LIVING_STREETS = MID
# Fast's and Road Bike's mild dislike of a shared street ("a shared street is slow for a road
# bike"): 50 s of cost each time a route enters one, about 1,150 ft (350 m) of riding at Road
# Bike's 15.5 mph. Their 0.2 was 300 s, about 1.3 mi (2 km) of detour for each entry, which is
# not the mild dislike it was meant as.
FAST_LIVING_STREETS = 0.45


# --- The two sliders ------------------------------------------------------
#
# The owner, 2026-09-27: "lets have sliders where we can adjust the penalties
# for traffic stress and hilliness. The lowest setting for traffic stress is
# fastest legal route to basically one where low stress routes are used unless
# there's no other option. For hilliness, we can go from a default which is
# basically fastest time for most people in the middle, to hill avoidant, and
# even hill seeking." PLAN:86, "Every dial exists on every preset": a preset
# sets where each slider starts, and the rider may move it on any preset.
#
# Stress, 0 to 100, is `use_roads` run backwards: 0 is `use_roads` 1.0 and
# 100 is 0.0. Valhalla prices every edge at its time times
# `1 + grade + accommodation * roadway stress`; at `use_roads` 1.0 the
# roadway and accommodation terms are at their smallest and the graph's stress
# penalty (`use_sidepath` on LTS 3-4 ways, lua/routemaker_remap.lua) weighs
# `3 * (1 - use_roads)`, nothing; at 0.0 it weighs 3 on top of a doubled road
# factor. The graph carries the tiers and the request carries the weight, so
# one graph serves every position.
#
# Hills, -100 to 100, with its detent at 0. Every climb costs the time it takes; the
# slider sets the rider's LT1 grade, past which a steepness penalty adds on: 1% at -100,
# 8% at the detent, 15% at 100 (`routemaker.hill_cost`, the owner, 2026-10-23: "You can use
# the slider standards for the levels. Maybe 0-15% ... More for fast, less for cargo").
# Below 0 it is also `use_hills`, 1.0 at the detent and 0.0 at -100, which shapes the
# routes the router offers. `use_hills` 1.0 adds no grade penalty at all, so an edge
# costs its time as Valhalla's grade-speed model has it - the owner's "fastest time for
# most people". Above 0 Valhalla has nothing to offer (`use_hills` stops at indifferent),
# and what the right half means depends on the ride type (FOLLOWUP-HILLS-TOLERATE,
# OWNER-DECISIONS 242):
#
# - on every ride type but Mountain Goat it is "fine with hills": the rider's LT1 grade
#   rises from the detent's 8% to 15% (`routemaker.hill_cost.lt1_grade_for`), so a climb
#   costs little more than its time and the shorter or more direct of the router's routes
#   wins where it is about as quick (`core.routing.choose_by_hills`). The owner, 2026-09-27
#   (242): "it wouldn't make sense for the hill slider, outside mountain goat to not
#   nessicarily perfer hills, but mostly tolerate them. For instance lighter
#   individuals would probably move the slider to more hilly as it's faster than
#   them. People with ebikes would probably just want a more direct route";
# - on Mountain Goat (`Preset.hills_tolerate` False) it still seeks climbs: a climb
#   search among the router's alternatives (`core.routing`) within the distance
#   budget the dial sets (`seek_distance_ratio`).
STRESS_MIN, STRESS_MAX = 0, 100
HILLS_MIN, HILLS_MAX = -100, 100

# The stress slider's rescale (the owner, 2026-10-01, item 163): "I'd actually
# like to see the slider for traffic stress to have a lot more available
# penalty for higher LTS roads. There are times that I want to go for a ride
# and I'm willing to add 10 or 20 miles to my trip just so it's more relaxing.
# Clearly there's times where you'd be willing to handle more stressful roads
# for a shorter trip, but for a relaxing weekend ride where the point is in
# many cases to do miles, a higher distance tradeoff could make sense." and
# item 164: "The 10-20 miles is just an example, but the upper end could be much
# greater than straight line distance, just warn people."
#
# Valhalla's `use_roads` runs 0 to 1 and no further, and at 0 the pinned
# router's stress price on an LTS 3 way is already at its ceiling (about 5 to
# 13 times the way's time, docs/DEVELOPMENT.md, "Graded stress"). So the old
# 0-100 slider hit its top at 90 (`use_roads` 0.10) and the last ten points
# changed almost nothing (measured on the live router, 2026-10-01: Bethesda to
# the Capitol and Falls Church to Union Station plan the same route at 90 and
# 100). The rescale keeps every position's old route and makes room above it:
#
# - 0 to STRESS_DEFAULT_AT (70) is the old 0 to 90, `use_roads` 1.0 to 0.10;
# - 70 to STRESS_TODAYS_TOP (80) is the old 90 to 100, `use_roads` 0.10 to 0;
# - 80 to 100 is new. `use_roads` stays 0 and the calm detour search
#   (`core.routing.calm_search`) takes over, pricing a metre of LTS 3, twice
#   that of LTS 4 and three times that of Avoid at `calm_rate_for` metres of
#   detour, rising exponentially to CALM_RATE_MAX at 100. There is no cap on
#   the detour: a warning (`routemaker.detour`) says how much longer it is.
#
# Turn costs and hill costs are not part of this: they are costing options sent
# at every position, so a relaxed ride is not a zig-zag over a hill. Above the old top the
# turn charge rises to CALM_MANEUVER_PENALTY_S (2026-11-10), never falls; with
# TURN_CHARGE_EVERY_SETTING it is that charge at every position.
STRESS_DEFAULT_AT = 70
STRESS_TODAYS_TOP = 80
# The old scale's positions at those two points, which `use_roads` is read at.
_OLD_DEFAULT_POSITION = 90
_OLD_TOP_POSITION = 100

# A PROPOSAL for the owner: how many metres of detour a rider at the top of the
# slider accepts to avoid one metre of LTS 3 (LTS 4 counts twice, Avoid three
# times). 10 is "a mile of busy road is worth ten miles more riding"; at 100 a
# 3 mi LTS 3 corridor is worth a 30 mi detour. And the steepness of the rise:
# each step of 5 points multiplies the rate by about 1.4 near the bottom.
CALM_RATE_MAX = 10.0
CALM_CURVE = 3.0


def use_roads_for(stress: int) -> float:
    """Valhalla's `use_roads` for a slider position (see the rescale above)."""
    if stress <= STRESS_DEFAULT_AT:
        old = stress * _OLD_DEFAULT_POSITION / STRESS_DEFAULT_AT
    elif stress <= STRESS_TODAYS_TOP:
        old = _OLD_DEFAULT_POSITION + (stress - STRESS_DEFAULT_AT)
    else:
        old = _OLD_TOP_POSITION
    return round(1.0 - old / 100, 3)


def calm_rate_for(stress: int) -> float:
    """Metres of detour accepted per metre of LTS 3 avoided at a slider
    position: 0 up to STRESS_TODAYS_TOP, then exponential to CALM_RATE_MAX."""
    if stress <= STRESS_TODAYS_TOP:
        return 0.0
    t = (min(stress, STRESS_MAX) - STRESS_TODAYS_TOP) / (STRESS_MAX - STRESS_TODAYS_TOP)
    return round(CALM_RATE_MAX * math.expm1(CALM_CURVE * t) / math.expm1(CALM_CURVE), 3)


# The target distance (OWNER-DECISIONS 256, 257, 268 and 271, FOLLOWUP-LONG-CALM). At
# the top of the traffic slider the search does not price a metre of busy road at a
# rate of detour any more: it minimises stress, in this order (`core.refine.MAXCALM_STEPS`):
# LTS 4 and Avoid metres plus the red junctions' cost, then LTS 3 metres plus the orange
# junctions' cost, then the distance the Hills slider weighs. There is no trail credit
# (257 supersedes 202: "a quiet street counts the same as a trail").
#
# How far it may go (271: "Change the name from max distance to target distance,
# because it can get longer"):
# - The rider's "Target distance" (the request's `target_distance_m`) is a soft goal:
#   the planner aims at or under it, the miles up to it at half the default's price
#   (`core.refine.WORTH_UP_TO_TARGET`, OWNER-DECISIONS 435), and goes past it only where
#   the extra miles buy enough stress (`core.refine.WORTH_OVER_TARGET`, a stricter bar),
#   and never past TARGET_CEILING_RATIO times it (the hard ceiling). The answer says
#   how far over it is.
# - With no target, the ceiling is DEFAULT_CEILING_RATIO times the router's own route
#   (the use_roads 0 route this ride type plans without a search), and never less than
#   DEFAULT_CEILING_EXTRA_M more than it; inside it each extra mile must buy enough
#   stress (268, `core.refine.WORTH_DEFAULT`).
# These are documented assumptions, tunable (docs/DEVELOPMENT.md, "Long calm trips").
DEFAULT_CEILING_RATIO = 1.6
DEFAULT_CEILING_EXTRA_M = 1609.344
TARGET_CEILING_RATIO = 1.25
# What the API takes for a rider's target distance (metres): 0.6 mi to 620 mi.
TARGET_DISTANCE_MIN_M = 1_000
TARGET_DISTANCE_MAX_M = 1_000_000


def system_weight_for(
    preset_name: str, carrying: str | None = None, chosen: int | None = None
) -> float:
    """The total system weight (kg) the effort model reads (OWNER-DECISIONS 264):
    the rider's, held to the model's range (338: the nearer limit, never refused),
    else Cargo with passengers' or Tandem's own default, else the model's 90."""
    from routemaker import effort

    if chosen is not None:
        return effort.clamp_mass_kg(chosen)
    if carrying_of(preset_name, carrying) == CARRYING_PEOPLE:
        return effort.PASSENGERS_MASS_KG
    if preset_name == TANDEM:
        return effort.TANDEM_MASS_KG
    return effort.MASS_KG


def maxcalm_for(stress: int) -> bool:
    """Whether a slider position is the top, where the search minimises stress
    towards a target distance instead of pricing busy road at a rate."""
    return calm_rate_for(stress) >= CALM_RATE_MAX


def default_ceiling_m(first_m: float, preset_name: str | None = None) -> float | None:
    """The longest a plan may go where the rider set no target, from the length of
    the router's own route (OWNER-DECISIONS 268: the 1.6x stays the ceiling), or the
    ride type's own ratio where it has one. None on a ride type with no distance ceiling
    (Novice and Nervous, `Preset.ceiling_ratio` None: Stephen, 2026-12-11, "No cap")."""
    ratio = DEFAULT_CEILING_RATIO
    if preset_name is not None and preset_name in PRESETS:
        ratio = PRESETS[preset_name].ceiling_ratio
    if ratio is None:
        return None
    return max(first_m * ratio, first_m + DEFAULT_CEILING_EXTRA_M)


# How far past the most direct legal route (the router at the traffic tolerant end,
# `routing._direct_request`) a first route may be before it is checked against it
# (`routing._direct_guard`; the 2026-12-10 route review, calm 1 and gentle 2: Sarasota
# Bayfront to Siesta Key was 2.1 times the direct route at Default). Below the top of the
# slider only: at the top no ride type is held to it (Trailmaxxing's long detours are the
# owner's, 163 and 164; Novice and Nervous has no distance ceiling, Stephen 2026-12-11).
# 1.5 times is literature: observed utility riders rarely exceed 1.5 times the shortest route
# (`routemaker.detour`, NOTE_MAX_RATIO, where the warning starts). And at least
# DEFAULT_CEILING_EXTRA_M (a mile) more, as the ceiling above allows: our default,
# unmeasured, so a short trip keeps a few calm blocks.
DIRECT_CEILING_RATIO = 1.5


def direct_ceiling_m(direct_m: float) -> float:
    """The longest a first route may be against the direct route of `direct_m` before the
    direct guard looks at it (DIRECT_CEILING_RATIO)."""
    return max(direct_m * DIRECT_CEILING_RATIO, direct_m + DEFAULT_CEILING_EXTRA_M)


def direct_floor_m(direct_m: float) -> float:
    """The distance past the direct route of `direct_m` from which, below the top of the
    slider, the direct guard weighs a first route against the routes at busier positions
    (`routing._direct_guard`'s `from_floor`): DEFAULT_CEILING_EXTRA_M (a mile) more, the
    floor of `direct_ceiling_m`. Our default, unmeasured: the worth rule then decides
    (`routing._worth_first`), so this only bounds how often the ladder is asked."""
    return direct_m + DEFAULT_CEILING_EXTRA_M


# Trailmaxxing's ceiling is measured from the distance the rider means to ride (Stephen,
# 2026-12-11: it "shouldn't have the ceiling as an increase from direct distance, but should
# from target distance. Trailmaxxing is for people who can handle busy traffic but prefer calm
# stretches ... If you're intending to ride 60 miles and direct is 20, then it's not an issue to
# add more distance. If you're intending to ride 60 and the absolute calmest would be 200
# that's an issue."). So where a Trailmaxxing rider set a target (a loop's or a plan's "Target
# distance"), the ride type's own 1.6 times (`Preset.ceiling_ratio`, the owner's, 256 and 268)
# is taken from that target, in place of 271's 1.25 times; with none set, the router's own
# route stands for the target, as before (`default_ceiling_m`). Every other ride type keeps
# 271's 1.25 times its target.
TARGET_AS_BASE_PRESETS = frozenset({"trailmaxxing"})


def target_ceiling_ratio(preset_name: str | None = None) -> float:
    """What a rider's target distance is multiplied by for the hard ceiling: 271's
    TARGET_CEILING_RATIO, or on Trailmaxxing its own ceiling ratio (TARGET_AS_BASE_PRESETS)."""
    if preset_name in TARGET_AS_BASE_PRESETS and preset_name in PRESETS:
        return PRESETS[preset_name].ceiling_ratio or TARGET_CEILING_RATIO
    return TARGET_CEILING_RATIO


def target_ceiling_m(target_m: float, preset_name: str | None = None) -> float:
    """The longest a plan may go past a rider's target distance (OWNER-DECISIONS 271):
    `target_ceiling_ratio` times it (1.25; Trailmaxxing 1.6), whatever stress the extra
    would save."""
    return target_m * target_ceiling_ratio(preset_name)


# What a metre of each busy tier counts in the calm search's exposure (`core.refine`:
# its score and its Traffic-wins guard), as a preset field (`Preset.exposure`).
#
# OWNER-DECISIONS 250, 2026-10-03: "For trail maxxing, weight LTS4 roads as a much
# higher penalty. It's putting me on dangerous roads just for a little more trails."
# On the stress-averse rides - Trailmaxxing, and Cargo with passengers (item 241: a
# rider who is not in control of the ride is stress-averse) - a metre of LTS 4 is
# eight of LTS 3 and a metre of Avoid sixteen, and the search never takes a route
# with more LTS 4 and Avoid metres than the router's own first route, leg by leg
# and for the whole trip (`hold_lts4`), whatever trail it gains. Every other ride
# keeps 1, 2 and 3 and no such hold.
#
# LTS 2 (FOLLOWUP-LTS2-WEIGHT, OWNER-DECISIONS 240 (A), owner 2026-10-03: "A and B sound
# good"): "a small LTS 2 weight in the calm-search score, about a quarter of LTS 3, on"
# "Cargo-carrying-people and at the top of the slider (Trailmaxxing). Planner only; no
# rebuild." Item 241's rationale applies: "even adults wouldn't enjoy more stressful roads
# if they aren't in control of the ride." So on Trailmaxxing and on Cargo with passengers
# a metre of LTS 2 counts LTS2_WEIGHT (a quarter) of a metre of LTS 3: in the score below
# the top of the slider (`core.refine.Analysis.exposure_m`), and at the top in the second
# figure of the ranking and in the stress the worth rule counts (`Analysis.second_m`). It
# is never a search target (the search excludes LTS 3 and worse only), and the routing
# graph does not grade LTS 2 (item 240 (C), FOLLOWUP-DECIMAL-STRESS, stays in the
# backlog), so no graph is rebuilt. Every other ride, Bikeshare included, weighs LTS 2 at
# the tiebreak share only (LTS2_TIEBREAK, 2026-11-14).
@dataclass(frozen=True)
class Exposure:
    lts3: float = 1.0
    lts4: float = 2.0
    avoid: float = 3.0
    # Refuse a candidate with more LTS 4 and Avoid metres than the router's first
    # route (each leg's, and the whole trip's).
    hold_lts4: bool = False
    # What a metre of LTS 2 counts, in metres of LTS 3 (FOLLOWUP-LTS2-WEIGHT): a tiebreaker
    # on every ride (LTS2_TIEBREAK), more on the rides that weigh it (LTS2_WEIGHT).
    lts2: float = 0.0
    # Novice and Nervous (v0.7.0 plan): how many levels up the search reads every road
    # and junction before it prices them (`shifted_tier`, `shift_stress`): 1 there, so LTS 1
    # is priced as 2, 1.5 as 2.5, 2 as 3, 3 as 4, 4 as Avoid, Avoid stays Avoid, and an
    # orange junction is red. The weights above then apply to the shifted level, and the
    # LTS 4 hold, which reads the shifted LTS 4, holds the real LTS 3 too. The route's
    # own summary and breakdown read the real level, never the shifted one.
    shift: int = 0
    # What a meter of sidewalk, in runs longer than a connector, counts in meters of LTS 3
    # (`routemaker.sidewalks.longer_than_connectors_m`; `sidewalk_weight`): nothing on most
    # rides, the Avoid weight on the fast and group rides (the owner, 2026-12-10); not on
    # Tandem (the owner, 2026-12-11, `TANDEM_SKIPS_SIDEWALKS`).
    sidewalk: float = 0.0
    # Novice and Nervous (Stephen, 2026-12-11: "Only for LTS3, treat LTS4+ like Avoid for
    # Novice"): real LTS 4, 4.5 and Avoid are all priced as Avoid is on every ride, a very high
    # price and never a closure (see "Avoid for Novice and Nervous" below). Off on every other
    # ride.
    lts4_as_avoid: bool = False

    @property
    def weights(self) -> dict[str, float]:
        """By tier, as the segment classes name them."""
        return {"2": self.lts2, "3": self.lts3, "4": self.lts4, "5": self.avoid}


def shifted_tier(tier: str, half: bool, shift: int) -> tuple[str, bool]:
    """A stress key and half-step flag read `shift` levels up (`Exposure.shift`): Avoid ("5")
    is the top, and 4.5 read one up is Avoid (no half above it). "unknown" stays as it is."""
    if shift <= 0 or tier not in ("1", "2", "3", "4", "5"):
        return tier, half
    level = int(tier) + shift
    if level >= 5:
        return "5", False
    return str(level), half


def shift_stress(stress: dict[str, float], shift: int) -> dict[str, float]:
    """Metres by stress key (`routing.totals`'s shape), read `shift` levels up: each
    level's metres move up, and everything at or past Avoid is Avoid."""
    if shift <= 0:
        return stress
    out = dict.fromkeys(stress, 0.0)
    for tier, metres in stress.items():
        out[shifted_tier(tier, False, shift)[0]] += metres
    return out


def shifted_severity(severity: str | None, shift: int) -> str | None:
    """A junction's colour read `shift` levels up: orange is red, red stays red. A junction
    with no flag stays unflagged (its colour is not known past "not orange")."""
    if shift <= 0 or severity not in ("orange", "red"):
        return severity
    return "red"


# OWNER-DECISIONS 240 (A): "about a quarter of LTS 3".
LTS2_WEIGHT = 0.25
# LTS 1, 1.5 and 2 as tiebreakers on every other ride (Stephen, 2026-11-14, after the re-rate
# moved about 4,000 mi of quiet streets from 2 to 1 and 1.5: "make sure that the levels are
# modest, intersections are often a bigger issue at that level anyway, but those low levels
# might be useful for tiebreakers"). A metre of LTS 2 counts 3% of what a metre of LTS 3
# adds, and 1.5 half that (`refine.stress_totals`). At Default (70 on the slider) that is
# about a tenth of a quiet metre: a mile of LTS 2 in place of LTS 1 costs about what two
# turns do (`refine.TURN_RANK_S`) and a fraction of one busy crossing's junction cost, so the
# junctions and turns still decide and the level only breaks ties. Our default, unmeasured
# against riders; docs/DEVELOPMENT.md, "LTS 1, 1.5 and 2 as tiebreakers on every ride".
LTS2_TIEBREAK = 0.03

EXPOSURE_STANDARD = Exposure(lts2=LTS2_TIEBREAK)
# Fast and Group Ride: a sidewalk longer than a connector counts as Avoid when routes are
# ranked (the owner, 2026-12-10, "A road bike along a road in a city is a major problem", then
# "Fast and group rides skip them" and "Make sure not to skip connectors"). A penalty, not a
# closure ("Let's avoid hard and fast rules"): a route that has nothing else still takes it.
EXPOSURE_OFF_SIDEWALKS = replace(EXPOSURE_STANDARD, sidewalk=EXPOSURE_STANDARD.avoid)
# Any other ride planned faster than this, km/h (15 mph), weighs sidewalks the same way. Our
# default, unmeasured; the rider-speed evidence is in
# reports/sidewalk-panel-2026-12-10/speed-ride-type.md. E-bike plans at 24.0
# (EBIKE_PLANNING_SPEED_KMH), 0.14 km/h under this line, so it weighs long sidewalks as the
# calm types do, while `fit_round.at_speed` reads it as at speed on an unpaved path (the R7
# panel of 2026-12-11, E-bike finding 7). Which ride types weigh sidewalks as Avoid is the
# owner's call (Tandem, 2026-12-11): moving E-bike over the line is left for him, not made here.
FAST_ON_SIDEWALK_KMH = 15 * 1.609344


def sidewalk_weight(exposure: Exposure, flat_kmh: float) -> float:
    """What a meter of sidewalk longer than a connector counts, in meters of LTS 3: the ride's
    own (`Exposure.sidewalk`), or its Avoid weight when it is planned faster than
    FAST_ON_SIDEWALK_KMH."""
    if exposure.sidewalk:
        return exposure.sidewalk
    return exposure.avoid if flat_kmh > FAST_ON_SIDEWALK_KMH else 0.0


def gate_exposure(exposure: Exposure) -> Exposure:
    """The weights a yes/no busier-than gate compares by (the hills slider's
    `routing.calmer_or_own` and `routing.no_busier_than_middle`): the plan's own, less a
    tiebreak-only LTS 2 share. A strict comparison would turn the tiebreak into a veto
    (1 m more of LTS 2 refusing a route equal at LTS 3 and up); the rides that weigh LTS 2
    for itself (LTS2_WEIGHT and more) keep it, as before."""
    if 0 < exposure.lts2 <= LTS2_TIEBREAK:
        return replace(exposure, lts2=0.0)
    return exposure


EXPOSURE_STRESS_AVERSE = Exposure(
    lts3=1.0, lts4=8.0, avoid=16.0, hold_lts4=True, lts2=LTS2_TIEBREAK
)
# The rides whose rider is not in control of the ride, or wants the calmest route
# (Trailmaxxing, Cargo with passengers; items 240 (A) and 241): item 250's weights and
# hold, and LTS 2 at a quarter of LTS 3.
EXPOSURE_NOT_IN_CONTROL = replace(EXPOSURE_STRESS_AVERSE, lts2=LTS2_WEIGHT)
# Tandem stays with the calm types on sidewalks: a sidewalk longer than a connector counts
# nothing extra, as on every ride but Fast, Group Ride and one planned over 15 mph
# (`sidewalk_weight`). The r5 panel (Tandem 2: Naples Pier to the Botanical Garden rode
# 1,041 m of sidewalk, 680 m in one run) asked whether Tandem should weigh them as Avoid;
# the owner's call, Stephen 2026-12-11: Tandem stays with the calm types. One flag, so the
# call is one line to turn: True weighs them as the ride's own Avoid, as on Fast and Group
# Ride, and `routing._off_sidewalks` then asks once for the guard's route off a long one.
TANDEM_SKIPS_SIDEWALKS = False
EXPOSURE_TANDEM = replace(
    EXPOSURE_NOT_IN_CONTROL,
    sidewalk=EXPOSURE_NOT_IN_CONTROL.avoid if TANDEM_SKIPS_SIDEWALKS else 0.0,
)
# Novice and Nervous, in Riding with kids' place (v0.7.0 plan, Stephen 2026-10-13: "assume
# that each road is one LTS higher than typical and coordinate there"): Trailmaxxing's
# not-in-control weights, read one level up (`Exposure.shift`). So a metre
# of real LTS 2 counts as LTS 3 does (1), real
# LTS 3 as LTS 4 (8, and held: never more than the router's own route), real LTS 4 as
# Avoid (16), and real LTS 1 as LTS 2 (a quarter).
#
# Avoid for Novice and Nervous (Stephen, 2026-12-11, on the worth rule's limit, `refine.worth_it`:
# "Only for LTS3, treat LTS4+ like Avoid for Novice"). How Avoid works on every ride: a price,
# never a closure. An Avoid way keeps its route in the graph; the router charges
# AVOID_ENTRY_PENALTY_S each time a route enters one (the transform's alley use and
# `alley_penalty`, above) on top of its LTS 4 cost, and the calm search weighs its metres at
# the Avoid weight. Valhalla's request has no option that prices a way by its stress, so for
# real LTS 4 and 4.5 the same price is added at plan time, as an Avoid-rated junction's is
# (AVOID_JUNCTION_PENALTY_S): each entry onto a stretch of them that is ridden, not crossed,
# is charged AVOID_ENTRY_PENALTY_S in the score (`refine.Analysis.lts4_entries`), and the
# search's rounds ask the router round them with `exclude_locations`, one ask at a time, so
# the router's own route stays a choice. And where real LTS 3 must still buy its extra miles
# (WORTH_DEFAULT, as before), a way round that rides less real LTS 4 and up is always worth
# its miles (`refine.avoid_removed`), in the calm search, the direct guard and the fit round:
# bounded only by the plan's time and its asks. Nothing is closed for snow either: the ice and
# snow prices stay prices. Walking a busy stretch (`core.novice_walks`), the transit offer and
# the "Busy road ahead" flag for any LTS 3 or worse still ridden are unchanged.
EXPOSURE_NOVICE = replace(EXPOSURE_NOT_IN_CONTROL, shift=1, lts4_as_avoid=True)


def exposure_for(preset_name: str, carrying: str | None = None) -> Exposure:
    """The exposure weights a plan's search reads: the carrying choice's where
    the preset gives one (`Preset.carrying_exposure`), else the preset's."""
    preset = PRESETS[preset_name]
    chosen = carrying_of(preset_name, carrying)
    if preset.carrying_exposure and chosen in preset.carrying_exposure:
        return preset.carrying_exposure[chosen]
    return preset.exposure


def use_hills_for(hills: int) -> float:
    return round(1.0 + min(hills, 0) / 100, 3)


def tolerate_weight(hills: int) -> float:
    """The "fine with hills" share of the slider's right half: 0 at the detent, 1 at the
    top (the answer's `hills_tolerate.weight`)."""
    return max(hills, 0) / 100


def seek_distance_ratio(hills: int) -> float:
    """How much longer than the direct route a climb search may go: up to half again."""
    return 1.0 + 0.5 * max(hills, 0) / 100


@dataclass(frozen=True)
class Preset:
    name: str
    variant: str
    costing_options: MappingProxyType = field(repr=False)
    # Where the two sliders start on this preset.
    stress: int = 50
    hills: int = 0
    # Whether the hills slider may go past its detent. Not on Mass Ride: PLAN,
    # "On Mass Ride the seek half is disabled with the speed-band explanation".
    hills_seek: bool = True
    # What the slider's right half means (FOLLOWUP-HILLS-TOLERATE, OWNER-DECISIONS 242):
    # True, "fine with hills", climbing time discounted and the more direct route
    # preferred; False (Mountain Goat alone), seek climbs.
    hills_tolerate: bool = True
    # What the bike carries, where the preset asks (Cargo Bike): each choice
    # and the stress slider's start it gives. The first is the default.
    carrying: MappingProxyType | None = None
    # The highest the stress slider may go on this preset. Mass Ride's is 0:
    # the owner's "Lock at 0 (Recommended)" of 2026-09-27, since a field that
    # takes the roadway has no business being steered onto quiet side streets.
    stress_max: int = 100
    # With the rider's electric-assist toggle (Cargo Bike): the variant and
    # the planning speed it gives, or None where the toggle is not offered.
    assist_speed_kmh: float | None = None
    # The grade past which a sustained descent costs (`BRAKE_GRADES`).
    brake_grade: float | None = None
    # Whether a plan far past the calm search's working span is planned leg by leg
    # (`core.refine.refine_long`, OWNER-DECISIONS 256): Trailmaxxing's alone.
    long_calm: bool = False
    # The calm search's exposure weights (`Exposure`, OWNER-DECISIONS 250), and,
    # where a carrying choice has its own, that choice's.
    exposure: Exposure = EXPOSURE_STANDARD
    carrying_exposure: MappingProxyType | None = None
    # The longest a plan may go where the rider set no target, as a multiple of the
    # router's own route (`default_ceiling_m`); None: no distance ceiling (Novice and
    # Nervous), the search bounded by its time alone.
    ceiling_ratio: float | None = DEFAULT_CEILING_RATIO


# Where a sustained descent starts to cost, per ride type, on the avoid half
# of the hills slider (routemaker.climbs). The owner, 2026-09-28: "I'd say a
# descent over about 2-3% might actually want to be penalized. There's a point
# where it's a fun downhill and a point where you're riding the breaks." -
# and, asked where it should start, "Depends on ride type" (the option read:
# "Gentler threshold for Cargo (heavy, braking matters most), higher for
# others."). The table below was proposed here and approved by the owner on
# 2026-09-28 ("Approve the table"); None never charges a descent. Below a
# threshold a descent costs nothing, so the gentle ones stay a reward:
# Valhalla already times them faster.
BRAKE_GRADES = MappingProxyType(
    {
        # The owner's 2-3%: a loaded cargo bike brakes hard on any real hill.
        "cargo": 0.03,
        # PLAN's Mass Ride: low grade tolerance, a field that cannot brake as
        # one, and descents over the cap flagged as sharply as climbs.
        "mass-ride": 0.04,
        # A group brakes earlier than a rider alone, to keep together.
        "group-ride": 0.05,
        # Most riders start braking in earnest somewhere past 6%.
        "default": 0.06,
        "trailmaxxing": 0.06,
        "gravel": 0.06,
        "ebike": 0.06,
        # A share bike is heavy (a classic about 45 lb) and its rider is often new to
        # it: a brake-riding descent starts early, on both bikes.
        "bikeshare": 0.04,
        # A nervous adult beginner brakes early, as a share bike's rider does (4%). The
        # implementation's proposal, not the owner's table (v0.7.0, Novice and Nervous).
        "novice": 0.04,
        # The transit ride types (TRANSIT-ASSIST): their bike legs brake as the ride types
        # they are built on, Default's own bike and Bikeshare's share bike.
        "bike-transit": 0.06,
        "bikeshare-transit": 0.04,
        # Walk and Walk + 🚆🚌 (2026-11-02) have no bike leg: Bikeshare + 🚶🚆🚌's, never used.
        "walk": 0.04,
        "walk-transit": 0.04,
        # Run (2026-11-02) is planned on foot by `core.run_plan`, its hills by the slider alone.
        "run": None,
        # Rebalance Ride (REBALANCE-RIDE) rides a share bike, as Bikeshare does.
        "rebalance": 0.04,
        # Riders who choose these want the descent.
        "mountain-goat": None,
        "mountain-bike": None,
        "fast": None,
        # A road bike descends fast and brakes late, as Fast's rider does.
        "road-bike": None,
        # Tandem (2026-11-08): two riders on one set of brakes, as a group's 5%.
        "tandem": 0.05,
    }
)


# Bikeshare (OWNER-DECISIONS 243-245, 299): the ride between two docks, on the
# operator's own bikes. The planner (`core.bikeshare`) adds the walks and the
# docks; this is the ride leg, and its defaults are the implementation's choice,
# stated here so they can be argued with.
#
# - Calm by default: stress 80 (STRESS_TODAYS_TOP), where a tier 3 or 4 way costs
#   several times its length and a path or protected lane wins unless avoiding it
#   takes much longer, with the stress-averse exposure weights (item 250). Share
#   bikes are for casual riders and visitors on streets they do not know (the owner,
#   item 243's "searches to find the nearest dock", and the default-stress-averse
#   decision: trails over faster LTS 3 and 4 roads for most people). It is not the
#   top (100): that is the long calm search, and a dock-to-dock hop is short.
# - Classic (a few gears, about 45 lb): hills well toward avoid (-60, as Cargo Bike's),
#   13 km/h (8 mph), the pace of a heavy three-speed ridden without hurry.
# - E-bike: hills barely count (-20: the motor takes the climb but a long steep
#   grade still costs the battery and the rider's nerve), 20 km/h (12 mph) on the
#   e-bike graph (ways mapped closed to e-bikes left out), below the 15 mph of
#   the E-bike ride type: the operator's assist stops at 18 mph and a casual
#   rider cruises under it.
# - Weight (the hills price at every setting, and the effort model at the top of the stress
#   slider): rider and a share bike are heavier than the model's default 90 kg; 100 kg for a
#   classic (about 20 kg), 108 kg for an e-bike (about 28 kg).
BIKESHARE = "bikeshare"
BIKE_CLASSIC = "classic"
BIKE_EBIKE = "ebike"
BIKESHARE_STRESS = STRESS_TODAYS_TOP
BIKESHARE_CLASSIC_SPEED_KMH = 13.0
BIKESHARE_EBIKE_SPEED_KMH = 20.0


# The transit ride types (TRANSIT-ASSIST; Stephen, 2026-10-12: transit is "two new
# commuting ride types (modes)"). `core.transit` plans the trip: its best combination of
# bike legs, Metro and bus, scheduled. The answer's route line is the first ride leg, and
# that leg is planned on these presets, which are Default's own bike and Bikeshare's
# classic bike under other names, so the stress order, the hills and the pace are those
# ride types' (the implementation's choice, for the owner to confirm). An e-bike is the rider's
# choice on both (the owner, 2026-12-25): `bike` on Bikeshare + transit, Bikeshare's own e-bike
# (`BIKESHARE_BIKES`), and `assist` on Own bike + transit, the E-bike ride type's pace, hills
# start and graph.
# Rebalance Ride (REBALANCE-RIDE; Stephen, 2026-10-12: an Adventure ride type, named so as not
# to use the operator's programme name): a bikeshare plan that picks up at a crowded station
# near the start and returns to one that needs bikes near the destination (`core.bikeshare`,
# `rebalance=True`). Its ride leg is Bikeshare's, the same weights under another name: stress
# 80 with the stress-averse exposure, classic hills -60 at 13 km/h (8 mph), e-bike hills -20
# at 20 km/h (12 mph) on the e-bike graph (`BIKESHARE_BIKES`).
REBALANCE = "rebalance"
# The ride types planned as a bikeshare trip (`core.bikeshare.plan`).
BIKESHARE_PRESETS = frozenset({BIKESHARE, REBALANCE})

BIKE_TRANSIT = "bike-transit"
BIKESHARE_TRANSIT = "bikeshare-transit"
# Walk and Walk + 🚆🚌 (Stephen, 2026-11-02: "add a walk mode and a walk+transit mode"): planned
# by `core.transit` like the transit ride types (a start and an end, the trip in steps), on foot
# by Valhalla's pedestrian costing; no bike leg, so their presets below are Bikeshare + 🚶🚆🚌's,
# never used to ride.
WALK = "walk"
WALK_TRANSIT = "walk-transit"
ON_FOOT_PRESETS = frozenset({WALK, WALK_TRANSIT})
TRANSIT_PRESETS = frozenset({BIKE_TRANSIT, BIKESHARE_TRANSIT, WALK, WALK_TRANSIT})
# Run (Stephen, 2026-11-02: "would run use any different routing?", "Yes, make it in its own
# thread"): on foot, on Walk's map, planned by `core.run_plan` (its pace, hills, trails, waits,
# lit ways after dark and loops are there). Its preset below is Walk's, never used to ride, but
# for its hills slider's start (0, as Default's).
RUN = "run"


@dataclass(frozen=True)
class BikeProfile:
    hills: int
    speed_kmh: float
    assist: bool
    system_weight_kg: int


# Novice and Nervous (v0.7.0 plan; Stephen 2026-10-13: "instead of riding with children, I'll
# have a 'Novice and Nervous' mode. Basically, assume that each road is one LTS higher than
# typical and coordinate there. Give transit options to avoid these stressful roads (and the
# possibility of bikeshare too)."). It takes Riding with kids' place (FOLLOWUP-KIDS-PRESET,
# OWNER-DECISIONS 240 (B)): old links and saved settings that name "kids" open it
# (`PRESET_ALIASES`). The plan's defaults (the starred ones for Stephen to confirm):
#
# - Traffic: the top of the stress slider (STRESS_MAX), ranked as Trailmaxxing ranks
#   (`EXPOSURE_NOVICE`), with every road and junction read one level up (`Exposure.shift`):
#   real LTS 3 is held as LTS 4 is, real LTS 4 counts as Avoid. Costing and ranking only: no
#   new graph and no map rebuild. Real LTS 4, 4.5 and Avoid are priced as Avoid throughout
#   (Stephen 2026-12-11, "Only for LTS3, treat LTS4+ like Avoid for Novice": `EXPOSURE_NOVICE`).
# - No distance ceiling (Stephen 2026-12-11: "No cap. Unlike Trailmaxxing, this is intended
#   for people who can't accept busier stretches. If there's no other way, it should be
#   clearly flagged."). It was 1.4 times the router's own route (v0.7.0, "a means to get
#   somewhere"), and from 2026-12-10 1.5 times the most direct route too (the direct guard,
#   `routing._direct_guard`). Now the calm search goes as far round as its time allows, a
#   longer way round real LTS 3 still bought by the busy road it avoids (`refine.worth_it`), a
#   way round real LTS 4 and up always taken (`refine.avoid_removed`), the busy stretch left
#   flagged (`routing.novice_note`) and a long way round offered transit.
# - Pace and hills: an adult beginner, not a child: Hybrid's 11.2 mph (18 km/h), hills -60
#   (Cargo's gentle setting), living streets fully preferred (1.0).
# - Transit and bikeshare instead of a scary road: where the bike route still uses real LTS 3
#   or worse, or is past 1.5 times the most direct route, the answer says so (`core.api`, the
#   `novice` block) and the page offers Own bike + Transit and Bikeshare + Transit beside it,
#   their bike legs priced the same way (`RouteIn.novice_legs`).
# - No new buttons or settings. The route summary reads the real level.
NOVICE = "novice"
NOVICE_PLANNING_SPEED_KMH = 18.0
NOVICE_HILLS = -60
# Old names that open a ride type now named otherwise (links, saved settings, My Go).
PRESET_ALIASES = MappingProxyType({"kids": NOVICE})


def resolve_preset(name: str) -> str:
    """A ride type's current id: an old name (`PRESET_ALIASES`) as the ride it became."""
    return PRESET_ALIASES.get(name, name)


# Mountain Bike (docs/MTB-TOPO-PLAN.md, slice 6; OWNER-DECISIONS 90, 111, 148, 454: "Mountain
# Goat and Mountain Bike are separate modes"). A ride type that seeks trails, on its own graph
# (`Variant.MTB`: the off-road graph with rated singletrack open where nothing but its rating
# closes it). The defaults the owner approved on 2026-10-11 ("Those work for me."), with the
# rules that are not costing options in `routemaker.mtbmode` and `core.mtb`:
#
# - Hardest trail level 2 (blue, IMBA 2), a choice of 1-4 (`mtb_level`); unrated mountain-bike
#   trails count as level 2. Held on the router's routes (`core.mtb.settle`), not in the graph.
# - Strong trail seeking: a trail mile counts about half a road mile in the ranking of the
#   router's routes (`mtbmode.TRAIL_WEIGHT`); in the costing, `use_roads` 0 (stress 80, the
#   old top) prices roads well over paths, and a Mountain bike type takes every surface.
# - Connecting roads up to LTS 2, LTS 3 for gaps under 0.5 mi: stress 80 keeps LTS 3 and 4 dear
#   in the router, the stress-averse exposure never takes more LTS 4 than the router's own
#   route, and the ranking puts a route with longer LTS 3 runs or any LTS 4 below one without.
# - Hills at "fine with hills" (MTB_HILLS, halfway into the right half, as E-bike's start;
#   FOLLOWUP-HILLS-TOLERATE gives that half its meaning on every ride type but Mountain Goat).
# - Loop from a trailhead on by default (the front end's loop switch starts on).
# - About 6 mph (10 km/h) on singletrack for the time shown (`mtbmode.duration_s`).
MOUNTAIN_BIKE = "mountain-bike"
MTB_HILLS = 50

# Road Bike (the owner, 2026-11-02, replacing the "Avoid gravel" box: the box "is intended for
# road bikes that can't handle gravel or dirt"; "Add a road-bike map graph"; "Make it a
# separate mode that assumes a faster speed and also is less tolerant of turns"; "Road bikes
# would probably stay away from trails with lots of direction changes ... For instance Sligo
# Creek Trail"). The implementation's defaults, stated here so they can be argued with:
#
# - Its own graph (`Variant.PAVED`): gravel, fine gravel and compacted priced as gravel, which a
#   road bicycle at `ROAD_BIKE_SURFACES` prices at about seventeen times a paved path, and a
#   winding trail priced as an LTS 3 street (`routemaker.winding`). At the weekend ride time,
#   that graph's weekend twin (`Variant.PAVED_WEEKEND`), where Beach Drive, Sligo Creek
#   Parkway, Little Falls Parkway and the other roads closed to cars for the weekend are
#   off-road paths. The owner, 2026-11-08: "Road bikes absolutely use those parkways on the
#   weekends. It's probably their most common destination."; "New weekend graph".
# - `avoid_bad_surfaces` 0.9, as the Avoid gravel box had it (OWNER-DECISIONS 91, 92, 111): steep
#   without making a surface impassable, so a ride that starts or ends on gravel is still planned.
#   With "Keep to roads" on, Road Bike rides the no-trail graph, where gravel is packed gravel
#   (about three times a paved road): there is no road-bike twin of that graph.
# - Valhalla's Road bicycle at its own pace, 15.5 mph (25 km/h), where Default's hybrid rides
#   11.2 mph; the rider's own speed (`rider_speed`) still wins.
# - Fewer turns: Group Ride's maneuver penalty (`HIGH_MANEUVER_PENALTY_S`). It had
#   Group Ride's higher gate cost too ("a road bike slows hard for a gate or bollard") until the
#   owner's 2026-11-08 ruling that only Tandem and Cargo pay a large one (`GATE_COST_S`).
# - Traffic and hills: stress 40, "Balanced" (Group Ride's start), and Default's
#   hills; living streets as Fast (`FAST_LIVING_STREETS`): a shared street is slow for a road
#   bike.
ROAD_BIKE = "road-bike"
ROAD_BIKE_STRESS = 40
ROAD_BIKE_SURFACES = 0.9

# Tandem (the owner, 2026-11-08: "Build a tandem ride type"; of the large gate penalty, it "was
# intended just for Tandem, and possibly cargo too"). A bicycle built for two: a long wheelbase
# that turns wide and cannot thread a narrow gap, two riders' power on the flat but twice the
# weight up a climb, and a stop that both riders must restart from together. Costing only, on
# the standard graph (and its weekend twin): no new graph, no map rebuild and no new control.
# The implementation's defaults, stated here so they can be argued with:
#
# - Cycle barriers, narrow bollards and gates, kissing gates, stiles and turnstiles: Cargo's
#   charge (`CARGO_GATE_COST_S` plus `CARGO_GATE_PENALTY_S`, fifteen minutes of cost, 30 s of
#   it time), so a tandem route keeps out of them unless there is no other way. A plain gate a
#   bicycle passes freely, at least 1.5 m wide or with no width given, is no gate in the graph
#   after the next rebuild (`wide_open_gate`, hunt 4 R4-2; the owner, 2026-11-09, "Yes.
#   Tandems regularly use that trail.", and on the card "Can plain wide trail gates cost
#   nothing for every ride type?", "Free for everyone"), so no ride type pays there. Steps are
#   priced out for every bicycle already.
# - Turns: Group Ride's and Road Bike's maneuver penalty (`HIGH_MANEUVER_PENALTY_S`): a long
#   bike swings wide at every corner, so fewer of them.
# - Hills toward avoid (`TANDEM_HILLS`, -40): a tandem is quick on the flat and slow up a climb.
#   Its system weight (`routemaker.effort.TANDEM_MASS_KG`, two riders and the bike) makes every
#   climb dearer in the effort model too; a weight the rider set still wins.
# - Descents: braking starts to cost past 5% (`BRAKE_GRADES`), as a group's: twice the weight
#   on one set of brakes heats them on a long steep descent.
# - Surfaces: Cargo's 0.6, a long heavy bike on loose gravel is hard to steer.
# - Pace: 13 mph (21 km/h) on the flat, faster than Default's 11.2 mph (two riders, one bike's
#   drag); the rider's own speed (`rider_speed`) still wins.
# - Waits: a junction stop weighs twice its time in the ranking (`WAIT_WEIGHTS`), less than
#   Road Bike's 3x: both riders unclip, wait and restart in step. The time shown is the real wait.
# - Traffic: Cargo with passengers' start (80) and the not-in-control exposure weights: the
#   stoker does not steer, and a rider who is not in control of the ride is stress-averse
#   (OWNER-DECISIONS 221 and 241: "even adults wouldn't enjoy more stressful roads if they
#   aren't in control of the ride"; PLAN, FOLLOWUP-TANDEM).
#
# Not built here: the stoker's reading layout and share option (OWNER-DECISIONS 319-321), and
# 345's finer split, where a tandem slows for a cycle barrier or bollard and is kept only from
# stiles, turnstiles, kissing gates and gaps under 1.0 m. The graph makes all of those one kind
# of gate (`remap_node`), so costing cannot tell them apart; the owner's 2026-11-08 ruling puts
# the large charge on all of them for Tandem until a rebuild can split them. Plain wide gates are
# split off already (above), for every ride type (the owner's card of 2026-11-09, "Free for
# everyone").
TANDEM = "tandem"
# The long bikes (the r7 panel's Cargo finding 3; Stephen, 2026-12-11): about 2.5 m long, so
# no median refuge holds one. They take no refuge credit at a crossing no signal holds
# (`routemaker.intersections.refuge_factor`). Cargo Bike with cargo or with passengers.
LONG_BIKE_PRESETS = frozenset({"cargo", TANDEM})


def long_bike(preset_name: str | None) -> bool:
    """Whether the ride type is a long bike (LONG_BIKE_PRESETS)."""
    return preset_name in LONG_BIKE_PRESETS


TANDEM_STRESS = CARGO_CARRYING_STRESS[CARRYING_PEOPLE]
TANDEM_HILLS = -40
TANDEM_PLANNING_SPEED_KMH = 21.0
TANDEM_WAIT_WEIGHT = 2.0

# The ride types a ticked "Avoid gravel" box (retired with Road Bike's arrival) plans as Road
# Bike: a rider's own bike, carrying nothing (`core.api.RouteIn`). Cargo, E-bike, a group, a
# share bike, a transit trip and Mountain Bike keep their own ride and lose the box. So do
# Novice and Nervous and Trailmaxxing: as Road Bike they would lose their calm start (Road
# Bike's is "Balanced"), Novice's protections and its pace, which a rider who ticked the box
# on them never asked to give up.
AVOID_GRAVEL_BECOMES = frozenset({"default", "fast", "gravel", "mountain-goat"})
# What a second spent stopped at a junction (a signal, a stop sign, a wait for a gap:
# `routemaker.junction_delay`) costs when routes are ranked, against a second of riding.
# Road Bike's is 3 (the owner, 2026-11-02: "For the road cycling version, make non-cycling
# time, such as waiting at lights carry an additional penalty (3x)"): a road rider loses
# their pace at every stop. The time shown stays the real wait; every other ride type, 1.
# Run's is 3 too (2026-11-02): a runner stopped at a light loses their pace as a road rider does
# (`core.run_plan.weigh`, its signalled crossings).
# Tandem's is 2 (2026-11-08, "Tandem" above): both riders restart in step.
# The pleasure and training ride types weigh theirs twice (the owner, 2026-11-20: "Especially
# for pleasure and training rides, being able to spend that time riding and not waiting at a
# light is what matters", then "Add that in"): Trailmaxxing, Gravel, Mountain Goat and Mountain
# Bike. The 2 is our default, not measured (Tandem's, for a rider who would rather keep moving).
# Not Fast (the owner, the same day: "Fast is get there as soon as possible, so it should keep
# as close to real time as possible, with some reduction for LTS 4+"): its waits count as the
# real seconds they are.
PLEASURE_WAIT_WEIGHT = 2.0
PLEASURE_WAIT_RIDES = frozenset({"trailmaxxing", "gravel", "mountain-goat", MOUNTAIN_BIKE})
# Group Ride's is 2 (2026-11-20: a red light splits the group, which then waits to regroup)
# and Cargo Bike's 2, as Tandem's (a heavy bike restarts slowly). Proposed by us and agreed by
# the owner the same day ("look good"); our defaults, not measured.
GROUP_RIDE_WAIT_WEIGHT = 2.0
CARGO_WAIT_WEIGHT = TANDEM_WAIT_WEIGHT
WAIT_WEIGHTS = MappingProxyType(
    {
        ROAD_BIKE: 3.0,
        RUN: 3.0,
        TANDEM: TANDEM_WAIT_WEIGHT,
        "group-ride": GROUP_RIDE_WAIT_WEIGHT,
        "cargo": CARGO_WAIT_WEIGHT,
        **{name: PLEASURE_WAIT_WEIGHT for name in PLEASURE_WAIT_RIDES},
    }
)
# The most a caller may raise a ride's wait weight to (`routing.Dials.wait_weight`, the API's
# and the connector's `wait_weight`; the owner, 2026-11-20: "let the MCP server increase those
# penalties more"). 5 is `junction_delay.MAX_STACKED_WEIGHT`, the most any wait counts in the
# ranking: past it a red light's price stops growing.
MAX_WAIT_WEIGHT = 5.0


# What the time a turn loses to braking and speeding up again, and a sharp turn's or U-turn's
# extra price, weigh when routes are ranked (`refine.turn_m`): the rider's "Sharp turns" (the
# owner, 2026-11-20: "I find sharp turns pretty fun, but I hate standing at lights", so apart
# from the wait weight). Road Bike's is 3 (the owner, the same day: "Road bikes that go at 20
# miles an hour really don't like them"); Tandem's 2, as its waits (both riders slow and
# restart in step) and Cargo Bike's 2 (2026-11-20: long and heavy, it swings wide and is slow
# back to speed); every other ride type 1. A rider may set any weight from 0 (sharp turns
# cost no more than any other turn) to MAX_SHARP_TURN_WEIGHT, below the ride type's own too.
# Our defaults, not measured.
SHARP_TURN_WEIGHTS = MappingProxyType({ROAD_BIKE: 3.0, TANDEM: 2.0, "cargo": 2.0})
MAX_SHARP_TURN_WEIGHT = 5.0


def sharp_turn_weight_for(name: str, asked: float | None = None) -> float:
    """How much a ride's sharp turns weigh in the ranking (`SHARP_TURN_WEIGHTS`), or the
    rider's `asked`, held between 0 and MAX_SHARP_TURN_WEIGHT."""
    if asked is None:
        return SHARP_TURN_WEIGHTS.get(name, 1.0)
    return max(0.0, min(float(asked), MAX_SHARP_TURN_WEIGHT))


def wait_weight_for(name: str, asked: float | None = None) -> float:
    """How much a ride type's junction waits weigh in the ranking (`WAIT_WEIGHTS`), or
    `asked` where a caller asks for more, never past MAX_WAIT_WEIGHT. An ask below the ride
    type's own weight is ignored: it raises the price of waiting, never lowers it."""
    own = WAIT_WEIGHTS.get(name, 1.0)
    if asked is None:
        return own
    return max(own, min(float(asked), MAX_WAIT_WEIGHT))


# The ride types whose beg-button crossings rank at Road Bike's ten minutes
# (`junction_delay.ROAD_BIKE_BUTTON_S`, held below two-thirds of the stop sign across the same
# road), named here rather than read from a wait weight above 1. Road Bike (the owner,
# 2026-11-08: "Call that 10 minutes on a road bike in pain level") and Run, which shares its
# weight; Tandem by the owner's decision (round 3, 2026-11-08: "That should be at the 10x. It's
# really obnoxious to try to navigate to a button on a tandem."). Any other ride type, Cargo
# included, ranks a button by the usual stacked rule at its own weight. Switched off with every
# other button price since 2026-11-10 (`junction_delay.BUTTONS_PRICED`): kept for that rule.
ROAD_BIKE_BUTTON_RIDES = frozenset({ROAD_BIKE, RUN, TANDEM})


# Fast, "as direct as possible" (the owner, 2026-11-20: "Make fast faster", and, earlier the
# same day, "as close to real time as possible, with some reduction for LTS 4+"). A Fast ride
# left at its own traffic position is planned again at the most direct end of the slider
# (STRESS_MIN), and that route is taken where the time it saves door to door (riding and
# waiting) is worth the LTS 4 and Avoid it adds (`fast_direct_reading`). The position halfway
# between is weighed the same way where the most direct route loses, and where it wins only
# by paying for busy road; of two that win, the one that saves more past what it asks is
# taken (`routing._fast_direct`).
#
# Until 2026-12-10 the quarter mile was a flat cap, whatever the time saved. Measured on 16
# trips (2026-11-20, docs/stress/routing-costs.md), mostly in the cities, that kept 14.8 of
# the 20.7 minutes saved with LTS 4 flat; in the suburbs, where the direct road is LTS 4 for
# miles, it never fired (the route-fitness review of 2026-12-10: Glenmont to Olney 73 minutes
# against the direct route's 51, Wheaton to Rockville 61 against 46), which is "no LTS 4
# added", not the owner's "some reduction for LTS 4+". The first trade (the same day) priced
# every busy mile at a flat four minutes, and took Wheaton to Rockville at 56% LTS 4 and 4.5
# with 2.8 unbroken miles of it for a 20 second margin: mostly arterial, which is not "some
# reduction" either (the residual review, lens A finding 1).
#
# So a busy metre counts by its level, and a busy mile costs more the longer its unbroken run:
# - LTS 4 counts 1, Avoid FAST_DIRECT_AVOID_WEIGHT (1.5: the ranking's own 2 to 3,
#   EXPOSURE_STANDARD, an existing default) and LTS 4.5 halfway (1.25).
# - In one unbroken run of LTS 4 and up, the first weighted mile asks four minutes, the second
#   six, each mile past it eight (FAST_DIRECT_RUN_S_PER_MILE). Our defaults, unmeasured. At
#   Fast's 11.2 mph a mile takes 5.4 minutes, so the first busy mile is ridden where it stands
#   in for about 1.75 quiet miles, a third mile in a row for about 2.5: still under the 3.4 to
#   3.9 quiet miles the router's own cost charges an LTS 4 mile at Fast's position.
# - The first quarter mile's worth (FAST_DIRECT_LTS4_M at the first mile's rate, a minute) is
#   free, and the route must save FAST_DIRECT_SAVES_S besides. Our defaults, unmeasured.
# - It never adds more than FAST_DIRECT_LTS4_M of Avoid road, whatever it saves (the flat
#   cap, kept for Avoid; our default).
# - A sidewalk rated LTS 4 and up, in a run of sidewalk longer than a connector
#   (`sidewalks.CONNECTOR_M`), counts at the Avoid weight in the run price: Fast's own ranking
#   counts it so (EXPOSURE_OFF_SIDEWALKS; the owner, 2026-12-10: "Fast and group rides skip
#   them", "Make sure not to skip connectors"). Until then it counted as LTS 4, and 5,046
#   of the 12,184 m of LTS 4 on ten Fast trips was sidewalk (the all-types review of
#   2026-12-10, lens A finding 2). One rated below LTS 4 (a rater's side path) is not busy.
#   It is not in the flat cap (`road_avoid_added_m`): the cap is for road rated Avoid, and the
#   run price already charges this sidewalk by the minute at the Avoid weight. The R7 panel
#   of 2026-12-11, Fast finding 1: Bethesda to Poolesville rode 64 minutes longer than a
#   candidate that saved 3,815 s against the 1,428 s asked, refused by the cap for 666 m of
#   sidewalk the rider would use (a penalty, not a veto: "Let's avoid hard and fast rules").
# - A candidate that is taken with more than FAST_DIRECT_LTS4_M of such sidewalk is planned
#   once more with that sidewalk left out (`fast_direct_off_sidewalk_worth`,
#   `routing._fast_off_sidewalk`), each position that is taken once: a Fast rider would be on
#   the road beside it, which the run price charges as LTS 4, and the one with the larger
#   margin is answered. The R5 panel, Fast finding 1 (Anacostia to Dupont leaves 538 m of
#   sidewalk so); until the R7 fix the ask was once a plan, so the halfway position never
#   had one. The answer says which test refused each candidate (`refused`, `avoid_added_m`,
#   `road_avoid_added_m`).
FAST = "fast"
FAST_DIRECT_SAVES_S = 60.0
FAST_DIRECT_LTS4_M = 402.336
FAST_DIRECT_RUN_S_PER_MILE = (240.0, 360.0, 480.0)
FAST_DIRECT_AVOID_WEIGHT = EXPOSURE_STANDARD.avoid / EXPOSURE_STANDARD.lts4
FAST_DIRECT_HALF_WEIGHT = (1.0 + FAST_DIRECT_AVOID_WEIGHT) / 2
METRES_PER_MILE = 1609.344


# Snow by tire (the round-7 panel of 2026-12-11, C: five of five Road Bike winter plans kept or
# added trail, 17.8 km of it Georgetown to Great Falls, because the snow price was one price
# for every tire and any LTS 3 street was "busier" than the snowed trail it would replace).
# - SNOW_SCALE: what a ride type's snow price (`ice_spots.SNOW_S_PER_M`) is multiplied by. The
#   narrow-tire types (Road Bike, Fast, Group Ride: 25 to 32 mm slicks) pay
#   SNOW_SCALE_ROAD_TIRES, twice the price (our default, unmeasured); Mountain Bike pays none
#   (the owner, 2026-12-10: "there are people who ride fat bikes on snow"); every other type 1.
# - SNOW_PATH_EXPOSURE: what a metre of off-street trail or side path under snow counts as in
#   the search's Traffic-wins guards on those same types, in LTS 3 metres: 1, the LTS 3 weight
#   (our default, unmeasured), so a plowed LTS 3 street is no busier than the unplowed trail
#   beside it and only LTS 4, Avoid or a worse junction still refuses the way round. 0 on the
#   calm types, whose snow still moves a route only onto streets about as calm
#   (`refine.snow_waived_m`). A price in a guard, never a closure.
SNOW_ROAD_TIRES = frozenset({"road-bike", "fast", "group-ride"})
SNOW_SCALE_ROAD_TIRES = 2.0
SNOW_PATH_EXPOSURE_ROAD_TIRES = EXPOSURE_STANDARD.lts3


def snow_scale(preset_name: str) -> float:
    """What the ride type's snow price is multiplied by (SNOW_SCALE above): 0 on Mountain
    Bike, SNOW_SCALE_ROAD_TIRES on the narrow-tire types, else 1."""
    if preset_name == MOUNTAIN_BIKE:
        return 0.0
    return SNOW_SCALE_ROAD_TIRES if preset_name in SNOW_ROAD_TIRES else 1.0


def snow_path_exposure(preset_name: str) -> float:
    """What a metre of trail or side path under snow counts as in the Traffic-wins guards,
    LTS 3 metres (SNOW_PATH_EXPOSURE above): 0 but on the narrow-tire types."""
    return SNOW_PATH_EXPOSURE_ROAD_TIRES if preset_name in SNOW_ROAD_TIRES else 0.0


def _sidewalk_run_m(spans: list[dict]) -> list[float]:
    """For each of a plan's answer's `stress_spans`, the length of the whole unbroken run of
    sidewalk it is in, whatever the levels along it (0 for a span not on a sidewalk): the one
    run definition `_busy_runs` and `fast_sidewalk_spans` both read."""
    lengths = [float(span["to_m"]) - float(span["from_m"]) for span in spans]
    run_m = [0.0] * len(spans)
    start = 0
    for at in range(len(spans) + 1):
        if at == len(spans) or not spans[at].get("sidewalk"):
            run_m[start:at] = [sum(lengths[start:at])] * (at - start)
            start = at + 1
    return run_m


def _busy_runs(body: dict) -> tuple[list[float], float, float]:
    """A plan's answer's unbroken runs of LTS 4 and up, each in weighted metres, its metres of
    Avoid, a sidewalk rated LTS 4 and up in a run longer than a connector among them, and how
    many of those Avoid metres are such sidewalk. Read from its `stress_spans`; where it has
    none, from `stress_m`, each level as one run."""
    spans = body.get("stress_spans")
    if spans is None:
        stress = body.get("stress_m") or {}
        lts4_m, avoid_m = float(stress.get("4") or 0.0), float(stress.get("5") or 0.0)
        return [lts4_m, FAST_DIRECT_AVOID_WEIGHT * avoid_m], avoid_m, 0.0
    lengths = [float(span["to_m"]) - float(span["from_m"]) for span in spans]
    sidewalk_run_m = _sidewalk_run_m(spans)
    runs: list[float] = []
    avoid_m = run_m = walked_m = 0.0
    for span, length, sidewalk_m in zip(spans, lengths, sidewalk_run_m, strict=True):
        tier = span.get("tier") or 0
        if tier < 4:
            runs.append(run_m)
            run_m = 0.0
        elif tier >= 5 or sidewalk_m > sidewalks.CONNECTOR_M:
            avoid_m += length
            walked_m += length if tier < 5 else 0.0
            run_m += FAST_DIRECT_AVOID_WEIGHT * length
        else:
            run_m += (FAST_DIRECT_HALF_WEIGHT if span.get("half") else 1.0) * length
    runs.append(run_m)
    return runs, avoid_m, walked_m


def fast_sidewalk_spans(body: dict) -> list[tuple[float, float]]:
    """The (from_m, to_m) of each stretch of a plan's answer that `_busy_runs` counts as Avoid
    for being sidewalk: rated LTS 4 (not Avoid itself), in a run of sidewalk longer than a
    connector. For `routing._fast_direct`'s ask off them."""
    spans = body.get("stress_spans") or []
    return [
        (float(span["from_m"]), float(span["to_m"]))
        for span, run_m in zip(spans, _sidewalk_run_m(spans), strict=True)
        if run_m > sidewalks.CONNECTOR_M and 4 <= (span.get("tier") or 0) < 5
    ]


def _busy_run_s(weighted_m: float) -> float:
    """The seconds one unbroken busy run asks: FAST_DIRECT_RUN_S_PER_MILE, mile by mile, the
    last rate for every mile past the listed ones."""
    miles, asked = weighted_m / METRES_PER_MILE, 0.0
    for at, rate in enumerate(FAST_DIRECT_RUN_S_PER_MILE):
        last = at == len(FAST_DIRECT_RUN_S_PER_MILE) - 1
        asked += rate * max(0.0, miles - at if last else min(1.0, miles - at))
    return asked


def _crossing_s(body: dict) -> float:
    """The price of a plan's answer's crossings along a side path (`sidepath_crossings`,
    `routemaker.sidepath_crossings`), seconds of quiet riding; 0 where it has none."""
    return float((body.get("sidepath_crossings") or {}).get("price_s") or 0.0)


def fast_direct_reading(
    direct: dict, own: dict, ice_added_s: float = 0.0, steep_added_m: float = 0.0
) -> dict:
    """How a more direct Fast route (`direct`, a plan's answer) weighs against the ride's own:
    the seconds it saves, the weighted busy metres it adds, the seconds that asks, and whether
    it wins (the rule above). The seconds saved count the price of the crossings along a side
    path each leaves (`_crossing_s`; the owner, 2026-12-11: "Fix those crossings"), as Fast's
    own ranking does (`core.refine.Analysis.score`): a route on the road beside a side path
    saves its driveways and side streets as well as its waits. `crossings_s` says how much.

    On a plan for ice (the residual panel of 2026-12-11, r5 Fast 3: Tenleytown to Georgetown
    with ice took the dry route back, 271 m of LTS 4 and an 8% descent the ice plan had
    left): `ice_added_s`, the plan's one ice price the direct route pays over the ride's own
    (`routing._answer_ice`), comes off the seconds it saves. That price counts every steep
    descent by its grade and the plan's level (`ice_spots.descent_s_per_m`, doubled at
    "expected"), so a direct route's very steep descent is paid for there and refuses
    nothing by itself (round 8; the r7 panel of 2026-12-11, Fast 5: as a veto, 150 m at 8%
    refused a route that saved 13 of 34 minutes at "likely"). `steep_added_m`, the metres
    of very steep descent it rides more than the ride's own, is on the reading so the
    answer says what the ice price was charged for.

    `refused` says which test refused it: "time" (it does not save enough), "ice" (it would
    have, but for its ice price, its descents in it) or "avoid_cap" (the quarter mile of
    Avoid road, `road_avoid_added_m`: sidewalk rated LTS 4 that the run price counts at the
    Avoid weight is not in the cap, the R7 panel's Fast finding 1); None where it wins."""
    direct_runs, direct_avoid_m, direct_walked_m = _busy_runs(direct)
    own_runs, own_avoid_m, own_walked_m = _busy_runs(own)
    crossings_s = _crossing_s(own) - _crossing_s(direct)
    dry_saved_s = float(own["duration_s"]) - float(direct["duration_s"]) + crossings_s
    saved_s = dry_saved_s - ice_added_s
    free_s = FAST_DIRECT_RUN_S_PER_MILE[0] * FAST_DIRECT_LTS4_M / METRES_PER_MILE
    asked_s = sum(map(_busy_run_s, direct_runs)) - sum(map(_busy_run_s, own_runs))
    needed_s = FAST_DIRECT_SAVES_S + max(0.0, asked_s - free_s)
    avoid_added_m = direct_avoid_m - own_avoid_m
    sidewalk_added_m = direct_walked_m - own_walked_m
    # What the flat cap reads: Avoid road alone, each route's sidewalk counted as Avoid left
    # out of its own side (the run price above has charged it).
    road_avoid_added_m = avoid_added_m - sidewalk_added_m
    refused = None
    if saved_s < needed_s:
        refused = "ice" if ice_added_s > 0.0 and dry_saved_s >= needed_s else "time"
    elif road_avoid_added_m > FAST_DIRECT_LTS4_M:
        refused = "avoid_cap"
    return {
        "saved_s": round(saved_s, 1),
        "crossings_s": round(crossings_s, 1),
        "added_busy_m": round(sum(direct_runs) - sum(own_runs), 1),
        "needed_s": round(needed_s, 1),
        "wins": refused is None,
        # The Avoid metres added at the run price's Avoid weight, how much of that is sidewalk
        # rated LTS 4 (`fast_sidewalk_spans`), and the rest, Avoid road, which is what the
        # quarter-mile cap reads (FAST_DIRECT_LTS4_M): so an answer says which test refused a
        # candidate and by what figure (the R5 panel, Fast finding 1: Bethesda to Poolesville
        # read "saved > needed, wins false" with nothing to say why).
        "avoid_added_m": round(avoid_added_m, 1),
        "sidewalk_avoid_added_m": round(sidewalk_added_m, 1),
        "road_avoid_added_m": round(road_avoid_added_m, 1),
        "avoid_cap_m": round(FAST_DIRECT_LTS4_M, 1),
        "refused": refused,
        "ice_added_s": round(ice_added_s, 1),
        # Informative since round 8: the descent is in `ice_added_s`, and refuses nothing.
        "steeper_on_ice": steep_added_m > 0.0,
        "steep_added_m": round(steep_added_m, 1),
    }


def fast_direct_off_sidewalk_worth(read: dict) -> bool:
    """Whether a candidate `fast_direct_reading` took is worth asking once more off the
    sidewalk it brought (`routing._fast_direct`): it wins, and it added more than the quarter
    mile (FAST_DIRECT_LTS4_M, the one existing line; no new number) of sidewalk rated LTS 4
    that the run price counts at the Avoid weight. The same route on the road beside that
    sidewalk pays the LTS 4 weight, so it can win by more; the larger margin is answered."""
    return bool(read["wins"]) and read["sidewalk_avoid_added_m"] > FAST_DIRECT_LTS4_M


def fast_direct_wins(
    direct: dict, own: dict, ice_added_s: float = 0.0, steep_added_m: float = 0.0
) -> bool:
    """Whether a more direct Fast route replaces the ride's own (`fast_direct_reading`)."""
    return fast_direct_reading(direct, own, ice_added_s, steep_added_m)["wins"]


def time_first(name: str) -> bool:
    """Whether a ride type is "as close to real time as possible" (the owner, 2026-11-20, of
    Fast): a way round a red junction is kept only where it adds little door-to-door time
    (`refine.crossing_round_refused`)."""
    return name == FAST


def road_bike_buttons_for(name: str) -> bool:
    """Whether a ride type ranks beg buttons at Road Bike's price (`ROAD_BIKE_BUTTON_RIDES`)."""
    return name in ROAD_BIKE_BUTTON_RIDES


BIKESHARE_BIKES = MappingProxyType(
    {
        BIKE_CLASSIC: BikeProfile(
            hills=-60, speed_kmh=BIKESHARE_CLASSIC_SPEED_KMH, assist=False, system_weight_kg=100
        ),
        BIKE_EBIKE: BikeProfile(
            hills=-20, speed_kmh=BIKESHARE_EBIKE_SPEED_KMH, assist=True, system_weight_kg=108
        ),
    }
)


def _preset(
    name: str,
    variant: Variant,
    stress: int,
    hills: int,
    hills_seek: bool = True,
    hills_tolerate: bool = True,
    carrying: dict[str, int] | None = None,
    stress_max: int = 100,
    assist_speed_kmh: float | None = None,
    long_calm: bool = False,
    exposure: Exposure = EXPOSURE_STANDARD,
    carrying_exposure: dict[str, Exposure] | None = None,
    ceiling_ratio: float | None = DEFAULT_CEILING_RATIO,
    **options: Any,
) -> Preset:
    return Preset(
        name=name,
        variant=variant.value,
        costing_options=MappingProxyType(
            {
                **options,
                "use_roads": use_roads_for(stress),
                "use_hills": use_hills_for(hills),
                "alley_penalty": AVOID_ENTRY_PENALTY_S,
                # Valhalla's own 450 s at a gate or bollard flagged private, stated so no
                # preset leaves it to the release's default. The transform clears the flag
                # where a bicycle passes the barrier (`remap_node`), so what pays it is a
                # barrier private to a bicycle too.
                "private_access_penalty": VALHALLA_PRIVATE_ACCESS_PENALTY_S,
                **_NO_STATE_CROSSING_PENALTY,
            }
        ),
        stress=stress,
        hills=hills,
        hills_seek=hills_seek,
        hills_tolerate=hills_tolerate,
        carrying=MappingProxyType(carrying) if carrying else None,
        stress_max=stress_max,
        assist_speed_kmh=assist_speed_kmh,
        brake_grade=BRAKE_GRADES[name],
        long_calm=long_calm,
        exposure=exposure,
        carrying_exposure=MappingProxyType(carrying_exposure) if carrying_exposure else None,
        ceiling_ratio=ceiling_ratio,
    )


PRESETS: MappingProxyType = MappingProxyType(
    {
        preset.name: preset
        for preset in (
            _preset(
                "default",
                Variant.STANDARD,
                stress=DEFAULT_STRESS,
                hills=DEFAULT_HILLS,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
            ),
            _preset(
                "trailmaxxing",
                Variant.STANDARD,
                # "Lowest stress ride, directness secondary": use_roads near
                # zero, living streets on, low surface avoidance, Cross. The
                # owner, 2026-09-27, dropping Beginner and Recovery: Trailmaxxing
                # is the stress slider at its maximum; and 2026-10-02 (item 194,
                # after 187's "Trailmaxxing is about relaxation, not
                # commuting"), the new maximum, STRESS_MAX, where the calm
                # detour search runs at CALM_RATE_MAX. Hills stay the rider's.
                stress=STRESS_MAX,
                hills=0,
                # Items 256, 257 and 271: the least stressful route towards the
                # rider's target distance, however long the trip; no bonus for trail.
                long_calm=True,
                # Item 250: LTS 4 eight times LTS 3, Avoid sixteen, and never more
                # LTS 4 than the router's own route for a little more trail; item
                # 240 (A): LTS 2 a quarter of LTS 3.
                exposure=EXPOSURE_NOT_IN_CONTROL,
                bicycle_type="Cross",
                avoid_bad_surfaces=LOW_SURFACE_AVOIDANCE,
                # "Living streets on": its use_roads of 0 already prices one lowest; above
                # 0.5 this dial adds nothing in bicycle costing (`_LIVING_STREETS`), so it
                # sends the same 0.5 as Default (its 1.0 read as a preference that did not
                # exist: review 2026-12-02, R12).
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
            ),
            _preset(
                "group-ride",
                Variant.STANDARD,
                # Where the table puts it: mid use_roads and mid use_hills
                # (50 of the old scale; 40 is within two points of that).
                stress=40,
                hills=-50,
                exposure=EXPOSURE_OFF_SIDEWALKS,
                bicycle_type="Cross",
                avoid_bad_surfaces=_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=HIGH_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
            ),
            _preset(
                "mass-ride",
                Variant.NO_TRAIL,
                # use_roads at max: the direct end of the stress slider.
                stress=0,
                # "Near zero" rather than zero (PLAN's Mass Ride row), and
                # Mass Ride's grade limit is the layer 4 cap, not this dial.
                hills=-95,
                hills_seek=False,
                stress_max=0,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=HIGH_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
                cycling_speed=MASS_RIDE_PLANNING_SPEED_KMH,
            ),
            _preset(
                "mountain-goat",
                Variant.STANDARD,
                # "The hills dial at seek with everything else permissive":
                # the hills slider starts at its top, which is today's climb
                # search among the router's alternatives (core.routing), not
                # the via-point search the table's L4 describes.
                stress=40,
                hills=HILLS_MAX,
                # The one ride type whose right half still seeks climbs (242).
                hills_tolerate=False,
                bicycle_type="Cross",
                avoid_bad_surfaces=LOW_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
            ),
            _preset(
                "gravel",
                Variant.STANDARD,
                # "L2: Cross or Mountain, avoid_bad_surfaces zero". Unpaved-share
                # ranking is layer 4 and not built.
                # Starts where Default does (2026-11-20): 40, the early table's figure,
                # started a pleasure ride more traffic tolerant than Default. Proposed by
                # us, agreed by the owner ("look good"); our default, not measured.
                stress=DEFAULT_STRESS,
                hills=0,
                bicycle_type="Cross",
                avoid_bad_surfaces=0.0,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
            ),
            _preset(
                "fast",
                Variant.STANDARD,
                # "Few stops, few turns, smooth pavement | L2: high use_roads,
                # high maneuver_penalty, high surface avoidance" - high, and
                # still below the 1.0 at which the surface exclusion arms. (The high
                # maneuver penalty was removed on 2026-11-20, below.)
                # The old 10 was `use_roads` 0.90. On the slider's steps of
                # five, 10 gives 0.871 and 5 gives 0.936: 10 is the nearer
                # (review r1; 8 would give 0.897 but is not a step), and plans
                # a little less directly than before.
                stress=10,
                # A strong rider: LT1 at about 11% (`routemaker.hill_cost.lt1_grade_for`;
                # the owner, 2026-10-23: "More for fast, less for cargo").
                hills=FAST_HILLS,
                exposure=EXPOSURE_OFF_SIDEWALKS,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=HIGH_SURFACE_AVOIDANCE,
                use_living_streets=FAST_LIVING_STREETS,
                # Not the high turn charge any more (the owner, 2026-11-20: Fast "should keep
                # as close to real time as possible"): a turn's real cost, its braking time,
                # is priced by `refine.weigh_turns`, so Fast pays the every-setting turn charge
                # (CALM_MANEUVER_PENALTY_S) like Default.
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
            ),
            _preset(
                "cargo",
                Variant.STANDARD,
                stress=CARGO_CARRYING_STRESS[CARRYING_CARGO],
                hills=CARGO_HILLS,
                carrying=CARGO_CARRYING_STRESS,
                # Items 250 and 240 (A) for Cargo with passengers; carrying cargo
                # keeps 1, 2, 3 and LTS 2 at its tiebreak share (LTS2_TIEBREAK).
                carrying_exposure={CARRYING_PEOPLE: EXPOSURE_NOT_IN_CONTROL},
                assist_speed_kmh=CARGO_ASSIST_PLANNING_SPEED_KMH,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=CARGO_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=CARGO_GATE_COST_S,
                gate_penalty=CARGO_GATE_PENALTY_S,
                cycling_speed=CARGO_PLANNING_SPEED_KMH,
            ),
            _preset(
                "ebike",
                Variant.EBIKE,
                # "Grade matters less, path legality matters more | L1: e-bike
                # variant". The variant bars the ways tagged
                # electric_bicycle=no; nothing here asserts any legality.
                # Hills: toward "fine with hills" (EBIKE_HILLS, 242), where PLAN's
                # table had "mid use_hills".
                stress=DEFAULT_STRESS,
                hills=EBIKE_HILLS,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
                cycling_speed=EBIKE_PLANNING_SPEED_KMH,
            ),
            _preset(
                BIKESHARE,
                Variant.STANDARD,
                stress=BIKESHARE_STRESS,
                hills=BIKESHARE_BIKES[BIKE_CLASSIC].hills,
                exposure=EXPOSURE_STRESS_AVERSE,
                # The e-bike takes the e-bike graph and its own pace with `assist`.
                assist_speed_kmh=BIKESHARE_EBIKE_SPEED_KMH,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=CARGO_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
                cycling_speed=BIKESHARE_CLASSIC_SPEED_KMH,
            ),
            _preset(
                REBALANCE,
                Variant.STANDARD,
                # Bikeshare's own ride leg (above): the bikes and the riders are the same.
                stress=BIKESHARE_STRESS,
                hills=BIKESHARE_BIKES[BIKE_CLASSIC].hills,
                exposure=EXPOSURE_STRESS_AVERSE,
                assist_speed_kmh=BIKESHARE_EBIKE_SPEED_KMH,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=CARGO_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
                cycling_speed=BIKESHARE_CLASSIC_SPEED_KMH,
            ),
            _preset(
                BIKE_TRANSIT,
                Variant.STANDARD,
                # Default's own bike (above): the ride to the station or the bus stop.
                stress=DEFAULT_STRESS,
                hills=DEFAULT_HILLS,
                # With `assist`, the E-bike ride type's pace and graph (`transit_hills` its hills).
                assist_speed_kmh=EBIKE_PLANNING_SPEED_KMH,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
            ),
            _preset(
                BIKESHARE_TRANSIT,
                Variant.STANDARD,
                # Bikeshare's classic bike (above): dock to dock, a dock beside the station.
                stress=BIKESHARE_STRESS,
                hills=BIKESHARE_BIKES[BIKE_CLASSIC].hills,
                exposure=EXPOSURE_STRESS_AVERSE,
                # The e-bike (`bike`) takes the e-bike graph and its own pace, as Bikeshare's.
                assist_speed_kmh=BIKESHARE_EBIKE_SPEED_KMH,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=CARGO_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
                cycling_speed=BIKESHARE_CLASSIC_SPEED_KMH,
            ),
            _preset(
                WALK,
                Variant.STANDARD,
                # On foot: Bikeshare + 🚶🚆🚌's dials, never used to ride (`ON_FOOT_PRESETS`).
                stress=BIKESHARE_STRESS,
                hills=BIKESHARE_BIKES[BIKE_CLASSIC].hills,
                exposure=EXPOSURE_STRESS_AVERSE,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=CARGO_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
                cycling_speed=BIKESHARE_CLASSIC_SPEED_KMH,
            ),
            _preset(
                WALK_TRANSIT,
                Variant.STANDARD,
                # On foot: Bikeshare + 🚶🚆🚌's dials, never used to ride (`ON_FOOT_PRESETS`).
                stress=BIKESHARE_STRESS,
                hills=BIKESHARE_BIKES[BIKE_CLASSIC].hills,
                exposure=EXPOSURE_STRESS_AVERSE,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=CARGO_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
                cycling_speed=BIKESHARE_CLASSIC_SPEED_KMH,
            ),
            _preset(
                RUN,
                Variant.STANDARD,
                # On foot (`core.run_plan`): Walk's dials, never used to ride, but its hills
                # start at 0, the slider's middle, which the run's own `use_hills` reads.
                stress=BIKESHARE_STRESS,
                hills=0,
                exposure=EXPOSURE_STRESS_AVERSE,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=CARGO_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
                cycling_speed=BIKESHARE_CLASSIC_SPEED_KMH,
            ),
            _preset(
                MOUNTAIN_BIKE,
                Variant.MTB,
                stress=STRESS_TODAYS_TOP,
                hills=MTB_HILLS,
                exposure=EXPOSURE_STRESS_AVERSE,
                bicycle_type="Mountain",
                avoid_bad_surfaces=0.0,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
            ),
            _preset(
                ROAD_BIKE,
                Variant.PAVED,
                # See "Road Bike" above.
                stress=ROAD_BIKE_STRESS,
                hills=0,
                bicycle_type="Road",
                avoid_bad_surfaces=ROAD_BIKE_SURFACES,
                use_living_streets=FAST_LIVING_STREETS,
                maneuver_penalty=HIGH_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
            ),
            _preset(
                NOVICE,
                Variant.STANDARD,
                # See "Novice and Nervous" above.
                stress=STRESS_MAX,
                hills=NOVICE_HILLS,
                exposure=EXPOSURE_NOVICE,
                # No distance ceiling (Stephen 2026-12-11, "No cap"): see above.
                ceiling_ratio=None,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=_SURFACE_AVOIDANCE,
                # As Trailmaxxing's: above 0.5 the dial adds nothing (`_LIVING_STREETS`).
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=VALHALLA_MANEUVER_PENALTY_S,
                gate_cost=GATE_COST_S,
                gate_penalty=GATE_PENALTY_S,
                cycling_speed=NOVICE_PLANNING_SPEED_KMH,
            ),
            _preset(
                TANDEM,
                Variant.STANDARD,
                # See "Tandem" above.
                stress=TANDEM_STRESS,
                # The stoker (items 221, 241); long sidewalks as on the calm types
                # (`TANDEM_SKIPS_SIDEWALKS`, above).
                exposure=EXPOSURE_TANDEM,
                hills=TANDEM_HILLS,
                bicycle_type="Hybrid",
                avoid_bad_surfaces=CARGO_SURFACE_AVOIDANCE,
                use_living_streets=_LIVING_STREETS,
                maneuver_penalty=HIGH_MANEUVER_PENALTY_S,
                gate_cost=CARGO_GATE_COST_S,
                gate_penalty=CARGO_GATE_PENALTY_S,
                cycling_speed=TANDEM_PLANNING_SPEED_KMH,
            ),
        )
    }
)


def stress_start(name: str, carrying: str | None = None) -> int:
    """Where the stress slider starts on a preset, for what the bike carries."""
    preset = PRESETS[name]
    if preset.carrying is None:
        return preset.stress
    return preset.carrying[carrying or next(iter(preset.carrying))]


def carrying_of(name: str, carrying: str | None = None) -> str | None:
    """The carrying choice in force: the rider's, the preset's first, or none."""
    preset = PRESETS[name]
    if preset.carrying is None:
        return None
    return carrying or next(iter(preset.carrying))


# The presets that ride the off-road graph, where the mountain-bike class is
# open (OWNER-DECISIONS 291(2): "Closed for Default, open for Gravel/Goat").
# The off-road graph has no weekend twin, so these rides stay on it at the
# weekend, and are planned on the weekend graph too near a weekend closure
# (`weekend_too`).
OFFROAD_PRESETS = frozenset({"gravel", "mountain-goat"})
# The ride types that offer "Easy MTB trails" (the owner, 2026-11-08: "allow trailmaxxing to use
# MTB trails too, some are definitely fine for that", "But it's opt in there too", "And
# default"; "Steer on Gravel's graph"): with it on they ride the off-road graph as Gravel does,
# and `core.easy_mtb` steers them off the trails rated 2 or harder. Off by default.
# Since 2026-11-21 (the owner: "a surface setting: paved only, gravel, easy MTB, and then MTB2-4
# as max", "People here can and should be able to adjust to anything") every ride type on the
# standard graph with a bike of the rider's own takes it, and a hardest level of 2, 3 or 4 too
# (the API's `mtb_level` beside `easy_mtb`): that ride takes Mountain Bike's graph, where every
# level is open, and `core.easy_mtb` holds it to the level chosen.
EASY_MTB_PRESETS = frozenset(
    {
        "default",
        "trailmaxxing",
        "group-ride",
        "fast",
        "cargo",
        "novice",
        "tandem",
    }
)


def variant_for_ride(
    name: str,
    when: str,
    assist: bool = False,
    trails_off: bool = False,
    easy_mtb: bool | int = False,
    mtb_done: bool = False,
) -> str:
    """The graph a ride routes on.

    A ride with trails off (the rider's "Keep to roads, not trails" switch,
    offered on every ride type: OWNER-DECISIONS 463, 463b, "Every type,
    roadways ok") takes the no-trail graph, as Mass Ride always does, whatever
    else the ride asks: the other choices below are then moot. An e-bike ride
    (the E-bike ride type, or electric assist) with it on takes the no-trail
    graph too, with no lock (OWNER-DECISIONS 463a, "Most ebikes are allowed on
    multiuse trails"); it keeps the assist pace, and it does not get the e-bike
    graph's bar (`pipeline.variants.bars_electric_bicycle`). With the trails
    gone that bar matters only on a road that bars e-bikes, and the extract of
    2026-10-09 has none: no way in the coverage carries `electric_bicycle=no`
    (docs/DEVELOPMENT.md, "Trails off"). A Gravel or Mountain Goat ride gives
    up the off-road graph's mountain-bike class, whose trails are the ones it
    is turning off. Any trails-off ride may use the Key Bridge and Memorial
    Bridge roadways, which only this graph keeps.

    Electric assist (Cargo Bike) takes the e-bike graph. Gravel and Mountain
    Goat take the off-road graph (`OFFROAD_PRESETS`). A weekend ride on the
    standard graph takes its weekend twin, where roads closed to cars at the
    weekend are off-road paths (`Variant.WEEKEND`); the e-bike and no-trail
    graphs have no weekend twin, so their weekend rides stay on them (an e-bike
    ride is planned on the weekend graph too: `weekend_too`). Mountain
    Bike takes its own graph (`Variant.MTB`), at the weekend too. Default and
    Trailmaxxing with "Easy MTB trails" on (`EASY_MTB_PRESETS`) take the off-road
    graph as Gravel does, at the weekend too; trails off wins over it. Road Bike's
    paved graph has a weekend twin (`Variant.PAVED_WEEKEND`; the owner,
    2026-11-08, "New weekend graph"), which a weekend Road Bike ride takes.

    `mtb_done`: a ride's re-plan after Ride's "End mountain biking" (the owner, 2026-11-08: "a
    button under the trail closure for 'i don't want to mountain bike anymore' ... that
    will route you off mtb trails and onto something easier"). A ride that would take the
    Mountain Bike or off-road graph, where the mountain-bike trails are open, takes the
    standard graph (its weekend twin at the weekend) instead, where they are closed.

    Those weekend rides on the off-road, Mountain Bike or e-bike graph are also planned on the
    weekend graph (`weekend_too`; the owner, 2026-11-08: "We can do the plan twice."), and
    `routing.plan` keeps the better of the two by the ride type's own ranking, so a road
    closed to cars at the weekend (Beach Drive) is not ridden as a road with cars. Only
    where such a road is near the ride (the owner: "In most cases, weekend closures aren't
    going to matter for MTB, is there a way to check?"; `routing.weekend_closure_near`).
    This function still names the ride's own graph: the one it is planned on first, and
    the one a weekend plan that cannot be made leaves it on.
    """
    preset = PRESETS[name]
    if trails_off:
        return Variant.NO_TRAIL.value
    if assist and preset.assist_speed_kmh is not None:
        return Variant.EBIKE.value
    # `easy_mtb` may also be the hardest trail level (`routing._easy_asked`): 2 to 4 rides the
    # Mountain Bike graph, where those levels are open; True (1) the off-road one.
    easy = int(easy_mtb) if name in EASY_MTB_PRESETS and not mtb_done else 0
    mtb_graph = preset.variant == Variant.MTB.value or name in OFFROAD_PRESETS
    if mtb_done and mtb_graph:
        return Variant.WEEKEND.value if when == WEEKEND else Variant.STANDARD.value
    if easy >= 2 and preset.variant == Variant.STANDARD.value:
        return Variant.MTB.value
    if (name in OFFROAD_PRESETS or easy) and preset.variant == Variant.STANDARD.value:
        return Variant.OFFROAD.value
    if preset.variant == Variant.STANDARD.value and when == WEEKEND:
        return Variant.WEEKEND.value
    if preset.variant == Variant.PAVED.value and when == WEEKEND:
        return Variant.PAVED_WEEKEND.value
    return preset.variant


# The graphs whose weekend rides are planned on the weekend graph too (`weekend_too`). The
# off-road and Mountain Bike graphs keep the mountain-bike class open, which the weekend graph
# closes, so neither can simply be replaced by it. The e-bike graph (the E-bike ride type, Cargo
# with assist, a share e-bike) has no weekend twin; asked whether weekend e-bike rides should
# get the car-free parkways by planning twice, the owner said "Yes" (round 3, 2026-11-08).
# The weekend graph lacks the e-bike graph's one rule, the bar on `electric_bicycle=no` ways
# (`pipeline.variants.bars_electric_bicycle`); the coverage has no such way (counted
# 2026-10-09, and each rebuild logs the count), so a weekend winner cannot ride one: see
# docs/DEVELOPMENT.md, "Trails off" (463a) and "Weekend e-bike rides".
WEEKEND_TOO_VARIANTS = frozenset({Variant.OFFROAD.value, Variant.MTB.value, Variant.EBIKE.value})


def weekend_too(
    name: str,
    when: str,
    assist: bool = False,
    trails_off: bool = False,
    easy_mtb: bool | int = False,
    mtb_done: bool = False,
) -> bool:
    """Whether a ride is planned on the weekend graph as well as on its own (`routing.plan`):
    a weekend Gravel, Mountain Goat, Mountain Bike, or Default or Trailmaxxing with "Easy MTB
    trails" on (the owner, 2026-11-08: "We can do the plan twice."), and a weekend ride on the
    e-bike graph (E-bike, Cargo with assist, a share e-bike; round 3, 2026-11-08: "Yes").
    Never with trails off, which takes the no-trail graph alone, nor on any other graph."""
    if when != WEEKEND:
        return False
    graph = variant_for_ride(name, when, assist, trails_off, easy_mtb, mtb_done)
    return graph in WEEKEND_TOO_VARIANTS


# Valhalla's default cycling speed by bicycle type (km/h; Road 15.5 mph,
# Cross 12.4, Hybrid 11.2, Mountain 9.9), which a ride takes when its preset
# names none.
VALHALLA_DEFAULT_SPEED_KMH = {"Road": 25.0, "Cross": 20.0, "Hybrid": 18.0, "Mountain": 16.0}


def planning_speed_kmh(costing_block: dict) -> float:
    """The flat-ground pace a `costing` block plans at, km/h: its `cycling_speed`, else
    Valhalla's default for its bicycle type (as `refine.quiet_cost_per_m` reads it)."""
    options = costing_block.get("bicycle") or {}
    return float(
        options.get("cycling_speed")
        or VALHALLA_DEFAULT_SPEED_KMH.get(options.get("bicycle_type", "Hybrid"), 18.0)
    )


# The rider's own riding speed (the owner, 2026-10-27: "Some people who ride much faster than
# the defaults would like to be able to override the speed as an advanced feature"), set once in
# Settings: Valhalla's `cycling_speed`, the flat-ground pace its grade model, and so every time
# and arrival estimate, starts from. The API takes 8 to 50 km/h (about 5 to 31 mph), round the
# ride settings' slider of 6 to 30 mph and inside Valhalla's own bounds for the bicycle costing.
RIDER_SPEED_MIN_KMH = 8.0
RIDER_SPEED_MAX_KMH = 50.0


def rider_speed(name: str, kmh: float | None) -> float | None:
    """The pace a ride of preset `name` is planned at for a rider who set `kmh`, or None for the
    ride type's own. Mass Ride keeps its speed band (the field rides at the group's pace), and a
    share bike its own pace (`BIKESHARE_BIKES`): neither is the rider's own bike."""
    if (
        kmh is None
        or name == "mass-ride"
        or name in BIKESHARE_PRESETS
        or name == BIKESHARE_TRANSIT
        or name in ON_FOOT_PRESETS
        or name == RUN
    ):
        return None
    return min(RIDER_SPEED_MAX_KMH, max(RIDER_SPEED_MIN_KMH, float(kmh)))


def transit_hills(name: str, bike: str = BIKE_CLASSIC, assist: bool = False) -> int:
    """Where the hills slider starts on a transit ride type, for the bike ridden: a share bike's
    own (`BIKESHARE_BIKES`), and the E-bike ride type's with electric assist."""
    if name == BIKESHARE_TRANSIT:
        return BIKESHARE_BIKES[bike].hills
    return EBIKE_HILLS if name == BIKE_TRANSIT and assist else PRESETS[name].hills


def costing(
    name: str,
    stress: int | None = None,
    hills: int | None = None,
    assist: bool = False,
) -> dict:
    """The `costing_options` block for one preset, as a fresh copy.

    `stress` and `hills` are the sliders' positions; either left out is the
    preset's own. A copy because a caller that adjusts what it was handed must
    not retune the preset for every later request in the worker. Raises
    KeyError for a name that is not a preset.
    """
    options = copy.deepcopy(dict(PRESETS[name].costing_options))
    if stress is not None:
        options["use_roads"] = use_roads_for(stress)
    # Above the old top, asked for or the ride type's own start (Trailmaxxing's 100); at every
    # position with TURN_CHARGE_EVERY_SETTING.
    if (
        TURN_CHARGE_EVERY_SETTING
        or (PRESETS[name].stress if stress is None else stress) > STRESS_TODAYS_TOP
    ):
        options["maneuver_penalty"] = max(
            options.get("maneuver_penalty", VALHALLA_MANEUVER_PENALTY_S), CALM_MANEUVER_PENALTY_S
        )
    if hills is not None:
        options["use_hills"] = use_hills_for(hills)
    speed = PRESETS[name].assist_speed_kmh
    if assist and speed is not None:
        options["cycling_speed"] = speed
    return {"bicycle": options}


# Go's "More direct" and "Calmer" (the owner, 2026-10-16: "in go mode see if it's possible to
# change the routing to be one notch more traffic tolerant and one notch less tolerant on
# routes and show them as options saying what's gained and the tradeoff"). A notch is one band
# of the traffic slider's words (frontend lib/dials.ts stressWords), each stood for by one
# position: Traffic tolerant, Direct, Balanced, Prefers quiet (Default's 70), Low-stress (the
# old top), Calm, Calmest. Bike-only ride types and plain Bikeshare (its ride between the same
# docks), not the multimodal trips (the owner, 21:21: "You can put it on bikeshare, but the
# multimodal trips will have way too many options"): not the transit ride types, nor Rebalance
# Ride, whose docks are the point of it; and not Mass Ride, whose slider is locked.
STRESS_NOTCHES = (10, 25, 40, STRESS_DEFAULT_AT, STRESS_TODAYS_TOP, 90, STRESS_MAX)
# The notches the options step over (the owner, 2026-10-19: "I never see the options for more
# direct or less stressful routes ... maybe the steps need to be increased"). Low-stress (80)
# is left out: from 70 to 80 `use_roads` only goes from 0.10 to 0, which plans the same route
# (the rescale above), so a step onto it came back as the rider's own route and was dropped.
# It is still a ride type's limit where one starts there (Novice and Nervous).
STEP_NOTCHES = tuple(n for n in STRESS_NOTCHES if n != STRESS_TODAYS_TOP)
# More direct steps this many notches from Low-stress or below: there each notch moves
# `use_roads` only a little, and one notch rarely saved the minute the page asks of it. From
# the calm search (above Low-stress) it steps one, off the search: a large step already.
DIRECT_STEPS = 2
# Calmer is the trailmaxxed route (the owner, 2026-10-19: "the main route, then the more direct
# route, and the trailmaxxed route (use the highest setting, but pick one)"): the rider's own
# ride type at the top of the slider, STRESS_MAX, where its range reaches it; none on a ride
# type that stops short of it (Fast), nor for a rider already there.
# Where a ride type's notches stop, inside its own limits (2026-10-16): Novice and Nervous
# never goes more direct than Low-stress, and Fast never calmer than Direct, which is what
# Fast means. Elsewhere 0 to the ride type's `stress_max`.
NOTCH_LIMITS = MappingProxyType({NOVICE: (STRESS_TODAYS_TOP, STRESS_MAX), "fast": (0, 25)})


def stress_notches(name: str, stress: int) -> tuple[int | None, int | None]:
    """The positions Go's More direct and Calmer (shown as Trailmaxxed) are planned at for
    `stress` on ride type `name`: DIRECT_STEPS notches of STEP_NOTCHES more traffic tolerant
    from Low-stress or below and one from the calm search (the farthest there is, where
    fewer are left), and the top of the slider, STRESS_MAX. Each is None where there is
    none: at an end of the slider, past the ride type's limits (`NOTCH_LIMITS`, whose lower
    end is a notch of its own), or on a ride type that offers neither. A position between
    notches counts from the notch below it."""
    preset = PRESETS[name]
    if name in (REBALANCE, RUN) or name in TRANSIT_PRESETS or preset.stress_max <= STRESS_MIN:
        return None, None
    low, high = NOTCH_LIMITS.get(name, (STRESS_MIN, preset.stress_max))
    direct = [n for n in STEP_NOTCHES if low <= n < stress]
    if STRESS_MIN < low < stress and low not in direct:
        direct.insert(0, low)
    calmer = STRESS_MAX if high >= STRESS_MAX and stress < STRESS_MAX else None
    steps = DIRECT_STEPS if stress <= STRESS_TODAYS_TOP else 1
    return (direct[-min(steps, len(direct))] if direct else None), calmer
