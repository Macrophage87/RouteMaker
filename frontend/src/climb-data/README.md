# Climbs on the map

One file the build cuts into squares (`src/lib/mapCells.mjs`, `/assets/cell-climbs-*.json`, Category 5's apart
as `cell-climbs-5-*.json`); while the Climbs layer is on, the app loads those near the view and along the
route (`src/app/useClimbs.ts`). Zoomed out, it loads only HC and Category 1 (`cell-climbs-far-*.json`).
The service worker keeps them all. The directory is not called `data/`
because the repository's `.gitignore` ignores every directory of that name.

| File | What | Source | Licence | Credit on the map |
| --- | --- | --- | --- | --- |
| `climbs.json` | every categorised climb on the routable network (Cat 5 to HC) | the live segment table (OpenStreetMap, via the rebuild) and USGS 3DEP one-arcsecond elevation, by `manage.py build_climbs` (`pipeline.climb_layer`) | **ODbL 1.0** (a produced work of the OSM data); 3DEP is public domain | the map's existing "© OpenStreetMap contributors (ODbL)" and "USGS 3DEP" |
| `event-climbs.json` | climbs on roads closed to bikes except at events, kept by hand with their days (docs/OPERATIONS.md, "Climbs open only at events"); cut into the same squares | OpenStreetMap and USGS 3DEP, by `scripts/build_event_climb.py`; the days from the page in each entry's `url` | as above | as above |

The api reads the same file (v0.6.0): Mountain Goat's hill seek routes through the climbs in it and
names those a route rides (`src/core/hillseek.py`, FOLLOWUP-HILL-SEEK), so `docker/api.Dockerfile`
copies it into the api image. Without it the api plans as before.

Each climb's name (`n`: its roads and the named hill it runs up, "Foxville Road up Catoctin
Mountain"; the owner, 2026-10-19) is read from the rebuild's extract by `pipeline.climb_names`. The
file of 2026-11-09 below is the first with these names: 3,812 of its 3,820 climbs carry one.

What counts as a climb and its category is in `routemaker.climb_categories`; how the network is
read, the keys of each entry and the one-way rule are in `pipeline.climb_layer`'s docstring.

## Status

Written on the cloud box on 2027-01-02 by `manage.py build_climbs` (add38b90), from map build 20270101T111657Z (cloud run cloud-20270101-full2; areas dc-baltimore, maryland-delaware, new-england, new-york-city, northern-pennsylvania, pennsylvania-south-jersey, southwest-florida, upstate-new-york, virginia, virginia-rest, west-virginia and western-md-pittsburgh), named from that build's extract, and taken from the run's `after-build.tar`: **155,290 climbs** (153,588 named). It goes with that map: ship it with the swap, not before.

| Category | Climbs |
| --- | --- |
| HC | 2 |
| 1 | 13 |
| 2 | 1,047 |
| 3 | 10,245 |
| 4 | 41,315 |
| 5 | 101,631 |

Then, the same day, 1,037 hiking trails were taken out by the rule `build_climbs` now applies
(`src/routemaker/hiking_climbs.py`), leaving **154,253 climbs** (152,568 named), counted above.
66,455,334 bytes, sha256 `36d21594cc7c111ab23e3f4fa603618264d8693175de7a22129e982f1e36100f`. The
build's table was not at hand, so each climb on a path was matched to the OpenStreetMap ways under
its line, from extracts of 2027-01-01, and only whole lines were removed.

The HC climbs are Whiteface Mountain's Veterans Memorial Highway and the Blue Ridge Parkway up Apple Orchard Mountain.
The build ran before New York's state parkways were closed to bikes (#2269), so `b55e1a8c57`, a Category 5 on the Niagara Scenic Parkway, is still in the file; it is taken off by hand (`src/routemaker/climb_exclusions.py`), so the map shows 154,252.

## Earlier file (2026-12-27)

Written on the cloud box on 2026-12-27 by `manage.py build_climbs` (release/v0.53.0, 4136380a), from map build 20261227T015857Z (cloud run cloud-20261226-pasj; areas dc-baltimore, maryland-delaware, pennsylvania-south-jersey, southwest-florida, virginia, virginia-rest, west-virginia and western-md-pittsburgh), named from that build's extract, and taken from the run's `after-build.tar`: **75,684 climbs** (75,191 named). 34,479,960 bytes, sha256 `4c72130408c5ed5ed054712992416daa719a8b95fa1f2bf71990efa42d52036f`. It goes with that map: ship it with the swap, not before.

| Category | Climbs |
| --- | --- |
| HC | 1 |
| 1 | 9 |
| 2 | 632 |
| 3 | 4,249 |
| 4 | 19,986 |
| 5 | 50,807 |

## Earlier file (2026-12-25)

