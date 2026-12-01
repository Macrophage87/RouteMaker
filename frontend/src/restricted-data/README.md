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

Until the script is run, the file is an empty FeatureCollection: no shading, and routing is as
before.

## Status

Written on the PC on 2026-12-01 from the 2026-12-01 extract (both map areas): 13,935 features, 3.78 MB
(about 778 KB gzipped). The military, secured and hand-drawn sites are as before (one more military
site, in Southwest Florida). New with this file: v0.31.0's gated areas (`kind: "gated"`, from
`routemaker.gated.behind_gates`: the streets behind closed gates, buffered 30 m, at least
`MIN_SHADE_M2`), 5,237 in the DC-Baltimore area and 1,170 in Southwest Florida, unnamed, with their
gates (7,204 gate points in all, 167 labels). With the next api image the router moves a trip point
inside a gated area to its nearest gate, as it does for the other sites; gated areas carry no open
lines, and the smallest are single private drives, so check real destinations near them before
that ship (a public rack or shop within the 30 m buffer is moved too).
