# Unjoined sidewalks outside DC, 13 Dec 2026 (read-only)

`affected-region.csv` lists every ridden sidewalk outside DC that no driveway, street, alley, path or
crosswalk joins partway along. Only the two ends may meet other ways. It covers Maryland (Baltimore
included), Virginia, the West Virginia corner and Southwest Florida. DC is left out because the DC
list already exists. Ways just over the DC line are included under MD or VA.

Nothing was written to any database and nothing was loaded.

## Counts

| State | Kind | Ways | Miles | Beside a road at 3+ | Miles beside 3+ |
|---|---|---:|---:|---:|---:|
| MD | bridge | 709 | 25.4 | 481 | 19.4 |
| MD | other | 44,160 | 1,615.5 | 12,009 | 431.6 |
| VA | bridge | 319 | 12.0 | 241 | 9.6 |
| VA | other | 30,075 | 1,010.0 | 7,760 | 291.1 |
| WV | other | 458 | 9.2 | 14 | 0.5 |
| FL | bridge | 435 | 16.0 | 281 | 13.3 |
| FL | other | 14,397 | 747.2 | 6,067 | 380.5 |
| **All** | **bridge** | **1,463** | **53.4** | **1,003** | **42.3** |
| **All** | **other** | **89,090** | **3,381.8** | **25,850** | **1,103.6** |
| **All** | | **90,553** | **3,435.3** | **26,853** | **1,145.8** |

- Most rows are short pieces. 49,768 are under 100 ft [30 m] and 24,633 are 100–330 ft. 13,402 are
  330–1,000 ft and 2,750 are over 1,000 ft [305 m].
- 48,846 ways (1,109 of them bridges) have no interior node at all: a straight piece between two
  ends. They pass the test trivially. To keep only ways long enough to be joined partway, filter on
  `interior_nodes` > 0 or on length.
- Bridge sidewalk levels on the map today: 4 → 910, 3.5 → 180, 3 → 248, 2.5 → 29, 2 → 25,
  1.5 → 9, 1 → 62.
- 724 ways have no road within about 200 ft [60 m]: `beside_road_3plus` = "no road within 60 m".

## Columns

`osm_way_id`, `kind` (bridge if the OSM way has a bridge tag other than `no`, else other), `state`,
`beside_street` (name or ref, "(unnamed)" if none), `beside_street_way`, `beside_class` (OSM highway
class, with the service type where there is one), `beside_level` (that road's level on the live map),
`beside_distance_m` (closest gap between sidewalk and road), `length_ft`, `length_m`, `level` (the
sidewalk's highest level on the live map; `level_min` is its lowest where it has several pieces),
`width_tag` (OSM `width`, metres unless it says otherwise), `beside_road_3plus`, `osm_highway`,
`bicycle_tag`, `interior_nodes`, `osm_link`.

## Method

1. **Sidewalks and joins** come from the OSM extract the builds use (`extract-20261201`, Geofabrik
   files of 1 Dec 2026). A sidewalk is any non-road way tagged `footway=sidewalk`. A way counts as
   joined if any other `highway=*` way (street, alley, driveway, path, crosswalk, another sidewalk)
   shares one of its interior nodes. Proposed, abandoned, razed and disused ways don't count.
   181,664 sidewalks; 78,923 joined; 102,741 not.
2. **Ridden and level** come from the live map database. The live build is now the Virginia swap
   build of 11 Dec (20261211T164326Z), not 20261130: the swap landed on 12 Dec before this ran. So
   levels and map classes are today's. Ways closed to bikes on the map (all pieces "barred") are
   dropped (1,041), as are 4 ways missing from the map and 11,143 inside DC.
3. **Street beside**: the live map's ways within about 260 ft [80 m] of points at 20%, 50% and 80%
   along the sidewalk, kept to OSM car roads (driveways, parking aisles and drive-throughs left out).
   The road with the smallest average distance wins, with a penalty for service roads. Bridge
   sidewalks prefer bridge roads, and other sidewalks avoid bridges and tunnels, so a road passing
   over or under isn't picked. "Beside a road at 3+" means the picked road's level is 3 or more.
4. **State**: the OSM state boundary (admin level 4) that holds the middle of the sidewalk.

## Limits

- The OSM extract is from 1 Dec and the live map from 11 Dec, so map edits made in between can make
  a few rows wrong. All but 4 ways matched.
- OSM is missing many driveways, so "no join" means no join is *mapped*. Many ordinary sidewalks are
  on the list only for that reason.
- The street beside is a nearest-road guess. Check it at junctions, on ramps and where two roads run
  side by side.
- A sidewalk with interior nodes on a bridge's approach can be listed as "other" if only the bridge
  span carries the bridge tag as a separate way.

Files on the PC: `~/cloud-runs/bridge-sidewalks-region-2026-12-12/` (scripts, `candidates.csv`,
`near.csv`, `stats.json`).
