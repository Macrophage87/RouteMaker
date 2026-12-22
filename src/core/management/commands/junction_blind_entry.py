"""`manage.py junction_blind_entry` - list an exported run's junctions with `blind_entry`.

    python manage.py junction_blind_entry --pbf <the build's source.osm.pbf> \\
        --items <work folder>/items.jsonl.gz --out <work folder>/blind-entry.tsv

Builds each junction of `--items` again from the live map and the extract
(`core.junction_export.blind_entries`) and writes `--out`: `junction`, `paths` (the path ways,
comma-separated) for those where a side path beside the road crosses a side street (Furth et al.
2026; `routemaker.junction_items.blind_entry`), for a second rating pass. Read only, like
`junction_export`, and run where it runs: on the build host, under the heavy-job lock, with the
live map's database (it reads the whole extract once).
"""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core import junction_export as je


class Command(BaseCommand):
    help = "List an exported run's junctions whose items get `blind_entry`. Read only."

    def add_arguments(self, parser):
        parser.add_argument("--pbf", required=True, help="the extract the live map was built from")
        parser.add_argument("--items", required=True, help="the run's items.jsonl[.gz]")
        parser.add_argument("--out", required=True, help="the TSV to write")

    def handle(self, *args, **options):
        pbf, items = Path(options["pbf"]), Path(options["items"])
        for path in (pbf, items):
            if not path.is_file():
                raise CommandError(f"no such file: {path}")
        self.stdout.write(f"Reading {pbf} ...")
        read = je.load_extract(pbf)
        self.stdout.write("  " + ", ".join(f"{n:,} {what}" for what, n in read.items()))
        counts = je.blind_entries(items, Path(options["out"]), say=self.stdout.write)
        self.stdout.write(
            f"{counts['flagged']:,} of {counts['found']:,} junctions found again "
            f"({counts['junctions']:,} in the items) flagged; written to {options['out']}"
        )
