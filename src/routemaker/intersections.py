"""The intersection cost model: what a junction on a route costs a rider.

OWNER-DECISIONS items 165 to 169, 171 and 172 (2026-10-01), quoted where each
rule is written. The model has two outputs from one function: a cost in feet of
equivalent quiet-street riding (`Event.cost_ft`), which the router's candidate
choice weighs (`core.routing`), and a severity - orange "higher" or red "very
high" - which the planner draws on the route (item 172, "put markers on
intersections in a route, such as an orange marker for higher stress
intersections and a red one for very high stress intersections").

Why this is not in the graph. Valhalla's bicycle costing (3.5.1 to 3.9.1) has no hook that
knows which road is crossed or which way the rider turns. Measured on the live
standard router (docs/DEVELOPMENT.md, "Intersection costs"): every node costs
the rider 0 to 6 s of transition time whatever the crossed road is (3.7 s
median for crossing a primary or secondary road from a residential street,
signalled or not), a right turn costs more than a left (3.0 s against 0.9 s,
the opposite of item 166), and the only per-node knobs are the gate and border
costs, which are per node and not per movement and are already spoken for. The
tag transform sees one way or one node, never the roads that meet at a node, so
a derived tag could not say "a left across a four-lane road" either. The model
therefore works on the traced route, where the tier of every road at every
junction, the movement and Valhalla's own control flags are all known.

The numbers are "option C" of reports/INTERSECTION-COSTS-options.md, chosen by
the owner on 2026-10-09 (OWNER-DECISIONS 467, 468, 468a). They start from
"Bicycle stress literature in depth" (reports/LTS-literature-review-2.md),
"Crossing penalties by control type and right of way" and "Left turns,
multi-lane merges capped by box turns, and slip lanes" (Broach et al.'s
per-mile values, Eugene's 818 ft per left, Copenhagen's 154 ft left against
62 ft right, Oregon's LTS tables), taken at the TOP of those ranges for the
ordinary tiers. The severe tier (an unsignalised junction with an LTS 4 or
Avoid road: steeper speed and lane factors, a left off the road as dear as a
stopped crossing, a merge priced by the road, a 2 mi cap) is ABOVE anything
the literature gives; it is the owner's choice (467: "There's definitely
intersections that I'd detour 2 miles to avoid, though rare."), not a measured
value. Costs are said in calm miles (`calm_miles`), US units first. Nothing
here is a legal claim; the DC roll-through rule (item 171) is the owner's
account.
"""

from __future__ import annotations

import bisect
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum

from . import lang, ridetime
from .geo import Point, haversine
from .stress import single_lane_traffic_level

FEET_PER_METRE = 3.28084
KMH_PER_MPH = 1.609344
FEET_PER_MILE = 5280.0
KM_PER_MILE = 1.609344

# --- Which roads count -----------------------------------------------------

# "an at-grade crossing of an LTS 3+ road" (item 165). Tiers below this are
# neighbourhood streets: "neighbourhood stop signs (LTS 1-2 meeting LTS 1-2) cost
# near zero" (item 171).
BUSY_TIER = 3

# --- Base crossing cost, from the STOPPED side against free-flowing traffic ---
#
# Feet of equivalent quiet-street riding by the crossed road's tier. Literature
# review: LTS 3 800-1,600 ft (Eugene 818 ft; Broach 10-20k ADT 6-10% a mile),
# LTS 4 2,500-3,500 ft (Broach 20k+ ADT, 1,700-3,260 ft). OWNER-DECISIONS 468
# (option C, which is B here) takes the TOP of the range: 1,600 ft = 0.30 calm mi
# for LTS 3; 4,000 ft = 0.76 calm mi for LTS 4 (a little above the top, 3,500 ft).
# The severe tier below then raises LTS 4 further on fast, wide roads.
STOPPED_CROSSING_FT = {3: 1600.0, 4: 4000.0, 5: 4000.0}

# "Much lower penalty for traffic signals" (item 165): 100-200 ft for a signal
# with detection, wider roads on a short phase more. Mostly delay. 468: a
# signalised crossing of a big LTS 4 road is 600 ft = 0.11 calm mi (it was 300 ft);
# LTS 3 stays 150 ft = 0.03 calm mi.
SIGNALISED_CROSSING_FT = {3: 150.0, 4: 600.0, 5: 600.0}

# An all-way stop: Broach's stop 0.5-0.9% a mile (26-48 ft) and Arlington's -1
# give 50-100 ft; the rider is stopped, but so is everyone else.
ALL_WAY_STOP_FT = 75.0

# "if you're on the free-flowing route of traffic and there's a stoplight or
# sign for cross traffic, the penalty is much less than being on the cross
# side" (item 169): 0-50 ft in the review's priority-side rows.
PRIORITY_SIDE_FT = 25.0

# A neighbourhood stop sign: "Don't overpenalize neighborhood roads with stop
# signs though. They rarely cause issue. Also DC law lets bikes roll through if
# safe." (item 171; the owner's account, not legal advice.) Near zero, and never
# flagged.
NEIGHBOURHOOD_STOP_FT = 10.0

# A trail crossing - a mapped crossing way (Valhalla's `pedestrian_crossing`),
# or a path, trail, cycletrack or sidewalk meeting the road at a node of its own
# - is a crosswalk, a beacon or a signal. The router's signal flag is read on
# the road junction's own node or its stop lines a few metres away, which
# `core.junctions` reads up to 30 m along the crossed road; from the Track B
# rebuild a crossing whose signal OSM maps on its crossing node or crossing way
# has the flag too (FOLLOWUP-SIGNAL-DERIVE: `remap.derives_signal`,
# `pipeline.signals`). A trail crossing with no signal flag - a crosswalk, a
# beacon, or a signal mapped nowhere the transform reads - is counted at this
# fraction of the stopped-side cost (docs/OPERATIONS.md, "Intersection costs").
# A PROPOSAL; it never lowers a junction the router says has a signal, which is
# already priced as one.
MARKED_CROSSING_FACTOR = 0.5
# And, whatever its cost, such a crossing is never drawn red: the owner,
# 2026-10-01 (item 185), "Trail crossings whose signal is not mapped cap at
# orange and are labelled 'signal not mapped'" (worded "no signal mapped", as
# every junction with nothing mapped is: one phrase, review r2). The cost still
# counts in full where a route is chosen.
MARKED_CROSSING_MAX_SEVERITY = "orange"

# A divided road's two carriageways are one crossing with a median refuge in
# the middle (item 185: "Divided-road crossings count once, with a median-refuge
# credit"). The rider crosses one direction of traffic at a time and can wait
# in the median, which the Mineta and Oregon crossing tables read as one level
# lower. The costlier carriageway's cost times this: the owner, 2026-10-02 (item
# 196), "x0.75 (Recommended)", against about 0.4 for one level lower by the base
# costs (3,000 to 1,200 ft); 0.75 keeps an unsignalized crossing of a divided
# LTS 4 road red, as the round-1 review read Leland St across Connecticut Ave.
# Only two or more crossings, each of a one-way carriageway of its own way, of
# one road by name (`merge_nearby`): never a turn and a crossing, nor a slip
# lane and a crossing (review r2, SHOULD_FIX 2).
MEDIAN_REFUGE_FACTOR = 0.75
# Not on a long bike where no signal holds the cross traffic (Stephen, 2026-12-11, asked whether
# Cargo and Tandem should get the credit at unsignalized crossings: "probably don't give it").
# A bike about 2.5 m long does not fit a refuge island and is slow away from a stop, so the gap
# it needs is the whole road's (the r7 panel, Cargo finding 3): the costlier carriageway's
# cost counts in full, factor 1.0 (the owner's call; no measurement). At a signal the credit
# stays: the signal, not the island, makes the gap.
LONG_BIKE_REFUGE_FACTOR = 1.0

# --- Scaling the base by the crossed road's speed, width and volume ----------
#
# "scaled by the crossed road's stress, speed and volume" (item 165). The tier
# is the base; these move it within a tier. Upper bounds of each band, mph.
SPEED_FACTORS = ((25.0, 0.8), (30.0, 0.9), (35.0, 1.0), (40.0, 1.1), (45.0, 1.2))
SPEED_FACTOR_FASTER = 1.3
# Through lanes per direction on the crossed road: a wider road is a longer
# crossing.
LANE_FACTORS = {1: 1.0, 2: 1.1}
LANE_FACTOR_WIDER = 1.25
# A count is a refinement where there is one; the tier already read it.
VOLUME_FACTORS = ((5_000, 0.85), (10_000, 0.95), (20_000, 1.05))
VOLUME_FACTOR_BUSIER = 1.2
# "especially in rural areas where it's usually a stop sign against free-flowing
# traffic" (item 165). Posted speed at or above this is taken as rural.
RURAL_SPEED_MPH = 45.0
RURAL_FACTOR = 1.25

# --- The severe tier (OWNER-DECISIONS 468, option C) ------------------------
#
# An unsignalised junction with an LTS 4 or Avoid road scales more steeply
# than the ordinary tiers: 1.2 at 40 mph, 1.4 at 45 and 1.6 above (against 1.1,
# 1.2 and 1.3), 1.25 for two lanes a direction and 1.6 for three or more
# (against 1.1 and 1.25), and the rural factor applies to a left off the road
# as well as to a stop against it. The literature does not go this high; this is
# the owner's weighting of the worst junctions (467).
SEVERE_MIN_TIER = 4
SEVERE_SPEED_FACTORS = ((25.0, 0.8), (30.0, 0.9), (35.0, 1.0), (40.0, 1.2), (45.0, 1.4))
SEVERE_SPEED_FACTOR_FASTER = 1.6
SEVERE_LANE_FACTORS = {1: 1.0, 2: 1.25}
SEVERE_LANE_FACTOR_WIDER = 1.6
# An unposted road is priced at its jurisdiction's statutory default
# (OWNER-DECISIONS 469: "use each jurisdiction's statutory default instead";
# `routemaker.state_law`), or, on a class that carries no through traffic (a
# service road, an alley, a track, a living street), at the classifier's lower
# figure for its class where it has one (`stress.junction_default_mph`), which the
# segment table keeps as `road_default_speed_mph`. For cost only; the words
# (`describe_road`) only ever say what the map gave. On a table built before that
# column, an LTS 4 or Avoid road with no speed is read at 468's stopgap, 45 mph,
# and any other unposted road at none (a factor of 1.0).
UNKNOWN_SPEED_SEVERE_MPH = 45.0

# The most any one junction costs: 10,560 ft = 2.00 calm mi (468; 467: "I'd
# detour 2 miles to avoid"). It was 4,500 ft = 0.85 calm mi. Above the literature.
MAX_CROSSING_FT = 10560.0

# --- Time of day (OWNER-DECISIONS 468a, 469c-469e) -------------------------
#
# "Put some more intersection stress during rush hour too and a little less on
# weekends and off hours" (468a), then "Evenings are probably 1x till about 9.
# Then reduced to about half to 7" (469c), "at least in the city" (469d), and
# x0.85 outside it (469e). A busy-road junction's cost is times this by the
# ride's setting (`routemaker.ridetime`): weekday rush (07-10, 16-19) x1.25,
# weekday off-peak (to 9 PM, and weekday federal holidays and Sunday 6-9 PM, the
# owner 2026-11-08) x1.0, weekend daytime x0.85, and night (9 PM-7 AM, any day)
# x0.5 where the crossed road lies in a Census urban area and x0.85 where it does
# not. A road whose urban flag is not known (a table built before `road_urban`)
# takes the rural x0.85, the smaller reduction. Typical values, not a promise.
# Quiet-street stops are not scaled.
TIME_FACTORS = {
    ridetime.WEEKDAY_RUSH: 1.25,
    ridetime.WEEKDAY_OFFPEAK: 1.0,
    ridetime.WEEKEND: 0.85,
}
NIGHT_URBAN_FACTOR = 0.5
NIGHT_RURAL_FACTOR = 0.85
# An LTS 4 or Avoid road (`severe`) crossed or joined with no signal to stop its
# traffic - a stop or yield sign on the rider's side, or nothing mapped - at weekday
# rush hour, in place of rush hour's x1.25: the rider waits for a gap in peak traffic
# on a multi-lane arterial, and gaps get rare. The owner, 2026-10-23, of an unsignalised
# crossing of Connecticut Ave at Decatur Ave, Kensington, at 7:42 AM: "essentially
# impassable", then "Raise their rush hour weight. That's typically where they are the
# problem." Signals, all-way stops, junctions where the cross traffic stops and LTS 3
# roads keep x1.25 (so a plain unsignalised left onto an LTS 3 road stays orange at
# rush hour, 2026-10-10). A typical value, not measured; MAX_CROSSING_FT still caps it.
# Only for the kinds that wait for a gap (GAP_WAIT_KINDS): a right turn onto the road,
# riding along it, a slip lane and a turn off it keep rush hour's x1.25. Hunt 4 J4-2
# asked "Should only crossings and lefts get rush hour's doubling?"; the owner,
# 2026-11-09: "yes".
UNSIGNALISED_RUSH_FACTOR = 2.0
# And at least this much, whatever the road's speed and lanes, for crossing such a road,
# joining it, or turning left across it: the owner, 2026-10-23, "It's not just time but
# stress here. Most people would rather bike 10 minutes than wait 5 minutes at a busy
# crossing for an opening. There are rarely openings." Ten minutes of quiet riding at
# the Default ride's speed (Valhalla's Hybrid 18 km/h, 11.2 mph): 1.86 calm mi (3.0 km).
UNSIGNALISED_RUSH_MIN_FT = 9840.0
# The kinds that wait for a gap in the busy road's traffic (not a right turn onto it,
# riding along it, or a slip lane).
GAP_WAIT_KINDS = frozenset({"crossing", "left_onto", "straight_onto", "left_across", "left_from"})


