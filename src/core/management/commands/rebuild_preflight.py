"""`manage.py rebuild_preflight` - check every input the rebuild reads, before it starts.

Run in the rebuild container (the one with the binaries and the data mounts); the cloud box
runs it from `box-rebuild.sh --preflight-only` and before it queues the job. Prints one
numbered line per check and "REBUILD PREFLIGHT: ALL N PASSED" last; exits 1 if any failed.
Changes nothing. The checks are `pipeline.preflight`'s.
"""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        "Check every input the rebuild reads (reference data, urban areas, sentinel streets, "
        "fixtures, binaries, database, Census files) and print one numbered line each. "
        "Exits 1 if any failed; changes nothing."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--census-dir",
            type=Path,
            default=None,
            help="Check the Census files here (default: REBUILD_CENSUS_DIR when it is set).",
        )
        parser.add_argument(
            "--no-census",
            action="store_true",
            help="Skip the Census files (they are downloaded later in the box's run).",
        )

    def handle(self, *args, census_dir=None, no_census=False, **options) -> None:
        from pipeline import preflight

        if no_census:
            census_dir = None
        elif census_dir is None and getattr(settings, "REBUILD_CENSUS_DIR", None):
            census_dir = Path(settings.REBUILD_CENSUS_DIR)
        failed = preflight.run(preflight.checks(census_dir), out=self.stdout.write)
        if failed:
            raise SystemExit(1)
