# PennDOT road layers, downtown Pittsburgh sample

A few dozen records of each PennDOT layer the adapter reads (`routemaker.agency_roads.
parse_penndot`, `penndot_count`), so the tests run on the real field names and codes.

- Source: PennDOT's open data services, `https://gis.penndot.gov/arcgis/rest/services/opendata/
  <layer>/MapServer/0` for `roadwaysegments`, `roadwayadmin`, `roadwayshoulder`,
  `roadwaytraffic` and `pennsylvanialocalroads`.
- Fetched 2026-12-17 with `scripts/fetch_agency_layer.py --bbox=-80.012,40.432,-79.985,40.448`
  (the Point, the Strip's south end and the Smithfield Street Bridge).
- Cut down: every few records of each layer (all 51 shoulder records, and every local road with
  brick), only the fields named in the tests or worth a reviewer's look kept, coordinates rounded
  to six decimals. The local roads' editor fields (`DG_CREATE_USER`, `DG_UPDATE_USER`) are left out.
- License: the services say only "PennDOT Open Data"; no terms text was found. Used and cited
  as VDOT's are (docs/SOURCES.md).

## `penndot-roadwaytraffic-mars.geojson`

Every `roadwaytraffic` record of PA 228 (Mars Road, Butler County, `ST_RT_NO` 0228, segments
0125 to 0185) and of SR 1012 (McCully Road, Cedar Run Road and Church Lane, Allegheny County),
fetched 2026-12-18 from the same service with
`where=(CTY_CODE='10' AND ST_RT_NO='0228' AND SEG_BGN>='0120' AND SEG_BGN<='0190') OR
(CTY_CODE='02' AND ST_RT_NO='1012')`; the fields the count reads (and the count's type and
station) kept, coordinates rounded to six decimals. On PA 228's divided stretch the eastbound
records carry the station's whole count and the westbound 300 or 302.
