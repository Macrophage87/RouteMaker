# Interval stretches on the map

One file the build cuts into squares (`src/lib/mapCells.mjs`, `/assets/cell-intervals-*.json`); while the
"Interval stretches" layer is on (Go or Plan), the app loads those near the view
(`src/app/IntervalsOverlay.tsx`), and the service worker keeps them. The api reads it too (`src/core/intervals_near.py`, `GET /api/intervals-near`,
the connector's `intervals_near`), so `docker/api.Dockerfile` copies it into the api image.

| File | What | Source | Licence | Credit on the map |
| --- | --- | --- | --- | --- |
| `intervals.json` | every stretch an interval effort can run unbroken, 3 minutes or more at 18 mph | the live segment table and the rebuild's extract (OpenStreetMap) and USGS 3DEP one-arcsecond elevation, by `manage.py build_intervals` (`pipeline.interval_layer`) | **ODbL 1.0** (a produced work of the OSM data); 3DEP is public domain | the map's existing "© OpenStreetMap contributors (ODbL)" and "USGS 3DEP" |

What counts and the keys of each entry are in `pipeline.interval_layer`'s docstring; writing it
again is in docs/OPERATIONS.md, "The Intervals layer".

## Status

Written on the cloud box on 2027-01-02 by `manage.py build_intervals` (add38b90), from map build 20270101T111657Z (cloud run cloud-20270101-full2; areas dc-baltimore, maryland-delaware, new-england, new-york-city, northern-pennsylvania, pennsylvania-south-jersey, southwest-florida, upstate-new-york, virginia, virginia-rest, west-virginia and western-md-pittsburgh) and that build's own extract, and taken from the run's `after-build.tar`: 184,644 stretches. Less the 6 below it holds **184,638 stretches** (9,222 both ways, 175,416 one way), 64,536,296 bytes, sha256 `8fbf4b4efc5ed623cc191999d4775ee89672fedfacb477663cd64e4699e9bab3`. It goes with that map: ship it with the swap, not before.

The build ran before two rules changed. 6 stretches named for a New York state parkway now closed to bikes (#2269) were taken out by hand on 2027-01-02 (`dc64f96020`, `24ca6005c1` and `d1f3129ce1` on Bay Parkway, `1603a18c34` and `d3c27c6718` on Heckscher State Parkway, `1f51d407b8` on the Niagara Scenic Parkway Spur). Any on the Pine Barrens' sand roads that #2267 opened are missing until the next build.

## Earlier file (2026-12-27)

Written on the cloud box on 2026-12-27 by `manage.py build_intervals` (release/v0.53.0, 4136380a), from map build 20261227T015857Z (cloud run cloud-20261226-pasj; areas dc-baltimore, maryland-delaware, pennsylvania-south-jersey, southwest-florida, virginia, virginia-rest, west-virginia and western-md-pittsburgh) and that build's own extract, and taken from the run's `after-build.tar`: **80,964 stretches**. 29,998,407 bytes, sha256 `3c20a697c55267cf36d4ac4bea9b30be721f834481782de892d7a81514256fd0`. It goes with that map: ship it with the swap, not before.

## Earlier file (2026-12-25)

Written on the cloud box on 2026-12-25 by `manage.py build_intervals` (v0.50.0, 651e487e), from map build 20261225T141750Z (cloud run cloud-20261225-vrest; areas dc-baltimore, maryland-delaware, southwest-florida, virginia, virginia-rest, west-virginia and western-md-pittsburgh) and that build's own extract, and taken from the run's `after-build.tar`: **59,208 stretches** (6,090 both ways, 53,118 one way). 23,188,406 bytes, sha256 `1fa8c2e432213624638d90dff421d815aa69cd0cbb939877d2cddbe94e6f97a9`. It goes with that map: ship it with the swap, not before.

## Earlier file (2026-12-23)

Written on the cloud box on 2026-12-23 by `manage.py build_intervals` (v0.47.0, 77000012), from map build 20261223T101817Z (cloud run cloud-20261223-map047; areas dc-baltimore, southwest-florida, virginia and western-md-pittsburgh) and that build's own extract, and taken from the run's `after-build.tar`: **28,226 stretches** (3,609 both ways, 24,617 one way). 10,224,463 bytes, sha256 `146bdc8e61ce7f1c1d54d1c9a11117c155ef2228246e0675908bcc37c03d1fed`. It goes with that map, live on the beta since 2026-12-24.

## Earlier file (2026-12-18)

Written on the PC on 2026-12-18 by `manage.py build_intervals --schema staging` (the code of v0.40.0's rebuild image, identical in the builder's files to the build's 6050dc34), from map build 20261218T135804Z while it sat in staging, before its swap (areas dc-baltimore, virginia, western-md-pittsburgh and southwest-florida; 1,025,495 segments read), that build's own extract, and the elevation tiles with the nine the wider map adds (N38W080, N39W080, N39W081, N40W079, N40W080, N40W081, N41W079, N41W080, N41W081, made on the PC from 3DEP one-arcsecond cells). **28,232 stretches** (3,609 both ways, 24,623 one way), 543 s in the builder (569 s wall time for the whole job on the PC), container peak 4.36 GiB. 10,226,391 bytes, sha256 `3c23102535fd5ca94fd6cf5a038a4a9986d6ac5050813eea5bdb9506c5a0a217`. No ground for N38W076, N39W076 (east of 76 W) and N40W078 (outside every box): stretches there are left out. It goes with that map: ship it with the swap, not before.

## Earlier file (2026-11-17)

Written on the PC on 2026-11-17 by `manage.py build_intervals` from the live table (477,350 segments, map build swapped in 2026-11-15) and the rebuild's elevation tiles, by minutes: 3 minutes or more at 18 mph, slowed by climbing. **5,614 stretches** (386 both ways, 5,228 one way; 2,744 under a mile), 179 s, rebuild container peak about 2.0 GiB. 1,939,812 bytes, sha256 `2b8cc57caede157d46ec7b33c8c6a69ab4c98a2e95d0b39bf1dc09c1ebfa78dc`. No ground for N38W076, N39W076 (east of 76 W, outside the coverage box) and N38W079, N39W079 (west of 78 W): stretches there are left out, as in climb-data/README.md. The first file (2026-11-16, a mile minimum) had 2,871 stretches (321 both ways, 2,550 one way).

On 2026-11-18 the windy-path rule (`WINDY_PATH_DEG_PER_KM`: more than 200 degrees per km in tight bends, 30 degrees or more within 30 m, more on a climb) was applied to this file in place, by the builder's own `tight_turning_per_km` and `Stretch.windy_limit` on each entry: 8 path and unpaved stretches left out (the Anacostia trail by Kenilworth among them), **5,606 stretches** (385 both ways, 5,221 one way). 1,932,722 bytes, sha256 `c86fa4ffd74cd645f7ef678916f50fdd9b75ea159d25137bbdc2f63c8b2d4e58`.

That file predated the bollard rule (2026-11-18): it cut at bollards and had no `k`.

## Earlier files (2026-12-01 to 2026-12-16)

Written on the PC on 2026-12-01 by `manage.py build_intervals` (the running rebuild image, a0aa01ab) from the live table after map build 20261130T173941Z was swapped in (628,024 segments, both map areas) and the 2026-12-01 OpenStreetMap extract (Geofabrik, merged and clipped as the rebuild does; the cloud build's own extract did not come home): 5,583 stretches, 386 both ways and 5,197 one way, in 121 s. The file is 1,924,349 bytes (sha256 cb502be15abc21a061ebd821163b35523dcce100e0edb578a4b218ddde77157c); 2,735 of the stretches are under a mile. None is in Southwest Florida: the PC has no elevation tiles there, and the builder cuts a stretch where it has no heights.

Written again on the PC on 2026-12-09 (Southwest Florida on for riders, the owner's go to rebuild it) after the 8 missing Florida 3DEP tiles were fetched into the elevation directory, with `--pbf` naming the 2026-12-01 extract that holds Florida (the default `extracts/source.osm.pbf` on the PC is the DC-area extract of 2026-11-02): **9,412 stretches** (3,221 both ways, 6,191 one way), 3,829 of them in Southwest Florida and 5,583 in DC-Baltimore (unchanged), in 189 s. 3181905 bytes, sha256 `f0206146a1b85938d15a20646530350c0ccd4c60a69711faf4d06cdc1acf069f`. No ground for N38W076, N38W079, N39W076, N39W079, outside the home box, as before.

Written on the PC during the Virginia map swap (the file says 2026-12-16), by `manage.py build_intervals` from the live table of map build 20261214T001441Z (801,264 segments read; code v0.40.0 at 801bc58b) and that build's extract: **16,945 stretches** (3,558 both ways, 13,387 one way), 176 s. The file of 2026-12-12 held 9,962 (3,230 both ways, 6,732 one way). 6,970 of the new stretches start in the five elevation tiles made on the PC on 2026-12-12 (N37W077, N37W078, N37W079, N38W079, N39W079), where the earlier file had none; 3,801 are in Southwest Florida (3,802 before). No ground for N38W076 and N39W076 (east of 76 W, outside every box): stretches there are left out. The 9,412 file below is the one of 2026-12-09.

## Earlier file (2026-11-18)

Written on the PC on 2026-11-18 by `manage.py build_intervals` with release/v0.28.0 code (542e04108), from the same live table and elevation tiles, with the bollard rule and the windy-path rule both in the builder. **5,614 stretches** (387 both ways, 5,227 one way; 2,746 under a mile), 189 s, rebuild container peak about 2.1 GiB. Stretches now ride through bollards and count them in `k`: 15 stretches hold bollards (22 bollards in all). The Klingle Valley Trail is now in (1,033 m, 3.6 min, 2 bollards). 1,935,901 bytes, sha256 `0461ec1acbd23fa120bd36db0f4963b95dbe537083936cd9d85c6940556579ca`. It replaces the 2026-11-17 file and its in-place windy-path edit described above.

On 2026-11-18 (after v0.28.0) the windy-cluster and overlap rules were applied to this file in place, by the builder's own `Stretch.windy_path` and `without_overlaps`: 2 windy path stretches (the Mount Vernon Trail by Daingerfield Island, the Paint Branch Trail) and 16 lying along a longer one (Ohio Drive's sidepath at Hains Point among them) left out, **5,596 stretches** (384 both ways, 5,212 one way). 1,929,702 bytes, sha256 `6cc0407d0fed56312f1629eda6be74db7ddd5b98c6be3b88b65b18eea6f1191c`.
