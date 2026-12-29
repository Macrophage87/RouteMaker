# The traffic-stress model

These pages describe how RouteMaker rates roads for traffic stress, how the rating
is drawn and how it changes the routes it plans. They describe the code as it is on
`main`. They do not propose changes. Owner decision 461 (2026-10-09) was: "Let's keep
what we have currently for now. Just turn that into a number for stress. Let's make
a set of documentation for all of this." Anything not yet built is marked
**planned**.

Cites name a file and, where one helps, the symbol (`presets.STRESS_DEFAULT_AT`). A
`file:line` cite is where the line was when the paragraph was written, and lines move:
search the file for the symbol or the words quoted beside it. New cites name the symbol,
not a line. `tests/test_stress_docs.py` checks that every cited file still exists and
that every `file:line` cite is inside its file.

Riders read a plain-language version of this, linked from the legend and the road
panel, at `/about/stress.html` (`frontend/public/about/stress.html`; `/about/stress`
redirects to it).

## Overview

Each OSM way in the region gets one traffic-stress tier: LTS 1 to 4 on Furth's
Level of Traffic Stress scale, or 5, "Avoid", for a road a bicycle may legally ride
that nobody should be sent onto. Tiers are set once per data rebuild. The classifier
(`src/routemaker/stress.py`) reads the way's OSM tags, agency street and traffic-count
data, and the owner's curated files (speed limits, bike lanes, named corridors). The
owner's approved override rows are applied after that. The tier goes into the segment
table and the map tiles. It also goes into the Valhalla graph as tags, which price
LTS 3 and above per meter and charge a fixed cost for entering Avoid. RouteMaker's own
ranking reads the live tier again at route time, through its calm search, guards and
junction model. Whether a bicycle may use a way at all is a separate question,
answered by the access rules. A closed way has no stress price because it is not
routable. The **stress number** (461) is the tier as a number. Each preset maps that
number to a cost multiplier, read from the weights above. The rolling stress chart
(built, PR #34) adds junction costs to it and draws calm miles per mile along the
route, under the elevation.

## The pages

| Page | What it covers |
|---|---|
| [classification.md](classification.md) | How a way gets its tier: inputs, rule order, AADT smoothing, curated files, closures (access) against stress |
| [counts.md](counts.md) | How a traffic count reaches a road: sources, matching, names, gap fill, Maryland sections cut at busy junctions, implausible counts |
| [overrides.md](overrides.md) | Stress and access override rows, `at_least` floors, `retire` lists, the loader, the owner's sign-off rule, re-matching by fingerprint |
| [routing-costs.md](routing-costs.md) | Valhalla's graph tags and request knobs, the slider, each preset's values, RouteMaker's ranking (calm search, LTS 4 hold, strict order, worth rule), the junction model |
| [stress-number.md](stress-number.md) | The numeric stress value, each preset's cost multiplier per level, half steps as midpoints (built), and the rolling stress chart as built |
| [drawing.md](drawing.md) | Map colors, dashes and widths by level in each palette, zoom rules, half-step drawing (built), the Mass Ride map |
| [intersections.md](intersections.md) | The junction cost model (which roads count, crossing, left, merge and slip costs, caps, orange and red), with its revision (467, 468, 468a), built |
| [rating-model.md](rating-model.md) | The trained models kept as an alternative to the raters and a check on them. They rate no street. They estimate junctions our raters have not reached. |
| [literature.md](literature.md) | The research consulted, what RouteMaker took from each source, and where and why it differs |
| [layers.md](layers.md) | The z12-13 ride layer (calm roads, long paths), Mass Ride capacity, and how stress feeds them |

Source reports this set was checked against (not in the repository):
GEOMETRIC-LTS-model.md (its inventory, re-verified here at `main`; its geometric
proposal is **parked**, see [stress-number.md](stress-number.md)), HALF-STEP-EDITOR-plan.md
(half steps and the editor; half steps are **built**), and LTS-literature-review-2.md (sources).
Owner decisions are cited by number (OWNER-DECISIONS, kept outside the repository).

## Glossary

| Term | Meaning |
|---|---|
| **LTS** | Level of Traffic Stress, Furth's four-level scale (Mekuria, Furth & Nixon, MTI Report 11-19, 2012; Furth, LTS criteria v2.0 2017 and v2.2 2022). 1 is for nearly everyone, 4 only for the "strong and fearless". |
| **Tier** | The integer stored for a way: `segment.stress_tier`, 1-5 (`src/pipeline/schema.py:484`), and `Stress` in `src/routemaker/stress.py:117-128`. |
| **Avoid** | Tier 5. Not a Furth level. The road is legal for a bicycle and best avoided: an expressway posted 50 mph or more inside an urban area (`legal_but_avoid`), a motorway open to bicycles, a `bicycle=use_sidepath` road with its side path mapped beside it (not on its own way), an owner override, or a named corridor. Since v0.8.1 the same expressway outside an urban area is LTS 4.5, not Avoid: high stress, but often no way around it (`rural_expressway`; the owner, 2026-10-17). It stays routable and pays an entry charge. |
| **Closed** | Bicycles may not use the way (OSM access, military and secured areas, singletrack and similar rules). This is access, not stress. When it is unclear whether bikes are allowed, the rules err closed, and the owner reopens a way with evidence through an access override. |
| **Stress number** | The tier as a number, 1-5, with half steps once they exist (461). See [stress-number.md](stress-number.md). |
| **Half step** | 1.5, 2.5, 3.5 or 4.5: a level between two whole tiers (441i-441l). **Built** with the stress editor: stored as the lower tier plus a half flag. 461a: its cost and rule effects are the arithmetic midpoint of its two levels' values. 4.5 is never Avoid (441k). |
| **Cost multiplier** | How many meters of quiet street one meter at a level costs under a preset's weights, counting the tier's added cost only (461). See [stress-number.md](stress-number.md). |
| **Floor** | An override row with `"at_least": true`. It raises a way to the row's tier and never lowers it (`src/pipeline/overrides.py:113-118`, `:438-444`). Also the classifier's own arterial and collector floors (`stress.py:1080-1098`). |
| **Retire list** | The `retire` entries of an override file. They are rows a later decision withdraws, and the loader deletes them before it writes the file's rows. |
| **Preset** | A ride type (`PRESETS` in `src/core/presets.py`). These pages keep the names from before v0.48.0: Default is now Everyday, Fast is Direct, Cargo Bike is Cargo, and Novice and Nervous is Calm. They are Default, Trailmaxxing, Group Ride, Mass Ride, Mountain Goat, Mountain Bike, Gravel, Fast, Cargo Bike, E-bike, Bikeshare, Rebalance Ride, Novice and Nervous, Own bike + Transit and Bikeshare + Transit. Novice and Nervous took Riding with kids' place in v0.7.0 (`PRESET_ALIASES` opens an old "kids" link as it), so the rows below that name Riding with kids describe it; Rebalance Ride rides a share bike, as Bikeshare does. Each sets a graph variant, costing options and where the sliders start. |
| **Slider** | The traffic-stress slider, 0-100. Up to 80 it sets Valhalla's `use_roads`. From 80 to 100 it sets RouteMaker's calm rate, and at 100 it switches to the strict stress order (`presets.py:204-264`). |
| **`use_roads`** | Valhalla's bicycle costing option, 0-1. The only stress weight a request carries. |
| **Calm rate** | Meters of detour accepted per meter of LTS 3 avoided, above 80 on the slider (`calm_rate_for`, `presets.py:258-264`). |
| **Exposure** | A route's weighted busy meters: LTS 3 x1, LTS 4 x2, Avoid x3, or 1/8/16 on the stress-averse rides (`presets.py:353-383`). LTS 2 adds 0.25 on Trailmaxxing and Cargo with passengers and 0.5 on Riding with kids (OWNER-DECISIONS 240), and nothing elsewhere. |
| **LTS 4 hold** | On Trailmaxxing, Cargo with passengers, Bikeshare and Riding with kids, a candidate route may not have more LTS 4 and Avoid meters, plus red-junction cost, than the router's first route (`src/core/refine.py:959-1012`). |
| **Strict order** | At the top of the slider (100), candidates are ranked by LTS 4 + Avoid + red junctions first, then LTS 3 + orange junctions, then distance (`refine.py:356-374`). |
| **Worth rule** | At the top of the slider, a longer route must save at least 1 m of LTS 3-equivalent stress for every 5 m it adds. With a target distance set, the rate is 1 m for every 10 m up to the target and 1 m for every 2.5 m past it. Above 80 and below the top, the same rule applies at a lower rate that rises with the slider (`worth_ratio`: about 1 m for every 1.7 m at 90; with a target, the target prices above apply instead). The 10 and the rule below the top are the owner's "One rule" (2026-10-10, filed under 435) (`refine.py:423-546`). |
| **Junction cost** | The junction model's cost of a crossing or turn, in feet of quiet riding (`src/routemaker/intersections.py`). From 800 ft [244 m] it is orange (higher stress) and from 3,100 ft [945 m] red (very high stress) (`ORANGE_MIN_FT`, `RED_MIN_FT`). |
| **Calm run** | A continuous run of named LTS 1-2 road, broken at every junction with a road at LTS 3 or above. Runs of 2 mi [3.2 km] or more are drawn at z12-13 (`src/pipeline/calm_roads.py`). |
| **Ride layer** | What the stress map draws at z12-13: long paths, calm runs and roads closed to cars at set times, and no road at LTS 3 or above (`src/core/stress_tiles.py:35-42`). |
| **Rolling stress score** | Built (460.12, 461b-461e; `src/routemaker/calm.py`). Calm miles per actual mile over the mile around each point of a route, junction costs and Avoid entries included, on the same scale as the cost multiplier (1 is a quiet street). Drawn under the elevation on every ride type but Mass Ride. Each road is priced by its own routing cost (its own speed, lanes and bike lane, as the router costs it); only where a trace gives no road details does a stretch take its tier's figure, and the chart then says it is an estimate. A Mass Ride has three charts instead (the owner, 2026-10-10: "Have 3 charts for mass ride: Riders per minute, Corker load, Elevation"; built on `claude/v0-4-0-mass-charts`). See [stress-number.md](stress-number.md), section 4. |

## Data sources credited

The model reads OpenStreetMap (© OpenStreetMap contributors, ODbL); DC Open Data
(DDOT 2024 Traffic Volume, DC Roadway Block; CC BY 4.0, adapted); DDOT's Bus Lanes
(DC GIS; the District's data terms), shown to the road panel and the raters only; VDOT traffic
volume (Virginia Roads); Montgomery County Planning Department (Bicycle Level of
Traffic Stress, its LTS 5 used as Avoid); Open Baltimore (City of Baltimore, bike
facilities); and the U.S. Census Bureau (TIGER/Line Shapefiles (2024), 2020 Urban
Areas, for default speeds). The Mass Ride map's riders a minute are the RouteMaker Mass Ride model, from
OpenStreetMap, DC Roadway Block and DC Bike Party counts. docs/SOURCES.md holds each
source's full record and credit line.
The method follows Furth's published tables, written from the tables and not copied
from another classifier (`stress.py:1-13`). The junction costs come from the
literature review's derived values (Broach, Dill & Gliebe's Portland route-choice
model; Eugene; the Oregon and Mineta crossing tables), as cited at
`intersections.py:51-177`.
