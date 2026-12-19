# POGOH GBFS test sample

A small sample of POGOH's (Bike Share Pittsburgh's) official GBFS 2.3 feeds, taken on
2026-12-19 from <https://pittsburgh.publicbikesystem.net/customer/gbfs/v2/gbfs.json>: four
stations (one out of service and silent for days), their statuses, the vehicle types, and the
English discovery feed. The fields RouteMaker does not read are dropped.

The feeds are CC BY 4.0 (docs/SOURCES.md, "POGOH"); source: POGOH. This is a test sample, used
only by `tests/test_micromobility.py`. Tests read it as of `POGOH_NOW` there, never as of today.
