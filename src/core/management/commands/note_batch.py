"""`manage.py note_batch` - public notes for the noteless ratings through the Claude API
(`core.note_batch`).

    python manage.py note_batch estimate --dir <folder> [--limit N]
    python manage.py note_batch submit   --dir <folder> [--limit N] [--cap USD]
    python manage.py note_batch status   --dir <folder>
    python manage.py note_batch collect  --dir <folder>
    python manage.py note_batch export   --dir <folder> [--out <folder>/export]
    python manage.py note_batch run      --dir <folder> [--wait-s S] [--poll-s S] [--cap USD]

The folder holds `noteless-ratings.jsonl.gz` from the cloud box's out/ (`manage.py
noteless_ratings`). `estimate` prices the requests and sends nothing. `submit` refuses past the
month cap. `collect` reads the batches that have ended; run it again until none is running, then
`submit` again for the stretches flagged. `export` writes the override file that adds only the
notes; loading it is the owner's step (`load_access_overrides`, dry first, then `--confirm` after
the owner's yes). `run` does all of it in one process within `--wait-s` and writes `cost.txt`
(the cloud box's notes step, `box-rebuild.sh --notes`). Runs anywhere with the anthropic package
and Claude credentials (`closure_agent.credentials`), as `junction_batch` does; the state is in
the database unless `--state-file` names a JSON file for it. `--own-signin` skips the quiet
windows kept for the beta's agents, which share the beta's token: for a host with a sign-in of
its own (the box). Run by hand or by the box's --notes, never on a schedule.
"""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core import note_batch as nb


class Command(BaseCommand):
    help = "Public notes for the noteless ratings through Claude Message Batches."

    def add_arguments(self, parser):
        parser.add_argument(
            "action", choices=["estimate", "submit", "status", "collect", "export", "run"]
        )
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
        parser.add_argument(
            "--state-file", help="keep the state in this JSON file, not the database row"
        )
        parser.add_argument(
            "--own-signin",
            action="store_true",
            help="this host's Claude sign-in is its own: no quiet windows for the beta's agents",
        )
        parser.add_argument(
            "--wait-s", type=float, default=3 * 3600, help="run: the time limit [10800]"
        )
        parser.add_argument(
            "--poll-s", type=float, default=300, help="run: between looks at the batches [300]"
        )

    def _caller(self, own: bool):
        from core.management.commands.junction_batch import _caller

        caller = _caller(self.stdout.write)
        if own:
            caller.windows = []
        return caller

    def handle(self, *args, **options):
        folder = Path(options["dir"])
        if not (folder / nb.ITEMS).is_file():
            raise CommandError(f"no {nb.ITEMS} in {folder}: copy it from the box's out/")
        store = Path(options["state_file"]) if options["state_file"] else None
        action = options["action"]
        if action == "status":
            for key, value in nb.status(folder, store).items():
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
            caller = self._caller(options["own_signin"])
            self.stdout.write(nb.collect(caller, folder, store).line())
            return
        if action == "run":
            done = nb.run(
                self._caller(options["own_signin"]),
                folder,
                cap=options["cap"],
                limit=options["limit"],
                per_request=options["per_request"],
                wait_s=options["wait_s"],
                poll_s=options["poll_s"],
                store=store,
                log=self.stdout.write,
            )
            self.stdout.write((folder / "cost.txt").read_text().strip())
            if done.exported:
                self.stdout.write(
                    f"export: {done.exported['file']}. Load only after the owner confirms it."
                )
            return
        found = nb.state(store=store)
        requests = nb.asks(nb.candidates(folder, found, options["limit"]), options["per_request"])
        total = nb.estimate(requests)
        self.stdout.write(total.line())
        if action == "estimate" or not requests:
            return
        caller = self._caller(options["own_signin"])
        try:
            made = nb.submit(caller, folder, requests, options["cap"], store)
        except nb.OverCap as err:
            raise CommandError(str(err)) from err
        self.stdout.write(f"submitted {len(made)} batch(es): {', '.join(made)}")
