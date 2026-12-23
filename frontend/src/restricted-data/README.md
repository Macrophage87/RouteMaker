# Closed sites on the map

`restricted-sites.json`: the military areas and secured federal compounds whose roads the
rebuild closes to bicycles, plus closed areas drawn by hand (`fixtures/restricted-sites/`), with
each site's gates and the open ways inside it. Built by `scripts/build_restricted_sites.py` from
the project's OSM extract (on the PC: `python3 scripts/build_restricted_sites.py --pbf
<DATA_ROOT>/extracts/source.osm.pbf`). The map shades and names the sites
(`src/lib/restrictedSites.ts`); the API moves a trip point inside one to its nearest gate
(`src/routemaker/restricted_sites.py`), so the API image copies this file too.

| Source | Licence | Credit on the map |
| --- | --- | --- |
| OpenStreetMap, via the project's own extract; hand-drawn areas from OSM geometry, each with its `source` page | **ODbL 1.0** (a produced work of the extract) | the map's existing "© OpenStreetMap contributors (ODbL)" |
| U.S. Fish and Wildlife Service, Patuxent Research Refuge North Tract map, 2026-06: evidence for the Patuxent closed area's outline | Public domain (a U.S. federal government work) | none needed; credited in the About page's Acknowledgements |

The front end fetches the file once the map has loaded, but reads it only the first time the map is
zoomed in near where the sites show, and gives the map only the sites near the view
(`src/lib/restrictedSites.ts` restrictedSitesFeed, imported with `?url&no-inline`, so it is its own
hashed file under `/assets/`, as `climb-data/` and `interval-data/` are). The service worker leaves it
out of its precache (`LAZY_ASSET` in `src/sw/swCore.mjs`), so installing the app does not download its
3.8 MB, and keeps it from that first fetch for rides without signal; the sites are shaded a moment
after the map first zooms in near them.

Until the script is run, the file is an empty FeatureCollection: no shading, and routing is as
before.

## Status

Written on the PC on 2026-12-01 from the 2026-12-01 extract (both map areas): 13,885 features, 3.76 MB
(3,775,025 bytes before the rule below, 3,761,198 after). The military, secured and hand-drawn sites are
as before (one more military site, in Southwest Florida). New with this file: v0.31.0's gated areas
(`kind: "gated"`, from `routemaker.gated.behind_gates`: the streets behind closed gates, buffered 30 m,
at least `MIN_SHADE_M2`), 6,386 in all: 5,216 in the DC-Baltimore area and 1,170 in Southwest Florida,
unnamed, with their gates (7,175 gate points in all, 167 labels).

A gated area that holds a public place is not gated (`PUBLIC_PLACE_FILES` in the build step, a project
decision, 2026-12-01: a ride to a public shop or rack inside a mapped private area must not be redirected to a
gate): the area, its shading and its gates are left out. A public place is any point in the places files
the same refresh builds first (`food.json`, `places.json`, `water-restrooms.json`, `bike-parking.json`:
the builders' own tag choice, in-use and access checks, and DDOT's and Baltimore's racks), so the rule
follows them as they change. 6,407 gated areas were built before the rule; 21 hold such a place and were
dropped (all in the DC-Baltimore area), among them the polygons round DDOT rack dc3839491 near Navy Yard, the
Chick-fil-A at 38.6723, -77.3343 and Rita's in Canton. Only the map changes: the pipeline still closes such a community's streets on the routing graph
(`run.py`, `gated.behind_gates`, `rm:no_bicycle=gated`), so a ride to a place inside one ends at the
nearest open road with the not-public note. Military, secured and closed sites are unchanged. With the
next api image the router moves a trip point inside a gated area to its nearest gate, as it does for the
other sites; gated areas carry no open lines, and the smallest are single private drives, so check real
destinations near them before that ship.
