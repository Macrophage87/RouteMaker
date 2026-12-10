# Access overrides decided outside the admin

Approved `Override` rows are the plan's one audited path for correcting OSM's
access tags (`pipeline.overrides.load_approved` reads nothing else, and the
rebuild's `APPLY_OVERRIDES` stage applies them). Most rows are entered in the
admin. A correction the owner decides in conversation is checked in here
instead, as a versioned file, so its wording and date are reviewed with the
change and survive in the row's `reason` and `evidence`.

A file is `{"version": 1, "decided": <date>, "decided_by": <who>, "rows":
[...]}`, each row `{"kind": "access", "osm_way_id": ..., "value": {tag: value},
"reason": ..., "evidence": ...}`. `decided` and `decided_by` are for the reader
and the reviewer; the loader reads only `version` and `rows`. `value` may write
only the keys an access override may (`pipeline.overrides.ACCESS_KEYS`).

`manage.py load_access_overrides` loads one. It is dry unless `--confirm` is
passed, attributes the rows to the instance admin named by `--actor` (a Discord
user id; any other account is refused and the refusal audited), and writes what
the admin path writes: the row, approved, and an audit entry for the add and
for the approval. It is idempotent - a row already approved with the same kind,
way and value is left alone - and refuses the whole file, before writing, on a
malformed row, a key outside `ACCESS_KEYS`, a way named twice, or an approved
row on the same way that disagrees.

`--actor` is named on the command line and is not authenticated: the command
checks that the id belongs to an active instance admin, and nothing checks that
the person at the shell is that admin. Every audit entry it writes says so in
its `detail`. On a fresh host the admin's account exists only after their first
Discord sign-in, so load overrides after that: step 7 of "First rebuild on a
fresh host" in docs/OPERATIONS.md is where a fresh host does it.

The api image carries `src/` and not `fixtures/`, so the file goes in on
standard input:

    docker compose exec -T api python manage.py load_access_overrides - \
        --actor <discord user id> < fixtures/overrides/<file>.json
    # read what it would do, then the same with --confirm

The rows take effect on the next rebuild, and only in the order below.

## Which files are live: `fixtures/overrides-manifest.json`

Every file here is listed once in `fixtures/overrides-manifest.json` with a state: `live`
(loaded; a fresh host loads it, in the manifest's order), `pending` (decided, not loaded yet:
only with the owner's go for that file, then marked live), `draft`, `trial`, `superseded`
(never loaded; a later live file rates the same ways) or `retired` (every row withdrawn by a
later live file). `scripts/load_overrides.py` loads the live files in order and refuses the
others; the rebuild reads block corrections and rated facts from live files only
(`routemaker.override_manifest`). A new file goes in the manifest in the same change; the
`status` text in a file is for the reader and may lag.

## Order: deploy, reinstall the crossings, load, rebuild

A row here can depend on a crossings row. The 2026-09-26 file opens Key
Bridge's Virginia approaches to every rider, and only the crossings fixture's
`roadway_mass_ride_only` on Key Bridge keeps ordinary riders off its roadway.
The rebuild reads the *installed* crossings, `<DATA_ROOT>/reference/crossings.json`,
not the fixture in its image. Loaded against an older install, these rows route
standard and e-bike riders over the Key roadway. So:

1. Deploy the api and rebuild images from the merged branch.
2. Reinstall the crossings:
   `docker compose exec -T rebuild python3 scripts/install_reference_data.py --data-root /data`
3. Load the file, dry run first, then with `--confirm`.
4. Rebuild (`run_rebuild_now`), then restart the routers.

Do steps 1 to 3 before the next Tuesday 08:00 UTC rebuild, which runs on its
own. The new rebuild image refuses to run when the installed crossings differ
from its fixture, so a missed step 2 costs a refused rebuild rather than a bad
graph. The old image has no such check, so never load the rows while it is
still deployed. docs/OPERATIONS.md, "A deploy that changes the crossings fixture
or loads access overrides", has the whole procedure.

Two `--confirm` runs at the same moment can both create a file's rows. There is
no lock and no unique constraint. The duplicates are identical, so they apply
the same way; delete one of each pair.

## Undo

`approved` is read-only in the admin, so a loaded row cannot be un-approved.
Delete it in the admin (Overrides), either from the row's page or with the
delete action on a selection. Both are audited as `delete` with the admin who
did it. The graph changes on the next rebuild; the running routers keep what
they were built with until then. Rerunning the loader on the same file creates
a deleted row again, so a deliberate removal also removes the row from the file
in a reviewed commit.

| File | Decision |
|---|---|
| `2026-09-26-owner-bicycle-access.json` | Key Bridge's Virginia approaches and the 11th Street local span's south landing, including its run onto Martin Luther King Jr Avenue SE, are legal to ride (owner, 2026-09-26, in two answers; the file grew from six rows to twelve and reloading it adds only the new ones). See `fixtures/crossings/README.md`. Needs the crossings of 2026-09-26 installed first (above). |
| `2026-10-05-owner-dupont-underpass.json` | The Dupont Circle underpass of Connecticut Ave NW, N St to R St, and its portal ramps (OWNER-DECISIONS 416): ten ways, all OSM `bicycle=no`. "Bikes can pass underneath. There's no sign to say they are prohibited. Underneath is LTS4." A `bicycle=yes` access row and a tier-4 stress row each (hidden, category other). The surface roadway and service lanes around the circle are not in it (414). |

## Stress rows, and the files of 2026-09-27

A row may also be `"kind": "stress"`: the tier the rebuild gives the way after
classification (`pipeline.overrides.apply_stress`), and the adjustment that
tier makes. Tier 5 is "legal but avoid" (`routemaker.stress.Stress.AVOID`, the
owner's category of 2026-09-27). The same command loads them (`load_overrides`
is its other name); a way may carry one row of each kind.

A stress row's `value` (the owner, 2026-09-27: "something clickable as a link
to why we'd consider a particular stretch of road level 5, or also why a
particular stretch of road might be adjusted, perhaps hidden"):

```json
{
  "tier": 5,
  "adjustment_id": "pennsylvania-ave-se-dc-295-merge",
  "category": "sightlines",
  "visibility": "public",
  "annotation_status": "approved",
  "display": "route_only",
  "public_note": "Off-ramp traffic from DC 295 merges in at a blind corner."
}
```

- `tier`: 1 to 5. It may be below the classifier's tier: a down-adjustment
  ("we could down adjust a road if this is the better route among similar
  routes"). The direction, `up`, `down` or `same`, is not in the file; the
  rebuild takes it against the classifier's tier.
- `at_least` (optional): `true` makes the row a floor. The rebuild rates the way
  max(the classifier's tier, `tier`), so a way the classifier already rates at or
  above it keeps its own tier and reason (OWNER-DECISIONS 445a-c: "at least an
  LTS3", "Bump it up if it would be lower"). Absent or `false`, the row sets the
  tier.
- `adjustment_id`: lower-case words joined by hyphens, at most 64 characters,
  stable across rebuilds, and shared by every way of one stretch. Rows sharing
  one must agree on everything but the way.
- `category`: `speed`, `road_conditions`, `driver_behaviour`,
  `intersection`, `sightlines`, `better_among_alternatives` or `other`.
- `visibility`: `public`, or `hidden` for an adjustment a rider sees only as
  "adjusted".
- `annotation_status`: `proposed` until the owner has approved the category
  and the note, then `approved`. A proposed one is carried like a hidden one.
- `display`: where a public note may be shown. `route_only` is the summary of
  a route that rides over the stretch and nowhere else (the owner, 2026-09-27:
  "In many cases there's an acceptable trail. Only provide the warnings if the
  route goes over the road."); `map` is that and a click on the map as well.
  Either way, a rider who clicks the road itself sees the note as the road
  card's Why line (the owner, 2026-12-09, of the bridge roadway's card: "why
  not provide the evidence"): `route_only` keeps it out of routes that do not
  ride the road.
- `public_note` (optional): at most 200 characters for a rider to read. It
  describes the road and its traffic, never a neighbourhood or its people (the
  owner's rule); the loader refuses the words such a note would most likely
  use, and review is the real guard.

The row's `reason`, the owner's own words, is for the audit trail and is never
shown: it stays in the override row. The rebuild writes the adjustment to
`segment.stress_adjustment_id`, and only for a public, approved adjustment also
`stress_computed_tier`, `stress_adjustment_direction`,
`stress_adjustment_category`, `stress_adjustment_note` and
`stress_adjustment_display`. A route's answer lists the adjustments it rides
over (`stress_adjustments`, `core.routing.adjustments_used`). Reloading a file
whose adjustment fields changed on the same tier updates the approved row in
place (audited as a change); a different tier is a conflict to resolve in the
admin. A stress row typed into the admin as `{"tier": n}` still sets the tier,
as a hidden adjustment named `way-<id>`.

- `2026-09-27-owner-stress.json`: the owner's curated tiers - the Benning Road and Frederick Douglass bridge roadways,
  and Pennsylvania Avenue SE eastbound from the DC 295 off-ramp merge east of
  the Sousa Bridge to Fairlawn Avenue SE ("Looking at it, there's a highway
  offramp with a blind corner. It's a level 5 road afterwards.") and westbound
  through the DC 295 ramps to the bridge ("Yes, avoid westbound too",
  2026-09-28), at 5; the
  11th Street local span and its south landing (the owner's "Steer to the
  path", whose separate penalty was retired for this tier), and the Sousa
  Bridge roadway, at 4; and US 340's William L. Wilson Freeway at 4.5 (Avoid
  until 2026-10-29: "Make it 4.5"; the file retires the old row). The owner approved loading it on 2026-09-27 ("Yes, load
  it"); docs/OPERATIONS.md, "A deploy that changes the crossings fixture or
  loads access overrides", gives the order. Its categories and notes were
  proposed here and approved by the owner the same day for `route_only`
  display; US 340 is `speed`. The westbound Pennsylvania Avenue SE note was
  approved as written on 2026-09-28.

- `2026-09-29-owner-ny-ave-ne.json`: New York Avenue NE from the Florida
  Avenue NE junction to the District line at tier 5 ("I'd put all of NY Avenue
  NE that's north of florida avenue as AVOID."), 71 ways, 6.7 mi, both
  carriageways; hidden, category `speed`, no public note (no wording approved).
  The owner approved loading it before the rebuild of 2026-09-29.
- `2026-09-29-owner-montana-ave-ne.json`: Montana Avenue NE between Bladensburg Road NE and New York Avenue NE down to
  tier 3 ("However, montana avenue between bladensburg and NY ave is actually
  the better route to take"), its twelve LTS 4 ways; asked, the owner confirmed
  "Yes, set it to LTS 3 (Recommended)" and approved loading it before the
  rebuild of 2026-09-29.

- `2026-09-30-owner-veirs-mill-sidepath.json`: the Veirs Mill Road sidepath
  between the Rock Creek Trail and the Twinbrook Connector Trail, which OSM
  tags as a plain sidewalk, made `bicycle=designated` (ways 468762518 and
  791422825; "Local override (Recommended)", 2026-09-30) until the owner
  retags it upstream. `segregated=no` is not an access key and is left out.
  Since 2026-10-05 (decision 433) the file closes the two ways instead
  (`bicycle=no`): they are the north-side sidewalks, and the owner says "Drop
  the north side, it's a cliff. Does not appear to exist."; the path the owner
  reported is on the south side and is not in OSM (the owner maps it
  upstream). The `bicycle=designated` rows are under `retire`, so loading the
  file withdraws them and writes the closing rows in one step.

An access file of the same day, `bicycle=no` on Pennsylvania Avenue SE east of
the bridge, was never loaded and is gone: the owner looked at the road and
chose tier 5 instead, so the road stays legal.

## Car-free corrections, and the file of 2026-09-28

An access row may write `motor_vehicle` (`"value": {"motor_vehicle": "no"}`)
for a road the owner knows is closed to motor traffic for good while OSM says
otherwise: the owner's "Our own correction (Recommended)" of 2026-09-28. The
facility class is taken after the row is applied, so the road is a path to
every ride type but Mass Ride, at every ride time; who may ride it does not
change.

- `2026-09-28-owner-beach-drive-nw.json`: Beach Drive NW in the District
  between Joyce Road and the Maryland line - nine ways, 2.53 km, that OSM tags
  open to cars on weekdays (six ways, 2.32 km, destination-only at weekends;
  three short ways at the Wise Road end, 212 m, closed at weekends). The owner:
  "(most of beach drive in DC is closed to car traffic permanantly)". The owner
  approved loading it on 2026-09-28 ("Yes, load it"), at the next deploy.
  Montgomery County's Beach Drive stays as OSM tags it, closed at weekends.

An access row may also write `access`, where the way's own `access` is what
blocks it. `access=private` makes upstream's transform mark a way private -
destination-only, for every mode - whatever its `bicycle` key says: it reads
the flag from `access`, `motor_vehicle` and `motorcar` alone. So opening such a
way to riders takes `access=permissive` beside `bicycle=yes`, and
`motor_vehicle=no` to keep it closed to cars (pinned in
`tests/lua/test_graph_entry.lua`).

- `2026-09-30-owner-capitol-drives.json`: Capitol Circle Drive and the
  Capitol Driveways, inside the Architect of the Capitol's polygon. The owner
  (OWNER-DECISIONS 130): "Yes, open them". 25 service drives mapped
  `access=private`, `bicycle=yes` (0.99 mi, 1.6 km) take `access=permissive`,
  `bicycle=yes`, `motor_vehicle=no`; four linear `highway=pedestrian` drives
  with no bicycle tag (0.16 mi, 263 m) take `bicycle=yes`: 1.15 mi in all, not
  the 1.9 mi first estimated. The thirteen pedestrian areas on the grounds,
  most of Capitol Driveway NE/SE as mapped, are not in it: upstream does not
  route an area, so no access row can open one.

- `2026-09-30-owner-arterials-east-of-anacostia.json`: stress rows for the
  trunk, primary and secondary ways east of the Anacostia River, hidden, no
  public_note, annotation approved, one adjustment per road. The owner
  (OWNER-DECISIONS 141): "I d put most of the Arterials east of the Anacostia
  river as avoid"; asked which to strike (144): struck "11th St SE", "Ridge Rd
  SE", "River bridges"; everything else approved to load as Avoid (772 rows,
  53.6 mi, 86.3 km, after the nine ways the 2026-09-27 file curates and the
  river bridges). Overpass bridges away from the river stay in. Load it after the
  2026-09-27 file.
  Cut back on 2026-10-06 (OWNER-DECISIONS 445): "I think I was too harsh with
  some of the east of the river options. Set the ones that look like normal
  roads back to whatever their LTS was." Now **376 rows, 529 retired** (445f, 2026-10-07, took out two Kenilworth Avenue NE ways, below):
  - 250 rows stay tier 5 (Avoid, 19.7 mi, 31.8 km) on the main carriageways
    of Suitland Parkway SE (trunk and primary), Pennsylvania Avenue SE (trunk),
    Branch Avenue SE (trunk), Kenilworth Avenue NE (primary, less the two ways 445f retires), Indian Head
    Highway, South Capitol Street and South Capitol Street SW and SE (outside the stretch
    of 432), and East Capitol Street NE and SE (primary; "East Cap is a highway
    past the river. I don't think any map should plan with that."), and, by 445d, six
    ways of the Benning Rd NE / Kenilworth Avenue Freeway (DC 295) interchange
    (0.79 mi, 1.28 km): Benning Road Northeast ways 962622875, 135146257, 135146261
    and 135146277 (both carriageways and both bridges; 135146277 had been retired by
    445, so it is kept) and the ramps 926566914 and 6056218. The owner: "there's a
    stretch around here that I'd avoid 38.8961758,-76.9518693", ending at
    38.8976873,-76.9499615 ("the last you could pull off to a different spot", logged in
    OWNER-DECISIONS' "Record of owner words used in 444/445"; Foote
    Street NE on Kenilworth Avenue NE, way 203015546). Benning Road
    beyond the interchange and the freeway ramps (barred) are unchanged.
  - 445f (2026-10-07, "the map changes were in the exact opposite direction as they should
    have been on kenilworth."): Kenilworth Avenue NE ways 203015546 and 130808357 (0.22 mi, 350 m) run
    north-east of the Foote Street NE turn-off, the side the owner did not mean, so they
    are retired and the classifier rates them. The ramps 926566914 and 6056218 and Benning
    Road across the interchange stay Avoid. The roughly 35 m of 203015546 between the
    turn-off and the ramp follow the classifier unless OSM splits the way.
  - The side lanes beside those roads are retired (2.3 mi, 3.7 km), after the North Capitol
    Street precedent (284, 286, 295: the highway-like roadway is Avoid, its side
    lanes are ordinary streets): East Capitol Street NE's four secondary ways, Kenilworth
    Avenue NE's 26 secondary ways and Branch Avenue SE's one-way slip 468835493.
  - 90 rows are LTS 4 floors (`"at_least": true`), ids ending `-lts4`: Minnesota Avenue SE and NE, all 89
    ways (445a, "Minnesota ave is probably LTS4 in many parts, not avoid ... It's
    known for people to speed on it", 4.4 mi, 7.1 km), and Pennsylvania Avenue SE's one
    non-trunk way (445b, 0.08 mi, 130 m).
  - 36 rows are LTS 3 floors (`"at_least": true`), ids ending `-lts3`: every main
    carriageway way of Nannie Helen Burroughs Avenue NE (445c, "at least an LTS3",
    2.4 mi, 3.9 km; the classifier rated 5 of them 2, 30 of them 3 and one 4).
  - The floors are minimums: on a fresh extract a way the classifier rates higher
    keeps the higher tier, and one it rates lower is raised to the floor.
  - Every other row is retired: 524 in all, 126 of them replaced by the floor rows
    on the same ways (27.2 mi, 43.8 km of road, 398 ways, goes back to the
    classifier, which had it at LTS 2 to 4). Loading the file again withdraws the
    rows already loaded, then writes the 376 (docs/OPERATIONS.md, the rebuild
    bundle's step H).
  Five South Capitol Street rows (Martin Luther King Jr Ave SE
  to Mississippi Ave SE, ways 468820704, 590525532, 455234174, 468820714 and
  1528642818, about 0.34 mi (0.55 km)) were taken out on 2026-10-05 for
  OWNER-DECISIONS 432 ("Change south captiol street from MLK ave to Missisipi
  ave to LTS4. There's no other routes through there."): that stretch is LTS 4
  by the named corridor `fixtures/corridors/2026-10-05-owner-south-capitol-mlk-to-mississippi.json`;
  they are under `retire` too, and VALIDATE refuses a build where the stretch
  is not LTS 4. Saint Elizabeths Road SE: the military reopenings file below
  retires its other two Avoid rows (316866053, 1181165198) and carries the road
  at LTS 4 (437c); this file's three remaining Saint Elizabeths Road SE rows are
  retired by 445.

- `2026-10-06-owner-military-reopenings.json`: ways inside military areas the
  owner reopens to bicycles with evidence. Inside a base only an override row, a
  numbered public road, a way signed for bicycles (`bicycle=designated`) and the
  Pentagon's listed ways stay open (OWNER-DECISIONS 437; `pipeline.restricted_areas`),
  so these are `bicycle=yes` access rows: Jeff Todd Way at Fort Belvoir, the 10 ways
  without the SR 619 number, 2.07 mi (3.34 km) (437.6: "Jeff Todd Way has a quality
  side path near it. It's not listed, but I wouldn't avoid it."; the side path is
  mapped, as `bicycle=designated` cycleways, and stays open as signed for bicycles);
  Russell Road at Quantico, the 32 ways the rule closes, 5.38 mi (8.66 km)
  (437a: "Russel road even has sharrows. It's not that bad."; its two `access=private`
  MCB 1 ways further west stay closed by their own tags); Saint Elizabeths Road SE,
  its 2 roadway ways, 0.54 mi (872 m), open and with a tier-4 stress row (437c), and
  its 11-way side path, 0.55 mi (885 m), the mapped `bicycle=yes` sidewalk and
  crossings (437b). It retires the two east-of-the-Anacostia Avoid rows on the road.
  Load it after the east-of-the-Anacostia file (docs/OPERATIONS.md, step H).

- `2026-10-06-owner-crosswalk-links.json`: four crosswalk and traffic-island ways
  (1189857618, 1362344261, 1298593479, 1189857620) that link a `bicycle=designated`
  side path to a `bicycle=designated` paved trail, opened with `bicycle=yes` access rows
  (OWNER-DECISIONS 442; evidence: surveyed by the owner, bicycles use this crossing to
  join the paved trail). Way ids only, with no road or place names and no fingerprints,
  by owner decision 442; so a row whose way OSM splits is listed `failed` in the rematch
  report and must be re-pointed by hand. Other crosswalks that link designated bike paths with no bicycle
  tag are the backlog's (PLAN, FOLLOWUP-CROSSWALK-LINKS). Load it in step H.

## The agency-data files of 2026-10-01

Both written by `scripts/analysis/compare_agency_lts.py` (`moco`, `baltimore`,
with `--roadway`, so the tiers are the rebuild's with the agency street layers
conflated) from layers whose licence records are in `fixtures/datasets/README.md`.
They were proposals under `proposed/` until the owner approved loading them;
`tests/test_agency_overrides.py` holds them to the loader's validation and to
what the owner approved. Load them in the order above, after the 2026-09-30
files.

- `2026-10-01-owner-moco-lts5-avoid.json`: the Montgomery Planning layer's
  existing-condition LTS 5 as Avoid ("I think this version does not. They also
  have an LTS5, which we can mark as avoid.", OWNER-DECISIONS 149; "Load it
  (Recommended)", 181): 409 ways, 44.6 mi, tier 5, hidden, no public
  note, category other, annotation approved, in 44 adjustments (one per street;
  unnamed ways by the 0.01-degree cell, about 0.6 mi [1 km], their midpoint lies
  in). A way is in it where the LTS 5 record it lies along most covers at least
  half of it and our tier is below 5; motorways and ways another file curates
  are left out. **It needs the Montgomery County Planning credit**, which went in
  with it ("Roads to avoid in Montgomery County: Bicycle Level of Traffic Stress,
  Montgomery County Planning Department"; docs/OPERATIONS.md, "Licences, and the
  credits every map must carry"); a deployment that drops the rows drops the
  line with them.
  Since 2026-10-05 (decision 433, "It's not an avoid. It might not be great,
  but it's not that bad.") the 23 Veirs Mill Road rows
  (`moco-lts5-veirs-mill-road`, 1.96 carriageway-mi) are under `retire`, and
  the file holds 386 ways, 42.6 mi: loading it withdraws them, and the painted
  lane is marked in `fixtures/bike_lanes/` for the classifier to rate.
  Since 2026-10-14 the 5 Darnestown Road rows (`moco-lts5-darnestown-road`,
  3.57 mi [5.75 km]) are under `retire` too, for the owner's LTS 4 (the file
  below), and the file holds 381 ways, 39.1 mi.
  Since 2026-10-29 (review of 2026-10-29) all 381 are under `retire` and the file
  loads none: the rebuild reads Montgomery's layer itself (`agency-lts.json`,
  since v0.7.0), where the county's 5 is our 4.5 just as these rows were, and a
  snapshot row, applied at owner rank, kept a road at 4.5 after the county rated
  it lower. Loading the file deletes them. The credit stays: the live layer is
  Montgomery Planning's data too. The owner saw the diff first
  (reports/review-2026-10-29/moco-retirement-diff.md, outside the repository).
- `2026-10-14-owner-darnestown-road.json` (v0.7.0): Darnestown Road's five
  ways the county rates LTS 5 (5970658, 3.02 mi from the MD 109 junction at
  Beallsville; 697630700, 222928109, 92183771 and 92183773, 0.55 mi west of
  Quince Orchard Road) at tier 4, the owner's rating. The owner, 2026-10-14:
  "Why was darnestown road rated Avoid in some places and LTS3 in others. It's
  maybe a bit more stressful but that's high", then "LTS 4" on the decision
  card. Hidden, category other, adjustment `darnestown-road-lts4`. It retires
  the county's five Avoid rows itself, as the Montgomery file now does, so the
  two load in either order. On the live table (the Veirs Mill rows already
  gone), the Montgomery file's dry run reads 5 retire, 23 absent, 381 present,
  and this file's 5 absent (or retire), 5 create. The county's LTS 5 still
  reaches the ways through the v0.7.0 agency layer (`agency-lts.json`); this
  row ranks above it, and the road panel lists the county's rating beneath the
  owner's, the owner's marked as the one the map uses.
- `2026-10-01-owner-baltimore-facilities.json` ("Load Baltimore facilities",
  OWNER-DECISIONS 182): 256 stress rows, the tier the classifier gives with the
  City of Baltimore's recorded bike lane, buffered, separated or contraflow lane
  tagged, where OSM has none and the tier would fall (hidden, approved), and
  180 `bicycle=designated` access rows on the footways and paths the city
  records as multiuse trails or paths (the Veirs Mill correction again). OSM
  edits upstream are the durable fix; the candidate list is
  `reports/data-comparison/baltimore-facility-candidates.csv`. Credit "City of
  Baltimore, Open Baltimore".

Both files keep within the rows the owner was shown and approved
(`reports/data-comparison/owner-approved-override-ways.json`, the proposal at
commit 318708b: 411 MoCo ways; 264 Baltimore stress and 180 access rows), so a
re-derivation never adds a way the owner did not see (review r2). What the
re-derivation drops or changes is listed in the two reports for the owner: MoCo
409 of 411 (Clarksville Pike 5268038 and Ridge Road 50832512 no longer match a
county record); Baltimore 256 of 264 (eight approved rows no longer qualify, N
Charles Street 970453181 now LTS 2 with the facility where LTS 3 was approved,
and five new ways held back).

N Charles Street 970453181 stays at the derived LTS 2. Asked whether to keep
the approved LTS 3 or the tier the classifier now derives with the city's
facility tagged, the owner answered (OWNER-DECISIONS 198, 2026-10-02): "LTS 2
as derived (Recommended)". Its row in the Baltimore file is tier 2 and is not
changed back.

## Block corrections, and the file of 2026-10-02

A file may also correct an agency street block's record rather than a way: a
top-level `agency_blocks` list, each entry `{"blockkey": <the layer's key for
the block, DC's BLOCKKEY>, "routename": <its ROUTENAME>, "withhold": ["speed"],
"reason": ..., "evidence": ...}` (`street` and `ways` are for the reader). The
rebuild reads it from its image (`routemaker.agency_roads.withheld_blocks`,
found among the installed blocks by `resolve_withheld`, through
`pipeline.conflation.road_facts_by_way`, which the analysis scripts share): the
withheld fact is not applied to any way matched to the block, so OSM's value
stands and the tier follows from it by the same tables as every other road.
Only the posted speed may be withheld; a malformed entry refuses the rebuild's
matching rather than being skipped. The block is named by BLOCKKEY, not by its
installed id: that id (`dc-<OBJECTID>-<part>`) is built from OBJECTID, the
ArcGIS row number, which DC's republishing may reassign (gate review,
should-fix 1). The ROUTENAME is a check a reader can see: an entry whose key
names no installed block, or a block on another street, withholds nothing, and
the rebuild's log warns "owner's block correction not applied" with the key, so
a reinstalled layer cannot quietly give the block's value back. The installer
keeps the key (`RoadFacts.block_key`); a `roadway.json` installed by an earlier
version has none, so the street blocks are reinstalled
(`scripts/install_reference_data.py --roadway-block`) before the rebuild that
should apply these files. This is a block list and not stress rows because
OSM's way ids change when a way is split, and a stress row would have held the
tier while the classifier still read the block's speed. A file with only
`agency_blocks` has `"rows": []`, and the loader says it has nothing to load,
so step 7 of "First rebuild on a fresh host" can still be given every file. It
takes effect at the next rebuild after the image carrying it is deployed. The
discrepancy report lists the ways as not applied, "owner override".

An entry may instead (or as well) give the block's direction, `"direction":
"OB"`, `"IB"` or `"BD"` in DC's own labels: `OB` one-way in the direction the
block's line is drawn (FROMSTREET toward TOSTREET on DC's layer; check the line),
`IB` the other way, `BD` two-way. A one-way direction also counts DC's lane each
way as one lane, the traffic's. `withhold` may
then be left out. The owner's direction is read in place of DC's on every way
matched to the block, through the same rows as DC's own record (OWNER-DECISIONS
190, rows B and C4, with their exceptions), and one thing more: where every block
of a way has the owner's direction and OSM has the way one-way the other way, the
owner's direction wins, except on a junction stub
(`routemaker.agency_roads.overlay`; DC's own record never overrides an opposite
OSM one-way). That last case is not one of item 190's rows, so it is not counted
in the overlay's `precedence`, and the discrepancy report reads the owner's
direction as DC's (it compares one-way against two-way, not direction). So a street reversed before either source caught up is right on our
map before the OSM edit, and still right after it. Row C4 itself now needs the owner's `BD` on every block of the way:
DC's two-way record alone leaves an OSM one-way one-way (owner 2026-11-01, M St NE
17th-19th), so a street made two-way on the ground needs a `BD` entry until OSM
catches up. Two entries giving one block
two directions refuse the rebuild's matching. Remove the entry only once DC's
layer records the change **and** OSM agrees: DC's own one-way never overrides an
opposite OSM one-way, so removing it while OSM is still wrong sends the route
against traffic again.

- `2026-10-26-owner-sheridan-st-nw.json` (the owner, 2026-10-26: "Sheridan street
  between 3rd and 5th streets are 1 way in the opposite direction. That change
  isn't even on Google maps yet"; asked which way: "Eastbound now, both
  blocks"): the 300 and 400 blocks of Sheridan St NW, 3rd St to 5th St, one-way
  eastbound (`IB` on both; DC draws both lines westward). DC still records both
  two-way, which made the 400 block two-way on our map (row C4); OSM has it
  one-way eastbound already (way 1044281798) and the 300 block two-way (way
  1044479731). No sign excepting bicycles was reported and DC records no
  contraflow lane.
- `2026-10-02-owner-canal-whitehurst.json` (OWNER-DECISIONS 197, verbatim: "DC
  records of 20 mph on Canal Rd NW (block dc-4633425-0) and the Whitehurst Fwy
  (dc-4636053-0), owner 2026-10-02: "Override: keep LTS 4 (Recommended)". A
  stress override holds them at the OSM speeds and LTS 4, and they stay listed in
  the discrepancy report."): DC's 20 mph is withheld on both blocks, so OSM's
  posted 35 mph stands. Canal Road NW's five trunk ways (0.38 mi [612 m]) are LTS
  4 again, not 3; the Whitehurst Freeway, a motorway, is LTS 4 either way and now
  reads OSM's speed. 17 ways are listed in the discrepancy report as owner
  overrides.

## Fingerprints, and ways OSM splits (decision 282)

An override names a way by OSM id, and ids do not last: a mapper splits or merges the way
and the next extract no longer has it. Every row therefore carries a `fingerprint` of the
way it was written for, `{"name", "highway", "length_m", "line"}` (`line` is the
simplified polyline as `lon,lat` pairs; `pipeline.rematch.fingerprint_of`). The database
row holds none, so the rebuild reads it from its image's copy of these files by kind and
way id (`rematch.load_fingerprints`); `load_access_overrides` checks a fingerprint and
keeps it in the file. A row typed into the admin has none and cannot be re-matched.
`scripts/analysis/backfill_override_fingerprints.py --pbf <extract> [--write]` adds them
read-only from an extract; new files should carry them from the start.

When an approved row's way is missing from the extract, APPLY_OVERRIDES
(`rematch.resolve`) looks for the ways of the same street name and highway class that
now lie along the stored line (within 20 ft (6 m), 90% of each way's length, 90% of the
line covered, each within 30 degrees of the line's direction, and together within a
factor of 1.25 of its length) and applies the row to all of them, but only when that is
unambiguous: not when two ways run side by side along it (also on a line shorter than
49 ft (15 m)), nor when another way of that name overlaps it
beyond an end-on neighbour, nor when a target already carries a different row. Every
row that was missing is listed with its outcome (`rematched`, `covered`, `failed` and
why) in `<DATA_ROOT>/rebuild/reports/override-rematch.md` and `.csv`, and summarised in
the log line and the run row. A failed row is left as it was, so it is still counted as
matching no way; nothing is dropped quietly. Rows whose way is present but no longer
looks like its fingerprint are listed as `drifted` and still apply.

A file may also `retire` rows a later decision withdraws: a top-level list of
`{"kind", "osm_way_id", "value", "reason"}`, each the row as it was loaded and the
decision that withdraws it. `load_access_overrides` deletes each approved or proposed
row of that kind, way and exact value (audited as a delete with that reason) before it
plans the file's own rows, so a replacing row on the same way is not refused as a
conflict; a row already gone is `absent`. Dry by default like the rest. Used by the
2026-09-30 east-of-the-Anacostia file (decision 432), the Veirs Mill sidepath file and
the Montgomery Planning LTS 5 file (433).

A file may write its rows in a compact `groups` list instead of, or after, `rows`
(`pipeline.overrides.file_rows`): one entry per adjustment, `{"kind", "value", "reason",
"evidence", "ways": [...], "fingerprints": {"<way id>": ...}}`, read as one row per way
with the shared fields. Used by the 2026-11-09 own-picks files, about 180,000 ways that
would not fit the repository one row each. The loader, the re-match and
`backfill_override_fingerprints.py` (which fills a group's `fingerprints`) read both forms.
A stress group or row may also carry `facts`, the facts it was rated from (`highway`,
`urban`, `speed_mph`, `speed_source`, `lanes`, `oneway`, `count_band`, `facility`;
`pipeline.rated_facts`), which the rebuild compares with the way's facts now and lists in
`rated-facts-changed.md` where they moved (docs/stress/overrides.md, "Facts changed since
rated"). The own-picks files state theirs in each group's `evidence` sentence, which is
read where there is no `facts` object. The loader checks `facts` and does not load it.

A file that re-points a row at new ways keeps the old way in a top-level `superseded`
list, with `replaced_by` and the old way's fingerprint, because the row already loaded
in the database still names it: delete that row in the admin when loading the file
(the new rows carry the same value, so until then the re-match reports it `covered` or
`failed`, never twice applied).

- `2026-10-01-owner-baltimore-facilities.json`, Harford Road (decision 282a): way
  424993005 (43 ft, 13.2 m) was redrawn in the 2026-10-03 extract as 213 ft (64.8 m) of
  new ways: 1562097553 and 1562097555, the two carriageways of a short divided section,
  and 1562097556 continuing north. Its row is re-pointed at all three, at 39.3468 N,
  76.5662 W, each checked against
  Open Baltimore record 634 (Harford Rd, Montebello Ter to Echodale Ave): the three lie
  within 9.3, 6.3 and 5.7 m of its line (`tests/data/open_baltimore_record_634.json`).
  The generic re-match declines this one, as it should: the junction was redrawn, so
  other Harford Road ways overlap the old line without lying along it. The old row was
  still loaded at the v0.7.0 staging rebuild and applied to nothing, so the file also
  `retire`s it: loading the file deletes it and adds the three.

- `2026-10-21-owner-redland-sidewalk.json`: one concrete sidewalk, way 448386707
  (575 ft, 175 m), between a `bicycle=designated` paved path and a
  `bicycle=designated` side path in Derwood, opened with a `bicycle=yes` access row.
  The owner, 2026-10-21: "that short redland road sidewalk is intended to be ridden on
  and isn't illegal". With a fingerprint. Load it in step H.

- `2026-10-25-owner-aspen-street-nw.json`: Aspen Street NW, 16th Street NW to Georgia
  Avenue NW, five ways (2,640 ft, 805 m), two lanes at 25 mph, rated LTS 4 on beta. The
  owner, 2026-10-25: "It's not a 4" and "Probably a 2.5". Stress rows at tier 2 with
  `half` (LTS 2.5), hidden, with fingerprints. Load like the others; takes effect on the
  next rebuild.

- `2026-10-27-owner-third-ave-dirt-path.json`: one unpaved path in Silver Spring, way
  187699941 (360 ft, 110 m), Elkhart Street to the Grace Church Road crossing at 3rd
  Avenue, tagged only `highway=path` in OSM. The owner, 2026-10-27: "This path is
  basically a bunch of dirt between houses. It might eventually be a bike path but isn't
  now". Closed with a `bicycle=no` access row (so it is not drawn as a bike path either),
  with a fingerprint. Load like the others; takes effect on the next rebuild.

- `2026-10-28-owner-glenmont-flack-path.json`: one paved, lit path in Glenmont, way
  656592016 (290 ft, 88 m), from the end of Flack Street past the ponds to the crosswalk
  at the Glenmont Metro West Garage entrance, by Georgia Avenue. OSM tags it
  `highway=footway` with no bicycle tag, and it is neither a sidewalk nor a link
  (`routemaker.sidewalks`), so it stayed closed and routes went round by Denley Road and
  Georgia Avenue. The owner, 2026-10-28: "This path was missed from the Glenmont metro".
  Opened with a `bicycle=yes` access row, with a fingerprint. Load like the others; takes
  effect on the next rebuild.

- `2026-10-30-owner-q-r-first-streets-nw.json` (removed 2026-12-02: every row withdrawn by
  the 2026-11-13 DC re-rate, and it withdrew nothing; in git history): R Street and 1st Street NW, 24 ways
  (14,670 ft, 4.47 km; Q Street looked at, unchanged), where DDOT's 2020 layer rated
  blocks above the formula and routes left them for busier streets and harder
  junctions. The owner, 2026-10-30: "I think formula wins on most of them, but make the
  higher cars/day ones, 2.5 instead of 2". R Street's painted-lane blocks that sat at
  LTS 2.5 go to the formula's LTS 2 (seven ways); R Street's unpainted blocks where DDOT
  is above the formula (Georgetown, and North Capitol Street to Florida Avenue) go to
  LTS 2.5 (four ways); 1st Street NW from E Street to Channing Street, unpainted, about
  5,000 cars a day or more, goes to LTS 2.5 (13 ways; L Street to New York Avenue, where
  the formula itself says LTS 3, is left out). Stress rows, hidden, with fingerprints.
  Load like the others; takes effect on the next rebuild.

- `2026-10-30-owner-wv-county-roads.json`: West Virginia's Eastern Panhandle, 309 ways
  (about 207 mi). West Virginia has no agency stress layer, and beta rated its unposted
  rural county roads LTS 4 on the 50 mph rural default with no traffic count. The owner,
  2026-10-30, chose "Filtered counts, 3 and 3.5" on WVDOT's 2020 segment counts (read 10%
  high for 2020): tertiary and unclassified roads under 500 a day with a count station on
  the route go to LTS 3 (75 ways); 500 to 1,500 a day, no station within 2 km, or no count
  at all, go to LTS 3.5 (193 ways). A way along several count segments takes the busiest.
  Left to the formula: county roads over 1,500 a day, ways only partly along a count
  segment, secondary and primary roads, posted roads and roads mostly inside the Census
  urban areas. Also 24 ways of seven busy unposted county roads inside the urban areas
  (Golf Course, Eagle School, Harlan Springs, Kelly Island, Paynes Ford, Needy and Charles
  Town Roads, 3,300 to 4,500 a day) held at LTS 4, and one piece of North Fairfax
  Boulevard (way 158979695) held at LTS 2, and 16 ways of the WV 9 and US 340
  bypass east of Charles Town (posted 60 mph, farmland inside the Hagerstown urban area) held at LTS 4.5
  rather than Avoid (the owner, 2026-10-30: "LTS 4.5"), for when `urban-areas.json` is remade with West
  Virginia in it (beta reads every West Virginia road as rural: the list predates West
  Virginia's joining the map). Stress rows, hidden, with fingerprints. Remake
  `urban-areas.json`, then load like the others; takes effect on the next rebuild.

- `2026-10-31-owner-virginia-ratings.json`: Northern Virginia, 345 ways (about 99 mi), from
  the Virginia ratings recheck. The owner, 2026-10-31: "Let's go with all these". P4:
  two-lane Fairfax County streets VDOT's speed limit records post at 35 mph and OSM
  carries no speed for, counted above 1,500 a day and rated LTS 3, go to LTS 3.5 below
  5,000 a day and LTS 4 from 5,000 (26 ways). P8: such streets rated LTS 2 go to 2.5 at
  1,500 a day or less, and follow P4 above it (6 ways). A way along several count blocks
  takes the busiest. Only ways VDOT's own speed limit layer posts at 35 mph are kept (the
  owner, 2026-10-31: "Keep 32, cite VDOT"; docs/SOURCES.md, "VDOT posted speed limits"):
  of the 71 ways Fairfax County's layer showed at 35, VDOT posts 35 on 32, 25 or 30 on
  16, has no record within 20 m on 19 and mixed zones on 4, and those 39 are dropped.
  P5 (the owner: "Keep 1.5 as owner rows"): two-way Fairfax residential and unclassified
  local streets with no bike lane at 25 mph (VDOT's posted limit, or Virginia's 25 mph residence-district law,
  Code of Virginia 46.2-870, where VDOT posts none) that VDOT counts at 1,001 to 1,500 a
  day go to LTS 1.5, between the formula's 1 (low-volume relief) and its 2 above 1,500
  (252 ways, about 77 mi); left out where VDOT posts another limit, OSM tags a speed other than 25 or
  the way is tertiary (the collector floor). Each row's reason states the facts and the
  threshold behind its level (the owner, 2026-10-31: "cite the logic in the decision").
  R2, the owner's pick "Only the calmest to 1.5": Arlington residential streets with no
  VDOT count and no bike lane, rated LTS 2, that Arlington's Bike Comfort Index shows
  under 1,000 a day at an 85th-percentile 23 mph or less, go to LTS 1.5 (61 ways). Owner
  rows rather than build rules because Fairfax County's GIS data is all rights reserved
  and the Bike Comfort Index has no licence yet: the rows cite the facts and copy no
  data verbatim. The R2 rows cite the Bike Comfort Index as evidence (the owner, 2026-10-31:
  "Research is fair use, we aren't sharing their data verbatim, just referencing. Keep
  them"). P3 and P6 (county-posted 25 mph streets) were withdrawn the same day ("Let the
  formula decide") once Virginia's urban default became 25 mph. Left out: ways the
  reviewed blocks cover less than half of, and P4 and P8 ways OSM tags with a speed limit,
  one-way, or with other than two lanes. Stress rows, hidden, with fingerprints. Load like
  the others; takes effect on the next rebuild.

- `2026-11-01-owner-dc-rating-review.json`: the whole-DC rating review, 19,802 ways, one row
  for every DC way whose reviewed level differs from the build's (v0.16.0 map). Every DC road
  was grouped with others like it (same kind, speed, lanes, count band, facility, ratings),
  each group rated from all the data held for it, then checked by skeptics: one arguing for a
  higher level and one for a lower where the rating differed from an agency or the formula in
  both directions, one where it differed in one (each row's reason says which). The owner,
  2026-11-01: "use it's best judgement where there are disagreements. Don't treat DC ratings
  or the formula as authoritative. However, if there's disagreement that's a flag for
  scrutiny." Examples: Crittenden St NW (DDOT 4, formula 1, no count, 20 mph, one lane each
  way) goes to 2; Franklin St NE, Girard St to Lincoln Rd (DDOT 4, formula 2, no count) goes
  to 3. DC alleys and service roads (driveways and parking aisles included) go from 1 to 1.5
  for delivery trucks and blind exits; no other way at 1 is lifted, and quiet residential and
  unclassified streets at 1 stay at 1 (the owner's pick, 2026-11-01). Each row's
  `public_note` is the road panel's Why line: it quotes DDOT's published 2020 level for that
  way (with how our DC rules read it, where that differs) and the way's own count; 312 rows
  with nothing to quote are hidden. Ways with the same group and note share an adjustment id
  (1,344 ids), so a route lists one adjustment per kind of street, not per way.
  Left out, so the owner's earlier decisions stand: every way in another file here, its
  `agency_blocks` and its `retire` lists (179, among them the 2026-09-30 side lanes and the
  Benning Rd ways of OWNER-DECISIONS 445/445d); the corridors in `fixtures/corridors`
  (North Capitol St, South Capitol St, Connecticut Ave) and roads the owner rated by name
  (Canal Rd NW and the Whitehurst Fwy, 197; 16th St NW where it is at 4, 179; Arlington
  Memorial Bridge), 125 ways. Also left out: groups a skeptic was unsure about (447) or the
  two skeptics split on (134), quiet streets the review lifted from 1 (1,518) and other lifts
  from 1 outside the alley pick (281, trails and tracks among them), 122 ways whose level
  rested on other streets' counts (no count of their own, or one more than 15% off), and 9
  whose note quoted other blocks' counts. One row per line. A first version (4,708 ways, only
  those under a DDOT block reading) was merged unloaded and is replaced by this one.
  Loading: the dry run lists every row; any approved row or road-panel edit on one of these
  ways with another tier refuses the whole file, so read the dry run first. Fingerprints are
  from extract-20261031 (`rematch.fingerprint_of`). Takes effect on the next rebuild.
- `2026-11-01-owner-md-rating-review.json` (34,781 ways), `2026-11-01-owner-va-rating-review.json`
  (8,998) and `2026-11-01-owner-wv-rating-review.json` (434): the region rating review, the
  same method as the DC file above, for Maryland, Virginia and West Virginia. Every road was
  grouped with others like it (same county, kind, speed, lanes, count band, facility, ratings),
  each group rated from all the data held for it on the half-step scale, then checked by
  skeptics, one arguing for a higher level and one for a lower, wherever the rating differed
  from an agency, the formula or the map. The owner, 2026-11-01: "we should review the agency
  ratings but not keep them as authoritive in this instance ... If what we have differs from
  the agency ratings, that's a flag to scrutinize our ratings further, not nessicarily a flag
  to keep what the agency has." Most changes are half steps: rural two-lane roads the formula
  or MDOT SHA put at 4 on speed alone, with low counts, come down to 3 or 3.5; uncounted rural
  collectors at the floor of 2 go to 2.5 (a missing count is not evidence of calm). Every row
  is public, and its `public_note` is the road panel's Why line. Where MDOT SHA or Montgomery
  County rates the way, the note quotes that agency's published level for this way (or says it
  varies along it), saying "also" only where it equals ours, then why ours differs. Elsewhere,
  or where the review's wording named another road of its group, the note gives the way's own
  facts. A count in a note is always the way's own (within 15%); service roads and tracks
  quote none, as their matched counts are usually a nearby road's. Left out, so earlier
  decisions stand: every way in another file here, its `retire` lists and `agency_blocks`
  (118); owner-set levels; ways DDOT rates that the build places outside DC (51, left to the
  DC review); rural roads the review would put under 2, which the owner's rural floor holds at
  2 (251); groups a skeptic was unsure about (2,417 ways) or the two skeptics split on (1,083);
  quiet streets and paths the review lifted from 1 (74,558, the owner's pick: quiet streets
  at 1 stay 1); service roads at 1 (282,945), which the build's service-road step now sets to
  1.5 (`routemaker.stress.service_road_step`, the owner's pick of 2026-11-01, "Yes, all
  service roads 1.5"), and service roads the review lifted past 1.5 (24,042); and ways whose
  level rested on other roads' counts (1,457) or whose note quoted them (1,148). Ways sharing a
  group and a note share an adjustment id. Generator: make_region_fixture.py (project files,
  plans/region-overrides). Fingerprints are from extract-20261031 (`rematch.fingerprint_of`).
  The Maryland dry run lists about 35,000 rows. Not loaded: the owner confirms each file, then
  a rebuild.
- `2026-11-04-owner-baltimore-city-review.json` (671 ways, 78.4 mi; 140 retired): a second
  review of Baltimore City with the city's own data. Every city street block was matched to
  Open Baltimore's Street Centerline (Native) speed limits, MDOT SHA's counts and lanes, and
  Baltimore City DOT's bike facilities, 2024 truck routes, restricted-hours routes and speed
  humps; groups of blocks with the same facts were rated blind, with every LTS level hidden
  (the owner, 2026-11-04: "make sure that the LTS ratings are done independent of the LTS
  rating. Differing from LTS rating is a flag for increased scrutiny, not that our rating is
  wrong."), and a skeptic checked each difference from our map, MDOT SHA's LTS and the city's
  planning LTS. The owner, 2026-11-04: "Add them in with the clear justification in the why, not
  just as an owner decision." So each `public_note` gives that way's own facts as its road
  panel shows them on the 2026-11-02 map (lanes, posted speed and any speed MDOT SHA assumed,
  the count and its year, the bike facility or one the city records that our map lacks, a city
  truck route, a restricted-hours route, a count shared by both sides of a divided road) and the
  level they lead to. Main causes: MDOT SHA assumed 35 mph where the city records 25 or 30
  (down), truck routes on two-lane streets (up half a step), divided roads rated on both
  carriageways' count (down), and counted streets an earlier row put on the wrong side of the
  5,000 a day line. Where a way had a 2026-11-01 Maryland review row, that row is under
  `retire`. Left out: quiet residential streets at 1 with no truck or rush-hour route and under
  1,500 a day (they stay 1, the owner 2026-11-01; 35), ways a change covers less than 60% of
  (393), ways already at the level (43), ways in the 2026-10-01 Baltimore facilities file (6),
  ways whose own count differs by more than 15% from the count the skeptic used (313) or has a
  count the skeptic did not use (9), ways whose road panel answered for another way (114), ways
  where the skeptic's lanes, speed or count are not what the way's road panel shows, or whose
  speed is not posted, or that are closed to bikes or are ramps (462), notes over 200
  characters (21), and every group a skeptic was unsure about. Each row's `evidence` cites the
  way's own Open Baltimore blocks (same street name, covering at least 60% of the way), the MDOT
  SHA LTS record on its main block, and the count's source and year as the road panel shows it.
  A 2026-11-04 recheck left out ways whose own blocks (by street name and block label) cover
  less than 60% of them (15), whose posted speed differs from the city's record for their blocks
  (4, among them North Greene St, which OSM tags 40 mph where the city and SHA record 25), whose
  SHA-assumed speed is not on their own block (1), whose note's bike facility, truck route or
  rush-hour route the city's record for their block does not match (6), or whose road panel
  could not be read again (1). Block names are as the city spells them (N F0REST PARK AVE). Fingerprints are from OSM as served by the OSM API on
  2026-11-04. Not loaded: the owner confirms the file, then a rebuild.
- `2026-11-10-owner-north-bethesda-bike-lanes.json` (9 ways, 9 retired): the owner's report from
  the street in North Bethesda: "The first image has a protected bike lane that isn't listed and
  the second has a listed bike lane that doesn't exist". Woodglen Drive, Edson Lane to Nicholson
  Lane, has a two-way protected bike lane on its west side that OSM tags as a painted lane
  (`cycleway:left=lane`), so its rows rated it as a street with no bike lane (2.5 and 2); now
  1.5, our judgment (half a step above 1 for the driveway and street crossings). Executive
  Boulevard, Nicholson Lane to Marinelli Road, has no bike lane, though OSM tags a protected
  track (`cycleway=track`) and its row rated it for it (2); now 3, our formula's level for a 30
  mph urban street with no bike lane (Montgomery County and MDOT SHA say 4). Grand Park Avenue,
  Marinelli Road to Old Georgetown Road, is not in the owner's report: the same tag and rows,
  and Montgomery County's 2026 project for the whole corridor (Mandatory Referral MR2026029)
  says it has no bikeways today and plans them; its rows wait for the owner's own check.
  Retire the corridor rows once the county builds the lanes. The OSM tags are fixed upstream by
  the owner's own edit (`scripts/osm_edit.py`); the rows hold the level and the Why line
  meanwhile. It retires a row of the 2026-11-01 Maryland review on eight ways and one of the
  2026-11-09 Maryland own-picks (553709201).

- `2026-11-12-owner-patuxent-whip-poor-will-way.json` (1 way): the southern stretch of
  Whip-poor-will Way in the Patuxent Research Refuge's North Tract, way 85508536 (0.71 mi,
  1,150 m), tagged `access=permit` and `bicycle=permit` in OSM, so the map hid it and
  routes could not use it, though the stretches either side carry `bicycle=yes`. The owner,
  2026-11-12: "It's the white parts that concerns me." The refuge's June 2026 North Tract
  map marks the road for walking, biking and horseback riding and names no permit.
  Opened with a `bicycle=yes` access row, with a fingerprint. South Road's two permit pieces
  (707456988, 707645386) stay closed: they lie in the area the refuge closed on 2026-06-07.
  Load like the others; takes effect on the next rebuild.

- `2026-11-12-owner-patuxent-closed-area.json` (one group, 72 ways, 26 mi): the area of the
  Patuxent Research Refuge's North Tract that the refuge closed to the public on 2026-06-07,
  the old firing-range impact area inside Wildlife Way ("Closed Area: public entry not
  permitted" on the FWS June 2026 North Tract map). The owner, 2026-11-12, of Telegraph
  Road and Duvall Bridge Road there: "Keep them closed, but also make sure the closed part is
  represented by the shaded area". Every road and track at least half inside the outline,
  `fixtures/restricted-sites/patuxent-north-tract-closed-area.geojson`, gets a `bicycle=no`
  access row; footways and paths (already closed by class) and ways already tagged
  `bicycle=no` are left out. Bald Eagle Drive and Wildlife Way from the contact station over
  Bailey Bridge to where the map's road ends stay open, as do the pockets by the contact
  station and Merganser Pond; about 400 m of way 707456987 east of the contact station lies
  in the hatch but stays open, since a row covers the whole way. It
  closes the old rebuild road sentinel, way 86073896, so `REBUILD_SENTINEL_CALM_STREET_WAYS`
  moves to way 11507801 on the open stretch. Load like the others; takes effect on the next
  rebuild.

- `2026-11-12-owner-side-streets-and-arlington-index.json` (12,396 ways, 12,396 retired): two
  rechecks of the 2026-11-09 own-picks, each row replacing (and retiring) that way's own-picks
  row. (1) The own-picks raised uncounted residential streets half a step (2 to 2.5), or from
  below 2 to 2, wherever jobs within half a mile reached 5,000 a square mile (our default, never
  measured), so whole side-street grids near Ballston, Bethesda or Silver Spring read busier than
  they are. The owner, 2026-11-12: "Drop the bump, through streets checked": 9,308 of those
  streets go back to the level without the bump; 32 through streets linking two main roads were
  checked on the web and in dated Mapillary photos, and 12 that carry more (buses, shops, a
  campus) keep the raised level, with that evidence in the Why line. (2) Arlington: every
  own-picks way matched to Arlington's Bike Comfort Index ends its Why line with the index's
  level, and its measured volume where it has one (cited as fair use, never republished; a class
  default is not quoted as a count). Where the two differed by a full level or more (286
  stretches, 44 mi), the road was rechecked from measured counts, the web and the newest dated
  Mapillary photos; a protected lane mapped as its own way is rated with the side-path rule, not
  on the roadway. 28 ways the review could not settle (counts that may belong to another block,
  only old photos) keep their own-picks rows. The index says "agrees" only at the same level and
  "is close" half a level off; side-street notes keep their agency sentence where it fits. 94 ways whose bumped level was 3 are left as they were (the level without the
  bump is not recoverable from the file). Load like the others; takes effect on the next rebuild.

- `2026-11-13-owner-water-street-nw.json` (levels confirmed by the owner 2026-11-13; OPEN
  QUESTION, keep only until a rebuild shows the data fixes reach his levels): Water Street NW's
  last 0.09 mi before the Capital Crescent Trail, ways 137952735 and 1000673731, rated LTS 4
  from the Whitehurst Freeway's count (37,593 a day) and 35 mph. The owner, 2026-11-13: "water
  street is definitely not a high stress road and it connects to the CCT"; "1 by the track, 2 by
  the lanes". Since his rule of the same day ("If I say that a road is incorrectly rated that
  means that I feel the formula is wrong", "Or the raw data", "keep searching for why") the
  count is fixed in the matcher (`pipeline.conflation`, a freeway's line goes to the freeway):
  checked on the live extract, both ways now take no count. Still open: the 35 mph (the
  freeway block overhead) and the separated track, which OSM does not map on 137952735. Drop
  this file once those are fixed in the data and `fixtures/known-roads` passes without it.

- Kennedy Street NW (way 130908107): no override. Its LTS 4 was DDOT's 2020 level standing
  because the block took no count; the matcher's along-the-street pass now reads every agency
  and gives it 6,272 a day (checked on the live extract), and DDOT's layer is comparison only
  (#1241). No known-roads entry checks it (it is not one of the owner's calls); the rebuild's
  stress report shows its level. The same-street draft of 2026-11-13 (126 ways, mostly DC,
  agency-only levels) is withdrawn for the same reasons.

- `2026-11-13-retire-arlington-blvd-service-road.json` (DRAFT, not approved): withdraws the two
  VA own-picks rows that rated Arlington Boulevard Service Road 4 on the boulevard's own 42,000
  a day; adds no row, so the formula reads the service road again.

- `2026-11-13-retire-md-borrowed-count-pins.json` (DRAFT, not approved; do not load until the
  owner confirms the file): withdraws the 50 rows on eight Maryland urban roads (East Joppa Rd,
  Brock Bridge Rd, Obrecht Rd, South Potomac St, Garland Groh Blvd, Baltimore Annapolis Blvd,
  Tuckerman Ln, Ritchie Marlboro Rd) whose pinned level rested on an MDOT SHA count taken past a
  junction or on another street's section; adds none. The data is fixed instead: a section's
  count stops at the busy junctions either side of its station (`mdot_aadt.cut_at_junctions`)
  and a line named for another street does not reach the road (`conflation.same_road`). Needs
  `volume.json` reinstalled at the next rebuild. Replaces the earlier draft that re-pinned the
  50 ways at estimated levels (the methodology audit, area 04: 30 of them were on the road's
  own section, which its name test had missed).

- `2026-11-13-retire-darnestown-lts4-pin.json` (DRAFT, not approved): withdraws the 2026-10-14
  LTS 4 pin on Darnestown Road's five ways, so Montgomery's 5 reads as 4.5, the level the
  owner gave on 2026-11-13 ("Darnestown makes sense at 4.5") and the one `fixtures/known-roads`
  asks for; with the pin the known-roads check refuses the build.

- `2026-11-13-owner-dc-rerate.json`, `-md-rerate-1.json`, `-md-rerate-2.json`,
  `-va-rerate-1.json`, `-va-rerate-2.json`, `-wv-rerate.json` (282,316 ways, 273,232 retired;
  Maryland and Virginia are split to keep each file under 100 MB): every road re-rated on
  2026-11-13 with one lean rater brief (the owner, 2026-11-13: "Rerate the entire dataset on
  sonnet with the 'why' included. Then if skepticism is needed, use opus to review them. If the
  values disagree, use a higher effort to break the tie."). One rater rated all 280,996 ways
  blind to agency ratings, a second reviewed the doubtful ones, and a third settled the 165
  stretches where those two were more than half a level apart. There is a row for every way
  rated, whether or not its level changed (149,665 did not), so no way is left to an agency
  level or to a later formula change; each row retires the row in force on that way where it
  had one, the owner's own earlier rating rows among them (the owner, 2026-11-13: "Ignore my own
  calls" and "The goal here is no specific overrides"). The 257 Baltimore streets of
  `2026-10-01-owner-baltimore-facilities.json` were re-rated with the city's record of the bike
  facility given to the rater as a fact. All 386 Montgomery County LTS 5 rows still live on the
  PC are retired (38 on ways outside the re-rate are only retired, so those ways take the
  classifier's level). The retire lists are written against what the PC database held on
  2026-11-13, not against every file here: the 2026-11-12 side streets file, the North Bethesda,
  Darnestown, Redland and Patuxent files were not loaded, and the Montgomery County file's own
  retirements had not run. Load the re-rate INSTEAD of the unloaded rating files. Another 1,415 ways that an
  agency rates, had no row and were outside that run were rated the same way from a PC extract
  (the owner, 2026-11-13: "If the only row in why is agency, it's not a valid rating. Return it
  for rerating."); with the same second review and tie-break; ways barred to bikes, and 349 that are not roads or have no facts, were not.
  Left as they are: access rows, and the 113 ways the raters called closed (a closure is an access row with
  on-the-spot evidence, never a rating). 9,472 ways had no row before and carry no fingerprint
  yet (`scripts/analysis/backfill_override_fingerprints.py` on the PC). Method and results:
  `reports/rerate-2026-11-13/REPORT.md` in the project files. The retires include the owner's
  six live road-panel edits on those ways (edit-2035, edit-2037 to edit-2041) and the US 340
  Avoid row in West Virginia. Loaded on the PC 2026-11-13 to 11-14, with the owner's go for each
  file ("load trials with everything"), in this order: `2026-11-13-trial-retire-panel-edit-2036.json`
  first, then dc, md-1, md-2, va-1, va-2, wv. The 2036 file retires panel edit 2036 on its own,
  because edit-2041 superseded it and retiring 2041 alone would bring 2036 back. Built in the
  trial rebuild of 2026-11-14; takes effect on the PC and beta only at a swap the owner approves.