Written on the cloud box on 2026-12-25 by `manage.py build_climbs` (v0.50.0, 651e487e), from map build 20261225T141750Z (cloud run cloud-20261225-vrest; areas dc-baltimore, maryland-delaware, southwest-florida, virginia, virginia-rest, west-virginia and western-md-pittsburgh), named from that build's extract, and taken from the run's `after-build.tar`: **56,615 climbs** (56,184 named). 27,224,203 bytes, sha256 `61e990dd8cf511edc617f8efea6aa4052f90a0d0e63a8c540dc29588a031c30f`. The file of 2026-12-23 held 23,977. It goes with that map: ship it with the swap, not before.

| Category | Climbs |
| --- | --- |
| HC | 1 |
| 1 | 9 |
| 2 | 542 |
| 3 | 3,502 |
| 4 | 15,437 |
| 5 | 37,124 |

The HC climb, the first in this file, is the Blue Ridge Parkway up Apple Orchard Mountain.

## Earlier file (2026-12-23)

Written on the cloud box on 2026-12-23 by `manage.py build_climbs` (v0.47.0, 77000012), from map build 20261223T101817Z (cloud run cloud-20261223-map047; areas dc-baltimore, southwest-florida, virginia and western-md-pittsburgh), named from that build's extract, and taken from the run's `after-build.tar`: **23,977 climbs** (23,846 named). 10,111,725 bytes, sha256 `80e3f9a17008c58c466809052fa3190e82a1b5f2066f2982e357cb37c2f16400`. The file of 2026-12-18 held 23,968. It goes with that map, live on the beta since 2026-12-24.

| Category | Climbs |
| --- | --- |
| HC | 0 |
| 1 | 3 |
| 2 | 191 |
| 3 | 985 |
| 4 | 5,577 |
| 5 | 17,221 |

The three Cat 1 climbs are the same as in the file of 2026-12-18 (below).

## Earlier file (2026-12-18)

Written on the PC on 2026-12-18 by `manage.py build_climbs --schema staging` (the code of v0.40.0's rebuild image, identical in the builder's files to the build's 6050dc34), from map build 20261218T135804Z while it sat in staging, before its swap (areas dc-baltimore, virginia, western-md-pittsburgh and southwest-florida), named from that build's extract: 1,025,495 segments read, **23,968 climbs** (23,837 named), 293 s in the builder (310 s wall time for the whole job on the PC), container peak 3.97 GiB. Elevation: the tiles above plus the nine the wider map adds (N38W080, N39W080, N39W081, N40W079, N40W080, N40W081, N41W079, N41W080, N41W081, made on the PC from 3DEP one-arcsecond cells); no ground in N38W076, N39W076, N40W078, so climbs there are left out. 10,109,297 bytes, sha256 `1bac933a88511b7bd32b941eda6320acb8801484dcab2241bd3481a7931aef56`. It goes with that map: ship it with the swap, not before.

| Category | Climbs |
| --- | --- |
| HC | 0 |
| 1 | 3 |
| 2 | 192 |
| 3 | 985 |
| 4 | 5,573 |
| 5 | 17,215 |

The three Cat 1 climbs are on both sides of the Virginia and West Virginia line, two in Virginia, one (Kile Knob) in Pendleton County, WV: Smith Creek Road and Robs Road up Kile Knob (14.1 km, 789 m, 5.6%), Maple Springs Trail up Dundore Mountain (7.7 km, 678 m, 8.8%, unpaved) and Briery Branch Road to Briery Branch Gap (15.4 km, 673 m, 4.4%).

## Earlier file (2026-12-16)

Written on the PC by `manage.py build_climbs` during the Virginia map swap (the file says
2026-12-16), from the live table of map build 20261214T001441Z (areas dc-baltimore, virginia and
southwest-florida; code v0.40.0 at 801bc58b), named from that build's extract: 801,264 segments
read, **7,202 climbs** (7,181 named), 93 s. The file of 2026-12-13 held 7,234.

| Category | Climbs |
| --- | --- |
| HC | 0 |
| 1 | 0 |
| 2 | 38 |
| 3 | 246 |
| 4 | 951 |
| 5 | 5,967 |

The drop of 32 is mostly Shenandoah National Park's fire roads (19 climbs before, 4 now), left out
under the National Park Service rule; the Cat 1 of the last file, Skyland Fire Road up Bushytop, is
among them. Red Gate Fire Road still yields 2 climbs and is being looked at separately. The count
by area was not redone for this file.

3,039,194 bytes (940,001 with `gzip -9`), sha256
`135533fba4fab413a12b84f34e86ead92bbe0f231ac59f8d2b80fbdb13f0fadc`. The build had no ground for
N38W076 and N39W076, east of 76 W and outside every box (east edge 76.02 W), and left out any climb
there. Writing it again is in docs/OPERATIONS.md, "The Climbs layer".

One climb was taken off by hand on 2026-10-12: `bd93dd04dc`, a Cat 4 down into the Travilah quarry
(owner report; `src/routemaker/climb_exclusions.py`, with the same ids in
`src/lib/climbExclusions.ts`). `build_climbs` now leaves out any way whose bike access is closed, and
this file does not hold that id, so the map shows all 7,202 climbs.
