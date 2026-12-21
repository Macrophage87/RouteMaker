"""`manage.py note_batch` - public notes for the noteless ratings through the Claude API
(`core.note_batch`).

    python manage.py note_batch estimate --dir <folder> [--limit N]
    python manage.py note_batch submit   --dir <folder> [--limit N] [--cap USD]
    python manage.py note_batch status   --dir <folder>
    python manage.py note_batch collect  --dir <folder>
    python manage.py note_batch export   --dir <folder> [--out <folder>/export]

The folder holds `noteless-ratings.jsonl.gz` from the cloud box's out/ (`manage.py
noteless_ratings`). `estimate` prices the requests and sends nothing. `submit` refuses past the
month cap. `collect` reads the batches that have ended; run it again until none is running, then
`submit` again for the stretches flagged. `export` writes the override file that adds only the
notes; loading it is the owner's step (`load_access_overrides`, dry first, then `--confirm` after
the owner's yes). Runs anywhere with the database, the anthropic package and Claude credentials
(`closure_agent.credentials`), as `junction_batch` does. Run by hand, never on a schedule.
"""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core import note_batch as nb


class Command(BaseCommand):
    help = "Public notes for the noteless ratings through Claude Message Batches."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["estimate", "submit", "status", "collect", "export"])
        parser.add_argument("--dir", required=True, help="the work folder")
        parser.add_argument("--limit", type=int, help="at most this many stretches")
        parser.add_argument("--per-request", type=int, default=nb.PER_REQUEST)
        parser.add_argument(
            "--cap",
            type=float,
            default=nb.MONTH_CAP_USD,
            help=f"the month cap in dollars (default {nb.MONTH_CAP_USD:g})",
        )
        parser.add_argument("--out", help="export: the folder to write (default <dir>/export)")

    def handle(self, *args, **options):
        folder = Path(options["dir"])
        if not (folder / nb.ITEMS).is_file():
            raise CommandError(f"no {nb.ITEMS} in {folder}: copy it from the box's out/")
        action = options["action"]
        if action == "status":
            for key, value in nb.status(folder).items():
                self.stdout.write(f"{key}: {value}")
            return
        if action == "export":
            done = nb.export(folder, Path(options["out"]) if options["out"] else None)
            self.stdout.write(
                f"{done['groups']:,} notes written to {done['file']}; {done['skipped']:,} left "
                "out (export-skipped.tsv). Load only after the owner confirms this file."
            )
            return
        if action == "collect":
            from core.management.commands.junction_batch import _caller

            self.stdout.write(nb.collect(_caller(self.stdout.write), folder).line())
            return
        found = nb.state()
        requests = nb.asks(nb.candidates(folder, found, options["limit"]), options["per_request"])
        total = nb.estimate(requests)
        self.stdout.write(total.line())
        if action == "estimate" or not requests:
            return
        from core.management.commands.junction_batch import _caller

        try:
            made = nb.submit(_caller(self.stdout.write), folder, requests, options["cap"])
        except nb.OverCap as err:
            raise CommandError(str(err)) from err
        self.stdout.write(f"submitted {len(made)} batch(es): {', '.join(made)}")
