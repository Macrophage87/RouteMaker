# Climbs on the map

One file the front end loads the first time the Climbs layer is turned on (`src/lib/climbs.ts`,
imported with `?url&no-inline`, so it is its own hashed file under `/assets/` and the edge and
Content-Security-Policy are unchanged, as `amenity-data/` is). The service worker leaves it out of
its precache (`LAZY_ASSET` in `src/sw/swCore.mjs`), as it does the food file, so installing the app
does not download it. The directory is not called `data/`
because the repository's `.gitignore` ignores every directory of that name.

| File | What | Source | Licence | Credit on the map |
| --- | --- | --- | --- | --- |
| `climbs.json` | every categorised climb on the routable network (Cat 5 to HC) | the live segment table (OpenStreetMap, via the rebuild) and USGS 3DEP one-arcsecond elevation, by `manage.py build_climbs` (`pipeline.climb_layer`) | **ODbL 1.0** (a produced work of the OSM data); 3DEP is public domain | the map's existing "© OpenStreetMap contributors (ODbL)" and "USGS 3DEP" |

The api reads the same file (v0.6.0): Mountain Goat's hill seek routes through the climbs in it and
names those a route rides (`src/core/hillseek.py`, FOLLOWUP-HILL-SEEK), so `docker/api.Dockerfile`
copies it into the api image. Without it the api plans as before.

Each climb's name (`n`: its roads and the named hill it runs up, "Foxville Road up Catoctin
Mountain"; the owner, 2026-10-19) is read from the rebuild's extract by `pipeline.climb_names`. The
file of 2026-11-09 below is the first with these names: 3,812 of its 3,820 climbs carry one.

What counts as a climb and its category is in `routemaker.climb_categories`; how the network is
read, the keys of each entry and the one-way rule are in `pipeline.climb_layer`'s docstring.

## Status

Written on the PC on 2026-12-12 (the file says 2026-12-13, UTC) by `manage.py build_climbs`, from the
live table of map build 20261211T164326Z (areas dc-baltimore, virginia and southwest-florida; the
owner, 2026-12-12: "Yes run it"), named from that build's extract: 801,588 segments read, **7,234
climbs** (7,212 named), 158 s, MemAvailable never under 2.4 GB.

| Category | Climbs |
| --- | --- |
| HC | 0 |
| 1 | 1 |
| 2 | 40 |
| 3 | 249 |
| 4 | 962 |
| 5 | 5,982 |

By area (each climb's foot): 3,942 in the home box, 3,210 in the Virginia area beyond it (which
takes in West Virginia's eastern panhandle), none in Southwest
Florida (the owner expected as much: nothing there scores Cat 5, 4,000 m x %), and 82 just outside
the boxes. The file of 2026-11-09 held 3,820, all but 15 in the home box. The Cat 1 is Skyland Fire
Road up Bushytop (3.20 mi [5.15 km] at 12.6%, 2,136 ft [651 m], at Shenandoah National Park's edge).

3,060,502 bytes (946,430 with `gzip -9`), sha256
`25076e7e6767a84b851589cd2ffd20dd2270100713c6af648df0f39b85fa37bd`. It is loaded only when the
layer is turned on, so the first load is unchanged. The PC's elevation folder lacked the five
Virginia tiles the cloud build had made (N37W077, N37W078, N37W079, N38W079, N39W079: the swap
brings back the map, not the build's elevation folder), so they were made on the PC first with the
build's own `pipeline.elevation.ensure_tiles`, from 3DEP 1/3 arc-second cells resampled to the HGT
grid (the build fetches the one arc-second product; the difference is below the tiles' own error).
The build had no ground for N38W076 and N39W076, east of 76 W and outside every box (east edge
76.02 W), and left out any climb there. Writing it again is in docs/OPERATIONS.md, "The Climbs
layer".

One climb was taken off by hand on 2026-10-12: `bd93dd04dc`, a Cat 4 down into the Travilah quarry
(owner report; `src/routemaker/climb_exclusions.py`, with the same ids in
`src/lib/climbExclusions.ts`). `build_climbs` now leaves out any way whose bike access is closed, and
this file does not hold that id, so the map shows all 7,234 climbs.