# --- Every road at a junction, read by its traffic ---------------------------
#
# A road's tier is the stress of riding along it, and a bike lane, protected or painted,
# lowers it. A rider crossing the road, turning onto it or turning left across it gets
# nothing from that lane: only gaps in its through traffic. The owner, 2026-10-26, of
# Sheridan St NW across Piney Branch Rd NW (DC): "a busy 2 lane each way road. It's only
# LTS2 because it also has a bike lane. Given that there's a stop sign and no cross stop,
# this intersection should be weighted much more highly." Then 2026-10-31: "a protected
# bike lane on a busy road is just as hard to cross. Would it make more sense to just
# switch to something like: traffic volume, speed, number of lanes to cross, and
# intersection type?", and picked "Traffic only, everywhere". So every road at a junction
# (crossed, joined, turned off, and the rider's own for who has the right of way) is read
# at the level its traffic alone gives it, where that is higher than its map level, at
# every control; the control then prices it as before. Never lower: a level an agency or
# the owner set above the traffic reading stands.
#
# - Multi-lane, two or more through lanes each way or three or more on a one-way: Furth's
#   mixed-traffic multi-lane row (`routemaker.stress._mixed_traffic_tier`), LTS 3 above
#   20 mph and LTS 4 from 30 mph, without the urban relief the map takes for riding along
#   a two-way street (OWNER-DECISIONS 87, 101), and LTS 3 at 30 mph where a count shows no
#   more than the classifier's busy-street figure (`stress.URBAN_TWO_WAY_BUSY_AADT`; from
#   35 mph mixed traffic is LTS 4 whatever the count). The 2026-10-26 rule.
# - Anything narrower, one lane each way or a one-way of one or two lanes (crossed in one
#   gap of one direction's traffic, as `stress.URBAN_ONEWAY_MAX_LANES` reads it; the
#   owner, 2026-10-26: "2 one way lanes aren't nearly as bad as 2 two way lanes each
#   direction"): the classifier's own single-lane reading with its count
#   (`stress.single_lane_traffic_level`), half steps included.
#
# A narrower road with no posted speed, a road with no speed at all, or one closed to cars
# at the ride's time keeps its map level, as does the Mass Ride reading (the road's own
# tier, 396). The road class is not in the segment table, so a quiet arterial's LTS 3
# floor is the map's alone.
TRAFFIC_MULTILANE_EACH_WAY = 2
TRAFFIC_MULTILANE_ONEWAY = 3
TRAFFIC_BUSY_MPH = 20.0  # above this, multi-lane mixed traffic is LTS 3
TRAFFIC_HEAVY_MPH = 30.0  # from this, LTS 4
TRAFFIC_QUIET_AADT = 8_000  # `stress.URBAN_TWO_WAY_BUSY_AADT`
TRAFFIC_ANY_COUNT_MPH = 35.0  # from this, LTS 4 whatever the count


def traffic_level(road: Road) -> tuple[int, bool] | None:
    """The tier and half step a road's traffic alone gives it at a junction, or None where
    its speed or the road is not known well enough to say (`by_traffic`)."""
    if road.car_free or road.tier is None:
        return None
    speed = road.speed_mph if road.speed_mph is not None else road.default_speed_mph
    if speed is None:
        return None
    lanes = road.lanes or 1
    if lanes >= (TRAFFIC_MULTILANE_ONEWAY if road.oneway else TRAFFIC_MULTILANE_EACH_WAY):
        # The 2026-10-26 rule, which reads a statutory default where nothing is posted.
        if speed <= TRAFFIC_BUSY_MPH:
            return 2, False
        if speed < TRAFFIC_HEAVY_MPH:
            return 3, False
        quiet = road.aadt is not None and road.aadt <= TRAFFIC_QUIET_AADT
        return (3 if quiet and speed < TRAFFIC_ANY_COUNT_MPH else 4), False
    if road.speed_mph is None:
        # Unposted: the classifier read its own default for the street (25 mph on a
        # residential street, a narrow rural lane's 25), which the table does not keep;
        # the statutory default it does keep (Maryland's 30 in town, 50 to 55 out of it)
        # would rate a quiet street busy. The map's level stands.
        return None
    tier, half = single_lane_traffic_level(road.speed_mph, road.oneway, road.aadt, road.urban)
    return int(tier), half


def traffic_tier(road: Road) -> int | None:
    """`traffic_level`'s tier alone."""
    level = traffic_level(road)
    return None if level is None else level[0]


def road_by_traffic(road: Road) -> Road:
    """The road read by its traffic where that is busier than its map level."""
    level = traffic_level(road)
    if level is None or level[0] + (0.5 if level[1] else 0.0) <= road.level:
        return road
    tier, half = level
    return replace(road, tier=tier, half=half, map_tier=road.tier, map_half=road.half)


def by_traffic(junction: Junction) -> Junction:
    """The junction with every road read by its traffic where that is busier than its map
    level (`traffic_level`)."""
    incoming = road_by_traffic(junction.incoming)
    outgoing = road_by_traffic(junction.outgoing)
    crossed = tuple(road_by_traffic(r) for r in junction.crossed)
    links = tuple(road_by_traffic(r) for r in junction.links)
    if (
        incoming == junction.incoming
        and outgoing == junction.outgoing
        and crossed == junction.crossed
        and links == junction.links
    ):
        return junction
    return replace(junction, incoming=incoming, outgoing=outgoing, crossed=crossed, links=links)


def time_factor(
    when: str | None,
    urban: bool | None = None,
    control: Control | None = None,
    severe_road: bool = False,
    kind: str | None = None,
) -> float:
    """The multiplier on a busy-road junction's cost at a ride time; 1.0 where
    the setting is unknown. At night it depends on `urban`, the crossed road's; at
    rush hour on `control`, the junction's, `severe_road`, whether the road is
    LTS 4 or Avoid, and `kind`, the junction's (UNSIGNALISED_RUSH_FACTOR where the
    rider waits for a gap in such a road's traffic, a GAP_WAIT_KINDS kind, and no
    signal stops it; the owner, 2026-11-09, J4-2: "yes"). With no `kind` the junction
    is read as a crossing."""
    if when == ridetime.NIGHT:
        return NIGHT_URBAN_FACTOR if urban else NIGHT_RURAL_FACTOR
    if (
        when == ridetime.WEEKDAY_RUSH
        and severe_road
        and control in GIVE_WAY_CONTROLS
        and (kind is None or kind in GAP_WAIT_KINDS)
    ):
        return UNSIGNALISED_RUSH_FACTOR
    return TIME_FACTORS.get(when or "", 1.0)


# --- Movement (item 166) ----------------------------------------------------
#
# "Make it less of a penalty for right turns and more of one for left. For most
# roads, a right turn might be close to 0." Applied to a turn ONTO a busy road
# from a quieter one: the crossing cost above is for going straight across.
MOVEMENT_FACTOR_ONTO = {"left": 1.5, "straight": 1.0, "right": 0.1}

# A roundabout (hunt J4, 2026-11-08). Entering the ring is a right onto a one-way road
# and riding round it meets each arm from one side only, so with the table above a 3/4
# turn round a multi-lane LTS 4 ring cost a right turn's 0.1 (555 ft), where the same left
# at a stop sign onto the road was 10,560 ft and red. Round the ring the rider gives way
# to the ring's traffic at the entry and then holds a lane in it past every arm before
# the exit, whose traffic enters and leaves across the rider's path. So the whole ride
# round is priced once, at the entry, by the ring's road from the stopped side
# (`crossing_ft`, whatever the rider's own road: traffic in the ring has the right of
# way) times the factor for the movement it makes (`RawJunction.ring_movement`), by the
# arms passed between entry and exit: the first exit (none passed) a right onto the road,
# 0.1 as above; a left, or more (two or more passed), the whole crossing of the ring's
# traffic, 1.0, not a left's 1.5, since its traffic comes from one side only; straight on
# (one passed) half way between. Words and ride-time rules are those of the movement
# onto the road ("Left turn onto", the gap wait of a left or straight on). A PROPOSAL,
# inferred, not measured; nothing in the literature review prices a roundabout
# (docs/stress/literature.md: "We have no roundabout rule yet"). A quiet ring (LTS 2 or
# less by its traffic) still costs nothing.
ROUNDABOUT_FACTOR_ONTO = {"right": 0.1, "straight": 0.55, "left": 1.0}

# A left turn FROM a busy road (the rider on the free-flowing road turns across
# its oncoming traffic): the Oregon vehicular-left table, LTS 3 at one lane to
# cross and LTS 4 beyond. Zero where the road is one-way ("unless it's a
# 1-way", item 133). Lower at a signal, where the left has its own phase. The
# LTS 3 value, 600 ft, is BELOW the literature review's 800-1,600 ft range for
# an LTS 3 crossing (it is a left across one oncoming lane from a lane the
# rider already holds, not a crossing from a stop); an owner question.
# 468: LTS 3 800 ft (0.15 calm mi); and "a left off an unsignalised LTS 4 road
# costs as much as crossing it from a stop", so LTS 4 is the stopped crossing's
# 4,000 ft (0.76 calm mi) before the severe tier's factors, plus the merge.
LEFT_ACROSS_ONCOMING_FT = {3: 800.0, 4: 4000.0, 5: 4000.0}
SIGNALISED_LEFT_FACTOR = 0.4
RIGHT_FROM_BUSY_FT = 15.0

# "having to cross several lanes to get into the left turn can add stress too,
# though box turns are an option" (item 167); "What about having to change lanes
# to make a left? That's very stressful too" (468). Priced by the road crossed,
# per lane merged across, per direction: about 0.15 calm mi (792 ft) a lane on
# an LTS 3 road and about 0.30 calm mi (1,584 ft) a lane on LTS 4 or Avoid,
# rising with speed from 40 mph (the severe tier's speed factors, never below
# 1), so a two-lane merge then a left on a fast LTS 4 road reaches the severe
# range. Not in the literature. At a signal the whole left (oncoming lanes and
# merge together) is capped at a two-stage box turn, 750 ft = 0.14 calm mi
# (items 167, 186, 468). Where OSM maps a bike box or two-stage turn box the same
# cap should apply to an unsignalised left, but the router data does not carry
# those tags (nothing in lua/ or the pipeline reads an advanced stop line or a
# bicycle box), so that cap is not applied.
MERGE_MILES_PER_LANE = {3: 0.15, 4: 0.30, 5: 0.30}
MERGE_SPEED_FLOOR = 1.0
BOX_TURN_CAP_FT = 750.0
# Where the lane count is unknown, a road of this tier is read at this many
# lanes a direction for the merge.
ASSUMED_LANES = {3: 1, 4: 2, 5: 2}

# --- Slip lanes (items 169 and 195) ------------------------------------------
#
# "Sliplanes should get a penalty too": a free-flowing channelised right-turn
# lane crossed as at least an unsignalized LTS 3 crossing, about 800 ft, unless
# a raised crossing is tagged (not read). Halved at a signal. Only where the
# route crosses the channel's path (the owner, 2026-10-02, item 195: "Flag only
# when you cross it (Recommended)"); riding straight past it along the road is
# not. What "crosses" is, from the router's arms at the node, is
# `core.junctions.crossed_links`.
# 468: 1,000 ft = 0.19 calm mi (it was 800 ft).
SLIP_LANE_FT = 1000.0
SIGNALISED_SLIP_FACTOR = 0.5

# --- Right hooks on a painted lane (the owner, 2026-11-13) ---------------------
#
# Riding straight on along a painted lane past a busy road, cars on the rider's road turn
# across the lane into it (a right hook, or a left across from the other side). The owner,
# of R Street NW by Dupont Circle: "Right hook chances"; then "3 would probably make people
# avoid this more likely. The problem is that it's everywhere. Add the risks to the
# junctions, rather than the road", and "It's not as bad as a slip lane, but it's still a
# cost". So the lane's own level is left as it is, and each such junction costs
# RIGHT_HOOK_FT on top of whatever else it costs: a quarter of an unsignalised slip lane
# (SLIP_LANE_FT), at a signal too, where turning on green is the right hook. A busy road
# is 2.5 or above (`Road.busy`). Our default, not measured; below orange, so never drawn
# on its own.
RIGHT_HOOK_FT = 250.0

# --- Severity (item 172) ----------------------------------------------------
#
# A stopped-side crossing of an LTS 3 road (800-1,600 ft) is orange; of an LTS 4
# road (2,500-3,500 ft) red; a left onto or across an LTS 3 road is orange, red
# when the road is fast. A signalized crossing (150-300 ft) is neither.
# 468: orange from 800 ft = 0.15 calm mi, red from 2,900 ft = 0.55 calm mi (they
# were 600 and 2,000 ft), so the mix of markers holds with the higher costs. Red
# is also the search's avoidance trigger (`core.refine.REFINE_MIN_EVENT_FT`).
# 2026-10-10: red from 3,100 ft = 0.59 calm mi [0.94 km], so an ordinary
# unsignalised left onto an LTS 3 road (2,400 ft, x1.25 at rush hour = 3,000 ft)
# stays orange at rush hour. The 468 sample re-run that day: 21 of the 38
# rush-hour orange-to-red changes were this one case, pushed just over 2,900 ft
# by the 1.25 factor. The owner chose this on 2026-10-10
# ("Raise red slightly").
ORANGE_MIN_FT = 800.0
RED_MIN_FT = 3100.0
ORANGE = "orange"
RED = "red"

# How far from straight on is still "straight", and the angle past which it is
# a reversal rather than a turn.
STRAIGHT_MAX_DEG = 35.0

# --- Riders' ratings of a junction (OWNER-DECISIONS 232) ----------------------
#
# "In some times the road is fine, but the intersection can be especially
# dangerous." A rider suggests a danger level for a junction and an instance
# admin approves it (`core.junction_suggestions`): from then on every route
# through that junction pays the level's cost and shows its marker, whatever
# the roads either side make of it, raising or lowering the model's own figure.
# Levels are the poll's (`core.suggestion_post.JUNCTION_WORDS`): 2 easy, 3 takes
# patience, 4 hard. Avoid (5) is not a rating here: it is an Avoid-rated
# junction (`routemaker.avoid_junctions`), with its own penalty and marker.
# The costs are the model's own figures for the matching colour: an all-way
# stop's for easy (no marker), a stopped-side LTS 3 crossing's for orange, an
# LTS 4 crossing's for red. A PROPOSAL, as every number here.
RATING_COST_FT = {2: ALL_WAY_STOP_FT, 3: STOPPED_CROSSING_FT[3], 4: STOPPED_CROSSING_FT[4]}
RATING_SEVERITY = {2: None, 3: ORANGE, 4: RED}
RATING_WORDS = {2: "easy", 3: "takes patience", 4: "hard"}
# A route passes a rated junction where one of its nodes is this close to the
# rating's point (metres): the Avoid junctions' own 49 ft (15 m), which takes in
# a divided road's two carriageway nodes and stays short of the next junction.
RATING_MATCH_M = 15.0


@dataclass(frozen=True)
class Rating:
    """An approved rider rating of one junction: its node and its level (2 to 4)."""

    id: int
    lon: float
    lat: float
    level: int


