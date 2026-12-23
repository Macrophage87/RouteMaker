"""`manage.py change_report` - the facts of the cloud box's change report, as JSON.

    python manage.py change_report --build-id <id> --out <file> \\
        [--old-schema live_old] [--new-schema live] [--old-build-id <id>] [--old-not-home]

Read only (`core.change_report` says what it reads). `python3 -m routemaker.change_report` makes
the page from it; scripts/cloud/box-report.sh runs both on the box after its own swap, when the
new map is `live` and the one it replaced is `live_old`.
"""

from __future__ import annotations

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core import change_report, stress_review


class Command(BaseCommand):
    help = "Write the change report's facts: the old map against the new one."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--build-id", required=True, help="the new map's build")
        parser.add_argument("--old-build-id", default="", help="the old map's build")
        parser.add_argument("--old-schema", default=settings.SEGMENT_SCHEMA_RETIRED)
        parser.add_argument("--new-schema", default=settings.SEGMENT_SCHEMA_LIVE)
        parser.add_argument(
            "--old-not-home",
            action="store_true",
            help="the old schema is not the map this run was sent (an earlier try's)",
        )
        parser.add_argument("--out", required=True, type=Path)

    def handle(self, *args, **options) -> None:
        old, new = options["old_schema"], options["new_schema"]
        for schema in (old, new):
            if not stress_review._table_exists(schema):
                raise CommandError(f"{schema}.segment does not exist: nothing to compare")
        found = change_report.facts(
            old, new, options["build_id"], options["old_build_id"], not options["old_not_home"]
        )
        out: Path = options["out"]
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_name(out.name + ".part")
        part.write_text(json.dumps(found))
        part.replace(out)
        self.stdout.write(f"change report facts written to {out}")
