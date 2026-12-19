# PennDOT road layers: made-up records

Made-up records in the fields and codes of each PennDOT layer the adapter reads
(`routemaker.agency_roads.parse_penndot`, `penndot_count`), so the tests run on the real field
names and codes without keeping PennDOT's raw data in the repository (docs/SOURCES.md: no
license found, so its raw records stay private). Names, counts and lines are invented, on a small
grid near -80.0, 40.44.

- Layers: `roadwaysegments`, `roadwayadmin`, `roadwayshoulder`, `roadwaytraffic` and
  `pennsylvanialocalroads`, with the fields of PennDOT's open data services
  (`https://gis.penndot.gov/arcgis/rest/services/opendata/<layer>/MapServer/0`).
- `penndot-roadwaytraffic-mars.geojson`: a divided route ("0500") whose two carriageways run
  20 m apart, as PA 228's do by Mars, one pair split very unevenly, and a two-way route ("1500").