# --- Raters' ratings of every junction (2026-11-19 junction run) -------------
#
# Every junction a bike rides through was rated by raters working from the lean junction
# brief (docs/stress/briefs/, reports/bike-infra-guide/junctions-run-FINAL.md): for each
# movement, `cross` (straight across the busiest road), `left` (off or onto it) and
# `along` (straight on along it), a stress level on the road scale (1 to 5 in half steps)
# and the seconds lost there, kept apart. Where a junction's node carries a rating for the
# movement the route makes there, the rating sets the junction's stress cost in place of
# the model's (an approved rider rating, 232, still comes first; a Mass Ride keeps its own
# reading).
#
# The owner, 2026-11-20 ("Build, free below 2.5"): a rated level below 2.5 costs nothing
# (its wait is still timed, `junction_delay`). From 2.5 up the cost is the model's own
# scale, which the brief gave the raters ("about ... a third of a mile for 3, three
# quarters of a mile for 4, two miles for 5"): the stopped-side crossing's 1,600 ft at 3
# and 4,000 ft at 4 (`STOPPED_CROSSING_FT`), 2.5 and 3.5 at the midpoints, as a half-step
# road is priced (`priced`), 5 the brief's two miles and 4.5 halfway to it (Claude's
# default, unmeasured: a rater's 4.5 is "very hard but sometimes the only way", not an
# LTS 4 road's 4.5, which 461a prices as LTS 4). The ride time multiplies it as it does
# the model's own cost (`time_factor`), without the model's floors.
RATER_FREE_BELOW = 2.5
RATER_COST_FT = {
    2.5: STOPPED_CROSSING_FT[3] / 2,
    3.0: STOPPED_CROSSING_FT[3],
    3.5: (STOPPED_CROSSING_FT[3] + STOPPED_CROSSING_FT[4]) / 2,
    4.0: STOPPED_CROSSING_FT[4],
    4.5: (STOPPED_CROSSING_FT[4] + 2 * FEET_PER_MILE) / 2,
    5.0: 2 * FEET_PER_MILE,
}
# A crossing or left rated 2 (up to RATER_FREE_BELOW) where the rider gives way and the cross
# traffic does not stop (`rater_gives_way`) costs RATER_GIVE_WAY_FT, half the 2.5 price: the
# scale's half step from nothing at 1.5, so the quiet-street stops of 1.5 and below stay free.
# The owner, of a zebra crossing of Wilson Ln (MD 188) at Fairfax Rd, Bethesda, beside an
# all-way stop 120 m on: "It's a quality crosswalk and a great step, but a 4 way stop is well
# protected." A signal, an all-way stop or a stop for the cross traffic still costs nothing at
# 2. Our default, unmeasured; no dot on the map (RATER_MARK_FROM).
RATER_GIVE_WAY_FROM = 2.0
RATER_GIVE_WAY_FT = RATER_COST_FT[2.5] / 2
# The raters' controls (`RaterRating.control`) that stop the cross traffic.
RATER_STOPPING_CONTROLS = frozenset({"signal", "all-way stop", "all_way_stop"})
# How near a route's node must be to a rated node (metres): the same node, as the router
# and the run's extract place it, with room for rounding. Every node of a junction carries
# its rating (`JunctionRater`), so a divided road's far carriageway is matched directly; a
# node the live map has added since is given its junction's rating from the node beside it
# (`with_raters`). Not the rider ratings' 15 m: a sidepath's crossing of a side street lies
# that close to an arterial's junction, and would read its crossing (review, 2026-11-20).
# A rated junction is marked on the route from this level up (the owner, 2026-11-15: a dot
# "at each crossing rated 3+"); a 2.5 still costs (`RATER_COST_FT`) but is not marked.
RATER_MARK_FROM = 3.0
RATER_MATCH_M = 3.0
RATER_MOVES = ("cross", "left", "along")
# How far a rated left or crossing may sit above the busiest road the movement meets
# (`Junction.met_level`) and still be the movement the raters rated (levels). Every node of a
# rated junction carries its rating, so at an outlying node (a side street's or a side path's)
# the rated road may not be one the movement meets at all: the r5 panel, 2026-12-11 (Novice
# finding 1), Vienna to Tysons, a left from Howard Avenue (LTS 2) onto Watson Street (LTS 2)
# read the junction's left, 5.0, and Wheaton Regional Park to Silver Spring a left off the
# path beside Georgia Avenue onto Georgian Way (LTS 1) the same. Two levels: a rating one
# level above the roads met is the raters' "rate the harder" at work; two or more is another
# road's. Our default (unmeasured), from the reviewer's general fix.
RATER_GAP_LEVELS = 2.0


@dataclass(frozen=True)
class RaterRating:
    """The raters' reading of one junction node: by movement (`RATER_MOVES`), its stress
    level and seconds lost, or None where the movement cannot be made there (the loader
    drops one the one-way check flags: the router only takes moves it allows)."""

    lon: float
    lat: float
    stress: tuple[float | None, float | None, float | None]
    delay_s: tuple[float | None, float | None, float | None]
    # The junction's control as the raters read it ("signal", "stop", ...), for the delay
    # scaling's classes (`junction_delay.rater_scaled`); "" where not given.
    control: str = ""
    # Our trained model's estimate, where no rater has rated the junction.
    by_model: bool = False

    def level(self, move: str) -> float | None:
        return self.stress[RATER_MOVES.index(move)]

    def delay(self, move: str) -> float | None:
        return self.delay_s[RATER_MOVES.index(move)]


def rater_cost_ft(level: float, give_way: bool = False) -> float:
    """The cost of a rated level (`RATER_COST_FT`): nothing below RATER_FREE_BELOW, but
    RATER_GIVE_WAY_FT from RATER_GIVE_WAY_FROM where the rider gives way to traffic that
    does not stop (`give_way`, `rater_gives_way`); the level rounded down to a half step,
    5 at most."""
    if level < RATER_FREE_BELOW:
        return RATER_GIVE_WAY_FT if give_way and level >= RATER_GIVE_WAY_FROM else 0.0
    step = min(5.0, int(level * 2) / 2)
    return RATER_COST_FT[step]


def rater_gives_way(junction: Junction, move: str | None) -> bool:
    """Whether the raters' crossing or left at `junction` is made giving way to traffic that
    does not stop: the rider's approach has a stop sign or nothing mapped (GIVE_WAY_CONTROLS;
    a crosswalk alone is nothing for the traffic), and the raters read no signal or all-way
    stop there (RATER_STOPPING_CONTROLS)."""
    control = (junction.rater.control if junction.rater is not None else "").strip().lower()
    return (
        move in ("cross", "left")
        and junction.control in GIVE_WAY_CONTROLS
        and control not in RATER_STOPPING_CONTROLS
    )


def rater_at(lon: float, lat: float, raters: Sequence[RaterRating]) -> RaterRating | None:
    """The rated node nearest (lon, lat) within RATER_MATCH_M, a rater's before the trained
    model's estimate, or None."""
    best, best_key = None, (True, RATER_MATCH_M)
    for rater in raters:
        if abs(rater.lat - lat) > 0.0002:
            continue
        m = haversine(Point(lon, lat), Point(rater.lon, rater.lat))
        if m <= RATER_MATCH_M and (rater.by_model, m) <= best_key:
            best, best_key = rater, (rater.by_model, m)
    return best


def with_raters(junctions: Sequence[Junction], raters: Sequence[RaterRating]) -> list[Junction]:
    """The junctions with each one's raters' reading, where a rated node is within
    RATER_MATCH_M."""
    if not raters:
        return list(junctions)
    out = []
    for junction in junctions:
        found = rater_at(junction.lon, junction.lat, raters)
        out.append(replace(junction, rater=found) if found else junction)
    # A junction of several nodes is rated at one of them: its other nodes within
    # MERGE_WITHIN_M along the route, about a road in common (a divided road's far
    # carriageway), take the same rating, so the road is priced as rated at both (and its
    # crossing charged once, `_one_road`), never by the model at the far one. The trained
    # model's estimate gives way to a rater's rating here, and is not lent.
    rated = [j for j in out if j.rater is not None and not j.rater.by_model]
    if not rated:
        return out
    shared = []
    for junction in out:
        if junction.rater is None or junction.rater.by_model:
            # Only a road both nodes cross: a turn onto a road and a turn off it 40 m on are
            # two junctions, not one (v0.29.0 release review).
            names = _crossed_names(junction)
            near = [
                r
                for r in rated
                if abs(r.m - junction.m) <= MERGE_WITHIN_M and names & _crossed_names(r)
            ]
            if near:
                nearest = min(near, key=lambda r: abs(r.m - junction.m))
                junction = replace(junction, rater=nearest.rater)
        shared.append(junction)
    return shared


def _crossed_names(junction: Junction) -> frozenset[str]:
    """The names of the roads a junction crosses, less a two-way road named like its own
    road in or out: a turn onto or off a road lists its opposite lanes as crossed
    (`_crossings`)."""
    return frozenset(name for names in _crossings(junction) for name in names)


def rater_move(junction: Junction) -> str | None:
    """The raters' movement the route makes at a junction: a left is `left`; straight on
    along the busiest road there (or with nothing crossed) is `along`, straight across a
    busier one `cross`. A right turn has no rating: the model prices it.

    A movement that does not meet the junction's busiest road (`Junction.meets_top`) is
    not the left or the crossing the raters rated: those are the
    left off or onto that road and the crossing of it. Straight on, it is riding past the
    busiest road, as on a path beside it, which the brief rates as `along`; a left has no
    rating, and the model prices it by the roads it does meet. A side path beside Pacific
    Blvd, Sterling, joins its carriageway's node at Dresden St (LTS 3), and a left off the
    path onto Dresden St read Pacific Blvd's left, 4.5 (the owner, 2026-11-28: "it wouldn't
    make sense to be, as it's turning across an LTS3 street"). Nor does a left where only
    driveways, parking aisles and paths meet: a parking lot's left read the big road's, met
    at another node. A left or a crossing rated RATER_GAP_LEVELS or more above every road
    the movement meets (`Junction.met_level`) is another road's, read at an outlying node of
    the junction, and has no rating either."""
    if junction.meets_top is False:
        return "along" if junction.movement is Movement.STRAIGHT else None
    move = _rater_move(junction)
    if move in ("left", "cross") and _not_this_movement(junction, move):
        return None
    return move


def _not_this_movement(junction: Junction, move: str) -> bool:
    """Whether the raters' `move` at the junction is rated RATER_GAP_LEVELS or more above
    every road the movement meets (`Junction.met_level`): another road's left or crossing,
    read at a node of the same junction. The model prices it by the roads it meets."""
    if junction.met_level is None or junction.rater is None:
        return False
    level = junction.rater.level(move)
    return level is not None and level - junction.met_level >= RATER_GAP_LEVELS


def _rater_move(junction: Junction) -> str | None:
    if junction.movement is Movement.LEFT:
        return "left"
    if junction.movement is not Movement.STRAIGHT:
        return None
    rider = junction.incoming.level
    if not junction.continues and junction.outgoing.level > rider:
        # Straight on onto a busier road from a side street meets its traffic as a crossing.
        return "cross"
    others = [r.level for r in junction.crossed if r.tier is not None]
    if not others:
        return "along"
    # Riding on past side streets quieter than the rider's road, or no busier where the
    # rider stays on the same road, is riding along it; a road as busy, met from another,
    # is crossed (the brief: "When two roads are alike, rate the harder").
    busiest = max(others)
    return "along" if rider > busiest or (junction.continues and rider >= busiest) else "cross"


# --- Flashing beacons mapped as signals ----------------------------------------
#
# The owner, 2026-10-20, at Connecticut Ave (MD 185) and Baltimore St, Kensington: "a
# traffic light that's a blinking red against free flowing traffic. It wasn't
# passable." OSM maps the junction with a signal; MDOT SHA lists the device there as a
# Warning Beacon, not a Traffic Control Signal. A beacon stops nobody on the main road
# (flashing yellow) and tells the side street to stop (flashing red): the junction is a
# two-way stop. So a junction priced as signalised whose node is within BEACON_MATCH_M
# of a known beacon (`core.flashing_signals`: the owner's list and MDOT SHA's beacons)
# is priced with no signal: the busier road keeps priority and the rider crossing it is
# on the stopped side (`crossing_ft`, `Control.NONE`).
#
# The reach in which the junction model takes a signal for the junction's own
# (`trace_junctions.APPROACH_M`, 98 ft): a divided road's far carriageway node, or a
# stop line, within it reads the beacon's flag, so it is the beacon's too.
BEACON_MATCH_M = 30.0


@dataclass(frozen=True)
class Beacon:
    """A known flashing beacon at a junction mapped as signalised."""

    id: int
    lon: float
    lat: float


# BEACON_MATCH_M as degrees of latitude, with room: a cheap test before the distance.
_BEACON_DEG = BEACON_MATCH_M / 100_000.0


def beacons_near(points: Sequence[tuple[float, float]], beacons: Sequence[Beacon]) -> list[Beacon]:
    """The beacons within reach of the box round `points` (lon, lat): a route meets a few
    of a state's beacons at most, so each junction is then matched against those only."""
    if not points or not beacons:
        return []
    lons = [p[0] for p in points]
    lats = [p[1] for p in points]
    # A degree of longitude is shorter than one of latitude: twice the margin covers 60 N.
    lon_margin = 2 * _BEACON_DEG
    return [
        b
        for b in beacons
        if min(lats) - _BEACON_DEG <= b.lat <= max(lats) + _BEACON_DEG
        and min(lons) - lon_margin <= b.lon <= max(lons) + lon_margin
    ]


def beacon_at(lon: float, lat: float, beacons: Sequence[Beacon]) -> Beacon | None:
    """The beacon nearest (lon, lat) within BEACON_MATCH_M, or None."""
    best, best_m = None, BEACON_MATCH_M
    for beacon in beacons:
        if abs(beacon.lat - lat) > _BEACON_DEG:
            continue
        m = haversine(Point(lon, lat), Point(beacon.lon, beacon.lat))
        if m <= best_m:
            best, best_m = beacon, m
    return best


def rating_at(lon: float, lat: float, ratings: Sequence[Rating]) -> Rating | None:
    """The rating nearest (lon, lat) within RATING_MATCH_M, or None."""
    best, best_m = None, RATING_MATCH_M
    for rating in ratings:
        m = haversine(Point(lon, lat), Point(rating.lon, rating.lat))
        if m <= best_m:
            best, best_m = rating, m
    return best


class Movement(StrEnum):
    LEFT = "left"
    STRAIGHT = "straight"
    RIGHT = "right"


class Control(StrEnum):
    """Who has the right of way at a junction, from the rider's approach."""

    SIGNAL = "signal"
    # The rider's approach faces a stop or yield sign.
    STOP = "stop"
    # The cross traffic faces a stop sign and the rider's road is free-flowing.
    CROSS_STOP = "cross_stop"
    # Stop signs on every approach.
    ALL_STOP = "all_stop"
    # Nothing known: no signal and no sign in the data.
    NONE = "none"


