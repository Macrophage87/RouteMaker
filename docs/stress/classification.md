# How a way gets its tier

[Index](README.md). Sources: [literature.md](literature.md). Junctions:
[intersections.md](intersections.md).

Paths are relative to the repository root and line numbers are
for `main` when this set was written. A tier is set once per data rebuild, in the
`CLASSIFY_STRESS` stage (`src/pipeline/run.py:1942-2143`), then changed by approved
override rows in `APPLY_OVERRIDES` (`run.py:2262-2370`). Stage order is at
`run.py:3266-3280`.

## The scale

| Tier | Name in the code | Words, in the road panel and the legend alike (`frontend/src/lib/stepWords.ts`, `frontend/src/stressStyle.js` `TIER_SHAPES`) |
|---|---|---|
| 1 | `Stress.LTS1` | Comfortable for everyone |
| 2 | `Stress.LTS2` | Fine for adults |
| 3 | `Stress.LTS3` | For experienced cyclists |
| 4 | `Stress.LTS4` | High stress: busy, fast traffic |
| 5 | `Stress.AVOID` | Avoid |

`src/routemaker/stress.py:117-128`. Tiers 1-4 are Furth's levels. Tier 5 is the owner's
"legal but to be avoided" (2026-09-27) and is never produced by the Furth tables. The
panel and the legend use one set of words, the owner's 441l (checked 2026-11-12), and
the half steps have theirs (`STEP_WORDS`): 1.5 "Probably comfortable for older children",
2.5 "Fine for most confident adults", 3.5 "Stressful even for experienced cyclists",
4.5 "A very high-stress road".

## Inputs

