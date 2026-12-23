"""Fetch the agencies' transit timetables and store the schedule built from them, now.

The worker does this by itself every few days (`config.procrastinate.refresh_transit_schedule`);
this is for a new agency in transitdata/systems.json that should not wait. It takes a few minutes,
and prints where each timetable came from. See docs/OPERATIONS.md, "Transit schedule".
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from core.runs import record
from core.transit_refresh import refresh


class Command(BaseCommand):
    help = "Fetch the transit timetables and store the schedule built from them, now."

    def handle(self, *args, **options) -> None:
        with record("refresh_transit_schedule") as run:
            run.detail = refresh()
            run.save(update_fields=["detail"])
        self.stdout.write(run.detail.replace(" | ", "\n"))
