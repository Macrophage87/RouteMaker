# Overrides: access against stress

[Index](README.md). An override is an approved row in the `Override` table
(`src/core/models.py`). Unapproved rows never leave the database: the query filters
them out (`load_approved`, `src/pipeline/overrides.py:320-343`). The full file format
and the history of each file are in `fixtures/overrides/README.md`. This page is
the model.

## Three kinds, three places

`HANDLED_KINDS` (`overrides.py:99`). An approved row of any other kind refuses the
rebuild (`src/pipeline/run.py:2269-2287`).

| Kind | What it changes | When | Lines |
|---|---|---|---|
| `access` | Tags on the way, before the transform: only `bicycle`, `bicycle:forward`, `bicycle:backward`, `access`, `oneway:bicycle`, `motor_vehicle` | Before Valhalla's tag transform, so every graph variant derives access from the corrected tag | `ACCESS_KEYS` `:55-57`; `apply_access` `:346-403` |
| `stress` | The way's tier and its adjustment record | After classification. A tier cannot be fed back through the classifier as tags | `apply_stress` `:406-458`; value rules `:106-192` |
| `jurisdiction` | The way's authority, not a routing input | After classification | `apply_jurisdiction` |

Access and stress are separate claims. A way may carry one row of each, and the
Dupont underpass file does: `bicycle=yes` plus a tier-4 stress row. An access row
decides whether a bicycle may ride, and a stress row decides how stressful the ride
is. `motor_vehicle=no` (`:58-65`) is the one access key about cars. It makes the road
a path for the facility class, and then the car-free rule makes it LTS 1
([classification.md](classification.md)).

## A stress row's value

`STRESS_REQUIRED_KEYS` and `STRESS_KEYS` (`overrides.py:110-113`), validated by
`stress_value_problem` (`:134-192`) in both the loader and the rebuild.

| Key | Meaning |
|---|---|
| `tier` | Integer 1-5 (`:119`, `:155-159`). It may be below the classifier's: a down-adjustment ("down adjust a road if this is the better route among similar routes"). A half step is `"half": true` beside the lower tier (1.5-4.5; never above 5, so not with tier 5); **built** (HALF-STEP-EDITOR-plan section 4.1). A floor (`at_least`) with a half compares the full step: a 3.5 floor raises a 3 road to 3.5 and leaves a 4 road alone. |
| `at_least` | Optional. `true` makes the row a **floor**: the way gets max(its tier at that point, `tier`), where its tier at that point is the classifier's after the curated lanes, the corridors and any earlier row for the way (`:436-443`). A way already at or above it keeps its own tier, its rule and no adjustment, and the row is not counted as applied (`:113-118`, `:438-444`; OWNER-DECISIONS 445a-c). |
| `walkers` | Optional. A shared path's walker load, `few`, `steady` or `crowded` (`walk_shared.WALKER_LOADS`). Not stress: the tier is the row's as ever, and the load goes to the segment table's `walkers`, which the route reads as a practical speed cap (10 mph `steady`, 6 mph `crowded`, our defaults; `walk_shared.shared_s`) in the time shown and the ranking. It is the daytime load (9 AM to 9 PM weekdays, 11 AM to 9 PM weekends; our defaults, unmeasured): outside those hours walkers don't count, every load reads as `few` (`walk_shared.loads_at`). A floor (`at_least`) that leaves a way at its own tier still puts its load on the way (`StressResult.walkers`), so a **walkers-only row** is `"tier": 1, "at_least": true` with `walkers`: every way meets a floor of 1, so it keeps its own level and rule (the side-path step that rates a path beside a busy road ~2 included), and only the load is added. Where the way already has an approved stress row, the loader adds the walkers-only row's `walkers` to that row instead (`walkers` in its dry run: the row's tier, `half`, floor, adjustment, reason and evidence stay exactly as they were; refused on a way changed in the road panel, as any row is), so it never replaces a rating. Use a tier-setting row only where the traffic level is also wrong; a later row on the way that names no load keeps an earlier row's (the loader's `update` and a re-rate that retires the row keep it, and reloading the row as it was before the walkers is `present`). |
| `adjustment_id` | Lower-case words joined by hyphens, at most 64 characters (`:121-122`), shared by every way of one stretch and stable across rebuilds. |
| `category` | `speed`, `road_conditions`, `driver_behaviour`, `intersection`, `sightlines`, `better_among_alternatives`, `other` (`src/routemaker/stress.py:326-334`). |
| `visibility` | `public` or `hidden`. |
| `annotation_status` | `proposed` or `approved`. Only public and approved adjustments show their reason (`StressAdjustment.is_shown`, `stress.py:376-379`). Everything else is published as "adjusted" with its id (`exposed`, `:381-394`). |
| `display` | `route_only` (only in the summary of a route over the stretch) or `map` (that, and on a map click). |
| `public_note` | Optional, at most 200 characters. It describes the road and its traffic, never a neighborhood or its people. Words such a note would most likely use are refused (`:123-131`, `:180-191`). |