# The controls where the rider gives way to traffic no signal stops (`time_factor`).
GIVE_WAY_CONTROLS = frozenset({Control.STOP, Control.NONE})


@dataclass(frozen=True)
class Road:
    """What the model knows about one road at a junction. Everything but the
    tier may be unknown: the segment table has the speed and lanes from the
    first rebuild after this model, and a count only where one reached."""

    tier: int | None
    speed_mph: float | None = None
    lanes: int | None = None  # through lanes per direction
    oneway: bool | None = None
    aadt: int | None = None
    # The road's names as the router has them (lower case), or "way <id>"
    # where it has none: a divided road's two carriageways share them.
    names: frozenset[str] = frozenset()
    # The names as mapped ("MacArthur Boulevard"), for saying; `names` are keys.
    display: tuple[str, ...] = field(default=(), compare=False)
    # The OSM ways of it at the junction (a carriageway's, where it is one).
    ways: frozenset[int] = frozenset()
    # The speed the classifier assumed where none is posted (the jurisdiction's
    # statutory default; `cost_speed`), and whether the road lies in a Census
    # urban area (`time_factor` at night). None on a table built before them.
    default_speed_mph: float | None = field(default=None, compare=False)
    urban: bool | None = field(default=None, compare=False)
    # The road carries a painted bike lane (`facility.Facility.LANE`) on the segment table:
    # riding straight on along it past a busy road costs RIGHT_HOOK_FT.
    painted_lane: bool = field(default=False, compare=False)
    # A half step (OWNER-DECISIONS 441i-441l, 461a): the road is half a level above `tier`.
    # Its base costs are the midpoints of its two levels' (`_table`); an on/off rule
    # takes the cautious side, so 2.5 is busy.
    half: bool = False
    # The road is closed to cars at the ride's time (its tier reads 1): no traffic to wait for.
    car_free: bool = field(default=False, compare=False)
    # Where the junction reads the road by its traffic (`by_traffic`), the tier the map
    # gives it, which the event still names; None where it is `tier`.
    map_tier: int | None = field(default=None, compare=False)
    # And whether the map gives it a half step there (`map_tier`'s `half`).
    map_half: bool = field(default=False, compare=False)

    @property
    def level(self) -> float:
        """The tier as a number, half step included (0 where unknown)."""
        if self.tier is None:
            return 0.0
        return self.tier + (0.5 if self.half and self.tier < 5 else 0.0)

    @property
    def busy(self) -> bool:
        return self.tier is not None and self.level >= BUSY_TIER - 0.5


@dataclass(frozen=True)
class Junction:
    """One node of the traced route, with the roads that meet there."""

    m: float
    lon: float
    lat: float
    movement: Movement
    incoming: Road
    outgoing: Road
    crossed: tuple[Road, ...] = ()
    control: Control = Control.NONE
    # The route crosses a slip lane's path here (item 195; which movements do
    # is `core.junctions.crossed_links`).
    slip_lane: bool = False
    # The route crosses by a mapped crossing way (a trail crossing a road).
    marked_crossing: bool = False
    # The route arrives or leaves on a path, trail, cycletrack or sidewalk.
    path_crossing: bool = False
    # A point on the edge the route arrives by, which a re-plan excludes to
    # make the router approach another way (`core.refine`).
    approach: tuple[float, float] | None = None
    # A point on the edge the route leaves by, excluded to close this movement alone.
    leave: tuple[float, float] | None = None
    # The turn channels and ramps that join here (other than the route's own).
    links: tuple[Road, ...] = ()
    # Whether the router's answer for the node was found (`core.junctions`);
    # where it was not, nothing crosses and the control is unknown.
    located: bool = True
    # The rider goes straight on and stays on the same road: the same way, or
    # a way with a name in common. Its tier changing here is not "joining" it
    # (review r2, SHOULD_FIX 1).
    continues: bool = False
    # An approved rider rating of the junction (`Rating.level`, 2 to 4), which
    # sets its cost and colour (OWNER-DECISIONS 232); None: the model's own.
    rating: int | None = None
    # The map has a signal here, but it is a flashing beacon (`with_beacons`): priced
    # with no signal, and said so.
    beacon: bool = False
    # The route enters a roundabout here, and the movement its ride round the ring makes
    # (`trace_junctions.RawJunction.ring_movement`, `ROUNDABOUT_FACTOR_ONTO`); None
    # elsewhere.
    ring_movement: Movement | None = None
    # The raters' reading of the junction's node (`with_raters`), None where not rated.
    rater: RaterRating | None = field(default=None, compare=False)
    # Whether the movement meets the busiest road at the node, by the map's levels (its own
    # roads in or out, or a road on either side of its crossing); None where not read or the
    # rider's own road is unknown. The raters rate a junction's crossing and left about that
    # road (the junction brief: "`left`: turning left off or onto the busiest road"), so a
    # movement that does not meet it is not the one they rated (`rater_move`).
    # False too for a left where no road meets the node at all.
    meets_top: bool | None = field(default=None, compare=False)
    # The busiest of the roads the movement meets at the node, by the map's levels (its own
    # roads in or out, and straight on a road either side of its crossing), paths and the
    # rider's own path or sidewalk left out; None where not read (`core.junctions`). A rating
    # RATER_GAP_LEVELS or more above it is not this movement's (`rater_move`).
    met_level: float | None = field(default=None, compare=False)


@dataclass(frozen=True)
class Event:
    """A junction that costs the rider something, and what to tell them."""

    m: float
    lon: float
    lat: float
    kind: str
    movement: Movement
    control: Control
    cost_ft: float
    severity: str | None
    reason: str
    crossed_tier: int | None
    # Never drawn: below the flag thresholds, or a neighbourhood stop.
    flagged: bool
    approach: tuple[float, float] | None = None
    # A Mass Ride's colour is the road's tier, which a merge leaves alone.
    group_severity: bool = False
    # The road the event is about (its names), for counting a divided road's
    # two carriageways once (`merge_nearby`).
    road_names: frozenset[str] = frozenset()
    # A point on the edge the route leaves by (`Junction.leave`).
    leave: tuple[float, float] | None = field(default=None, compare=False)
    # The same names as mapped ("MacArthur Boulevard"), in the router's order:
    # for saying, where `road_names` are lower-case keys for matching.
    road_display: tuple[str, ...] = field(default=(), compare=False)
    # The most this event may be drawn as, whatever its cost (a marked
    # crossing with no signal mapped: orange, item 185).
    max_severity: str | None = None
    # The road's ways at the junction and whether it is one-way there: a
    # divided road's two carriageways are two one-way roads of different ways
    # with a name in common (`merge_nearby`).
    road_ways: frozenset[int] = frozenset()
    road_oneway: bool | None = None
    # A divided road's carriageways crossed as one (`_one_road`): each is one-way, but
    # the road has two approaches to hold, so a Mass Ride's corkers count it as two-way
    # (PLAN item 139). `road_oneway` keeps its meaning for the junction costs.
    road_divided: bool = False
    # A Mass Ride's signalized crossings that run within GROUP_WITHIN_M of one
    # another are one group, numbered from 1 in route order (`number_groups`;
    # items 233 and 234). None: not in a group, and always None off a Mass Ride.
    group: int | None = None
    # The riders' rating that set this event's cost and colour (2 to 4), or None.
    rating: int | None = None
    # The cost read a speed the map did not give (the statutory default, or the
    # 45 mph stopgap; `cost_speed`): for the debug list; never said to a rider.
    assumed_speed: bool = field(default=False, compare=False)
    # The ride-time factor that was applied (`time_factor`, 468a, 469c-469e).
    time_factor: float = field(default=1.0, compare=False)
    # The road's through lanes per direction there, where known (`Road.lanes`): a Mass
    # Ride's corkers hold one an approach lane where no signal holds the cross traffic
    # (PLAN item 139's per-lane rule; the chart counts them, `corkersFor`).
    road_lanes: int | None = field(default=None, compare=False)
    # The ride's setting (`routemaker.ridetime`: "weekday_rush", "weekend" or
    # "night") where it changed this event's cost, so the planner can say so in
    # words (468a: "rush hour"); None where the cost is the hour-free one: off-peak,
    # no setting, a cap that held either way, a quiet-street stop or a rated junction.
    time_band: str | None = field(default=None, compare=False)
    # The cost this event would have with no ride time (same caps), or None where it
    # is `cost_ft`: carried through a refuge credit and a merge, so a merged event
    # names the ride time only where the hour moved the merged cost too.
    untimed_ft: float | None = field(default=None, compare=False)
    # A merged event only (`merge_nearby`): whether every red event in it is red for the
    # ride time's general factor alone (`red_by_the_hour`); None on an event of its own.
    hour_red: bool | None = field(default=None, compare=False)
    # The junction's mapped signal is a flashing beacon (`Junction.beacon`).
    beacon: bool = field(default=False, compare=False)
    # The crossed road is a half step above `crossed_tier` on the map (2.5, 3.5, 4.5).
    crossed_half: bool = field(default=False, compare=False)
    # The raters' level, or our trained model's, that set this event's cost (`rater_event`),
    # or None; `shown_level` is the one to show.
    rater_level: float | None = field(default=None, compare=False)
    # The movement that level is for (`RATER_MOVES`) and the raters' whole reading of the
    # junction, for the junction panel's three lines (the owner, 2026-11-15: "The junction
    # should be clickable"); None where no rating set the cost.
    rater_move: str | None = field(default=None, compare=False)
    rater: RaterRating | None = field(default=None, compare=False)
    # The points of the junction's nodes the model reads as signalised (its control
    # SIGNAL, shared across the junction's nodes: `share_controls`), and of every node
    # merged into it (`merge_nearby`): the junction-delay model times a wait there as a
    # signal's, where the trace shows none on the rider's own approach (hunt J5,
    # `routemaker.junction_delay`, `signal_points`).
    signals: tuple[tuple[float, float], ...] = field(default=(), compare=False)
    # Of `signals`, the points where a road crossed or joined there has SIGNAL_BIG_LANES
    # lanes or more in all or a speed of SIGNAL_BIG_MPH or more (`big_road`): outside the
    # major cities the junction-delay model times such a signal as a big road's
    # (`routemaker.junction_delay.SUBURBAN_BIG_SIGNAL_S`; the owner, 2026-11-08).
    big_signals: tuple[tuple[float, float], ...] = field(default=(), compare=False)
    # Of `signals`, the points where the rider's own road (the one they arrive on, and the
    # one they leave on where it goes on) is a big one by the same reading: the
    # junction-delay model times the signal by the busiest road there, the rider's own
    # included, but the suburban 45 s red stays for crossing or joining a big road
    # (`routemaker.junction_delay._busiest`; the signal review of 2026-11-08: a 4-lane or
    # 40 mph secondary ridden along had counted as a secondary road).
    own_big_signals: tuple[tuple[float, float], ...] = field(default=(), compare=False)
    # By point of `signals`, how many feet more the junction would cost with a stop sign on
    # the rider's approach in place of its signal (`stop_extra_ft`): a crossing read as
    # needing a beg button is held below a stop sign across the same road (the owner,
    # 2026-11-08: "still not as bad as a stop sign across the same road").
    stop_extra: tuple[tuple[tuple[float, float], float], ...] = field(default=(), compare=False)
    # The points of the junction's nodes the model reads as an all-way stop (`_with_signal`),
    # and of every node merged into it: the junction-delay model times a stop there, not the
    # wait for a gap (`routemaker.junction_delay.waits`, `all_way_points`).
    all_way: tuple[tuple[float, float], ...] = field(default=(), compare=False)


def shown_level(event: object | None) -> float | None:
    """The raters' level an event is shown as rated at, or None: where our trained model gave
    the level (`RaterRating.by_model`), it sets the cost and the colour alone and the junction
    is shown as estimated."""
    if getattr(getattr(event, "rater", None), "by_model", False):
        return None
    return getattr(event, "rater_level", None)


def _untimed(event: Event) -> float:
    return event.cost_ft if event.untimed_ft is None else event.untimed_ft


def red_by_the_hour(event: Event) -> bool:
    """Whether a red-level junction is red only for the ride time's general factor (rush
    hour's x1.25, TIME_FACTORS): with no ride time its cost is under RED_MIN_FT. So a rated
    3.5 signal (2,800 ft, 3,500 ft at rush hour) is, and so is a merged event whose red
    events all are. Never the owner's rush-hour rule for a gap-wait on an LTS 4 road with no
    signal (UNSIGNALISED_RUSH_FACTOR and its floor, 2026-10-23: "essentially impassable"):
    that is the junction's own stress at that hour. A riders' rating (`rated`) has no hour.
    Read by the planner's avoidance passes (`core.refine.avoidance_severity`); it changes no
    cost and no colour."""
    merged = getattr(event, "hour_red", None)
    if merged is not None:
        return merged
    untimed = getattr(event, "untimed_ft", None)
    if untimed is None or untimed >= RED_MIN_FT:
        return False
    return (
        event.cost_ft >= RED_MIN_FT
        and getattr(event, "time_factor", 1.0) < UNSIGNALISED_RUSH_FACTOR
    )


def movement_of(heading_in: float, heading_out: float) -> Movement:
    """Left, straight or right, from the compass heading the rider arrives on
    and the one they leave on. A right turn is a clockwise change."""
    turn = (heading_out - heading_in + 540.0) % 360.0 - 180.0
    if abs(turn) <= STRAIGHT_MAX_DEG:
        return Movement.STRAIGHT
    return Movement.RIGHT if turn > 0 else Movement.LEFT


def _band(value: float, bands: tuple[tuple[float, float], ...], above: float) -> float:
    for limit, factor in bands:
        if value <= limit:
            return factor
    return above


def severe(road: Road) -> bool:
    return (road.tier or 0) >= SEVERE_MIN_TIER


def cost_speed(road: Road) -> float | None:
    """The speed the cost reads: the map's, else the jurisdiction's statutory
    default (469, `Road.default_speed_mph`), else for an LTS 4 / Avoid road the
    stopgap 45 mph. For cost only; never said."""
    if road.speed_mph is not None:
        return road.speed_mph
    if road.default_speed_mph is not None:
        return road.default_speed_mph
    return UNKNOWN_SPEED_SEVERE_MPH if severe(road) else None


def speed_assumed(road: Road) -> bool:
    """Whether the cost read a speed the map did not give (`cost_speed`)."""
    return road.speed_mph is None and cost_speed(road) is not None