| Input | Where it comes from | How it is read |
|---|---|---|
| OSM tags | The region extract (Geofabrik, OSM contributors, ODbL) | `highway`, `maxspeed`, `lanes`/`lanes:forward`/`:backward`, `oneway`, `cycleway*` and width and buffer, `parking*`, `shoulder*`, `surface`, `tracktype`, `smoothness`, `motor_vehicle`/`motorcar`/`vehicle`/`access`, `bicycle`, `expressway`, `service`, `maxspeed:type`/`source:maxspeed` |
| Traffic counts (AADT) | DDOT 2024 Traffic Volume (DC Open Data), VDOT AADT, MDOT SHA AADT, and the DC Roadway Block count where no count layer reached the way | Matched to ways by geometry (`src/pipeline/conflation.py`; the count stage in `run.py`, `conflate_volume`; the whole of it in [counts.md](counts.md)). A trail-class way never takes a motor count. The second side of a road drawn as two one-way ways of one name (residential streets and short splits round an island too, a service lane beside its main road not; `divided.count_sides`) takes the count conflation gave the first, for every agency's counts (`conflation.share_with_carriageways`; Maryland's only before v0.16.0). A street no count line of any layer was a candidate for (in heading, end to end, and covering half of it: one that bends, as Falstaff Road does, 0.58 along one line but pointing away from it; or one that runs past several count lines, none covering half of it) takes the counts it runs along, block by block, the one most of its length carries (every agency's since 2026-11-13; the highest of them until then), and only where no street alongside claims the same stretch (`conflation._along_counts`; the Virginia review, the owner, 2026-10-31). |
| AADT smoothing | `src/pipeline/aadt_smoothing.py` | See below. |
| DC agency street record | DC Roadway Block (DDOT / DC GIS) | Posted speed, lanes, one-way, bike lane, parking and parking width override the way's own tags in the District (`run.py:1992-2028`; `conflation.overlay_road_facts`, `conflation.py:902-`; OWNER-DECISIONS 190). A bike facility OSM maps as a separate way stays there. The owner may withhold a block's speed (`agency_blocks` in an override file; see [overrides.md](overrides.md)). A two-way block of one lane one way and two the other is read as one lane each way (a turn bay, the owner of K St NE, 2026-11-13) only where the OSM way maps a turn-only lane in the direction of the two (`turn:lanes:forward` or `:backward`, not `:both_ways`; `agency_roads.osm_turn_directions`), or a short way of its name split off at either end does (`agency_roads.split_bay_directions`); elsewhere the block's two and one stand (since 2026-12: the rule had read 469 DC blocks, the Calvert St bridge among them, as one each way). Where a road's two directions differ, the panel, the download (`lanes_fewer`) and the raters say so ("2 one way, 1 the other"); the classifier still reads the busier one. |
| Traffic estimates (information only) | FHWA HPMS 2024; Census homes and jobs with this build's counted roads | Not a classifier input: made after the levels are set, and no level, price or graph tag reads it. On a road with no agency count, `segment.volume_estimate` holds the HPMS figure, or the median and usual range of like roads, saying whether homes and jobs were used (`pipeline.traffic_estimates`). The road panel and the raters see it as "Not counted; about N a day". Reviewed ratings may weigh it: 160 streets were re-rated on it (`fixtures/overrides/2026-12-23-traffic-estimate-rerate.json`, less the three streets `2026-12-24-traffic-estimate-putback.json` puts back), and 20 were lowered on it or a state count (`2026-12-24-traffic-estimate-lower.json`). |
| DDOT bus lanes (information only) | DDOT's Bus Lanes layer (DC GIS) and DDOT's bus lane rules (bikes, e-bikes and scooters may use them) | Not a classifier input: no level, price or graph tag reads it. A street way the layer's line runs along, under the same name, carries DDOT's corridor, extents and hours and what OSM maps there (`pipeline.bus_lanes.match`; `segment.ddot_bus_lane`). The road panel and the raters see it as "Bus lane (DDOT bus lanes)", with OSM's reading beside it where the two disagree (the owner's rule: the rater gets both, labeled by source), since DC Roadway Block's bike lane field does not list bus lanes and reads "none" on H St NW. OSM's own `busway`/`cycleway=share_busway` tags are read as before. |
| Urban or rural | The coverage polygon's urban-area layer (U.S. Census Bureau) | Picks the default speed table (`stress.py:142-194`). |
| State | State polygons from the extract (`src/pipeline/states.py`; `run.py:1948-1954`) | DC's statutory 20 mph (15 mph in alleys) for an unposted way; MD and VA urban defaults (`stress.py:198-223`, `:788-806`). A missing state refuses the rebuild. |
| Divided roads | `src/routemaker/divided.py` | A one-way carriageway of a two-way road is scored as the two-way road (`stress.py:816`). |
| Separate bikeway beside a road | `routemaker.facility.separate_pairs` (`run.py:1981-1983`) | Counts as bike infrastructure for the arterial and collector floors. |
| Curated speed limits | `fixtures/speed/` (`src/routemaker/speed_corrections.py`; OWNER-DECISIONS 131) | Fill a missing `maxspeed` only. A posted speed wins, by direction or as a list too (`run.py:2029-2031`). |
| Curated bike lanes | `fixtures/bike_lanes/` (`src/routemaker/bike_lanes.py`; OWNER-DECISIONS 433) | Add a painted lane OSM lacks (`run.py:2032-2034`). The owner's reading then holds the way at LTS 4 on 3 or more lanes a direction or at 45 mph or more (`bike_lanes.owner_tier`, `bike_lanes.py:86-102`; `run.py:2069-2074`). |
| Named corridors | `fixtures/corridors/` (`src/routemaker/corridors.py`; OWNER-DECISIONS 284-286, 294-296) | Set the tier on owner-judged stretches, matched by street name and an axis, not by way id (`run.py:2100-2109`). |
| Override rows | The `Override` table, approved rows only | Applied last. See [overrides.md](overrides.md). |

## Rule order in `classify` (`stress.py:704-746`, `_classify` `:749-1149`)

The order is speed, then facility, then volume, then surface (`stress.py:15-19`).
Each default that stands in for a missing tag errs toward higher stress and is
recorded in `assumed` (`stress.py:135-137`).

