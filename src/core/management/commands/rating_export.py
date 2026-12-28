"""`manage.py rating_export` - the road raters' input for named areas, from the map itself.

    python manage.py rating_export --areas west-virginia,maryland-delaware --out <folder> \\
        --pbf <the build's source.osm.pbf> [--schema live]

Writes `ways-to-rate.jsonl.gz`, `groups-to-rate.jsonl.gz` and `to-rate-summary.json`
(`core.rating_export` says what is in them). Read only. The cloud box runs it with
`--rate-areas` (scripts/cloud/box-rebuild.sh). The junctions' is `manage.py junction_export`.
"""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core import rating_export


class Command(BaseCommand):
    help = "Write the roads to rate in the named areas, with their facts and no level. Read only."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--areas", required=True, help="map areas by name, comma-separated")
        parser.add_argument("--out", required=True, type=Path, help="the folder to write to")
        parser.add_argument(
            "--pbf", required=True, type=Path, help="the extract the map was built from"
        )
        parser.add_argument(
            "--rated",
            action="store_true",
            help="instead, the streets our raters have rated, with their levels, for the rating "
            "model to learn from (never for a rater)",
        )
        parser.add_argument("--schema", default=settings.SEGMENT_SCHEMA_LIVE)

    def handle(self, *args, areas: str, out: Path, pbf: Path, schema: str, rated, **options):
        if not pbf.is_file():
            raise CommandError(f"no such extract: {pbf}")
        names = [a for a in areas.split(",") if a]
        try:
            if rated:
                n = rating_export.export_rated(out, names, schema, pbf, say=self.stdout.write)
                self.stdout.write(f"rated streets: {n:,} groups written to {out}")
                return
            summary = rating_export.export(out, names, schema, pbf, say=self.stdout.write)
        except rating_export.Refused as error:
            raise CommandError(str(error)) from error
        for area, n in summary["areas"].items():
            self.stdout.write(
                f"  {area}: {n['to_rate']:,} of {n['on_map']:,} ways to rate in {n['groups']:,} "
                f"groups, {n['miles']:,} miles ({n['already_rated']:,} rated already, "
                f"{n['closed_to_bikes']:,} closed to bikes)"
            )
        self.stdout.write(f"roads to rate: {summary['ways']:,} ways written to {out}")
