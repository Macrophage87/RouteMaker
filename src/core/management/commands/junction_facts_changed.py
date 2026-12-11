"""`manage.py junction_facts_changed` - the rated junctions whose roads moved since rated.

    python manage.py junction_facts_changed [--check] [--out changed.tsv]

Lists what the nightly check (`core.junction_rated_facts.check`) marked: one line a junction,
its id and what moved on its roads, tab-separated with a header, for a re-rate's `--ids` (the
first column). `--check` runs the check against the live map first. Read only, but for the
check's own marks.
"""

from __future__ import annotations

import sys
from pathlib import Path

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "List the rated junctions whose roads moved since rated (read only)."

    def add_arguments(self, parser):
        parser.add_argument("--check", action="store_true", help="run the check first")
        parser.add_argument("--out", help="write the list here (default: standard output)")

    def handle(self, *args, **options):
        from core import junction_rated_facts
        from core.models import JunctionRatedFacts

        if options["check"]:
            self.stderr.write(junction_rated_facts.check())
        rows = JunctionRatedFacts.objects.exclude(changed="").order_by("junction")
        out = Path(options["out"]).open("w") if options["out"] else sys.stdout
        try:
            out.write("junction\tchanged\n")
            n = 0
            for junction, changed in rows.values_list("junction", "changed").iterator(5000):
                out.write(f"{junction}\t{changed}\n")
                n += 1
        finally:
            if options["out"]:
                out.close()
        stored = JunctionRatedFacts.objects.count()
        self.stderr.write(f"{n:,} of {stored:,} junctions with stored facts have a road that moved")
