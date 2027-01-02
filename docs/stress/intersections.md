# The intersection model

[Index](README.md). Sources: [literature.md](literature.md). This page describes how
RouteMaker prices a junction on a route, as the code is on this branch
(`src/routemaker/intersections.py`, cited below as `:N`; other files are named in full).
The numbers are "option C" (owner decisions 467, 468 and 468a), with the statutory
default speeds of decisions 469 and 469a and the time-of-day bands of decisions 469c to
469e. Section 9 lists what is still open.

Every cost is given first in **calm miles** (a mile of quiet-street riding, 5,280 ft),
with kilometers in brackets (decision 467). The code's own unit is feet of equivalent
quiet-street riding (`Event.cost_ft`), so the feet follow the kilometers in the brackets
(`calm_miles`, `:593-595`). The `calm_mi` and `calm_km` on each of the answer's
`intersections` rows are the junction's own cost, without the preset's weight (decision
469b; `src/core/routing.py:1692-1695`). The rolling stress chart counts a junction at its
cost times the intersection weight at the ride's slider position (section 8;
`junction_m`, `src/routemaker/calm.py:153-161`; [stress-number.md](stress-number.md),
section 4). The planner shows that own cost on each row of the junction list and on the card a
marker opens, "Costs 0.74 calm mi (1.19 calm km)" (`junctionCostText`,
`frontend/src/lib/intersectionMarkers.ts`), from `calm_mi` and `calm_km`, or from
`cost_ft` / 5,280 on an older answer.

## 1. Why it is not in the graph

Valhalla's bicycle costing (3.9.1, as 3.5.1 and 3.6.3 before it) cannot tell which road is crossed or which way the
rider turns. So the model runs on the traced route, where every road's tier at every
junction, the movement and Valhalla's own control flags are known (`:11-22`). One
function gives two outputs. The first is a cost, which the router's choice between
candidate routes weighs. The second is a severity (orange or red), which the planner
draws as a marker on the route.

## 2. Which roads count

A junction costs something only if it involves a **busy road**, meaning tier 3 or
higher (`BUSY_TIER = 3`, `:60`), after every road at the junction is read by its
traffic (below). Where two neighborhood streets (LTS 1 or 2) meet,
nothing is charged. `cost_of` gives a stop sign or an all-way stop there a token 0.002
calm mi [3 m; 10 ft] (`NEIGHBOURHOOD_STOP_FT`, `:91`, used at `:577-580`), but such a
junction makes no event (`assess`, `:706-707`), and a route's junction cost is the sum of
its events (`penalty_m`, `:1084-1086`). So it is never charged to a route and never
drawn. This rests on the owner's account that DC law lets a bicycle roll through a stop
sign when it is safe. Tier 5 (Avoid) is priced as tier 4: every table gives tier 5 the
tier 4 value (`:70`, `:76`, `:216`, `:233`, `:238`), and the severe tier of section 3
takes both (`SEVERE_MIN_TIER = 4`, `:151`).

**Every road at a junction is read by its traffic** (`by_traffic`, `traffic_level`).
A road's tier is the stress of riding along it, and a bike lane, painted or protected,
lowers it. A rider crossing the road, turning onto it or turning left across it gets
nothing from that lane, only gaps in its through traffic. The owner, 2026-10-26, of
Sheridan St NW across Piney Branch Rd NW (LTS 2 for its bike lanes): "a busy 2 lane each
way road ... this intersection should be weighted much more highly"; then 2026-10-31: "a
protected bike lane on a busy road is just as hard to cross. Would it make more sense to
just switch to something like: traffic volume, speed, number of lanes to cross, and
intersection type?", picking "Traffic only, everywhere". So every road at a junction (the
roads crossed, joined and turned off, and the rider's own for who has the right of way) is
read at the level its traffic alone gives it, when that is higher than its map level, at
every control; the control then prices it as sections 3 to 7 say. It never lowers a road.

- **Two or more through lanes each way, or three or more on a one-way:** Furth's
  mixed-traffic multi-lane row, LTS 3 above 20 mph and LTS 4 from 30 mph [48 km/h], but LTS
  3 at 30 mph where a count shows 8,000 vehicles a day or fewer (from 35 mph [56 km/h] it is
  LTS 4 whatever the count). There is no urban relief here: those are the lanes to cross.
