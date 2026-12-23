#!/usr/bin/env python3
"""Cut a GTFS zip down to what the transit schedule's build reads, for src/core/transitdata/seeds/.

A seed is the committed copy of a timetable whose agency's site refuses servers, used where its
fetch fails (core.transit_refresh). Save the agency's zip in a browser, then:

    python3 scripts/trim_gtfs.py ~/Downloads/gtfs.zip src/core/transitdata/seeds/leetran-gtfs.zip

Only an agency whose data may be republished has one (docs/SOURCES.md, "LeeTran's timetable in this
repository"). Bus feeds only: the tracks (shapes.txt) are left out. Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
import zipfile
from pathlib import Path

from build_transit_schedule import _rows

WEEK = "monday tuesday wednesday thursday friday saturday sunday"
KEPT = {
    "feed_info.txt": "feed_publisher_name feed_publisher_url feed_start_date feed_end_date"
    " feed_version",
    "calendar.txt": f"service_id {WEEK} start_date end_date",
    "calendar_dates.txt": "service_id date exception_type",
    "routes.txt": "route_id route_short_name route_long_name route_type",
    "stops.txt": "stop_id stop_name stop_lat stop_lon location_type parent_station",
    "trips.txt": "route_id service_id trip_id bikes_allowed",
    "stop_times.txt": "trip_id arrival_time departure_time stop_id stop_sequence pickup_type"
    " drop_off_type",
    "frequencies.txt": "trip_id start_time end_time headway_secs",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("feed", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args(argv)
    with (
        zipfile.ZipFile(args.feed) as feed,
        zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out,
    ):
        for name, columns in KEPT.items():
            rows = [
                {c: (row.get(c) or "").strip() for c in columns.split()}
                for row in _rows(feed, name)
            ]
            if not rows:
                continue
            for row in rows:
                # The arrival is read only where there is no departure.
                if row.get("departure_time"):
                    row["arrival_time"] = ""
            text = io.StringIO()
            writer = csv.DictWriter(text, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            # A fixed date, so the same feed gives the same file.
            entry = zipfile.ZipInfo(name, (2000, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            out.writestr(entry, text.getvalue())
    return 0


if __name__ == "__main__":
    sys.exit(main())