def scale(road: Road, stopped_side: bool) -> float:
    """The crossed road's speed, width, volume and rurality, as a multiplier on
    the tier's base cost. Unknown inputs are 1.0, not guessed, except an LTS 4 /
    Avoid road's speed (`cost_speed`). The severe tier (LTS 4, Avoid) scales
    more steeply and counts rurality on any movement (468)."""
    hard = severe(road)
    factor = 1.0
    speed = cost_speed(road)
    if speed is not None:
        if hard:
            factor *= _band(speed, SEVERE_SPEED_FACTORS, SEVERE_SPEED_FACTOR_FASTER)
        else:
            factor *= _band(speed, SPEED_FACTORS, SPEED_FACTOR_FASTER)
        # A speed the law assumes is no sign of a rural road inside a town.
        rural = road.speed_mph is not None or road.urban is not True
        if (stopped_side or hard) and speed >= RURAL_SPEED_MPH and rural:
            factor *= RURAL_FACTOR
    if road.lanes is not None:
        if hard:
            factor *= SEVERE_LANE_FACTORS.get(road.lanes, SEVERE_LANE_FACTOR_WIDER)
        else:
            factor *= LANE_FACTORS.get(road.lanes, LANE_FACTOR_WIDER)
    if road.aadt is not None:
        factor *= _band(float(road.aadt), VOLUME_FACTORS, VOLUME_FACTOR_BUSIER)
    return factor


def _tier(road: Road) -> int:
    """The tier a busy road's table is read at (4 stands for 5 as well)."""
    return min(max(road.tier or BUSY_TIER, BUSY_TIER), 5)


def _table(table: dict[int, float], road: Road) -> float:
    """A busy road's base value from a table by tier. A half step takes the midpoint of
    its two levels' values (461a: 2.5 is half of LTS 3's, since LTS 2 costs nothing
    here; 3.5 between LTS 3's and LTS 4's; 4.5 as LTS 4, which equals Avoid's here)."""
    if road.half and road.tier is not None and 2 <= road.tier <= 4:
        low = table.get(road.tier, 0.0) if road.tier >= BUSY_TIER else 0.0
        return (low + table[min(road.tier + 1, 5)]) / 2
    return table[_tier(road)]


def crossing_ft(
    road: Road, control: Control, rider_tier: float | None, rider_read: bool = True
) -> float:
    """Straight across `road` (busy) from the rider's road.

    The big cost is the STOPPED side against free-flowing traffic; at a signal
    it is much lower; on the free-flowing road, through a junction where the
    cross traffic stops, it is small (items 165 and 169)."""
    if control is Control.SIGNAL:
        return _table(SIGNALISED_CROSSING_FT, road)
    if control is Control.ALL_STOP:
        return ALL_WAY_STOP_FT
    # The rider's own road has priority: it is the busier road, or the cross
    # traffic is the one facing the sign.
    if control is Control.CROSS_STOP:
        return PRIORITY_SIDE_FT
    if (
        control is Control.NONE
        and rider_tier is not None
        and _rider_busier(rider_tier, road, rider_read)
    ):
        return PRIORITY_SIDE_FT
    return min(_table(STOPPED_CROSSING_FT, road) * scale(road, stopped_side=True), MAX_CROSSING_FT)


def merge_ft(road: Road, control: Control = Control.NONE) -> float:
    """Lanes the rider must cross to reach the left-turn position, priced by the
    road (468): per lane, by tier, rising with speed from 40 mph. At a signal
    capped at a box turn (item 167). `road.lanes` is lanes per direction."""
    lanes = road.lanes if road.lanes is not None else ASSUMED_LANES.get(_tier(road), 1)
    speed = cost_speed(road)
    rise = MERGE_SPEED_FLOOR
    if speed:
        rise = max(rise, _band(speed, SEVERE_SPEED_FACTORS, SEVERE_SPEED_FACTOR_FASTER))
    feet = max(lanes - 1, 0) * MERGE_MILES_PER_LANE[_tier(road)] * FEET_PER_MILE * rise
    return min(feet, BOX_TURN_CAP_FT) if control is Control.SIGNAL else feet


def left_from_ft(road: Road, control: Control) -> float:
    """A left turn off a busy road: across its oncoming lanes (none on a
    one-way) and over its other lanes to the left-turn position. At a signal
    never more than the box turn the rider can make instead (item 186)."""
    oncoming = 0.0 if road.oneway else _table(LEFT_ACROSS_ONCOMING_FT, road)
    if oncoming:
        oncoming *= scale(road, stopped_side=False)
        if control is Control.SIGNAL:
            oncoming *= SIGNALISED_LEFT_FACTOR
    total = oncoming + merge_ft(road, control)
    if control is Control.SIGNAL:
        total = min(total, BOX_TURN_CAP_FT)
    return min(total, MAX_CROSSING_FT)


def slip_ft(control: Control) -> float:
    return SLIP_LANE_FT * (SIGNALISED_SLIP_FACTOR if control is Control.SIGNAL else 1.0)


def cost_of(junction: Junction) -> tuple[float, str, Road | None]:
    """The cost in feet of one junction, what kind it is, and the busy road it
    is about (None for a neighbourhood junction)."""
    j = junction
    cost, kind, about = 0.0, "neighbourhood", None

    def take(value: float, label: str, road: Road | None) -> None:
        nonlocal cost, kind, about
        if value > cost:
            cost, kind, about = value, label, road

    if j.incoming.busy and j.movement is not Movement.STRAIGHT:
        # Turning off a busy road: a left crosses its oncoming traffic and its
        # lanes; a right is only a deceleration (item 166).
        if j.movement is Movement.LEFT:
            take(left_from_ft(j.incoming, j.control), "left_from", j.incoming)
        else:
            take(RIGHT_FROM_BUSY_FT, "right_from", j.incoming)
    # A turn off one busy road onto another from the stopped side: onto a
    # busier road, or with a stop or yield sign on the rider's approach (review
    # r1, B3: Flanders Ave, LTS 3 with a stop, left onto Strathmore Ave, LTS 3,
    # is the stopped side's left, 1,800 ft, not the free-flowing side's 600).
    turning_from_busy_onto = (
        j.incoming.busy
        and j.movement is not Movement.STRAIGHT
        and (j.outgoing.level > j.incoming.level or j.control is Control.STOP)
    )
    if j.outgoing.busy and not j.continues and (not j.incoming.busy or turning_from_busy_onto):
        # Entering a busy road from a quieter one, or from the stopped side:
        # the stopped side's crossing cost, by the movement.
        factor = MOVEMENT_FACTOR_ONTO[j.movement.value]
        base = crossing_ft(j.outgoing, j.control, _rider(j.incoming), _read(j.incoming))
        take(min(base * factor, MAX_CROSSING_FT), f"{j.movement.value}_onto", j.outgoing)
    if j.ring_movement is not None and j.outgoing.busy:
        # Round a busy roundabout from its entry (`ROUNDABOUT_FACTOR_ONTO`).
        value = crossing_ft(j.outgoing, j.control, None)
        value *= ROUNDABOUT_FACTOR_ONTO[j.ring_movement.value]
        take(min(value, MAX_CROSSING_FT), f"{j.ring_movement.value}_onto", j.outgoing)
    for road in (r for r in j.crossed if r.busy):
        if j.movement is Movement.STRAIGHT:
            value = crossing_ft(road, j.control, _rider(j.incoming), _read(j.incoming))
            if marked_unsignalised(j):
                value *= MARKED_CROSSING_FACTOR
            # On a busy road of its own the rider only meets a side street's
            # conflict: priority side, small (item 169).
            take(
                value,
                "along" if j.incoming.busy and value <= PRIORITY_SIDE_FT else "crossing",
                road,
            )
        elif j.movement is Movement.LEFT and not j.incoming.busy and not j.outgoing.busy:
            # A left from a quiet street across one busy road to a quiet one beyond.
            value = crossing_ft(road, j.control, _rider(j.incoming), _read(j.incoming))
            value *= MOVEMENT_FACTOR_ONTO["left"]
            take(min(value, MAX_CROSSING_FT), "left_across", road)
    if j.slip_lane:
        # About the busiest road the channel leaves or joins.
        roads = [r for r in (j.incoming, j.outgoing, *j.crossed, *j.links) if r.busy]
        busiest = max(roads, key=lambda r: r.level) if roads else None
        take(slip_ft(j.control) if busiest else 0.0, "slip_lane", busiest)
    if j.movement is Movement.STRAIGHT and j.incoming.painted_lane and not j.incoming.car_free:
        # Straight on along a painted lane past a busy road: cars turn across the lane
        # (`RIGHT_HOOK_FT`), on top of the junction's other cost.
        hooks = [r for r in (*j.crossed, *j.links) if r.busy and not r.car_free]
        if hooks:
            if about is None:
                kind, about = "right_hook", max(hooks, key=lambda r: r.level)
            cost += RIGHT_HOOK_FT
    if about is None and not j.incoming.busy and not j.outgoing.busy:
        # Quiet street meets quiet street: a stop sign here is the owner's
        # "rolls through when safe", priced near zero.
        cost = NEIGHBOURHOOD_STOP_FT if j.control in {Control.STOP, Control.ALL_STOP} else 0.0
    return cost, kind, about


def _read(road: Road) -> bool:
    """Whether the rider's road can be read by its traffic (`traffic_level`)."""
    return traffic_level(road) is not None


def _rider_busier(rider: float, road: Road, rider_read: bool) -> bool:
    """Whether the rider's road outranks `road` for the right of way. Both are read by their
    traffic; where the rider's road cannot be (no posted speed on a narrow road), a tie
    with a road only its traffic raised goes to the rider, as the map has it, so an unposted
    LTS 3 road does not give way to a bike-lane side street its traffic lifted to LTS 3
    (v0.16.0 release review). A road whose traffic outranks the rider's still does."""
    if rider > road.level:
        return True
    if rider_read or rider < road.level or road.map_tier is None:
        return False
    return rider > road.map_tier + (0.5 if road.map_half and road.map_tier < 5 else 0.0)


def _rider(road: Road) -> float | None:
    """The rider's road's level for the priority test, half step included."""
    return None if road.tier is None else road.level


def marked_unsignalised(junction: Junction) -> bool:
    """A trail crossing with no signal mapped there (no flag at all, or a stop
    or yield on the rider's side): the route crosses by a mapped crossing way,
    or arrives or leaves on a path, trail, cycletrack or sidewalk (item 185:
    "Trail crossings whose signal is not mapped cap at orange")."""
    trail = junction.marked_crossing or junction.path_crossing
    return trail and junction.control in {Control.NONE, Control.STOP}


def calm_miles(cost_ft: float) -> float:
    """A cost in calm miles (467): feet of quiet riding over 5,280."""
    return cost_ft / FEET_PER_MILE


def calm_text(cost_ft: float) -> str:
    """ "0.55 calm mi (0.88 calm km)": US units first, metric in brackets."""
    miles = calm_miles(cost_ft)
    return f"{miles:.2f} calm mi ({miles * KM_PER_MILE:.2f} calm km)"


def severity_of(cost_ft: float) -> str | None:
    if cost_ft >= RED_MIN_FT:
        return RED
    if cost_ft >= ORANGE_MIN_FT:
        return ORANGE
    return None


# Severities in order, for "no more than" and "the worst of".
_RANK = {None: 0, ORANGE: 1, RED: 2}


def _at_most(severity: str | None, cap: str | None) -> str | None:
    if cap is None or _RANK[severity] <= _RANK[cap]:
        return severity
    return cap


def _worst(severities) -> str | None:
    return max(severities, key=lambda s: _RANK[s], default=None)


def _lanes_total(road: Road) -> int | None:
    if road.lanes is None:
        return None
    return road.lanes if road.oneway else road.lanes * 2


# What a road is called where nothing but its tier is known: the stress map
# legend's own words ("Heavy or fast traffic", "Legal, but best avoided").
TIER_NOUNS = {
    3: "busy road (LTS 3)",
    4: "heavy-traffic road (LTS 4)",
    5: "road best avoided (Avoid)",
}
# A half step is said as the route's spans say it (2026-10-30: "LTS 3.5"), by the
# lower level's noun except 2.5, the first level counted busy (`Road.busy`).
HALF_TIER_NOUNS = {
    2: "busy road (LTS 2.5)",
    3: "busy road (LTS 3.5)",
    4: "heavy-traffic road (LTS 4.5)",
}


def describe_road(road: Road | None) -> str:
    """ "4-lane 35 mph (56 km/h) road", or what is known of one. Only what the
    classifier read from the map or an agency is stated: an assumed speed or
    lane count is never stored (`routemaker.stress`), so it is never said."""
    if road is None:
        return "road"
    parts = []
    lanes = _lanes_total(road)
    if lanes:
        parts.append(f"{lanes}-lane")
    if road.speed_mph:
        kmh = round(road.speed_mph * KMH_PER_MPH)
        parts.append(f"{round(road.speed_mph)} mph ({kmh} km/h)")
    if not parts and road.half and road.tier in HALF_TIER_NOUNS:
        return HALF_TIER_NOUNS[road.tier]
    if not parts and road.tier in TIER_NOUNS:
        return TIER_NOUNS[road.tier]
    parts.append("road")
    return " ".join(parts)


def _article(text: str) -> str:
    return "an" if text[:1] in "aeiou8" or text.startswith(("11-", "18-")) else "a"


CONTROL_WORDS = {
    Control.SIGNAL: "traffic signal",
    Control.STOP: "stop sign on your side",
    Control.CROSS_STOP: "cross traffic stops",
    Control.ALL_STOP: "all-way stop",
    # Nothing in the data: there may be a signal the map does not have. One
    # wording for road junctions and trail crossings alike: item 185's "signal
    # not mapped" is the same fact, and review r2 asked for one phrase.
    Control.NONE: "no signal mapped",
}
# A junction whose mapped signal is a flashing beacon (`Junction.beacon`).
BEACON_WORDS = "flashing light, not a signal"

KIND_WORDS = {
    "crossing": "Crossing",
    "left_onto": "Left turn onto",
    "right_onto": "Right turn onto",
    "straight_onto": "Joining",
    "left_across": "Left turn across",
    "left_from": "Left turn across",
    "right_from": "Right turn off",
    "along": "Side streets along",
    # The route crosses the slip lane's path (item 195), so the words say so
    # (review r3: "beside" read as riding past it).
    "slip_lane": "Crossing a slip lane off",
    "right_hook": "Turning cars across your bike lane into",
}