- **One lane each way, or a one-way of one or two lanes** (crossed in one gap of one
  direction's traffic): the classifier's own single-lane mixed-traffic reading with its count
  (`stress.single_lane_traffic_level`, pinned against the classifier in
  tests/test_junction_traffic.py): LTS 1 at 20 mph or less (LTS 2 there above 1,500 a
  day), LTS 2 at 25 mph, 3 at 30, 4 from 35; a count of 1,500 or
  fewer a day one level lower (to 35 mph), 8,000 or more one level higher; 2.5 from 5,000 a
  day at LTS 2; and in a city two-way street at LTS 3, 3.5 from 12,000 and 4 from 20,000.

A narrower road with no posted speed (the classifier read its own street default there,
such as 25 mph on a residential street, which the table does not keep; the statutory
default it does keep, Maryland's 30 in town or 50 to 55 in the country, would rate a quiet
street busy), a road with no speed at all, a road closed to cars at the ride's time, and the
Mass Ride reading keep the map's level. Where the rider's own road cannot be read by its traffic (no posted
speed) and nothing controls the junction, a tie for the right of
way with a road only its traffic raised goes to the
rider, as the map has it: an unposted LTS 3 road does not give way to a bike-lane side
street its traffic lifted to LTS 3, while a road whose traffic outranks the rider's still
makes the rider stop. A turn off the rider's own road is read the same
way, so a left off a protected lane on a busy road costs what the same left off the road
does. And a junction is priced by traffic even where an agency or the owner rated the road
low for riding along it: those ratings no longer lower a junction. A divided road's
carriageway is read as a one-way of its own lanes, with the road's two-way count: unlike
the classifier, which reads the whole road as two-way, the city steps at 12,000 and 20,000
a day do not apply to it (the median refuge credit, section 4, then counts the two
carriageways once). A protected lane mapped as a way of its own is a path, not part of the
road: it has no speed and keeps its map level, and the road beside it, which carries no
lane credit, is read by its own traffic. The segment table does not keep the road
class, so a quiet arterial's LTS 3 floor comes only from the map. The event still names the
road's level on the map; its words give the lanes and speed ("Crossing a 4-lane 30 mph (48
km/h) road, stop sign on your side"). Piney Branch at Sheridan is red: 0.85 calm mi [1.37
km; 4,500 ft], and at weekday rush hour 1.86 calm mi [3.0 km; 9,840 ft], the floor for any
unsignalized LTS 4 crossing (section 7). A 35 mph road with one lane each way and a
protected lane, LTS 1 on the map, now costs what the same road with no lane does: the same
red crossing from a stop, and a signalised crossing at the LTS 4 price.

## 3. Crossing a busy road, from the stopped side

The big cost is waiting at a stop sign, or at no control at all, to cross free-flowing
traffic (`crossing_ft`, `:471-488`). The base cost depends on the crossed road's tier
(`STOPPED_CROSSING_FT`, `:70`). Both are the top of the published ranges (decision 468):

| Crossed road | Base |
|---|---|
| LTS 3 | 0.30 calm mi [0.49 km; 1,600 ft] |
| LTS 4 or Avoid | 0.76 calm mi [1.22 km; 4,000 ft] |

The base is then multiplied by factors for the crossed road (`scale`, `:439-463`). An
input that is not known counts as 1.0, except the speed, as the last bullet says.

- Speed limit (`SPEED_FACTORS`, `:129-130`): 0.8 up to 25 mph [40 km/h], 0.9 up to 30
  mph [48 km/h], 1.0 up to 35 mph [56 km/h], 1.1 up to 40 mph [64 km/h], 1.2 up to 45
  mph [72 km/h], and 1.3 above that.
- Lanes in each direction (`LANE_FACTORS`, `:133-134`): 1.0 for one, 1.1 for two, 1.25
  for three or more.
- Traffic count (`VOLUME_FACTORS`, `:136-137`): 0.85 up to 5,000 vehicles a day, 0.95 up
  to 10,000, 1.05 up to 20,000, and 1.2 above that.
- Rural (`RURAL_SPEED_MPH`, `RURAL_FACTOR`, `:140-141`; applied at `:452-455`): a speed
  of 45 mph [72 km/h] or more, crossed from the stopped side, is taken as rural and
  multiplied by a further 1.25. A speed the map does not give, read inside a Census urban
  area, never counts as rural (`:452-453`).