A row typed into the admin as `{"tier": n}` still sets the tier, as a hidden
adjustment `way-<id>` (`stress_adjustment`, `overrides.py:195-236`). The row's own
`reason` is the owner's words. It stays in the row and its audit trail and is never
shown to riders (`overrides.py:447-452`).

## Order of precedence for a way's tier

1. The classifier (`stress.classify`), then an agency's rating where one rates
   the way, county over state (`routemaker.agency_lts`; the owner, 2026-10-13),
   then the owner's rural floor (`stress.rural_floor`: a rural way open to cars
   is LTS 2 at least), then the owner's service-road step (`stress.service_road_step`:
   an alley, driveway, parking aisle or other service road open to cars at LTS 1 is
   LTS 1.5; the owner, 2026-11-01).
2. The curated bike lane's owner tier, then named corridors (`run.py:2069-2109`).
3. Approved stress rows: a row that sets the tier wins; a floor only raises
   (`run.py:2309`).
4. Car-free for good becomes LTS 1, except where a curated stress row set the tier
   (`run.py:1484-`).

An agency **block correction** (`agency_blocks` in a file) is not a row. It withholds
one fact of a DC Roadway Block record (only the posted speed), so OSM's value stands
and the classifier rates the way from it (`fixtures/overrides/README.md`, "Block
corrections"; `src/routemaker/agency_roads.py`, `withheld_blocks`, `resolve_withheld`;
`run.py:1881-1894`).

## Our own rating on every road (the owner, 2026-11-09)
The owner: "I wanted us to make our own picks", and "We should always list our reasoning for
roads. It should be done independently without looking at agency data. If it agrees, we state
our reasoning and then that it agrees. If it disagrees we need to have more justification."

- **Why rows on every road:** the 2026-11-01 review wrote a row only where its level differed
  from the map's. Where it agreed with an agency (Montgomery Planning, MDOT SHA) no row was
  written, so the agency still decided the road, and a later re-match of the agency's pieces
  could change it (Peach Tree Rd went 2 to 4 in the v0.23.0 build). The 2026-11-09 review
  writes a row for every road it rates, whether or not it agrees.
- **Blind first:** reviewers rate each road from its own evidence (class, speed and whether it
  is posted, lanes, count, shoulder, bike facility) without seeing any agency's level, our
  formula's level or the map's. Rural roads follow the rural table in
  [literature.md](literature.md) ("Oregon's rural segment table").
- **Then compared:** where an agency or the formula differs, a skeptic tries to refute our
  level, and a change needs a concrete fact. Agency ratings are evidence, not authority.
- **The Why line** (`public_note`) gives our reasoning first, then "MDOT SHA agrees" or, where
  we differ, the other rating and the facts that justify ours.

### Roads with no traffic count (the owner, 2026-11-09)
"For all uncounted streets don't apply a uniform standard. Search for what's on that road ... If
there's only sparse houses, or even less, then rate it low ... If there are major destinations on
this road or it's near one, then rate it higher." And: "Put the evidence in the 'why'."

- **Residential and minor streets** (about 140,000 ways): homes per square mile from the 2020
  Census blocks within half a mile, and jobs per square mile from Census LODES 2023 (jobs stand
  in for destinations). The Why line quotes both numbers. Our defaults, not yet measured:
  sparse is under 150 homes and under 200 jobs per square mile; mainly homes is under 1,500
  jobs; destinations is 5,000 jobs or more, which raises a street half a level (to 2 from below 2).
