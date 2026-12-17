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