- **The severe tier** (`:143-155`): an LTS 4 or Avoid road scales more steeply. The speed
  factors are 1.2 up to 40 mph [64 km/h], 1.4 up to 45 mph [72 km/h] and 1.6 above that,
  in place of 1.1, 1.2 and 1.3 (`SEVERE_SPEED_FACTORS`, `:152-153`). The lane factors
  are 1.25 for two lanes in each direction and 1.6 for three or more
  (`SEVERE_LANE_FACTORS`, `:154-155`). The rural factor applies to a left off the road
  as well (section 5; `:454`). A signal, an all-way stop or the priority side is not
  scaled at all (`:478-487`), so in practice the severe tier prices unsignalized
  junctions. It is above anything the literature gives: it is the owner's weighting of
  the worst junctions (decision 467).
- **A road with no mapped speed** (`cost_speed`, `:423-431`) is read at its
  jurisdiction's statutory default (decisions 469 and 469a; `Road.default_speed_mph`,
  `:315-318`, from `statutory_default_mph`, `src/routemaker/stress.py:243-255`): the
  District 20 mph [32 km/h] (alleys 15 mph [24 km/h]); Maryland 30 mph [48 km/h] in an
  urban area (35 mph [56 km/h] divided) and 50 mph [80 km/h] elsewhere (55 mph [89 km/h]
  divided); Virginia 25 mph [40 km/h] in an urban area, 55 mph [89 km/h] elsewhere and 35
  mph [56 km/h] unpaved (`src/routemaker/stress.py:223-241`). Where the state is not
  known, the classifier's own assumed speed is used (`src/routemaker/stress.py:1190`). On
  a segment table built before that column, an LTS 4 or Avoid road with no speed is read
  at 45 mph [72 km/h], decision 468's stopgap (`UNKNOWN_SPEED_SEVERE_MPH`, `:164`), and
  any other unposted road at none. This is for the cost only. The words on the marker
  only ever say what the map gave (`describe_road`, `:641-657`), and an assumed speed is
  never said to a rider.

