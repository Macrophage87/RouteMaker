# What a tier costs a route today

[Index](README.md). Sources: [literature.md](literature.md). Junctions:
[intersections.md](intersections.md).

Stress reaches a route in three layers:

1. **The Valhalla graph** (Valhalla 3.9.1, MIT license). Tags are written per way at
   graph build, and a weight, `use_roads`, is sent per request.
2. **RouteMaker's own ranking** (`src/core/refine.py`, `src/core/routing.py`). It
   reads the live segment table at route time and runs the calm search, the guards,
   the LTS 4 hold, the strict order and the worth rule.
3. **The junction model** (`src/routemaker/intersections.py`). It gives each junction
   on a traced route a cost in feet of quiet riding, which the ranking adds in.

Turn, gate, surface and hill costs are sent at every slider position and do not
depend on the tier (each preset's `_preset(...)` row and `presets.costing`, `src/core/presets.py`),
with one exception: above 80 (`STRESS_TODAYS_TOP`) the turn charge (`maneuver_penalty`) rises
to 15 s (`CALM_MANEUVER_PENALTY_S`, our default, not measured), and the calm search's ranking
adds each turn at that price (`refine.turn_m`). A ride type that already charges more keeps its own.

More turn rules (2026-11-12 on):

- **Every setting** (the owner's yes, 2026-11-12). `presets.TURN_CHARGE_EVERY_SETTING` (True) builds owner
  decision 254's "every preset": 15 s at every position, Default's 70 included; `turn_m` at every position
  (it counts a turn that stays on a trail's name too, which Valhalla's charge skips); and the side-street
  dodge pass asks a dodge to avoid its 50 m tie step plus each turn it adds, at the router's own price in
  metres of LTS 3 (`dedodge.turn_lts3_m`, about 22 m a turn at 70). The route scorecard's before/after
  (38 trips): at 70, 4% fewer turns with LTS 4 flat; at 25 (Go's More direct), 7% fewer turns but 1.7 mi
  more LTS 4 in all (Germantown to Poolesville, Old Town Bowie). The owner chose every setting anyway.
- **Sharp turns and jogs weigh more** (2026-11-20, the owner: "see if you can find ways to further
  penalize repeated sharp turns"). The ranking counts a route's turns as `refine.turn_load` weighs them:
  one a turn, one more for a sharp turn (Valhalla's sharp right or left), two more for a U-turn, and one
  more for a turn within 100 m (`refine.JOG_M`, the jog Ride says as one cue) of the turn before it, a
  slight bend included, as Ride counts it. So
  two sharp turns 40 m apart rank as five turns, not two, at a sharp-turn weight of 1 (see Sharp-turn weight below). The router itself can't price a turn by what
  came before it, so this works where routes are compared (`turn_m`), not inside Valhalla. The turns
  shown stay a plain count. The side-street dodge pass still counts a dodge's turns plainly
  (`dedodge.turn_count`, by heading). Our defaults, not measured.
- **Turns cost by speed** (2026-11-20, the owner: "Turns should be penalised by turning speed/estimated
  time. Road bikes that go at 20 miles an hour really don't like them. However switchbacks on climbs are
  less of an issue"). Each turn type has a cornering speed from its path radius and a comfortable 15°
  lean (`refine.corner_speed_ms`: about 20 mph for a slight bend, 11.5 mph for a plain turn, 8 mph
  sharp, 6 mph for a U-turn). A rider arriving faster brakes to it and speeds up again after, and the
  seconds that loses (`refine.turn_lost_s`, braking 1.5 m/s² and picking up 0.8 m/s², the junction
  model's) are ranked at the ride's sharp-turn weight. The speeds are the router's own before and after the turn, so they carry
  the ride type's pace, the rider's and the hills. A sharp turn costs about 3.1 s at 20 mph and 0.3 s at
  11 mph. A turn at a junction that already has a wait (a stop, a signal, a give-way) loses nothing
  more, and a speed is read only off a stretch of 100 m or more (a maneuver's time holds the router's
  own seconds for its turn). A turn reached no faster than its cornering speed (a switchback on a climb)
  counts as one plain turn, without the sharp, U-turn or jog extras. Radii and lean are our defaults,
  not measured. A bend along one road or trail is not a turn in the router's directions, so it is not
  charged at all.
- **Wait weight** (`presets.WAIT_WEIGHTS`). A second stopped at a junction counts this many seconds of
  riding when routes are ranked; the time shown stays the real wait. 3x on Road Bike (the owner,
  2026-11-02); 2x on Tandem, Cargo Bike, Group Ride, Trailmaxxing, Gravel, Mountain Goat and Mountain Bike
  (the owner, 2026-11-20, for pleasure and training rides; the 2s are our defaults, not measured); 3x on Run; 1x on
  every other ride type, Fast included ("as close to real time as possible"). A rider or the connector
  can raise it, never lower it, up to 5 (`MAX_WAIT_WEIGHT`, `junction_delay.MAX_STACKED_WEIGHT`) in half
  steps: `wait_weight` on POST /api/route, the "Waiting at lights and stops" slider in the Ride
  settings popup (Plan and Go), `waits=N` in a link.
- **Sharp-turn weight** (2026-11-20, the owner: "I find sharp turns pretty fun, but I hate standing at
  lights"). The sharp and U-turn extras and the seconds lost braking for a turn are multiplied by a
  weight of their own, apart from the wait weight (`presets.sharp_turn_weight_for`): 3x on Road Bike,
  2x on Tandem and Cargo Bike, 1x on every other ride type (our defaults, not measured). A rider sets it from 0 to 5
  in half steps
  (`sharp_turn_weight` on POST /api/route, a slider until 2027-01-01,
  `sharpturns=N` in a link), below the ride type's own included. At 0 a sharp turn counts as a plain
  turn and braking costs nothing; the plain per-turn charge and the jog extra stay.
- **"Turns at junctions"** (2027-01-01, Stephen: "the turns slider should be for all turn tolerance";
  `turn_cost_s` on POST /api/route, `turns=N` in a link, Plan's and Go's Ride settings and the ride type's
  (i)). The seconds a plain turn counts as, 0 to 60 (`presets.MAX_TURN_COST_S`), at the router, in the
  ranking and in the dodge pass, in place of the ride type's own 15 or 30 s; the sharp, U-turn and braking
  costs are scaled by the same ratio (`presets.turn_scale`). It took the sliders' place of "Fewer turns"
  and "Sharp turns", which older links still carry. The range is our default, not measured.
- **"Sharp bends"** (2027-01-01, Stephen: "turning so sharply thst you can't go at speed"; `bend_weight` on
  POST /api/route, `bends=N` in a link). The seconds lost braking for a bend away from a junction and speeding
  up again, at the same lean, braking and pick-up as a turn (`routemaker/bends.py`), times 0 to 5
  (`presets.MAX_BEND_WEIGHT`). 0 on every ride type, where nothing is read. The router has no price for a
  bend, so `core.bend_round` asks once round the worst and takes that route only where it is no busier. On OpenStreetMap's lines at
  16 mph: Capital Crescent Trail and Beach Drive 0 seconds a mile, Rock Creek Trail 3, Sligo Creek Trail 4.4.
  The lean, the drawing tolerances, the 10 weighed seconds from which the router is asked and the range are our
  defaults, not measured.
- **The rider's "Fewer turns" and "All paved"** (`fewer_turns`, `paved` on POST /api/route, and the named
  options of POST /api/route/neighbours). Fewer turns charges 30 s a turn (`FEWER_TURNS_PENALTY_S`, Group
  Ride's, Mass Ride's, Road Bike's and Tandem's price) and ranks and de-dodges at that price; All paved raises `avoid_bad_surfaces`
  to 0.9 (`PAVED_SURFACE_AVOIDANCE`). Both our defaults, not measured. Plan and Go offer them as routes to
  choose from only where they do what their name says (frontend `lib/neighbours.ts`); Fewer turns
  was also a switch in Ride settings until 2027-01-01 (`fewerturns=1` in a link).

## 1. Valhalla: graph tags (`lua/routemaker_remap.lua`)

The tier reaches the transform as `rm:stress_tier` (`src/pipeline/run.py:2681`, read at
`lua/graph.lua:67`). Valhalla's bicycle edge cost is `time x (1 + grade +
accommodation x roadway stress)` (sif/bicyclecost.cc). The three writes below change
the cost and never the reported time. Each is written only where the way is already
open to a bicycle (`may_penalise`, `:1195-1208`) and never on a trail-class way.

| Write | Tiers | Effect | Graphs | Lines |
|---|---|---|---|---|
| `bicycle=use_sidepath` | 3, 4, 5 (and OSM's own alleys, priced as LTS 3) | Adds `3 x (1 - use_roads)` to the accommodation factor | All | `:531-576`; `STRESS_PENALTY_TIER = 3` `:1212` |
| Graded: `maxspeed:practical=140`, `lanes:forward`/`backward=15` | 4, 5 | The graph's top speed and lane count, which raise roadway stress. LTS 4's added cost is at least 2x LTS 3's at old slider positions 5-100 (today's about 4 and up) on roads posted up to 50 mph (1.99x at 55, 1.75x at 65) | All but no-trail (`facility_neutral`, `src/pipeline/run.py:1547-1548`) | `:578-611`; `GRADED_*` `:1216-1218` |
| `service=alley` | 5 | Valhalla charges `alley_penalty` each time a route enters an alley from a way that is not one. RouteMaker sends 1,800 s on every preset (`AVOID_ENTRY_PENALTY_S`, `presets.py:167`, sent at `:462`). The edge stays routable | All | `:613-643`; `AVOID_TIER = 5` `:1221` |
| Facility class (not stress) | any | Path `0.1+0.9u`, protected `(0.15+0.6u) x stress`, painted `(0.9+0.05u) x stress`, none `1.0 x stress`; `highway=cycleway` `0.8u` | Not on no-trail | `:1230-1261`, `:1306-` |

Graph variants (`src/pipeline/variants.py`; chosen by `variant_for_ride`,
`presets.py:662-695`):

| Variant | Used by | Stress on it |
|---|---|---|
| standard | Default, Trailmaxxing, Group Ride, Fast, Cargo Bike (no assist) | All three writes |
| weekend (twin of standard) | The same rides at a weekend time | As standard. A road closed to cars all weekend is a path at tier 1 (`run.py:1549-1550`) |
| off-road | Gravel, Mountain Goat (`OFFROAD_PRESETS`, `presets.py:659`) | All three writes. The mountain-bike class is open |
| e-bike | E-bike, and Cargo Bike with assist | All three writes |
| no-trail | Mass Ride | `use_sidepath` (weighted at nothing, since `use_roads` is 1) and the alley charge. No grading, no facility classes |

There is no per-tier knob in a request: `use_roads` is the only stress weight.

### The graded cost, as modeled (docs/DEVELOPMENT.md, "Graded stress")

The added cost per meter, as a multiple of the edge's time, for LTS 3 / LTS 4.
**DEVELOPMENT.md labels its columns 0/25/50/75/90/100. These are positions on the
slider before the 2026-10-01 rescale**, so `use_roads` = 1 - old/100. They map to
today's positions like this:

| `use_roads` | 1.0 | 0.871 | 0.486 | 0.10 | 0.0 |
|---|---|---|---|---|---|
| Position today | 0 | 10 (Fast) | 40 (Group, Goat) | 70 (Default, Gravel, E-bike, Cargo) | 80 (Cargo with passengers) and above |
| Old position | 0 | 12.9 | 51.4 | 90 | 100 |
| LTS 3 added (5 road types) | 0 | 0.47-0.80 (interpolated) | 2.05-4.06 (interpolated) | 4.13-10.54 | 4.75-12.84 |
| LTS 4 added (standard graph) | 0.82-1.14 | 2.44-2.94 (interpolated) | 9.63-11.56 (interpolated) | 26.08-32.62 | 32.14-40.52 |

The five road types are a 30 mph secondary with 1 lane each way; 35 mph and 40 mph
(painted lane) primaries with 2 lanes; a 45 mph trunk with 3 lanes; and a 55 mph
primary with 2 lanes. Values marked interpolated are linear between the table's
columns.

## 2. The slider (`presets.py:175-264`; mirrored in `frontend/src/lib/dials.ts:83-94`)

| Position | `use_roads` (`use_roads_for`, `:247-255`) | Calm rate (`calm_rate_for`, `:258-264`) | Intersection weight (`refine.intersection_weight`, `refine.py:214-219`) | Ranking |
|---|---|---|---|---|
| 0 | 1.000 | 0 | 0.25 | Score |
| 10 | 0.871 | 0 | 0.357 | Score |
| 40 | 0.486 | 0 | 0.679 | Score |
| 70 | 0.100 | 0 | 1.0 | Score |
| 80 | 0.000 | 0 | 1.0 | Score |
| 85 | 0.000 | 0.585 | 1.0 | Score |
| 90 | 0.000 | 1.824 | 1.0 | Score |
| 95 | 0.000 | 4.447 | 1.0 | Score |
| 100 | 0.000 | 10.0 (`CALM_RATE_MAX`) | 1.0 | Strict order + worth rule (`maxcalm_for`, `:310-313`) |

0-70 is the old 0-90, 70-80 the old 90-100, and 80-100 is new. The calm rate is
`10 x (e^(3t) - 1) / (e^3 - 1)` with `t = (s - 80)/20`. A rider may move the slider on
every preset except Mass Ride, which is locked at 0 (`stress_max=0`, `presets.py:543`).

## 3. Each preset's values (`presets.py:588-778`)

| Preset | Graph | Slider start | `use_roads` | Calm rate | Junction weight | Exposure weights (LTS 3/4/Avoid; LTS 2 where set) | LTS 4 hold | Bike type, planning speed | Calm search runs |
|---|---|---|---|---|---|---|---|---|---|
| Default | standard | 70 | 0.10 | 0 | 1.0 | 1 / 2 / 3 | no | Hybrid, 11.2 mph [18 km/h] | yes, crossing rounds |
| Trailmaxxing | standard | 100 | 0.0 | 10 (strict order) | 1.0 | 1 / 8 / 16, LTS 2 0.25 | yes | Cross, 12.4 mph [20 km/h] | yes, leg by leg (`long_calm`) |
| Group Ride | standard | 40 | 0.486 | 0 | 0.679 | 1 / 2 / 3 | no | Cross, 12.4 mph [20 km/h] | yes, crossing rounds |
| Mass Ride | no-trail | 0, locked | 1.0 | 0 | (0.25; not used) | 1 / 2 / 3 | no | Hybrid, 6 mph [9.7 km/h] | **no** (`routing._refine_limit`, `routing.py:1208-1209`) |
| Mountain Goat | off-road | 40 | 0.486 | 0 | 0.679 | 1 / 2 / 3 | no | Cross, 12.4 mph [20 km/h] | no while the climb seek runs (hills start at 100), else crossing rounds |
| Gravel | off-road | 70 | 0.10 | 0 | 1.0 | 1 / 2 / 3 | no | Cross, 12.4 mph [20 km/h] | yes, crossing rounds |
| Fast | standard | 10 | 0.871 | 0 | 0.357 | 1 / 2 / 3 | no | Hybrid, 11.2 mph [18 km/h] | yes, crossing rounds |
| Cargo Bike, carrying cargo | standard (e-bike with assist) | 70 | 0.10 | 0 | 1.0 | 1 / 2 / 3 | no | Hybrid, 8.7 mph [14 km/h] (11.2 mph [18 km/h] with assist) | yes, crossing rounds |
| Cargo Bike, with passengers | standard (e-bike with assist) | 80 | 0.0 | 0 | 1.0 | 1 / 8 / 16, LTS 2 0.25 | yes | Hybrid, 8.7 mph [14 km/h] (11.2 mph [18 km/h] with assist) | yes, crossing rounds |
| E-bike | e-bike | 70 | 0.10 | 0 | 1.0 | 1 / 2 / 3 | no | Hybrid, 14.9 mph [24 km/h] | yes, crossing rounds |
| Bikeshare | standard (e-bike graph for the e-bike) | 80 | 0.0 | 0 | 1.0 | 1 / 8 / 16 | yes | Hybrid, 8.1 mph [13 km/h] (12.4 mph [20 km/h] on the e-bike) | yes, crossing rounds |
| Riding with kids | standard | 100 | 0.0 | 10 (strict order) | 1.0 | 1 / 8 / 16, LTS 2 0.5 | yes | Hybrid, 6.2 mph [10 km/h] | yes, except past 18.6 mi [30 km] of straight line |

**Fast, as direct as possible** (the owner, 2026-11-20: "Make fast faster. Have that as the
subtitle, direct as possible."). A Fast ride left at its own traffic position (10) is planned a
second time at position 0, the most direct, and that route is answered where the time it saves
door to door (riding plus waits) is worth the LTS 4 and Avoid it adds
(`presets.fast_direct_reading`, `routing._fast_direct`):

- It must save at least one minute.
- Busy meters count by level: LTS 4 as 1, LTS 4.5 as 1.25, Avoid as 1.5 (the ranking's own 2 to
  3 for LTS 4 and Avoid, `EXPOSURE_STANDARD`).
- Each unbroken run of LTS 4 and up asks 4 minutes for its first weighted mile, 6 for its
  second and 8 for each mile past [2.5, 3.7 and 5 minutes per km], so one long arterial costs
  more than the same miles in scattered blocks. The ride's own route's runs are taken off, and
  the first quarter mile's worth (a minute) is free.
- It never adds more than a quarter mile [0.4 km] of Avoid.
- A sidewalk rated LTS 4 and up, in a run of sidewalk longer than a connector (100 m,
  `sidewalks.CONNECTOR_M`), counts as Avoid in the weight and in that cap, as Fast's own ranking
  counts it (`EXPOSURE_OFF_SIDEWALKS`). Until 2026-12-10 it counted as LTS 4: on the all-types
  retest's ten Fast trips 5,046 of 12,184 m of LTS 4 was sidewalk.

Where the position 0 route saves the minute, position 5 (halfway to Fast's own 10) is planned
and weighed the same way, so a suburban ride has a middle route; of two that win, the one with
the larger margin (seconds saved less seconds needed) is answered. Until 2026-12-10 the first
win was taken, so the middle was never weighed where position 0 won (Bethesda to Poolesville:
51 minutes saved, 2.94 unbroken miles of LTS 4). There is no third plan where position 0 saves
under a minute (most city trips), nor where it wins and its busy road asks nothing past the free
quarter mile (the middle could have the larger margin only by being quicker). Each of the two is planned only
with 10 s of the plan's budget left (`FAST_CANDIDATE_MIN_S`; a direct plan took 1.4 to 7.8 s on
the retest PC, four trips, 2026-12-10). The answer's `fast_direct` lists each candidate (seconds
saved, weighted busy meters added, seconds needed, whether it won), which was taken, and
`limited: "time"` where one was not planned or was cut short; such an answer is not kept in the
answer cache. A candidate cut short is still weighed; one with stretches it could not rate is not.

The minute, the quarter mile and the 4, 6 and 8 minutes are our defaults, not measured. Until
2026-12-10 the quarter mile was a flat cap. Measured on 16 public trips (2026-11-20), mostly in
the cities: planning every Fast ride at 0 saved 20.7 minutes in total but doubled the LTS 4
miles (4.1 to 8.6) and made one trip 8.2 minutes slower; the flat cap saved 14.8 minutes with
LTS 4 flat (+0.12 mi). In the suburbs it never fired, since the direct road there is LTS 4 for
miles (the route-fitness review of 2026-12-10: Glenmont to Olney 73 minutes on Fast against 51
at position 0; Wheaton to Rockville 61 against 46; Laurel to College Park 89 against 76). A
first trade, a flat 4 minutes a busy mile at any level, then took Wheaton to Rockville at 56%
LTS 4 and 4.5, 2.8 mi of it unbroken, on a 20 s margin (900 s saved against 880 needed); by the
rule above that route needs about 1,360 s and the ride's own is kept, while Anacostia to Dupont
(295 s saved for 0.3 mi more LTS 4) is still taken. Not yet measured on the scorecard. A moved
slider, Go's quick first route and a followed line are planned once, as before. The slider the
rider sees stays at 10.

Every preset sends `alley_penalty` 1,800 s (`presets.py:462`). "Calm search runs" means
`refine.refine` is called: at a calm rate of 0 it makes up to five crossing-only rounds, each
excluding the red crossings the last round's route took as well, and all of them run even
when a round finds only the next red crossing along (`CROSSING_ONLY_ROUNDS`); above 0 up to 5 exclusion
rounds (`REFINE_MAX_ROUNDS`, `:88`), each taking the last route's red crossings too. Below the
top of the slider each red junction also counts in the score as 10 minutes of quiet riding
(`RED_DETOUR_S`, scaled by the intersection weight) on top of its junction cost, so a way round
one is taken where it costs less than that in everything else. A crossing-only round is held to
the route the rounds began from (2026-12-10, `refine.crossing_round_refused`): on a ride type
without the LTS 4 hold no more than 330 ft [100 m] more rated LTS 4 and Avoid (a stress-averse
ride type keeps its own hold, `more_lts4`, unchanged), and on Fast no more than a minute, or 3%,
more door-to-door time (our defaults, not measured). The search does not run for Mass Ride, fewer than
2 points, a long ride, a climb seek, a span over 18.6 mi [30 km] (except
Trailmaxxing), or too little time (`routing.py:1193-1220`). The exposure weights
come from `Exposure` (`presets.py:339-355`), chosen per carrying choice on Cargo Bike
(`:386-394`, `:719`).

LTS 2 (OWNER-DECISIONS 240): Trailmaxxing and Cargo with passengers weigh a meter of LTS 2
as a quarter of a meter of LTS 3 (`LTS2_WEIGHT`), and Riding with kids as half
(`KIDS_LTS2_WEIGHT`). Every other preset, Bikeshare included, weighs LTS 2 at a tiebreak
share, 0.03 of LTS 3 (`LTS2_TIEBREAK`, 2026-11-14), and 1.5 at half that, so between routes
the router prices alike the one on calmer streets wins, but turns and junctions still decide
(at Default a mile of LTS 2 costs about what two turns do). The weight enters exposure and
the strict order's second key, and at every calm rate a score term: LTS 2 meters x the
weight x LTS 3's added router cost at the request's `use_roads` in quiet meters
(`refine.lts3_added_m`, about 4 at 80). It never reaches a router request:
LTS 2 is never an exclusion target and never starts a trail seek (`refine.seek_weights`).

## 4. RouteMaker's ranking

### The score (below the top of the slider)

`Analysis.score`, `refine.py:339-343`, in the router's cost seconds:

    score = router cost + quiet_cost x (rate x exposure_m + weight x junction_m + climb_weight x climb_m)

- `quiet_cost` = 2.2 x the time of a meter at the request's speed (`QUIET_COST_FACTOR`,
  `refine.py:141-144`, `quiet_cost_per_m` `:179-186`). That is 0.44 cost-seconds a meter
  at 11.2 mph [18 km/h].
- `exposure_m` = the meters of each tier times its exposure weight (`refine.py:657-661`).
  LTS 1 and unknown count 0, and LTS 2 counts its ride's weight: the 0.03 tiebreak on most
  rides, more on those that weigh it (section 3). At every rate the score also adds
  `lts2_weight x lts3_added_m x lts2_m` inside the brackets (`refine.lts3_added_m`).
- `junction_m` = the summed junction costs in meters (`intersections.penalty_m`).
- A candidate replaces the best only if it beats it by more than 10 cost-seconds
  (`IMPROVEMENT_EPS_S`, `refine.py:140`, `:570`). Where the calm search runs with a calm
  rate (above 80), a longer one must also be worth its extra miles, by the worth rule
  below at `worth_ratio` (`refine.py:522-528`, `:567-572`): 1 + 4 x the calm rate over
  its top, about 1.2 at 85, 1.7 at 90 and 2.8 at 95 (with a target, the target prices
  below apply instead: 10 up to it and 2.5 past it, `distance_charge_m`,
  `refine.py:514-519`) (the owner's "One rule", 2026-10-10,
  filed under OWNER-DECISIONS 435; not yet in the decisions file). Crossing avoidance
  alone (80 and below) has no such bar.

### The calm search (`refine.refine`, `refine.py:755-824`; `_search` `:1521-`)

It reads the router's route, then excludes (`exclude_locations`) the LTS 4 and Avoid
stretches first, and later every LTS 3 stretch of the newest candidate. Each sample
is one point per edge middle, 131 ft [40 m] apart, at most 60 a round and 150 in
all, and never within 0.31 mi [500 m] of an end or a via point (`refine.py:112-130`,
`calm_targets` `:712-737`, worst first `:1535-1536`, `:1554-1556`). In each
round, at every calm rate, it excludes the approaches to junctions of 3,100 ft [945 m] or
more (red),
and those junctions themselves (every edge within 49 ft [15 m]), at most 3 junctions a round
(`crossing_targets`). A red junction near an end or a via point is a target too (routing hunt 4,
J4-1); where a round with it finds no route (the only way out of a cul-de-sac), the round is asked
again without it, and it is not asked again. Mass Ride is skipped (`ctx.group`).

### The guards

- **Traffic wins**: a candidate whose exposure is more than 2% plus 164 ft [50 m] over
  the router's first route's is not taken (`EXPOSURE_TOLERANCE`, `EXPOSURE_SLACK_M`,
  `refine.py`, `_allowance`, `_busier`). Avoid-rated junctions' penalties and
  red junctions' costs count as exposure on both sides, one for one (`_busier`), so a
  way round a red crossing is not refused for the LTS 3 it rides instead (2026-10-23).
- **`calmer_or_own`**: an alternative the hills slider picked is kept only if its
  exposure is no worse than the router's own route (`routing.py:1009-1044`).
- **LTS 4 hold** (stress-averse rides only): refuse a candidate whose top figure (LTS 4
  and Avoid meters plus red junction cost) is more than 1 m over the router's first
  route, for the whole trip or for any leg (`more_lts4`, `refine.py:959-1012`;
  `routing._hold_refuses`, `routing.py:1000-1006`).
- **No doubling back** (trail seek and wide search, every ride): refuse a candidate that
  rides back over an edge it already rode in the same leg by more than 164 ft [50 m]
  beyond the route it would replace (`retrace_m`, `doubles_back`, `RETRACE_SLACK_M`).
- **Stop matching**: the rider's locations go to the router with a 49 ft [15 m]
  `radius` (`routing.STOP_RADIUS_M`), so a stop is reached by the cheapest way within
  that distance, not only the nearest. A via point is matched to the way it sits on alone
  (`routing.VIA_RADIUS_M`, 0), so a via on a road beside a trail means the road. A via on a
  last-resort sidewalk is the exception: it is asked on the bike way or street beside it
  (`street_front.kerb_point`). Exact spot (`exact_points`) keeps any point where it was put.

### The top of the slider (100): strict order and worth rule

- `Analysis.key` = (top, second, distance) (`refine.py:356-374`). Top = LTS 4 +
  Avoid meters + red junction cost in meters. Second = LTS 3 meters + orange junction
  cost. Distance = actual and effort-equivalent distance blended by the Hills slider,
  plus junction delay and the route's turns as quiet riding (`level3`, `turn_m`). Tie steps are 49 ft, 164 ft and 164 ft [15 m, 50 m and 50 m] (`MAXCALM_STEPS`, `:420`).
- **Worth rule** (OWNER-DECISIONS 268, 271): a longer candidate replaces a shorter one
  only when the stress it saves pays for the distance it adds (`worth_it`,
  `refine.py:531-546`). Stress saved is counted in LTS 3-equivalent meters with the
  *standard* weights on every ride (LTS 3 x1, LTS 4 x2, Avoid x3, red junction cost x2,
  orange x1; `WORTH_WEIGHTS`, `stress_weight_m`, `:445-467`). The price per meter saved:
  - no target distance: 5 m added (`WORTH_DEFAULT`), up to 1.6 x the router's route
    and at least 1 mi [1.6 km] more (`presets.py:287-288`);
  - up to a rider's target distance: 10 m added per meter saved (`WORTH_UP_TO_TARGET`,
    `refine.py:444`; the owner's "One rule", 2026-10-10, filed under 435), half the
    default's price;
  - past the target: 2.5 m added per meter saved (`WORTH_OVER_TARGET`), never past
    1.25 x the target (`presets.py:289`).
- If the top figure improves by more than its tie step, its saving counts on its own,
  so LTS 4 never loses to extra LTS 3 (`stress_saved_m`, `:481-500`).

## 5. The junction model (`src/routemaker/intersections.py`)

Costs are in feet of equivalent quiet-street riding (from the literature review: Broach,
Dill & Gliebe; Eugene; the Oregon and Mineta tables). Only a road at LTS 3 or above is
busy (`BUSY_TIER = 3`, `:46-49`, `:226-227`). Tier 5 reads as 4 (`_tier`, `:333-335`).
The crossed road's tier is the greater of its tier and its unsmoothed tier
(`src/core/junctions.py:765-773`).

| Situation | LTS 3 | LTS 4 / Avoid | Lines |
|---|---|---|---|
| Straight across, from the stopped side | 1,600 ft [488 m] | 4,000 ft [1,219 m] | `STOPPED_CROSSING_FT` |
| Straight across at a signal | 150 ft | 600 ft | `SIGNALISED_CROSSING_FT` |
| Left off a busy road, across oncoming traffic (none on a one-way; x0.4 at a signal) | 800 ft | 4,000 ft | `LEFT_ACROSS_ONCOMING_FT` |
| All-way stop | 75 ft | 75 ft | `:64` |
| Rider on the priority road | 25 ft | 25 ft | `:69` |
| Quiet street meets quiet street at a stop | 10 ft | - | `:75` |
| Right turn off a busy road | 15 ft | 15 ft | `:144` |

The factors, caps and line numbers below predate OWNER-DECISIONS 468; [intersections.md](intersections.md) has the built values.

Factors applied to the stopped-side and left costs (`scale`, `:318-330`):

- speed: up to 25 mph x0.8, 30 x0.9, 35 x1.0, 40 x1.1, 45 x1.2, faster x1.3 (`:113-114`);
- lanes per direction: 1 x1.0, 2 x1.1, more x1.25 (`:117-118`);
- volume: up to 5,000 a day x0.85, 10,000 x0.95, 20,000 x1.05, more x1.2 (`:120-121`);
- rural, stopped side at 45 mph or more: x1.25 (`:124-125`).

The cost is capped at 4,500 ft (`:126`). Turning onto a busy road scales the
stopped-side cost by left x1.5, straight x1, right x0.1 (`:133`). Merging across
lanes to turn left costs 250 ft a lane, capped at 500 ft, the box turn; at a signal
the whole left is capped at 500 ft (`:153-157`, `merge_ft` `:358-362`, `left_from_ft`
`:365-377`). Crossing a slip lane costs 800 ft, half that at a signal (`:168-169`). A
trail crossing with no signal mapped costs x0.5 and is never red (`:88-94`,
`marked_unsignalised` `:445-451`). A divided road counts once, with the median refuge
at x0.75 (`:107`, `merge_nearby` `:660-`). Several events within 148 ft [45 m] add, each
after the costliest at half its cost (`:608-624`). The cost of each junction is the
worst of its movements (`cost_of`, `:384-442`).

**Severity** (`severity_of`, `:604-609`): orange (higher stress) from 0.15 calm mi [0.24
km; 800 ft], red (very high stress) from 0.59 calm mi [0.94 km; 3,100 ft] (`ORANGE_MIN_FT`,
`RED_MIN_FT`, `:267-268`; red was 2,900 ft until 2026-10-10, see
[intersections.md](intersections.md) section 7). **Mass Ride** reads it differently
(`assess(group=True)`, `:560-584`): orange for any flagged crossing or left of an LTS 3
road, red for LTS 4 or Avoid, no marker for a left across a one-way, and the cost
unchanged.

How the cost is used: in the score at the intersection weight (section 4), as targets
for exclusion from 0.59 calm mi [0.94 km; 3,100 ft] (`REFINE_MIN_EVENT_FT`,
`refine.py`), and at the top of the slider as part of the top (red) and second
(orange) figures. Junctions under 0.15 calm mi [0.24 km; 800 ft] count in the score and
not at the top of the slider.

## 6. Avoid, in one place

| Where | What Avoid gets |
|---|---|
| Valhalla | LTS 4's per-meter price (graded, except on no-trail) plus 1,800 s on each entry, on every preset including Mass Ride |
| RouteMaker's ranking, below 100 | 5.66 quiet meters a meter more than LTS 4, as LTS 4.5 (not on Novice and Nervous) |
| Exposure | 3 (standard) or 16 (stress-averse) |
| LTS 4 hold, strict order | Counted with LTS 4 in the top figure, at 1.4 a meter |
| Worth rule | 3 |
| Junctions | As LTS 4 |
| Mass Ride capacity | "Not used by a mass ride" where no width is known (`src/core/segment_info.py:679`). Drawn as "AVOID" in its own style ([drawing.md](drawing.md)) |
| Calm search | Excluded in the first round, with LTS 4 |

LTS 4.5 has no entry charge. Below the top of the slider each meter of 4.5, and of Avoid, costs
5.66 quiet meters more than LTS 4's, and at the top both count 1.4 times LTS 4 in the strict
order. The router does not know it: RouteMaker's own ranking adds it at plan time
([stress-number.md](stress-number.md), section 3).

The 1,800 s entry charge is cost, not time. Since Valhalla's edge factor is never
below 1, it is worth at most 30 minutes of riding. Against a quiet street, which
costs about 2.2x its time (`QUIET_COST_FACTOR`), it is worth about 2.5 mi [4.1 km] of
quiet street at 11.2 mph [18 km/h]. At 12.4 mph [20 km/h] it is 2.8 mi [4.5 km], at
Mass Ride's 6 mph [9.7 km/h] 1.4 mi [2.2 km], at 8.7 mph [14 km/h] 2.0 mi [3.2 km], and
at 14.9 mph [24 km/h] 3.4 mi [5.5 km].
