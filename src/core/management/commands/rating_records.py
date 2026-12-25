"""`manage.py rating_records` - agency records beside the roads to rate, for the raters only.

    python manage.py rating_records --to-rate <rating_export's folder> \\
        --records <file.jsonl.gz> [--records ...] --out <another folder>

For records whose terms keep them off the map. `core.rating_records` says how they are matched.
"""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core import rating_export, rating_records


class Command(BaseCommand):
    help = "Set agency records beside the roads to rate. Files only: never the map."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--to-rate", required=True, type=Path, help="rating_export's folder")
        parser.add_argument("--records", required=True, type=Path, action="append")
        parser.add_argument("--out", required=True, type=Path, help="another folder to write to")

    def handle(self, *args, to_rate: Path, records: list[Path], out: Path, **options) -> None:
        wanted = [to_rate / rating_export.WAYS, to_rate / rating_export.GROUPS, *records]
        for path in wanted:
            if not path.is_file():
                raise CommandError(f"no such file: {path}")
        if out.resolve().is_relative_to(Path(settings.BASE_DIR).resolve()):
            raise CommandError(f"{out} is in the repository, which is public: write elsewhere")
        try:
            n = rating_records.add(to_rate, records, out, say=self.stdout.write)
        except rating_export.Refused as error:
            raise CommandError(str(error)) from error
        self.stdout.write(
            f"{n['ways_with_records']:,} of {n['ways']:,} ways have an agency record; "
            f"{n['points_placed']:,} points placed; {n['groups_before']:,} groups are now "
            f"{n['groups']:,}, in {out}"
        )
