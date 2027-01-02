"""`manage.py mark_stray_bits` - leave the short bits of line that join nothing off the zoomed-out
map, on a map already built and waiting in the staging schema (docs/OPERATIONS.md).

A rebuild does this itself (`pipeline.bike_network.mark_strays` and `mark_street_strays`). This is
for a map built before zoom 12 and 13 were covered: run it before the swap. It changes two
display columns (`stray_zoom`, and `bike_popular` on the commuter streets), all or nothing, may
be run again, and refuses the live schema. Routing reads none of it.
"""

from __future__ import annotations

import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from core.management.commands.import_cloud_build import staging_segments
from core.runs import rebuilds_going
from pipeline import bike_network


class Command(BaseCommand):
    help = "Leave short bits that join nothing off the zoomed-out map, in the staging schema."

    def handle(self, *args, **options) -> None:
        if rebuilds_going():
            raise CommandError("FAILED: a rebuild is queued or running, and it writes staging")
        staging = settings.SEGMENT_SCHEMA_STAGING
        if not staging_segments(staging):
            raise CommandError(f"FAILED: there is no map waiting in {staging}")
        start = time.monotonic()
        try:
            marked = bike_network.remark_strays(staging)
        except DatabaseError as error:
            raise CommandError(f"FAILED, nothing changed: {error}") from error
        rows = ", ".join(f"zoom {zoom}: {n}" for zoom, n in sorted(marked.items()))
        self.stdout.write(f"PASSED in {time.monotonic() - start:.0f} s. Rows left out by {rows}")
