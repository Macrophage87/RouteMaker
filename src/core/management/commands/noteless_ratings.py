"""`manage.py noteless_ratings` - the rated stretches a rider can read about with no note of ours.

    python manage.py noteless_ratings --out <folder> [--schema live] [--pbf <source.osm.pbf>]

Writes `noteless-ratings.jsonl.gz` (one adjustment a line: its level, its ways with their class,
name and length, and the facts the road panel shows), `unshown-notes.jsonl.gz` (the approved
rows whose note a rider cannot read: hidden, or proposed; for the owner to decide, nothing is
changed) and `noteless-ratings-summary.json` (counts by area and level, ways and miles, and the
unshown notes by why and area) to `--out` (`core.noteless_ratings` says what it reads). The
cloud box runs it in its after step (`scripts/cloud/box-rebuild.sh`, `--schema live`, with the
build's extract) and sends both home in out/. Read only, and safe to re-run.
"""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core import noteless_ratings as nr


class Command(BaseCommand):
    help = "List the approved public stress ratings with no public note, with their facts."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--out", required=True, type=Path, help="the folder to write to")
        parser.add_argument(
            "--schema",
            default=settings.SEGMENT_SCHEMA_LIVE,
            help="the segment schema to read (default the live one)",
        )
        parser.add_argument(
            "--pbf",
            type=Path,
            help="the extract the map was built from, for each way's class and name",
        )

    def handle(self, *args, out: Path, schema: str, pbf: Path | None, **options) -> None:
        if pbf is not None and not pbf.is_file():
            raise CommandError(f"no such extract: {pbf}")
        summary = nr.export(out, schema, pbf, say=self.stdout.write)
        self.stdout.write(
            f"noteless ratings: {summary['stretches']:,} stretches, {summary['ways']:,} ways, "
            f"{summary['miles']:,} miles written to {out / nr.ITEMS}"
        )
        unshown = summary["unshown_notes"]
        if unshown["stretches"]:
            self.stdout.write(
                f"  notes a rider cannot read: {unshown['stretches']:,} stretches ("
                + ", ".join(f"{n:,} {why}" for why, n in unshown["by_why"].items())
                + f"), listed in {out / nr.UNSHOWN}; nothing changed"
            )
        hidden = summary["not_shown_noteless"]
        if hidden:
            self.stdout.write(
                "  not listed (a note would not show): "
                + ", ".join(f"{n:,} {why}" for why, n in hidden.items())
            )