def _reason_es(kind: str, road: Road | None, controls: list[str]) -> str:
    """`reason_of` in Spanish: the kind, the road and the control, each a phrase of its own.
    Its first comma stays the one before the control, where the app breaks the line
    (lib/intersectionMarkers.ts `textLines`)."""
    lanes = _lanes_total(road) if road else None
    speed = round(road.speed_mph) if road and road.speed_mph else None
    if lanes or speed:
        parts = [f"{'1' if lanes == 1 else '{n}'}-lane"] if lanes else []
        parts += ["{speed}"] if speed else []
        kmh = round((road.speed_mph or 0) * KMH_PER_MPH)
        noun = lang.es(f"a {' '.join(parts)} road", n=lanes, speed=f"{speed} mph ({kmh} km/h)")
    else:
        noun = describe_road(road)
        noun = lang.es(f"{_article(noun)} {noun}")
    return ", ".join([lang.es(f"{kind} {{road}}", road=noun), *map(lang.es, controls)])


def reason_of(kind: str, road: Road | None, control: Control, beacon: bool = False) -> str:
    """The sentence a click on the marker shows, in US units first (the
    owner's example: "Left turn across 4-lane 35 mph road, no signal")."""
    if lang.spanish():
        controls = [CONTROL_WORDS[control]] if control is not Control.NONE or not beacon else []
        controls += [BEACON_WORDS] if beacon else []
        return _reason_es(KIND_WORDS.get(kind, "Junction with"), road, controls)
    noun = describe_road(road)
    words = CONTROL_WORDS[control]
    if beacon:
        # The map's signal is a flashing beacon (`with_beacons`): said in place of "no
        # signal mapped", or beside the signs.
        words = BEACON_WORDS if control is Control.NONE else f"{words}, {BEACON_WORDS}"
    return f"{KIND_WORDS.get(kind, 'Junction with')} {_article(noun)} {noun}, {words}"


# --- Half steps at a junction (the owner, 2026-10-31) -------------------------
#
# A half-step road's base costs are the midpoints of its two levels' (`_table`, 461a),
# but the weights that switch on at a whole level do not split: the severe tier's speed
# and lane factors, the unsignalised rush-hour factor and its gap-wait floor, the 45 mph
# stopgap and the merge's assumed lanes all start at LTS 4 (`severe`), so a 3.5 road took
# LTS 3's and sat about a third of the way to LTS 4 at rush hour, not half. The owner,
# 2026-10-31, picked "Midpoint fix plus wording": a junction whose cost is about a 2.5 or
# 3.5 road costs the midpoint of the junction's whole cost, ride time included, with that
# road read at the level below and at the level above. 4.5 stays LTS 4's (461a: as LTS 4,
# which equals Avoid's at a junction). Only roads at the cost's road's own half step are
# split, so the rider's own different half step still decides who has the right of way. A
# 2.5 road's fixed costs (an all-way stop, a priority-side pass, a right off it) halve with
# it, since LTS 2 costs nothing here. The time factor reported is the two readings' mean.
SPLIT_HALF_TIERS = frozenset({2, 3})


def _whole(junction: Junction, about: Road, up: bool) -> Junction:
    """The junction with `about` read as a whole level, the one below it or above, and with
    it every road at the same half step (the rider's own included), so two 3.5 roads stay
    level with each other and neither gains the right of way in one reading only."""
    step = 1 if up else 0

    def swap(road: Road) -> Road:
        if road.half and road.tier == about.tier:
            return replace(road, tier=(road.tier or 0) + step, half=False)
        return road

    return replace(
        junction,
        incoming=swap(junction.incoming),
        outgoing=swap(junction.outgoing),
        crossed=tuple(swap(r) for r in junction.crossed),
        links=tuple(swap(r) for r in junction.links),
    )


def _timed(junction: Junction, when: str | None, floors: bool) -> tuple[float, float, float]:
    """A junction's cost at the ride time, its cost with no ride time (same caps) and the
    time factor applied: 0 for a quiet-street junction (LTS 2 costs nothing here, 461a).
    `floors`: the gap-wait floor and the signalised left's box-turn cap apply too."""
    cost, kind, about = cost_of(junction)
    if kind == "neighbourhood" or about is None:
        return 0.0, 0.0, 1.0
    # 468a, 469c-469e: a busy-road junction costs more at rush hour, less at the
    # weekend and at night.
    # Rush hour's x2 only where the rider waits for a gap (J4-2, the owner 2026-11-09).
    factor = time_factor(when, about.urban, junction.control, severe(about), kind)
    untimed = min(cost, MAX_CROSSING_FT)
    cost = min(cost * factor, MAX_CROSSING_FT)
    if not floors:
        return cost, untimed, factor
    gap_wait = (
        when == ridetime.WEEKDAY_RUSH
        and severe(about)
        and junction.control in GIVE_WAY_CONTROLS
        and kind in GAP_WAIT_KINDS
    )
    if gap_wait:
        # Rarely an opening at rush hour: never less than ten minutes' riding (a divided
        # road's median refuge still takes its credit when the carriageways merge).
        cost = max(cost, UNSIGNALISED_RUSH_MIN_FT)
    if kind == "left_from" and junction.control is Control.SIGNAL:
        # The box turn is the way out at any hour (468: "box-turn cap at
        # signals"), so rush hour cannot lift a signalised left above it.
        cost = min(cost, BOX_TURN_CAP_FT)
        untimed = min(untimed, BOX_TURN_CAP_FT)
    return cost, untimed, factor


def priced(
    junction: Junction, about: Road, when: str | None, floors: bool = True
) -> tuple[float, float, float]:
    """`_timed`, with a 2.5 or 3.5 road the cost is about priced at the midpoint of the
    junction read with it a level below and a level above (`SPLIT_HALF_TIERS`)."""
    if not (about.half and about.tier in SPLIT_HALF_TIERS):
        return _timed(junction, when, floors)
    low = _timed(_whole(junction, about, up=False), when, floors)
    high = _timed(_whole(junction, about, up=True), when, floors)
    cost = (low[0] + high[0]) / 2
    untimed = (low[1] + high[1]) / 2
    return cost, untimed, (low[2] + high[2]) / 2


def assess(junction: Junction, group: bool = False, when: str | None = None) -> Event | None:
    """The event at one junction, or None where there is nothing to say.

    `group` is the Mass Ride reading (items 133 and 138: "put an orange warning
    icon across any LTS3 intersection and a red one across an LTS4"): the colour
    is the busy road's own tier, orange for LTS 3 and red for LTS 4 or Avoid, and
    a left across a one-way road gets none. The cost is still the model's.

    A junction riders have rated (`Junction.rating`) takes the rating's cost and
    colour on either reading, a neighbourhood junction included (232), except
    that "easy" never costs more than the model's own figure and adds nothing
    where the model has nothing to say."""
    if not group:
        junction = by_traffic(junction)
    cost, kind, about = cost_of(junction)
    if junction.rating in RATING_COST_FT:
        # "Easy" is held to the model's figure for this hour (468a); a rating's own cost
        # is fixed, as a person set it.
        model = cost
        if kind != "neighbourhood" and about is not None:
            model = priced(junction, about, when, floors=False)[0]
        return rated(junction, kind, about, model, group)
    if not group and junction.rater is not None:
        move = rater_move(junction)
        level = None if move is None else junction.rater.level(move)
        if level is not None:
            if rater_cost_ft(level, rater_gives_way(junction, move)) > 0.0:
                return rater_event(junction, kind, about, level, when, move)
            # Rated below RATER_FREE_BELOW: no stress cost. At a signal or an all-way stop the
            # model's event is kept at nothing, so it still carries its points to the delay
            # model (`_with_signal`; v0.29.0 release review); elsewhere there is nothing to say.
            if junction.control not in (Control.SIGNAL, Control.ALL_STOP):
                return None
            model = assess(replace(junction, rater=None), group, when)
            if model is None:
                return None
            return replace(
                model,
                cost_ft=0.0,
                severity=None,
                flagged=False,
                untimed_ft=0.0,
                time_band=None,
                rater_level=level,
            )
    if kind == "neighbourhood" or about is None:
        return None
    cost, untimed, factor = priced(junction, about, when)
    # Said only where the hour moved the cost by a foot or more.
    band = when if abs(cost - untimed) >= 1.0 else None
    assumed = speed_assumed(about) and junction.control is not Control.SIGNAL
    marked = kind == "crossing" and marked_unsignalised(junction)
    reason = reason_of(kind, about, junction.control, junction.beacon)
    if group:
        if kind in {"left_from", "left_across"} and about.oneway:
            return None
        if kind not in {"crossing", "left_from", "left_across", "left_onto", "slip_lane"}:
            return None
        # A half step on the cautious side (461a): 2.5 orange, 3.5 red.
        severity = RED if about.level >= 3.5 else ORANGE
        return Event(
            junction.m,
            junction.lon,
            junction.lat,
            kind,
            junction.movement,
            junction.control,
            cost,
            severity,
            reason,
            about.tier,
            True,
            junction.approach,
            True,
            road_names=about.names,
            road_display=about.display,
            road_ways=about.ways,
            road_oneway=about.oneway,
            road_lanes=about.lanes,
            assumed_speed=assumed,
            time_factor=factor,
            time_band=band,
            untimed_ft=untimed,
            beacon=junction.beacon,
            leave=junction.leave,
            crossed_half=_named_half(about),
        )
    cap = MARKED_CROSSING_MAX_SEVERITY if marked else None
    severity = _at_most(severity_of(cost), cap)
    return Event(
        junction.m,
        junction.lon,
        junction.lat,
        kind,
        junction.movement,
        junction.control,
        cost,
        severity,
        reason,
        _named_tier(about),
        severity is not None,
        junction.approach,
        road_names=about.names,
        road_display=about.display,
        max_severity=cap,
        road_ways=about.ways,
        road_oneway=about.oneway,
        road_lanes=about.lanes,
        assumed_speed=assumed,
        time_factor=factor,
        time_band=band,
        untimed_ft=untimed,
        beacon=junction.beacon,
        leave=junction.leave,
        crossed_half=_named_half(about),
    )


def _named_tier(road: Road) -> int | None:
    """The tier an event names: the map's, where the junction read the road by its traffic."""
    return road.tier if road.map_tier is None else road.map_tier


def _named_half(road: Road) -> bool:
    """Whether the road an event names is a half step on the map (`_named_tier`)."""
    return road.half if road.map_tier is None else road.map_half


def rated(
    junction: Junction, kind: str, about: Road | None, model_ft: float = 0.0, group: bool = False
) -> Event | None:
    """The event at a junction riders have rated: the rating's cost and colour,
    never capped (a person looked at it), with the model's reason where it has
    one and the riders' rating after it. "Easy" only ever lowers: it costs the
    lesser of its figure and the model's (`model_ft`), and where the model has
    no event there it adds none. On a Mass Ride (`group`) the event carries the
    group reading's flag, so a rated signalized crossing still joins a group."""
    level = junction.rating if junction.rating in RATING_COST_FT else 2
    severity = RATING_SEVERITY[level]
    said = lang.es(f"Riders rate this junction {RATING_WORDS[level]}")
    quiet = kind == "neighbourhood" or about is None
    cost = RATING_COST_FT[level]
    if level == min(RATING_COST_FT):
        if quiet:
            return None
        cost = min(cost, model_ft)
    if quiet:
        kind = "rated"
        about = max(
            (r for r in (junction.incoming, junction.outgoing) if r.tier is not None),
            key=lambda r: r.level,
            default=junction.outgoing,
        )
        reason = said
    else:
        reason = f"{reason_of(kind, about, junction.control, junction.beacon)}. {said}"
    return Event(
        junction.m,
        junction.lon,
        junction.lat,
        kind,
        junction.movement,
        junction.control,
        cost,
        severity,
        reason,
        _named_tier(about),
        severity is not None,
        junction.approach,
        group,
        road_names=about.names,
        road_display=about.display,
        road_ways=about.ways,
        road_oneway=about.oneway,
        road_lanes=about.lanes,
        rating=level,
        beacon=junction.beacon,
        leave=junction.leave,
        crossed_half=_named_half(about),
    )


def rater_event(
    junction: Junction,
    kind: str,
    about: Road | None,
    level: float,
    when: str | None = None,
    move: str | None = None,
) -> Event | None:
    """The event at a junction the raters rated for the movement the route makes there:
    `rater_cost_ft` of the `level`, times the ride time's factor (`time_factor`), and the
    colour that cost earns. None below RATER_FREE_BELOW (the owner, 2026-11-20), but for a
    give-way crossing or left rated 2 (`rater_gives_way`)."""
    base = rater_cost_ft(level, rater_gives_way(junction, move))
    if base <= 0.0:
        return None
    if kind == "neighbourhood" or about is None:
        kind = "rated"
        about = max(
            (r for r in (junction.incoming, junction.outgoing, *junction.crossed) if r.tier),
            key=lambda r: r.level,
            default=junction.outgoing,
        )
    severe = level >= 4.0
    factor = time_factor(when, about.urban, junction.control, severe, kind)
    cost = base * factor
    severity = severity_of(cost) if level >= RATER_MARK_FROM else None
    band = when if abs(cost - base) >= 1.0 else None
    by_model = junction.rater is not None and junction.rater.by_model
    said = "" if by_model else lang.es(" (rated LTS {level})", level=f"{level:g}")
    return Event(
        junction.m,
        junction.lon,
        junction.lat,
        kind,
        junction.movement,
        junction.control,
        cost,
        severity,
        f"{reason_of(kind, about, junction.control, junction.beacon)}{said}",
        _named_tier(about),
        severity is not None,
        junction.approach,
        road_names=about.names,
        road_display=about.display,
        road_ways=about.ways,
        road_oneway=about.oneway,
        road_lanes=about.lanes,
        time_factor=factor,
        time_band=band,
        untimed_ft=base,
        beacon=junction.beacon,
        leave=junction.leave,
        crossed_half=_named_half(about),
        rater_level=level,
        rater_move=move,
        rater=junction.rater,
    )


def with_ratings(junctions: Sequence[Junction], ratings: Sequence[Rating]) -> list[Junction]:
    """The junctions with each one's approved rating, where one is within RATING_MATCH_M."""
    if not ratings:
        return list(junctions)
    out = []
    for junction in junctions:
        found = rating_at(junction.lon, junction.lat, ratings)
        out.append(replace(junction, rating=found.level) if found else junction)
    return out


def with_beacons(
    junctions: Sequence[Junction],
    beacons: Sequence[Beacon],
    unsignalled: Sequence[Control] | None = None,
) -> list[Junction]:
    """The junctions with each signalised one at a known flashing beacon priced with no
    signal (`BEACON_MATCH_M`): its control is what the signs say once the map's signal
    is read as nothing (`unsignalled`, one for each junction, from the router's flags;
    `Control.NONE` where not given), so a stop sign mapped on an approach still counts.
    Where the signs say nothing, who flashes red is read from the roads (`beacon_control`).
    A junction with no signal is left as it is."""
    if not beacons:
        return list(junctions)
    out = []
    for index, junction in enumerate(junctions):
        if junction.control is Control.SIGNAL and beacon_at(junction.lon, junction.lat, beacons):
            control = unsignalled[index] if unsignalled is not None else Control.NONE
            if control is Control.NONE:
                control = beacon_control(junction)
            junction = replace(junction, control=control, beacon=True)
        out.append(junction)
    return out