- **Below 2 is still our earlier criteria** (the owner: "allow LTS1 to be defined by our earlier
  criteria ... keep to our current city formula for anything less than 2"). A street below 2 on
  the map keeps that level unless destinations raise it. Sparse houses never take a street below 2,
  and rural streets keep the floor of 2.
- **Pieces of an artery** tagged as minor roads ("Sometimes major arteries are in areas with sparse
  houses", the owner, on New Design Road): a piece within 1,000 m of a collector or main road of the
  same name is rated half a level below that road (our default).
- **Collectors and main roads with no count** keep the level their class and speed give. Census
  destinations can raise them half a level. The 504 of half a mile or more in sparse areas,
  where a lower level was in question, were web-searched, and skeptics checked every lowered one
  ("If an unrated road barely registers on most web traffic, it likely means traffic is too low to
  bother with. However send skeptical reviewers of that claim"). The skeptics changed 50, almost all upward.

## Files, the loader and retire lists

- Owner decisions made in conversation are checked in as versioned files in
  `fixtures/overrides/` (`{"version": 1, "decided", "decided_by", "rows": [...]}`).
- `manage.py load_access_overrides` (alias `load_overrides`,
  `src/core/management/commands/load_overrides.py`) loads one file from standard input.
  It is **dry unless `--confirm`**. It attributes the rows to the instance admin named
  by `--actor`, which is checked to be an active instance admin but is not
  authenticated, and every audit entry says so (`load_access_overrides.py:11-21`, `:78`,
  `:200-231`). It writes each row approved, with audit entries for the add and the
  approval. It is idempotent, and it refuses the whole file before writing anything on a
  malformed row, a disallowed key, a way named twice, or an approved row on the same way
  that disagrees.
- `retire`: a top-level list of `{"kind", "osm_way_id", "value", "reason"}`. Each entry
  is a row as it was loaded, plus the decision that withdraws it. The loader deletes
  every approved or proposed row of that kind, way and exact value, audited as a delete
  with that reason, before it plans the file's own rows. A replacing row on the same way
  is then not refused as a conflict. A stress row's `walkers` are not part of the value
  matched: the row as loaded is retired after walkers were added to it, and a replacing
  row that names no load keeps its walkers. A walkers-only entry takes its `walkers` off
  the way's own row they were added to (audited as a change) and leaves the row. A row
  already gone is `absent`. A file may retire rows and load none (`load_access_overrides.py:50-57`, `:156-197`, `:329-356`).
- `superseded`: a file that re-points a row at new ways keeps the old way listed with
  `replaced_by`. The old database row must then be deleted in the admin
  (`fixtures/overrides/README.md`, "Fingerprints").
- **Undo**: `approved` is read-only in the admin, so a loaded row is deleted (audited),
  and a deliberate removal also takes the row out of the file in a reviewed commit, or
  the next load recreates it.
- Rows take effect at the **next rebuild**; `manage.py spot_fix` also puts a file's levels on the
  live map at once (docs/OPERATIONS.md, "A mistake found in a finished map"). The routers keep what they were built with
  until then, or until `manage.py spot_fix_routers`. Some files depend on others and must be loaded in order (the crossings
  install first, then the east-of-the-Anacostia file before the military reopenings);
  docs/OPERATIONS.md, "A deploy that changes the crossings fixture or loads access
  overrides", has the procedure.

## The owner's sign-off rule (453a)

- **Overrides are never created or loaded automatically.** No heuristic, script or
  agent writes override rows on its own initiative.
- The owner's acceptance of specific overrides **in chat is the sign-off**. An operator
  may then load them: dry run first, then `--confirm` as the instance admin, stopping on
  any mismatch.
- The stress editor keeps the rule. An instance admin's edit is that admin's own act. A
  signed-in rider's suggestion goes to a separate table (`stress_suggestion`) and is never
  applied automatically: an admin approves it now (as their own edit), deletes it, or
  (460.5) sends it to Discord as a copy-paste plain-English poll and decides later
  (HALF-STEP-EDITOR-plan sections 5.1-5.3; the owner, 2026-10-10; docs/OPERATIONS.md,
  "Rider suggestions"). **Built.**
- The editor can change a whole named stretch at once (441g, 460.3): one override row a
  way, all sharing one `adjustment_id`, so the stretch reads as one adjustment. It ends
  at a junction with a road of another name at 2.5 or above (docs/OPERATIONS.md, "The
  whole named stretch"). **Built.**

## Re-matching by fingerprint (OWNER-DECISIONS 282)

OSM way ids do not last: a mapper splits or merges a way. Each row in a file carries
a `fingerprint` of its way: `name`, `highway`, `length_m` and a simplified `line`
(`src/pipeline/rematch.py`, `fingerprint_of`). The database row has none, so the
rebuild reads it from the image's copy of the files (`rematch.load_fingerprints`).
When an approved row's way is missing, `rematch.resolve` (`rematch.py:534-`, called at
`run.py:2293`) looks for ways of the same name and class along the stored line. Its
constants are at `rematch.py:63-95`:

- within 20 ft [6 m] of the line (`TOLERANCE_M`);
- 90% of each way's length on it and 90% of the line covered;
- each within 30 degrees of the line's direction;
- together within 1.25 times its length.

It applies the row to all of them only when that is unambiguous. It declines when two
ways run side by side, when another way of the name overlaps it beyond an end-on
neighbor, or when a target already carries a different row. Every missing row is
reported as `rematched`, `covered`, `failed` or `drifted` in
`override-rematch.md`/`.csv` in the rebuild's report directory and summarized in the
run row. A failed row is left as it was and still counted as matching no way. A row
typed into the admin has no fingerprint and cannot be re-matched. Nor can the
crosswalk-links file's rows, which by decision 442 carry way ids only.

## Facts changed since rated (the owner, 2026-11-12)

The re-match watches a way's line, name and class only. A pinned level (an own-picks
row, or any stress row that states its facts) also rests on the road's speed, lanes,
traffic count and bike facility, and those can change under it: a new protected lane, a
lower posted speed, a new count. Each own-picks group's `evidence` sentence already lists
those facts, and a row or group may carry them as a `facts` object instead
(`src/pipeline/rated_facts.py`, `FACT_KEYS`). A rater run whose rows carry neither names a
facts file in `fixtures/overrides-manifest.json` (the entry's `facts`): the 2026-11-13
re-rate's, `fixtures/rated-facts/2026-11-13-rerate.json`, holds the facts each group's rater
was given, written from the run's inputs by `scripts/analysis/rerate_facts.py`, so all of its
282,316 ways are checked; there a lane change is the through lanes a direction the classifier
reads, as the raters were given them. Only live files are read. At each rebuild `rated_facts.compare`
checks each pinned way whose applied row is the one that stated the facts (matched by
`adjustment_id`) against what this extract and the agency layers now say, and writes the ways whose facts moved to `rated-facts-changed.md`/`.csv` in the
rebuild's report directory. What counts as moved (our defaults, unmeasured): a
different class; a speed now read or no longer read, or 5 mph or more apart; a different
`lanes` tag; a count where there was none, or more than 20% outside the stored band;
a different bike facility class. A count that disappears is not listed (the match
changed, not the road). Class and `lanes` are read from the way's own OSM tags, as the
own-picks sweep read them; speed, count and facility from what the classifier read
(agency overlay and curated lanes included).

Not checked: a road re-rated since (a road-panel edit or Review ruling replaces the row),
and any row that states no facts: hand-written rows, and the rows that replace own-picks
rows (the North Bethesda lanes, 2026-11-10; the 2026-11-12 recheck's 12,396 ways), since a
replacement often exists because the old facts were wrong. A replacing file states its own
`facts` to be checked. The report says how many pinned roads were checked and how many
have no stored facts, and the rebuild warns when those pass 10% of the pinned ways.

The road **keeps our level** (the owner's call, 2026-11-12: "Keep our level, queue it
for you"). The list is Review's queue "Facts changed since rated", where Accept keeps the
level and Change LTS re-rates the road.

## How sure a level is (the owner, 2026-11-12)

The road panel's first line says how sure the level is, a few words after it ("LTS 2 ·
Fine for adults · inferred from surroundings"), and the details repeat it in a "How
sure" row (`core.segment_info.evidence_grade`): **measured** (a traffic count and a
known speed limit: posted, an agency's record or a curated speed), **part assumed** (one
of them), **inferred from surroundings** (neither), or **rider-checked** (the owner's own
level from the road panel or a Review ruling, or a reviewed community rating). It reads what the
level rests on, not who set it, so an own-picks road with no count or speed sign reads
"inferred". Paths and trails have none. Plan's route summary does not mention it (the
owner's pick).