The result is capped at **2.00 calm mi [3.22 km; 10,560 ft]** (`MAX_CROSSING_FT`,
`:168`; decision 467: "There's definitely intersections that I'd detour 2 miles to
avoid, though rare."). Before the time of day (section 7), a stopped crossing of an LTS 3
road costs about 0.21 to 0.74 calm mi [0.33 to 1.19 km; 1,088 to 3,900 ft], and a
stopped crossing of an LTS 4 road about 0.52 to 2.00 calm mi [0.83 to 3.22 km; 2,720 to
10,560 ft].

## 4. Other controls and sides

| Situation | Cost | Code |
|---|---|---|
| A signal, crossing LTS 3 / LTS 4 or Avoid | 0.03 / 0.11 calm mi [0.05 / 0.18 km; 150 / 600 ft] | `:76`, `:478-479` |
| An all-way stop | 0.014 calm mi [23 m; 75 ft] | `:80`, `:480-481` |
| The priority side: the cross traffic faces the stop sign, or, with no control, the rider's road is the busier one | 0.005 calm mi [8 m; 25 ft] | `:85`, `:482-487` |
| A straight crossing at a mapped trail crossing with no signal mapped | the stopped-side cost times 0.5, and never drawn red (orange at most) | `:104`, `:110`, `:559-560`, `:746-747` |
| A divided road, its two carriageways crossed as one crossing | the costlier carriageway's cost times 0.75 (credit for the median refuge) | `:123`, `:803-820` |

These are stress costs. The time a signal holds the rider is the junction-delay model's
(docs/DEVELOPMENT.md, "Junction delay"), which reads two things from here (the owner,
2026-11-08): the signals whose crossed or joined road has 4+ lanes in all or a speed of
40 mph or more (`big_road`, `big_signal_points`: outside the major cities such a signal is a
45 s wait), and by signal what a stop sign on the rider's approach would cost over the signal
(`stop_extra_ft`), which holds a crossing read as needing a beg button below a stop sign
across the same road in the ranking. Neither changes a junction's cost or colour here.

## 5. Movements

- **Onto a busy road** (`MOVEMENT_FACTOR_ONTO`, `:204`; applied at `:541-555`): the
  crossing cost for the junction's own control, times 1.5 for a left, 1.0 for straight
  on, and 0.1 for a right, capped at 2.00 calm mi. The crossing cost is the one
  `crossing_ft` gives: the stopped-side cost of section 3, or the signal, all-way stop or
  priority-side cost of section 4. This applies when the rider comes from a quieter road.
  It also applies when the rider turns off one busy road onto a busier one, or turns with
  a stop sign on their own approach.
- **A left off a busy road**, where the rider on the busy road turns across its oncoming
  traffic (`left_from_ft`, `:504-516`). The oncoming part is 0.15 calm mi [0.24 km; 800
  ft] for LTS 3 and 0.76 calm mi [1.22 km; 4,000 ft] for LTS 4 or Avoid
  (`LEFT_ACROSS_ONCOMING_FT`, `:216`): a left off an unsignalized LTS 4 road costs as
  much as crossing it from a stop (decision 468). It is multiplied by the same speed, lane
  and count factors. The rural factor counts here only on an LTS 4 or Avoid road (the
  severe tier). A one-way road has no oncoming part, though the merge below still counts.
  At a signal the oncoming part is multiplied by 0.4 (`SIGNALISED_LEFT_FACTOR`, `:217`).
- **The merge before a left** (`merge_ft`, `:491-501`), priced only as part of a left
  off a busy road (`:513`), and priced by the road (decision 468): 0.15 calm mi [0.24 km;
  792 ft] for each lane the rider must cross on an LTS 3 road, and 0.30 calm mi [0.48 km;
  1,584 ft] for each lane on an LTS 4 or Avoid road (`MERGE_MILES_PER_LANE`, `:233`). The
  lanes crossed are the road's lanes in one direction, minus one. Where the lane count is
  not known, the road is read as 1 lane (LTS 3) or 2 lanes (LTS 4 or Avoid)
  (`ASSUMED_LANES`, `:238`). On a fast road the merge rises by the severe speed factors,
  never below 1: 1.2 up to 40 mph [64 km/h], 1.4 up to 45 mph [72 km/h] and 1.6 above
  that (`:234`, `:496-499`). So a two-lane merge and then a left on a fast LTS 4 road
  reaches the 2.00 calm mi cap. Away from a signal the merge is not capped at the box turn
  (decision 469b); only the 2.00 calm mi cap applies (`:501`, `:516`).
- **The box-turn cap** (`BOX_TURN_CAP_FT`, `:235`; applied at `:501`, `:514-515` and
  `:712-715`): at a signal, the whole left, oncoming part and merge together, never costs
  more than 0.14 calm mi [0.23 km; 750 ft]. That is the price of the two-stage box turn
  the rider can make instead. The cap is applied again after the time of day (section 7),
  so rush hour never lifts a signalized left above it. Away from a signal the whole left
  is capped only at 2.00 calm mi.
- **A right off a busy road**: 0.003 calm mi [5 m; 15 ft], since it is only slowing down
  (`RIGHT_FROM_BUSY_FT`, `:218`; `:539-540`).
- **A left across a busy road, from one quiet street to another**: the crossing cost
  times 1.5, capped at 2.00 calm mi (`:568-571`).

## 6. Slip lanes

Crossing the path of a free-flowing channelized right-turn lane costs 0.19 calm mi [0.30
km; 1,000 ft] (`SLIP_LANE_FT`, `:250`), and half that, 0.09 calm mi [0.15 km; 500 ft], at
a signal (`SIGNALISED_SLIP_FACTOR`, `:251`; `slip_ft`, `:519-520`). It counts only where
the route crosses the channel's path, not where it rides straight past it, and only
where a busy road meets there (`:572-576`).

## 7. Time of day, combining, severity and the avoidance trigger

- **Time of day** (`time_factor` and `assess` in `src/routemaker/intersections.py`): a
  junction with a busy road is multiplied by a factor for the plan's ride time (`when`,
  `src/routemaker/ridetime.py:39-48`). Weekday rush hours, 7 to 10 AM and 4 to 7 PM, are
  x1.25, and x2 (`UNSIGNALISED_RUSH_FACTOR`) where the rider gives way to an LTS 4 or
  Avoid road that no signal stops: a stop or yield sign on the rider's side, or nothing
  mapped (the owner, 2026-10-23, of Connecticut Ave at Decatur Ave at 7:42 AM: "Raise
  their rush hour weight. That's typically where they are the problem."). Crossing such a
  road, joining it or turning left across it then costs at least 1.86 calm mi (3.0 km),
  ten minutes of riding at the Default ride's 11.2 mph (18 km/h)
  (`UNSIGNALISED_RUSH_MIN_FT`; the owner: "Most people would rather bike 10 minutes than
  wait 5 minutes at a busy crossing for an opening. There are rarely openings."). A trail
  crossing gets the floor too (its colour stays capped at orange), and a divided road's
  median refuge still takes its x0.75 below it. Signals,
  all-way stops, cross traffic that stops, and LTS 3 roads keep x1.25. Other weekday hours, to 9 PM, are x1.0, and so are a weekday federal
  holiday and Sunday 6-9 PM (the owner, 2026-11-08; from 6 PM in round 3: "Let's just go at 6 on Sunday."). Weekend daytime is x0.85. Night, 9 PM to 7 AM on every day of the week, weekend nights
  included, is x0.5 where the crossed road lies in a Census urban area and x0.85 where it
  does not (decisions 468a and 469c to 469e). A road whose urban flag is not known (a
  segment table built before that column) takes x0.85, the smaller reduction. A plan with
  no ride time takes x1.0. A night plan routes on the standard graph, as a weekday plan
  does (`src/routemaker/ridetime.py:22-24`). Quiet-street stops are not scaled, because
  they make no event. The factored cost is capped at 2.00 calm mi, and a signalized left
  is held at the box-turn cap (section 5). These are typical values, not measured ones.
  Where the ride time moved a flagged junction's cost by a foot or more, its
  `intersections` row carries `time_band` (`weekday_rush`, `weekend` or `night`;
  `Event.time_band`, set in `assess`), and the planner adds the words after the figure:
  "more at rush hour", "a little less on weekends", or "less at night" (decision 468a: "shown in the panel/chart in words ("rush hour")").
  Off-peak, with no ride time, where a cap holds at any hour, and on a rated junction it
  is null and nothing is said. Nearby junctions merged into one (a divided road's
  refuge credit, `merge_nearby`) carry the same sum with no ride time
  (`Event.untimed_ft`), so a merged row names the hour only where it moved the merged
  cost. The words never give the factor: a night junction is x0.85
  until the rebuild brings `road_urban` and x0.5 in town after it (469d, 469e), and the
  same words are true of both. The panel's ride-time hint and the rider page say the
  same in general terms, without "most of all in towns" for the same reason.
- A junction takes the **largest** of the costs that apply to it, not their sum (`take`
  in `cost_of`, `:523-581`).
- Events that follow one another no more than 148 ft [45 m] apart along the route are
  combined into one (`merge_nearby`, `:823-853`; `MERGE_WITHIN_M` and `MERGED_SHARE`,
  `:786-787`). This catches a divided road's two carriageways, or a trail crossing beside
  a road junction. Within the group, several crossings of the same road (matched by name)
  count once: the costliest, with the median credit if it is a divided road. The combined
  cost is then the costliest event plus half of each of the others, capped at 2.00 calm
  mi (`:839-841`). Combining never makes the color worse than the worst single event's.
- **Severity** (`ORANGE_MIN_FT` and `RED_MIN_FT`, `:267-268`; `severity_of`,
  `:604-609`): **orange** from 0.15 calm mi [0.24 km; 800 ft], and **red** from 0.59 calm
  mi [0.94 km; 3,100 ft]. The color is read after the time of day, so a rush-hour plan
  has more orange and red junctions and a night plan fewer. Red was 0.55 calm mi [0.88
  km; 2,900 ft] until 2026-10-10, when the 468 sample re-run showed that 21 of its 38
  rush-hour orange-to-red changes were one case: an ordinary unsignalized left onto an
  LTS 3 road (0.45 calm mi [0.73 km; 2,400 ft], times 1.25 at rush hour = 0.57 calm mi
  [0.91 km; 3,000 ft]), pushed just over the line by the factor. At 3,100 ft it stays
  orange at rush hour. The owner chose this on 2026-10-10 ("Raise red slightly"). A stopped crossing of an LTS 3 road is orange, or red when the
  road is fast and wide (with no traffic count mapped, 50 mph [80 km/h] or more with three
  lanes each way: 0.62 calm mi [0.99 km; 3,250 ft]). A stopped crossing of an LTS 4 road is red, unless the road is
  both slow (25 mph [40 km/h] or less) and lightly used (5,000 vehicles a day or fewer),
  when it is orange. A signal is neither, at any hour.
- On **Mass Ride** the color follows the busy road's own tier instead: orange for LTS 3,
  red for LTS 4 or Avoid, and only for crossings, lefts and slip lanes (`assess`,
  `:719-745`). The cost is still the model's.
- **Red is also the avoidance trigger.** RouteMaker's search plans again around the
  approaches to junctions whose cost, after the time of day, is red or more
  (`REFINE_MIN_EVENT_FT = RED_MIN_FT`, `src/core/refine.py`; used in
  `refine.crossing_targets`). It does not do this on Mass Ride.
- **The debug list.** `debug_junctions: true` on a route request adds `junctions_debug`
  to the answer (`RouteIn.debug_junctions`, `src/core/api.py`): every junction event, flagged
  or not, with its cost in feet and calm miles, severity, ride-time factor and whether the
  speed was assumed (`JunctionDebugOut`, `src/core/api.py`;
  `routing._junction_debug_rows`, `src/core/routing.py`). It holds only facts about the route.

## 8. The preset's weight

How much of a junction's cost counts depends on the traffic-stress slider: 0.25 at 0,
rising in a straight line to 1.0 at 70 (Default) and staying at 1.0 above that
(`intersection_weight`, `INTERSECTION_WEIGHT_AT_ZERO`, `src/core/refine.py`;
`STRESS_DEFAULT_AT = 70`, `src/core/presets.py`). Mass
Ride's routing charges no junction cost, because the calm search that adds it does not
run for Mass Ride ([routing-costs.md](routing-costs.md)). The rolling stress chart
([stress-number.md](stress-number.md) section 4) uses the same weight, for every junction
the model charges for, flagged or not (`src/routemaker/calm.py:153-161`, `:219-230`;
the weight is passed in as `refine.intersection_weight(stress_dial)`, `src/core/routing.py`). At the top of the slider it
counts the worth rule's exchange instead (red 5 x 2 x the cost, orange 5 x 1, unflagged
0; 10 in place of 5 with a target). Mass Ride has no rolling stress chart.

## 8a. Raters' junction ratings

The 2026-11-19 junction run rated every junction a bike rides through. Each movement got
a stress level on the road scale and the seconds a rider loses there, kept as two numbers.
The movements are `cross` (straight across the busiest road), `left` (off or onto it) and
`along` (straight on along it). The run is described in
`reports/bike-infra-guide/junctions-run-FINAL.md`, in the project files.
`manage.py load_junction_raters` loads it into `JunctionRater`, one row for each node of a junction, replacing every row. It
drops a movement that cannot be made, and one the one-way check flags, because the router
already knows which moves are legal. A plan reads the rows within reach of its nodes
(`core.junction_raters.near`). A route's node matches a rated node within
`RATER_MATCH_M`, 3 m, so the same node. A sidepath's crossing a few metres from an
arterial's junction never reads the arterial's crossing.

- **Stress.** The movement the route makes at a rated junction (`rater_move`: a left is
  `left`; staying on a road past streets no busier is `along`; otherwise `cross`) sets
  the junction's cost in place of the model's (`rater_event`). A right turn keeps the
  model's figure. An approved rider rating still comes first, and a Mass Ride keeps its
  own reading. A left that does not turn off or onto the busiest road at its node takes no
  rating (`Junction.meets_top`), nor does one where only driveways, parking aisles and paths
  meet: that node carries the rating of a road met elsewhere in the junction. It keeps the
  rating where the rider's own way is itself busy, as a sidewalk along a busy road is.
- **Below 2.5 the cost is nothing** (the owner, 2026-11-20, "Build, free below 2.5").
  From 2.5 up the cost follows the model's own scale (`RATER_COST_FT`): 800 ft at 2.5,
  1,600 at 3, 2,800 at 3.5, 4,000 at 4, two miles (10,560 ft) at 5, and 7,280 at 4.5.
  The 4.5 figure is halfway between 4 and 5, Claude's default and unmeasured. The ride
  time multiplies it as it does the model's cost (section 7), without the model's floors.
  One exception: a crossing or left rated 2 (up to 2.5) where the rider gives way to
  traffic that does not stop (a stop sign or nothing on the rider's approach, a crosswalk
  alone included; not a signal, an all-way stop or a stop for the cross traffic) costs
  400 ft, half the 2.5 price (`RATER_GIVE_WAY_FT`, `rater_gives_way`; our default,
  unmeasured), with no dot on the map. The owner, of Fairfax Rd's zebra crossing of Wilson
  Ln (MD 188), Bethesda, beside an all-way stop: "It's a quality crosswalk and a great
  step, but a 4 way stop is well protected." 1.5 and below still cost nothing.
  A junction rated 2.5 or more for some movement is read even where no road there is busy.
- **A divided road is charged once.** Both of its carriageway nodes carry the whole
  road's crossing, so its rated crossings count at the dearest node, with no refuge credit
  (`_one_road`).
- **Waits.** The raters' seconds run long against the measured ones: crossing at a signal,
  the median rating is 30 s against 13.5 s measured on the owner's rides. So a wait the
  delay model times keeps its own figure, scaled by the rated seconds over the median for
  the same control and movement, and held between 0.5x and 2x
  (`junction_delay.rater_scaled`; the limits are Claude's default, unmeasured). The
  measured figures set each class, and the raters rank junctions within it.
- **All-way stops.** Where the junction model reads an all-way stop (a stop sign on the
  rider's approach and on a crossing road's, OSM `stop=all` included), the delay model
  times one stop, `STOP_DELAY_S` (8 s), not the wait for a gap in a busier road
  (`intersections.all_way_points`, `junction_delay.waits`). A rated all-way stop below 2.5
  keeps its event at nothing so its point reaches the delay model, as a signal's does.

## 9. Still open

Everything above is built. These points are not settled:

- **All-way stops read from side streets:** a stop sign on the opposite side street with a
  different name can be read as a cross stop, so a two-way stop there is timed as one stop and
  skips the rated-2 give-way price. All-way stops on quiet streets (no event) still get the gap
  wait, not the 8 s stop.
- **The 116-route sample** (decision 468): a new run of the project's 116-route sample,
  with every junction counted, to show the owner before the change is merged. Stephen
  chose to run it after Valhalla 3.9.1 is deployed.
- **The bike box cap** (decision 468): the box-turn cap should also apply to an
  unsignalized left where OpenStreetMap maps a bike box or a two-stage turn box. It is not
  implemented, because the router data does not carry those tags (`:229-232`).
- **The classifier's default speeds** (decision 469): 469 asks that the classifier read
  the same statutory defaults wherever it needs a speed. It does in the District (20 mph
  [32 km/h]). In Maryland's urban areas it still reads the MDOT imputation by road
  class, 25 to 35 mph [40 to 56 km/h] (`MD_URBAN_DEFAULT_MPH`); Virginia's and West
  Virginia's read the same with minor roads at their law's 25 (`VA_WV_URBAN_DEFAULT_MPH`;
  both in `URBAN_DEFAULT_MPH`, `src/routemaker/stress.py`), and outside urban areas one
  table for every state. Moving
  it would change tiers on many roads, so it waits for the owner. Only the junction cost
  reads the statutory figures ([classification.md](classification.md)).
- **Calm miles and "rush hour" in the interface** (decisions 467 and 468a): each
  junction's cost in calm miles, and the words "rush hour" where the time of day raised
  it, are to be shown in the panel and the rolling stress chart. The answer carries the
  calm miles and the debug list carries the factor, but the interface does not show them
  per junction yet. The night factor is to be described generally ("usually calmer at
  night", 469d).
- **Weekend nights**: night applies every day of the week, weekend nights included, as
  built (469c proposed it). Whether a weekend night should route like a weekday night has
  been asked of the owner.

The options report, `INTERSECTION-COSTS-options.md` (2026-10-09, kept with the project's
reports, not in this repository), modeled option C before decision 469 (with 468's 45
mph [72 km/h] stopgap for an unposted road, and no time of day). Its modeling (not
re-checked for this page) expected little change in which route wins. By calm miles, the
winner changed for 1 of 39 origin and destination pairs, because road stretches outweigh
junctions at Default: a junction was a median 8% of a route's calm miles under the
earlier model and 11% under option C. The visible changes are in the rolling stress
chart, which reads each junction's own `cost_ft`, and in the junction markers.