# Roads this many levels apart or more at a beacon: the busier one flashes yellow and
# the quieter one red. Closer than that, every approach flashes red.
BEACON_PRIORITY_LEVELS = 1.0


def beacon_control(junction: Junction) -> Control:
    """Who stops at a flashing beacon whose signs the map does not have, read from the
    roads' stress (the owner, 2026-10-20: "A low stress road crossing a high stress road
    would probably have this issue. A low stress road against a low stress road wouldn't
    have a high penalty to begin with. These are the flashing red vs flashing red."):
    roads a level or more apart are a two-way stop, the quieter road stopping
    (`Control.NONE`, which `crossing_ft` prices by the rider's road against the crossed
    one); roads of about the same stress are an all-way stop."""
    levels = [
        road.level
        for road in (junction.incoming, junction.outgoing, *junction.crossed)
        if road.tier is not None
    ]
    if len(levels) >= 2 and max(levels) - min(levels) < BEACON_PRIORITY_LEVELS:
        return Control.ALL_STOP
    return Control.NONE


# Events this close along the route are one junction as a rider meets it: a
# divided road's two carriageways, a slip lane and its main road, a crossing
# way and the roads at each end of it.
#
# - A divided road crossed carriageway by carriageway - two or more crossings
#   of one-way roads of different ways with a name in common - counts once, the
#   costlier, with the median refuge's credit (items 185 and 196). Crossings of
#   one road that are not that (the same way at two nodes) count once with no
#   credit.
# - Everything else adds, a turn and a crossing of the same road included: the
#   costliest names the junction and each other adds half its cost (two
#   conflicts in one place are worse than one).
# - The merged colour is never more than the worst single event's (item 185: "A
#   merge must never raise the colour of one road's crossing"); the refuge can
#   lower it. Only the cost, which a route is chosen by, adds up.
# - Where riders rated a junction (an approved rating, 232), its rated event
#   stands for that junction's own nodes within RATING_MATCH_M along the
#   route; events beyond are other junctions and add as above.
MERGE_WITHIN_M = 45.0
MERGED_SHARE = 0.5


def _divided(crossings: list[Event]) -> bool:
    """Crossings of a divided road's carriageways: each of a one-way road,
    each of ways of its own."""
    if not all(e.road_oneway and e.road_ways for e in crossings):
        return False
    seen: set[int] = set()
    for event in crossings:
        if seen & event.road_ways:
            return False
        seen |= event.road_ways
    return True


def refuge_factor(worst: Event, long_bike: bool = False) -> float:
    """What a divided road's costlier carriageway counts for, crossed as one: the median
    refuge's credit (MEDIAN_REFUGE_FACTOR), but none on a long bike where no signal holds
    the cross traffic (LONG_BIKE_REFUGE_FACTOR)."""
    if long_bike and worst.control is not Control.SIGNAL:
        return LONG_BIKE_REFUGE_FACTOR
    return MEDIAN_REFUGE_FACTOR


def _one_road(events: list[Event], long_bike: bool = False) -> list[Event]:
    """A road's events at one junction: its crossings as one (a divided road
    crossed once, with the refuge's credit; `long_bike`: see `refuge_factor`), every
    other event as it is."""
    # A rated junction's event is the riders' figure, never given a refuge credit.
    crossings = [e for e in events if e.kind == "crossing" and e.rating is None]
    if len(crossings) < 2:
        return events
    rest = [e for e in events if e not in crossings]
    worst = max(crossings, key=lambda e: e.cost_ft)
    # A rater's `cross` at a carriageway's node rates the whole road's crossing, refuge
    # included: the divided road is charged once, at its dearest node.
    if any(e.rater_level is not None for e in crossings) or not _divided(crossings):
        return [worst, *rest]
    factor = refuge_factor(worst, long_bike)
    cost = worst.cost_ft * factor
    severity = worst.severity
    if not worst.group_severity:
        # The credit only lowers the cost, so this never raises the colour; a
        # trail crossing's cap holds through it.
        severity = _at_most(severity_of(cost), worst.max_severity)
    # The corkers' per-lane rule reads the busier carriageway's lanes (PLAN item 139).
    lanes = [e.road_lanes for e in crossings if e.road_lanes is not None]
    refuge = replace(
        worst,
        cost_ft=cost,
        severity=severity,
        flagged=severity is not None,
        road_divided=True,
        road_lanes=max(lanes) if lanes else None,
        untimed_ft=_untimed(worst) * factor,
    )
    return [refuge, *rest]


def _rated_stand_in(events: list[Event]) -> list[Event]:
    """A run of nearby events with each rated junction standing for its own
    nodes (232): an unrated event within RATING_MATCH_M along the route of a
    rated one is that junction's other node and drops out, and of several rated
    nodes that close the highest rating counts once. Events farther off are
    other junctions and merge as usual."""
    rated_here = [e for e in events if e.rating is not None]
    if not rated_here:
        return events

    def near(a: Event, b: Event) -> bool:
        return abs(a.m - b.m) <= RATING_MATCH_M

    out = []
    for event in events:
        if event.rating is None:
            if not any(near(event, r) for r in rated_here):
                out.append(event)
            continue
        best = max((r for r in rated_here if near(event, r)), key=lambda r: (r.rating or 0, -r.m))
        if best is event:
            out.append(event)
    return out


def merge_nearby(events: list[Event], long_bike: bool = False) -> list[Event]:
    merged: list[Event] = []
    group: list[Event] = []

    def close() -> None:
        if not group:
            return
        roads: list[list[Event]] = []
        for event in _rated_stand_in(group):
            for same in roads:
                if event.road_names & same[0].road_names:
                    same.append(event)
                    break
            else:
                roads.append([event])
        ones = [one for same in roads for one in _one_road(same, long_bike)]
        worst = max(ones, key=lambda e: e.cost_ft)
        extra = sum(e.cost_ft for e in ones if e is not worst) * MERGED_SHARE
        cost = min(worst.cost_ft + extra, MAX_CROSSING_FT)
        # The same sum with no ride time: the hour is named only where it moved the
        # merged cost (a capped or rated worst event can sit beside timed ones).
        untimed_extra = sum(_untimed(e) for e in ones if e is not worst) * MERGED_SHARE
        untimed = min(_untimed(worst) + untimed_extra, MAX_CROSSING_FT)
        band = next((e.time_band for e in ones if e.time_band), None)
        severity = _worst(e.severity for e in ones)
        merged.append(
            replace(
                worst,
                cost_ft=cost,
                severity=severity,
                flagged=any(e.flagged for e in ones),
                time_band=band if abs(cost - untimed) >= 1.0 else None,
                untimed_ft=untimed,
                # Red for the hour alone where each of its red-level events is (a merged
                # cost says nothing of it: the colour is the worst event's, not the sum's).
                # None where none of them is red-level: the merged sums are read.
                hour_red=(
                    all(red_by_the_hour(e) for e in ones if e.cost_ft >= RED_MIN_FT)
                    if any(e.cost_ft >= RED_MIN_FT for e in ones)
                    else None
                ),
                signals=tuple(dict.fromkeys(p for e in group for p in e.signals)),
                big_signals=tuple(dict.fromkeys(p for e in group for p in e.big_signals)),
                own_big_signals=tuple(dict.fromkeys(p for e in group for p in e.own_big_signals)),
                stop_extra=tuple(dict(pair for e in group for pair in e.stop_extra).items()),
                all_way=tuple(dict.fromkeys(p for e in group for p in e.all_way)),
            )
        )
        group.clear()

    for event in events:
        if group and event.m - group[-1].m > MERGE_WITHIN_M:
            close()
        group.append(event)
    close()
    return merged


# The nodes of one junction (a divided road's two carriageways, a cycletrack's
# crossing node beside the road junction) often have its control read at one
# of them only: OSM tags the signal on one approach's stop line (review r2:
# Plyers Mill Rd across Connecticut Ave, Columbus Circle). So junctions within
# MERGE_WITHIN_M of each other about a road with a name in common take the
# strongest control of any of them: a signal, then an all-way stop. A stop
# sign is not shared, being one approach's. Two junctions the rider rides the
# shared road between are two (a jog: left onto Main St, then right off it at
# a signal 35 m on; review r3, B2), and so are two the rider reaches by
# different roads, and two that only turn onto and off the road
# (`_one_junction`).
_CONTROL_STRENGTH = {Control.SIGNAL: 2, Control.ALL_STOP: 1}


def _about(junction: Junction) -> frozenset[str]:
    """The names of the roads a junction's conflict is with: the roads it
    crosses, the road it turns or goes onto, and the road it turns off. Not the
    road it rides straight along, so two side streets along one road are not
    one junction."""
    names: set[str] = set()
    for road in junction.crossed:
        names |= road.names
    if not junction.continues:
        names |= junction.outgoing.names
    if junction.movement is not Movement.STRAIGHT:
        names |= junction.incoming.names
    return frozenset(names)


def _one_junction(earlier: Junction, later: Junction, shared: frozenset[str]) -> bool:
    """Whether two nearby junctions about the `shared` road names are nodes of
    one junction. The rider stays on one road from the one to the other (the
    earlier's road out is the later's road in), and a road they are both about
    is one the rider does not ride along between them (review r3, B2: not the
    earlier one's road out) and crosses at one of them: a divided road's two
    carriageways, a turn off one and a crossing of the other, a crossing of one
    and a turn onto the other. A road only turned onto at one and off at the
    other (left off Main St, then left back onto it 30 m on) is two junctions.

    A two-way road a junction crosses that is named like its own road in or
    out is that turn's own opposite lanes (a left off or onto Main St crosses
    Main St), not a road crossed: it does not count (gate 1, B2). A one-way
    carriageway does, so a divided road's crossover still shares."""
    out, into = earlier.outgoing, later.incoming
    if not (out == into or out.names & into.names):
        return False
    crossed = frozenset().union(*_crossings(earlier), *_crossings(later))
    return bool((shared - out.names) & crossed)


def _crossings(junction: Junction) -> list[frozenset[str]]:
    """The names of the roads a junction crosses, less a two-way road named
    like its own road in or out (`_one_junction`)."""
    own = junction.incoming.names | junction.outgoing.names
    return [road.names for road in junction.crossed if road.oneway or not road.names & own]


def share_controls(junctions: list[Junction]) -> list[Junction]:
    """Each junction with the strongest control among the junctions within
    MERGE_WITHIN_M of it along the route about a road of the same name, where
    the two are one junction (`_one_junction`)."""
    order = sorted(range(len(junctions)), key=lambda i: junctions[i].m)
    abouts = {i: _about(junctions[i]) for i in order}
    shared = list(junctions)
    for place, i in enumerate(order):
        junction = junctions[i]
        if junction.beacon:
            # Its signal is a beacon's: a neighbouring node's signal flag is the same one.
            continue
        best = junction.control
        near = [k for step in (-1, 1) for k in _within(order, place, step, junctions, junction.m)]
        for k in near:
            other = junctions[k]
            shared_names = abouts[i] & abouts[k]
            if not shared_names or _CONTROL_STRENGTH.get(other.control, 0) <= _CONTROL_STRENGTH.get(
                best, 0
            ):
                continue
            earlier, later = (other, junction) if other.m <= junction.m else (junction, other)
            if _one_junction(earlier, later, shared_names):
                best = other.control
        if best is not junction.control:
            shared[i] = replace(junction, control=best)
    return shared


def _within(order: list[int], place: int, step: int, junctions: list[Junction], m: float):
    """The junctions before (step -1) or after (step 1) `order[place]` within
    MERGE_WITHIN_M of `m`, in route order."""
    k = place + step
    while 0 <= k < len(order) and abs(junctions[order[k]].m - m) <= MERGE_WITHIN_M:
        yield order[k]
        k += step


# --- Mass Ride: signalized crossings read as groups (items 233 and 234) --------
#
# The owner, 2026-10-03 (item 233, amending 231's "Leave as is."): "Actually, I
# like merging the runs, that sounds good." And (item 234): "I'd say we'd want
# some level of clumpings, especially in DC, given the diagional streets. I'd
# say something like a quarter mile or so of clumping." Every LTS 3/4 crossing
# is still flagged and still drawn (item 231); what changes is how the list and
# the description say it: consecutive signalized crossings, each within a
# quarter mile of the one before, are one entry, whatever street they are on.
#
# - Only a signalized crossing joins: a flagged event with a signal whose kind
#   is a crossing of a busy road (`GROUPED_KINDS`). A turn at a signal is a
#   decision of its own and is said where it is.
# - Any other flagged event - an unsignalized crossing, a very-high-stress one
#   with no signal, a turn - stands alone and ends the run.
# - A run of one is not a group.
# - The group's colour is its worst member's (`CrossingGroup.severity`), the
#   words and shapes the markers already use.
GROUP_WITHIN_M = 402.0  # a quarter mile (0.25 mi = 402.3 m), "or so"
GROUPED_KINDS = frozenset({"crossing", "left_across"})
# At or above this tier a crossed road counts as "LTS 4" in a group's wording
# (an Avoid road is worse still).
GROUP_LTS4_TIER = 4


def groupable(event: Event) -> bool:
    """A flagged, signalized Mass Ride crossing of a busy road."""
    return (
        event.group_severity
        and event.flagged
        and event.control is Control.SIGNAL
        and event.kind in GROUPED_KINDS
    )


def number_groups(events: list[Event], stops: Sequence[float] = ()) -> list[Event]:
    """The events, in route order, with each run of two or more signalized
    crossings (each within GROUP_WITHIN_M of the one before) numbered from 1 in
    `Event.group`. Only flagged events count: an event the planner never draws
    neither joins a run nor ends one.

    `stops` are where each leg ends (metres along the route, in the events'
    measure): a run never spans one (OWNER-DECISIONS 247: "Split at stops"), so
    a crossing at or past a stop starts a new run. Any group an event had
    before is replaced, so the groups can be numbered again once the stops are
    known (`core.routing`)."""
    numbered = [e if e.group is None else replace(e, group=None) for e in events]
    stops = sorted(stops)
    run: list[int] = []
    number = 0

    def across_a_stop(before: float, at: float) -> bool:
        """Whether a stop lies after `before` and at or before `at`."""
        i = bisect.bisect_right(stops, before)
        return i < len(stops) and stops[i] <= at

    def close() -> None:
        nonlocal number
        if len(run) >= 2:
            number += 1
            for i in run:
                numbered[i] = replace(numbered[i], group=number)
        run.clear()

    for i, event in enumerate(events):
        if not event.flagged:
            continue
        if not groupable(event):
            close()
            continue
        if run and (
            event.m - events[run[-1]].m > GROUP_WITHIN_M
            or across_a_stop(events[run[-1]].m, event.m)
        ):
            close()
        run.append(i)
    close()
    return numbered