| Step | Rule | Lines |
|---|---|---|
| 1 | Trail-class way (`cycleway`, `footway`, `path`, `pedestrian`, `bridleway`, `steps`): LTS 1 | `:777-778`; `classes.py:19` |
| 2 | `motorway`, `motorway_link`: LTS 4 | `:780-781`; `classes.py:33` |
| 3 | Speed: posted `maxspeed` (a `;` list read as its highest part), or without it the higher of `maxspeed:forward` and `maxspeed:backward`; else DC 20 (alley 15); else MD/VA urban defaults; else the urban or rural table by class (an unpaved rural lane is capped at 30 mph) | `:783-806`, tables `:142-223`, `:292` |
| 4 | Lanes per direction (default 1). A `;` list reads as its largest part, and with one direction tagged on a two-way road the other is the rest of `lanes` (review RL-8). An urban multi-lane street is read on the single-lane row. A one-way of up to 2 lanes gets relief. | `:808-822`, `:482-503` |
| 5 | Facility. A separated track: LTS 1. A painted lane: Furth's bike-lane table by speed, lanes and width (beside parking, the 15 ft [4.57 m] reach). Beside parking means a `parking:*` presence key on a side the lane is on (`parking:<side>`, `parking:both`, then the older `parking:lane:*`, an `:orientation` where none of those is tagged), never an attribute such as `parking:both:reason` and never parking on the far side only (`tags.has_parking_lane`, `provision_sides`; hunt 2, S2 and S3, 2026-11-08). A decent lane at 40 mph is LTS 3. A painted lane (or a credited shoulder) on a two-way street with 2 or more lanes each way, or on a one-way street with 3 or more lanes, is LTS 3 at least (review RL-3; the owner, 2026-10-16; one-ways from the 2026-10-29 review). On a one-way street a contraflow facility (`opposite*`, or a side whose own `cycleway:<side>:oneway` runs against the traffic) is not the with-flow rider's, however it is tagged (review RL-2). With no lane, the mixed-traffic table, and the urban two-way floor (LTS 3, or LTS 4 at 30 mph or more over 8,000 vehicles a day) | `:859-895`; tables `:524-611`, `:506-521`, `:632-656` |
| 6 | Paved shoulder 4 ft [1.2 m] or wider: the bike-lane table, never worse than no provision | `:936-990`, `:250` |
| 7 | Volume, on single-lane roads with no provision. Up to 1,500 vehicles a day: one tier down (only to 35 mph, or when the speed was assumed). 8,000 or more: one tier up. Over 1,500 at 20 mph or less: LTS 1 becomes 2. An urban two-way floored road at LTS 4 drops to LTS 3 at 1,500 or less (same speed condition) | `:1023-1064`; thresholds `:298-301` |
| 8 | Floors without a facility: trunk, primary and secondary at least LTS 3 (OWNER-DECISIONS 141); tertiary at least LTS 2 (176). A rideable shoulder is read as a lane instead | `:1080-1098`, `:302-307` |
| 9 | Motor traffic restricted, with no count. `motor_vehicle=no`/`agricultural`/`forestry` (or `access=` the same with bicycles kept): at most LTS 1. `private`/`destination`/`permit`/`delivery`: at most LTS 2. One tier higher where posted over 30 mph. Never on a road open to buses, trucks or taxis (`bus`, `psv`, `coach`, `tourist_bus`, `hgv`, `goods` or `taxi` `yes`/`designated`, `tags.open_to_commercial_traffic`; FOLLOWUP-BUS-ROADS): they are motor traffic, so such a road is rated by its class and speed, is not car-free and is not a path | `:1105-1115`, `:1159-1220` |
| 10 | Rough surface (dirt, grass, `grade4`-`5`, very bad smoothness) floors LTS 1 to LTS 2. Gravel alone moves nothing | `:1130-1131`, `:1223-1237` |
| 11 | Avoid: `trunk`/`trunk_link`/`primary`/`primary_link` tagged `expressway=yes` and *posted* 50 mph or more becomes tier 5 inside an urban area, and so does a `motorway`/`motorway_link` a bicycle is explicitly allowed on (review RL-6) and a `bicycle=use_sidepath` road with its side path mapped beside it (review RL-1; one whose side path is mapped on its own way keeps its Furth tier where that is a track serving both directions, since its one edge is that path: hunt 2, S1, 2026-11-08; where it is only a bicycle-open sidewalk, or a track on one side of a two-way road, the road is LTS 4.5, `USE_SIDEPATH_ON_ROAD_RULE`: the owner, round 3, 2026-11-08, "Make them LTS 4.5. They might be the only way there." Before, such a road was its bare Furth tier, LTS 4 at 40 mph. An agency's level replaces that 4.5 as it replaces any formula tier; a map rebuild is needed for it to reach the graph). A `use_sidepath` road with a painted lane (`lane` or `buffered_lane`, either side) is a mapping error and is rated as if the tag were not there (`facility.painted_lane_on_road`; the owner, round 3, 2026-11-08: "Bikes would be explicitly allowed"; which lanes count is Claude's default). Outside an urban area the same expressway is LTS 4.5 instead, high stress but often no way around it (`rural_expressway`; the owner, 2026-10-17). The Furth rule is kept in the rule text | `legal_but_avoid`, `rural_expressway`, `classify` |
| 12 | Busy roads, from the count, on a two-way road with no provision (the Virginia review; the owner, 2026-10-31). In an urban area a road held at LTS 3 with no side path mapped beside it goes to LTS 3.5 from 12,000 vehicles a day and LTS 4 from 20,000. Outside an urban area a `primary` or `trunk` with one lane each way at LTS 4 goes to 4.5 from 18,000. (The two-lane street still at LTS 2 carrying 5,000 or more a day at LTS 2.5, and the narrow-road reading with a quiet count, are the owner's every-state rules of the same day, in `_classify`.) | `busy_road_steps` |

## After `classify`, in `CLASSIFY_STRESS` and `APPLY_OVERRIDES`

1. **AADT smoothing** (`aadt_smoothing.py`; OWNER-DECISIONS 285, 296, 303) runs before
   `classify`. A way's count is replaced by the length-weighted median of the counts on
   the same street (name without quadrant, same state) within 1,312 ft [400 m], when the
   window holds at least 3 ways and 820 ft [250 m] of road (`aadt_smoothing.py:57-59`).
   It only ever lowers a count. The segment still publishes the agency's count. When the
   raw count gives a higher tier, that tier is kept as `stress_unsmoothed_tier`
   (`run.py:2054-2068`). The junction model and the calm-road breaks read the higher of
   the two, so the volume bunched at an intersection is charged there, not on the link
   (`src/core/junctions.py:765-773`; `src/pipeline/calm_roads.py:21-23`, `:98`). The
   rebuild can be told not to smooth (`RebuildContext.smooth_volume`, `run.py:671`).
2. **Curated bike lane, owner's tier** (`run.py:2069-2074`).
3. **Named corridors** (`run.py:2100-2109`): an entry sets the tier, up or down, for the
   ways of its role (through or side lanes) in its range along the axis. A way with a
   protected lane, a separate bikeway or a path facility is exempt, and so is any
   trail-class way (`corridors.py:27-33`). VALIDATE_SEGMENTS refuses a build whose sentinel
   stretches do not come out as the files say (`src/pipeline/lts_sentinels.py`).
4. **Stress override rows** (`run.py:2309`, `overrides.apply_stress`): they outrank
   everything above. See [overrides.md](overrides.md).
   A row may also carry a shared path's walker load (`"walkers"`: `few`, `steady` or
   `crowded`; the rater brief's "Walkers on shared paths are not stress"). It never moves
   the tier: it is written to the segment table's `walkers` and read at plan time as a
   practical speed cap, 10 mph [16 km/h] for `steady` and 6 mph [9.7 km/h] for `crowded`
   (our defaults, unmeasured; `few` none), the lower of it and a park walk's cap
   (`walk_shared.shared_s`), in the time shown and the ranking. A sidewalk keeps its own
   6 mph. The load is the daytime one (9 AM to 9 PM weekdays, 11 AM to 9 PM weekends, the
   region's time; our defaults, unmeasured): outside it walkers don't count, every load
   reads as `few` (`walk_shared.loads_at`; the owner, 2026-12-13: "Typically on overnight
   hours, pedestrian traffic is never a concern"), by its own
   start time where it has one, else now or the ride-time setting (night outside, the others
   in). Valhalla times a bicycle at its own speed on every edge, so the search asks it once
   more with the kept route's capped runs priced (`refine._walkers_router`).
5. **Side paths beside busy roads** (`run.py`, `rate_side_paths`, `apply_beside_busy_road`;
   `stress.beside_busy_road_step`; the owner, 2026-11-12: protected lanes along roads like
   Old Georgetown Road "are fine for experienced cyclists, they might not be LTS 1"), once
   every street's level is final: after the rows, and after the car-free and ridden-sidewalk
   corrections in `classify_facilities` (so a road closed to cars for good, lowered to LTS 1
   there, never lifts the path beside it). An unnamed trail-class way the rebuild finds along a named street
   (`facility.side_streets`, the same match that names it "path beside ...") and rated a
   flat LTS 1 takes a level from that street: 1.5 beside LTS 3 or 3.5, 2 beside LTS 4 or
   above (the street's busiest way that runs along at least 30% of the path,
   `BESIDE_BUSY_ROAD_MIN_SHARE`). Then half a level more for every 20 points a mile of crossings along its run (its
   ways along one street joined end to end, at least 0.1 mi [160 m]; each street, driveway or
   service-road crossing scores the crossed way's own level, a slip lane 2 more, and a
   crossing mapped as its own way scores the worst road it crosses: "it's not
   always number of crossings, but also how bad they are"), and half a level more where the
   way crosses a slip lane (a `*_link`; `facility.side_path_crossings`), with no cap of its
   own but never past 4.5 ("no upper limit. There could be some really
   terrible bike paths"). Our defaults, not measured. A named trail, a way an owner row set
   and a way already above 1 are left alone; the junctions are still priced by the road's
   own traffic (`intersections.traffic_level`). It runs after step 6 and after the ridden
   sidewalks are raised (`raise_ridden_sidewalks`), so a way either of those already moved
   is not a flat LTS 1 and is left alone. Map,
   road panel and route stress only: the router does not yet price trail-class ways by
   their tier (`lua/routemaker_remap.lua`).
6. **Car-free for good** (`run.py:1484-`, called at `:2511`): a road closed to motor
   traffic outright, including by an approved `motor_vehicle=no` access row, becomes
   LTS 1 and a path, unless a curated stress row set its tier. A more specific tag that keeps
   traffic on it wins: trucks or buses (`motor_vehicle=no` + `hgv=designated`, US 219 Truck at
   Ridgway PA) or cars (`access=no` + `motor_vehicle=yes`, US 60 in Huntington WV;
   `tags.open_to_cars`). A road closed to cars
   only at set times keeps its tier in the table. For a ride inside the closure it reads
   as tier 1 (`src/core/routing.py:377-382`; `stressStyle.js:664`) and is a path on the
   weekend graph (`run.py:1549-1550`).

## Closures are access, not stress

Whether a bicycle may use a way is decided by the access rules, never by the tier.

- OSM's `bicycle`/`access` tags, and the transform's own refusals (`lua/routemaker_remap.lua`).
- Military and secured areas (`src/pipeline/restricted_areas.py:1-40`): every road and
  path inside is closed (`rm:no_bicycle=military` / `secured`). The exceptions are an
  owner override, a numbered public route, a way signed `bicycle=designated` and, at the
  Pentagon, its listed ways (OWNER-DECISIONS 330, 437, 446-446c). Each closed way is
  listed in the rebuild's `military-closures.csv` / `secured-closures.csv`.
- Singletrack, natural-surface park trails and the other `rm:no_bicycle` reasons
  (`src/routemaker/trailaccess.py`, `singletrack.py`). Rated singletrack is closed on
  every graph. The mountain-bike class (`rm:no_bicycle=mtb`) is closed on every graph
  but the off-road one, which Gravel and Mountain Goat ride (`OFFROAD_PRESETS`,
  `src/core/presets.py`; `Variant`, `src/pipeline/variants.py`; OWNER-DECISIONS
  291(2)).
- The standing rule is to **err closed**: when it is unclear whether bikes are allowed,
  the way is closed, and the owner reopens it with evidence through an access override.

A closed way still has a tier in the segment table, but it is not routable. The stress
price is written only where the way is open to a bicycle: `use_sidepath` is never
written over a refusal (`may_penalise`, `routemaker_remap.lua:1195-1208`, `:551-562`).
The motor-restriction cap (step 9) is skipped on a way closed to bicycles
(`stress.py:1197-1210`; OWNER-DECISIONS 444).

## What the tier leaves the rebuild as

- `segment.stress_tier` (1-5), `stress_rule`, `stress_assumed`, the volume source, count
  and year, `stress_unsmoothed_tier`, and the adjustment columns (`schema.py:484`,
  `:571-579`; `src/pipeline/writers.py`).
- `rm:stress_tier` on each way of each graph variant (`run.py:2681`), read by
  `lua/graph.lua:67`, which drives the costs in [routing-costs.md](routing-costs.md).
- The stress tiles' `tier` property (`src/core/stress_tiles.py`), which [drawing.md](drawing.md) covers.