@dataclass(frozen=True)
class CrossingGroup:
    """A group of signalized crossings, as the list and the description say it."""

    number: int
    members: tuple[Event, ...]

    @property
    def from_m(self) -> float:
        return self.members[0].m

    @property
    def to_m(self) -> float:
        return self.members[-1].m

    @property
    def count(self) -> int:
        return len(self.members)

    @property
    def lts4(self) -> int:
        """How many of the crossed roads are LTS 4 or worse."""
        return sum(1 for e in self.members if (e.crossed_tier or 0) >= GROUP_LTS4_TIER)

    @property
    def severity(self) -> str:
        """The worst member's: never milder than any crossing in it."""
        return _worst(e.severity for e in self.members) or ORANGE


def crossing_groups(events: list[Event]) -> list[CrossingGroup]:
    """The groups `number_groups` made, in route order."""
    found: dict[int, list[Event]] = {}
    for event in sorted(events, key=lambda e: e.m):
        if event.group is not None:
            found.setdefault(event.group, []).append(event)
    return [CrossingGroup(n, tuple(found[n])) for n in sorted(found)]


def assess_route(
    junctions: list[Junction],
    group: bool = False,
    stops: Sequence[float] = (),
    when: str | None = None,
    long_bike: bool = False,
) -> list[Event]:
    """Every junction's event, in route order (a cost the objective sums; the
    flagged ones are what the planner draws). The nodes of one junction share
    its strongest control first (`share_controls`). On a Mass Ride (`group`)
    the signalized crossings that run together are numbered (`number_groups`),
    never across a stop (`stops`, where each leg ends). `when` is the ride time
    (`time_factor`, 468a). `long_bike` (Cargo Bike, Tandem): no median-refuge credit
    where no signal holds the cross traffic (`refuge_factor`)."""
    events = (
        _with_signal(assess(junction, group, when), junction, group, when)
        for junction in share_controls(junctions)
    )
    merged = merge_nearby(
        sorted((e for e in events if e is not None), key=lambda e: e.m), long_bike
    )
    return number_groups(merged, stops) if group else merged


def _with_signal(
    event: Event | None, junction: Junction, group: bool = False, when: str | None = None
) -> Event | None:
    """The event with its junction's point in `signals` where its control is a signal, in
    `big_signals` where a road crossed or joined there is a big one (`big_road`), in
    `own_big_signals` where the rider's own road is, and its stop sign's extra cost in
    `stop_extra` (`group`, `when`: as the event was assessed); in `all_way` where its control
    is an all-way stop."""
    if event is not None and junction.control is Control.ALL_STOP:
        return replace(event, all_way=((junction.lon, junction.lat),))
    if event is None or junction.control is not Control.SIGNAL:
        return event
    here = (junction.lon, junction.lat)
    joined = () if junction.continues else (junction.outgoing,)
    big = any(big_road(road) for road in (*junction.crossed, *joined))
    own = (junction.incoming, junction.outgoing) if junction.continues else (junction.incoming,)
    own_big = any(big_road(road) for road in own)
    # Priced from the model's own figures: a riders' rating (`Junction.rating`) costs the
    # same whatever the control, so read with it a rated signal's stop sign cost nothing
    # over the signal, and rating a junction hard made its lights rank cheaper (the
    # 2026-11-08 hunt, J3-4).
    # The raters' level, too, is the same whatever the control (v0.29.0 release review).
    unrated = replace(junction, rating=None, rater=None)
    rated = junction.rating is not None or junction.rater is not None
    signalled = assess(unrated, group, when) if rated else event
    stopped = assess(replace(unrated, control=Control.STOP), group, when)
    extra = max(
        (stopped.cost_ft if stopped is not None else 0.0)
        - (signalled.cost_ft if signalled is not None else 0.0),
        0.0,
    )
    return replace(
        event,
        signals=(here,),
        big_signals=(here,) if big else (),
        own_big_signals=(here,) if own_big else (),
        stop_extra=((here, extra),),
    )


# A road the junction-delay model times a suburban signal on as a big road's, whatever its
# class (`routemaker.junction_delay.SUBURBAN_BIG_SIGNAL_S`; the owner, 2026-11-08: "a road
# with 4+ lanes, or one at 40 mph+"): lanes in all, both directions, and mph.
SIGNAL_BIG_LANES = 4
SIGNAL_BIG_MPH = 40.0


def big_road(road: Road) -> bool:
    """Whether a road has SIGNAL_BIG_LANES lanes or more in all, or a speed of
    SIGNAL_BIG_MPH or more: the map's, else its jurisdiction's statutory default (never the
    45 mph stopgap, which is a guess)."""
    lanes = _lanes_total(road)
    if lanes is not None and lanes >= SIGNAL_BIG_LANES:
        return True
    speed = road.speed_mph if road.speed_mph is not None else road.default_speed_mph
    return speed is not None and speed >= SIGNAL_BIG_MPH


def signal_points(events: Sequence[Event] | None) -> frozenset[tuple[float, float]]:
    """The points of every node the events' junctions are signalised at (`Event.signals`),
    for `routemaker.junction_delay`: the junction model reads a signal up each road's arms
    (`core.junctions`), which the route's trace does not carry (hunt J5)."""
    return frozenset(point for event in events or () for point in event.signals)


def all_way_points(events: Sequence[Event] | None) -> frozenset[tuple[float, float]]:
    """The points of every node the events' junctions are all-way stops at (`Event.all_way`),
    for `routemaker.junction_delay`, which reads no stop signs from the route's trace."""
    return frozenset(point for event in events or () for point in event.all_way)


def big_signal_points(events: Sequence[Event] | None) -> frozenset[tuple[float, float]]:
    """The signalised points where a road crossed or joined is a big one (`Event.big_signals`),
    for `routemaker.junction_delay`'s suburban wait."""
    return frozenset(point for event in events or () for point in event.big_signals)


def own_big_signal_points(events: Sequence[Event] | None) -> frozenset[tuple[float, float]]:
    """The signalised points where the rider's own road is a big one
    (`Event.own_big_signals`), for `routemaker.junction_delay`'s busiest road at a signal."""
    return frozenset(point for event in events or () for point in event.own_big_signals)


def stop_extra_ft(events: Sequence[Event] | None) -> dict[tuple[float, float], float]:
    """By signalised point, the feet more a stop sign there would cost (`Event.stop_extra`),
    for holding a beg-button crossing below it (`routemaker.junction_delay.signal_wait`)."""
    return {point: ft for event in events or () for point, ft in event.stop_extra}


def penalty_m(events: list[Event]) -> float:
    """The events' total cost as metres of quiet-street riding."""
    return sum(event.cost_ft for event in events) / FEET_PER_METRE


# --- Major junctions, for the Mass Ride route chart ----------------------------

# OWNER-DECISIONS 396, which replaces 333's lane-count rule: "Similar rules to other
# riding. Go by stress ratings of the roads." A junction is major on the Mass Ride chart
# when the road it crosses or joins is rated LTS 3 or higher (`BUSY_TIER`), whatever the
# control (a signal, a stop, or none), or when the junction itself carries a stress
# rating (an event the planner flags). There is no lane counting and no "any stop sign"
# rule. Busy roads the group reading turns into no event are marked all the same: a
# right turn onto an arterial, or riding along a busy road past a busy cross street.
# Corkers are needed at the major junctions (142, by the crossed or joined road's tier:
# LTS 3, 4 or Avoid; 400: a left or right turn onto such a road needs them as a crossing
# does).
CORKER_TIER = BUSY_TIER

# What made a junction major: a flagged event, a busy road crossed, or one joined.
MAJOR_FLAGGED = "flagged"
MAJOR_CROSSING = "crossing"
MAJOR_JOINING = "joining"


@dataclass(frozen=True)
class Major:
    """A major junction of a route: where, which street, how it is controlled."""

    m: float
    lon: float
    lat: float
    # The crossed or joined street's names, as `Event.road_names` and `.road_display`.
    names: frozenset[str]
    display: tuple[str, ...]
    # The planner's own marker where the junction is flagged: orange or red; None where
    # it is major only for the busy road it crosses or joins.
    severity: str | None
    control: Control
    # The street's lanes in all (both directions), where known: said, not counted.
    lanes: int | None
    # The tier of the road that makes it major: the road crossed, or for a joining
    # (`kind`) the road joined. The name is the API's (`crossed_tier`), kept for its
    # callers; corkers follow it either way (142, 400: a turn onto an LTS 3+ road needs
    # them as a crossing does).
    crossed_tier: int | None
    kind: str = MAJOR_FLAGGED
    # Whether that road is one-way there, where known: one approach to hold, so one
    # corker rather than two (PLAN item 139).
    oneway: bool | None = None
    # A divided road (its two one-way carriageways counted as one major): two
    # approaches to hold, so two corkers whatever `oneway` says (re-check, BLOCKING 1).
    divided: bool = False
    # Through lanes on each approach to hold, where known (`Road.lanes`: per direction;
    # a divided road's busier carriageway): the chart's per-lane rule (PLAN item 139:
    # one corker an approach lane where no signal holds the cross traffic).
    approach_lanes: int | None = None
    # The road that makes it major is a half step above `crossed_tier` on the map.
    crossed_half: bool = False

    @property
    def road_names(self) -> frozenset[str]:
        return self.names

    @property
    def road_display(self) -> tuple[str, ...]:
        return self.display

    @property
    def corkers_needed(self) -> bool:
        return (self.crossed_tier or 0) >= CORKER_TIER


class RouteEvents(list):
    """The junction events of a Mass Ride route, with its major junctions beside them
    (`majors`, in route order). `complete` False: the majors are the flagged junctions
    only, because finding the busy-road ones failed (`core.junctions.with_majors`), so
    the chart says the list may be incomplete (correctness re-review R3)."""

    majors: list[Major]
    complete: bool

    def __init__(self, events=(), majors=(), complete: bool = True):
        super().__init__(events)
        self.majors = list(majors)
        self.complete = complete


def majors_of_events(events: Sequence[Event]) -> list[Major]:
    """The major junctions that are flagged ones: each junction with a stress rating."""
    return [
        Major(
            e.m,
            e.lon,
            e.lat,
            e.road_names,
            e.road_display,
            e.severity,
            e.control,
            None,
            e.crossed_tier,
            MAJOR_FLAGGED,
            e.road_oneway,
            e.road_divided,
            e.road_lanes,
            e.crossed_half,
        )
        for e in events
        if e.flagged
    ]


def busy_roads_at(junction: Junction) -> list[tuple[Road, str]]:
    """The roads of LTS 3 or higher a junction crosses or joins, busiest first, each
    with how (`MAJOR_CROSSING`, `MAJOR_JOINING`). Joined is the road turned or run onto
    from another one (not the rider's own road going on, and not straight on from one
    busy road into the next, which `cost_of` does not count as joining either)."""
    found = [(road, MAJOR_CROSSING) for road in junction.crossed if road.busy]
    out = junction.outgoing
    if (
        out.busy
        and not junction.continues
        and (not junction.incoming.busy or junction.movement is not Movement.STRAIGHT)
    ):
        found.append((out, MAJOR_JOINING))
    return sorted(found, key=lambda pair: -(pair[0].tier or 0))


def _counted_by(
    majors: Sequence[Major], at: Sequence[float], junction: Junction, road: Road
) -> int | None:
    """Whether a junction's busy road is one already counted: the same node, or the
    same street within MERGE_WITHIN_M (its other carriageway, a slip lane), or an
    unnamed road there. An unnamed major (a path crossing, say) does not hide a named
    busy road beside it (correctness re-review NIT). `majors` is sorted by `m` and `at`
    is their `m`s, so only the ones within MERGE_WITHIN_M are looked at (operations
    re-review C)."""
    lo = bisect.bisect_left(at, junction.m - MERGE_WITHIN_M)
    hi = bisect.bisect_right(at, junction.m + MERGE_WITHIN_M)
    for index in range(lo, hi):
        major = majors[index]
        if major.m == junction.m or major.names & road.names or not road.names:
            return index
    return None


def _counted(majors: Sequence[Major], at: Sequence[float], junction: Junction, road: Road) -> bool:
    """Whether a junction's busy road is one already counted (`_counted_by`)."""
    return _counted_by(majors, at, junction, road) is not None


def _other_carriageway(major: Major, junction: Junction, road: Road) -> bool:
    """Whether a busy road hidden by a counted major is that road's other carriageway:
    the same street, one-way both, at another node within MERGE_WITHIN_M."""
    return (
        major.m != junction.m
        and bool(major.names & road.names)
        and major.oneway is True
        and road.oneway is True
    )


def major_crossings(junctions: Sequence[Junction], events: Sequence[Event]) -> list[Major]:
    """A route's major junctions (OWNER-DECISIONS 396), in route order: the flagged
    events, and every other junction that crosses or joins a road of LTS 3 or higher,
    whatever its control. One junction gives one major, for its busiest road."""
    majors = sorted(majors_of_events(events), key=lambda major: major.m)
    at = [major.m for major in majors]
    for junction in sorted(share_controls(list(junctions)), key=lambda j: j.m):
        for road, kind in busy_roads_at(junction):
            hidden = _counted_by(majors, at, junction, road)
            if hidden is not None:
                # A divided road's far carriageway: the major it is counted with has two
                # approaches to hold (corkers), though each carriageway is one-way.
                if _other_carriageway(majors[hidden], junction, road):
                    near = majors[hidden]
                    known = [n for n in (near.approach_lanes, road.lanes) if n is not None]
                    majors[hidden] = replace(
                        near, divided=True, approach_lanes=max(known) if known else None
                    )
                break
            place = bisect.bisect_right(at, junction.m)
            at.insert(place, junction.m)
            majors.insert(
                place,
                Major(
                    junction.m,
                    junction.lon,
                    junction.lat,
                    road.names,
                    road.display,
                    None,
                    junction.control,
                    _lanes_total(road),
                    road.tier,
                    kind,
                    road.oneway,
                    False,
                    road.lanes,
                    _named_half(road),
                ),
            )
            break
    return majors
